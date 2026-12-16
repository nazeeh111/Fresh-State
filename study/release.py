"""Verify the published files, without reading untracked work or contacting a service."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import unquote, urlsplit

from .choice import ROOT
from .design import verify

MANIFEST = ROOT / "evidence/SHA256SUMS"
FORBIDDEN = {".local", ".fresh-state", ".stackplus-review", ".venv", "__pycache__"}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def tracked():
    files = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    return [ROOT / name.decode() for name in files.split(b"\0") if name]


def manifest(files):
    result = []
    for file in sorted(files):
        relative = file.relative_to(ROOT)
        if file != MANIFEST:
            result.append(digest(file)+"  "+relative.as_posix())
    return "\n".join(result)+"\n"


def published_files(files):
    for path in files:
        relative = path.relative_to(ROOT)
        if (set(relative.parts) & FORBIDDEN or path.is_symlink()
                or path.name.startswith(".env") or path.suffix in (".env", ".pem", ".key", ".log")
                or path.name in ("auth.json", "ui.token")):
            raise ValueError("private or linked member")
        if not path.is_file():
            raise ValueError("missing tracked file " + str(relative))
        if path.suffix in (".pdf", ".gz"):
            if relative.as_posix() not in {"output/pdf/saved-computations.pdf",
                                           "output/pdf/saved-computations-source.tar.gz"}:
                raise ValueError("unexpected binary file " + str(relative))
        else:
            data = path.read_text()
            if re.search(r"/Users/[^ /]+/|/private/var/|gh[pousr]_[A-Za-z0-9]{30,}|"
                         r"-----BEGIN [A-Z ]*PRIVATE KEY|sk-[a-zA-Z0-9]{40,}", data):
                if path != Path(__file__).resolve():
                    raise ValueError("sensitive content review required for " + str(relative))
        if path.suffix == ".md":
            for ref in re.findall(r"\]\(([^\s)]+)\)", path.read_text()):
                part = urlsplit(ref)
                if part.scheme or not part.path:
                    continue
                target = (path.parent / unquote(part.path)).resolve()
                if target not in files and not any(target in item.parents for item in files):
                    raise ValueError("broken link in " + relative.as_posix() + " -> " + ref)


def run_cli(binary):
    expected = json.loads((ROOT / "examples/migration.json").read_text())
    with tempfile.TemporaryDirectory(prefix="fresh-release-") as tmp:
        for _ in range(3):
            actual = json.loads(subprocess.check_output([binary, "demo"], cwd=tmp))
            if actual != expected:
                raise ValueError("late-caller migration drift")
    print("Three clean migrations matched the release record")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--write", action="store_true", help="record the current tracked artifact digests")
    p.add_argument("--cli", type=Path, help="also exercise this installed command three times")
    options = p.parse_args()
    files = tracked()
    published_files(files)
    verify()
    if options.cli:
        run_cli(options.cli.resolve())
    sums = manifest(files)
    if options.write:
        MANIFEST.write_text(sums)
    elif sums != MANIFEST.read_text():
        raise ValueError("release manifest drift")
    print("Verified", len(files), "tracked files and",len(sums.splitlines()),"artifact checksums")


if __name__ == "__main__":
    main()
