"""SubQ Savant client (OpenAI-compatible, stdlib urllib only).

Key handling: the key is read ONLY from the SUBQ_API_KEY environment
variable at call time. It is never written to a file, logged, or included
in any output.

Two settings here came from real failures on 2026-12-10, recorded in
evidence/calibration.json:

- Streaming is on. A non-streaming 798k-token request was disconnected
  by the server after about 4.5 minutes with no response. The streamed
  retry completed.
- Reasoning effort defaults to low. Two high-reasoning streams over the
  full 2.74M-token corpus ended empty after 14 and 30 minutes, with no
  finish reason and no usage. The reasoning=low run completed in about
  12 minutes and produced findings that survived verification.

--mock mode runs the full pipeline offline from a saved findings file.
"""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

BASE_URL = "https://api.subq.ai/v1"
DEFAULT_MODEL = "subq-savant-1.4"   # alias: subq-savant-latest


class EmptyStreamError(RuntimeError):
    """Raised when Savant closes a stream with no content."""


def call_savant(messages: list[dict], model: str = DEFAULT_MODEL,
                timeout_s: int = 1800, reasoning: str = "low",
                stream: bool = True) -> dict:
    key = os.environ.get("SUBQ_API_KEY")
    if not key:
        raise RuntimeError(
            "SUBQ_API_KEY is not set. Export it in your own shell. "
            "Never paste it into a file or chat.")
    body_obj = {"model": model, "messages": messages,
                "reasoning": {"effort": reasoning}}
    if stream:
        body_obj["stream"] = True
        body_obj["stream_options"] = {"include_usage": True}
    req = urllib.request.Request(
        f"{BASE_URL}/chat/completions",
        data=json.dumps(body_obj).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        if not stream:
            return json.loads(resp.read())
        parts, usage, finish = [], None, []
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            if chunk.get("usage"):
                usage = chunk["usage"]
            for choice in chunk.get("choices") or []:
                if choice.get("finish_reason"):
                    finish.append(choice["finish_reason"])
                delta = choice.get("delta") or {}
                if delta.get("content"):
                    parts.append(delta["content"])
                msg = choice.get("message") or {}
                if msg.get("content"):
                    parts.append(msg["content"])
    content = "".join(parts)
    if not content:
        raise EmptyStreamError(
            "Savant stream ended with no content "
            f"(finish_reasons={finish}, usage={usage}). On 2026-12-10 this "
            "happened twice at high reasoning effort over a 2.74M-token "
            "corpus; reasoning=low completed. Retry with --reasoning low.")
    return {"model": model, "usage": usage, "finish_reasons": finish,
            "choices": [{"message": {"content": content}}]}


def parse_findings(api_response: dict) -> dict:
    """Extract the JSON findings object from a chat-completion response.
    Tolerates markdown fences; raises with the raw head on failure."""
    content = api_response["choices"][0]["message"]["content"].strip()
    if content.startswith("```"):
        content = content.split("```", 2)[1]
        if content.startswith("json"):
            content = content[4:]
    start, end = content.find("{"), content.rfind("}")
    if start > 0 or (end != -1 and end < len(content) - 1):
        content = content[start:end + 1]
    try:
        return json.loads(content)
    except json.JSONDecodeError as e:
        raise RuntimeError(
            f"Savant did not return valid JSON ({e}). First 500 chars: "
            f"{content[:500]!r}") from e


def mock_findings(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())
