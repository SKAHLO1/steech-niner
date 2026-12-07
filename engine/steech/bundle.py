"""Replay bundles: everything needed to re-run a comparison and check it produced the same digests."""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from .canonical import digest
from .compare import CompareSpec, compare
from .replay import Inputs
from .revisions import materialize, resolve
from .sandbox import run_isolated


def make_bundle(report: dict, inputs: Inputs, spec: CompareSpec) -> dict:
    if report.get("status") in ("replay_failed", "non_reproducible"):
        raise ValueError(f"cannot bundle a run with status {report['status']}")
    bundle = {
        "format": "steech.bundle/v1",
        "run_id": report["id"],
        "scorer": {
            "repo": spec.repo, "subdir": spec.subdir, "adapter": spec.adapter,
            "base": report["base"], "proposed": report["proposed"],
        },
        "dependencies": report["environment"],
        "inputs": {"dataset": inputs.dataset, "initial_state": inputs.initial_state,
                   "config": inputs.config, "seed": inputs.seed},
        "input_hashes": inputs.hashes(),
        "policy": spec.policy,
        "expected": {
            "status": report["status"],
            "base_digest": report["results"]["base"]["digest"],
            "proposed_digest": report["results"]["proposed"]["digest"],
            "comparison_digest": report["digest"],
            "policy_status": (report.get("policy") or {}).get("status"),
        },
    }
    bundle["bundle_digest"] = digest({k: v for k, v in bundle.items() if k != "bundle_digest"})
    return bundle


def verify_bundle(bundle: dict, repo_override: str | None = None) -> dict:
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    body = {k: v for k, v in bundle.items() if k != "bundle_digest"}
    check("bundle digest", digest(body) == bundle.get("bundle_digest"))
    inp = bundle["inputs"]
    inputs = Inputs(inp["dataset"], inp["initial_state"], inp["config"], int(inp["seed"]))
    for key, want in bundle["input_hashes"].items():
        got = inputs.hashes()[key]
        check(f"input {key}", got == want, f"{got}")
    sc = bundle["scorer"]
    repo = repo_override or sc["repo"]
    for side in ("base", "proposed"):
        rev = resolve(repo, sc[side]["commit"], sc["subdir"])
        check(f"{side} commit {rev.short}", rev.commit == sc[side]["commit"] and rev.tree == sc[side]["tree"],
              f"tree {rev.tree}")
    spec = CompareSpec(repo=repo, base=sc["base"]["commit"], proposed=sc["proposed"]["commit"], subdir=sc["subdir"],
                       adapter=sc.get("adapter"), run_id=bundle["run_id"], policy=bundle.get("policy"))
    report = compare(spec, inputs)
    exp = bundle["expected"]
    check("baseline reproducible", report.get("reproducibility", {}).get("identical", False))
    deps_ok = report.get("environment") == bundle["dependencies"]
    check("dependency versions", deps_ok,
          f"recorded {bundle['dependencies']}, now {report.get('environment')}")
    if report.get("results"):
        check("base result digest", report["results"]["base"]["digest"] == exp["base_digest"],
              report["results"]["base"]["digest"])
        check("proposed result digest", report["results"]["proposed"]["digest"] == exp["proposed_digest"],
              report["results"]["proposed"]["digest"])
        check("comparison digest", report["digest"] == exp["comparison_digest"], report["digest"])
    else:
        check("replay completed", False, str(report.get("failure")))
    check("status", report.get("status") == exp["status"], f"{report.get('status')} (expected {exp['status']})")
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "status": report.get("status")}


def run_tests_against(repo: str, ref: str, tests_dir: str, subdir: str = "", adapter: str | None = None) -> dict:
    """Run exported pytest files against one scorer revision inside the isolated worker setup."""
    rev = resolve(repo, ref, subdir)
    tree = materialize(rev, adapter)
    with tempfile.TemporaryDirectory(prefix="steech-t-") as tmp:
        t = Path(tmp)
        shutil.copytree(tree, t / "scorer", ignore=shutil.ignore_patterns("__pycache__", ".git"))
        shutil.copytree(tests_dir, t / "tests")
        proc = run_isolated(
            [sys.executable, "-I", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--no-header", "-rN", "tests"],
            cwd=t, extra_env={"STEECH_SCORER_DIR": str(t / "scorer")},
        )
    out = proc.stdout.decode(errors="replace")
    return {"ref": ref, "commit": rev.commit, "short": rev.short, "subject": rev.subject,
            "passed": proc.returncode == 0, "exit_code": proc.returncode, "output": out[-6000:]}
