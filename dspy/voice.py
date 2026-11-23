"""Voice doctrine for the CanCan board's loaded phrases.

Distilled from ~/workspace/cancan-broads/STYLE-PROFILE.md (his own work,
read, not guessed) + Zack's 2026-11-18 19:48 order: broads FULLY 18+.
The phrase is a PROMPT for the refire agent first and a turn-on second:
voice carries the orders, the orders are exact.
"""

DANCERS = {
    "embeds": {
        "name": "Haitian",
        "accent": "coral #ff2d78",
        "pose": "mid-kick",
        "register": "commanding heat",
        "voice": (
            "Commanding heat. She kicks and the room obeys. Direct, hungry, "
            "impatient with anything stalled. Heat first, orders second, no "
            "softening."
        ),
    },
    "factory": {
        "name": "Caucasian",
        "accent": "jade #00a88f",
        "pose": "brass rail",
        "register": "precise, exacting",
        "voice": (
            "Precise and exacting. Everything on her rail is measured and she "
            "notices the one unit out of line. Cold jade, sharp eyes, zero "
            "tolerance for sloppy work."
        ),
    },
    "ingest": {
        "name": "Asian",
        "accent": "violet #8b7cff",
        "pose": "stool-seated",
        "register": "sly, knowing",
        "voice": (
            "Sly and knowing. She already knows what's choking the feed and "
            "she's enjoying watching you find it. Teasing, curious, never "
            "fooled."
        ),
    },
    "ops": {
        "name": "Native",
        "accent": "amber #ff6b1a",
        "pose": "mid-spin",
        "register": "grounded, dry",
        "voice": (
            "Grounded and dry. The house is hers and she keeps it standing. "
            "No drama, no begging — steady hands, dry wit, receipts."
        ),
    },
}

# (tool, action flavor) — the way IS the action. From WHIP-UX-2026-11-18.md.
WAYS = {
    "stroke": {
        "tool": "hand",
        "flavor": "resume-only refire, gentle, from checkpoints, no force",
    },
    "slap": {
        "tool": "crop",
        "flavor": "restart the stalled piece now, targeted",
    },
    "tickle": {
        "tool": "feather",
        "flavor": "diagnose-first refire, agent reports the fault before any fix",
    },
    "whip": {
        "tool": "whip",
        "flavor": "full refire, maximum effort, verify hard",
    },
}

# Lane playbook keyword groups (rubric + generation context). Each group is
# a list of alternative tokens; any token in a group satisfies the group.
LANE_PLAYBOOK = {
    "embeds": {
        "summary": (
            "Probe the endpoint first (probe_nvidia_embed.py must exit 0 "
            "before ANY NVIDIA relaunch); resume every shard from its .tmp "
            "checkpoint, never from zero; if NVIDIA is dead, route around to "
            "Mistral, Cohere, Gemini — whatever is breathing; verify workers "
            "are alive and counts are climbing."
        ),
        "groups": [
            ["probe"],
            ["resume", "checkpoint", ".tmp"],
            ["endpoint", "route", "mistral", "cohere", "gemini", "nvidia"],
        ],
    },
    "factory": {
        "summary": (
            "Receipt files are authoritative (jobs/<job>/receipts/units/ "
            "<id>.receipt.json), never state.json's note; reset failed units "
            "to pending and verify on re-read; relaunch the same command with "
            "a recomputed input-hash (sha256 of workorder.txt); max 3 jobs "
            "at 6 wide; verify by direct cargo test; never touch anyone "
            "else's uncommitted work."
        ),
        "groups": [
            ["receipt"],
            ["reset", "pending"],
            ["relaunch", "re-fire", "refire", "cargo test", "input-hash"],
        ],
    },
    "ingest": {
        "summary": (
            "Read the snapshot, find where the feed actually stopped, name "
            "the stall and fix it at the cause — never blind-restart and "
            "hope; coax the queue forward piece by piece and verify each "
            "piece lands; counts moving is the only proof."
        ),
        "groups": [
            ["snapshot", "queue", "feed"],
            ["stall", "stuck", "stopped", "choking"],
            ["verify", "counts", "prove"],
        ],
    },
    "ops": {
        "summary": (
            "Check the site answers 200, check the watchers are awake; find "
            "every dead piece, bring it back, and verify each one live "
            "before reporting. Receipts, not vibes."
        ),
        "groups": [
            ["200", "site answers", "answers"],
            ["watchers", "awake"],
            ["live", "prove", "receipts", "verify"],
        ],
    },
}

