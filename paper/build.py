"""Build a flat, reproducible arXiv source bundle and compile its extracted contents."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

PAPER = Path(__file__).resolve().parent
OUTPUT = PAPER.parent / "output/pdf"
SOURCE_NAME = "saved-computations-source.tar.gz"
PDF_NAME = "saved-computations.pdf"
EPOCH = 1797379200


def source_files():
    files = {}
    queue = ["main.tex"]
    while queue:
        name = queue.pop()
        if name in files:
            continue
        if not re.fullmatch("[a-z][a-z0-9-]*[.]tex", name):
            raise ValueError("unexpected filename")
        data = (PAPER / name).read_bytes()
        text = data.decode()
        if any(t in text for t in ("/Users/", "/private/", "\\write18", "\\includegraphics")):
            raise ValueError("nonportable source")
        files[name] = data
        queue.extend(k + ".tex" for k in re.findall(r"\\input\{([a-z0-9-]+)\}", text))
    if not files["main.tex"].startswith(b"\\documentclass"):
        raise ValueError("arXiv entry must start with the class")
    return files


def bundle(files):
    stream = io.BytesIO()
    with gzip.GzipFile(mode="wb", fileobj=stream, mtime=0, filename="") as compressed:
        with tarfile.open(mode="w", fileobj=compressed, format=tarfile.USTAR_FORMAT) as out:
            for name, data in sorted(files.items()):
                member = tarfile.TarInfo(name)
                member.mtime = EPOCH
                member.mode = 0o644
                member.size = len(data)
                out.addfile(member, io.BytesIO(data))
    return stream.getvalue()


def compile_source(archive, files, path):
    import os
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as source:
        if source.getnames() != sorted(files):
            raise ValueError("incorrect archive members")
        for member in source:
            data = source.extractfile(member).read()
            if not member.isfile() or data != files[member.name]:
                raise ValueError("source mismatch")
            (path / member.name).write_bytes(data)
    env = dict(os.environ)
    env.update(SOURCE_DATE_EPOCH=str(EPOCH), FORCE_SOURCE_DATE="1", TZ="UTC")
    for _ in range(3):
        result = subprocess.run(["pdflatex", "-halt-on-error", "-interaction=nonstopmode",
                                 "-no-shell-escape", "-file-line-error", "main.tex"],
                                env=env, cwd=path, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, errors="replace", timeout=600)
        if result.returncode != 0:
            raise RuntimeError(result.stdout[-2500:])
    log = (path / "main.log").read_text(errors="replace")
    errors = [line for line in log.splitlines() if "Overfull" in line or
              ("Warning:" in line and "epstopdf" not in line) or "undefined references" in line]
    if errors:
        raise ValueError("typesetting checks failed\n" + "\n".join(errors[:20]))
    print(next(line for line in log.splitlines() if line.startswith("Output written")))
    return (path / "main.pdf").read_bytes()


def build(check=False):
    files = source_files()
    data = bundle(files)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    package = OUTPUT / SOURCE_NAME
    pdf = OUTPUT / PDF_NAME
    if check and package.read_bytes() != data:
        raise ValueError("bundled source does not match LaTeX files")
    with tempfile.TemporaryDirectory(prefix="paper-source-") as name:
        compiled = compile_source(package.read_bytes() if check else data, files, Path(name))
    if check:
        if compiled != pdf.read_bytes():
            raise ValueError("PDF bytes differ. Check TeX Live versions and fonts.")
    else:
        package.write_bytes(data)
        pdf.write_bytes(compiled)
    for f in (package, pdf):
        print(hashlib.sha256(f.read_bytes()).hexdigest(), f.name)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--verify", action="store_true")
    if not shutil.which("pdflatex"):
        p.error("pdfLaTeX required")
    build(p.parse_args().verify)
