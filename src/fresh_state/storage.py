"""Data-only snapshots with alias preservation. No pickle or source replay on load."""
import fcntl
import json
import os
import re
import secrets
import stat
import sys
from contextlib import contextmanager

from .files import Conflict, DIR, Unsafe, canonical, digest


def encode(roots):
    objects, memo, active = [], {}, set()

    def visit(v):
        if type(v) in (str, float, int, bool, type(None)):
            return v
        if type(v) not in (tuple, list, dict):
            raise Unsafe("unsavable value of type " + type(v).__name__)
        if id(v) in active:
            raise Unsafe("cyclic containers cannot be saved")
        if id(v) not in memo:
            memo[id(v)] = len(objects)
            objects.append(None)
            active.add(id(v))
            fields = ([[visit(k), visit(x)] for k, x in v.items()]
                      if type(v) is dict else [visit(x) for x in v])
            objects[memo[id(v)]] = [type(v).__name__, fields]
            active.remove(id(v))
        return [memo[id(v)]]

    return {"roots": {k: visit(v) for k, v in sorted(roots.items())}, "objects": objects}


def decode(graph):
    cache = {}

    def visit(v):
        if type(v) is not list:
            if type(v) not in (str, float, int, bool, type(None)):
                raise Unsafe("invalid snapshot value")
            return v
        i, = v
        if i not in cache:
            kind, fields = graph["objects"][i]
            if kind == "dict":
                cache[i] = {visit(k): visit(x) for k, x in fields}
            else:
                cache[i] = {"tuple": tuple, "list": list}[kind](visit(x) for x in fields)
        return cache[i]

    return {k: visit(v) for k, v in graph["roots"].items()}


def session_name(name):
    if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", name):
        raise Unsafe("invalid session name")
    return name + ".json"


class Store:
    def __init__(self, files):
        self.files = files
        self.version = [1, sys.implementation.name, list(sys.version_info[:3])]

    @contextmanager
    def locked(self):
        with self.files.directory() as root:
            try:
                os.mkdir(".fresh-state", 0o700, dir_fd=root)
            except FileExistsError:
                pass
            fd = os.open(".fresh-state", DIR, dir_fd=root)
            try:
                s = os.fstat(fd)
                if s.st_uid != os.geteuid() or s.st_mode & 0o077:
                    raise Unsafe("state directory must be private and owned by this user")
                fcntl.flock(fd, fcntl.LOCK_EX)
                self.fd = fd
                yield self
            finally:
                os.close(fd)

    def load(self, session):
        name = session_name(session)
        try:
            file = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self.fd)
        except FileNotFoundError:
            return None
        with os.fdopen(file, "rb") as stream:
            s = os.fstat(file)
            if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_uid != os.geteuid():
                raise Unsafe("unsafe state file")
            envelope = json.load(stream)
        payload = envelope["payload"]
        if (digest(canonical(payload)) != envelope["checksum"]
                or payload["session"] != session or payload["root"] != self.files.identity
                or payload["version"] != self.version):
            raise Conflict("incompatible, corrupt or foreign checkpoint")
        return payload["state"]

    def save(self, name, state, exclusive=False):
        target = session_name(name)
        payload = dict(version=self.version, root=self.files.identity, session=name, state=state)
        data = canonical(dict(checksum=digest(canonical(payload)), payload=payload))
        tmp = ".tmp-" + secrets.token_hex(16)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=self.fd)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if exclusive:
                os.link(tmp, target, src_dir_fd=self.fd, dst_dir_fd=self.fd)
            else:
                os.replace(tmp, target, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        finally:
            try:
                os.unlink(tmp, dir_fd=self.fd)
            except FileNotFoundError:
                pass
