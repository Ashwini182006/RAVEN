from __future__ import annotations

import asyncio
import importlib.util
import os
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from datetime import datetime, timezone
from urllib.parse import urlparse

from .config import Settings
from .sandbox_executor import SandboxUnavailable, _preflight

INDEX_REQUIREMENTS = {
    "users": {"users_email_unique"},
    "workspaces": {"workspaces_owner_updated"},
    "sessions": {"sessions_expiry", "sessions_user"},
    "papers": {"papers_owner_workspace_uploaded"},
    "paper_segments": {"paper_segments_owner_workspace_paper_model_segment_unique", "paper_segments_workspace_model"},
    "syntheses": {"syntheses_owner_workspace_created"},
    "gap_discoveries": {"gap_discoveries_owner_workspace_created"},
    "contradiction_detections": {"contradiction_detections_owner_workspace_created"},
    "research_ideas": {"research_ideas_owner_workspace_created"},
    "code_syntheses": {"code_syntheses_owner_workspace_created", "code_syntheses_idea_revision"},
    "code_verifications": {"code_verifications_owner_workspace_created", "code_verifications_single_running_per_synthesis"},
    "final_research_reports": {"final_research_reports_owner_workspace_created"},
    "user_settings": {"user_settings_owner_unique"},
}


def _check(name: str, status: str, detail: str, *, configuration: str | None = None,
           connectivity: str | None = None, required: bool = False) -> dict[str, Any]:
    return {"name": name, "status": status, "configuration_status": configuration or status,
            "connectivity_status": connectivity or "not_applicable", "required": required,
            "detail": detail}


def _mongo_uri_valid(uri: str) -> bool:
    try:
        parsed = urlparse(uri)
        return parsed.scheme in {"mongodb", "mongodb+srv"} and bool(parsed.hostname)
    except (ValueError, TypeError):
        return False


def _database_name_valid(value: str) -> bool:
    return bool(value.strip()) and not any(ch in value for ch in '/\\.$"*<>:|?\x00')


