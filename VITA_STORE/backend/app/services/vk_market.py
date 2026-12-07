"""Интеграция с ВК Маркетом.

Главным источником каталога является VITA STORE. Когда администратор публикует или меняет товар,
он автоматически создаётся/обновляется в ВК Маркете; при снятии с публикации — удаляется из Маркета.
Существующие товары Маркета можно один раз импортировать в систему.

Размеры и артикул пишутся в описание/SKU товара в том же формате, который понимает ВК-бот
(«Размеры: 40, 41, 42», поле SKU).
"""

import ipaddress
import logging
import re
import socket
import threading
import time
import urllib.parse

import requests
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db import SessionLocal
from app.models import Product

log = logging.getLogger("vita.vk")

API_URL = "https://api.vk.com/method/"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_REDIRECTS = 3
RATE_LIMIT_CODE = 6

NO_SIZE_WORDS = {"-", "—", "–", "нет", "б/р", "без размера", "one size", "onesize"}

# Одновременно выполняется только одна синхронизация: два быстрых сохранения подряд
# не должны создать два товара в Маркете.
_sync_lock = threading.Lock()


class VkError(Exception):
    """Понятная пользователю ошибка работы с ВК."""


# ------------------------------------------------------------------ состояние

def can_import() -> bool:
    return bool(settings.vk_enabled and settings.vk_access_token and settings.vk_group_id)


def can_push() -> bool:
    return bool(can_import() and settings.vk_market_category_id)


def status_info() -> dict:
    return {
        "enabled": bool(settings.vk_enabled),
        "import_ready": can_import(),
        "push_ready": can_push(),
        "missing": [
            name
            for name, ok in (
                ("VK_ENABLED", settings.vk_enabled),
                ("VK_ACCESS_TOKEN", bool(settings.vk_access_token)),
                ("VK_GROUP_ID", bool(settings.vk_group_id)),
                ("VK_MARKET_CATEGORY_ID", bool(settings.vk_market_category_id)),
            )
            if not ok
        ],
    }


# ------------------------------------------------------------------ вызовы API

def _call(method: str, params: dict):
    data = {
        **params,
        "access_token": settings.vk_access_token,
        "v": settings.vk_api_version,
    }

    for attempt in range(4):
        try:
            payload = requests.post(API_URL + method, data=data, timeout=25).json()
        except (requests.RequestException, ValueError) as exc:
            raise VkError(f"{method}: нет связи с ВК ({type(exc).__name__})") from None

        error = payload.get("error")

        if not error:
            return payload.get("response")

        # Слишком частые запросы: подождать и повторить.
        if error.get("error_code") == RATE_LIMIT_CODE and attempt < 3:
            time.sleep(0.7)
            continue

        raise VkError(
            f"{method}: {error.get('error_msg', 'ошибка')} (код {error.get('error_code')})"
        )

    raise VkError(f"{method}: превышен лимит запросов ВК")


# ------------------------------------------------------------------ фото

def _check_public_host(hostname: str, port: int) -> None:
    """Не даём заставить сервер обращаться к внутренней сети через ссылку на фото."""
    try:
        infos = socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP)
    except OSError:
        raise VkError("Не удалось определить адрес фото") from None

    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise VkError("Ссылка на фото ведёт во внутреннюю сеть")


def _download_image(url: str) -> bytes:
    current = url

    for _ in range(MAX_REDIRECTS + 1):
        parsed = urllib.parse.urlparse(current)

        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise VkError("Некорректная ссылка на фото")

        _check_public_host(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))

        try:
            response = requests.get(current, timeout=20, stream=True, allow_redirects=False)
        except requests.RequestException:
            raise VkError("Не удалось скачать фото по ссылке") from None

        if response.status_code in (301, 302, 303, 307, 308):
            current = urllib.parse.urljoin(current, response.headers.get("Location", ""))
            response.close()
            continue

        if response.status_code != 200:
            response.close()
            raise VkError(f"Фото недоступно по ссылке (HTTP {response.status_code})")

        if not response.headers.get("Content-Type", "").lower().startswith("image/"):
            response.close()
            raise VkError("По ссылке находится не изображение")

        content = b""
        for chunk in response.iter_content(65536):
            content += chunk
            if len(content) > MAX_IMAGE_BYTES:
                response.close()
                raise VkError("Фото больше 10 МБ")

        return content

    raise VkError("Слишком много перенаправлений при загрузке фото")


