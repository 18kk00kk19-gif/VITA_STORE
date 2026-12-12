"""Локальное хранилище ботов: корзины и состояние диалога.

Это временные данные, поэтому они остаются рядом с ботом. Каталог и заказы здесь НЕ хранятся:
их ведёт бэкенд VITA STORE (см. shop_client.py).

Файл можно подставить от старого ВК-бота (bot_db.sqlite): нужные таблицы и колонки
создаются/достраиваются автоматически, старые корзины сохраняются как корзины ВК.
"""

import json
import os
import sqlite3
from contextlib import contextmanager

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get('DATA_DIR') or BASE_DIR
DB_PATH = os.environ.get('LOCAL_DB_PATH') or os.path.join(DATA_DIR, 'bots_local.sqlite')


@contextmanager
def connect():
    """Соединение с базой: commit при успехе, rollback при ошибке, close всегда."""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

    with connect() as conn:
        cursor = conn.cursor()
        cursor.execute('PRAGMA journal_mode=WAL')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS carts (
                user_id INTEGER PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS cart_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                article TEXT NOT NULL,
                size TEXT NOT NULL,
                quantity INTEGER NOT NULL
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_state (
                user_id INTEGER PRIMARY KEY,
                screen TEXT NOT NULL,
                temp_item TEXT,
                pending_market TEXT
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS profiles (
                platform TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                data TEXT NOT NULL,
                PRIMARY KEY (platform, user_id)
            )
        ''')

        # id в ВК и в Telegram могут совпасть, поэтому корзины разделены по платформе.
        # Корзины из старой базы ВК-бота остаются корзинами ВК.
        try:
            cursor.execute("ALTER TABLE cart_items ADD COLUMN platform TEXT NOT NULL DEFAULT 'vk'")
        except sqlite3.OperationalError:
            pass   # колонка уже есть

        cursor.execute(
            'CREATE INDEX IF NOT EXISTS idx_cart_platform_user ON cart_items(platform, user_id)')


# ------------------------------------------------------------- состояние диалога (ВК)

def load_all_states():
    """{user_id: (screen, temp_item | None, pending_market | None)} — вызывается при старте бота."""
    with connect() as conn:
        rows = conn.execute(
            'SELECT user_id, screen, temp_item, pending_market FROM user_state'
        ).fetchall()
    states = {}
    for user_id, screen, temp, pending in rows:
        try:
            temp = json.loads(temp) if temp else None
            pending = json.loads(pending) if pending else None
        except json.JSONDecodeError:
            temp, pending = None, None
        states[user_id] = (screen, temp, pending)
    return states


def save_state(user_id, screen, temp_item=None, pending_market=None):
    """Сохраняет состояние диалога. Для «чистого» главного меню запись удаляется."""
    with connect() as conn:
        if screen == 'main' and not temp_item and not pending_market:
            conn.execute('DELETE FROM user_state WHERE user_id = ?', (user_id,))
            return
        conn.execute('''
            INSERT INTO user_state (user_id, screen, temp_item, pending_market)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                screen = excluded.screen,
                temp_item = excluded.temp_item,
                pending_market = excluded.pending_market
        ''', (
            user_id, screen,
            json.dumps(temp_item, ensure_ascii=False) if temp_item else None,
            json.dumps(pending_market, ensure_ascii=False) if pending_market else None,
        ))


# ------------------------------------------------------------- данные доставки

def load_profile(user_id, platform):
    """Телефон, город и адрес из прошлого заказа (dict) или None."""
    with connect() as conn:
        row = conn.execute(
            'SELECT data FROM profiles WHERE platform = ? AND user_id = ?', (platform, user_id)).fetchone()
    try:
        return json.loads(row[0]) if row else None
    except json.JSONDecodeError:
        return None


def save_profile(user_id, platform, profile):
    with connect() as conn:
        conn.execute(
            'INSERT INTO profiles (platform, user_id, data) VALUES (?, ?, ?) '
            'ON CONFLICT(platform, user_id) DO UPDATE SET data = excluded.data',
            (platform, user_id, json.dumps(profile, ensure_ascii=False)))


# ------------------------------------------------------------- корзина

def get_cart(user_id, platform='vk'):
    """[(article, size, quantity), ...] в порядке добавления."""
    with connect() as conn:
        return conn.execute(
            'SELECT article, size, quantity FROM cart_items '
            'WHERE user_id = ? AND platform = ? ORDER BY id',
            (user_id, platform)
        ).fetchall()


def get_cart_rows(user_id, platform):
    """[{'id', 'article', 'size', 'quantity'}, ...] — для интерфейса с кнопками (Telegram)."""
    with connect() as conn:
        rows = conn.execute(
            'SELECT id, article, size, quantity FROM cart_items '
            'WHERE user_id = ? AND platform = ? ORDER BY id',
            (user_id, platform)
        ).fetchall()
    return [{'id': r[0], 'article': r[1], 'size': r[2], 'quantity': r[3]} for r in rows]


def get_cart_row(user_id, platform, item_id):
    with connect() as conn:
        r = conn.execute(
            'SELECT id, article, size, quantity FROM cart_items '
            'WHERE id = ? AND user_id = ? AND platform = ?',
            (item_id, user_id, platform)
        ).fetchone()
    return {'id': r[0], 'article': r[1], 'size': r[2], 'quantity': r[3]} if r else None


def cart_count(user_id, platform):
    with connect() as conn:
        return conn.execute(
            'SELECT COALESCE(SUM(quantity), 0) FROM cart_items WHERE user_id = ? AND platform = ?',
            (user_id, platform)
        ).fetchone()[0]


def add_to_cart(user_id, article, size, quantity, platform='vk'):
    """Если такой же артикул с таким же размером уже есть — суммирует количество."""
    with connect() as conn:
        cursor = conn.cursor()
        if platform == 'vk':
            cursor.execute('INSERT OR IGNORE INTO carts (user_id) VALUES (?)', (user_id,))
        row = cursor.execute(
            'SELECT id FROM cart_items '
            'WHERE user_id = ? AND platform = ? AND article = ? AND LOWER(size) = LOWER(?)',
            (user_id, platform, article, size)
        ).fetchone()
        if row:
            cursor.execute('UPDATE cart_items SET quantity = quantity + ? WHERE id = ?',
                           (quantity, row[0]))
        else:
            cursor.execute(
                'INSERT INTO cart_items (user_id, platform, article, size, quantity) '
                'VALUES (?, ?, ?, ?, ?)',
                (user_id, platform, article, size, quantity))


def clear_cart(user_id, platform='vk'):
    with connect() as conn:
        conn.execute('DELETE FROM cart_items WHERE user_id = ? AND platform = ?',
                     (user_id, platform))
        if platform == 'vk':
            conn.execute('DELETE FROM carts WHERE user_id = ?', (user_id,))


def remove_cart_item(user_id, position, platform='vk'):
    """Удаляет товар по номеру в корзине (с 1). Возвращает True/False."""
    with connect() as conn:
        rows = conn.execute(
            'SELECT id FROM cart_items WHERE user_id = ? AND platform = ? ORDER BY id',
            (user_id, platform)
        ).fetchall()
        if position < 1 or position > len(rows):
            return False
        conn.execute('DELETE FROM cart_items WHERE id = ?', (rows[position - 1][0],))
        return True


def remove_cart_row(user_id, platform, item_id):
    with connect() as conn:
        cur = conn.execute('DELETE FROM cart_items WHERE id = ? AND user_id = ? AND platform = ?',
                           (item_id, user_id, platform))
        return cur.rowcount > 0


def update_cart_size(user_id, position, new_size, platform='vk'):
    """Меняет размер товара по номеру в корзине (с 1).
    Если в корзине уже есть этот артикул с новым размером — количества суммируются.
    Возвращает 'ok', 'bad_position' или 'no_size' (у товара нет размера)."""
    with connect() as conn:
        rows = conn.execute(
            'SELECT id, article, size, quantity FROM cart_items '
            'WHERE user_id = ? AND platform = ? ORDER BY id',
            (user_id, platform)
        ).fetchall()
        if position < 1 or position > len(rows):
            return 'bad_position'
        item_id, article, size, qty = rows[position - 1]
        if not size or size == '-':
            return 'no_size'
        return _apply_size(conn, user_id, platform, item_id, article, qty, new_size)


def _apply_size(conn, user_id, platform, item_id, article, qty, new_size):
    other = conn.execute(
        'SELECT id FROM cart_items '
        'WHERE user_id = ? AND platform = ? AND article = ? AND LOWER(size) = LOWER(?) AND id != ?',
        (user_id, platform, article, new_size, item_id)
    ).fetchone()
    if other:
        conn.execute('UPDATE cart_items SET quantity = quantity + ? WHERE id = ?', (qty, other[0]))
        conn.execute('DELETE FROM cart_items WHERE id = ?', (item_id,))
    else:
        conn.execute('UPDATE cart_items SET size = ? WHERE id = ?', (new_size, item_id))
    return 'ok'


def update_cart_row_size(user_id, platform, item_id, new_size):
    with connect() as conn:
        row = conn.execute(
            'SELECT article, quantity FROM cart_items WHERE id = ? AND user_id = ? AND platform = ?',
            (item_id, user_id, platform)).fetchone()
        if not row:
            return False
        _apply_size(conn, user_id, platform, item_id, row[0], row[1], new_size)
        return True


def update_cart_quantity(user_id, position, new_qty, platform='vk'):
    """Меняет количество товара по номеру в корзине (с 1). Возвращает True/False."""
    with connect() as conn:
        rows = conn.execute(
            'SELECT id FROM cart_items WHERE user_id = ? AND platform = ? ORDER BY id',
            (user_id, platform)
        ).fetchall()
        if position < 1 or position > len(rows):
            return False
        conn.execute('UPDATE cart_items SET quantity = ? WHERE id = ?',
                     (new_qty, rows[position - 1][0]))
        return True


def change_cart_row_quantity(user_id, platform, item_id, delta, max_qty=99):
    """Меняет количество на delta; при 0 и меньше позиция удаляется."""
    with connect() as conn:
        row = conn.execute(
            'SELECT quantity FROM cart_items WHERE id = ? AND user_id = ? AND platform = ?',
            (item_id, user_id, platform)).fetchone()
        if not row:
            return False
        new_qty = min(row[0] + delta, max_qty)
        if new_qty <= 0:
            conn.execute('DELETE FROM cart_items WHERE id = ?', (item_id,))
        else:
            conn.execute('UPDATE cart_items SET quantity = ? WHERE id = ?', (new_qty, item_id))
        return True