def _provider_models_probe(api_key: str, provider: str) -> tuple[str, str]:
    """Perform a read-only, bounded models-list request to a supported provider host."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    models_url = {
        "api.openai.com": "https://api.openai.com/v1/models",
        "api.groq.com": "https://api.groq.com/openai/v1/models",
        "api.jina.ai": "https://api.jina.ai/v1/models",
    }[provider]
    request = urllib.request.Request(models_url, headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"}, method="GET")
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=3) as response:
            return ("available", "Provider accepted the read-only models request.") if response.status == 200 else ("unavailable", f"Provider returned HTTP {response.status}.")
    except urllib.error.HTTPError as exc:
        return "unavailable", f"Provider returned HTTP {exc.code}; credentials or service access may be rejected."
    except (urllib.error.URLError, TimeoutError, OSError):
        return "unavailable", "Provider connectivity could not be verified within the timeout."


async def _provider_check(name: str, key: str, model: str, url: str) -> dict[str, Any]:
    if not key or not model:
        missing = "API key" if not key else "model name"
        return _check(name, "missing", f"{missing} is not configured; no connectivity request was made.", configuration="missing", connectivity="not_applicable")
    hostname = (urlparse(url).hostname or "").lower()
    if hostname not in {"api.openai.com", "api.groq.com", "api.jina.ai"}:
        return _check(name, "configured", "Configuration is present. Connectivity was not probed for this custom host.", configuration="configured", connectivity="not_applicable")
    try:
        connectivity, detail = await asyncio.wait_for(asyncio.to_thread(_provider_models_probe, key, hostname), timeout=4)
    except (TimeoutError, asyncio.TimeoutError):
        connectivity, detail = "unavailable", "Provider connectivity check timed out."
    status = "configured" if connectivity == "available" else "unavailable"
    return _check(name, status, detail, configuration="configured", connectivity=connectivity)


async def _ping_database(client: Any) -> tuple[str, str]:
    if client is None:
        return "unavailable", "MongoDB client is not initialized."
    try:
        await asyncio.wait_for(client.admin.command("ping", maxTimeMS=2000), timeout=3)
        return "available", "MongoDB ping succeeded."
    except (TimeoutError, asyncio.TimeoutError):
        return "unavailable", "MongoDB ping timed out."
    except Exception as exc:
        return "unavailable", f"MongoDB ping failed ({type(exc).__name__}); connection details are hidden."


async def _indexes_check(database: Any) -> dict[str, Any]:
    missing: list[str] = []
    try:
        for collection_name, expected in INDEX_REQUIREMENTS.items():
            info = await database[collection_name].index_information()
            actual = set(info.keys())
            missing.extend(f"{collection_name}.{name}" for name in sorted(expected - actual))
        if missing:
            return _check("Database indexes", "unavailable", f"Missing required indexes: {', '.join(missing)}.", required=True)
        return _check("Database indexes", "configured", "All expected named indexes are present.", required=True)
    except Exception as exc:
        return _check("Database indexes", "unavailable", f"Index inspection failed ({type(exc).__name__}).", required=True)


async def _collections_check(database: Any) -> dict[str, Any]:
    try:
        actual = set(await asyncio.wait_for(database.list_collection_names(), timeout=3))
        missing = sorted(set(INDEX_REQUIREMENTS) - actual)
        if missing:
            return _check("Database collections", "unavailable", f"Expected application collections are missing: {', '.join(missing)}.", required=True)
        return _check("Database collections", "configured", "Expected application collections are available.", required=True)
    except Exception as exc:
        return _check("Database collections", "unavailable", f"Collection inspection failed ({type(exc).__name__}).", required=True)


def _dependency_check() -> dict[str, Any]:
    modules = {"FastAPI": "fastapi", "PyMongo async client": "pymongo", "PDF parser (pypdf)": "pypdf", "Multipart upload parser": "multipart"}
    missing = [label for label, module in modules.items() if importlib.util.find_spec(module) is None]
    if missing:
        return _check("Backend dependencies", "unavailable", f"Missing installed dependencies: {', '.join(missing)}.", required=True)
    return _check("Backend dependencies", "configured", "FastAPI, PyMongo, pypdf and multipart support are importable.", required=True)


def _frontend_check(project_root: Path) -> dict[str, Any]:
    index = project_root / "dist" / "index.html"
    if not index.is_file():
        return _check("Frontend build", "missing", "No dist/index.html build artifact was found; freshness is not inferred.", required=False)
    try:
        html = index.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return _check("Frontend build", "unavailable", "Frontend build artifact could not be read.", required=False)
    if "/assets/" not in html:
        return _check("Frontend build", "invalid", "Frontend entry point does not reference built assets.", required=False)
    return _check("Frontend build", "configured", "Built frontend entry point and asset references were found; artifact freshness is not checked.", required=False)


async def _sandbox_check(settings: Settings) -> dict[str, Any]:
    if not settings.sandbox_enabled:
        return _check("Isolated code sandbox", "not_applicable", "Runtime execution is disabled by server configuration; no Docker check was attempted.", configuration="not_applicable", connectivity="not_applicable")
    if not settings.sandbox_image or "@sha256:" not in settings.sandbox_image or not settings.sandbox_docker_host:
        return _check("Isolated code sandbox", "invalid", "Enabled sandbox requires a digest-pinned image and explicit rootless Docker socket.", configuration="invalid", connectivity="not_applicable")
    def inspect() -> tuple[str, str]:
        try:
            with tempfile.TemporaryDirectory(prefix="raven-readiness-") as root:
                _preflight(settings, Path(root))
            return "available", "Rootless Docker daemon and pinned local image were verified; no container was started."
        except SandboxUnavailable as exc:
            return "unavailable", str(exc)
    try:
        status, detail = await asyncio.wait_for(asyncio.to_thread(inspect), timeout=12)
    except (TimeoutError, asyncio.TimeoutError):
        status, detail = "unavailable", "Sandbox preflight exceeded its bounded timeout."
    return _check("Isolated code sandbox", "configured" if status == "available" else status, detail, configuration="configured", connectivity=status)


async def build_readiness(request: Any, settings: Settings) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    checks.append(_check("Backend API", "configured", "Authenticated readiness API is responding.", required=True))

    secret_valid = len(settings.auth_secret.encode("utf-8")) >= 32 and settings.auth_secret != "replace-this-with-a-random-secret-of-at-least-32-bytes"
    checks.append(_check("Authentication secret", "configured" if secret_valid else "invalid", "A signing secret is present." if secret_valid else "Signing secret must contain at least 32 bytes; its value is never returned.", required=True))
    mongo_valid = _mongo_uri_valid(settings.mongodb_uri)
    db_name_valid = _database_name_valid(settings.mongodb_database)
    checks.append(_check("MongoDB configuration", "configured" if mongo_valid and db_name_valid else "invalid", "Connection URI and database name pass structural checks; values are hidden." if mongo_valid and db_name_valid else "MongoDB URI or database name is invalid; connection values are hidden.", required=True))
    client = getattr(request.app.state, "mongo_client", None)
    database = getattr(request.app.state, "database", None)
    ping, ping_detail = await _ping_database(client)
    checks.append(_check("MongoDB connectivity", "configured" if ping == "available" else "unavailable", ping_detail, configuration="configured" if mongo_valid else "invalid", connectivity=ping, required=True))
    if database is not None and ping == "available":
        checks.append(await _collections_check(database))
        checks.append(await _indexes_check(database))
    else:
        checks.append(_check("Database collections", "unavailable", "Collection check requires a responding MongoDB connection.", required=True))
        checks.append(_check("Database indexes", "unavailable", "Index check requires a responding MongoDB connection.", required=True))

    checks.append(_dependency_check())
    try:
        temp_ok = Path(tempfile.gettempdir()).is_dir() and os.access(tempfile.gettempdir(), os.W_OK)
    except OSError:
        temp_ok = False
    checks.append(_check("Temporary storage", "configured" if temp_ok else "unavailable", "Temporary storage is present and writable." if temp_ok else "Temporary storage is unavailable or not writable.", required=True))
    bucket = getattr(request.app.state, "paper_bucket", None)
    checks.append(_check("Paper storage", "configured" if bucket is not None and ping == "available" else "unavailable", "MongoDB GridFS bucket is initialized." if bucket is not None and ping == "available" else "GridFS is not initialized or MongoDB is unavailable.", required=True))
    checks.append(_check("Report export", "configured", "Markdown uses built-in text support and PDF uses the internal writer; no extra export dependency is required.", required=True))

    if settings.ai_provider not in {"openai", "groq"}:
        checks.append(_check("AI provider", "invalid", "Configured AI provider is not supported by this build."))
    else:
        checks.append(await _provider_check("AI provider", settings.ai_api_key, settings.ai_model, settings.ai_base_url))
    embedding_key = settings.embedding_api_key
    if not embedding_key and settings.embedding_provider == "openai" and settings.ai_provider == "openai":
        embedding_key = settings.ai_api_key
    if settings.embedding_provider not in {"openai", "jina"}:
        checks.append(_check("Embedding provider", "invalid", "Configured embedding provider is not supported by this build."))
    else:
        checks.append(await _provider_check("Embedding provider", embedding_key, settings.embedding_model, settings.embedding_api_url))

    secure_cookies = settings.cookie_secure
    checks.append(_check("HTTPS cookie setting", "configured" if secure_cookies else "missing", "Secure cookies are enabled." if secure_cookies else "RAVEN_COOKIE_SECURE is false; enable it behind HTTPS before production deployment."))
    cors = settings.cors_origins
    insecure_origins = [origin for origin in cors if not origin.startswith("https://") and not any(host in origin for host in ("localhost", "127.0.0.1", "[::1]"))]
    checks.append(_check("CORS origins", "invalid" if insecure_origins else "configured", "Configured origins use HTTPS or local development hosts." if not insecure_origins else "A non-local CORS origin does not use HTTPS; origin values are hidden."))

    project_root = Path(__file__).resolve().parents[2]
    checks.append(_frontend_check(project_root))
    checks.append(_check("Frontend API routing", "configured", "Frontend uses same-origin /api/v1 requests; production requires a reverse proxy to FastAPI. Vite uses a development-only proxy."))
    checks.append(await _sandbox_check(settings))

    blockers = [item for item in checks if item["required"] and item["status"] in {"invalid", "unavailable", "missing"}]
    issues = [item for item in checks if item["status"] in {"invalid", "unavailable", "missing"}]
    readiness = "blocked" if blockers else "degraded" if issues else "ready"
    return {"readiness": readiness, "checked_at": datetime.now(timezone.utc), "checks": checks,
            "summary": {"total": len(checks), "passed": sum(1 for item in checks if item["status"] in {"configured", "not_applicable"}), "issues": len(issues), "blockers": len(blockers)},
            "limitations": ["Configuration presence does not prove provider quality or end-to-end research correctness.", "MongoDB ping, index inspection, and sandbox preflight are bounded checks; they do not replace deployment smoke tests.", "Custom provider hosts are not probed to avoid sending credentials to an unverified destination.", "Frontend build presence is checked, but its freshness and browser behavior cannot be established by the backend."]}
