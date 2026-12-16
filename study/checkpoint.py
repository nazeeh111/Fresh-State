"""Read-only progress and integrity check. Never start a worker from here."""
from .choice import ROOT, MODELS, records, key, Router
from .design import verify, pool
from .integrity import expected_cells, episode_ok
import json


def check():
    design = verify()
    tasks = pool(json.loads((ROOT / "study/sources.json").read_text()))[:design["clusters"]]
    permitted = expected_cells(tasks)
    directory = ROOT / "evidence/test"
    for model in MODELS:
        router = Router(model, directory, replay=True, freeze=key(design))
        done = set()
        for row in records(directory / (model + ".episodes.jsonl")):
            uid = episode_ok(row, key(design), router)
            if uid not in permitted or uid in done:
                raise ValueError("unexpected or repeated episode")
            done.add(uid)
        print(model, len(done), "of",len(permitted), "episodes,", len(router.cache), "inferences")
    for name in ("granularity", "components"):
        print(name, len(list(records(ROOT / "evidence" / (name + ".jsonl")))), "blocks")


if __name__ == "__main__":
    check()
