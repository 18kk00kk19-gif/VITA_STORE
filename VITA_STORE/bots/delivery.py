"""Данные доставки и тексты о заказах. Общий файл для ВК- и Telegram-бота."""

import re

import local_store as store

METHODS = {'courier': 'Курьер', 'pickup': 'Самовывоз', 'post': 'Почта'}

ASK_METHOD = 'Как доставить заказ?'
ASK_PHONE = 'Напишите номер телефона, например +7 900 123-45-67.'
ASK_CITY = 'Напишите город.'
ASK_ADDRESS = 'Напишите адрес доставки: улица, дом, квартира. Для почты добавьте индекс.'

STATUS_LABELS = {
    'pending': 'Новый', 'confirmed': 'Подтверждён', 'shipped': 'Отправлен',
    'delivered': 'Доставлен', 'cancelled': 'Отменён',
}


def check(field, text):
    """Возвращает (значение, None) или (None, текст ошибки)."""
    text = ' '.join((text or '').split())
    if field == 'phone':
        if len(text) > 40 or not re.fullmatch(r'[0-9+()\-\s]+', text) or len(re.sub(r'\D', '', text)) < 10:
            return None, 'Номер не подходит: нужно не менее 10 цифр, без букв.'
    elif field == 'city':
        if not 2 <= len(text) <= 100:
            return None, 'Название города: от 2 до 100 символов.'
    elif field == 'address':
        if not 5 <= len(text) <= 300:
            return None, 'Адрес: от 5 до 300 символов.'
    return text, None


def next_step(draft):
    """Чего ещё не хватает: 'delivery_method', 'phone', 'city', 'address' или None."""
    fields = ['delivery_method', 'phone', 'city']
    if draft.get('delivery_method') != 'pickup':
        fields.append('address')
    return next((field for field in fields if not draft.get(field)), None)


def question(field):
    return {'delivery_method': ASK_METHOD, 'phone': ASK_PHONE, 'city': ASK_CITY, 'address': ASK_ADDRESS}[field]


def summary(profile):
    place = profile['city'] + (f", {profile['address']}" if profile.get('address') else '')
    return f"Доставка: {METHODS[profile['delivery_method']]}, {place}\nТелефон: {profile['phone']}"


def load(user_id, platform):
    """Сохранённые данные покупателя или None, если их нет или они неполные."""
    profile = store.load_profile(user_id, platform)
    return profile if profile and next_step(profile) is None else None


def save(user_id, platform, draft):
    profile = {key: draft.get(key) for key in ('delivery_method', 'phone', 'city', 'address')}
    if profile['delivery_method'] == 'pickup':
        profile['address'] = None
    store.save_profile(user_id, platform, profile)
    return profile


def stock_problem(lines):
    """lines: [(товар, количество)]. Текст, если товара меньше, чем в корзине, иначе None.

    Проверяем до оплаты: после неё заказ уже не отклонить.
    """
    needed = {}
    for product, quantity in lines:
        needed.setdefault(product['id'], [product, 0])[1] += quantity
    for product, quantity in needed.values():
        left = product.get('stock')
        if left is not None and quantity > left:
            return f"Товара «{product['name']}» осталось {max(left, 0)} шт., а в корзине {quantity}. Измените корзину."
    return None


def orders_text(orders):
    if not orders:
        return 'Заказов пока нет.'
    blocks = []
    for order in orders:
        lines = [f"Заказ №{order['id']}: {STATUS_LABELS.get(order['raw_status'], order['raw_status'])}"]
        for item in order['items'][:10]:
            size = f" / {item['size']}" if item['size'] != '-' else ''
            lines.append(f"• {item['name']}{size} — {item['quantity']} шт.")
        if len(order['items']) > 10:
            lines.append(f"• и ещё позиций: {len(order['items']) - 10}")
        lines.append(f"Сумма: {order['total']} ₽")
        if order.get('tracking_number'):
            lines.append(f"Трек-номер: {order['tracking_number']}")
        blocks.append('\n'.join(lines))
    text = 'Последние заказы:\n\n' + '\n\n'.join(blocks)
    return text if len(text) <= 4000 else text[:3990] + '…'
