"""Dynamic hardware resource detection and local model suitability checks."""

from __future__ import annotations

import logging
import math
import shutil
import subprocess
import sys
from dataclasses import dataclass

from paws_ai.intelligence.providers.base import ModelInfo

logger = logging.getLogger(__name__)

DEFAULT_SAFETY_RESERVE_BYTES = 1024**3  # 1.0 GiB reserve for OS, Qt, and competing apps
DEFAULT_GPU_VRAM_RESERVE_BYTES = 256 * 1024**2  # 256 MiB VRAM headroom
MIN_KV_CACHE_BYTES = 64 * 1024**2  # 64 MiB minimum KV-cache estimate
_MIB_BYTES = 1024 * 1024
_GIB_BYTES = 1024**3


@dataclass(frozen=True)
class HardwareSnapshot:
    """Point-in-time host memory snapshot."""

    total_ram_bytes: int | None
    available_ram_bytes: int | None
    gpu_available: bool = False
    gpu_name: str = ""
    gpu_total_vram_bytes: int | None = None
    gpu_free_vram_bytes: int | None = None


@dataclass(frozen=True)
class ModelSuitability:
    """Assessment of whether a local model can run safely on current hardware."""

    eligible: bool
    reason_code: str
    reason: str
    required_ram_bytes: int | None
    estimated_kv_bytes: int
    available_ram_bytes: int | None
    using_gpu: bool = False
    hardware: HardwareSnapshot | None = None


def _query_windows_memory() -> tuple[int | None, int | None]:
    """Return ``(total_phys_bytes, avail_phys_bytes)`` on Windows, else ``(None, None)``."""
    if sys.platform != "win32":
        return None, None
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
            return None, None
        total = status.ullTotalPhys
        avail = status.ullAvailPhys
        if not math.isfinite(float(total)) or not math.isfinite(float(avail)):
            return None, None
        return int(total), int(avail)
    except (AttributeError, OSError, TypeError, ValueError):
        logger.debug("Could not read Windows system memory metrics.")
        return None, None


def available_system_memory_bytes() -> int | None:
    """Return free Windows physical memory without adding a runtime dependency."""
    _, available = _query_windows_memory()
    return available


def total_system_memory_bytes() -> int | None:
    """Return total Windows physical memory without adding a runtime dependency."""
    total, _ = _query_windows_memory()
    return total


