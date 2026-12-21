"""Create a new review file only after every row is successfully serialized."""
import csv
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from .model import Invalid, canonical
from .reports import membership

COLUMNS = ("id", "merchant", "conditions", "status", "selection", "reasons", "by",
           "groups", "group_state", "conflicts", "warnings", "versions")
NUMERIC_CELL = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?\Z")


def export_rows(selection, by):
    for plan in selection["rows"]:
        version = plan["versions"][0]
        labels, state = membership(plan, by)
        terms = version["conditions"].get("value", "") if "conditions" not in plan["conflicts"] else ""
        yield dict(id=plan["id"], merchant=version["merchant"], conditions=terms, status=plan["status"],
                   selection={"rules": selection["rules"], "status": selection["status"]},
                   reasons=plan["reasons"], by=by, groups=labels, group_state=state,
                   conflicts=plan["conflicts"], warnings=plan["warnings"], versions=plan["versions"])


def cell(value):
    if not isinstance(value, str):
        return canonical(value)
    if value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def table_cell(value):
    """Readable-table cells: keep plain numbers numeric, guard formula prefixes."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if not isinstance(value, str):
        return canonical(value)
    if NUMERIC_CELL.fullmatch(value):
        return value
    if value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def serialize(stream, rows, fmt):
    if fmt == "json":
        json.dump(rows, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
    else:
        writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow([cell(row[k]) for k in COLUMNS])


def write_new(path, fmt, selection, by):
    rows = list(export_rows(selection, by))
    tmp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent,
                                delete=False) as stream:
            tmp = Path(stream.name)
            serialize(stream, rows, fmt)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(tmp, path)
    except FileExistsError:
        raise Invalid("output already exists") from None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return {"written": len(rows), "format": fmt, "counts": selection["counts"]}


def write_table(path, columns, rows):
    """Publish a flat CSV table once, never overwriting an existing path."""
    tmp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent,
                                delete=False) as stream:
            tmp = Path(stream.name)
            writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
            writer.writerow(columns)
            for row in rows:
                writer.writerow([table_cell(row[column]) for column in columns])
            stream.flush()
            os.fsync(stream.fileno())
        os.link(tmp, path)
    except FileExistsError:
        raise Invalid("output already exists") from None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return len(rows)
