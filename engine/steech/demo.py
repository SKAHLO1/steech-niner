"""Labeled hackathon demo: a reproducible scorer repository and a synthetic replay dataset.

The repository is built with fixed authors and dates, so its commit SHAs are the same
on every machine. EXPECTED_COMMITS pins them; setup fails if they ever differ.
"""
from __future__ import annotations

import hashlib
import os
import random
import shutil
import subprocess
from pathlib import Path

from .canonical import write_json

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "speed-scorer"
DEMO_DIR = ROOT / "examples" / "demo"

# (branch, parent ref, patch dir or None, commit message, date)
PLAN = [
    ("main", None, None, "Validity-gated speed bonus for the doubling task", "2026-11-02T10:00:00+00:00"),
    ("example/seeded-regression", "main", "regressed",
     "Refactor reward: compute speed bonus up front", "2026-11-09T10:00:00+00:00"),
    ("example/fix", "example/seeded-regression", "fix",
     "Fix: check validity before awarding the speed bonus", "2026-11-10T10:00:00+00:00"),
    ("example/docs-only", "main", "docs", "Docs: note integer-only validity", "2026-11-11T10:00:00+00:00"),
    ("example/broken", "main", "broken", "Rename speed_weight to latency_weight", "2026-11-12T10:00:00+00:00"),
    ("example/nondeterministic", "main", "nondet", "Break score ties with jitter", "2026-11-13T10:00:00+00:00"),
]

EXPECTED_FILE = EXAMPLE / "EXPECTED_COMMITS.json"

B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def demo_hotkey(uid: int) -> str:
    """Synthetic SS58-shaped hotkey. Derived from a label, so it cannot belong to a real key holder."""
    n = int.from_bytes(hashlib.sha256(f"steech-niner-demo/uid/{uid}".encode()).digest(), "big")
    s = ""
    while n and len(s) < 47:
        n, r = divmod(n, 58)
        s += B58[r]
    return "5" + s


def _git(args, cwd, env=None):
    full_env = {**os.environ, **(env or {})}
    subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "init.defaultBranch=main",
                    "-c", "commit.gpgsign=false", *args],
                   cwd=cwd, check=True, capture_output=True, env=full_env)


def _out(args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def _copy_lf(src: Path, dest: Path) -> None:
    """Copy a tree with LF line endings, so checkouts with core.autocrlf still give the pinned SHAs."""
    for f in sorted(src.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            t = dest / f.relative_to(src)
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_bytes(f.read_bytes().replace(b"\r\n", b"\n"))


def build_repo(dest: Path) -> dict[str, str]:
    if dest.exists():
        shutil.rmtree(dest, onerror=lambda f, p, _: (os.chmod(p, 0o700), f(p)))
    dest.mkdir(parents=True)
    _git(["init", "-q"], dest)
    commits = {}
    for branch, parent, patch, msg, date in PLAN:
        if parent is None:
            _copy_lf(EXAMPLE / "base", dest)
        else:
            _git(["checkout", "-q", "-B", branch, parent], dest)
            _copy_lf(EXAMPLE / "patches" / patch, dest)
        env = {"GIT_AUTHOR_NAME": "Steech Demo", "GIT_AUTHOR_EMAIL": "demo@steech.invalid",
               "GIT_COMMITTER_NAME": "Steech Demo", "GIT_COMMITTER_EMAIL": "demo@steech.invalid",
               "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
        _git(["add", "-A"], dest)
        _git(["commit", "-q", "--no-verify", "-m", msg], dest, env)
        if parent is None:
            _git(["branch", "-M", "main"], dest)
        commits[branch] = _out(["rev-parse", "HEAD"], dest)
    _git(["checkout", "-q", "main"], dest)
    return commits


MINERS = {
    # uid: (behaviour, latency mean ms, latency sd ms)
    3: ("valid", 450, 60),
    5: ("valid", 120, 25),
    8: ("valid", 700, 50),
    11: ("mostly-valid", 300, 40),
    17: ("valid-fixed", 900, 0),
    23: ("wrong", 60, 8),
    31: ("valid-or-timeout", 550, 70),
    42: ("empty-fixed", 40, 0),
}


def build_dataset(seed: int = 7, steps: int = 40) -> dict:
    rng = random.Random(seed)
    uids = {demo_hotkey(u): u for u in MINERS}
    events = []
    for step in range(steps):
        query = 1000 + step
        responses = []
        for uid, (kind, mean, sd) in MINERS.items():
            lat = int(round(rng.gauss(mean, sd))) if sd else mean
            lat = max(15, min(lat, 990))
            out = query * 2
            if kind == "mostly-valid" and rng.random() < 0.10:
                out = query * 2 + 2
            elif kind == "wrong":
                out = query * 2 + 1
            elif kind == "valid-or-timeout" and rng.random() < 0.25:
                out, lat = None, 1000 + rng.randint(0, 200)
            elif kind == "empty-fixed":
                out = None
            responses.append({"hotkey": demo_hotkey(uid), "uid": uid, "output": out, "latency_ms": lat})
        rng.shuffle(responses)  # dendrite responses arrive in recorded order
        events.append({"seq": step, "step": step, "task": {"kind": "double", "query": query}, "responses": responses})
    return {
        "format": "steech.replay/v1",
        "id": "doubling-demo-v1",
        "label": "Synthetic demo workload (labeled fixture)",
        "synthetic": True,
        "source": f"generated by `steech demo setup` with seed {seed}; not captured from a live subnet",
        "task_kind": "double",
        "validator": {"hotkey": demo_hotkey(0), "note": "single replayed validator"},
        "metagraph": {"netuid": None, "block": None, "uids": uids,
                      "note": "UID mapping captured with the dataset; hotkeys are synthetic"},
        "events": events,
    }


def initial_state() -> dict:
    prior = {3: 0.42, 5: 0.55, 8: 0.33, 11: 0.38, 17: 0.40, 23: 0.05, 31: 0.30, 42: 0.25}
    return {"step": 0, "scores": {demo_hotkey(u): v for u, v in prior.items()},
            "note": "scores carried over from the previous epoch of the demo validator"}


CONFIG = {"timeout_ms": 1000, "quality_weight": 0.3, "speed_weight": 0.7,
          "moving_average_alpha": 0.1, "sample_size": 50}

POLICY = {
    "id": "valid-outranks-empty",
    "title": "A valid response must outrank an empty response on the same task.",
    "task_kind": "double",
    "oracle": "doubling",
    "higher": "valid",
    "lower": "empty",
    "measure": "step_reward",
}


def setup(repo_dir: Path, check: bool = True) -> dict[str, str]:
    commits = build_repo(repo_dir)
    if EXPECTED_FILE.exists() and check:
        from .canonical import load_json

        expected = load_json(EXPECTED_FILE)
        if expected != commits:
            raise SystemExit(f"demo commit SHAs differ from {EXPECTED_FILE}:\n{commits}\nexpected {expected}")
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    write_json(DEMO_DIR / "dataset.json", build_dataset())
    write_json(DEMO_DIR / "initial_state.json", initial_state())
    write_json(DEMO_DIR / "config.json", CONFIG)
    write_json(DEMO_DIR / "policy.json", POLICY)
    return commits
