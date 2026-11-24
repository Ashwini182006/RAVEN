from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query

from ..ai_usage_service import free_ai_generation
from ..analysis_service import AnalysisNotConfigured, AnalysisProviderError, JSONProvider
from ..config import Settings
from ..contradiction_service import ContradictionDetectionError
from ..dependencies import get_current_user, get_database, get_settings, require_same_origin
from ..embedding_provider import EmbeddingNotConfigured, EmbeddingProviderError, OpenAIEmbeddingProvider
from ..gap_miner_service import GapMinerError, get_applicable_synthesis
from ..idea_generation_service import (IdeaGenerationError, generate_research_ideas,
    get_applicable_insights, idea_source_revision)
from ..retrieval_service import SearchIndexError, SearchIndexLimitExceeded
from ..schemas import ResearchIdeaRecord, ResearchIdeaRequest
from .analyses import get_analysis_provider
from .search import get_embedding_provider

logger = logging.getLogger(__name__)
router = APIRouter(tags=["research idea generation"])


async def _owned_workspace(database: Any, workspace_id: str, owner_id: ObjectId) -> ObjectId:
    try:
        parsed = ObjectId(workspace_id)
    except (InvalidId, TypeError) as exc:
        raise HTTPException(status_code=404, detail="Workspace not found") from exc
    if not await database.workspaces.find_one({"_id": parsed, "owner_id": owner_id}):
        raise HTTPException(status_code=404, detail="Workspace not found")
    return parsed


def _record(document: dict[str, Any]) -> ResearchIdeaRecord:
    return ResearchIdeaRecord(
        id=str(document["_id"]), workspace_id=str(document["workspace_id"]),
        paper_ids=[str(value) for value in document.get("paper_ids", [])],
        paper_titles=document.get("paper_titles", []),
        linked_gap_discovery_ids=[str(value) for value in document.get("linked_gap_discovery_ids", [])],
        linked_contradiction_detection_ids=[str(value) for value in document.get("linked_contradiction_detection_ids", [])],
        linked_synthesis_ids=[str(value) for value in document.get("linked_synthesis_ids", [])],
        status=document["status"], notice=document.get("notice"), ideas=document.get("ideas"),
        provider=document.get("provider"), model=document.get("model"), error=document.get("error"),
        created_at=document["created_at"], updated_at=document["updated_at"],
    )


