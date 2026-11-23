# THE CANCAN BROADS — snapshot schema
`~/workspace/cancan-broads/status.json`, written by `bin/update-status.sh`
(bash + jq + sqlite3, atomic tmp+mv). Previous snapshot kept at
`status-prev.json` for the embed rate (texts/min from `.tmp` deltas).

## Top level
| field | type | meaning |
|---|---|---|
| generated_utc | string ISO | snapshot time, UTC |
| generated_cst | string | snapshot time, America/Edmonton |
| updater | string | "update-status.sh" |
| five_tasks | array[5] | the 5-task sequence (see below) |
| lanes | array[4] | dancer lanes: embeds/haitian, factory/caucasian, ingest/asian, ops/native. Lane status ∈ done / in_progress / blocked / attention (attention = a unit failed and needs eyes) |
| agents | array | active agents — merged by the refresh cron agent from `subagent.list`; the updater writes `[]` |
| agents_fresh | bool | true only after a cron merge in this cycle |
| agents_merged_utc | string\|null | when the agents list was last merged |
| embed | object | embed pass |
| factory | object | factory jobs |
| ledger | object | ledger entries |
| db | object | working DB counts (read-only) |
| build_ledger | object | BUILD_LEDGER.md wiring line + mtime |
| phase_a | object | phase-a-proof crate presence + #[test] count |
| rust_ports | object | merge-embeddings / nv-embed crate presence |
| ops | object | tasker, cutecity.cc, goals, eventd |

## five_tasks[] — {n, name, status, evidence}
status ∈ done / in_progress / blocked. `evidence` is the live derivation text.
- T1 done ⟺ all 16 etl-wire-* jobs done AND `phase-a-proof/` exists.
  Verification state comes from the LEDGER: a "TASK 1 CLOSED" entry (with seq)
  means the parent closed it; otherwise the evidence says agent-reported
  green, parent verification pending — never claim it verified.
- T2 done ⟺ embed done ≥ 249,381. in_progress ⟺ workers alive. blocked ⟺ no
  workers alive (outage watch; relaunch owned by the embed check chain).
- T3 blocked while T2 incomplete; in_progress once T2 is done.
- T4 in_progress: Phase E partial (nv-embed done; merge-embeddings presence
  from disk), B/C/F gated.
- T5 done ⟺ `coverage.json` counts.drive_markdown_pending == 0 (durable file
  signal; the indexer agent's completion report agrees). Otherwise
  in_progress: 7/8 complete per parent report 2026-11-18, indexer outstanding.

## embed — {done, target, pct, alive_workers, per_shard[6], last_change, idle_seconds, rate_texts_per_min, followup_lines}
- done = Σ lines of `embed6_out{0..5}.jsonl.tmp`; target = 249381.
- per_shard[] = {shard, lines, mtime_epoch, mtime_utc}.
- alive_workers = pgrep counts for `[n]v_embed.py` + `[n]v-embed` (bracket
  trick so pgrep never matches itself). The updater NEVER probes the NVIDIA
  endpoint — the embed cron chain owns probing.
- rate_texts_per_min = delta vs status-prev.json, null on first run.
- followup_lines = Σ lines of `followup_shard*.jsonl` (separate pass).

## factory — {jobs[32], jobs_total, units_total, units_done, units_failed, wiring{...}, all_done, wiring_all_done}
- jobs[] = {id, units_total, units_done, units_failed, test_pass|null,
  plan_hash|null} from each `jobs/*/state.json` + `assembly/receipt.json`
  (fallback: `receipt.json` at job root). test_pass is a BOOLEAN in receipts
  (no test-count field exists — counts come from BUILD_LEDGER.md prose).
- wiring = the 16 etl-wire-* jobs only.

## ledger — {total_entries, latest[8], latest_embed|null, latest_wiring|null}
- total_entries = Σ lines of `~/ledger/ledger-*.jsonl`.
- latest[] = {seq, ts, actor, summary} from the tail of ledger-0001.jsonl.
- latest_embed / latest_wiring = last entry in the last 400 lines whose
  SUMMARY matches (embed / wir(e|ing)) — matched on the summary field only,
  never raw-line grep.

## db — {chunks, embeddings, sources, conversations, messages, embedding_queue[]}
Read-only (`mode=ro`), counts only, 15s timeout each. Null on any failure.
embedding_queue[] = {state, count} grouped by `state` (the column is `state`,
NOT `status`).

## ops — {tasker_project_exists, cutecity_http, goals_total, eventd_procs}
- cutecity_http = HTTP code from curl (8s timeout) or "unknown" on failure.
- goals_total = directory count under ~/workspace/goals.
- eventd_procs = pgrep count for `[e]ventd`.

## Refresh flow (snapshot-push)
1. `bin/update-status.sh` runs (cron agent, every ~10 min).
2. Cron agent runs `subagent.list`, builds agents[] =
   {name, task, status, last_activity_age_s, started} and jq-merges it into
   status.json, setting agents_fresh=true and agents_merged_utc=now.
3. Cron agent calls `artifact.invoke_action` `update_snapshot` on the Space
   with the merged snapshot as args.
4. The Space page fetches the stored snapshot on load and polls it (60s).
No `refresh_triggers` on the Space — the builder's refresh agent must never
overwrite snapshots with data it gathers itself.

## Rules
- Unknown stays unknown: missing files → null / "unknown", never invented.
- ACCEPTED vs VERIFIED never collapsed (122 ACCEPTED, 4 VERIFIED — the board
  shows wiring as done/ACCEPTED, never VERIFIED).
- Numbers literal, never inflated.
