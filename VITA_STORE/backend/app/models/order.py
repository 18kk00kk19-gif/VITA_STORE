
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Order(Base):
    __tablename__ = "orders"

    __table_args__ = (
        UniqueConstraint(
            "source",
            "external_order_id",
            name="uq_orders_source_external_id",
        ),
        UniqueConstraint(
            "source",
            "idempotency_key",
            name="uq_orders_source_idempotency",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    # Источник заказа
    source: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="web_admin",
        server_default="web_admin",
        index=True,
    )

    # ID заказа во внешней платформе
    external_order_id: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    # Защита от повторной отправки одного заказа
    idempotency_key: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    customer_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(40))
    city: Mapped[str] = mapped_column(
        String(100),
        default="Санкт-Петербург",
    )

    delivery_method: Mapped[str] = mapped_column(String(30))
    payment_method: Mapped[str] = mapped_column(String(30))

    status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        index=True,
    )

    # Покупатель из Telegram и данные доставки
    telegram_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
        index=True,
    )
    telegram_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # Покупатель из ВК (заказы через ВК-бота)
    vk_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    # Чек об оплате: «photo<owner>_<id>» из ВК, «photo:<file_id>» / «doc:<file_id>» из Telegram,
    # «upload» — загружен из Mini App и лежит в order_receipts
    payment_proof: Mapped[str | None] = mapped_column(String(300), nullable=True)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    comment: Mapped[str | None] = mapped_column(String(500), nullable=True)

    tracking_number: Mapped[str | None] = mapped_column(String(100), nullable=True)

    total_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    currency: Mapped[str] = mapped_column(String(3), default="RUB")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True)

    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE")
    )

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id")
    )

    product_name: Mapped[str] = mapped_column(String(180))
    size: Mapped[str | None] = mapped_column(String(30), nullable=True)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    quantity: Mapped[int] = mapped_column(Integer)
    line_total: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    # Списал ли заказ остаток: при отмене возвращаем только списанное
    stock_taken: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    order: Mapped[Order] = relationship(back_populates="items")


class OrderReceipt(Base):
    """Чек из Mini App. Хранится в базе, а не среди фото товаров: те открыты всем по ссылке."""

    __tablename__ = "order_receipts"

    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    media_type: Mapped[str] = mapped_column(String(50))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
