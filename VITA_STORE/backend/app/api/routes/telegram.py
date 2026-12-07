
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from app.api.routes.orders import build_order, schedule_new_order_notifications
from app.core.telegram_auth import require_telegram_user
from app.db import get_db
from app.models import Product, Category, Brand, Order
from app.schemas.catalog import ProductOut, CategoryOut, BrandOut
from app.schemas.order import OrderCreate, OrderOut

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
