"""Turn a policy failure plus its reproducing case into a readable pytest test and fixture."""
from __future__ import annotations

import io
import json
import zipfile

from .canonical import canon, digest
from .policy import classify
from .replay import Inputs

TEST_TEMPLATE = '''\
"""Regression test exported by Steech Niner.

Policy   : {title}
Evidence : run {run_id}, {reduced_steps} of {original_steps} recorded steps reproduce the
           reversal of UID {hi_uid} ({hi_class}) and UID {lo_uid} ({lo_class}).
Revisions: base {base} (expected: pass), proposed {proposed} (expected: fail).
Inputs   : dataset {dataset_hash}

Run it against any revision of the scorer:

    STEECH_SCORER_DIR=/path/to/scorer pytest {test_name}

or drop this file and its fixture into the scorer repository's tests/ folder.
"""
import importlib
import json
import os
import pathlib
import sys

FIXTURE = json.loads(pathlib.Path(__file__).with_name("{fixture_name}").read_text(encoding="utf-8"))


def _scorer():
    root = os.environ.get("STEECH_SCORER_DIR")
    if not root:
        here = pathlib.Path(__file__).resolve()
        root = next((str(p) for p in here.parents if (p / "steech.json").exists()), None)
    assert root, "set STEECH_SCORER_DIR to the scorer checkout (the folder holding steech.json)"
    manifest = json.loads((pathlib.Path(root) / "steech.json").read_text(encoding="utf-8"))
    if root not in sys.path:
        sys.path.insert(0, root)

    def load(spec):
        module, name = spec.split(":")
        return getattr(importlib.import_module(module), name)

    rank = load(manifest["rank"]) if manifest.get("rank") else None
    return load(manifest["entry"]), rank


def _replay(events):
    replay, rank = _scorer()
    result = replay(events=events, initial_state=FIXTURE["initial_state"], config=FIXTURE["config"],
                    seed=FIXTURE["seed"], metagraph=FIXTURE["metagraph"])
    ranking = rank(result["scores"], FIXTURE["metagraph"]) if rank else sorted(
        result["scores"], key=lambda h: (-result["scores"][h], FIXTURE["metagraph"][h]))
    return result, list(ranking)


def response_class(query, output):
    """Oracle: {oracle_doc}"""
    if output is None or output == "":
        return "empty"
    return "valid" if output == query * 2 else "invalid"


def _check_policy(events, rewards):
    """Every {higher} response must earn strictly more than every {lower} response on the same step."""
    uid = FIXTURE["metagraph"]
    checked = 0
    for event in events:
        query = event["task"]["query"]
        higher = [r for r in event["responses"] if response_class(query, r["output"]) == "{higher}"]
        lower = [r for r in event["responses"] if response_class(query, r["output"]) == "{lower}"]
        for h in higher:
            for l in lower:
                checked += 1
                rh, rl = rewards[event["seq"]][h["hotkey"]], rewards[event["seq"]][l["hotkey"]]
                assert rh > rl, (
                    f"step {{event['seq']}}: {higher} UID {{uid[h['hotkey']]}} ({{h['latency_ms']}} ms) earned {{rh:.3f}}, "
                    f"{lower} UID {{uid[l['hotkey']]}} ({{l['latency_ms']}} ms) earned {{rl:.3f}}"
                )
    return checked


def test_{policy_fn}():
    """{title}"""
    uid = FIXTURE["metagraph"]
    case = FIXTURE["reproducing_case"]
    result, ranking = _replay(case["events"])
    checked = _check_policy(case["events"], {{s["seq"]: s["rewards"] for s in result["steps"]}})
    # When the reproducing case holds no {higher}/{lower} pair, the fixture carries the first
    # recorded step on which the proposed revision violated the policy, replayed on its own.
    evidence = FIXTURE.get("policy_evidence")
    if evidence:
        ev_result, _ = _replay(evidence["events"])
        checked += _check_policy(evidence["events"], {{s["seq"]: s["rewards"] for s in ev_result["steps"]}})
    assert checked, "fixture contains no {higher}/{lower} pair to check"
    pair = FIXTURE["pair"]
    if pair["policy_relevant"]:
        assert ranking.index(pair["{higher}"]) < ranking.index(pair["{lower}"]), (
            f"after replaying the reproducing case, {lower} UID {{uid[pair['{lower}']]}} ranks above "
            f"{higher} UID {{uid[pair['{higher}']]}}"
        )


def test_speed_still_separates_equally_valid_responses():
    """Guard against a fix that simply removes the speed bonus."""
    control = FIXTURE.get("control")
    if not control:
        return
    result, _ = _replay([control["event"]])
    rewards = result["steps"][0]["rewards"]
    fast, slow = control["faster"], control["slower"]
    assert rewards[fast] > rewards[slow], (
        f"two valid responses ({{control['faster_ms']}} ms vs {{control['slower_ms']}} ms) earned "
        f"{{rewards[fast]:.3f}} and {{rewards[slow]:.3f}}"
    )
'''


