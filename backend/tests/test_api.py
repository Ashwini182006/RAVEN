from __future__ import annotations

import os
import sys
import unittest
import unittest.mock
import asyncio
import json
from io import BytesIO
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("RAVEN_AUTH_SECRET", "test-only-secret-that-is-at-least-thirty-two-bytes")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError
from pypdf import PdfReader
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app
from app.security import create_session_token, read_session_token, verify_password, hash_password
from app.ai_usage_service import free_ai_generation
from app.routers.analyses import get_analysis_provider
from app.routers.search import get_embedding_provider
from app.routers.gap_discoveries import get_analysis_provider as get_gap_analysis_provider
from app.routers.gap_discoveries import get_embedding_provider as get_gap_embedding_provider
from app.routers.contradictions import get_analysis_provider as get_contradiction_analysis_provider
from app.routers.contradictions import get_embedding_provider as get_contradiction_embedding_provider
from app.routers.research_ideas import get_analysis_provider as get_idea_analysis_provider
from app.routers.research_ideas import get_embedding_provider as get_idea_embedding_provider
from app.routers.code_syntheses import get_analysis_provider as get_code_analysis_provider
from app.routers.code_verifications import get_sandbox_executor
from app.embedding_provider import OpenAIEmbeddingProvider
from app.schemas import ANALYSIS_FIELDS, SYNTHESIS_FIELDS, SynthesisSectionsProposal
from app.analysis_service import AnalysisProviderError, AnalysisOutputError, OpenAIResponsesProvider, analyze_paper
from app.synthesis_service import SynthesisOutputError, validate_synthesis
from app.schemas import GapDiscoveryProposal
from app.gap_miner_service import GapMinerError, validate_gap_candidates
from app.code_verification_service import _dependency_results, _syntax_results, _validate_artifact_set, verify_artifacts


class FakeCursor:
    def __init__(self, rows: list[dict]):
        self.rows = rows

    def sort(self, field: str, direction: int):
        self.rows.sort(key=lambda item: item[field], reverse=direction < 0)
        return self

    def skip(self, count: int):
        self.rows = self.rows[count:]
        return self

    async def to_list(self, length: int):
        return deepcopy(self.rows[:length])


class FakeCollection:
    def __init__(self, name=""):
        self.rows: list[dict] = []
        self.name = name
        self.indexes = {"_id_": {"key": [("_id", 1)]}}

    async def create_index(self, keys=(), **kwargs):
        name = kwargs.get("name", "test-index")
        self.indexes[name] = {"key": keys, **kwargs}
        return name

    async def index_information(self):
        return deepcopy(self.indexes)

    async def insert_one(self, document: dict):
        if "email" in document and any(row.get("email") == document["email"] for row in self.rows):
            raise DuplicateKeyError("duplicate email")
        if self.name == "paper_segments" and any(
            all(row.get(key) == document.get(key) for key in ("owner_id", "workspace_id", "paper_id", "embedding_model", "segment_id"))
            for row in self.rows
        ):
            raise DuplicateKeyError("duplicate segment")
        self.rows.append(deepcopy(document))
        return SimpleNamespace(inserted_id=document["_id"])

    async def find_one(self, query: dict):
        for row in self.rows:
            if self._matches_query(row, query):
                return deepcopy(row)
        return None

    @staticmethod
    def _matches(actual, expected):
        if isinstance(expected, dict):
            if "$gt" in expected:
                return actual is not None and actual > expected["$gt"]
            if "$lt" in expected:
                return actual is not None and actual < expected["$lt"]
            if "$ne" in expected:
                return actual != expected["$ne"]
            if "$in" in expected:
                return actual in expected["$in"] or (isinstance(actual, list) and any(item in expected["$in"] for item in actual))
            if "$nin" in expected:
                return actual not in expected["$nin"] and not (isinstance(actual, list) and any(item in expected["$nin"] for item in actual))
        if isinstance(actual, list) and not isinstance(expected, list):
            return expected in actual
        return actual == expected

    @classmethod
    def _matches_query(cls, row: dict, query: dict):
        for key, value in query.items():
            if key == "$or":
                if not any(cls._matches_query(row, branch) for branch in value):
                    return False
            else:
                actual = row
                for part in key.split("."):
                    actual = actual.get(part) if isinstance(actual, dict) else None
                if not cls._matches(actual, value):
                    return False
        return True

    def find(self, query: dict):
        rows = [row for row in self.rows if self._matches_query(row, query)]
        return FakeCursor(deepcopy(rows))

    async def find_one_and_update(self, query: dict, update: dict, **_kwargs):
        for row in self.rows:
            if self._matches_query(row, query):
                row.update(update["$set"])
                return deepcopy(row)
        return None

    async def update_one(self, query: dict, update: dict, **kwargs):
        for row in self.rows:
            if self._matches_query(row, query):
                row.update(deepcopy(update["$set"]))
                return SimpleNamespace(matched_count=1, modified_count=1)
        if kwargs.get("upsert"):
            row = deepcopy(update.get("$setOnInsert", {}))
            row.update(deepcopy(update.get("$set", {})))
            row.setdefault("_id", ObjectId())
            self.rows.append(row)
            return SimpleNamespace(matched_count=0, modified_count=0, upserted_id=row["_id"])
        return SimpleNamespace(matched_count=0, modified_count=0)

    async def delete_one(self, query: dict):
        for index, row in enumerate(self.rows):
            if self._matches_query(row, query):
                del self.rows[index]
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)

    async def delete_many(self, query: dict):
        before = len(self.rows)
        self.rows = [row for row in self.rows if not self._matches_query(row, query)]
        return SimpleNamespace(deleted_count=before - len(self.rows))

    async def count_documents(self, query: dict):
        return sum(1 for row in self.rows if self._matches_query(row, query))


class FakeDatabase:
    def __init__(self):
        self.users = FakeCollection()
        self.workspaces = FakeCollection()
        self.sessions = FakeCollection()
        self.papers = FakeCollection()
        self.paper_segments = FakeCollection("paper_segments")
        self.syntheses = FakeCollection("syntheses")
        self.gap_discoveries = FakeCollection("gap_discoveries")
        self.contradiction_detections = FakeCollection("contradiction_detections")
        self.research_ideas = FakeCollection("research_ideas")
        self.code_syntheses = FakeCollection("code_syntheses")
        self.code_verifications = FakeCollection("code_verifications")
        self.final_research_reports = FakeCollection("final_research_reports")
        self.user_settings = FakeCollection("user_settings")

    def __getitem__(self, name: str):
        return getattr(self, name)

    async def list_collection_names(self):
        return [name for name, value in vars(self).items() if isinstance(value, FakeCollection)]


class FakeGridOut:
    def __init__(self, content: bytes):
        self.content = content
        self.read = False

    async def readchunk(self):
        if self.read:
            return b""
        self.read = True
        return self.content

    async def close(self):
        return None


class FakeGridIn:
    def __init__(self, bucket, filename: str, metadata: dict):
        self.bucket = bucket
        self.filename = filename
        self.metadata = metadata
        self._id = ObjectId()
        self.content = bytearray()

    async def __aenter__(self):
        return self

    async def write(self, chunk: bytes):
        self.content.extend(chunk)

    async def __aexit__(self, *_args):
        self.bucket.files[self._id] = bytes(self.content)


class FakeGridFSBucket:
    def __init__(self, _database, **_kwargs):
        self.files = {}

    def open_upload_stream(self, filename: str, metadata: dict):
        return FakeGridIn(self, filename, metadata)

    async def open_download_stream(self, file_id):
        return FakeGridOut(self.files[file_id])

    async def delete(self, file_id):
        self.files.pop(file_id, None)


class FakeAdmin:
    async def command(self, command: str, **_kwargs):
        assert command == "ping"
        return {"ok": 1}


class FakeMongoClient:
    def __init__(self, *_args, **_kwargs):
        self.admin = FakeAdmin()
        self.database = FakeDatabase()
        self.closed = False

    def __getitem__(self, _name: str):
        return self.database

    async def close(self):
        self.closed = True


