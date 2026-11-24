from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator


class EmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Annotated[str, Field(min_length=3, max_length=254)]

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address")
        return value


class RegisterRequest(EmailRequest):
    model_config = ConfigDict(extra="forbid")

    password: SecretStr

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: SecretStr) -> SecretStr:
        plain = value.get_secret_value()
        if not 12 <= len(plain) <= 128:
            if len(plain) > 128:
                raise ValueError("Password must be no more than 128 characters")
            raise ValueError("Password must be at least 12 characters")
        return value


class LoginRequest(EmailRequest):
    model_config = ConfigDict(extra="forbid")

    password: SecretStr

    @field_validator("password")
    @classmethod
    def limit_password_size(cls, value: SecretStr) -> SecretStr:
        if not 1 <= len(value.get_secret_value()) <= 128:
            raise ValueError("Password must be between 1 and 128 characters")
        return value


class UserResponse(BaseModel):
    id: str
    email: str
    created_at: datetime
    free_ai_usage_status: Literal["available", "in_progress", "used"] = "used"


class AuthResponse(BaseModel):
    user: UserResponse


class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=120)]
    topic: Annotated[str, Field(max_length=500)] = ""

    @field_validator("name")
    @classmethod
    def name_must_contain_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Workspace name cannot be blank")
        return value

    @field_validator("topic")
    @classmethod
    def trim_topic(cls, value: str) -> str:
        return value.strip()


class WorkspaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    topic: Annotated[str, Field(max_length=500)] | None = None

    @field_validator("name")
    @classmethod
    def name_must_contain_text(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Workspace name cannot be blank")
        return value

    @field_validator("topic")
    @classmethod
    def trim_topic(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def reject_null_updates(self) -> "WorkspaceUpdate":
        for field in ("name", "topic"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self

class WorkspaceResponse(BaseModel):
    id: str
    name: str
    topic: str
    created_at: datetime
    updated_at: datetime


class PaperResponse(BaseModel):
    id: str
    workspace_id: str
    filename: str
    title: str
    authors: list[str]
    doi: str | None = None
    page_count: int | None = None
    file_size: int
    sha256: str
    extraction_status: Literal["processed", "no_text", "encrypted", "failed"]
    extraction_message: str | None = None
    text_truncated: bool = False
    extracted_text_length: int = 0
    text_preview: str = ""
    analysis_status: Literal["not_started", "running", "completed", "failed"] = "not_started"
    uploaded_at: datetime


class PaperDetail(PaperResponse):
    extracted_text: str


class PaperSummary(BaseModel):
    total: int
    analyzed: int
    processed: int
    no_text: int
    encrypted: int
    failed: int


ANALYSIS_FIELDS = (
    "abstract_summary", "research_objective", "research_problem", "research_questions",
    "research_methodology", "methods_techniques", "dataset_data_sources", "key_findings",
    "results", "contributions", "limitations", "future_work", "technologies_models_tools", "keywords",
)


class AnalysisSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: Annotated[str, Field(min_length=1, max_length=12000)]
    evidence: list[Annotated[str, Field(min_length=1, max_length=1200)]] = Field(max_length=5)


class AnalysisSections(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paper_title: AnalysisSection
    abstract_summary: AnalysisSection
    research_objective: AnalysisSection
    research_problem: AnalysisSection
    research_questions: AnalysisSection
    research_methodology: AnalysisSection
    methods_techniques: AnalysisSection
    dataset_data_sources: AnalysisSection
    key_findings: AnalysisSection
    results: AnalysisSection
    contributions: AnalysisSection
    limitations: AnalysisSection
    future_work: AnalysisSection
    technologies_models_tools: AnalysisSection
    keywords: AnalysisSection


class PaperAnalysisRecord(BaseModel):
    id: str
    workspace_id: str
    paper_id: str
    paper_title: str
    status: Literal["not_started", "running", "completed", "failed"]
    sections: AnalysisSections | None = None
    provider: str | None = None
    model: str | None = None
    error: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class PaperAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rerun: bool = False


class SemanticSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, Field(min_length=3, max_length=600)]
    limit: Annotated[int, Field(ge=1, le=50)] = 20

    @field_validator("query")
    @classmethod
    def trim_query(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Search query must contain at least 3 characters")
        return value


class SemanticSearchResult(BaseModel):
    segment_id: str
    paper_id: str
    paper_title: str
    filename: str
    excerpt: str
    source_type: Literal["paper_text", "analysis"]
    section: str | None = None
    page_number: int | None = None
    similarity: float


class SemanticSearchResponse(BaseModel):
    workspace_id: str
    query: str
    indexed_segments: int
    results: list[SemanticSearchResult]


SYNTHESIS_FIELDS = (
    "overall_research_theme", "common_research_objectives", "research_problems_addressed",
    "methodologies_across_papers", "techniques_and_models", "datasets_and_sources", "common_findings",
    "differences_in_results", "research_trends", "limitations_across_studies",
    "future_research_directions", "comparative_summary",
)


class SynthesisCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_id: str
    excerpt: Annotated[str, Field(min_length=1, max_length=1200)]
    paper_id: str
    paper_title: str
    page_number: int | None = None
    section: str | None = None


class SynthesisSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: Annotated[str, Field(min_length=1, max_length=12000)]
    citations: list[SynthesisCitation] = Field(max_length=20)


class SynthesisSections(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_research_theme: SynthesisSection
    common_research_objectives: SynthesisSection
    research_problems_addressed: SynthesisSection
    methodologies_across_papers: SynthesisSection
    techniques_and_models: SynthesisSection
    datasets_and_sources: SynthesisSection
    common_findings: SynthesisSection
    differences_in_results: SynthesisSection
    research_trends: SynthesisSection
    limitations_across_studies: SynthesisSection
    future_research_directions: SynthesisSection
    comparative_summary: SynthesisSection


class SynthesisCitationProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_id: str


class SynthesisSectionProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: Annotated[str, Field(min_length=1, max_length=12000)]
    citations: list[SynthesisCitationProposal] = Field(max_length=20)


class SynthesisSectionsProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_research_theme: SynthesisSectionProposal
    common_research_objectives: SynthesisSectionProposal
    research_problems_addressed: SynthesisSectionProposal
    methodologies_across_papers: SynthesisSectionProposal
    techniques_and_models: SynthesisSectionProposal
    datasets_and_sources: SynthesisSectionProposal
    common_findings: SynthesisSectionProposal
    differences_in_results: SynthesisSectionProposal
    research_trends: SynthesisSectionProposal
    limitations_across_studies: SynthesisSectionProposal
    future_research_directions: SynthesisSectionProposal
    comparative_summary: SynthesisSectionProposal


class SynthesisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paper_ids: list[Annotated[str, Field(min_length=24, max_length=24)]] | None = Field(default=None, max_length=20)
    rerun: bool = False

    @field_validator("paper_ids")
    @classmethod
    def paper_ids_unique(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and len(set(value)) != len(value):
            raise ValueError("Select each paper only once")
        return value


class SynthesisRecord(BaseModel):
    id: str
    workspace_id: str
    paper_ids: list[str]
    paper_titles: list[str]
    status: Literal["running", "completed", "failed"]
    sections: SynthesisSections | None = None
    provider: str | None = None
    model: str | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


GAP_CATEGORIES = (
    "methodological", "dataset", "research_context", "evaluation",
    "technology", "application", "knowledge", "future_research",
)


class GapDiscoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paper_ids: list[Annotated[str, Field(min_length=24, max_length=24)]] | None = Field(default=None, max_length=20)
    rerun: bool = False

    @field_validator("paper_ids")
    @classmethod
    def gap_paper_ids_unique(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and len(set(value)) != len(value):
            raise ValueError("Select each paper only once")
        return value


class GapReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paper_id: str
    paper_title: str
    segment_id: str
    excerpt: Annotated[str, Field(min_length=1, max_length=1200)]
    page_number: int | None = None
    section: str | None = None
    source_type: Literal["paper_text", "analysis"]


class GapCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gap_id: str
    title: Annotated[str, Field(min_length=3, max_length=240)]
    category: Literal["methodological", "dataset", "research_context", "evaluation", "technology", "application", "knowledge", "future_research"]
    description: Annotated[str, Field(min_length=1, max_length=3000)]
    evidence_explanation: Annotated[str, Field(min_length=1, max_length=3000)]
    why_it_matters: Annotated[str, Field(min_length=1, max_length=2000)]
    what_research_has_addressed: Annotated[str, Field(min_length=1, max_length=2000)]
    what_appears_insufficiently_addressed: Annotated[str, Field(min_length=1, max_length=2000)]
    suggested_research_direction: Annotated[str, Field(min_length=1, max_length=2000)]
    potential_research_question: Annotated[str, Field(min_length=1, max_length=1000)]
    evidence_basis: Literal["explicit_author_limitation", "explicit_author_future_work", "cross_paper_pattern", "evidence_based_inference"]
    evidence_strength: Literal["strong", "moderate", "limited"]
    evidence_strength_explanation: str
    supporting_paper_count: int = Field(ge=1)
    supporting_references: list[GapReference] = Field(min_length=1, max_length=20)
    related_methodologies: list[str] = Field(default_factory=list, max_length=12)
    related_datasets: list[str] = Field(default_factory=list, max_length=12)
    related_techniques: list[str] = Field(default_factory=list, max_length=12)
    created_at: datetime


class GapDiscoveryRecord(BaseModel):
    id: str
    workspace_id: str
    paper_ids: list[str]
    paper_titles: list[str]
    status: Literal["running", "completed", "failed"]
    candidates: list[GapCandidate] | None = None
    provider: str | None = None
    model: str | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class GapCitationProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_id: str


class GapCandidateProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, Field(min_length=3, max_length=240)]
    category: Literal["methodological", "dataset", "research_context", "evaluation", "technology", "application", "knowledge", "future_research"]
    description: Annotated[str, Field(min_length=1, max_length=3000)]
    evidence_explanation: Annotated[str, Field(min_length=1, max_length=3000)]
    why_it_matters: Annotated[str, Field(min_length=1, max_length=2000)]
    what_research_has_addressed: Annotated[str, Field(min_length=1, max_length=2000)]
    what_appears_insufficiently_addressed: Annotated[str, Field(min_length=1, max_length=2000)]
    suggested_research_direction: Annotated[str, Field(min_length=1, max_length=2000)]
    potential_research_question: Annotated[str, Field(min_length=1, max_length=1000)]
    citations: list[GapCitationProposal] = Field(min_length=1, max_length=20)
    related_methodologies: list[str] = Field(default_factory=list, max_length=12)
    related_datasets: list[str] = Field(default_factory=list, max_length=12)
    related_techniques: list[str] = Field(default_factory=list, max_length=12)


class GapDiscoveryProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidates: list[GapCandidateProposal] = Field(max_length=30)


CONTRADICTION_CATEGORIES = (
    "findings_contradiction", "conclusion_contradiction", "methodological_disagreement",
    "experimental_results_disagreement", "dataset_dependent_disagreement",
    "context_dependent_disagreement", "metric_dependent_disagreement", "conditional_or_partial_agreement",
)


class ContradictionDetectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paper_ids: list[Annotated[str, Field(min_length=24, max_length=24)]] | None = Field(default=None, max_length=20)
    rerun: bool = False

    @field_validator("paper_ids")
    @classmethod
    def contradiction_paper_ids_unique(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and len(set(value)) != len(value):
            raise ValueError("Select each paper only once")
        return value


class ContradictionReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paper_id: str
    paper_title: str
    segment_id: str
    excerpt: Annotated[str, Field(min_length=1, max_length=1200)]
    page_number: int | None = None
    section: str | None = None
    source_type: Literal["paper_text", "analysis"]


class ContradictionClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: Annotated[str, Field(min_length=1, max_length=2000)]
    position: Literal["supports", "opposes", "conditional"]
    references: list[ContradictionReference] = Field(min_length=1, max_length=12)
    attribution_note: str = "AI paraphrase grounded in cited paper excerpts; verify against the original source."


class ContradictionCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contradiction_id: str
    title: Annotated[str, Field(min_length=3, max_length=240)]
    category: Literal[
        "findings_contradiction", "conclusion_contradiction", "methodological_disagreement",
        "experimental_results_disagreement", "dataset_dependent_disagreement",
        "context_dependent_disagreement", "metric_dependent_disagreement", "conditional_or_partial_agreement",
    ]
    comparison_topic: Annotated[str, Field(min_length=1, max_length=1000)]
    description: Annotated[str, Field(min_length=1, max_length=3000)]
    claims: list[ContradictionClaim] = Field(min_length=2, max_length=12)
    disagreement_explanation: Annotated[str, Field(min_length=1, max_length=2000)]
    methodological_differences: list[str] = Field(default_factory=list, max_length=12)
    dataset_differences: list[str] = Field(default_factory=list, max_length=12)
    context_differences: list[str] = Field(default_factory=list, max_length=12)
    metric_differences: list[str] = Field(default_factory=list, max_length=12)
    possible_explanations: list[str] = Field(default_factory=list, max_length=12)
    relationship: Literal["direct_conflict", "contextual_difference", "conditional_agreement", "uncertain"]
    relationship_note: str
    evidence_strength: Literal["strong", "moderate", "limited"]
    evidence_strength_explanation: str
    comparability: Literal["high", "moderate", "low"]
    comparability_explanation: str
    missing_methodological_details: list[str] = Field(default_factory=list, max_length=12)
    suggested_research_investigation: Annotated[str, Field(min_length=1, max_length=2000)]
    supporting_paper_count: int = Field(ge=2)
    created_at: datetime


class ContradictionDetectionRecord(BaseModel):
    id: str
    workspace_id: str
    paper_ids: list[str]
    paper_titles: list[str]
    status: Literal["running", "completed", "failed"]
    notice: str | None = None
    candidates: list[ContradictionCandidate] | None = None
    provider: str | None = None
    model: str | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class ContradictionReferenceProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_id: str


class ContradictionClaimProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: Annotated[str, Field(min_length=1, max_length=2000)]
    position: Literal["supports", "opposes", "conditional"]
    references: list[ContradictionReferenceProposal] = Field(min_length=1, max_length=12)


class ContradictionCandidateProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, Field(min_length=3, max_length=240)]
    category: Literal[
        "findings_contradiction", "conclusion_contradiction", "methodological_disagreement",
        "experimental_results_disagreement", "dataset_dependent_disagreement",
        "context_dependent_disagreement", "metric_dependent_disagreement", "conditional_or_partial_agreement",
    ]
    comparison_topic: Annotated[str, Field(min_length=1, max_length=1000)]
    description: Annotated[str, Field(min_length=1, max_length=3000)]
    claims: list[ContradictionClaimProposal] = Field(min_length=2, max_length=12)
    disagreement_explanation: Annotated[str, Field(min_length=1, max_length=2000)]
    methodological_differences: list[str] = Field(default_factory=list, max_length=12)
    dataset_differences: list[str] = Field(default_factory=list, max_length=12)
    context_differences: list[str] = Field(default_factory=list, max_length=12)
    metric_differences: list[str] = Field(default_factory=list, max_length=12)
    possible_explanations: list[str] = Field(default_factory=list, max_length=12)
    relationship: Literal["direct_conflict", "contextual_difference", "conditional_agreement", "uncertain"]
    relationship_note: str
    comparability: Literal["high", "moderate", "low"]
    comparability_explanation: str
    missing_methodological_details: list[str] = Field(default_factory=list, max_length=12)
    suggested_research_investigation: Annotated[str, Field(min_length=1, max_length=2000)]


class ContradictionDetectionProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidates: list[ContradictionCandidateProposal] = Field(max_length=30)


RESEARCH_IDEA_CATEGORIES = (
    "methodological_innovation", "dataset_or_data_innovation", "model_or_algorithm_improvement",
    "application_oriented_research", "comparative_research", "evaluation_and_benchmarking",
    "interdisciplinary_research", "reproducibility_research", "optimization_or_improvement",
    "extension_of_existing_research", "exploratory_research",
)


class ResearchIdeaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paper_ids: list[Annotated[str, Field(min_length=24, max_length=24)]] | None = Field(default=None, max_length=20)
    rerun: bool = False

    @field_validator("paper_ids")
    @classmethod
    def research_idea_paper_ids_unique(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and len(set(value)) != len(value):
            raise ValueError("Select each paper only once")
        return value


class ResearchIdeaReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paper_id: str
    paper_title: str
    segment_id: str
    excerpt: Annotated[str, Field(min_length=1, max_length=1200)]
    page_number: int | None = None
    section: str | None = None
    source_type: Literal["paper_text", "analysis"]


class IdeaSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: Annotated[str, Field(min_length=1, max_length=1000)]
    provenance: Literal["source_supported", "ai_generated_suggestion"]


class ResearchIdeaScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: int | None = Field(ge=1, le=5)
    explanation: str


class ResearchIdeaAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_support: ResearchIdeaScore
    gap_alignment: ResearchIdeaScore
    research_relevance: ResearchIdeaScore
    feasibility: ResearchIdeaScore
    potential_contribution: ResearchIdeaScore
    scope_clarity: ResearchIdeaScore
    overall_score: float = Field(ge=1, le=5)
    overall_explanation: str


class ResearchIdea(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idea_id: str
    title: Annotated[str, Field(min_length=3, max_length=240)]
    category: Literal[
        "methodological_innovation", "dataset_or_data_innovation", "model_or_algorithm_improvement",
        "application_oriented_research", "comparative_research", "evaluation_and_benchmarking",
        "interdisciplinary_research", "reproducibility_research", "optimization_or_improvement",
        "extension_of_existing_research", "exploratory_research",
    ]
    short_summary: Annotated[str, Field(min_length=1, max_length=1000)]
    detailed_description: Annotated[str, Field(min_length=1, max_length=4000)]
    research_problem: Annotated[str, Field(min_length=1, max_length=2000)]
    motivation: Annotated[str, Field(min_length=1, max_length=2000)]
    evidence_based_rationale: Annotated[str, Field(min_length=1, max_length=3000)]
    opportunity_addressed: Annotated[str, Field(min_length=1, max_length=2000)]
    related_contradiction_summary: str | None = None
    research_objectives: list[str] = Field(min_length=1, max_length=8)
    research_questions: list[str] = Field(min_length=1, max_length=8)
    proposed_methodology: list[IdeaSuggestion] = Field(default_factory=list, max_length=12)
    suggested_techniques: list[IdeaSuggestion] = Field(default_factory=list, max_length=12)
    dataset_requirements: list[IdeaSuggestion] = Field(default_factory=list, max_length=12)
    suggested_evaluation_metrics: list[IdeaSuggestion] = Field(default_factory=list, max_length=12)
    expected_contribution: Annotated[str, Field(min_length=1, max_length=2000)]
    potential_applications: list[str] = Field(default_factory=list, max_length=10)
    implementation_complexity: Literal["low", "moderate", "high"]
    complexity_explanation: str
    resource_requirements: list[str] = Field(default_factory=list, max_length=12)
    limitations_and_risks: list[str] = Field(default_factory=list, max_length=12)
    feasibility_indicator: Literal["high", "moderate", "low", "uncertain"]
    feasibility_explanation: str
    evidence_strength: Literal["strong", "moderate", "limited"]
    evidence_strength_explanation: str
    assessment: ResearchIdeaAssessment
    linked_gap_ids: list[str] = Field(default_factory=list, max_length=12)
    linked_contradiction_ids: list[str] = Field(default_factory=list, max_length=12)
    supporting_references: list[ResearchIdeaReference] = Field(min_length=1, max_length=20)
    created_at: datetime


class ResearchIdeaRecord(BaseModel):
    id: str
    workspace_id: str
    paper_ids: list[str]
    paper_titles: list[str]
    linked_gap_discovery_ids: list[str] = Field(default_factory=list)
    linked_contradiction_detection_ids: list[str] = Field(default_factory=list)
    linked_synthesis_ids: list[str] = Field(default_factory=list)
    status: Literal["running", "completed", "failed"]
    notice: str | None = None
    ideas: list[ResearchIdea] | None = None
    provider: str | None = None
    model: str | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class IdeaCitationProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_id: str
    excerpt: Annotated[str, Field(min_length=1, max_length=1200)]


class IdeaSuggestionProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: Annotated[str, Field(min_length=1, max_length=1000)]
    provenance: Literal["source_supported", "ai_generated_suggestion"]


class IdeaScoreProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: int = Field(ge=1, le=5)
    explanation: Annotated[str, Field(min_length=1, max_length=500)]


class ResearchIdeaProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, Field(min_length=3, max_length=240)]
    category: Literal[
        "methodological_innovation", "dataset_or_data_innovation", "model_or_algorithm_improvement",
        "application_oriented_research", "comparative_research", "evaluation_and_benchmarking",
        "interdisciplinary_research", "reproducibility_research", "optimization_or_improvement",
        "extension_of_existing_research", "exploratory_research",
    ]
    short_summary: Annotated[str, Field(min_length=1, max_length=1000)]
    detailed_description: Annotated[str, Field(min_length=1, max_length=4000)]
    research_problem: Annotated[str, Field(min_length=1, max_length=2000)]
    motivation: Annotated[str, Field(min_length=1, max_length=2000)]
    evidence_based_rationale: Annotated[str, Field(min_length=1, max_length=3000)]
    opportunity_addressed: Annotated[str, Field(min_length=1, max_length=2000)]
    related_contradiction_summary: str | None = None
    research_objectives: list[str] = Field(min_length=1, max_length=8)
    research_questions: list[str] = Field(min_length=1, max_length=8)
    proposed_methodology: list[IdeaSuggestionProposal] = Field(default_factory=list, max_length=12)
    suggested_techniques: list[IdeaSuggestionProposal] = Field(default_factory=list, max_length=12)
    dataset_requirements: list[IdeaSuggestionProposal] = Field(default_factory=list, max_length=12)
    suggested_evaluation_metrics: list[IdeaSuggestionProposal] = Field(default_factory=list, max_length=12)
    expected_contribution: Annotated[str, Field(min_length=1, max_length=2000)]
    potential_applications: list[str] = Field(default_factory=list, max_length=10)
    implementation_complexity: Literal["low", "moderate", "high"]
    complexity_explanation: Annotated[str, Field(min_length=1, max_length=1000)]
    resource_requirements: list[str] = Field(default_factory=list, max_length=12)
    limitations_and_risks: list[str] = Field(default_factory=list, max_length=12)
    feasibility_indicator: Literal["high", "moderate", "low", "uncertain"]
    feasibility_explanation: Annotated[str, Field(min_length=1, max_length=1000)]
    research_relevance: IdeaScoreProposal
    feasibility_score: IdeaScoreProposal
    potential_contribution_score: IdeaScoreProposal
    scope_clarity: IdeaScoreProposal
    linked_gap_ids: list[str] = Field(default_factory=list, max_length=12)
    linked_contradiction_ids: list[str] = Field(default_factory=list, max_length=12)
    citations: list[IdeaCitationProposal] = Field(min_length=1, max_length=20)


class ResearchIdeaProposalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ideas: list[ResearchIdeaProposal] = Field(max_length=20)


class CodeSynthesisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idea_generation_id: Annotated[str, Field(min_length=24, max_length=24)]
    idea_id: Annotated[str, Field(min_length=1, max_length=40, pattern=r"^idea-[0-9]{3}$")]
    language: Literal["python"] = "python"
    framework: Literal["auto", "numpy", "pandas", "scikit-learn", "pytorch", "tensorflow", "fastapi", "none"] = "auto"
    implementation_scope: Annotated[str, Field(min_length=1, max_length=1200)] = "Create a focused, maintainable research implementation draft."
    instructions: Annotated[str, Field(max_length=3000)] = ""
    rerun: bool = False

    @field_validator("implementation_scope")
    @classmethod
    def nonblank_implementation_scope(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Implementation scope cannot be blank")
        return normalized


class SynthesisRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: Annotated[str, Field(min_length=1, max_length=1000)]
    provenance: Literal["idea_supported", "source_supported", "ai_design_decision", "assumption"]
    source_reference_segment_ids: list[str] = Field(max_length=20)


class SynthesisModule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=80)]
    path: Annotated[str, Field(min_length=1, max_length=120)]
    purpose: Annotated[str, Field(min_length=1, max_length=500)]


class SynthesisPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idea_title: str
    research_problem: str
    implementation_objectives: list[SynthesisRequirement] = Field(min_length=1, max_length=12)
    methodology: list[SynthesisRequirement] = Field(max_length=12)
    architecture_overview: str
    required_modules: list[SynthesisModule] = Field(min_length=1, max_length=15)
    required_files: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(min_length=2, max_length=15)
    dependencies: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(max_length=20)
    dataset_requirements: list[SynthesisRequirement] = Field(max_length=12)
    expected_inputs: list[str] = Field(max_length=12)
    expected_outputs: list[str] = Field(max_length=12)
    implementation_steps: list[str] = Field(min_length=1, max_length=15)
    risks: list[str] = Field(max_length=12)
    missing_information: list[str] = Field(max_length=12)
    assumptions: list[str] = Field(max_length=12)


class SynthesisPlanProposal(SynthesisPlan):
    pass


class CodeArtifactProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: Annotated[str, Field(min_length=1, max_length=120)]
    purpose: Annotated[str, Field(min_length=1, max_length=500)]
    content: Annotated[str, Field(min_length=1, max_length=40000)]
    generation_status: Literal["complete"]
    source_reference_segment_ids: list[str] = Field(max_length=20)


class CodeArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    name: str
    file_type: Literal["python", "markdown", "text", "configuration"]
    content: str
    purpose: str
    generation_status: Literal["complete"]
    source_reference_segment_ids: list[str]


class CodeSynthesisRecord(BaseModel):
    id: str
    workspace_id: str
    idea_generation_id: str
    idea_id: str
    idea_title: str
    language: Literal["python"]
    framework: str
    plan: SynthesisPlan | None = None
    artifacts: list[CodeArtifact] | None = None
    validation_status: Literal["valid", "invalid"] | None = None
    status: Literal["running", "completed", "failed"]
    provider: str | None = None
    model: str | None = None
    error: str | None = None
    notice: str | None = None
    created_at: datetime
    updated_at: datetime


class CodeArtifactProposalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifacts: list[CodeArtifactProposal] = Field(min_length=2, max_length=15)


class CodeVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: Literal["syntax_only", "basic_python", "unit_tests", "research_implementation"] = "syntax_only"


class SyntaxFileResult(BaseModel):
    path: str
    status: Literal["passed", "failed"]
    line: int | None = None
    message: str | None = None


class DependencyResult(BaseModel):
    name: str
    version: str | None = None
    status: Literal["approved", "unsupported", "malformed"]
    message: str


class CodeVerificationReport(BaseModel):
    artifact_validation: dict[str, Any]
    syntax_results: list[SyntaxFileResult]
    dependency_results: list[DependencyResult]
    dependency_status: Literal["approved", "unsupported", "malformed"]
    verification_status: Literal["passed", "failed", "incomplete"]
    execution_status: Literal["passed", "failed", "timed_out", "rejected", "cancelled", "sandbox_unavailable", "not_run"]
    exit_code: int | None = None
    standard_output: str = ""
    standard_error: str = ""
    output_truncated: bool = False
    timeout_seconds: int
    timeout_occurred: bool = False
    resource_limit_status: Literal["not_exceeded", "exceeded", "unknown"]
    sandbox_status: Literal["available", "unavailable", "not_required"]
    sandbox_configuration: dict[str, Any]
    stages: list[dict[str, Any]]
    source_references: list[dict[str, Any]] = Field(default_factory=list)
    test_results: dict[str, Any] | None = None
    resource_usage: dict[str, Any] = Field(default_factory=dict)
    execution_duration_ms: int | None = None
    limitations: list[str]
    created_at: datetime


class CodeVerificationRecord(BaseModel):
    id: str
    workspace_id: str
    code_synthesis_id: str
    idea_generation_id: str
    idea_id: str
    idea_title: str
    profile: Literal["syntax_only", "basic_python", "unit_tests", "research_implementation"]
    status: Literal["running", "completed", "failed", "incomplete"]
    report: CodeVerificationReport | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


REPORT_SECTION_KEYS = (
    "research_overview", "research_objective", "research_scope", "papers_reviewed",
    "paper_analysis_summary", "literature_synthesis", "key_research_themes",
    "research_gaps", "contradictions", "research_questions", "generated_ideas",
    "selected_idea", "proposed_methodology", "proposed_architecture",
    "implementation_plan", "code_synthesis", "code_verification",
    "evidence_references", "research_limitations", "future_directions", "conclusion",
)


class FinalReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idea_generation_id: Annotated[str, Field(min_length=24, max_length=24)] | None = None
    idea_id: Annotated[str, Field(min_length=1, max_length=40, pattern=r"^idea-[0-9]{3}$")] | None = None
    @model_validator(mode="after")
    def idea_pair(self):
        if bool(self.idea_generation_id) != bool(self.idea_id):
            raise ValueError("idea_generation_id and idea_id must be provided together")
        return self


class FinalReportSection(BaseModel):
    key: str
    title: str
    content: str
    availability: Literal["available", "unavailable"]
    provenance: str
    source_references: list[dict[str, Any]] = Field(default_factory=list)


class FinalReportRecord(BaseModel):
    id: str
    workspace_id: str
    title: str
    status: Literal["draft", "finalized"]
    selected_idea_id: str | None = None
    sections: list[FinalReportSection]
    source_record_ids: dict[str, list[str]]
    paper_ids: list[str]
    created_at: datetime
    updated_at: datetime
    finalized_at: datetime | None = None


class UserSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_report_format: Literal["markdown", "pdf"] = "markdown"
    default_verification_profile: Literal["syntax_only", "basic_python", "unit_tests", "research_implementation"] = "syntax_only"
    preferred_framework: Literal["auto", "numpy", "pandas", "scikit-learn", "pytorch", "tensorflow", "fastapi", "none"] = "auto"
    runtime_verification_enabled: bool = False
    report_sections: list[Literal[
        "research_overview", "research_objective", "research_scope", "papers_reviewed",
        "paper_analysis_summary", "literature_synthesis", "key_research_themes",
        "research_gaps", "contradictions", "research_questions", "generated_ideas",
        "selected_idea", "proposed_methodology", "proposed_architecture",
        "implementation_plan", "code_synthesis", "code_verification",
        "evidence_references", "research_limitations", "future_directions", "conclusion",
    ]] = Field(default_factory=lambda: list(REPORT_SECTION_KEYS), min_length=1, max_length=21)

    @field_validator("report_sections")
    @classmethod
    def unique_report_sections(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Report section preferences cannot contain duplicates")
        return value
