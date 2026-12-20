from __future__ import annotations

import http.client
import json
import logging
import math
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

logger = logging.getLogger(__name__)

_RESPONSE_LIMIT_BYTES = 512 * 1024


class LocalAIError(RuntimeError):
    """A local Ollama runtime or inference request failed."""


class InferenceCancelled(LocalAIError):
    """An in-flight Ollama request was cancelled."""


@dataclass(frozen=True)
class LocalModel:
    name: str
    size_bytes: int
    digest: str = ""
    modified_at: str = ""


@dataclass(frozen=True)
class LoadedModel:
    name: str
    size_bytes: int
    vram_bytes: int


@dataclass(frozen=True)
class RuntimeStatus:
    available: bool
    version: str = ""
    models: tuple[LocalModel, ...] = ()
    loaded_models: tuple[LoadedModel, ...] = ()
    error: str = ""


@dataclass(frozen=True)
class InferenceResponse:
    result: dict[str, object]
    latency_seconds: float


class LocalAIProvider:
    """Talk to Ollama only over its fixed loopback HTTP endpoint."""

    _HOST = "127.0.0.1"
    _PORT = 11434

    def __init__(
        self,
        availability_timeout_seconds: float = 2.0,
        inference_timeout_seconds: float = 45.0,
    ) -> None:
        self._availability_timeout_seconds = availability_timeout_seconds
        self._inference_timeout_seconds = inference_timeout_seconds
        self._active_connection: http.client.HTTPConnection | None = None
        self._connection_lock = threading.Lock()
        self._cancel_generation = 0

    def check_runtime(self) -> RuntimeStatus:
        try:
            version_payload = self._request_json(
                "GET",
                "/api/version",
                timeout=self._availability_timeout_seconds,
            )
            tags_payload = self._request_json(
                "GET",
                "/api/tags",
                timeout=self._availability_timeout_seconds,
            )
            ps_payload = self._request_json(
                "GET",
                "/api/ps",
                timeout=self._availability_timeout_seconds,
            )
            version = version_payload.get("version")
            model_rows = tags_payload.get("models", [])
            loaded_rows = ps_payload.get("models", [])
            if not isinstance(version, str) or not isinstance(model_rows, list):
                raise LocalAIError("Ollama returned an invalid runtime inventory.")
            if not isinstance(loaded_rows, list):
                raise LocalAIError("Ollama returned an invalid loaded-model inventory.")
            return RuntimeStatus(
                available=True,
                version=version,
                models=tuple(self._parse_model(row) for row in model_rows),
                loaded_models=tuple(
                    self._parse_loaded_model(row) for row in loaded_rows
                ),
            )
        except LocalAIError as error:
            return RuntimeStatus(available=False, error=str(error))

    def chat_json(
        self,
        model_name: str,
        system_prompt: str,
        user_prompt: str,
        *,
        request_guard: Callable[[], bool] | None = None,
    ) -> InferenceResponse:
        if not model_name.strip():
            raise ValueError("An installed model name is required.")
        started = time.monotonic()
        with self._connection_lock:
            generation = self._cancel_generation
        payload = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "format": "json",
            "stream": False,
            "think": False,
            "keep_alive": "30s",
            "options": {
                "temperature": 0.0,
                "num_ctx": 2048,
                "num_predict": 180,
            },
        }
        try:
            response = self._request_json(
                "POST",
                "/api/chat",
                payload,
                timeout=self._inference_timeout_seconds,
                request_guard=request_guard,
            )
        except LocalAIError as error:
            with self._connection_lock:
                cancelled = generation != self._cancel_generation
            if cancelled:
                raise InferenceCancelled("Local inference was cancelled.") from error
            raise

        message = response.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise LocalAIError("Ollama returned no structured message content.")
        try:
            result = json.loads(content)
        except json.JSONDecodeError as error:
            raise LocalAIError("Ollama returned malformed JSON.") from error
        if not isinstance(result, dict):
            raise LocalAIError("Ollama response must be a JSON object.")
        return InferenceResponse(result, max(0.0, time.monotonic() - started))

    def cancel_current_request(self) -> None:
        with self._connection_lock:
            self._cancel_generation += 1
            connection = self._active_connection
        if connection is not None:
            connection.close()

    def _request_json(
        self,
        method: str,
        path: str,
        payload: Mapping[str, object] | None = None,
        *,
        timeout: float,
        request_guard: Callable[[], bool] | None = None,
    ) -> dict[str, object]:
        body = (
            json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if payload is not None
            else None
        )
        connection = http.client.HTTPConnection(
            self._HOST,
            self._PORT,
            timeout=timeout,
        )
        with self._connection_lock:
            self._active_connection = connection
        try:
            if request_guard is not None and not request_guard():
                raise InferenceCancelled("Local inference was cancelled.")
            headers = {"Accept": "application/json"}
            if body is not None:
                headers["Content-Type"] = "application/json"
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            if response.status < 200 or response.status >= 300:
                raise LocalAIError(
                    f"Local Ollama request failed with HTTP {response.status}."
                )
            response_body = response.read(_RESPONSE_LIMIT_BYTES + 1)
            if len(response_body) > _RESPONSE_LIMIT_BYTES:
                raise LocalAIError("Ollama response exceeded the size limit.")
            try:
                result = json.loads(response_body)
            except json.JSONDecodeError as error:
                raise LocalAIError("Ollama returned malformed JSON.") from error
            if not isinstance(result, dict):
                raise LocalAIError("Ollama response must be a JSON object.")
            return result
        except (OSError, http.client.HTTPException, TimeoutError) as error:
            raise LocalAIError(
                f"Local Ollama request failed: {type(error).__name__}."
            ) from error
        finally:
            with self._connection_lock:
                if self._active_connection is connection:
                    self._active_connection = None
            connection.close()

    def delete_model(self, model_name: str, installed_names: tuple[str, ...]) -> None:
        """Remove a model that is already installed. Refuses names not in the inventory."""
        if model_name not in installed_names:
            raise LocalAIError("Only models currently installed in Ollama can be removed.")
        self._request_json(
            "DELETE",
            "/api/delete",
            {"model": model_name},
            timeout=self._availability_timeout_seconds,
        )

    @staticmethod
    def _parse_model(row: object) -> LocalModel:
        if not isinstance(row, dict):
            raise LocalAIError("Ollama returned an invalid model record.")
        name = row.get("name")
        size = row.get("size", 0)
        digest = row.get("digest", "")
        modified_at = row.get("modified_at", "")
        if (
            not isinstance(name, str)
            or not name
            or isinstance(size, bool)
            or not isinstance(size, int)
            or size < 0
            or not isinstance(digest, str)
            or not isinstance(modified_at, str)
        ):
            raise LocalAIError("Ollama returned invalid model metadata.")
        return LocalModel(name, size, digest, modified_at)

    @staticmethod
    def _parse_loaded_model(row: object) -> LoadedModel:
        if not isinstance(row, dict):
            raise LocalAIError("Ollama returned an invalid loaded-model record.")
        name = row.get("name")
        size = row.get("size", 0)
        vram_size = row.get("size_vram", 0)
        if (
            not isinstance(name, str)
            or isinstance(size, bool)
            or not isinstance(size, int)
            or size < 0
            or isinstance(vram_size, bool)
            or not isinstance(vram_size, int)
            or vram_size < 0
        ):
            raise LocalAIError("Ollama returned invalid loaded-model metadata.")
        return LoadedModel(name, size, vram_size)


def available_system_memory_bytes() -> int | None:
    """Return free Windows physical memory without adding a runtime dependency."""
    try:
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(MemoryStatus)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        if not math.isfinite(float(status.ullAvailPhys)):
            return None
        return int(status.ullAvailPhys)
    except (AttributeError, OSError, TypeError, ValueError):
        logger.debug("Could not read available system memory.")
        return None
