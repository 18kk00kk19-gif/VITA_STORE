
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Category
from app.schemas.catalog import CategoryOut
from app.core.dependencies import require_admin


router = APIRouter(prefix="/categories", tags=["Catalog"])


# Схемы создания и редактирования категории

class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=1, max_length=140)
    description: str | None = None


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: str | None = Field(default=None, min_length=1, max_length=140)
    description: str | None = None
    is_active: bool | None = None


# Публичный список активных категорий

@router.get("", response_model=list[CategoryOut])
def list_categories(db: Session = Depends(get_db)):
    return db.scalars(
        select(Category)
        .where(Category.is_active.is_(True))
        .order_by(Category.name)
    ).all()


# Полный список категорий для админки

@router.get(
    "/admin/all",
    response_model=list[CategoryOut],
    dependencies=[Depends(require_admin)],
)
def list_all_categories(db: Session = Depends(get_db)):
    return db.scalars(
        select(Category).order_by(Category.name)
    ).all()


# Создание категории

@router.post(
    "",
    response_model=CategoryOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def create_category(
    data: CategoryCreate,
    db: Session = Depends(get_db),
):
    category = Category(
        name=data.name.strip(),
        slug=data.slug.strip(),
        description=data.description,
        is_active=True,
    )

    db.add(category)

    try:
        db.commit()
        db.refresh(category)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Категория с таким названием или slug уже существует",
        )

    return category


# Редактирование категории

@router.put(
    "/{category_id}",
    response_model=CategoryOut,
    dependencies=[Depends(require_admin)],
)
def update_category(
    category_id: int,
    data: CategoryUpdate,
    db: Session = Depends(get_db),
):
    category = db.get(Category, category_id)

    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Категория не найдена",
        )

    update_data = data.model_dump(exclude_unset=True)

    for field in ("name", "slug"):
        if field in update_data:
            value = update_data[field]

            if value is None or not value.strip():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Поле {field} не может быть пустым",
                )

            update_data[field] = value.strip()

    for field, value in update_data.items():
        setattr(category, field, value)

    try:
        db.commit()
        db.refresh(category)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Категория с таким названием или slug уже существует",
        )

    return category


# Деактивация категории

@router.delete(
    "/{category_id}",
    dependencies=[Depends(require_admin)],
)
def deactivate_category(
    category_id: int,
    db: Session = Depends(get_db),
):
    category = db.get(Category, category_id)

    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Категория не найдена",
        )

    category.is_active = False
    db.commit()

    return {
        "status": "ok",
        "message": "Категория деактивирована",
        "category_id": category.id,
    }
