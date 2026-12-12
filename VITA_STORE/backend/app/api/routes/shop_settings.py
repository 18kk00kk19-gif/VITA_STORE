"""Настройки магазина из админ-панели: реквизиты и QR-код СБП для оплаты."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin
from app.db import get_db
from app.services import images
from app.services import shop_settings as store

router = APIRouter(prefix="/settings", tags=["Settings"], dependencies=[Depends(require_admin)])


class PaymentText(BaseModel):
    # Подпись к фото в Telegram ограничена 1024 символами
    text: str = Field(default="", max_length=900)


@router.get("/payment", response_model=PaymentText)
def get_payment(db: Session = Depends(get_db)):
    return PaymentText(text=store.get_value(db, store.PAYMENT_TEXT))


@router.put("/payment", response_model=PaymentText)
def save_payment(data: PaymentText, db: Session = Depends(get_db)):
    text = data.text.strip()
    store.set_value(db, store.PAYMENT_TEXT, text)
    return PaymentText(text=text)


def qr_path() -> Path:
    path = store.qr_path()
    if path is None:
        raise HTTPException(status_code=503, detail="Папка ботов не подключена к серверу")
    return path


@router.get("/qr")
def get_qr():
    path = qr_path()
    if not path.is_file():
        raise HTTPException(status_code=404, detail="QR-код не загружен")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/qr", status_code=status.HTTP_204_NO_CONTENT)
def upload_qr(file: UploadFile):
    path = qr_path()
    try:
        data = images.to_png(file.file.read(images.MAX_UPLOAD_BYTES + 1))
    except images.ImageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    # Через временный файл: бот никогда не прочитает QR-код наполовину записанным.
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


@router.delete("/qr", status_code=status.HTTP_204_NO_CONTENT)
def delete_qr():
    qr_path().unlink(missing_ok=True)
