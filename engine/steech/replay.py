"""Replay inputs and the single function every command uses to run a scorer revision."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .canonical import digest, load_json
from .revisions import Revision, materialize, resolve, scorer_manifest
from .sandbox import WorkerError, run_worker


@dataclass
class Inputs:
    dataset: dict
    initial_state: dict
    config: dict
    seed: int

    @classmethod
    def load(cls, dataset: str, state: str, config: str, seed: int) -> "Inputs":
        ds = load_json(dataset)
        if ds.get("format") != "steech.replay/v1":
            raise ValueError(f"{dataset}: expected format steech.replay/v1")
        return cls(ds, load_json(state), load_json(config), int(seed))

    @property
    def events(self) -> list[dict]:
        return self.dataset["events"]

    @property
    def metagraph(self) -> dict[str, int]:
        return self.dataset["metagraph"]["uids"]

    def hashes(self) -> dict:
        return {
            "dataset": digest(self.dataset),
            "initial_state": digest(self.initial_state),
            "config": digest(self.config),
            "seed": self.seed,
        }

    def summary(self) -> dict:
        ds = self.dataset
        return {
            "id": ds.get("id"),
            "label": ds.get("label"),
            "synthetic": bool(ds.get("synthetic")),
            "source": ds.get("source"),
            "task_kind": ds.get("task_kind"),
            "validator": ds.get("validator"),
            "steps": len(self.events),
            "responses": sum(len(e["responses"]) for e in self.events),
            "miners": len(self.metagraph),
            "metagraph": ds["metagraph"],
        }


@dataclass
class Scorer:
    rev: Revision
    tree: Path
    manifest: dict
    adapter: str | None = None
    replays: int = field(default=0)

    @classmethod
    def open(cls, repo: str, ref: str, subdir: str = "", adapter: str | None = None) -> "Scorer":
        rev = resolve(repo, ref, subdir)
        tree = materialize(rev, adapter)
        return cls(rev, tree, scorer_manifest(tree), adapter)

    def packages(self) -> list[str]:
        return list(self.manifest.get("packages", []))

    def run(self, inputs: Inputs, subsets: list[list[dict]]) -> tuple[dict, list[dict]]:
        """Replay each event subset (in order, from the same initial state). One worker process."""
        job = {
            "entry": self.manifest["entry"],
            "rank": self.manifest.get("rank"),
            "packages": self.packages(),
            "runs": [{"events": s} for s in subsets],
            "initial_state": inputs.initial_state,
            "config": inputs.config,
            "seed": inputs.seed,
            "metagraph": inputs.metagraph,
        }
        out = run_worker(self.tree, job)
        self.replays += len(subsets)
        return out["env"], out["results"]

    def run_full(self, inputs: Inputs) -> tuple[dict, dict]:
        env, results = self.run(inputs, [inputs.events])
        return env, results[0]


def result_digest(result: dict) -> str:
    keep = {k: result[k] for k in ("scores", "weights", "steps", "ranking") if k in result}
    return digest(keep)


def first_discrepancy(r1: dict, r2: dict, metagraph: dict[str, int]) -> dict | None:
    for s1, s2 in zip(r1["steps"], r2["steps"]):
        for hk in sorted(set(s1["rewards"]) | set(s2["rewards"])):
            a, b = s1["rewards"].get(hk), s2["rewards"].get(hk)
            if a != b:
                return {"where": "step reward", "seq": s1["seq"], "hotkey": hk, "uid": metagraph.get(hk),
                        "run1": a, "run2": b}
    if len(r1["steps"]) != len(r2["steps"]):
        return {"where": "step count", "run1": len(r1["steps"]), "run2": len(r2["steps"])}
    for key in ("scores", "weights"):
        for hk in sorted(set(r1[key]) | set(r2[key])):
            if r1[key].get(hk) != r2[key].get(hk):
                return {"where": f"final {key[:-1]}", "hotkey": hk, "uid": metagraph.get(hk),
                        "run1": r1[key].get(hk), "run2": r2[key].get(hk)}
    if r1["ranking"] != r2["ranking"]:
        i = next(i for i, (x, y) in enumerate(zip(r1["ranking"], r2["ranking"])) if x != y)
        return {"where": "ranking", "rank": i + 1, "run1": r1["ranking"][i], "run2": r2["ranking"][i]}
    return None


__all__ = ["Inputs", "Scorer", "WorkerError", "result_digest", "first_discrepancy"]
