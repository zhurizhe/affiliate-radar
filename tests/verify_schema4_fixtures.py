"""Optional provenance check. Requires local a8eb017. Normal unittest runs only use frozen SQL."""
from contextlib import closing
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from tests.schema4_cases import DATA, inputs

ROOT = Path(__file__).resolve().parents[1]
OLD = "a8eb01712d175f80a72c7985c743263d13fc7c6c"


def logical_rows(conn):
    """Exclude only the old writer's wall clock. Keep full events, IDs, statuses and sequences."""
    result = {}
    for table, in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
        columns = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")
                   if (table, r[1]) != ("signal_revisions", "recorded_at")]
        result[table] = sorted(conn.execute(f"SELECT {','.join(columns)} FROM {table}"))
    return result


def capture(work):
    archive = subprocess.check_output(["git", "archive", "--format=zip", OLD, "src"], cwd=ROOT)
    with ZipFile(io.BytesIO(archive)) as files:
        files.extractall(work)
    env = dict(os.environ, RADAR_OFFLINE="1", PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(work / "src"))
    for name, groups in inputs().items():
        db = work / (name + ".db")
        for rows, batch in groups:
            (work / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
            (work / "batch.json").write_text(json.dumps(batch), encoding="utf-8")
            args = ["--batch", "batch.json"] if batch else []
            subprocess.run([sys.executable, "-B", "-c", "from affiliate_radar.cli import main; raise SystemExit(main())",
                            "--db", db.name, "import", "rows.json", *args],
                           cwd=work, env=env, check=True, stdout=subprocess.DEVNULL)
        with closing(sqlite3.connect(db)) as conn:
            if conn.execute("PRAGMA user_version").fetchone() != (3,):
                raise ValueError(name)
            yield name, conn


def verify():
    with TemporaryDirectory() as directory:
        for name, actual in capture(Path(directory)):
            prefix = "twins" if name.startswith("twins-") else name
            with closing(sqlite3.connect(":memory:")) as frozen:
                frozen.executescript((DATA / f"schema4-{prefix}-v3.sql").read_text(encoding="utf-8"))
                expected = logical_rows(frozen)
                if (frozen.execute("PRAGMA user_version").fetchone() != (3,) or len(expected) != 7
                        or logical_rows(actual) != expected or frozen.execute("PRAGMA foreign_key_check").fetchall()):
                    raise AssertionError(name)
                print(f"{name} matches {prefix} across all seven tables")


if __name__ == "__main__":
    verify()
