"""Find a small set of recorded work that reproduces one rank reversal.

Phase 1 runs delta debugging (Zeller's ddmin) over recorded validator steps. Steps
keep their original order and every candidate replays from the same initial state,
so history-dependent scorers (moving averages) see a faithful prefix of events.
Phase 2 drops responses from miners outside the selected pair within the kept steps.
Phase 3 replays the final case again in fresh workers and checks 1-minimality:
removing any single kept step must break the reversal. Only then is minimality claimed,
and only in that 1-minimal sense (not the globally smallest case).
"""
from __future__ import annotations

from .policy import classify
from .replay import Inputs, Scorer


class Predicate:
    def __init__(self, base: Scorer, prop: Scorer, inputs: Inputs, higher: str, lower: str):
        self.base, self.prop, self.inputs = base, prop, inputs
        self.higher, self.lower = higher, lower
        self.cache: dict[tuple, bool] = {}
        self.calls = 0

    def holds(self, rb: dict, rp: dict) -> bool:
        if not (rb["ok"] and rp["ok"]):
            return False
        ib, ip = rb["ranking"].index, rp["ranking"].index
        return ib(self.higher) < ib(self.lower) and ip(self.higher) > ip(self.lower)

    def batch(self, keys: list[tuple], build, ns: str = "steps") -> list[bool]:
        keys = [(ns, k) for k in keys]
        todo = [k for k in dict.fromkeys(keys) if k not in self.cache]
        if todo:
            subsets = [build(k[1]) for k in todo]
            _, rbs = self.base.run(self.inputs, subsets)
            _, rps = self.prop.run(self.inputs, subsets)
            self.calls += 1
            for k, rb, rp in zip(todo, rbs, rps):
                self.cache[k] = self.holds(rb, rp)
        return [self.cache[k] for k in keys]


def ddmin(items: list, test) -> list:
    """Return a 1-minimal sublist of `items` (order preserved) for which test([...]) holds."""
    c, n = list(items), 2
    while len(c) >= 2:
        size = len(c) / n
        chunks = [c[round(i * size):round((i + 1) * size)] for i in range(n)]
        chunks = [ch for ch in chunks if ch]
        comps = [[x for x in c if x not in set(ch)] for ch in chunks] if n > 2 else []
        results = test(chunks + comps)
        hit = next((i for i, ok in enumerate(results) if ok), None)
        if hit is not None and hit < len(chunks):
            c, n = chunks[hit], 2
        elif hit is not None:
            c, n = comps[hit - len(chunks)], max(n - 1, 2)
        elif n >= len(c):
            break
        else:
            n = min(n * 2, len(c))
    return c


def reduce_reversal(base: Scorer, prop: Scorer, inputs: Inputs, higher: str, lower: str,
                    policy: dict | None = None) -> dict:
    events = inputs.events
    pair = {higher, lower}
    pred = Predicate(base, prop, inputs, higher, lower)

    def build_steps(key: tuple) -> list[dict]:
        return [events[i] for i in key]

    # Sanity: the full workload must show the reversal, and an empty one must not.
    full, empty = pred.batch([tuple(range(len(events))), ()], build_steps)
    if not full:
        return {"status": "not_reproduced", "message": "The selected pair does not reverse on the full workload."}
    if empty:
        return {"status": "no_evidence_needed",
                "message": "The order flips with no recorded work at all: the change is in ranking or initial state handling."}

    # Phase 1: steps.
    kept = ddmin(list(range(len(events))), lambda cands: pred.batch([tuple(c) for c in cands], build_steps))

    # Phase 2: responses from other miners inside the kept steps.
    others = [(i, r["hotkey"]) for i in kept for r in events[i]["responses"] if r["hotkey"] not in pair]

    def build_resp(key: tuple) -> list[dict]:
        allowed = set(key)
        return [{**events[i], "responses": [r for r in events[i]["responses"]
                                            if r["hotkey"] in pair or (i, r["hotkey"]) in allowed]}
                for i in kept]

    if others:
        (none_needed,) = pred.batch([()], build_resp, "responses")
        kept_others = [] if none_needed else ddmin(
            others, lambda cands: pred.batch([tuple(c) for c in cands], build_resp, "responses"))
    else:
        kept_others = []
    final_events = build_resp(tuple(kept_others))

    # Phase 3: verify the final case in fresh workers, then test 1-minimality over steps.
    _, (rb,) = base.run(inputs, [final_events])
    _, (rp,) = prop.run(inputs, [final_events])
    verified = pred.holds(rb, rp)
    drop_one = []
    for j in range(len(final_events)):
        drop_one.append(final_events[:j] + final_events[j + 1:])
    _, rbs = base.run(inputs, drop_one)
    _, rps = prop.run(inputs, drop_one)
    one_minimal = all(not pred.holds(b, p) for b, p in zip(rbs, rps))

    mg = inputs.metagraph
    rew_b = {s["seq"]: s["rewards"] for s in rb.get("steps", [])}
    rew_p = {s["seq"]: s["rewards"] for s in rp.get("steps", [])}
    decisive, context = [], []
    for ev in final_events:
        for r in ev["responses"]:
            row = {
                "seq": ev["seq"], "query": ev["task"]["query"], "hotkey": r["hotkey"], "uid": mg[r["hotkey"]],
                "output": r["output"], "latency_ms": r["latency_ms"],
                "class": classify(policy, ev, r) if policy else None,
                "reward_base": rew_b.get(ev["seq"], {}).get(r["hotkey"]),
                "reward_proposed": rew_p.get(ev["seq"], {}).get(r["hotkey"]),
            }
            (decisive if r["hotkey"] in pair else context).append(row)

    def pair_view(res: dict) -> dict:
        rk = res["ranking"]
        return {hk: {"uid": mg[hk], "score": res["scores"][hk], "rank_in_pair": 1 + [h for h in rk if h in pair].index(hk)}
                for hk in (higher, lower)}

    return {
        "format": "steech.reduction/v1",
        "status": "reproduced" if verified else "unverified",
        "pair": {"higher": higher, "lower": lower, "higher_uid": mg[higher], "lower_uid": mg[lower]},
        "base": base.rev.to_json(), "proposed": prop.rev.to_json(),
        "original": {"steps": len(events), "responses": sum(len(e["responses"]) for e in events)},
        "reduced": {"steps": len(final_events), "responses": sum(len(e["responses"]) for e in final_events)},
        "kept_seqs": [e["seq"] for e in final_events],
        "events": final_events,
        "decisive": decisive,
        "context": context,
        "scores": {"base": pair_view(rb), "proposed": pair_view(rp)} if verified else None,
        "verified": verified,
        "minimality": {
            "one_minimal_over_steps": one_minimal,
            "claim": ("1-minimal over recorded steps: removing any single kept step breaks the reversal. "
                      "Not proven globally smallest.") if one_minimal and verified else None,
        },
        "replays": base.replays + prop.replays,
        "method": "ddmin over steps (order and initial state preserved), then over other miners' responses; "
                  "final case re-verified in fresh workers",
    }
