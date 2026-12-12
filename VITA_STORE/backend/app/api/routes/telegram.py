
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from app.api.routes.orders import apply_status, build_order, schedule_new_order_notifications
from app.core import notify
from app.core.telegram_auth import require_telegram_user
from app.db import get_db
from app.models import Product, Category, Brand, Order, OrderReceipt
from app.schemas.catalog import ProductOut, CategoryOut, BrandOut
from app.schemas.order import OrderCreate, OrderOut
from app.services import images, shop_settings

# Не даём одному пользователю засорять очередь заказов.
MAX_PENDING_ORDERS_PER_USER = 5


router = APIRouter(
    prefix="/telegram",
    tags=["Telegram Mini App"],
    dependencies=[Depends(require_telegram_user)],
)


@router.get("/me")
def get_telegram_user(
    user: dict = Depends(require_telegram_user),
):
    return {
        "telegram_id": user["id"],
        "first_name": user.get("first_name"),
        "last_name": user.get("last_name"),
        "username": user.get("username"),
        "language_code": user.get("language_code"),
    }


@router.get("/products", response_model=list[ProductOut])
def get_telegram_products(
    q: str | None = Query(default=None, max_length=100),
    category_id: int | None = None,
    brand_id: int | None = None,
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    statement = select(Product).where(
        Product.is_active.is_(True),
        Product.documents_verified.is_(True),
    )

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        statement = statement.where(
            Product.name.ilike(pattern)
            | Product.description.ilike(pattern)
        )

    if category_id is not None:
        statement = statement.where(
            Product.category_id == category_id
        )

    if brand_id is not None:
        statement = statement.where(
            Product.brand_id == brand_id
        )

    return db.scalars(
        statement.order_by(Product.name)
        .offset(offset)
        .limit(limit)
    ).all()


@router.get("/products/{product_id}", response_model=ProductOut)
def get_telegram_product(
    product_id: int,
    db: Session = Depends(get_db),
):
    product = db.scalar(
        select(Product).where(
            Product.id == product_id,
            Product.is_active.is_(True),
            Product.documents_verified.is_(True),
        )
    )

    if product is None:
        raise HTTPException(status_code=404, detail="Товар не найден")

    return product


@router.get("/categories", response_model=list[CategoryOut])
def get_telegram_categories(
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(Category)
        .where(Category.is_active.is_(True))
        .order_by(Category.name)
    ).all()


@router.get("/brands", response_model=list[BrandOut])
def get_telegram_brands(
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(Brand)
        .where(Brand.is_active.is_(True))
        .order_by(Brand.name)
    ).all()


# ---------------------------------------------------------------- заказы

@router.post(
    "/orders",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
)
def create_mini_app_order(
    payload: OrderCreate,
    background: BackgroundTasks,
    idempotency_key: str = Header(
        ...,
        alias="X-Idempotency-Key",
        min_length=8,
        max_length=64,
    ),
    user: dict = Depends(require_telegram_user),
    db: Session = Depends(get_db),
):
    telegram_id = int(user["id"])

    pending = db.scalar(
        select(func.count(Order.id)).where(
            Order.telegram_user_id == telegram_id,
            Order.status == "pending",
        )
    )
    if (pending or 0) >= MAX_PENDING_ORDERS_PER_USER:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="У вас уже есть несколько необработанных заказов. Дождитесь их подтверждения.",
        )

    # Ключ привязываем к пользователю: чужой ключ не вернёт чужой заказ.
    scoped_key = f"{telegram_id}:{idempotency_key}"

    order, created = build_order(
        payload=payload,
        db=db,
        source="telegram_mini_app",
        idempotency_key=scoped_key,
        telegram_user=user,
    )

    if created:
        schedule_new_order_notifications(order, background)

    return order


@router.get("/orders", response_model=list[OrderOut])
def get_my_orders(
    limit: int = Query(default=30, ge=1, le=100),
    user: dict = Depends(require_telegram_user),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.telegram_user_id == int(user["id"]))
        .order_by(Order.id.desc())
        .limit(limit)
    ).all()


def own_order(order_id: int, user: dict, db: Session) -> Order:
    """Заказ текущего покупателя с блокировкой строки. Чужой заказ — как несуществующий."""
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id, Order.telegram_user_id == int(user["id"]))
        .with_for_update()
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    return order


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel_my_order(
    order_id: int,
    background: BackgroundTasks,
    user: dict = Depends(require_telegram_user),
    db: Session = Depends(get_db),
):
    order = own_order(order_id, user, db)

    if order.status != "pending":
        raise HTTPException(status_code=409, detail="Заказ уже в работе. Чтобы отменить его, напишите продавцу")
    if order.payment_proof:
        raise HTTPException(status_code=409, detail="Заказ уже оплачен. Чтобы отменить его, напишите продавцу")

    order = apply_status(order, "cancelled", db, background, notify_customer=False)
    background.add_task(notify.notify_admins_cancelled, notify.snapshot_order(order))
    return order


@router.post("/orders/{order_id}/receipt", response_model=OrderOut)
def upload_my_receipt(
    order_id: int,
    file: UploadFile,
    background: BackgroundTasks,
    user: dict = Depends(require_telegram_user),
    db: Session = Depends(get_db),
):
    """Чек об оплате: фото или PDF. Виден только администратору."""
    content = file.file.read(images.MAX_UPLOAD_BYTES + 1)
    try:
        if content.startswith(b"%PDF-"):
            if len(content) > images.MAX_UPLOAD_BYTES:
                raise images.ImageError("Файл больше 10 МБ")
            media_type = "application/pdf"
        else:
            content, media_type = images.to_jpeg(content), "image/jpeg"
    except images.ImageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    order = own_order(order_id, user, db)
    if order.status == "cancelled":
        raise HTTPException(status_code=409, detail="Заказ отменён, чек к нему приложить нельзя")

    receipt = db.get(OrderReceipt, order.id)
    if receipt is not None:
        uploaded = receipt.created_at
        if uploaded.tzinfo is None:
            uploaded = uploaded.replace(tzinfo=timezone.utc)
        # Каждый чек уходит администраторам сообщением: не даём засыпать их повторами.
        if datetime.now(timezone.utc) - uploaded < timedelta(minutes=1):
            raise HTTPException(status_code=429, detail="Чек уже получен. Заменить его можно через минуту")

    db.merge(
        OrderReceipt(
            order_id=order.id, media_type=media_type, data=content, created_at=datetime.now(timezone.utc)
        )
    )
    order.payment_proof = "upload"
    db.commit()
    db.refresh(order)

    background.add_task(notify.notify_admins_receipt, notify.snapshot_order(order), media_type, content)
    return order


# ---------------------------------------------------------------- оплата

@router.get("/payment")
def get_payment(db: Session = Depends(get_db)) -> dict[str, str | bool]:
    return {
        "text": shop_settings.get_value(db, shop_settings.PAYMENT_TEXT),
        "has_qr": shop_settings.has_qr(),
    }


@router.get("/payment/qr")
def get_payment_qr():
    if not shop_settings.has_qr():
        raise HTTPException(status_code=404, detail="QR-код не загружен")
    return FileResponse(shop_settings.qr_path(), media_type="image/png", headers={"Cache-Control": "no-store"})
