"""Сквозная проверка backend на временной SQLite-базе.

Запуск (из папки backend):
    pip install -r requirements-dev.txt
    python smoke_test.py

Проверяет: миграции Alembic на чистой базе, вход администратора, публикацию товара,
оформление заказа из Mini App (с проверкой подписи Telegram), идемпотентность,
статусы заказов, кнопки бота, уведомления и защиту от подбора пароля.
Реальные запросы в Telegram не отправляются.
"""

import hashlib
import hmac
import io
import json
import os
import sys
import tempfile
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.chdir(HERE)

# Переменные окружения должны быть заданы ДО импорта приложения.
TMP = tempfile.mkdtemp(prefix="vita_smoke_")
BOT_TOKEN = "123456:TEST_TOKEN_FOR_SMOKE"
BOT_KEY = "smoke-bot-key"
ADMIN_TG_ID = 111

os.environ.update(
    {
        "DATABASE_URL": f"sqlite:///{TMP}/smoke.db",
        "APP_ENV": "development",
        "JWT_SECRET_KEY": "s" * 48,
        "TELEGRAM_BOT_TOKEN": BOT_TOKEN,
        "TELEGRAM_BOT_API_KEY": BOT_KEY,
        "TELEGRAM_ADMIN_CHAT_IDS": str(ADMIN_TG_ID),
        "VK_GROUP_TOKEN": "vk-group-token-for-smoke",
        "UPLOADS_DIR": f"{TMP}/uploads",
        "BOTS_DATA_DIR": TMP,
        "MINI_APP_URL": "https://shop.example.com/app",
    }
)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402
from PIL import Image  # noqa: E402

from app.core import notify  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.services import vk_market  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.admin import Admin  # noqa: E402

API = "/api/v1"
failures: list[str] = []


def check(name: str, condition: bool, extra: str = "") -> None:
    if condition:
        print(f"  ok    {name}")
    else:
        print(f"  FAIL  {name} {extra}")
        failures.append(name)


def make_init_data(user_id: int, username: str = "buyer") -> dict:
    user = json.dumps(
        {"id": user_id, "first_name": "Тест", "username": username},
        separators=(",", ":"),
        ensure_ascii=False,
    )
    fields = {"auth_date": str(int(time.time())), "query_id": "AAH-smoke", "user": user}
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return {"X-Telegram-Init-Data": urllib.parse.urlencode(fields)}


