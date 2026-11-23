#!/usr/bin/env bash
# One-shot CanCan DSPy optimization run.
# Called by the eventd watch `cancan-dspy` (fires on traces.jsonl change)
# and by hand: ./run_optimization.sh [--candidates N] [--no-lm]
#   [--slots factory/tickle,factory/whip] [--max-tokens 8192]
# Exit codes: 0 all 16 slots have a best candidate; 2 partial; 3 rate-limit stop.
set -uo pipefail
cd "$(dirname "$0")"
mkdir -p runs
LOG="runs/optimize-$(date -u +%Y%m%dT%H%M%SZ).log"
.venv/bin/python optimize.py "$@" 2>&1 | tee "$LOG"
exit "${PIPESTATUS[0]}"
