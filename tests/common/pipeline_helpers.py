"""The test double every suite but the server's uses: :class:`FakeLLM`, and what it is told to answer."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Iterable

import httpx

from common.models import ModelConfig, ModelSelector, ModelSpec
from pipeline_v2 import ROLES
from shared.service import MODEL_ROLES as SHARED_ROLES

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_CANDIDATE = REPO_ROOT / "examples" / "candidate"

os.environ.setdefault("ATS_FAKE_KEY", "test-key")


class FakeRole:
    """How one role answers, and what it was asked.

    ``replies`` is consumed in order and the last one repeats, so a retry loop
    can be handed one failure then a success. ``finish_reason`` is reported on
    every reply — ``"length"`` plays a reply the token cap cut off. A reply
    that is a dict is sent as the whole response body; one that is a function
    is called with the request body and answers with either — the way to
    script calls that run side by side and arrive in any order. ``error``,
    when set, is raised instead of answering; ``gate`` holds the reply until it
    is opened. ``calls`` are the request bodies, as JSON, plus the URL ``path``.
    """

    def __init__(self) -> None:
        self.replies = ["{}"]
        self.finish_reason = "stop"
        self.error: Exception | None = None
        self.gate: threading.Event | None = None
        self.calls: list[dict] = []

    @property
    def last_prompt(self) -> str:
        return "\n".join(m["content"] or "" for m in self.calls[-1]["messages"])


class FakeLLM(ModelSelector):
    """A real :class:`ModelSelector` with a fake HTTP transport underneath.

    Only the transport is replaced, so everything the server relies on —
    request assembly, structured output, retries, usage — is the production
    code path. Role ``r`` calls model ``fake-r``; ``llm[r]`` is its
    :class:`FakeRole`. ``roles`` are the roles built (the shared calls' and the
    pipeline's by default), and ``specs`` sets a role's ``ModelSpec`` fields.
    """

    def __init__(self, *, roles: Iterable[str] = (*SHARED_ROLES, *ROLES), **specs: dict) -> None:
        self.roles = {role: FakeRole() for role in roles}
        config = ModelConfig(
            provider={"api_key_env": "ATS_FAKE_KEY", "base_url": "http://fake.invalid/v1"},
            defaults={},
            models={role: ModelSpec(model=f"fake-{role}", **specs.get(role, {})) for role in self.roles},
        )
        transport = httpx.MockTransport(self._answer)
        super().__init__(config, http_client=httpx.Client(transport=transport))

    def __getitem__(self, role: str) -> FakeRole:
        return self.roles[role]

    def _answer(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        role = self.roles[body["model"].removeprefix("fake-")]
        if role.gate is not None:
            assert role.gate.wait(timeout=10), "the gate was never opened"
        role.calls.append({**body, "path": request.url.path})
        if role.error is not None:
            raise role.error
        content = role.replies.pop(0) if len(role.replies) > 1 else role.replies[0]
        if callable(content):
            content = content(body)
        if isinstance(content, dict):
            return httpx.Response(200, json=content)
        return httpx.Response(200, json=completion(body["model"], content, role.finish_reason))


def completion(model: str, content: str, finish_reason: str = "stop") -> dict:
    """A chat.completion body: 11 tokens in, 22 out, 2 of them thinking."""
    return {
        "id": "fake",
        "object": "chat.completion",
        "created": 0,
        "model": model,
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": {"role": "assistant", "content": content},
            }
        ],
        "usage": {
            "prompt_tokens": 11,
            "completion_tokens": 22,
            "total_tokens": 33,
            "completion_tokens_details": {"reasoning_tokens": 2},
        },
    }


def tool_completion(model: str, calls: list[tuple[str, dict]]) -> dict:
    """A chat.completion body that calls tools: ``[(name, arguments), ...]``."""
    body = completion(model, None, "tool_calls")
    body["choices"][0]["message"]["tool_calls"] = [
        {"id": f"call_{n}", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
        for n, (name, arguments) in enumerate(calls)
    ]
    return body


# --- reading a request body ---------------------------------------------------
def user_text(body: dict) -> str:
    """The first user message of a request body: what a step was given."""
    return next(m["content"] for m in body["messages"] if m["role"] == "user")


def section(body: dict, name: str):
    """The JSON a step's input carries under ``NAME:``."""
    after = user_text(body).split(f"{name}:\n", 1)[1]
    return json.JSONDecoder().raw_decode(after)[0]
