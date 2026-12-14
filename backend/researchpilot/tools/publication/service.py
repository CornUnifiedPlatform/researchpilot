"""Immutable, evidence-bound PDF candidates and clean portable research packages."""

from __future__ import annotations

import asyncio
import csv
import math
import mimetypes
import re
import shutil
import unicodedata
import uuid
from pathlib import Path

from .citations import CitationRegistry
from .contracts import (
    PublicationError,
    check,
    contained,
    digest,
    load_json,
    object_digest,
    write_json,
)
from .render import TEMPLATE_VERSION, render_paper

_EXCLUDED = {
    ".git",
    ".env",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "node_modules",
    "logs",
    "prompts",
    "diagnostics",
    ".DS_Store",
}
_REQUIRED_CHECKS = {
    "citations",
    "evidence",
    "review",
    "content",
    "reproduction",
    "compile",
    "layout",
}


class PublicationService:
    """Prepare never promotes; verify never mutates any candidate file."""

    async def prepare(self, context: dict, *, compile_document) -> dict:
        workspace = Path(context["workspace"]).resolve()
        stage_dir = contained(workspace, context["stage_dir"])
        selection_path = contained(
            workspace,
            context.get("inputs_manifest", str(stage_dir / "publication-inputs.json")),
        )
        selection = load_json(selection_path)
        required = ("manuscript", "sources", "bibliography", "evidence", "quality", "project")
        missing = [name for name in required if not selection.get(name)]
        if missing:
            raise PublicationError(
                "missing_publication_inputs",
                f"Missing explicit selections: {missing}",
                "knowledge_archive",
            )
        inputs: dict[str, Path] = {}

        def select(value: str) -> Path:
            path = contained(workspace, value)
            if not path.is_file():
                raise PublicationError("missing_publication_input", f"Expected a file: {value}")
            inputs[path.relative_to(workspace).as_posix()] = path
            return path

        select(str(selection_path))
        manuscript = select(selection["manuscript"]).read_text(encoding="utf-8")
        sources_value = load_json(select(selection["sources"]))
        sources = (
            sources_value.get("sources", []) if isinstance(sources_value, dict) else sources_value
        )
        if not isinstance(sources, list) or not all(isinstance(item, dict) for item in sources):
            raise PublicationError(
                "invalid_source_registry", "Source registry must contain source records."
            )
        registry = CitationRegistry(
            sources, select(selection["bibliography"]).read_text(encoding="utf-8")
        )
        evidence = self._public_evidence(load_json(select(selection["evidence"])))
        quality = load_json(select(selection["quality"]))
        if selection.get("review"):
            select(selection["review"])
        candidate_id = "publication-" + uuid.uuid4().hex
        root = contained(workspace, stage_dir / candidate_id, exists=False)
        root.mkdir(exist_ok=False)
        source_dir = root / "paper-source"
        source_dir.mkdir()
        (root / "data").mkdir()
        (root / "figures").mkdir()
        (source_dir / "figures").mkdir()
        figures: list[dict] = []
        figure_ids: set[str] = set()
        for index, item in enumerate(selection.get("figures", []), 1):
            path = select(item["path"])
            figure_id = str(item.get("id", ""))
            if not re.fullmatch(r"[A-Za-z0-9:_-]+", figure_id) or figure_id in figure_ids:
                raise PublicationError(
                    "invalid_figure_id", "Each selected figure requires a unique safe ID."
                )
            figure_ids.add(figure_id)
            if path.suffix.lower() not in {".pdf", ".png", ".jpg", ".jpeg"}:
                raise PublicationError(
                    "unsupported_figure_format", f"Unsupported print format: {path.name}"
                )
            filename = f"figure-{index:02d}{path.suffix.lower()}"
            shutil.copyfile(path, root / "figures" / filename)
            shutil.copyfile(path, source_dir / "figures" / filename)
            figures.append({**item, "original_path": item["path"], "filename": filename})
        render = render_paper(
            manuscript, registry, figures, context.get("language", "en"), source_dir
        )
        write_json(
            source_dir / "source-registry.json",
            {"sources": [registry.entries[key] for key in registry.cited]},
        )
        write_json(root / "data" / "evidence.json", evidence)
        for item in selection.get("data", []):
            path = select(item["path"])
            relative = item["logical_path"]
            destination = contained(root / "data", relative, exists=False)
            if destination == root / "data" / "evidence.json" or destination.exists():
                raise PublicationError(
                    "duplicate_deliverable", f"Conflicting data destination: {relative}"
                )
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
        reproduction = self._copy_project(workspace, root, selection["project"], inputs)
        profile = {
            "id": "full-paper-v1",
            "language": context.get("language", "en"),
            "minimum_body_words": 4500,
            "minimum_body_characters": 8000,
            **selection.get("quality_profile", {}),
        }
        checks = [
            check(
                "citations",
                True,
                f"{len(registry.cited)} resolved, inspected sources; no dropped keys.",
            ),
            self._evidence_check(evidence, registry, root),
            self._review_check(quality),
            self._content_check(render, profile, quality),
            check(
                "reproduction",
                True,
                "Selected executed project, entry point, dependency lock and inputs packaged.",
            ),
        ]
        input_manifest = [
            {"path": key, "sha256": digest(path)} for key, path in sorted(inputs.items())
        ]
        document_digest = object_digest(
            {
                "inputs": input_manifest,
                "template": TEMPLATE_VERSION,
                "paper_tex": digest(source_dir / "paper.tex"),
                "bibliography": digest(source_dir / "references.bib"),
                "source_registry": digest(source_dir / "source-registry.json"),
                "render": render,
                "profile": profile,
            }
        )
        compile_result = await compile_document(
            {
                "source_dir": str(source_dir),
                "tex_file": "paper.tex",
                "language": context.get("language", "en"),
            }
        )
        compile_ok = (
            compile_result.get("returncode") == 0
            and not compile_result.get("timed_out")
            and not compile_result.get("cancelled")
        )
        if not compile_ok or not compile_result.get("pdf_path"):
            raise PublicationError(
                "pdf_compilation_failed",
                "Restricted LaTeX compilation failed; no previous PDF was reused.",
                "export_publish",
            )
        compiler_provenance = compile_result.get("provenance", {})
        if (
            compiler_provenance.get("runtime") != "docker"
            or compiler_provenance.get("network") != "none"
        ):
            raise PublicationError(
                "uncontrolled_compilation",
                "Compiler lacks the required offline isolation receipt.",
                "export_publish",
            )
        compiled = contained(source_dir, compile_result["pdf_path"])
        if compiled.suffix.lower() != ".pdf" or not compiled.read_bytes().startswith(b"%PDF-"):
            raise PublicationError(
                "invalid_pdf", "Compiler did not produce a PDF document.", "export_publish"
            )
        shutil.copyfile(compiled, root / "paper.pdf")
        pdf_text, pdf_info = await self._extract_pdf(root / "paper.pdf", compile_result, source_dir)
        log_path = compile_result.get("log_path")
        log = (
            contained(source_dir, log_path).read_text(encoding="utf-8", errors="replace")
            if log_path
            else ""
        )
        if not log:
            raise PublicationError(
                "missing_compile_log",
                "Compiler did not supply an inspectable log.",
                "export_publish",
            )
        checks.extend(
            [
                check(
                    "compile",
                    True,
                    "Restricted compiler exited successfully and PDF text was extracted.",
                ),
                self._layout_check(log, pdf_text, pdf_info, render),
            ]
        )
        issues = [entry["detail"] for entry in checks if entry["status"] != "passed"]
        # Diagnostics/receipts are outside the final package and immutable after prepare.
        process_dir = contained(workspace, stage_dir / (candidate_id + "-process"), exists=False)
        process_dir.mkdir(exist_ok=False)
        (process_dir / "final-pass.log").write_text(log, encoding="utf-8")
        (process_dir / "pdf-text.txt").write_text(pdf_text, encoding="utf-8")
        (process_dir / "pdf-info.txt").write_text(pdf_info, encoding="utf-8")
        # Keep only sources required by an independent document build in the clean bundle.
        for path in list(source_dir.iterdir()):
            if path.is_file() and path.name not in {
                "paper.tex",
                "references.bib",
                "manuscript.md",
                "source-registry.json",
            }:
                shutil.move(path, process_dir / path.name)
        self._readme(root, render["title"], reproduction, context.get("language", "en"))
        files = self._files(root)
        manifest = {
            "schema_version": 1,
            "candidate_id": candidate_id,
            "run_id": context["run_id"],
            "revision": context["revision"],
            "execution_id": context["execution_id"],
            "document_digest": document_digest,
            "inputs": input_manifest,
            "files": [{k: v for k, v in item.items() if k != "path"} for item in files],
            "reproduction": reproduction,
            "quality_profile": profile,
            "quality": {
                "checks": checks,
                "unresolved_issues": issues,
                "visual_review": "not_performed",
            },
            "render": render,
            "provenance": {
                "workflow_version": "autoresearchclaw-23-v1",
                "template": TEMPLATE_VERSION,
                "compiler": compile_result.get("provenance", {}),
                "scientific_core": selection.get(
                    "core_provenance", evidence.get("core_provenance", {})
                ),
            },
        }
        write_json(root / "manifest.json", manifest)
        files = self._files(root)
        receipt = {
            "candidate_id": candidate_id,
            "document_digest": document_digest,
            "run_id": context["run_id"],
            "revision": context["revision"],
            "execution_id": context["execution_id"],
            "files": files,
            "inputs": input_manifest,
            "checks": checks,
            "log_sha256": digest(process_dir / "final-pass.log"),
            "primary_pdf_path": "paper.pdf",
            "text_sha256": digest(process_dir / "pdf-text.txt"),
            "info_sha256": digest(process_dir / "pdf-info.txt"),
            "render": render,
            "quality_profile": profile,
        }
        receipt_path = process_dir / "build-receipt.json"
        write_json(receipt_path, receipt)
        candidate = {
            "id": candidate_id,
            "root": str(root),
            "document_digest": document_digest,
            "primary_pdf_path": "paper.pdf",
            "files": files,
            "checks": checks,
            "unresolved_issues": issues,
            "verified": False,
            "inputs": input_manifest,
            "run_id": context["run_id"],
            "revision": context["revision"],
            "execution_id": context["execution_id"],
            "receipt_path": str(receipt_path),
            "receipt_digest": digest(receipt_path),
        }
        candidate_path = process_dir / "candidate.json"
        write_json(candidate_path, candidate)
        result = self._result(
            candidate, "A new PDF candidate and portable research package were compiled."
        )
        result["outputs"].extend(
            [
                {
                    "path": str(candidate_path),
                    "kind": "json",
                    "logical_role": "publication_candidate",
                    "visibility": "process",
                },
                {
                    "path": str(receipt_path),
                    "kind": "json",
                    "logical_role": "publication_receipt",
                    "visibility": "process",
                },
            ]
        )
        return result

    async def verify(self, context: dict) -> dict:
        candidate = context.get("candidate") or context.get("publication_candidate")
        if not isinstance(candidate, dict):
            raise PublicationError(
                "missing_publication_candidate",
                "No exact candidate was selected.",
                "export_publish",
            )
        candidate = dict(candidate)
        workspace = Path(context["workspace"]).resolve()
        # The previous candidate may be in a different attempt. The host supplies its owning root,
        # never an arbitrary client path. Backend revalidates registered artifact ownership.
        storage_root = Path(context.get("candidate_workspace", workspace)).resolve()
        failures: list[dict] = []
        try:
            root = contained(storage_root, candidate["root"])
            receipt_path = contained(storage_root, candidate["receipt_path"])
            if digest(receipt_path) != candidate.get("receipt_digest"):
                raise PublicationError(
                    "stale_publication_receipt",
                    "Publication build receipt changed.",
                    "export_publish",
                )
            receipt = load_json(receipt_path)
            for field, candidate_field in (
                ("candidate_id", "id"),
                ("document_digest", "document_digest"),
                ("run_id", "run_id"),
                ("revision", "revision"),
                ("execution_id", "execution_id"),
                ("files", "files"),
                ("inputs", "inputs"),
                ("primary_pdf_path", "primary_pdf_path"),
            ):
                if receipt.get(field) != candidate.get(candidate_field):
                    raise PublicationError(
                        "stale_publication_receipt",
                        f"Candidate/receipt mismatch: {field}.",
                        "export_publish",
                    )
            if context.get("run_id", candidate.get("run_id")) != candidate.get("run_id"):
                raise PublicationError(
                    "stale_publication_receipt",
                    "Candidate belongs to another run.",
                    "export_publish",
                )
            if context.get("revision", candidate.get("revision")) != candidate.get("revision"):
                raise PublicationError(
                    "stale_publication_receipt",
                    "Candidate belongs to another revision.",
                    "export_publish",
                )
            seen = set()
            for item in candidate["files"]:
                relative = item["logical_path"]
                if relative in seen:
                    raise PublicationError(
                        "duplicate_deliverable", f"Duplicate selected path: {relative}"
                    )
                seen.add(relative)
                path = contained(root, relative)
                if path != contained(root, item["path"]) or digest(path) != item["sha256"]:
                    raise PublicationError(
                        "stale_publication_files",
                        f"Candidate bytes changed: {relative}.",
                        "export_publish",
                    )
            required = {
                "paper.pdf",
                "paper-source/paper.tex",
                "paper-source/references.bib",
                "paper-source/source-registry.json",
                "data/evidence.json",
                "manifest.json",
                "README.md",
            }
            if required - seen:
                raise PublicationError(
                    "missing_deliverable",
                    f"Missing files: {sorted(required - seen)}",
                    "export_publish",
                )
            manifest = load_json(root / "manifest.json")
            for item in manifest["files"]:
                if digest(contained(root, item["logical_path"])) != item["sha256"]:
                    raise PublicationError(
                        "stale_publication_manifest",
                        "Manifest no longer matches package.",
                        "export_publish",
                    )
            if manifest["document_digest"] != candidate["document_digest"]:
                raise PublicationError(
                    "stale_publication_manifest", "Document identity changed.", "export_publish"
                )
            computed_document = object_digest(
                {
                    "inputs": manifest["inputs"],
                    "template": manifest["provenance"]["template"],
                    "paper_tex": digest(root / "paper-source" / "paper.tex"),
                    "bibliography": digest(root / "paper-source" / "references.bib"),
                    "source_registry": digest(root / "paper-source" / "source-registry.json"),
                    "render": manifest["render"],
                    "profile": manifest["quality_profile"],
                }
            )
            if computed_document != candidate["document_digest"]:
                raise PublicationError(
                    "stale_publication_manifest",
                    "Sources no longer match the compiled document.",
                    "export_publish",
                )
            for item in receipt["inputs"]:
                # The host can supply the current manifest after rematerializing dependencies.
                current = {
                    entry["path"]: entry["sha256"] for entry in context.get("current_inputs", [])
                }
                if current:
                    if current.get(item["path"]) != item["sha256"]:
                        raise PublicationError(
                            "stale_publication_inputs", f"Current input changed: {item['path']}."
                        )
                elif digest(contained(storage_root, item["path"])) != item["sha256"]:
                    raise PublicationError(
                        "stale_publication_inputs", f"Input changed: {item['path']}."
                    )
            process_dir = receipt_path.parent
            for name, key in (
                ("final-pass.log", "log_sha256"),
                ("pdf-text.txt", "text_sha256"),
                ("pdf-info.txt", "info_sha256"),
            ):
                if digest(process_dir / name) != receipt[key]:
                    raise PublicationError(
                        "stale_publication_receipt",
                        f"Compiler evidence changed: {name}.",
                        "export_publish",
                    )
            checks = [dict(entry) for entry in receipt["checks"]]
            if {entry["name"] for entry in checks} != _REQUIRED_CHECKS:
                raise PublicationError(
                    "missing_publication_gate",
                    "Required publication gates are missing.",
                    "export_publish",
                )
            sources = load_json(root / "paper-source" / "source-registry.json")["sources"]
            registry = CitationRegistry(
                sources, (root / "paper-source" / "references.bib").read_text(encoding="utf-8")
            )
            registry.normalize((root / "paper-source" / "paper.tex").read_text(encoding="utf-8"))
            checks = [entry for entry in checks if entry["name"] not in {"evidence", "layout"}]
            checks.append(
                self._evidence_check(load_json(root / "data" / "evidence.json"), registry, root)
            )
            pdf_text, pdf_info = await self._extract_pdf(root / "paper.pdf", {}, root)
            checks.append(
                self._layout_check(
                    (process_dir / "final-pass.log").read_text(encoding="utf-8"),
                    pdf_text,
                    pdf_info,
                    receipt["render"],
                )
            )
            candidate["checks"] = checks
            failures = [entry for entry in checks if entry["status"] != "passed"]
        except (PublicationError, OSError, KeyError, TypeError, ValueError) as exc:
            if not isinstance(exc, PublicationError):
                exc = PublicationError("invalid_publication_candidate", str(exc), "export_publish")
            failures = [check(exc.code, False, str(exc))]
            candidate["checks"] = [*candidate.get("checks", []), *failures]
            restart_from = exc.restart_from
        else:
            source_errors = ("source", "citation", "inspected", "quote")
            restart_from = (
                "knowledge_extract"
                if any(
                    entry["name"] in {"evidence", "citations"}
                    and any(word in entry["detail"].lower() for word in source_errors)
                    for entry in failures
                )
                else "paper_revision"
            )
        candidate["verified"] = not failures
        candidate["unresolved_issues"] = [entry["detail"] for entry in failures]
        if not failures:
            candidate["verification_receipt"] = object_digest(
                {
                    "id": candidate["id"],
                    "document_digest": candidate["document_digest"],
                    "receipt_digest": candidate["receipt_digest"],
                    "files": candidate["files"],
                    "checks": candidate["checks"],
                }
            )
        result = self._result(
            candidate,
            "Publication verification passed."
            if not failures
            else "Publication requires repair before final delivery.",
            outputs=False,
        )
        if failures:
            result["decision"] = {
                "action": "refine",
                "restart_from": restart_from,
                "reason": "; ".join(candidate["unresolved_issues"]),
            }
        return result

    @staticmethod
    def _copy_project(workspace: Path, root: Path, project: dict, inputs: dict) -> dict:
        source = contained(workspace, project["directory"])
        if not source.is_dir():
            raise PublicationError(
                "missing_reproduction",
                "Selected experiment project is missing.",
                "iterative_refine",
            )
        entry = str(project.get("entry_point", ""))
        requirements = str(project.get("requirements", ""))
        if not entry or not requirements:
            raise PublicationError(
                "missing_reproduction",
                "Actual entry point and dependency lock must be selected.",
                "knowledge_archive",
            )
        entry_path = contained(source, entry)
        lock_path = (
            contained(workspace, project["requirements_source"])
            if project.get("requirements_source")
            else contained(source, requirements)
        )
        if entry_path.suffix != ".py" or not entry_path.is_file() or not lock_path.is_file():
            raise PublicationError(
                "invalid_reproduction", "Reproduction entry point or dependency lock is invalid."
            )
        for line in lock_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if (
                line
                and not line.startswith("#")
                and not re.fullmatch(r"[A-Za-z0-9_.-]+(?:\[[\w,]+\])?==[\w.+-]+", line)
            ):
                raise PublicationError(
                    "unpinned_reproduction",
                    f"Dependency is not exactly pinned: {line}",
                    "knowledge_archive",
                )
        destination = root / "code"
        destination.mkdir()
        for path in sorted(source.rglob("*")):
            relative = path.relative_to(source)
            if any(part in _EXCLUDED or part.startswith(".env") for part in relative.parts):
                continue
            if path.is_symlink():
                raise PublicationError(
                    "publication_symlink", "Experiment project contains a symbolic link."
                )
            if not path.is_file() or path.suffix in {".pyc", ".log"}:
                continue
            select_path = contained(workspace, path)
            inputs[path.relative_to(workspace).as_posix()] = select_path
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        if project.get("requirements_source"):
            target = contained(destination, requirements, exists=False)
            if target.exists() and digest(target) != digest(lock_path):
                raise PublicationError(
                    "reproduction_lock_collision", "Pinned lock overwrites selected project bytes."
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(lock_path, target)
            inputs[lock_path.relative_to(workspace).as_posix()] = lock_path
        for mapping in project.get("data_paths", []):
            path = contained(workspace, mapping["path"])
            target = contained(destination, mapping["relative_path"], exists=False)
            if target.exists():
                if digest(target) != digest(path):
                    raise PublicationError(
                        "reproduction_data_collision", "Selected input overwrites project bytes."
                    )
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
            inputs[path.relative_to(workspace).as_posix()] = path
        command = project.get("command") or ["python", entry]
        if not isinstance(command, list) or len(command) < 2 or command[:2] != ["python", entry]:
            raise PublicationError(
                "invalid_reproduction_command",
                "Reproduction must invoke the selected Python entry point.",
            )
        if any(not isinstance(arg, str) or "\n" in arg or "\x00" in arg for arg in command):
            raise PublicationError(
                "invalid_reproduction_command", "Invalid reproduction arguments."
            )
        python_version = project.get("python_version")
        if not python_version:
            raise PublicationError(
                "missing_reproduction_environment",
                "Execution Python version was not recorded.",
                "knowledge_archive",
            )
        return {
            "directory": "code",
            "entry_point": entry,
            "command": command,
            "requirements": requirements,
            "python_version": python_version,
            "data_restrictions": project.get("data_restrictions", []),
            "provenance": project.get("provenance", {}),
        }

    @staticmethod
    def _public_evidence(evidence: dict) -> dict:
        """Retain scientific records and execution facts, leaving raw diagnostics in history."""
        result = dict(evidence)
        result.pop("sources", None)  # Bibliographic records have one owner in paper-source/.
        receipts = []
        for item in evidence.get("execution_receipts", []):
            record = {
                key: value
                for key, value in item.items()
                if key not in {"stdout", "stderr", "logs", "prompts"}
            }
            if isinstance(record.get("receipt"), dict):
                record["receipt"] = {
                    key: value
                    for key, value in record["receipt"].items()
                    if key not in {"stdout", "stderr", "logs", "prompts"}
                }
            receipts.append(record)
        result["execution_receipts"] = receipts
        return result

    @staticmethod
    def _evidence_check(evidence: dict, registry: CitationRegistry, root: Path) -> dict:
        errors = []
        measurements = evidence.get("measurements", [])
        indexed: dict[str, dict] = {}
        # Results can contain thousands of locators into one large file. Reuse only
        # within this check so a later validation always sees the current bytes.
        parsed_sources: dict[Path, object] = {}
        for row in measurements:
            required = ("id", "metric", "value", "unit", "condition", "execution_id")
            if not isinstance(row, dict) or any(key not in row for key in required):
                errors.append("A measurement lacks metric/condition/unit/execution provenance.")
                continue
            if row["id"] in indexed:
                errors.append(f"Duplicate measurement ID: {row['id']}")
            indexed[row["id"]] = row
            value = row["value"]
            if (
                isinstance(value, bool)
                or not isinstance(value, (float, int))
                or not math.isfinite(value)
            ):
                errors.append(f"Non-finite measurement: {row['id']}")
            source = row.get("source", {})
            try:
                path = contained(root, source["path"])
                if path not in parsed_sources:
                    try:
                        if path.suffix == ".csv":
                            with path.open(encoding="utf-8", newline="") as stream:
                                parsed_sources[path] = list(csv.DictReader(stream))
                        else:
                            parsed_sources[path] = load_json(path)
                    except (PublicationError, TypeError, ValueError) as exc:
                        parsed_sources[path] = exc
                actual = parsed_sources[path]
                if isinstance(actual, Exception):
                    raise actual.with_traceback(None)
                if path.suffix == ".csv":
                    actual = float(actual[source["row"]][source["column"]])
                else:
                    pointer = source["pointer"]
                    if not isinstance(pointer, str) or not pointer.startswith("/"):
                        raise ValueError("A JSON pointer is required")
                    for part in pointer[1:].split("/"):
                        part = part.replace("~1", "/").replace("~0", "~")
                        actual = actual[int(part)] if isinstance(actual, list) else actual[part]
                if isinstance(actual, bool) or actual != value:
                    errors.append(f"Measurement {row['id']} differs from its raw result locator.")
            except (PublicationError, KeyError, TypeError, ValueError, IndexError) as exc:
                errors.append(f"Measurement {row['id']} has an invalid raw locator: {exc}")
        claims = evidence.get("claims", [])
        source_support = evidence.get("source_support", [])
        source_hashes = {}
        for record in evidence.get("records", []):
            if record.get("type") != "artifact_fact":
                continue
            try:
                source = record["source"]
                path = contained(root, source["path"])
                if path not in source_hashes:
                    source_hashes[path] = digest(path)
                if source_hashes[path] != source["sha256"]:
                    raise ValueError("Source bytes changed")
                if "pointer" in source:
                    if path not in parsed_sources:
                        parsed_sources[path] = load_json(path)
                    value = parsed_sources[path]
                    for part in source["pointer"][1:].split("/"):
                        part = part.replace("~1", "/").replace("~0", "~")
                        value = value[int(part)] if isinstance(value, list) else value[part]
                    if object_digest(value) != record["value_sha256"]:
                        raise ValueError("Source fact changed")
            except (PublicationError, OSError, KeyError, TypeError, ValueError, IndexError) as exc:
                errors.append(f"Artifact fact {record.get('id')} has an invalid source: {exc}")
        record_ids = {record.get("id") for record in evidence.get("records", [])}
        record_ids.update(indexed)
        for claim in claims:
            ids = claim.get("evidence_ids", [])
            if ids or claim.get("kind") in {"measurement", "quantitative", "experimental"}:
                if not ids or set(ids) - record_ids:
                    errors.append(f"Claim {claim.get('id')} has missing evidence locators.")
                for mid in ids:
                    row = indexed.get(mid)
                    if not row:
                        continue
                    for key in ("metric", "condition", "unit"):
                        if key in claim and claim[key] != row[key]:
                            errors.append(f"Claim {claim.get('id')} mismatches {key} of {mid}.")
                    if "value" in claim and len(ids) == 1 and claim["value"] != row["value"]:
                        errors.append(
                            f"Claim {claim.get('id')} mismatches the measured value of {mid}."
                        )
            if claim.get("statistical_significance") and not claim.get("statistical_test_id"):
                errors.append(f"Claim {claim.get('id')} has no computed statistical test.")
        supported_keys = set()
        cited_keys = set(registry.cited)
        claim_ids = {claim.get("id") for claim in claims}
        for support in source_support:
            if support.get("assessment") != "supported" or not support.get("locator"):
                errors.append(f"Source support is incomplete for {support.get('claim_id')}.")
            if support.get("claim_id") not in claim_ids:
                errors.append("Source support refers to an unknown claim.")
            try:
                key = registry.resolve(str(support.get("source_id", "")))
                supported_keys.add(key)
                source = registry.entries[key]
                scope = support.get("available_text_scope")
                if scope != source.get("available_text_scope"):
                    errors.append(
                        f"Claim {support.get('claim_id')} overstates inspected text scope."
                    )
                text = (
                    source.get("abstract", "")
                    if scope == "abstract"
                    else source.get("full_text", "")
                )
                locator = support.get("quoted_excerpt") or support.get("locator")
                if (
                    not isinstance(locator, str)
                    or len(_normalize_quotation(locator)) < 12
                    or _normalize_quotation(locator) not in _normalize_quotation(str(text or ""))
                ):
                    errors.append(
                        f"Claim {support.get('claim_id')} quotes text absent from its source."
                    )
            except PublicationError as exc:
                errors.append(str(exc))
        if cited_keys - supported_keys:
            errors.append("Some cited sources lack claim-support assessments.")
        study_type = evidence.get("study_type", "empirical")
        if study_type not in {"literature", "theoretical"}:
            selection = evidence.get("selection", {})
            hashes = selection.get("project_hashes", {})
            if not hashes:
                errors.append("The selected executed project has no file-hash manifest.")
            for relative, expected in hashes.items():
                path_parts = Path(relative).parts
                if any(part in _EXCLUDED or part.startswith(".env") for part in path_parts):
                    continue
                if Path(relative).suffix in {".pyc", ".log"}:
                    continue
                try:
                    actual = digest(contained(root / "code", relative))
                    if actual != expected:
                        errors.append(f"Selected project bytes changed: {relative}.")
                except PublicationError as exc:
                    errors.append(str(exc))
            selected = [
                item
                for item in evidence.get("execution_receipts", [])
                if item.get("selected") is True
            ]
            if len(selected) != 1:
                errors.append("Exactly one successful executed project must be selected.")
            else:
                item = selected[0]
                receipt = item.get("receipt", item)
                if (
                    receipt.get("returncode") != 0
                    or receipt.get("timed_out")
                    or receipt.get("cancelled")
                ):
                    errors.append("Selected experiment execution did not succeed.")
                provenance = receipt.get("provenance", {})
                runtime_name = provenance.get("runtime")
                if runtime_name == "docker":
                    if provenance.get("network") != "none":
                        errors.append(
                            "Selected execution was not in the controlled offline runtime."
                        )
                elif runtime_name != "colab-gpu":
                    errors.append(
                        "Selected execution was not in a controlled isolated runtime."
                    )
                produced = {
                    **provenance.get("input_sha256", {}),
                    **provenance.get("output_sha256", {}),
                }
                for relative, expected in hashes.items():
                    if any(
                        part in _EXCLUDED or part.startswith(".env")
                        for part in Path(relative).parts
                    ) or Path(relative).suffix in {".pyc", ".log"}:
                        continue
                    if produced.get(relative) != expected:
                        errors.append(f"Project file is not bound to execution: {relative}.")
                if item.get("execution_id") != selection.get("execution_id"):
                    errors.append("Selected measurements and execution receipt disagree.")
                if any(
                    row.get("execution_id") != selection.get("execution_id") for row in measurements
                ):
                    errors.append("Some measurements do not belong to the selected execution.")
        if study_type not in {"literature", "theoretical"} and not measurements:
            errors.append("No structured measurements accompany this empirical paper.")
        if not claims:
            errors.append("No explicit claim-to-evidence mappings were supplied.")
        if not evidence.get("execution_receipts") and study_type not in {
            "literature",
            "theoretical",
        }:
            errors.append("Actual isolated execution receipts are missing.")
        if not source_support:
            errors.append(
                "Citation claim-support assessments are missing; metadata alone is insufficient."
            )
        return check(
            "evidence",
            not errors,
            "; ".join(errors)
            or "Claim locators, metric conditions/units, source support and execution are present.",
        )

    @staticmethod
    def _review_check(quality: dict) -> dict:
        issues = quality.get("unresolved_issues", [])
        blocking = [
            issue
            for issue in issues
            if isinstance(issue, str)
            or (
                issue.get("severity", "major") in {"major", "critical", "high", "blocking"}
                and issue.get("status") not in {"resolved", "addressed"}
            )
        ]
        perspectives = quality.get("review_perspectives", [])
        checks_passed = all(item.get("status") == "passed" for item in quality.get("checks", []))
        passed = (
            quality.get("passed") is True
            and len(perspectives) >= 2
            and checks_passed
            and not blocking
        )
        return check(
            "review",
            passed,
            "Two review perspectives and addressed major findings."
            if passed
            else "Quality has not passed, fewer than two perspectives, or major issues remain.",
        )

    @staticmethod
    def _content_check(render: dict, profile: dict, quality: dict) -> dict:
        key = "body_characters" if profile["language"] == "zh" else "body_words"
        minimum = profile["minimum_" + key]
        if not isinstance(minimum, int) or minimum < 1:
            raise PublicationError(
                "invalid_publication_profile", "Content target must be a positive integer."
            )
        passed = render[key] >= minimum and quality.get("passed") is True
        return check(
            "content",
            passed,
            f"{render[key]} {key}; minimum {minimum}. Prose excludes references and tables. "
            "Length does not prove scientific merit.",
        )

    @staticmethod
    def _layout_check(log: str, text: str, info: str, render: dict) -> dict:
        errors = []
        if re.search(
            r"(?:Citation|Reference).{0,240}undefined|undefined references|Missing character:"
            r"|LaTeX Error:|! Emergency stop",
            log,
            re.I,
        ):
            errors.append("Compiler reported unresolved references, missing glyphs or a TeX error.")
        boxes = [
            float(value)
            for value in re.findall(r"Overfull \\[hv]box \(([\d.]+)pt too (?:wide|high)\)", log)
        ]
        if any(value > 5 for value in boxes):
            errors.append(f"Layout overflow exceeds 5 pt (maximum {max(boxes):.2f} pt).")
        if re.search(r"\[\s*\?\s*\]|\?\?|NOT_IN_BIB", text):
            errors.append("Unresolved citation or cross-reference markers remain in PDF text.")
        pages = re.search(r"^Pages:\s+(\d+)", info, re.M)
        if not pages or int(pages[1]) < 1 or len(text.strip()) < 100:
            errors.append("PDF has no readable scholarly page content.")
        if render["title"] and _normalize(render["title"]) not in _normalize(text):
            errors.append("Compiled PDF does not contain the current manuscript title.")
        # Extracted layout text can insert page numbers and adjacent equation
        # glyphs into otherwise unchanged prose. Still require every anchor
        # character in order, allowing only a small bounded insertion.
        prose_text = re.sub(r"(?m)^[ \t]*\d+[ \t]*$", "", text)
        normalized_prose = _normalize(prose_text)
        pages = prose_text.split("\f")
        missing_anchors = [
            anchor for anchor in render.get("prose_anchors", [])
            if not _prose_anchor_present(anchor, normalized_prose)
            and not _prose_anchor_across_float_pages(anchor, pages)
        ]
        if missing_anchors:
            errors.append(f"Compiled PDF omits {len(missing_anchors)} current prose anchors.")
        if render["figure_ids"] and not re.search(r"Figure\s*1|图\s*1", text):
            errors.append("Selected figures are absent from extracted page captions.")
        if not re.search(r"References|参考文献", text):
            errors.append("Compiled PDF has no bibliography heading.")
        return check(
            "layout",
            not errors,
            "; ".join(errors)
            or f"Readable PDF; references resolved; {len(boxes)} small overflow warnings. "
            "Visual review is separate.",
        )

    @staticmethod
    async def _extract_pdf(pdf: Path, result: dict, source_dir: Path) -> tuple[str, str]:
        if result.get("text_path") and result.get("info_path"):
            return (
                contained(source_dir, result["text_path"]).read_text(encoding="utf-8"),
                contained(source_dir, result["info_path"]).read_text(encoding="utf-8"),
            )

        async def command(*args: str) -> str:
            try:
                process = await asyncio.create_subprocess_exec(
                    *args,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
                )
            except FileNotFoundError as exc:
                raise PublicationError(
                    "pdf_inspection_unavailable",
                    "Poppler tools are required for PDF inspection.",
                    "export_publish",
                ) from exc
            try:
                out, err = await asyncio.wait_for(process.communicate(), timeout=30)
            except (TimeoutError, asyncio.CancelledError):
                process.kill()
                await process.communicate()
                raise
            if process.returncode:
                raise PublicationError(
                    "invalid_pdf",
                    "PDF could not be parsed: " + err.decode(errors="replace")[:300],
                    "export_publish",
                )
            return out.decode("utf-8", errors="replace")

        return await command("pdftotext", "-layout", str(pdf), "-"), await command(
            "pdfinfo", str(pdf)
        )

    @staticmethod
    def _files(root: Path) -> list[dict]:
        files = []
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(root).as_posix()
            role = (
                "paper_pdf"
                if relative == "paper.pdf"
                else (
                    "paper_source"
                    if relative.startswith("paper-source/")
                    else "experiment_code"
                    if relative.startswith("code/")
                    else "figure"
                    if relative.startswith("figures/")
                    else "research_data"
                    if relative.startswith("data/")
                    else "reproduction_readme"
                    if relative == "README.md"
                    else "publication_manifest"
                )
            )
            files.append(
                {
                    "path": str(path),
                    "logical_path": relative,
                    "role": role,
                    "sha256": digest(path),
                    "size_bytes": path.stat().st_size,
                    "media_type": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                }
            )
        return files

    @staticmethod
    def _readme(root: Path, title: str, reproduction: dict, language: str) -> None:
        import shlex

        command = shlex.join(reproduction["command"])
        requirements = shlex.quote(reproduction["requirements"])
        text = f"""# {title}

Read **paper.pdf**. Editable manuscript, LaTeX and references are in `paper-source/`.
The actual selected experiment project is in `code/`; measurements and evidence are
in `data/`, and the publication figures are in `figures/`.

## Reproduce the experiment

Python {reproduction["python_version"]} was recorded for this package. From this directory:

```bash
python -m venv .reproduce-env
. .reproduce-env/bin/activate
cd code
python -m pip install -r {requirements}
{command}
```

The entry point and dependency lock come from the selected experiment project.
The ResearchPilot application and its original workspace are not required.
Generated code should be run in a disposable environment with the documented resources.

## Rebuild the paper

Install XeLaTeX with fontspec, amsmath, amssymb, booktabs, longtable, tabularx,
graphicx, placeins, caption, natbib, xurl, hyperref and geometry. Chinese papers
also require ctex and Noto Serif CJK SC (or WenQuanYi Zen Hei).

```bash
cd paper-source
xelatex -no-shell-escape -halt-on-error paper.tex
xelatex -no-shell-escape -halt-on-error paper.tex
xelatex -no-shell-escape -halt-on-error paper.tex
```

`manifest.json` records file checksums, selected inputs and build provenance.
Scientific review, automated layout inspection and visual review are distinct facts;
their recorded status is preserved in the manifest. References retain the scope of
the source text actually inspected.
"""
        if reproduction.get("data_restrictions"):
            text += (
                "\n## Data access\n\n"
                + "\n".join(str(x) for x in reproduction["data_restrictions"])
                + "\n"
            )
        (root / "README.md").write_text(text, encoding="utf-8")

    @staticmethod
    def _result(candidate: dict, summary: str, *, outputs: bool = True) -> dict:
        return {
            "summary": summary,
            "findings": [f"Candidate {candidate['id']} binds PDF, sources and measured evidence."],
            "limitations": [
                "Automated checks do not constitute visual or independent scientific peer review.",
                *candidate["unresolved_issues"],
            ],
            "checks": candidate["checks"],
            "publication_candidate": candidate,
            "outputs": [
                {
                    "path": item["path"],
                    "kind": item["media_type"],
                    "name": item["logical_path"],
                    "logical_role": item["role"],
                    "visibility": "deliverable",
                }
                for item in candidate["files"]
            ]
            if outputs
            else [],
        }


def _normalize(text: str) -> str:
    return "".join(char.lower() for char in unicodedata.normalize("NFKC", text) if char.isalnum())


def _prose_anchor_present(anchor: str, text: str) -> bool:
    if anchor in text:
        return True
    if len(anchor) <= 8:
        return False
    offset = 0
    while (start := text.find(anchor[:8], offset)) >= 0:
        matched = 8
        for char in text[start + 8:start + len(anchor) + 64]:
            if char == anchor[matched]:
                matched += 1
                if matched == len(anchor):
                    return True
        offset = start + 1
    # Poppler pdftotext occasionally reorders a wrapped tail word before a tall inline \sum
    # expression on the same page; accept a single clean split when both halves appear nearby.
    if len(anchor) >= 32:
        for split in range(20, len(anchor) - 5):
            head, tail = anchor[:split], anchor[split:]
            pos = text.find(head)
            while pos >= 0:
                window = text[max(0, pos - 240) : pos + len(head) + 240]
                if tail in window:
                    return True
                pos = text.find(head, pos + 1)
    return False


def _prose_anchor_across_float_pages(anchor: str, pages: list[str]) -> bool:
    """A table-only float page may interrupt a paragraph across page boundaries."""
    normalized = [_normalize(page) for page in pages]
    for index, page in enumerate(normalized):
        for split in range(16, len(anchor) - 15):
            if not page.endswith(anchor[:split]):
                continue
            for following in range(index + 1, min(len(pages), index + 4)):
                if normalized[following].startswith(anchor[split:]):
                    return True
                # Only skip pages beginning with a floating object caption.
                # The prose fragments must meet the actual page boundaries;
                # every anchor character still has to appear, in order.
                if not re.match(r"\s*(?:Table|Figure)\s+S?\d", pages[following]):
                    break
    return False


def _normalize_quotation(text: str) -> str:
    """Ignore typography spacing, never comparison signs or mathematical distinctions.

    NFC deliberately retains superscripts/subscripts that NFKC would collapse.
    The looser PDF prose matcher above must not be used to validate source quotations.
    """
    return "".join(
        char for char in unicodedata.normalize("NFC", text).casefold() if not char.isspace()
    )