@router.post("/workspaces/{workspace_id}/research-ideas", response_model=ResearchIdeaRecord, dependencies=[Depends(require_same_origin)])
async def create_research_ideas(
    workspace_id: str, request: ResearchIdeaRequest = ResearchIdeaRequest(),
    database: Any = Depends(get_database), user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_settings), provider: JSONProvider = Depends(get_analysis_provider),
    embedding_provider: OpenAIEmbeddingProvider = Depends(get_embedding_provider),
) -> ResearchIdeaRecord:
    workspace_object_id = await _owned_workspace(database, workspace_id, user["_id"])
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
        if any(p.get("extraction_status") != "processed" or not (p.get("extracted_text") or "").strip() for p in papers):
            raise HTTPException(status_code=422, detail="Every selected paper must have successfully extracted text")
    if not papers:
        raise HTTPException(status_code=422, detail="This workspace has no papers with extracted text")
    if len(papers) > 20:
        raise HTTPException(status_code=422, detail="Select no more than 20 papers for one generation")
    papers.sort(key=lambda p: str(p["_id"]))
    paper_ids = [p["_id"] for p in papers]
    gap_runs = await get_applicable_insights(database, "gap_discoveries", user["_id"], workspace_object_id, paper_ids)
    contradiction_runs = await get_applicable_insights(database, "contradiction_detections", user["_id"], workspace_object_id, paper_ids)
    synthesis = await get_applicable_synthesis(database, user["_id"], workspace_object_id, paper_ids)
    revision = idea_source_revision(papers, gap_runs, contradiction_runs, synthesis, provider.model, embedding_provider.model)
    if not request.rerun:
        cached = await database.research_ideas.find_one({"owner_id": user["_id"], "workspace_id": workspace_object_id, "paper_ids": paper_ids, "source_revision": revision, "status": "completed"})
        if cached:
            return _record(cached)
    now = datetime.now(timezone.utc)
    record = {
        "_id": ObjectId(), "owner_id": user["_id"], "workspace_id": workspace_object_id, "paper_ids": paper_ids,
        "paper_titles": [p.get("title") or p.get("filename") or "Research paper" for p in papers],
        "linked_gap_discovery_ids": [r["_id"] for r in gap_runs],
        "linked_contradiction_detection_ids": [r["_id"] for r in contradiction_runs],
        "linked_synthesis_ids": [synthesis["_id"]] if synthesis else [], "source_revision": revision,
        "status": "running", "notice": "Exploratory suggestions; evidence and scores require researcher review.",
        "ideas": None, "provider": provider.provider_name, "model": provider.model, "error": None,
        "created_at": now, "updated_at": now,
    }
    if revision == "":  # defensive: revisions are always sha256 values
        raise HTTPException(status_code=500, detail="Could not identify source revision")
    try:
        async with free_ai_generation(database, user["_id"]):
            await database.research_ideas.insert_one(record)
            ideas, generated_revision = await generate_research_ideas(database, papers, user["_id"], workspace_object_id, provider, embedding_provider, settings, gap_runs, contradiction_runs, synthesis)
            if generated_revision != revision:
                raise IdeaGenerationError("Source evidence changed during idea generation. Retry with the latest sources.")
            completed = {**record, "ideas": [idea.model_dump() for idea in ideas], "status": "completed", "updated_at": datetime.now(timezone.utc)}
            await database.research_ideas.update_one({"_id": record["_id"], "owner_id": user["_id"]}, {"$set": {k: v for k, v in completed.items() if k != "_id"}})
    except HTTPException:
        raise
    except (EmbeddingNotConfigured, AnalysisNotConfigured) as exc:
        message, status_code = str(exc), 503
    except (EmbeddingProviderError, AnalysisProviderError) as exc:
        message, status_code = str(exc), 502
    except SearchIndexLimitExceeded as exc:
        message, status_code = str(exc), 413
    except (IdeaGenerationError, GapMinerError, ContradictionDetectionError, SearchIndexError) as exc:
        message, status_code = str(exc), 422
    except Exception:
        logger.exception("Unexpected RAVEN research idea generation failure for workspace %s", workspace_id)
        message, status_code = "Research idea generation failed unexpectedly. Retry the request.", 502
    else:
        return _record(completed)
    failed = {**record, "status": "failed", "error": message, "updated_at": datetime.now(timezone.utc)}
    await database.research_ideas.update_one({"_id": record["_id"], "owner_id": user["_id"]}, {"$set": {k: v for k, v in failed.items() if k != "_id"}})
    raise HTTPException(status_code=status_code, detail=message)


@router.get("/workspaces/{workspace_id}/research-ideas", response_model=list[ResearchIdeaRecord])
async def research_idea_history(workspace_id: str, limit: int = Query(default=10, ge=1, le=50), database: Any = Depends(get_database), user: dict[str, Any] = Depends(get_current_user)) -> list[ResearchIdeaRecord]:
    workspace_object_id = await _owned_workspace(database, workspace_id, user["_id"])
    runs = await database.research_ideas.find({"owner_id": user["_id"], "workspace_id": workspace_object_id}).sort("created_at", -1).to_list(length=limit)
    return [_record(run) for run in runs]


@router.get("/workspaces/{workspace_id}/research-ideas/{generation_id}", response_model=ResearchIdeaRecord)
async def get_research_idea_run(workspace_id: str, generation_id: str, database: Any = Depends(get_database), user: dict[str, Any] = Depends(get_current_user)) -> ResearchIdeaRecord:
    workspace_object_id = await _owned_workspace(database, workspace_id, user["_id"])
    try:
        run_id = ObjectId(generation_id)
    except (InvalidId, TypeError) as exc:
        raise HTTPException(status_code=404, detail="Research idea generation not found") from exc
    run = await database.research_ideas.find_one({"_id": run_id, "owner_id": user["_id"], "workspace_id": workspace_object_id})
    if not run:
        raise HTTPException(status_code=404, detail="Research idea generation not found")
    return _record(run)
