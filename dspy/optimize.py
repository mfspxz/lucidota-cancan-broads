"""CanCan DSPy optimization pass.

For each of the 16 (lane, way) slots: generate K candidate phrases with
DSPy (ChainOfThought over GeneratePhrase), score each with the
deterministic rubric (metric.py), keep the best. Baselines are scored
on the same rubric so candidate-vs-baseline is apples-to-apples.

What this pass measures honestly:
  - rubric scores for every candidate and every baseline (real numbers).
  - outcome_rate per phrase from traces — None on the seed set (0/53
    rows carry a phrase). The metric is wired; it starts returning
    numbers once live touches carry phrases. Nothing here pretends
    rubric scores are outcome measurements.

Method note: this is generate-and-select against a deterministic
metric, not MIPROv2/BootstrapFewShot — those need labeled per-phrase
outcomes, which do not exist yet. Once traces carry phrase-attributed
outcomes, slot a teleprompter in here (the signature + metric already
fit the DSPy teleprompter interface).

Pacing: DeepSeek <=6 RPM/process per factory routing — default 11s
between LM calls. HTTP 429/402 is a hard stop (partial outputs are
still written, exit 3).

Truncation lesson (run 20261119T015626Z): max_tokens=1024 truncated
the JSON-adapter response on 25/48 calls and killed 9 outright (empty
parse) — deepseek-flash reasons inside the JSON. 4096 still truncated
3 calls in the (interrupted) targeted re-run. Default is 8192 now —
the DeepSeek max output — do not lower it without re-checking the
error rate.

Targeted re-runs: --slots a/b,c/d re-runs only those slots and merges
the result into candidates-latest.json (other slots keep their
candidates verbatim). The merged run file records merged_from.

D2 (2026-11-19, go-ahead-sweep lane D2): --baselines selects the
baseline file (default baseline-phrases.json, the pre-18+ Edit 2 set).
The D2 re-run passes baseline-phrases-18plus.json — the 16 LIVE 18+
phrases from WHIP-UX Edit 3, cross-checked 16/16 against lane-d.md +
lane-d-payload.json. 18+ GATE: a candidate is eligible only if its
explicit_count (metric.explicit_count, EXPLICIT_WORDS, word-boundary)
is >= its slot baseline's count, min 1. Failures are recorded with
score None and the gate numbers, never silently dropped. The rubric
weights are unchanged — the gate is a selection constraint, not a
score component — so D2 scores are comparable to run 20261119T022420Z.
"""

import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import dspy  # noqa: E402
from lm_config import select_lm  # noqa: E402
from metric import explicit_count, outcome_stats, score_phrase  # noqa: E402
from signatures import GeneratePhrase  # noqa: E402
from traces import lane_baseline, load_traces, past_outcomes_text  # noqa: E402
from voice import DANCERS, LANE_PLAYBOOK, VOICE_DOCTRINE, WAYS  # noqa: E402

LANES = ["embeds", "factory", "ingest", "ops"]
WAYS_LIST = ["stroke", "slap", "tickle", "whip"]


def _utcnow():
    return datetime.now(timezone.utc)


def _stamp(dt):
    return dt.strftime("%Y%m%dT%H%M%SZ")


def _clean(text):
    text = (text or "").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    return " ".join(text.split())


def _broad_text(lane):
    d = DANCERS[lane]
    return (
        f"{d['name']} dancer, {d['accent']} accent, {d['pose']} pose, "
        f"register: {d['register']}. {d['voice']}"
    )


def _way_text(way):
    w = WAYS[way]
    return f"{way} ({w['tool']}): {w['flavor']}"


