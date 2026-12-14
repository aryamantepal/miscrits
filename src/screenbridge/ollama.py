"""Minimal client for a local Ollama server: one chat call that must return JSON."""

import base64
import json
import os
import urllib.error
import urllib.request

DEFAULT_HOST = "http://127.0.0.1:11434"


def host() -> str:
    value = os.environ.get("OLLAMA_HOST") or DEFAULT_HOST
    if not value.startswith(("http://", "https://")):
        value = "http://" + value
    return value.replace("0.0.0.0", "127.0.0.1").rstrip("/")


class OllamaError(Exception):
    pass


def _post(path: str, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        host() + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        raise OllamaError(f"{exc.code}: {exc.read().decode(errors='replace')[:300]}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise OllamaError(f"cannot reach Ollama at {host()}: {exc}") from exc


def chat_json(
    model: str,
    system: str,
    user: str,
    schema: dict,
    images: list[bytes] | None = None,
    timeout: float = 180,
) -> dict:
    """Ask the model for one reply that matches the JSON schema, and parse it."""
    message: dict = {"role": "user", "content": user}
    if images:
        message["images"] = [base64.b64encode(img).decode() for img in images]
    body = {
        "model": model,
        "stream": False,
        "format": schema,
        "think": False,
        "options": {"temperature": 0.2},
        "messages": [{"role": "system", "content": system}, message],
    }
    try:
        data = _post("/api/chat", body, timeout)
    except OllamaError as exc:
        if "think" not in str(exc):
            raise
        body.pop("think")  # models without a thinking mode reject the flag
        data = _post("/api/chat", body, timeout)
    content = data.get("message", {}).get("content", "")
    try:
        return json.loads(content)
    except json.JSONDecodeError as exc:
        raise OllamaError(f"model reply is not JSON: {content[:200]!r}") from exc
