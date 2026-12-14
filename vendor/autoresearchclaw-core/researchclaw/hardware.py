"""Hardware detection for GPU-aware experiment execution."""

from __future__ import annotations

import logging
import platform
from dataclasses import asdict, dataclass

logger = logging.getLogger(__name__)

# VRAM threshold (MB) — GPUs with less than this are "limited"
_HIGH_VRAM_THRESHOLD_MB = 8192

# Words that indicate a log/status line rather than a metric
LOG_WORDS: frozenset[str] = frozenset({
    "running", "loading", "saving", "processing", "starting",
    "finished", "completed", "initializing", "downloading",
    "training", "evaluating", "epoch", "step", "iteration",
    "experiment", "warning", "error", "info", "debug",
    "experiments", "using", "setting", "creating", "building",
    "computing", "reading", "writing", "opening", "closing",
})

# Maximum word count for a plausible metric name
_MAX_METRIC_NAME_WORDS = 6


@dataclass(frozen=True)
class HardwareProfile:
    """Detected hardware capabilities of the local machine."""

    has_gpu: bool
    gpu_type: str  # "cuda" | "mps" | "cpu"
    gpu_name: str  # e.g. "NVIDIA RTX 4090" / "Apple M3 Pro" / "CPU only"
    vram_mb: int | None  # NVIDIA only; None for MPS/CPU
    tier: str  # "high" | "limited" | "cpu_only"
    warning: str  # User-facing warning message (empty if tier=high)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)












def is_metric_name(name: str) -> bool:
    """Return True if *name* looks like a metric name rather than a log line.

    Used to filter stdout lines when parsing ``name: value`` metric output.
    """
    words = name.lower().split()
    if len(words) > _MAX_METRIC_NAME_WORDS:
        return False
    if any(w in LOG_WORDS for w in words):
        return False
    return True

def detect_hardware(ssh_config=None, *, gpu_enabled: bool = False, gpu_type: str = ""):
    if gpu_enabled:
        primary = (gpu_type or "L4").split(",")[0].strip() or "L4"
        vram = {"G4": 48000, "A100": 40960, "L4": 22528, "T4": 15360}.get(primary.upper(), 22528)
        return HardwareProfile(
            True,
            "cuda",
            f"NVIDIA {primary} (Google Colab)",
            vram,
            "high",
            "",
        )
    return HardwareProfile(
        False,
        "cpu",
        "Isolated CPU",
        None,
        "cpu_only",
        "CPU-only isolated execution; no network or package installation.",
    )

def ensure_torch_available(*args, **kwargs):
    raise RuntimeError("Host dependency installation is forbidden")
