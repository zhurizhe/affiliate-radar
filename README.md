# AffiliateRadar

**Collect and filter affiliate programs. Explore opportunities. Monitor changes in program terms.**

English · [简体中文](README.zh-CN.md)

AffiliateRadar is an open-source, local-first research tool. You choose which programs to follow, which terms to compare and what changes matter to you. It runs from the source tree with Python 3.11+ and SQLite; no account, key, LLM or paid service is needed for local commands.

## Quick start (from a clean checkout)

Tested with CPython 3.11.13 / SQLite 3.54.1 on macOS 27.3 arm64, and with CPython 3.12.3 / SQLite 3.45.1 on Ubuntu 24.04 x86_64 (Linux, WSL2). Use the absolute path of your own Python 3.11+ in the timer examples (`command -v python3`); it is not always `python3.11`.

```sh
python3 --version                      # must be 3.11 or newer
PYTHONPATH=src python3 -B -m affiliate_radar --help
PYTHONPATH=src python3 -B -m affiliate_radar --db research.sqlite3 sync --status
```

The second command lists the real commands. The third is read-only: with no database it reports `outcome: "NEVER"`, creates no file and contacts nothing. If you installed the package, `radar` is the same entry point and every command below can drop the `PYTHONPATH=src python3 -B -m affiliate_radar` prefix.

To keep the commands short:

```sh
alias radar='PYTHONPATH=src python3 -B -m affiliate_radar'
```

### First sync, status and offline research

`sync` contacts the enabled public directories. It is the only network action besides explicit `fetch`, `collect` and `check --online`. `RADAR_OFFLINE=1` blocks it.

```sh
radar --db research.sqlite3 sync
radar --db research.sqlite3 sync --status
radar --db research.sqlite3 search --percent-min 30 --status all
radar --db research.sqlite3 stats --by category
radar --db research.sqlite3 export-plans --percent-min 30 --status all --output shortlist.csv
```

