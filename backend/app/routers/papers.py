from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from gridfs.errors import NoFile
from starlette.responses import StreamingResponse

from ..config import Settings
from ..dependencies import get_current_user, get_database, get_paper_bucket, get_settings, require_same_origin
from ..pdf_processing import InvalidPDF, PDFPageLimitExceeded, PDFUploadTooLarge, extract_pdf, sanitize_filename, validate_pdf_payload
from ..schemas import PaperDetail, PaperResponse, PaperSummary

router = APIRouter(tags=["papers"])


def _parse_id(value: str, label: str) -> ObjectId:
    try:
        return ObjectId(value)
    except (InvalidId, TypeError) as exc:
        raise HTTPException(status_code=404, detail=f"{label} not found") from exc


def _paper_response(document: dict[str, Any]) -> PaperResponse:
    return PaperResponse(
        id=str(document["_id"]),
        workspace_id=str(document["workspace_id"]),
        filename=document["filename"],
        title=document["title"],
        authors=document.get("authors", []),
        doi=document.get("doi"),
        page_count=document.get("page_count"),
        file_size=document["file_size"],
        sha256=document["sha256"],
        extraction_status=document["extraction_status"],
        extraction_message=document.get("extraction_message"),
        text_truncated=document.get("text_truncated", False),
        extracted_text_length=document.get("extracted_text_length", 0),
        text_preview=document.get("text_preview", ""),
        analysis_status=(document.get("analysis") or {}).get("status", "not_started"),
        uploaded_at=document["uploaded_at"],
    )


async def _require_owned_workspace(database: Any, workspace_id: str, owner_id: ObjectId) -> ObjectId:
    parsed_id = _parse_id(workspace_id, "Workspace")
    workspace = await database.workspaces.find_one({"_id": parsed_id, "owner_id": owner_id})
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return parsed_id


@router.get("/papers/summary", response_model=PaperSummary)
async def paper_summary(
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> PaperSummary:
    owner_id = user["_id"]
    return PaperSummary(
        total=await database.papers.count_documents({"owner_id": owner_id}),
        analyzed=await database.papers.count_documents({"owner_id": owner_id, "analysis.status": "completed"}),
        processed=await database.papers.count_documents({"owner_id": owner_id, "extraction_status": "processed"}),
        no_text=await database.papers.count_documents({"owner_id": owner_id, "extraction_status": "no_text"}),
        encrypted=await database.papers.count_documents({"owner_id": owner_id, "extraction_status": "encrypted"}),
        failed=await database.papers.count_documents({"owner_id": owner_id, "extraction_status": "failed"}),
    )


@router.post(
    "/workspaces/{workspace_id}/papers",
    response_model=PaperResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_same_origin)],
)
async def upload_paper(
    workspace_id: str,
    file: UploadFile = File(...),
    database: Any = Depends(get_database),
    bucket: Any = Depends(get_paper_bucket),
    user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> PaperResponse:
    workspace_object_id = await _require_owned_workspace(database, workspace_id, user["_id"])
    try:
        filename = sanitize_filename(file.filename)
    except ValueError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc

    payload = await file.read(settings.max_pdf_upload_bytes + 1)
    if len(payload) > settings.max_pdf_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"PDF exceeds the {settings.max_pdf_upload_bytes // (1024 * 1024)} MB upload limit",
        )
    try:
        validate_pdf_payload(filename, file.content_type, payload, settings.max_pdf_upload_bytes)
    except PDFUploadTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except InvalidPDF as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc

    try:
        extraction = await run_in_threadpool(
            extract_pdf,
            payload,
            filename,
            settings.max_pdf_pages,
            settings.max_pdf_text_chars,
        )
    except PDFPageLimitExceeded as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc

    owner_id = user["_id"]
    file_id: ObjectId | None = None
    try:
        grid_in = bucket.open_upload_stream(
            filename,
            metadata={
                "owner_id": owner_id,
                "workspace_id": workspace_object_id,
                "content_type": "application/pdf",
            },
        )
        async with grid_in:
            await grid_in.write(payload)
        file_id = grid_in._id

        document = {
            "_id": ObjectId(),
            "owner_id": owner_id,
            "workspace_id": workspace_object_id,
            "file_id": file_id,
            "filename": filename,
            "title": extraction.title,
            "authors": extraction.authors,
            "doi": extraction.doi,
            "page_count": extraction.page_count,
            "file_size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "extraction_status": extraction.status,
            "extraction_message": extraction.message,
            "text_truncated": extraction.text_truncated,
            "extracted_text_length": len(extraction.text),
            "text_preview": extraction.text[:1200],
            "extracted_text": extraction.text,
            "uploaded_at": datetime.now(timezone.utc),
        }
        await database.papers.insert_one(document)
    except Exception as exc:
        if file_id is not None:
            try:
                await bucket.delete(file_id)
            except NoFile:
                pass
        raise HTTPException(status_code=500, detail="The PDF could not be saved") from exc
    finally:
        await file.close()

    return _paper_response(document)


