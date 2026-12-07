"""Concise Markdown summary for pull requests."""
from __future__ import annotations

STATUS = {
    "policy_failed": "❌ Policy failed",
    "rank_changed": "ℹ️ Rank changed (informational)",
    "no_rank_change": "✅ No rank change",
    "replay_failed": "⚠️ Replay failed",
    "non_reproducible": "⚠️ Non-reproducible baseline",
}


def markdown_summary(r: dict) -> str:
    out = [f"### Steech Niner · {STATUS.get(r['status'], r['status'])}", ""]
    if r.get("base"):
        out.append(f"Base `{r['base']['short']}` → proposed `{r['proposed']['short']}` · "
                   f"{r['inputs']['steps']} recorded steps, {r['inputs']['responses']} responses · "
                   f"dataset `{r['inputs']['hashes']['dataset'][:19]}…`")
        out.append("")
    if r["status"] == "replay_failed":
        msg = r["failure"]["message"].strip().splitlines()
        out += [f"Replay failed at **{r['failure']['stage']}**:", "", "```", *msg[-6:], "```"]
        return "\n".join(out)
    if r["status"] == "non_reproducible":
        d = r["reproducibility"]["first_discrepancy"]
        out += ["The base revision produced different outputs on two identical replays, so no comparison was made.",
                "", f"First discrepancy: `{d}`"]
        return "\n".join(out)
    pol = r.get("policy")
    if pol:
        out.append(f"**Policy** {pol['title']} → **{pol['status']}** "
                   f"({pol['proposed']['violation_count']} of {pol['proposed']['pairs_checked']} pairs violated)")
        for v in pol["proposed"]["violations"][:3]:
            out.append(f"- step {v['seq']}: {v['higher']['class']} UID {v['higher']['uid']} "
                       f"({v['higher']['latency_ms']} ms) earned {v['higher']['reward']:.3f}; "
                       f"{v['lower']['class']} UID {v['lower']['uid']} ({v['lower']['latency_ms']} ms) earned "
                       f"{v['lower']['reward']:.3f}")
        out.append("")
    moved = [m for m in r["miners"] if m["affected"]]
    if moved:
        out += ["| Miner | Hotkey | Base score | Proposed score | Base weight | Proposed weight | Rank |",
                "|---|---|---:|---:|---:|---:|---|"]
        for m in moved:
            arrow = f"{m['base']['rank']} → {m['proposed']['rank']}"
            out.append(f"| UID {m['uid']} | `{m['hotkey'][:10]}…` | {m['base']['score']:.4f} | "
                       f"{m['proposed']['score']:.4f} | {m['base']['weight']:.4f} | {m['proposed']['weight']:.4f} | {arrow} |")
    else:
        out.append("No miner changed rank.")
    out += ["", f"_{r['scope']}_"]
    return "\n".join(out)
