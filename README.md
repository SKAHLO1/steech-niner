# Steech Niner

Code review for Bittensor validator scorers. When a pull request changes how a validator
evaluates miners, Steech Niner replays the same recorded work through both scorer revisions,
shows which miners change rank, and finds a small set of recorded responses that reproduces a
chosen rank reversal. The reviewer exports that evidence as a pytest regression test and
verifies the whole result from the command line.

![Scorer review screen: rank reversal, why the ranks changed, exported test on each revision](docs/images/review-run-001.png)

One Python engine (`engine/`, CLI `steech`) does every comparison. The Next.js web app
(`web/`), local development and the GitHub Action (`action.yml`) all call it.

> **What is real and what is a fixture.** The rank-reversal story on run-001 uses a
> **labeled demo fixture** (`speed-scorer`, synthetic workload) with a deliberately seeded
> regression on branch `example/seeded-regression`. The real upstream integration is
> [opentensor/bittensor-subnet-template](https://github.com/opentensor/bittensor-subnet-template)
> (MIT) at pinned commit `539b77c`, replayed unmodified through an adapter (run-006). That
> repository is the official template and is now archived; it is **not a registered subnet**.
> Integration with a live, registered subnet scorer is **pending**. See
> [docs/INTEGRATION.md](docs/INTEGRATION.md).

## System architecture

```mermaid
flowchart TB
  subgraph clients["Entry points"]
    web["Web app (Next.js)<br/>scorer review screen<br/>/api/runs/:id/*"]
    action["GitHub Action<br/>action.yml → summary + report"]
    cli["Terminal<br/>steech replay · compare · reduce · verify"]
  end

  subgraph engine["steech engine (Python)"]
    revisions["revisions.py<br/>commit + tree SHA → git archive cache"]
    replay["replay.py<br/>dataset · initial state · config · seed"]
    compare["compare.py<br/>baseline ×2 → proposed → ranks, reversals, policy"]
    reduce["reduce.py<br/>ddmin over steps, then responses → re-verify"]
    explain["explain.py<br/>sentences from replayed numbers only"]
    export["export.py · bundle.py<br/>pytest + fixture · replay bundle + verify"]
  end

  worker["Isolated worker (sandbox.py + worker.py)<br/>python -I · rebuilt env · temp cwd · timeout<br/>POSIX rlimits · Linux: no network when permitted"]
  scorer[("Scorer revisions<br/>base · proposed · fix<br/>steech.json contract")]

  web -- "spawn, argv only" --> engine
  action --> engine
  cli --> engine
  revisions --> replay --> compare --> reduce --> explain --> export
  replay -- "one JSON job on stdin" --> worker
  worker -- "loads" --> scorer

  classDef crimson fill:#b3122e,stroke:#7a0c1f,color:#ffffff;
  classDef graphite fill:#26272b,stroke:#111214,color:#ffffff;
  classDef light fill:#f4f4f5,stroke:#9a9ba1,color:#18181b;
  class worker crimson;
  class revisions,replay,compare,reduce,explain,export graphite;
  class web,action,cli,scorer light;
```

Candidate scorer code only ever runs inside the isolated worker. Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Setup (clean checkout)

Requirements: Python 3.10+ (tested on 3.11.9), Node.js 20+ (tested on 22.17), git.

```sh
npm run demo        # creates .venv with pinned deps, builds the demo scorer repo, runs every demo comparison, runs engine tests, installs web deps
npm run dev         # web app on http://localhost:3034
```

`npm run demo` prints `DEMO OK` only when run-001 fails its policy, the exported test passes on
the base, fails on the regression and passes on the fix, and the replay bundle re-verifies.

Manual equivalent:

```sh
python -m venv .venv
.venv/bin/pip install -r engine/requirements.lock && .venv/bin/pip install --no-deps -e engine   # Windows: .venv\Scripts\...
.venv/bin/steech demo run
npm --prefix web install && npm --prefix web run dev
```

## The CLI

```sh
# One deterministic replay (the foundation): replays twice and prints both digests
steech replay --repo examples/speed-scorer-repo --rev main \
  --dataset examples/demo/dataset.json --state examples/demo/initial_state.json \
  --config examples/demo/config.json --seed 7

# The same against real upstream code
steech replay --repo https://github.com/opentensor/bittensor-subnet-template \
  --rev 539b77c30d60dea236ab1c48a3bde7f495caf516 --adapter adapters/opentensor-template \
  --dataset examples/demo/dataset.json --state examples/demo/initial_state.json \
  --config examples/demo/config.json --seed 7

# Compare two revisions (exit 1 = policy failed, 2 = replay failed, 3 = non-reproducible)
steech compare --repo examples/speed-scorer-repo --base main --proposed example/seeded-regression \
  --dataset examples/demo/dataset.json --state examples/demo/initial_state.json \
  --config examples/demo/config.json --seed 7 --policy examples/demo/policy.json --out run.json

steech reduce --run run.json --higher uid:17 --lower uid:42 --out case.json   # reproducing case
steech export-test --run run.json --reduction case.json --dir tests/steech    # pytest + fixture
steech test-matrix --repo examples/speed-scorer-repo --tests tests/steech \
  --rev main --rev example/seeded-regression --rev example/fix --expect pass,fail,pass
steech bundle --run run.json --out run.bundle.json
steech verify run.bundle.json                                                 # independent re-verification
```

## Documentation

* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): engine, worker isolation, reduction algorithm, web app.
* [docs/INTEGRATION.md](docs/INTEGRATION.md): scorer contract, the upstream integration, limitations, GitHub Action.
* [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md): three-minute judge walkthrough.

## Repository layout

```
engine/                 Python replay engine and `steech` CLI (pinned: engine/requirements.lock)
adapters/opentensor-template/  adapter that runs the upstream template's reward and update code
examples/speed-scorer/  sources for the labeled demo scorer (base tree + per-branch patches)
examples/demo/          demo inputs: dataset, initial state, config, policy (deterministic, seed 7)
web/                    Next.js + TypeScript scorer review UI
action.yml              composite GitHub Action for subnet repositories
.github/workflows/      self-test for this repository
```
