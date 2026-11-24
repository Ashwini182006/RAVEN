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
from ..retrieval_service import SearchIndexError, SearchIndexLimitExceeded
from ..schemas import SynthesisRecord, SynthesisRequest, SynthesisSections
from ..synthesis_service import SynthesisOutputError, generate_synthesis, source_fingerprint
from .analyses import get_analysis_provider
from .search import get_embedding_provider

logger = logging.getLogger(__name__)
router = APIRouter(tags=["literature synthesis"])


async def _owned_workspace(database: Any, workspace_id: str, owner_id: ObjectId) -> tuple[ObjectId, dict[str, Any]]:
    try:
        parsed = ObjectId(workspace_id)
    except (InvalidId, TypeError) as exc:
        raise HTTPException(status_code=404, detail="Workspace not found") from exc
    workspace = await database.workspaces.find_one({"_id": parsed, "owner_id": owner_id})
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return parsed, workspace


def _record(document: dict[str, Any]) -> SynthesisRecord:
    sections = document.get("sections")
    return SynthesisRecord(
        id=str(document["_id"]),
        workspace_id=str(document["workspace_id"]),
        paper_ids=[str(item) for item in document.get("paper_ids", [])],
        paper_titles=document.get("paper_titles", []),
        status=document["status"],
        sections=SynthesisSections.model_validate(sections) if sections else None,
        provider=document.get("provider"),
        model=document.get("model"),
        error=document.get("error"),
        created_at=document["created_at"],
        updated_at=document["updated_at"],
    )


@router.post("/workspaces/{workspace_id}/syntheses", response_model=SynthesisRecord, dependencies=[Depends(require_same_origin)])
async def create_synthesis(
    workspace_id: str,
    request: SynthesisRequest = SynthesisRequest(),
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    json_provider: JSONProvider = Depends(get_analysis_provider),
    embedding_provider: OpenAIEmbeddingProvider = Depends(get_embedding_provider),
) -> SynthesisRecord:
    workspace_object_id, workspace = await _owned_workspace(database, workspace_id, user["_id"])
    if not json_provider.configured:
        raise HTTPException(status_code=503, detail="Literature synthesis is not configured. Set RAVEN_AI_API_KEY and RAVEN_AI_MODEL on the server.")
    if not embedding_provider.configured:
        raise HTTPException(status_code=503, detail="Semantic search is not configured. Set RAVEN_EMBEDDING_API_KEY for the configured embeddings provider.")

    if request.paper_ids is None:
        papers = await database.papers.find({"owner_id": user["_id"], "workspace_id": workspace_object_id, "extraction_status": "processed"}).sort("uploaded_at", 1).to_list(length=21)
        papers = [paper for paper in papers if (paper.get("extracted_text") or "").strip()]
    else:
        try:
            selected_ids = [ObjectId(value) for value in request.paper_ids]
        except (InvalidId, TypeError) as exc:
            raise HTTPException(status_code=422, detail="One or more selected paper IDs are invalid") from exc
        papers = await database.papers.find({"_id": {"$in": selected_ids}, "owner_id": user["_id"], "workspace_id": workspace_object_id}).to_list(length=21)
        if len(papers) != len(selected_ids):
            raise HTTPException(status_code=404, detail="One or more selected papers were not found in this workspace")
        if any(paper.get("extraction_status") != "processed" or not (paper.get("extracted_text") or "").strip() for paper in papers):
            raise HTTPException(status_code=422, detail="Every selected paper must have successfully extracted text")
    if not papers:
        raise HTTPException(status_code=422, detail="This workspace has no papers with extracted text to synthesize")
    if len(papers) > 20:
        raise HTTPException(status_code=422, detail="Select no more than 20 papers for one synthesis")

    papers.sort(key=lambda item: str(item["_id"]))
    paper_ids = [paper["_id"] for paper in papers]
    revision = source_fingerprint(papers)
    if not request.rerun:
        cached = await database.syntheses.find_one({"owner_id": user["_id"], "workspace_id": workspace_object_id, "paper_ids": paper_ids, "source_revision": revision, "status": "completed"})
        if cached:
            return _record(cached)

    now = datetime.now(timezone.utc)
    synthesis_id = ObjectId()
    record = {
        "_id": synthesis_id,
        "owner_id": user["_id"],
        "workspace_id": workspace_object_id,
        "paper_ids": paper_ids,
        "paper_titles": [paper.get("title") or paper.get("filename") or "Research paper" for paper in papers],
        "source_revision": revision,
        "sections": None,
        "status": "running",
        "provider": json_provider.provider_name,
        "model": json_provider.model,
        "error": None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        async with free_ai_generation(database, user["_id"]):
            await database.syntheses.insert_one(record)
            sections, generated_revision = await generate_synthesis(
                database, papers, workspace.get("name", "Research workspace"), user["_id"], workspace_object_id,
                json_provider, embedding_provider, settings,
            )
            if generated_revision != revision:
                raise SynthesisOutputError("The source papers changed during synthesis. Retry with the latest papers.")
            completed = {**record, "sections": sections.model_dump(), "status": "completed", "error": None, "updated_at": datetime.now(timezone.utc)}
            await database.syntheses.update_one({"_id": synthesis_id, "owner_id": user["_id"]}, {"$set": {key: value for key, value in completed.items() if key != "_id"}})
    except HTTPException:
        raise
    except (EmbeddingNotConfigured, AnalysisNotConfigured) as exc:
        message, status_code = str(exc), 503
    except (EmbeddingProviderError, AnalysisProviderError) as exc:
        message, status_code = str(exc), 502
    except (SynthesisOutputError, AnalysisOutputError, SearchIndexError) as exc:
        message, status_code = str(exc), 422
    except SearchIndexLimitExceeded as exc:
        message, status_code = str(exc), 413
    except Exception as exc:
        logger.exception("Unexpected RAVEN synthesis failure for workspace %s", workspace_id)
        message, status_code = "Literature synthesis failed unexpectedly. Retry the request.", 502
    else:
        return _record(completed)

    failed = {**record, "status": "failed", "error": message, "updated_at": datetime.now(timezone.utc)}
    await database.syntheses.update_one({"_id": synthesis_id, "owner_id": user["_id"]}, {"$set": {key: value for key, value in failed.items() if key != "_id"}})
    raise HTTPException(status_code=status_code, detail=message)


@router.get("/workspaces/{workspace_id}/syntheses", response_model=list[SynthesisRecord])
async def synthesis_history(
    workspace_id: str,
    limit: int = Query(default=10, ge=1, le=50),
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> list[SynthesisRecord]:
    workspace_object_id, _workspace = await _owned_workspace(database, workspace_id, user["_id"])
    documents = await database.syntheses.find({"owner_id": user["_id"], "workspace_id": workspace_object_id}).sort("created_at", -1).to_list(length=limit)
    return [_record(document) for document in documents]


@router.get("/workspaces/{workspace_id}/syntheses/{synthesis_id}", response_model=SynthesisRecord)
async def get_synthesis(
    workspace_id: str,
    synthesis_id: str,
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> SynthesisRecord:
    workspace_object_id, _workspace = await _owned_workspace(database, workspace_id, user["_id"])
    try:
        parsed_id = ObjectId(synthesis_id)
    except (InvalidId, TypeError) as exc:
        raise HTTPException(status_code=404, detail="Synthesis not found") from exc
    document = await database.syntheses.find_one({"_id": parsed_id, "owner_id": user["_id"], "workspace_id": workspace_object_id})
    if not document:
        raise HTTPException(status_code=404, detail="Synthesis not found")
    return _record(document)
