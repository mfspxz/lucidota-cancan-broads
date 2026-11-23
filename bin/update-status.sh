#!/usr/bin/env bash
# THE CANCAN BROADS — live status snapshot updater
# Reads REAL workspace state only. Unknown stays unknown. Never faked.
# Output: ~/workspace/cancan-broads/status.json (atomic tmp+mv).
# The agents[] list is NOT filled here — the refresh cron agent merges it
# from subagent.list after running this script (see SCHEMA.md).
set -u

BASE="$HOME/workspace/cancan-broads"
OUT="$BASE/status.json"
PREV="$BASE/status-prev.json"
TMP="$BASE/.status.json.tmp"
FACTORY="$HOME/workspace/organelle/factory/jobs"
EMBED_WORK="$HOME/workspace/drive-archive-embed/work"
LEDGER_DIR="$HOME/ledger"
DB="$EMBED_WORK/state-2026-11-18.sqlite"
BUILD_LEDGER="$HOME/workspace/drive-archive-embed/BUILD_LEDGER.md"

now_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)
now_cst=$(TZ=America/Edmonton date '+%Y-%m-%d %H:%M %Z')
now_epoch=$(date +%s)

jnull() { echo "null"; }

# ---------- factory ----------
jobs_json="[]"
fact_jobs_total=0; fact_units_total=0; fact_units_done=0; fact_units_failed=0
wire_jobs_total=0; wire_units_total=0; wire_units_done=0; wire_units_failed=0
if [ -d "$FACTORY" ]; then
  tmp_jobs=$(mktemp "$BASE/.tmpjobs.XXXXXX")
  for sj in "$FACTORY"/*/state.json; do
    [ -f "$sj" ] || continue
    job=$(basename "$(dirname "$sj")")
    u_total=$(jq -r '.units | length' "$sj" 2>/dev/null || echo 0)
    u_done=$(jq -r '[.units[] | select(.status=="done")] | length' "$sj" 2>/dev/null || echo 0)
    u_failed=$(jq -r '[.units[] | select(.status=="failed")] | length' "$sj" 2>/dev/null || echo 0)
    receipt="$(dirname "$sj")/assembly/receipt.json"
    [ -f "$receipt" ] || receipt="$(dirname "$sj")/receipt.json"
    if [ -f "$receipt" ]; then
      # test_pass is a BOOLEAN in receipts — pass as raw JSON, never tonumber
      tp_json=$(jq -c '.test_pass // null' "$receipt" 2>/dev/null || echo "null")
      phash=$(jq -r '.plan_hash // empty' "$receipt" 2>/dev/null | cut -c1-12 || true)
    else
      tp_json="null"; phash=""
    fi
    jq -n --arg id "$job" --argjson total "$u_total" --argjson done "$u_done" \
      --argjson failed "$u_failed" \
      --argjson tp "$tp_json" --arg ph "$phash" \
      '{id:$id, units_total:$total, units_done:$done, units_failed:$failed,
        test_pass:$tp,
        plan_hash:(if $ph=="" then null else $ph end)}' >> "$tmp_jobs"
    fact_jobs_total=$((fact_jobs_total+1))
    fact_units_total=$((fact_units_total+u_total))
    fact_units_done=$((fact_units_done+u_done))
    fact_units_failed=$((fact_units_failed+u_failed))
    case "$job" in
      etl-wire-*)
        wire_jobs_total=$((wire_jobs_total+1))
        wire_units_total=$((wire_units_total+u_total))
        wire_units_done=$((wire_units_done+u_done))
        wire_units_failed=$((wire_units_failed+u_failed))
        ;;
    esac
  done
  jobs_json=$(jq -s '.' "$tmp_jobs" 2>/dev/null || echo "[]")
  # VALIDITY GATE (2026-11-20): the overlay outage EPERMs the per-job
  # appends above while the in-shell counters stay correct, so jq -s
  # silently yields [] for a non-empty factory. Refuse to publish a
  # snapshot whose job array does not match the counted total.
  jobs_len=$(printf '%s' "$jobs_json" | jq -r 'length' 2>/dev/null || echo 0)
  if [ "$fact_jobs_total" -gt 0 ] && [ "$jobs_len" -ne "$fact_jobs_total" ]; then
    echo "update-status.sh: jobs assembly DEGRADED ($jobs_len entries for $fact_jobs_total jobs) — refusing to publish" >&2
    rm -f "$tmp_jobs"
    exit 1
  fi
  rm -f "$tmp_jobs"
fi
wire_all_done="false"
if [ "$wire_jobs_total" -gt 0 ] && [ "$wire_units_done" -eq "$wire_units_total" ] && [ "$wire_units_failed" -eq 0 ]; then
  wire_all_done="true"
fi
fact_all_done="false"
if [ "$fact_jobs_total" -gt 0 ] && [ "$fact_units_done" -eq "$fact_units_total" ] && [ "$fact_units_failed" -eq 0 ]; then
  fact_all_done="true"
fi

# ---------- embed pass ----------
embed_target=249381
embed_done=0; embed_last_change_epoch=0
shards_json="[]"
if [ -d "$EMBED_WORK" ]; then
  tmp_shards=$(mktemp "$BASE/.tmpshards.XXXXXX")
  for i in 0 1 2 3 4 5; do
    # Prefer the finished shard (embed6_outN.jsonl) when it exists;
    # shards 0 and 4 finished Nov 20 and have no .tmp left.
    f="$EMBED_WORK/embed6_out${i}.jsonl"
    [ -f "$f" ] || f="$EMBED_WORK/embed6_out${i}.jsonl.tmp"
    if [ -f "$f" ]; then
      lines=$(wc -l < "$f" | tr -d ' ')
      mt=$(stat -c %Y "$f" 2>/dev/null || echo 0)
      mt_iso=$(date -u -d "@$mt" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || echo null)
    else
      lines=0; mt=0; mt_iso=null
    fi
    embed_done=$((embed_done+lines))
    [ "$mt" -gt "$embed_last_change_epoch" ] && embed_last_change_epoch=$mt
    jq -n --argjson shard "$i" --argjson lines "$lines" --argjson mtime_epoch "$mt" \
      --arg mtime_utc "$mt_iso" \
      '{shard:$shard, lines:$lines, mtime_epoch:$mtime_epoch,
        mtime_utc:(if $mtime_utc=="null" then null else $mtime_utc end)}' >> "$tmp_shards"
  done
  shards_json=$(jq -s '.' "$tmp_shards" 2>/dev/null || echo "[]")
  # VALIDITY GATE (2026-11-20): same EPERM failure mode as jobs — the
  # per-shard appends can die while embed_done counts correctly. The
  # loop always writes 6 shards when EMBED_WORK exists; refuse a
  # snapshot whose shard array is short while embed work exists.
  shards_len=$(printf '%s' "$shards_json" | jq -r 'length' 2>/dev/null || echo 0)
  if [ "$embed_done" -gt 0 ] && [ "$shards_len" -ne 6 ]; then
    echo "update-status.sh: shards assembly DEGRADED ($shards_len entries, embed_done $embed_done) — refusing to publish" >&2
    rm -f "$tmp_shards"
    exit 1
  fi
  rm -f "$tmp_shards"
fi
if [ "$embed_last_change_epoch" -gt 0 ]; then
  embed_last_change=$(date -u -d "@$embed_last_change_epoch" +%Y-%m-%dT%H:%M:%SZ)
  embed_idle_s=$((now_epoch - embed_last_change_epoch))
else
  embed_last_change=null; embed_idle_s=null
fi
embed_pct=$(awk -v d="$embed_done" -v t="$embed_target" 'BEGIN{printf "%.2f", (t>0? d/t*100 : 0)}')
workers_py=$(pgrep -f "[n]v_embed.py" 2>/dev/null | wc -l | tr -d ' ')
workers_rs=$(pgrep -f "[n]v-embed" 2>/dev/null | wc -l | tr -d ' ')
workers_alive=$((workers_py + workers_rs))

# embed rate from previous snapshot
embed_rate=null
if [ -f "$PREV" ]; then
  prev_done=$(jq -r '.embed.done // empty' "$PREV" 2>/dev/null || true)
  prev_ts=$(jq -r '.generated_utc // empty' "$PREV" 2>/dev/null || true)
  if [ -n "$prev_done" ] && [ -n "$prev_ts" ]; then
    prev_epoch=$(date -d "$prev_ts" +%s 2>/dev/null || echo 0)
    dt=$((now_epoch - prev_epoch))
    if [ "$dt" -gt 0 ]; then
      embed_rate=$(awk -v d="$embed_done" -v p="$prev_done" -v s="$dt" 'BEGIN{printf "%.2f", (d-p)/s*60}')
    fi
  fi
fi

# follow-up pass (separate from the 249,381)
followup_total=0
for f in "$EMBED_WORK"/followup_shard*.jsonl; do
  [ -f "$f" ] || continue
  followup_total=$((followup_total + $(wc -l < "$f" | tr -d ' ')))
done

# ---------- ledger ----------
ledger_total=0
for lf in "$LEDGER_DIR"/ledger-*.jsonl; do
  [ -f "$lf" ] || continue
  ledger_total=$((ledger_total + $(wc -l < "$lf" | tr -d ' ')))
done
latest_ledger=$(tail -8 "$LEDGER_DIR"/ledger-0001.jsonl 2>/dev/null | jq -s -c '[.[] | {seq:(.seq // null), ts:(.ts // null), actor:(.actor // null), summary:(.summary // null)}]' 2>/dev/null || echo "[]")
# match on the SUMMARY field only (raw-line grep false-positives on other fields);
# (.summary // "") guards entries with a null/missing summary (test on null aborts jq)
latest_embed_entry=$(tail -400 "$LEDGER_DIR"/ledger-0001.jsonl 2>/dev/null | jq -s -c '[.[] | select((.summary // "") | test("embed"; "i"))] | if length == 0 then null else (last | {seq:(.seq // null), ts:(.ts // null), summary:(.summary // null)}) end' 2>/dev/null || echo "null")
latest_wiring_entry=$(tail -400 "$LEDGER_DIR"/ledger-0001.jsonl 2>/dev/null | jq -s -c '[.[] | select((.summary // "") | test("wir(e|ing)"; "i"))] | if length == 0 then null else (last | {seq:(.seq // null), ts:(.ts // null), summary:(.summary // null)}) end' 2>/dev/null || echo "null")
[ -z "$latest_embed_entry" ] && latest_embed_entry="null"
[ -z "$latest_wiring_entry" ] && latest_wiring_entry="null"

# ---------- build ledger ----------
if [ -f "$BUILD_LEDGER" ]; then
  bl_mtime=$(stat -c %Y "$BUILD_LEDGER" 2>/dev/null || echo 0)
  bl_mtime_iso=$(date -u -d "@$bl_mtime" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || echo null)
  bl_line=$(grep -iE 'wiring totals|122 units|714' "$BUILD_LEDGER" 2>/dev/null | tail -1 | sed 's/^[[:space:]]*//;s/[[:space:]]*$//' | head -c 300)
