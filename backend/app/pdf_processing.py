from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath

from pypdf import PdfReader


class PDFPageLimitExceeded(Exception):
    pass


class InvalidPDF(Exception):
    pass


class PDFUploadTooLarge(Exception):
    pass


@dataclass(frozen=True)
class PDFExtraction:
    title: str
    authors: list[str]
    doi: str | None
    page_count: int | None
    text: str
    text_truncated: bool
    status: str
    message: str | None


def sanitize_filename(value: str | None) -> str:
    leaf = (value or "").replace("\\", "/").split("/")[-1]
    leaf = unicodedata.normalize("NFC", leaf)
    leaf = re.sub(r"[\x00-\x1f\x7f]", "", leaf).strip().strip(".")
    if not leaf:
        leaf = "research-paper.pdf"
    if not leaf.lower().endswith(".pdf"):
        raise ValueError("Only .pdf files can be uploaded")
    return leaf[:240]


def validate_pdf_payload(filename: str, content_type: str | None, payload: bytes, max_bytes: int) -> None:
    if len(payload) > max_bytes:
        raise PDFUploadTooLarge(f"PDF exceeds the {max_bytes // (1024 * 1024)} MB upload limit")
    if content_type and content_type.lower() not in {"application/pdf", "application/octet-stream"}:
        raise InvalidPDF("The uploaded file must be a PDF")
    if not filename.lower().endswith(".pdf") or b"%PDF-" not in payload[:1024]:
        raise InvalidPDF("The uploaded file does not have a valid PDF signature")


def extract_pdf(payload: bytes, filename: str, max_pages: int, max_text_chars: int) -> PDFExtraction:
    fallback_title = PurePosixPath(filename).stem or filename
    try:
        reader = PdfReader(BytesIO(payload), strict=False)
        if reader.is_encrypted:
            return PDFExtraction(
                title=fallback_title,
                authors=[],
                doi=None,
                page_count=None,
                text="",
                text_truncated=False,
                status="encrypted",
                message="This PDF is password-protected. Encrypted PDF extraction is not supported.",
            )

        page_count = len(reader.pages)
        if page_count > max_pages:
            raise PDFPageLimitExceeded(f"PDF has {page_count} pages; the limit is {max_pages} pages")

        metadata = reader.metadata
        title = str(metadata.title).strip() if metadata and metadata.title else fallback_title
        author = str(metadata.author).strip() if metadata and metadata.author else ""
        authors = [author] if author else []

        text_parts: list[str] = []
        text_size = 0
        truncated = False
        for page in reader.pages:
            page_text = page.extract_text() or ""
            cleaned = page_text.replace("\x00", "")
            room = max_text_chars - text_size
            if len(cleaned) > room:
                text_parts.append(cleaned[:room])
                text_size += room
                truncated = True
                break
            text_parts.append(cleaned)
            text_size += len(cleaned)

        text = "\n\n".join(part for part in text_parts if part)
        doi_match = re.search(r"\b10\.\d{4,9}/[^\s<>\"{}|\\^`\[\]]+", text, re.IGNORECASE)
        doi = doi_match.group(0).rstrip(".,;:)") if doi_match else None
        if not text.strip():
            return PDFExtraction(
                title=title,
                authors=authors,
                doi=doi,
                page_count=page_count,
                text="",
                text_truncated=False,
                status="no_text",
                message="No embedded text was found. This may be an image-only scan; OCR is not enabled.",
            )
        message = f"Text was capped at {max_text_chars:,} characters." if truncated else None
        return PDFExtraction(title, authors, doi, page_count, text, truncated, "processed", message)
    except PDFPageLimitExceeded:
        raise
    except Exception:
        return PDFExtraction(
            title=fallback_title,
            authors=[],
            doi=None,
            page_count=None,
            text="",
            text_truncated=False,
            status="failed",
            message="The file was stored, but its text could not be extracted.",
        )
