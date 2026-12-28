"""Test-only bridge from the sealed HTTP worker to the coordinator API."""
from pathlib import Path
import sys

from affiliate_radar import sync
from affiliate_radar.model import canonical


def main():
    _, flag, db, command, *args = sys.argv
    assert (flag, command) == ("--db", "sync")
    if args == ["--status"]:
        result = sync.status(Path(db))
    else:
        assert not args or (len(args) == 2 and args[0] == "--source")
        result = sync.synchronize(Path(db), args[1] if args else None)
    if result.report is not None:
        print(canonical(result.report))
    if result.error:
        print(result.error, file=sys.stderr)
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
