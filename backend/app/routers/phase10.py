from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import Response as BinaryResponse

from ..config import Settings
from ..dependencies import get_current_user, get_database, get_settings, require_same_origin
from ..report_service import build_report, markdown_report, pdf_report
from ..schemas import FinalReportCreate, FinalReportRecord, UserSettingsUpdate
from .code_syntheses import _workspace

router = APIRouter(tags=["reports, settings and workflow"])


def _report(row: dict[str, Any]) -> FinalReportRecord:
    return FinalReportRecord(id=str(row["_id"]), workspace_id=str(row["workspace_id"]), title=row["title"], status=row["status"], selected_idea_id=row.get("selected_idea_id"), sections=row["sections"], source_record_ids=row.get("source_record_ids", {}), paper_ids=[str(x) for x in row.get("paper_ids", [])], created_at=row["created_at"], updated_at=row["updated_at"], finalized_at=row.get("finalized_at"))


def _parse_id(value: str) -> ObjectId:
    try:
        return ObjectId(value)
    except (InvalidId, TypeError) as exc:
        raise HTTPException(status_code=404, detail="Final report not found") from exc


async def _owned_report(database: Any, workspace_id: str, report_id: str, owner_id: ObjectId) -> tuple[ObjectId, dict[str, Any]]:
    wid = await _workspace(database, workspace_id, owner_id)
    row = await database.final_research_reports.find_one({"_id": _parse_id(report_id), "owner_id": owner_id, "workspace_id": wid})
    if not row:
        raise HTTPException(status_code=404, detail="Final report not found")
    return wid, row


@router.post("/workspaces/{workspace_id}/final-reports", response_model=FinalReportRecord, status_code=201, dependencies=[Depends(require_same_origin)])
async def create_final_report(workspace_id: str, payload: FinalReportCreate, database: Any = Depends(get_database), user: dict[str, Any] = Depends(get_current_user)) -> FinalReportRecord:
    wid = await _workspace(database, workspace_id, user["_id"])
    workspace = await database.workspaces.find_one({"_id": wid, "owner_id": user["_id"]})
    rows = {
        "papers": await database.papers.find({"owner_id": user["_id"], "workspace_id": wid}).sort("uploaded_at", 1).to_list(length=1000),
        "syntheses": await database.syntheses.find({"owner_id": user["_id"], "workspace_id": wid}).sort("created_at", -1).to_list(length=500),
        "gaps": await database.gap_discoveries.find({"owner_id": user["_id"], "workspace_id": wid}).sort("created_at", 1).to_list(length=500),
        "contradictions": await database.contradiction_detections.find({"owner_id": user["_id"], "workspace_id": wid}).sort("created_at", 1).to_list(length=500),
        "ideas": await database.research_ideas.find({"owner_id": user["_id"], "workspace_id": wid}).sort("created_at", 1).to_list(length=500),
        "code": await database.code_syntheses.find({"owner_id": user["_id"], "workspace_id": wid}).sort("created_at", -1).to_list(length=500),
        "verifications": await database.code_verifications.find({"owner_id": user["_id"], "workspace_id": wid}).sort("created_at", 1).to_list(length=500),
    }
    selected = None
    if payload.idea_id:
        try:
            run_id = ObjectId(payload.idea_generation_id)
        except (InvalidId, TypeError) as exc:
            raise HTTPException(status_code=404, detail="Saved research idea not found") from exc
        run = await database.research_ideas.find_one({"_id": run_id, "owner_id": user["_id"], "workspace_id": wid, "status": "completed"})
        selected = next((item for item in (run or {}).get("ideas", []) or [] if item.get("idea_id") == payload.idea_id), None)
        if selected is None:
            raise HTTPException(status_code=404, detail="Saved research idea not found in this workspace")
    now = datetime.now(timezone.utc)
    generated = build_report(workspace or {}, rows, now, selected, payload.idea_generation_id)
    preferences = await database.user_settings.find_one({"owner_id": user["_id"]})
    selected_sections = set((preferences or {}).get("report_sections", [section["key"] for section in generated["sections"]]))
    generated["sections"] = [section for section in generated["sections"] if section["key"] in selected_sections]
    row = {"_id": ObjectId(), "owner_id": user["_id"], "workspace_id": wid, **generated}
    await database.final_research_reports.insert_one(row)
    return _report(row)


