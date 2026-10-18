"""Renderer Agent: generated plotting code executes only through parent isolation."""

from __future__ import annotations

import logging
import hashlib
import uuid
from pathlib import Path
from typing import Any

from researchclaw.agents.base import BaseAgent, AgentStepResult
from researchclaw.utils.sanitize import sanitize_figure_id

logger = logging.getLogger(__name__)

# Minimum acceptable file size (bytes) — filters out corrupt/empty PNGs
_MIN_FILE_SIZE = 1024  # 1 KB

# Docker image for sandboxed visualization rendering.
# The experiment image already has matplotlib, numpy, seaborn pre-installed.
_VIZ_DOCKER_IMAGE = "researchclaw/experiment:latest"


class RendererAgent(BaseAgent):
    """Execute plotting scripts through parent isolation and verify their outputs."""

    name = "figure_renderer"

    def __init__(self, llm, *, timeout_sec=30, **kwargs):
        super().__init__(llm)
        self._timeout = timeout_sec
        self._use_docker = False  # Execution is always the parent's isolated port.

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def execute(self, context: dict[str, Any]) -> AgentStepResult:
        """Execute plotting scripts and verify outputs.

        Context keys:
            scripts (list[dict]): From CodeGen — each has 'figure_id',
                'script', 'output_filename'
            output_dir (str|Path): Directory for output charts and scripts
        """
        try:
            scripts = context.get("scripts", [])
            output_dir = Path(context.get("output_dir", "charts")).resolve()
            output_dir.mkdir(parents=True, exist_ok=True)
            scripts_dir = output_dir / "scripts"
            scripts_dir.mkdir(parents=True, exist_ok=True)

            results: list[dict[str, Any]] = []

            for script_info in scripts:
                figure_id = script_info.get("figure_id", "unknown")
                script_code = script_info.get("script", "")
                output_filename = script_info.get("output_filename", f"{figure_id}.png")

                result = self._render_one(
                    figure_id=figure_id,
                    script_code=script_code,
                    output_filename=output_filename,
                    output_dir=output_dir,
                    scripts_dir=scripts_dir,
                )
                result["title"] = script_info.get("title", "")
                result["caption"] = script_info.get("caption", "")
                result["section"] = script_info.get("section", "results")
                result["width"] = script_info.get("width", "single_column")
                results.append(result)

            success_count = sum(1 for r in results if r["success"])
            self.logger.info(
                "Rendered %d/%d figures successfully",
                success_count, len(scripts),
            )

            return self._make_result(
                success=success_count > 0,
                data={"rendered": results, "output_dir": str(output_dir)},
                error="" if success_count > 0 else "All renders failed",
            )
        except Exception as exc:
            self.logger.error("Renderer failed: %s", exc)
            return self._make_result(False, error=str(exc))

    # ------------------------------------------------------------------
    # Per-figure rendering
    # ------------------------------------------------------------------

    def _render_one(
        self,
        *,
        figure_id: str,
        script_code: str,
        output_filename: str,
        output_dir: Path,
        scripts_dir: Path,
    ) -> dict[str, Any]:
        """Render a single figure script."""
        figure_id = sanitize_figure_id(figure_id)
        output_filename = sanitize_figure_id(
            output_filename.replace(".png", ""), fallback="figure"
        ) + ".png"
        result: dict[str, Any] = {
            "figure_id": figure_id,
            "success": False,
            "output_path": "",
            "script_path": "",
            "error": "",
        }

        if not script_code.strip():
            result["error"] = "Empty script"
            return result

        # Save script for reproducibility
        script_path = scripts_dir / f"{figure_id}.py"

        # BUG-60: When running in Docker, rewrite absolute host paths to
        # Docker-mapped paths.  Generated scripts use savefig() with absolute
        # host paths (e.g. /home/user/.../charts/fig.png) but inside Docker
        # the output dir is mounted at /workspace/output.
        if self._use_docker:
            import re as _re_path
            _host_out = str(output_dir.resolve())
            # Replace host output dir with Docker-mapped path
            script_code = script_code.replace(_host_out, "/workspace/output")
            # Also catch any other absolute paths pointing to output_dir parent
            script_code = _re_path.sub(
                r'savefig\(["\'](?:/[^"\']*/)(' + _re_path.escape(output_filename) + r')["\']',
                r'savefig("/workspace/output/\1"',
                script_code,
            )

        script_path.write_text(script_code, encoding="utf-8")
        result["script_path"] = str(script_path)

        output_path = output_dir / output_filename
        if output_path.exists():
            history = output_dir / "render_history"
            history.mkdir(exist_ok=True)
            output_path.replace(history / f"{figure_id}-{uuid.uuid4().hex}.png")

        # Choose execution backend
        proc_result = self._execute_local(script_path=script_path, output_dir=output_dir)

        if proc_result["error"]:
            result["error"] = proc_result["error"]
            self.logger.warning(
                "Render failed for %s: %s", figure_id, result["error"][:200]
            )
            return result

        # Verify output file exists
        output_path = output_dir / output_filename
        if not output_path.exists():
            # Check if it was saved relative to script CWD
            alt_path = output_dir.parent / output_dir.name / output_filename
            if alt_path.exists():
                output_path = alt_path
            else:
                result["error"] = f"Output file not found: {output_path}"
                self.logger.warning("Output missing for %s", figure_id)
                return result

        # Verify file size
        file_size = output_path.stat().st_size
        if file_size < _MIN_FILE_SIZE:
            result["error"] = f"Output file too small ({file_size} bytes)"
            self.logger.warning(
                "Output too small for %s: %d bytes", figure_id, file_size
            )
            return result

        execution = proc_result.get("execution", {})
        output_hash = execution.get("provenance", {}).get("output_sha256", {}).get(output_filename)
        if (
            output_filename not in execution.get("artifacts", [])
            or output_hash != hashlib.sha256(output_path.read_bytes()).hexdigest()
        ):
            result["error"] = "Figure is not bound to this execution's output receipt"
            return result

        result["success"] = True
        result["output_path"] = str(output_path)
        result["file_size"] = file_size
        self.logger.info("Rendered %s: %s (%d bytes)", figure_id, output_path, file_size)
        return result

    # ------------------------------------------------------------------
    # Execution backends
    # ------------------------------------------------------------------

    def _execute_local(self, *, script_path, output_dir):
        from researchclaw.ports import runtime
        text = script_path.read_text(encoding="utf-8")
        text = text.replace(str(output_dir.resolve()), ".")
        script_path.write_text(text, encoding="utf-8")
        result = runtime().request("execute", {
            "project_dir": str(output_dir.resolve()),
            "entry_point": str(script_path.relative_to(output_dir)),
            "timeout_seconds": self._timeout,
        })
        if result["returncode"] or result.get("timed_out") or result.get("cancelled"):
            return {"error": result.get("stderr") or "Figure execution failed"}
        return {"error": "", "execution": result}