- `sync` writes one JSON report to stdout and exits 0 only when every selected source succeeded. It prints no secrets and stores no raw responses.
- `sync --status` is always local and exits 0, even after a failed run. It shows each source's last attempt, last success, staleness (`>= 86400` seconds), failure stage and whether it is enabled.
- Default selection is Klibon, then OpenAffiliate; **both are enabled**. OpenAffiliate's grant covers read, local retention and local research only (no redistribution): its About page says the data can be used in your own product (attribution appreciated, not required) and its README states MIT. This project ships code and synthetic examples only; real data is fetched by each user into their own local database. Each observation records license `MIT` and attribution `OpenAffiliate https://openaffiliate.dev`.
- A default `sync` exits 0 only when both selected sources succeed.
- Observed on 2026-12-28 UTC (one day's values, not a guarantee): Klibon returned 68 programs in one page of 48,183 bytes; OpenAffiliate returned 1,684 programs in one page of 4,525,560 bytes; each 1 request, 0 detail requests, `FRESH`; inserted 68 and 1,684, duplicates 0. Counts change over time.
- `search` defaults to `match` only. `--status all` also lists `review` (missing or conditional evidence) and `exclude`. Exports never overwrite an existing file.

### Look again, history and signals

```sh
radar --db research.sqlite3 sync
radar --db research.sqlite3 history --id klibon:activitysmith
radar --db research.sqlite3 events --id klibon:activitysmith
radar --db research.sqlite3 signals --event field_changed
radar --db research.sqlite3 signals --field commission --direction up --minimum 20 --unit percentage_point
RADAR_OFFLINE=1 radar --db research.sqlite3 search --percent-min 30
```

The first observation sets a local baseline. Start with `signals --event field_changed` to see which fields changed, including changes to duration or conditions alone. Use `--field quote` for quote text changes that normalized fields do not explain; these have no direction or numeric difference. Then filter by numeric difference if needed. Add `--status incomparable` to the numeric query to see why a comparison was unavailable. A missing listing appears in `absent_ids` and stays in the local database.

The tool shows recorded values and sources. You decide how the terms affect you. A multi-rate offer or a rate text that does not confirm a single value stays conditional and pending review; quote-only edits are listed as `quote` text changes. Use `history --id ID` to compare the wording across observations.

Saved rules run separately from sync:

```sh
radar --db research.sqlite3 rule-save --name watch --revision 1 --input examples/watch.json --output rule-watch-1.json
radar --db research.sqlite3 check --rule rule-watch-1.json --state watch-state.json --output check-1.json --input examples/period-1.json
```

### Offline synthetic walkthrough

`examples/` holds synthetic records (fictional merchants, `example.org`) that never touch the network:

```sh
radar --db demo.sqlite3 import examples/demo.csv
radar --db demo.sqlite3 search --tag backup
radar --db demo.sqlite3 compare demo:B demo:A
radar --db monitor.sqlite3 import examples/period-1.json
radar --db monitor.sqlite3 import examples/period-2.json
radar --db monitor.sqlite3 import examples/period-3.json
radar --db monitor.sqlite3 signals --field commission --direction up --minimum 10 --unit percentage_point
```

The full synthetic walkthrough, with expected outputs, is in the [quickstart](docs/quickstart.md).

### Daily local sync

**Offline use** · `examples/sync-daily.sh` inherits `RADAR_OFFLINE` from its caller. Set `RADAR_OFFLINE=1` in the timer environment or on the command line to make the scripted sync exit 2 with zero requests and no database; leave it unset for normal scheduled sync.

`examples/sync-daily.sh` is a single-shot foreground wrapper around the same `sync` command. It keeps one log per run (start/end UTC, JSON report, diagnostics, original exit code), never overwrites an earlier log and never installs a timer. All paths must be absolute:

```sh
RADAR_PYTHON=/opt/homebrew/bin/python3.11 \
RADAR_SRC=/ABSOLUTE/PATH/affiliate-radar/src \
RADAR_DB=/ABSOLUTE/PATH/radar-data/radar.sqlite3 \
RADAR_LOG_DIR=/ABSOLUTE/PATH/radar-data/logs \
/ABSOLUTE/PATH/affiliate-radar/examples/sync-daily.sh
```

- `examples/affiliate-radar-sync.cron` is a crontab line for Linux (daily 07:30).
- `examples/com.affiliateradar.daily-sync.plist` is a user LaunchAgent for macOS (daily 07:30). Fill in the absolute paths, validate with `plutil -lint`, then load it yourself with `launchctl bootstrap gui/$(id -u) <path>` if you want it (unload with `launchctl bootout`).
- Two syncs against the same database never overlap: the later one exits 3, writes `sync: sync_busy` to its own log and sends zero requests.
- Sync and saved-rule checks are two separate actions. `examples/check-cron.sh` still runs `check` on its own timer and is unchanged.

**Row-level identity quarantine (online `sync` only).** After a complete, validated directory response, conflicting identities are quarantined with old/new evidence; good records and quarantine commit atomically. `PARTIAL` still exits 3; `last_attempt.rejected_count/rejected` explain the gap, and `last_success` stays the prior complete directory. No false removal or closure is inferred. An all-rejected directory retains rejection evidence but is `FAILED`. Other validation or storage failures still roll back the source. Standard imports remain strict. Back up the database before upgrading: older binaries cannot read newer partial receipts.

### Backup, restore and troubleshooting

- Stop sync before copying; then copy the single `research.sqlite3` file (no `-wal`/`-shm` sidecars are left after a run). Restore by copying it back. Sync state lives inside the same database.
- `radar --db old.sqlite3 upgrade --backup old.backup.sqlite3` backs up an older database before upgrading it in place.
- Exit codes: 0 success; 2 bad arguments, offline, disabled source or missing input; 3 storage, network, validation or lock failure. Diagnostics go to stderr as safe identifiers only.
- `sync: offline` means `RADAR_OFFLINE=1` is set. `sync: sync_busy` means another sync holds the database lock. `sync: retain_unknown` means the source is not enabled. `sync: failed` or `sync: partial` with exit 3: read the JSON report's `failure.stage` and `failure.code`, then run `sync --status` to see the last good success.
- A failed run never replaces the last success, and a stale marker appears once the last success is 24 hours old.

## Scope and status

- **Local candidate 0.2.0rc1, unreleased.** Source uses [Schema 4](docs/schema-4.md) and revision rule 7. v0.4 is a work-plan version; the package version is unchanged.
- Supported: macOS and Linux with Python 3.11+, local SQLite, POSIX shell for the timer examples. No native Windows promise, no background service, no cursor-based incremental sync, no cloud sync.
- Dual-source real-data acceptance (AC-69) was run on 2026-12-28 UTC against both live directories on an independent new database: default dual, each single source, repeat dual, status, search, compare and export all exited 0 with matching per-source counts. See the [permission ledger](docs/phase-0/sources.md) and the [development journal](docs/dev-journal-v0.4.md).
- Design and evidence: [requirements](docs/requirements.md), [product flow](docs/product.md), [sync contract](docs/contract.md), [test plan](docs/test-plan.md), [test cases](docs/test-cases.md), [v0.4 handoff (step 64)](docs/handoff-v0.4-step64.md).

The tool is not a shared production affiliate database, paid feed or personal portfolio. It does not enroll you in programs, generate sales, post promotions or manage payouts. Public accessibility is not permission to scrape or redistribute; check [source notices](docs/notices.md) before enabling a source.

## Contributing and license

Feedback and reproducible research on source availability, normalization and data quality are welcome through GitHub Issues. Do not submit secrets, credentials or restricted data.

AffiliateRadar software and its synthetic examples are under the [MIT License](LICENSE). Third-party data and dependencies keep their own terms; see [source and dependency notices](docs/notices.md).
