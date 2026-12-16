"""A dependency-free PEP 517 backend for the local client and reproducible source release."""
import base64
import csv
import gzip
import hashlib
import io
from pathlib import Path
import tarfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parent
META = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
STEM = "fresh_state-" + META["version"]
LIST = "evidence/SHA256SUMS"


def metadata():
    return (
        f"Metadata-Version: 2.4\nName: {META['name']}\nVersion: {META['version']}\n"
        f"Summary: {META['description']}\nRequires-Python: {META['requires-python']}\n"
        "License-Expression: MIT\nLicense-File: LICENSE\n"
        f"Project-URL: Repository, {META['urls']['Repository']}\n"
        "Description-Content-Type: text/markdown\n\n" + (ROOT / "README.md").read_text()
    ).encode()


def listed():
    """Read the published file list, so temporary inputs never enter an archive."""
    members = {LIST}
    for row in (ROOT / LIST).read_text().splitlines():
        _, name = row.split("  ", 1)
        relative = Path(name)
        if (not name or name in members or relative.is_absolute() or relative.as_posix() != name
                or (name != ".gitignore" and any(p.startswith(".") for p in relative.parts))
                or relative.suffix in {".env", ".key", ".pem", ".log"}):
            raise ValueError("invalid distribution member")
        members.add(name)
    return sorted(members)


def content(name):
    path = ROOT / name
    if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("linked or missing distribution member")
    return path.read_bytes()


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    info = STEM + ".dist-info/"
    filename = STEM + "-py3-none-any.whl"
    data = {p.removeprefix("src/"): content(p) for p in listed()
            if p.startswith("src/fresh_state/") and p.endswith(".py")}
    data[info + "METADATA"] = metadata()
    data[info + "licenses/LICENSE"] = content("LICENSE")
    data[info + "WHEEL"] = b"Wheel-Version: 1.0\nGenerator: fresh-state\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    data[info + "entry_points.txt"] = (
        "[console_scripts]\nfresh-state = " + META["scripts"]["fresh-state"] + "\n").encode()
    rows = io.StringIO()
    writer = csv.writer(rows)
    for name, payload in data.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(payload).digest()).decode().rstrip("=")
        writer.writerow([name, "sha256=" + digest, len(payload)])
    writer.writerow([info + "RECORD", "", ""])
    data[info + "RECORD"] = rows.getvalue().encode()
    with zipfile.ZipFile(Path(wheel_directory) / filename, "w") as out:
        for name, payload in data.items():
            out.writestr(zipfile.ZipInfo(name), payload, compress_type=zipfile.ZIP_DEFLATED)
    return filename


def build_sdist(sdist_directory, config_settings=None):
    """Preserve the tests and their study inputs without recording local file owners."""
    name = STEM + ".tar.gz"
    with (Path(sdist_directory) / name).open("wb") as target:
        with gzip.GzipFile(filename="", fileobj=target, mode="wb", mtime=0, compresslevel=6) as stream:
            with tarfile.open(fileobj=stream, mode="w", format=tarfile.PAX_FORMAT) as out:
                for part in ["PKG-INFO", *listed()]:
                    payload = metadata() if part == "PKG-INFO" else content(part)
                    member = tarfile.TarInfo(STEM + "/" + part)
                    member.size = len(payload)
                    member.mode = 0o755 if part.endswith(".sh") else 0o644
                    out.addfile(member, io.BytesIO(payload))
    return name
