from __future__ import annotations

import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator

from fastapi import HTTPException
from pymongo import ReturnDocument


FREE_AI_USAGE_ERROR = "Your one-time free AI allowance has been used. You can still access your saved results."
RESERVATION_LEASE = timedelta(minutes=30)


async def _reserve(database: Any, user_id: Any) -> str:
    now = datetime.now(timezone.utc)
    reservation_id = secrets.token_urlsafe(24)
    user = await database.users.find_one_and_update(
        {
            "_id": user_id,
            "$or": [
                {"free_ai_usage_status": "available"},
                {
                    "free_ai_usage_status": "reserved",
                    "free_ai_reserved_until": {"$lt": now},
                },
            ],
        },
        {
            "$set": {
                "free_ai_usage_status": "reserved",
                "free_ai_reservation_id": reservation_id,
                "free_ai_reserved_until": now + RESERVATION_LEASE,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not user:
        current = await database.users.find_one({"_id": user_id})
        usage = current or {}
        if usage.get("free_ai_usage_status") == "reserved":
            reserved_until = usage.get("free_ai_reserved_until")
            if reserved_until and reserved_until.tzinfo is None:
                reserved_until = reserved_until.replace(tzinfo=timezone.utc)
            if reserved_until and reserved_until > now:
                raise HTTPException(status_code=409, detail="A free AI generation is already in progress. Wait for it to finish, then try again.")
        raise HTTPException(status_code=403, detail=FREE_AI_USAGE_ERROR)
    return reservation_id


@asynccontextmanager
async def free_ai_generation(database: Any, user_id: Any) -> AsyncIterator[None]:
    """Reserve one user's free AI run; charge only after its workflow succeeds."""
    reservation_id = await _reserve(database, user_id)
    query = {
        "_id": user_id,
        "free_ai_usage_status": "reserved",
        "free_ai_reservation_id": reservation_id,
    }
    try:
        yield
    except BaseException:
        await database.users.update_one(
            query,
            {"$set": {"free_ai_usage_status": "available", "free_ai_reservation_id": None, "free_ai_reserved_until": None}},
        )
        raise
    else:
        result = await database.users.update_one(
            query,
            {"$set": {"free_ai_usage_status": "used", "free_ai_usage_consumed_at": datetime.now(timezone.utc), "free_ai_reservation_id": None, "free_ai_reserved_until": None}},
        )
        if result.matched_count != 1:
            raise RuntimeError("Could not finalize the free AI usage reservation")


def free_ai_usage_status(user: dict[str, Any]) -> str:
    status = user.get("free_ai_usage_status")
    if status == "available":
        return "available"
    if status == "reserved":
        reserved_until = user.get("free_ai_reserved_until")
        if reserved_until and reserved_until.tzinfo is None:
            reserved_until = reserved_until.replace(tzinfo=timezone.utc)
        if reserved_until and reserved_until <= datetime.now(timezone.utc):
            return "available"
        return "in_progress"
    # Existing accounts predating this policy do not receive a new allowance.
    return "used"
