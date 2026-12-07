# VITA STORE

Интернет-магазин в Telegram: Mini App для покупателей, админ-панель, API и бот.

| Папка | Что это |
|---|---|
| `backend/` | API на FastAPI + SQLAlchemy + Alembic (PostgreSQL): единая база товаров и заказов, отправка в ВК Маркет |
| `bots/` | ВК-бот (`main.py`) и Telegram-бот магазина (`tg_bot.py`): работают от общей базы через API |
| `telegram_mini_app/` | Telegram Mini App для покупателей (React + Vite) |
| `VITA_STORE_web_admin/` | Админ-панель (React + Vite): товары, размеры, ВК Маркет, заказы |
| `deploy/` | Caddy (HTTPS), сборка фронтенда, резервные копии |

**Развёртывание на сервере:** [DEPLOY.md](DEPLOY.md). **Что изменилось:** [CHANGES.md](CHANGES.md).

## Как это работает

1. Администратор добавляет товар в админке (название, цена, фото-ссылка, размеры), отмечает «Документы проверены» и «Показывать в каталоге».
2. Товар **автоматически создаётся в ВК Маркете** и становится доступен в ВК-боте, Telegram-боте и Mini App. Снятие с публикации убирает его и из Маркета.
3. Покупатель оформляет заказ в любом из каналов: в ВК-боте или Telegram-боте по чеку об оплате, в Mini App с адресом доставки.
4. Администратору в Telegram приходит сообщение с кнопками «Подтвердить / Отменить», заказ появляется в админке.
5. Покупатель получает уведомления о смене статуса там, где заказывал.

## Локальный запуск backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows PowerShell; на Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env            # Linux/macOS: cp .env.example .env
alembic upgrade head              # создаёт таблицы
python create_admin.py
uvicorn app.main:app --reload
```

Документация API: http://127.0.0.1:8000/docs (только при `APP_ENV=development`).

Проверка backend одной командой (на временной базе, ничего не отправляет в Telegram):

```bash
python smoke_test.py
```

> **Если у вас уже есть локальная база `vita_store.db`**, созданная старой версией: выполните `alembic upgrade head`.
> Если Alembic пишет, что таблицы уже существуют, значит база создана без миграций — сначала `alembic stamp e20c54c74cc6`,
> затем `alembic upgrade head`.

## Локальный запуск админки

```bash
cd VITA_STORE_web_admin
npm install
copy .env.example .env
npm run dev
```

## Mini App локально

Mini App проверяет подпись Telegram, поэтому в обычном браузере он не откроется. Для разработки нужен HTTPS-туннель
(например, Cloudflare Tunnel или ngrok) до `npm run dev`, адрес туннеля указывается в @BotFather как адрес Mini App,
а в `backend/.env` нужен `TELEGRAM_BOT_TOKEN` этого бота. Для обычной работы проще развернуть проект на сервере по [DEPLOY.md](DEPLOY.md).

## Основные эндпоинты

| Метод | Адрес | Доступ |
|---|---|---|
| POST | `/api/v1/auth/login` | вход администратора |
| GET/POST/PUT/DELETE | `/api/v1/products`, `/categories`, `/brands` | админ (чтение каталога публичное) |
| POST | `/api/v1/products/{id}/vk-sync` | админ: повторно отправить товар в ВК Маркет |
| GET / POST | `/api/v1/vk/status`, `/api/v1/vk/import` | админ: состояние интеграции / импорт из ВК Маркета |
| GET | `/api/v1/orders`, `/orders/stats`, `/orders/{id}` | админ |
| PATCH | `/api/v1/orders/{id}/status` | админ |
| GET | `/api/v1/telegram/products`, `/categories`, `/brands` | покупатель (Mini App) |
| POST/GET | `/api/v1/telegram/orders` | покупатель: создать заказ / мои заказы |
| GET/POST | `/api/v1/bot/products`, `/bot/orders`, `/bot/orders/{id}/status` | боты (ключ `X-Telegram-Bot-Key`) |