else
  bl_mtime=0; bl_mtime_iso=null; bl_line=""
fi

# ---------- working DB (read-only, counts only) ----------
db_count() { # $1 = table
  timeout 15 sqlite3 "file:$DB?mode=ro" "SELECT COUNT(*) FROM $1;" 2>/dev/null | tr -d ' ' || echo ""
}
db_chunks=$(db_count chunks); db_embeddings=$(db_count embeddings)
db_sources=$(db_count sources); db_conversations=$(db_count conversations)
db_messages=$(db_count messages)
queue_json="[]"
if [ -f "$DB" ]; then
  queue_json=$(timeout 15 sqlite3 "file:$DB?mode=ro" "SELECT state, COUNT(*) FROM embedding_queue GROUP BY state;" 2>/dev/null \
    | awk -F'|' '{printf "{\"state\":\"%s\",\"count\":%s}\n", $1, $2}' | jq -s '.' 2>/dev/null || echo "[]")
fi
num_or_null() { case "$1" in ''|*[!0-9]*) echo "null";; *) echo "$1";; esac; }

# ---------- phase A proof / rust ports / tasker / site / goals / eventd ----------
phase_a_exists="false"; phase_a_tests=0
if [ -d "$HOME/workspace/ingest-etl/phase-a-proof" ]; then
  phase_a_exists="true"
  phase_a_tests=$(grep -rc '#\[test\]' "$HOME/workspace/ingest-etl/phase-a-proof/src" 2>/dev/null | awk -F: '{s+=$2} END{print s+0}')
