"""Проверка ботов целиком: покупатель проходит путь от корзины до заказа.

Бэкенд настоящий (на временной SQLite), а Telegram и ВК подменены: наружу ничего не уходит.
Нужны зависимости backend и bots. Запуск из папки проекта: python bots/tests/smoke_test.py
"""

import asyncio
import datetime
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BOTS = os.path.dirname(HERE)
BACKEND = os.path.join(os.path.dirname(BOTS), 'backend')
TMP = tempfile.mkdtemp(prefix='vita_bots_')
BOT_KEY = 'b' * 40

os.environ.update({
    'DATABASE_URL': 'sqlite:///' + os.path.join(TMP, 'shop.db').replace('\\', '/'),
    'APP_ENV': 'development', 'JWT_SECRET_KEY': 'j' * 48,
    'TELEGRAM_BOT_API_KEY': BOT_KEY, 'TELEGRAM_BOT_TOKEN': '123456:TEST_ONLY',
    'TELEGRAM_ADMIN_CHAT_IDS': '999', 'UPLOADS_DIR': os.path.join(TMP, 'uploads'),
    'BOTS_DATA_DIR': TMP, 'DATA_DIR': TMP, 'LOCAL_DB_PATH': os.path.join(TMP, 'bots.sqlite'),
    'GROUP_TOKEN': 'test', 'VK_GROUP_ID': '1', 'VK_ADMIN_ID': '555', 'MINI_APP_URL': '', 'VK_ENABLED': 'false',
    'TG_PROXY_URL': '',
})
sys.path[:0] = [BOTS, BACKEND]
os.chdir(BACKEND)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

command.upgrade(Config('alembic.ini'), 'head')

from fastapi.testclient import TestClient  # noqa: E402

from app.core import notify  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Order, Product, ShopSetting  # noqa: E402

notify._call = lambda *args, **kwargs: None
notify.send_vk_message = lambda *args, **kwargs: None

import local_store as store  # noqa: E402
import shop_client as shop  # noqa: E402

api = TestClient(app)


class Backend:
    """Запросы ботов идут в приложение напрямую, без сети."""

    def request(self, method, url, timeout=None, **kwargs):
        return api.request(method, url.replace('http://backend:8000', ''), **kwargs)


shop._session = Backend()
store.init_db()
failed = []


def check(name, ok, info=''):
    print(f"  {'ok  ' if ok else 'FAIL'}  {name} {'' if ok else info}")
    if not ok:
        failed.append(name)


def last_order():
    with SessionLocal() as db:
        order = db.query(Order).order_by(Order.id.desc()).first()
        return {k: getattr(order, k) for k in ('id', 'phone', 'city', 'address', 'delivery_method', 'payment_proof')}


def set_stock(value):
    with SessionLocal() as db:
        db.query(Product).update({'stock': value})
        db.commit()
    shop._cache['at'] = 0


with SessionLocal() as db:
    db.add(Product(name='Витамин C', slug='c', sku='C-1', price=500, is_active=True, documents_verified=True, stock=5))
    db.commit()


# ---------------------------------------------------------------- Telegram

