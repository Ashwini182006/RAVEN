from __future__ import annotations

import json
import textwrap
from datetime import datetime
from typing import Any

from .schemas import REPORT_SECTION_KEYS

SECTION_TITLES = {
    "research_overview": "Research Overview", "research_objective": "Research Objective",
    "research_scope": "Research Scope", "papers_reviewed": "Research Papers Reviewed",
    "paper_analysis_summary": "Individual Paper Analysis Summary", "literature_synthesis": "Literature Synthesis",
    "key_research_themes": "Key Research Themes", "research_gaps": "Research Gap Findings",
    "contradictions": "Contradiction and Conflicting Evidence", "research_questions": "Research Questions",
    "generated_ideas": "Generated Research Ideas", "selected_idea": "Selected Research Idea",
    "proposed_methodology": "Proposed Methodology", "proposed_architecture": "Proposed System Architecture",
    "implementation_plan": "Implementation Plan", "code_synthesis": "Code Synthesis Summary",
    "code_verification": "Code Verification Results", "evidence_references": "Evidence and Source References",
    "research_limitations": "Research Limitations", "future_directions": "Future Research Directions",
    "conclusion": "Conclusion",
}
def _lines(values: list[str]) -> str:
    return "\n".join(f"- {item}" for item in values) if values else ""


