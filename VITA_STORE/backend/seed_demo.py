from decimal import Decimal

from app.core.config import settings
from app.db import SessionLocal
from app.models import Brand, Category, Product

# Демо-товар публикуется в каталоге сразу, поэтому в production его добавлять нельзя.
if settings.is_production:
    raise SystemExit("seed_demo.py нельзя запускать при APP_ENV=production")

# Таблицы создаёт Alembic: сначала выполните `alembic upgrade head`.

with SessionLocal() as db:
    category_data = [
        ("Витамины", "vitamins"),
        ("Минералы", "minerals"),
        ("Омега-3", "omega-3"),
        ("Коллаген", "collagen"),
        ("Спортивное питание", "sports-nutrition"),
        ("Растительные добавки", "herbal"),
    ]
    categories = {}
    for name, slug in category_data:
        obj = db.query(Category).filter_by(slug=slug).first()
        if not obj:
            obj = Category(name=name, slug=slug)
            db.add(obj)
        categories[slug] = obj

    brand = db.query(Brand).filter_by(name="Demo Nutrition").first()
    if not brand:
        brand = Brand(name="Demo Nutrition", country="Не указано")
        db.add(brand)

    db.flush()

    demo = db.query(Product).filter_by(slug="demo-vitamin-d3").first()
    if not demo:
        demo = Product(
            name="Vitamin D3 — демонстрационный товар",
            slug="demo-vitamin-d3",
            sku="DEMO-D3-001",
            description="Тестовая запись. Не является предложением к продаже.",
            price=Decimal("1290.00"),
            currency="RUB",
            is_active=True,
            documents_verified=True,
            category_id=categories["vitamins"].id,
            brand_id=brand.id,
        )
        db.add(demo)

    db.commit()

print("Demo data inserted.")