def run(args):
    started = _utcnow()
    run_id = _stamp(started)
    traces = load_traces()
    baselines_path = os.path.join(HERE, args.baselines)
    with open(baselines_path, encoding="utf-8") as fh:
        baseline_doc = json.load(fh)
    baselines = baseline_doc["phrases"]

    # Baseline rubric scores (distinctness vs the other 15 baselines).
    flat_baselines = [
        (lane, way, baselines[lane][way]) for lane in LANES for way in WAYS_LIST
    ]
    baseline_scores = {}
    for lane, way, phrase in flat_baselines:
        others = [p for (l2, w2, p) in flat_baselines if (l2, w2) != (lane, way)]
        baseline_scores[f"{lane}/{way}"] = score_phrase(phrase, lane, way, others)

    outcomes = outcome_stats(traces)
    lane_stats = {lane: lane_baseline(traces, lane) for lane in LANES}

    # Targeted re-run: carry non-wanted slots verbatim from latest.
    all_keys = {f"{lane}/{way}" for lane in LANES for way in WAYS_LIST}
    wanted = None
    merged_from = None
    carried = {}
    if args.slots:
        wanted = {s.strip() for s in args.slots.split(",") if s.strip()}
        bad = wanted - all_keys
        if bad:
            raise SystemExit(f"unknown slot(s): {sorted(bad)}")
        with open(os.path.join(HERE, "candidates-latest.json"),
                  encoding="utf-8") as fh:
            prev = json.load(fh)
        merged_from = prev["run_id"]
        carried = prev["slots"]

    lm_info = {"provider": None, "model": None, "via": None, "probes": []}
    program = None
    if not args.no_lm:
        lm, lm_info = select_lm(
            temperature=args.temperature, max_tokens=args.max_tokens
        )
        dspy.configure(lm=lm)
        program = dspy.ChainOfThought(GeneratePhrase)

    slots = {}
    hard_stop = None
    total_calls = len(wanted or all_keys) * args.candidates if not args.no_lm else 0
    call_idx = 0
    for lane in LANES:
        for way in WAYS_LIST:
            key = f"{lane}/{way}"
            if wanted is not None and key not in wanted:
                slots[key] = carried[key]
                continue
            baseline = baselines[lane][way]
            others_baseline = [
                p for (l2, w2, p) in flat_baselines if (l2, w2) != (lane, way)
            ]
            # 18+ gate floor: this slot's baseline explicit count, min 1.
            base_explicit, _ = explicit_count(baseline)
            gate_floor = max(1, base_explicit)
            slot = {
                "lane": lane,
                "way": way,
                "baseline": baseline,
                "baseline_score": baseline_scores[key],
                "explicit_gate_floor": gate_floor,
                "candidates": [],
                "best": None,
            }
            slots[key] = slot
            if args.no_lm or program is None:
                continue
            for k in range(args.candidates):
                if hard_stop is not None:
                    break
                call_idx += 1
                t0 = time.time()
                try:
                    pred = program(
                        broad=_broad_text(lane),
                        lane=f"{lane}: {LANE_PLAYBOOK[lane]['summary']}",
                        play_way=_way_text(way),
                        voice_notes=VOICE_DOCTRINE,
                        baseline_phrase=baseline,
                        past_outcomes=past_outcomes_text(traces, lane),
                    )
                    phrase = _clean(pred.phrase)
                    special = _clean(pred.special)
                    rationale = _clean(getattr(pred, "rationale", ""))
                    result = score_phrase(phrase, lane, way, others_baseline)
                    # 18+ GATE: candidate must be at least as explicit as
                    # its slot's baseline (floor = baseline count, min 1).
                    # Failures are recorded, never silently dropped.
                    if result["breakdown"]["explicit"] < gate_floor:
                        slot["candidates"].append(
                            {
                                "k": k,
                                "phrase": phrase,
                                "special": special,
                                "rationale": rationale,
                                "score": None,
                                "breakdown": result["breakdown"],
                                "error": (
                                    "18+ gate: explicit "
                                    f"{result['breakdown']['explicit']} "
                                    f"< floor {gate_floor}"
                                ),
                            }
                        )
                    else:
                        slot["candidates"].append(
                            {
                                "k": k,
                                "phrase": phrase,
                                "special": special,
                                "rationale": rationale,
                                "score": result["score"],
                                "breakdown": result["breakdown"],
                            }
                        )
                except Exception as exc:  # noqa: BLE001 - per-candidate, recorded
                    msg = str(exc)
                    slot["candidates"].append(
                        {"k": k, "error": msg, "score": None}
                    )
                    if "429" in msg or "402" in msg or "HTTP_429" in msg or "HTTP_402" in msg:
                        hard_stop = f"rate-limit stop on {key} k={k}: {msg}"
                        break
                # Adaptive pacing: keep request rate <=6 RPM. The sleep
                # only tops up the gap the generation itself didn't fill.
                if call_idx < total_calls and args.pace > 0:
                    remaining = args.pace - (time.time() - t0)
                    if remaining > 0:
                        time.sleep(remaining)
            scored = [c for c in slot["candidates"] if c.get("score") is not None]
            if scored:
                best = max(scored, key=lambda c: (c["score"], -len(c["phrase"])))
                slot["best"] = best
            if hard_stop is not None:
                break
        if hard_stop is not None:
            break

    finished = _utcnow()
    result = {
        "run_id": run_id,
        "merged_from": merged_from,
        "slots_rerun": sorted(wanted) if wanted else "all",
        "baselines_file": args.baselines,
        "baselines_generated_from": baseline_doc.get("generated_from"),
        "explicit_gate": (
            "candidate explicit_count (EXPLICIT_WORDS, word-boundary) must "
            "be >= its slot baseline's count, min 1; failures recorded "
            "with score None"
        ),
        "started_utc": started.isoformat(),
        "finished_utc": finished.isoformat(),
        "lm": lm_info,
        "candidates_per_slot": args.candidates,
        "temperature": args.temperature,
        "traces": {
            "n_total": len(traces),
            "n_canonical": sum(1 for t in traces if t["is_canonical"]),
            "n_dupes": sum(1 for t in traces if not t["is_canonical"]),
            "phrase_attributed": sum(1 for t in traces if t.get("phrase")),
        },
        "lane_baselines": lane_stats,
        "outcome_stats": outcomes,
        "outcome_note": (
            "outcome_rate per phrase is unmeasurable on this trace set "
            "(0 phrase-attributed touches). Scores below are rubric "
            "scores, not outcome measurements."
            if not outcomes
            else "outcome_rate computed from phrase-attributed traces."
        ),
        "hard_stop": hard_stop,
        "slots": slots,
    }

    runs_dir = os.path.join(HERE, "runs")
    os.makedirs(runs_dir, exist_ok=True)
    cand_path = os.path.join(runs_dir, f"candidates-{run_id}.json")
    with open(cand_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, sort_keys=True)
    shutil.copy(cand_path, os.path.join(HERE, "candidates-latest.json"))

    report = _render_report(result)
    report_path = os.path.join(runs_dir, f"report-{run_id}.md")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(report)
    shutil.copy(report_path, os.path.join(HERE, "report-latest.md"))

    n_best = sum(1 for s in slots.values() if s["best"] is not None)
    n_beats = sum(
        1
        for s in slots.values()
        if s["best"] is not None
        and s["best"]["score"] > s["baseline_score"]["score"]
    )
    print(f"run {run_id}: {n_best}/16 slots with a best candidate, "
          f"{n_beats}/16 beat baseline on rubric")
    print(f"candidates: {cand_path}")
    print(f"report: {report_path}")
    if args.no_lm:
        return 0
    if hard_stop:
        print(f"HARD STOP: {hard_stop}")
        return 3
    if n_best < 16:
        missing = [k for k, s in slots.items() if s["best"] is None]
        print(f"PARTIAL: no candidate for slots: {missing}")
        return 2
    return 0


