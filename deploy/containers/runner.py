"""Trusted image helper. Generated code never runs during dependency preparation."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from pathlib import Path


def prepare() -> None:
    for source in Path("/input").iterdir():
        target = Path("/work") / source.name
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            shutil.copy2(source, target)
    # Tini's initial child is the inert lifetime process, before any generated
    # process exists. Keep its identity in the host, not a writable project file.
    children = Path("/proc/1/task/1/children").read_text().split()
    if len(children) != 1:
        raise RuntimeError("Unexpected initial container process tree")
    print(json.dumps({"lifetime_pid": int(children[0])}))


def collect(lifetime_pid: int) -> None:
    """Stop surviving generated children, then stream the bounded tmpfs snapshot.

    Docker's rootfs archive endpoint does not expose tmpfs contents. This helper
    executes from the read-only image, after the generated entry point exited.
    Killing *all* other namespace processes also covers double-fork/setsid children.
    """
    keep = {1, lifetime_pid, os.getpid()}
    for _ in range(100):
        active = []
        for item in Path("/proc").iterdir():
            if not item.name.isdecimal() or int(item.name) in keep:
                continue
            try:
                # Already terminated zombies cannot mutate the archive.
                status = (item / "stat").read_text().rsplit(")", 1)[1].split()[0]
                if status != "Z":
                    active.append(int(item.name))
                    os.kill(int(item.name), signal.SIGKILL)
            except ProcessLookupError:
                pass
            except FileNotFoundError:
                pass
        if not active:
            break
        time.sleep(0.01)
    else:
        raise RuntimeError("Cannot stop all generated descendants")
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|", format=tarfile.PAX_FORMAT) as bundle:
        for item in sorted(Path("/work").iterdir()):
            bundle.add(item, arcname=item.name, recursive=True)


def compile_document(tex_file: str) -> int:
    source = Path(tex_file)
    if source.name != tex_file or source.suffix != ".tex":
        raise ValueError("Expected a simple TeX filename")
    stem = source.stem
    # Discard copied products: a failed build must never return an old PDF.
    for suffix in (".pdf", ".aux", ".log", ".out", ".toc", ".bbl", ".blg", ".fls", ".fdb_latexmk"):
        Path(stem + suffix).unlink(missing_ok=True)
    commands = [
        [
            "xelatex",
            "-no-shell-escape",
            "-interaction=nonstopmode",
            "-halt-on-error",
            "-file-line-error",
            "-recorder",
            tex_file,
        ],
    ]
    with Path("compilation.log").open("w", encoding="utf-8") as log:
        for pass_number in range(3):
            if pass_number == 1:
                aux = Path(stem + ".aux")
                if aux.exists() and "\\bibdata{" in aux.read_text(errors="replace"):
                    commands.insert(0, ["bibtex", stem])
            for command in commands:
                # Output goes to a bounded container filesystem, not unbounded host memory.
                result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False)
                log.flush()
                if result.returncode:
                    return result.returncode
            commands = commands[-1:]
    pdf = Path(stem + ".pdf")
    if not pdf.is_file() or pdf.stat().st_size < 5:
        return 1
    subprocess.run(["pdftotext", "-layout", str(pdf), "compiled-text.txt"], check=True)
    with Path("compiled-info.txt").open("w") as info:
        subprocess.run(["pdfinfo", str(pdf)], stdout=info, check=True)
    return 0


def ready() -> None:
    import matplotlib
    import numpy
    import pandas
    import scipy
    import sklearn

    required = ("xelatex", "bibtex", "pdftotext", "pdfinfo")
    missing = [name for name in required if shutil.which(name) is None]
    if missing:
        raise RuntimeError("Missing executables: " + ", ".join(missing))
    print(
        json.dumps(
            {
                "python": sys.version.split()[0],
                "numpy": numpy.__version__,
                "scipy": scipy.__version__,
                "pandas": pandas.__version__,
                "scikit-learn": sklearn.__version__,
                "matplotlib": matplotlib.__version__,
                "compiler": "xelatex",
            }
        )
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        prepare()
    elif sys.argv[1:] == ["ready"]:
        ready()
    elif len(sys.argv) == 3 and sys.argv[1] == "compile":
        raise SystemExit(compile_document(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "collect":
        collect(int(sys.argv[2]))
    else:
        raise SystemExit("Unknown controlled runner operation")
