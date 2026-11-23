"""LM selection for the CanCan DSPy harness.

Order (per Zack's provider routing — DeepSeek FIRST for generation):
  1. DeepSeek via the authd surrogate (custom engine, never a raw key).
  2. Gemini via the ~/workspace/keys/GEMINI_KEY file (env var in-process).
  3. Mistral via the ~/workspace/keys/MISTRAL_KEY file (env var in-process).

ai-router is NOT in the chain: probed 2026-11-18, its only configured
lane (openai/gpt-oss-20b) returns HTTP 410 EOL. Re-probe it if the router
is ever repaired (BLOCKER-1).

Key files are read into environment variables inside this process only.
Values are never printed, logged, or persisted.
"""

import os

import dspy

KEYS_DIR = os.path.expanduser("~/workspace/keys")


def _read_key_file(name):
    path = os.path.join(KEYS_DIR, name)
    with open(path, encoding="utf-8") as fh:
        return fh.read().strip()


def _gemini_lm(temperature=0.7, max_tokens=8192):
    os.environ["GEMINI_API_KEY"] = _read_key_file("GEMINI_KEY")
    return dspy.LM(
        "gemini/gemini-2.5-flash",
        temperature=temperature,
        max_tokens=max_tokens,
        cache=False,
    )


def _mistral_lm(temperature=0.7, max_tokens=8192):
    os.environ["MISTRAL_API_KEY"] = _read_key_file("MISTRAL_KEY")
    return dspy.LM(
        "mistral/mistral-small-latest",
        temperature=temperature,
        max_tokens=max_tokens,
        cache=False,
    )


def _probe_lm(lm):
    """One tiny DSPy call; returns (ok, detail)."""
    try:
        with dspy.context(lm=lm):
            pred = dspy.Predict("question -> answer")(question="Reply with exactly: OK")
        text = str(pred.answer).strip()
        return (text == "OK", f"reply={text!r}")
    except Exception as exc:  # noqa: BLE001 - probe reports, never raises
        return (False, f"error={exc}")


def select_lm(temperature=0.7, max_tokens=8192):
    """Return (lm, info). Raises RuntimeError if no provider is alive."""
    probes = []

    # 1. DeepSeek first.
    try:
        from lm_deepseek import make_deepseek_lm, probe_deepseek

        ok, detail = probe_deepseek()
        probes.append({"provider": "deepseek-surrogate", "ok": ok, "detail": detail})
        if ok:
            lm = make_deepseek_lm(temperature=temperature, max_tokens=max_tokens)
            return lm, {
                "provider": "deepseek",
                "model": "deepseek-flash",
                "via": "authd-surrogate",
                "probes": probes,
            }
    except Exception as exc:  # noqa: BLE001 - fall through to next provider
        probes.append({"provider": "deepseek-surrogate", "ok": False, "detail": f"error={exc}"})

    # 2. Gemini via key file.
    try:
        lm = _gemini_lm(temperature=temperature, max_tokens=max_tokens)
        ok, detail = _probe_lm(lm)
        probes.append({"provider": "gemini", "ok": ok, "detail": detail})
        if ok:
            return lm, {
                "provider": "gemini",
                "model": "gemini-2.5-flash",
                "via": "key-file",
                "probes": probes,
            }
    except Exception as exc:  # noqa: BLE001 - fall through to next provider
        probes.append({"provider": "gemini", "ok": False, "detail": f"error={exc}"})

    # 3. Mistral via key file.
    try:
        lm = _mistral_lm(temperature=temperature, max_tokens=max_tokens)
        ok, detail = _probe_lm(lm)
        probes.append({"provider": "mistral", "ok": ok, "detail": detail})
        if ok:
            return lm, {
                "provider": "mistral",
                "model": "mistral-small-latest",
                "via": "key-file",
                "probes": probes,
            }
    except Exception as exc:  # noqa: BLE001 - terminal, reported below
        probes.append({"provider": "mistral", "ok": False, "detail": f"error={exc}"})

    raise RuntimeError(f"no LM provider alive; probes={probes}")
