"""Provider reliability state tracking, circuit breaker, and bounded retries.

Separates server connection state from model availability/loaded state, tracks
last success/failure timestamps, performs bounded exponential backoff only on
transient retryable errors, and emits clear human-readable transition banners.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from paws_ai.intelligence.providers.base import (
    AIProviderError,
    ProviderUnavailableError,
    RateLimitError,
    RequestCancelledError,
    RequestTimeoutError,
)

BANNER_AI_UNAVAILABLE = (
    "AI classification temporarily unavailable. Rule-based classification is active."
)
BANNER_AI_RESTORED = "AI classification restored."

RETRYABLE_ERRORS: tuple[type[AIProviderError], ...] = (
    ProviderUnavailableError,
    RequestTimeoutError,
    RateLimitError,
)


@dataclass(frozen=True)
class ProviderRuntimeState:
    """Thread-safe snapshot of a provider's connection and circuit-breaker state."""

    provider_id: str
    connection_state: str = (
        "unknown"  # unknown | connected | degraded | disconnected | circuit_open
    )
    model_available: bool = False
    model_loaded: bool = False
    model_name: str = ""
    last_success_at: str = ""
    last_failure_at: str = ""
    last_failure_reason: str = ""
    consecutive_failures: int = 0
    circuit_open_until: float = 0.0
    banner_message: str = ""


