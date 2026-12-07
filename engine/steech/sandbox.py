"""Run candidate scorer code in an isolated worker process.

Isolation applied on every platform:
  * separate process started with `python -I` (ignores PYTHON* env vars, user site)
  * environment rebuilt from scratch: no tokens, no HOME, no cloud credentials
  * fresh temporary working directory holding a private copy of the scorer tree
  * wall-clock timeout and output size cap
On POSIX additionally: CPU-time, address-space, open-file and file-size rlimits,
own session. On Linux, when `unshare` is permitted, the worker also runs in a new
network namespace with no interfaces (no network access).
Windows has no rlimit equivalent here: memory is NOT capped there (documented).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

WORKER = Path(__file__).with_name("worker.py")
DEFAULT_TIMEOUT_S = int(os.environ.get("STEECH_WORKER_TIMEOUT", "120"))
DEFAULT_MEM_MB = int(os.environ.get("STEECH_WORKER_MEM_MB", "2048"))
MAX_OUTPUT = 64 * 1024 * 1024


class WorkerError(RuntimeError):
    pass


def clean_env() -> dict:
    env = {
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "TZ": "UTC",
        "LC_ALL": "C.UTF-8" if os.name != "nt" else "",
        "PATH": os.path.dirname(sys.executable),
    }
    if os.name == "nt":
        # Required by the Windows C runtime; carries no credentials.
        env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", r"C:\Windows")
    return {k: v for k, v in env.items() if v}


@lru_cache(maxsize=1)
def _netns_prefix() -> tuple[str, ...]:
    if not sys.platform.startswith("linux") or os.environ.get("STEECH_NO_NETNS"):
        return ()
    exe = shutil.which("unshare")
    if not exe:
        return ()
    probe = subprocess.run([exe, "--user", "--map-root-user", "--net", "true"], capture_output=True)
    return (exe, "--user", "--map-root-user", "--net") if probe.returncode == 0 else ()


def isolation_report() -> dict:
    return {
        "process": "separate interpreter (python -I)",
        "environment": "rebuilt, no credentials",
        "rlimits": os.name == "posix",
        "network_namespace": bool(_netns_prefix()),
        "timeout_s": DEFAULT_TIMEOUT_S,
        "memory_mb": DEFAULT_MEM_MB if os.name == "posix" else None,
    }


def _preexec(mem_mb: int, cpu_s: int):
    def fn():
        import resource  # POSIX only

        os.setsid()
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s))
        mem = mem_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
        resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
        resource.setrlimit(resource.RLIMIT_FSIZE, (256 * 1024 * 1024, 256 * 1024 * 1024))

    return fn


def run_isolated(cmd: list[str], *, cwd: Path, stdin: bytes = b"", timeout_s: int | None = None,
                 extra_env: dict | None = None) -> subprocess.CompletedProcess:
    timeout_s = timeout_s or DEFAULT_TIMEOUT_S
    env = clean_env()
    if extra_env:
        env.update(extra_env)
    kwargs: dict = {}
    if os.name == "posix":
        kwargs["preexec_fn"] = _preexec(DEFAULT_MEM_MB, timeout_s)
        cmd = [*_netns_prefix(), *cmd]
    else:
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(cmd, input=stdin, cwd=cwd, env=env, capture_output=True,
                              timeout=timeout_s, **kwargs)
    except subprocess.TimeoutExpired as e:
        raise WorkerError(f"worker exceeded the {timeout_s}s time limit") from e
    if len(proc.stdout) > MAX_OUTPUT:
        raise WorkerError("worker output exceeded the size limit")
    return proc


def run_worker(scorer_tree: Path, job: dict, timeout_s: int | None = None) -> dict:
    with tempfile.TemporaryDirectory(prefix="steech-w-") as tmp:
        tmp_path = Path(tmp)
        private = tmp_path / "scorer"
        shutil.copytree(scorer_tree, private, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        shutil.copyfile(WORKER, tmp_path / "worker.py")
        job = {**job, "scorer_dir": str(private)}
        proc = run_isolated([sys.executable, "-I", str(tmp_path / "worker.py")], cwd=tmp_path,
                            stdin=json.dumps(job).encode(), timeout_s=timeout_s)
        if proc.returncode != 0:
            err = proc.stderr.decode(errors="replace")[-4000:]
            raise WorkerError(f"worker exited with code {proc.returncode}\n{err}")
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError as e:
            raise WorkerError("worker produced invalid output") from e
