from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query

from ..ai_usage_service import free_ai_generation
from ..analysis_service import AnalysisNotConfigured, AnalysisOutputError, AnalysisProviderError, JSONProvider
from ..config import Settings
from ..dependencies import get_current_user, get_database, get_settings, require_same_origin
from ..embedding_provider import EmbeddingNotConfigured, EmbeddingProviderError, OpenAIEmbeddingProvider
from ..gap_miner_service import GapMinerError, gap_source_fingerprint, get_applicable_synthesis, mine_research_gaps
from ..retrieval_service import SearchIndexError, SearchIndexLimitExceeded
from ..schemas import GapCandidate, GapDiscoveryRecord, GapDiscoveryRequest
from .analyses import get_analysis_provider
from .search import get_embedding_provider

logger = logging.getLogger(__name__)
router = APIRouter(tags=["research gap miner"])


async def _workspace(database: Any, workspace_id: str, owner_id: ObjectId) -> tuple[ObjectId, dict[str, Any]]:
    try:
        parsed = ObjectId(workspace_id)
    except (InvalidId, TypeError) as exc:
        raise HTTPException(status_code=404, detail="Workspace not found") from exc
    workspace = await database.workspaces.find_one({"_id": parsed, "owner_id": owner_id})
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return parsed, workspace


def _record(document: dict[str, Any]) -> GapDiscoveryRecord:
    return GapDiscoveryRecord(
        id=str(document["_id"]), workspace_id=str(document["workspace_id"]),
        paper_ids=[str(value) for value in document.get("paper_ids", [])],
        paper_titles=document.get("paper_titles", []), status=document["status"],
        candidates=[GapCandidate.model_validate(item) for item in document["candidates"]] if document.get("candidates") is not None else None,
        provider=document.get("provider"), model=document.get("model"), error=document.get("error"),
        created_at=document["created_at"], updated_at=document["updated_at"],
    )