def upload_main_photo(image_url: str) -> int:
    """Скачивает фото по ссылке и загружает в ВК как главное фото товара. Возвращает id фото."""
    content = _download_image(image_url)

    server = _call(
        "photos.getMarketUploadServer",
        {"group_id": settings.vk_group_id, "main_photo": 1},
    )

    try:
        uploaded = requests.post(
            server["upload_url"],
            files={"file": ("photo.jpg", content)},
            timeout=40,
        ).json()
    except (requests.RequestException, ValueError, KeyError):
        raise VkError("Не удалось загрузить фото в ВК") from None

    if "photo" not in uploaded:
        raise VkError("ВК не принял фото (проверьте размер: не меньше 400×400 пикселей)")

    save_params = {
        "group_id": settings.vk_group_id,
        "photo": uploaded["photo"],
        "server": uploaded["server"],
        "hash": uploaded["hash"],
    }
    if uploaded.get("crop_data"):
        save_params["crop_data"] = uploaded["crop_data"]
        save_params["crop_hash"] = uploaded.get("crop_hash", "")

    saved = _call("photos.saveMarketPhoto", save_params)
    return int(saved[0]["id"])


# ------------------------------------------------------------------ товар -> ВК

def build_description(product: Product) -> str:
    text = (product.description or "").strip()

    # Служебные строки формируем заново, чтобы они не дублировались.
    text = re.sub(r"^[ \t]*Размеры?[ \t]*:.*$", "", text, flags=re.IGNORECASE | re.MULTILINE).strip()
    text = text[:3800]

    if len(text) < 10:
        text = f"{text} {product.name}".strip()
    if len(text) < 10:
        text += " — подробности уточняйте у менеджера"

    if product.sizes:
        text += "\n\nРазмеры: " + ", ".join(product.sizes)

    return text


def _market_params(product: Product) -> dict:
    name = product.name.strip()[:100]

    if len(name) < 4:
        raise VkError("Название для ВК Маркета должно быть не короче 4 символов")

    params = {
        "owner_id": -int(settings.vk_group_id),
        "name": name,
        "description": build_description(product),
        "category_id": settings.vk_market_category_id,
        "price": float(product.price),
    }

    if product.sku:
        params["sku"] = product.sku[:50]

    return params


def _existing_item(vk_id: int) -> dict | None:
    """Товар в Маркете или None, если его там уже нет (удалён вручную)."""
    result = _call(
        "market.getById",
        {"item_ids": f"-{settings.vk_group_id}_{vk_id}", "extended": 1},
    )

    items = (result or {}).get("items") or []

    if not items or items[0].get("availability") == 1:   # 1 — товар удалён
        return None

    return items[0]


def _push_product(product: Product) -> None:
    if not product.image_url:
        raise VkError("Для ВК Маркета нужно фото: укажите ссылку на изображение товара")

    params = _market_params(product)
    existing = _existing_item(product.vk_id) if product.vk_id else None

    photo_id = None

    # Фото перезагружаем только если ссылка изменилась.
    if existing and product.vk_image_url == product.image_url:
        photos = existing.get("photos") or []
        if photos:
            photo_id = photos[0].get("id")

    if photo_id is None:
        photo_id = upload_main_photo(product.image_url)

    params["main_photo_id"] = photo_id

    if existing:
        _call("market.edit", {**params, "item_id": product.vk_id})
    else:
        result = _call("market.add", params)
        product.vk_id = int(result["market_item_id"])

    product.vk_image_url = product.image_url


def _delete_from_vk(product: Product) -> None:
    if product.vk_id and _existing_item(product.vk_id):
        _call("market.delete", {"owner_id": -int(settings.vk_group_id), "item_id": product.vk_id})

    product.vk_id = None
    product.vk_image_url = None


def sync_product_to_vk(product_id: int) -> None:
    """Приводит ВК Маркет в соответствие с товаром. Запускается в фоне после изменений."""
    with _sync_lock:
        with SessionLocal() as db:
            product = db.get(Product, product_id)

            if product is None:
                return

            if not can_push():
                # ВК не настроен: тихо отмечаем, что в Маркете товара нет.
                if product.vk_status == "pending":
                    product.vk_status = "off"
                    db.commit()
                return

            try:
                if product.is_active and product.documents_verified:
                    _push_product(product)
                    product.vk_status = "synced"
                else:
                    _delete_from_vk(product)
                    product.vk_status = "off"

                product.vk_error = None

            except VkError as exc:
                db.rollback()
                product = db.get(Product, product_id)
                product.vk_status = "error"
                product.vk_error = str(exc)[:300]

            except Exception:
                log.exception("Ошибка синхронизации товара %s с ВК", product_id)
                db.rollback()
                product = db.get(Product, product_id)
                product.vk_status = "error"
                product.vk_error = "Непредвиденная ошибка, подробности в журнале сервера"

            db.commit()


