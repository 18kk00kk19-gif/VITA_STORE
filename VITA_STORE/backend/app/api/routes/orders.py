from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core import notify
from app.core.config import settings
from app.core.dependencies import require_admin, require_telegram_bot
from app.db import get_db
from app.models import Order, OrderItem, OrderReceipt, Product
from app.services import stock
from app.schemas.order import (
    ALLOWED_TRANSITIONS,
    STATUS_LABELS,
    BotOrderStatusUpdate,
    CustomerOut,
    OrderCreate,
    OrderOut,
    OrderStats,
    OrderStatus,
    OrderStatusUpdate,
    TrackingUpdate,
)


router = APIRouter(prefix="/orders", tags=["Orders"])


def resolve_size(product: Product, size: str | None) -> str | None:
    """Проверяет размер по списку размеров товара. У товара без размеров размер всегда пустой."""
    sizes = product.sizes or []

    if not sizes:
        return None

    if not size:
        raise HTTPException(
            status_code=400,
            detail=f"Для товара «{product.name}» выберите размер",
        )

    for allowed in sizes:
        if allowed.casefold() == size.casefold():
            return allowed

    raise HTTPException(
        status_code=400,
        detail=f"Размера «{size}» нет у товара «{product.name}»",
    )


def create_order_record(
    db: Session,
    *,
    source: str,
    lines: list[tuple[Product, str | None, int]],
    customer_name: str,
    phone: str,
    city: str,
    delivery_method: str,
    payment_method: str,
    address: str | None = None,
    comment: str | None = None,
    external_order_id: str | None = None,
    idempotency_key: str | None = None,
    telegram_user: dict | None = None,
    vk_user_id: int | None = None,
    payment_proof: str | None = None,
    already_paid: bool = False,
) -> tuple[Order, bool]:
    """Сохраняет заказ. Возвращает (заказ, создан_ли_новый).

    Цены берутся только из базы. Если заказ с таким idempotency_key уже есть — возвращается
    он же с created=False: повторная отправка не создаёт дубль и не рассылает уведомления.
    """
    if idempotency_key:
        existing_order = db.scalar(
            select(Order).where(
                Order.source == source,
                Order.idempotency_key == idempotency_key,
            )
        )

        if existing_order is not None:
            return existing_order, False

    if external_order_id:
        existing_order = db.scalar(
            select(Order).where(
                Order.source == source,
                Order.external_order_id == external_order_id,
            )
        )

        if existing_order is not None:
            raise HTTPException(
                status_code=409,
                detail="Заказ с таким внешним ID уже существует",
            )

    if not lines:
        raise HTTPException(status_code=400, detail="Корзина не может быть пустой")

    total = Decimal("0.00")
    order_items = []

    for product, size, quantity in lines:
        unit_price = Decimal(product.price)
        line_total = unit_price * quantity
        total += line_total

        order_items.append(
            OrderItem(
                product_id=product.id,
                product_name=product.name,
                size=size,
                unit_price=unit_price,
                quantity=quantity,
                line_total=line_total,
            )
        )

    stock.take(db, order_items, allow_oversell=already_paid)

    username = (telegram_user or {}).get("username")

    order = Order(
        source=source,
        external_order_id=external_order_id,
        idempotency_key=idempotency_key,
        customer_name=customer_name,
        phone=phone,
        city=city,
        address=address,
        comment=comment,
        delivery_method=delivery_method,
        payment_method=payment_method,
        status="pending",
        total_amount=total,
        currency="RUB",
        telegram_user_id=(telegram_user or {}).get("id"),
        telegram_username=username[:80] if username else None,
        vk_user_id=vk_user_id,
        payment_proof=payment_proof,
        items=order_items,
    )

    db.add(order)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()

        # Защита от одновременной повторной отправки.
        if idempotency_key:
            existing_order = db.scalar(
                select(Order).where(
                    Order.source == source,
                    Order.idempotency_key == idempotency_key,
                )
            )

            if existing_order is not None:
                return existing_order, False

        raise HTTPException(
            status_code=409,
            detail="Заказ уже существует или конфликтует с другим заказом",
        )

    db.refresh(order)
    return order, True


