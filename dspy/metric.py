"""Deterministic scoring for CanCan phrases + the outcome metric.

Two scores, kept strictly separate (never collapsed):
  1. rubric_score — deterministic, computed from the phrase text alone.
     This is what the first optimization pass can actually measure.
  2. outcome_rate — refire success per phrase from board traces
     (resolved outcomes / total touches carrying that phrase). On the
     seed traces this is None everywhere: all 53 rows have phrase=null
     (the 16 phrases shipped after the burst). The metric function is
     wired; it starts returning numbers once live touches carry phrases.

Rubric weights (sum 1.0):
  playbook 0.30 (3 lane keyword groups x 0.10)
  way flavor 0.15 (any way marker present)
  voice 0.25 (first person 0.10 + commanding verb 0.05 + heat word 0.10)
  length 0.10 (60-450 chars full; 30-60 or 450-600 half; else 0)
  distinctness 0.10 (max Jaccard vs the other 15 < 0.45 full; <0.6 half)
  banned words 0.10 (none full; -0.05 per hit, floor 0)
"""

import re

from voice import (
    BANNED_WORDS,
    COMMANDING_VERBS,
    EXPLICIT_WORDS,
    HEAT_WORDS,
    LANE_PLAYBOOK,
    WAY_MARKERS,
)

FIRST_PERSON = re.compile(r"\b(i|i'm|i've|i'll|me|my|mine)\b", re.IGNORECASE)

_EXPLICIT_RES = [
    re.compile(r"\b" + re.escape(w) + r"\b", re.IGNORECASE)
    for w in EXPLICIT_WORDS
]


def explicit_count(phrase):
    """18+ explicitness: distinct EXPLICIT_WORDS markers, word-boundary
    matched (substring matching false-positives on 'pass'/'shard').
    Returned as (count, hits). A gate input, not a rubric component —
    the rubric weights are unchanged so scores stay comparable."""
    hits = [w for w, rx in zip(EXPLICIT_WORDS, _EXPLICIT_RES) if rx.search(phrase)]
    return len(hits), hits


def _tokens(text):
    return set(re.findall(r"[a-z0-9'.]+", text.lower()))


def jaccard(a, b):
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _group_hit(text, group):
    low = text.lower()
    return any(tok.lower() in low for tok in group)


def score_phrase(phrase, lane, way, others=()):
    """Score one phrase. `others` = the other slots' phrases (distinctness).

    Returns {"score": float 0..1, "breakdown": {...}}.
    """
    low = phrase.lower()
    breakdown = {}

    # Playbook: 3 groups x 0.10.
    groups = LANE_PLAYBOOK[lane]["groups"]
    hits = sum(1 for g in groups if _group_hit(phrase, g))
    breakdown["playbook"] = round(0.30 * hits / len(groups), 4)

    # Way flavor: any marker.
    breakdown["way"] = 0.15 if any(m in low for m in WAY_MARKERS[way]) else 0.0

    # Voice: first person + commanding verb + heat word.
    voice = 0.0
    if FIRST_PERSON.search(phrase):
        voice += 0.10
    if any(re.search(rf"\b{v}\b", low) for v in COMMANDING_VERBS):
        voice += 0.05
    if any(w in low for w in HEAT_WORDS):
        voice += 0.10
    breakdown["voice"] = round(voice, 4)

    # Length.
    n = len(phrase)
    if 60 <= n <= 450:
        breakdown["length"] = 0.10
    elif 30 <= n < 60 or 450 < n <= 600:
        breakdown["length"] = 0.05
    else:
        breakdown["length"] = 0.0

    # Distinctness vs others.
    if others:
        worst = max(jaccard(phrase, o) for o in others)
    else:
        worst = 0.0
    breakdown["distinctness"] = 0.10 if worst < 0.45 else (0.05 if worst < 0.6 else 0.0)
    breakdown["max_jaccard"] = round(worst, 4)

    # Banned words.
    found = [w for w in BANNED_WORDS if w in low]
    breakdown["banned"] = max(0.0, 0.10 - 0.05 * len(found))
    breakdown["banned_hits"] = found

    # 18+ explicitness (measured, not scored — the gate in optimize.py
    # compares this against the slot baseline's count).
    n_explicit, explicit_hits = explicit_count(phrase)
    breakdown["explicit"] = n_explicit
    breakdown["explicit_hits"] = explicit_hits

    score = sum(
        breakdown[k]
        for k in ("playbook", "way", "voice", "length", "distinctness", "banned")
    )
    return {"score": round(score, 4), "breakdown": breakdown}


def outcome_stats(traces):
    """Per-phrase refire success from traces.

    Returns {phrase: {"n": int, "resolved": int, "rate": float|None}}.
    Only traces with a non-null phrase count. On the seed set this is
    empty (all 53 rows predate phrase deployment) — that emptiness is
    the honest measurement, not a gap to paper over.
    """
    stats = {}
    for t in traces:
        phrase = t.get("phrase")
        if not phrase:
            continue
        entry = stats.setdefault(phrase, {"n": 0, "resolved": 0})
        entry["n"] += 1
        if t.get("status") == "resolved":
            entry["resolved"] += 1
    for entry in stats.values():
        entry["rate"] = round(entry["resolved"] / entry["n"], 4) if entry["n"] else None
    return stats