class ProviderReliabilityTracker:
    """Tracks health transitions, circuit breakers, and retry eligibility per provider."""

    def __init__(
        self,
        *,
        failure_threshold: int = 3,
        cooldown_seconds: float = 60.0,
        monotonic: Callable[[], float] = time.monotonic,
        now_utc: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1.")
        if cooldown_seconds < 0.0:
            raise ValueError("cooldown_seconds cannot be negative.")
        self._lock = threading.RLock()
        self._failure_threshold = failure_threshold
        self._cooldown_seconds = cooldown_seconds
        self._monotonic = monotonic
        self._now_utc = now_utc
        self._states: dict[str, ProviderRuntimeState] = {}
        self._ever_failed: set[str] = set()

    def state(self, provider_id: str) -> ProviderRuntimeState:
        key = provider_id.strip().lower()
        with self._lock:
            current = self._states.get(key)
            if current is None:
                return ProviderRuntimeState(provider_id=key)
            if (
                current.connection_state == "circuit_open"
                and self._monotonic() >= current.circuit_open_until
            ):
                # Half-open: allow one probe request.
                return ProviderRuntimeState(
                    provider_id=current.provider_id,
                    connection_state="degraded",
                    model_available=current.model_available,
                    model_loaded=current.model_loaded,
                    model_name=current.model_name,
                    last_success_at=current.last_success_at,
                    last_failure_at=current.last_failure_at,
                    last_failure_reason=current.last_failure_reason,
                    consecutive_failures=current.consecutive_failures,
                    circuit_open_until=0.0,
                    banner_message=current.banner_message,
                )
            return current

    def all_states(self) -> dict[str, ProviderRuntimeState]:
        with self._lock:
            keys = list(self._states)
        return {key: self.state(key) for key in keys}

    def allow_request(self, provider_id: str) -> tuple[bool, str]:
        """Return ``(allowed, reason)`` respecting the provider's circuit breaker."""
        st = self.state(provider_id)
        if st.connection_state == "circuit_open":
            remaining = max(0.0, st.circuit_open_until - self._monotonic())
            return (
                False,
                f"Circuit breaker open for '{st.provider_id}' "
                f"(retrying in {remaining:.0f}s). {BANNER_AI_UNAVAILABLE}",
            )
        return True, ""

    def record_health(
        self,
        provider_id: str,
        *,
        connected: bool,
        model_available: bool = False,
        model_loaded: bool = False,
        model_name: str = "",
        error: str = "",
    ) -> ProviderRuntimeState:
        """Update connection and model state independently."""
        key = provider_id.strip().lower()
        with self._lock:
            prev = self._states.get(key, ProviderRuntimeState(provider_id=key))
            ts = self._now_utc().isoformat(timespec="seconds")
            if connected:
                restored = key in self._ever_failed and prev.connection_state in {
                    "disconnected",
                    "degraded",
                    "circuit_open",
                }
                banner = BANNER_AI_RESTORED if restored else ""
                if restored:
                    self._ever_failed.discard(key)
                updated = ProviderRuntimeState(
                    provider_id=key,
                    connection_state="connected",
                    model_available=model_available,
                    model_loaded=model_loaded,
                    model_name=model_name or prev.model_name,
                    last_success_at=prev.last_success_at,
                    last_failure_at=prev.last_failure_at,
                    last_failure_reason=error,
                    consecutive_failures=0,
                    circuit_open_until=0.0,
                    banner_message=banner,
                )
            else:
                self._ever_failed.add(key)
                updated = ProviderRuntimeState(
                    provider_id=key,
                    connection_state="disconnected",
                    model_available=False,
                    model_loaded=False,
                    model_name=model_name or prev.model_name,
                    last_success_at=prev.last_success_at,
                    last_failure_at=ts,
                    last_failure_reason=error[:240],
                    consecutive_failures=prev.consecutive_failures,
                    circuit_open_until=prev.circuit_open_until,
                    banner_message=BANNER_AI_UNAVAILABLE,
                )
            self._states[key] = updated
            return updated

    def record_success(
        self,
        provider_id: str,
        *,
        model_name: str = "",
    ) -> ProviderRuntimeState:
        key = provider_id.strip().lower()
        with self._lock:
            prev = self._states.get(key, ProviderRuntimeState(provider_id=key))
            restored = key in self._ever_failed
            self._ever_failed.discard(key)
            updated = ProviderRuntimeState(
                provider_id=key,
                connection_state="connected",
                model_available=True,
                model_loaded=True,
                model_name=model_name or prev.model_name,
                last_success_at=self._now_utc().isoformat(timespec="seconds"),
                last_failure_at=prev.last_failure_at,
                last_failure_reason="",
                consecutive_failures=0,
                circuit_open_until=0.0,
                banner_message=BANNER_AI_RESTORED if restored else "",
            )
            self._states[key] = updated
            return updated

    def record_failure(
        self,
        provider_id: str,
        *,
        reason: str,
        transient: bool = True,
        model_name: str = "",
    ) -> ProviderRuntimeState:
        key = provider_id.strip().lower()
        with self._lock:
            prev = self._states.get(key, ProviderRuntimeState(provider_id=key))
            self._ever_failed.add(key)
            count = prev.consecutive_failures + 1 if transient else prev.consecutive_failures
            open_until = prev.circuit_open_until
            conn_state = "degraded" if transient else prev.connection_state
            if transient and count >= self._failure_threshold:
                conn_state = "circuit_open"
                open_until = self._monotonic() + self._cooldown_seconds
            elif not transient and prev.connection_state == "unknown":
                conn_state = "connected"
            updated = ProviderRuntimeState(
                provider_id=key,
                connection_state=conn_state,
                model_available=prev.model_available if transient else False,
                model_loaded=prev.model_loaded if transient else False,
                model_name=model_name or prev.model_name,
                last_success_at=prev.last_success_at,
                last_failure_at=self._now_utc().isoformat(timespec="seconds"),
                last_failure_reason=reason[:240],
                consecutive_failures=count,
                circuit_open_until=open_until,
                banner_message=BANNER_AI_UNAVAILABLE,
            )
            self._states[key] = updated
            return updated


def retry_with_backoff[T](
    operation: Callable[[], T],
    *,
    max_retries: int = 2,
    base_delay_seconds: float = 0.5,
    max_delay_seconds: float = 4.0,
    sleep: Callable[[float], None] = time.sleep,
    cancel_check: Callable[[], bool] | None = None,
) -> T:
    """Execute ``operation`` with bounded exponential backoff on retryable errors."""
    attempts = 0
    while True:
        if cancel_check is not None and cancel_check():
            raise RequestCancelledError("Request cancelled before attempt.")
        try:
            return operation()
        except RETRYABLE_ERRORS as error:
            if attempts >= max_retries or not getattr(error, "retryable", True):
                raise
            delay = min(max_delay_seconds, base_delay_seconds * (2**attempts))
            retry_after = getattr(error, "retry_after_seconds", None)
            if isinstance(retry_after, (int, float)) and retry_after > 0:
                delay = min(max_delay_seconds, float(retry_after))
            attempts += 1
            if cancel_check is not None and cancel_check():
                raise RequestCancelledError("Request cancelled during retry backoff.") from error
            sleep(delay)