def build_order(
    payload: OrderCreate,
    db: Session,
    source: str,
    external_order_id: str | None = None,
    idempotency_key: str | None = None,
    telegram_user: dict | None = None,
) -> tuple[Order, bool]:
    """Заказ из Mini App / админки: товары указаны по id."""
    product_ids = {item.product_id for item in payload.items}

    products = db.scalars(
        select(Product).where(
            Product.id.in_(product_ids),
            Product.is_active.is_(True),
            Product.documents_verified.is_(True),
        )
    ).all()

    product_map = {product.id: product for product in products}

    if len(product_map) != len(product_ids):
        raise HTTPException(
            status_code=400,
            detail="Один или несколько товаров недоступны для заказа",
        )

    lines = [
        (product_map[item.product_id], resolve_size(product_map[item.product_id], item.size), item.quantity)
        for item in payload.items
    ]

    return create_order_record(
        db,
        source=source,
        lines=lines,
        customer_name=payload.customer_name,
        phone=payload.phone,
        city=payload.city,
        delivery_method=payload.delivery_method,
        payment_method=payload.payment_method,
        address=payload.address,
        comment=payload.comment,
        external_order_id=external_order_id,
        idempotency_key=idempotency_key,
        telegram_user=telegram_user,
    )


def schedule_new_order_notifications(order: Order, background: BackgroundTasks) -> None:
    snapshot = notify.snapshot_order(order)
    background.add_task(notify.notify_admins_new_order, snapshot)
    background.add_task(notify.notify_customer_order_created, snapshot)


def apply_status(
    order: Order,
    new_status: str,
    db: Session,
    background: BackgroundTasks,
    notify_customer: bool = True,
    tracking_number: str | None = None,
) -> Order:
    # Блокируем заказ: двойное нажатие «Отменить» не вернёт товар на склад дважды.
    db.refresh(order, with_for_update=True)

    if new_status == order.status:
        db.rollback()
        return order

    if new_status not in ALLOWED_TRANSITIONS.get(order.status, set()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Нельзя перевести заказ из статуса «{STATUS_LABELS.get(order.status, order.status)}» "
                f"в «{STATUS_LABELS.get(new_status, new_status)}»"
            ),
        )

    if new_status == "cancelled":
        stock.give_back(db, order.items)
    elif order.status == "cancelled":
        stock.take(db, order.items)

    order.status = new_status
    if tracking_number:
        order.tracking_number = tracking_number
    db.commit()
    db.refresh(order)

    if notify_customer:
        background.add_task(notify.notify_customer_status, notify.snapshot_order(order))

    return order


# ---------------------------------------------------------------- создание