def _render_report(result):
    lines = [
        f"# CanCan DSPy optimization — run {result['run_id']}",
        "",
        f"Started {result['started_utc']}, finished {result['finished_utc']}.",
        f"LM: {result['lm'].get('provider')}/{result['lm'].get('model')} "
        f"via {result['lm'].get('via')}.",
        f"Traces: {result['traces']['n_total']} total "
        f"({result['traces']['n_canonical']} canonical, "
        f"{result['traces']['n_dupes']} dupes), "
        f"{result['traces']['phrase_attributed']} phrase-attributed.",
        f"Baselines: {result.get('baselines_file', 'baseline-phrases.json')}.",
        f"18+ gate: {result.get('explicit_gate', 'none')}.",
        "",
        f"Outcome metric: {result['outcome_note']}",
        "",
        "| slot | baseline | best | delta | verdict |",
        "|---|---|---|---|---|",
    ]
    if result.get("merged_from"):
        lines.insert(
            5,
            f"Merged from run {result['merged_from']} — slots re-run: "
            f"{', '.join(result['slots_rerun'])}; other slots carried over.",
        )
    for key in sorted(result["slots"]):
        s = result["slots"][key]
        base = s["baseline_score"]["score"]
        best = s["best"]["score"] if s["best"] else None
        if best is not None:
            delta = f"{best - base:+.4f}"
            verdict = "BEATS" if best > base else "TIES/LOSES"
            lines.append(f"| {key} | {base:.4f} | {best:.4f} | {delta} | {verdict} |")
        else:
            lines.append(f"| {key} | {base:.4f} | — | — | NO CANDIDATE |")
    if result["hard_stop"]:
        lines += ["", f"HARD STOP: {result['hard_stop']}"]
    lines += ["", "## Best candidates (verbatim)", ""]
    for key in sorted(result["slots"]):
        s = result["slots"][key]
        if s["best"] is None:
            lines.append(f"### {key} — NO CANDIDATE")
            continue
        b = s["best"]
        lines.append(f"### {key} — rubric {b['score']:.4f} "
                     f"(baseline {s['baseline_score']['score']:.4f})")
        lines.append(f"> {b['phrase']}")
        lines.append("")
        lines.append(f"Special: {b['special']}")
        lines.append(f"Rationale: {b['rationale']}")
        lines.append("")
    lines += [
        "## Notes",
        "",
        "- Scores are deterministic rubric scores (playbook/way/voice/"
        "length/distinctness/banned-words), NOT outcome measurements.",
        "- 18+ gate: a candidate is eligible only if its explicit_count "
        "(EXPLICIT_WORDS, word-boundary matched) is >= its slot "
        "baseline's count, min 1. Gate failures are recorded in the "
        "candidates file with score None and the gate numbers.",
        "- Outcome rate per phrase stays unmeasurable until live touches "
        "carry phrases; the metric is wired in metric.outcome_stats.",
        "- Deployment to the board is a separate step — this run only "
        "produces candidates. Nothing here edits the Space.",
        "",
    ]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", type=int, default=3)
    ap.add_argument("--baselines", type=str, default="baseline-phrases.json",
                    help="baseline file in this dir (default pre-18+ set; "
                    "D2 re-run uses baseline-phrases-18plus.json)")
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--pace", type=float, default=11.0,
                    help="seconds between LM calls (DeepSeek <=6 RPM)")
    ap.add_argument("--no-lm", action="store_true",
                    help="score baselines only; generate nothing")
    ap.add_argument("--slots", type=str, default=None,
                    help="comma-separated slots to re-run only, e.g. "
                    "factory/tickle,factory/whip; others carried over "
                    "from candidates-latest.json")
    args = ap.parse_args()
    sys.exit(run(args))


if __name__ == "__main__":
    main()
