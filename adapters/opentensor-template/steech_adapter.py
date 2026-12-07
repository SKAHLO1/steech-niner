"""Steech Niner adapter for opentensor/bittensor-subnet-template (MIT).

Runs the upstream code itself, unmodified, from the materialized revision:
  * template/validator/reward.py  get_rewards()  imported as-is
  * template/base/validator.py    BaseValidatorNeuron.update_scores()  source
    extracted with `ast` and bound to a small shim, because importing the class
    pulls in the full bittensor SDK, wallets and a subtensor connection.
`bittensor` is replaced by a stub whose only member is a silent `logging`, which
is all these two functions touch. The L1 normalization from set_weights() is
re-stated here (3 lines) because the method also calls the chain.
"""
import ast
import importlib.util
import pathlib
import sys
import types
from typing import List

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent


class _SilentLog:
    def __getattr__(self, _name):
        return lambda *a, **k: None


def _install_bittensor_stub():
    bt = types.ModuleType("bittensor")
    bt.logging = _SilentLog()
    sys.modules["bittensor"] = bt
    return bt


def _upstream_update_scores(bt):
    src = (HERE / "template" / "base" / "validator.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "BaseValidatorNeuron")
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "update_scores")
    module = ast.Module(body=[fn], type_ignores=[])
    ns = {"np": np, "bt": bt, "List": List}
    exec(compile(module, str(HERE / "template/base/validator.py"), "exec"), ns)
    return ns["update_scores"]


class _Shim:
    def __init__(self, n, alpha):
        self.scores = np.zeros(n, dtype=np.float32)
        self.config = types.SimpleNamespace(neuron=types.SimpleNamespace(moving_average_alpha=alpha))


def replay(events, initial_state, config, seed, metagraph):
    bt = _install_bittensor_stub()
    # Load reward.py by path: template/__init__.py imports the protocol, which needs the real SDK.
    spec = importlib.util.spec_from_file_location(
        "upstream_template_reward", HERE / "template" / "validator" / "reward.py")
    reward_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reward_mod)  # upstream, unmodified
    get_rewards = reward_mod.get_rewards

    update_scores = _upstream_update_scores(bt)
    n = max(metagraph.values()) + 1
    shim = _Shim(n, config["moving_average_alpha"])
    for hk, uid in metagraph.items():
        shim.scores[uid] = initial_state["scores"].get(hk, 0.0)
    by_uid = {uid: hk for hk, uid in metagraph.items()}
    steps = []
    for ev in events:
        uids = [metagraph[r["hotkey"]] for r in ev["responses"]]
        outputs = [r["output"] for r in ev["responses"]]
        rewards = get_rewards(shim, query=ev["task"]["query"], responses=outputs)
        update_scores(shim, np.asarray(rewards, dtype=np.float32), uids)
        steps.append({"seq": ev["seq"], "rewards": {by_uid[u]: float(x) for u, x in zip(uids, rewards)}})
    scores = {by_uid[u]: float(shim.scores[u]) for u in by_uid}
    # set_weights(): raw_weights = scores / L1 norm, norm 0 -> 1
    norm = float(np.linalg.norm(shim.scores, ord=1))
    norm = 1.0 if norm == 0 or np.isnan(norm) else norm
    weights = {by_uid[u]: float(shim.scores[u] / norm) for u in by_uid}
    return {"scores": scores, "weights": weights, "steps": steps}


def rank(scores, metagraph):
    # The template defines no ranking; weights are emitted per UID. Steech uses
    # score descending, then UID ascending, and labels this rule in reports.
    return sorted(scores, key=lambda hk: (-scores[hk], metagraph[hk]))
