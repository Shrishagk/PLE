"""Provider-agnostic client over the competition-injected model proxy.

The evaluator sets OPENAI_BASE_URL / MODEL_BASE_URL and OPENAI_API_KEY /
MODEL_API_KEY for every sponsored model. This module uses the OpenAI SDK with
no hardcoded base URL or key. Call only MODEL_NAME (the declared model_api).
"""

from __future__ import annotations

import os
import re
from typing import Any

import openai

MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")
CONTEXT_FULL = re.compile(
    r"context.?(length|window)|prompt is too long|maximum prompt length"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
RETRY_WAITS = (5, 15, 30, 60, 120)
CUT_KEEP = 1000
RESULT_CHARS = 20_000


def model_name() -> str:
    return os.environ.get("MODEL_NAME") or os.environ.get("MODEL") or ""


def reasoning_effort(name: str | None = None) -> str:
    name = (name or model_name()).lower()
    override = os.environ.get("REASONING_EFFORT")
    if override:
        return override
    return "max" if any(m in name for m in MAX_EFFORT_MODELS) else "high"


def max_output_tokens() -> int:
    return int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))


def clip(text: str, limit: int = RESULT_CHARS) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return (
        f"{text[:half]}\n[... {len(text) - limit} characters cut ...]\n{text[-half:]}"
    )


def cache_mark(name: str | None = None) -> bool:
    return "claude" in (name or model_name()).lower()


def marked(messages: list[dict[str, Any]], *, claude: bool | None = None) -> list[dict[str, Any]]:
    """Mark the system prompt and newest message for Claude prompt caching."""
    if not (cache_mark() if claude is None else claude):
        return messages
    out = list(messages)
    for i in {0, len(out) - 1}:
        m, content = out[i], out[i].get("content")
        if isinstance(content, str) and content:
            out[i] = {
                **m,
                "content": [{
                    "type": "text",
                    "text": content,
                    "cache_control": {"type": "ephemeral"},
                }],
            }
        else:
            out[i] = {**m, "cache_control": {"type": "ephemeral"}}
    return out


def shorten_tool_results(messages: list[dict[str, Any]]) -> bool:
    """Truncate older long tool results in place. Returns whether anything changed."""
    long = [
        n
        for n, m in enumerate(messages)
        if m.get("role") == "tool" and isinstance(m.get("content"), str)
        and len(m["content"]) > 2 * CUT_KEEP
    ]
    if not long:
        return False
    cut = long[: max(1, len(long) // 2)]
    for n in cut:
        messages[n]["content"] = (
            messages[n]["content"][:CUT_KEEP]
            + "\n[... cut to save context; run the tool again if needed]"
        )
    return True


class LLMClient:
    """Async chat client bound to the injected OpenAI-compatible proxy."""

    def __init__(self, session: Any | None = None):
        self.session = session
        self.model = model_name()
        if not self.model:
            raise RuntimeError("MODEL_NAME is not set (evaluator injects it)")
        self.effort = reasoning_effort(self.model)
        self.max_tokens = max_output_tokens()
        # No base_url/api_key: OPENAI_BASE_URL and OPENAI_API_KEY are injected.
        # 1800 s matches the egress proxy's 30-minute idle limit.
        self._client = openai.AsyncOpenAI(max_retries=5, timeout=1800)

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        tool_choice: str | dict[str, Any] = "auto",
        timeout: float | None = None,
    ) -> Any:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": marked(messages),
            "reasoning_effort": self.effort,
            "max_completion_tokens": self.max_tokens,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = tool_choice
        import asyncio

        reply = await asyncio.wait_for(
            self._client.chat.completions.create(**kwargs),
            timeout,
        )
        await self._report_usage(reply)
        return reply

    async def _report_usage(self, reply: Any) -> None:
        if not self.session or not getattr(reply, "usage", None):
            return
        details = getattr(reply.usage, "prompt_tokens_details", None)
        await self.session.usage(
            self.model,
            reply.usage.prompt_tokens,
            reply.usage.completion_tokens,
            getattr(details, "cached_tokens", 0) or 0,
        )
        budget = getattr(self.session, "budget", None)
        if budget is not None:
            budget.record(
                reply.usage.prompt_tokens,
                reply.usage.completion_tokens,
            )

    async def recover(self, messages: list[dict[str, Any]], exc: Exception, waits, until: float) -> bool:
        """Handle a failed model call. True means retry."""
        import asyncio

        status = getattr(exc, "status_code", None)
        if status == 400 and CONTEXT_FULL.search(str(exc)):
            changed = shorten_tool_results(messages)
            if changed and self.session:
                await self.session.log("context full: cut old tool results")
            return changed
        wait = next(waits, None)
        if wait is None or not (
            status is None or status in (408, 409, 429) or status >= 500
        ):
            return False
        left = self.session.time_left() if self.session else None
        if left is not None and left > until:
            wait = min(wait, left - until)
        if self.session:
            await self.session.log(
                f"model call failed ({str(exc)[:200]}); again in {wait:.0f} s"
            )
        await asyncio.sleep(wait)
        return True
