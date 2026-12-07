"""Replay entry point (Steech Niner contract v1).

Score update and weight normalization are ported from
opentensor/bittensor-subnet-template@539b77c (MIT), template/base/validator.py:
  * update_scores: rewards are scattered over all UIDs (unqueried miners get 0),
    then scores = alpha * scattered + (1 - alpha) * scores
  * set_weights: raw weights are scores / L1 norm (norm 0 -> 1)
process_weights_for_netuid is chain-dependent and is not applied here.
"""
from .reward import reward


def replay(events, initial_state, config, seed, metagraph):
    alpha = config["moving_average_alpha"]
    scores = {hk: float(initial_state["scores"].get(hk, 0.0)) for hk in metagraph}
    steps = []
    for event in events:
        query = event["task"]["query"]
        rewards = {}
        for r in event["responses"]:
            rewards[r["hotkey"]] = reward(query, r["output"], r["latency_ms"], config)
        for hk in scores:
            scores[hk] = alpha * rewards.get(hk, 0.0) + (1 - alpha) * scores[hk]
        steps.append({"seq": event["seq"], "rewards": rewards})
    norm = sum(abs(v) for v in scores.values()) or 1.0
    weights = {hk: v / norm for hk, v in scores.items()}
    return {"scores": scores, "weights": weights, "steps": steps}


def rank(scores, metagraph):
    """Highest score first; ties go to the lower UID."""
    return sorted(scores, key=lambda hk: (-scores[hk], metagraph[hk]))
