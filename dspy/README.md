# CanCan DSPy harness — board prompting loop optimizer

DSPy 3.5.0, installed 2026-11-18 in `.venv/` (Zack's order: install +
wire NOW regardless; board tooling, exempt from the Rust-first rule by
his explicit order). Optimizes the board's 16 loaded touch-phrases
(4 broads × 4 play ways) against board traces.

## Layout

- `.venv/` — DSPy 3.5.0 + deps (dspy-ai). No litellm: DSPy 3.5 uses its
  native lm15 engine; DeepSeek runs through a custom engine.
- `lm_deepseek.py` — DeepSeek chat via the authd surrogate (never a raw
  key), wrapped as a DSPy 3.5 custom engine. Model deepseek-flash.
- `lm_config.py` — LM selection: DeepSeek surrogate first, then Gemini,
  then Mistral (key files in ~/workspace/keys/, env vars in-process
  only). ai-router is NOT in the chain: probed 2026-11-18, its only
  configured lane returns HTTP 410 EOL (BLOCKER-1).
- `signatures.py` — `GeneratePhrase` DSPy signature.
- `voice.py` — voice doctrine (STYLE-PROFILE.md + FULLY 18+ order),
  dancers, ways, lane playbooks, rubric lexicons.
- `metric.py` — deterministic rubric (playbook/way/voice/length/
  distinctness/banned-words) + `outcome_stats` (refire success per
  phrase from traces).
- `traces.py` — trace store loader (traces.jsonl).
- `traces.jsonl` — seed traces: all 53 refire requests (7 canonicals
  verbatim, 46 dupes via template + duplicate_of). See
  traces-provenance.json.
- `baseline-phrases.json` — the 16 canonical live phrases + 16
  specials, verbatim from WHIP-UX-2026-11-18.md.
- `optimize.py` — the optimization pass (generate K candidates per
  slot, rubric-score, keep best). Writes runs/candidates-<ts>.json +
  runs/report-<ts>.md, plus candidates-latest.json / report-latest.md.
- `run_optimization.sh` — one-shot runner (used by the eventd watch).
- `build_graph.py` — builds `dspy-graph.json` (typed-traits-v1) from
  the latest run + traces; run after each optimization pass.
- `dspy-graph.json` — the graphed work (install, harness, LM chain,
  traces, watch, pass results).
- `runs/` — run outputs + logs.

## Scores: what is real

- Rubric scores are real deterministic measurements of phrase text.
- Outcome rate per phrase is UNMEASURABLE on the seed traces: 0/53 rows
  carry a phrase (all predate the 16-phrase deployment). The metric
  function is wired and starts returning numbers once live touches
  carry phrases. Never present rubric scores as outcome measurements.

## Method

Generate-and-select against the deterministic rubric — NOT MIPROv2 /
BootstrapFewShot, which need labeled per-phrase outcomes that do not
exist yet. Once traces carry phrase-attributed outcomes, slot a
teleprompter into optimize.py (signature + metric already fit).

## Monitor (event-driven, no polling cron)

- eventd watch `cancan-dspy` on `traces.jsonl`: when the trace file
  changes, run `./run_optimization.sh` (debounce 300s, timeout 1800s).
- GAP (honest): the trace pull itself is agent-side — the board's
  refire_requests live in the Space's app.db, which eventd cannot
  watch and which emits no event on new refire. Refresh path: an agent
  pulls list_refire_requests via the artifact tool and appends new
  rows to traces.jsonl; the watch fires the optimizer from there.
  Closing the gap needs a board-side emit (a board edit, separate
  step — not this harness).

## Run it

```bash
cd ~/workspace/cancan-broads/dspy
./run_optimization.sh            # full pass: 16 slots x 3 candidates
./run_optimization.sh --no-lm    # score baselines only, no LM calls
./run_optimization.sh --slots factory/tickle,factory/whip
                                 # re-run only those slots; others
                                 # carried over from candidates-latest.json
```

Pacing: DeepSeek <=6 RPM/process (11s between calls). 429/402 = hard
stop, partial outputs still written, exit 3.

## Run history

- 20261119T015626Z (first pass): 15/16 slots with a best, 10/16 beat
  baseline on rubric. 9/48 calls errored (empty JSON parse) and 25
  responses truncated — max_tokens=1024 was too small: deepseek-flash
  reasons inside the DSPy JSON-adapter output. factory/tickle got no
  candidate. Fix: default max_tokens 8192 (DeepSeek max output; 4096
  still truncated 3 calls in the interrupted re-run) + `--slots`
  targeted re-run with merge (see optimize.py docstring).
- 20261119T021745Z (targeted re-run, 5 slots): killed by a runtime
  restart ~02:23Z after ~11 calls; wrote no outputs (optimize.py
  writes only at the end), candidates-latest.json untouched. Tee log
  kept at runs/optimize-20261119T021745Z.log.
- 20261119T022420Z (targeted re-run, 5 slots, max_tokens 8192):
  COMPLETE. 16/16 slots with a best, 12/16 beat baseline on rubric,
  0 errors, 0 truncation warnings. Merged from 20261119T015626Z.
  factory/tickle 0.7→1.0, factory/stroke 0.85→1.0, factory/whip
  0.85→1.0. factory/slap best 0.85 still loses to its 0.9 baseline —
  the baseline stands there. 3 ties (embeds/whip 1.0, ingest/slap
  0.9, ops/slap 0.9).
- 20261120T021547Z (D2 re-run, go-ahead-sweep lane D2): baselines =
  the 16 LIVE 18+ phrases (baseline-phrases-18plus.json, WHIP-UX
  Edit 3), 18+ gate added (candidate explicit_count >= slot baseline
  count, min 1; EXPLICIT_WORDS, word-boundary). First full attempt
  killed by a runtime restart at ~3m49s, wrote nothing (same failure
  shape as 021745Z); re-launched clean. 15/16 slots with a best,
  9/16 beat baseline; embeds/slap got NO candidate (3/3 gate-fails
  vs floor 5). 0 errors, 0 hard stop.
- 20261120T022654Z (D2 targeted re-run, embeds/slap x6, merged from
  021547Z): COMPLETE. 16/16 slots with a best, 10/16 beat baseline
  on rubric (5 ties at 1.0, factory/whip loses 0.95 < 1.0). 51
  candidates total, 23 gate-fails, 0 errors. LM deepseek-flash
  throughout; Gemini NOT used (key died ~02:17Z Nov 20, HTTP 401
  ACCOUNT_STATE_INVALID — parent heads-up; the chain never fell
  through to it). Payload: go-ahead-sweep/lanes/lane-d2-payload.json.

## Defects found while building

- deepseek-chat CLI hardcodes a STALE helper path
  (/opt/muse/skills/custom-connector-setup/templates/skill/bin — does
  not exist). Live path is /opt/muse/skills/custom-connector-setup/bin.
  This harness uses the live path; the CLI itself is untouched.
- ai-router: GET /v1/models 404; POST /v1/chat/completions with its
  only configured model returns HTTP 410 EOL. Dead for generation.
- max_tokens=1024 truncates DSPy 3.5 JSON-adapter output from
  deepseek-flash (reasoning lives inside the JSON): 25/48 truncated,
  9/48 fatal on the first pass. 4096 still truncated 3 calls. Default
  is 8192 now (DeepSeek max output).
