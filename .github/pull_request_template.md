<!--
CONTRIBUTING.md has the full bar. The short version is below.
-->

## What and why

<!-- The "why" matters more than the "what" here. What was wrong, or what
     could not be expressed before this change? -->

## Verifier

- [ ] `python3 -m leel verify` passes
- [ ] Check count went from ___ to ___ <!-- unchanged is a fine answer -->

<!-- If you added a pass that writes to the vault, it needs numbered checks
     proving its guarantees, not just a happy path. If you moved existing check
     numbers, say which and why. -->

## Self-check

- [ ] No third-party imports added under `leel/`
- [ ] No secrets, absolute local paths, or machine-specific output in the diff
- [ ] No em dashes, including in printed output
- [ ] If retrieval changed: `python3 eval/benchmark.py` re-run, numbers below
- [ ] If the demo fixture changed: rebuilt with `python3 tools/seed_persona.py --reset`

<!-- Benchmark numbers, if retrieval changed:
     strict pass ___%  lexical ___%  paraphrase ___%
-->
