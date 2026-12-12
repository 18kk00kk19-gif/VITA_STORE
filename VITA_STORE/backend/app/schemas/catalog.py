
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_SIZES = 40
MAX_SIZE_LENGTH = 20


def clean_sizes(value):
    """Список размеров: без пустых и повторов, каждый не длиннее 20 символов."""
    if value is None:
        return None

    if not isinstance(value, (list, tuple)):
        raise ValueError("Размеры должны быть списком")

    result: list[str] = []
    for raw in value:
        item = str(raw).strip()
        if not item:
            continue
        if len(item) > MAX_SIZE_LENGTH:
            raise ValueError(f"Размер «{item[:10]}…» длиннее {MAX_SIZE_LENGTH} символов")
        if item.casefold() not in {x.casefold() for x in result}:
            result.append(item)

    if len(result) > MAX_SIZES:
        raise ValueError(f"Не более {MAX_SIZES} размеров")

    return result


class CategoryOut(BaseModel):
    id: int
    name: str
    slug: str
    description: str | None = None
    is_active: bool = True

    model_config = ConfigDict(from_attributes=True)


class BrandOut(BaseModel):
    id: int
    name: str
    country: str | None = None
    website: str | None = None
    is_active: bool = True

    model_config = ConfigDict(from_attributes=True)


class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    slug: str = Field(min_length=1, max_length=200)
    sku: str | None = Field(default=None, max_length=80)
    description: str | None = None
    price: Decimal = Field(
        ge=0,
        max_digits=10,
        decimal_places=2,
    )
    currency: str = Field(default="RUB", min_length=3, max_length=3)
    image_url: str | None = Field(default=None, max_length=500)
    category_id: int | None = None
    brand_id: int | None = None
    sizes: list[str] | None = None
    stock: int | None = Field(default=None, ge=0, le=1_000_000)

    @field_validator("sizes")
    @classmethod
    def check_sizes(cls, value):
        return clean_sizes(value)


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=180)
    slug: str | None = Field(default=None, min_length=1, max_length=200)
    sku: str | None = Field(default=None, max_length=80)
    description: str | None = None
    price: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=10,
        decimal_places=2,
    )
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    image_url: str | None = Field(default=None, max_length=500)
    category_id: int | None = None
    brand_id: int | None = None
    is_active: bool | None = None
    documents_verified: bool | None = None
    sizes: list[str] | None = None
    stock: int | None = Field(default=None, ge=0, le=1_000_000)

    @field_validator("sizes")
    @classmethod
    def check_sizes(cls, value):
        return clean_sizes(value)


class ProductOut(BaseModel):
    id: int
    name: str
    slug: str
    sku: str | None = None
    description: str | None = None
    price: Decimal
    currency: str
    image_url: str | None = None
    category_id: int | None = None
    brand_id: int | None = None
    is_active: bool = False
    documents_verified: bool = False
    sizes: list[str] = Field(default_factory=list)
    stock: int | None = None

    model_config = ConfigDict(from_attributes=True)

    @field_validator("sizes", mode="before")
    @classmethod
    def sizes_none_to_list(cls, value):
        return value or []


class ProductAdminOut(ProductOut):
    """Товар для админ-панели: добавлено состояние синхронизации с ВК Маркетом."""

    vk_id: int | None = None
    vk_status: str = "off"
    vk_error: str | None = None


class ImportRowError(BaseModel):
    row: int
    message: str


class ProductImportOut(BaseModel):
    created: int
    updated: int
    unchanged: int
    new_categories: list[str]
    new_brands: list[str]
    errors: list[ImportRowError]

    model_config = ConfigDict(from_attributes=True)


class ProductBulkAction(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=2000)
    action: Literal["publish", "hide"]


class ProductBulkOut(BaseModel):
    changed: int
