"""Отправка сообщений в Telegram через Bot API.

Ошибки отправки никогда не прерывают обработку заказа: заказ уже сохранён,
а уведомление — вторично. Токен бота в журнал не попадает.
"""

import html
import json
import logging
import secrets
import time
import urllib.parse
import urllib.request

import requests

from app.core.config import settings
from app.schemas.order import STATUS_LABELS

log = logging.getLogger("vita.notify")

SEND_ATTEMPTS = 3

DELIVERY_LABELS = {"courier": "Курьер", "pickup": "Самовывоз", "post": "Почта"}
PAYMENT_LABELS = {"online": "Онлайн", "transfer": "Перевод"}


def _call(method: str, payload: dict, files: dict | None = None) -> None:
    token = settings.telegram_bot_token
    if not token:
        return

    # Через тот же прокси, что и бот: напрямую Telegram с сервера может быть недоступен.
    # socks5h — имя api.telegram.org тоже определяет прокси.
    proxy = settings.tg_proxy_url.replace("socks5://", "socks5h://", 1)

    for attempt in range(1, SEND_ATTEMPTS + 1):
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{token}/{method}",
                # Файл отправляется формой, всё остальное — как JSON
                **({"data": payload, "files": files} if files else {"json": payload}),
                proxies={"https": proxy} if proxy else None,
                timeout=15,
            )
        except requests.ConnectionError as exc:  # прокси иногда обрывает связь
            log.warning("Telegram %s, попытка %s: %s", method, attempt, type(exc).__name__)
            if attempt < SEND_ATTEMPTS:
                time.sleep(attempt * 2)
        except Exception as exc:
            log.warning("Telegram %s: %s", method, type(exc).__name__)
            return
        else:
            if not response.ok:
                log.warning("Telegram %s: HTTP %s", method, response.status_code)
            return


def send_message(chat_id: int, text: str, reply_markup: dict | None = None) -> None:
    payload: dict = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    _call("sendMessage", payload)


def notify_admins_receipt(order: dict, media_type: str, data: bytes) -> None:
    """Чек, который покупатель приложил к заказу в Mini App."""
    is_pdf = media_type == "application/pdf"
    for chat_id in settings.admin_chat_id_list:
        _call(
            "sendDocument" if is_pdf else "sendPhoto",
            {
                "chat_id": chat_id,
                "caption": f"💳 Чек по заказу №{order['id']} на {order['total_amount']} ₽ — {order['customer_name']}",
            },
            {"document": ("receipt.pdf", data, media_type)} if is_pdf else {"photo": ("receipt.jpg", data, media_type)},
        )


def notify_admins_cancelled(order: dict) -> None:
    for chat_id in settings.admin_chat_id_list:
        send_message(chat_id, f"❌ Покупатель {html.escape(order['customer_name'])} отменил заказ №{order['id']}.")


