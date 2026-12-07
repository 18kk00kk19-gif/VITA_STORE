"""Telegram-бот VITA STORE.

Что делает:
  • /start — приветствие и кнопка открытия Mini App (также ставит кнопку «Магазин» в меню чата);
  • /id — показывает Telegram ID пользователя (нужен для TELEGRAM_ADMIN_CHAT_IDS);
  • кнопки «Подтвердить / Отправлен / Доставлен / Отменить» в уведомлениях о заказах
    (видны и доступны только администраторам).

Уведомления о новых заказах отправляет сам backend, бот только принимает нажатия кнопок.
"""

import asyncio
import logging
import os
import sys

import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)

log = logging.getLogger("vita.bot")

STATUS_LABELS = {
    "pending": "Новый",
    "confirmed": "Подтверждён",
    "shipped": "Отправлен",
    "delivered": "Доставлен",
    "cancelled": "Отменён",
}


def env(name: str, required: bool = True) -> str:
    value = os.environ.get(name, "").strip()
    if required and not value:
        sys.exit(f"Не задана переменная окружения {name}")
    return value


BOT_TOKEN = env("TELEGRAM_BOT_TOKEN")
API_URL = env("API_URL").rstrip("/")
BOT_API_KEY = env("TELEGRAM_BOT_API_KEY")
MINI_APP_URL = env("MINI_APP_URL", required=False)
ADMIN_IDS = {
    int(part)
    for part in env("TELEGRAM_ADMIN_CHAT_IDS", required=False).split(",")
    if part.strip().lstrip("-").isdigit()
}

dp = Dispatcher()


def next_keyboard(order_id: int, status: str) -> InlineKeyboardMarkup | None:
    """Кнопки следующего шага для заказа в данном статусе."""
    steps = {
        "pending": [("✅ Подтвердить", "confirmed"), ("❌ Отменить", "cancelled")],
        "confirmed": [("📦 Отправлен", "shipped"), ("❌ Отменить", "cancelled")],
        "shipped": [("✅ Доставлен", "delivered")],
    }.get(status)

    if not steps:
        return None

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=label, callback_data=f"ord:{order_id}:{target}")
                for label, target in steps
            ]
        ]
    )


@dp.message(CommandStart())
async def cmd_start(message: Message):
    name = message.from_user.first_name if message.from_user else "друг"
    text = f"Здравствуйте, {name}! Это VITA STORE — магазин натуральных добавок."

    if not MINI_APP_URL:
        await message.answer(text)
        return

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🛍 Открыть магазин", web_app=WebAppInfo(url=MINI_APP_URL))]
        ]
    )
    await message.answer(text + "\n\nНажмите кнопку ниже, чтобы открыть каталог.", reply_markup=keyboard)


@dp.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(
        "Каталог, корзина и заказы находятся в приложении: нажмите кнопку «Магазин» "
        "рядом с полем ввода или отправьте /start."
    )


@dp.message(Command("id"))
async def cmd_id(message: Message):
    await message.answer(f"Ваш Telegram ID: <code>{message.from_user.id}</code>", parse_mode="HTML")


@dp.callback_query(F.data.startswith("ord:"))
async def order_action(callback: CallbackQuery):
    user_id = callback.from_user.id

    if user_id not in ADMIN_IDS:
        await callback.answer("Недостаточно прав", show_alert=True)
        return

    try:
        _, order_id_raw, new_status = callback.data.split(":")
        order_id = int(order_id_raw)
    except ValueError:
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                f"{API_URL}/orders/telegram/{order_id}/status",
                json={"status": new_status, "actor_telegram_id": user_id},
                headers={"X-Telegram-Bot-Key": BOT_API_KEY},
            ) as response:
                if response.status != 200:
                    try:
                        detail = (await response.json()).get("detail", "Ошибка сервера")
                    except Exception:
                        detail = f"Ошибка сервера ({response.status})"
                    await callback.answer(str(detail)[:190], show_alert=True)
                    return
                order = await response.json()
    except Exception:
        log.exception("Не удалось связаться с API")
        await callback.answer("Не удалось связаться с сервером", show_alert=True)
        return

    status = order.get("status", new_status)
    await callback.answer(f"Статус: {STATUS_LABELS.get(status, status)}")

    if callback.message:
        base_text = callback.message.html_text.split("\n\n➡️ Статус:")[0]
        who = callback.from_user.full_name
        try:
            await callback.message.edit_text(
                f"{base_text}\n\n➡️ Статус: <b>{STATUS_LABELS.get(status, status)}</b> ({who})",
                parse_mode="HTML",
                reply_markup=next_keyboard(order_id, status),
            )
        except Exception:
            log.warning("Не удалось обновить сообщение заказа %s", order_id)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    bot = Bot(token=BOT_TOKEN)

    if MINI_APP_URL:
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text="Магазин", web_app=WebAppInfo(url=MINI_APP_URL))
            )
        except Exception:
            log.warning("Не удалось установить кнопку меню (проверьте MINI_APP_URL: нужен https)")

    if not ADMIN_IDS:
        log.warning("TELEGRAM_ADMIN_CHAT_IDS пуст: кнопки управления заказами никому не доступны")

    await bot.delete_webhook(drop_pending_updates=False)
    log.info("Бот запущен")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
