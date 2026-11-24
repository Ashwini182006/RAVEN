from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    mongodb_uri: str
    mongodb_database: str
    auth_secret: str
    session_ttl_seconds: int
    cookie_secure: bool
    cors_origins: tuple[str, ...]
    max_pdf_upload_bytes: int = 20 * 1024 * 1024
    max_pdf_pages: int = 500
    max_pdf_text_chars: int = 2_000_000
    ai_provider: str = "openai"
    ai_api_key: str = ""
    ai_model: str = ""
    ai_base_url: str = "https://api.openai.com/v1/responses"
    ai_timeout_seconds: int = 120
    analysis_chunk_chars: int = 50_000
    analysis_max_chunks: int = 40
    embedding_provider: str = "openai"
    embedding_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    embedding_api_url: str = "https://api.openai.com/v1/embeddings"
    embedding_timeout_seconds: int = 120
    search_segment_chars: int = 1400
    search_segment_overlap_chars: int = 120
    embedding_batch_size: int = 64
    max_semantic_search_segments: int = 5000
    sandbox_enabled: bool = False
    sandbox_image: str = ""
    sandbox_docker_host: str = ""
    sandbox_allowed_packages: tuple[str, ...] = ()
    sandbox_timeout_seconds: int = 30
    sandbox_memory_mb: int = 256
    sandbox_cpu_limit: float = 0.5
    sandbox_pid_limit: int = 64
    sandbox_output_bytes: int = 65536
    sandbox_tmp_mb: int = 32
    sandbox_max_concurrent: int = 2

    @classmethod
    def from_env(cls) -> "Settings":
        project_root = Path(__file__).resolve().parents[2]
        load_dotenv(project_root / ".env", override=False)

        auth_secret = os.getenv("RAVEN_AUTH_SECRET", "")
        if len(auth_secret.encode("utf-8")) < 32:
            raise RuntimeError("RAVEN_AUTH_SECRET must contain at least 32 bytes")

        try:
            session_ttl_seconds = int(os.getenv("RAVEN_SESSION_TTL_SECONDS", "86400"))
        except ValueError as exc:
            raise RuntimeError("RAVEN_SESSION_TTL_SECONDS must be an integer") from exc
        if not 300 <= session_ttl_seconds <= 60 * 60 * 24 * 30:
            raise RuntimeError("RAVEN_SESSION_TTL_SECONDS must be between 300 and 2592000")

        origins = tuple(
            origin.strip().rstrip("/")
            for origin in os.getenv(
                "RAVEN_CORS_ORIGINS",
                "http://localhost:5173,http://127.0.0.1:5173",
            ).split(",")
            if origin.strip()
        )
        try:
            max_pdf_upload_bytes = int(os.getenv("RAVEN_MAX_PDF_UPLOAD_BYTES", str(20 * 1024 * 1024)))
            max_pdf_pages = int(os.getenv("RAVEN_MAX_PDF_PAGES", "500"))
            max_pdf_text_chars = int(os.getenv("RAVEN_MAX_PDF_TEXT_CHARS", "2000000"))
        except ValueError as exc:
            raise RuntimeError("PDF upload, page, and text limits must be integers") from exc
        if not 1024 <= max_pdf_upload_bytes <= 100 * 1024 * 1024:
            raise RuntimeError("RAVEN_MAX_PDF_UPLOAD_BYTES must be between 1024 and 104857600")
        if not 1 <= max_pdf_pages <= 2000:
            raise RuntimeError("RAVEN_MAX_PDF_PAGES must be between 1 and 2000")
        if not 1000 <= max_pdf_text_chars <= 10_000_000:
            raise RuntimeError("RAVEN_MAX_PDF_TEXT_CHARS must be between 1000 and 10000000")
        ai_provider = os.getenv("RAVEN_AI_PROVIDER", "openai").strip().lower()
        if ai_provider not in {"openai", "groq"}:
            raise RuntimeError("RAVEN_AI_PROVIDER must be openai or groq")
        try:
            ai_timeout_seconds = int(os.getenv("RAVEN_AI_TIMEOUT_SECONDS", "120"))
            analysis_chunk_chars = int(os.getenv("RAVEN_ANALYSIS_CHUNK_CHARS", "50000"))
            analysis_max_chunks = int(os.getenv("RAVEN_ANALYSIS_MAX_CHUNKS", "40"))
        except ValueError as exc:
            raise RuntimeError("AI timeout and analysis chunk settings must be integers") from exc
        if not 5 <= ai_timeout_seconds <= 600:
            raise RuntimeError("RAVEN_AI_TIMEOUT_SECONDS must be between 5 and 600")
        if not 5000 <= analysis_chunk_chars <= 100_000:
            raise RuntimeError("RAVEN_ANALYSIS_CHUNK_CHARS must be between 5000 and 100000")
        if not 1 <= analysis_max_chunks <= 100:
            raise RuntimeError("RAVEN_ANALYSIS_MAX_CHUNKS must be between 1 and 100")
        default_ai_base_url = (
            "https://api.groq.com/openai/v1/responses"
            if ai_provider == "groq"
            else "https://api.openai.com/v1/responses"
        )
        ai_base_url = os.getenv("RAVEN_AI_BASE_URL", default_ai_base_url).strip()
        parsed_ai_url = urlparse(ai_base_url)
        if parsed_ai_url.scheme != "https" or not parsed_ai_url.hostname or parsed_ai_url.username or parsed_ai_url.password:
            raise RuntimeError("RAVEN_AI_BASE_URL must use HTTPS")
        embedding_provider = os.getenv("RAVEN_EMBEDDING_PROVIDER", "openai").strip().lower()
        if embedding_provider not in {"openai", "jina"}:
            raise RuntimeError("RAVEN_EMBEDDING_PROVIDER must be openai or jina")
        default_embedding_model = "jina-embeddings-v5-text-small" if embedding_provider == "jina" else "text-embedding-3-small"
        default_embedding_url = "https://api.jina.ai/v1/embeddings" if embedding_provider == "jina" else "https://api.openai.com/v1/embeddings"
        embedding_model = os.getenv("RAVEN_EMBEDDING_MODEL", default_embedding_model).strip()
        embedding_api_url = os.getenv("RAVEN_EMBEDDING_API_URL", default_embedding_url).strip()
        parsed_embedding_url = urlparse(embedding_api_url)
        if parsed_embedding_url.scheme != "https" or not parsed_embedding_url.hostname or parsed_embedding_url.username or parsed_embedding_url.password:
            raise RuntimeError("RAVEN_EMBEDDING_API_URL must use HTTPS")
        try:
            embedding_timeout_seconds = int(os.getenv("RAVEN_EMBEDDING_TIMEOUT_SECONDS", str(ai_timeout_seconds)))
            search_segment_chars = int(os.getenv("RAVEN_SEARCH_SEGMENT_CHARS", "1400"))
            search_segment_overlap_chars = int(os.getenv("RAVEN_SEARCH_SEGMENT_OVERLAP_CHARS", "120"))
            embedding_batch_size = int(os.getenv("RAVEN_EMBEDDING_BATCH_SIZE", "64"))
            max_semantic_search_segments = int(os.getenv("RAVEN_MAX_SEMANTIC_SEARCH_SEGMENTS", "5000"))
        except ValueError as exc:
            raise RuntimeError("Embedding/search settings must be integers") from exc
        if not 5 <= embedding_timeout_seconds <= 600:
            raise RuntimeError("RAVEN_EMBEDDING_TIMEOUT_SECONDS must be between 5 and 600")
        if not 500 <= search_segment_chars <= 1800:
            raise RuntimeError("RAVEN_SEARCH_SEGMENT_CHARS must be between 500 and 1800")
        if not 0 <= search_segment_overlap_chars < search_segment_chars // 2:
            raise RuntimeError("RAVEN_SEARCH_SEGMENT_OVERLAP_CHARS must be less than half the segment size")
        if not 1 <= embedding_batch_size <= 256:
            raise RuntimeError("RAVEN_EMBEDDING_BATCH_SIZE must be between 1 and 256")
        if not 100 <= max_semantic_search_segments <= 50000:
            raise RuntimeError("RAVEN_MAX_SEMANTIC_SEARCH_SEGMENTS must be between 100 and 50000")
        ai_api_key = os.getenv("RAVEN_AI_API_KEY", "").strip()
        if ai_provider == "openai":
            # Prefer the conventional OpenAI-specific key so a configured Groq
            # RAVEN_AI_API_KEY cannot accidentally be sent to OpenAI.
            openai_api_key = os.getenv("OPENAI_API_KEY")
            ai_api_key = openai_api_key.strip() if openai_api_key is not None else ai_api_key
        elif ai_provider == "groq" and not ai_api_key:
            ai_api_key = os.getenv("GROQ_API_KEY", "").strip()
        embedding_api_key = os.getenv("RAVEN_EMBEDDING_API_KEY", "").strip()
        if not embedding_api_key and ai_provider == "openai" and embedding_provider == "openai":
            embedding_api_key = ai_api_key
        sandbox_enabled = os.getenv("RAVEN_SANDBOX_ENABLED", "false").strip().lower() in {"1", "true", "yes"}
        sandbox_image = os.getenv("RAVEN_SANDBOX_IMAGE", "").strip()
        sandbox_docker_host = os.getenv("RAVEN_SANDBOX_DOCKER_HOST", "").strip()
        allowed_packages = tuple(value.strip().lower().replace("_", "-") for value in os.getenv("RAVEN_SANDBOX_ALLOWED_PACKAGES", "").split(",") if value.strip())
        try:
            sandbox_timeout_seconds = int(os.getenv("RAVEN_SANDBOX_TIMEOUT_SECONDS", "30"))
            sandbox_memory_mb = int(os.getenv("RAVEN_SANDBOX_MEMORY_MB", "256"))
            sandbox_cpu_limit = float(os.getenv("RAVEN_SANDBOX_CPU_LIMIT", "0.5"))
            sandbox_pid_limit = int(os.getenv("RAVEN_SANDBOX_PID_LIMIT", "64"))
            sandbox_output_bytes = int(os.getenv("RAVEN_SANDBOX_OUTPUT_BYTES", "65536"))
            sandbox_tmp_mb = int(os.getenv("RAVEN_SANDBOX_TMP_MB", "32"))
            sandbox_max_concurrent = int(os.getenv("RAVEN_SANDBOX_MAX_CONCURRENT", "2"))
        except ValueError as exc:
            raise RuntimeError("Sandbox resource-limit settings must be numeric") from exc
        if not 5 <= sandbox_timeout_seconds <= 120:
            raise RuntimeError("RAVEN_SANDBOX_TIMEOUT_SECONDS must be between 5 and 120")
        if not 64 <= sandbox_memory_mb <= 1024:
            raise RuntimeError("RAVEN_SANDBOX_MEMORY_MB must be between 64 and 1024")
        if not 0.1 <= sandbox_cpu_limit <= 2:
            raise RuntimeError("RAVEN_SANDBOX_CPU_LIMIT must be between 0.1 and 2")
        if not 8 <= sandbox_pid_limit <= 128:
            raise RuntimeError("RAVEN_SANDBOX_PID_LIMIT must be between 8 and 128")
        if not 1024 <= sandbox_output_bytes <= 262144:
            raise RuntimeError("RAVEN_SANDBOX_OUTPUT_BYTES must be between 1024 and 262144")
        if not 8 <= sandbox_tmp_mb <= 256:
            raise RuntimeError("RAVEN_SANDBOX_TMP_MB must be between 8 and 256")
        if not 1 <= sandbox_max_concurrent <= 4:
            raise RuntimeError("RAVEN_SANDBOX_MAX_CONCURRENT must be between 1 and 4")
        if sandbox_enabled and not re.fullmatch(r"[^\s@]+@sha256:[0-9a-f]{64}", sandbox_image):
            raise RuntimeError("Enabled sandbox requires RAVEN_SANDBOX_IMAGE pinned by sha256 digest")
        if sandbox_docker_host and not re.fullmatch(r"unix:///run/user/[0-9]+/docker\.sock", sandbox_docker_host):
            raise RuntimeError("RAVEN_SANDBOX_DOCKER_HOST must be a local rootless Docker socket under /run/user/<uid>")
        if sandbox_enabled and not sandbox_docker_host:
            raise RuntimeError("Enabled sandbox requires an explicit local rootless RAVEN_SANDBOX_DOCKER_HOST")
        version_pattern=r"(?:[0-9]+!)?[0-9]+(?:\.[0-9]+)*(?:(?:a|b|rc)[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?(?:\+[a-z0-9.]+)?"
        if any(not re.fullmatch(rf"[a-z0-9][a-z0-9.-]{{0,80}}=={version_pattern}", package) for package in allowed_packages):
            raise RuntimeError("RAVEN_SANDBOX_ALLOWED_PACKAGES must contain exact name==version pins")
        return cls(
            mongodb_uri=os.getenv("MONGODB_URI", "mongodb://127.0.0.1:27017"),
            mongodb_database=os.getenv("MONGODB_DATABASE", "raven"),
            auth_secret=auth_secret,
            session_ttl_seconds=session_ttl_seconds,
            cookie_secure=os.getenv("RAVEN_COOKIE_SECURE", "false").lower() in {"1", "true", "yes"},
            cors_origins=origins,
            max_pdf_upload_bytes=max_pdf_upload_bytes,
            max_pdf_pages=max_pdf_pages,
            max_pdf_text_chars=max_pdf_text_chars,
            ai_provider=ai_provider,
            ai_api_key=ai_api_key,
            ai_model=os.getenv("RAVEN_AI_MODEL", "").strip(),
            ai_base_url=ai_base_url,
            ai_timeout_seconds=ai_timeout_seconds,
            analysis_chunk_chars=analysis_chunk_chars,
            analysis_max_chunks=analysis_max_chunks,
            embedding_provider=embedding_provider,
            embedding_api_key=embedding_api_key,
            embedding_model=embedding_model,
            embedding_api_url=embedding_api_url,
            embedding_timeout_seconds=embedding_timeout_seconds,
            search_segment_chars=search_segment_chars,
            search_segment_overlap_chars=search_segment_overlap_chars,
            embedding_batch_size=embedding_batch_size,
            max_semantic_search_segments=max_semantic_search_segments,
            sandbox_enabled=sandbox_enabled,
            sandbox_image=sandbox_image,
            sandbox_docker_host=sandbox_docker_host,
            sandbox_allowed_packages=allowed_packages,
            sandbox_timeout_seconds=sandbox_timeout_seconds,
            sandbox_memory_mb=sandbox_memory_mb,
            sandbox_cpu_limit=sandbox_cpu_limit,
            sandbox_pid_limit=sandbox_pid_limit,
            sandbox_output_bytes=sandbox_output_bytes,
            sandbox_tmp_mb=sandbox_tmp_mb,
            sandbox_max_concurrent=sandbox_max_concurrent,
        )
