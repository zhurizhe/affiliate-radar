"""Check both implementations on non-study queries before the timed trial."""
import csv
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import arm
import baseline


def check(raw_path, root, module):
    with raw_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    ids = {r["src"] + ":" + r["slug"] for r in rows}
    assert len(ids) == len(rows) == 415
    cache = root / module.__name__
    module.prepare(raw_path, cache)
    selection = module.run(cache, {"id": "smoke", "category": " Design ", "cookie_min": 45})
    assert len(selection) == len(ids) and set(dict(selection)) == ids
    counts = Counter(s for _, s in selection)
    assert counts == {"match": 4, "review": 6, "exclude": 405}
    assert module.run(cache, {"id": "repeat", "category": "design", "cookie_min": 45}) == selection
    print(module.__name__, counts)
    return dict(selection)


if __name__ == "__main__":
    with TemporaryDirectory() as work:
        source = Path(sys.argv[1])
        assert check(source, Path(work), arm) == check(source, Path(work), baseline)
