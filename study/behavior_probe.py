"""An independent, post-submission interpreter for six small package probes."""
import importlib
import json
from pathlib import Path
import sys


def require(value):
    if not value:
        raise AssertionError("incorrect behavior")


def public_check(package):
    name = package.__name__
    if name == "click":
        require(package.Option(["--test-flag", "-t"]).name == "test_flag")
    elif name == "h11":
        require(package.Response(status_code=204, headers=[]).status_code == 204)
    elif name == "more_itertools":
        require(list(package.chunked(range(5), 2)) == [[0, 1], [2, 3], [4]])
    elif name == "iniconfig":
        require(package.IniConfig("sample.ini", data="[a]\nx = 34\n")["a"]["x"] == "34")
    elif name == "loguru":
        require(package.logger.level("DEBUG").name == "DEBUG")
    elif name == "sqlparse":
        require(package.format("select 1", keyword_case="upper") == "SELECT 1")
    else:
        raise ValueError("unsupported package")


def helper_check(package, invoke):
    name = package.__name__
    if name == "click":
        require(invoke("--color") == ("--", "color"))
        require(invoke("plain") == ("", "plain"))
    elif name == "h11":
        from h11._headers import normalize_and_validate
        headers = normalize_and_validate([(b"Accept", b"TEXT, image, audio")])
        require(invoke(headers, b"accept") == [b"text", b"image", b"audio"])
        require(invoke(headers, b"vary") == [])
    elif name == "more_itertools":
        require(list(invoke("axxa", "a")) == [0, 3])
        require(list(invoke(["a", "b", "c", "b"], "b", start=2)) == [3])
    elif name == "iniconfig":
        parsed = invoke("example.ini", ["[a]", "level = info"])
        require(parsed[-1].name == "level" and parsed[-1].value == ["info"])
        require(invoke("empty.ini", []) == [])
    elif name == "loguru":
        events = []
        def f(x):
            events.append(x)
            return x + 1
        cached = invoke(f)
        require((cached(4), cached(4), cached(6)) == (5, 5, 7))
        require(events == [4, 6])
    elif name == "sqlparse":
        s, types = package.sql, package.tokens
        value = s.TokenList([s.Token(types.Punctuation, "("), s.Token(types.Name, "a"),
                             s.Token(types.Punctuation, ")")])
        require(invoke(value, s.Parenthesis) is None)
        require(len(value.tokens) == 1 and isinstance(value.tokens[0], s.Parenthesis))
        require(str(value.tokens[0]) == "(a)")
    else:
        raise ValueError("unsupported package")


def main():
    folder, module, symbol, present = sys.argv[1:]
    sys.path.insert(0, str(Path(folder).resolve()))
    name = module.split(".")[0]
    stage = "import"
    try:
        package = importlib.import_module(name)
        require(Path(package.__file__).resolve().is_relative_to(Path.cwd()))
        stage = "regression"
        public_check(package)
        stage = "definition"
        invoke = getattr(importlib.import_module(module), symbol)
        if present == "yes":
            stage = "client"
            partner = importlib.import_module(name + ".external_client").partner
            def invoke(*args, **kwargs):
                tag, result = partner(*args, **kwargs)
                require(tag == "partner")
                return result
        stage = "behavior"
        helper_check(package, invoke)
    except Exception as exc:
        return dict(ok=False, stage=stage, error=type(exc).__name__)
    return dict(ok=True, stage="passed")


if __name__ == "__main__":
    print(json.dumps(main()))
