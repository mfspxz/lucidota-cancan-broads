"""DeepSeek LM for DSPy 3.5, authenticated via the authd surrogate.

The credential lives in the Secure Vault as `custom.deepseek`; this module
never sees a raw key. It POSTs to api.deepseek.com through the surrogate
helper (same pattern as the factory's deepseek adapter and the
deepseek-chat CLI), wrapped as a DSPy 3.5 custom engine implementing
complete(Request) -> Response (see DummyEngine for the contract).

NOTE (found 2026-11-18): the deepseek-chat CLI hardcodes a STALE helper
path (/opt/muse/skills/custom-connector-setup/templates/skill/bin, does
not exist). The live path is /opt/muse/skills/custom-connector-setup/bin
(per the connector doc). This module uses the live path.
"""

import json
import sys
import urllib.error
import urllib.request

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import (  # noqa: E402
    DynamicCredentialError,
    add_surrogate_to_request,
    read_json_response,
)

import dspy  # noqa: E402
from dspy.clients.engines.base import validate_request  # noqa: E402
from dspy.lm15 import (  # noqa: E402
    Message,
    Response,
    TextPart,
    ThinkingPart,
    Usage,
    response_to_events,
)

DEEPSEEK_URL = "https://api.deepseek.com/v1/chat/completions"
CRED = "custom.deepseek"
ALLOWED_HOSTS = ["api.deepseek.com"]


def _text_of(parts):
    return "".join(p.text for p in parts if isinstance(p, TextPart))


class DeepSeekSurrogateEngine:
    """A DSPy engine backed by DeepSeek chat completions via surrogate."""

    def __init__(self, model="deepseek-flash", timeout=300):
        self.model = model
        self.timeout = timeout

    def complete(self, request):
        validate_request(request)
        messages = []
        if request.system is not None:
            system = (
                request.system
                if isinstance(request.system, str)
                else _text_of(request.system)
            )
            messages.append({"role": "system", "content": system})
        for m in request.messages:
            messages.append({"role": m.role, "content": _text_of(m.parts)})

        payload = {"model": self.model, "messages": messages}
        cfg = request.config
        if cfg is not None:
            if getattr(cfg, "max_tokens", None):
                payload["max_tokens"] = cfg.max_tokens
            if getattr(cfg, "temperature", None) is not None:
                payload["temperature"] = cfg.temperature
            if getattr(cfg, "stop", None):
                payload["stop"] = cfg.stop

        data = json.dumps(payload).encode()
        req = urllib.request.Request(
            DEEPSEEK_URL,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            add_surrogate_to_request(
                req, CRED, entry_name="access_token", allowed_hosts=ALLOWED_HOSTS
            )
        except DynamicCredentialError:
            add_surrogate_to_request(
                req, CRED, entry_name="acccess_token", allowed_hosts=ALLOWED_HOSTS
            )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = read_json_response(resp)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"deepseek HTTP_{exc.code}") from exc

        choice = body["choices"][0]
        msg = choice.get("message", {})
        content = msg.get("content") or ""
        parts = []
        reasoning = msg.get("reasoning_content")
        if reasoning:
            parts.append(ThinkingPart(reasoning))
        parts.append(TextPart(content))
        u = body.get("usage") or {}
        usage = Usage(
            input_tokens=u.get("prompt_tokens", 0) or 0,
            output_tokens=u.get("completion_tokens", 0) or 0,
            total_tokens=u.get("total_tokens", 0) or 0,
        )
        return Response(
            id=body.get("id"),
            model=body.get("model", self.model),
            message=Message.assistant(parts),
            finish_reason=choice.get("finish_reason", "stop"),
            usage=usage,
        )

    def stream(self, request):
        return response_to_events(self.complete(request))

    def close(self):
        pass


def make_deepseek_lm(model="deepseek-flash", temperature=0.7, max_tokens=8192):
    """Build a dspy.LM on the DeepSeek surrogate engine.

    cache=False: the optimizer needs distinct candidates per identical
    prompt; DSPy's response cache would return the same completion.
    """
    engine = DeepSeekSurrogateEngine(model=model)
    return dspy.LM(
        f"deepseek/{model}",
        engine=engine,
        temperature=temperature,
        max_tokens=max_tokens,
        cache=False,
    )


def probe_deepseek(model="deepseek-flash"):
    """One tiny generation; returns (ok, detail). Proves the path live."""
    from dspy.lm15 import Request

    engine = DeepSeekSurrogateEngine(model=model)
    try:
        resp = engine.complete(
            Request(
                model=model,
                messages=(Message.user("Reply with exactly: OK"),),
            )
        )
        text = _text_of(resp.message.parts).strip()
        return (text == "OK", f"model={model} reply={text!r}")
    except Exception as exc:  # noqa: BLE001 - probe reports, never raises
        return (False, f"model={model} error={exc}")
