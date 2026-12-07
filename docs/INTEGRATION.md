# Integration

## Status

| Integration | Kind | Status |
|---|---|---|
| opentensor/bittensor-subnet-template @ `539b77c` | Real upstream code, via adapter | Working: deterministic replay and comparison (run-006) |
| A registered, live subnet scorer | Real subnet | **Pending.** No registered subnet scorer with a deterministic scoring path and redistributable recorded inputs has been verified yet |
| `speed-scorer` | Labeled demo fixture | Working: the full review story (run-001 to run-005) |

## Upstream: opentensor/bittensor-subnet-template

* Repository: https://github.com/opentensor/bittensor-subnet-template
* License: MIT (Copyright (c) 2023 Opentensor)
* Pinned commit: `539b77c30d60dea236ab1c48a3bde7f495caf516` ("Add deprecation notice: superseded by
  Bittensor 11, repository archived (#169)"). The repository is archived upstream.
* Comparison base for run-006: `7ca1a6f` ("ruff"), the parent of `7e7e9e0`, the last commit that touched
  `template/base/validator.py`. Result on the demo workload: no rank change, baseline reproducible.
* Scoring entry points, run unmodified:
  * `template/validator/reward.py: get_rewards` (reward 1.0 iff `response == query * 2`, else 0)
  * `template/base/validator.py: BaseValidatorNeuron.update_scores` (scatter rewards over all UIDs,
    exponential moving average with `moving_average_alpha`, default 0.1)
* Adapter: [`adapters/opentensor-template/steech_adapter.py`](../adapters/opentensor-template/steech_adapter.py)
  * installs a stub `bittensor` module whose only member is a silent `logging`;
  * loads `reward.py` by file path (the package `__init__` imports the protocol, which needs the full SDK);
  * extracts the `update_scores` function source with `ast` and binds it to a two-attribute shim
    (`scores`, `config.neuron.moving_average_alpha`);
  * restates the three-line L1 normalization from `set_weights` (that method also calls the chain);
  * ranking: the template defines none, so the adapter uses score descending, then UID ascending.
* Dependency: `numpy==2.1.3` (recorded per run). The template's `float32` score array is kept.

### Limitations of the real integration

* It is the template, not a production subnet: the task is a toy (double an integer) and latency
  does not affect reward.
* `process_weights_for_netuid` (min-allowed-weights, max-weight limits from chain hyperparameters) is
  not applied, so weights are pre-chain. Emissions are out of scope.
* The adapter depends on the function names and file layout at the pinned commit; a refactor upstream
  would need an adapter change. The adapter's hash is part of the materialized tree key.
* The replay workload is synthetic (seed 7). No recorded traffic from a live subnet is used.

## The demo fixture: speed-scorer

Built by `steech demo setup` from [`examples/speed-scorer/`](../examples/speed-scorer) with fixed
author and dates, so the SHAs are identical on every machine (checked against
`examples/speed-scorer/EXPECTED_COMMITS.json`):

| Branch | Commit | Purpose |
|---|---|---|
| `main` | `c1a6be1` | known-good base: validity gate, then speed bonus |
| `example/seeded-regression` | `4534386` | **deliberately seeded regression**: speed bonus computed before the validity check |
| `example/fix` | `87a7e44` | fix: validity gate restored, refactor kept |
| `example/docs-only` | `c715019` | "No rank change" fixture |
| `example/broken` | `8ae546c` | "Replay failed" fixture (reads a missing config key) |
| `example/nondeterministic` | `a111b40` | "Non-reproducible" fixture (unseeded jitter) |

Its task and validity rule come from the template; its update rule and normalization are ported from
the template's `BaseValidatorNeuron` (credited in the files). Hotkeys are SS58-shaped strings derived
from a label and do not belong to anyone.

## Scorer contract (steech.json)

A scorer revision exposes, at the root of its scorer directory:

```json
{ "entry": "package.module:replay", "rank": "package.module:rank", "packages": ["numpy"] }
```

```python
def replay(events, initial_state, config, seed, metagraph) -> dict:
    # events: recorded steps in order; each {"seq", "task": {...}, "responses": [{"hotkey", "uid", "output", "latency_ms"}]}
    # metagraph: {hotkey: uid} captured with the dataset
    return {"scores": {hotkey: float}, "weights": {hotkey: float},
            "steps": [{"seq": int, "rewards": {hotkey: float}}]}

def rank(scores, metagraph) -> list[str]:   # optional; the scorer's own tie rule
```

A repository without `steech.json` (like the template) gets one from an adapter folder
(`--adapter`), overlaid on the extracted tree.

## Use it on your pull requests

```yaml
on: pull_request
permissions: { contents: read }
jobs:
  steech:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0, persist-credentials: false }
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - uses: <owner>/steech-niner@<pinned-sha>
        with:
          dataset: .steech/replay/dataset.json
          state: .steech/replay/initial_state.json
          config: .steech/replay/config.json
          seed: "7"
          policy: .steech/replay/policy.json
```

The job summary lists affected miners and policy failures; `steech-report.json` is uploaded as an
artifact. Use `pull_request`, not `pull_request_target`, so untrusted PR code never runs with secrets.
This workflow has not been run on GitHub from this checkout; `.github/workflows/steech.yml` runs the
same commands this repository's self-test runs locally.

## Isolation

Candidate scorer code always runs in a separate `python -I` process with an environment rebuilt
from scratch (no tokens, no HOME, no cloud variables), in a fresh temporary directory holding a
private copy of the tree, under a wall-clock timeout and an output cap. On POSIX the worker also
gets CPU, address-space (2 GiB), open-file and file-size limits; on Linux it runs in an empty
network namespace when unprivileged user namespaces are allowed (reported per run). **On Windows,
memory and network are not restricted**; use Linux or the Action for untrusted code.
