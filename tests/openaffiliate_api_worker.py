"""Invoke the adapter inside the existing sealed v0.4 worker."""
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
import sys
from unittest.mock import patch
from urllib.request import HTTPSHandler

from affiliate_radar import openaffiliate_api as api
from affiliate_radar import sources


def invalid_utf8(db):
    original = HTTPSHandler.https_open

    def malformed(handler, request):
        response = original(handler, request)
        read = response.read
        response.read = lambda size: b"\xff" + read(size)[1:]
        return response

    with patch.object(HTTPSHandler, "https_open", malformed):
        return api.collect(db)


def main():
    _, flag, path, command = sys.argv
    if flag != "--db":
        raise ValueError("expected --db")
    db = Path(path)
    try:
        if command == "replay":
            directory = api.acquire()
            first = api.persist(db, directory)
            replay = api.persist(db, directory)
            report = dict(directory.evidence, batch=directory.batch, first=first, replay=replay)
        elif command == "collect":
            report = api.collect(db)
        elif command == "invalid_utf8":
            report = invalid_utf8(db)
        elif command in ("revoke", "expired", "wrong_version", "wrong_source", "not_online", "missing_research"):
            grant = api.permission()
            change = {
                "expired": dict(expires=date(2026, 1, 9)),
                "wrong_version": dict(version="wrong"),
                "wrong_source": dict(source="openaffiliate"),
                "not_online": dict(online=False),
                "missing_research": dict(actions=frozenset({"read", "retain"})),
            }
            current = None if command == "revoke" else replace(grant, **change[command])
            with patch.object(sources, "LIVE_OPENAFFILIATE", current):
                report = api.collect(db)
        else:
            raise ValueError("unexpected operation")
    except sources.DirectoryFailure as error:
        print(json.dumps(dict(error.evidence, failure=error.failure)))
        raise SystemExit(3) from None
    print(json.dumps(report))


if __name__ == "__main__":
    main()
