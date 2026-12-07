"""Reward policies. A policy violation fails the check; a rank change alone does not.

The response class (valid / invalid / empty) comes from an oracle that is part of
the policy, never from the scorer under review.
"""
from __future__ import annotations

from .canonical import load_json


def _doubling(query, output) -> str:
    # Validity rule of the doubling task in opentensor/bittensor-subnet-template
    # (template/validator/reward.py): a response is correct iff it equals query * 2.
    if output is None or output == "":
        return "empty"
    return "valid" if output == query * 2 else "invalid"


ORACLES = {"doubling": _doubling}


def load_policy(path: str) -> dict:
    p = load_json(path)
    for key in ("id", "title", "oracle", "higher", "lower", "measure"):
        if key not in p:
            raise ValueError(f"policy {path} is missing '{key}'")
    if p["oracle"] not in ORACLES:
        raise ValueError(f"unknown oracle {p['oracle']!r}; available: {sorted(ORACLES)}")
    if p["measure"] != "step_reward":
        raise ValueError("only measure 'step_reward' is implemented")
    return p


def classify(policy: dict, event: dict, response: dict) -> str:
    return ORACLES[policy["oracle"]](event["task"]["query"], response["output"])


def evaluate(policy: dict, events: list[dict], result: dict, metagraph: dict[str, int]) -> dict:
    """Check every step: each `higher`-class response must earn strictly more than each `lower`-class one."""
    by_seq = {s["seq"]: s["rewards"] for s in result["steps"]}
    violations, checked = [], 0
    for ev in events:
        if policy.get("task_kind") and ev["task"]["kind"] != policy["task_kind"]:
            continue
        rewards = by_seq.get(ev["seq"], {})
        hi = [r for r in ev["responses"] if classify(policy, ev, r) == policy["higher"]]
        lo = [r for r in ev["responses"] if classify(policy, ev, r) == policy["lower"]]
        for h in hi:
            for lo_r in lo:
                checked += 1
                rh, rl = rewards.get(h["hotkey"], 0.0), rewards.get(lo_r["hotkey"], 0.0)
                if not rh > rl:
                    violations.append({
                        "seq": ev["seq"],
                        "query": ev["task"]["query"],
                        "higher": {"hotkey": h["hotkey"], "uid": metagraph[h["hotkey"]], "class": policy["higher"],
                                   "output": h["output"], "latency_ms": h["latency_ms"], "reward": rh},
                        "lower": {"hotkey": lo_r["hotkey"], "uid": metagraph[lo_r["hotkey"]], "class": policy["lower"],
                                  "output": lo_r["output"], "latency_ms": lo_r["latency_ms"], "reward": rl},
                    })
    return {"passed": not violations, "pairs_checked": checked, "violation_count": len(violations),
            "violations": violations[:50]}
