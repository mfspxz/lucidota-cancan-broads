"""Build dspy-graph.json — typed triples for the CanCan DSPy work.

Schema typed-traits-v1 (same shape as
~/workspace/drive-archive-embed/typed-traits-graph.json):
things carry sha256 of their canonical JSON; triples are
[subject, verb, object, state] with state in proven/claimed/unknown.

Reads candidates-latest.json for pass-1 results, so run this AFTER an
optimization pass to graph the latest outcomes.
"""

import hashlib
import json
import os
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))


def _sha(obj):
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _thing(tid, ttype, traits):
    base = {"id": tid, "type": ttype, "traits": traits}
    return {**base, "sha256": _sha(base)}


def build():
    with open(os.path.join(HERE, "candidates-latest.json"), encoding="utf-8") as fh:
        run = json.load(fh)
    with open(os.path.join(HERE, "traces-provenance.json"), encoding="utf-8") as fh:
        prov = json.load(fh)

    run_id = run["run_id"]
    lm = run["lm"]
    slots = run["slots"]

    things = [
        _thing("dspy-350", "Library", ["Library", "Python", "Proven"]),
        _thing("cancan-dspy-venv", "Venv", ["Venv", "Python312", "Proven"]),
        _thing("cancan-dspy-harness", "Program", ["Program", "Deterministic", "Proven"]),
        _thing("deepseek-surrogate-engine", "Engine", ["Engine", "Surrogate", "NoRawKey", "Proven"]),
        _thing("deepseek-flash", "Model", ["Model", "Chat", "Proven"]),
        _thing("deepseek-provider", "Provider", ["Provider", "Alive", "Proven"]),
        _thing("gemini-fallback", "Provider", ["Provider", "Fallback", "Claimed"]),
        _thing("mistral-fallback", "Provider", ["Provider", "Fallback", "Claimed"]),
        _thing("ai-router", "Provider", ["Provider", "Dead", "Proven"]),
        _thing("generate-phrase-sig", "Signature", ["Signature", "DSPy", "Proven"]),
        _thing("rubric-metric", "Metric", ["Metric", "Deterministic", "Proven"]),
        _thing("outcome-metric", "Metric", ["Metric", "Outcome", "Unmeasured"]),
        _thing("traces-seed", "TraceStore", ["TraceStore", "JSONL", "Proven"]),
        _thing("baseline-phrases", "PhraseSet", ["PhraseSet", "Live", "Proven"]),
        _thing(f"dspy-pass-{run_id}", "Run", ["Run", "Optimization", "Proven"]),
        _thing("cancan-dspy-watch", "Watch", ["Watch", "Eventd", "File", "Proven"]),
        _thing("cancan-broads-board", "Board", ["Board", "Space", "Proven"]),
        _thing("embeds-dancer", "Dancer", ["Dancer", "Haitian", "Coral", "Proven"]),
        _thing("factory-dancer", "Dancer", ["Dancer", "Caucasian", "Jade", "Proven"]),
        _thing("ingest-dancer", "Dancer", ["Dancer", "Asian", "Violet", "Proven"]),
        _thing("ops-dancer", "Dancer", ["Dancer", "Native", "Amber", "Proven"]),
        _thing("embeds-lane", "Lane", ["Lane", "Proven"]),
        _thing("factory-lane", "Lane", ["Lane", "Proven"]),
        _thing("ingest-lane", "Lane", ["Lane", "Proven"]),
        _thing("ops-lane", "Lane", ["Lane", "Proven"]),
    ]
    dancer_of = {
        "embeds": "embeds-dancer",
        "factory": "factory-dancer",
        "ingest": "ingest-dancer",
        "ops": "ops-dancer",
    }
    for key in sorted(slots):
        s = slots[key]
        lane, way = key.split("/")
        best = s["best"]["score"] if s["best"] else None
        base = s["baseline_score"]["score"]
        traits = ["PhraseSlot", lane, way]
        traits.append(f"best-rubric-{best:.4f}" if best is not None else "best-none")
        traits.append(f"baseline-rubric-{base:.4f}")
        things.append(_thing(f"slot-{lane}-{way}", "PhraseSlot", traits))

    triples = [
        ["cancan-dspy-venv", "contains", "dspy-350", "proven"],
        ["cancan-dspy-harness", "runs-on", "dspy-350", "proven"],
        ["cancan-dspy-harness", "uses", "deepseek-surrogate-engine", "proven"],
        ["deepseek-surrogate-engine", "calls", "deepseek-flash", "proven"],
        ["deepseek-flash", "served-by", "deepseek-provider", "proven"],
        ["cancan-dspy-harness", "falls-back-to", "gemini-fallback", "claimed"],
        ["cancan-dspy-harness", "falls-back-to", "mistral-fallback", "claimed"],
        ["cancan-dspy-harness", "excludes", "ai-router", "proven"],
        ["cancan-dspy-harness", "defines", "generate-phrase-sig", "proven"],
        ["cancan-dspy-harness", "scores-with", "rubric-metric", "proven"],
        ["cancan-dspy-harness", "measures-with", "outcome-metric", "proven"],
        ["outcome-metric", "unmeasured-on", "traces-seed", "proven"],
        ["traces-seed", "seeds", "cancan-dspy-harness", "proven"],
        ["baseline-phrases", "baselines", "cancan-dspy-harness", "proven"],
        [f"dspy-pass-{run_id}", "ran-on", "cancan-dspy-harness", "proven"],
        [f"dspy-pass-{run_id}", "used-lm", f"{lm.get('provider')}/{lm.get('model')}", "proven"],
        ["cancan-dspy-watch", "watches", "traces-seed", "proven"],
        ["cancan-dspy-watch", "triggers", "cancan-dspy-harness", "proven"],
        ["cancan-broads-board", "emits", "traces-seed", "proven"],
        ["cancan-broads-board", "carries", "baseline-phrases", "proven"],
        ["embeds-dancer", "carries", "embeds-lane", "proven"],
        ["factory-dancer", "carries", "factory-lane", "proven"],
        ["ingest-dancer", "carries", "ingest-lane", "proven"],
        ["ops-dancer", "carries", "ops-lane", "proven"],
    ]
    for key in sorted(slots):
        lane, way = key.split("/")
        triples.append([f"slot-{lane}-{way}", "belongs-to", dancer_of[lane], "proven"])
        triples.append([f"slot-{lane}-{way}", "belongs-to", f"{lane}-lane", "proven"])
        triples.append([f"dspy-pass-{run_id}", "optimized", f"slot-{lane}-{way}", "proven"])

    n_beats = sum(
        1
        for s in slots.values()
        if s["best"] is not None
        and s["best"]["score"] > s["baseline_score"]["score"]
    )
    graph = {
        "schema_version": "typed-traits-v1",
        "domain": "cancan-dspy",
        "generated": datetime.now(timezone.utc).isoformat(),
        "classes": {
            "Library": ["Contains"],
            "Venv": ["Contains"],
            "Program": ["Runs-on", "Uses", "Defines", "Scores-with", "Measures-with", "Falls-back-to", "Excludes"],
            "Engine": ["Calls"],
            "Model": ["Served-by"],
            "Provider": ["Serves"],
            "Signature": ["Generates"],
            "Metric": ["Scores", "Measures", "Unmeasured-on"],
            "TraceStore": ["Seeds"],
            "PhraseSet": ["Baselines"],
            "Run": ["Ran-on", "Used-lm", "Optimized"],
            "Watch": ["Watches", "Triggers"],
            "Board": ["Emits", "Carries"],
            "Dancer": ["Carries"],
            "Lane": ["Carries"],
            "PhraseSlot": ["Belongs-to"],
        },
        "things": things,
        "triples": triples,
        "counts": {
            "things": len(things),
            "triples": len(triples),
            "slots": len(slots),
            "slots_beating_baseline": n_beats,
            "traces_total": prov["n_total"],
            "traces_canonical": prov["n_canonical"],
            "traces_dupes": prov["n_dupes"],
        },
        "sources": [
            "cancan-broads/dspy/candidates-latest.json",
            "cancan-broads/dspy/traces.jsonl",
            "cancan-broads/dspy/traces-provenance.json",
            "cancan-broads/WHIP-UX-2026-11-18.md",
            "cancan-broads/STYLE-PROFILE.md",
        ],
    }
    out = os.path.join(HERE, "dspy-graph.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(graph, fh, indent=1, sort_keys=True)
    print(f"wrote {out}: {len(things)} things, {len(triples)} triples, "
          f"{n_beats}/{len(slots)} slots beat baseline")
    return graph


if __name__ == "__main__":
    build()
