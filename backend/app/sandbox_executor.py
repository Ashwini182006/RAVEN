from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass,field
from pathlib import Path
from typing import Any

from .config import Settings
from .code_synthesis_service import _safe_path

logger=logging.getLogger(__name__)
_semaphore: asyncio.Semaphore|None=None
_semaphore_limit=0


class SandboxUnavailable(Exception):
    pass


@dataclass
class SandboxResult:
    execution_status: str
    exit_code: int|None
    standard_output: str
    standard_error: str
    output_truncated: bool
    timeout_occurred: bool
    resource_limit_status: str
    duration_ms: int
    sandbox_status: str
    sandbox_configuration: dict[str,Any]
    resource_usage: dict[str,Any]=field(default_factory=dict)


def _docker_env(temp_root: Path, settings: Settings) -> dict[str,str]:
    allowed={key:os.environ[key] for key in ("PATH","SystemRoot","WINDIR","PATHEXT") if key in os.environ}
    config=temp_root/"empty-docker-config"
    config.mkdir(exist_ok=True)
    allowed["DOCKER_CONFIG"]=str(config)
    allowed["DOCKER_HOST"]=settings.sandbox_docker_host
    return allowed


def _preflight(settings: Settings, temp_root: Path) -> None:
    if not settings.sandbox_enabled:
        raise SandboxUnavailable("Isolated execution is disabled by server configuration.")
    if not settings.sandbox_image or "@sha256:" not in settings.sandbox_image:
        raise SandboxUnavailable("A locally available, digest-pinned sandbox image is not configured.")
    docker=shutil.which("docker",path=os.environ.get("PATH"))
    if not docker:
        raise SandboxUnavailable("Docker is unavailable. RAVEN will not fall back to host execution.")
    env=_docker_env(temp_root,settings)
    try:
        info=subprocess.run([docker,"info","--format","{{json .SecurityOptions}}"],capture_output=True,text=True,timeout=5,check=False,shell=False,env=env)
        if info.returncode!=0:
            raise SandboxUnavailable("Docker daemon could not be checked; execution is unavailable.")
        security_options=json.loads(info.stdout)
        if not any("rootless" in str(value).casefold() for value in security_options):
            raise SandboxUnavailable("The Docker daemon is not confirmed rootless; execution is unavailable.")
        image=subprocess.run([docker,"image","inspect","--format","{{.Id}}",settings.sandbox_image],capture_output=True,text=True,timeout=5,check=False,shell=False,env=env)
        if image.returncode!=0 or not image.stdout.strip():
            raise SandboxUnavailable("The configured sandbox image is not present locally. Network pulls are disabled.")
    except (OSError,subprocess.TimeoutExpired,ValueError) as exc:
        raise SandboxUnavailable("The isolated execution environment could not be verified.") from exc


def _append_bounded(stream: Any, buffer: bytearray, max_bytes: int, exceeded: threading.Event) -> None:
    while True:
        chunk=stream.read(4096)
        if not chunk: return
        remaining=max_bytes-len(buffer)
        if remaining>0: buffer.extend(chunk[:remaining])
        if len(chunk)>remaining: exceeded.set()


def _stop_container(docker: str, env: dict[str,str], cid_file: Path, process: subprocess.Popen[bytes]) -> None:
    try:
        container_id=cid_file.read_text(encoding="ascii").strip()
    except (OSError,UnicodeError): container_id=""
    if re.fullmatch(r"[0-9a-f]{12,64}",container_id):
        for action in ("kill","rm"):
            args=[docker,action]
            if action=="rm": args.append("--force")
            args.append(container_id)
            try: subprocess.run(args,capture_output=True,timeout=5,check=False,shell=False,env=env)
            except (OSError,subprocess.TimeoutExpired): pass
    if process.poll() is None:
        process.terminate()
        try: process.wait(timeout=2)
        except subprocess.TimeoutExpired: process.kill()


