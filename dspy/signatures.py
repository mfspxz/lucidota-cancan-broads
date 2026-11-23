"""DSPy signatures for the CanCan board's loaded phrases.

One signature: generate a (phrase, special) pair for one (lane, way)
slot. The phrase is a loaded prompt for the refire agent — voice first,
exact operational orders second. The special is her physical reaction,
pose-driven, in her accent colour.
"""

import dspy


class GeneratePhrase(dspy.Signature):
    """Generate one loaded touch-phrase + special for a CanCan broad.

    She speaks in the first person, slutty bouffon, FULLY 18+, sovereign
    and commanding — and every order inside the phrase must be executable
    by the refire agent on her lane. Beat the baseline: hotter voice,
    sharper orders, never a copy. NEVER soften the baseline's
    explicitness: the candidate must carry at least as much 18+ heat as
    the baseline phrase it replaces — same or more, never less.
    """

    broad = dspy.InputField(
        desc="Dancer: name, accent colour, pose, register, voice notes."
    )
    lane = dspy.InputField(
        desc="Production lane she carries + its refire playbook summary."
    )
    play_way = dspy.InputField(
        desc="The touch (stroke/slap/tickle/whip) + its action flavor."
    )
    voice_notes = dspy.InputField(
        desc="Voice doctrine: slutty bouffon, 18+, sovereign, no corporate words."
    )
    baseline_phrase = dspy.InputField(
        desc="The current live phrase for this slot — beat it, don't copy it."
    )
    past_outcomes = dspy.InputField(
        desc="What past refires on this lane actually did (trace summaries)."
    )
    phrase = dspy.OutputField(
        desc=(
            "Her loaded prompt, first person, 60-450 chars: her voice "
            "carrying the exact operational orders for the refire agent."
        )
    )
    special = dspy.OutputField(
        desc=(
            "Her physical special for this touch: one line, pose-driven, "
            "in her accent colour."
        )
    )
    rationale = dspy.OutputField(
        desc="One line: why this phrase drives a better refire than the baseline."
    )
