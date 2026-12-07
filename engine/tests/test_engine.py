"""Engine tests. Run from the repository root after `steech demo setup`."""
from pathlib import Path

import pytest

from steech.canonical import digest
from steech.compare import CompareSpec, compare
from steech.policy import evaluate, load_policy
from steech.reduce import ddmin
from steech.replay import Inputs

ROOT = Path(__file__).resolve().parents[2]
REPO = ROOT / "examples" / "speed-scorer-repo"
DEMO = ROOT / "examples" / "demo"


def test_ddmin_finds_one_minimal_subset():
    target = {3, 11}
    calls = []

    def test(cands):
        calls.append(len(cands))
        return [target <= set(c) for c in cands]

    assert ddmin(list(range(16)), test) == [3, 11]


def test_digest_is_key_order_independent():
    assert digest({"a": 1, "b": [1, 2]}) == digest({"b": [1, 2], "a": 1})


def test_policy_detects_empty_outranking_valid():
    pol = {"id": "p", "title": "t", "oracle": "doubling", "higher": "valid", "lower": "empty",
           "measure": "step_reward", "task_kind": "double"}
    events = [{"seq": 0, "task": {"kind": "double", "query": 5},
               "responses": [{"hotkey": "a", "output": 10, "latency_ms": 900},
                             {"hotkey": "b", "output": None, "latency_ms": 40}]}]
    bad = {"steps": [{"seq": 0, "rewards": {"a": 0.37, "b": 0.67}}]}
    good = {"steps": [{"seq": 0, "rewards": {"a": 0.37, "b": 0.0}}]}
    assert not evaluate(pol, events, bad, {"a": 1, "b": 2})["passed"]
    assert evaluate(pol, events, good, {"a": 1, "b": 2})["passed"]


@pytest.fixture(scope="module")
def inputs():
    if not REPO.exists():
        pytest.skip("run `steech demo setup` first")
    return Inputs.load(DEMO / "dataset.json", DEMO / "initial_state.json", DEMO / "config.json", 7)


def test_seeded_regression_fails_policy(inputs):
    spec = CompareSpec(str(REPO), "main", "example/seeded-regression", policy=load_policy(DEMO / "policy.json"))
    rep = compare(spec, inputs)
    assert rep["status"] == "policy_failed"
    assert rep["reproducibility"]["identical"]
    assert (rep["reversals"][0]["higher_uid"], rep["reversals"][0]["lower_uid"]) == (17, 42)


def test_nondeterministic_base_is_flagged(inputs):
    rep = compare(CompareSpec(str(REPO), "example/nondeterministic", "main"), inputs)
    assert rep["status"] == "non_reproducible"
    assert rep["reproducibility"]["first_discrepancy"]["where"] == "step reward"


def test_broken_revision_reports_replay_failed(inputs):
    rep = compare(CompareSpec(str(REPO), "main", "example/broken"), inputs)
    assert rep["status"] == "replay_failed"
    assert "latency_weight" in rep["failure"]["message"]