def _references(value: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    def walk(item: Any) -> None:
        if isinstance(item, dict):
            if isinstance(item.get("segment_id"), str) and isinstance(item.get("paper_id"), str):
                found.append({k: item.get(k) for k in ("paper_id", "paper_title", "segment_id", "page_number", "section", "source_type", "excerpt") if item.get(k) is not None})
            for child in item.values():
                walk(child)
        elif isinstance(item, list):
            for child in item:
                walk(child)
    walk(value)
    unique = {json.dumps(ref, sort_keys=True, default=str): ref for ref in found}
    return list(unique.values())


def build_report(workspace: dict[str, Any], rows: dict[str, list[dict[str, Any]]], now: datetime,
                 selected_idea: dict[str, Any] | None = None, idea_generation_id: str | None = None) -> dict[str, Any]:
    papers = rows["papers"]
    analyses = [paper for paper in papers if (paper.get("analysis") or {}).get("status") == "completed"]
    syntheses = [r for r in rows["syntheses"] if r.get("status") == "completed"]
    gaps = [r for r in rows["gaps"] if r.get("status") == "completed"]
    contradictions = [r for r in rows["contradictions"] if r.get("status") == "completed"]
    idea_runs = [r for r in rows["ideas"] if r.get("status") == "completed"]
    code_runs = [r for r in rows["code"] if r.get("status") == "completed"]
    verifications = rows["verifications"]

    sections: dict[str, tuple[str, str, list[dict[str, Any]]]] = {}
    unavailable_keys: set[str] = set()
    def put(key: str, content: str, provenance: str = "Saved RAVEN record", refs: list[dict[str, Any]] | None = None):
        unavailable_keys.discard(key)
        sections[key] = (content.strip(), provenance, refs or [])
    def unavailable(key: str, reason: str = "No completed saved record is available in this workspace."):
        put(key, reason, "Availability note")
        unavailable_keys.add(key)

    workspace_name = workspace.get("name", "Research workspace")
    topic = workspace.get("topic", "")
    put("research_overview", f"Workspace: {workspace_name}\nResearch topic: {topic or 'Not specified'}\nThis report is assembled from records saved in RAVEN as of {now.date().isoformat()}. No source analysis was rerun.")
    if topic: put("research_objective", topic, "Workspace metadata")
    else: unavailable("research_objective", "No workspace research objective has been recorded.")
    put("research_scope", f"{len(papers)} paper(s) in this workspace; {len(analyses)} have completed individual analysis. Only currently saved workspace records are represented.")
    put("papers_reviewed", _lines([f"{p.get('title') or p.get('filename') or 'Untitled paper'} — {', '.join(p.get('authors') or []) or 'authors unavailable'}; record {p.get('_id')}; DOI: {p.get('doi') or 'unavailable'}; extraction: {p.get('extraction_status', 'unknown')}; analysis: {(p.get('analysis') or {}).get('status', 'not_started')}" for p in papers]), refs=[])
    if analyses:
        content = []
        for paper in analyses:
            analysis = paper.get("analysis") or {}
            content.append(f"{paper.get('title') or paper.get('filename')}:\n" + "\n".join(f"- {key.replace('_',' ').title()}: {section.get('content','')}" for key, section in (analysis.get("sections") or {}).items() if isinstance(section, dict) and section.get("content")))
        put("paper_analysis_summary", "\n\n".join(content), "Saved AI-assisted individual paper analyses")
    else: unavailable("paper_analysis_summary")
    if syntheses:
        syn = syntheses[0]
        sections_map = syn.get("sections") or {}
        put("literature_synthesis", "\n\n".join(f"{k.replace('_',' ').title()}: {v.get('content','')}" for k,v in sections_map.items() if isinstance(v,dict) and v.get("content")), "Saved AI-assisted synthesis", _references(sections_map))
        themes = [v.get("content", "") for k,v in sections_map.items() if k in ("overall_research_theme", "research_trends") and isinstance(v,dict) and v.get("content")]
        if themes: put("key_research_themes", _lines(themes), "Saved AI-assisted synthesis", _references(sections_map))
        else: unavailable("key_research_themes")
    else:
        unavailable("literature_synthesis"); unavailable("key_research_themes")
    gap_items = [item for run in gaps for item in (run.get("candidates") or [])]
    put("research_gaps", _lines([f"{item.get('title','Untitled gap')}: {item.get('description','')} Evidence strength: {item.get('evidence_strength','unspecified')}." for item in gap_items]), "Saved AI-assisted gap discovery", _references(gap_items)) if gap_items else unavailable("research_gaps")
    contradiction_items = [item for run in contradictions for item in (run.get("candidates") or [])]
    put("contradictions", _lines([f"{item.get('title','Untitled comparison')}: {item.get('description','')} Relationship: {item.get('relationship','unspecified')}; evidence strength: {item.get('evidence_strength','unspecified')}." for item in contradiction_items]), "Saved AI-assisted comparison; candidates are not proof of a true contradiction", _references(contradiction_items)) if contradiction_items else unavailable("contradictions")
    ideas = [idea for run in idea_runs for idea in (run.get("ideas") or [])]
    qs = [q for idea in ideas for q in idea.get("research_questions", [])]
    put("research_questions", _lines(qs), "Saved generated research ideas") if qs else unavailable("research_questions")
    put("generated_ideas", _lines([f"{idea.get('title','Untitled idea')}: {idea.get('short_summary','')} (proposal; not an established finding)" for idea in ideas]), "AI-generated proposals", _references(ideas)) if ideas else unavailable("generated_ideas")
    if selected_idea:
        put("selected_idea", f"{selected_idea.get('title','Untitled idea')}\n\n{selected_idea.get('detailed_description') or selected_idea.get('short_summary','')}\n\nThis is a generated research proposal, not an established finding.", "AI-generated proposal", _references(selected_idea))
        methodology = selected_idea.get("proposed_methodology") or []
        put("proposed_methodology", _lines([f"{x.get('description','')} [{x.get('provenance','proposal')}]" for x in methodology]), "AI-generated proposal with stored provenance") if methodology else unavailable("proposed_methodology")
    else:
        unavailable("selected_idea", "No single idea was selected for this workspace report."); unavailable("proposed_methodology", "Select a saved research idea to include its proposed methodology.")
    code = code_runs[0] if code_runs else None
    if code:
        plan = code.get("plan") or {}
        put("proposed_architecture", plan.get("architecture_overview", "Architecture overview unavailable in saved code synthesis."), "AI-generated implementation proposal")
        put("implementation_plan", _lines(plan.get("implementation_steps") or []), "AI-generated implementation proposal") if plan.get("implementation_steps") else unavailable("implementation_plan")
        put("code_synthesis", f"Status: {code.get('status')}; validation: {code.get('validation_status')}; idea: {code.get('idea_title','unspecified')}. {len(code.get('artifacts') or [])} generated artifact(s) are saved. Generated code is not equivalent to verified code.", "Saved generated code record")
    else:
        unavailable("proposed_architecture"); unavailable("implementation_plan"); unavailable("code_synthesis")
    if verifications:
        put("code_verification", _lines([f"{v.get('idea_title','Code synthesis')} — profile: {v.get('profile')}; record status: {v.get('status')}; verification: {(v.get('report') or {}).get('verification_status','unavailable')}; execution: {(v.get('report') or {}).get('execution_status','unavailable')}." for v in verifications]), "Saved verification records; syntax and runtime outcomes are reported separately")
    else: unavailable("code_verification")
    refs = _references([s for content, _, references in sections.values() for s in references])
    refs += _references(papers)
    put("evidence_references", _lines([f"{r.get('paper_title') or r.get('paper_id')} — paper {r.get('paper_id')}, segment {r.get('segment_id')}, page {r.get('page_number','unavailable')}{': ' + r.get('excerpt','') if r.get('excerpt') else ''}" for r in refs]), "References copied from saved source records; missing source metadata is not inferred") if refs else unavailable("evidence_references", "No traceable source references are stored in the available records.")
    limitations = ["This report is a snapshot of saved workspace data and does not rerun analysis.", "Generated research ideas and code are proposals, not empirical findings.", "Verification scope is limited to the profile and outcomes recorded; syntax checks do not establish runtime correctness."]
    if any(section[2] for section in sections.values()):
        put("research_limitations", _lines(limitations + ["AI-assisted interpretations may reflect source and model limitations."]), "RAVEN report qualification")
    else: unavailable("research_limitations")
    future = [idea.get("expected_contribution", "") for idea in ideas if idea.get("expected_contribution")]
    put("future_directions", _lines(future), "Saved generated proposals") if future else unavailable("future_directions")
    put("conclusion", f"This workspace snapshot contains {len(papers)} paper(s), {len(syntheses)} completed synthesis record(s), {len(gap_items)} saved gap candidate(s), {len(contradiction_items)} saved comparison candidate(s), and {len(ideas)} generated idea(s). These counts describe saved records, not independently validated scientific conclusions.")
    rendered = [{"key": key, "title": SECTION_TITLES[key], "content": sections.get(key, ("No saved information is available for this section.", "Availability note", []))[0], "availability": "unavailable" if key in unavailable_keys else "available", "provenance": sections.get(key, ("", "Availability note", []))[1], "source_references": sections.get(key, ("", "Availability note", []))[2]} for key in REPORT_SECTION_KEYS]
    return {"title": f"Research Report — {workspace_name}", "status": "draft", "selected_idea_id": selected_idea.get("idea_id") if selected_idea else None, "idea_generation_id": idea_generation_id, "sections": rendered, "source_record_ids": {k: [str(r.get("_id")) for r in rows[k]] for k in rows if k != "papers"}, "paper_ids": [p["_id"] for p in papers], "created_at": now, "updated_at": now, "finalized_at": None}


def markdown_report(record: dict[str, Any]) -> str:
    output = [f"# {record['title']}", f"\nGenerated: {record['created_at'].date().isoformat()}", f"\nStatus: {record['status']}"]
    for section in record["sections"]:
        output.extend([f"\n## {section['title']}", f"\n{section['content']}", f"\n_Provenance: {section['provenance']} · {section['availability']}_"])
    return "\n".join(output) + "\n"


def pdf_report(record: dict[str, Any]) -> bytes:
    """Create a paginated, dependency-free PDF from report text (no code execution)."""
    lines = [record["title"], f"Generated {record['created_at'].date().isoformat()}", ""]
    for section in record["sections"]:
        lines.extend([section["title"], ""])
        for paragraph in (section["content"] + f"\nProvenance: {section['provenance']} ({section['availability']})").splitlines():
            lines.extend(textwrap.wrap(paragraph, width=88) or [""])
        lines.append("")
    page_lines = [lines[i:i + 48] for i in range(0, len(lines), 48)] or [[]]
    objects: list[bytes] = []
    def add(obj: str): objects.append(obj.encode("latin-1", "replace"))
    page_count = len(page_lines)
    add("<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{4 + i*2} 0 R" for i in range(page_count))
    add(f"<< /Type /Pages /Kids [{kids}] /Count {page_count} >>")
    add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, chunk in enumerate(page_lines, start=1):
        stream = ["BT /F1 10 Tf 48 790 Td 14 TL"]
        for line in chunk:
            safe = line.encode("latin-1", "replace").decode("latin-1")
            safe = safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream.append(f"({safe}) Tj T*" if safe else "T*")
        stream.append(f"0 -14 Td ({i} / {page_count}) Tj ET")
        content = "\n".join(stream).encode("latin-1", "replace")
        content_id = 5 + (i - 1) * 2
        page_id = content_id - 1
        add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>")
        objects.append(f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream")
    pdf = bytearray(b"%PDF-1.4\n%RAVEN\n")
    offsets = [0]
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(pdf)); pdf.extend(f"{i} 0 obj\n".encode()); pdf.extend(obj); pdf.extend(b"\nendobj\n")
    xref = len(pdf); pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]: pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(pdf)