def main() -> int:
    # 1. Миграции на чистой базе (раньше первая миграция была пустой и цепочка падала).
    print("Миграции")
    command.upgrade(Config(os.path.join(HERE, "alembic.ini")), "head")
    check("alembic upgrade head", True)

    print("Уведомления")
    posts: list[dict] = []

    class Reply:
        ok = True

    def flaky_post(url, **kwargs):
        posts.append(kwargs)
        if len(posts) == 1:
            raise notify.requests.ConnectionError()
        return Reply()

    real_post, real_proxy = notify.requests.post, notify.settings.tg_proxy_url
    notify.requests.post, notify.settings.tg_proxy_url = flaky_post, "socks5://proxy:1080"
    notify.send_message(1, "привет")
    notify.requests.post, notify.settings.tg_proxy_url = real_post, real_proxy
    check("идут через прокси и повторяются при обрыве", len(posts) == 2 and posts[1]["proxies"] == {"https": "socks5h://proxy:1080"})

    # Перехватываем отправку в Telegram.
    sent: list[tuple[str, dict]] = []
    notify._call = lambda method, payload, files=None: sent.append((method, payload))  # type: ignore[assignment]

    with SessionLocal() as db:
        db.add(Admin(username="boss", password_hash=hash_password("correct-horse-battery"), role="admin", is_active=True))
        db.commit()

    client = TestClient(app)

    print("Здоровье и вход")
    check("health", client.get(f"{API}/health").status_code == 200)
    check("health/db", client.get(f"{API}/health/db").json().get("status") == "ok")

    bad = client.post(f"{API}/auth/login", json={"username": "boss", "password": "wrong"})
    check("неверный пароль -> 401", bad.status_code == 401)

    good = client.post(f"{API}/auth/login", json={"username": "boss", "password": "correct-horse-battery"})
    check("верный пароль -> 200", good.status_code == 200)
    admin_h = {"Authorization": f"Bearer {good.json()['access_token']}"}

    print("Каталог и публикация")
    category = client.post(f"{API}/categories", json={"name": "Витамины", "slug": "vitamins"}, headers=admin_h)
    check("создание категории", category.status_code == 201, category.text)

    product = client.post(
        f"{API}/products",
        json={"name": "Витамин D3", "slug": "vitamin-d3", "price": "1290.00", "category_id": category.json()["id"]},
        headers=admin_h,
    )
    check("создание товара", product.status_code == 201, product.text)
    pid = product.json()["id"]

    buyer = make_init_data(5001)
    hidden = client.get(f"{API}/telegram/products", headers=buyer)
    check("черновик не виден покупателям", hidden.status_code == 200 and hidden.json() == [])

    bad_publish = client.put(f"{API}/products/{pid}", json={"is_active": True}, headers=admin_h)
    check("публикация без документов запрещена", bad_publish.status_code == 400)

    published = client.put(f"{API}/products/{pid}", json={"documents_verified": True, "is_active": True}, headers=admin_h)
    check("публикация с документами", published.status_code == 200, published.text)

    visible = client.get(f"{API}/telegram/products", headers=buyer)
    check("товар виден в Mini App", [p["id"] for p in visible.json()] == [pid])
    check("несуществующий товар -> 404", client.get(f"{API}/telegram/products/9999", headers=buyer).status_code == 404)
    check("без initData -> 401", client.get(f"{API}/telegram/products").status_code == 401)
    forged = {"X-Telegram-Init-Data": make_init_data(5001)["X-Telegram-Init-Data"] + "0"}
    check("поддельная подпись -> 401", client.get(f"{API}/telegram/me", headers=forged).status_code == 401)

    print("Заказ из Mini App")
    order_body = {
        "customer_name": "Анна Иванова",
        "phone": "+7 900 123-45-67",
        "city": "Санкт-Петербург",
        "delivery_method": "courier",
        "payment_method": "transfer",
        "address": "Невский пр., 1, кв. 5",
        "items": [{"product_id": pid, "quantity": 2}],
    }
    key = {"X-Idempotency-Key": "smoke-key-0001"}

    no_addr = dict(order_body, address=None)
    check("курьер без адреса -> 422", client.post(f"{API}/telegram/orders", json=no_addr, headers={**buyer, **key}).status_code == 422)

    short_phone = dict(order_body, phone="123")
    check("короткий телефон -> 422", client.post(f"{API}/telegram/orders", json=short_phone, headers={**buyer, **key}).status_code == 422)

    ghost = dict(order_body, items=[{"product_id": 9999, "quantity": 1}])
    check("несуществующий товар в заказе -> 400", client.post(f"{API}/telegram/orders", json=ghost, headers={**buyer, **key}).status_code == 400)

    created = client.post(f"{API}/telegram/orders", json=order_body, headers={**buyer, **key})
    check("заказ создан", created.status_code == 201, created.text)
    order = created.json()
    check("сумма посчитана на сервере", float(order["total_amount"]) == 2580.0)
    check("заказ привязан к покупателю", order["telegram_user_id"] == 5001 and order["telegram_username"] == "buyer")

    again = client.post(f"{API}/telegram/orders", json=order_body, headers={**buyer, **key})
    check("повтор с тем же ключом не создаёт дубль", again.json()["id"] == order["id"])

    texts = [p.get("text", "") for _, p in sent]
    check("админу ушло уведомление о заказе", any(f"№{order['id']}" in t and "Новый заказ" in t for t in texts))
    check("у уведомления есть кнопки", any(p.get("reply_markup") for _, p in sent if p.get("chat_id") == ADMIN_TG_ID))
    check("покупателю ушло подтверждение", any(p.get("chat_id") == 5001 for _, p in sent))

    other = make_init_data(5002, "other")
    check("чужой ключ не возвращает чужой заказ", client.post(f"{API}/telegram/orders", json=order_body, headers={**other, **key}).json()["id"] != order["id"])

    mine = client.get(f"{API}/telegram/orders", headers=buyer).json()
    check("«мои заказы» содержит только свои", [o["id"] for o in mine] == [order["id"]])

    print("Управление заказами")
    check("POST /orders без входа -> 401", client.post(f"{API}/orders", json=order_body).status_code == 401)
    check("список заказов без входа -> 401", client.get(f"{API}/orders").status_code == 401)

    listing = client.get(f"{API}/orders", headers=admin_h)
    check("админ видит заказы", listing.status_code == 200 and len(listing.json()) >= 2)
    check("поиск по @username", len(client.get(f"{API}/orders?q=buyer", headers=admin_h).json()) == 1)
    check("поиск по номеру", client.get(f"{API}/orders?q={order['id']}", headers=admin_h).json()[0]["id"] == order["id"])

    stats = client.get(f"{API}/orders/stats", headers=admin_h).json()
    check("статистика", stats["total_orders"] >= 2 and stats["pending_count"] >= 2)

    sent.clear()
    step = client.patch(f"{API}/orders/{order['id']}/status", json={"status": "confirmed"}, headers=admin_h)
    check("pending -> confirmed", step.status_code == 200 and step.json()["status"] == "confirmed")
    check("покупатель уведомлён о статусе", any(p.get("chat_id") == 5001 for _, p in sent))

    back = client.patch(f"{API}/orders/{order['id']}/status", json={"status": "pending"}, headers=admin_h)
    check("confirmed -> pending разрешено", back.status_code == 200)
    again_confirm = client.patch(f"{API}/orders/{order['id']}/status", json={"status": "confirmed"}, headers=admin_h)
    check("и обратно в confirmed", again_confirm.status_code == 200)

    print("Кнопки бота")
    body = {"status": "shipped", "actor_telegram_id": ADMIN_TG_ID}
    check("без ключа бота -> 401", client.post(f"{API}/orders/telegram/{order['id']}/status", json=body).status_code == 401)
    stranger = {"status": "shipped", "actor_telegram_id": 999}
    check("чужой Telegram ID -> 403", client.post(f"{API}/orders/telegram/{order['id']}/status", json=stranger, headers={"X-Telegram-Bot-Key": BOT_KEY}).status_code == 403)
    ok = client.post(f"{API}/orders/telegram/{order['id']}/status", json=body, headers={"X-Telegram-Bot-Key": BOT_KEY})
    check("администратор меняет статус из бота", ok.status_code == 200 and ok.json()["status"] == "shipped", ok.text)


    print("Размеры")
    sized = client.post(
        f"{API}/products",
        json={"name": "Кроссовки Nike", "slug": "nike-air", "sku": "NK-1", "price": "4500", "sizes": ["40", " 41 ", "41", "42", ""]},
        headers=admin_h,
    )
    check("товар с размерами создан, размеры очищены", sized.status_code == 201 and sized.json()["sizes"] == ["40", "41", "42"], sized.text)
    sid = sized.json()["id"]
    check("новый товар — черновик, в ВК нет", sized.json()["vk_status"] == "off" and sized.json()["vk_id"] is None)
    client.put(f"{API}/products/{sid}", json={"documents_verified": True, "is_active": True}, headers=admin_h)

    base = dict(order_body, items=[{"product_id": sid, "quantity": 1}])
    nosize = client.post(f"{API}/telegram/orders", json=base, headers={**buyer, "X-Idempotency-Key": "size-key-0001"})
    check("заказ без размера -> 400", nosize.status_code == 400 and "размер" in nosize.json()["detail"].lower(), nosize.text)
    wrong = dict(order_body, items=[{"product_id": sid, "quantity": 1, "size": "50"}])
    check("несуществующий размер -> 400", client.post(f"{API}/telegram/orders", json=wrong, headers={**buyer, "X-Idempotency-Key": "size-key-0002"}).status_code == 400)
    right = dict(order_body, items=[{"product_id": sid, "quantity": 2, "size": "41"}])
    sized_order = client.post(f"{API}/telegram/orders", json=right, headers={**buyer, "X-Idempotency-Key": "size-key-0003"})
    check("заказ с размером создан", sized_order.status_code == 201 and sized_order.json()["items"][0]["size"] == "41", sized_order.text)
    check("публичный каталог отдаёт размеры, но не служебные поля ВК",
          any(p["id"] == sid and p["sizes"] == ["40", "41", "42"] and "vk_status" not in p for p in client.get(f"{API}/telegram/products", headers=buyer).json()))
    plain_with_size = dict(order_body, items=[{"product_id": pid, "quantity": 1, "size": "L"}])
    ok_plain = client.post(f"{API}/telegram/orders", json=plain_with_size, headers={**buyer, "X-Idempotency-Key": "size-key-0004"})
    check("лишний размер у товара без размеров игнорируется", ok_plain.status_code == 201 and ok_plain.json()["items"][0]["size"] is None, ok_plain.text)

    print("ВК Маркет: отправка товаров")
    vk_calls: list[tuple[str, dict]] = []

    def fake_vk(method, params):
        vk_calls.append((method, params))
        if method == "market.add":
            return {"market_item_id": 321}
        if method == "market.getById":
            return {"count": 1, "items": [{"id": 321, "availability": 0, "photos": [{"id": 9}]}]}
        return 1

    settings.vk_enabled = True
    settings.vk_access_token = "user-token"
    settings.vk_group_id = 777
    settings.vk_market_category_id = 5
    vk_market._call = fake_vk
    vk_market.upload_main_photo = lambda url: 55

    check("ВК настроен", client.get(f"{API}/vk/status", headers=admin_h).json()["push_ready"] is True)

    with_photo = client.post(
        f"{API}/products",
        json={"name": "Куртка зимняя", "slug": "jacket", "sku": "JK-7", "price": "8900", "image_url": "https://example.com/a.jpg",
              "description": "Тёплая куртка на каждый день", "sizes": ["S", "M", "L"]},
        headers=admin_h,
    ).json()
    check("черновик не уходит в ВК", not any(m == "market.add" for m, _ in vk_calls))

    published = client.put(f"{API}/products/{with_photo['id']}", json={"documents_verified": True, "is_active": True}, headers=admin_h)
    check("публикация принята", published.status_code == 200, published.text)
    listing_vk = [p for p in client.get(f"{API}/products/admin/all", headers=admin_h).json() if p["id"] == with_photo["id"]][0]
    check("товар создан в ВК Маркете", listing_vk["vk_status"] == "synced" and listing_vk["vk_id"] == 321, listing_vk)
    add = [p for m, p in vk_calls if m == "market.add"][0]
    check("в ВК ушли владелец, цена, SKU, категория и фото",
          add["owner_id"] == -777 and add["price"] == 8900.0 and add["sku"] == "JK-7" and add["category_id"] == 5 and add["main_photo_id"] == 55, add)
    check("размеры записаны в описание в формате ВК-бота", add["description"].endswith("Размеры: S, M, L"), add["description"])

    vk_calls.clear()
    client.put(f"{API}/products/{with_photo['id']}", json={"price": "9500"}, headers=admin_h)
    edit = [p for m, p in vk_calls if m == "market.edit"]
    check("изменение цены обновляет товар в ВК (без повторной загрузки фото)", edit and edit[0]["price"] == 9500.0 and edit[0]["item_id"] == 321 and edit[0]["main_photo_id"] == 9, edit)

    vk_calls.clear()
    check("смена категории не трогает ВК", client.put(f"{API}/products/{with_photo['id']}", json={"category_id": category.json()["id"]}, headers=admin_h).status_code == 200 and not vk_calls)

    vk_calls.clear()
    client.delete(f"{API}/products/{with_photo['id']}", headers=admin_h)
    after = [p for p in client.get(f"{API}/products/admin/all", headers=admin_h).json() if p["id"] == with_photo["id"]][0]
    check("снятие с публикации удаляет товар из ВК", any(m == "market.delete" for m, _ in vk_calls) and after["vk_id"] is None and after["vk_status"] == "off", after)

    nophoto = client.post(f"{API}/products", json={"name": "Шапка вязаная", "slug": "hat", "price": "900"}, headers=admin_h).json()
    client.put(f"{API}/products/{nophoto['id']}", json={"documents_verified": True, "is_active": True}, headers=admin_h)
    err = [p for p in client.get(f"{API}/products/admin/all", headers=admin_h).json() if p["id"] == nophoto["id"]][0]
    check("без фото — понятная ошибка, а не падение", err["vk_status"] == "error" and "фото" in (err["vk_error"] or "").lower(), err)
    check("товар с ошибкой ВК всё равно продаётся в боте и Mini App", any(p["id"] == nophoto["id"] for p in client.get(f"{API}/telegram/products", headers=buyer).json()))

    print("ВК Маркет: импорт")
    vk_market.fetch_market_items = lambda: [
        {"id": 5001, "title": "Платье летнее", "description": "Лёгкое платье\nРазмеры: 42, 44, 46", "sku": "PL-1",
         "price": {"amount": "350000"}, "availability": 0, "thumb_photo": "https://example.com/p.jpg"},
        {"id": 5002, "title": "Удалённый товар", "availability": 1, "price": {"amount": "100"}},
        {"id": 321 + 1, "title": "Кроссовки Nike", "description": "x", "sku": "NK-1", "price": {"amount": "450000"}, "availability": 0},
    ]
    imported = client.post(f"{API}/vk/import", headers=admin_h)
    check("импорт выполнен", imported.status_code == 200 and imported.json()["created"] == 1 and imported.json()["linked"] == 1, imported.text)
    dress = [p for p in client.get(f"{API}/products/admin/all", headers=admin_h).json() if p["vk_id"] == 5001][0]
    check("импортированный товар: цена, размеры, SKU, опубликован", dress["price"] in ("3500.00", "3500") and dress["sizes"] == ["42", "44", "46"] and dress["sku"] == "PL-1" and dress["is_active"], dress)
    check("описание без служебной строки размеров", "Размеры" not in (dress["description"] or ""), dress["description"])
    linked = [p for p in client.get(f"{API}/products/admin/all", headers=admin_h).json() if p["id"] == sid][0]
    check("существующий товар связан по SKU, цена не перезаписана", linked["vk_id"] == 322 and str(linked["price"]).startswith("4500"), linked)
    again_import = client.post(f"{API}/vk/import", headers=admin_h).json()
    check("повторный импорт ничего не дублирует", again_import["created"] == 0 and again_import["linked"] == 0, again_import)

    settings.vk_enabled = False
    check("при выключенном ВК отправка не вызывается", client.get(f"{API}/vk/status", headers=admin_h).json()["push_ready"] is False)

    print("API для ботов")
    bot_h = {"X-Telegram-Bot-Key": BOT_KEY}
    check("каталог ботов без ключа -> 401", client.get(f"{API}/bot/products").status_code == 401)
    catalog = client.get(f"{API}/bot/products", headers=bot_h).json()
    by_article = {p["article"]: p for p in catalog}
    check("каталог ботов: артикул = SKU", "NK-1" in by_article and by_article["NK-1"]["sizes"] == ["40", "41", "42"], list(by_article))
    check("товар без SKU получает служебный ключ vk<id>/id<id>", any(a.startswith(("vk", "id")) for a in by_article), list(by_article))
    check("поиск по артикулу", client.get(f"{API}/bot/product", params={"article": "nk-1"}, headers=bot_h).json()["name"] == "Кроссовки Nike")
    check("товар по id из ВК Маркета", client.get(f"{API}/bot/product-by-vk-id", params={"vk_id": 5001}, headers=bot_h).json()["article"] == "PL-1")
    check("нет товара -> 404", client.get(f"{API}/bot/product", params={"article": "zzz"}, headers=bot_h).status_code == 404)

    vk_order_body = {"platform": "vk", "user_id": 4242, "user_name": "Иван Петров", "payment_proof": "photo-1_2",
                     "items": [{"article": "NK-1", "size": "42", "quantity": 1}]}
    key_h = {**bot_h, "X-Idempotency-Key": "bot-key-0001"}
    no_size_bot = client.post(f"{API}/bot/orders", json=dict(vk_order_body, items=[{"article": "NK-1", "quantity": 1}]), headers=key_h)
    check("заказ бота без размера -> 400", no_size_bot.status_code == 400)
    sent.clear()
    vk_order = client.post(f"{API}/bot/orders", json=vk_order_body, headers=key_h)
    check("заказ ВК-бота создан", vk_order.status_code == 201 and vk_order.json()["vk_user_id"] == 4242 and vk_order.json()["source"] == "vk_bot", vk_order.text)
    check("цена и размер зафиксированы", float(vk_order.json()["total_amount"]) == 4500.0 and vk_order.json()["items"][0]["size"] == "42")
    check("чек сохранён", vk_order.json()["payment_proof"] == "photo-1_2")
    check("повтор ключа не дублирует", client.post(f"{API}/bot/orders", json=vk_order_body, headers=key_h).json()["id"] == vk_order.json()["id"])
    check("админ Telegram получил уведомление о заказе из ВК", any("Новый заказ" in p.get("text", "") and "ВК-бот" in p.get("text", "") for _, p in sent))
    check("покупателю ВК-бота лишнее подтверждение не шлётся", not any(p.get("chat_id") == 4242 for _, p in sent))

    tg_order = client.post(f"{API}/bot/orders", json={"platform": "telegram", "user_id": 6001, "user_name": "Ольга", "username": "olga",
                           "payment_proof": "photo:AAA", "items": [{"article": "PL-1", "size": "44", "quantity": 2}]},
                           headers={**bot_h, "X-Idempotency-Key": "bot-key-0002"})
    check("заказ Telegram-бота создан", tg_order.status_code == 201 and tg_order.json()["telegram_user_id"] == 6001 and tg_order.json()["source"] == "telegram_bot", tg_order.text)

    check("список активных заказов", {o["id"] for o in client.get(f"{API}/bot/orders", headers=bot_h).json()} >= {vk_order.json()["id"], tg_order.json()["id"]})

    vk_msgs: list[tuple[int, str]] = []
    notify.send_vk_message = lambda uid, text: vk_msgs.append((uid, text))
    sent.clear()
    quiet = client.post(f"{API}/bot/orders/{vk_order.json()['id']}/status?notify=false", json={"status": "delivered"}, headers=bot_h)
    check("статус из бота, notify=false: покупателя бэкенд не беспокоит", quiet.status_code == 200 and not vk_msgs and not sent)
    loud = client.patch(f"{API}/orders/{tg_order.json()['id']}/status", json={"status": "delivered"}, headers=admin_h)
    check("доставка заказа Telegram-бота уведомляет в Telegram", loud.status_code == 200 and any(p.get("chat_id") == 6001 for _, p in sent))
    second_vk = client.post(f"{API}/bot/orders", json=dict(vk_order_body, user_id=4343), headers={**bot_h, "X-Idempotency-Key": "bot-key-0003"}).json()
    client.patch(f"{API}/orders/{second_vk['id']}/status", json={"status": "delivered"}, headers=admin_h)
    check("доставка заказа ВК из админки уведомляет в ВК", vk_msgs and vk_msgs[-1][0] == 4343, vk_msgs)
    check("из доставленного вернуться нельзя (409)", client.patch(f"{API}/orders/{second_vk['id']}/status", json={"status": "shipped"}, headers=admin_h).status_code == 409)
    check("заказы ботов видны в админке с каналом", any(o["source"] == "vk_bot" for o in client.get(f"{API}/orders", headers=admin_h).json()))

    print("Клиенты")
    people = client.get(f"{API}/orders/customers", headers=admin_h)
    check("список клиентов", people.status_code == 200 and len({c["key"] for c in people.json()}) == len(people.json()) >= 3, people.text)
    check("клиенты закрыты без входа", client.get(f"{API}/orders/customers").status_code == 401)
    total_orders = client.get(f"{API}/orders/stats", headers=admin_h).json()["total_orders"]
    check("заказы клиентов сходятся со статистикой", sum(c["orders_count"] for c in people.json()) == total_orders)

    print("Фото файлом")

    def picture(fmt="PNG", size=(2400, 1200), mode="RGBA"):
        buf = io.BytesIO()
        Image.new(mode, size, "red" if mode != "P" else 0).save(buf, fmt)
        return buf.getvalue()

    def send_photo(data, headers=admin_h):
        return client.post(f"{API}/uploads/images", files={"file": ("a.png", data, "image/png")}, headers=headers)

    photo = send_photo(picture())
    check("фото загружается", photo.status_code == 201, photo.text)
    photo_url = photo.json()["url"]
    check("ссылка полная и с публичным доменом", photo_url.startswith("https://shop.example.com/api/v1/uploads/files/"))
    served = client.get(photo_url.removeprefix("https://shop.example.com"))
    check("фото открывается без входа", served.status_code == 200 and served.headers["content-type"] == "image/jpeg")
    check("фото уменьшено до 1600", Image.open(io.BytesIO(served.content)).size == (1600, 800))
    check("загрузка без входа -> 401", send_photo(picture(), headers={}).status_code == 401)
    check("не картинка -> 400", send_photo(b"<script>alert(1)</script>").status_code == 400)
    check("битая картинка -> 400", send_photo(picture()[:200]).status_code == 400)
    check("GIF -> 400", send_photo(picture("GIF", (10, 10), "P")).status_code == 400)
    check("фото сохраняется в товаре", client.put(f"{API}/products/{pid}", json={"image_url": photo_url}, headers=admin_h).json()["image_url"] == photo_url)

    print("Импорт из Excel")

    def excel(*rows, header=("Название", "Артикул", "Цена", "Описание", "Категория", "Бренд", "Размеры", "Фото")):
        book = Workbook()
        book.active.append(header)
        for row in rows:
            book.active.append(row)
        buf = io.BytesIO()
        book.save(buf)
        return buf.getvalue()

    def send_excel(data, dry_run=False, headers=admin_h):
        return client.post(f"{API}/products/import?dry_run={str(dry_run).lower()}", files={"file": ("t.xlsx", data)}, headers=headers)

    def catalog():
        return {p["sku"] or p["name"]: p for p in client.get(f"{API}/products/admin/all", headers=admin_h).json()}

    before = catalog()
    sheet = excel(
        ("Тапочки", 1001.0, "1 290,50 ₽", "Мягкие", "Обувь импорт", "Бренд импорт", "40, 41", "https://example.com/t.jpg"),
        ("Тапочки", "T-2", 900, None, "обувь ИМПОРТ", None, 42.0, None),
        ("Без цены", "T-3", None, None, "Лишняя категория", None, None, None),
        ("Плохая цена", "T-4", "дорого", None, None, None, None, None),
        ("Повтор", "t-2", 5, None, None, None, None, None),
        ("Плохое фото", "T-5", 5, None, None, None, None, "C:/foto.jpg"),
        (None, None, None, None, None, None, None, None),
    )
    dry = send_excel(sheet, dry_run=True)
    check("проверка файла", dry.status_code == 200 and dry.json()["created"] == 2, dry.text)
    check("ошибки указывают строки", [e["row"] for e in dry.json()["errors"]] == [4, 5, 6, 7], dry.text)
    check("проверка ничего не меняет", catalog() == before and all(c["name"] != "Обувь импорт" for c in client.get(f"{API}/categories").json()))

    done = send_excel(sheet).json()
    after = catalog()
    check("новые товары созданы", done["created"] == 2 and after["1001"]["price"] == "1290.50" and after["1001"]["sizes"] == ["40", "41"] and after["T-2"]["sizes"] == ["42"], done)
    check("новые товары — черновики", not after["1001"]["is_active"] and not after["1001"]["documents_verified"])
    check("slug не совпадают", after["1001"]["slug"] != after["T-2"]["slug"])
    check("категория создана один раз и без строк с ошибками", done["new_categories"] == ["Обувь импорт"], done)
    check("повторный импорт ничего не меняет", send_excel(sheet).json()["unchanged"] == 2)

    edit = send_excel(excel((1001, 1500), ("T-2", None), header=("SKU", "Цена"))).json()
    changed = catalog()["1001"]
    check("обновление по артикулу", edit["updated"] == 1 and edit["unchanged"] == 1 and changed["price"] == "1500.00", edit)
    check("пустые столбцы не стирают данные", changed["description"] == "Мягкие" and changed["image_url"] == "https://example.com/t.jpg")

    check("не Excel -> 400", send_excel(b"hello").status_code == 400)
    check("нет заголовков -> 400", send_excel(excel(("a", "b"), header=("x", "y"))).status_code == 400)
    check("импорт без входа -> 401", send_excel(sheet, headers={}).status_code == 401)
    template = client.get(f"{API}/products/import/template", headers=admin_h)
    check("шаблон скачивается", template.status_code == 200 and load_workbook(io.BytesIO(template.content)).worksheets[0]["A1"].value == "Название")
    check("пустой шаблон -> понятная ошибка", send_excel(template.content).json().get("detail") == "В файле нет товаров")

    used = after["1001"]["category_id"]
    client.put(f"{API}/categories/{used}", json={"is_active": False}, headers=admin_h)
    check("товар в отключённой категории можно править", client.put(f"{API}/products/{after['1001']['id']}", json={"category_id": used, "price": "10"}, headers=admin_h).status_code == 200)
    check("категорию можно включить обратно", client.put(f"{API}/categories/{used}", json={"is_active": True}, headers=admin_h).json()["is_active"] is True)

    print("Остатки")

    def put_product(**fields):
        return client.put(f"{API}/products/{stock_id}", json=fields, headers=admin_h)

    def left():
        return next(p["stock"] for p in client.get(f"{API}/products/admin/all", headers=admin_h).json() if p["id"] == stock_id)

    stock_id = client.post(f"{API}/products", json={"name": "Складской", "slug": "stock-item", "sku": "ST-1", "price": "100", "stock": 3}, headers=admin_h).json()["id"]
    put_product(documents_verified=True, is_active=True)
    walker = make_init_data(7001, "walker")

    def buy(quantity, key, headers=walker):
        body = dict(order_body, items=[{"product_id": stock_id, "quantity": quantity}])
        return client.post(f"{API}/telegram/orders", json=body, headers={**headers, "X-Idempotency-Key": key})

    check("больше остатка купить нельзя (409)", buy(4, "stock-key-1").status_code == 409 and left() == 3)
    first = buy(2, "stock-key-2")
    check("заказ списывает остаток", first.status_code == 201 and left() == 1, first.text)
    check("повтор заказа не списывает дважды", buy(2, "stock-key-2").status_code == 201 and left() == 1)

    def set_order(order_id, value):
        return client.patch(f"{API}/orders/{order_id}/status", json={"status": value}, headers=admin_h)

    set_order(first.json()["id"], "cancelled")
    check("отмена возвращает остаток", left() == 3)
    set_order(first.json()["id"], "cancelled")
    check("повторная отмена не возвращает дважды", left() == 3)
    put_product(stock=1)
    check("вернуть заказ без товара на складе нельзя", set_order(first.json()["id"], "pending").status_code == 409 and left() == 1)
    put_product(stock=2)
    check("возврат заказа в работу списывает снова", set_order(first.json()["id"], "pending").status_code == 200 and left() == 0)

    check("распроданного нет у ботов", all(p["id"] != stock_id for p in client.get(f"{API}/bot/products", headers=bot_h).json()))
    check("и по артикулу -> 404", client.get(f"{API}/bot/product?article=ST-1", headers=bot_h).status_code == 404)
    check("в Mini App виден с нулём", any(p["id"] == stock_id and p["stock"] == 0 for p in client.get(f"{API}/telegram/products", headers=walker).json()))
    paid = client.post(f"{API}/bot/orders", json={"platform": "telegram", "user_id": 7002, "user_name": "Оплатил", "payment_proof": "photo:x", "items": [{"article": "ST-1", "quantity": 1}]}, headers={**bot_h, "X-Idempotency-Key": "stock-bot-1"})
    check("оплаченный в боте заказ принимается", paid.status_code == 201 and left() == -1, paid.text)

    put_product(stock=None)
    free = buy(5, "stock-key-3")
    check("без учёта остатка ограничений нет", free.status_code == 201 and left() is None)
    put_product(stock=10)
    set_order(free.json()["id"], "cancelled")
    check("отмена не добавляет то, что не списывалось", left() == 10)

    print("Массовые действия и выгрузка")
    ids = [after["1001"]["id"], after["T-2"]["id"]]
    bulk = client.post(f"{API}/products/bulk", json={"ids": ids, "action": "publish"}, headers=admin_h)
    check("публикация нескольких", bulk.status_code == 200 and bulk.json()["changed"] == 2 and all(p["is_active"] and p["documents_verified"] for p in client.get(f"{API}/products/admin/all", headers=admin_h).json() if p["id"] in ids), bulk.text)
    check("скрытие нескольких", client.post(f"{API}/products/bulk", json={"ids": ids, "action": "hide"}, headers=admin_h).json()["changed"] == 2)
    client.put(f"{API}/products/{ids[0]}", json={"description": "=1+1"}, headers=admin_h)
    exported = client.get(f"{API}/products/export", headers=admin_h)
    rows = list(load_workbook(io.BytesIO(exported.content)).worksheets[0].iter_rows(values_only=True))
    total = len(client.get(f"{API}/products/admin/all", headers=admin_h).json())
    check("выгрузка каталога", exported.status_code == 200 and sum(1 for r in rows[1:] if r[0]) == total)
    round_trip = send_excel(exported.content).json()
    check("выгрузка загружается обратно без изменений", round_trip["created"] == 0 and round_trip["updated"] == 0 and not round_trip["errors"], round_trip)
    check("остаток из Excel", send_excel(excel(("ST-1", 7), header=("Артикул", "Остаток"))).json()["updated"] == 1 and left() == 7)
    check("неверный остаток -> ошибка строки", len(send_excel(excel(("ST-1", "много"), header=("Артикул", "Остаток"))).json()["errors"]) == 1)
    check("массовые действия закрыты без входа", client.post(f"{API}/products/bulk", json={"ids": ids, "action": "hide"}).status_code == 401 and client.get(f"{API}/products/export").status_code == 401)

    print("Настройки")
    check("QR ещё не загружен", client.get(f"{API}/settings/qr", headers=admin_h).status_code == 404)
    qr = client.post(f"{API}/settings/qr", files={"file": ("qr.png", picture(size=(500, 500)))}, headers=admin_h)
    check("QR загружается туда, где его ищут боты", qr.status_code == 204 and os.path.isfile(os.path.join(TMP, "qr-code.png")), qr.text)
    check("QR виден в админке", client.get(f"{API}/settings/qr", headers=admin_h).headers["content-type"] == "image/png")
    check("QR закрыт без входа", client.post(f"{API}/settings/qr", files={"file": ("qr.png", picture())}).status_code == 401)
    check("QR удаляется", client.delete(f"{API}/settings/qr", headers=admin_h).status_code == 204 and client.get(f"{API}/settings/qr", headers=admin_h).status_code == 404)

    def change(current, new):
        return client.post(f"{API}/auth/change-password", json={"current_password": current, "new_password": new}, headers=admin_h).status_code

    check("чужой пароль не меняет", change("wrong", "new-password-123") == 400)
    check("короткий пароль отклоняется", change("correct-horse-battery", "short") == 422)
    check("пароль меняется", change("correct-horse-battery", "new-password-123") == 204 and client.post(f"{API}/auth/login", json={"username": "boss", "password": "new-password-123"}).status_code == 200)
    change("new-password-123", "correct-horse-battery")

    print("Оплата, чек, отмена и трек-номер")
    put_product(stock=5)
    owner, stranger = make_init_data(8001, "owner"), make_init_data(8002, "other")
    check("реквизиты пустые по умолчанию", client.get(f"{API}/bot/payment", headers=bot_h).json() == {"text": ""})
    check("реквизиты меняет только админ", client.put(f"{API}/settings/payment", json={"text": "x"}).status_code == 401)
    client.put(f"{API}/settings/payment", json={"text": " Карта 1111 "}, headers=admin_h)
    check("реквизиты видят боты и Mini App", client.get(f"{API}/bot/payment", headers=bot_h).json()["text"] == "Карта 1111" and client.get(f"{API}/telegram/payment", headers=owner).json() == {"text": "Карта 1111", "has_qr": False})
    check("реквизиты закрыты без входа", client.get(f"{API}/telegram/payment").status_code == 401)
    client.post(f"{API}/settings/qr", files={"file": ("qr.png", picture(size=(300, 300)))}, headers=admin_h)
    check("QR виден в Mini App", client.get(f"{API}/telegram/payment/qr", headers=owner).headers["content-type"] == "image/png")

    def mine(order_id, action, headers=owner, **kw):
        return client.post(f"{API}/telegram/orders/{order_id}/{action}", headers=headers, **kw)

    first = buy(2, "pay-key-1", owner).json()["id"]
    check("чужой заказ не отменить", mine(first, "cancel", stranger).status_code == 404 and left() == 3)
    sent.clear()
    check("покупатель отменяет новый заказ", mine(first, "cancel").json()["status"] == "cancelled" and left() == 5)
    check("админ узнаёт об отмене", any("отменил заказ" in p.get("text", "") for _, p in sent))
    check("повторная отмена -> 409", mine(first, "cancel").status_code == 409 and left() == 5)

    second = buy(1, "pay-key-2", owner).json()["id"]
    photo = lambda: {"files": {"file": ("r.png", picture(size=(400, 600)))}}
    check("чек к чужому заказу не приложить", mine(second, "receipt", stranger, **photo()).status_code == 404)
    check("не картинка и не PDF -> 400", mine(second, "receipt", files={"file": ("r.txt", b"hello")}).status_code == 400)
    sent.clear()
    check("чек принят", mine(second, "receipt", **photo()).json()["payment_proof"] == "upload")
    check("чек уходит админам", any(m == "sendPhoto" for m, _ in sent))
    check("повтор сразу -> 429", mine(second, "receipt", **photo()).status_code == 429)
    check("админ открывает чек", client.get(f"{API}/orders/{second}/receipt", headers=admin_h).headers["content-type"] == "image/jpeg")
    check("чек закрыт для всех остальных", client.get(f"{API}/orders/{second}/receipt").status_code == 401 and client.get(f"{API}/orders/{second}/receipt", headers=owner).status_code == 401)
    check("оплаченный заказ не отменить", mine(second, "cancel").status_code == 409)
    third = buy(1, "pay-key-3", owner).json()["id"]
    check("PDF принят", mine(third, "receipt", files={"file": ("r.pdf", b"%PDF-1.4 test")}).status_code == 200 and client.get(f"{API}/orders/{third}/receipt", headers=admin_h).headers["content-type"] == "application/pdf")
    set_order(third, "confirmed")
    check("подтверждённый заказ покупатель не отменит", mine(third, "cancel").status_code == 409)

    sent.clear()
    shipped = client.patch(f"{API}/orders/{third}/status", json={"status": "shipped", "tracking_number": " RA<1> "}, headers=admin_h).json()
    check("трек-номер приходит при отправке", shipped["tracking_number"] == "RA<1>" and any("RA&lt;1&gt;" in p.get("text", "") for _, p in sent))
    sent.clear()
    client.put(f"{API}/orders/{third}/tracking", json={"tracking_number": "RB2"}, headers=admin_h)
    check("новый трек-номер приходит отдельно", any("RB2" in p.get("text", "") for _, p in sent))
    check("трек-номер виден покупателю", client.get(f"{API}/telegram/orders", headers=owner).json()[0]["tracking_number"] == "RB2")

    bot_body = {"platform": "vk", "user_id": 8100, "user_name": "С адресом", "payment_proof": "photo-1_1", "items": [{"article": "ST-1", "quantity": 1}]}
    delivery = {"phone": "+7 900 000 00 00", "city": "Казань", "delivery_method": "post", "address": "Ленина 1"}
    sent.clear()
    made = client.post(f"{API}/bot/orders", json=dict(bot_body, delivery=delivery), headers={**bot_h, "X-Idempotency-Key": "bot-deliv-1"}).json()
    check("бот передаёт телефон и адрес", (made["phone"], made["city"], made["address"], made["delivery_method"]) == ("+7 900 000 00 00", "Казань", "Ленина 1", "post"))
    check("адрес есть в сообщении админу", any("Ленина 1" in p.get("text", "") and "+7 900" in p.get("text", "") for _, p in sent))
    check("без адреса доставка не принимается", client.post(f"{API}/bot/orders", json=dict(bot_body, delivery=dict(delivery, address="")), headers={**bot_h, "X-Idempotency-Key": "bot-deliv-2"}).status_code == 422)
    my = client.get(f"{API}/bot/orders/my?platform=vk&user_id=8100", headers=bot_h).json()
    check("«Мои заказы» в боте: только свои", [o["id"] for o in my] == [made["id"]])

    print("Защита входа")
    for _ in range(8):
        client.post(f"{API}/auth/login", json={"username": "boss", "password": "nope"})
    blocked = client.post(f"{API}/auth/login", json={"username": "boss", "password": "correct-horse-battery"})
    check("после серии неудач вход блокируется (429)", blocked.status_code == 429)

    print()
    if failures:
        print(f"ПРОВАЛЕНО проверок: {len(failures)}")
        for name in failures:
            print(" -", name)
        return 1

    print("Все проверки пройдены.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