def _control_event(inputs: Inputs, policy: dict) -> dict | None:
    """Earliest recorded step with two valid responses and the widest latency gap."""
    best = None
    for ev in inputs.events:
        valid = [r for r in ev["responses"] if classify(policy, ev, r) == "valid"]
        if len(valid) < 2:
            continue
        valid.sort(key=lambda r: r["latency_ms"])
        gap = valid[-1]["latency_ms"] - valid[0]["latency_ms"]
        if gap > 0 and (best is None or gap > best[0]):
            best = (gap, ev, valid[0], valid[-1])
    if not best:
        return None
    _, ev, fast, slow = best
    return {
        "event": {**ev, "responses": [fast, slow]},
        "faster": fast["hotkey"], "slower": slow["hotkey"],
        "faster_ms": fast["latency_ms"], "slower_ms": slow["latency_ms"],
        "note": f"Recorded step {ev['seq']}: two valid responses from the original dataset.",
    }


def _policy_evidence(run: dict, reduction: dict, inputs: Inputs, policy: dict) -> dict | None:
    """If the reproducing case has no higher/lower pair, attach the first recorded violation step."""
    for ev in reduction["events"]:
        classes = {classify(policy, ev, r) for r in ev["responses"]}
        if policy["higher"] in classes and policy["lower"] in classes:
            return None
    violations = ((run.get("policy") or {}).get("proposed") or {}).get("violations") or []
    if not violations:
        return None
    v = violations[0]
    ev = next(e for e in inputs.events if e["seq"] == v["seq"])
    keep = {v["higher"]["hotkey"], v["lower"]["hotkey"]}
    return {
        "note": (f"The reproducing case holds no {policy['higher']}/{policy['lower']} pair, so this is the first "
                 f"recorded step (seq {v['seq']}) on which {run['proposed']['short']} violated the policy."),
        "events": [{**ev, "responses": [r for r in ev["responses"] if r["hotkey"] in keep]}],
    }


def build_export(run: dict, reduction: dict, inputs: Inputs, policy: dict) -> dict[str, str]:
    pair = reduction["pair"]
    hi_cls = next((r["class"] for r in reduction["decisive"] if r["hotkey"] == pair["higher"]), None)
    lo_cls = next((r["class"] for r in reduction["decisive"] if r["hotkey"] == pair["lower"]), None)
    relevant = hi_cls == policy["higher"] and lo_cls == policy["lower"]
    stem = f"test_{policy['id'].replace('-', '_')}_uid{pair['higher_uid']}_uid{pair['lower_uid']}"
    fixture_name = f"{stem}.fixture.json"
    fixture = {
        "format": "steech.fixture/v1",
        "policy": policy,
        "run_id": run["id"],
        "base": run["base"]["commit"], "proposed": run["proposed"]["commit"],
        "pair": {policy["higher"] if relevant else "higher": pair["higher"],
                 policy["lower"] if relevant else "lower": pair["lower"],
                 "policy_relevant": relevant},
        "metagraph": inputs.metagraph,
        "initial_state": inputs.initial_state,
        "config": inputs.config,
        "seed": inputs.seed,
        "reproducing_case": {
            "kept_seqs": reduction["kept_seqs"],
            "original_steps": reduction["original"]["steps"],
            "events": reduction["events"],
        },
        "control": _control_event(inputs, policy),
        "policy_evidence": _policy_evidence(run, reduction, inputs, policy),
        "input_hashes": inputs.hashes(),
    }
    fixture["digest"] = digest({k: v for k, v in fixture.items() if k != "digest"})
    test = TEST_TEMPLATE.format(
        title=policy["title"], run_id=run["id"], reduced_steps=reduction["reduced"]["steps"],
        original_steps=reduction["original"]["steps"], hi_uid=pair["higher_uid"], lo_uid=pair["lower_uid"],
        hi_class=hi_cls, lo_class=lo_cls, base=run["base"]["short"], proposed=run["proposed"]["short"],
        dataset_hash=inputs.hashes()["dataset"], test_name=f"{stem}.py", fixture_name=fixture_name,
        oracle_doc="doubling task from opentensor/bittensor-subnet-template: valid iff output == query * 2.",
        policy_fn=policy["id"].replace("-", "_"), higher=policy["higher"], lower=policy["lower"],
    )
    return {f"{stem}.py": test, fixture_name: json.dumps(fixture, indent=2) + "\n"}


def to_zip(files: dict[str, str], folder: str = "tests/steech") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in sorted(files.items()):
            info = zipfile.ZipInfo(f"{folder}/{name}", date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, text)
    return buf.getvalue()


__all__ = ["build_export", "to_zip", "canon"]
