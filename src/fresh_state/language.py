"""A deliberately small, replayable subset of Python for analysis cells.

Compile only admitted syntax. Contexts contain data, pure helpers and tracked reads.
Do not rely on the language checks as containment for hostile code.
"""
from __future__ import annotations

import ast
import builtins
import io
import json
import math
import re
import statistics
from types import BuiltinFunctionType, FunctionType, SimpleNamespace

from .files import Unsafe, canonical, digest

PURE = {key: getattr(builtins, key) for key in (
    "abs all any bool chr dict enumerate filter float int len list map max min "
    "ord pow range reversed round slice sorted str sum tuple zip"
).split()}
MODULES = {"math": {k: getattr(math, k) for k in dir(math) if not k.startswith("_")},
           "statistics": {"mean": statistics.mean, "median": statistics.median},
           "json": {"loads": json.loads, "dumps": json.dumps},
           "re": {k: getattr(re, k) for k in ("findall", "sub", "split", "escape")}}
READ_METHODS = {
    str: set(("count endswith find index isalnum isalpha isascii isdecimal isdigit "
              "islower isspace isupper join lower lstrip partition removeprefix "
              "removesuffix replace rfind rindex rpartition rsplit rstrip "
              "split splitlines startswith strip upper casefold").split()),
    list: {"count", "index", "copy"}, tuple: {"count", "index"},
    dict: {"get", "items", "keys", "values", "copy"},
    io.StringIO: {"read", "readline", "readlines"},
}
MUTATORS = {list: {"append", "extend", "insert", "clear", "pop", "remove", "reverse", "sort"},
            dict: {"update", "clear", "setdefault", "pop", "popitem"}}


def call_lines(source, name):
    """Line numbers of direct calls to a name or attribute, ignoring comments."""
    return sorted(n.lineno for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
                  and (getattr(n.func, "id", None) == name or getattr(n.func, "attr", None) == name))


def attribute(obj, name):
    if not name.startswith("_") and (
        type(obj) is SimpleNamespace or name in READ_METHODS.get(type(obj), ())
    ):
        return getattr(obj, name)
    raise Unsafe("attribute is outside the replayable subset: " + name)


NODES = (ast.Module, ast.Expression, ast.FunctionDef, ast.arguments, ast.arg,
         ast.Assign, ast.Return, ast.If, ast.For, ast.Break, ast.Continue,
         ast.Pass, ast.Expr, ast.Call, ast.keyword, ast.Attribute,
         ast.Name, ast.Load, ast.Store, ast.Subscript, ast.Slice,
         ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.IfExp,
         ast.ListComp, ast.DictComp, ast.GeneratorExp, ast.comprehension,
         ast.Compare, ast.cmpop, ast.UnaryOp, ast.unaryop, ast.BinOp,
         ast.operator, ast.BoolOp, ast.boolop, ast.JoinedStr, ast.FormattedValue,
         ast.Import, ast.ImportFrom, ast.alias, ast.Lambda)


def identifier(name):
    if not name.isidentifier() or name.startswith("_"):
        raise Unsafe("private or invalid identifier: " + name)
    return name