@router.post("/workspaces/{workspace_id}/gap-discoveries", response_model=GapDiscoveryRecord, dependencies=[Depends(require_same_origin)])
async def create_gap_discovery(
    workspace_id: str,
    request: GapDiscoveryRequest = GapDiscoveryRequest(),
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    json_provider: JSONProvider = Depends(get_analysis_provider),
    embedding_provider: OpenAIEmbeddingProvider = Depends(get_embedding_provider),
) -> GapDiscoveryRecord:
    workspace_object_id, _workspace_doc = await _workspace(database, workspace_id, user["_id"])
    if not json_provider.configured:
        raise HTTPException(status_code=503, detail="Research gap discovery is not configured. Set RAVEN_AI_API_KEY and RAVEN_AI_MODEL on the server.")
    if not embedding_provider.configured:
        raise HTTPException(status_code=503, detail="Semantic retrieval is not configured. Set RAVEN_EMBEDDING_API_KEY for the configured embeddings provider.")
    if request.paper_ids is None:
        papers = await database.papers.find({"owner_id": user["_id"], "workspace_id": workspace_object_id, "extraction_status": "processed"}).sort("uploaded_at", 1).to_list(length=21)
        papers = [paper for paper in papers if (paper.get("extracted_text") or "").strip()]
    else:
        try:
            ids = [ObjectId(value) for value in request.paper_ids]
        except (InvalidId, TypeError) as exc:
            raise HTTPException(status_code=422, detail="One or more selected paper IDs are invalid") from exc
        papers = await database.papers.find({"_id": {"$in": ids}, "owner_id": user["_id"], "workspace_id": workspace_object_id}).to_list(length=21)
        if len(papers) != len(ids):
            raise HTTPException(status_code=404, detail="One or more selected papers were not found in this workspace")
        if any(paper.get("extraction_status") != "processed" or not (paper.get("extracted_text") or "").strip() for paper in papers):
            raise HTTPException(status_code=422, detail="Every selected paper must have successfully extracted text")
    if not papers:
        raise HTTPException(status_code=422, detail="This workspace has no papers with extracted text for gap discovery")
    if len(papers) > 20:
        raise HTTPException(status_code=422, detail="Select no more than 20 papers for one discovery run")
    papers.sort(key=lambda paper: str(paper["_id"]))
    paper_ids = [paper["_id"] for paper in papers]
    applicable_synthesis = await get_applicable_synthesis(database, user["_id"], workspace_object_id, paper_ids)
    revision = gap_source_fingerprint(papers, applicable_synthesis, json_provider.model, embedding_provider.model)
    if not request.rerun:
        cached = await database.gap_discoveries.find_one({
            "owner_id": user["_id"], "workspace_id": workspace_object_id, "paper_ids": paper_ids,
            "source_revision": revision, "status": "completed",
        })
        if cached:
            return _record(cached)

    now = datetime.now(timezone.utc)
    record = {
        "_id": ObjectId(), "owner_id": user["_id"], "workspace_id": workspace_object_id,
        "paper_ids": paper_ids,
        "paper_titles": [paper.get("title") or paper.get("filename") or "Research paper" for paper in papers],
        "source_revision": revision, "candidates": None, "status": "running",
        "provider": json_provider.provider_name, "model": json_provider.model, "error": None,
        "created_at": now, "updated_at": now,
    }
    try:
        async with free_ai_generation(database, user["_id"]):
            await database.gap_discoveries.insert_one(record)
            candidates, generated_revision = await mine_research_gaps(
                database, papers, user["_id"], workspace_object_id, json_provider, embedding_provider, settings, applicable_synthesis,
            )
            if generated_revision != revision:
                raise GapMinerError("The source papers changed during discovery. Retry with the latest papers.")
            completed = {**record, "candidates": [item.model_dump() for item in candidates], "status": "completed", "error": None, "updated_at": datetime.now(timezone.utc)}
            await database.gap_discoveries.update_one({"_id": record["_id"], "owner_id": user["_id"]}, {"$set": {key: value for key, value in completed.items() if key != "_id"}})
    except HTTPException:
        raise
    except (EmbeddingNotConfigured, AnalysisNotConfigured) as exc:
        message, status_code = str(exc), 503
    except (EmbeddingProviderError, AnalysisProviderError) as exc:
        message, status_code = str(exc), 502
    except SearchIndexLimitExceeded as exc:
        message, status_code = str(exc), 413
    except (GapMinerError, AnalysisOutputError, SearchIndexError) as exc:
        message, status_code = str(exc), 422
    except Exception as exc:
        logger.exception("Unexpected RAVEN gap discovery failure for workspace %s", workspace_id)
        message, status_code = "Research gap discovery failed unexpectedly. Retry the request.", 502
    else:
        return _record(completed)
    failed = {**record, "status": "failed", "error": message, "updated_at": datetime.now(timezone.utc)}
    await database.gap_discoveries.update_one({"_id": record["_id"], "owner_id": user["_id"]}, {"$set": {key: value for key, value in failed.items() if key != "_id"}})
    raise HTTPException(status_code=status_code, detail=message)


@router.get("/workspaces/{workspace_id}/gap-discoveries", response_model=list[GapDiscoveryRecord])
async def gap_discovery_history(
    workspace_id: str,
    limit: int = Query(default=10, ge=1, le=50),
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> list[GapDiscoveryRecord]:
    workspace_object_id, _ = await _workspace(database, workspace_id, user["_id"])
    documents = await database.gap_discoveries.find({"owner_id": user["_id"], "workspace_id": workspace_object_id}).sort("created_at", -1).to_list(length=limit)
    return [_record(item) for item in documents]


@router.get("/workspaces/{workspace_id}/gap-discoveries/{discovery_id}", response_model=GapDiscoveryRecord)
async def get_gap_discovery(
    workspace_id: str,
    discovery_id: str,
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> GapDiscoveryRecord:
    workspace_object_id, _ = await _workspace(database, workspace_id, user["_id"])
    try:
        parsed = ObjectId(discovery_id)
    except (InvalidId, TypeError) as exc:
        raise HTTPException(status_code=404, detail="Gap discovery not found") from exc
    document = await database.gap_discoveries.find_one({"_id": parsed, "owner_id": user["_id"], "workspace_id": workspace_object_id})
    if not document:
        raise HTTPException(status_code=404, detail="Gap discovery not found")
    return _record(document)
