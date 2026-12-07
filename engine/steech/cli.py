"""steech: one CLI for the web app, local development and the GitHub Action."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .canonical import digest, load_json, write_json
from .compare import CompareSpec, compare, exit_code
from .replay import Inputs, Scorer, first_discrepancy, result_digest


def _inputs(a) -> Inputs:
    return Inputs.load(a.dataset, a.state, a.config, a.seed)


def _add_inputs(p):
    p.add_argument("--dataset", required=True, help="replay dataset (steech.replay/v1 JSON)")
    p.add_argument("--state", required=True, help="initial scoring state JSON")
    p.add_argument("--config", required=True, help="scorer configuration JSON")
    p.add_argument("--seed", type=int, required=True)


def _add_scorer(p):
    p.add_argument("--repo", required=True, help="scorer git repository (path or URL)")
    p.add_argument("--subdir", default="", help="scorer directory inside the repository")
    p.add_argument("--adapter", default=None, help="adapter folder overlaid on each revision (see adapters/)")


def _invocation(a) -> dict:
    return {k: getattr(a, k) for k in ("repo", "subdir", "adapter", "dataset", "state", "config", "seed", "policy")
            if hasattr(a, k)}


def _spec_from_run(run: dict) -> tuple[dict, Inputs, dict | None]:
    inv = run["invocation"]
    inputs = Inputs.load(inv["dataset"], inv["state"], inv["config"], inv["seed"])
    if inputs.hashes() != run["inputs"]["hashes"]:
        raise SystemExit("inputs on disk no longer match the run's recorded input hashes")
    return inv, inputs, run.get("policy_spec")


def _resolve_miner(token: str, inputs: Inputs) -> str:
    if token.startswith("uid:"):
        uid = int(token[4:])
        for hk, u in inputs.metagraph.items():
            if u == uid:
                return hk
        raise SystemExit(f"no miner with UID {uid} in the captured metagraph")
    if token not in inputs.metagraph:
        raise SystemExit(f"unknown hotkey {token}")
    return token


# ---------------------------------------------------------------- commands

def cmd_replay(a) -> int:
    inputs = _inputs(a)
    scorer = Scorer.open(a.repo, a.rev, a.subdir, a.adapter)
    print(f"scorer   {scorer.rev.commit}  ({scorer.rev.subject})")
    print(f"tree     {scorer.rev.tree}")
    print(f"dataset  {inputs.hashes()['dataset']}  steps={len(inputs.events)}")
    results = []
    for i in range(a.runs):
        env, res = scorer.run_full(inputs)
        if not res["ok"]:
            print(res["error"], file=sys.stderr)
            return 2
        results.append(res)
        print(f"run {i + 1}    {result_digest(res)}")
    print(f"python   {env['python']}  packages={json.dumps(env['packages'])}")
    top = results[0]
    print("ranking  " + "  ".join(f"{n}. UID {inputs.metagraph[h]} {top['scores'][h]:.4f}"
                                  for n, h in enumerate(top["ranking"][:8], 1)))
    disc = first_discrepancy(results[0], results[-1], inputs.metagraph) if len(results) > 1 else None
    if disc:
        print(f"NON-REPRODUCIBLE: first discrepancy {json.dumps(disc)}")
        return 3
    print(f"deterministic across {a.runs} runs" if a.runs > 1 else "single run")
    if a.out:
        write_json(a.out, {"scorer": scorer.rev.to_json(), "environment": env, "result": top,
                           "digest": result_digest(top), "inputs": inputs.hashes()})
    return 0


def cmd_compare(a) -> int:
    inputs = _inputs(a)
    policy = load_json(a.policy) if a.policy else None
    if policy:
        from .policy import load_policy
        policy = load_policy(a.policy)
    spec = CompareSpec(a.repo, a.base, a.proposed, a.subdir, a.adapter, a.run_id, a.label or "", policy)
    report = compare(spec, inputs)
    report["invocation"] = _invocation(a)
    if a.out:
        write_json(a.out, report)
    print(_summary_line(report))
    return exit_code(report)


def _summary_line(r: dict) -> str:
    s = r["status"]
    if s == "replay_failed":
        return f"REPLAY FAILED at {r['failure']['stage']}: {r['failure']['message'].strip().splitlines()[-1]}"
    if s == "non_reproducible":
        return f"NON-REPRODUCIBLE baseline: first discrepancy {json.dumps(r['reproducibility']['first_discrepancy'])}"
    moved = [m for m in r["miners"] if m["affected"]]
    pol = r.get("policy")
    msg = f"{s.upper().replace('_', ' ')}: {len(moved)} miners changed rank, {len(r['reversals'])} reversed pairs"
    if pol:
        msg += f"; policy '{pol['id']}' {pol['status']} ({pol['proposed']['violation_count']} violations)"
    return msg


def cmd_reduce(a) -> int:
    run = load_json(a.run)
    inv, inputs, policy = _spec_from_run(run)
    hi, lo = _resolve_miner(a.higher, inputs), _resolve_miner(a.lower, inputs)
    from .explain import explain
    from .reduce import reduce_reversal

    base = Scorer.open(inv["repo"], run["base"]["commit"], inv.get("subdir", ""), inv.get("adapter"))
    prop = Scorer.open(inv["repo"], run["proposed"]["commit"], inv.get("subdir", ""), inv.get("adapter"))
    red = reduce_reversal(base, prop, inputs, hi, lo, policy)
    red["run_id"] = run["id"]
    if red.get("status") == "reproduced":
        red["explanation"] = explain(run, red, inputs.events, policy)
    if a.out:
        write_json(a.out, red)
    if red.get("status") != "reproduced":
        print(f"{red.get('status')}: {red.get('message', '')}")
        return 1
    print(f"reproducing case: {red['reduced']['steps']} of {red['original']['steps']} steps, "
          f"{red['reduced']['responses']} of {red['original']['responses']} responses "
          f"({red['replays']} replays). {red['minimality']['claim'] or 'Minimality not established.'}")
    print(red["explanation"]["headline"])
    for line in red["explanation"]["lines"]:
        print("  - " + line)
    return 0


def cmd_export_test(a) -> int:
    from .export import build_export, to_zip

    run, red = load_json(a.run), load_json(a.reduction)
    inv, inputs, policy = _spec_from_run(run)
    if not policy:
        raise SystemExit("the run has no policy; export needs one")
    files = build_export(run, red, inputs, policy)
    if a.dir:
        d = Path(a.dir)
        d.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (d / name).write_text(text, encoding="utf-8", newline="\n")
    if a.zip:
        Path(a.zip).parent.mkdir(parents=True, exist_ok=True)
        Path(a.zip).write_bytes(to_zip(files))
    print("\n".join(sorted(files)))
    return 0


def cmd_test_matrix(a) -> int:
    from .bundle import run_tests_against

    rows = [run_tests_against(a.repo, ref, a.tests, a.subdir, a.adapter) for ref in a.rev]
    for r in rows:
        print(f"{'PASS' if r['passed'] else 'FAIL'}  {r['short']}  {r['ref']}  ({r['subject']})")
    if a.out:
        write_json(a.out, {"tests": a.tests, "results": rows})
    expect = [e.strip() for e in (a.expect or "").split(",") if e.strip()]
    if expect:
        got = ["pass" if r["passed"] else "fail" for r in rows]
        if got != expect:
            print(f"unexpected outcome: got {got}, expected {expect}")
            return 1
    return 0


def cmd_bundle(a) -> int:
    from .bundle import make_bundle

    run = load_json(a.run)
    inv, inputs, policy = _spec_from_run(run)
    spec = CompareSpec(inv["repo"], run["base"]["commit"], run["proposed"]["commit"], inv.get("subdir", ""),
                       inv.get("adapter"), run["id"], run.get("label", ""), policy)
    bundle = make_bundle(run, inputs, spec)
    write_json(a.out, bundle)
    print(f"bundle {a.out}  {bundle['bundle_digest']}")
    return 0


def cmd_verify(a) -> int:
    from .bundle import verify_bundle

    res = verify_bundle(load_json(a.bundle), a.repo)
    for c in res["checks"]:
        print(f"{'ok  ' if c['ok'] else 'FAIL'}  {c['check']}" + (f"  {c['detail']}" if not c["ok"] else ""))
    print("VERIFIED: replay reproduced the recorded digests" if res["ok"] else "NOT VERIFIED")
    if a.out:
        write_json(a.out, res)
    return 0 if res["ok"] else 1


def cmd_ci(a) -> int:
    from .report import markdown_summary

    rc = cmd_compare(a)
    report = load_json(a.out)
    md = markdown_summary(report)
    if a.summary:
        with open(a.summary, "a", encoding="utf-8") as f:
            f.write(md + "\n")
    else:
        print(md)
    return rc


def cmd_demo(a) -> int:
    from . import demo

    if a.action == "setup":
        commits = demo.setup(Path(a.repo_dir), check=not a.record)
        if a.record:
            write_json(demo.EXPECTED_FILE, commits)
        for b, c in commits.items():
            print(f"{c[:7]}  {b}")
        return 0
    from . import demo_pipeline
    return demo_pipeline.run(Path(a.repo_dir), Path(a.web_data))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="steech", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("replay", help="replay one scorer revision (optionally several times) and print digests")
    _add_scorer(p); _add_inputs(p)
    p.add_argument("--rev", required=True)
    p.add_argument("--runs", type=int, default=2)
    p.add_argument("--out")
    p.set_defaults(fn=cmd_replay)

    for name, fn, hlp in (("compare", cmd_compare, "compare two scorer revisions on identical inputs"),
                          ("ci", cmd_ci, "compare and write a Markdown summary (GitHub Action)")):
        p = sub.add_parser(name, help=hlp)
        _add_scorer(p); _add_inputs(p)
        p.add_argument("--base", required=True)
        p.add_argument("--proposed", required=True)
        p.add_argument("--policy")
        p.add_argument("--run-id", default="run")
        p.add_argument("--label")
        p.add_argument("--out", required=(name == "ci"))
        if name == "ci":
            p.add_argument("--summary", help="append Markdown here (e.g. $GITHUB_STEP_SUMMARY)")
        p.set_defaults(fn=fn)

    p = sub.add_parser("reduce", help="find a reproducing case for one reversed pair")
    p.add_argument("--run", required=True)
    p.add_argument("--higher", required=True, help="miner ranked higher under base: hotkey or uid:N")
    p.add_argument("--lower", required=True, help="miner ranked lower under base: hotkey or uid:N")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_reduce)

    p = sub.add_parser("export-test", help="export a pytest regression test and fixture")
    p.add_argument("--run", required=True)
    p.add_argument("--reduction", required=True)
    p.add_argument("--dir")
    p.add_argument("--zip")
    p.set_defaults(fn=cmd_export_test)

    p = sub.add_parser("test-matrix", help="run exported tests against several scorer revisions")
    _add_scorer(p)
    p.add_argument("--tests", required=True)
    p.add_argument("--rev", action="append", required=True)
    p.add_argument("--expect", help="comma list of pass/fail per --rev, e.g. pass,fail,pass")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_test_matrix)

    p = sub.add_parser("bundle", help="write a replay bundle for a completed run")
    p.add_argument("--run", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_bundle)

    p = sub.add_parser("verify", help="re-run a replay bundle and check every recorded digest")
    p.add_argument("bundle")
    p.add_argument("--repo", help="use this local clone instead of the bundle's repository")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("demo", help="labeled hackathon demo")
    p.add_argument("action", choices=["setup", "run"])
    p.add_argument("--repo-dir", default="examples/speed-scorer-repo")
    p.add_argument("--web-data", default="web/data")
    p.add_argument("--record", action="store_true", help=argparse.SUPPRESS)
    p.set_defaults(fn=cmd_demo)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())


__all__ = ["main", "digest"]
