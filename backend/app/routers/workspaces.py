from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Response, status
from gridfs.errors import NoFile

from ..dependencies import get_current_user, get_database, get_paper_bucket, require_same_origin
from ..schemas import WorkspaceCreate, WorkspaceResponse, WorkspaceUpdate

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


def _workspace_response(document: dict[str, Any]) -> WorkspaceResponse:
    return WorkspaceResponse(
        id=str(document["_id"]),
        name=document["name"],
        topic=document.get("topic", ""),
        created_at=document["created_at"],
        updated_at=document["updated_at"],
    )


def _parse_id(workspace_id: str) -> ObjectId:
    try:
        return ObjectId(workspace_id)
    except InvalidId as exc:
        raise HTTPException(status_code=404, detail="Workspace not found") from exc


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_same_origin)])
async def create_workspace(
    payload: WorkspaceCreate,
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> WorkspaceResponse:
    now = datetime.now(timezone.utc)
    document = {
        "_id": ObjectId(),
        "owner_id": user["_id"],
        "name": payload.name,
        "topic": payload.topic,
        "created_at": now,
        "updated_at": now,
    }
    await database.workspaces.insert_one(document)
    return _workspace_response(document)


@router.get("", response_model=list[WorkspaceResponse])
async def list_workspaces(
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> list[WorkspaceResponse]:
    cursor = database.workspaces.find({"owner_id": user["_id"]}).sort("updated_at", -1)
    documents = await cursor.to_list(length=200)
    return [_workspace_response(document) for document in documents]


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(
    workspace_id: str,
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> WorkspaceResponse:
    document = await database.workspaces.find_one(
        {"_id": _parse_id(workspace_id), "owner_id": user["_id"]}
    )
    if not document:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return _workspace_response(document)


@router.patch("/{workspace_id}", response_model=WorkspaceResponse, dependencies=[Depends(require_same_origin)])
async def update_workspace(
    workspace_id: str,
    payload: WorkspaceUpdate,
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> WorkspaceResponse:
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="At least one workspace field must be provided")
    changes["updated_at"] = datetime.now(timezone.utc)
    document = await database.workspaces.find_one_and_update(
        {"_id": _parse_id(workspace_id), "owner_id": user["_id"]},
        {"$set": changes},
        return_document=True,
    )
    if not document:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return _workspace_response(document)


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_same_origin)])
async def delete_workspace(
    workspace_id: str,
    database: Any = Depends(get_database),
    bucket: Any = Depends(get_paper_bucket),
    user: dict[str, Any] = Depends(get_current_user),
) -> Response:
    workspace_object_id = _parse_id(workspace_id)
    query = {"owner_id": user["_id"], "workspace_id": workspace_object_id}
    paper_documents = await database.papers.find(query).to_list(length=None)
    for paper in paper_documents:
        try:
            await bucket.delete(paper["file_id"])
        except NoFile:
            pass
    await database.papers.delete_many(query)
    await database.paper_segments.delete_many(query)
    await database.syntheses.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id})
    await database.gap_discoveries.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id})
    await database.contradiction_detections.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id})
    await database.research_ideas.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id})
    await database.code_syntheses.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id})
    await database.code_verifications.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id})
    await database.final_research_reports.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id})
    result = await database.workspaces.delete_one(
        {"_id": workspace_object_id, "owner_id": user["_id"]}
    )
    if result.deleted_count != 1:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