class MockAnalysisProvider:
    provider_name = "mock-provider"
    model = "mock-analysis-model"
    configured = True

    def __init__(self):
        self.calls = 0
        self.prompts = []
        self.failure = False
        self.malformed = False
        self.invalid_citation = False
        self.invalid_gap_reference = False
        self.invalid_gap_quote = False
        self.duplicate_gaps = False
        self.invalid_contradiction_reference = False
        self.invalid_contradiction_quote = False
        self.duplicate_contradictions = False
        self.contradiction_relationship = "direct_conflict"
        self.contradiction_comparability = "high"
        self.invalid_idea_reference = False
        self.invalid_idea_quote = False
        self.invalid_code_path = False
        self.duplicate_code_paths = False
        self.missing_code_file = False
        self.oversized_code_file = False


    async def generate_json(self, _instructions, prompt, _schema, schema_name="raven_paper_analysis"):
        self.calls += 1
        self.prompts.append(prompt)
        if self.failure:
            raise AnalysisProviderError("The analysis provider could not complete the request. Retry or check server provider configuration.")
        if self.malformed:
            return {"unexpected": True}
        if schema_name == "raven_literature_synthesis":
            context = json.loads(prompt.split("RETRIEVED SOURCES:\n", 1)[1])
            citation_source = context[0]
            cited_id = "not-an-allowed-segment" if self.invalid_citation else citation_source["segment_id"]
            citation = {"segment_id": cited_id}
            claims = {name: {"content": "The selected studies investigate related research questions.", "citations": [citation]} for name in SYNTHESIS_FIELDS}
            for field in ("differences_in_results", "comparative_summary"):
                sources = []
                seen_papers = set()
                for item in context:
                    if item["paper_id"] not in seen_papers:
                        seen_papers.add(item["paper_id"])
                    sources.append({"segment_id": item["segment_id"]})
                claims[field]["citations"] = sources[:2]
            return claims
        if schema_name == "raven_research_gap_discovery":
            context = json.loads(prompt.split("RETRIEVED SOURCE SEGMENTS (the only allowed citation targets):\n", 1)[1])
            cited = []
            seen = set()
            for item in context:
                if item["paper_id"] not in seen:
                    seen.add(item["paper_id"])
                    cited.append({"segment_id": item["segment_id"]})
            if self.invalid_gap_reference:
                cited[0]["segment_id"] = "not-an-allowed-segment"
            elif self.invalid_gap_quote:
                cited[0]["excerpt"] = "invented source quotation"
            proposal = {
                "title": "Limited evaluation across research settings", "category": "evaluation",
                "description": "The selected papers provide limited evidence about evaluation across settings.",
                "evidence_explanation": "The retrieved passages show that the selected work is bounded to its described setting.",
                "why_it_matters": "Broader evaluation may help establish transferability.",
                "what_research_has_addressed": "The cited papers report their own study settings.",
                "what_appears_insufficiently_addressed": "The selected evidence does not establish evaluation across additional settings.",
                "suggested_research_direction": "Evaluate the approach in additional settings and report comparable measures.",
                "potential_research_question": "How does the approach perform across different study settings?",
                "citations": cited[:2], "related_methodologies": [], "related_datasets": [], "related_techniques": [],
            }
            return {"candidates": [proposal, dict(proposal)] if self.duplicate_gaps else [proposal]}
        if schema_name == "raven_contradiction_detection":
            context = json.loads(prompt.split("RETRIEVED EVIDENCE (the only allowed citation targets):\n", 1)[1])
            by_paper = {}
            for item in context:
                by_paper.setdefault(item["paper_id"], item)
            items = list(by_paper.values())
            refs = [[{"segment_id": item["segment_id"]}] for item in items[:3]]
            if self.invalid_contradiction_reference:
                refs[0][0]["segment_id"] = "outside-segment"
            elif self.invalid_contradiction_quote:
                refs[0][0]["excerpt"] = "fabricated contradiction quote"
            claims = []
            for index, item in enumerate(items[:3]):
                position = "supports" if index == 0 else "opposes" if index == 1 else "conditional"
                claims.append({"claim": f"Study {index + 1} reports a distinct outcome for the comparison.", "position": position, "references": refs[index]})
            candidate = {
                "title": "Different reported outcomes for the evaluated approach", "category": "findings_contradiction",
                "comparison_topic": "Reported outcome of the evaluated approach", "description": "The selected studies report outcomes that may disagree.",
                "claims": claims, "disagreement_explanation": "The reported outcomes point in different directions, subject to study comparability.",
                "methodological_differences": ["Methods require closer comparison."], "dataset_differences": [],
                "context_differences": [], "metric_differences": [], "possible_explanations": ["Differences in study design may contribute."],
                "relationship": self.contradiction_relationship, "relationship_note": "Interpret cautiously and compare the study conditions.",
                "comparability": self.contradiction_comparability, "comparability_explanation": "Available context supports a preliminary comparison.",
                "missing_methodological_details": ["Full protocol details should be checked in the source papers."],
                "suggested_research_investigation": "Compare protocols and evaluate both approaches under matched conditions.",
            }
            return {"candidates": [candidate, dict(candidate)] if self.duplicate_contradictions else [candidate]}
        if schema_name == "raven_research_idea_generation":
            sources = json.loads(prompt.split("RETRIEVED EVIDENCE (the only allowed citation targets):\n", 1)[1])
            gap_context = json.loads(prompt.split("SAVED RESEARCH GAP CANDIDATES (IDs are linkable only when listed):\n", 1)[1].split("\nSAVED CONTRADICTION CANDIDATES", 1)[0])
            contradiction_context = json.loads(prompt.split("SAVED CONTRADICTION CANDIDATES (IDs are linkable only when listed):\n", 1)[1].split("\nSAVED SYNTHESIS", 1)[0])
            refs = [{"segment_id": item["segment_id"], "excerpt": item["source_excerpt"]} for item in sources[:2]]
            if self.invalid_idea_reference:
                refs[0]["segment_id"] = "invented-segment"
            elif self.invalid_idea_quote:
                refs[0]["excerpt"] = "fabricated idea evidence"
            score = {"score": 3, "explanation": "A preliminary assessment from the supplied workspace."}
            candidate = {
                "title": "Compare reported methods across research settings", "category": "comparative_research",
                "short_summary": "Compare approaches using aligned evaluation conditions.", "detailed_description": "A focused comparison of methods reported by selected studies.",
                "research_problem": "Reported approaches have not been compared under shared conditions.", "motivation": "Aligned evaluation may clarify differences in reported findings.",
                "evidence_based_rationale": "The cited papers describe related approaches.", "opportunity_addressed": "Cross-study comparability.",
                "related_contradiction_summary": None, "research_objectives": ["Compare reported approaches"], "research_questions": ["How do approaches compare under aligned conditions?"],
                "proposed_methodology": [{"description":"Use a controlled comparative evaluation.","provenance":"ai_generated_suggestion"}], "suggested_techniques": [],
                "dataset_requirements": [], "suggested_evaluation_metrics": [], "expected_contribution":"A clearer account of comparative performance.", "potential_applications":[],
                "implementation_complexity":"moderate", "complexity_explanation":"Requires aligned evaluation.", "resource_requirements":["Access to comparable data"], "limitations_and_risks":["Source descriptions may omit implementation details."],
                "feasibility_indicator":"moderate", "feasibility_explanation":"Depends on access to compatible data.", "research_relevance":score, "feasibility_score":score,
                "potential_contribution_score":score, "scope_clarity":score, "linked_gap_ids":[gap_context[0]["gap_id"]] if gap_context else [], "linked_contradiction_ids":[contradiction_context[0]["contradiction_id"]] if contradiction_context else [], "citations":refs,
            }
            return {"ideas":[candidate]}
        if schema_name == "raven_code_synthesis_plan":
            context=json.loads(prompt)
            source_ids=[ref["segment_id"] for ref in context["evidence"][:1]]
            requirement={"description":"Compare the selected approaches using configurable inputs.","provenance":"idea_supported","source_reference_segment_ids":[]}
            return {"idea_title":context["idea"]["title"],"research_problem":context["idea"]["research_problem"],"implementation_objectives":[requirement],"methodology":[requirement],"architecture_overview":"A compact Python project with configuration and a single research entry point.","required_modules":[{"name":"Research entry point","path":"main.py","purpose":"Validate input data and summarize the comparison."}],"required_files":["main.py","README.md","requirements.txt"],"dependencies":[],"dataset_requirements":[],"expected_inputs":["A CSV input path"],"expected_outputs":["A summary CSV"],"implementation_steps":["Load and validate input data.","Write a summary."],"risks":["Dataset schema may differ."],"missing_information":["The intended dataset schema is unspecified."],"assumptions":["CSV input is acceptable."]}
        if schema_name == "raven_code_synthesis_files":
            context=json.loads(prompt); ids=context["allowed_evidence_segment_ids"][:1]
            main_path="../escape.py" if self.invalid_code_path else "main.py"
            artifacts=[{"path":main_path,"purpose":"Research entry point.","content":"def main():\n    raise NotImplementedError('Provide the project dataset before running the analysis.')\n","generation_status":"complete","source_reference_segment_ids":ids},{"path":"README.md","purpose":"Project instructions.","content":"# Research implementation draft\n\nThis draft expects a user-provided CSV dataset. No results are generated.\n","generation_status":"complete","source_reference_segment_ids":ids},{"path":"requirements.txt","purpose":"Python dependencies.","content":"# Uses only the Python standard library.\n","generation_status":"complete","source_reference_segment_ids":[]}]
            if self.oversized_code_file: artifacts[0]["content"]="x"*40001
            if self.missing_code_file: artifacts.pop()
            if self.duplicate_code_paths: artifacts.append(dict(artifacts[0]))
            return {"artifacts":artifacts}
        evidence = "A research finding with supporting evidence."
        section = {"content": "The paper states a finding.", "evidence": [evidence]}
        return {"paper_title": {"content": "Mock title", "evidence": [evidence]}, **{name: section for name in ANALYSIS_FIELDS}}


class MockEmbeddingProvider:
    provider_name = "jina"
    model = "mock-embedding-model-v1"
    configured = True

    def __init__(self):
        self.inputs = []
        self.tasks = []
        self.failure = False

    async def embed_texts(self, texts, *, task=None):
        if self.failure:
            from app.embedding_provider import EmbeddingProviderError
            raise EmbeddingProviderError("Embedding provider test failure")
        self.inputs.extend(texts)
        self.tasks.append(task)
        vectors = []
        for value in texts:
            normalized = value.casefold()
            if "urban heat" in normalized or "climate" in normalized:
                vectors.append([1.0, 0.0])
            elif "neural" in normalized or "transformer" in normalized:
                vectors.append([0.0, 1.0])
            else:
                vectors.append([0.7, 0.7])
        return vectors


class MockSandboxExecutor:
    def __init__(self):
        self.calls=[]
        self.unavailable=False
        self.execution_status="passed"
        self.exit_code=0
        self.timeout=False
        self.standard_output="mock stdout"
        self.standard_error=""

    async def run(self, artifacts, profile, settings):
        from app.sandbox_executor import SandboxResult, SandboxUnavailable
        self.calls.append((profile,[item["path"] for item in artifacts]))
        if self.unavailable:
            raise SandboxUnavailable("Mock isolated sandbox unavailable")
        status="timed_out" if self.timeout else self.execution_status
        return SandboxResult(status,self.exit_code,self.standard_output,self.standard_error or ("mock stderr" if status!="passed" else ""),False,self.timeout,"not_exceeded",17,"available",{"engine":"mock sandbox","network":"none","non_root":True})


