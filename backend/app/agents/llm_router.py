from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelHTTPError

T = TypeVar("T", bound=BaseModel)


class TokenBudgetExceededError(RuntimeError):
    pass


class LLMNotConfiguredError(RuntimeError):
    pass


@dataclass
class LLMCallOutcome:
    output: Any
    model_used: str
    fallback_triggered: bool
    retry_attempts: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    http_status: int


class Chaos429Tracker:
    """Tracks one-shot chaos 429 injection per thread_id."""

    def __init__(self) -> None:
        self._fired: set[str] = set()

    def should_inject(self, thread_id: str, enabled: bool) -> bool:
        if not enabled or thread_id in self._fired:
            return False
        self._fired.add(thread_id)
        return True

    def clear(self, thread_id: str) -> None:
        self._fired.discard(thread_id)


def normalize_model_name(model_name: str) -> str:
    """Keep pydantic-ai v2 google: prefix normalized cleanly."""
    if model_name.startswith("google-gla:"):
        return "google:" + model_name[len("google-gla:") :]
    return model_name


def extract_usage_tokens(result: Any) -> tuple[int, int, int]:
    """Safely extract (input_tokens, output_tokens, total_tokens) from RunResult."""
    try:
        usage = result.usage()
    except (AttributeError, TypeError, ValueError):
        return 0, 0, 0
    inp = int(getattr(usage, "input_tokens", None) or getattr(usage, "request_tokens", None) or 0)
    out = int(getattr(usage, "output_tokens", None) or getattr(usage, "response_tokens", None) or 0)
    reasoning = int(getattr(usage, "output_reasoning_tokens", None) or 0)
    tot_attr = getattr(usage, "total_tokens", None)
    if callable(tot_attr):
        tot = int(tot_attr())
    elif isinstance(tot_attr, int):
        tot = tot_attr
    else:
        tot = inp + out + reasoning
    return inp, out + reasoning, max(tot, inp + out + reasoning)


def build_google_low_thinking_settings(model_name: str) -> Any:
    """Return low-latency thinking config for Google Gemini 4 models when available."""
    if not normalize_model_name(model_name).startswith("google:"):
        return None
    try:
        from pydantic_ai.models.google import GoogleModelSettings

        return GoogleModelSettings(google_thinking_config={"thinking_level": "low"})
    except ImportError:
        return None


ModelOverrideFn = Callable[[str, str, str, type[BaseModel], int], Awaitable[tuple[Any, int, int]]]


async def run_agent_with_fallback[T: BaseModel](
    *,
    output_type: type[T],
    system_prompt: str,
    user_prompt: str,
    primary_model: str,
    fallback_model: str,
    thread_id: str,
    node_name: str,
    inject_429: bool = False,
    chaos_tracker: Chaos429Tracker | None = None,
    tokens_used_so_far: int = 0,
    max_run_tokens: int = 60000,
    model_settings: Any = None,
    on_warning_event: Callable[[str, int | None, int, str], Awaitable[None]] | None = None,
    model_override: ModelOverrideFn | None = None,
) -> LLMCallOutcome:
    """Execute a structured Pydantic AI agent call with Chaos 429 hook, backoff, and fallback."""
    if tokens_used_so_far >= max_run_tokens:
        raise TokenBudgetExceededError(
            f"Run token budget exceeded ({tokens_used_so_far}/{max_run_tokens} tokens)."
        )

    primary = normalize_model_name(primary_model)
    fallback = normalize_model_name(fallback_model)
    attempt_models = [primary]
    if fallback != primary:
        attempt_models.append(fallback)
    else:
        attempt_models.append(primary)

    retry_attempts = 0
    fallback_triggered = False
    last_error: Exception | None = None

    for idx, model_name in enumerate(attempt_models):
        is_fallback_attempt = idx > 0
        try:
            # Chaos Mode 429 hook on the first LLM attempt for this thread_id.
            if (
                idx == 0
                and chaos_tracker is not None
                and chaos_tracker.should_inject(thread_id, inject_429)
            ):
                raise ModelHTTPError(
                    status_code=429,
                    model_name=model_name,
                    body={"error": "Chaos Mode: simulated HTTP 429 rate limit on primary model"},
                )

            if model_override is not None:
                output, inp, out = await model_override(
                    node_name, model_name, user_prompt, output_type, idx
                )
                tot = inp + out
            else:
                agent = Agent(
                    model_name,
                    output_type=output_type,
                    system_prompt=system_prompt,
                    retries=2,
                )
                result = await agent.run(
                    user_prompt,
                    model_settings=model_settings,
                )
                output = result.output
                inp, out, tot = extract_usage_tokens(result)

            if tokens_used_so_far + tot > max_run_tokens:
                raise TokenBudgetExceededError(
                    f"Run token budget exceeded after {node_name} "
                    f"({tokens_used_so_far + tot}/{max_run_tokens} tokens)."
                )

            return LLMCallOutcome(
                output=output,
                model_used=model_name,
                fallback_triggered=fallback_triggered or is_fallback_attempt,
                retry_attempts=retry_attempts,
                input_tokens=inp,
                output_tokens=out,
                total_tokens=tot,
                http_status=200,
            )

        except ModelHTTPError as exc:
            last_error = exc
            if exc.status_code in {429, 500, 502, 503, 504} and idx < len(attempt_models) - 1:
                retry_attempts += 1
                fallback_triggered = True
                delay = 0.25 * (2**idx) + random.uniform(0.03, 0.1)
                if on_warning_event:
                    await on_warning_event(
                        f"HTTP {exc.status_code} on {model_name}; backing off {int(delay * 1000)}ms "
                        f"and falling back to {attempt_models[idx + 1]}",
                        exc.status_code,
                        retry_attempts,
                        model_name,
                    )
                await asyncio.sleep(delay)
                continue
            raise

    if last_error is not None:
        raise last_error
    raise RuntimeError(f"LLM call failed unexpectedly for node '{node_name}'.")
