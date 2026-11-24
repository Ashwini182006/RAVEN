from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pymongo.errors import DuplicateKeyError

from ..config import Settings
from ..dependencies import get_current_user, get_database, get_settings, require_same_origin
from ..ai_usage_service import free_ai_usage_status
from ..schemas import AuthResponse, LoginRequest, RegisterRequest, UserResponse
from ..security import create_session_token, hash_password, read_session_token, verify_password

router = APIRouter(prefix="/auth", tags=["authentication"])
SESSION_COOKIE = "raven_session"


def _user_response(document: dict[str, Any]) -> UserResponse:
    return UserResponse(
        id=str(document["_id"]),
        email=document["email"],
        created_at=document["created_at"],
        free_ai_usage_status=free_ai_usage_status(document),
    )


async def _set_session_cookie(response: Response, user: dict[str, Any], database: Any, settings: Settings) -> None:
    now = datetime.now(timezone.utc)
    session_id = ObjectId()
    expires_at = now + timedelta(seconds=settings.session_ttl_seconds)
    await database.sessions.insert_one(
        {"_id": session_id, "user_id": user["_id"], "created_at": now, "expires_at": expires_at}
    )
    token = create_session_token(str(user["_id"]), str(session_id), settings.auth_secret, settings.session_ttl_seconds)
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    response: Response,
    database: Any = Depends(get_database),
    settings: Settings = Depends(get_settings),
    _origin: None = Depends(require_same_origin),
) -> AuthResponse:
    email = str(payload.email).strip().lower()
    user = {
        "_id": ObjectId(),
        "email": email,
        "password_hash": hash_password(payload.password.get_secret_value()),
        "created_at": datetime.now(timezone.utc),
        "free_ai_usage_status": "available",
    }
    try:
        await database.users.insert_one(user)
    except DuplicateKeyError as exc:
        raise HTTPException(status_code=409, detail="An account with this email already exists") from exc
    await _set_session_cookie(response, user, database, settings)
    return AuthResponse(user=_user_response(user))


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    database: Any = Depends(get_database),
    settings: Settings = Depends(get_settings),
    _origin: None = Depends(require_same_origin),
) -> AuthResponse:
    email = str(payload.email).strip().lower()
    user = await database.users.find_one({"email": email})
    if not user or not verify_password(payload.password.get_secret_value(), user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    await _set_session_cookie(response, user, database, settings)
    return AuthResponse(user=_user_response(user))


@router.get("/me", response_model=UserResponse)
async def me(user: dict[str, Any] = Depends(get_current_user)) -> UserResponse:
    return _user_response(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_same_origin)])
async def logout(
    request: Request,
    response: Response,
    database: Any = Depends(get_database),
    settings: Settings = Depends(get_settings),
) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    claims = read_session_token(token, settings.auth_secret) if token else None
    if claims:
        try:
            await database.sessions.delete_one({"_id": ObjectId(claims[1])})
        except InvalidId:
            pass
    response.delete_cookie(key=SESSION_COOKIE, path="/", httponly=True, samesite="lax")
    return response
