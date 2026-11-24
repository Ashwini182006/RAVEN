from __future__ import annotations

import hashlib
import logging
import math
import unicodedata
from datetime import datetime, timezone
from typing import Any, Protocol

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from .config import Settings
from .embedding_provider import EmbeddingNotConfigured, EmbeddingProviderError

logger = logging.getLogger(__name__)


class EmbeddingClient(Protocol):
    provider_name: str
    model: str
    configured: bool

    async def embed_texts(self, texts: list[str], *, task: str | None = None) -> list[list[float]]: ...


class SearchIndexLimitExceeded(Exception):
    pass


class SearchIndexError(Exception):
    pass


ANALYSIS_SECTIONS = (
    ("abstract_summary", "Abstract / Executive Summary"),
    ("research_objective", "Research Objective"),
    ("research_problem", "Research Problem"),
    ("research_questions", "Research Questions"),
    ("research_methodology", "Research Methodology"),
    ("methods_techniques", "Methods and Techniques"),
    ("dataset_data_sources", "Datasets and Data Sources"),
    ("key_findings", "Key Findings"),
    ("results", "Results"),
    ("contributions", "Contributions"),
    ("limitations", "Limitations"),
    ("future_work", "Future Work"),
    ("technologies_models_tools", "Technologies, Models, and Tools"),
    ("keywords", "Keywords"),
)


def _normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _split_text(text: str, max_chars: int, overlap: int) -> list[str]:
    text = text.strip()
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start + max_chars // 2, end)
            if boundary > start:
                end = boundary
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    return chunks


def build_segments(paper: dict[str, Any], settings: Settings) -> list[dict[str, Any]]:
    title = str(paper.get("title") or paper.get("filename") or "Research paper")
    raw_text = paper.get("extracted_text") or ""
    candidates: list[dict[str, Any]] = []
    for index, excerpt in enumerate(_split_text(raw_text, settings.search_segment_chars, settings.search_segment_overlap_chars)):
        candidates.append({
            "source_type": "paper_text",
            "section": None,
            "page_number": None,
            "excerpt": excerpt,
            "embedding_text": f"Paper: {title}\n\n{excerpt}",
            "segment_index": index,
        })

    analysis = paper.get("analysis") or {}
    if analysis.get("status") == "completed":
        sections = analysis.get("sections") or {}
        normalized_source = _normalized(raw_text)
        for section_key, label in ANALYSIS_SECTIONS:
            section = sections.get(section_key) or {}
            content = str(section.get("content") or "").strip()
            evidence = [str(item).strip() for item in section.get("evidence", []) if str(item).strip()]
            if not content or content == "Not explicitly stated in the paper." or not evidence:
                continue
            valid_evidence = [item for item in evidence if _normalized(item) in normalized_source]
            if not valid_evidence:
                continue
            excerpt = valid_evidence[0]
            embedding_text = f"Paper: {title}\nSection: {label}\n{content}\nEvidence: {excerpt}"
            candidates.append({
                "source_type": "analysis",
                "section": section_key,
                "page_number": None,
                "excerpt": excerpt,
                "embedding_text": embedding_text[:settings.search_segment_chars],
                "segment_index": len(candidates),
            })

    for candidate in candidates:
        key = "\n".join((str(paper.get("_id", "")), candidate["source_type"], candidate["section"] or "", str(candidate["segment_index"]), candidate["embedding_text"]))
        candidate["segment_id"] = hashlib.sha256(key.encode("utf-8")).hexdigest()[:40]
    return candidates


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        raise SearchIndexError("Embedding dimensions do not match. Rebuild the workspace search index.")
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        raise SearchIndexError("The embedding provider returned a zero-length vector.")
    return sum(a * b for a, b in zip(left, right)) / (left_norm * right_norm)


