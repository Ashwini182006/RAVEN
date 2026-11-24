from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from ..config import Settings
from ..deployment_readiness import build_readiness
from ..dependencies import get_current_user, get_settings

router = APIRouter(prefix="/system", tags=["system diagnostics"])


@router.get("/readiness")
async def deployment_readiness(
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    # Diagnostics are authenticated. This release has no separate administrator role;
    # all returned fields are deliberately limited to sanitized readiness information.
    del user
    return await build_readiness(request, settings)