@router.get("/workspaces/{workspace_id}/final-reports", response_model=list[FinalReportRecord])
async def list_final_reports(workspace_id: str, limit: int = Query(default=20, ge=1, le=100), database: Any = Depends(get_database), user: dict[str, Any] = Depends(get_current_user)) -> list[FinalReportRecord]:
    wid = await _workspace(database, workspace_id, user["_id"])
    rows = await database.final_research_reports.find({"owner_id": user["_id"], "workspace_id": wid}).sort("created_at", -1).to_list(length=limit)
    return [_report(row) for row in rows]


@router.get("/workspaces/{workspace_id}/final-reports/{report_id}", response_model=FinalReportRecord)
async def get_final_report(workspace_id: str, report_id: str, database: Any = Depends(get_database), user: dict[str, Any] = Depends(get_current_user)) -> FinalReportRecord:
    _, row = await _owned_report(database, workspace_id, report_id, user["_id"])
    return _report(row)


@router.post("/workspaces/{workspace_id}/final-reports/{report_id}/finalize", response_model=FinalReportRecord, dependencies=[Depends(require_same_origin)])
async def finalize_final_report(workspace_id: str, report_id: str, database: Any = Depends(get_database), user: dict[str, Any] = Depends(get_current_user)) -> FinalReportRecord:
    wid, row = await _owned_report(database, workspace_id, report_id, user["_id"])
    if row["status"] != "finalized":
        now = datetime.now(timezone.utc)
        await database.final_research_reports.update_one({"_id": row["_id"], "owner_id": user["_id"], "workspace_id": wid}, {"$set": {"status": "finalized", "finalized_at": now, "updated_at": now}})
        row.update(status="finalized", finalized_at=now, updated_at=now)
    return _report(row)


