# speed-scorer (Steech Niner demo fixture)

A deliberately small validator scorer used to demonstrate Steech Niner. It is **not**
a registered Bittensor subnet. The task and validity rule come from
[opentensor/bittensor-subnet-template](https://github.com/opentensor/bittensor-subnet-template)
(MIT); the moving-average update and weight normalization are ported from that
template's `BaseValidatorNeuron` at commit `539b77c`.

Branches:

* `main`: known-good base. Validity is checked before any speed bonus.
* `example/seeded-regression`: **deliberately seeded regression** for the demo.
* `example/fix`: repairs the regression.
* `example/docs-only`, `example/broken`, `example/nondeterministic`: fixtures for the
  "No rank change", "Replay failed" and "Non-reproducible" states.
