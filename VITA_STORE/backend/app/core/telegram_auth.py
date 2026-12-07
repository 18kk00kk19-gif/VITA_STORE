
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from fastapi import Header, HTTPException, status

from app.core.config import settings


def verify_telegram_init_data(
    init_data: str,
) -> dict:
    bot_token = settings.telegram_bot_token

    if not bot_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Авторизация Telegram Mini App не настроена",
        )

    try:
        parsed_data = dict(
            parse_qsl(init_data, keep_blank_values=True)
        )

        received_hash = parsed_data.pop("hash", None)

        if not received_hash:
            raise ValueError("Missing hash")

        data_check_string = "\n".join(
            f"{key}={value}"
            for key, value in sorted(parsed_data.items())
        )

        secret_key = hmac.new(
            b"WebAppData",
            bot_token.encode(),
            hashlib.sha256,
        ).digest()

        calculated_hash = hmac.new(
            secret_key,
            data_check_string.encode(),
            hashlib.sha256,
        ).hexdigest()

        if not hmac.compare_digest(
            calculated_hash,
            received_hash,
        ):
            raise ValueError("Invalid signature")

        auth_date = int(parsed_data["auth_date"])
        current_time = int(time.time())

        # Не принимаем данные старше 24 часов
        if auth_date > current_time + 60:
            raise ValueError("Invalid auth date")

        if current_time - auth_date > 86400:
            raise ValueError("Expired auth data")

        user_data = json.loads(parsed_data["user"])

        if not isinstance(user_data, dict) or not user_data.get("id"):
            raise ValueError("Invalid Telegram user")

        return user_data

    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Недействительные данные Telegram Mini App",
        )


def require_telegram_user(
    init_data: str | None = Header(
        default=None,
        alias="X-Telegram-Init-Data",
    ),
) -> dict:
    if not init_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Отсутствуют данные авторизации Telegram",
        )

    return verify_telegram_init_data(init_data)
