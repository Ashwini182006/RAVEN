from __future__ import annotations

import logging
from datetime import datetime,timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter,Depends,HTTPException,Query
from pymongo.errors import DuplicateKeyError

from ..config import Settings
from ..code_synthesis_service import CodeSynthesisError,_safe_path
from ..dependencies import get_current_user,get_database,get_settings,require_same_origin
from ..code_verification_service import SandboxExecutor,get_sandbox_executor,verify_artifacts
from ..schemas import CodeVerificationRecord,CodeVerificationRequest
from .code_syntheses import _workspace

logger=logging.getLogger(__name__)
router=APIRouter(tags=["code verification"])


def _record(row:dict[str,Any])->CodeVerificationRecord:
    return CodeVerificationRecord(id=str(row["_id"]),workspace_id=str(row["workspace_id"]),code_synthesis_id=str(row["code_synthesis_id"]),idea_generation_id=str(row["idea_generation_id"]),idea_id=row["idea_id"],idea_title=row["idea_title"],profile=row["profile"],status=row["status"],report=row.get("report"),error=row.get("error"),created_at=row["created_at"],updated_at=row["updated_at"])


@router.post("/workspaces/{workspace_id}/code-syntheses/{synthesis_id}/verify",response_model=CodeVerificationRecord,dependencies=[Depends(require_same_origin)])
async def verify_code_synthesis(workspace_id:str,synthesis_id:str,request:CodeVerificationRequest=CodeVerificationRequest(),database:Any=Depends(get_database),user:dict[str,Any]=Depends(get_current_user),settings:Settings=Depends(get_settings),executor:SandboxExecutor=Depends(get_sandbox_executor))->CodeVerificationRecord:
    if request.profile != "syntax_only":
        preferences = await database.user_settings.find_one({"owner_id": user["_id"]})
        if not (preferences or {}).get("runtime_verification_enabled", False):
            raise HTTPException(status_code=403, detail="Runtime verification is disabled in your settings. Enable the preference and ensure the server sandbox is configured.")
    wid=await _workspace(database,workspace_id,user["_id"])
    try:sid=ObjectId(synthesis_id)
    except (InvalidId,TypeError) as exc:raise HTTPException(status_code=404,detail="Code synthesis not found") from exc
    synthesis=await database.code_syntheses.find_one({"_id":sid,"owner_id":user["_id"],"workspace_id":wid,"status":"completed","validation_status":"valid"})
    if not synthesis:raise HTTPException(status_code=404,detail="Validated code synthesis not found")
    idea_run=await database.research_ideas.find_one({"_id":synthesis["idea_generation_id"],"owner_id":user["_id"],"workspace_id":wid,"status":"completed"})
    idea=next((item for item in (idea_run or {}).get("ideas",[]) or [] if item.get("idea_id")==synthesis["idea_id"]),None)
    if not idea:raise HTTPException(status_code=409,detail="The research idea linked to this synthesis is no longer available")
    running=await database.code_verifications.find_one({"owner_id":user["_id"],"workspace_id":wid,"code_synthesis_id":sid,"status":"running"})
    if running:
        last_update=running.get("updated_at",running["created_at"])
        if last_update.tzinfo is None:last_update=last_update.replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc)-last_update).total_seconds()>300:
            await database.code_verifications.update_one({"_id":running["_id"],"status":"running"},{"$set":{"status":"incomplete","error":"Verification worker stopped before completing the run.","updated_at":datetime.now(timezone.utc)}})
        else: raise HTTPException(status_code=409,detail="Verification is already running for this code synthesis")
    refs=idea.get("supporting_references",[])
    if not isinstance(refs,list) or any(not isinstance(ref,dict) or not isinstance(ref.get("segment_id"),str) or not isinstance(ref.get("paper_id"),str) or not isinstance(ref.get("excerpt"),str) for ref in refs):
        raise HTTPException(status_code=409,detail="Research idea source references are malformed")
    allowed_refs={ref["segment_id"] for ref in refs}
    try:paper_ids=[ObjectId(value) for value in synthesis.get("paper_ids",[])]
    except (InvalidId,TypeError) as exc:raise HTTPException(status_code=409,detail="Code synthesis source papers are malformed") from exc
    source_rows=await database.paper_segments.find({"owner_id":user["_id"],"workspace_id":wid,"paper_id":{"$in":paper_ids},"segment_id":{"$in":list(allowed_refs)}}).to_list(length=100)
    stored_sources={(str(row.get("paper_id")),row.get("segment_id")):row for row in source_rows}
    for ref in refs:
        source=stored_sources.get((ref.get("paper_id"),ref["segment_id"]))
        quoted=" ".join((ref.get("excerpt") or "").casefold().split())
        indexed=" ".join((source.get("source_excerpt") or "").casefold().split()) if source else ""
        if not source or not quoted or quoted not in indexed:
            raise HTTPException(status_code=409,detail="A source reference for this synthesis is no longer available or no longer matches indexed evidence")
    artifacts=synthesis.get("artifacts")
    if isinstance(artifacts,list):
        for artifact in artifacts:
            artifact_refs=artifact.get("source_reference_segment_ids",[]) if isinstance(artifact,dict) else None
            if not isinstance(artifact,dict) or not isinstance(artifact.get("path"),str) or not isinstance(artifact_refs,list) or any(not isinstance(ref,str) or ref not in allowed_refs for ref in artifact_refs):
                raise HTTPException(status_code=422,detail="Code synthesis contains an invalid source reference")
    required=(synthesis.get("plan") or {}).get("required_files",[])
    if not required or len(required)>15:
        raise HTTPException(status_code=422,detail="Code synthesis plan is missing or exceeds the artifact limits")
    try:
        if any(not isinstance(path,str) for path in required):raise CodeSynthesisError("Invalid path type")
        required=[_safe_path(path) for path in required]
    except CodeSynthesisError as exc:raise HTTPException(status_code=422,detail="Code synthesis plan contains an unsafe file path") from exc
    paths={artifact.get("path") for artifact in artifacts or [] if isinstance(artifact,dict)}
    if not isinstance(required,list) or any(path not in paths for path in required):
        raise HTTPException(status_code=422,detail="Code synthesis is missing one or more planned artifacts")
    now=datetime.now(timezone.utc)
    row={"_id":ObjectId(),"owner_id":user["_id"],"workspace_id":wid,"paper_ids":synthesis.get("paper_ids",[]),"code_synthesis_id":sid,"idea_generation_id":synthesis["idea_generation_id"],"idea_id":synthesis["idea_id"],"idea_title":synthesis["idea_title"],"profile":request.profile,"status":"running","report":None,"error":None,"created_at":now,"updated_at":now}
    try:await database.code_verifications.insert_one(row)
    except DuplicateKeyError as exc:raise HTTPException(status_code=409,detail="Verification is already running for this code synthesis") from exc
    try:
        report=await verify_artifacts(artifacts,request.profile,settings,executor,refs)
        status="incomplete" if report.verification_status=="incomplete" else "completed"
    except Exception:
        logger.exception("Unexpected RAVEN verification failure for synthesis %s",synthesis_id)
        failed={**row,"status":"failed","error":"Verification failed unexpectedly. Retry the request.","updated_at":datetime.now(timezone.utc)}
        await database.code_verifications.update_one({"_id":row["_id"],"owner_id":user["_id"]},{"$set":{key:value for key,value in failed.items() if key!="_id"}})
        raise HTTPException(status_code=502,detail=failed["error"])
    completed={**row,"report":report.model_dump(),"status":status,"updated_at":datetime.now(timezone.utc)}
    await database.code_verifications.update_one({"_id":row["_id"],"owner_id":user["_id"]},{"$set":{key:value for key,value in completed.items() if key!="_id"}})
    return _record(completed)


