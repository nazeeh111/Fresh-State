"""Regenerate or verify the study from public files. No inference or downloads."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def commands(check, paper):
    flag = ["--verify"] if check else []
    summarize = ["--verify"] if check else ["--summarize"]
    yield ["-m", "study.design", "--verify"]
    yield ["-m", "study.analyze", *flag]
    yield ["-m", "study.audit", "--receipts", *flag]
    yield ["-m", "study.efficiency", *flag]
    yield ["-m", "study.native", *summarize]
    yield ["-m", "study.behavior", *summarize]
    yield ["-m", "study.order", *summarize]
    yield ["-m", "study.figures", *flag]
    yield ["-m", "study.viewer", *flag]
    if paper:
        yield ["paper/build.py", *flag]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="compare outputs without replacing them")
    parser.add_argument("--skip-paper", action="store_true", help="omit only the pdfLaTeX step")
    options = parser.parse_args()
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1")
    for command in commands(options.verify, not options.skip_paper):
        print("Checking" if options.verify else "Running", *command, flush=True)
        result = subprocess.run([sys.executable, "-B", *command], cwd=ROOT, env=env,
                                stdout=subprocess.PIPE, text=True)
        if result.returncode:
            print(result.stdout, file=sys.stderr)
            raise SystemExit(result.returncode)
        if command[0] == "paper/build.py":
            print(result.stdout.strip())
    print("Offline reproduction completed.")
