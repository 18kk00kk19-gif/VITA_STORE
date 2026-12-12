"""Настройки магазина из админ-панели: QR-код СБП, который боты показывают при оплате."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.core.config import settings
from app.core.dependencies import require_admin
from app.services import images

router = APIRouter(prefix="/settings", tags=["Settings"], dependencies=[Depends(require_admin)])


def qr_path() -> Path:
    # Эту же папку боты видят как /data и берут из неё qr-code.png.
    if not settings.bots_data_dir:
        raise HTTPException(status_code=503, detail="Папка ботов не подключена к серверу")
    return Path(settings.bots_data_dir) / "qr-code.png"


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
