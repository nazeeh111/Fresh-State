"""Independent, process-cold syntax walker. Only static Python syntax is examined."""
import ast
import json
from pathlib import Path
import sys


def index(name):
    result = {}
    for path in sorted(Path(".").rglob("*.py")):
        if any(piece.startswith(".") for piece in path.parts):
            continue
        result[path.as_posix()] = []
        for call in ast.walk(ast.parse(path.read_bytes().decode("utf8"))):
            if isinstance(call, ast.Call):
                if ((isinstance(call.func, ast.Name) and call.func.id == name)
                        or (isinstance(call.func, ast.Attribute) and call.func.attr == name)):
                    result[path.as_posix()].append(call.lineno)
        result[path.as_posix()].sort()
    return result


if __name__ == "__main__":
    print(json.dumps(index(sys.argv[1])))