@router.get("/workspaces/{workspace_id}/papers", response_model=list[PaperResponse])
async def list_workspace_papers(
    workspace_id: str,
    limit: int = Query(default=100, ge=1, le=100),
    skip: int = Query(default=0, ge=0, le=10000),
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> list[PaperResponse]:
    workspace_object_id = await _require_owned_workspace(database, workspace_id, user["_id"])
    cursor = database.papers.find({"owner_id": user["_id"], "workspace_id": workspace_object_id})
    documents = await cursor.sort("uploaded_at", -1).skip(skip).to_list(length=limit)
    return [_paper_response(document) for document in documents]


@router.get("/workspaces/{workspace_id}/papers/{paper_id}", response_model=PaperDetail)
async def get_paper(
    workspace_id: str,
    paper_id: str,
    database: Any = Depends(get_database),
    user: dict[str, Any] = Depends(get_current_user),
) -> PaperDetail:
    workspace_object_id = await _require_owned_workspace(database, workspace_id, user["_id"])
    document = await database.papers.find_one(
        {"_id": _parse_id(paper_id, "Paper"), "owner_id": user["_id"], "workspace_id": workspace_object_id}
    )
    if not document:
        raise HTTPException(status_code=404, detail="Paper not found")
    return PaperDetail(**_paper_response(document).model_dump(), extracted_text=document.get("extracted_text", ""))


@router.get("/workspaces/{workspace_id}/papers/{paper_id}/download")
async def download_paper(
    workspace_id: str,
    paper_id: str,
    database: Any = Depends(get_database),
    bucket: Any = Depends(get_paper_bucket),
    user: dict[str, Any] = Depends(get_current_user),
) -> StreamingResponse:
    workspace_object_id = await _require_owned_workspace(database, workspace_id, user["_id"])
    document = await database.papers.find_one(
        {"_id": _parse_id(paper_id, "Paper"), "owner_id": user["_id"], "workspace_id": workspace_object_id}
    )
    if not document:
        raise HTTPException(status_code=404, detail="Paper not found")
    try:
        grid_out = await bucket.open_download_stream(document["file_id"])
    except NoFile as exc:
        raise HTTPException(status_code=404, detail="Stored PDF file not found") from exc

    async def file_chunks():
        try:
            while True:
                chunk = await grid_out.readchunk()
                if not chunk:
                    break
                yield chunk
        finally:
            await grid_out.close()

    fallback = re.sub(r"[^A-Za-z0-9._-]", "_", document["filename"])[:150] or "research-paper.pdf"
    content_disposition = f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(document['filename'])}"
    return StreamingResponse(
        file_chunks(),
        media_type="application/pdf",
        headers={
            "Content-Disposition": content_disposition,
            "Content-Length": str(document["file_size"]),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete(
    "/workspaces/{workspace_id}/papers/{paper_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_same_origin)],
)
async def delete_paper(
    workspace_id: str,
    paper_id: str,
    database: Any = Depends(get_database),
    bucket: Any = Depends(get_paper_bucket),
    user: dict[str, Any] = Depends(get_current_user),
) -> Response:
    workspace_object_id = await _require_owned_workspace(database, workspace_id, user["_id"])
    query = {"_id": _parse_id(paper_id, "Paper"), "owner_id": user["_id"], "workspace_id": workspace_object_id}
    document = await database.papers.find_one(query)
    if not document:
        raise HTTPException(status_code=404, detail="Paper not found")
    try:
        await bucket.delete(document["file_id"])
    except NoFile:
        pass
    await database.papers.delete_one(query)
    await database.paper_segments.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id, "paper_id": query["_id"]})
    await database.syntheses.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id, "paper_ids": query["_id"]})
    await database.gap_discoveries.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id, "paper_ids": query["_id"]})
    await database.contradiction_detections.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id, "paper_ids": query["_id"]})
    await database.research_ideas.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id, "paper_ids": query["_id"]})
    await database.code_syntheses.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id, "paper_ids": query["_id"]})
    await database.code_verifications.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id, "paper_ids": query["_id"]})
    await database.final_research_reports.delete_many({"owner_id": user["_id"], "workspace_id": workspace_object_id, "paper_ids": query["_id"]})
    return Response(status_code=status.HTTP_204_NO_CONTENT)
