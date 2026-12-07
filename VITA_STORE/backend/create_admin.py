"""Создание администратора.

Интерактивно:      python create_admin.py
Без вопросов:      ADMIN_USERNAME=... ADMIN_PASSWORD=... python create_admin.py
В Docker:          docker compose exec backend python create_admin.py

Таблицы создаёт Alembic (`alembic upgrade head`), этот скрипт их не создаёт.
"""

import os
import sys
from getpass import getpass

from sqlalchemy.exc import OperationalError, ProgrammingError

from app import models  # noqa: F401
from app.core.security import hash_password
from app.db import SessionLocal
from app.models.admin import Admin

MIN_PASSWORD_LENGTH = 10


def main() -> int:
    username = os.environ.get("ADMIN_USERNAME") or input("Логин администратора: ")
    username = username.strip()

    if not username:
        print("Ошибка: логин не может быть пустым.")
        return 1

    password = os.environ.get("ADMIN_PASSWORD")
    if password is None:
        password = getpass("Пароль: ")
        if password != getpass("Повторите пароль: "):
            print("Ошибка: пароли не совпадают.")
            return 1

    if len(password) < MIN_PASSWORD_LENGTH:
        print(f"Ошибка: пароль должен содержать не менее {MIN_PASSWORD_LENGTH} символов.")
        return 1

    db = SessionLocal()

    try:
        existing = db.query(Admin).filter(Admin.username == username).first()

        if existing:
            print("Ошибка: такой администратор уже существует.")
            return 1

        db.add(
            Admin(
                username=username,
                password_hash=hash_password(password),
                role="admin",
                is_active=True,
            )
        )
        db.commit()
        print(f"Администратор {username} успешно создан.")
        return 0

    except (OperationalError, ProgrammingError):
        db.rollback()
        print("Ошибка: таблицы не найдены. Сначала выполните: alembic upgrade head")
        return 1

    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
