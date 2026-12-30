# State

**Updated:** 2026-12-30
**Phase:** M1 complete; rebalanced per user feedback (D-030). M2 not started — waiting for the user's go-ahead.

## Current task
None open. On the user's go-ahead, start M2. The first real EVREN smoke run (M2.7) needs the user's approval first (costs credits).

## What works
- Repo: `github.com/FrozedCore/Aiquarium` (public). Author `FrozedCore <246857649+FrozedCore@users.noreply.github.com>`. `gh` is NOT installed; identity came from Git Credential Manager (`git credential-manager github list`), verified via the public GitHub API; the repo was created public through the API. If `gh` is wanted: `winget install --id GitHub.cli` then `gh auth login`.
- Decisions D-023 – D-029 recorded (budget auto caps, data-driven presets + wizard, `aiquarium` name, GitHub workflow, EVREN details, awareness, chronicler).
- M1 code, 278 tests green (`python -m unittest discover -s tests -v`):
  - `config.py` runtime config: `[llm]` provider/base_url/model/temperature/max_tokens/reasoning_effort/request_delay_s/timeouts/retries/`awareness`; `[budget]` auto caps; `[chronicler]` enabled/language/model; `[run]` preset/runs_dir.
  - `presets.py` + `presets/{default,gentle,harsh,famine,small_band,crowded}.toml`: whole game setup as data (run, population, world, night, difficulty, actions, ending); strict load, validation, TOML dump round trip, save/list.
  - `setup_wizard.py`: `run --custom` (31 prompts, validation, save as `presets/<name>.toml`, overwrite check).
  - `world/`: model, population (profession assignment 3–12, names, personalities), actions (extract_json, validate_action, apply_action for produce/craft_tool/heal/rest/talk/idle; automatic tool use, injury), rules (daily need, full-share partial meals, night resolution, damage/death/migration, evaluate_outcome).
  - `llm/`: base protocol, parsing (1 schema retry → `rest`), mock policy (`inactive_professions` hook), replay (request hashes + recording integrity), budget tracker (auto caps scale with run).
  - `agents/prompt.py`: policy view + system prompts for `awareness` unaware/aware (JSON contract in both; PROMPT_VERSION m1-prompt-2).
  - `sim/`: engine (seeded turn order, events, artifacts `meta.json`/`events.jsonl`/`llm.jsonl`/`usage.json`, summaries `day_NN.md`), runlog, replay (offline, verifies events + hashes, uses recorded budget caps).
  - `chronicler.py` (D-029 M1 slice): observer-only code-built facts, Turkish default / English, event-id citations; theft/gift/trade slots reserved for M3.
  - `ui/terminal.py`: village log, quiet mode, usage report, `day_summary` + `print_safe` (ASCII fold on non-UTF-8 pipes; UTF-8 files).
  - `cli.py`: `run` (--preset/--provider/--seed/--days/--population/--custom/--quiet/--awareness/--no-chronicler/--language/--config), `replay`, `summarize`, `presets`.
- D-030 rebalance: spoilage + nightly firewood/cold + accumulating hunger (harm at 50, work output ×(1 − hunger/100)) + wounds (healer mends wounds only) + `forage` (mock shortage reaction) + `sharing` policies (`roll_order` default, `equal`, `hungriest_first`, `random`); defaults retuned (food 30/24/8, farm & gather_wood per_skill 0.75 tool ×2, injury 12 %, rested 3, hunger 25/50, wood 2/person, cold 8, spoilage 0.25/0.25); `scripts/balance_report.py`; M3 sharing proposal recorded in D-030.

## M1 acceptance run (2026-12-30, recorded)
- `python -m aiquarium run --provider mock --days 30` → run `runs/20261230-165404-42-mock` (seed 42, default preset, awareness unaware, chronicler tr):
  `Result: completed | outcome: prosperous | days completed: 30/30 | alive: 6/6 | dead: 0 | left: 0`; store food 234, wood 406, herbs 11, tools 3.
  Usage: 540 requests (= 6 villagers × 3 turns × 30 days), 57 526 + 2 484 = 60 010 estimated tokens; caps 2210 requests / 4 320 000 tokens, not exhausted.
  Artifacts: 1135 events, 540 llm records, 30 summaries (`day_01.md` … `day_30.md`).
- `python -m aiquarium replay 20261230-165404-42-mock --quiet` → `REPLAY OK (1135 events, 540 recorded calls, no API calls)`.
- `python -m aiquarium summarize 20261230-165404-42-mock --no-write --language en` rebuilds the chronicle from `events.jsonl` alone.
- `python -m aiquarium presets` lists the six presets.

## Rebalance verification (D-030, 2026-12-30, after user feedback)
- `python scripts/balance_report.py --seeds 20` (seeds 42..61, mock): all working → 20/20 survived, 6.0 alive, end food 19, wood 46, tools 3; harmed ≤ 10 days 0/20. farming / woodcutting / smithing idle → 20/20 collapsed (median first harm day 2). healing idle → 20/20 harmed ≤ 10 days (median 2.5; alive 5.6). foraging idle → 20/20 harmed ≤ 10 days (median 7; alive 5.8).
  Same script on a `before_v1` preset (reproduces the old engine's events exactly): all working prosperous 20/20, food 234, wood 406; smithing idle survived 20/20, 6.0 alive; woodcutting idle prosperous 20/20 (wood 0); healing idle 1/20 harmed ≤ 10 days; foraging idle 0/20 harmed ≤ 10 days.
- Seed 15: ×1.5 before → survived, 6/6 alive, no harm; after → collapsed (2 alive: 1 dead, 3 left), unfed day 5, starvation day 6, cold day 8, first departure day 9. ×2.0 before → survived, 6 alive; after → collapse day 19, all gone, unfed day 2, starvation day 3, first departure day 6.
- Fixed during the rebalance: `preset_to_dict` / `preset_from_dict` now carry `world.hunger_work_penalty` (a saved preset silently fell back to the default); round-trip test with non-default values added. 316 tests pass.
- The M1 acceptance run above (run 20261230-165404-42-mock; food 234, wood 406) predates D-030 and is kept only as history; the rebalanced default is covered by `tests/test_scenarios.py` and the balance report.

## What is broken / gaps
- EVREN provider is M2 (`run --provider evren` exits 2 with "arrives in M2"); no live API call has been made.

## Exact next step
M2.1 on the user's go-ahead: real prompt builder in `agents/prompt.py` (neutral rules + action catalogue generated from the preset, both awareness framings, snapshot tests), then `llm/evren.py` per D-027, `.env` loader, `quota`, stub-HTTP tests; ask the user before the first paid smoke run.
