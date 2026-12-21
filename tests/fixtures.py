"""Synthetic acceptance inputs, independent of product code."""
import csv
import json
from pathlib import Path


def demo():
    rows = []
    for key, name, channel, market, rate, months, days, tags in [
        ("A", "Pine", "N1", "US", 20, 12, 30, ["backup", "storage"]),
        ("B", "Pine", "N2", "US", 15, 0, 60, ["backup"]),
        ("C", "Pine", "N1", "GB", 20, 6, 30, ["storage"]),
        ("D", "Oak", "N1", "US", 0, 0, None, None),
        ("E", "Elm", "N1", "US", 10, 0, 0, ["backup", "backup"]),
    ]:
        rows.append(dict(
            source="demo", source_id=key, merchant=name, source_url="https://example.org/" + key,
            observed_at="2026-01-10T00:00:00Z", category="backup", tags=tags,
            promotion=["content"], event="sale", payout={"amount": 50, "currency": "USD"},
            channel=channel, market=market, cookie_days=days, recurring=bool(months),
            commission=({"mode": "fixed", "amount": rate, "currency": "USD"} if key == "B"
                        else {"mode": "percent", "amount": rate}),
            duration=f"first {months} months" if months else None,
            conditions="first order" if key == "B" else None,
            signup_url="https://example.org/apply/A" if key == "A" else None,
            restrictions=["No branded keyword bidding"] if key == "A" else None,
        ))
    return rows


def variants():
    yield "reverse", list(reversed([dict(demo()[0], observed_at="2026-01-10T08:00:00+08:00"), *demo()[1:]]))
    for field, value in [
        ("observed_at", "2026-02-30T00:00:00Z"), ("source", ""),
        ("commission", {"mode": "fixed", "amount": 15}), ("cookie_days", -1),
        ("source_id", None),
    ]:
        rows = demo()
        rows[2][field] = value
        yield "bad_" + field, rows
    rows = demo()
    rows[0].update(market=None, channel=None)
    rows[1]["promotion"] = None
    yield "unknown", rows
    rows = demo()
    rows[1]["cookie_days"] = {"state": "NA"}
    rows[2]["cookie_days"] = {"state": "ESTIMATED", "value": 30}
    yield "states", rows


def write(path, rows):
    if path.suffix == ".json":
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        with path.open("w", encoding="utf-8", newline="") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(rows[0])
            for row in rows:
                writer.writerow([row[k] if i < 5 else json.dumps(row[k], ensure_ascii=False)
                                 for i, k in enumerate(rows[0])])


if __name__ == "__main__":
    for ext in ("csv", "json"):
        write(Path("examples/demo." + ext), demo())
