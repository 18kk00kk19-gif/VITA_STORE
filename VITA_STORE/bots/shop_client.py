"""Клиент API бэкенда VITA STORE для чат-ботов (ВК и Telegram).

Каталог и заказы живут в бэкенде, поэтому ВК, Telegram-бот, Mini App и админ-панель
всегда видят одни и те же данные. Здесь — запросы к бэкенду и приведение ответов
к удобному для ботов виду.
"""

import hashlib
import json
import os
import threading
import time
from decimal import Decimal

import requests

BACKEND_URL = os.environ.get('BACKEND_URL', 'http://backend:8000/api/v1').rstrip('/')
BOT_API_KEY = os.environ.get('TELEGRAM_BOT_API_KEY', '')

CACHE_TTL = 20   # секунд: как долго бот помнит каталог, чтобы не спрашивать бэкенд на каждое нажатие

STATUS_PROCESSING = 'В обработке'
STATUS_DELIVERED = 'Доставлен'
STATUS_CANCELLED = 'Отменён'


class ShopError(Exception):
    """Ошибка, текст которой можно показать покупателю."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


_session = requests.Session()
_lock = threading.Lock()
_cache = {'at': 0.0, 'items': [], 'index': {}}


def _request(method, path, *, params=None, body=None, headers=None, timeout=15):
    all_headers = {'X-Telegram-Bot-Key': BOT_API_KEY, **(headers or {})}

    try:
        response = _session.request(
            method, BACKEND_URL + path, params=params, json=body,
            headers=all_headers, timeout=timeout)
    except requests.RequestException:
        raise ShopError('Магазин временно недоступен. Попробуйте ещё раз через минуту.') from None

    if response.status_code >= 400:
        detail = None
        try:
            detail = response.json().get('detail')
        except (ValueError, AttributeError):
            pass
        if isinstance(detail, list):   # ошибки проверки данных
            detail = '; '.join(str(i.get('msg', '')).replace('Value error, ', '') for i in detail)
        if response.status_code in (401, 503):
            detail = 'Бот не авторизован в магазине (проверьте TELEGRAM_BOT_API_KEY).'
        raise ShopError(str(detail or f'Ошибка магазина ({response.status_code})'),
                        status=response.status_code)

    return response.json()


def money(value):
    """Decimal/строка из API -> int, если сумма целая, иначе float."""
    number = Decimal(str(value))
    return int(number) if number == number.to_integral_value() else float(number)


# ------------------------------------------------------------------ каталог

def list_products(force=False):
    """Опубликованные товары: [{'id','article','name','price','description','sizes','image_url','vk_id'}]."""
    with _lock:
        fresh = _cache['items'] and time.time() - _cache['at'] < CACHE_TTL
        if fresh and not force:
            return _cache['items']

    try:
        items = _request('GET', '/bot/products', params={'limit': 1000})
    except ShopError:
        # Бэкенд недоступен: пока не истекло много времени, показываем прошлую версию каталога.
        if _cache['items']:
            return _cache['items']
        raise

    for item in items:
        item['price'] = money(item['price'])

    with _lock:
        _cache['items'] = items
        _cache['index'] = {i['article'].lower(): i for i in items}
        _cache['at'] = time.time()

    return items


def get_product(article):
    """Товар по артикулу или None."""
    key = str(article).strip().lower()
    list_products()

    product = _cache['index'].get(key)
    if product:
        return product

    try:
        item = _request('GET', '/bot/product', params={'article': article})
    except ShopError as e:
        if e.status == 404:
            return None
        raise

    item['price'] = money(item['price'])
    return item


def get_product_by_vk_id(vk_id):
    """Товар по id из ВК Маркета (покупатель прислал карточку) или None."""
    try:
        item = _request('GET', '/bot/product-by-vk-id', params={'vk_id': vk_id})
    except ShopError as e:
        if e.status == 404:
            return None
        raise

    item['price'] = money(item['price'])
    return item


# ------------------------------------------------------------------ заказы

def order_view(order):
    """Заказ из API -> словарь в формате, привычном ботам."""
    platform = 'vk' if order.get('vk_user_id') else 'tg'
    raw = order['status']

    if raw == 'delivered':
        status = STATUS_DELIVERED
    elif raw == 'cancelled':
        status = STATUS_CANCELLED
    else:
        status = STATUS_PROCESSING

    return {
        'id': order['id'],
        'platform': platform,
        'user_id': order.get('vk_user_id') or order.get('telegram_user_id'),
        'user_name': order.get('customer_name'),
        'username': order.get('telegram_username'),
        'status': status,
        'raw_status': raw,
        'payment_photo': order.get('payment_proof'),
        'total': money(order['total_amount']),
        'source': order.get('source'),
        'tracking_number': order.get('tracking_number'),
        'phone': order.get('phone'),
        'city': order.get('city'),
        'address': order.get('address'),
        'delivery_method': order.get('delivery_method'),
        'items': [
            {
                'name': item['product_name'],
                'article': str(item['product_id']),
                'size': item.get('size') or '-',
                'quantity': item['quantity'],
                'price': money(item['unit_price']),
            }
            for item in order.get('items', [])
        ],
    }


def create_order(platform, user_id, user_name, username, payment_proof, items, delivery=None):
    """items: [(article, size, quantity)]. Возвращает заказ в формате order_view.

    Ключ идемпотентности зависит от состава корзины и чека: повторная отправка того же чека
    не создаст второй заказ.
    """
    payload_items = [
        {'article': a, 'size': (None if not s or s == '-' else s), 'quantity': q}
        for a, s, q in items
    ]
    fingerprint = json.dumps([platform, user_id, payload_items, payment_proof],
                             sort_keys=True, ensure_ascii=False)
    key = hashlib.sha256(fingerprint.encode('utf-8')).hexdigest()[:48]

    order = _request('POST', '/bot/orders', headers={'X-Idempotency-Key': key}, body={
        'platform': platform,
        'user_id': user_id,
        'user_name': (user_name or f'Пользователь {user_id}')[:120],
        'username': username,
        'payment_proof': payment_proof,
        'delivery': delivery,
        'items': payload_items,
    })
    return order_view(order)


def get_order(order_id):
    try:
        return order_view(_request('GET', f'/bot/orders/{order_id}'))
    except ShopError as e:
        if e.status == 404:
            return None
        raise


def my_orders(platform, user_id, limit=5):
    """Последние заказы покупателя. platform: 'vk' или 'telegram'."""
    return [order_view(o) for o in _request(
        'GET', '/bot/orders/my', params={'platform': platform, 'user_id': user_id, 'limit': limit})]


_payment = {'at': 0.0, 'text': ''}


def payment_text():
    """Реквизиты из админ-панели или пустая строка, если их там не заполнили."""
    if time.time() - _payment['at'] > CACHE_TTL:
        try:
            _payment['text'] = _request('GET', '/bot/payment').get('text') or ''
            _payment['at'] = time.time()
        except ShopError:
            # Показать устаревшие реквизиты опаснее, чем попросить повторить.
            raise ShopError('Не удалось получить реквизиты. Попробуйте ещё раз через минуту.') from None
    return _payment['text']


def list_orders(scope='active', limit=200):
    return [order_view(o) for o in _request('GET', '/bot/orders', params={'scope': scope, 'limit': limit})]


def set_status(order_id, status, notify=True):
    """status: 'Доставлен' / 'В обработке' / 'Отменён' или значение API. Возвращает True, если заказ найден."""
    mapping = {STATUS_DELIVERED: 'delivered', STATUS_PROCESSING: 'pending', STATUS_CANCELLED: 'cancelled'}
    try:
        _request('POST', f'/bot/orders/{order_id}/status',
                 params={'notify': 'true' if notify else 'false'},
                 body={'status': mapping.get(status, status)})
    except ShopError as e:
        if e.status == 404:
            return False
        raise
    return True
