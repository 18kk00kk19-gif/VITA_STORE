import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

OrderStatus = Literal["pending", "confirmed", "shipped", "delivered", "cancelled"]

STATUS_LABELS: dict[str, str] = {
    "pending": "Новый",
    "confirmed": "Подтверждён",
    "shipped": "Отправлен",
    "delivered": "Доставлен",
    "cancelled": "Отменён",
}

# Допустимые переходы между статусами.
# Администратор может сразу отметить заказ доставленным (так работали боты).
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"confirmed", "shipped", "delivered", "cancelled"},
    "confirmed": {"shipped", "delivered", "cancelled", "pending"},
    "shipped": {"delivered", "cancelled"},
    "delivered": set(),
    "cancelled": {"pending"},
}


def clean_phone(value: str) -> str:
    value = value.strip()
    if not re.fullmatch(r"[0-9+()\-\s]+", value):
        raise ValueError("Телефон может содержать только цифры, +, -, скобки и пробелы")
    if len(re.sub(r"\D", "", value)) < 10:
        raise ValueError("Укажите телефон полностью, не менее 10 цифр")
    return value


class OrderItemCreate(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=50)
    size: str | None = Field(default=None, max_length=30)

    @field_validator("size")
    @classmethod
    def blank_size_to_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class OrderCreate(BaseModel):
    customer_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=6, max_length=40)
    city: str = Field(
        default="Санкт-Петербург",
        min_length=2,
        max_length=100,
    )
    delivery_method: Literal["courier", "pickup", "post"]
    payment_method: Literal["online", "transfer"]
    address: str | None = Field(default=None, max_length=300)
    comment: str | None = Field(default=None, max_length=500)
    items: list[OrderItemCreate] = Field(min_length=1, max_length=30)

    @field_validator("customer_name", "city")
    @classmethod
    def strip_text(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Слишком короткое значение")
        return value

    @field_validator("phone")
    @classmethod
    def check_phone(cls, value: str) -> str:
        return clean_phone(value)

    @field_validator("address", "comment")
    @classmethod
    def blank_to_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def address_required_for_delivery(self):
        if self.delivery_method in ("courier", "post") and not self.address:
            raise ValueError("Укажите адрес доставки")
        return self

    @model_validator(mode="after")
    def merge_duplicate_items(self):
        # Один и тот же товар того же размера, пришедший двумя строками, объединяем.
        merged: dict[tuple[int, str | None], int] = {}
        for item in self.items:
            key = (item.product_id, item.size.casefold() if item.size else None)
            merged[key] = merged.get(key, 0) + item.quantity
        if any(q > 50 for q in merged.values()):
            raise ValueError("Не более 50 штук одного товара")

        first_size: dict[tuple[int, str | None], str | None] = {}
        for item in self.items:
            key = (item.product_id, item.size.casefold() if item.size else None)
            first_size.setdefault(key, item.size)

        self.items = [
            OrderItemCreate(product_id=key[0], quantity=qty, size=first_size[key])
            for key, qty in merged.items()
        ]
        return self


class BotOrderItem(BaseModel):
    article: str = Field(min_length=1, max_length=80)
    size: str | None = Field(default=None, max_length=30)
    quantity: int = Field(ge=1, le=99)


class BotDelivery(BaseModel):
    """Данные доставки, которые бот спрашивает перед оплатой."""

    phone: str = Field(max_length=40)
    city: str = Field(min_length=2, max_length=100)
    delivery_method: Literal["courier", "pickup", "post"]
    address: str | None = Field(default=None, max_length=300)

    @field_validator("phone")
    @classmethod
    def check_phone(cls, value: str) -> str:
        return clean_phone(value)

    @model_validator(mode="after")
    def address_required(self):
        if self.delivery_method != "pickup" and not (self.address or "").strip():
            raise ValueError("Укажите адрес доставки")
        return self


class BotOrderCreate(BaseModel):
    """Заказ из чат-бота (ВК или Telegram): покупатель, чек и список позиций."""

    platform: Literal["vk", "telegram"]
    user_id: int
    user_name: str = Field(min_length=1, max_length=120)
    username: str | None = Field(default=None, max_length=80)
    payment_proof: str | None = Field(default=None, max_length=300)
    # Пусто, если заказ начат в боте до появления этого шага
    delivery: BotDelivery | None = None
    items: list[BotOrderItem] = Field(min_length=1, max_length=50)


def clean_tracking(value: str | None) -> str | None:
    return (value or "").strip() or None


class TrackingUpdate(BaseModel):
    tracking_number: str | None = Field(default=None, max_length=100)

    @field_validator("tracking_number")
    @classmethod
    def clean(cls, value: str | None) -> str | None:
        return clean_tracking(value)


class OrderStatusUpdate(BaseModel):
    status: OrderStatus
    # Трек-номер можно указать сразу при отправке
    tracking_number: str | None = Field(default=None, max_length=100)

    @field_validator("tracking_number")
    @classmethod
    def clean(cls, value: str | None) -> str | None:
        return clean_tracking(value)


class BotOrderStatusUpdate(BaseModel):
    """Смена статуса из Telegram-бота: нужен Telegram ID администратора."""

    status: OrderStatus
    actor_telegram_id: int


class OrderItemOut(BaseModel):
    product_id: int
    product_name: str
    size: str | None = None
    unit_price: Decimal
    quantity: int
    line_total: Decimal

    model_config = ConfigDict(from_attributes=True)


class OrderOut(BaseModel):
    id: int

    # Источник заказа
    source: str = "web_admin"
    external_order_id: str | None = None

    customer_name: str
    phone: str
    city: str
    address: str | None = None
    comment: str | None = None

    telegram_user_id: int | None = None
    telegram_username: str | None = None
    vk_user_id: int | None = None
    payment_proof: str | None = None
    tracking_number: str | None = None

    delivery_method: str
    payment_method: str

    status: str
    total_amount: Decimal
    currency: str

    created_at: datetime | None = None

    items: list[OrderItemOut]

    model_config = ConfigDict(from_attributes=True)


class CustomerOut(BaseModel):
    """Покупатель, собранный из его заказов."""

    key: str
    name: str
    phone: str
    telegram_user_id: int | None = None
    telegram_username: str | None = None
    vk_user_id: int | None = None
    orders_count: int
    total_spent: Decimal
    last_order_id: int
    last_order_at: datetime | None = None


class OrderStats(BaseModel):
    total_orders: int
    by_status: dict[str, int]
    revenue: Decimal
    pending_count: int
