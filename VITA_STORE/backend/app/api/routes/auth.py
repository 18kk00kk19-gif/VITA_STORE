
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import get_current_admin
from app.core.security import create_access_token, hash_password, verify_password
from app.db import get_db
from app.models.admin import Admin
from app.schemas.auth import AdminResponse, LoginRequest, PasswordChange, TokenResponse

router = APIRouter(prefix="/auth", tags=["Authentication"])

# Неудачные попытки входа по IP (в памяти процесса; достаточно для одного сервера).
_failed_logins: dict[str, list[float]] = {}


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _recent_failures(ip: str) -> list[float]:
    cutoff = time.monotonic() - settings.login_window_seconds
    attempts = [t for t in _failed_logins.get(ip, []) if t > cutoff]

    if attempts:
        _failed_logins[ip] = attempts
    else:
        _failed_logins.pop(ip, None)

    # Не даём словарю расти бесконечно.
    if len(_failed_logins) > 10_000:
        _failed_logins.clear()

    return attempts


@router.post("/login", response_model=TokenResponse)
def login(
    data: LoginRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    ip = _client_ip(request)

    if len(_recent_failures(ip)) >= settings.login_max_attempts:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много неудачных попыток входа. Попробуйте позже.",
        )

    admin = db.query(Admin).filter(
        Admin.username == data.username
    ).first()

    if (
        admin is None
        or not admin.is_active
        or not verify_password(data.password, admin.password_hash)
    ):
        _failed_logins.setdefault(ip, []).append(time.monotonic())
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин или пароль",
        )

    _failed_logins.pop(ip, None)
    token = create_access_token(admin.id, admin.role)

    return TokenResponse(access_token=token)


@router.get("/me", response_model=AdminResponse)
def get_me(
    admin: Annotated[Admin, Depends(get_current_admin)],
):
    return admin


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    data: PasswordChange,
    request: Request,
    admin: Annotated[Admin, Depends(get_current_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    ip = _client_ip(request)

    if len(_recent_failures(ip)) >= settings.login_max_attempts:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много неудачных попыток. Попробуйте позже.",
        )

    if not verify_password(data.current_password, admin.password_hash):
        _failed_logins.setdefault(ip, []).append(time.monotonic())
        raise HTTPException(status_code=400, detail="Текущий пароль указан неверно")

    admin.password_hash = hash_password(data.new_password)
    db.commit()
