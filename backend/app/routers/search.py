from __future__ import annotations

import logging
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException

from ..config import Settings
from ..dependencies import get_current_user, get_database, get_settings, require_same_origin
from ..embedding_provider import EmbeddingNotConfigured, EmbeddingProviderError, OpenAIEmbeddingProvider
from ..retrieval_service import SearchIndexError, SearchIndexLimitExceeded, semantic_search
from ..schemas import SemanticSearchRequest, SemanticSearchResponse, SemanticSearchResult

logger = logging.getLogger(__name__)
router = APIRouter(tags=["semantic search"])


def get_embedding_provider(settings: Settings = Depends(get_settings)) -> OpenAIEmbeddingProvider:
    return OpenAIEmbeddingProvider(settings)


async def _owned_workspace(database: Any, workspace_id: str, owner_id: ObjectId) -> tuple[ObjectId, dict[str, Any]]:
    try:
        parsed = ObjectId(workspace_id)
    except (InvalidId, TypeError) as exc:
        raise HTTPException(status_code=404, detail="Workspace not found") from exc
    workspace = await database.workspaces.find_one({"_id": parsed, "owner_id": owner_id})
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return parsed, workspace


@router.post(
    "/workspaces/{workspace_id}/semantic-search",
    response_model=SemanticSearchResponse,
    dependencies=[Depends(require_same_origin)],
)
async def search_workspace(
    workspace_id: str,
    payload: SemanticSearchRequest,
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    provider: OpenAIEmbeddingProvider = Depends(get_embedding_provider),
) -> SemanticSearchResponse:
    workspace_object_id, _workspace = await _owned_workspace(database, workspace_id, user["_id"])
    try:
        hits, indexed_count = await semantic_search(
            database, user["_id"], workspace_object_id, payload.query, payload.limit, provider, settings
        )
    except EmbeddingNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except EmbeddingProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except SearchIndexLimitExceeded as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except SearchIndexError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    results = [SemanticSearchResult(
        segment_id=item["segment_id"],
        paper_id=str(item["paper_id"]),
        paper_title=item["paper_title"],
        filename=item["filename"],
        excerpt=item["source_excerpt"],
        source_type=item["source_type"],
        section=item.get("section"),
        page_number=item.get("page_number"),
        similarity=item["similarity"],
    ) for item in hits]
    return SemanticSearchResponse(workspace_id=workspace_id, query=payload.query, indexed_segments=indexed_count, results=results)
