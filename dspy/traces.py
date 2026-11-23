"""Trace store for the CanCan DSPy harness.

Source of truth: traces.jsonl in this directory — one JSON object per
board refire request, pulled via the board's list_refire_requests
action. The pull itself is agent-side (artifact actions run through the
Muse tool, not from a shell script); this module only reads the file.

Record fields (superset of the board row):
  id, job_id, lane, touch_type, tool, phrase, status, worker_outcome,
  requested_utc, resolved_utc, outcome_note (verbatim for canonicals;
  reconstructed from the dupe template for dupes), duplicate_of (int or
  null), is_canonical (bool), latency_s (float or null),
  trace_id (sha256 of canonical JSON — stable id, never hash()).

Dupe outcome notes are stored via `duplicate_of` + the shared template
in traces-provenance.json and reconstructed by load_traces(), so the
file stays small without losing information.
"""

import hashlib
import json
import os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
TRACES_PATH = os.path.join(HERE, "traces.jsonl")
DUPE_TEMPLATE = "duplicate of #{n} — audit-probe burst, canonical request already resolved"


def _trace_id(record):
    canonical = json.dumps(record, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _parse_ts(ts):
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def load_traces(path=TRACES_PATH):
    """Load all traces, reconstructing dupe notes + derived fields."""
    traces = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            t = json.loads(line)
            if t.get("duplicate_of") is not None and not t.get("outcome_note"):
                t["outcome_note"] = DUPE_TEMPLATE.format(n=t["duplicate_of"])
            t["is_canonical"] = t.get("duplicate_of") is None
            req, res = _parse_ts(t.get("requested_utc")), _parse_ts(t.get("resolved_utc"))
            t["latency_s"] = (
                round((res - req).total_seconds(), 1)
                if req is not None and res is not None
                else None
            )
            t["trace_id"] = _trace_id(
                {k: v for k, v in t.items() if k != "trace_id"}
            )
            traces.append(t)
    traces.sort(key=lambda t: t["id"])
    return traces


def lane_baseline(traces, lane):
    """Baseline stats for one lane (context for generation, NOT a score)."""
    rows = [t for t in traces if t["lane"] == lane]
    canon = [t for t in rows if t["is_canonical"]]
    lat = [t["latency_s"] for t in canon if t["latency_s"] is not None]
    return {
        "lane": lane,
        "n_total": len(rows),
        "n_canonical": len(canon),
        "n_dupes": len(rows) - len(canon),
        "resolved": sum(1 for t in rows if t.get("status") == "resolved"),
        "mean_canonical_latency_s": round(sum(lat) / len(lat), 1) if lat else None,
        "phrases_seen": sorted({t["phrase"] for t in rows if t.get("phrase")}),
    }


def past_outcomes_text(traces, lane, limit=3):
    """Short trace summary for the generation prompt (canonicals only)."""
    canon = [t for t in traces if t["lane"] == lane and t["is_canonical"]]
    canon.sort(key=lambda t: t["id"])
    lines = []
    for t in canon[:limit]:
        note = (t.get("outcome_note") or "")[:400].replace("\n", " ")
        lines.append(
            f"#{t['id']} {t['job_id']} ({t['touch_type']}, "
            f"{t['latency_s']}s): {note}"
        )
    if not lines:
        return "No canonical refires on this lane yet."
    return "\n".join(lines)
