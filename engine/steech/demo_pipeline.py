"""`steech demo run`: produce every artifact the web app shows, using only the CLI's own functions."""
from __future__ import annotations

import shutil
from pathlib import Path

from . import demo
from .bundle import make_bundle, run_tests_against, verify_bundle
from .canonical import load_json, write_json
from .compare import CompareSpec, compare
from .explain import explain
from .export import build_export, to_zip
from .policy import classify, load_policy
from .reduce import reduce_reversal
from .replay import Inputs, Scorer

UPSTREAM = "https://github.com/opentensor/bittensor-subnet-template"
UPSTREAM_BASE = "7ca1a6f"      # parent of the last change to update_scores
UPSTREAM_PROPOSED = "539b77c30d60dea236ab1c48a3bde7f495caf516"  # pinned HEAD (archived)


def _rel(p: Path) -> str:
    try:
        return p.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return str(p)


def reduction_name(run_id: str, hi_uid: int, lo_uid: int) -> str:
    return f"{run_id}__uid{hi_uid}__uid{lo_uid}.json"


def rerun_case(repo: str, refs: dict[str, str], inputs: Inputs, red: dict, policy: dict) -> dict:
    """Replay the reproducing case and a control step on several revisions; report per-response rewards."""
    from .export import _control_event

    control = _control_event(inputs, policy)
    rows = {}
    for label, ref in refs.items():
        sc = Scorer.open(repo, ref)
        _, (case, ctrl) = sc.run(inputs, [red["events"], [control["event"]]])
        rows[label] = {"commit": sc.rev.commit, "short": sc.rev.short, "subject": sc.rev.subject,
                       "case": case, "control": ctrl}
    decisive = []
    for ev in red["events"]:
        for r in ev["responses"]:
            decisive.append({
                "seq": ev["seq"], "uid": inputs.metagraph[r["hotkey"]], "hotkey": r["hotkey"],
                "class": classify(policy, ev, r), "latency_ms": r["latency_ms"],
                "rewards": {k: next(s["rewards"][r["hotkey"]] for s in v["case"]["steps"] if s["seq"] == ev["seq"])
                            for k, v in rows.items()},
            })
    pair = red["pair"]
    return {
        "source_run": red["run_id"],
        "revisions": {k: {kk: v[kk] for kk in ("commit", "short", "subject")} for k, v in rows.items()},
        "decisive": decisive,
        "pair_rank": {k: {"higher_first": v["case"]["ranking"].index(pair["higher"]) < v["case"]["ranking"].index(pair["lower"])}
                      for k, v in rows.items()},
        "control": {
            "seq": control["event"]["seq"], "note": control["note"],
            "faster": {"uid": inputs.metagraph[control["faster"]], "latency_ms": control["faster_ms"]},
            "slower": {"uid": inputs.metagraph[control["slower"]], "latency_ms": control["slower_ms"]},
            "rewards": {k: {"faster": v["control"]["steps"][0]["rewards"][control["faster"]],
                            "slower": v["control"]["steps"][0]["rewards"][control["slower"]]}
                        for k, v in rows.items()},
        },
    }


