"""A small client for Groq's OpenAI-compatible chat endpoint, used only by the router.

It asks for JSON that fits a schema and returns it as a dict. It never returns
text for a voter: the router turns the dict into fixed labels or nothing.

Every failure raises GroqError with a short code (timeout, network, rate_limited,
http_<status>, bad_response). Error messages never include the API key or the
message that was sent.
"""

from __future__ import annotations

import json
import time

import httpx

from engine.config import Settings


class GroqError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


class GroqClient:
    def __init__(self, settings: Settings, http: httpx.Client | None = None, clock=time.monotonic):
        self.settings = settings
        self.clock = clock
        self._http = http if http is not None else httpx.Client()

    # Chat completions, OpenAI-compatible: POST {GROQ_BASE_URL}/chat/completions with a
    # Bearer key; the reply text is choices[0].message.content.
    # https://console.groq.com/docs/api-reference#chat-create
    #
    # Structured Outputs: response_format {"type": "json_schema", "json_schema": {"name",
    # "strict": true, "schema"}}. Strict mode needs every property in `required` and
    # additionalProperties false; it is offered on openai/gpt-oss-20b and gpt-oss-120b.
    # https://console.groq.com/docs/structured-outputs
    #
    # gpt-oss models take reasoning_effort (low, medium, high; default medium), and
    # include_reasoning=false leaves the reasoning out of the response.
    # https://console.groq.com/docs/reasoning
    def chat_json(self, messages: list[dict], schema: dict, deadline: float, name: str = "labels") -> dict:
        """POST one chat request and return the JSON object it answers with.

        `deadline` is on this client's clock. Each attempt's HTTP timeout is the time
        left. A network error or 5xx is retried once if time remains; a 429 is not.
        """
        s = self.settings
        body: dict = {
            "model": s.groq_model,
            "messages": messages,
            "temperature": 0,
            # Caps the reply, reasoning included. Groq checks prompt + this cap against the
            # tokens-per-minute limit; with no cap it assumes the model's maximum.
            # https://console.groq.com/docs/rate-limits
            "max_completion_tokens": s.groq_max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": name, "strict": True, "schema": schema},
            },
        }
        if s.groq_reasoning_effort and s.groq_reasoning_effort != "none":
            body["reasoning_effort"] = s.groq_reasoning_effort
            body["include_reasoning"] = False
        url = s.groq_base_url.rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {s.groq_api_key}"}
        failure = GroqError("timeout")
        for _attempt in range(2):
            left = deadline - self.clock()
            if left <= 0:
                raise failure
            try:
                resp = self._http.post(url, json=body, headers=headers, timeout=left)
            except httpx.TimeoutException:
                failure = GroqError("timeout")
                continue
            except httpx.HTTPError as exc:
                failure = GroqError("network", f"network error: {type(exc).__name__}")
                continue
            if resp.status_code == 429:
                raise GroqError("rate_limited", _error_text(resp))
            if resp.status_code >= 500:
                failure = GroqError(f"http_{resp.status_code}", f"Groq returned {resp.status_code}")
                continue
            if resp.status_code != 200:
                raise GroqError(f"http_{resp.status_code}", _error_text(resp))
            return _content(resp)
        raise failure


def _error_text(resp: httpx.Response) -> str:
    """Groq's error code and type only (https://console.groq.com/docs/errors). The
    message is left out: it can quote the request."""
    try:
        err = resp.json().get("error") or {}
        parts = [str(err.get(k)) for k in ("type", "code") if err.get(k)]
    except Exception:  # noqa: BLE001
        parts = []
    return f"Groq returned {resp.status_code}" + (f" ({', '.join(parts)})" if parts else "")


def _content(resp: httpx.Response) -> dict:
    try:
        content = resp.json()["choices"][0]["message"]["content"]
        data = json.loads(content)
    except Exception as exc:  # noqa: BLE001
        raise GroqError("bad_response", "Groq's reply was not the expected JSON") from exc
    if not isinstance(data, dict):
        raise GroqError("bad_response", "Groq's reply was not a JSON object")
    return data