async def telegram():
    from aiogram import Bot
    from aiogram.client.session.base import BaseSession
    from aiogram.methods import AnswerCallbackQuery, DeleteMessage, EditMessageText
    from aiogram.types import CallbackQuery, Chat, Message, PhotoSize, Update, User

    import tg_bot

    screens = []
    chat, user = Chat(id=42, type='private'), User(id=42, is_bot=False, first_name='Анна')
    now = datetime.datetime.now()
    counter = iter(range(1, 10_000))

    class FakeTelegram(BaseSession):
        async def close(self):
            pass

        async def stream_content(self, *args, **kwargs):
            yield b''

        async def make_request(self, bot, method, timeout=None):
            if isinstance(method, (AnswerCallbackQuery, DeleteMessage)):
                return True
            text = getattr(method, 'text', None) or getattr(method, 'caption', None) or ''
            markup = getattr(method, 'reply_markup', None)
            buttons = [b.callback_data for row in markup.inline_keyboard for b in row] if markup else []
            screens.append((text, buttons))
            return Message(message_id=getattr(method, 'message_id', None) or next(counter), date=now, chat=chat,
                           text=text).as_(bot)

    bot = Bot('123456:TEST_ONLY', session=FakeTelegram())

    async def say(text=None, photo=None):
        message = Message(message_id=next(counter), date=now, chat=chat, from_user=user, text=text, photo=photo)
        await tg_bot.dp.feed_update(bot, Update(update_id=next(counter), message=message))
        return screens[-1]

    async def press(data):
        message = Message(message_id=next(counter), date=now, chat=chat, text='экран')
        query = CallbackQuery(id='1', from_user=user, chat_instance='1', data=data, message=message)
        await tg_bot.dp.feed_update(bot, Update(update_id=next(counter), callback_query=query))
        return screens[-1]

    print('Telegram-бот')
    text, buttons = await say('/start')
    check('в меню есть «Мои заказы»', 'my' in buttons, buttons)
    check('заказов ещё нет', 'пока нет' in (await press('my'))[0])

    store.add_to_cart(42, 'C-1', '-', 6, 'tg')
    check('больше остатка оплатить нельзя', 'осталось 5' in (await press('pay'))[0], screens[-1])
    store.clear_cart(42, 'tg')
    store.add_to_cart(42, 'C-1', '-', 2, 'tg')

    check('старая кнопка оплаты сначала спросит доставку', 'Как доставить' in (await press('pm:req'))[0], screens[-1])
    check('спрашивает доставку', 'dl:post' in (await press('pay'))[1], screens[-1])
    check('спрашивает телефон', 'телефон' in (await press('dl:post'))[0])
    check('неверный телефон отклонён', 'не подходит' in (await say('abc'))[0])
    check('спрашивает город', 'город' in (await say('+7 900 111-22-33'))[0])
    check('спрашивает адрес', 'адрес' in (await say('Казань'))[0])
    text, buttons = await say('Ленина 1, кв. 2')
    check('показывает доставку и способы оплаты', 'Казань, Ленина 1, кв. 2' in text and 'pm:req' in buttons, text)
    check('реквизиты по умолчанию из кода', 'Т-Банк' in (await press('pm:req'))[0])
    with SessionLocal() as db:
        db.add(ShopSetting(key='payment_text', value='Карта из админки'))
        db.commit()
    shop._payment['at'] = 0
    check('реквизиты из админки', 'Карта из админки' in (await press('pm:req'))[0])
    await press('paid')
    photo = [PhotoSize(file_id='FILE', file_unique_id='u', width=10, height=10)]
    await say(photo=photo)
    order = last_order()
    check('заказ с телефоном и адресом', order == {
        'id': order['id'], 'phone': '+7 900 111-22-33', 'city': 'Казань', 'address': 'Ленина 1, кв. 2',
        'delivery_method': 'post', 'payment_proof': 'photo:FILE'}, order)

    with SessionLocal() as db:
        saved = db.get(Order, order['id'])
        saved.status, saved.tracking_number = 'shipped', 'RA123'
        db.commit()
    text = (await say('/orders'))[0]
    check('«Мои заказы»: статус и трек-номер', 'Отправлен' in text and 'RA123' in text, text)

    store.add_to_cart(42, 'C-1', '-', 1, 'tg')
    text, buttons = await press('pay')
    check('второй раз адрес уже известен', 'Казань' in text and 'dl:new' in buttons, text)
    await press('dl:new')
    await press('dl:pickup')
    await say('89001112233')
    text, buttons = await say('Москва')
    check('для самовывоза адрес не нужен', 'Самовывоз, Москва' in text and 'pm:req' in buttons, text)

    path = os.path.join(TMP, 'orders.xlsx')
    check('выгрузка заказов', tg_bot.build_orders_excel(path, shop.list_orders('all')) == 1)


# ---------------------------------------------------------------- ВК

def vk():
    import vk_api
    import vk_api.bot_longpoll

    vk_api.bot_longpoll.VkBotLongPoll.update_longpoll_server = lambda *args, **kwargs: None
    vk_api.VkApi.method = lambda self, name, *args, **kwargs: [{'first_name': 'Иван', 'last_name': 'Тест'}]

    import main

    sent = []
    main.write_massage = lambda user, text, keyboard=None, attachment=None: sent.append((user, text, keyboard))

    def say(text='', attachments=None):
        before = len(sent)
        main.handle_message({'from_id': 77, 'text': text, 'attachments': attachments or []})
        return ' | '.join(text for _, text, _ in sent[before:])

    print('ВК-бот')
    set_stock(3)
    say('Начать')
    keyboard = sent[-1][2].get_keyboard()
    check('в меню есть «Мои заказы»', 'Мои заказы' in keyboard.encode().decode('unicode_escape', 'ignore') or 'Мои заказы' in keyboard)
    check('заказов ещё нет', 'пока нет' in say('Мои заказы'))
    store.add_to_cart(77, 'C-1', '-', 4)
    check('больше остатка оплатить нельзя', 'осталось 3' in say('Оплатить Заказ'))
    store.clear_cart(77)
    store.add_to_cart(77, 'C-1', '-', 1)
    check('спрашивает доставку', 'Как доставить' in say('Оплатить Заказ'))
    check('непонятный способ отклонён', 'кнопкой' in say('голубем'))
    check('спрашивает телефон', 'телефон' in say('Курьер'))
    check('неверный телефон отклонён', 'не подходит' in say('12'))
    say('+79005556677')
    say('Тверь')
    check('показывает доставку', 'Курьер, Тверь, Мира 5' in say('Мира 5'))
    check('реквизиты из админки', 'Карта из админки' in say('Оплатить по реквизитам'))
    say('Я оплатил(а)')
    done = say(attachments=[{'type': 'photo', 'photo': {'owner_id': 77, 'id': 1}}])
    order = last_order()
    check('заказ с телефоном и адресом', (order['phone'], order['city'], order['address'], order['delivery_method'])
          == ('+79005556677', 'Тверь', 'Мира 5', 'courier'), (order, done))
    check('админ видит адрес', any(user == 555 and 'Мира 5' in text for user, text, _ in sent))
    check('«Мои заказы»', f"№{order['id']}" in say('Мои заказы'))
    store.add_to_cart(77, 'C-1', '-', 1)
    say('Оплатить Заказ')
    check('доставку можно изменить', 'Как доставить' in say('Изменить доставку'))
    check('отмена сохраняет корзину', 'Корзина сохранена' in say('Отмена') and store.get_cart(77))


asyncio.run(telegram())
vk()
print(f"\nПРОВАЛЕНО: {', '.join(failed)}" if failed else '\nВсе проверки пройдены.')
sys.exit(bool(failed))
