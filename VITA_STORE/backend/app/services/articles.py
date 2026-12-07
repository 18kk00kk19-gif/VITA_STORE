"""Артикулы товаров для чат-ботов.

Боты ссылаются на товар по «артикулу»: это SKU, а если его нет — служебный ключ:
vk<id товара в ВК Маркете> или id<номер товара в системе>.
"""

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Product

HIDDEN_ARTICLE = re.compile(r"^(vk|id)(\d+)$")


def bot_article(product: Product) -> str:
    if product.sku:
        return product.sku

    if product.vk_id:
        return f"vk{product.vk_id}"

    return f"id{product.id}"


def find_by_article(db: Session, article: str, published_only: bool = True) -> Product | None:
    article = article.strip()

    statement = select(Product)

    if published_only:
        statement = statement.where(
            Product.is_active.is_(True), Product.documents_verified.is_(True)
        )

    # Реальный SKU имеет приоритет над служебным ключом.
    product = db.scalar(statement.where(func.lower(Product.sku) == article.lower()))

    if product is not None:
        return product

    match = HIDDEN_ARTICLE.match(article.lower())

    if not match:
        return None

    kind, number = match.group(1), int(match.group(2))
    column = Product.vk_id if kind == "vk" else Product.id

    return db.scalar(statement.where(column == number, Product.sku.is_(None)))