# ------------------------------------------------------------------ ВК -> система (импорт)

def parse_sizes(description: str | None) -> list[str]:
    match = re.search(
        r"^[ \t]*Размеры?[ \t]*:[ \t]*(.+)$", description or "", re.IGNORECASE | re.MULTILINE
    )
    if not match:
        return []

    sizes: list[str] = []
    for part in re.split(r"[,;]", match.group(1)):
        part = part.strip()
        if part and len(part) <= 20 and part not in sizes and part.casefold() not in NO_SIZE_WORDS:
            sizes.append(part)

    return sizes


def fetch_market_items() -> list[dict]:
    items: list[dict] = []
    offset = 0

    while True:
        result = _call(
            "market.get",
            {"owner_id": -int(settings.vk_group_id), "count": 200, "offset": offset, "extended": 1},
        )
        batch = (result or {}).get("items") or []
        items.extend(batch)
        offset += len(batch)

        if not batch or offset >= (result or {}).get("count", 0):
            break

        time.sleep(0.4)

    return items


def _item_sku(item: dict) -> str | None:
    sku = str(item.get("sku") or "").strip()

    if sku.lower() == "none":
        sku = ""

    if not sku:
        found = re.search(
            r"Артикул[ \t]*[:№-]?[ \t]*([\w./-]+)", str(item.get("description") or ""), re.IGNORECASE
        )
        sku = found.group(1) if found else ""

    return sku[:80] or None


def _item_image(item: dict) -> str | None:
    photos = item.get("photos") or []

    if photos:
        sizes = photos[0].get("sizes") or []
        if sizes:
            best = max(sizes, key=lambda s: (s.get("width") or 0) * (s.get("height") or 0))
            if best.get("url"):
                return str(best["url"])[:500]

    thumb = item.get("thumb_photo")
    return str(thumb)[:500] if thumb else None


def import_from_vk(db: Session) -> dict:
    """Переносит товары ВК Маркета в систему. Уже связанные товары не перезаписываются.

    Порядок сопоставления: id в Маркете -> SKU -> точное совпадение названия.
    """
    created = linked = skipped = failed = 0

    for item in fetch_market_items():
        try:
            vk_id = int(item["id"])

            if item.get("availability") == 1:   # удалённый товар
                skipped += 1
                continue

            if db.scalar(select(Product.id).where(Product.vk_id == vk_id)) is not None:
                skipped += 1
                continue

            title = str(item.get("title") or "Товар").strip()[:180]
            sku = _item_sku(item)
            image = _item_image(item)

            target = None

            if sku:
                target = db.scalar(select(Product).where(Product.sku == sku))

            if target is None:
                target = db.scalar(
                    select(Product).where(
                        func.lower(Product.name) == title.lower(), Product.vk_id.is_(None)
                    )
                )

            if target is not None:
                if target.vk_id is not None:
                    skipped += 1
                    continue
                target.vk_id = vk_id
                target.vk_status = "synced"
                target.vk_error = None
                target.vk_image_url = target.image_url or image
                linked += 1
                db.commit()
                continue

            try:
                price = int((item.get("price") or {}).get("amount", 0)) // 100
            except (TypeError, ValueError):
                price = 0

            description = re.sub(
                r"^[ \t]*Размеры?[ \t]*:.*$", "", str(item.get("description") or ""),
                flags=re.IGNORECASE | re.MULTILINE,
            ).strip()

            publish = bool(settings.vk_import_auto_publish)

            db.add(
                Product(
                    name=title,
                    slug=f"vk-{vk_id}",
                    sku=sku,
                    description=description or None,
                    price=price,
                    currency="RUB",
                    image_url=image,
                    sizes=parse_sizes(item.get("description")) or None,
                    is_active=publish,
                    documents_verified=publish,
                    vk_id=vk_id,
                    vk_status="synced",
                    vk_image_url=image,
                )
            )
            db.commit()
            created += 1

        except Exception:
            db.rollback()
            failed += 1
            log.exception("Не удалось импортировать товар ВК: %s", item.get("id"))

    return {"created": created, "linked": linked, "skipped": skipped, "failed": failed}
