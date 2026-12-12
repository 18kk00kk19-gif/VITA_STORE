"""Остатки товаров.

Product.stock = None — учёт выключен, товар продаётся без ограничений.
Заказ списывает остаток при создании, отмена возвращает его обратно.
"""

from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.models import OrderItem, Product


def in_stock():
    """Условие для запросов: товар есть в наличии или учёт для него выключен."""
    return or_(Product.stock.is_(None), Product.stock > 0)


def take(db: Session, items: list[OrderItem], allow_oversell: bool = False) -> None:
    """Списывает остаток под заказ. Фиксирует изменения вызывающий код (commit).

    allow_oversell — для заказов, уже оплаченных в чате с ботом: их нельзя отклонить,
    поэтому остаток может стать отрицательным, и администратор увидит перепродажу.
    """
    needed: dict[int, int] = defaultdict(int)
    for item in items:
        needed[item.product_id] += item.quantity

    tracked = set()

    # Одинаковый порядок блокировок: встречные заказы не заблокируют друг друга.
    for product_id, quantity in sorted(needed.items()):
        statement = update(Product).where(Product.id == product_id, Product.stock.is_not(None))
        if not allow_oversell:
            statement = statement.where(Product.stock >= quantity)

        # Проверка и списание одним запросом: последний товар не продастся дважды.
        taken = db.execute(
            statement.values(stock=Product.stock - quantity).execution_options(synchronize_session=False)
        ).rowcount

        if taken:
            tracked.add(product_id)
            continue

        name, left = db.execute(select(Product.name, Product.stock).where(Product.id == product_id)).one()
        if left is not None:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail=f"Товара «{name}» осталось {left} шт." if left > 0 else f"Товар «{name}» закончился",
            )

    for item in items:
        item.stock_taken = item.product_id in tracked


def give_back(db: Session, items: list[OrderItem]) -> None:
    """Возвращает на склад то, что списал заказ."""
    for item in sorted(items, key=lambda row: row.product_id):
        if not item.stock_taken:
            continue
        db.execute(
            update(Product)
            .where(Product.id == item.product_id, Product.stock.is_not(None))
            .values(stock=Product.stock + item.quantity)
            .execution_options(synchronize_session=False)
        )
        item.stock_taken = False
