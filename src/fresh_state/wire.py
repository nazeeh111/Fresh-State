"""Encode the supported Python value types without coercing dictionary keys."""
import math


def public(value):
    if type(value) is tuple:
        return {"$python": "tuple", "items": [public(v) for v in value]}
    if type(value) is list:
        return [public(v) for v in value]
    if type(value) is dict:
        if "$python" in value or any(type(k) is not str for k in value):
            return {"$python": "dict",
                    "items": [[public(k), public(v)] for k, v in value.items()]}
        return {k: public(v) for k, v in value.items()}
    if type(value) is float and not math.isfinite(value):
        return {"$python": "float", "value": str(value)}
    return value


def response(op, result):
    """Keep callback summaries small even when the graph has many observed files."""
    if op == "compact":
        bindings = []
        for node in result["bindings"]:
            summary = {k: node[k] for k in ("name", "kind", "rev", "status")}
            summary.update(inputs=len(node["inputs"]), dependencies=len(node["edges"]),
                           reasons=node["reasons"][:3], reason_count=len(node["reasons"]))
            bindings.append(summary)
        result = dict(result, bindings=bindings)
    return public(result)