def send_vk_message(user_id: int, text: str) -> None:
    """Сообщение покупателю в ВК от имени сообщества (нужен VK_GROUP_TOKEN)."""
    token = settings.vk_group_token
    if not token:
        log.warning("VK_GROUP_TOKEN не задан: сообщение покупателю ВК не отправлено")
        return

    data = urllib.parse.urlencode(
        {
            "user_id": user_id,
            "random_id": secrets.randbelow(2**31),
            "message": text,
            "access_token": token,
            "v": settings.vk_api_version,
        }
    ).encode("utf-8")

    try:
        with urllib.request.urlopen(
            urllib.request.Request("https://api.vk.com/method/messages.send", data=data),
            timeout=10,
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if "error" in payload:
            log.warning("VK messages.send: код %s", payload["error"].get("error_code"))
    except Exception as exc:
        log.warning("VK messages.send: %s", type(exc).__name__)


def snapshot_order(order) -> dict:
    """Копия данных заказа для фоновой задачи: после ответа сессия БД уже закрыта."""
    return {
        "id": order.id,
        "status": order.status,
        "customer_name": order.customer_name,
        "phone": order.phone,
        "city": order.city,
        "address": order.address,
        "comment": order.comment,
        "delivery_method": order.delivery_method,
        "payment_method": order.payment_method,
        "total_amount": str(order.total_amount),
        "currency": order.currency,
        "telegram_user_id": order.telegram_user_id,
        "telegram_username": order.telegram_username,
        "vk_user_id": order.vk_user_id,
        "tracking_number": order.tracking_number,
        "source": order.source,
        "items": [
            {
                "name": item.product_name,
                "size": item.size,
                "quantity": item.quantity,
                "line_total": str(item.line_total),
            }
            for item in order.items
        ],
    }


def _items_text(order: dict) -> str:
    return "\n".join(
        f"• {html.escape(i['name'])}"
        f"{' / ' + html.escape(i['size']) if i.get('size') else ''}"
        f" × {i['quantity']} — {i['line_total']} ₽"
        for i in order["items"]
    )


SOURCE_LABELS = {
    "vk_bot": "ВК-бот",
    "telegram_bot": "Telegram-бот",
    "telegram_mini_app": "Telegram Mini App",
    "web_admin": "Админ-панель",
}


def notify_admins_new_order(order: dict) -> None:
    if not settings.admin_chat_id_list:
        return

    if order["telegram_username"]:
        contact = f"@{html.escape(order['telegram_username'])}"
    elif order["vk_user_id"]:
        contact = f"vk.com/id{order['vk_user_id']}"
    else:
        contact = "без username"

    lines = [
        f"🆕 <b>Новый заказ №{order['id']}</b> · {SOURCE_LABELS.get(order['source'], order['source'])}",
        f"Покупатель: {html.escape(order['customer_name'])} ({contact})",
    ]
    if order["delivery_method"] != "chat":  # «chat» — старые заказы ботов без адреса
        lines.append(f"Телефон: {html.escape(order['phone'])}")
        lines.append(
            f"Доставка: {DELIVERY_LABELS.get(order['delivery_method'], order['delivery_method'])}, "
            f"{html.escape(order['city'])}"
        )
    if order["address"]:
        lines.append(f"Адрес: {html.escape(order['address'])}")
    if order["source"] in ("telegram_mini_app", "web_admin"):
        lines.append(f"Оплата: {PAYMENT_LABELS.get(order['payment_method'], order['payment_method'])}")
    else:
        lines.append("Чек об оплате приложен покупателем в чате")
    if order["comment"]:
        lines.append(f"Комментарий: {html.escape(order['comment'])}")
    lines += ["", _items_text(order), "", f"<b>Итого: {order['total_amount']} ₽</b>"]

    keyboard = {
        "inline_keyboard": [
            [
                {"text": "✅ Подтвердить", "callback_data": f"ord:{order['id']}:confirmed"},
                {"text": "❌ Отменить", "callback_data": f"ord:{order['id']}:cancelled"},
            ]
        ]
    }

    for chat_id in settings.admin_chat_id_list:
        send_message(chat_id, "\n".join(lines), keyboard)


def notify_customer_order_created(order: dict) -> None:
    # Покупателям чат-ботов подтверждение отправляет сам бот.
    if order["source"] != "telegram_mini_app" or not order["telegram_user_id"]:
        return
    send_message(
        order["telegram_user_id"],
        f"✅ <b>Заказ №{order['id']} принят</b>\n\n{_items_text(order)}\n\n"
        f"<b>Итого: {order['total_amount']} ₽</b>\n\n"
        "Статус заказа и оплата — в разделе «Заказы» приложения.",
    )


def notify_customer_status(order: dict) -> None:
    status = order["status"]
    texts = {
        "confirmed": "подтверждён, готовим к отправке",
        "shipped": "отправлен",
        "delivered": "доставлен. Спасибо за покупку!",
        "cancelled": "отменён",
        "pending": "снова принят в обработку",
    }
    text = f"📦 Заказ №{order['id']} {texts.get(status, STATUS_LABELS.get(status, status))}."

    if status == "shipped" and order["tracking_number"]:
        text += f"\nТрек-номер: {order['tracking_number']}"

    _send_customer(order, text)


def notify_customer_tracking(order: dict) -> None:
    _send_customer(order, f"📦 Заказ №{order['id']}: трек-номер {order['tracking_number']}")


def _send_customer(order: dict, text: str) -> None:
    if order["telegram_user_id"]:
        send_message(order["telegram_user_id"], html.escape(text))
    elif order["vk_user_id"]:
        send_vk_message(order["vk_user_id"], text)
