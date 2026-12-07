
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Brand
from app.schemas.catalog import BrandOut
from app.core.dependencies import require_admin


router = APIRouter(prefix="/brands", tags=["Catalog"])


class BrandCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    country: str | None = Field(default=None, max_length=80)
    website: str | None = Field(default=None, max_length=255)


class BrandUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    country: str | None = Field(default=None, max_length=80)
    website: str | None = Field(default=None, max_length=255)
    is_active: bool | None = None


# Публичный список активных брендов

@router.get("", response_model=list[BrandOut])
def list_brands(db: Session = Depends(get_db)):
    return db.scalars(
        select(Brand)
        .where(Brand.is_active.is_(True))
        .order_by(Brand.name)
    ).all()


# Полный список для админки

@router.get(
    "/admin/all",
    response_model=list[BrandOut],
    dependencies=[Depends(require_admin)],
)
def list_all_brands(db: Session = Depends(get_db)):
    return db.scalars(
        select(Brand).order_by(Brand.name)
    ).all()


# Создание бренда

@router.post(
    "",
    response_model=BrandOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def create_brand(
    data: BrandCreate,
    db: Session = Depends(get_db),
):
    brand = Brand(
        name=data.name.strip(),
        country=data.country.strip() if data.country else None,
        website=data.website.strip() if data.website else None,
        is_active=True,
    )

    db.add(brand)

    try:
        db.commit()
        db.refresh(brand)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Бренд с таким названием уже существует",
        )

    return brand


# Редактирование бренда

@router.put(
    "/{brand_id}",
    response_model=BrandOut,
    dependencies=[Depends(require_admin)],
)
def update_brand(
    brand_id: int,
    data: BrandUpdate,
    db: Session = Depends(get_db),
):
    brand = db.get(Brand, brand_id)

    if brand is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Бренд не найден",
        )

    update_data = data.model_dump(exclude_unset=True)

    if "name" in update_data:
        if update_data["name"] is None or not update_data["name"].strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Название бренда не может быть пустым",
            )

        update_data["name"] = update_data["name"].strip()

    for field in ("country", "website"):
        if field in update_data and update_data[field] is not None:
            update_data[field] = update_data[field].strip() or None

    for field, value in update_data.items():
        setattr(brand, field, value)

    try:
        db.commit()
        db.refresh(brand)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Бренд с таким названием уже существует",
        )

    return brand


# Деактивация бренда

@router.delete(
    "/{brand_id}",
    dependencies=[Depends(require_admin)],
)
def deactivate_brand(
    brand_id: int,
    db: Session = Depends(get_db),
):
    brand = db.get(Brand, brand_id)

    if brand is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Бренд не найден",
        )

    brand.is_active = False
    db.commit()

    return {
        "status": "ok",
        "message": "Бренд деактивирован",
        "brand_id": brand.id,
    }