def run(repo_dir: Path, web_data: Path) -> int:
    commits = demo.setup(repo_dir)
    repo = _rel(repo_dir)
    d = demo.DEMO_DIR
    inv = {"repo": repo, "subdir": "", "adapter": None, "dataset": _rel(d / "dataset.json"),
           "state": _rel(d / "initial_state.json"), "config": _rel(d / "config.json"), "seed": 7,
           "policy": _rel(d / "policy.json")}
    inputs = Inputs.load(inv["dataset"], inv["state"], inv["config"], inv["seed"])
    policy = load_policy(inv["policy"])
    for sub in ("runs", "reductions", "exports", "bundles"):
        shutil.rmtree(web_data / sub, ignore_errors=True)
        (web_data / sub).mkdir(parents=True)

    def do(run_id, label, base, proposed, story, **kw):
        spec = CompareSpec(kw.get("repo", repo), base, proposed, "", kw.get("adapter"), run_id, label, policy)
        rep = compare(spec, inputs)
        rep["invocation"] = {**inv, **{k: v for k, v in kw.items() if k in ("repo", "adapter")}}
        rep["story"] = story
        print(f"{run_id}: {rep['status']}  ({label})")
        return rep

    runs = []
    r1 = do("run-001", "Seeded regression: speed bonus before validity", "main", "example/seeded-regression",
            "Labeled demo: the proposed revision refactors the reward and accidentally awards the speed bonus "
            "before checking validity.")
    rev = r1["reversals"][0]
    base_s = Scorer.open(repo, r1["base"]["commit"])
    prop_s = Scorer.open(repo, r1["proposed"]["commit"])
    red = reduce_reversal(base_s, prop_s, inputs, rev["higher"], rev["lower"], policy)
    red["run_id"] = "run-001"
    red["explanation"] = explain(r1, red, inputs.events, policy)
    write_json(web_data / "reductions" / reduction_name("run-001", rev["higher_uid"], rev["lower_uid"]), red)
    print(f"  reduced {red['original']['steps']} -> {red['reduced']['steps']} steps; {red['minimality']['claim']}")

    files = build_export(r1, red, inputs, policy)
    export_dir = d / "exported-tests"
    shutil.rmtree(export_dir, ignore_errors=True)
    export_dir.mkdir(parents=True)
    for name, text in files.items():
        (export_dir / name).write_text(text, encoding="utf-8", newline="\n")
    zname = reduction_name("run-001", rev["higher_uid"], rev["lower_uid"]).replace(".json", ".zip")
    shutil.rmtree(web_data / "matrices", ignore_errors=True)
    (web_data / "exports" / zname).write_bytes(to_zip(files))
    matrix = []
    for ref, expect in (("main", "pass"), ("example/seeded-regression", "fail"), ("example/fix", "pass")):
        res = run_tests_against(repo, ref, str(export_dir))
        res["expected"] = expect
        matrix.append(res)
        print(f"  exported test on {res['short']} {ref}: {'pass' if res['passed'] else 'fail'} (expected {expect})")
    r1["fix_ref"] = "example/fix"
    r1["test_matrix"] = {"tests": sorted(files), "results": matrix,
                         "as_expected": all((m["passed"]) == (m["expected"] == "pass") for m in matrix)}

    bundle = make_bundle(r1, inputs, CompareSpec(repo, r1["base"]["commit"], r1["proposed"]["commit"],
                                                 "", None, "run-001", r1["label"], policy))
    write_json(web_data / "bundles" / "run-001.bundle.json", bundle)
    ver = verify_bundle(bundle)
    r1["bundle"] = {"path": "bundles/run-001.bundle.json", "digest": bundle["bundle_digest"],
                    "verified": ver["ok"], "checks": ver["checks"],
                    "command": f"steech verify web/data/bundles/run-001.bundle.json"}
    print(f"  bundle verified: {ver['ok']}")
    runs.append(r1)

    r2 = do("run-002", "Fix: validity checked before speed bonus", "main", "example/fix",
            "Labeled demo: the fix restores the validity gate. The same evidence from run-001 is replayed again.")
    r2["evidence_rerun"] = rerun_case(repo, {"base": "main", "regressed": "example/seeded-regression",
                                             "fix": "example/fix"}, inputs, red, policy)
    runs.append(r2)
    runs.append(do("run-003", "Docs-only change", "main", "example/docs-only",
                   "Labeled demo fixture: a docstring edit. Expected: no rank change."))
    runs.append(do("run-004", "Renamed configuration key", "main", "example/broken",
                   "Labeled demo fixture: the proposed revision reads a config key that does not exist."))
    runs.append(do("run-005", "Tie-break jitter", "example/nondeterministic", "main",
                   "Labeled demo fixture: the base revision adds unseeded jitter, so two identical replays differ."))
    try:
        runs.append(do("run-006", "Upstream template: last update_scores change", UPSTREAM_BASE, UPSTREAM_PROPOSED,
                       "Real upstream code: opentensor/bittensor-subnet-template, replayed through the adapter on the "
                       "same recorded workload.", repo=UPSTREAM, adapter=_rel(Path("adapters/opentensor-template"))))
    except Exception as e:  # network may be unavailable; the demo stays usable
        print(f"run-006 skipped: {e}")

    index = []
    for r in runs:
        write_json(web_data / "runs" / f"{r['id']}.json", r)
        index.append({"id": r["id"], "label": r["label"], "status": r["status"],
                      "base": (r.get("base") or {}).get("short"), "proposed": (r.get("proposed") or {}).get("short"),
                      "integration": (r.get("integration") or {}).get("kind")})
    write_json(web_data / "runs" / "index.json", {"runs": index, "demo_commits": commits})
    ok = r1["status"] == "policy_failed" and r1["test_matrix"]["as_expected"] and ver["ok"]
    print("DEMO OK" if ok else "DEMO CHECK FAILED")
    return 0 if ok else 1


__all__ = ["run", "load_json"]
