"""Настройки, которые меняют в админ-панели."""

from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import ShopSetting

PAYMENT_TEXT = "payment_text"


def get_value(db: Session, key: str) -> str:
    row = db.get(ShopSetting, key)
    return row.value if row else ""


def set_value(db: Session, key: str, value: str) -> None:
    db.merge(ShopSetting(key=key, value=value))
    db.commit()


def qr_path() -> Path | None:
    """QR-код лежит в папке ботов: они видят её как /data. None — папка не подключена."""
    return Path(settings.bots_data_dir) / "qr-code.png" if settings.bots_data_dir else None


def has_qr() -> bool:
    path = qr_path()
    return path is not None and path.is_file()
