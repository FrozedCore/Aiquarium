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

## Balance observations (after the D-030 rebalance; mock provider, seeds 42–61, 30 days)
- `python scripts/balance_report.py --seeds 20` (seeds 42..61): all working → 20/20 survived, 6.0 alive, end food 19,
  wood 46, tools 3; 0/20 harmed in the first 10 days (2/20 show a late one-off "health deficit ≥ 30" day when two
  injuries coincide). farming / woodcutting / smithing idle → 20/20 collapsed (median first harm day 2).
  healing idle → 20/20 harmed ≤ 10 days (median 2.5; several seeds lose villagers later). foraging idle → 20/20
  harmed ≤ 10 days (median 7; the herb jar runs dry around day 4).
- Food equilibrium: two tooled farmers 30/day vs need 24, spoilage 25 %/night → stock settles at ≈ 6 × 0.75 / 0.25 ≈ 18–19.
  Wood: 15/day produced, 12 burned as firewood, ~2.25 in tool handles → +0.75/day, ends ~46.
- Hunger: fed −25, unfed +50 → a villager fed less than 2/3 of nights drifts; harm starts at hunger 50 (−5/night),
  starvation at 100 (−15). With `roll_order` sharing the same tail (v06, v05, …) is unfed every night, so hunger,
  harm, weakness (work output ×(1 − hunger/100)), starvation, migration (4 hungry nights at 100) and death accumulate.
- `equal` sharing with a 17 % shortfall (consumption ×1.5) still has no lasting hunger effect (delta ≈ −13/night);
  it only bites below ~2/3 supply. `random` (the old rotation) lets a 90 %-fed village live forever → kept only for comparison.
- Healer: injuries are wounds (12 % per physical action, ≈ 1.2/day at default); herbs mend wounds only. Without a healer
  (or without a forager → empty herb jar) wounds heal at +3/night (fed, hunger 0), so health erodes to 60–90 and
  low-health villagers (< 40) rest, cutting output (downward spiral).
- Seed 15 evidence: consumption ×1.5 → unfed from day 5, harm day 5, starvation day 6, first departure day 9,
  collapsed (2 alive); ×2.0 → collapsed day 19, all 6 gone; ×1.75 (sustained ~40 % shortage) → collapsed 20/20,
  first death/departure day 7.
- `food empty` counts as harm only from day 2 (day 1 may legitimately end at 0 after eating everything).

## Open questions
None blocking M1. Deferred: 2D view technology (D-022, decide at M5 start). For M2: whether `deepseek-v4.1-flash` accepts `reasoning_effort` (handled with a 400 fallback) and the real token cost per call (measure in the M2.7 smoke run).

## Ideas backlog
- Seasons as a recurring calendar (winter as a season, not only a crisis).
- `--export summary` markdown digest of a run.
- Per-villager "day summary" cards for cheap long-run recall.
