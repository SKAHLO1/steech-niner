"""Plain-language explanations built only from recorded evidence and replay results.

Nothing here reads scorer source. Every sentence cites numbers the replay produced.
"""
from __future__ import annotations

from .policy import classify


def _fmt(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def latency_trend(policy: dict, events: list[dict], steps: list[dict], klass: str) -> dict | None:
    """How reward varied with latency for one response class across the whole replay."""
    rew = {s["seq"]: s["rewards"] for s in steps}
    pts = sorted(
        (r["latency_ms"], rew.get(ev["seq"], {}).get(r["hotkey"], 0.0))
        for ev in events for r in ev["responses"] if classify(policy, ev, r) == klass
    )
    if not pts:
        return None
    rewarded = [p for p in pts if p[1] > 0]
    distinct = sorted({p[0] for p in pts})
    monotone = all(b[1] <= a[1] + 1e-12 for a, b in zip(pts, pts[1:])) and len(distinct) >= 2
    return {"class": klass, "count": len(pts), "rewarded": len(rewarded),
            "fastest": {"latency_ms": pts[0][0], "reward": pts[0][1]},
            "slowest": {"latency_ms": pts[-1][0], "reward": pts[-1][1]},
            "decreases_with_latency": monotone and pts[0][1] > pts[-1][1]}


def explain(run: dict, reduction: dict, events: list[dict], policy: dict | None) -> dict:
    b, p = run["base"]["short"], run["proposed"]["short"]
    pair = reduction["pair"]
    hi, lo = pair["higher"], pair["lower"]
    d = {hk: [r for r in reduction["decisive"] if r["hotkey"] == hk] for hk in (hi, lo)}
    lines = []
    for hk, uid in ((lo, pair["lower_uid"]), (hi, pair["higher_uid"])):
        rows = d[hk]
        if not rows:
            lines.append(f"UID {uid} was not queried in the reproducing case; its score moved only through the update rule.")
            continue
        cls = rows[0]["class"] or "recorded"
        lat = sorted({r["latency_ms"] for r in rows})
        lat_s = f"{lat[0]} ms" if len(lat) == 1 else f"{lat[0]}–{lat[-1]} ms"
        rb = sorted({round(r["reward_base"], 6) for r in rows})
        rp = sorted({round(r["reward_proposed"], 6) for r in rows})
        same = rb == rp
        rb_s = ", ".join(_fmt(x) for x in rb)
        rp_s = ", ".join(_fmt(x) for x in rp)
        verb = (f"earned {rb_s} per step under both revisions" if same
                else f"earned {rb_s} per step under {b} and {rp_s} under {p}")
        lines.append(f"UID {uid} returned {len(rows)} {cls} response{'s' if len(rows) != 1 else ''} ({lat_s}) and {verb}.")

    headline = f"UID {pair['lower_uid']} overtook UID {pair['higher_uid']}."
    trend = None
    if policy and run.get("steps"):
        lo_cls = d[lo][0]["class"] if d[lo] else None
        if lo_cls in ("empty", "invalid"):
            trend = latency_trend(policy, events, run["steps"]["proposed"], lo_cls)
            base_trend = latency_trend(policy, events, run["steps"]["base"], lo_cls)
            if trend and trend["rewarded"] and base_trend and not base_trend["rewarded"]:
                headline = f"Speed was rewarded even when the response was {lo_cls}." if trend["decreases_with_latency"] \
                    else f"{lo_cls.capitalize()} responses started earning reward."
                lines.append(
                    f"Across all {trend['count']} {lo_cls} responses in the replay, {p} rewarded {trend['rewarded']} "
                    f"(fastest {trend['fastest']['latency_ms']} ms → {_fmt(trend['fastest']['reward'])}, slowest "
                    f"{trend['slowest']['latency_ms']} ms → {_fmt(trend['slowest']['reward'])}); {b} rewarded none."
                )
    sc = reduction.get("scores")
    if sc:
        lines.append(
            f"Replaying only these {reduction['reduced']['steps']} of {reduction['original']['steps']} steps from the same "
            f"initial state: UID {pair['higher_uid']} {_fmt(sc['base'][hi]['score'])} vs UID {pair['lower_uid']} "
            f"{_fmt(sc['base'][lo]['score'])} under {b}; {_fmt(sc['proposed'][hi]['score'])} vs "
            f"{_fmt(sc['proposed'][lo]['score'])} under {p}."
        )
    return {"headline": headline, "lines": lines, "latency_trend": trend}
