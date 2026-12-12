
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.api.routes import (
    health,
    categories,
    brands,
    products,
    orders,
    auth,
    telegram,
    bot,
    vk,
    uploads,
    shop_settings,
)
from app.services.images import uploads_path


app = FastAPI(
    title=settings.app_name,
    version="0.2.0",
    description="Backend интернет-магазина VITA STORE",
    # В production документацию API наружу не публикуем.
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

prefix = settings.api_v1_prefix

app.include_router(health.router, prefix=prefix)
app.include_router(categories.router, prefix=prefix)
app.include_router(brands.router, prefix=prefix)
app.include_router(products.router, prefix=prefix)
app.include_router(orders.router, prefix=prefix)
app.include_router(auth.router, prefix=prefix)
app.include_router(bot.router, prefix=prefix)
app.include_router(vk.router, prefix=prefix)
app.include_router(uploads.router, prefix=prefix)
app.include_router(shop_settings.router, prefix=prefix)

# Загруженные фото открыты всем: их показывают Mini App, Telegram и ВК.
app.mount(f"{prefix}/uploads/files", StaticFiles(directory=uploads_path()), name="uploads")

app.include_router(
    telegram.router,
    prefix=settings.api_v1_prefix,
)


@app.get("/")
def root():
    return {
        "name": "VITA STORE",
        "message": "API is running",
        "docs": None if settings.is_production else "/docs",
        "api": settings.api_v1_prefix,
    }
