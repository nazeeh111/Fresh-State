"""The lexical editing tool, also used for same-action counterfactuals."""
import io
import tokenize


def patch(source, old, new, literal):
    if literal:
        return source.replace(old, new)
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    return tokenize.untokenize(t._replace(string=new) if t.type == tokenize.NAME and
                              t.string == old else t for t in tokens)
