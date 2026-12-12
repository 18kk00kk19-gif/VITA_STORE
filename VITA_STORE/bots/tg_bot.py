"""Telegram-бот магазина (отдельная витрина рядом с Mini App и ВК-ботом).

• Интерфейс без постоянной нижней клавиатуры: одно сообщение-экран с кнопками, которое
  редактируется на месте, поэтому чат не засоряется.
• Каталог и заказы берутся из бэкенда VITA STORE — те же, что в Mini App, ВК и админ-панели.
• Корзина хранится локально (local_store.py), оформление — по чеку об оплате, как в ВК.
• Администраторы получают кнопки управления заказом в уведомлении (его присылает бэкенд).
"""

import asyncio
import logging
import os
import re
import tempfile

from aiogram import Bot, Dispatcher, F
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BotCommand, BotCommandScopeChat, CallbackQuery, FSInputFile, InlineKeyboardButton,
    InlineKeyboardMarkup, MenuButtonWebApp, Message, WebAppInfo,
)
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

import delivery
import local_store as store
import shop_client as shop
from delivery import STATUS_LABELS
from payment import SBP_TEXT, requisites_text
from shop_client import STATUS_DELIVERED, ShopError

log = logging.getLogger('tgbot')

PLATFORM = 'tg'
PAGE_SIZE = 8
MAX_QTY = 99
DATA_DIR = os.environ.get('DATA_DIR') or os.path.dirname(os.path.abspath(__file__))
QR_PATH = os.path.join(DATA_DIR, 'qr-code.png')
SHOP_NAME = os.environ.get('SHOP_NAME', 'VITA STORE')
MINI_APP_URL = os.environ.get('MINI_APP_URL', '').strip()
ADMIN_IDS = {
    int(part) for part in os.environ.get('TELEGRAM_ADMIN_CHAT_IDS', '').split(',')
    if part.strip().lstrip('-').isdigit()
}

dp = Dispatcher(storage=MemoryStorage())
is_admin = F.from_user.id.in_(ADMIN_IDS)


class Buy(StatesGroup):
    quantity = State()    # ждём количество текстом


class Delivery(StatesGroup):
    field = State()       # ждём текстом телефон, город или адрес (какое поле — в данных)


class Pay(StatesGroup):
    receipt = State()     # ждём фото/файл чека


async def call(fn, *args, **kwargs):
    """Запросы к бэкенду выполняем в потоке, чтобы не задерживать других пользователей."""
    return await asyncio.to_thread(fn, *args, **kwargs)


