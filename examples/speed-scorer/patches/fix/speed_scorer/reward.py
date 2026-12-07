"""Per-response reward for the doubling task.

Validity rule from opentensor/bittensor-subnet-template (template/validator/reward.py):
a response is correct iff it equals query * 2. Correct responses earn a quality
reward plus a speed bonus that shrinks linearly to zero at the timeout.
"""


def is_valid(query, output):
    return output is not None and output == query * 2


def speed_bonus(latency_ms, timeout_ms):
    if latency_ms is None:
        return 0.0
    return max(0.0, 1.0 - latency_ms / timeout_ms)


def reward(query, output, latency_ms, config):
    # Invalid and empty responses never earn the speed bonus.
    if not is_valid(query, output):
        return 0.0
    score = config["speed_weight"] * speed_bonus(latency_ms, config["timeout_ms"])
    score += config["quality_weight"]
    return score