@router.get("/workspaces/{workspace_id}/code-verifications",response_model=list[CodeVerificationRecord])
async def code_verification_history(workspace_id:str,limit:int=Query(default=10,ge=1,le=50),database:Any=Depends(get_database),user:dict[str,Any]=Depends(get_current_user))->list[CodeVerificationRecord]:
    wid=await _workspace(database,workspace_id,user["_id"])
    rows=await database.code_verifications.find({"owner_id":user["_id"],"workspace_id":wid}).sort("created_at",-1).to_list(length=limit)
    return [_record(row) for row in rows]


@router.get("/workspaces/{workspace_id}/code-verifications/{verification_id}",response_model=CodeVerificationRecord)
async def get_code_verification(workspace_id:str,verification_id:str,database:Any=Depends(get_database),user:dict[str,Any]=Depends(get_current_user))->CodeVerificationRecord:
    wid=await _workspace(database,workspace_id,user["_id"])
    try:vid=ObjectId(verification_id)
    except (InvalidId,TypeError) as exc:raise HTTPException(status_code=404,detail="Code verification not found") from exc
    row=await database.code_verifications.find_one({"_id":vid,"owner_id":user["_id"],"workspace_id":wid})
    if not row:raise HTTPException(status_code=404,detail="Code verification not found")
    return _record(row)