def ikb(rows):
    """rows: [[(текст, callback_data), ...], ...]"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t, callback_data=d) for t, d in row] for row in rows])


def chunk(buttons, n):
    return [buttons[i:i + n] for i in range(0, len(buttons), n)]


def money(value):
    return f'{value:,}'.replace(',', ' ') if isinstance(value, int) else f'{value:.2f}'


# ------------------------------------------------------------------ экраны и их показ

_last_screen = {}   # chat_id -> id последнего экрана бота (чтобы удалять прошлый)
_photo_ids = {}     # url фото товара -> file_id в Telegram (повторно не скачивается)


async def _delete(message):
    try:
        await message.delete()
    except TelegramBadRequest:
        pass


async def send_screen(target: Message, text, kb=None, photo=None):
    """Отправляет новый экран, удаляя предыдущий экран бота в этом чате."""
    chat_id = target.chat.id
    previous = _last_screen.pop(chat_id, None)
    if previous:
        try:
            await target.bot.delete_message(chat_id, previous)
        except TelegramBadRequest:
            pass

    sent = None
    if photo:
        try:
            sent = await target.answer_photo(_photo_ids.get(photo, photo), caption=text, reply_markup=kb)
            if sent.photo:
                _photo_ids[photo] = sent.photo[-1].file_id
        except TelegramBadRequest:
            log.warning('Фото товара не отправилось, показываем без него: %s', photo)
            sent = None
    if sent is None:
        sent = await target.answer(text, reply_markup=kb)

    _last_screen[chat_id] = sent.message_id
    return sent


async def show(cb: CallbackQuery, text, kb=None, photo=None):
    """Показывает экран на месте нажатой кнопки; если тип сообщения не подходит (фото <-> текст) —
    заменяет сообщение новым."""
    msg = cb.message
    if photo or msg.photo or msg.document:
        await _delete(msg)
        await send_screen(msg, text, kb, photo)
        return
    try:
        await msg.edit_text(text, reply_markup=kb)
        _last_screen[msg.chat.id] = msg.message_id
    except TelegramBadRequest as e:
        if 'not modified' not in str(e):
            raise


# ------------------------------------------------------------------ главное меню

def menu_screen(user_id):
    count = store.cart_count(user_id, PLATFORM)
    rows = []
    if MINI_APP_URL:
        rows.append([InlineKeyboardButton(text='🛍 Открыть приложение', web_app=WebAppInfo(url=MINI_APP_URL))])
    rows.append([InlineKeyboardButton(text='📦 Каталог', callback_data='cat:0'),
                 InlineKeyboardButton(text=f'🛒 Корзина{f" ({count})" if count else ""}', callback_data='cart')])
    rows.append([InlineKeyboardButton(text='💳 Оформить заказ', callback_data='pay')])
    rows.append([InlineKeyboardButton(text='📋 Мои заказы', callback_data='my')])
    return f'Вас приветствует магазин {SHOP_NAME}! Выберите раздел.', InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(CommandStart())
@dp.message(Command('menu'))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await _delete(message)
    text, kb = menu_screen(message.from_user.id)
    await send_screen(message, text, kb)


@dp.callback_query(F.data.in_({'menu', 'cancel'}))
async def cb_menu(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.answer()
    text, kb = menu_screen(cb.from_user.id)
    await show(cb, text, kb)


@dp.callback_query(F.data == 'noop')
async def cb_noop(cb: CallbackQuery):
    await cb.answer()


@dp.message(Command('id'))
async def cmd_id(message: Message):
    await message.answer(f'Ваш Telegram ID: {message.from_user.id}')


# ------------------------------------------------------------------ каталог

async def catalog_screen(page):
    products = await call(shop.list_products)
    if not products:
        return 'Каталог пока пуст.', ikb([[('🏠 Меню', 'menu')]])

    pages = (len(products) + PAGE_SIZE - 1) // PAGE_SIZE
    page = max(0, min(page, pages - 1))
    chunk_ = products[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    rows = [[(f"{p['name'][:42]} — {money(p['price'])} ₽", f"p:{p['id']}:{page}")] for p in chunk_]

    if pages > 1:
        nav = []
        if page > 0:
            nav.append(('⬅️', f'cat:{page - 1}'))
        nav.append((f'{page + 1}/{pages}', 'noop'))
        if page < pages - 1:
            nav.append(('➡️', f'cat:{page + 1}'))
        rows.append(nav)

    rows.append([('🏠 Меню', 'menu')])
    return 'Каталог — выберите товар:', ikb(rows)


async def product_by_id(pid):
    for p in await call(shop.list_products):
        if p['id'] == pid:
            return p
    return None


def card_text(p):
    text = f"📦 {p['name']}\n💰 Цена: {money(p['price'])} ₽\n"
    if shop_is_real(p['article']):
        text += f"🆔 Артикул: {p['article']}\n"
    if p['sizes']:
        text += f"📏 Размеры: {', '.join(p['sizes'])}\n"
    return text


def shop_is_real(article):
    return bool(article) and not re.fullmatch(r'(vk|id)\d+', str(article))


@dp.message(Command('catalog'))
async def cmd_catalog(message: Message, state: FSMContext):
    await state.clear()
    await _delete(message)
    text, kb = await catalog_screen(0)
    await send_screen(message, text, kb)


@dp.callback_query(F.data.startswith('cat:'))
async def cb_catalog(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.answer()
    text, kb = await catalog_screen(int(cb.data.split(':')[1]))
    await show(cb, text, kb)


@dp.callback_query(F.data.startswith('p:'))
async def cb_product(cb: CallbackQuery):
    _, pid, page = cb.data.split(':')
    await cb.answer()
    p = await product_by_id(int(pid))
    if not p:
        await show(cb, 'Товар больше не продаётся.', ikb([[('⬅️ К каталогу', 'cat:0')]]))
        return
    kb = ikb([[('🛒 В корзину', f"add:{p['id']}")], [('⬅️ К каталогу', f'cat:{page}'), ('🏠 Меню', 'menu')]])
    await show(cb, card_text(p), kb, photo=p.get('image_url'))


# ------------------------------------------------------------------ добавление в корзину

def qty_kb(pid, sidx):
    nums = [(str(n), f'q:{pid}:{sidx}:{n}') for n in range(1, 6)]
    return ikb([nums, [('✏️ Другое количество', f'qo:{pid}:{sidx}')], [('❌ Отмена', 'cancel')]])


def pick_size(p, sidx):
    if sidx == 'x':
        return '-'
    try:
        return p['sizes'][int(sidx)]
    except (ValueError, IndexError):
        return None


@dp.callback_query(F.data.startswith('add:'))
async def cb_add(cb: CallbackQuery):
    p = await product_by_id(int(cb.data.split(':')[1]))
    await cb.answer()
    if not p:
        await show(cb, 'Товар больше не продаётся.', ikb([[('⬅️ К каталогу', 'cat:0')]]))
        return
    if p['sizes']:
        buttons = [(s, f"sz:{p['id']}:{i}") for i, s in enumerate(p['sizes'][:40])]
        await show(cb, f"{p['name']}\nВыберите размер:", ikb(chunk(buttons, 4) + [[('❌ Отмена', 'cancel')]]))
    else:
        await show(cb, f"{p['name']}\nВыберите количество:", qty_kb(p['id'], 'x'))


@dp.callback_query(F.data.startswith('sz:'))
async def cb_size(cb: CallbackQuery):
    _, pid, sidx = cb.data.split(':')
    p = await product_by_id(int(pid))
    await cb.answer()
    size = pick_size(p, sidx) if p else None
    if not size:
        await show(cb, 'Не нашли такой размер. Откройте товар заново.', ikb([[('⬅️ К каталогу', 'cat:0')]]))
        return
    await show(cb, f"{p['name']} / {size}\nВыберите количество:", qty_kb(p['id'], sidx))


def added_screen(p, size, qty):
    size_part = f' / {size}' if size != '-' else ''
    return (f"✅ Добавлено в корзину:\n{p['name']}{size_part} — {qty} шт.",
            ikb([[('🛒 Корзина', 'cart'), ('📦 Продолжить покупки', 'cat:0')]]))


@dp.callback_query(F.data.startswith('q:'))
async def cb_qty(cb: CallbackQuery):
    _, pid, sidx, qty = cb.data.split(':')
    p = await product_by_id(int(pid))
    await cb.answer()
    size = pick_size(p, sidx) if p else None
    if not p or not size:
        await show(cb, 'Товар недоступен. Откройте каталог заново.', ikb([[('⬅️ К каталогу', 'cat:0')]]))
        return
    store.add_to_cart(cb.from_user.id, p['article'], size, int(qty), PLATFORM)
    text, kb = added_screen(p, size, int(qty))
    await show(cb, text, kb)


@dp.callback_query(F.data.startswith('qo:'))
async def cb_qty_other(cb: CallbackQuery, state: FSMContext):
    _, pid, sidx = cb.data.split(':')
    p = await product_by_id(int(pid))
    await cb.answer()
    size = pick_size(p, sidx) if p else None
    if not p or not size:
        await show(cb, 'Товар недоступен. Откройте каталог заново.', ikb([[('⬅️ К каталогу', 'cat:0')]]))
        return
    await state.set_state(Buy.quantity)
    await state.update_data(pid=p['id'], size=size)
    await show(cb, f'Введите количество (от 1 до {MAX_QTY}):', ikb([[('❌ Отмена', 'cancel')]]))


def plain_text(text):
    """Не команда: команды обрабатываются своими обработчиками."""
    return bool(text) and not text.startswith('/')


@dp.message(Buy.quantity, F.text.func(plain_text))
async def msg_quantity(message: Message, state: FSMContext):
    text = message.text.strip()
    await _delete(message)
    if not (text.isascii() and text.isdigit() and 1 <= int(text) <= MAX_QTY):
        await send_screen(message, f'Введите целое число от 1 до {MAX_QTY}.', ikb([[('❌ Отмена', 'cancel')]]))
        return
    data = await state.get_data()
    await state.clear()
    p = await product_by_id(data.get('pid') or 0)
    if not p or not data.get('size'):
        await send_screen(message, 'Не удалось восстановить товар. Откройте каталог заново.',
                          ikb([[('📦 Каталог', 'cat:0')]]))
        return
    store.add_to_cart(message.from_user.id, p['article'], data['size'], int(text), PLATFORM)
    out, kb = added_screen(p, data['size'], int(text))
    await send_screen(message, out, kb)


# ------------------------------------------------------------------ корзина

async def cart_lines(user_id):
    """[(строка корзины, товар или None)] — товар None, если его сняли с продажи."""
    rows = store.get_cart_rows(user_id, PLATFORM)
    products = await asyncio.gather(*[call(shop.get_product, r['article']) for r in rows])
    return list(zip(rows, products))


async def cart_screen(user_id):
    lines = await cart_lines(user_id)
    if not lines:
        return 'Корзина пуста. Откройте каталог и выберите товары.', ikb([[('📦 Каталог', 'cat:0'), ('🏠 Меню', 'menu')]])

    text_lines, kb_rows, total = [], [], 0
    for i, (row, p) in enumerate(lines, start=1):
        size_part = f" / {row['size']}" if row['size'] != '-' else ''
        if p:
            s = p['price'] * row['quantity']
            total += s
            text_lines.append(f"{i}. {p['name']}{size_part} / {row['quantity']} шт. — {money(s)} ₽")
        else:
            text_lines.append(f"{i}. ❌ Товар «{row['article']}» больше не продаётся")
        kb_rows.append([('➖', f"ci:-:{row['id']}"), (f"{i}. {row['quantity']} шт.", 'noop'),
                        ('➕', f"ci:+:{row['id']}"), ('🗑', f"ci:x:{row['id']}")])
        if p and p['sizes']:
            kb_rows.append([(f"📏 {i}: размер {row['size']} — изменить", f"rs:{row['id']}")])

    kb_rows.append([('💳 Оформить и оплатить', 'pay')])
    kb_rows.append([('📦 Добавить ещё', 'cat:0'), ('🧹 Очистить', 'clr')])
    kb_rows.append([('🏠 Меню', 'menu')])
    return ('Ваша корзина:\n' + '\n'.join(text_lines) + f'\n\nИтого: {money(total)} ₽\n(➖ при 1 шт. удаляет позицию)',
            ikb(kb_rows))


@dp.message(Command('cart'))
async def cmd_cart(message: Message, state: FSMContext):
    await state.clear()
    await _delete(message)
    text, kb = await cart_screen(message.from_user.id)
    await send_screen(message, text, kb)


@dp.callback_query(F.data == 'cart')
async def cb_cart(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.answer()
    text, kb = await cart_screen(cb.from_user.id)
    await show(cb, text, kb)


@dp.callback_query(F.data.startswith('ci:'))
async def cb_cart_item(cb: CallbackQuery):
    _, action, item_id = cb.data.split(':')
    uid, item_id = cb.from_user.id, int(item_id)
    if action == 'x':
        ok = store.remove_cart_row(uid, PLATFORM, item_id)
    else:
        ok = store.change_cart_row_quantity(uid, PLATFORM, item_id, 1 if action == '+' else -1, MAX_QTY)
    await cb.answer() if ok else await cb.answer('Эта позиция уже изменена')
    text, kb = await cart_screen(uid)
    await show(cb, text, kb)


@dp.callback_query(F.data == 'clr')
async def cb_clear_ask(cb: CallbackQuery):
    await cb.answer()
    await show(cb, 'Очистить корзину полностью?', ikb([[('Да, очистить', 'clr:y'), ('Нет', 'cart')]]))


@dp.callback_query(F.data == 'clr:y')
async def cb_clear(cb: CallbackQuery):
    store.clear_cart(cb.from_user.id, PLATFORM)
    await cb.answer('Корзина очищена')
    text, kb = await cart_screen(cb.from_user.id)
    await show(cb, text, kb)


@dp.callback_query(F.data.startswith('rs:'))
async def cb_resize(cb: CallbackQuery):
    item_id = int(cb.data.split(':')[1])
    row = store.get_cart_row(cb.from_user.id, PLATFORM, item_id)
    await cb.answer()
    p = await call(shop.get_product, row['article']) if row else None
    if not row or not p or not p['sizes']:
        text, kb = await cart_screen(cb.from_user.id)
        await show(cb, text, kb)
        return
    buttons = [(s, f'rz:{item_id}:{i}') for i, s in enumerate(p['sizes'][:40])]
    await show(cb, f"Текущий размер: {row['size']}. Выберите новый:", ikb(chunk(buttons, 4) + [[('⬅️ Назад', 'cart')]]))


@dp.callback_query(F.data.startswith('rz:'))
async def cb_resize_pick(cb: CallbackQuery):
    _, item_id, sidx = cb.data.split(':')
    row = store.get_cart_row(cb.from_user.id, PLATFORM, int(item_id))
    await cb.answer()
    p = await call(shop.get_product, row['article']) if row else None
    if row and p and sidx.isdigit() and int(sidx) < len(p['sizes']):
        store.update_cart_row_size(cb.from_user.id, PLATFORM, row['id'], p['sizes'][int(sidx)])
    text, kb = await cart_screen(cb.from_user.id)
    await show(cb, text, kb)


# ------------------------------------------------------------------ оплата и заказ

async def pay_choice_screen(user_id):
    lines = await cart_lines(user_id)
    if not lines:
        return 'Корзина пуста — сначала добавьте товары.', ikb([[('📦 Каталог', 'cat:0'), ('🏠 Меню', 'menu')]])

    if any(p is None for _, p in lines):
        return ('В корзине есть товары, которые больше не продаются. Удалите их и повторите.',
                ikb([[('🛒 В корзину', 'cart')]]))

    problem = delivery.stock_problem([(p, row['quantity']) for row, p in lines])
    if problem:
        return problem, ikb([[('🛒 В корзину', 'cart')]])

    text_lines, total = [], 0
    for i, (row, p) in enumerate(lines, start=1):
        s = p['price'] * row['quantity']
        total += s
        size_part = f" / {row['size']}" if row['size'] != '-' else ''
        text_lines.append(f"{i}. {p['name']}{size_part} / {row['quantity']} шт. — {money(s)} ₽")

    profile = delivery.load(user_id, PLATFORM)
    if not profile:
        return delivery_question({})

    return ('Ваш заказ:\n' + '\n'.join(text_lines) + f'\n\nИтого: {money(total)} ₽\n\n{delivery.summary(profile)}'
            '\n\nЕсли всё верно, выберите способ оплаты:',
            ikb([[('Оплатить по реквизитам', 'pm:req')], [('Оплатить через СБП', 'pm:sbp')],
                 [('✏️ Изменить доставку', 'dl:new')], [('⬅️ В корзину', 'cart')]]))


def delivery_question(draft, error=None):
    field = delivery.next_step(draft)
    text = (f'⚠️ {error}\n\n' if error else '') + delivery.question(field)
    rows = [[('❌ Отмена', 'cart')]]
    if field == 'delivery_method':
        rows.insert(0, [(label, f'dl:{key}') for key, label in delivery.METHODS.items()])
    return text, ikb(rows)


@dp.callback_query(F.data.startswith('dl:'))
async def cb_delivery(cb: CallbackQuery, state: FSMContext):
    await cb.answer()
    choice = cb.data.split(':')[1]
    if choice not in delivery.METHODS:   # «Изменить доставку»
        await state.clear()
        text, kb = delivery_question({})
    else:
        draft = {'delivery_method': choice}
        await state.set_state(Delivery.field)
        await state.set_data(draft)
        text, kb = delivery_question(draft)
    await show(cb, text, kb)


@dp.message(Delivery.field, F.text.func(plain_text))
async def msg_delivery(message: Message, state: FSMContext):
    draft = await state.get_data()
    field = delivery.next_step(draft)
    await _delete(message)

    value, error = delivery.check(field, message.text)
    if error:
        text, kb = delivery_question(draft, error)
        await send_screen(message, text, kb)
        return

    draft[field] = value
    if delivery.next_step(draft):
        await state.set_data(draft)
        text, kb = delivery_question(draft)
    else:
        delivery.save(message.from_user.id, PLATFORM, draft)
        await state.clear()
        text, kb = await pay_choice_screen(message.from_user.id)
    await send_screen(message, text, kb)


@dp.message(Command('orders'))
async def cmd_my_orders(message: Message, state: FSMContext):
    await state.clear()
    await _delete(message)
    orders = await call(shop.my_orders, 'telegram', message.from_user.id)
    await send_screen(message, delivery.orders_text(orders), ikb([[('🔄 Обновить', 'my'), ('🏠 Меню', 'menu')]]))


@dp.callback_query(F.data == 'my')
async def cb_my_orders(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    orders = await call(shop.my_orders, 'telegram', cb.from_user.id)
    await cb.answer()
    await show(cb, delivery.orders_text(orders), ikb([[('🔄 Обновить', 'my'), ('🏠 Меню', 'menu')]]))


@dp.callback_query(F.data == 'pay')
async def cb_pay(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.answer()
    text, kb = await pay_choice_screen(cb.from_user.id)
    await show(cb, text, kb)


@dp.callback_query(F.data.startswith('pm:'))
async def cb_pay_method(cb: CallbackQuery):
    await cb.answer()
    lines = await cart_lines(cb.from_user.id)
    if (not lines or any(p is None for _, p in lines) or not delivery.load(cb.from_user.id, PLATFORM)
            or delivery.stock_problem([(p, row['quantity']) for row, p in lines])):
        # Кнопка из старого сообщения: показываем, чего не хватает.
        text, kb = await pay_choice_screen(cb.from_user.id)
        await show(cb, text, kb)
        return
    kb = ikb([[('✅ Я оплатил(а)', 'paid')], [('⬅️ Другой способ', 'pay'), ('❌ Отмена', 'cart')]])
    if cb.data == 'pm:sbp' and os.path.exists(QR_PATH):
        await _delete(cb.message)
        _last_screen.pop(cb.message.chat.id, None)
        sent = await cb.message.answer_photo(FSInputFile(QR_PATH), caption=SBP_TEXT, reply_markup=kb)
        _last_screen[cb.message.chat.id] = sent.message_id
        return
    text = SBP_TEXT + '\n\n(QR-код временно недоступен, выберите оплату по реквизитам.)' if cb.data == 'pm:sbp' else await call(requisites_text)
    await show(cb, text, kb)


@dp.callback_query(F.data == 'paid')
async def cb_paid(cb: CallbackQuery, state: FSMContext):
    await cb.answer()
    if not store.get_cart(cb.from_user.id, PLATFORM):
        await state.clear()
        await show(cb, 'Корзина уже пуста.', ikb([[('📦 Каталог', 'cat:0')]]))
        return
    await state.set_state(Pay.receipt)
    await show(cb, 'Пришлите фото или файл чека (скриншот, PDF). Заказ будет оформлен после получения чека.',
               ikb([[('❌ Отмена', 'cart')]]))


@dp.message(Pay.receipt, F.photo | F.document)
async def msg_receipt(message: Message, state: FSMContext):
    user = message.from_user
    proof = ('photo:' + message.photo[-1].file_id) if message.photo else ('doc:' + message.document.file_id)
    items = store.get_cart(user.id, PLATFORM)

    if not items:
        await state.clear()
        await send_screen(message, 'Корзина уже пуста.', ikb([[('📦 Каталог', 'cat:0')]]))
        return

    try:
        order = await call(shop.create_order, 'telegram', user.id, user.full_name, user.username, proof, items,
                           delivery.load(user.id, PLATFORM))
    except ShopError as e:
        # Состояние не сбрасываем: после исправления корзины можно прислать чек ещё раз.
        await send_screen(message, f'⚠️ Не удалось оформить заказ: {e}\nПроверьте корзину.',
                          ikb([[('🛒 В корзину', 'cart')]]))
        return

    store.clear_cart(user.id, PLATFORM)
    await state.clear()

    await send_screen(
        message,
        f"✅ Чек получен! Заказ №{order['id']} на сумму {money(order['total'])} ₽ отправлен на проверку.\n"
        'Спасибо за заказ! Мы напишем, когда его статус изменится.',
        ikb([[('📋 Мои заказы', 'my'), ('🏠 Меню', 'menu')]]))

    # Текст заказа с кнопками управления администраторам присылает бэкенд; здесь — сам чек.
    for admin_id in ADMIN_IDS:
        try:
            caption = f"Чек по заказу №{order['id']}"
            if message.photo:
                await message.bot.send_photo(admin_id, message.photo[-1].file_id, caption=caption)
            else:
                await message.bot.send_document(admin_id, message.document.file_id, caption=caption)
        except Exception as e:
            log.warning('Не удалось отправить чек админу %s: %s', admin_id, e)


# ------------------------------------------------------------------ администратор

def admin_menu_kb():
    return ikb([[('✅ Заказы к доставке', 'adm:orders')], [('📥 Выгрузить заказы в Excel', 'adm:export')],
                [('🏠 Меню', 'menu')]])


def next_keyboard(order_id, status):
    steps = {
        'pending': [('✅ Подтвердить', 'confirmed'), ('❌ Отменить', 'cancelled')],
        'confirmed': [('📦 Отправлен', 'shipped'), ('❌ Отменить', 'cancelled')],
        'shipped': [('✅ Доставлен', 'delivered')],
    }.get(status)
    if not steps:
        return None
    return ikb([[(label, f'ord:{order_id}:{target}') for label, target in steps]])


@dp.message(Command('admin'), is_admin)
async def cmd_admin(message: Message, state: FSMContext):
    await state.clear()
    await _delete(message)
    await send_screen(message, 'Меню администратора:', admin_menu_kb())


@dp.callback_query(F.data == 'adm:menu', is_admin)
async def cb_adm_menu(cb: CallbackQuery):
    await cb.answer()
    await show(cb, 'Меню администратора:', admin_menu_kb())


@dp.callback_query(F.data == 'adm:orders', is_admin)
async def cb_adm_orders(cb: CallbackQuery):
    await cb.answer()
    orders = await call(shop.list_orders, 'active', 30)
    if not orders:
        await show(cb, 'Заказов в обработке нет.', ikb([[('⬅️ Назад', 'adm:menu')]]))
        return
    rows = [[(f"✅ №{o['id']} — {o['user_name']} — {money(o['total'])} ₽", f"dl2:{o['id']}")] for o in orders]
    rows.append([('⬅️ Назад', 'adm:menu')])
    await show(cb, 'Заказы в обработке. Нажмите на заказ, который доставлен (покупатель получит уведомление):',
               ikb(rows))


@dp.callback_query(F.data.startswith('dl2:'), is_admin)
async def cb_deliver_from_list(cb: CallbackQuery):
    order_id = int(cb.data.split(':')[1])
    try:
        found = await call(shop.set_status, order_id, STATUS_DELIVERED, True)
    except ShopError as e:
        await cb.answer(str(e)[:190], show_alert=True)
        return
    await cb.answer(f'Заказ №{order_id} отмечен доставленным' if found else 'Заказ не найден', show_alert=True)
    await cb_adm_orders(cb)


@dp.callback_query(F.data.startswith('ord:'))
async def order_action(cb: CallbackQuery):
    """Кнопки под уведомлением о заказе (его присылает бэкенд)."""
    if cb.from_user.id not in ADMIN_IDS:
        await cb.answer('Недостаточно прав', show_alert=True)
        return
    try:
        _, order_id_raw, new_status = cb.data.split(':')
        order_id = int(order_id_raw)
    except ValueError:
        await cb.answer('Некорректная кнопка', show_alert=True)
        return

    try:
        found = await call(shop.set_status, order_id, new_status, True)
    except ShopError as e:
        await cb.answer(str(e)[:190], show_alert=True)
        return
    if not found:
        await cb.answer('Заказ не найден', show_alert=True)
        return

    await cb.answer(f'Статус: {STATUS_LABELS.get(new_status, new_status)}')
    if cb.message:
        base = cb.message.html_text.split('\n\n➡️ Статус:')[0]
        try:
            await cb.message.edit_text(
                f'{base}\n\n➡️ Статус: <b>{STATUS_LABELS.get(new_status, new_status)}</b> ({cb.from_user.full_name})',
                parse_mode='HTML', reply_markup=next_keyboard(order_id, new_status))
        except TelegramBadRequest:
            pass


def delivery_cells(order):
    """Телефон и адрес для Excel. У старых заказов из ботов их нет."""
    method = delivery.METHODS.get(order.get('delivery_method'))
    if not method:
        return ['', '']
    return [order['phone'], ', '.join(filter(None, [method, order['city'], order['address']]))]


def build_orders_excel(path, orders):
    wb = Workbook()
    ws = wb.active
    ws.title = 'Заказы'
    headers = ['Имя', 'Контакт', 'Канал', 'Номер заказа', 'Товары', 'Сумма заказа', 'Статус', 'Телефон', 'Доставка']
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal='center')
    for i, w in enumerate([28, 32, 14, 14, 60, 16, 16, 20, 50], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = 'A2'

    for o in orders:
        if o['platform'] == 'vk':
            contact, channel = f"https://vk.com/id{o['user_id']}", 'ВК'
        else:
            contact = f"https://t.me/{o['username']}" if o.get('username') else f"tg://user?id={o['user_id']}"
            channel = 'Telegram'
        items = '\n'.join(
            f"{i['name']}{' / ' + i['size'] if i['size'] != '-' else ''} — {i['quantity']} шт."
            for i in o['items'])
        ws.append([o['user_name'], contact, channel, f"№{o['id']}", items or '—', o['total'], o['status'],
                   *delivery_cells(o)])
        row = ws.max_row
        ws.cell(row, 5).alignment = Alignment(wrap_text=True, vertical='top')
        ws.cell(row, 6).number_format = '#,##0 "₽"'
        ws.row_dimensions[row].height = max(15, 15 * len(o['items']))
    wb.save(path)
    return len(orders)


@dp.callback_query(F.data == 'adm:export', is_admin)
async def cb_export(cb: CallbackQuery):
    await cb.answer()
    orders = await call(shop.list_orders, 'all', 2000)
    path = os.path.join(tempfile.gettempdir(), f'orders_{cb.from_user.id}.xlsx')
    try:
        count = await asyncio.to_thread(build_orders_excel, path, orders)
        await cb.message.answer_document(FSInputFile(path, filename='orders.xlsx'),
                                         caption=f'Экспортировано заказов: {count}')
    finally:
        if os.path.exists(path):
            os.remove(path)


# ------------------------------------------------------------------ прочее

@dp.message(Pay.receipt)
async def msg_receipt_wrong(message: Message):
    if message.text and message.text.startswith('/'):
        return
    await _delete(message)
    await send_screen(message, '⚠️ Сейчас я жду только фото или файл чека. Пришлите его или нажмите «Отмена».',
                      ikb([[('❌ Отмена', 'cart')]]))


@dp.message()
async def fallback(message: Message, state: FSMContext):
    if await state.get_state():
        return
    await _delete(message)
    text, kb = menu_screen(message.from_user.id)
    await send_screen(message, text, kb)


@dp.errors()
async def on_error(event):
    exc = event.exception
    update = event.update
    if isinstance(exc, ShopError):
        text = f'⚠️ {exc}'
    else:
        log.exception('Ошибка при обработке обновления', exc_info=exc)
        text = 'Что-то пошло не так. Нажмите /start и попробуйте ещё раз.'
    try:
        if update.callback_query:
            await update.callback_query.answer(text[:190], show_alert=True)
        elif update.message:
            await update.message.answer(text)
    except Exception:
        pass
    return True


# ------------------------------------------------------------------ запуск

async def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    token = os.environ.get('TELEGRAM_BOT_TOKEN')
    if not token:
        raise SystemExit('Не задан TELEGRAM_BOT_TOKEN')

    store.init_db()
    proxy_url = os.environ.get('TG_PROXY_URL')
    if not proxy_url:
        raise SystemExit('Не задан TG_PROXY_URL')

    session = AiohttpSession(proxy=proxy_url)
    bot = Bot(token=token, session=session)

    commands = [BotCommand(command='start', description='Главное меню'),
                BotCommand(command='catalog', description='Каталог'),
                BotCommand(command='cart', description='Корзина'),
                BotCommand(command='orders', description='Мои заказы')]
    try:
        await bot.set_my_commands(commands)
        log.info('Основные команды Telegram зарегистрированы')
    except Exception as e:
        log.warning('Не удалось зарегистрировать команды Telegram: %s. Продолжаем запуск бота.', e)
    for admin_id in ADMIN_IDS:
        try:
            await bot.set_my_commands(commands + [BotCommand(command='admin', description='Меню администратора')],
                                      scope=BotCommandScopeChat(chat_id=admin_id))
        except Exception as e:
            log.warning('Команды админа не заданы (напишите боту /start со своего аккаунта): %s', e)

    if MINI_APP_URL:
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text='Магазин', web_app=WebAppInfo(url=MINI_APP_URL)))
        except Exception:
            log.warning('Не удалось установить кнопку меню (проверьте MINI_APP_URL: нужен https)')

    if not ADMIN_IDS:
        log.warning('TELEGRAM_ADMIN_CHAT_IDS пуст: админ-функции бота недоступны')

    await bot.delete_webhook(drop_pending_updates=False)
    log.info('Telegram-бот запущен')
    await dp.start_polling(bot)


if __name__ == '__main__':
    asyncio.run(main())
