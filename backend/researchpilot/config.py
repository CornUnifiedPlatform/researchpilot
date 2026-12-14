from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from dotenv import dotenv_values

DEFAULT_MODEL = "gpt-6-astra"
FALLBACK_MODELS = ()


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _clean_api_base(value: str | None) -> str | None:
    if not value:
        return None
    parts = urlsplit(value.strip())
    path = parts.path.rstrip("/")
    for suffix in ("/chat/completions", "/completions", "/models", "/responses"):
        if path.endswith(suffix):
            path = path[: -len(suffix)]
            break
    return urlunsplit((parts.scheme, parts.netloc, path.rstrip("/"), "", "")) or None


@dataclass(frozen=True, slots=True)
class Settings:
    project_root: Path
    data_dir: Path
    api_base: str | None = field(default=None, repr=False)
    api_key: str | None = field(default=None, repr=False)
    preferred_model: str = DEFAULT_MODEL
    reasoning_effort: str = "xhigh"
    fallback_models: tuple[str, ...] = FALLBACK_MODELS
    max_upload_bytes: int = 8 * 1024 * 1024
    max_upload_rows: int = 20_000
    max_upload_columns: int = 128
    max_event_payload_chars: int = 800
    execution_image: str = "researchpilot-cpu:1"
    docker_binary: str = "docker"
    colab_gpu: str | None = None
    colab_binary: str = "/root/.local/bin/colab"
    execution_timeout_seconds: int = 1200
    execution_memory_mb: int = 2048
    execution_cpus: float = 2.0
    execution_pids: int = 128
    execution_output_mb: int = 1024
    execution_max_output_chars: int = 16 * 1024 * 1024
    max_research_loops: int = 3
    model_max_output_tokens: int = 32768
    model_attempts_per_candidate: int = 3
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")

    @property
    def provider_configured(self) -> bool:
        return bool(self.api_base and self.api_key)

    @classmethod
    def load(cls, project_root: Path | None = None) -> Settings:
        root = (project_root or _project_root()).resolve()
        file_values = dotenv_values(root / ".env")

        def value(name: str) -> str | None:
            current = os.environ.get(name)
            if current is not None:
                return current
            configured = file_values.get(name)
            return str(configured) if configured is not None else None

        configured_data = value("RESEARCHPILOT_DATA_DIR") or "./data"
        data_dir = Path(configured_data)
        if not data_dir.is_absolute():
            data_dir = root / data_dir
        return cls(
            project_root=root,
            data_dir=data_dir.resolve(),
            api_base=_clean_api_base(value("OPENAI_API")),
            api_key=value("API_KEY"),
            preferred_model=value("RESEARCHPILOT_MODEL") or DEFAULT_MODEL,
            reasoning_effort=value("RESEARCHPILOT_REASONING_EFFORT") or "xhigh",
            execution_image=value("RESEARCHPILOT_EXECUTION_IMAGE") or "researchpilot-cpu:1",
            colab_gpu=(value("RESEARCHPILOT_COLAB_GPU") or "").strip() or None,
            colab_binary=value("RESEARCHPILOT_COLAB_BINARY") or "/root/.local/bin/colab",
            execution_output_mb=int(value("RESEARCHPILOT_EXECUTION_OUTPUT_MB") or 1024),
            execution_max_output_chars=int(
                value("RESEARCHPILOT_EXECUTION_LOG_BYTES") or 16 * 1024 * 1024
            ),
            cors_origins=tuple(
                item.strip()
                for item in (
                    value("RESEARCHPILOT_CORS_ORIGINS")
                    or "http://localhost:5173,http://127.0.0.1:5173"
                ).split(",")
                if item.strip()
            ),
        )


def resolve_data_path(data_dir: Path, relative_path: str) -> Path:
    candidate = (data_dir / relative_path).resolve()
    try:
        candidate.relative_to(data_dir.resolve())
    except ValueError as exc:
        raise ValueError("path escapes the configured data directory") from exc
    return candidate
