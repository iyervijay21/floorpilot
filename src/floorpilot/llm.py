"""Optional LLM access (any OpenAI-compatible endpoint). FloorPilot works without one."""
from __future__ import annotations

import json
import os
import re
from typing import Any, Protocol

import httpx


class LLM(Protocol):
    def complete_json(self, system: str, user: str) -> tuple[dict[str, Any], int]:
        """Return (parsed JSON reply, tokens used)."""
        ...


def extract_json(text: str) -> dict[str, Any]:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    return json.loads(fenced.group(1) if fenced else text[text.find("{"): text.rfind("}") + 1])


class OpenAICompatibleLLM:
    def __init__(self, model: str | None = None, base_url: str | None = None, api_key: str | None = None):
        self.model = model or os.environ.get("LLM_MODEL", "gpt-4o-mini")
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self.api_key = api_key or os.environ.get("LLM_API_KEY", "not-needed")
        self.client = httpx.Client(timeout=120)

    def complete_json(self, system: str, user: str) -> tuple[dict[str, Any], int]:
        response = self.client.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"model": self.model, "temperature": 0,
                  "messages": [{"role": "system", "content": system + "\nReply with one JSON object only."},
                               {"role": "user", "content": user}]},
        )
        response.raise_for_status()
        body = response.json()
        return extract_json(body["choices"][0]["message"]["content"]), body.get("usage", {}).get("total_tokens", 0)


class ScriptedLLM:
    """Test double: returns queued replies in order."""

    def __init__(self, replies: list[dict[str, Any]]):
        self.replies = list(replies)
        self.prompts: list[str] = []

    def complete_json(self, system: str, user: str) -> tuple[dict[str, Any], int]:
        self.prompts.append(user)
        return (self.replies.pop(0) if self.replies else {}), 100