class RavenApiTests(unittest.TestCase):
    def setUp(self):
        self.clients: list[FakeMongoClient] = []

        def factory(*args, **kwargs):
            client = FakeMongoClient(*args, **kwargs)
            self.clients.append(client)
            return client

        settings = Settings(
            mongodb_uri="mongodb://test.invalid",
            mongodb_database="raven_test",
            auth_secret="test-only-secret-that-is-at-least-thirty-two-bytes",
            session_ttl_seconds=3600,
            cookie_secure=False,
            cors_origins=("http://localhost:5173",),
        )
        self.buckets = []

        def bucket_factory(database, **kwargs):
            bucket = FakeGridFSBucket(database)
            self.buckets.append(bucket)
            return bucket

        self.client = TestClient(create_app(settings, mongo_client_factory=factory, paper_bucket_factory=bucket_factory))
        self.client.__enter__()
        self.analysis_provider = MockAnalysisProvider()
        self.embedding_provider = MockEmbeddingProvider()
        self.sandbox_executor = MockSandboxExecutor()
        self.client.app.dependency_overrides[get_analysis_provider] = lambda: self.analysis_provider
        self.client.app.dependency_overrides[get_embedding_provider] = lambda: self.embedding_provider
        self.client.app.dependency_overrides[get_gap_analysis_provider] = lambda: self.analysis_provider
        self.client.app.dependency_overrides[get_gap_embedding_provider] = lambda: self.embedding_provider
        self.client.app.dependency_overrides[get_contradiction_analysis_provider] = lambda: self.analysis_provider
        self.client.app.dependency_overrides[get_contradiction_embedding_provider] = lambda: self.embedding_provider
        self.client.app.dependency_overrides[get_idea_analysis_provider] = lambda: self.analysis_provider
        self.client.app.dependency_overrides[get_idea_embedding_provider] = lambda: self.embedding_provider
        self.client.app.dependency_overrides[get_code_analysis_provider] = lambda: self.analysis_provider
        self.client.app.dependency_overrides[get_sandbox_executor] = lambda: self.sandbox_executor

    @staticmethod
    def pdf_bytes(text: str = "A research finding with supporting evidence.") -> bytes:
        content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        ]
        output = bytearray(b"%PDF-1.4\n")
        offsets = [0]
        for index, obj in enumerate(objects, start=1):
            offsets.append(len(output))
            output.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
        xref = len(output)
        output.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
        for offset in offsets[1:]:
            output.extend(f"{offset:010d} 00000 n \n".encode())
        output.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
        return bytes(output)

    def tearDown(self):
        self.client.__exit__(None, None, None)

    def register(self, email: str) -> dict:
        response = self.client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "well-kept-raven-password"},
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.last_auth_response = response
        return response.json()["user"]

    def reset_free_ai_usage_for_test(self):
        """Give an existing test account a fresh test entitlement for independent feature coverage."""
        user_id = ObjectId(self.client.get("/api/v1/auth/me").json()["id"])
        asyncio.run(self.clients[0].database.users.update_one(
            {"_id": user_id},
            {"$set": {"free_ai_usage_status": "available", "free_ai_reservation_id": None, "free_ai_reserved_until": None}},
        ))

    def test_authentication_workspace_crud_and_owner_isolation(self):
        self.assertEqual(self.client.get("/api/v1/health").json(), {"status": "ok", "database": "connected"})
        user = self.register("Researcher@example.com")
        owner_session = self.client.cookies.get("raven_session")
        self.assertEqual(user["email"], "researcher@example.com")
        self.assertNotIn("password", user)
        self.assertNotIn("password_hash", user)
        self.assertTrue(self.client.cookies.get("raven_session"))
        self.assertIn("httponly", self.last_auth_response.headers["set-cookie"].lower())
        self.assertEqual(self.client.get("/api/v1/auth/me").json()["id"], user["id"])

        created = self.client.post(
            "/api/v1/workspaces",
            json={"name": "  Urban heat  ", "topic": "  Cooling interventions  "},
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(created.status_code, 201, created.text)
        workspace = created.json()
        self.assertEqual(workspace["name"], "Urban heat")
        self.assertEqual(workspace["topic"], "Cooling interventions")
        workspace_id = workspace["id"]
        self.assertEqual(len(self.client.get("/api/v1/workspaces").json()), 1)
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{workspace_id}").json()["name"], "Urban heat")

    def test_one_time_free_ai_allowance_is_persistent_global_and_failure_safe(self):
        user = self.register("free-allowance@example.com")
        self.assertEqual(user["free_ai_usage_status"], "available")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Free run", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        first = self.create_paper(workspace["id"], "one.pdf", "Urban heat exposure increases in dense neighborhoods.").json()
        second = self.create_paper(workspace["id"], "two.pdf", "Urban heat models evaluate neighborhood exposure.").json()
        synthesis_url = f"/api/v1/workspaces/{workspace['id']}/syntheses"

        self.analysis_provider.failure = True
        failed = self.client.post(synthesis_url, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(failed.status_code, 502)
        self.assertEqual(self.client.get("/api/v1/auth/me").json()["free_ai_usage_status"], "available")

        self.analysis_provider.failure = False
        completed = self.client.post(synthesis_url, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertEqual(self.client.get("/api/v1/auth/me").json()["free_ai_usage_status"], "used")
        self.assertEqual(self.client.get(f"{synthesis_url}/{completed.json()['id']}").status_code, 200)
        calls = self.analysis_provider.calls
        cached = self.client.post(synthesis_url, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(cached.status_code, 200, cached.text)
        self.assertEqual(cached.json()["id"], completed.json()["id"])
        blocked = self.client.post(
            f"/api/v1/workspaces/{workspace['id']}/papers/{first['id']}/analysis",
            json={}, headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(blocked.status_code, 403)
        self.assertIn("one-time free AI allowance has been used", blocked.json()["detail"])
        self.assertEqual(self.analysis_provider.calls, calls)
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{workspace['id']}/papers/{second['id']}/analysis").status_code, 200)

        self.client.post("/api/v1/auth/logout", headers={"Origin": "http://localhost:5173"})
        self.client.post("/api/v1/auth/login", json={"email": "free-allowance@example.com", "password": "well-kept-raven-password"}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(self.client.get("/api/v1/auth/me").json()["free_ai_usage_status"], "used")

    def test_free_ai_reservation_blocks_concurrent_generation(self):
        user = self.register("free-allowance-concurrent@example.com")
        user_id = ObjectId(user["id"])

        async def concurrent_attempts():
            import fastapi

            entered = asyncio.Event()
            release = asyncio.Event()

            async def first():
                async with free_ai_generation(self.clients[0].database, user_id):
                    entered.set()
                    await release.wait()

            async def second():
                await entered.wait()
                try:
                    async with free_ai_generation(self.clients[0].database, user_id):
                        pass
                except fastapi.HTTPException as exc:
                    return exc.status_code
                return 200

            first_task = asyncio.create_task(first())
            second_task = asyncio.create_task(second())
            rejected_status = await second_task
            release.set()
            await first_task
            return rejected_status

        self.assertEqual(asyncio.run(concurrent_attempts()), 403)
        self.assertEqual(self.client.get("/api/v1/auth/me").json()["free_ai_usage_status"], "used")

        updated = self.client.patch(
            f"/api/v1/workspaces/{workspace_id}",
            json={"name": "Urban heat resilience"},
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["name"], "Urban heat resilience")
        self.assertEqual(updated.json()["topic"], "Cooling interventions")
        self.assertEqual(
            self.client.patch(
                f"/api/v1/workspaces/{workspace_id}",
                json={"name": None},
                headers={"Origin": "http://localhost:5173"},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/workspaces/{workspace_id}",
                json={},
                headers={"Origin": "http://localhost:5173"},
            ).status_code,
            422,
        )

        self.client.post(
            "/api/v1/auth/logout", headers={"Origin": "http://localhost:5173"}
        )
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/workspaces").status_code, 401)
        self.client.cookies.set("raven_session", owner_session)
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)
        self.client.cookies.clear()
        second_user = self.register("other@example.com")
        self.assertNotEqual(second_user["id"], user["id"])
        self.assertEqual(self.client.get("/api/v1/workspaces").json(), [])
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{workspace_id}").status_code, 404)
        self.assertEqual(
            self.client.delete(
                f"/api/v1/workspaces/{workspace_id}",
                headers={"Origin": "http://localhost:5173"},
            ).status_code,
            404,
        )

        self.client.post("/api/v1/auth/logout", headers={"Origin": "http://localhost:5173"})
        owner_login = self.client.post(
            "/api/v1/auth/login",
            json={"email": "researcher@example.com", "password": "well-kept-raven-password"},
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(owner_login.status_code, 200)

        deleted = self.client.delete(
            f"/api/v1/workspaces/{workspace_id}",
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.client.get("/api/v1/workspaces").json(), [])

        self.client.post("/api/v1/auth/logout", headers={"Origin": "http://localhost:5173"})
        wrong_password = self.client.post(
            "/api/v1/auth/login",
            json={"email": "other@example.com", "password": "not-the-right-password"},
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(wrong_password.status_code, 401)
        login = self.client.post(
            "/api/v1/auth/login",
            json={"email": "other@example.com", "password": "well-kept-raven-password"},
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(self.client.get("/api/v1/auth/me").json()["id"], second_user["id"])

    def test_validation_duplicate_email_and_origin_checks(self):
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/register",
                json={"email": "not-an-email", "password": "well-kept-raven-password"},
                headers={"Origin": "http://localhost:5173"},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/register",
                json={"email": "test@example.com", "password": "short"},
                headers={"Origin": "http://localhost:5173"},
            ).status_code,
            422,
        )
        user = self.register("test@example.com")
        duplicate = self.client.post(
            "/api/v1/auth/register",
            json={"email": "test@example.com", "password": "well-kept-raven-password"},
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(duplicate.status_code, 409)

        blank_name = self.client.post(
            "/api/v1/workspaces",
            json={"name": "   ", "topic": "topic"},
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(blank_name.status_code, 422)
        oversized = self.client.post(
            "/api/v1/workspaces",
            json={"name": "x" * 121, "topic": ""},
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(oversized.status_code, 422)
        forbidden_origin = self.client.post(
            "/api/v1/workspaces",
            json={"name": "Blocked", "topic": ""},
            headers={"Origin": "https://attacker.example"},
        )
        self.assertEqual(forbidden_origin.status_code, 403)
        self.assertEqual(self.client.get("/api/v1/workspaces").json(), [])

    def test_password_hash_and_signed_session_integrity(self):
        stored = hash_password("well-kept-raven-password")
        self.assertNotIn("well-kept-raven-password", stored)
        self.assertTrue(verify_password("well-kept-raven-password", stored))
        self.assertFalse(verify_password("wrong", stored))
        token = create_session_token(str(ObjectId()), str(ObjectId()), "some-secret-with-more-than-32-bytes", 300)
        self.assertIsNotNone(read_session_token(token, "some-secret-with-more-than-32-bytes"))
        self.assertIsNone(read_session_token(token + "broken", "some-secret-with-more-than-32-bytes"))

    def test_pdf_library_upload_detail_download_delete_and_validation(self):
        self.register("papers@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "PDFs", "topic": "test"}, headers={"Origin": "http://localhost:5173"}).json()
        pdf = self.pdf_bytes()
        uploaded = self.client.post(f"/api/v1/workspaces/{workspace['id']}/papers", files={"file": ("study.pdf", pdf, "application/pdf")}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        paper = uploaded.json()
        self.assertEqual(paper["extraction_status"], "processed")
        self.assertIn("supporting evidence", paper["text_preview"])
        self.assertEqual(paper["page_count"], 1)
        listing = self.client.get(f"/api/v1/workspaces/{workspace['id']}/papers")
        self.assertEqual([row["id"] for row in listing.json()], [paper["id"]])
        detail = self.client.get(f"/api/v1/workspaces/{workspace['id']}/papers/{paper['id']}")
        self.assertIn("research finding", detail.json()["extracted_text"])
        download = self.client.get(f"/api/v1/workspaces/{workspace['id']}/papers/{paper['id']}/download")
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.content, pdf)
        self.assertEqual(self.client.get("/api/v1/papers/summary").json()["processed"], 1)
        invalid = self.client.post(f"/api/v1/workspaces/{workspace['id']}/papers", files={"file": ("bad.pdf", b"not a pdf", "application/pdf")}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(invalid.status_code, 415)
        self.assertEqual(self.client.get("/api/v1/papers/summary").json()["total"], 1)
        self.client.post("/api/v1/auth/logout", headers={"Origin": "http://localhost:5173"})
        self.register("second-papers@example.com")
        self.assertEqual(self.client.get("/api/v1/papers/summary").json()["total"], 0)
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{workspace['id']}/papers").status_code, 404)
        self.client.post("/api/v1/auth/logout", headers={"Origin": "http://localhost:5173"})
        self.client.post("/api/v1/auth/login", json={"email": "papers@example.com", "password": "well-kept-raven-password"}, headers={"Origin": "http://localhost:5173"})
        deleted = self.client.delete(f"/api/v1/workspaces/{workspace['id']}/papers/{paper['id']}", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{workspace['id']}/papers").json(), [])

    def test_workspace_deletion_removes_associated_paper_and_file(self):
        self.register("cascade@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Cascade", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        uploaded = self.client.post(f"/api/v1/workspaces/{workspace['id']}/papers", files={"file": ("cascade.pdf", self.pdf_bytes(), "application/pdf")}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        self.assertEqual(self.client.delete(f"/api/v1/workspaces/{workspace['id']}", headers={"Origin": "http://localhost:5173"}).status_code, 204)
        self.assertEqual(self.client.get("/api/v1/papers/summary").json()["total"], 0)
        self.assertEqual(self.buckets[0].files, {})

    def create_analysis_paper(self, email="analysis@example.com"):
        self.register(email)
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Analysis", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        paper = self.client.post(f"/api/v1/workspaces/{workspace['id']}/papers", files={"file": ("analysis.pdf", self.pdf_bytes(), "application/pdf")}, headers={"Origin": "http://localhost:5173"}).json()
        return workspace, paper

    def test_analysis_success_is_persisted_retrieved_and_rerunnable(self):
        workspace, paper = self.create_analysis_paper()
        base = f"/api/v1/workspaces/{workspace['id']}/papers/{paper['id']}/analysis"
        started = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(started.status_code, 200, started.text)
        result = started.json()
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["provider"], "mock-provider")
        self.assertEqual(result["sections"]["research_objective"]["evidence"], ["A research finding with supporting evidence."])
        self.assertEqual(self.client.get(base).json()["status"], "completed")
        self.assertEqual(self.client.get(base + "/status").json()["status"], "completed")
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{workspace['id']}/papers").json()[0]["analysis_status"], "completed")
        self.assertEqual(self.client.get("/api/v1/papers/summary").json()["analyzed"], 1)
        self.assertEqual(self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"}).json()["status"], "completed")
        self.assertEqual(self.analysis_provider.calls, 1)
        rerun = self.client.post(base, json={"rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(rerun.status_code, 403)
        self.assertEqual(self.analysis_provider.calls, 1)
        other_workspace = self.client.post("/api/v1/workspaces", json={"name": "Separate workspace", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        isolated = self.client.get(f"/api/v1/workspaces/{other_workspace['id']}/papers/{paper['id']}/analysis")
        self.assertEqual(isolated.status_code, 404)

    def test_analysis_rejects_empty_text_and_enforces_running_lock(self):
        workspace, paper = self.create_analysis_paper("analysis-state@example.com")
        stored = self.clients[0].database.papers.rows[0]
        stored["extraction_status"] = "no_text"
        stored["extracted_text"] = ""
        base = f"/api/v1/workspaces/{workspace['id']}/papers/{paper['id']}/analysis"
        empty = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(empty.status_code, 422)
        self.assertEqual(self.analysis_provider.calls, 0)
        stored["extraction_status"] = "processed"
        stored["extracted_text"] = "A research finding with supporting evidence."
        stored["analysis"] = {"status": "running", "started_at": datetime.now(timezone.utc)}
        duplicate = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(self.analysis_provider.calls, 0)

    def test_analysis_provider_failure_malformed_output_and_owner_isolation(self):
        workspace, paper = self.create_analysis_paper("analysis-owner@example.com")
        base = f"/api/v1/workspaces/{workspace['id']}/papers/{paper['id']}/analysis"
        self.analysis_provider.failure = True
        failed = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(failed.status_code, 502)
        self.assertEqual(self.client.get(base + "/status").json()["status"], "failed")
        self.analysis_provider.failure = False
        self.analysis_provider.malformed = True
        malformed = self.client.post(base, json={"rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(malformed.status_code, 422)
        self.assertEqual(self.client.get(base).json()["status"], "failed")
        self.client.post("/api/v1/auth/logout", headers={"Origin": "http://localhost:5173"})
        self.register("analysis-outsider@example.com")
        self.assertEqual(self.client.get(base).status_code, 404)
        self.assertEqual(self.client.get(base + "/status").status_code, 404)
        self.assertEqual(self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"}).status_code, 404)

    def test_analysis_not_configured_and_long_text_chunking(self):
        workspace, paper = self.create_analysis_paper("analysis-config@example.com")
        base = f"/api/v1/workspaces/{workspace['id']}/papers/{paper['id']}/analysis"
        self.analysis_provider.configured = False
        unavailable = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual(self.client.get(base + "/status").json()["status"], "not_started")
        self.analysis_provider.configured = True
        settings = Settings(mongodb_uri="mongodb://test.invalid", mongodb_database="raven_test", auth_secret="test-only-secret-that-is-at-least-thirty-two-bytes", session_ttl_seconds=3600, cookie_secure=False, cors_origins=("http://localhost:5173",), analysis_chunk_chars=5000, analysis_max_chunks=2)
        long_paper = {"title": "Long paper", "extracted_text": ("A research finding with supporting evidence. " * 150)}
        result = asyncio.run(analyze_paper(long_paper, self.analysis_provider, settings))
        self.assertEqual(result.paper_title.content, "Long paper")
        self.assertEqual(self.analysis_provider.calls, 3)

    def test_openai_responses_provider_parses_structured_output_without_network(self):
        settings = Settings(mongodb_uri="mongodb://test.invalid", mongodb_database="raven_test", auth_secret="test-only-secret-that-is-at-least-thirty-two-bytes", session_ttl_seconds=3600, cookie_secure=False, cors_origins=("http://localhost:5173",), ai_api_key="test-key", ai_model="test-model")
        provider = OpenAIResponsesProvider(settings)
        response = b'{"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":"{\\"valid\\":true}"}]}]}'
        with unittest.mock.patch.object(OpenAIResponsesProvider, "_send", return_value=response):
            parsed = asyncio.run(provider.generate_json("rules", "paper", {"type": "object"}))
        self.assertEqual(parsed, {"valid": True})
        malformed = b'{"status":"completed","output":[]}'
        with unittest.mock.patch.object(OpenAIResponsesProvider, "_send", return_value=malformed):
            with self.assertRaises(AnalysisOutputError):
                asyncio.run(provider.generate_json("rules", "paper", {"type": "object"}))
        with unittest.mock.patch.object(OpenAIResponsesProvider, "_send", side_effect=TimeoutError()):
            with self.assertRaises(AnalysisProviderError):
                asyncio.run(provider.generate_json("rules", "paper", {"type": "object"}))

    def test_openai_configuration_prefers_openai_key_and_uses_responses_schema_without_network(self):
        openai_key = "dummy-openai-test-key"
        with unittest.mock.patch.dict(os.environ, {
            "RAVEN_AUTH_SECRET": "test-only-secret-that-is-at-least-thirty-two-bytes",
            "RAVEN_AI_PROVIDER": "openai",
            "RAVEN_AI_API_KEY": "dummy-groq-key-must-not-be-used",
            "OPENAI_API_KEY": openai_key,
            "GROQ_API_KEY": "dummy-groq-test-key",
            "RAVEN_AI_MODEL": "gpt-4.1-mini",
            "RAVEN_AI_BASE_URL": "https://api.openai.com/v1/responses",
            "RAVEN_EMBEDDING_PROVIDER": "jina",
            "RAVEN_EMBEDDING_API_KEY": "dummy-jina-test-key",
        }, clear=True):
            settings = Settings.from_env()

        self.assertEqual(settings.ai_provider, "openai")
        self.assertEqual(settings.ai_api_key, openai_key)
        self.assertEqual(settings.ai_model, "gpt-4.1-mini")
        self.assertEqual(settings.ai_base_url, "https://api.openai.com/v1/responses")
        self.assertEqual(settings.embedding_provider, "jina")
        self.assertEqual(settings.embedding_api_key, "dummy-jina-test-key")

        provider = OpenAIResponsesProvider(settings)
        response = b'{"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":"{\\"valid\\":true}"}]}]}'
        schema = {"type": "object", "additionalProperties": False, "properties": {"valid": {"type": "boolean"}}, "required": ["valid"]}
        with unittest.mock.patch.object(OpenAIResponsesProvider, "_send", return_value=response) as send:
            parsed = asyncio.run(provider.generate_json("rules", "content-free test", schema, "raven_test_schema"))

        self.assertEqual(parsed, {"valid": True})
        request = send.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {openai_key}")
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], "gpt-4.1-mini")
        self.assertEqual(payload["text"]["format"], {"type": "json_schema", "name": "raven_test_schema", "strict": True, "schema": schema})

    def test_openai_explicitly_empty_key_does_not_fall_back_to_groq_key(self):
        with unittest.mock.patch.dict(os.environ, {
            "RAVEN_AUTH_SECRET": "test-only-secret-that-is-at-least-thirty-two-bytes",
            "RAVEN_AI_PROVIDER": "openai",
            "RAVEN_AI_API_KEY": "dummy-groq-key-must-not-be-used",
            "OPENAI_API_KEY": "",
            "RAVEN_AI_MODEL": "gpt-4.1-mini",
            "RAVEN_AI_BASE_URL": "https://api.openai.com/v1/responses",
            "RAVEN_EMBEDDING_API_KEY": "dummy-jina-test-key",
        }, clear=True):
            settings = Settings.from_env()

        self.assertEqual(settings.ai_provider, "openai")
        self.assertEqual(settings.ai_api_key, "")
        self.assertFalse(OpenAIResponsesProvider(settings).configured)

    def test_provider_http_errors_log_safe_structured_metadata(self):
        from io import BytesIO
        from urllib.error import HTTPError
        from urllib.request import Request

        settings = Settings(mongodb_uri="mongodb://test.invalid", mongodb_database="raven_test", auth_secret="test-only-secret-that-is-at-least-thirty-two-bytes", session_ttl_seconds=3600, cookie_secure=False, cors_origins=("http://localhost:5173",), ai_api_key="test-key", ai_model="test-model")
        provider = OpenAIResponsesProvider(settings)
        error = HTTPError("https://api.openai.com/v1/responses", 400, "Bad Request", {}, BytesIO(b'{"error":{"message":"private paper excerpt","type":"invalid_request_error","param":"text.format","code":"unsupported_value"}}'))
        request = Request("https://api.openai.com/v1/responses", data=b'{"input":"private paper excerpt"}')
        with unittest.mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, 'provider HTTP 400.*unsupported_value') as raised:
                provider._send(request)
        self.assertNotIn("private paper excerpt", str(raised.exception))

    def test_groq_configuration_uses_existing_responses_provider_without_network(self):
        with unittest.mock.patch.dict(os.environ, {
            "RAVEN_AUTH_SECRET": "test-only-secret-that-is-at-least-thirty-two-bytes",
            "RAVEN_AI_PROVIDER": "groq",
            "RAVEN_AI_API_KEY": "",
            "GROQ_API_KEY": "dummy-groq-test-key",
            "RAVEN_AI_MODEL": "openai/gpt-oss-120b",
            "RAVEN_AI_BASE_URL": "https://api.groq.com/openai/v1/responses",
            "RAVEN_EMBEDDING_API_KEY": "",
        }, clear=True):
            settings = Settings.from_env()
        self.assertEqual(settings.ai_provider, "groq")
        self.assertEqual(settings.ai_api_key, "dummy-groq-test-key")
        self.assertEqual(settings.ai_model, "openai/gpt-oss-120b")
        self.assertEqual(settings.ai_base_url, "https://api.groq.com/openai/v1/responses")
        self.assertEqual(settings.embedding_api_key, "")

        provider = OpenAIResponsesProvider(settings)
        self.assertEqual(provider.provider_name, "groq")
        self.assertTrue(provider.configured)
        response = b'{"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":"{\\"valid\\":true}"}]}]}'
        with unittest.mock.patch.object(OpenAIResponsesProvider, "_send", return_value=response) as send:
            parsed = asyncio.run(provider.generate_json("rules", "paper", {"type": "object"}))
        self.assertEqual(parsed, {"valid": True})
        request = send.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.groq.com/openai/v1/responses")
        self.assertEqual(request.get_header("Authorization"), "Bearer dummy-groq-test-key")

    def test_jina_embedding_configuration_and_request_use_existing_client_without_network(self):
        with unittest.mock.patch.dict(os.environ, {
            "RAVEN_AUTH_SECRET": "test-only-secret-that-is-at-least-thirty-two-bytes",
            "RAVEN_AI_PROVIDER": "groq",
            "RAVEN_AI_API_KEY": "",
            "GROQ_API_KEY": "dummy-groq-test-key",
            "RAVEN_EMBEDDING_PROVIDER": "jina",
            "RAVEN_EMBEDDING_API_KEY": "dummy-jina-test-key",
            "RAVEN_EMBEDDING_MODEL": "jina-embeddings-v5-text-small",
            "RAVEN_EMBEDDING_API_URL": "https://api.jina.ai/v1/embeddings",
        }, clear=True):
            settings = Settings.from_env()
        self.assertEqual(settings.ai_provider, "groq")
        self.assertEqual(settings.embedding_provider, "jina")
        self.assertEqual(settings.embedding_api_url, "https://api.jina.ai/v1/embeddings")
        self.assertEqual(settings.embedding_api_key, "dummy-jina-test-key")

        provider = OpenAIEmbeddingProvider(settings)
        response = b'{"data":[{"index":1,"embedding":[0.3,0.4]},{"index":0,"embedding":[0.1,0.2]}]}'
        with unittest.mock.patch.object(provider, "_send", return_value=response) as send:
            vectors = asyncio.run(provider.embed_texts(["document", "passage"], task="retrieval.passage"))
        self.assertEqual(vectors, [[0.1, 0.2], [0.3, 0.4]])
        request = send.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.jina.ai/v1/embeddings")
        self.assertEqual(request.get_header("Authorization"), "Bearer dummy-jina-test-key")
        request_body = json.loads(request.data)
        self.assertEqual(request_body["model"], "jina-embeddings-v5-text-small")
        self.assertEqual(request_body["task"], "retrieval.passage")
        self.assertTrue(request_body["normalized"])

    def create_paper(self, workspace_id, filename, text):
        return self.client.post(
            f"/api/v1/workspaces/{workspace_id}/papers",
            files={"file": (filename, self.pdf_bytes(text), "application/pdf")},
            headers={"Origin": "http://localhost:5173"},
        )

    def test_semantic_search_ranking_scoping_reuse_and_delete_cleanup(self):
        self.register("semantic@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Semantic", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        other_workspace = self.client.post("/api/v1/workspaces", json={"name": "Other", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        heat_paper = self.create_paper(workspace["id"], "heat.pdf", "Urban heat exposure models estimate city temperature patterns and neighborhood risk.").json()
        neural_paper = self.create_paper(workspace["id"], "neural.pdf", "Neural networks predict rainfall from long range weather time series.").json()
        other_paper = self.create_paper(other_workspace["id"], "private.pdf", "Neural methods evaluate a private source paper.").json()
        empty = self.create_paper(workspace["id"], "scan.pdf", "").json()
        self.assertEqual(empty["extraction_status"], "no_text")
        endpoint = f"/api/v1/workspaces/{workspace['id']}/semantic-search"
        bad_query = self.client.post(endpoint, json={"query": "  "}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(bad_query.status_code, 422)
        result = self.client.post(endpoint, json={"query": "Which neural network approaches are used?", "limit": 10}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(result.status_code, 200, result.text)
        response = result.json()
        self.assertEqual(response["indexed_segments"], 2)
        self.assertIn("retrieval.passage", self.embedding_provider.tasks)
        self.assertIn("retrieval.query", self.embedding_provider.tasks)
        self.assertEqual(response["results"][0]["paper_id"], neural_paper["id"])
        self.assertNotIn(other_paper["id"], [item["paper_id"] for item in response["results"]])
        self.assertTrue(all(item["page_number"] is None for item in response["results"]))
        previous_inputs = len(self.embedding_provider.inputs)
        second_search = self.client.post(endpoint, json={"query": "neural prediction methods"}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(second_search.status_code, 200, second_search.text)
        self.assertEqual(len(self.embedding_provider.inputs), previous_inputs + 1)
        self.assertEqual(len(self.clients[0].database.paper_segments.rows), 2)
        deleted = self.client.delete(f"/api/v1/workspaces/{workspace['id']}/papers/{heat_paper['id']}", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(any(row["paper_id"] == ObjectId(heat_paper["id"]) for row in self.clients[0].database.paper_segments.rows))

    def test_semantic_search_reports_embedding_failure_and_unconfigured_provider(self):
        self.register("semantic-failure@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Search failure", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        self.create_paper(workspace["id"], "research.pdf", "Urban heat exposure varies by season.")
        self.embedding_provider.failure = True
        endpoint = f"/api/v1/workspaces/{workspace['id']}/semantic-search"
        failed = self.client.post(endpoint, json={"query": "seasonal heat exposure"}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(failed.status_code, 502)
        self.embedding_provider.failure = False
        self.embedding_provider.configured = False
        unconfigured = self.client.post(endpoint, json={"query": "seasonal heat exposure"}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(unconfigured.status_code, 503)

    def test_synthesis_persistence_citations_cache_rerun_and_workspace_isolation(self):
        self.register("synthesis@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Synthesis", "topic": "Climate impacts"}, headers={"Origin": "http://localhost:5173"}).json()
        paper_one = self.create_paper(workspace["id"], "heat-one.pdf", "Urban heat exposure models estimate city temperature patterns.").json()
        paper_two = self.create_paper(workspace["id"], "heat-two.pdf", "Urban heat trends change with neighborhood density and season.").json()
        base = f"/api/v1/workspaces/{workspace['id']}/syntheses"
        created = self.client.post(base, json={"paper_ids": [paper_one["id"], paper_two["id"]]}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(created.status_code, 200, created.text)
        synthesis = created.json()
        self.assertEqual(synthesis["status"], "completed")
        self.assertEqual(set(synthesis["paper_ids"]), {paper_one["id"], paper_two["id"]})
        comparative_citations = synthesis["sections"]["comparative_summary"]["citations"]
        self.assertEqual({item["paper_id"] for item in comparative_citations}, {paper_one["id"], paper_two["id"]})
        self.assertTrue(all(item["page_number"] is None for item in comparative_citations))
        self.assertEqual(len(self.client.get(base).json()), 1)
        fetched = self.client.get(f"{base}/{synthesis['id']}")
        self.assertEqual(fetched.status_code, 200)
        call_count = self.analysis_provider.calls
        cached = self.client.post(base, json={"paper_ids": [paper_one["id"], paper_two["id"]]}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(cached.json()["id"], synthesis["id"])
        self.assertEqual(self.analysis_provider.calls, call_count)
        regenerated = self.client.post(base, json={"paper_ids": [paper_one["id"], paper_two["id"]], "rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(regenerated.status_code, 403)
        self.assertEqual(len(self.client.get(base).json()), 1)
        other_workspace = self.client.post("/api/v1/workspaces", json={"name": "Separate", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{other_workspace['id']}/syntheses/{synthesis['id']}").status_code, 404)

    def test_synthesis_empty_provider_failure_invalid_citation_and_owner_isolation(self):
        self.register("synthesis-errors@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Synthesis error", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        base = f"/api/v1/workspaces/{workspace['id']}/syntheses"
        empty = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(empty.status_code, 422)
        paper = self.create_paper(workspace["id"], "synthesis.pdf", "Urban heat exposure increases in dense neighborhoods.").json()
        self.analysis_provider.failure = True
        provider_error = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(provider_error.status_code, 502)
        self.assertEqual(self.client.get(base).json()[0]["status"], "failed")
        self.analysis_provider.failure = False
        self.analysis_provider.invalid_citation = True
        invalid = self.client.post(base, json={"rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(invalid.status_code, 422)
        self.client.post("/api/v1/auth/logout", headers={"Origin": "http://localhost:5173"})
        self.register("synthesis-outsider@example.com")
        self.assertEqual(self.client.get(base).status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{workspace['id']}/papers/{paper['id']}").status_code, 404)

    def test_synthesis_request_rejects_more_than_twenty_paper_ids_with_clear_validation_body(self):
        self.register("synthesis-limit@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Synthesis limit", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        paper_ids = [f"{index:024x}" for index in range(1, 22)]

        response = self.client.post(
            f"/api/v1/workspaces/{workspace['id']}/syntheses",
            json={"paper_ids": paper_ids, "rerun": False},
            headers={"Origin": "http://localhost:5173"},
        )

        self.assertEqual(response.status_code, 422)
        detail = response.json()["detail"]
        self.assertTrue(any(issue["loc"] == ["body", "paper_ids"] and issue["type"] == "too_long" for issue in detail), detail)
        self.assertTrue(any("at most 20" in issue["msg"] for issue in detail), detail)

    def test_synthesis_citation_excerpt_comes_from_verified_source_id(self):
        source_excerpt = "The ﬁndings support a climate adaptation strategy."
        citation = {"segment_id": "allowed-segment"}
        proposal = {name: {"content": "The findings support a climate adaptation strategy.", "citations": [citation]} for name in SYNTHESIS_FIELDS}
        sources = {"allowed-segment": {"paper_id": ObjectId(), "paper_title": "Climate study", "source_excerpt": source_excerpt, "section": None, "page_number": None}}

        validated = validate_synthesis(SynthesisSectionsProposal.model_validate(proposal), sources)

        self.assertEqual(validated.overall_research_theme.citations[0].excerpt, source_excerpt)
        self.assertEqual(validated.overall_research_theme.citations[0].segment_id, "allowed-segment")
        model_quote_proposal = {name: {**claim, "citations": [{"segment_id": "allowed-segment", "excerpt": "fabricated quote"}]} for name, claim in proposal.items()}
        with self.assertRaises(ValidationError):
            SynthesisSectionsProposal.model_validate(model_quote_proposal)
        sources["allowed-segment"]["source_excerpt"] = ""
        with self.assertRaises(SynthesisOutputError):
            validate_synthesis(SynthesisSectionsProposal.model_validate(proposal), sources)

    def test_gap_discovery_persistence_evidence_strength_cache_and_rerun(self):
        self.register("gaps@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Gap review", "topic": "Climate research"}, headers={"Origin": "http://localhost:5173"}).json()
        first = self.create_paper(workspace["id"], "study-one.pdf", "Urban heat models use one city dataset and report limited evaluation across seasons.").json()
        second = self.create_paper(workspace["id"], "study-two.pdf", "Urban heat prediction evaluates one city dataset during summer only.").json()
        owner_id = ObjectId(self.client.get("/api/v1/auth/me").json()["id"])
        self.clients[0].database.syntheses.rows.append({
            "_id": ObjectId(), "owner_id": owner_id, "workspace_id": ObjectId(workspace["id"]),
            "paper_ids": [ObjectId(first["id"])], "status": "completed",
            "sections": {"comparative_summary": {"content": "Both studies evaluate urban heat prediction."}},
            "created_at": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc),
        })
        base = f"/api/v1/workspaces/{workspace['id']}/gap-discoveries"
        created = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(created.status_code, 200, created.text)
        record = created.json()
        self.assertEqual(record["status"], "completed")
        self.assertIn("Both studies evaluate urban heat prediction.", self.analysis_provider.prompts[-1])
        self.assertEqual(len(record["candidates"]), 1, "similar candidate gaps should be deduplicated")
        gap = record["candidates"][0]
        self.assertEqual(gap["category"], "evaluation")
        self.assertEqual(gap["evidence_basis"], "cross_paper_pattern")
        self.assertEqual(gap["evidence_strength"], "moderate")
        self.assertEqual(gap["supporting_paper_count"], 2)
        evidence_by_id = {row["segment_id"]: row for row in self.clients[0].database.paper_segments.rows}
        for reference in gap["supporting_references"]:
            self.assertEqual(reference["excerpt"], evidence_by_id[reference["segment_id"]]["source_excerpt"][:1200])
        self.assertEqual({ref["paper_id"] for ref in gap["supporting_references"]}, {first["id"], second["id"]})
        self.assertEqual(self.client.get(base).json()[0]["id"], record["id"])
        self.assertEqual(self.client.get(f"{base}/{record['id']}").status_code, 200)
        call_count = self.analysis_provider.calls
        cached = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(cached.json()["id"], record["id"])
        self.assertEqual(self.analysis_provider.calls, call_count)
        rerun = self.client.post(base, json={"rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(rerun.status_code, 403)
        deleted = self.client.delete(f"/api/v1/workspaces/{workspace['id']}", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.clients[0].database.gap_discoveries.rows, [])

    def test_gap_discovery_selected_paper_is_limited_and_workspace_isolated(self):
        self.register("gaps-selected@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "One paper", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        paper = self.create_paper(workspace["id"], "single.pdf", "One study tests one region and notes the seasonal evaluation limit.").json()
        base = f"/api/v1/workspaces/{workspace['id']}/gap-discoveries"
        selected = self.client.post(base, json={"paper_ids": [paper["id"]]}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(selected.status_code, 200, selected.text)
        gap = selected.json()["candidates"][0]
        self.assertEqual(gap["evidence_basis"], "evidence_based_inference")
        self.assertEqual(gap["evidence_strength"], "limited")
        self.assertIn("single-paper", gap["evidence_strength_explanation"])
        other_workspace = self.client.post("/api/v1/workspaces", json={"name": "Other", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{other_workspace['id']}/gap-discoveries/{selected.json()['id']}").status_code, 404)
        self.client.post("/api/v1/auth/logout", headers={"Origin": "http://localhost:5173"})
        self.register("gap-outsider@example.com")
        self.assertEqual(self.client.get(base).status_code, 404)
        self.assertEqual(self.client.get(f"{base}/{selected.json()['id']}").status_code, 404)

    def test_gap_discovery_validation_provider_failure_and_cleanup(self):
        self.register("gaps-validation@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Validation", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        base = f"/api/v1/workspaces/{workspace['id']}/gap-discoveries"
        self.assertEqual(self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"}).status_code, 422)
        paper = self.create_paper(workspace["id"], "valid.pdf", "Researchers report limited external validation in this study.").json()
        self.analysis_provider.failure = True
        failed = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(failed.status_code, 502)
        self.assertEqual(self.client.get(base).json()[0]["status"], "failed")
        self.analysis_provider.failure = False
        self.analysis_provider.invalid_gap_reference = True
        invalid_id = self.client.post(base, json={"rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(invalid_id.status_code, 422)
        self.analysis_provider.invalid_gap_reference = False
        self.analysis_provider.invalid_gap_quote = True
        invalid_quote = self.client.post(base, json={"rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(invalid_quote.status_code, 422)
        self.analysis_provider.invalid_gap_quote = False
        self.analysis_provider.malformed = True
        malformed = self.client.post(base, json={"rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(malformed.status_code, 422)
        self.analysis_provider.malformed = False
        self.assertEqual(self.client.delete(f"/api/v1/workspaces/{workspace['id']}/papers/{paper['id']}", headers={"Origin": "http://localhost:5173"}).status_code, 204)
        self.assertEqual(self.client.get(base).json(), [])

    def test_gap_explicit_author_evidence_is_derived_and_cross_workspace_reference_rejected(self):
        proposal = GapDiscoveryProposal.model_validate({"candidates": [{
            "title": "A limitation suggested by authors", "category": "methodological",
            "description": "The paper identifies a limitation.", "evidence_explanation": "Author-reported limitation.",
            "why_it_matters": "May affect interpretation.", "what_research_has_addressed": "The study evaluated one method.",
            "what_appears_insufficiently_addressed": "The limitation remains.", "suggested_research_direction": "Test an alternative.",
            "potential_research_question": "Would another method improve robustness?",
            "citations": [{"segment_id": "allowed"}],
            "related_methodologies": [], "related_datasets": [], "related_techniques": [],
        }]})
        source = {"allowed": {"paper_id": ObjectId(), "paper_title": "Verified source", "source_excerpt": "The study was limited to one cohort.", "source_type": "analysis", "section": "limitations", "page_number": None}}
        gap = validate_gap_candidates(proposal, source, datetime.now(timezone.utc))[0]
        self.assertEqual(gap.evidence_basis, "explicit_author_limitation")
        self.assertEqual(gap.evidence_strength, "limited")
        future_proposal_data = proposal.model_dump()
        future_proposal_data["candidates"][0]["category"] = "future_research"
        future_proposal_data["candidates"][0]["citations"][0] = {"segment_id": "future"}
        future_source = {"future": {"paper_id": ObjectId(), "paper_title": "Future-work source", "source_excerpt": "The authors recommend evaluating additional cohorts.", "source_type": "analysis", "section": "future_work", "page_number": None}}
        future = validate_gap_candidates(GapDiscoveryProposal.model_validate(future_proposal_data), future_source, datetime.now(timezone.utc))[0]
        self.assertEqual(future.evidence_basis, "explicit_author_future_work")
        with self.assertRaises(GapMinerError):
            validate_gap_candidates(proposal, {}, datetime.now(timezone.utc))

    def test_verification_artifact_and_dependency_policy(self):
        settings=self.client.app.state.settings
        files=[{"path":"main.py","file_type":"python","content":"import os\n\n# Parsing only; this is not executed.\n","purpose":"entry","generation_status":"complete","source_reference_segment_ids":[]},{"path":"README.md","file_type":"markdown","content":"# Draft\n","purpose":"readme","generation_status":"complete","source_reference_segment_ids":[]},{"path":"requirements.txt","file_type":"configuration","content":"# no dependencies\n","purpose":"deps","generation_status":"complete","source_reference_segment_ids":[]}]
        status,validated=_validate_artifact_set(files)
        self.assertEqual(status["status"],"passed")
        self.assertEqual(len(validated),3)
        self.assertEqual(_syntax_results(validated)[0]["status"],"passed")
        unsafe=deepcopy(files);unsafe[0]["path"]="../escape.py"
        self.assertEqual(_validate_artifact_set(unsafe)[0]["status"],"failed")
        duplicate=deepcopy(files);duplicate.append(dict(duplicate[0]))
        self.assertEqual(_validate_artifact_set(duplicate)[0]["status"],"failed")
        missing=files[:2]
        self.assertEqual(_validate_artifact_set(missing)[0]["status"],"failed")
        unsupported=deepcopy(files);unsupported.append({"path":"setup.sh","file_type":"text","content":"echo unsafe","purpose":"unsupported","generation_status":"complete","source_reference_segment_ids":[]})
        self.assertEqual(_validate_artifact_set(unsupported)[0]["status"],"failed")
        too_many=deepcopy(files)+[{"path":f"notes/{index}.txt","file_type":"configuration","content":"note","purpose":"note","generation_status":"complete","source_reference_segment_ids":[]} for index in range(14)]
        self.assertEqual(_validate_artifact_set(too_many)[0]["status"],"failed")
        oversized=deepcopy(files);oversized[0]["content"]="x"*40001
        self.assertEqual(_validate_artifact_set(oversized)[0]["status"],"failed")
        malformed=deepcopy(files);malformed[2]["content"]="-e git+https://example.invalid/pkg.git\n"
        self.assertEqual(_dependency_results(malformed,settings)[1],"malformed")
        unapproved=deepcopy(files);unapproved[2]["content"]="numpy==1.26.0\n"
        self.assertEqual(_dependency_results(unapproved,settings)[1],"unsupported")
        approved_settings=replace(settings,sandbox_allowed_packages=("numpy==1.26.0",))
        self.assertEqual(_dependency_results(unapproved,approved_settings)[1],"approved")
        bounded_settings=replace(settings,sandbox_output_bytes=1024)
        executor=MockSandboxExecutor();executor.standard_output="z"*1200
        report=asyncio.run(verify_artifacts(files,"basic_python",bounded_settings,executor))
        self.assertTrue(report.output_truncated)
        self.assertEqual(report.verification_status,"failed")
        self.assertLessEqual(len(report.standard_output.encode("utf-8"))+len(report.standard_error.encode("utf-8")),1024)

    def test_code_verification_profiles_syntax_dependencies_sandbox_and_cleanup(self):
        self.register("verification@example.com")
        workspace=self.client.post("/api/v1/workspaces",json={"name":"Verification","topic":"Method"},headers={"Origin":"http://localhost:5173"}).json()
        paper=self.create_paper(workspace["id"],"verify-study.pdf","The study evaluates neural methods and describes a limitation in validation data.").json()
        idea_run=self.client.post(f"/api/v1/workspaces/{workspace['id']}/research-ideas",json={},headers={"Origin":"http://localhost:5173"}).json()
        idea=idea_run["ideas"][0]
        self.reset_free_ai_usage_for_test()
        synthesis=self.client.post(f"/api/v1/workspaces/{workspace['id']}/code-syntheses",json={"idea_generation_id":idea_run["id"],"idea_id":idea["idea_id"]},headers={"Origin":"http://localhost:5173"}).json()
        base=f"/api/v1/workspaces/{workspace['id']}/code-syntheses/{synthesis['id']}/verify"
        db=self.clients[0].database
        running={"_id":ObjectId(),"owner_id":db.users.rows[0]["_id"],"workspace_id":ObjectId(workspace["id"]),"code_synthesis_id":ObjectId(synthesis["id"]),"status":"running","created_at":datetime.now(timezone.utc),"updated_at":datetime.now(timezone.utc)}
        asyncio.run(db.code_verifications.insert_one(running))
        self.assertEqual(self.client.post(base,json={},headers={"Origin":"http://localhost:5173"}).status_code,409)
        asyncio.run(db.code_verifications.delete_one({"_id":running["_id"]}))
        syntax=self.client.post(base,json={"profile":"syntax_only"},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(syntax.status_code,200,syntax.text)
        self.assertEqual(syntax.json()["report"]["verification_status"],"passed")
        self.assertEqual(syntax.json()["report"]["execution_status"],"not_run")
        self.assertEqual(self.sandbox_executor.calls,[])
        self.assertEqual(self.client.post(base,json={"profile":"basic_python"},headers={"Origin":"http://localhost:5173"}).status_code,403)
        preferences=self.client.get("/api/v1/settings").json()
        preferences["runtime_verification_enabled"]=True
        preferences.pop("system",None);preferences.pop("effective_runtime_verification_enabled",None)
        self.assertEqual(self.client.put("/api/v1/settings",json=preferences,headers={"Origin":"http://localhost:5173"}).status_code,200)
        execution=self.client.post(base,json={"profile":"basic_python"},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(execution.status_code,200,execution.text)
        report=execution.json()["report"]
        self.assertEqual(report["execution_status"],"passed")
        self.assertEqual(report["standard_output"],"mock stdout")
        self.assertEqual(self.sandbox_executor.calls[-1][0],"basic_python")
        self.sandbox_executor.timeout=True
        timeout=self.client.post(base,json={"profile":"research_implementation"},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(timeout.json()["report"]["execution_status"],"timed_out")
        self.sandbox_executor.timeout=False
        from app.sandbox_executor import DockerSandboxExecutor
        self.client.app.dependency_overrides[get_sandbox_executor]=lambda:DockerSandboxExecutor()
        unavailable=self.client.post(base,json={"profile":"basic_python"},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(unavailable.json()["report"]["execution_status"],"sandbox_unavailable")
        self.assertEqual(unavailable.json()["status"],"incomplete")
        self.client.app.dependency_overrides[get_sandbox_executor]=lambda:self.sandbox_executor
        self.assertEqual(self.client.post(base,json={"profile":"arbitrary_shell"},headers={"Origin":"http://localhost:5173"}).status_code,422)
        synthesis_doc=db.code_syntheses.rows[0]
        synthesis_doc["artifacts"][0]["content"]="def invalid(:\n"
        syntax_error=self.client.post(base,json={"profile":"syntax_only"},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(syntax_error.json()["report"]["syntax_results"][0]["status"],"failed")
        self.assertIsNotNone(syntax_error.json()["report"]["syntax_results"][0]["line"])
        self.assertEqual(len(self.client.get(f"/api/v1/workspaces/{workspace['id']}/code-verifications").json()),5)
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{workspace['id']}/code-verifications/{syntax.json()['id']}").status_code,200)
        invalid_id=self.client.post(f"/api/v1/workspaces/{workspace['id']}/code-syntheses/{'0'*24}/verify",json={},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(invalid_id.status_code,404)
        self.assertEqual(self.client.post(base,json={},headers={"Origin":"http://localhost:5173"}).status_code,200)
        self.assertEqual(self.client.delete(f"/api/v1/workspaces/{workspace['id']}/papers/{paper['id']}",headers={"Origin":"http://localhost:5173"}).status_code,204)
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{workspace['id']}/code-verifications").json(),[])
        asyncio.run(db.code_verifications.insert_one({"_id":ObjectId(),"owner_id":db.users.rows[0]["_id"],"workspace_id":ObjectId(workspace["id"]),"code_synthesis_id":ObjectId(),"status":"completed","created_at":datetime.now(timezone.utc)}))
        self.assertEqual(self.client.delete(f"/api/v1/workspaces/{workspace['id']}",headers={"Origin":"http://localhost:5173"}).status_code,204)
        self.assertEqual(db.code_verifications.rows,[])
        self.register("verification-outsider@example.com")
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{workspace['id']}/code-verifications").status_code,404)

    def test_code_synthesis_plan_artifacts_cache_history_and_safety(self):
        self.register("codesynthesis@example.com")
        workspace=self.client.post("/api/v1/workspaces",json={"name":"Code draft","topic":"Methods"},headers={"Origin":"http://localhost:5173"}).json()
        self.create_paper(workspace["id"],"code-study.pdf","The study evaluates neural methods and reports limitations in data validation and reproducibility.")
        idea_run=self.client.post(f"/api/v1/workspaces/{workspace['id']}/research-ideas",json={},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(idea_run.status_code,200,idea_run.text)
        idea=idea_run.json()["ideas"][0]
        self.reset_free_ai_usage_for_test()
        endpoint=f"/api/v1/workspaces/{workspace['id']}/code-syntheses"
        body={"idea_generation_id":idea_run.json()["id"],"idea_id":idea["idea_id"],"framework":"auto"}
        response=self.client.post(endpoint,json=body,headers={"Origin":"http://localhost:5173"})
        self.assertEqual(response.status_code,200,response.text)
        result=response.json()
        self.assertEqual(result["status"],"completed")
        self.assertEqual(result["validation_status"],"valid")
        self.assertEqual({file["path"] for file in result["artifacts"]},{"main.py","README.md","requirements.txt"})
        self.assertIn("unverified implementation draft",result["notice"])
        calls=self.analysis_provider.calls
        cached=self.client.post(endpoint,json=body,headers={"Origin":"http://localhost:5173"})
        self.assertEqual(cached.json()["id"],result["id"])
        self.assertEqual(self.analysis_provider.calls,calls)
        history=self.client.get(endpoint)
        self.assertEqual(history.status_code,200)
        self.assertEqual(len(history.json()),1)
        self.assertEqual(self.client.get(f"{endpoint}/{result['id']}").json()["idea_id"],idea["idea_id"])
        self.assertEqual(self.client.post(endpoint,json={**body,"idea_id":"idea-999"},headers={"Origin":"http://localhost:5173"}).status_code,404)
        self.assertEqual(self.client.post(endpoint,json={**body,"idea_generation_id":"0"*24},headers={"Origin":"http://localhost:5173"}).status_code,404)
        self.reset_free_ai_usage_for_test()
        self.analysis_provider.invalid_code_path=True
        unsafe=self.client.post(endpoint,json={**body,"rerun":True},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(unsafe.status_code,422)
        self.analysis_provider.invalid_code_path=False
        self.analysis_provider.duplicate_code_paths=True
        duplicate=self.client.post(endpoint,json={**body,"rerun":True},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(duplicate.status_code,422)
        self.analysis_provider.duplicate_code_paths=False
        self.analysis_provider.oversized_code_file=True
        oversized=self.client.post(endpoint,json={**body,"rerun":True},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(oversized.status_code,422)
        self.analysis_provider.oversized_code_file=False
        self.analysis_provider.missing_code_file=True
        missing_file=self.client.post(endpoint,json={**body,"rerun":True},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(missing_file.status_code,422)
        self.analysis_provider.missing_code_file=False
        self.analysis_provider.failure=True
        provider_failure=self.client.post(endpoint,json={**body,"rerun":True},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(provider_failure.status_code,502)
        self.analysis_provider.failure=False
        self.analysis_provider.malformed=True
        malformed=self.client.post(endpoint,json={**body,"rerun":True},headers={"Origin":"http://localhost:5173"})
        self.assertEqual(malformed.status_code,422)
        self.analysis_provider.malformed=False
        self.assertEqual(self.client.delete(f"/api/v1/workspaces/{workspace['id']}/papers/{self.clients[0].database.papers.rows[0]['_id']}",headers={"Origin":"http://localhost:5173"}).status_code,204)
        self.assertEqual(self.client.get(endpoint).json(),[])

    def test_research_idea_generation_validation_history_and_cache(self):
        self.register("ideas@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Idea workspace", "topic": "Evaluation"}, headers={"Origin": "http://localhost:5173"}).json()
        papers = [self.create_paper(workspace["id"], f"idea-{i}.pdf", f"Study {i} reports findings on neural methods and evaluation in a climate dataset.").json() for i in (1, 2)]
        gap_run = self.client.post(f"/api/v1/workspaces/{workspace['id']}/gap-discoveries", json={}, headers={"Origin": "http://localhost:5173"})
        self.reset_free_ai_usage_for_test()
        contradiction_run = self.client.post(f"/api/v1/workspaces/{workspace['id']}/contradiction-detections", json={}, headers={"Origin": "http://localhost:5173"})
        self.reset_free_ai_usage_for_test()
        synthesis_run = self.client.post(f"/api/v1/workspaces/{workspace['id']}/syntheses", json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(gap_run.status_code, 200, gap_run.text)
        self.assertEqual(contradiction_run.status_code, 200, contradiction_run.text)
        self.assertEqual(synthesis_run.status_code, 200, synthesis_run.text)
        endpoint = f"/api/v1/workspaces/{workspace['id']}/research-ideas"
        self.reset_free_ai_usage_for_test()
        response = self.client.post(endpoint, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["status"], "completed")
        self.assertEqual(data["linked_gap_discovery_ids"], [gap_run.json()["id"]])
        self.assertEqual(data["linked_contradiction_detection_ids"], [contradiction_run.json()["id"]])
        self.assertEqual(data["linked_synthesis_ids"], [synthesis_run.json()["id"]])
        self.assertEqual(len(data["ideas"]), 1)
        idea = data["ideas"][0]
        assessment = idea["assessment"]
        rubric_weights = {"evidence_support": .30, "gap_alignment": .20, "research_relevance": .15, "feasibility": .15, "potential_contribution": .10, "scope_clarity": .10}
        available = [(weight, assessment[key]["score"]) for key, weight in rubric_weights.items() if assessment[key]["score"] is not None]
        self.assertEqual(assessment["overall_score"], round(sum(weight * score for weight, score in available) / sum(weight for weight, _ in available), 1))
        self.assertTrue(all(ref["paper_id"] in data["paper_ids"] for ref in idea["supporting_references"]))
        calls = self.analysis_provider.calls
        cached = self.client.post(endpoint, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(cached.json()["id"], data["id"])
        self.assertEqual(self.analysis_provider.calls, calls)
        self.assertEqual(len(self.client.get(endpoint).json()), 1)
        self.reset_free_ai_usage_for_test()
        rerun = self.client.post(endpoint, json={"paper_ids": [papers[0]["id"]], "rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(rerun.status_code, 200, rerun.text)
        self.assertEqual(rerun.json()["ideas"][0]["evidence_strength"], "limited")
        self.reset_free_ai_usage_for_test()
        self.analysis_provider.invalid_idea_reference = True
        invalid = self.client.post(endpoint, json={"rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(invalid.status_code, 422)
        self.analysis_provider.invalid_idea_reference = False
        self.analysis_provider.invalid_idea_quote = True
        invalid_quote = self.client.post(endpoint, json={"rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(invalid_quote.status_code, 422)
        self.assertEqual(self.client.get(endpoint).status_code, 200)
        self.assertEqual(self.client.delete(f"/api/v1/workspaces/{workspace['id']}/papers/{papers[0]['id']}", headers={"Origin": "http://localhost:5173"}).status_code, 204)

    def test_contradiction_detection_multi_source_context_cache_and_regeneration(self):
        self.register("contradictions@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Comparison", "topic": "Model evaluation"}, headers={"Origin": "http://localhost:5173"}).json()
        papers = [
            self.create_paper(workspace["id"], "study-a.pdf", "A study reports the approach improved detection accuracy in a clinical dataset.").json(),
            self.create_paper(workspace["id"], "study-b.pdf", "A second study reports no improvement for the approach on a different clinical cohort.").json(),
            self.create_paper(workspace["id"], "study-c.pdf", "A third study finds benefits only under a specific validation condition.").json(),
        ]
        base = f"/api/v1/workspaces/{workspace['id']}/contradiction-detections"
        all_papers = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(all_papers.status_code, 200, all_papers.text)
        record = all_papers.json()
        self.assertEqual(record["status"], "completed")
        self.assertEqual(set(record["paper_ids"]), {paper["id"] for paper in papers})
        self.assertEqual(len(record["candidates"]), 1, "overlapping candidates should be deduplicated")
        candidate = record["candidates"][0]
        self.assertEqual(candidate["relationship"], "direct_conflict")
        self.assertEqual(candidate["supporting_paper_count"], 3)
        self.assertEqual({ref["paper_id"] for claim in candidate["claims"] for ref in claim["references"]}, {paper["id"] for paper in papers})
        for claim in candidate["claims"]:
            for reference in claim["references"]:
                stored_source = next(
                    item for item in self.clients[0].database.paper_segments.rows
                    if item.get("segment_id") == reference["segment_id"]
                )
                self.assertEqual(reference["excerpt"], stored_source["source_excerpt"][:1200])
        self.assertEqual(len(self.client.get(base).json()), 1)
        self.assertEqual(self.client.get(f"{base}/{record['id']}").status_code, 200)
        calls = self.analysis_provider.calls
        cached = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(cached.json()["id"], record["id"])
        self.assertEqual(self.analysis_provider.calls, calls)
        self.reset_free_ai_usage_for_test()
        selected = self.client.post(base, json={"paper_ids": [papers[0]["id"], papers[1]["id"]]}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(selected.status_code, 200, selected.text)
        self.assertEqual(set(selected.json()["paper_ids"]), {papers[0]["id"], papers[1]["id"]})
        other_workspace = self.client.post("/api/v1/workspaces", json={"name": "Other", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        foreign_paper = self.create_paper(other_workspace["id"], "foreign.pdf", "A separate paper with a different finding.").json()
        cross_workspace = self.client.post(base, json={"paper_ids": [papers[0]["id"], foreign_paper["id"]]}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(cross_workspace.status_code, 404)
        self.reset_free_ai_usage_for_test()
        self.analysis_provider.contradiction_comparability = "low"
        cautious = self.client.post(base, json={"paper_ids": [papers[0]["id"], papers[1]["id"]], "rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(cautious.status_code, 200, cautious.text)
        self.assertEqual(cautious.json()["candidates"][0]["relationship"], "uncertain")
        self.assertEqual(cautious.json()["candidates"][0]["evidence_strength"], "limited")
        self.assertIn("not treated as a direct contradiction", cautious.json()["candidates"][0]["relationship_note"])
        self.reset_free_ai_usage_for_test()
        self.analysis_provider.contradiction_relationship = "conditional_agreement"
        self.analysis_provider.contradiction_comparability = "moderate"
        conditional = self.client.post(base, json={"paper_ids": [papers[0]["id"], papers[1]["id"]], "rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(conditional.status_code, 200, conditional.text)
        self.assertEqual(conditional.json()["candidates"][0]["relationship"], "conditional_agreement")
        self.assertEqual(self.client.delete(f"/api/v1/workspaces/{workspace['id']}", headers={"Origin": "http://localhost:5173"}).status_code, 204)
        self.assertEqual(self.clients[0].database.contradiction_detections.rows, [])

    def test_contradiction_detection_single_empty_invalid_evidence_and_provider_errors(self):
        self.register("contradictions-validation@example.com")
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Cautious comparison", "topic": ""}, headers={"Origin": "http://localhost:5173"}).json()
        base = f"/api/v1/workspaces/{workspace['id']}/contradiction-detections"
        self.assertEqual(self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"}).status_code, 422)
        first = self.create_paper(workspace["id"], "only.pdf", "One paper reports its model outperformed the baseline in its test cohort.").json()
        calls = self.analysis_provider.calls
        single = self.client.post(base, json={}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(single.status_code, 200, single.text)
        self.assertEqual(single.json()["candidates"], [])
        self.assertIn("at least two papers", single.json()["notice"])
        self.assertEqual(self.analysis_provider.calls, calls)
        second = self.create_paper(workspace["id"], "second.pdf", "A second study reports an inconsistent baseline outcome for its test cohort.").json()
        self.analysis_provider.failure = True
        failed = self.client.post(base, json={"paper_ids": [first["id"], second["id"]]}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(failed.status_code, 502)
        self.assertEqual(self.client.get(base).json()[0]["status"], "failed")
        self.analysis_provider.failure = False
        self.analysis_provider.invalid_contradiction_reference = True
        invalid_ref = self.client.post(base, json={"paper_ids": [first["id"], second["id"]], "rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(invalid_ref.status_code, 422)
        self.analysis_provider.invalid_contradiction_reference = False
        self.analysis_provider.invalid_contradiction_quote = True
        invalid_quote = self.client.post(base, json={"paper_ids": [first["id"], second["id"]], "rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(invalid_quote.status_code, 422)
        self.analysis_provider.invalid_contradiction_quote = False
        self.analysis_provider.malformed = True
        malformed = self.client.post(base, json={"paper_ids": [first["id"], second["id"]], "rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(malformed.status_code, 422)
        self.analysis_provider.malformed = False
        self.embedding_provider.failure = True
        embedding_failure = self.client.post(base, json={"paper_ids": [first["id"], second["id"]], "rerun": True}, headers={"Origin": "http://localhost:5173"})
        self.assertEqual(embedding_failure.status_code, 502)
        self.embedding_provider.failure = False
        self.assertEqual(self.client.delete(f"/api/v1/workspaces/{workspace['id']}/papers/{first['id']}", headers={"Origin": "http://localhost:5173"}).status_code, 204)
        self.assertEqual(self.clients[0].database.contradiction_detections.rows, [])
        self.client.post("/api/v1/auth/logout", headers={"Origin": "http://localhost:5173"})
        self.client.cookies.clear()
        self.assertEqual(self.client.get(base).status_code, 401)
        self.register("contradiction-outsider@example.com")
        self.assertEqual(self.client.get(base).status_code, 404)
        self.assertEqual(self.client.get(f"{base}/{single.json()['id']}").status_code, 404)


    def test_phase10_settings_workflow_report_review_exports_and_workspace_isolation(self):
        self.register("phase10@example.com")
        headers = {"Origin": "http://localhost:5173"}
        workspace = self.client.post("/api/v1/workspaces", json={"name": "Report workspace", "topic": "Reliable evidence synthesis"}, headers=headers).json()
        wid = workspace["id"]

        settings = self.client.get("/api/v1/settings")
        self.assertEqual(settings.status_code, 200, settings.text)
        self.assertEqual(settings.json()["system"]["sandbox_status"], "disabled_by_server")
        self.assertNotIn("ai_api_key", settings.json()["system"])
        saved = self.client.put("/api/v1/settings", json={"default_report_format": "pdf", "default_verification_profile": "syntax_only", "preferred_framework": "scikit-learn", "runtime_verification_enabled": True, "report_sections": ["research_overview", "evidence_references"]}, headers=headers)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertTrue(saved.json()["runtime_verification_enabled"])
        self.assertFalse(saved.json()["effective_runtime_verification_enabled"])
        self.assertEqual(self.client.get("/api/v1/settings").json()["preferred_framework"], "scikit-learn")
        invalid = self.client.put("/api/v1/settings", json={"report_sections": ["research_overview", "research_overview"]}, headers=headers)
        self.assertEqual(invalid.status_code, 422)

        db = self.clients[0].database
        owner_id = db.users.rows[0]["_id"]
        paper_id = ObjectId(); now = datetime.now(timezone.utc)
        db.papers.rows.append({"_id": paper_id, "file_id": ObjectId(), "owner_id": owner_id, "workspace_id": ObjectId(wid), "title": "Saved study", "filename": "saved-study.pdf", "authors": ["A. Researcher"], "extraction_status": "processed", "analysis": {"status": "completed", "updated_at": now, "sections": {"key_findings": {"content": "Stored finding."}}}, "uploaded_at": now})
        source_ref = {"paper_id": str(paper_id), "paper_title": "Saved study", "segment_id": "seg-1", "page_number": 2, "section": "Results", "source_type": "paper_text", "excerpt": "A stored source excerpt."}
        db.syntheses.rows.append({"_id": ObjectId(), "owner_id": owner_id, "workspace_id": ObjectId(wid), "status": "completed", "created_at": now, "updated_at": now, "sections": {"overall_research_theme": {"content": "Saved synthesis text.", "citations": [source_ref]}}})
        idea_run_id = ObjectId()
        db.research_ideas.rows.append({"_id": idea_run_id, "owner_id": owner_id, "workspace_id": ObjectId(wid), "status": "completed", "created_at": now, "updated_at": now, "ideas": [{"idea_id": "idea-001", "title": "Saved proposal", "short_summary": "A saved proposal.", "detailed_description": "Proposal details.", "supporting_references": [source_ref], "proposed_methodology": [{"description": "Compare the saved settings.", "provenance": "source_supported"}], "research_questions": ["How does the saved method compare?"]}]})

        workflow = self.client.get(f"/api/v1/workspaces/{wid}/research-workflow")
        self.assertEqual(workflow.status_code, 200, workflow.text)
        self.assertEqual(workflow.json()["counts"]["papers"], 1)
        self.assertEqual(workflow.json()["counts"]["analyzed_papers"], 1)
        self.assertEqual(workflow.json()["activity"][0]["type"], "PDF upload")
        self.assertEqual(next(item for item in workflow.json()["modules"] if item["key"] == "library")["status"], "completed")

        created = self.client.post(f"/api/v1/workspaces/{wid}/final-reports", json={"idea_generation_id": str(idea_run_id), "idea_id": "idea-001"}, headers=headers)
        self.assertEqual(created.status_code, 201, created.text)
        draft = created.json()
        self.assertEqual(draft["status"], "draft")
        self.assertEqual(draft["selected_idea_id"], "idea-001")
        self.assertEqual([section["key"] for section in draft["sections"]], ["research_overview", "evidence_references"])
        self.assertIn("A stored source excerpt", next(section for section in draft["sections"] if section["key"] == "evidence_references")["content"])
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{wid}/final-reports/{draft['id']}/export?format=markdown").status_code, 409)
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{wid}/final-reports").json()[0]["id"], draft["id"])
        self.assertEqual(self.client.get(f"/api/v1/workspaces/{wid}/final-reports/{draft['id']}").status_code, 200)
        finalized = self.client.post(f"/api/v1/workspaces/{wid}/final-reports/{draft['id']}/finalize", headers=headers)
        self.assertEqual(finalized.status_code, 200, finalized.text)
        markdown = self.client.get(f"/api/v1/workspaces/{wid}/final-reports/{draft['id']}/export?format=markdown")
        self.assertEqual(markdown.status_code, 200)
        self.assertIn("# Research Report", markdown.text)
        pdf = self.client.get(f"/api/v1/workspaces/{wid}/final-reports/{draft['id']}/export?format=pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF-1.4"))
        self.assertTrue(pdf.content.endswith(b"%%EOF\n"))
        parsed_pdf = PdfReader(BytesIO(pdf.content))
        self.assertGreaterEqual(len(parsed_pdf.pages), 1)
        self.assertIn("Research Report", parsed_pdf.pages[0].extract_text())
        self.assertEqual(self.client.delete(f"/api/v1/workspaces/{wid}/papers/{str(paper_id)}", headers=headers).status_code, 204)
        self.assertEqual(self.clients[0].database.final_research_reports.rows, [])
        recreated = self.client.post(f"/api/v1/workspaces/{wid}/final-reports", json={}, headers=headers)
        self.assertEqual(recreated.status_code, 201, recreated.text)
        self.assertEqual(self.client.delete(f"/api/v1/workspaces/{wid}", headers=headers).status_code, 204)
        self.assertEqual(self.clients[0].database.final_research_reports.rows, [])
        self.client.post("/api/v1/auth/logout", headers=headers)
        self.assertEqual(self.client.get("/api/v1/settings").status_code, 401)

    def test_phase11_authenticated_deployment_readiness_is_sanitized_and_checks_indexes(self):
        self.register("readiness@example.com")
        response = self.client.get("/api/v1/system/readiness")
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["readiness"], "degraded")
        self.assertEqual(data["summary"]["blockers"], 0)
        self.assertEqual(data["summary"]["issues"], 3)  # AI, embeddings and production cookie setting are not configured.
        checks = {item["name"]: item for item in data["checks"]}
        self.assertEqual(checks["MongoDB connectivity"]["connectivity_status"], "available")
        self.assertEqual(checks["Database indexes"]["status"], "configured")
        self.assertEqual(checks["Database collections"]["status"], "configured")
        self.assertEqual(checks["AI provider"]["status"], "missing")
        self.assertEqual(checks["Isolated code sandbox"]["status"], "not_applicable")
        self.assertNotIn("test-only-secret-that-is-at-least-thirty-two-bytes", response.text)
        self.assertNotIn("test.invalid", response.text)
        self.assertEqual(self.client.get("/api/v1/health").json(), {"status": "ok", "database": "connected"})

        db = self.clients[0].database
        db.code_verifications.indexes.pop("code_verifications_single_running_per_synthesis")
        broken = self.client.get("/api/v1/system/readiness")
        self.assertEqual(broken.status_code, 200)
        broken_data = broken.json()
        self.assertEqual(broken_data["readiness"], "blocked")
        self.assertIn("code_verifications.code_verifications_single_running_per_synthesis", next(item for item in broken_data["checks"] if item["name"] == "Database indexes")["detail"])

        self.client.post("/api/v1/auth/logout", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(self.client.get("/api/v1/system/readiness").status_code, 401)

        from app.deployment_readiness import _provider_check
        with unittest.mock.patch("app.deployment_readiness._provider_models_probe", return_value=("available", "Provider accepted the read-only models request.")) as probe:
            provider = asyncio.run(_provider_check("AI provider", "dummy-test-key", "test-model", "https://api.openai.com/v1/responses"))
            self.assertEqual(provider["connectivity_status"], "available")
            probe.assert_called_once_with("dummy-test-key", "api.openai.com")
        with unittest.mock.patch("app.deployment_readiness._provider_models_probe", return_value=("available", "Provider accepted the read-only models request.")) as probe:
            groq = asyncio.run(_provider_check("AI provider", "dummy-test-key", "openai/gpt-oss-120b", "https://api.groq.com/openai/v1/responses"))
            self.assertEqual(groq["connectivity_status"], "available")
            probe.assert_called_once_with("dummy-test-key", "api.groq.com")
        with unittest.mock.patch("app.deployment_readiness._provider_models_probe", return_value=("available", "Provider accepted the read-only models request.")) as probe:
            jina = asyncio.run(_provider_check("Embedding provider", "dummy-test-key", "jina-embeddings-v5-text-small", "https://api.jina.ai/v1/embeddings"))
            self.assertEqual(jina["connectivity_status"], "available")
            probe.assert_called_once_with("dummy-test-key", "api.jina.ai")
        with unittest.mock.patch("app.deployment_readiness._provider_models_probe") as probe:
            custom = asyncio.run(_provider_check("AI provider", "dummy-test-key", "test-model", "https://custom.example/v1/responses"))
            self.assertEqual(custom["connectivity_status"], "not_applicable")
            probe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
