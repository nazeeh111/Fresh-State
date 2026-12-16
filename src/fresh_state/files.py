"""The filesystem view shared by evaluation, validation and guarded writes."""
from __future__ import annotations

import fnmatch
from functools import cache
import hashlib
import json
import os
import secrets
import stat
from contextlib import contextmanager
from pathlib import Path


class Unsafe(ValueError):
    """The caller requested an operation outside the tracked subset."""


class Conflict(RuntimeError):
    """Evidence changed or an expected input could not be established."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value) -> bytes:
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()


def visible(name: str) -> bool:
    s = name.casefold()
    return (bool(s) and not s.startswith(".") and not s.endswith((".env", ".pem", ".key"))
            and s not in {"__pycache__", "node_modules", "id_rsa", "id_ed25519"}
            and "\x00" not in name and "\\" not in name and "/" not in name)


def parts(name: str) -> list[str]:
    if type(name) is not str or not all(map(visible, name.split("/"))):
        raise Unsafe("expected a visible project-relative path")
    return name.split("/")


def matches(path, pattern):
    """Predict whether a newly created visible file enters the prior query."""
    names, tokens = parts(path), parts(pattern)

    @cache
    def visit(i, j):
        if j == len(tokens):
            return i == len(names)
        if i == len(names):
            return False
        if tokens[j] == "**":
            return (j == len(tokens) - 1 or visit(i, j + 1) or visit(i + 1, j))
        return fnmatch.fnmatchcase(names[i], tokens[j]) and visit(i + 1, j + 1)

    return visit(0, 0)


DIR = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW


class Files:
    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        root_stat = self.root.stat()
        self.identity = [str(self.root), root_stat.st_dev, root_stat.st_ino]

    @contextmanager
    def directory(self, names=()):
        fd = os.open(self.root, DIR)
        try:
            s = os.fstat(fd)
            if self.identity[1:] != [s.st_dev, s.st_ino]:
                raise Conflict("project root was replaced")
            for name in names:
                nxt = os.open(name, DIR, dir_fd=fd)
                os.close(fd)
                fd = nxt
            yield fd
        finally:
            os.close(fd)

    def read(self, path):
        *dirs, name = parts(path)
        with self.directory(dirs) as parent:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, "rb") as f:
                st = os.fstat(fd)
                if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                    raise Unsafe("only regular, singly linked files are supported")
                data = f.read(8 * 1024 * 1024 + 1)
                if len(data) > 8 * 1024 * 1024:
                    raise Unsafe("input exceeds 8 MiB")
                return data

    def glob(self, pattern):
        tokens = parts(pattern)
        hits = set()

        def walk(fd, prefix, i):
            token = tokens[i]
            if token == "**" and i + 1 < len(tokens):
                walk(fd, prefix, i + 1)
            for name in os.listdir(fd):
                if not visible(name) or not fnmatch.fnmatchcase(name, token):
                    continue
                s = os.stat(name, dir_fd=fd, follow_symlinks=False)
                path = prefix + name
                if stat.S_ISREG(s.st_mode) and i == len(tokens) - 1 and s.st_nlink == 1:
                    hits.add(path)
                elif stat.S_ISDIR(s.st_mode) and (token == "**" or i + 1 < len(tokens)):
                    sub = os.open(name, DIR, dir_fd=fd)
                    try:
                        walk(sub, path + "/", i if token == "**" else i + 1)
                    finally:
                        os.close(sub)

        with self.directory() as root:
            walk(root, "", 0)
        return sorted(hits)

    def fingerprint(self, key):
        kind, path = key.split(":", 1)
        if kind == "file":
            return digest(self.read(path))
        if kind == "glob":
            return digest(canonical(self.glob(path)))
        raise Unsafe("unrecognized input kind")

    def replace(self, path, before, text, validate):
        """Atomic per file. Parent and target rechecked immediately before rename."""
        *dirs, name = parts(path)
        encoded = text.encode("utf-8")
        if len(encoded) > 8 * 1024 * 1024:
            raise Unsafe("output exceeds 8 MiB")
        with self.directory(dirs) as fd:
            tmp = ".fresh-" + secrets.token_hex(16)
            dest = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd)
            try:
                with os.fdopen(dest, "wb") as f:
                    f.write(encoded)
                    f.flush()
                    os.fsync(f.fileno())
                validate()
                with self.directory(dirs) as current:
                    if not os.path.samestat(os.fstat(fd), os.fstat(current)):
                        raise Conflict("parent directory changed")
                if before is None:
                    # An exclusive link refuses to replace a concurrently created file.
                    os.link(tmp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                else:
                    mode = os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode
                    if digest(self.read(path)) != before:
                        raise Conflict("edit target changed: " + path)
                    os.chmod(tmp, mode & 0o777, dir_fd=fd)
                    os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
            finally:
                try:
                    os.unlink(tmp, dir_fd=fd)
                except FileNotFoundError:
                    pass
        return digest(encoded)
