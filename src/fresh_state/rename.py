"""Read-only, token-aware proposals. No automatic edits or import resolution."""
from __future__ import annotations

import ast
import io
import keyword
import re
import tokenize
import unicodedata

from .engine import Engine
from .files import Conflict, Unsafe, digest
from .index import CallIndex
from .storage import Store


def spelling(word):
    if not isinstance(word, str) or not word.isidentifier():
        raise Unsafe("expected one Python identifier")
    name = unicodedata.normalize("NFKC", word)
    if keyword.iskeyword(name) or keyword.issoftkeyword(name):
        raise Unsafe("keyword or context-sensitive spelling")
    return name


def replacement(source, old, new):
    """Keep all other characters, including CRLF, indentation and comments."""
    lines = source.split("\n")
    mentions, existing, edits = set(), set(), []
    pattern = re.compile(r"(?<!\w)" + re.escape(old) + r"(?!\w)")
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        line, start = token.start
        if token.type == tokenize.NAME:
            word = unicodedata.normalize("NFKC", token.string)
            if word == old:
                edits.append((line-1, start, token.end[1]))
            elif word == new:
                existing.add(line)
        elif token.type == tokenize.ERRORTOKEN:
            raise Unsafe("tokenizer cannot reliably split this source")
        elif token.type in {tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", -1),
                             getattr(tokenize, "TSTRING_MIDDLE", -1)}:
            if pattern.search(token.string):
                mentions.add(line)
    for i, start, end in reversed(edits):
        lines[i] = lines[i][:start] + new + lines[i][end:]
    text = "\n".join(lines)
    # Older tokenizers treat f-strings as opaque, including names in expressions.
    # Do not offer a partial rename when an expression still references the old name.
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if ((isinstance(node, ast.Name) and node.id == old)
                or (isinstance(node, ast.Attribute) and node.attr == old)):
            raise Unsafe("old reference remains inside a compound token")
    exports = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            names = stmt.targets
        elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
            names = (stmt.target,)
        else:
            continue
        if (any(isinstance(n, ast.Name) and n.id == "__all__" for n in names)
                and isinstance(stmt.value, (ast.Tuple, ast.List))):
            exports.update(e.lineno for e in stmt.value.elts
                           if isinstance(e, ast.Constant) and e.value == old)
    return text, len(edits), sorted(mentions), sorted(existing), sorted(exports)


def propose(workspace, old, new, pattern="**/*.py"):
    """Return reviewable lexical replacements and evidence for one explicit edit.

    Search the whole matching file set, including files that have no direct
    call, as an import, assignment or definition may also need a change.
    """
    old, new = spelling(old), spelling(new)
    if old == new:
        raise Unsafe("the new identifier must differ from the old one")
    index = CallIndex(workspace, old, pattern).get()
    changes, counts, strings, existing, exports = {}, {}, {}, {}, {}
    for key, expected in sorted(index["proof"].items()):
        if not key.startswith("file:"):
            continue
        path = key[5:]
        data = workspace.files.read(path)
        if digest(data) != expected:
            raise Conflict("source changed during rename planning: " + path)
        text, count, mentions, targets, export_lines = replacement(data.decode(), old, new)
        if count:
            changes[path] = {"before": expected, "text": text}
            counts[path] = count
        if mentions:
            strings[path] = mentions
        if targets:
            existing[path] = targets
        if export_lines:
            exports[path] = export_lines
    with Store(workspace.files).locked() as db:
        state = db.load(workspace.session)
        if state is None:
            raise Conflict("rename session disappeared")
        Engine(workspace.files, state).guard(index["tokens"])
    return dict(old=old, new=new, pattern=pattern, counts=counts, changes=changes,
                tokens=index["tokens"], work=index["work"], string_mentions=strings,
                existing_target=existing, exports=exports)
