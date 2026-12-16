"""Supplementary unconstrained generation on ordinary edits, separate from the menu trial."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from fresh_state import Workspace
from .choice import MODELS, ROOT, Router, append, key, records
from .live_tasks import TASKS
from .sources import HERE, load


class Generator(Router):
    def __init__(self, model, directory, replay=False):
        self.worker = None
        self.model, self.replay, self.directory = model, replay, directory
        self.path = directory / (model + ".generation.jsonl")
        self.cache = {r["id"]: r for r in records(self.path)}

    def launch(self):
        weights = Path(os.environ[self.model])
        with weights.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != MODELS[self.model]:
                raise ValueError("wrong weights")
        with (ROOT / ".local/live-inference.log").open("ab") as error:
            self.worker = subprocess.Popen([ROOT / ".local/free", weights], stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=error)
        if self.readline() != "READY":
            raise RuntimeError("unexpected generation protocol")

    def generate(self, prompt, left):
        identifier = key([self.model, prompt, left, 48])
        if identifier in self.cache:
            return self.cache[identifier]
        if self.replay:
            raise ValueError("missing response")
        if self.worker is None:
            self.launch()
        b = prompt.encode()
        start = time.monotonic_ns()
        self.worker.stdin.write(f"{len(b)} 48 {left}\n".encode() + b)
        self.worker.stdin.flush()
        reply = self.readline().split()
        if reply[0] == "OVER":
            result = dict(id=identifier, input=0, output=0, text="", over=True, ns=0)
        else:
            size, n, length = map(int, reply)
            raw = self.worker.stdout.read(length)
            if len(raw) != length or size + n > left or n > 48:
                raise ValueError("generation budget or protocol violation")
            result = dict(id=identifier, input=size, output=n, text=raw.decode(errors="replace"),
                          over=False, ns=time.monotonic_ns() - start)
        append(self.path, result)
        self.cache[identifier] = result
        return result


def target(source, function):
    f, = [node for node in ast.parse(source).body
          if isinstance(node, ast.FunctionDef) and node.name == function]
    line = f.body[-1]
    if not isinstance(line, ast.Return) or line.lineno != line.end_lineno:
        raise ValueError("task no longer a single return")
    lines = source.splitlines()
    return line.lineno - 1, lines[f.lineno-1], lines[line.lineno-1].strip()


def prompt(model, name, path, instruction, signature, original, feedback):
    system = ("You edit Python. Output one line only. Write the full new return statement. "
              "You may first request SHOW for the function or FIND word to search this file.")
    question = f"{name}, {path}\n{instruction}\n{signature}\n    {original}"
    if feedback:
        question += "\n" + feedback
    text = (f"<|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n"
            f"{question}<|im_end|>\n<|im_start|>assistant\n")
    if model == "QWEN":
        text += "<think>\n\n</think>\n\n"
    return text


def grade(task, statement):
    output = subprocess.check_output([sys.executable, "-I", "-S", "-B", HERE / "live_grader.py"],
                                     text=True, input=json.dumps(dict(task=task, statement=statement)))
    return json.loads(output)


def parse_command(raw):
    lines = [line.strip() for line in raw.strip().splitlines()
             if line.strip() and not line.strip().startswith("```")]
    if not lines:
        return ""
    return lines[0].strip("`")


def episode(gen, item, task, arm):
    label, _, filename, function, goal = item
    text = load(task)[filename]
    line, signature, original = target(text, function)
    record = dict(model=gen.model, task=label, slug=task["slug"], commit=task["commit"], arm=arm,
                  tokens=0, calls=[], tools=[], reused=0, tool_ns=0, edited=False)
    with tempfile.TemporaryDirectory(prefix="live-edit-") as tmp:
        path = Path(tmp) / filename
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text)
        ws = Workspace(tmp)
        seen = False
        feedback = ""
        final = original
        for _ in range(3):
            q = prompt(gen.model, task["slug"], filename, goal, signature, original, feedback)
            answer = gen.generate(q, 900-record["tokens"])
            record["calls"].append(answer["id"])
            record["tokens"] += answer["input"] + answer["output"]
            if answer["over"]:
                break
            command = parse_command(answer["text"])
            if command != "SHOW" and not command.startswith(("FIND ", "return ")):
                feedback = "Unrecognized request. Write a single Python return statement."
                record["tools"].append("invalid")
                continue
            start = time.monotonic_ns()
            if arm == "fresh":
                data = subprocess.check_output([sys.executable, "-I", "-S", "-B", "-c",
                                                "import sys; print(open(sys.argv[1]).read(),end='')",
                                                filename], cwd=tmp, text=True)
            else:
                if not seen:
                    ws.run(f"source = read({filename!r})")
                receipt = ws.get("source")
                record["reused"] += int(seen and any(e["action"] == "reuse" for e in receipt["events"]))
                data = receipt["value"]
            seen = True
            if command == "SHOW":
                node, = [f for f in ast.parse(data).body if isinstance(f, ast.FunctionDef)
                         and f.name == function]
                feedback = ast.get_source_segment(data, node)[:320]
                record["tools"].append("show")
            elif command.startswith("FIND "):
                needle = command[5:].strip()
                feedback = "Hits: " + " | ".join(s.strip() for s in data.splitlines() if needle in s)[:250]
                record["tools"].append("find")
            else:
                lines = data.splitlines(keepends=True)
                lines[line] = "    " + command + "\n"
                updated = "".join(lines)
                try:
                    ast.parse(updated)
                except SyntaxError:
                    record["tools"].append("syntax")
                    feedback = "That line did not parse. Return valid Python."
                else:
                    if arm == "fresh":
                        if path.read_text() != data:
                            raise ValueError("target changed")
                        path.write_text(updated)
                    else:
                        ws.edit(receipt, {filename: updated})
                    final = path.read_text().splitlines()[line].strip()
                    if final != command:
                        raise ValueError("write verification failed")
                    record["tools"].append("edit")
                    record["edited"] = True
            record["tool_ns"] += time.monotonic_ns() - start
            if record["edited"]:
                break
        record["file_digest"] = key(path.read_text())
        record["grade"] = grade(label, final)
        record["retries"] = sum(s in ("syntax", "invalid") for s in record["tools"][:-1])
        return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--model", choices=MODELS)
    args = parser.parse_args()
    sources = {t["key"]: t for t in json.loads((HERE / "sources.json").read_text())}
    directory = ROOT / "evidence/live"
    directory.mkdir(parents=True, exist_ok=True)
    for model in MODELS:
        if args.model and model != args.model:
            continue
        gen = Generator(model, directory, args.replay)
        p = directory / (model + ".episodes.jsonl")
        done = {(r["task"], r["arm"]):r for r in records(p)}
        try:
            for item in TASKS:
                for arm in ("fresh", "selective"):
                    uid = item[0], arm
                    if uid in done and not args.replay:
                        continue
                    row = episode(gen, item, sources[item[1]], arm)
                    if args.replay:
                        for k in row.keys() - {"tool_ns"}:
                            if row[k] != done[uid][k]:
                                raise ValueError((uid,k))
                    else:
                        append(p, row)
                    print(model, uid, row["grade"], row["tokens"], flush=True)
        finally:
            gen.close()


if __name__ == "__main__":
    main()
