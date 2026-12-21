"""Reproduce the legacy CLI smoke check; does not generate monitoring expectations."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    with tempfile.TemporaryDirectory(prefix="radar-step26-") as directory:
        command = [sys.executable, "-c",
                   "from affiliate_radar.cli import main; raise SystemExit(main())",
                   "--db", str(Path(directory) / "sample.sqlite3"), "import"]
        for replay in (False, True):
            for period in (1, 2, 3):
                sample = Path(__file__).parent / "data" / "monitoring" / f"period-{period}.json"
                result = subprocess.run(command + [str(sample)], capture_output=True, text=True, check=True)
                expected = {"input": 1, "inserted": 0 if replay else 1,
                            "duplicates": 1 if replay else 0, "conflicts": 0}
                assert json.loads(result.stdout) == expected, result.stdout
    print("PASS: 3 standard files imported and replayed; legacy responses exact; temporary DB removed")


if __name__ == "__main__":
    main()
