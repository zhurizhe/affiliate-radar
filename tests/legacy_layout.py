"""Synthetic downgrade of temporary test databases. Real v3 captures live in data/monitoring."""
import sqlite3


def legacy_layout(conn, *, ownership="none", version=3):
    """Strip every v4 fact before simulating an older writer. Retain raw observations and logs."""
    if ownership not in ("none", "single", "multi") or version not in (2, 3):
        raise ValueError("unsupported fixture layout")
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    rows = []
    if ownership != "none" and tables.intersection({"observation_occurrences", "evidence_batches"}):
        table = "observation_occurrences" if "observation_occurrences" in tables else "evidence_batches"
        rows = conn.execute(f"""SELECT id,observed_at,body,evidence,batch_id FROM {table}
            WHERE batch_id IS NOT NULL ORDER BY batch_id""").fetchall()
    for table in ("observation_occurrences", "evidence_batches", "attribution_reviews", "schema_meta"):
        conn.execute(f"DROP TABLE IF EXISTS {table}")
    if ownership != "none":
        tail = ",batch_id" if ownership == "multi" else ""
        conn.execute(f"""CREATE TABLE evidence_batches(
            id TEXT, observed_at TEXT, body TEXT, evidence TEXT, batch_id TEXT,
            PRIMARY KEY(id,observed_at,body,evidence{tail}),
            FOREIGN KEY(id,observed_at,body,evidence) REFERENCES observation_evidence(id,observed_at,body,evidence),
            FOREIGN KEY(batch_id) REFERENCES collection_batches(batch_id)) WITHOUT ROWID""")
        conn.executemany("INSERT OR IGNORE INTO evidence_batches VALUES (?,?,?,?,?)", rows)
    if version == 2:
        conn.execute("DROP TABLE signal_revisions")
    conn.execute(f"PRAGMA user_version={version}")


def drop_legacy_sidecars(path):
    with sqlite3.connect(path) as conn:
        legacy_layout(conn)
