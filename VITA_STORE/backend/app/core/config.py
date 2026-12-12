from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_JWT_SECRET = "CHANGE_THIS_TO_A_LONG_RANDOM_SECRET"


class Settings(BaseSettings):
    app_name: str = "VITA STORE API"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"

    database_url: str = "sqlite:///./vita_store.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # JWT (админ-панель)
    jwt_secret_key: str = DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 480

    # Защита входа от подбора пароля
    login_max_attempts: int = 8
    login_window_seconds: int = 900

    # VK Market API: товары, добавленные в админке, автоматически попадают в ВК Маркет.
    # Нужен ПОЛЬЗОВАТЕЛЬСКИЙ токен администратора сообщества с правами market, photos, groups.
    vk_enabled: bool = False
    vk_access_token: str = ""
    vk_group_id: int | None = None
    vk_api_version: str = "5.199"
    # Категория ВК Маркета для новых товаров (список: метод market.getCategories)
    vk_market_category_id: int = 0
    # Токен СООБЩЕСТВА (ключ доступа сообщений): уведомления покупателям из ВК о статусе заказа
    # Читается из VK_GROUP_TOKEN или GROUP_TOKEN (так переменная названа у ВК-бота)
    vk_group_token: str = Field(
        default="",
        validation_alias=AliasChoices("VK_GROUP_TOKEN", "GROUP_TOKEN"),
    )
    # Товары, импортированные из ВК Маркета, сразу публикуются в каталоге
    vk_import_auto_publish: bool = True

    # Ключ, которым Telegram-бот подписывает свои запросы к API
    telegram_bot_api_key: str = ""
    # Токен бота от @BotFather: проверка подписи Mini App и отправка уведомлений
    telegram_bot_token: str = ""
    # Прокси для Telegram (общий с ботом), например socks5://адрес:порт
    tg_proxy_url: str = ""
    # Telegram ID администраторов через запятую: им приходят новые заказы
    telegram_admin_chat_ids: str = ""
    # Адрес Mini App (https://...), показывается в сообщениях бота
    mini_app_url: str = ""

    # Папка с фотографиями товаров, загруженными из админ-панели
    uploads_dir: str = "uploads"
    # Папка данных ботов: туда админ-панель сохраняет QR-код для оплаты
    bots_data_dir: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def public_base_url(self) -> str:
        """Публичный адрес сайта (схема и домен) из MINI_APP_URL. Пусто, если не задан."""
        parsed = urlsplit(self.mini_app_url.strip())
        return f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]

    @property
    def admin_chat_id_list(self) -> list[int]:
        result: list[int] = []
        for part in self.telegram_admin_chat_ids.split(","):
            part = part.strip()
            if part.lstrip("-").isdigit():
                result.append(int(part))
        return result

    @model_validator(mode="after")
    def check_production_secrets(self):
        # В продакшене не запускаемся со слабыми или стандартными секретами.
        if self.is_production:
            if self.jwt_secret_key == DEFAULT_JWT_SECRET or len(self.jwt_secret_key) < 32:
                raise ValueError(
                    "В production задайте JWT_SECRET_KEY длиной не менее 32 символов"
                )
            if not self.telegram_bot_token:
                raise ValueError("В production задайте TELEGRAM_BOT_TOKEN")
        return self


settings = Settings()
