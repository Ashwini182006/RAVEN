from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import Depends, HTTPException, Request, status

from .config import Settings
from .security import read_session_token


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_database(request: Request) -> Any:
    database = getattr(request.app.state, "database", None)
    if database is None:
        raise HTTPException(status_code=503, detail="Database is not available")
    return database


def get_paper_bucket(request: Request) -> Any:
    bucket = getattr(request.app.state, "paper_bucket", None)
    if bucket is None:
        raise HTTPException(status_code=503, detail="Paper storage is not available")
    return bucket


async def get_current_user(
    request: Request,
    database: Any = Depends(get_database),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    token = request.cookies.get("raven_session")
    claims = read_session_token(token, settings.auth_secret) if token else None
    if not claims:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    try:
        user_id = ObjectId(claims[0])
        session_id = ObjectId(claims[1])
    except InvalidId as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session") from exc
    session = await database.sessions.find_one(
        {"_id": session_id, "user_id": user_id, "expires_at": {"$gt": datetime.now(timezone.utc)}}
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    user = await database.users.find_one({"_id": user_id})
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    return user


def require_same_origin(request: Request, settings: Settings = Depends(get_settings)) -> None:
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") not in settings.cors_origins:
        raise HTTPException(status_code=403, detail="Request origin is not allowed")