class DockerSandboxExecutor:
    """Runs only fixed, allowlisted Python profiles in a rootless Docker container."""

    async def run(self, artifacts: list[dict[str,Any]], profile: str, settings: Settings) -> SandboxResult:
        global _semaphore,_semaphore_limit
        if _semaphore is None or _semaphore_limit!=settings.sandbox_max_concurrent:
            _semaphore=asyncio.Semaphore(settings.sandbox_max_concurrent)
            _semaphore_limit=settings.sandbox_max_concurrent
        async with _semaphore:
            return await asyncio.to_thread(self._run_sync,artifacts,profile,settings)

    def _run_sync(self, artifacts: list[dict[str,Any]], profile: str, settings: Settings) -> SandboxResult:
        started=time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix="raven-sandbox-") as tmp:
                temp_root=Path(tmp)
                _preflight(settings,temp_root)
                project=temp_root/"project"
                project.mkdir(mode=0o755)
                for artifact in artifacts:
                    rel=_safe_path(str(artifact["path"]))
                    target=project.joinpath(*Path(rel).parts)
                    target.parent.mkdir(parents=True,exist_ok=True)
                    target.write_text(str(artifact["content"]),encoding="utf-8",newline="")
                    try: target.chmod(0o644)
                    except OSError: pass
                if profile=="unit_tests":
                    command=["python","-I","-B","-m","unittest","discover","-s","/workspace","-p","test_*.py"]
                elif profile in {"basic_python","research_implementation"}:
                    command=["python","-I","-B","/workspace/main.py"]
                else:
                    raise SandboxUnavailable("The requested profile has no approved execution command.")
                docker=shutil.which("docker",path=os.environ.get("PATH"))
                if not docker: raise SandboxUnavailable("Docker became unavailable after preflight.")
                env=_docker_env(temp_root,settings)
                cid_file=temp_root/"container.cid"
                args=[docker,"run","--rm","--pull=never","--cidfile",str(cid_file),
                    "--network","none","--read-only","--cap-drop","ALL","--security-opt","no-new-privileges",
                    "--pids-limit",str(settings.sandbox_pid_limit),"--memory",f"{settings.sandbox_memory_mb}m",
                    "--memory-swap",f"{settings.sandbox_memory_mb}m","--cpus",str(settings.sandbox_cpu_limit),
                    "--ulimit","nofile=128:128","--ulimit","fsize=10485760:10485760",
                    "--tmpfs",f"/tmp:rw,noexec,nosuid,nodev,size={settings.sandbox_tmp_mb}m,mode=1777",
                    "--user","65534:65534","--mount",f"type=bind,source={project},target=/workspace,readonly",
                    "--workdir","/workspace","--env","HOME=/tmp","--env","PYTHONDONTWRITEBYTECODE=1",
                    settings.sandbox_image,*command]
                try:
                    execution_started=time.monotonic()
                    process=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,shell=False,env=env)
                except OSError as exc: raise SandboxUnavailable("Docker could not start the isolated container.") from exc
                stdout=bytearray();stderr=bytearray();overflow=threading.Event()
                stream_limit=settings.sandbox_output_bytes//2
                out_thread=threading.Thread(target=_append_bounded,args=(process.stdout,stdout,stream_limit,overflow),daemon=True)
                err_thread=threading.Thread(target=_append_bounded,args=(process.stderr,stderr,stream_limit,overflow),daemon=True)
                out_thread.start();err_thread.start()
                deadline=execution_started+settings.sandbox_timeout_seconds
                timed_out=False
                while process.poll() is None:
                    if overflow.is_set(): break
                    if time.monotonic()>=deadline: timed_out=True;break
                    time.sleep(.05)
                if timed_out or overflow.is_set(): _stop_container(docker,env,cid_file,process)
                try: exit_code=process.wait(timeout=2)
                except subprocess.TimeoutExpired: _stop_container(docker,env,cid_file,process);exit_code=process.wait(timeout=2)
                out_thread.join(timeout=1);err_thread.join(timeout=1)
                output_truncated=overflow.is_set()
                stdout_text=stdout.decode("utf-8",errors="replace")
                stderr_text=stderr.decode("utf-8",errors="replace")
                if output_truncated: stderr_text+="\n[Output limit reached; container terminated.]"
                if timed_out: status="timed_out"
                elif output_truncated: status="failed"
                else: status="passed" if exit_code==0 else "failed"
                limit_status="exceeded" if output_truncated or (exit_code==137 and not timed_out) else "not_exceeded"
                return SandboxResult(status,exit_code,stdout_text,stderr_text,output_truncated,timed_out,limit_status,int((time.monotonic()-execution_started)*1000),"available",{"engine":"Docker","rootless_required":True,"network":"none","non_root":True,"read_only_root":True,"capabilities":"dropped","default_seccomp":"enabled","memory_mb":settings.sandbox_memory_mb,"cpu_limit":settings.sandbox_cpu_limit,"pid_limit":settings.sandbox_pid_limit,"tmp_mb":settings.sandbox_tmp_mb,"image_digest_pinned":True},{"measurement_available":False,"cpu_seconds":None,"peak_memory_bytes":None,"peak_process_count":None,"note":"Runtime usage metrics were not sampled; configured limits are reported separately."})
        except SandboxUnavailable: raise
        except Exception as exc:
            logger.warning("RAVEN sandbox execution failed (%s)",type(exc).__name__)
            raise SandboxUnavailable("The isolated execution environment failed closed.") from exc
