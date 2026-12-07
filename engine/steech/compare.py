"""Compare two scorer revisions on identical recorded work."""
from __future__ import annotations

import itertools
from dataclasses import dataclass

from . import __version__
from .canonical import digest
from .policy import classify, evaluate
from .replay import Inputs, Scorer, WorkerError, first_discrepancy, result_digest
from .revisions import RevisionError, diff
from .sandbox import isolation_report

SCOPE = ("One validator's replayed output: scores and pre-chain normalized weights for a single "
         "validator on the recorded workload. Network-wide emissions also depend on other validators' "
         "weights, stake and Yuma consensus, which this replay does not include.")


@dataclass
class CompareSpec:
    repo: str
    base: str
    proposed: str
    subdir: str = ""
    adapter: str | None = None
    run_id: str = "run"
    label: str = ""
    policy: dict | None = None


def _miner_rows(inputs: Inputs, rb: dict, rp: dict) -> list[dict]:
    mg = inputs.metagraph
    rank_b = {h: i + 1 for i, h in enumerate(rb["ranking"])}
    rank_p = {h: i + 1 for i, h in enumerate(rp["ranking"])}
    rows = []
    for hk in rp["ranking"]:
        rows.append({
            "hotkey": hk,
            "uid": mg[hk],
            "base": {"score": rb["scores"][hk], "weight": rb["weights"].get(hk), "rank": rank_b[hk]},
            "proposed": {"score": rp["scores"][hk], "weight": rp["weights"].get(hk), "rank": rank_p[hk]},
            "rank_delta": rank_b[hk] - rank_p[hk],
            "affected": rank_b[hk] != rank_p[hk],
        })
    return rows


def reversals(rb: dict, rp: dict, inputs: Inputs, policy: dict | None) -> list[dict]:
    """Every pair whose relative order flipped. `higher` is the miner ranked higher under base."""
    rank_b = {h: i for i, h in enumerate(rb["ranking"])}
    rank_p = {h: i for i, h in enumerate(rp["ranking"])}
    classes = _dominant_classes(inputs, policy) if policy else {}
    out = []
    for a, b in itertools.combinations(rb["ranking"], 2):  # a above b in base
        if rank_p[a] > rank_p[b]:
            ca, cb = classes.get(a), classes.get(b)
            out.append({
                "higher": a, "lower": b,
                "higher_uid": inputs.metagraph[a], "lower_uid": inputs.metagraph[b],
                "higher_class": ca, "lower_class": cb,
                "policy_relevant": bool(policy) and ca == policy["higher"] and cb == policy["lower"],
                # how far the lower miner ended up above the higher one under the proposed revision
                "rank_span": rank_p[a] - rank_p[b],
            })
    out.sort(key=lambda r: (not r["policy_relevant"], -r["rank_span"], r["higher_uid"], r["lower_uid"]))
    return out


def _dominant_classes(inputs: Inputs, policy: dict) -> dict[str, str]:
    counts: dict[str, dict[str, int]] = {}
    for ev in inputs.events:
        for r in ev["responses"]:
            c = classify(policy, ev, r)
            counts.setdefault(r["hotkey"], {}).setdefault(c, 0)
            counts[r["hotkey"]][c] += 1
    return {hk: max(c.items(), key=lambda kv: (kv[1], kv[0]))[0] for hk, c in counts.items()}


def compare(spec: CompareSpec, inputs: Inputs) -> dict:
    report: dict = {
        "format": "steech.run/v1",
        "engine": f"steech {__version__}",
        "id": spec.run_id,
        "label": spec.label,
        "scope": SCOPE,
        "inputs": {"hashes": inputs.hashes(), **inputs.summary()},
        "config": inputs.config,
        "isolation": isolation_report(),
        "policy_spec": spec.policy,
    }
    try:
        base = Scorer.open(spec.repo, spec.base, spec.subdir, spec.adapter)
        prop = Scorer.open(spec.repo, spec.proposed, spec.subdir, spec.adapter)
    except RevisionError as e:
        report.update(status="replay_failed", failure={"stage": "resolve revisions", "message": str(e)})
        return report
    report["base"], report["proposed"] = base.rev.to_json(), prop.rev.to_json()
    report["integration"] = prop.manifest.get("integration") or base.manifest.get("integration")
    try:
        report["diff"] = diff(spec.repo, base.rev.commit, prop.rev.commit, spec.subdir)
    except RevisionError:
        report["diff"] = None

    # 1. Baseline twice: the comparison is meaningless if the base is not deterministic.
    try:
        env_b, rb1 = base.run_full(inputs)
        _, rb2 = base.run_full(inputs)
    except WorkerError as e:
        report.update(status="replay_failed", failure={"stage": f"base {base.rev.short}", "message": str(e)})
        return report
    report["environment"] = env_b
    for r, stage in ((rb1, "base run 1"), (rb2, "base run 2")):
        if not r["ok"]:
            report.update(status="replay_failed", failure={"stage": f"{stage} ({base.rev.short})", "message": r["error"]})
            return report
    d1, d2 = result_digest(rb1), result_digest(rb2)
    disc = first_discrepancy(rb1, rb2, inputs.metagraph)
    report["reproducibility"] = {"baseline_runs": 2, "digests": [d1, d2], "identical": d1 == d2,
                                 "first_discrepancy": disc}
    if d1 != d2:
        report.update(status="non_reproducible")
        return report

    # 2. Proposed revision on the identical inputs.
    try:
        env_p, rp = prop.run_full(inputs)
    except WorkerError as e:
        report.update(status="replay_failed", failure={"stage": f"proposed {prop.rev.short}", "message": str(e)})
        return report
    if not rp["ok"]:
        report.update(status="replay_failed", failure={"stage": f"proposed {prop.rev.short}", "message": rp["error"]})
        return report
    if env_p != env_b:
        report["environment_drift"] = {"base": env_b, "proposed": env_p}

    report["results"] = {
        "base": {"digest": d1, "ranking": rb1["ranking"], "rank_rule": rb1["rank_rule"]},
        "proposed": {"digest": result_digest(rp), "ranking": rp["ranking"], "rank_rule": rp["rank_rule"]},
    }
    report["steps"] = {"base": rb1["steps"], "proposed": rp["steps"]}
    report["miners"] = _miner_rows(inputs, rb1, rp)
    report["reversals"] = reversals(rb1, rp, inputs, spec.policy)
    if spec.policy:
        pb = evaluate(spec.policy, inputs.events, rb1, inputs.metagraph)
        pp = evaluate(spec.policy, inputs.events, rp, inputs.metagraph)
        report["policy"] = {
            "id": spec.policy["id"], "title": spec.policy["title"],
            "base": pb, "proposed": pp,
            # Fails only when the proposed revision violates it. Pre-existing violations are reported, not blamed.
            "status": "failed" if not pp["passed"] else "passed",
            "preexisting": not pb["passed"],
        }
    changed = any(m["affected"] for m in report["miners"])
    if spec.policy and not report["policy"]["proposed"]["passed"]:
        status = "policy_failed"
    elif changed:
        status = "rank_changed"
    else:
        status = "no_rank_change"
    report["status"] = status
    report["digest"] = digest({"base": d1, "proposed": result_digest(rp), "inputs": inputs.hashes(),
                               "base_commit": base.rev.commit, "proposed_commit": prop.rev.commit})
    return report


def exit_code(report: dict) -> int:
    return {"policy_failed": 1, "replay_failed": 2, "non_reproducible": 3}.get(report["status"], 0)
