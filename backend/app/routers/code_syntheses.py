from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query

from ..ai_usage_service import free_ai_generation
from ..analysis_service import AnalysisNotConfigured, AnalysisProviderError, JSONProvider
from ..code_synthesis_service import CodeSynthesisError, code_source_revision, synthesize_code
from ..dependencies import get_current_user, get_database, require_same_origin
from ..schemas import CodeSynthesisRecord, CodeSynthesisRequest
from .analyses import get_analysis_provider

logger=logging.getLogger(__name__)
router=APIRouter(tags=["autonomous code synthesis"])
NOTICE="Generated code is an unverified implementation draft. RAVEN has not executed or validated its runtime behavior, correctness, security or scientific reproducibility. Review the code and dependencies before using it. Code execution and verification are handled in a separate verification phase."


async def _workspace(database: Any,workspace_id: str,owner_id: ObjectId)->ObjectId:
    try: parsed=ObjectId(workspace_id)
    except (InvalidId,TypeError) as exc: raise HTTPException(status_code=404,detail="Workspace not found") from exc
    if not await database.workspaces.find_one({"_id":parsed,"owner_id":owner_id}): raise HTTPException(status_code=404,detail="Workspace not found")
    return parsed


def _record(document: dict[str,Any])->CodeSynthesisRecord:
    return CodeSynthesisRecord(id=str(document["_id"]),workspace_id=str(document["workspace_id"]),idea_generation_id=str(document["idea_generation_id"]),idea_id=document["idea_id"],idea_title=document["idea_title"],language=document["language"],framework=document["framework"],plan=document.get("plan"),artifacts=document.get("artifacts"),validation_status=document.get("validation_status"),status=document["status"],provider=document.get("provider"),model=document.get("model"),error=document.get("error"),notice=document.get("notice"),created_at=document["created_at"],updated_at=document["updated_at"])