fi
merge_rs="false"; [ -d "$HOME/workspace/ingest-etl/merge-embeddings" ] && merge_rs="true"
nvembed_rs="false"; [ -d "$HOME/workspace/ingest-etl/nv-embed" ] && nvembed_rs="true"
tasker_exists="false"; [ -f "$HOME/workspace/tasker-messenger/Messenger-Outbox.prj.xml" ] && tasker_exists="true"
# 25s cap, not 8s (refire #54, 2026-11-19): TLS via the egress proxy takes
# 5-7.7s and TTFB up to ~10.5s, so the 8s cap flapped 000/200 on a healthy
# site (3 of 5 probes timed out 01:56Z while the site answered 200/25KB).
site_code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 25 https://cutecity.cc/ 2>/dev/null || echo "unknown")
goals_total=$(find "$HOME/workspace/goals" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')
eventd_alive=$(pgrep -f "[e]ventd" 2>/dev/null | wc -l | tr -d ' ')

# ---------- five tasks ----------
# T1: done iff all wiring jobs done AND phase-a-proof exists.
# Verification state comes from the LEDGER: a "TASK 1 CLOSED" entry means the
# parent closed it; otherwise the proof is agent-reported green, unverified.
t1_closed_seq=$(tail -400 "$LEDGER_DIR"/ledger-0001.jsonl 2>/dev/null | jq -s -r '[.[] | select((.summary // "") | test("TASK 1 CLOSED"; "i"))] | last | .seq // empty' 2>/dev/null || true)
if [ "$wire_all_done" = "true" ] && [ "$phase_a_exists" = "true" ]; then
  t1_status="done"
  if [ -n "$t1_closed_seq" ]; then
    t1_text="All 16 wiring jobs done (122 units, 0 failed); phase-a-proof crate present ($phase_a_tests tests). Task 1 CLOSED by parent (ledger seq $t1_closed_seq)."
  else
    t1_text="All 16 wiring jobs done (122 units, 0 failed); phase-a-proof crate present. Adapter proof agent-reported green — parent verification pending."
  fi
else
  t1_status="in_progress"
  t1_text="Wiring jobs done: $wire_units_done/$wire_units_total units; phase-a-proof present: $phase_a_exists."
fi
# T2: embed pass.
if [ "$embed_done" -ge "$embed_target" ]; then
  t2_status="done"; t2_text="Embed pass complete: $embed_done/$embed_target."
elif [ "$workers_alive" -gt 0 ]; then
  t2_status="in_progress"; t2_text="$embed_done/$embed_target ($embed_pct%). $workers_alive worker(s) alive."
else
  t2_status="blocked"; t2_text="$embed_done/$embed_target ($embed_pct%). No workers alive — NVIDIA endpoint outage watch; relaunch owned by the embed check chain."
fi
# T3: confirm all done — blocked while T2 incomplete.
if [ "$t2_status" = "done" ]; then
  t3_status="in_progress"; t3_text="Embed pass done; reconcile + verify + receipts outstanding."
else
  t3_status="blocked"; t3_text="Waits on Task 2 (embed pass $embed_pct%)."
fi
# T4: lettered integration programme.
t4_status="in_progress"
t4_text="Phase E partial (nv-embed Rust done; merge-embeddings crate present: $merge_rs). Phases B/C/F wait on gates."
# T5: 8-agent batch — done when drive_markdown_pending == 0 in coverage.json
# (durable file signal; the indexer agent's completion report agrees).
cov_pending=""; cov_indexed=""
if [ -f "$EMBED_WORK/coverage.json" ]; then
  cov_pending=$(jq -r '.counts.drive_markdown_pending // empty' "$EMBED_WORK/coverage.json" 2>/dev/null || true)
  cov_indexed=$(jq -r '.counts.drive_markdown_indexed // empty' "$EMBED_WORK/coverage.json" 2>/dev/null || true)
fi
if [ "$cov_pending" = "0" ]; then
  t5_status="done"
  t5_text="8/8 batch items complete; Drive markdown indexing done (drive_markdown_pending 0, indexed ${cov_indexed:-?}, coverage.json)."
else
  t5_status="in_progress"
  t5_text="7/8 batch items complete per parent report 2026-11-18; Drive indexer agent outstanding (drive_markdown_pending ${cov_pending:-unknown}, DB chunks $db_chunks)."
fi

# ---------- lanes ----------
lane_embeds_status="$t2_status"
if [ "$fact_units_failed" -gt 0 ]; then
  lane_factory_status="attention"
elif [ "$fact_all_done" = "true" ]; then
  lane_factory_status="done"
else
  lane_factory_status="in_progress"
fi
lane_ingest_status="in_progress"
lane_ops_status="in_progress"

# ---------- assemble ----------
jq -n \
  --arg generated_utc "$now_utc" --arg generated_cst "$now_cst" \
  --argjson five_tasks "$(jq -n \
    --arg s1 "$t1_status" --arg t1 "$t1_text" \
    --arg s2 "$t2_status" --arg t2 "$t2_text" \
    --arg s3 "$t3_status" --arg t3 "$t3_text" \
    --arg s4 "$t4_status" --arg t4 "$t4_text" \
    --arg s5 "$t5_status" --arg t5 "$t5_text" \
    '[{n:1,name:"Wire all 122 organelles + test",status:$s1,evidence:$t1},
      {n:2,name:"NVIDIA squad: finish ALL true embeds",status:$s2,evidence:$t2},
      {n:3,name:"Confirm all done (reconcile + verify + receipts)",status:$s3,evidence:$t3},
      {n:4,name:"Lettered tasks: integration programme A–F",status:$s4,evidence:$t4},
      {n:5,name:"8-agent batch items",status:$s5,evidence:$t5}]')" \
  --argjson embed "$(jq -n \
    --argjson done "$embed_done" --argjson target "$embed_target" --arg pct "$embed_pct" \
    --argjson alive "$workers_alive" --argjson shards "$shards_json" \
    --arg last_change "$embed_last_change" --argjson idle_s "${embed_idle_s:-null}" \
    --arg rate "${embed_rate:-null}" --argjson followup "$followup_total" \
    '{done:$done, target:$target, pct:($pct|tonumber), alive_workers:$alive,
      per_shard:$shards, last_change:(if $last_change=="null" then null else $last_change end),
      idle_seconds:$idle_s,
      rate_texts_per_min:(if $rate=="null" then null else ($rate|tonumber) end),
      followup_lines:$followup}')" \
  --argjson factory "$(jq -n \
    --argjson jobs "$jobs_json" \
    --argjson jobs_total "$fact_jobs_total" --argjson units_total "$fact_units_total" \
    --argjson units_done "$fact_units_done" --argjson units_failed "$fact_units_failed" \
    --argjson wire_total "$wire_units_total" --argjson wire_done "$wire_units_done" \
    --argjson wire_failed "$wire_units_failed" --argjson wire_jobs "$wire_jobs_total" \
    --argjson all_done "$fact_all_done" --argjson wire_done_flag "$wire_all_done" \
    '{jobs:$jobs, jobs_total:$jobs_total, units_total:$units_total,
      units_done:$units_done, units_failed:$units_failed,
      wiring:{jobs:$wire_jobs, units_total:$wire_total, units_done:$wire_done, units_failed:$wire_failed},
      all_done:$all_done, wiring_all_done:$wire_done_flag}')" \
  --argjson ledger "$(jq -n \
    --argjson total "$ledger_total" --argjson latest "$latest_ledger" \
    --argjson latest_embed "$latest_embed_entry" --argjson latest_wiring "$latest_wiring_entry" \
    '{total_entries:$total, latest:$latest, latest_embed:$latest_embed, latest_wiring:$latest_wiring}')" \
  --argjson db "$(jq -n \
    --argjson chunks "$(num_or_null "$db_chunks")" \
    --argjson embeddings "$(num_or_null "$db_embeddings")" \
    --argjson sources "$(num_or_null "$db_sources")" \
    --argjson conversations "$(num_or_null "$db_conversations")" \
    --argjson messages "$(num_or_null "$db_messages")" \
    --argjson queue "$queue_json" \
    '{chunks:$chunks, embeddings:$embeddings, sources:$sources,
      conversations:$conversations, messages:$messages, embedding_queue:$queue}')" \
  --argjson build_ledger "$(jq -n --arg line "$bl_line" --arg mtime "$bl_mtime_iso" \
    '{wiring_line:(if $line=="" then null else $line end),
      mtime_utc:(if $mtime=="null" then null else $mtime end)}')" \
  --argjson phase_a "$(jq -n --argjson exists "$phase_a_exists" --argjson tests "$phase_a_tests" \
    '{exists:$exists, test_count:$tests}')" \
  --argjson rust_ports "$(jq -n --argjson merge "$merge_rs" --argjson nvembed "$nvembed_rs" \
    '{merge_embeddings_crate:$merge, nv_embed_crate:$nvembed}')" \
  --argjson ops "$(jq -n \
    --argjson tasker "$tasker_exists" --arg site "$site_code" \
    --argjson goals "$goals_total" --argjson eventd "$eventd_alive" \
    '{tasker_project_exists:$tasker, cutecity_http:(if $site=="unknown" then "unknown" else $site end),
      goals_total:$goals, eventd_procs:$eventd}')" \
  --arg lane_embeds "$lane_embeds_status" --arg lane_factory "$lane_factory_status" \
  --arg lane_ingest "$lane_ingest_status" --arg lane_ops "$lane_ops_status" \
  '{
    generated_utc:$generated_utc, generated_cst:$generated_cst,
    updater:"update-status.sh",
    five_tasks:$five_tasks,
    lanes:[
      {id:"embeds", dancer:"haitian", title:"EMBEDS — NVIDIA squad", status:$lane_embeds},
      {id:"factory", dancer:"caucasian", title:"FACTORY — organelle factory", status:$lane_factory},
      {id:"ingest", dancer:"asian", title:"INGEST — Ouroboros + Drive", status:$lane_ingest},
      {id:"ops", dancer:"native", title:"OPS — Tasker, site, goals", status:$lane_ops}
    ],
    agents:[], agents_fresh:false, agents_merged_utc:null,
    agents_note:"merged by the refresh cron agent from subagent.list after this script runs",
    embed:$embed, factory:$factory, ledger:$ledger, db:$db,
    build_ledger:$build_ledger, phase_a:$phase_a, rust_ports:$rust_ports, ops:$ops
  }' > "$TMP"
jq_status=$?
# GATE (2026-11-20): never publish an empty or invalid snapshot. The
# overlay outage made the assembly jq fail silently; the ungated mv then
# published 0 bytes and the cp clobbered status-prev.json to 0 bytes too.
if [ "$jq_status" -ne 0 ] || [ ! -s "$TMP" ] || ! jq -e . "$TMP" >/dev/null 2>&1; then
  echo "update-status.sh: assembly FAILED (jq exit $jq_status) — keeping previous snapshot" >&2
  rm -f "$TMP"
  exit 1
fi
# Atomic publish; keep previous snapshot for rate computation.
# The prev backup goes through temp+mv so a failed copy can never
# truncate status-prev.json. Only back up a non-empty OUT.
if [ -f "$OUT" ] && [ -s "$OUT" ]; then
  cp "$OUT" "$PREV.tmp" && mv "$PREV.tmp" "$PREV"
fi
if mv "$TMP" "$OUT"; then
  echo "wrote $OUT at $now_utc (embed $embed_done/$embed_target, factory $fact_units_done/$fact_units_total units, ledger $ledger_total entries)"
else
  echo "update-status.sh: publish FAILED (mv $TMP -> $OUT)" >&2
  exit 1
fi
