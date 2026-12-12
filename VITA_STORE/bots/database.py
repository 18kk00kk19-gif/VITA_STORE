"""Слой данных ВК-бота.

Раньше бот хранил товары и заказы в собственной SQLite-базе. Теперь они живут в бэкенде
VITA STORE (единый каталог и единые заказы для ВК, Telegram и Mini App), а здесь остались
только корзины и состояние диалога (local_store.py).

Модуль сохраняет прежние имена и формы данных, поэтому логика бота почти не изменилась.
"""

import re

import delivery
import shop_client as shop
from local_store import (  # noqa: F401  (используются в main.py)
    add_to_cart, clear_cart, get_cart, init_db, load_all_states, remove_cart_item, save_state,
    update_cart_quantity, update_cart_size,
)
from shop_client import STATUS_DELIVERED, STATUS_PROCESSING, ShopError  # noqa: F401


def is_real_article(article):
    """True, если это настоящий артикул. Служебные ключи («vk123» — товар без артикула,
    «id45» — товар без артикула и без ВК) покупателю не показываются."""
    return bool(article) and not re.fullmatch(r'(vk|id)\d+', str(article))


# ---------------------------------------------------------------- каталог

def get_product(article):
    """Возвращает (name, price, has_size) по артикулу, либо None."""
    product = shop.get_product(article)
    if not product:
        return None
    return product['name'], product['price'], 1 if product['sizes'] else 0


def get_product_by_vk_id(vk_id):
    """Возвращает (article, name, price, has_size) по id товара в VK Market, либо None."""
    product = shop.get_product_by_vk_id(vk_id)
    if not product:
        return None
    return product['article'], product['name'], product['price'], 1 if product['sizes'] else 0


def get_product_sizes(article):
    """Список доступных размеров товара ([] — если не заданы)."""
    product = shop.get_product(article)
    return list(product['sizes']) if product else []


def get_all_products():
    """Весь каталог для экспорта: [(article, name, price, has_size, [sizes], vk_id), ...]."""
    return [
        (p['article'], p['name'], p['price'], 1 if p['sizes'] else 0, list(p['sizes']), p.get('vk_id'))
        for p in shop.list_products(force=True)
    ]


def upsert_market_items(records):
    """Каталог ведётся в админ-панели и сам попадает в VK Market; бот его больше не синхронизирует."""
    return 0, 0, 0


# ---------------------------------------------------------------- заказы

def checkout_cart(user_id, user_name, payment_photo):
    """Превращает корзину в заказ в бэкенде и очищает её. Возвращает order_id или None, если
    корзина пуста. Если товар больше недоступен — бросает ShopError с понятным текстом."""
    items = get_cart(user_id)
    if not items:
        return None

    order = shop.create_order('vk', user_id, user_name, None, payment_photo, items,
                              delivery.load(user_id, 'vk'))
    clear_cart(user_id)
    return order['id']


def cart_stock_problem(user_id):
    """Текст, если товара на складе меньше, чем в корзине, иначе None."""
    lines = [(shop.get_product(article), quantity) for article, _, quantity in get_cart(user_id)]
    if any(product is None for product, _ in lines):
        return 'В корзине есть товар, который закончился или больше не продаётся. Удалите его и повторите.'
    return delivery.stock_problem(lines)


def get_my_orders_text(user_id):
    return delivery.orders_text(shop.my_orders('vk', user_id))


def get_order_delivery(order_id):
    """Доставка и телефон для сообщения администратору ('' — у старых заказов)."""
    order = shop.get_order(order_id)
    return delivery.summary(order) if order and order['delivery_method'] in delivery.METHODS else ''


def get_order(order_id):
    """Словарь {'id','user_id','status','user_name','payment_photo','platform'} или None."""
    order = shop.get_order(order_id)
    if not order:
        return None
    return {k: order[k] for k in ('id', 'user_id', 'status', 'user_name', 'payment_photo', 'platform')}


def get_order_items(order_id):
    """[{'name', 'article', 'size', 'quantity', 'price'}, ...]."""
    order = shop.get_order(order_id)
    return order['items'] if order else []


def get_order_total(order_id):
    """Итоговая сумма заказа по ценам, зафиксированным при оформлении."""
    order = shop.get_order(order_id)
    return order['total'] if order else 0


def set_status(order_id, status, notify=True):
    """Меняет статус заказа. Возвращает True, если заказ найден.
    notify=False — покупателя уведомляет сам бот (покупатели ВК)."""
    return shop.set_status(order_id, status, notify=notify)


def get_processing_orders(limit=30):
    """Заказы в обработке (старые первыми): [(id, user_name), ...]."""
    orders = shop.list_orders('active', limit)
    return [
        (o['id'], f"{o['user_name']}" + (' [Telegram]' if o['platform'] == 'tg' else ''))
        for o in orders[:limit]
    ]


def get_orders_for_export():
    """Все заказы (новые сверху): [{'id','user_id','user_name','status','payment_photo',
    'items','total','platform','username'}, ...]."""
    return shop.list_orders('all', 2000)