class Guard(ast.NodeTransformer):
    def generic_visit(self, node):
        if not isinstance(node, NODES):
            raise Unsafe("unsupported syntax: " + type(node).__name__)
        if isinstance(node, ast.Name):
            identifier(node.id)
        if isinstance(node, ast.Constant) and type(node.value) not in (str, int, float, bool, type(None)):
            raise Unsafe("unsupported literal")
        if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            raise Unsafe("use an explicit top-level mutation")
        if isinstance(node, ast.FunctionDef):
            identifier(node.name)
            if node.decorator_list or node.returns or getattr(node, "type_params", None):
                raise Unsafe("helpers cannot have decorators, type parameters or annotations")
        if isinstance(node, ast.arguments):
            if node.defaults or any(node.kw_defaults):
                raise Unsafe("helper defaults are not tracked")
        if isinstance(node, ast.arg):
            identifier(node.arg)
            if node.annotation:
                raise Unsafe("annotations are not tracked")
        if isinstance(node, ast.alias):
            identifier(node.name)
            if node.asname:
                identifier(node.asname)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if len(node.names) != 1 or getattr(node, "level", 0):
                raise Unsafe("use one absolute import per line")
            if isinstance(node, ast.ImportFrom):
                identifier(node.module)
        return super().generic_visit(node)

    def visit_Attribute(self, node):
        if not isinstance(node.ctx, ast.Load):
            raise Unsafe("attribute assignment is not supported")
        return ast.copy_location(ast.Call(ast.Name("_attr", ast.Load()),
                                          [self.visit(node.value), ast.Constant(identifier(node.attr))],
                                          []), node)


def checked(tree, mode="exec"):
    return compile(ast.fix_missing_locations(Guard().visit(tree)), "<fresh-state>", mode,
                   dont_inherit=True)


def simple(stmt):
    if isinstance(stmt, ast.FunctionDef):
        return identifier(stmt.name), "helper"
    if isinstance(stmt, (ast.Import, ast.ImportFrom)) and len(stmt.names) == 1:
        item = stmt.names[0]
        return identifier(item.asname or item.name), "import"
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
        return identifier(stmt.targets[0].id), "value"
    raise Unsafe("expected an assignment, helper or import")


class Names(dict):
    def __init__(self, language, external=True):
        self.language = language
        self.external = external
        super().__init__(_attr=attribute, __builtins__={
            **PURE, "glob": language.glob, "read": language.read, "open": language.open,
            "call_lines": call_lines, "__import__": language.import_module,
        })

    def __missing__(self, name):
        if self.external and name in self.language.engine.nodes:
            return self.language.engine.resolve(name)
        raise KeyError(name)


def stable_export(obj):
    if type(obj) is tuple:
        return all(stable_export(v) for v in obj)
    return type(obj) in (str, float, bool, int, type(None), FunctionType,
                         BuiltinFunctionType, SimpleNamespace)


class Language:
    def __init__(self, engine):
        self.engine = engine
        self.loading = set()

    def read(self, path):
        data = self.engine.files.read(path)
        self.engine.track("file:" + path, digest(data))
        return data.decode("utf-8")

    def open(self, path, mode="r"):
        if mode not in ("r", "rt"):
            raise Unsafe("write through a guarded edit")
        return io.StringIO(self.read(path))

    def glob(self, pattern):
        names = self.engine.files.glob(pattern)
        self.engine.track("glob:" + pattern, digest(canonical(names)))
        return names

    def import_module(self, name, globals=None, locals=None, fromlist=(), level=0):
        identifier(name)
        if level or name in self.loading:
            raise Unsafe("cyclic or relative import")
        if name in MODULES:
            return SimpleNamespace(**MODULES[name])
        self.loading.add(name)
        try:
            module = ast.parse(self.read(name + ".py"))
            for stmt in module.body:
                if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
                    continue
                simple(stmt)
            scope = Names(self, external=False)
            exec(checked(module), scope)
            exports = {k: v for k, v in scope.items() if not k.startswith("_")}
            if not all(stable_export(v) for v in exports.values()):
                raise Unsafe("mutable module state is unsupported. Bind data in a session instead")
            return SimpleNamespace(**exports)
        finally:
            self.loading.remove(name)

    def expression(self, expr):
        return eval(checked(ast.Expression(expr), "eval"), Names(self))

    def binding(self, source, name, kind):
        stmt, = ast.parse(source).body
        if simple(stmt) != (name, kind):
            raise Unsafe("stored recipe mismatch")
        if kind == "value":
            return self.expression(stmt.value)
        env = Names(self)
        exec(checked(ast.Module(body=[stmt], type_ignores=[])), env)
        return env[name]
