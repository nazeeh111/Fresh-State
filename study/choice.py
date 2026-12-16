"""One deterministic policy call, with append-only measurements and checked replay."""
from __future__ import annotations

import hashlib
import json
import math
import os
import pathlib
import selectors
import subprocess
import time

MODELS = {
    "SMOL": "b179c9523d0e6a0f98a330c7562b682750a6f8c8c15e5bc70ea373728110db53",
    "QWEN": "7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa",
}
ROOT = pathlib.Path(__file__).resolve().parents[1]


def key(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def append(path, data):
    with path.open("a", encoding="utf8") as f:
        f.write(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def records(path):
    if path.exists():
        for i, line in enumerate(path.read_text().splitlines(), 1):
            try:
                yield json.loads(line)
            except ValueError as exc:
                raise ValueError(f"incomplete row in {path.name}:{i}, preserve it before resuming") from exc


def format_prompt(model, question, labels):
    text = "\n".join(chr(65 + i) + ". " + label for i, label in enumerate(labels))
    prompt = ("<|im_start|>system\nYou edit Python packages. Pick the best next action. "
              "Reply with one letter.<|im_end|>\n<|im_start|>user\n"
              + question + "\n" + text + "<|im_end|>\n<|im_start|>assistant\n")
    if model == "QWEN":
        prompt += "<think>\n\n</think>\n\n"
    return prompt


def public_prompt(prompt):
    # Never publish even a short source preview from a third-party package.
    # Decision IDs still key the exact bytes. Replaying with the pinned input
    # proves which preview produced the stored action.
    head, marker, tail = prompt.partition("\nExample: ")
    if not marker:
        return prompt
    line, sep, rest = tail.partition("\n")
    return head + marker + "[source sha256 " + hashlib.sha256(line.encode()).hexdigest() + "]" + sep + rest


def prepare_public(row):
    preview = public_prompt(row["prompt"])
    if preview != row["prompt"]:
        row["prompt"] = preview
        row["display_id"] = key([row["model"], preview, row["width"]])
    return row


def seal(row, freeze):
    if freeze is not None:
        row["freeze"] = freeze
        row["seal"] = key(row)
    return row


def validate_seal(row, freeze):
    if freeze is not None and (row.get("freeze") != freeze or
                               row.get("seal") != key({k:v for k,v in row.items() if k != "seal"})):
        raise ValueError("checkpoint integrity or freeze mismatch")


class Router:
    def __init__(self, model, directory, *, replay=False, freeze=None):
        self.model, self.directory, self.replay = model, directory, replay
        self.freeze = freeze
        self.limits = directory / (model + ".limits.jsonl")
        self.blocked = {}
        for row in records(self.limits):
            validate_seal(row, freeze)
            self.blocked[row["id"]] = row["required"]
        self.path = directory / (model + ".choices.jsonl")
        self.cache = {}
        for row in records(self.path):
            validate_seal(row, freeze)
            if (row["model"] != model or row["input"] < 1 or row["output"] != 1
                    or row["width"] != len(row["logits"]) or not all(map(math.isfinite, row["logits"]))):
                raise ValueError("invalid decision checkpoint")
            if key([model, row["prompt"], row["width"]]) != row.get("display_id", row["id"]):
                raise ValueError("prompt changed")
            if row["id"] in self.cache:
                raise ValueError("duplicate inference")
            self.cache[row["id"]] = row
        self.worker = None

    def readline(self):
        with selectors.DefaultSelector() as poll:
            poll.register(self.worker.stdout, selectors.EVENT_READ)
            if not poll.select(600):
                raise TimeoutError("worker did not return within 600 s")
        raw = self.worker.stdout.readline()
        if not raw:
            raise RuntimeError("worker exited")
        return raw.decode().strip()

    def launch(self):
        weights = pathlib.Path(os.environ[self.model])
        with weights.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != MODELS[self.model]:
                raise ValueError("model hash mismatch")
        with (ROOT / ".local" / (self.model + ".stderr")).open("ab") as err:
            self.worker = subprocess.Popen([ROOT / ".local/choice-budget", weights], stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=err)
        if self.readline() != "READY":
            raise RuntimeError("bad routing protocol")

    def close(self):
        if self.worker is not None:
            if self.worker.poll() is None:
                self.worker.stdin.close()
            try:
                self.worker.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self.worker.kill()
                self.worker.wait()
            self.worker.stdout.close()
            self.worker = None

    def decide(self, question, menu, seed, remaining=600):
        ordered = sorted(menu, key=lambda action: key([seed, action]))
        prompt = format_prompt(self.model, question, [menu[k] for k in ordered])
        identifier = key([self.model, prompt, len(ordered)])
        def exceeds(required):
            return dict(id=identifier, required=required, action="budget", tokens=0, ns=0)
        if identifier in self.blocked:
            required = self.blocked[identifier]
            if required > min(512, remaining):
                return exceeds(required)
        if identifier not in self.cache:
            if self.replay:
                raise ValueError("missing recorded prompt " + identifier)
            request = prompt.encode()
            if self.worker is None:
                self.launch()
            start = time.monotonic_ns()
            try:
                self.worker.stdin.write(f"{len(request)} {len(ordered)} {remaining}\n".encode() + request)
                self.worker.stdin.flush()
                tokens, *values = self.readline().split()
                if tokens == "OVER":
                    required = int(values[0])
                    self.blocked[identifier] = required
                    append(self.limits, seal(dict(id=identifier, required=required), self.freeze))
                    return exceeds(required)
                logits = list(map(float, values))
                if len(logits) != len(ordered) or not all(map(math.isfinite, logits)):
                    raise ValueError("incomplete choice")
            except Exception as exc:
                append(self.directory / "failures.jsonl",
                       dict(id=identifier, model=self.model, error=type(exc).__name__,
                            ns=time.monotonic_ns()-start))
                self.close()
                raise
            row = dict(id=identifier, prompt=prompt, width=len(ordered), model=self.model,
                       logits=logits, input=int(tokens), output=1, ns=time.monotonic_ns() - start)
            append(self.path, seal(prepare_public(row), self.freeze))
            self.cache[identifier] = row
        row = self.cache[identifier]
        if row["prompt"] != public_prompt(prompt):
            raise ValueError("source preview differs from checkpoint")
        if row["input"] + 1 > remaining:
            return exceeds(row["input"] + 1)
        best = max(range(len(ordered)), key=row["logits"].__getitem__)
        return dict(id=identifier, action=ordered[best], menu=ordered, tokens=row["input"] + 1,
                    ns=row["ns"])
