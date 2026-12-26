"""AC-42 to AC-48. Synthetic inputs only. No application or SQLite imports."""
from pathlib import Path

DATA = Path(__file__).parent / "data" / "monitoring"
T1, T2, T3 = (f"2026-01-{day}T00:00:00Z" for day in (10, 11, 12))
N2 = "2026-01-11T00:00:00.000000Z"
UP = ("--field", "commission", "--direction", "up", "--minimum", "10", "--unit", "percentage_point")
EMPTY = dict(source="demo", source_id="A", merchant="Pine", source_url="https://example.org/A",
             event="sale", recurring=False, category="backup", observed_at=T2, commission=None)
FIRST = dict(EMPTY, observed_at=T1, commission={"mode": "percent", "amount": 20})
LATER = dict(EMPTY, observed_at=T3, commission={"mode": "percent", "amount": 40})
RATE = dict(EMPTY, source_url="https://example.org/detail", commission={"mode": "percent", "amount": 30})
CLOSED = dict(EMPTY, program_status="CLOSED", status_evidence={
    "observed_at": T2, "url": "https://example.org/notice", "quote": "The program is closed."})
ACTIVE = dict(EMPTY, program_status="ACTIVE", status_evidence={
    "observed_at": T2, "url": "https://example.org/notice", "quote": "The program is active."})


def batch(name, **fields):
    item = dict(source="demo", scope={"catalog": "all"}, scope_revision=1, started_at=T2,
                completed_at=T2, outcome="SUCCESS", batch_id=name)
    if fields:
        item["field_coverage"] = fields
        for kind in fields:
            item[kind + "_coverage"] = {"ids": ["A"], "complete": True}
    return item


def pair(reverse=False):
    listing, detail = (RATE, EMPTY) if reverse else (EMPTY, RATE)
    return [dict(listing, observation_kind="list"), dict(detail, observation_kind="detail")]


def shared():
    return [(pair(), batch("X", list=["category"], detail=["commission", "event", "recurring"])),
            ([dict(EMPTY, observation_kind="detail")], batch("Y", detail=["category"]))]


def twins(reverse=False):
    return [(pair(), batch("P0", list=["category"], detail=["category"])),
            (pair(True), batch("P1", list=["category"], detail=["category"])),
            (pair(reverse), batch("X", list=["category"], detail=["commission", "event", "recurring"]))]


def merchant(include):
    fields = ["category", "commission", "program_status"] + (["merchant"] if include else [])
    return [([dict(EMPTY, observation_kind="list")], batch("A", list=["category"])),
            ([dict(CLOSED, observation_kind="list")], batch("B", list=fields))]


def spanning_batch(extra_detail=False):
    """X has details at T3. At T2 only the second history has an X detail."""
    detail = dict(RATE, observation_kind="detail")
    rows = [dict(record, observation_kind="list") for record in (EMPTY, RATE)]
    rows.append(dict(LATER, observation_kind="detail"))
    if extra_detail:
        rows.append(detail)
    meta = batch("X", list=["category"], detail=["commission", "event", "recurring"])
    return [([FIRST], None), ([detail], batch("Y", detail=["category"])),
            (rows, dict(meta, completed_at=T3))]


def inputs():
    """Each key identifies a separate database made by the frozen schema-3 writer."""
    return {
        "full": [([CLOSED], batch("D"))],
        "merchant": [([FIRST], None), *merchant(True)],
        "shared": [([FIRST], None), *shared()],
        "twins-a": [([FIRST], None), *twins()],
        "twins-b": [([FIRST], None), *twins(True)],
        "span-a": spanning_batch(False),
        "span-b": spanning_batch(True),
    }
