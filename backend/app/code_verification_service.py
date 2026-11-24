from __future__ import annotations

import ast
import re
import re
import time
from datetime import datetime, timezone
from typing import Any, Protocol

from .code_synthesis_service import _safe_path, MAX_ARTIFACTS, MAX_ARTIFACT_BYTES, MAX_TOTAL_BYTES
from .config import Settings
from .sandbox_executor import DockerSandboxExecutor, SandboxResult, SandboxUnavailable
from .schemas import CodeVerificationReport


class SandboxExecutor(Protocol):
    async def run(self,artifacts: list[dict[str,Any]],profile: str,settings: Settings)->SandboxResult: ...


_executor=DockerSandboxExecutor()


def get_sandbox_executor()->SandboxExecutor:
    return _executor


def _validate_artifact_set(artifacts: Any)->tuple[dict[str,Any],list[dict[str,Any]]]:
    issues=[];validated=[];seen=set();total=0
    if not isinstance(artifacts,list) or not artifacts:
        return {"status":"failed","file_count":0,"total_bytes":0,"issues":["No generated artifacts are available."]},[]
    if len(artifacts)>MAX_ARTIFACTS: issues.append("Artifact count exceeds the configured limit.")
    for artifact in artifacts[:MAX_ARTIFACTS]:
        if not isinstance(artifact,dict): issues.append("Artifact record is malformed.");continue
        if not isinstance(artifact.get("path"),str):issues.append("An artifact path is malformed.");continue
        try:path=_safe_path(artifact["path"])
        except Exception:issues.append("An artifact path is unsafe.");continue
        if path.casefold() in seen:issues.append("Artifact paths are duplicated.");continue
        seen.add(path.casefold())
        content=artifact.get("content")
        if not isinstance(content,str) or not content:
            issues.append(f"Artifact {path} has missing content.");continue
        if len(content)>MAX_ARTIFACT_BYTES:
            issues.append(f"Artifact {path} exceeds the per-file limit.");continue
        size=len(content.encode("utf-8"));total+=size
        if size>MAX_ARTIFACT_BYTES:issues.append(f"Artifact {path} exceeds the per-file limit.")
        suffix=path.rsplit(".",1)[-1].lower() if "." in path else ""
        supported={"py":"python","md":"markdown","txt":"configuration","toml":"configuration","yaml":"configuration","yml":"configuration","ini":"configuration","json":"configuration"}
        if suffix not in supported:issues.append(f"Artifact {path} has an unsupported file type.");continue
        if artifact.get("file_type")!=supported[suffix]:issues.append(f"Artifact {path} file metadata does not match its extension.");continue
        validated.append({**artifact,"path":path})
    if total>MAX_TOTAL_BYTES:issues.append("Artifact set exceeds the total content limit.")
    paths={item["path"].casefold() for item in validated}
    if "readme.md" not in paths:issues.append("Required README.md artifact is missing.")
    if "requirements.txt" not in paths:issues.append("Required requirements.txt artifact is missing.")
    if not any(item["path"].endswith(".py") for item in validated):issues.append("At least one Python source file is required.")
    return {"status":"failed" if issues else "passed","file_count":len(artifacts),"total_bytes":total,"issues":issues},validated


def _dependency_results(artifacts: list[dict[str,Any]],settings: Settings)->tuple[list[dict[str,Any]],str]:
    requirements=next((item["content"] for item in artifacts if item["path"].casefold()=="requirements.txt"),"")
    results=[];seen=set();allowed={value.lower().replace("_","-") for value in settings.sandbox_allowed_packages}
    for number,raw_line in enumerate(requirements.splitlines(),start=1):
        line=raw_line.strip()
        if not line or line.startswith("#"):continue
        version_pattern=r"(?:[0-9]+!)?[0-9]+(?:\.[0-9]+)*(?:(?:a|b|rc)[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?(?:\+[A-Za-z0-9.]+)?"
        match=re.fullmatch(rf"([A-Za-z0-9][A-Za-z0-9._-]{{0,79}})==({version_pattern})",line)
        if not match:
            results.append({"name":line[:80] or f"line {number}","version":None,"status":"malformed","message":f"Line {number} must be an exact pinned package requirement (name==version); options, URLs and markers are not allowed."});continue
        name=match.group(1).lower().replace("_","-");version=match.group(2)
        if name in seen:
            results.append({"name":name,"version":version,"status":"malformed","message":"Duplicate dependency declaration."});continue
        seen.add(name)
        if f"{name}=={version.lower()}" not in allowed:
            results.append({"name":name,"version":version,"status":"unsupported","message":"Not in the administrator-approved sandbox image package allowlist; RAVEN will not install it."})
        else:
            results.append({"name":name,"version":version,"status":"approved","message":"Administrator-approved package expected to be preinstalled in the pinned sandbox image."})
    status="malformed" if any(item["status"]=="malformed" for item in results) else "unsupported" if any(item["status"]=="unsupported" for item in results) else "approved"
    return results,status