# Ручное создание заказа администратором (раньше маршрут был открыт всем,
# что позволяло любому засорять базу заказами).
@router.post(
    "",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def create_order(
    payload: OrderCreate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    order, created = build_order(payload=payload, db=db, source="web_admin")
    if created:
        schedule_new_order_notifications(order, background)
    return order


# Маршрут для Telegram-бота (авторизация по ключу бота).
@router.post(
    "/telegram",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
)
def create_telegram_order(
    payload: OrderCreate,
    background: BackgroundTasks,
    idempotency_key: str = Header(
        ...,
        alias="X-Idempotency-Key",
        min_length=1,
        max_length=100,
    ),
    external_order_id: str | None = Header(
        default=None,
        alias="X-Telegram-Order-Id",
        max_length=100,
    ),
    db: Session = Depends(get_db),
    bot_authorized: bool = Depends(require_telegram_bot),
):
    order, created = build_order(
        payload=payload,
        db=db,
        source="telegram_bot",
        external_order_id=external_order_id,
        idempotency_key=idempotency_key,
    )
    if created:
        schedule_new_order_notifications(order, background)
    return order


# Смена статуса из Telegram-бота (кнопки в сообщении администратору).
@router.post(
    "/telegram/{order_id}/status",
    response_model=OrderOut,
    dependencies=[Depends(require_telegram_bot)],
)
def bot_update_status(
    order_id: int,
    data: BotOrderStatusUpdate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    if data.actor_telegram_id not in settings.admin_chat_id_list:
        raise HTTPException(status_code=403, detail="Недостаточно прав")

    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    return apply_status(order, data.status, db, background)


# ---------------------------------------------------------------- админка

@router.get(
    "",
    response_model=list[OrderOut],
    dependencies=[Depends(require_admin)],
)
def list_orders(
    status_filter: OrderStatus | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    statement = select(Order).options(selectinload(Order.items))

    ordering = [Order.id.desc()]

    if status_filter:
        statement = statement.where(Order.status == status_filter)

    if q and q.strip():
        text = q.strip()
        pattern = f"%{text}%"
        conditions = [
            Order.customer_name.ilike(pattern),
            Order.phone.ilike(pattern),
            Order.telegram_username.ilike(pattern),
        ]
        number = text.lstrip("#№ ")
        if number.isdecimal() and len(number) <= 9:
            # Заказ с точным номером — первым, выше совпадений по телефону.
            conditions.append(Order.id == int(number))
            ordering.insert(0, case((Order.id == int(number), 0), else_=1))
        statement = statement.where(or_(*conditions))

    return db.scalars(
        statement.order_by(*ordering).offset(offset).limit(limit)
    ).all()


# Должен стоять раньше "/{order_id}", иначе "stats" будет принят за номер заказа.
@router.get(
    "/stats",
    response_model=OrderStats,
    dependencies=[Depends(require_admin)],
)
def order_stats(db: Session = Depends(get_db)):
    rows = db.execute(
        select(
            Order.status,
            func.count(Order.id),
            func.coalesce(func.sum(Order.total_amount), 0),
        ).group_by(Order.status)
    ).all()

    by_status = {name: 0 for name in STATUS_LABELS}
    revenue = Decimal("0.00")

    for status_name, count, total in rows:
        by_status[status_name] = int(count)
        if status_name != "cancelled":
            revenue += Decimal(str(total))

    return OrderStats(
        total_orders=sum(by_status.values()),
        by_status=by_status,
        revenue=revenue,
        pending_count=by_status.get("pending", 0),
    )


@router.get(
    "/customers",
    response_model=list[CustomerOut],
    dependencies=[Depends(require_admin)],
)
def list_customers(db: Session = Depends(get_db)):
    """Покупатели по заказам: один человек — один аккаунт Telegram, ВК или номер телефона."""
    rows = db.execute(
        select(
            Order.id,
            Order.customer_name,
            Order.phone,
            Order.telegram_user_id,
            Order.telegram_username,
            Order.vk_user_id,
            Order.status,
            Order.total_amount,
            Order.created_at,
        ).order_by(Order.id.desc())
    ).all()

    customers: dict[str, CustomerOut] = {}

    for row in rows:
        digits = "".join(char for char in row.phone if char.isdigit())

        if row.telegram_user_id:
            key = f"tg{row.telegram_user_id}"
        elif row.vk_user_id:
            key = f"vk{row.vk_user_id}"
        elif digits:
            key = f"phone{digits[-10:]}"
        else:
            key = f"name{row.customer_name.casefold()}"

        customer = customers.get(key)
        if customer is None:
            # Заказы идут от новых к старым, поэтому имя и контакты берём из последнего.
            customer = customers[key] = CustomerOut(
                key=key,
                name=row.customer_name,
                phone=row.phone,
                telegram_user_id=row.telegram_user_id,
                telegram_username=row.telegram_username,
                vk_user_id=row.vk_user_id,
                orders_count=0,
                total_spent=Decimal("0.00"),
                last_order_id=row.id,
                last_order_at=row.created_at,
            )

        customer.orders_count += 1
        if row.status != "cancelled":
            customer.total_spent += row.total_amount

    return list(customers.values())


@router.get(
    "/{order_id}",
    response_model=OrderOut,
    dependencies=[Depends(require_admin)],
)
def get_order(order_id: int, db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    return order


@router.get("/{order_id}/receipt", dependencies=[Depends(require_admin)])
def get_receipt(order_id: int, db: Session = Depends(get_db)):
    receipt = db.get(OrderReceipt, order_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail="Чек не приложен")
    return Response(receipt.data, media_type=receipt.media_type, headers={"Cache-Control": "no-store"})


@router.put("/{order_id}/tracking", response_model=OrderOut, dependencies=[Depends(require_admin)])
def set_tracking(
    order_id: int,
    data: TrackingUpdate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    changed = order.tracking_number != data.tracking_number
    order.tracking_number = data.tracking_number
    db.commit()
    db.refresh(order)

    # До отправки номер придёт покупателю вместе со статусом «Отправлен».
    if changed and order.tracking_number and order.status == "shipped":
        background.add_task(notify.notify_customer_tracking, notify.snapshot_order(order))
    return order


@router.patch(
    "/{order_id}/status",
    response_model=OrderOut,
    dependencies=[Depends(require_admin)],
)
def update_order_status(
    order_id: int,
    data: OrderStatusUpdate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    return apply_status(order, data.status, db, background, tracking_number=data.tracking_number)
