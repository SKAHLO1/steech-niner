# Three-minute judge walkthrough

Before you start: `npm run demo` (ends with `DEMO OK`), then `npm run dev`, open http://localhost:3034.

**0:00 · The setup (15 s).** "A pull request on a validator scorer refactors the reward function.
Unit tests pass. Does it change who gets paid?" The scenario is a labeled demo fixture: branch
`example/seeded-regression` accidentally adds the speed bonus before checking validity. Miner UID 17
answers correctly in 900 ms. Miner UID 42 returns nothing in 40 ms.

**0:15 · The comparison (35 s).** run-001 opens on *Scorer review*. The header shows the real commit
pair, base `c1a6be1` and proposed `4534386`. The graphite panel replays the same 40 recorded steps
(320 responses, same initial state, config and seed) through both revisions. The baseline was
replayed twice and matched before anything was compared. Stepped lines show every rank; UID 42
(crimson) climbs from 07 to 04 while UID 17 (white) falls from 06 to 08. Both endpoints carry rank
and UID, so it reads without color. The miners table below has scores, pre-chain weights and moves.

**0:50 · The defining interaction (50 s).** Click **UID 42 overtook UID 17**. *Why the ranks changed*
shows the reproducing case: **4 of 40 steps, 8 of 320 responses**, verified in fresh workers, and
1-minimal over steps (drop any one step and the reversal disappears). The decisive responses: UID 17
valid, 900 ms, 0.370 under both revisions; UID 42 empty, 40 ms, 0.000 → 0.672. The headline comes
from the evidence: across all 49 empty responses, the new revision rewarded 40, and less as latency
grew. *Policy failed*: a valid response must outrank an empty one; violated on 124 of 270 pairs.
Click another pair (e.g. *UID 42 overtook UID 31*) to watch a live reduction run (about 15 s).

**1:40 · Export (25 s).** Click **Export regression test**: a zip with a readable pytest file and
its fixture. Under *Exported test on each revision*: pass on `c1a6be1`, **fail** on `4534386`,
pass on the fix `87a7e44`. A rank change alone stays informational; the policy violation fails.

**2:05 · After the fix (25 s).** Open run-002 (base → fix): *No rank change*, policy passed. *Same
evidence, after the fix* replays run-001's reproducing case on all three revisions: the empty
response is back to 0.000, and the control step shows speed still separates two valid responses
(75 ms → 0.948, 900 ms → 0.370).

**2:30 · Trust it (30 s).** In a terminal:

```sh
.venv/bin/steech verify web/data/bundles/run-001.bundle.json      # Windows: .venv\Scripts\steech
```

Every check prints `ok`: bundle digest, input hashes, commit and tree SHAs, dependency versions,
baseline reproducibility, both result digests, comparison digest. Then show *Replay runs*: run-003
(No rank change), run-004 (Replay failed, with the traceback), run-005 (Non-reproducible, with the
first discrepancy), and run-006, the real upstream template code replayed through its adapter.
Close on the honest status: live-subnet integration is pending (docs/INTEGRATION.md).