def _syntax_results(artifacts: list[dict[str,Any]])->list[dict[str,Any]]:
    results=[]
    for item in artifacts:
        if not item["path"].endswith(".py"):continue
        try:ast.parse(item["content"],filename=item["path"],mode="exec")
        except SyntaxError as exc:results.append({"path":item["path"],"status":"failed","line":exc.lineno,"message":(exc.msg or "Syntax error")[:500]})
        except (ValueError,MemoryError,RecursionError):results.append({"path":item["path"],"status":"failed","line":None,"message":"Python parser could not safely process this bounded source file."})
        else:results.append({"path":item["path"],"status":"passed","line":None,"message":None})
    return results


async def verify_artifacts(artifacts: Any,profile: str,settings: Settings,executor: SandboxExecutor,source_references: list[dict[str,Any]]|None=None)->CodeVerificationReport:
    started=time.monotonic();created_at=datetime.now(timezone.utc)
    artifact_validation,validated=_validate_artifact_set(artifacts)
    limitations=["Execution checks do not establish scientific validity, reproducibility, security, or correctness."]
    base_config={"engine":"Docker","required_rootless":True,"network":"disabled","dependency_installation":"disabled","generated_code_executed":False}
    stages=[];source_references=source_references or []
    if artifact_validation["status"]!="passed":
        stages.append({"stage":"artifact_validation","status":"failed","message":"Unsafe or incomplete artifacts were rejected before syntax parsing or execution."})
        return CodeVerificationReport(artifact_validation=artifact_validation,syntax_results=[],dependency_results=[],dependency_status="malformed",verification_status="failed",execution_status="rejected",timeout_seconds=settings.sandbox_timeout_seconds,resource_limit_status="not_exceeded",sandbox_status="not_required",sandbox_configuration=base_config,stages=stages,source_references=source_references,execution_duration_ms=int((time.monotonic()-started)*1000),limitations=limitations,created_at=created_at)
    stages.append({"stage":"artifact_validation","status":"passed","message":"Paths, file types, file counts, contents, and required files passed validation."})
    syntax=_syntax_results(validated)
    syntax_ok=all(item["status"]=="passed" for item in syntax)
    stages.append({"stage":"python_syntax","status":"passed" if syntax_ok else "failed","message":"Python AST parsing only; source code was not executed."})
    dependencies,dependency_status=_dependency_results(validated,settings)
    stages.append({"stage":"dependency_validation","status":"passed" if dependency_status=="approved" else "failed","message":"Dependencies are checked against a server-controlled allowlist; no installation is performed."})
    if not syntax_ok:
        return CodeVerificationReport(artifact_validation=artifact_validation,syntax_results=syntax,dependency_results=dependencies,dependency_status=dependency_status,verification_status="failed",execution_status="rejected",timeout_seconds=settings.sandbox_timeout_seconds,resource_limit_status="not_exceeded",sandbox_status="not_required",sandbox_configuration=base_config,stages=stages,source_references=source_references,execution_duration_ms=int((time.monotonic()-started)*1000),limitations=limitations,created_at=created_at)
    if profile=="syntax_only":
        status="passed" if dependency_status=="approved" else "incomplete"
        if status=="incomplete":limitations.append("Python syntax passed, but dependency declarations require review.")
        return CodeVerificationReport(artifact_validation=artifact_validation,syntax_results=syntax,dependency_results=dependencies,dependency_status=dependency_status,verification_status=status,execution_status="not_run",timeout_seconds=settings.sandbox_timeout_seconds,resource_limit_status="not_exceeded",sandbox_status="not_required",sandbox_configuration=base_config,stages=stages,source_references=source_references,execution_duration_ms=int((time.monotonic()-started)*1000),limitations=limitations,created_at=created_at)
    if dependency_status!="approved":
        limitations.append("Execution was rejected because dependency declarations are malformed or not approved for the configured sandbox image.")
        return CodeVerificationReport(artifact_validation=artifact_validation,syntax_results=syntax,dependency_results=dependencies,dependency_status=dependency_status,verification_status="incomplete",execution_status="rejected",timeout_seconds=settings.sandbox_timeout_seconds,resource_limit_status="not_exceeded",sandbox_status="not_required",sandbox_configuration=base_config,stages=stages,source_references=source_references,execution_duration_ms=int((time.monotonic()-started)*1000),limitations=limitations,created_at=created_at)
    paths={item["path"] for item in validated}
    if profile in {"basic_python","research_implementation"} and "main.py" not in paths:
        limitations.append("Selected execution profile requires main.py.")
        return CodeVerificationReport(artifact_validation=artifact_validation,syntax_results=syntax,dependency_results=dependencies,dependency_status=dependency_status,verification_status="incomplete",execution_status="rejected",timeout_seconds=settings.sandbox_timeout_seconds,resource_limit_status="not_exceeded",sandbox_status="not_required",sandbox_configuration=base_config,stages=stages,source_references=source_references,execution_duration_ms=int((time.monotonic()-started)*1000),limitations=limitations,created_at=created_at)
    if profile=="unit_tests" and not any(item["path"].startswith("test_") or "/test_" in item["path"] for item in validated):
        limitations.append("No test_*.py files were supplied for the unit-test profile.")
        return CodeVerificationReport(artifact_validation=artifact_validation,syntax_results=syntax,dependency_results=dependencies,dependency_status=dependency_status,verification_status="incomplete",execution_status="rejected",timeout_seconds=settings.sandbox_timeout_seconds,resource_limit_status="not_exceeded",sandbox_status="not_required",sandbox_configuration=base_config,stages=stages,source_references=source_references,execution_duration_ms=int((time.monotonic()-started)*1000),limitations=limitations,created_at=created_at)
    try:result=await executor.run(validated,profile,settings)
    except SandboxUnavailable as exc:
        stages.append({"stage":"isolated_execution","status":"unavailable","message":str(exc)})
        limitations.append("Secure execution was unavailable and RAVEN did not run generated code on the host.")
        return CodeVerificationReport(artifact_validation=artifact_validation,syntax_results=syntax,dependency_results=dependencies,dependency_status=dependency_status,verification_status="incomplete",execution_status="sandbox_unavailable",timeout_seconds=settings.sandbox_timeout_seconds,resource_limit_status="unknown",sandbox_status="unavailable",sandbox_configuration={**base_config,"enabled":settings.sandbox_enabled,"image_configured":bool(settings.sandbox_image)},stages=stages,source_references=source_references,execution_duration_ms=int((time.monotonic()-started)*1000),limitations=limitations,created_at=created_at)
    stages.append({"stage":"isolated_execution","status":result.execution_status,"message":"Fixed profile command ran inside the configured isolated container."})
    stdout=result.standard_output;stderr=result.standard_error;output_truncated=result.output_truncated
    output_bytes=len(stdout.encode("utf-8"))+len(stderr.encode("utf-8"))
    if output_bytes>settings.sandbox_output_bytes:
        per_stream=settings.sandbox_output_bytes//2
        stdout=stdout.encode("utf-8")[:per_stream].decode("utf-8",errors="ignore")
        stderr=stderr.encode("utf-8")[:per_stream].decode("utf-8",errors="ignore")
        output_truncated=True
    execution_status="failed" if output_truncated and result.execution_status=="passed" else result.execution_status
    verify_status="passed" if execution_status=="passed" else "failed" if execution_status in {"failed","timed_out","cancelled"} else "incomplete"
    resource_status="exceeded" if output_truncated else result.resource_limit_status
    test_results=None
    if profile=="unit_tests":
        test_log=stdout+"\n"+stderr
        match=re.search(r"Ran ([0-9]+) tests? in ([0-9.]+)s",test_log)
        test_status="passed" if execution_status=="passed" and match and re.search(r"(?:^|\n)OK(?:\s|$)",test_log) else "failed" if execution_status=="failed" else "unknown"
        test_results={"status":test_status,"tests_run":int(match.group(1)) if match else None,"duration_seconds":float(match.group(2)) if match else None,"summary":"unittest summary parsed from bounded process output" if match else "No recognizable unittest summary was captured."}
    if result.sandbox_status=="available":limitations.append("Actual CPU, peak memory, and process-count usage were not sampled; configured resource limits are reported separately.")
    return CodeVerificationReport(artifact_validation=artifact_validation,syntax_results=syntax,dependency_results=dependencies,dependency_status=dependency_status,verification_status=verify_status,execution_status=execution_status,exit_code=result.exit_code,standard_output=stdout,standard_error=stderr,output_truncated=output_truncated,timeout_seconds=settings.sandbox_timeout_seconds,timeout_occurred=result.timeout_occurred,resource_limit_status=resource_status,sandbox_status=result.sandbox_status,sandbox_configuration=result.sandbox_configuration,stages=stages,source_references=source_references,test_results=test_results,resource_usage=result.resource_usage,execution_duration_ms=result.duration_ms,limitations=limitations,created_at=created_at)
