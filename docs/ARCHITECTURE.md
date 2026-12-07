# Architecture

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

## Determinism

* A revision is a full commit SHA plus the git tree SHA of the scorer directory. Trees are
  extracted with `git archive` into `.steech/trees/<tree>` and copied fresh into every worker.
* Both revisions receive byte-identical inputs: the recorded events (miner outputs, latencies,
  event order), the initial scoring state, the configuration and the seed. `PYTHONHASHSEED=0`,
  `TZ=UTC`, one BLAS thread.
* The baseline is replayed twice before anything is compared. Different digests produce the
  **Non-reproducible** state with the first discrepancy (step, hotkey, both values).
* Digests are SHA-256 over canonical JSON (sorted keys, no NaN). The worker reports the Python
  version and the versions of the packages the scorer declares; bundles record them and
  `steech verify` fails on drift.

## Rankings, weights and scope

Ranks come from the scorer's own `rank()` (the demo: score descending, ties to the lower UID).
Weights are the scorer's L1-normalized scores, as in the template's `set_weights`, before
`process_weights_for_netuid`, which needs chain state. Miners are keyed by hotkey; the UID map
captured with the dataset is kept in every report. Every result is labeled as one validator's
replayed output: emissions also depend on other validators, stake and Yuma consensus.

## Reduction (finding the reproducing case)

Predicate: under base the selected miner A ranks above B, and under the proposed revision B
ranks above A, both replayed from the original initial state.

1. **Steps.** Zeller's ddmin over recorded validator steps. Subsets keep the original order and
   always start from the recorded initial state, so moving-average scorers see a faithful
   history. All candidate subsets of one ddmin round go to one worker per revision (batching).
2. **Other miners.** Inside the kept steps, ddmin over responses from miners other than A and B.
   The pair's own responses are never removed, so the case never invents a step in which a
   queried miner was absent.
3. **Verify.** The final case is replayed again in fresh workers. Then every single kept step is
   removed in turn; if each removal breaks the reversal, the case is reported as *1-minimal over
   recorded steps*. That is the only minimality claim made; it is not "the smallest case".

Sanity checks: the full workload must reproduce the reversal, and the empty workload must not.

## Policy

A policy names an oracle (the response classifier), a higher and lower class, and a measure.
The demo policy: on every step, each `valid` response must earn strictly more than each `empty`
response. The oracle belongs to the policy, never to the scorer under review. A rank change is
informational; only a policy violation by the proposed revision fails the check (exit 1).
Violations already present in the base are reported as pre-existing.

## Web app

Server components read `web/data` (written by `steech demo run` or `steech compare --out`).
`POST /api/runs/:id/reduce` runs `steech reduce` for a pair that actually reversed in that run
(validated server-side) and caches the result; `GET /api/runs/:id/export` runs `steech export-test`.
The UI never computes a score itself: every number on screen comes from a replay.
