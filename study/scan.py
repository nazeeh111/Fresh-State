"""The reusable script for the fresh-interpreter control."""
import json
import sys
from pathlib import Path


def scan(root, symbol):
    root = Path(root)
    paths = sorted(p.relative_to(root).as_posix() for p in root.rglob("*.py")
                   if not any(s.startswith(".") for s in p.relative_to(root).parts)
                   and symbol in p.read_bytes().decode("utf8"))
    return {"paths": paths, "meta": (root / "project.txt").read_text().strip()}


if __name__ == "__main__":
    print(json.dumps(scan(".", sys.argv[1])))
