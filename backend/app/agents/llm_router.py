from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelHTTPError

from app.security.redactor import redact_secrets

logger = logging.getLogger(__name__)
PER_CALL_TIMEOUT_SECONDS = 20.0
GOOGLE_EMERGENCY_FALLBACKS = (
    "google:gemini-3.5-flash-lite",
    "google:gemini-3.1-flash-lite",
    "google:gemini-2.5-flash",
    "google:gemini-2.5-flash-lite",
)
T = TypeVar("T", bound=BaseModel)


class TokenBudgetExceededError(RuntimeError):
    pass


class LLMNotConfiguredError(RuntimeError):
    pass


class LLMCallTimeoutError(RuntimeError):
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
    """Tracks one-shot chaos 429 injection and sticky healthy fallback model per thread_id."""

    def __init__(self) -> None:
        self._fired: set[str] = set()
        self._sticky_model: dict[str, str] = {}

    def should_inject(self, thread_id: str, enabled: bool) -> bool:
        if not enabled or thread_id in self._fired:
            return False
        self._fired.add(thread_id)
        return True

    def get_sticky_model(self, thread_id: str) -> str | None:
        return self._sticky_model.get(thread_id)

    def set_sticky_model(self, thread_id: str, model_name: str) -> None:
        self._sticky_model[thread_id] = model_name

    def clear(self, thread_id: str) -> None:
        self._fired.discard(thread_id)
        self._sticky_model.pop(thread_id, None)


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


def _build_model_instance(model_name: str) -> Any:
    """Disable google-genai hidden multi-minute retries so our router controls fallback."""
    normalized = normalize_model_name(model_name)
    if not normalized.startswith("google:"):
        return normalized
    raw_name = normalized.split(":", 1)[1]
    try:
        from google.genai.types import HttpRetryOptions
        from pydantic_ai.models.google import GoogleModel
        from pydantic_ai.providers.google import GoogleProvider

        provider = GoogleProvider(retry_options=HttpRetryOptions(attempts=1))
        return GoogleModel(raw_name, provider=provider)
    except (ImportError, TypeError, ValueError):
        return normalized


def build_google_low_thinking_settings(model_name: str) -> Any:
    """Return low-latency thinking config for Google Gemini 4 models only."""
    normalized = normalize_model_name(model_name).lower()
    if not normalized.startswith("google:") or "gemini-4" not in normalized:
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
    low_thinking: bool = False,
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
    elif model_override is not None:
        attempt_models.append(primary)
    if model_override is None and primary.startswith("google:"):
        for extra in GOOGLE_EMERGENCY_FALLBACKS:
            if extra not in attempt_models:
                attempt_models.append(extra)
    if model_override is None and chaos_tracker is not None and not inject_429:
        sticky = chaos_tracker.get_sticky_model(thread_id)
        if sticky and sticky in attempt_models:
            attempt_models.remove(sticky)
            attempt_models.insert(0, sticky)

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
                effective_settings = (
                    build_google_low_thinking_settings(model_name)
                    if low_thinking
                    else model_settings
                )
                agent = Agent(
                    _build_model_instance(model_name),
                    output_type=output_type,
                    system_prompt=system_prompt,
                    retries=1,
                )
                result = await asyncio.wait_for(
                    agent.run(
                        user_prompt,
                        model_settings=effective_settings,
                    ),
                    timeout=PER_CALL_TIMEOUT_SECONDS,
                )
                output = result.output
                inp, out, tot = extract_usage_tokens(result)

            if tokens_used_so_far + tot > max_run_tokens:
                raise TokenBudgetExceededError(
                    f"Run token budget exceeded after {node_name} "
                    f"({tokens_used_so_far + tot}/{max_run_tokens} tokens)."
                )

            if (fallback_triggered or is_fallback_attempt) and chaos_tracker is not None:
                chaos_tracker.set_sticky_model(thread_id, model_name)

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

        except (ModelHTTPError, TimeoutError) as exc:
            last_error = exc
            is_timeout = isinstance(exc, TimeoutError)
            status_code = 504 if is_timeout else exc.status_code
            safe_detail, _ = redact_secrets(
                f"timed out after {PER_CALL_TIMEOUT_SECONDS}s"
                if is_timeout
                else str(getattr(exc, "body", "") or exc)[:240]
            )
            if (is_timeout or status_code in {404, 429, 500, 502, 503, 504}) and idx < len(
                attempt_models
            ) - 1:
                retry_attempts += 1
                fallback_triggered = True
                delay = min(1.0, 0.25 * (2**idx)) + random.uniform(0.03, 0.1)
                logger.warning(
                    "LLM %s on %s (node=%s, status=%s): %s — falling back to %s",
                    "timeout" if is_timeout else "HTTP error",
                    model_name,
                    node_name,
                    status_code,
                    safe_detail,
                    attempt_models[idx + 1],
                )
                if on_warning_event:
                    await on_warning_event(
                        f"HTTP {status_code} on {model_name}; backing off {int(delay * 1000)}ms "
                        f"and falling back to {attempt_models[idx + 1]}",
                        status_code,
                        retry_attempts,
                        model_name,
                    )
                await asyncio.sleep(delay)
                continue
            logger.warning(
                "LLM final failure on %s (node=%s, status=%s): %s",
                model_name,
                node_name,
                status_code,
                safe_detail,
            )
            if is_timeout:
                raise LLMCallTimeoutError(
                    f"LLM call timed out after {PER_CALL_TIMEOUT_SECONDS}s on {model_name}."
                ) from exc
            raise

    if last_error is not None:
        raise last_error
    raise RuntimeError(f"LLM call failed unexpectedly for node '{node_name}'.")
