"""Run the Klibon adapter inside the existing network-isolated test worker."""
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
import sqlite3
import sys
import time
from unittest.mock import patch
from urllib.request import HTTPSHandler

from affiliate_radar import klibon_sync as api
from affiliate_radar import sources, store


def main():
    _, flag, path, command = sys.argv
    if flag != "--db":
        raise ValueError("expected --db")
    db = Path(path)
    written = []
    try:
        if command == "collect":
            report = api.collect(db)
        elif command == "replay":
            directory = api.acquire(attempt_id="synthetic-attempt", batch_id="synthetic-batch")
            first = api.persist(db, directory)
            replay = api.persist(db, directory)
            report = dict(directory.evidence, batch=directory.batch, first=first, replay=replay)
        elif command == "revoke_before_persist":
            directory = api.acquire()
            with patch.object(sources, "LIVE", None):
                api.persist(db, directory)
            raise AssertionError("database accepted a revoked grant")
        elif command == "revoke_after_body":
            original = HTTPSHandler.https_open

            def open_and_revoke_after_read(handler, request):
                response = original(handler, request)
                read = response.read

                def revoke_after_read(size):
                    payload = read(size)
                    sources.LIVE = None
                    return payload

                response.read = revoke_after_read
                return response

            with patch.object(HTTPSHandler, "https_open", open_and_revoke_after_read):
                report = api.collect(db)
        elif command == "revoke_during_wait":
            sleep = time.sleep

            def revoke_while_waiting(seconds):
                sleep(seconds)
                sources.LIVE = None

            with patch.object(time, "sleep", revoke_while_waiting):
                report = api.collect(db)
        elif command in ("revoke_after_write", "storage_failure"):
            add = store.add

            def add_then_fail(connection, row):
                inserted = add(connection, row)
                written.append(inserted)
                if command == "storage_failure":
                    raise sqlite3.OperationalError("synthetic transaction interruption")
                sources.LIVE = None
                return inserted

            with patch.object(store, "add", add_then_fail):
                report = api.collect(db)
        else:
            grant = sources.LIVE
            changes = {
                "expired": dict(expires=date(2026, 1, 9)),
                "wrong_version": dict(version="wrong"),
                "wrong_source": dict(source="openaffiliate"),
                "wrong_license": dict(license="SYNTHETIC"),
                "not_online": dict(online=False),
                "missing_research": dict(actions=frozenset({"read", "retain"})),
            }
            current = None if command == "revoke" else replace(grant, **changes[command])
            with patch.object(sources, "LIVE", current):
                report = api.collect(db)
    except sources.DirectoryFailure as error:
        print(json.dumps(dict(error.evidence, failure=error.failure, written=written)))
        raise SystemExit(3) from None
    print(json.dumps(report))


if __name__ == "__main__":
    main()
