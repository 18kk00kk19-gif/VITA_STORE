
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin
from app.db import get_db
from app.models import Product, Category, Brand
from app.schemas.catalog import (
    ProductAdminOut,
    ProductBulkAction,
    ProductBulkOut,
    ProductCreate,
    ProductImportOut,
    ProductOut,
    ProductUpdate,
)
from app.services import product_import, vk_market

router = APIRouter(prefix="/products", tags=["Catalog"])

# Изменения этих полей нужно отразить в ВК Маркете.
VK_RELEVANT_FIELDS = {
    "name", "description", "price", "image_url", "sizes", "sku", "is_active", "documents_verified",
}


def schedule_vk_sync(product: Product, db: Session, background: BackgroundTasks) -> None:
    """Отправляет товар в ВК Маркет (или убирает оттуда) в фоне, не задерживая ответ админу."""
    if not vk_market.can_push():
        return

    published = product.is_active and product.documents_verified

    # Черновик, которого нет в Маркете, синхронизировать не нужно.
    if not published and not product.vk_id:
        return

    product.vk_status = "pending"
    product.vk_error = None
    db.commit()
    db.refresh(product)

    background.add_task(vk_market.sync_product_to_vk, product.id)


def validate_references(
    db: Session,
    category_id: int | None,
    brand_id: int | None,
):
    if category_id is not None:
        category = db.get(Category, category_id)

        if category is None:
            raise HTTPException(
                status_code=400,
                detail="Указанная категория не существует",
            )

        if not category.is_active:
            raise HTTPException(
                status_code=400,
                detail="Нельзя использовать неактивную категорию",
            )

    if brand_id is not None:
        brand = db.get(Brand, brand_id)

        if brand is None:
            raise HTTPException(
                status_code=400,
                detail="Указанный бренд не существует",
            )

        if not brand.is_active:
            raise HTTPException(
                status_code=400,
                detail="Нельзя использовать неактивный бренд",
            )


@router.get("", response_model=list[ProductOut])
def list_products(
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
            or_(
                Product.name.ilike(pattern),
                Product.description.ilike(pattern),
            )
        )

    if category_id is not None:
        statement = statement.where(Product.category_id == category_id)

    if brand_id is not None:
        statement = statement.where(Product.brand_id == brand_id)

    return db.scalars(
        statement.order_by(Product.name).offset(offset).limit(limit)
    ).all()


@router.get("/admin/all", response_model=list[ProductAdminOut])
def admin_list_products(
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    return db.scalars(
        select(Product).order_by(Product.id.desc())
    ).all()


@router.get("/import/template", dependencies=[Depends(require_admin)])
def download_import_template():
    return Response(
        product_import.build_template(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="vita-store-products.xlsx"'},
    )


@router.get("/export", dependencies=[Depends(require_admin)])
def export_to_excel(db: Session = Depends(get_db)):
    """Каталог в том же формате, что и импорт: можно поправить в Excel и загрузить обратно."""
    return Response(
        product_import.export_products(db),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="vita-store-catalog.xlsx"'},
    )


@router.post("/bulk", response_model=ProductBulkOut, dependencies=[Depends(require_admin)])
def bulk_action(
    data: ProductBulkAction,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Публикует или скрывает сразу несколько товаров. Публикация подтверждает проверку документов."""
    publish = data.action == "publish"
    changed = []

    for product in db.scalars(select(Product).where(Product.id.in_(data.ids))).all():
        if publish and not (product.is_active and product.documents_verified):
            product.is_active = product.documents_verified = True
            changed.append(product)
        elif not publish and product.is_active:
            product.is_active = False
            changed.append(product)

    db.commit()

    for product in changed:
        schedule_vk_sync(product, db, background)

    return ProductBulkOut(changed=len(changed))


@router.post("/import", response_model=ProductImportOut, dependencies=[Depends(require_admin)])
def import_from_excel(
    file: UploadFile,
    background: BackgroundTasks,
    dry_run: bool = False,
    db: Session = Depends(get_db),
):
    """Импорт товаров из .xlsx. С dry_run=true только показывает, что изменится."""
    content = file.file.read(product_import.MAX_FILE_BYTES + 1)

    try:
        result = product_import.import_products(db, content, dry_run=dry_run)
    except product_import.ImportFileError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Каталог изменился во время импорта. Повторите загрузку",
        ) from None

    for product in result.changed_products:
        schedule_vk_sync(product, db, background)

    return result


@router.get("/{product_id}", response_model=ProductOut)
def get_product(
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
        raise HTTPException(
            status_code=404,
            detail="Товар не найден",
        )

    return product


@router.post(
    "",
    response_model=ProductAdminOut,
    status_code=status.HTTP_201_CREATED,
)
def create_product(
    product_data: ProductCreate,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    validate_references(
        db,
        product_data.category_id,
        product_data.brand_id,
    )

    values = product_data.model_dump()
    values["sizes"] = values.get("sizes") or None

    product = Product(
        **values,
        is_active=False,
        documents_verified=False,
    )

    db.add(product)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Товар с таким SKU или slug уже существует",
        )

    db.refresh(product)
    return product


@router.put("/{product_id}", response_model=ProductAdminOut)
def update_product(
    product_id: int,
    product_data: ProductUpdate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    product = db.get(Product, product_id)

    if product is None:
        raise HTTPException(
            status_code=404,
            detail="Товар не найден",
        )

    changes = product_data.model_dump(exclude_unset=True)

    category_id = changes.get("category_id", product.category_id)
    brand_id = changes.get("brand_id", product.brand_id)

    # Проверяем только новые значения: если прежнюю категорию отключили, товар всё равно можно править.
    validate_references(
        db,
        category_id if category_id != product.category_id else None,
        brand_id if brand_id != product.brand_id else None,
    )

    new_is_active = changes.get("is_active", product.is_active)
    new_documents_verified = changes.get(
        "documents_verified",
        product.documents_verified,
    )

    if new_is_active and not new_documents_verified:
        raise HTTPException(
            status_code=400,
            detail="Нельзя активировать товар без подтверждения документов",
        )

    if "sizes" in changes:
        changes["sizes"] = changes["sizes"] or None

    for field, value in changes.items():
        setattr(product, field, value)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="SKU или slug уже используется другим товаром",
        )

    db.refresh(product)

    if VK_RELEVANT_FIELDS & changes.keys():
        schedule_vk_sync(product, db, background)

    return product


@router.post("/{product_id}/vk-sync", response_model=ProductAdminOut)
def resync_product_with_vk(
    product_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    """Повторная отправка товара в ВК Маркет (например, после ошибки)."""
    product = db.get(Product, product_id)

    if product is None:
        raise HTTPException(status_code=404, detail="Товар не найден")

    if not vk_market.can_push():
        raise HTTPException(
            status_code=400,
            detail="ВК Маркет не настроен: проверьте "
            + ", ".join(vk_market.status_info()["missing"]),
        )

    if not (product.is_active and product.documents_verified):
        raise HTTPException(
            status_code=400,
            detail="В ВК Маркет отправляются только опубликованные товары",
        )

    schedule_vk_sync(product, db, background)
    return product


@router.delete("/{product_id}")
def deactivate_product(
    product_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    product = db.get(Product, product_id)

    if product is None:
        raise HTTPException(
            status_code=404,
            detail="Товар не найден",
        )

    product.is_active = False
    db.commit()
    db.refresh(product)

    # Товар, снятый с публикации, убираем и из ВК Маркета.
    schedule_vk_sync(product, db, background)

    return {
        "status": "ok",
        "message": "Товар деактивирован",
        "product_id": product_id,
    }
