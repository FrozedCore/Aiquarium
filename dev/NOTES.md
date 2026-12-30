# Notes — quirks, gotchas, experiments, open questions

## EVREN API (user-confirmed 2026-12-30, D-027 — verify with GET /models on first real use)
- Base URL: `https://evren-llmapi.ssyz.org.tr/v1`.
- Auth: `Authorization: Bearer <EVREN_API_KEY>` (not `X-API-Key`).
- Chat model: `deepseek-v4.1-flash`, also for memory summaries (M3).
- Quota: `GET /v1/quota` (i.e. `{base_url}/quota`). Models: `GET /v1/models`.
- `403 terms_not_accepted`: the account owner must accept the terms — the code never accepts them. Terms text: `GET /v1/terms/text`
  e.g. `curl -H "Authorization: Bearer $EVREN_API_KEY" https://evren-llmapi.ssyz.org.tr/v1/terms/text`.
- Community reports ~5 s cooldown between rapid requests → requests are sent one at a time with `[llm] request_delay_s = 5.0` (configurable); honor `Retry-After` on 429.
- `[llm] reasoning_effort = "low"` (configurable; sent only when non-empty; M2 drops it and retries once if the API answers 400).
- Never test against the live API until the user approves the spend (M2.7 smoke run).

## Environment gotchas (found 2026-12-30)
- Python 3.13.7 on PATH as `python`. Git 2.53.0 (Git Bash), Windows 11. Git for Windows has `core.autocrlf=true`.
- `gh` (GitHub CLI) is NOT installed. Git Credential Manager 2.7.0 is; `git credential-manager github list` → `FrozedCore`.
  GitHub identity used as git author: `FrozedCore <246857649+FrozedCore@users.noreply.github.com>` (id from `https://api.github.com/users/FrozedCore`).
  Repo `https://github.com/FrozedCore/Aiquarium` created public via the GitHub API with the GCM credential; remote `origin` set.
  If a push ever asks for auth: run `git credential-manager github login` (or install gh: `winget install --id GitHub.cli` then `gh auth login`).
- `pytest` is not installed. Globally installed `httpx`, `requests`, `python-dotenv`, `pydantic`, `numpy` exist but the project deliberately uses none of them (D-002). Do not import them.
- Write JSONL logs with `newline="\n"`, `encoding="utf-8"`, because request hashes and replay comparisons depend on exact content.
- `sys.stdout.encoding` is `cp1254` (Turkish Windows code page) on this machine. Turkish summary text prints natively on a real console; on pipes/redirects (Git Bash, `> file`) that would be mojibake, so `ui.terminal.print_safe()` folds Turkish characters to ASCII on non-UTF-8 pipes and on encodings that cannot represent them. `summaries/*.md` files are always UTF-8.
- Package `aiquarium` under `src/`. Tests add `src/` to `sys.path` themselves (tests/support.py) so no install is needed;
  `python -m aiquarium` from the repo root needs either `pip install -e .` or `PYTHONPATH=src` — see STATE.md for what is in place.

## Determinism gotchas
- `random.Random("…")` seeds from SHA-512 of the string in CPython — stable across runs and machines. Use `derive_rng(seed, *labels)` only.
- Never let `set` iteration order, `hash()`, `time` or `id()` influence rules, event ordering, or prompt text. Sort collections first.
- A schema retry appends the bad reply and the validation error to the messages, so the retry prompt is deterministic too.
- `datetime`/`time` are allowed only for run ids, `meta.json` timestamps and `latency_ms`.

## LLM output quirks to expect (M2)
- Models often wrap JSON in ```json fences, add a sentence before/after, use smart quotes, or leave trailing commas. `extract_json` strips fences/prose and normalizes quotes; trailing commas are removed; anything else → invalid → one retry with the error appended.
- Speech in `say` is data: it goes into memories as text, never parsed as commands.

## Mock provider notes
- Receives the same `LLMRequest` as a real model; reads `request.meta["view"]` and ignores `messages`. Deterministic, no RNG.
- Mock token counts are estimates (`len//4`) and flagged `estimated: true` in `llm.jsonl`; never mix them into cost estimates.
- `inactive_professions={...}` makes those villagers rest every turn — used by scenario tests (smith idle, healer idle).

## Balance observations (M1 mock scenarios, seed 42, 30 days)
- Partial feeding is "full shares only" (`k = available × alive // need` villagers eat, a share costs `need / alive`).
  A villager fed fraction f of nights drifts toward starvation only when `f < 35 / (40 + 35) ≈ 0.47`.
  A village that covers ~2/3 of its need every night therefore coasts at 0 food without starving
  (smith idle: supply 18 vs need 24 → 4 of 6 fed nightly → hunger stays 0, outcome `survived`).
  Only a shortfall beyond half the need is lethal (famine: 6 vs 24 → collapse).
- `rest` gives +5 health per turn (3 turns = +15/day when idle), which offsets gentle starvation damage (5/night)
  and normal starvation damage (15/night) — a fully idle village under `normal` starves only via migration.
- Injury rate ≈ 0.3/day at the default preset (10 physical actions × 3 %); the healer's 10 heals ≈ 150 health/month.
- Known oddity: with the default preset a lone farmer left after everyone else leaves can subsist at 3 food/day
  vs a need of 4 (fed 3 nights of 4 thanks to carry-over) — famine ends `completed`/`collapsed` with one survivor.

## Open questions
None blocking M1. Deferred: 2D view technology (D-022, decide at M5 start). For M2: whether `deepseek-v4.1-flash` accepts `reasoning_effort` (handled with a 400 fallback) and the real token cost per call (measure in the M2.7 smoke run).

## Ideas backlog
- Seasons as a recurring calendar (winter as a season, not only a crisis).
- `--export summary` markdown digest of a run.
- Per-villager "day summary" cards for cheap long-run recall.
