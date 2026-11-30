# Contributing

By participating you agree to [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md). If
you have found something that exposes user data, do not open a public issue;
[`SECURITY.md`](SECURITY.md) has the private channel and describes the
project's threat model.

**Never paste a real vault into an issue or a PR.** This project stores
personal information. Reproduce against `examples/vault/`, the fictional demo
persona, wherever it is possible.

## Running the verifier

There is no separate test suite; the verifier is the test suite. It needs no
model and no third-party packages. Before opening a PR, run it and confirm the
count still matches (or grew, if you added a check):

```bash
python3 -m leel verify
```

If you touched the demo fixture or anything it depends on, rebuild it first:

```bash
python3 tools/seed_persona.py --reset
python3 -m leel verify
```

If you touched retrieval, `eval/benchmark.py` and `eval/benchmark_agent.py`
re-run the question set against the demo vault and report pass rates. Neither
requires a model unless you're re-running the agent-in-the-loop benchmark.

## Keeping your own names out of the repo

`python3 verify.py` check 5 scans every tracked file (code, docs, tests, eval,
site, tools) for an absolute home path and for words you never want shipped.
Those words are not listed in the repository, since a denylist checked in would
publish exactly what it guards. Keep them in a local file, one per line, `#` for
comments:

```text
~/.leel/private-terms.txt        # default location, never committed
```

or point `LEEL_PRIVATE_TERMS_FILE` at another file, or pass a one-off
comma-separated `LEEL_PRIVATE_TERMS`. Your login name and home directory are
always included. `tests/test_voice_prompt_voice.py` reads the same list. A file
named `private-terms.txt` is git-ignored in case one lands in the checkout.

## Style notes

- No third-party dependencies in `leel/`. The library is deliberately
  stdlib-only; if a change needs one, that's a design conversation, not a
  `pip install`.
- No em dashes anywhere in the repo, including printed output. Use a comma,
  colon, or period instead.
- Every generator gets a checker. If you add a pass that writes to the vault,
  add the numbered verifier checks that prove its guarantees, not just a
  happy-path test.
- Bi-temporal facts supersede, they don't get overwritten. If your change
  touches `apply_fact` / `apply_event`, make sure closed windows still round-trip.
- No destructive operation runs on an ambiguous signal (see `README.md`,
  "Silence beats noise" and "No destructive operation on an ambiguous signal").
  Keep new merge/maintenance logic to that bar.

## Pull requests

- Keep PRs scoped to one change. If it touches the verifier, say which check
  numbers moved and why in the description.
- Explain the "why," not just the "what," in the PR description, the same way
  `PROGRESS.md` documents each phase's reasoning.
- No secrets, no absolute local paths, no machine-specific output committed.
  Grep your diff for both before pushing.