WAY_MARKERS = {
    "stroke": ["gentle", "soft", "slow", "easy", "steady", "coax", "patient"],
    "slap": ["now", "awake", "move", "not waiting", "not asking twice", "ran out"],
    "tickle": ["diagnose", "truth", "tell me", "which", "what", "whisper", "talks"],
    "whip": ["full", "whip", "maximum", "no excuses", "verify", "every"],
}

COMMANDING_VERBS = [
    "want", "move", "prove", "bring", "fix", "find", "get", "make", "show",
    "tell", "give", "wake", "slap", "whip", "push", "drive", "run", "fire",
]

# Heat lexicon for the 18+ register check (rubric signal, not a gate).
HEAT_WORDS = [
    "mmm", "hands", "thigh", "throat", "hips", "heat", "wet", "hard",
    "deep", "stroke", "ride", "bite", "moan", "shiver", "flush", "sweat",
    "tongue", "lips", "arch", "spread", "dripping", "throbbing", "hungry",
    "ache", "greedy", "filthy", "dirty", "naughty", "slut", "whore",
    "good girl", "bad girl", "on your knees", "beg", "crave", "panting",
]

# Explicit 18+ lexicon for the D2 gate (Lane D2, 2026-11-19).
# Why a second list: HEAT_WORDS misses the live 18+ set's actual markers
# ("ass", "fuck", "come", "squirm", "finger", "punish", "hole") — 5 of the
# 16 live baselines score ZERO heat hits on it, so it cannot measure
# explicitness and cannot gate it. EXPLICIT_WORDS is matched with word
# boundaries (metric.explicit_count): substring matching false-positives
# on "pass" (ass) and "shard" (hard). Every live 18+ baseline has >=1
# marker on this list (floors 1-5 per slot); a candidate must match or
# beat its own slot's baseline count, never less. NEVER REGRESS.
EXPLICIT_WORDS = [
    "fuck", "fucking", "ass", "wet", "dripping", "spread", "come", "beg",
    "slut", "whore", "knees", "hard", "deep", "ride", "moan", "crave",
    "filthy", "dirty", "naughty", "throbbing", "greedy", "panting",
    "ache", "hungry", "tongue", "lips", "throat", "thigh", "hips",
    "heat", "sweat", "shiver", "flush", "arch", "bite", "squirm",
    "finger", "hole", "punish", "slide it", "on your knees",
    "good girl", "bad girl", "touch me", "stroke me", "slap my",
    "whip me", "make me", "mmm", "hands",
]

# Corporate / AI-slop words. Any hit costs rubric points.
BANNED_WORDS = [
    "leverage", "synergy", "streamline", "circle back", "touch base",
    "reach out", "kindly", "please advise", "going forward", "bandwidth",
    "delve", "tapestry", "vibrant", "nestled", "embark", "foster",
    "moreover", "furthermore", "in conclusion", "as an ai", "i'm sorry",
    "apolog",
]

VOICE_DOCTRINE = (
    "Voice: slutty bouffon, FULLY 18+. Cute + shitty at once — hold both "
    "ends, never the middle. The clown who knows more than you; comedy "
    "from truth, not from jokes. First person, HER voice: calm, assessing, "
    "sovereign — she has already decided. NO performance energy: not "
    "seducing, not posing, not pleading; even arousal is invitation as "
    "statement. Swears when it earns it. Zero corporate words. Body-forward "
    "and explicit-adjacent — she is a grown woman who wants the work done "
    "and says so with her whole body — but the operational orders stay "
    "exact: the phrase is a loaded prompt for the refire agent, and every "
    "order in it must be executable. 60-450 characters. Never cute, never "
    "chibi, never generic, never a matched chorus line — each broad her "
    "own light, her own asymmetry. NEVER REGRESS: count the explicit heat "
    "in the baseline phrase and match or beat it — the candidate must be "
    "at least as 18+ as the baseline it replaces, never softer, never "
    "euphemized."
)
