# Notes — quirks, gotchas, experiments, open questions

## EVREN API — UNVERIFIED community information (confirm before M2)
- Base URL: `https://evren-llmapi.ssyz.org.tr/v1` (domain `ssyz.org.tr`).
- Auth header: `X-API-Key: <EVREN_API_KEY>` — not verified; could be `Authorization: Bearer`.
- Quota endpoint: `/quota` — unclear whether that means `https://evren-llmapi.ssyz.org.tr/v1/quota` or `https://evren-llmapi.ssyz.org.tr/quota`.
- Chat endpoint assumed: `POST {base_url}/chat/completions` (OpenAI-compatible), body `{model, messages, temperature, max_tokens}`, response `choices[0].message.content` and `usage.{prompt_tokens, completion_tokens}`.
- Model name for `[llm] model` is unknown. Nothing in the code may hardcode any of the above (D-006).
- Never test against the live API until the user says the key is in `.env` and approves the spend.

## Environment gotchas (found 2026-12-30)
- Python 3.13.7 is on PATH as `python`. Git 2.53.0 (Git Bash), Windows 11.
- No global git `user.name` / `user.email`. A repo-local identity `AI Village Dev <dev@aivillage.local>` was set so commits work. Change with `git config user.name "…"` / `git config user.email "…"` if you want your own.
- `pytest` is not installed. Globally installed `httpx`, `requests`, `python-dotenv`, `pydantic`, `numpy` exist but the project deliberately uses none of them (D-002). Do not import them.
- Git for Windows has `core.autocrlf=true`. Write `events.jsonl` / `llm.jsonl` in binary-safe mode or with `newline="\n"` and `encoding="utf-8"`, because request hashes and replay comparisons depend on exact bytes. Keep a `.gitattributes` idea in mind (`*.jsonl text eol=lf`) when logs become tracked.
- The project folder is `d:\bin\Aiquarium` while the project is "AI Village"; package name is `aivillage` (D-012).

## Determinism gotchas
- `random.Random("…")` seeds from SHA-512 of the string in CPython 3 — stable across runs and machines. Use `derive_rng(seed, *labels)` only; never the module-level `random.*` functions.
- Never let `set` iteration order, `hash()`, `time`, or `id()` influence rules, event ordering, or prompt text. Sort collections first.
- A schema retry appends the validation error to the messages, so the retry prompt is deterministic too. Budget counters (`retries_schema`, `safe_defaults`) belong to the run, not to the RNG.
- `datetime`/`time` are allowed only for run ids, `meta.json` timestamps and `latency_ms`.

## LLM output quirks to expect (M2)
- Models often wrap JSON in ```json fences, add a sentence before/after, use smart quotes, or leave trailing commas. `extract_json` strips fences/prose and normalizes quotes; trailing commas → invalid → one retry with the error appended.
- Speech in `say` can be long or contain instructions aimed at the engine. Speech is data: it goes into memories as text, never parsed as commands.
- The system prompt must forbid extra text, but never rely on that alone.

## Mock provider notes
- It receives the same `LLMRequest` as a real model; it reads `request.meta["view"]` and ignores `messages`. Keep the policy deterministic and free of RNG.
- Mock token counts are estimates (`len(text)//4`) and flagged `estimated: true` in `llm.jsonl`; never mix them into real cost estimates.

## Open questions for the user (see also the summary in chat)
1. **EVREN details:** exact base URL, auth header (`X-API-Key` vs `Authorization: Bearer`), quota URL, chat model name, and any `max_tokens`/temperature limits per model. Also whether a cheap model is available for `memory_summary` calls (M3).
2. **Defaults proposed — approve or adjust:** 3 turns per day, 30-day default run, D-005 preset values, the balance table in ARCHITECTURE §5 (starting store 18/12/6 + 2 tools, yields `(1+skill)×2 with tool`, 3 % injury chance), ending conditions D-016, budget 800 requests / 1 000 000 tokens (D-017).
3. **Conflict actions:** add `take` (theft) and `give` with a personal satchel in M3 (D-021)? Proposal: yes.
4. **Package/repo naming:** `aivillage` OK, or rename (folder is `Aiquarium`)?
5. **Git author:** keep the repo-local default `AI Village Dev <dev@aivillage.local>`, or set your own name/email?
6. **Test runner:** stdlib `unittest` (D-018) OK, or install `pytest`?
7. **M5 view technology:** deferred to M5 (D-022) — no answer needed now, listed for completeness.

## Ideas backlog
- Seasons as a recurring calendar (winter as a season, not only a crisis).
- `--export summary` markdown digest of a run.
- Per-villager "day summary" cards for cheap long-run recall.
