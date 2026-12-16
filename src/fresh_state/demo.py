"""Replay a two-process migration. The checker starts with no saved state."""
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tokenize

from . import Conflict, Workspace
from .index import CallIndex

ORACLE = """
import ast, json
from pathlib import Path
result = {}
for p in sorted(Path(".").rglob("*.py")):
    calls = [n.lineno for n in ast.walk(ast.parse(p.read_bytes()))
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
             and n.func.id == "old_rate"]
    if calls:
        result[p.as_posix()] = sorted(calls)
print(json.dumps(dict(calls=result, stable=int(Path("factor.txt").read_text()) * 2)))
"""


def python(root, source):
    return subprocess.check_output([sys.executable, "-I", "-S", "-B", "-c", source],
                                   cwd=root, text=True)


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def rewrite(text):
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    return tokenize.untokenize(t._replace(string="new_rate")
                               if t.type == tokenize.NAME and t.string == "old_rate" else t
                               for t in tokens)


def check(root, calls, stable):
    actual = dict(calls=calls, stable=stable)
    require(actual == json.loads(python(root, ORACLE)),
            "restored values differ from independent computation")


def demo():
    with tempfile.TemporaryDirectory(prefix="fresh-demo-") as tmp:
        root = Path(tmp)
        (root / "factor.txt").write_text("6")
        (root / "rates.py").write_text("def old_rate(x): return 3*x\ndef new_rate(x): return 3*x\n")
        (root / "clients").mkdir()
        (root / "clients/a.py").write_text("from rates import old_rate\nprint(old_rate(3))\n")
        ws = Workspace(root)
        ws.run('def twice(x):\n    return 2 * x\nstable = twice(int(read("factor.txt")))')
        original = CallIndex(ws, "old_rate").get()
        prior = ws.get("stable")
        summary = ws.compact()
        added = ("from rates import old_rate\n# old_rate contract, partner discount\n"
                 "print(old_rate(8) - 1)\n")
        python(root, f"from pathlib import Path\nPath('clients/b.py').write_text({added!r})")
        restored = Workspace(root)
        idx = CallIndex(restored, "old_rate")
        status = restored.inspect(idx.membership)
        require(status["status"] == "stale", "missed a new caller")
        try:
            idx.edit(original, {"clients/a.py": "obsolete"})
        except Conflict:
            pass
        else:
            raise RuntimeError("accepted pre-change evidence")
        current, stable = idx.get(), restored.get("stable")
        check(root, current["calls"], stable["value"])
        require(restored.run("twice(6)")["value"] == 12, "lost the saved helper")
        require(prior["token"] == stable["token"], "unnecessary rebuild")
        require(current["work"]["reuse"] == ["clients/a.py", "rates.py"]
                and current["work"]["compute"] == ["clients/b.py"], "reparsed unaffected files")
        replacements = {p: rewrite((root / p).read_text()) for p in current["calls"]}
        idx.edit(current, replacements)
        observed = [int(python(root, "import sys; sys.path.insert(0, '.'); "
                               f"exec(open({path!r}).read())")) for path in sorted(replacements)]
        final = Workspace(root)
        remaining = CallIndex(final, "old_rate").get()
        check(root, remaining["calls"], final.get("stable")["value"])
        require(remaining["calls"] == {} and remaining["work"]["reuse"] == ["rates.py"],
                "post-edit verification failed")
        require((root / "clients/b.py").read_text() ==
                "from rates import new_rate\n# old_rate contract, partner discount\nprint(new_rate(8) - 1)\n"
                and observed == [9, 23], "collaborator regression")
        return dict(indexed=sorted(original["calls"]), compacted=len(summary["bindings"]),
                    detected=status["reasons"], obsolete_edit="rejected", migrated=sorted(replacements),
                    reused="stable", stable=stable["value"], outputs=observed,
                    parsed=current["work"]["compute"], reused_files=current["work"]["reuse"],
                    independent_checks=2, remaining=remaining["calls"], collaborator_preserved=True)
