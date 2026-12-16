"""Hidden expression grader. Interpret a small allowlist. Never execute generated Python."""
import ast
import base64
import calendar
import datetime
from email.utils import formatdate
import json
import os
import re
import sys
import unicodedata
from types import SimpleNamespace


def width(s):
    return sum(1 + (unicodedata.east_asian_width(x) in ("F", "W")) for x in s)


def sub(pattern, replacement, text):
    if pattern not in ("[-_.]+", "[^A-Za-z0-9.]+", "[^a-zA-Z0-9.]+"):
        raise ValueError("unsupported pattern")
    return re.sub(pattern, replacement, text)


def evaluate(node, args):
    env = dict(args, base64=SimpleNamespace(b64encode=base64.b64encode,
                                           urlsafe_b64encode=base64.urlsafe_b64encode),
               calendar=SimpleNamespace(timegm=calendar.timegm), formatdate=formatdate,
               re=SimpleNamespace(sub=sub), os=SimpleNamespace(sep=os.sep),
               normalize_relative_path=lambda path: os.path.normpath(path).strip(os.sep),
               RE_ANSI=SimpleNamespace(sub=re.compile(r"\033\[[0-9;]*m").sub), _text_width=width,
               len=len, str=str, bool=bool)

    def visit(n):
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.Name):
            return env[n.id]
        if isinstance(n, ast.Attribute):
            obj = visit(n.value)
            if isinstance(obj, SimpleNamespace):
                return vars(obj)[n.attr]
            if isinstance(obj, (str, bytes)) and n.attr in (
                    "strip", "lstrip", "rstrip", "lower", "casefold", "upper", "replace",
                    "startswith", "endswith", "decode", "expandtabs", "isspace"):
                return getattr(obj, n.attr)
            if isinstance(obj, datetime.datetime) and n.attr == "timetuple":
                return obj.timetuple
        if isinstance(n, ast.Call):
            fn = visit(n.func)
            vals = [visit(a) for a in n.args]
            if any(isinstance(v, int) and abs(v) > 256 for v in vals) and fn is not formatdate:
                raise ValueError("unbounded argument")
            if isinstance(n.func, ast.Attribute) and n.func.attr == "decode" and (
                    vals and vals[0] not in ("ascii", "utf8", "utf-8")):
                raise ValueError("unsupported decoding")
            return fn(*vals, **{arg.arg: visit(arg.value) for arg in n.keywords})
        if isinstance(n, (ast.Tuple, ast.List, ast.Set)):
            return tuple(visit(a) for a in n.elts)
        if isinstance(n, ast.IfExp):
            return visit(n.body if visit(n.test) else n.orelse)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            return not visit(n.operand)
        if isinstance(n, ast.BoolOp):
            value = visit(n.values[0])
            for part in n.values[1:]:
                if bool(value) != isinstance(n.op, ast.And):
                    break
                value = visit(part)
            return value
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            return visit(n.left) + visit(n.right)
        if isinstance(n, ast.Compare) and len(n.ops) == 1:
            x, y = visit(n.left), visit(n.comparators[0])
            if isinstance(n.ops[0], ast.In):
                return x in y
            if isinstance(n.ops[0], ast.Eq):
                return x == y
            if isinstance(n.ops[0], ast.NotEq):
                return x != y
        if isinstance(n, ast.JoinedStr):
            return "".join(str(visit(v.value)) if isinstance(v, ast.FormattedValue) else visit(v)
                           for v in n.values)
        if isinstance(n, ast.Subscript):
            return visit(n.value)[visit(n.slice)]
        raise ValueError("unsupported expression")

    return visit(node)


def checks(name):
    cases = {
        "heading": ("elem", [("H1", True), ("H6", True), ("h2", True),
                              ("H0", False), ("h7", False), ("header", False), ("", False)]),
        "base64": ("data", [(bytes([251,255]), "-_8="), (b"foo", "Zm9v"), (b"A", "QQ=="), (b"", "")]),
        "project": ("name", [("  Red.fox_2  ", "red-fox-2"), ("\tBLUE_A\n", "blue-a"),
                              ("a.-_b", "a-b"), ("XYZ", "xyz"), ("abc", "abc")]),
        "distribution": ("name", [("  A.1___", "A.1"), ("---a-b---", "a-b"),
                                   ("foo++bar", "foo-bar"), ("--", ""), ("foo.A1", "foo.A1")]),
        "directory": ("path", [("", ""), ("one", "one/"), ("a//b", "a/b/"),
                                ("a/b/../b", "a/b/"), ("temp/", "temp/")]),
        "caption": ("text", [("", ""), (" \t", ""), ("hi", "<figcaption>hi</figcaption>\n"),
                              (" x ", "<figcaption> x </figcaption>\n")]),
        "date": ("dt", [(datetime.datetime(2020, 1, 2), "Thu, 02 Jan 2020 00:00:00 GMT"),
                        (datetime.datetime(1994, 11, 6, 8, 49, 37), "Sun, 06 Nov 1994 08:49:37 GMT"),
                        (datetime.datetime(1970, 1, 1), "Thu, 01 Jan 1970 00:00:00 GMT")]),
        "tabs": ("data", [("a\tb", 5), ("\tx", 5), ("abcd\t", 8), ("abc", 3),
                          ("\033[31mX\033[0m\tY", 5), ("漢", 2)]),
    }
    arg, rows = cases[name]
    for value, expected in rows:
        if arg == "elem":
            value = SimpleNamespace(tag=value)
        yield {arg: value}, expected


def grade(task, statement):
    rows = list(checks(task))
    count = 0
    try:
        stmt, = ast.parse(statement).body
        if not isinstance(stmt, ast.Return) or not stmt.value:
            raise ValueError
        for args, wanted in rows:
            value = evaluate(stmt.value, args)
            count += int(type(value) is type(wanted) and value == wanted)
    except Exception:
        return dict(success=False, passed=count, tests=len(rows), rejected=True)
    return dict(success=count == len(rows), passed=count, tests=len(rows), rejected=False)


if __name__ == "__main__":
    data = json.load(sys.stdin)
    print(json.dumps(grade(data["task"], data["statement"])))
