from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin
from app.db import get_db
from app.services import vk_market

router = APIRouter(prefix="/vk", tags=["VK Market"], dependencies=[Depends(require_admin)])


@router.get("/status")
def vk_status():
    """Что настроено для работы с ВК Маркетом (для подсказок в админ-панели)."""
    return vk_market.status_info()


@router.post("/import")
def vk_import(db: Session = Depends(get_db)):
    """Разовый импорт товаров из ВК Маркета в систему. Уже связанные товары не меняются."""
    if not vk_market.can_import():
        raise HTTPException(
            status_code=400,
            detail="ВК не настроен: проверьте " + ", ".join(vk_market.status_info()["missing"]),
        )

    try:
        return vk_market.import_from_vk(db)
    except vk_market.VkError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
