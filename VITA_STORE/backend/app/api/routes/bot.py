"""API для чат-ботов (ВК и Telegram). Авторизация по ключу бота (заголовок X-Telegram-Bot-Key).

Боты не хранят каталог и заказы у себя: всё берут отсюда, поэтому ВК, Telegram-бот,
Mini App и админ-панель всегда видят одни и те же товары и заказы.
"""

from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.routes.orders import (
    apply_status,
    create_order_record,
    resolve_size,
    schedule_new_order_notifications,
)
from app.core.dependencies import require_telegram_bot
from app.db import get_db
from app.models import Order, Product
from app.schemas.order import BotOrderCreate, OrderOut, OrderStatusUpdate
from app.services import shop_settings
from app.services.stock import in_stock
from app.services.articles import bot_article, find_by_article

router = APIRouter(
    prefix="/bot",
    tags=["Bots"],
    dependencies=[Depends(require_telegram_bot)],
)

ACTIVE_STATUSES = ("pending", "confirmed", "shipped")


class BotProductOut(BaseModel):
    id: int
    article: str
    name: str
    price: Decimal
    description: str | None = None
    sizes: list[str] = []
    image_url: str | None = None
    vk_id: int | None = None
    stock: int | None = None


def to_bot_product(product: Product) -> BotProductOut:
    return BotProductOut(
        id=product.id,
        article=bot_article(product),
        name=product.name,
        price=product.price,
        description=product.description,
        sizes=list(product.sizes or []),
        image_url=product.image_url,
        vk_id=product.vk_id,
        stock=product.stock,
    )


@router.get("/products", response_model=list[BotProductOut])
def bot_products(
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=500, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    # Распроданное в ботах не показываем: там покупатель платит до создания заказа.
    statement = select(Product).where(
        Product.is_active.is_(True),
        Product.documents_verified.is_(True),
        in_stock(),
    )

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        statement = statement.where(
            or_(Product.name.ilike(pattern), Product.sku.ilike(pattern))
        )

    products = db.scalars(statement.order_by(Product.id).offset(offset).limit(limit)).all()
    return [to_bot_product(product) for product in products]


@router.get("/product", response_model=BotProductOut)
def bot_product(
    article: str = Query(min_length=1, max_length=80),
    db: Session = Depends(get_db),
):
    product = find_by_article(db, article)

    if product is None or product.stock is not None and product.stock <= 0:
        raise HTTPException(status_code=404, detail="Товар не найден")

    return to_bot_product(product)


@router.get("/product-by-vk-id", response_model=BotProductOut)
def bot_product_by_vk_id(vk_id: int, db: Session = Depends(get_db)):
    """Товар по id из ВК Маркета (покупатель прислал карточку товара в чат)."""
    product = db.scalar(
        select(Product).where(
            Product.vk_id == vk_id,
            Product.is_active.is_(True),
            Product.documents_verified.is_(True),
            in_stock(),
        )
    )

    if product is None:
        raise HTTPException(status_code=404, detail="Товар не найден")

    return to_bot_product(product)


@router.post("/orders", response_model=OrderOut, status_code=201)
def bot_create_order(
    payload: BotOrderCreate,
    background: BackgroundTasks,
    idempotency_key: str = Header(..., alias="X-Idempotency-Key", min_length=8, max_length=64),
    db: Session = Depends(get_db),
):
    lines = []

    for item in payload.items:
        product = find_by_article(db, item.article)

        if product is None:
            raise HTTPException(
                status_code=400,
                detail=f"Товар с артикулом «{item.article}» недоступен для заказа",
            )

        lines.append((product, resolve_size(product, item.size), item.quantity))

    is_vk = payload.platform == "vk"

    order, created = create_order_record(
        db,
        source="vk_bot" if is_vk else "telegram_bot",
        lines=lines,
        customer_name=payload.user_name,
        phone=payload.delivery.phone if payload.delivery else "—",
        city=payload.delivery.city if payload.delivery else "—",
        address=payload.delivery.address if payload.delivery else None,
        delivery_method=payload.delivery.delivery_method if payload.delivery else "chat",
        payment_method="receipt",
        idempotency_key=f"{payload.platform}:{payload.user_id}:{idempotency_key}"[:100],
        telegram_user=None if is_vk else {"id": payload.user_id, "username": payload.username},
        vk_user_id=payload.user_id if is_vk else None,
        payment_proof=payload.payment_proof,
        already_paid=True,
    )

    if created:
        schedule_new_order_notifications(order, background)

    return order


@router.get("/orders", response_model=list[OrderOut])
def bot_orders(
    scope: Literal["active", "delivered", "all"] = "active",
    limit: int = Query(default=200, ge=1, le=2000),
    db: Session = Depends(get_db),
):
    statement = select(Order).options(selectinload(Order.items))

    if scope == "active":
        statement = statement.where(Order.status.in_(ACTIVE_STATUSES))
    elif scope == "delivered":
        statement = statement.where(Order.status == "delivered")

    # Для списка «к доставке» старые заказы идут первыми.
    order_by = Order.id if scope == "active" else Order.id.desc()

    return db.scalars(statement.order_by(order_by).limit(limit)).all()


@router.get("/payment")
def bot_payment(db: Session = Depends(get_db)) -> dict[str, str]:
    """Реквизиты из админ-панели. Пусто — бот показывает те, что записаны в его коде."""
    return {"text": shop_settings.get_value(db, shop_settings.PAYMENT_TEXT)}


# Должен стоять раньше "/orders/{order_id}", иначе "my" будет принят за номер заказа.
@router.get("/orders/my", response_model=list[OrderOut])
def bot_my_orders(
    platform: Literal["vk", "telegram"],
    user_id: int,
    limit: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
):
    owner = Order.vk_user_id if platform == "vk" else Order.telegram_user_id
    return db.scalars(
        select(Order)
        .options(selectinload(Order.items))
        .where(owner == user_id)
        .order_by(Order.id.desc())
        .limit(limit)
    ).all()


@router.get("/orders/{order_id}", response_model=OrderOut)
def bot_get_order(order_id: int, db: Session = Depends(get_db)):
    order = db.get(Order, order_id)

    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    return order


@router.post("/orders/{order_id}/status", response_model=OrderOut)
def bot_set_status(
    order_id: int,
    data: OrderStatusUpdate,
    background: BackgroundTasks,
    notify: bool = True,
    db: Session = Depends(get_db),
):
    """notify=false: бот сам сообщит покупателю (так делает ВК-бот для покупателей ВК)."""
    order = db.get(Order, order_id)

    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    return apply_status(order, data.status, db, background, notify_customer=notify)