@router.post("/workspaces/{workspace_id}/code-syntheses",response_model=CodeSynthesisRecord,dependencies=[Depends(require_same_origin)])
async def create_code_synthesis(workspace_id: str,request: CodeSynthesisRequest,database: Any=Depends(get_database),user: dict[str,Any]=Depends(get_current_user),provider: JSONProvider=Depends(get_analysis_provider))->CodeSynthesisRecord:
    workspace_object_id=await _workspace(database,workspace_id,user["_id"])
    try: idea_generation_id=ObjectId(request.idea_generation_id)
    except (InvalidId,TypeError) as exc: raise HTTPException(status_code=422,detail="Research idea generation ID is invalid") from exc
    idea_record=await database.research_ideas.find_one({"_id":idea_generation_id,"owner_id":user["_id"],"workspace_id":workspace_object_id,"status":"completed"})
    if not idea_record: raise HTTPException(status_code=404,detail="Completed research idea generation not found")
    idea=next((item for item in idea_record.get("ideas",[]) or [] if item.get("idea_id")==request.idea_id),None)
    if not idea: raise HTTPException(status_code=404,detail="Research idea not found in this generation")
    try: paper_ids=[ObjectId(value) for value in idea_record.get("paper_ids",[])]
    except (InvalidId,TypeError) as exc: raise HTTPException(status_code=422,detail="Saved research idea contains invalid paper references") from exc
    papers=await database.papers.find({"_id":{"$in":paper_ids},"owner_id":user["_id"],"workspace_id":workspace_object_id}).to_list(length=21)
    if len(papers)!=len(paper_ids): raise HTTPException(status_code=409,detail="One or more source papers for this idea are no longer available")
    refs=idea.get("supporting_references",[])
    ref_ids={ref.get("segment_id") for ref in refs if ref.get("segment_id")}
    source_rows=await database.paper_segments.find({"owner_id":user["_id"],"workspace_id":workspace_object_id,"paper_id":{"$in":paper_ids},"segment_id":{"$in":list(ref_ids)}}).to_list(length=100)
    stored={(str(row.get("paper_id")),row.get("segment_id")):row for row in source_rows}
    for ref in refs:
        row=stored.get((ref.get("paper_id"),ref.get("segment_id")))
        quote=" ".join((ref.get("excerpt") or "").casefold().split())
        excerpt=" ".join((row.get("source_excerpt") or "").casefold().split()) if row else ""
        if not row or not quote or quote not in excerpt:
            raise HTTPException(status_code=409,detail="A supporting source for this idea is no longer available or does not match its indexed evidence")
    related_runs=[]
    for field,collection_name in (("linked_gap_discovery_ids","gap_discoveries"),("linked_contradiction_detection_ids","contradiction_detections"),("linked_synthesis_ids","syntheses")):
        ids=[]
        for value in idea_record.get(field,[]):
            try: ids.append(ObjectId(value))
            except (InvalidId,TypeError): continue
        if ids:
            rows=await getattr(database,collection_name).find({"_id":{"$in":ids},"owner_id":user["_id"],"workspace_id":workspace_object_id}).to_list(length=20)
            related_runs.extend({**row,"_collection":collection_name} for row in rows)
    revision=code_source_revision(idea_record,idea,papers,related_runs,request.language,request.framework,request.implementation_scope,request.instructions,provider.model)
    if not request.rerun:
        cached=await database.code_syntheses.find_one({"owner_id":user["_id"],"workspace_id":workspace_object_id,"idea_generation_id":idea_generation_id,"idea_id":request.idea_id,"source_revision":revision,"status":"completed"})
        if cached:return _record(cached)
    now=datetime.now(timezone.utc)
    record={"_id":ObjectId(),"owner_id":user["_id"],"workspace_id":workspace_object_id,"paper_ids":paper_ids,"idea_generation_id":idea_generation_id,"idea_id":request.idea_id,"idea_title":idea["title"],"language":request.language,"framework":request.framework,"source_revision":revision,"plan":None,"artifacts":None,"validation_status":None,"status":"running","provider":provider.provider_name,"model":provider.model,"error":None,"notice":NOTICE,"created_at":now,"updated_at":now}
    try:
        async with free_ai_generation(database,user["_id"]):
            await database.code_syntheses.insert_one(record)
            plan,artifacts,generated_revision=await synthesize_code(idea_record,idea,papers,related_runs,provider,request.framework,request.implementation_scope,request.instructions)
            if generated_revision!=revision: raise CodeSynthesisError("The source idea changed during synthesis. Retry with the latest saved idea.")
            completed={**record,"plan":plan.model_dump(),"artifacts":[item.model_dump() for item in artifacts],"validation_status":"valid","status":"completed","updated_at":datetime.now(timezone.utc)}
            await database.code_syntheses.update_one({"_id":record["_id"],"owner_id":user["_id"]},{"$set":{key:value for key,value in completed.items() if key!="_id"}})
    except HTTPException: raise
    except AnalysisNotConfigured as exc: message,status_code=str(exc),503
    except AnalysisProviderError as exc: message,status_code=str(exc),502
    except CodeSynthesisError as exc: message,status_code=str(exc),422
    except Exception:
        logger.exception("Unexpected RAVEN code synthesis failure for workspace %s",workspace_id)
        message,status_code="Code synthesis failed unexpectedly. Retry the request.",502
    else:
        return _record(completed)
    failed={**record,"status":"failed","validation_status":"invalid","error":message,"updated_at":datetime.now(timezone.utc)}
    await database.code_syntheses.update_one({"_id":record["_id"],"owner_id":user["_id"]},{"$set":{key:value for key,value in failed.items() if key!="_id"}})
    raise HTTPException(status_code=status_code,detail=message)


@router.get("/workspaces/{workspace_id}/code-syntheses",response_model=list[CodeSynthesisRecord])
async def code_synthesis_history(workspace_id: str,limit: int=Query(default=10,ge=1,le=50),database: Any=Depends(get_database),user: dict[str,Any]=Depends(get_current_user))->list[CodeSynthesisRecord]:
    wid=await _workspace(database,workspace_id,user["_id"])
    rows=await database.code_syntheses.find({"owner_id":user["_id"],"workspace_id":wid}).sort("created_at",-1).to_list(length=limit)
    return [_record(row) for row in rows]


@router.get("/workspaces/{workspace_id}/code-syntheses/{synthesis_id}",response_model=CodeSynthesisRecord)
async def get_code_synthesis(workspace_id: str,synthesis_id: str,database: Any=Depends(get_database),user: dict[str,Any]=Depends(get_current_user))->CodeSynthesisRecord:
    wid=await _workspace(database,workspace_id,user["_id"])
    try: sid=ObjectId(synthesis_id)
    except (InvalidId,TypeError) as exc: raise HTTPException(status_code=404,detail="Code synthesis not found") from exc
    row=await database.code_syntheses.find_one({"_id":sid,"owner_id":user["_id"],"workspace_id":wid})
    if not row: raise HTTPException(status_code=404,detail="Code synthesis not found")
    return _record(row)
