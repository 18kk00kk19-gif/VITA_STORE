"""Фотографии товаров, загруженные файлом из админ-панели."""

import hashlib
import io
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import settings

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_SIDE = 1600
ALLOWED_FORMATS = ("JPEG", "PNG", "WEBP")


class ImageError(Exception):
    """Понятная пользователю ошибка загрузки фото."""


def uploads_path() -> Path:
    path = Path(settings.uploads_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_image(content: bytes) -> Image.Image:
    """Проверяет файл и возвращает картинку RGB со стороной до 1600 px."""
    if not content:
        raise ImageError("Файл пустой")
    if len(content) > MAX_UPLOAD_BYTES:
        raise ImageError("Фото больше 10 МБ")

    try:
        with Image.open(io.BytesIO(content), formats=ALLOWED_FORMATS) as source:
            if source.width * source.height > MAX_PIXELS:
                raise ImageError("Слишком большое разрешение фото (больше 40 мегапикселей)")

            # JPEG сразу читается уменьшенным: нужно меньше памяти.
            source.draft("RGB", (MAX_SIDE, MAX_SIDE))
            image = ImageOps.exif_transpose(source)
            image.thumbnail((MAX_SIDE, MAX_SIDE))

            if image.mode in ("RGBA", "LA", "PA", "P"):
                rgba = image.convert("RGBA")
                image = Image.new("RGB", rgba.size, "white")
                image.paste(rgba, mask=rgba.getchannel("A"))
            else:
                image = image.convert("RGB")
            return image
    except ImageError:
        raise
    except UnidentifiedImageError:
        raise ImageError("Поддерживаются фото JPG, PNG и WEBP") from None
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ImageError("Не удалось прочитать фото: файл повреждён") from None


def to_png(content: bytes) -> bytes:
    buffer = io.BytesIO()
    read_image(content).save(buffer, "PNG", optimize=True)
    return buffer.getvalue()


def to_jpeg(content: bytes) -> bytes:
    buffer = io.BytesIO()
    read_image(content).save(buffer, "JPEG", quality=85, optimize=True)
    return buffer.getvalue()


def save_image(content: bytes) -> str:
    """Сохраняет фото как JPEG и возвращает имя файла.

    Файл всегда пересохраняется: на диск не попадает ничего, кроме самой картинки,
    а вместе с метаданными удаляются и координаты съёмки.
    """
    data = to_jpeg(content)

    # Имя по содержимому: повторная загрузка того же фото не создаёт копию.
    name = hashlib.sha256(data).hexdigest()[:32] + ".jpg"
    target = uploads_path() / name
    if not target.exists():
        target.write_bytes(data)
    return name
