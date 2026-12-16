"""Small PEP 517 backend so an offline checkout is pip-installable."""
import base64
import csv
import hashlib
import io
import tarfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
META = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
STEM = "fresh_state-" + META["version"]


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    info = STEM + ".dist-info/"
    filename = STEM + "-py3-none-any.whl"
    data = {str(p.relative_to(ROOT / "src")): p.read_bytes()
            for p in sorted((ROOT / "src/fresh_state").glob("*.py"))}
    data[info + "METADATA"] = (
        f"Metadata-Version: 2.4\nName: {META['name']}\nVersion: {META['version']}\n"
        f"Summary: {META['description']}\nRequires-Python: {META['requires-python']}\n"
        "License-Expression: MIT\nLicense-File: LICENSE\n"
        f"Project-URL: Repository, {META['urls']['Repository']}\n"
        "Description-Content-Type: text/markdown\n\n" + (ROOT / "README.md").read_text()
    ).encode()
    data[info + "licenses/LICENSE"] = (ROOT / "LICENSE").read_bytes()
    data[info + "WHEEL"] = b"Wheel-Version: 1.0\nGenerator: fresh-state\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    data[info + "entry_points.txt"] = (
        "[console_scripts]\nfresh-state = " + META["scripts"]["fresh-state"] + "\n").encode()
    rows = io.StringIO()
    writer = csv.writer(rows)
    for name, content in data.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).decode().rstrip("=")
        writer.writerow([name, "sha256=" + digest, len(content)])
    writer.writerow([info + "RECORD", "", ""])
    data[info + "RECORD"] = rows.getvalue().encode()
    with zipfile.ZipFile(Path(wheel_directory) / filename, "w") as out:
        for name, content in data.items():
            out.writestr(zipfile.ZipInfo(name), content, compress_type=zipfile.ZIP_DEFLATED)
    return filename


def build_sdist(sdist_directory, config_settings=None):
    name = STEM + ".tar.gz"
    with tarfile.open(Path(sdist_directory) / name, "w:gz") as out:
        for pattern in ["pyproject.toml", "build_wheel.py", "LICENSE", "README.md",
                        "src/fresh_state/*.py", "tests/*.py"]:
            for p in sorted(ROOT.glob(pattern)):
                out.add(p, arcname=STEM + "/" + str(p.relative_to(ROOT)))
    return name
