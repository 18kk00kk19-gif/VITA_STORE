"""Импорт товаров из Excel (.xlsx)."""

import io
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import Brand, Category, Product
from app.schemas.catalog import clean_sizes

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000
MAX_PRICE = Decimal("99999999.99")

COLUMNS = ["Название", "Артикул", "Цена", "Описание", "Категория", "Бренд", "Размеры", "Остаток", "Фото"]

# Заголовок столбца (в нижнем регистре) -> поле
HEADERS = {
    "название": "name", "наименование": "name", "товар": "name", "name": "name",
    "артикул": "sku", "sku": "sku", "код": "sku",
    "цена": "price", "стоимость": "price", "price": "price",
    "описание": "description", "description": "description",
    "категория": "category", "category": "category",
    "бренд": "brand", "производитель": "brand", "brand": "brand",
    "размеры": "sizes", "размер": "sizes", "sizes": "sizes",
    "остаток": "stock", "количество": "stock", "stock": "stock",
    "фото": "image_url", "ссылка на фото": "image_url", "изображение": "image_url", "image_url": "image_url",
}

TRANSLIT = dict(zip(
    "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
    ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s",
     "t", "u", "f", "h", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya"],
))


class ImportFileError(Exception):
    """Файл целиком не подходит для импорта."""


class RowError(Exception):
    """Ошибка в одной строке: остальные строки импортируются."""


@dataclass
class ImportResult:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    new_categories: list[str] = field(default_factory=list)
    new_brands: list[str] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    changed_products: list[Product] = field(default_factory=list)


def make_slug(text: str, limit: int) -> str:
    latin = "".join(TRANSLIT.get(char, char) for char in text.lower())
    return re.sub(r"[^a-z0-9]+", "-", latin).strip("-")[:limit].strip("-") or "item"


def unique_slug(text: str, taken: set[str], limit: int) -> str:
    base = make_slug(text, limit - 6)
    slug, number = base, 2
    while slug in taken:
        slug = f"{base}-{number}"
        number += 1
    taken.add(slug)
    return slug


def cell_text(value) -> str:
    if value is None:
        return ""
    # Excel хранит числовые артикулы и размеры как 42.0
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def parse_price(value) -> Decimal:
    text = re.sub(r"\s", "", cell_text(value)).lower()
    text = re.sub(r"(руб\.?|₽|р\.?)$", "", text)
    if "," in text and "." in text:
        text = text.replace(",", "")
    text = text.replace(",", ".")
    try:
        price = Decimal(text)
        if not price.is_finite():
            raise InvalidOperation
        price = price.quantize(Decimal("0.01"))
    except InvalidOperation:
        raise RowError(f"Не удалось прочитать цену «{cell_text(value)[:30]}»") from None
    if not 0 <= price <= MAX_PRICE:
        raise RowError("Цена вне допустимых границ")
    return price


def parse_stock(value) -> int:
    text = cell_text(value).replace(" ", "")
    if not text.isdecimal() or int(text) > 1_000_000:
        raise RowError(f"Остаток должен быть целым числом от 0, а указано «{cell_text(value)[:30]}»")
    return int(text)


def read_rows(content: bytes) -> list[tuple[int, dict]]:
    if len(content) > MAX_FILE_BYTES:
        raise ImportFileError("Файл больше 5 МБ")

    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (InvalidFileException, zipfile.BadZipFile, KeyError, ValueError, OSError):
        raise ImportFileError("Не удалось открыть файл. Нужен Excel в формате .xlsx") from None

    try:
        rows = workbook.worksheets[0].iter_rows(values_only=True)
        header = next(rows, None) or ()
        fields = [HEADERS.get(cell_text(title).lower().rstrip(" *")) for title in header]

        if "name" not in fields and "sku" not in fields:
            raise ImportFileError("В первой строке нужны заголовки столбцов, например «Название» и «Цена»")
        if any(fields.count(name) > 1 for name in set(fields) - {None}):
            raise ImportFileError("Один и тот же столбец указан дважды: оставьте один")

        result = []
        for number, row in enumerate(rows, start=2):
            values = {name: value for name, value in zip(fields, row) if name and cell_text(value)}
            if not values:
                continue
            if len(result) >= MAX_ROWS:
                raise ImportFileError(f"В файле больше {MAX_ROWS} товаров: разделите его на части")
            result.append((number, values))
    finally:
        workbook.close()

    if not result:
        raise ImportFileError("В файле нет товаров")
    return result


def limited(values: dict, key: str, limit: int, title: str) -> str | None:
    text = cell_text(values.get(key))
    if len(text) > limit:
        raise RowError(f"{title}: больше {limit} символов")
    return text or None