def detect_gpu_memory(
    *,
    timeout_seconds: float = 1.5,
) -> tuple[bool, str, int | None, int | None]:
    """Probe NVIDIA GPU VRAM via ``nvidia-smi`` when installed.

    Returns ``(gpu_available, name, total_vram_bytes, free_vram_bytes)``.
    Always fails softly when ``nvidia-smi`` is absent, times out, or returns
    unparseable output so callers never assume GPU availability.
    """
    executable = shutil.which("nvidia-smi")
    if not executable:
        return False, "", None, None
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        completed = subprocess.run(
            [
                executable,
                "--query-gpu=name,memory.total,memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
            creationflags=creationflags,
        )
    except (OSError, subprocess.SubprocessError):
        logger.debug("GPU VRAM probe failed or timed out.")
        return False, "", None, None
    if completed.returncode != 0 or not completed.stdout.strip():
        return False, "", None, None
    first_line = completed.stdout.strip().splitlines()[0]
    parts = [part.strip() for part in first_line.split(",")]
    if len(parts) < 3:
        return False, "", None, None
    try:
        name = parts[0]
        total_mib = float(parts[1])
        free_mib = float(parts[2])
        if not math.isfinite(total_mib) or not math.isfinite(free_mib):
            return False, "", None, None
        if total_mib <= 0 or free_mib < 0:
            return False, "", None, None
        return True, name, int(total_mib * _MIB_BYTES), int(free_mib * _MIB_BYTES)
    except ValueError:
        logger.debug("Could not parse nvidia-smi output.")
        return False, "", None, None


def detect_hardware(*, include_gpu: bool = True) -> HardwareSnapshot:
    """Capture a safe point-in-time snapshot of system RAM and optional GPU VRAM."""
    total_ram, available_ram = _query_windows_memory()
    if include_gpu:
        gpu_available, gpu_name, gpu_total, gpu_free = detect_gpu_memory()
    else:
        gpu_available, gpu_name, gpu_total, gpu_free = False, "", None, None
    return HardwareSnapshot(
        total_ram_bytes=total_ram,
        available_ram_bytes=available_ram,
        gpu_available=gpu_available,
        gpu_name=gpu_name,
        gpu_total_vram_bytes=gpu_total,
        gpu_free_vram_bytes=gpu_free,
    )


def estimate_kv_cache_bytes(model_size_bytes: int, *, num_ctx: int = 2048) -> int:
    """Conservatively estimate KV-cache and runtime activation overhead."""
    if model_size_bytes <= 0 or num_ctx <= 0:
        return MIN_KV_CACHE_BYTES
    scaled = int(model_size_bytes * 0.08 * (num_ctx / 2048.0))
    return max(MIN_KV_CACHE_BYTES, scaled)


def estimate_model_memory_bytes(
    model_size_bytes: int,
    *,
    num_ctx: int = 2048,
    safety_reserve_bytes: int = DEFAULT_SAFETY_RESERVE_BYTES,
) -> tuple[int, int]:
    """Return ``(total_required_ram_bytes, estimated_kv_cache_bytes)``."""
    kv_bytes = estimate_kv_cache_bytes(model_size_bytes, num_ctx=num_ctx)
    total_required = model_size_bytes + kv_bytes + max(0, safety_reserve_bytes)
    return total_required, kv_bytes


def _format_gib(value_bytes: int | None) -> str:
    if value_bytes is None:
        return "unknown"
    return f"{value_bytes / _GIB_BYTES:.1f} GiB"


def assess_local_model_suitability(
    model: ModelInfo | None,
    hardware: HardwareSnapshot | None = None,
    *,
    num_ctx: int = 2048,
    safety_reserve_bytes: int = DEFAULT_SAFETY_RESERVE_BYTES,
) -> ModelSuitability:
    """Decide dynamically whether ``model`` can run safely without starving the host.

    Never relies on fixed total-RAM compatibility tiers and never approves a
    model whose footprint or current free memory cannot be determined.
    """
    if model is None:
        return ModelSuitability(
            eligible=False,
            reason_code="no_model",
            reason="Skipped: no local model is selected or installed (rule-based fallback active).",
            required_ram_bytes=None,
            estimated_kv_bytes=0,
            available_ram_bytes=hardware.available_ram_bytes if hardware is not None else None,
            hardware=hardware,
        )

    if model.size_bytes is None or model.size_bytes <= 0:
        return ModelSuitability(
            eligible=False,
            reason_code="unknown_model_size",
            reason=(
                f"Skipped: model '{model.name}' has an unknown memory footprint "
                "(rule-based fallback active)."
            ),
            required_ram_bytes=None,
            estimated_kv_bytes=0,
            available_ram_bytes=hardware.available_ram_bytes if hardware is not None else None,
            hardware=hardware,
        )

    snapshot = hardware if hardware is not None else detect_hardware()
    required_ram_bytes, kv_bytes = estimate_model_memory_bytes(
        model.size_bytes,
        num_ctx=num_ctx,
        safety_reserve_bytes=safety_reserve_bytes,
    )
    avail_ram = snapshot.available_ram_bytes

    if avail_ram is None:
        return ModelSuitability(
            eligible=False,
            reason_code="hardware_unavailable",
            reason=(
                f"Skipped: available system memory could not be determined for '{model.name}' "
                f"(estimated requirement {_format_gib(required_ram_bytes)}; "
                "rule-based fallback active)."
            ),
            required_ram_bytes=required_ram_bytes,
            estimated_kv_bytes=kv_bytes,
            available_ram_bytes=None,
            hardware=snapshot,
        )

    # Prefer GPU VRAM check only when an NVIDIA GPU reports live free VRAM and
    # the host still retains modest RAM headroom (weights + KV cache live on VRAM).
    required_vram = model.size_bytes + kv_bytes + DEFAULT_GPU_VRAM_RESERVE_BYTES
    gpu_host_ram_reserve = min(safety_reserve_bytes, 512 * _MIB_BYTES)
    hybrid_required_ram: int | None = None
    gpu_label = snapshot.gpu_name or "GPU"
    if (
        snapshot.gpu_available
        and snapshot.gpu_free_vram_bytes is not None
        and snapshot.gpu_free_vram_bytes >= required_vram
        and avail_ram >= gpu_host_ram_reserve
    ):
        return ModelSuitability(
            eligible=True,
            reason_code="ok_gpu",
            reason=(
                f"Ready with '{model.name}' on {gpu_label} "
                f"({_format_gib(snapshot.gpu_free_vram_bytes)} free VRAM, "
                f"{_format_gib(avail_ram)} free RAM)."
            ),
            required_ram_bytes=required_ram_bytes,
            estimated_kv_bytes=kv_bytes,
            available_ram_bytes=avail_ram,
            using_gpu=True,
            hardware=snapshot,
        )

    # Hybrid GPU + CPU RAM offload (standard Ollama/llama.cpp behavior when a model
    # exceeds free VRAM but fits across usable VRAM + free host RAM).
    if (
        snapshot.gpu_available
        and snapshot.gpu_free_vram_bytes is not None
        and snapshot.gpu_free_vram_bytes > DEFAULT_GPU_VRAM_RESERVE_BYTES
    ):
        usable_vram = snapshot.gpu_free_vram_bytes - DEFAULT_GPU_VRAM_RESERVE_BYTES
        cpu_spill = max(0, model.size_bytes + kv_bytes - usable_vram)
        hybrid_required_ram = cpu_spill + max(0, safety_reserve_bytes)
        if avail_ram >= hybrid_required_ram:
            return ModelSuitability(
                eligible=True,
                reason_code="ok_gpu_hybrid",
                reason=(
                    f"Ready with '{model.name}' using {gpu_label} + RAM hybrid offload "
                    f"({_format_gib(snapshot.gpu_free_vram_bytes)} free VRAM, "
                    f"{_format_gib(avail_ram)} free RAM)."
                ),
                required_ram_bytes=hybrid_required_ram,
                estimated_kv_bytes=kv_bytes,
                available_ram_bytes=avail_ram,
                using_gpu=True,
                hardware=snapshot,
            )

    if avail_ram >= required_ram_bytes:
        return ModelSuitability(
            eligible=True,
            reason_code="ok",
            reason=(
                f"Ready with '{model.name}' ({_format_gib(avail_ram)} free RAM; "
                f"estimated requirement {_format_gib(required_ram_bytes)})."
            ),
            required_ram_bytes=required_ram_bytes,
            estimated_kv_bytes=kv_bytes,
            available_ram_bytes=avail_ram,
            using_gpu=False,
            hardware=snapshot,
        )

    if hybrid_required_ram is not None and snapshot.gpu_free_vram_bytes is not None:
        return ModelSuitability(
            eligible=False,
            reason_code="insufficient_memory",
            reason=(
                f"Skipped: '{model.name}' requires {_format_gib(hybrid_required_ram)} free RAM "
                f"(with {_format_gib(snapshot.gpu_free_vram_bytes)} free VRAM on {gpu_label}); "
                f"{_format_gib(avail_ram)} free RAM available (rule-based fallback active)."
            ),
            required_ram_bytes=hybrid_required_ram,
            estimated_kv_bytes=kv_bytes,
            available_ram_bytes=avail_ram,
            using_gpu=False,
            hardware=snapshot,
        )

    return ModelSuitability(
        eligible=False,
        reason_code="insufficient_memory",
        reason=(
            f"Skipped: '{model.name}' requires {_format_gib(required_ram_bytes)} free RAM; "
            f"{_format_gib(avail_ram)} available (rule-based fallback active)."
        ),
        required_ram_bytes=required_ram_bytes,
        estimated_kv_bytes=kv_bytes,
        available_ram_bytes=avail_ram,
        using_gpu=False,
        hardware=snapshot,
    )
