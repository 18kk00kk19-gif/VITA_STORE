from app.db import SessionLocal
from app.models.admin import Admin
from app.core.security import verify_password

db = SessionLocal()

try:
    admin = db.query(Admin).filter(Admin.username == "admin").first()

    if admin is None:
        print("Администратор не найден")
    else:
        password = input("Введи пароль администратора: ")
        result = verify_password(password, admin.password_hash)

        print("Пароль совпадает:", result)

finally:
    db.close()