@router.get("/workspaces/{workspace_id}/final-reports/{report_id}/export")
async def export_final_report(workspace_id: str, report_id: str, format: str = Query(default="markdown", pattern="^(markdown|pdf)$"), database: Any = Depends(get_database), user: dict[str, Any] = Depends(get_current_user)) -> Response:
    _, row = await _owned_report(database, workspace_id, report_id, user["_id"])
    if row["status"] != "finalized":
        raise HTTPException(status_code=409, detail="Review and finalize the report before exporting")
    if format == "pdf":
        body, media, suffix = pdf_report(row), "application/pdf", "pdf"
    else:
        body, media, suffix = markdown_report(row).encode("utf-8"), "text/markdown; charset=utf-8", "md"
    return BinaryResponse(content=body, media_type=media, headers={"Content-Disposition": f'attachment; filename="raven-report-{row["_id"]}.{suffix}"', "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


DEFAULT_SETTINGS = UserSettingsUpdate().model_dump()


def _settings_response(row: dict[str, Any] | None, config: Settings) -> dict[str, Any]:
    prefs = {**DEFAULT_SETTINGS, **({k: v for k, v in row.items() if k in DEFAULT_SETTINGS} if row else {})}
    if not config.sandbox_enabled:
        sandbox_status = "disabled_by_server"
    elif not config.sandbox_image or not config.sandbox_docker_host:
        sandbox_status = "configuration_incomplete"
    else:
        sandbox_status = "configured_not_live_verified"
    embedding_configured = bool(config.embedding_api_key or (config.embedding_provider == "openai" and config.ai_provider == "openai" and config.ai_api_key))
    return {**prefs, "effective_runtime_verification_enabled": bool(config.sandbox_enabled and prefs["runtime_verification_enabled"]), "system": {"ai_provider": config.ai_provider, "ai_configured": bool(config.ai_api_key and config.ai_model), "embedding_provider": config.embedding_provider, "embedding_configured": embedding_configured, "sandbox_status": sandbox_status, "sandbox_limits": {"timeout_seconds": config.sandbox_timeout_seconds, "memory_mb": config.sandbox_memory_mb, "cpu_limit": config.sandbox_cpu_limit, "pid_limit": config.sandbox_pid_limit, "output_bytes": config.sandbox_output_bytes, "temporary_storage_mb": config.sandbox_tmp_mb, "max_concurrent_runs": config.sandbox_max_concurrent}, "missing_prerequisites": (["RAVEN_AI_API_KEY (or GROQ_API_KEY when using Groq)", "RAVEN_AI_MODEL"] if not (config.ai_api_key and config.ai_model) else []) + (["RAVEN_EMBEDDING_API_KEY"] if not embedding_configured else []) + (["RAVEN_SANDBOX_ENABLED", "pinned sandbox image and supported rootless Docker daemon"] if sandbox_status != "configured_not_live_verified" else [])}}


@router.get("/settings")
async def get_user_settings(database: Any = Depends(get_database), user: dict[str, Any] = Depends(get_current_user), config: Settings = Depends(get_settings)) -> dict[str, Any]:
    row = await database.user_settings.find_one({"owner_id": user["_id"]})
    return _settings_response(row, config)


@router.put("/settings", dependencies=[Depends(require_same_origin)])
async def update_user_settings(payload: UserSettingsUpdate, database: Any = Depends(get_database), user: dict[str, Any] = Depends(get_current_user), config: Settings = Depends(get_settings)) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    await database.user_settings.update_one({"owner_id": user["_id"]}, {"$set": {**payload.model_dump(), "updated_at": now}, "$setOnInsert": {"owner_id": user["_id"], "created_at": now}}, upsert=True)
    return _settings_response(await database.user_settings.find_one({"owner_id": user["_id"]}), config)


@router.get("/workspaces/{workspace_id}/research-workflow")
async def research_workflow(workspace_id: str, database: Any = Depends(get_database), user: dict[str, Any] = Depends(get_current_user), config: Settings = Depends(get_settings)) -> dict[str, Any]:
    wid = await _workspace(database, workspace_id, user["_id"])
    owner = user["_id"]
    query = {"owner_id": owner, "workspace_id": wid}
    papers = await database.papers.find(query).sort("uploaded_at", -1).to_list(length=1000)
    specs = [("papers", "Research Paper Library", papers), ("syntheses", "Literature Synthesis", database.syntheses), ("gaps", "Research Gap Discovery", database.gap_discoveries), ("contradictions", "Contradiction Detection", database.contradiction_detections), ("ideas", "Research Idea Generation", database.research_ideas), ("code", "Code Synthesis", database.code_syntheses), ("verifications", "Code Verification", database.code_verifications), ("reports", "Final Research Reports", database.final_research_reports)]
    records: dict[str, list[dict[str, Any]]] = {"papers": papers}
    for key, _, collection in specs[1:]:
        records[key] = await collection.find(query).sort("created_at", -1).to_list(length=500)
    analyzed = sum(1 for p in papers if (p.get("analysis") or {}).get("status") == "completed")
    segments = await database.paper_segments.count_documents(query)
    counts = {"papers": await database.papers.count_documents(query), "analyzed_papers": await database.papers.count_documents({**query, "analysis.status": "completed"}), "indexed_segments": segments, "syntheses": await database.syntheses.count_documents(query), "gap_discoveries": await database.gap_discoveries.count_documents(query), "contradiction_detections": await database.contradiction_detections.count_documents(query), "research_ideas": await database.research_ideas.count_documents(query), "code_syntheses": await database.code_syntheses.count_documents(query), "verifications": await database.code_verifications.count_documents(query), "final_reports": await database.final_research_reports.count_documents(query)}
    eligible_papers = sum(1 for p in papers if p.get("extraction_status") == "processed" and (p.get("extracted_text") or p.get("extracted_text_length", 0)))
    prerequisites = {"papers": bool(papers), "analysis": eligible_papers > 0, "segments": segments > 0, "ideas": any(r.get("status") == "completed" and r.get("ideas") for r in records["ideas"]), "code": any(r.get("status") == "completed" and r.get("artifacts") for r in records["code"])}
    modules = []
    embedding_ready = bool(config.embedding_api_key or (config.embedding_provider == "openai" and config.ai_provider == "openai" and config.ai_api_key))
    definitions = [("library", "Research Paper Library", "papers", "Research Library", "Always available", True), ("analysis", "Individual Paper Analysis", "analyzed_papers", "Research Library", "Needs extracted paper text and configured AI provider", prerequisites["analysis"] and bool(config.ai_api_key and config.ai_model)), ("search", "Semantic Search", "indexed_segments", "Semantic Search", "Needs indexed papers and configured embeddings", prerequisites["segments"] and embedding_ready), ("synthesis", "Literature Synthesis", "syntheses", "Literature Analysis", "Needs searchable passages and configured AI/embedding providers", prerequisites["segments"] and embedding_ready and bool(config.ai_api_key and config.ai_model)), ("gaps", "Research Gap Discovery", "gap_discoveries", "Research Gap Miner", "Needs searchable passages and configured AI/embedding providers", prerequisites["segments"] and embedding_ready and bool(config.ai_api_key and config.ai_model)), ("contradictions", "Contradiction Detection", "contradiction_detections", "Contradiction Detection", "Needs two extracted papers and configured AI/embedding providers", eligible_papers >= 2 and embedding_ready and bool(config.ai_api_key and config.ai_model)), ("ideas", "Research Idea Generation", "research_ideas", "Research Idea Generator", "Needs eligible research evidence and configured AI/embedding providers", prerequisites["segments"] and embedding_ready and bool(config.ai_api_key and config.ai_model)), ("code", "Code Synthesis", "code_syntheses", "Code Synthesis", "Needs a saved research idea and configured AI provider", prerequisites["ideas"] and bool(config.ai_api_key and config.ai_model)), ("verification", "Code Verification", "verifications", "Code Verification", "Needs a validated code synthesis; runtime requires the isolated sandbox", prerequisites["code"]), ("reports", "Final Research Reports", "final_reports", "Reports", "Uses saved workspace records", True)]
    for key, title, count_key, action, prerequisite_text, ready in definitions:
        count = counts[count_key]
        candidates = papers if key in ("library", "analysis") else records.get({"synthesis":"syntheses","gaps":"gaps","contradictions":"contradictions","ideas":"ideas","code":"code","verification":"verifications","reports":"reports"}.get(key, ""), [])
        if key == "library": done = bool(papers)
        elif key == "analysis": done = analyzed > 0
        elif key == "search": done = segments > 0
        elif key == "reports": done = any(r.get("status") == "finalized" for r in candidates)
        else: done = any(r.get("status") == "completed" for r in candidates)
        status = "completed" if done and ready else "partial" if done or count else "available" if ready else "blocked"
        completed_candidates = candidates if key == "library" else [p for p in candidates if (p.get("analysis") or {}).get("status") == "completed"] if key == "analysis" else [r for r in candidates if r.get("status") == ("finalized" if key == "reports" else "completed")]
        times = [((p.get("analysis") or {}).get("updated_at") if key == "analysis" else p.get("uploaded_at")) for p in completed_candidates] if key in ("library", "analysis") else [r.get("updated_at") or r.get("created_at") for r in completed_candidates]
        last = max((value for value in times if isinstance(value, datetime)), default=None)
        modules.append({"key": key, "name": title, "status": status, "record_count": count, "last_activity": last, "prerequisites_available": ready, "missing_prerequisites": [] if ready else [prerequisite_text], "action": action})
    activity = []
    for key, title, items in (("upload", "PDF upload", papers), ("analysis", "Paper analysis", papers), ("synthesis", "Literature synthesis", records["syntheses"]), ("gap", "Gap discovery", records["gaps"]), ("contradiction", "Contradiction detection", records["contradictions"]), ("idea", "Research idea generation", records["ideas"]), ("code", "Code synthesis", records["code"]), ("verification", "Code verification", records["verifications"]), ("report", "Final report", records["reports"])):
        for item in items:
            if key == "upload": activity.append({"type": title, "record_id": str(item["_id"]), "label": item.get("title") or item.get("filename") or "Paper", "timestamp": item.get("uploaded_at"), "status": item.get("extraction_status")})
            elif key == "analysis":
                a = item.get("analysis") or {}
                if a.get("status") in ("completed", "failed") and a.get("updated_at"): activity.append({"type": title, "record_id": str(item["_id"]), "label": item.get("title") or item.get("filename") or "Paper", "timestamp": a["updated_at"], "status": a["status"]})
            else: activity.append({"type": title, "record_id": str(item["_id"]), "label": item.get("title") or item.get("idea_title") or item.get("name") or item.get("status") or title, "timestamp": item.get("updated_at") or item.get("created_at"), "status": item.get("status")})
    activity.sort(key=lambda item: item.get("timestamp") or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return {"workspace_id": str(wid), "counts": counts, "modules": modules, "activity": activity[:50]}
