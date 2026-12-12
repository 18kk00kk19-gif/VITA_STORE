from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, status
from pydantic import BaseModel

from app.core.config import settings
from app.core.dependencies import require_admin
from app.services import images

router = APIRouter(prefix="/uploads", tags=["Uploads"])


class ImageOut(BaseModel):
    url: str


@router.post(
    "/images",
    response_model=ImageOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def upload_image(request: Request, file: UploadFile):
    """Сохраняет фото товара и возвращает полную ссылку: её открывают Mini App, Telegram и ВК."""
    try:
        name = images.save_image(file.file.read(images.MAX_UPLOAD_BYTES + 1))
    except images.ImageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    base = settings.public_base_url or str(request.base_url).rstrip("/")
    return ImageOut(url=f"{base}{settings.api_v1_prefix}/uploads/files/{name}")
