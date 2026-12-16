"""Refuse incomplete blocks, checkpoint drift, false costs or unpaired comparisons."""
from .choice import MODELS, key, validate_seal
from .loop import BRANCHES, LIMIT, TEST_ARMS, TOKEN_LIMIT


def episode_ok(row, freeze_id, router):
    validate_seal(row, freeze_id)
    if row["model"] != router.model or len(row["calls"]) > LIMIT:
        raise ValueError("assignment mismatch")
    if row["tokens"] != sum(c["tokens"] for c in row["calls"]) or row["tokens"] > TOKEN_LIMIT:
        raise ValueError("invalid charges")
    for call in row["calls"]:
        actual = router.cache[call["id"]]
        labels = call["menu"]
        index = max(range(len(actual["logits"])), key=actual["logits"].__getitem__)
        if (call["action"] != labels[index] or actual["width"] != len(labels)
                or call["tokens"] != actual["input"] + 1 or call["ns"] != actual["ns"]):
            raise ValueError("invalid inference record")
    if freeze_id is not None:
        if row["retries"] != sum(not a["applied"] for a in row["attempts"][:-1]):
            raise ValueError("retry accounting")
        if row["harmful"] and (not row["reused"] or row["outcome"]["success"]):
            raise ValueError("impossible harmful event")
        if row["outcome"]["success"] != (row["outcome"]["tree"] == row["outcome"]["reference"]
                                          and row["outcome"]["syntax"]):
            raise ValueError("grade disagrees with reference digest")
    return row["task"], row["branch"], row["arm"]


def expected_cells(tasks):
    return {(t["key"], b, a) for t in tasks for a in TEST_ARMS for b in BRANCHES}


def complete(rows, tasks):
    for m in MODELS:
        part = [r for r in rows if r["model"] == m]
        expected = expected_cells(tasks)
        if (len(part) != len(expected) or
                {(r["task"], r["branch"], r["arm"]) for r in part} != expected):
            raise ValueError("incomplete, duplicate or foreign assignment")
    if len(rows) != len(MODELS) * len(expected_cells(tasks)):
        raise ValueError("unknown model")
    signatures = {}
    references = {}
    for r in rows:
        uid = r["task"], r["branch"] == "live"
        if signatures.setdefault(uid, r["prefix"]) != r["prefix"]:
            raise ValueError("prefix mismatch")
        ref = r["outcome"]["reference"]
        if references.setdefault((r["task"], r["branch"]), ref) != ref:
            raise ValueError("inconsistent independent recomputation")
