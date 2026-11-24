from __future__ import annotations

from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from gridfs import AsyncGridFSBucket
from pymongo import AsyncMongoClient

from .config import Settings
from .database import connect_database
from .routers import analyses, auth, code_syntheses, code_verifications, contradictions, gap_discoveries, papers, phase10, research_ideas, search, syntheses, system_diagnostics, workspaces
from .deployment_readiness import _ping_database


class UploadBodyLimitMiddleware:
    def __init__(self, app: Any, max_body_bytes: int):
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        path = scope.get("path", "")
        if scope.get("type") != "http" or scope.get("method") != "POST" or not path.endswith("/papers"):
            await self.app(scope, receive, send)
            return

        max_body = self.max_body_bytes + 64 * 1024
        request_headers = {key.lower(): value for key, value in scope.get("headers", [])}
        try:
            content_length = int(request_headers.get(b"content-length", b"0"))
        except ValueError:
            content_length = 0
        if content_length > max_body:
            await self._reject(send)
            return

        consumed = 0
        too_large = False
        response_started = False

        async def limited_receive():
            nonlocal consumed, too_large
            message = await receive()
            if message["type"] == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > max_body:
                    too_large = True
                    return {"type": "http.disconnect"}
            return message

        async def limited_send(message):
            nonlocal response_started
            if too_large:
                if not response_started:
                    response_started = True
                    await self._reject(send)
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, limited_send)
        except Exception:
            if not too_large:
                raise
            if not response_started:
                await self._reject(send)

    @staticmethod
    async def _reject(send: Any) -> None:
        body = b'{"detail":"Upload request exceeds the configured size limit"}'
        await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


def create_app(
    settings: Settings | None = None,
    mongo_client_factory: Callable[..., Any] = AsyncMongoClient,
    paper_bucket_factory: Callable[..., Any] = AsyncGridFSBucket,
) -> FastAPI:
    config = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        client, database = await connect_database(
            config.mongodb_uri,
            config.mongodb_database,
            client_factory=mongo_client_factory,
        )
        app.state.mongo_client = client
        app.state.database = database
        app.state.paper_bucket = paper_bucket_factory(database, bucket_name="raven_papers")
        app.state.settings = config
        try:
            yield
        finally:
            await client.close()

    app = FastAPI(title="RAVEN API", version="0.2.0", lifespan=lifespan)
    app.state.settings = config
    app.state.database = None
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )
    app.add_middleware(UploadBodyLimitMiddleware, max_body_bytes=config.max_pdf_upload_bytes)
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(workspaces.router, prefix="/api/v1")
    app.include_router(papers.router, prefix="/api/v1")
    app.include_router(analyses.router, prefix="/api/v1")
    app.include_router(search.router, prefix="/api/v1")
    app.include_router(syntheses.router, prefix="/api/v1")
    app.include_router(gap_discoveries.router, prefix="/api/v1")
    app.include_router(contradictions.router, prefix="/api/v1")
    app.include_router(research_ideas.router, prefix="/api/v1")
    app.include_router(code_syntheses.router, prefix="/api/v1")
    app.include_router(code_verifications.router, prefix="/api/v1")
    app.include_router(phase10.router, prefix="/api/v1")
    app.include_router(system_diagnostics.router, prefix="/api/v1")

    @app.get("/api/v1/health", tags=["system"])
    async def health() -> dict[str, str]:
        ping_status, _ = await _ping_database(getattr(app.state, "mongo_client", None))
        if ping_status == "available":
            return {"status": "ok", "database": "connected"}
        return JSONResponse(status_code=503, content={"status": "degraded", "database": "unavailable"})

    @app.exception_handler(Exception)
    async def unhandled_error(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": "An unexpected server error occurred"})

    return app


app = create_app()
