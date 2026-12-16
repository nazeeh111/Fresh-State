"""Replay the late-caller migration with a second process and independent oracle."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from . import Conflict, Workspace

INDEX = """def find_callers(symbol):
    return {path: read(path) for path in glob("**/*.py") if call_lines(read(path), symbol)}
callers = find_callers("old_rate")
stable = int(read("factor.txt")) * 2
"""

ORACLE = """
import ast, json
from pathlib import Path
def current(p):
    return p.read_text(encoding="utf8")
print(json.dumps(dict(callers={
    p.as_posix(): current(p) for p in sorted(Path(".").rglob("*.py"))
    if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
           and n.func.id == "old_rate" for n in ast.walk(ast.parse(current(p))))
}, stable=int(current(Path("factor.txt")))*2)))
"""


def python(root, source):
    return subprocess.check_output([sys.executable, "-I", "-S", "-B", "-c", source],
                                   cwd=root, text=True)


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def demo():
    with tempfile.TemporaryDirectory(prefix="fresh-demo-") as tmp:
        root = Path(tmp)
        (root / "factor.txt").write_text("6")
        (root / "rates.py").write_text("def new_rate(x):\n    return x * 3\n")
        (root / "clients").mkdir()
        (root / "clients/a.py").write_text("from rates import old_rate\nprint(old_rate(3))\n")
        ws = Workspace(root)
        ws.run(INDEX)
        original = ws.get("callers")
        prior = ws.get("stable")
        summary = ws.compact()
        added = "from rates import old_rate\n# partner discount\nprint(old_rate(8) - 1)\n"
        python(root, f"from pathlib import Path\nPath('clients/b.py').write_text({added!r})")
        restored = Workspace(root)
        status = restored.inspect("callers")
        require(status["status"] == "stale", "missed a new caller")
        try:
            restored.edit(original, {"clients/a.py": "obsolete"})
        except Conflict:
            pass
        else:
            raise RuntimeError("accepted pre-change evidence")
        current, stable = restored.get("callers"), restored.get("stable")
        oracle = json.loads(python(root, ORACLE))
        require({"callers": current["value"], "stable": stable["value"]} == oracle,
                "restored values differ from independent computation")
        require(prior["token"] == stable["token"], "unnecessary rebuild")
        replacements = {p: text.replace("old_rate", "new_rate") for p, text in current["value"].items()}
        restored.edit(current, replacements)
        # Isolated Python does not put the current directory on sys.path.
        observed = [int(python(root, "import sys; sys.path.insert(0, '.'); "
                               f"exec(open({path!r}).read())")) for path in sorted(replacements)]
        final = Workspace(root)
        after = {k: final.get(k)["value"] for k in ("callers", "stable")}
        require(json.loads(python(root, ORACLE)) == after == {"callers": {}, "stable": 12},
                "post-edit verification failed")
        require((root / "clients/b.py").read_text() == added.replace("old_rate", "new_rate")
                and observed == [9, 23], "collaborator regression")
        return dict(indexed=sorted(original["value"]), compacted=len(summary["bindings"]),
                    detected=status["reasons"], obsolete_edit="rejected", migrated=sorted(replacements),
                    reused="stable", stable=stable["value"], outputs=observed,
                    independent_checks=2, remaining=after["callers"], collaborator_preserved=True)
