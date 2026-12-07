"""Isolated replay worker.

Runs as `python -I worker.py` in a fresh temporary directory with a stripped
environment (see sandbox.py). It imports nothing from Steech so candidate code
cannot reach engine internals. Reads one job from stdin, writes one JSON result
to stdout.
"""
import importlib
import importlib.metadata
import json
import math
import platform
import sys
import traceback


def _load(spec):
    mod_name, func_name = spec.split(":")
    return getattr(importlib.import_module(mod_name), func_name)


def _purge(scorer_dir):
    for name, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None) or ""
        if f.replace("\\", "/").startswith(scorer_dir.replace("\\", "/")):
            del sys.modules[name]


def _num(x):
    x = float(x)
    if math.isnan(x) or math.isinf(x):
        raise ValueError(f"scorer produced a non-finite number: {x}")
    return x


def _clean(result, metagraph):
    scores = {str(k): _num(v) for k, v in result["scores"].items()}
    weights = {str(k): _num(v) for k, v in (result.get("weights") or {}).items()}
    steps = [
        {"seq": int(s["seq"]), "rewards": {str(k): _num(v) for k, v in s["rewards"].items()}}
        for s in result.get("steps", [])
    ]
    unknown = set(scores) - set(metagraph)
    if unknown:
        raise ValueError(f"scorer returned hotkeys not in the captured metagraph: {sorted(unknown)[:3]}")
    return {"scores": scores, "weights": weights, "steps": steps}


def main():
    job = json.loads(sys.stdin.read())
    scorer_dir = job["scorer_dir"]
    sys.path.insert(0, scorer_dir)
    env = {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "packages": {},
    }
    for pkg in job.get("packages", []):
        try:
            env["packages"][pkg] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            env["packages"][pkg] = None
    out = {"ok": True, "env": env, "results": []}
    metagraph = job["metagraph"]
    for run in job["runs"]:
        _purge(scorer_dir)
        try:
            replay = _load(job["entry"])
            raw = replay(
                events=run["events"],
                initial_state=job["initial_state"],
                config=job["config"],
                seed=job["seed"],
                metagraph=metagraph,
            )
            res = _clean(raw, metagraph)
            if job.get("rank"):
                ranking = [str(h) for h in _load(job["rank"])(res["scores"], metagraph)]
                rule = job["rank"]
            else:
                ranking = sorted(res["scores"], key=lambda h: (-res["scores"][h], metagraph[h]))
                rule = "steech-default: score desc, then UID asc"
            if sorted(ranking) != sorted(res["scores"]):
                raise ValueError("rank() must return every scored hotkey exactly once")
            res["ranking"] = ranking
            res["rank_rule"] = rule
            out["results"].append({"ok": True, **res})
        except BaseException:  # noqa: BLE001 - candidate code may raise anything
            out["results"].append({"ok": False, "error": traceback.format_exc(limit=8)})
    sys.stdout.write(json.dumps(out, allow_nan=False))


if __name__ == "__main__":
    main()
