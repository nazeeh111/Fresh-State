"""Fetch attributed upstream files into an ignored directory, without credentials."""
from pathlib import Path
import hashlib
import os
import subprocess

ROOT = Path(__file__).resolve().parents[1]
EXT = Path(os.environ.get("EXT", ROOT / ".local/external")).resolve()
# directory, public repository, exact commit, checkout paths
PINS = {
    "Unharnessed": ("unharnessed-agent/Unharnessed", "5243117d988d6aa308d1aee83aaa4bc745c3719a",
                    ["unharnessed-runtime/src/rlm"]),
    "strata": ("bearing-research/strata", "83c1cb3f73a3ca9bbe2a12991b10b335487302ce",
               ["src/strata"]),
    "vestigo": ("bearing-research/vestigo", "443a5f06502bd13c24ddafc07d535d63a4c2d219",
                ["src/vestigo"]),
    "SWE-Shift": ("JeixHuang/SWE-Shift", "2f3e555b8db8ed42bb1a4f4da6a83bc13ee6e1b7",
                  ["assets/evaluator.tar.gz", "cases/public", "temporal/public", "LICENSES",
                   "NOTICE", "THIRD_PARTY_NOTICES.md"]),
    "upstream/flask": ("pallets/flask", "7ee9ceb71e868944a46e1ff00b506772a53a4f1d", ["src/flask", "tests/test_blueprints.py",
                      "tests/conftest.py", "tests/templates", "tests/static", "tests/test_apps/blueprintapp"]),
    "flaskdeps/pytest": ("pytest-dev/pytest", "b55ab2aabb68c0ce94c3903139b062d0c2790152", ["src"]),
    "flaskdeps/werkzeug": ("pallets/werkzeug", "22a254fca2ad0130adbbcbd11d3de51bcb04a08b", ["src"]),
    "flaskdeps/itsdangerous": ("pallets/itsdangerous", "49d263f60b6f78df8924be51262eeb5216ab1468", ["src"]),
    "flaskdeps/click": ("pallets/click", "874ca2bc1c30d93a4ac6e36a15ed685eafe89097", ["src"]),
    "flaskdeps/jinja": ("pallets/jinja", "b08cd4bc64bb980df86ed2876978ae5735572280", ["src"]),
    "flaskdeps/markupsafe": ("pallets/markupsafe", "fbba4acd0312826cec9cfe18371c7df07962cb65", ["src"]),
    "flaskdeps/blinker": ("pallets-eco/blinker", "2adbe03d2243ba7bf07fad09728bc1f179999ae2", ["src"]),
}


def check(name, fetch=False):
    repo, commit, members = PINS[name]
    source = EXT / name

    def git(*cmd):
        return subprocess.check_output(["git", "-C", source, *cmd])

    if fetch and not (source / ".git").exists():
        source.mkdir(parents=True, exist_ok=False)
        git("init", "-q")
        git("fetch", "-q", "--depth=1", "https://github.com/" + repo + ".git", commit)
        git("restore", "--source=" + commit, "--worktree", "--", *members)
    tree = git("ls-tree", "-r", "-z", commit, "--", *members)
    verified = set()
    for row in tree.split(b"\0"):
        if not row:
            continue
        meta, file = row.split(b"\t", 1)
        path = source / file.decode()
        if path.is_symlink():
            raise RuntimeError("symlink in upstream source")
        content = path.read_bytes()
        digest = hashlib.sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest()
        if digest != meta.decode().split()[-1]:
            raise RuntimeError("wrong pinned bytes: " + str(path))
        verified.add(path)
    if not verified:
        raise ValueError("no source checked")
    for item in members:
        for py in (source / item).rglob("*.py"):
            if py not in verified:
                raise ValueError("untracked Python source: " + str(py))
    return source


if __name__ == "__main__":
    for name in PINS:
        check(name, fetch=True)
        print(name, PINS[name][1], flush=True)
