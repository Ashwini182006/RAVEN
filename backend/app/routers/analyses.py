from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException

from ..ai_usage_service import free_ai_generation
from ..analysis_service import AnalysisNotConfigured, AnalysisOutputError, AnalysisProviderError, JSONProvider, OpenAIResponsesProvider, analyze_paper
from ..config import Settings
from ..dependencies import get_current_user, get_database, get_settings, require_same_origin
from ..schemas import AnalysisSections, PaperAnalysisRecord, PaperAnalysisRequest

logger = logging.getLogger(__name__)
router = APIRouter(tags=["paper analysis"])


def get_analysis_provider(settings: Settings = Depends(get_settings)) -> JSONProvider:
    return OpenAIResponsesProvider(settings)


def _response(paper: dict[str, Any], workspace_id: str, paper_id: str) -> PaperAnalysisRecord:
    analysis = paper.get("analysis") or {}
    analysis_status = analysis.get("status", "not_started")
    error = analysis.get("error")
    started_at = analysis.get("started_at")
    if analysis_status == "running" and started_at:
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)
        if started_at < datetime.now(timezone.utc) - timedelta(minutes=15):
            analysis_status = "failed"
            error = "The previous analysis did not finish. Retry the analysis."
    sections = analysis.get("sections")
    return PaperAnalysisRecord(
        id=str(paper["_id"]),
        workspace_id=workspace_id,
        paper_id=paper_id,
        paper_title=paper.get("title", "Research paper"),
        status=analysis_status,
        sections=AnalysisSections.model_validate(sections) if sections else None,
        provider=analysis.get("provider"),
        model=analysis.get("model"),
        error=error,
        created_at=analysis.get("created_at"),
        updated_at=analysis.get("updated_at"),
    )


async def _owned_paper(database: Any, workspace_id: str, paper_id: str, owner_id: ObjectId) -> dict[str, Any]:
    try:
        workspace_object_id = ObjectId(workspace_id)
        paper_object_id = ObjectId(paper_id)
    except Exception as exc:
        raise HTTPException(status_code=404, detail="Paper not found") from exc
    workspace = await database.workspaces.find_one({"_id": workspace_object_id, "owner_id": owner_id})
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    paper = await database.papers.find_one({"_id": paper_object_id, "owner_id": owner_id, "workspace_id": workspace_object_id})
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    return paper


@router.get("/workspaces/{workspace_id}/papers/{paper_id}/analysis", response_model=PaperAnalysisRecord)
async def get_paper_analysis(
    workspace_id: str,
    paper_id: str,
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> PaperAnalysisRecord:
    paper = await _owned_paper(database, workspace_id, paper_id, user["_id"])
    return _response(paper, workspace_id, paper_id)


@router.get("/workspaces/{workspace_id}/papers/{paper_id}/analysis/status", response_model=PaperAnalysisRecord)
async def get_paper_analysis_status(
    workspace_id: str,
    paper_id: str,
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> PaperAnalysisRecord:
    paper = await _owned_paper(database, workspace_id, paper_id, user["_id"])
    return _response(paper, workspace_id, paper_id)


@router.post(
    "/workspaces/{workspace_id}/papers/{paper_id}/analysis",
    response_model=PaperAnalysisRecord,
    dependencies=[Depends(require_same_origin)],
)
async def start_paper_analysis(
    workspace_id: str,
    paper_id: str,
    request: PaperAnalysisRequest = PaperAnalysisRequest(),
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    provider: JSONProvider = Depends(get_analysis_provider),
) -> PaperAnalysisRecord:
    paper = await _owned_paper(database, workspace_id, paper_id, user["_id"])
    previous = paper.get("analysis") or {}
    if previous.get("status") == "completed" and not request.rerun:
        return _response(paper, workspace_id, paper_id)
    if previous.get("status") == "running":
        started_at = previous.get("started_at")
        if started_at and started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)
        if started_at and started_at > datetime.now(timezone.utc) - timedelta(minutes=15):
            raise HTTPException(status_code=409, detail="Analysis is already running for this paper")
    if paper.get("extraction_status") != "processed" or not (paper.get("extracted_text") or "").strip():
        raise HTTPException(status_code=422, detail="This paper has no extracted text available for analysis")
    if not provider.configured:
        raise HTTPException(status_code=503, detail="AI analysis is not configured. Set RAVEN_AI_API_KEY and RAVEN_AI_MODEL on the server.")

    now = datetime.now(timezone.utc)
    run = {
        "owner_id": user["_id"],
        "workspace_id": paper["workspace_id"],
        "paper_id": paper["_id"],
        "paper_title": paper.get("title", ""),
        "status": "running",
        "provider": provider.provider_name,
        "model": provider.model,
        "error": None,
        "started_at": now,
        "created_at": previous.get("created_at", now),
        "updated_at": now,
    }
    try:
        async with free_ai_generation(database, user["_id"]):
            eligible = await database.papers.find_one_and_update(
                {
                    "_id": paper["_id"],
                    "owner_id": user["_id"],
                    "workspace_id": paper["workspace_id"],
                    "$or": [
                        {"analysis.status": {"$ne": "running"}},
                        {"analysis.started_at": {"$lt": now - timedelta(minutes=15)}},
                    ],
                },
                {"$set": {"analysis": run}},
                return_document=True,
            )
            if not eligible:
                raise HTTPException(status_code=409, detail="Analysis is already running for this paper")
            sections = await analyze_paper(paper, provider, settings)
            completed = {**run, "status": "completed", "sections": sections.model_dump(), "error": None, "updated_at": datetime.now(timezone.utc)}
            await database.papers.update_one({"_id": paper["_id"], "owner_id": user["_id"]}, {"$set": {"analysis": completed}})
    except HTTPException:
        raise
    except (AnalysisOutputError, AnalysisProviderError, AnalysisNotConfigured) as exc:
        logger.warning("RAVEN analysis failed for paper %s (%s)", paper_id, type(exc).__name__)
        failed = {**run, **({"sections": previous["sections"]} if previous.get("sections") else {}), "status": "failed", "error": str(exc), "updated_at": datetime.now(timezone.utc)}
        await database.papers.update_one({"_id": paper["_id"], "owner_id": user["_id"]}, {"$set": {"analysis": failed}})
        status_code = 422 if isinstance(exc, AnalysisOutputError) else 502
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected RAVEN paper analysis failure for paper %s", paper_id)
        failed = {**run, **({"sections": previous["sections"]} if previous.get("sections") else {}), "status": "failed", "error": "Analysis failed unexpectedly. Retry the analysis.", "updated_at": datetime.now(timezone.utc)}
        await database.papers.update_one({"_id": paper["_id"], "owner_id": user["_id"]}, {"$set": {"analysis": failed}})
        raise HTTPException(status_code=502, detail="Analysis failed unexpectedly. Retry the analysis.") from exc

    paper["analysis"] = completed
    return _response(paper, workspace_id, paper_id)