async def ensure_workspace_index(
    database: Any,
    owner_id: ObjectId,
    workspace_id: ObjectId,
    papers: list[dict[str, Any]],
    provider: EmbeddingClient,
    settings: Settings,
) -> list[dict[str, Any]]:
    candidates_by_paper = [(paper, build_segments(paper, settings)) for paper in papers if paper.get("extracted_text", "").strip()]
    target_count = sum(len(candidates) for _paper, candidates in candidates_by_paper)
    if target_count > settings.max_semantic_search_segments:
        raise SearchIndexLimitExceeded(
            f"This workspace has {target_count:,} searchable segments; the configured limit is {settings.max_semantic_search_segments:,}."
        )
    if not candidates_by_paper:
        await database.paper_segments.delete_many({"owner_id": owner_id, "workspace_id": workspace_id})
        return []
    if not provider.configured:
        raise EmbeddingNotConfigured("Semantic search is not configured. Set RAVEN_EMBEDDING_API_KEY for the configured embeddings provider.")

    desired: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc)
    for paper, candidates in candidates_by_paper:
        paper_id = paper["_id"]
        existing_rows = await database.paper_segments.find({
            "owner_id": owner_id,
            "workspace_id": workspace_id,
            "paper_id": paper_id,
            "embedding_model": provider.model,
        }).to_list(length=settings.max_semantic_search_segments + 1)
        existing = {row["segment_id"]: row for row in existing_rows}
        missing = [item for item in candidates if item["segment_id"] not in existing]
        for offset in range(0, len(missing), settings.embedding_batch_size):
            batch = missing[offset:offset + settings.embedding_batch_size]
            try:
                vectors = await provider.embed_texts(
                    [item["embedding_text"] for item in batch],
                    task="retrieval.passage" if provider.provider_name == "jina" else None,
                )
            except (EmbeddingProviderError, EmbeddingNotConfigured):
                raise
            except Exception as exc:
                logger.warning("RAVEN embedding generation failed for paper %s (%s)", paper_id, type(exc).__name__)
                raise EmbeddingProviderError("Paper embeddings could not be generated. Retry the search.") from exc
            if len(vectors) != len(batch) or not vectors or any(not vector for vector in vectors):
                raise EmbeddingProviderError("The embedding provider returned an incomplete vector batch.")
            dimensions = {len(vector) for vector in vectors}
            if len(dimensions) != 1 or any(not math.isfinite(float(value)) for vector in vectors for value in vector):
                raise EmbeddingProviderError("The embedding provider returned invalid vectors.")
            for candidate, vector in zip(batch, vectors):
                document = {
                    "_id": ObjectId(),
                    "owner_id": owner_id,
                    "workspace_id": workspace_id,
                    "paper_id": paper_id,
                    "paper_title": paper.get("title") or paper.get("filename") or "Research paper",
                    "filename": paper.get("filename", "research-paper.pdf"),
                    "segment_id": candidate["segment_id"],
                    "segment_index": candidate["segment_index"],
                    "segment_text": candidate["embedding_text"],
                    "source_excerpt": candidate["excerpt"],
                    "source_type": candidate["source_type"],
                    "section": candidate["section"],
                    "page_number": candidate["page_number"],
                    "embedding": [float(value) for value in vector],
                    "embedding_model": provider.model,
                    "created_at": now,
                    "updated_at": now,
                }
                try:
                    await database.paper_segments.insert_one(document)
                    existing[candidate["segment_id"]] = document
                except DuplicateKeyError:
                    # Another request indexed this segment at the same time; read the persisted vector.
                    duplicate = await database.paper_segments.find_one({
                        "owner_id": owner_id, "workspace_id": workspace_id,
                        "paper_id": paper_id, "segment_id": candidate["segment_id"],
                        "embedding_model": provider.model,
                    })
                    if duplicate:
                        existing[candidate["segment_id"]] = duplicate
        ids = [candidate["segment_id"] for candidate in candidates]
        if ids:
            await database.paper_segments.delete_many({
                "owner_id": owner_id, "workspace_id": workspace_id, "paper_id": paper_id,
                "$or": [{"embedding_model": {"$ne": provider.model}}, {"segment_id": {"$nin": ids}}],
            })
        else:
            await database.paper_segments.delete_many({"owner_id": owner_id, "workspace_id": workspace_id, "paper_id": paper_id})
        for candidate in candidates:
            row = existing.get(candidate["segment_id"])
            if row:
                # Refresh source metadata while preserving the already computed embedding.
                row.update({
                    "paper_title": paper.get("title") or paper.get("filename") or "Research paper",
                    "filename": paper.get("filename", "research-paper.pdf"),
                    "segment_text": candidate["embedding_text"],
                    "source_excerpt": candidate["excerpt"],
                    "source_type": candidate["source_type"],
                    "section": candidate["section"],
                    "page_number": candidate["page_number"],
                    "updated_at": now,
                })
                await database.paper_segments.update_one(
                    {"owner_id": owner_id, "workspace_id": workspace_id, "paper_id": paper_id, "segment_id": candidate["segment_id"], "embedding_model": provider.model},
                    {"$set": {key: value for key, value in row.items() if key not in {"_id", "owner_id", "workspace_id", "paper_id", "segment_id", "embedding_model", "embedding", "created_at"}}},
                )
                desired.append(row)
    # Remove records for deleted papers and old embedding models in this owner's workspace.
    paper_ids = [paper["_id"] for paper in papers]
    for paper in papers:
        if not (paper.get("extracted_text") or "").strip():
            await database.paper_segments.delete_many({"owner_id": owner_id, "workspace_id": workspace_id, "paper_id": paper["_id"]})
    if paper_ids:
        await database.paper_segments.delete_many({
            "owner_id": owner_id,
            "workspace_id": workspace_id,
            "$or": [{"embedding_model": {"$ne": provider.model}}, {"paper_id": {"$nin": paper_ids}}],
        })
    else:
        await database.paper_segments.delete_many({"owner_id": owner_id, "workspace_id": workspace_id})
    return desired


async def semantic_search(
    database: Any,
    owner_id: ObjectId,
    workspace_id: ObjectId,
    query: str,
    limit: int,
    provider: EmbeddingClient,
    settings: Settings,
    selected_paper_ids: list[ObjectId] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    query_filter: dict[str, Any] = {"owner_id": owner_id, "workspace_id": workspace_id}
    if selected_paper_ids is not None:
        query_filter["_id"] = {"$in": selected_paper_ids}
    papers = await database.papers.find(query_filter).to_list(length=1001)
    if len(papers) > 1000:
        raise SearchIndexLimitExceeded("This workspace has more than 1,000 papers. Narrow the selected paper set before searching.")
    indexed = await ensure_workspace_index(database, owner_id, workspace_id, papers, provider, settings)
    if not indexed:
        return [], 0
    try:
        query_embedding = (await provider.embed_texts(
            [query], task="retrieval.query" if provider.provider_name == "jina" else None
        ))[0]
    except (EmbeddingProviderError, EmbeddingNotConfigured):
        raise
    except Exception as exc:
        logger.warning("RAVEN query embedding failed (%s)", type(exc).__name__)
        raise EmbeddingProviderError("The search query could not be embedded. Retry the search.") from exc
    ranked = []
    for row in indexed:
        similarity = cosine_similarity(query_embedding, row["embedding"])
        ranked.append((similarity, row))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [{**row, "similarity": score} for score, row in ranked[:limit]], len(indexed)