def import_products(db: Session, content: bytes, dry_run: bool = False) -> ImportResult:
    """Создаёт и обновляет товары. Строки с ошибками пропускаются.

    Товар ищется по артикулу, а если он не указан — по точному названию.
    Пустые ячейки не стирают данные существующего товара. Новые товары создаются
    черновиками: публикация возможна только после проверки документов.
    """
    rows = read_rows(content)
    result = ImportResult()

    products = db.scalars(select(Product)).all()
    by_sku = {p.sku.lower(): p for p in products if p.sku}
    by_name: dict[str, list[Product]] = defaultdict(list)
    for product in products:
        by_name[product.name.casefold()].append(product)
    product_slugs = {p.slug for p in products}

    categories = {c.name.casefold(): c for c in db.scalars(select(Category))}
    category_slugs = {c.slug for c in categories.values()}
    brands = {b.name.casefold(): b for b in db.scalars(select(Brand))}
    seen: dict[int, int] = {}  # id(товара) -> строка файла

    for number, values in rows:
        try:
            name = limited(values, "name", 180, "Название")
            sku = limited(values, "sku", 80, "Артикул")
            image_url = limited(values, "image_url", 500, "Ссылка на фото")
            category_name = limited(values, "category", 120, "Категория")
            brand_name = limited(values, "brand", 120, "Бренд")
            price = parse_price(values["price"]) if "price" in values else None

            if image_url and not re.match(r"https?://\S+$", image_url):
                raise RowError("Фото: нужна ссылка, начинающаяся с https://")

            changes: dict = {}
            if name:
                changes["name"] = name
            if price is not None:
                changes["price"] = price
            if image_url:
                changes["image_url"] = image_url
            if "stock" in values:
                changes["stock"] = parse_stock(values["stock"])
            if "description" in values:
                changes["description"] = cell_text(values["description"])
            if "sizes" in values:
                try:
                    changes["sizes"] = clean_sizes(re.split(r"[,;]", cell_text(values["sizes"]))) or None
                except ValueError as exc:
                    raise RowError(str(exc)) from None

            if sku:
                product = by_sku.get(sku.lower())
            else:
                same_name = by_name.get((name or "").casefold(), [])
                if len(same_name) > 1:
                    raise RowError("Есть несколько товаров с таким названием: укажите артикул")
                product = same_name[0] if same_name else None

            if product is not None and id(product) in seen:
                raise RowError(f"Этот товар уже есть в строке {seen[id(product)]}")
            if product is None and not name:
                raise RowError("Не указано название")
            if product is None and price is None:
                raise RowError("Не указана цена")

            category = categories.get(category_name.casefold()) if category_name else None
            brand = brands.get(brand_name.casefold()) if brand_name else None
            if category is not None and not category.is_active:
                raise RowError(f"Категория «{category.name}» отключена")
            if brand is not None and not brand.is_active:
                raise RowError(f"Бренд «{brand.name}» отключён")
        except RowError as exc:
            result.errors.append({"row": number, "message": str(exc)})
            continue

        # Справочники пополняются только для принятых строк.
        if category_name and category is None:
            category = Category(
                name=category_name,
                slug=unique_slug(category_name, category_slugs, 140),
                is_active=True,
            )
            db.add(category)
            categories[category_name.casefold()] = category
            result.new_categories.append(category_name)
        if brand_name and brand is None:
            brand = Brand(name=brand_name, is_active=True)
            db.add(brand)
            brands[brand_name.casefold()] = brand
            result.new_brands.append(brand_name)

        if category is not None:
            changes["category"] = category
        if brand is not None:
            changes["brand"] = brand

        if product is None:
            product = Product(
                sku=sku,
                slug=unique_slug(name, product_slugs, 200),
                currency="RUB",
                is_active=False,
                documents_verified=False,
                **changes,
            )
            db.add(product)
            if sku:
                by_sku[sku.lower()] = product
            by_name[name.casefold()].append(product)
            result.created += 1
        else:
            changed = False
            for key, value in changes.items():
                if getattr(product, key) != value:
                    setattr(product, key, value)
                    changed = True
            if changed:
                result.updated += 1
                result.changed_products.append(product)
            else:
                result.unchanged += 1
        seen[id(product)] = number

    if dry_run:
        db.rollback()
        result.changed_products = []
    else:
        db.commit()
    return result


def export_products(db: Session) -> bytes:
    products = db.scalars(
        select(Product).options(joinedload(Product.category), joinedload(Product.brand)).order_by(Product.id)
    )
    return build_workbook([
        (
            product.name,
            product.sku,
            product.price,
            product.description,
            product.category.name if product.category else None,
            product.brand.name if product.brand else None,
            ", ".join(product.sizes or []),
            # Перепродажу (минус) в файл не пишем: импорт принимает остаток от нуля.
            max(product.stock, 0) if product.stock is not None else None,
            product.image_url,
        )
        for product in products
    ])


def build_template() -> bytes:
    return build_workbook([])


def build_workbook(rows: list[tuple]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Товары"
    sheet.append(COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for letter, width in zip("ABCDEFGHI", (32, 16, 12, 44, 20, 20, 20, 12, 44)):
        sheet.column_dimensions[letter].width = width
    for number, values in enumerate(rows, start=2):
        for column, value in enumerate(values, start=1):
            if isinstance(value, str):
                value = ILLEGAL_CHARACTERS_RE.sub("", value)
            cell = sheet.cell(row=number, column=column, value=value)
            if isinstance(value, str):
                cell.data_type = "s"  # текст вида «=...» не должен стать формулой
    for row in range(2, max(502, len(rows) + 102)):
        # Текстовый формат: артикулы вида 00123 не теряют нули.
        sheet.cell(row=row, column=2).number_format = "@"
        sheet.cell(row=row, column=7).number_format = "@"
    sheet.freeze_panes = "A2"

    help_sheet = workbook.create_sheet("Как заполнять")
    for line in (
        ("Столбец", "Что писать"),
        ("Название", "Обязательно для нового товара"),
        ("Артикул", "По нему находится уже существующий товар. Если пусто, поиск идёт по названию"),
        ("Цена", "Обязательно для нового товара. Например: 1290 или 1290,50"),
        ("Категория, Бренд", "Если такого названия ещё нет, оно будет создано"),
        ("Размеры", "Через запятую: 40, 41, 42"),
        ("Остаток", "Целое число. Пусто: учёт не ведётся, товар продаётся без ограничений"),
        ("Фото", "Ссылка https://… Фото файлом добавляется в карточке товара"),
        ("", ""),
        ("Важно", "Пустая ячейка не стирает данные существующего товара"),
        ("", "Новые товары создаются черновиками: опубликуйте их после проверки документов"),
    ):
        help_sheet.append(line)
    help_sheet.column_dimensions["A"].width = 22
    help_sheet.column_dimensions["B"].width = 90

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
