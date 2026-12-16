"""Load this trusted helper in a Python coding-agent kernel.

For an interactive project use, first set the root, session and absolute
fresh-state binary path. No command runs until the client is called.
"""
import json
from pathlib import Path
import subprocess


def connect(binary, root, session="review"):
    command = [str(Path(binary).resolve()), "request", "--root",
               str(Path(root).resolve()), "--session", session]

    def fresh(op, **fields):
        completed = subprocess.run(
            command, input=json.dumps(dict(op=op, **fields)), text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
        )
        if not completed.stdout:
            raise RuntimeError(f"workspace exited with status {completed.returncode}")
        response = json.loads(completed.stdout)
        if not response["ok"]:
            raise RuntimeError(response["error"] + " " + response["detail"])
        return response["result"]

    return fresh
