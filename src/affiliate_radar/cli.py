"""The CLI owns diagnostics. Never echo untrusted arguments."""
import argparse
from pathlib import Path
import sqlite3
import sys
from .files import decode, read_file
from .model import FIELDS, Invalid, canonical
from .store import history, save, timeline, upgrade
from .query import add_filters, by_id, compare, filters, select
from .sources import Unavailable
from .checks import CheckFailure
from .browse import DRILL_METRICS, SORT_METRICS
from . import export, klibon, openaffiliate, reports


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_abbrev=False, **kwargs)

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: invalid arguments (see --help)\n")


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error("repeated option")
        setattr(namespace, self.dest, self.const if self.nargs == 0 else values)


def arguments():
    parser = Parser(prog="radar", description="Research affiliate program terms locally")
    parser.add_argument("--db", type=Path, default=Path("radar.sqlite3"), help="local SQLite file")
    commands = parser.add_subparsers(dest="command", required=True)
    load = commands.add_parser("import", help="import a CSV or JSON file")
    load.add_argument("path", type=Path)
    load.add_argument("--source", choices=["klibon", "openaffiliate"])
    load.add_argument("--version", help="required historical OpenAffiliate commit")
    load.add_argument("--batch", type=Path, help="optional successful collection batch metadata JSON")
    past = commands.add_parser("history", help="read all historical versions and monitoring evidence")
    past.add_argument("--id", dest="ids", action="append", help="source:id; repeat for multiple plans")
    past.add_argument("--start", help="inclusive UTC ISO timestamp")
    past.add_argument("--end", help="exclusive UTC ISO timestamp")
    signal_query = commands.add_parser("signals", help="query observed events with user-defined rules")
    for flag, dest in (("source", "sources"), ("id", "ids"), ("category", "categories"),
                       ("tag", "tags"), ("event", "event_types"), ("field", "fields")):
        signal_query.add_argument("--" + flag, dest=dest, action="append", help="repeat to allow several values")
    signal_query.add_argument("--start", help="inclusive UTC ISO timestamp of the later observation")
    signal_query.add_argument("--end", help="exclusive UTC ISO timestamp of the later observation")
    signal_query.add_argument("--direction", choices=["up", "down", "flat"], help="required with --minimum")
    signal_query.add_argument("--minimum", help="inclusive absolute difference; requires direction and unit")
    signal_query.add_argument("--unit", help="percentage_point, day, or uppercase currency code")
    signal_query.add_argument("--status", choices=["match", "no_match", "incomparable", "scope_review", "all"], default="match",
                              help="display filter; counts cover all evaluated events")
    event_query = commands.add_parser("events", help="read observed changes and immutable revisions")
    event_query.add_argument("--id", dest="ids", action="append", help="source:id; repeat for multiple plans")
    event_query.add_argument("--start", help="inclusive UTC ISO timestamp of the later observation")
    event_query.add_argument("--end", help="exclusive UTC ISO timestamp of the later observation")
    event_query.add_argument("--revisions", action="store_true", help="include superseded and retracted revisions")
    event_query.add_argument("--since-seq", type=int, help="only revisions recorded after this position")
    migration = commands.add_parser("upgrade", help="upgrade an existing database with a new backup file")
    migration.add_argument("--backup", type=Path, required=True, help="new backup path; never overwrites")
    fetch = commands.add_parser("fetch", help="fetch a listed Klibon program online")
    fetch.add_argument("source", choices=["klibon"])
    fetch.add_argument("--slug", required=True)
    collection = commands.add_parser("collect", help="collect Klibon directory and selected details online")
    collection.add_argument("source", choices=["klibon"])
    collection.add_argument("--directory", action="store_true", help="fetch the paged public directory")
    collection.add_argument("--slug", action="append", default=[], help="fetch this program detail; repeat as needed")
    collection.add_argument("--page-size", type=int, default=100, help="directory page size, 1-100")
    collection.add_argument("--scope-revision", type=int, default=1, help="positive integer recorded for this scope")
    sync = commands.add_parser("sync", help="synchronize enabled affiliate directories online")
    mode = sync.add_mutually_exclusive_group()
    mode.add_argument("--source", choices=("klibon", "openaffiliate"), action=Once,
                      help="synchronize only this enabled directory")
    mode.add_argument("--status", action=Once, nargs=0, const=True,
                      help="read the last synchronization status locally without contacting sources")
    rule_save = commands.add_parser("rule-save", help="save a new immutable local rule revision")
    rule_save.add_argument("--name", required=True, help="rule name used in the state key")
    rule_save.add_argument("--revision", type=int, required=True, help="positive revision number")
    rule_save.add_argument("--input", type=Path, required=True, help="JSON rules and collection specification")
    rule_save.add_argument("--output", type=Path, required=True, help="new rule file; never overwrites")
    check = commands.add_parser("check", help="run one check and publish a new local JSON report")
    check.add_argument("--rule", type=Path, required=True, help="saved rule JSON from rule-save")
    check.add_argument("--state", type=Path, required=True, help="local check state file")
    check.add_argument("--output", type=Path, required=True, help="new report JSON; never overwrites")
    check.add_argument("--input", type=Path, help="standard snapshot for a file rule")
    check.add_argument("--batch", type=Path, help="optional batch metadata for a file rule")
    check.add_argument("--online", action="store_true", help="explicitly enable the saved Klibon collection")
    add_filters(commands.add_parser("search", help="filter local observations"))
    comparison = commands.add_parser("compare", help="compare distinct source:id plans in order")
    comparison.add_argument("ids", nargs="+")
    stats = commands.add_parser("stats", help="count distinct plans and evidence coverage")
    add_filters(stats)
    stats.add_argument("--by", choices=["category", "commission"], default="category")
    group = commands.add_parser("group", help="group selected plans by a category or tag")
    add_filters(group)
    group.add_argument("--by", choices=["tag", "category"], required=True)
    group.add_argument("--key", help="show this group even if empty")
    explorer = commands.add_parser("browse", help="rank groups by objective metrics and drill into members and events")
    add_filters(explorer)
    explorer.add_argument("--by", choices=["tag", "category"], required=True)
    explorer.add_argument("--start", help="inclusive UTC ISO timestamp for event metrics")
    explorer.add_argument("--end", help="exclusive UTC ISO timestamp for event metrics")
    explorer.add_argument("--sort", choices=SORT_METRICS, help="summary sort metric; default plan_count")
    explorer.add_argument("--order", choices=["asc", "desc"], help="sort direction; default desc")
    explorer.add_argument("--field", choices=FIELDS, help="coverage field for --sort coverage or --metric coverage")
    explorer.add_argument("--key", help="include this group key even when empty")
    explorer.add_argument("--group", help="drill into this group")
    explorer.add_argument("--unassigned", action="store_true", help="drill into plans without a confirmed group label")
    explorer.add_argument("--metric", choices=DRILL_METRICS, help="drill into one metric; without --group/--unassigned uses the whole selection")
    output = commands.add_parser("export", help="write a new CSV or JSON research file")
    add_filters(output)
    output.add_argument("--ids", help="comma-separated IDs instead of filters")
    output.add_argument("--by", choices=["tag", "category"], default="tag")
    output.add_argument("--format", choices=["csv", "json"], required=True)
    output.add_argument("--output", type=Path, required=True)
    plan_table = commands.add_parser("export-plans", help="write a readable one-row-per-plan CSV table")
    add_filters(plan_table)
    plan_table.add_argument("--ids", help="comma-separated IDs instead of filters")
    plan_table.add_argument("--by", choices=["tag", "category"], default="tag")
    plan_table.add_argument("--group", help="only confirmed members of this group")
    plan_table.add_argument("--unassigned", action="store_true", help="plans without a confirmed group label")
    plan_table.add_argument("--pending", choices=["topic", "scope"], help="only review rows pending on topic or scope rules")
    plan_table.add_argument("--output", type=Path, required=True)
    signal_table = commands.add_parser("export-signals", help="write a readable one-row-per-event signal CSV table")
    for flag, dest in (("source", "sources"), ("id", "ids"), ("category", "categories"),
                       ("tag", "tags"), ("event", "event_types"), ("field", "fields")):
        signal_table.add_argument("--" + flag, dest=dest, action="append", help="repeat to allow several values")
    signal_table.add_argument("--start", help="inclusive UTC ISO timestamp of the later observation")
    signal_table.add_argument("--end", help="exclusive UTC ISO timestamp of the later observation")
    signal_table.add_argument("--direction", choices=["up", "down", "flat"], help="required with --minimum")
    signal_table.add_argument("--minimum", help="inclusive absolute difference; requires direction and unit")
    signal_table.add_argument("--unit", help="percentage_point, day, or uppercase currency code")
    signal_table.add_argument("--rule", type=Path, help="saved rule JSON from rule-save instead of inline rules")
    signal_table.add_argument("--status", choices=["match", "no_match", "incomparable", "scope_review", "all"], default="match",
                              help="display filter; counts cover all evaluated events")
    signal_table.add_argument("--output", type=Path, required=True, help="new CSV file; never overwrites")
    return parser.parse_args()


def execute(args):
    if args.command in ("rule-save", "check"):
        from . import checks
        if args.command == "rule-save":
            if args.output.resolve() in (args.db.resolve(), args.input.resolve()):
                raise Invalid("saved rule output conflicts with input or database")
            return checks.save_rule(args.output, args.name, args.revision, checks.read_json(args.input))
        return checks.check(args.db, args.rule, args.state, args.output,
                            input_path=args.input, batch_path=args.batch, online=args.online)
    if args.command == "signals":
        from .signals import query
        value = {name: getattr(args, name) or [] for name in ("sources", "ids", "categories", "tags", "event_types", "fields")}
        value.update({name: getattr(args, name) for name in ("start", "end", "direction", "minimum", "unit")})
        return query(args.db, value, status=args.status)
    if args.command == "events":
        from .events import query
        return query(args.db, ids=args.ids, start=args.start, end=args.end, revisions=args.revisions, since_seq=args.since_seq)
    if args.command == "browse":
        from .browse import drill, summary
        rules = filters(args)
        if args.metric is not None or args.group is not None or args.unassigned:
            if args.sort is not None or args.order is not None or args.key is not None:
                raise Invalid("--sort, --order and --key are for summary mode")
            if args.metric is None:
                raise Invalid("drill requires --metric")
            return drill(args.db, rules, args.by, status=args.status, start=args.start, end=args.end,
                         metric=args.metric, field=args.field, group=args.group, unassigned=args.unassigned)
        return summary(args.db, rules, args.by, status=args.status, start=args.start, end=args.end,
                       sort=args.sort, order=args.order, field=args.field, key=args.key)
    if args.command == "history":
        return timeline(args.db, ids=args.ids, start=args.start, end=args.end)
    if args.command == "upgrade":
        return upgrade(args.db, args.backup)
    if args.command == "compare":
        return compare(history(args.db, latest=True), args.ids)
    if args.command in ("export-plans", "export-signals"):
        from . import tables
        if args.output.resolve() == args.db.resolve():
            raise Invalid("output cannot be the database")
        if args.command == "export-plans":
            rules = filters(args)
            ids = None
            if args.ids is not None:
                if rules or args.status:
                    raise Invalid("--ids cannot be combined with filters")
                ids = args.ids.split(",")
            return tables.export_plans(args.db, args.output, rules=rules, status=args.status,
                                       by=args.by, ids=ids, group=args.group,
                                       unassigned=args.unassigned, pending=args.pending)
        if args.rule is not None:
            from . import checks
            inline = (args.sources or args.ids or args.categories or args.tags or args.event_types
                      or args.fields or args.start is not None or args.end is not None
                      or args.direction is not None or args.minimum is not None or args.unit is not None)
            if inline:
                raise Invalid("--rule cannot be combined with inline signal rules")
            if args.output.resolve() == args.rule.resolve():
                raise Invalid("output cannot be the rule file")
            rule = checks.load_rule(args.rule)
            rules, source, collection = rule["rules"], f"{rule['name']}:{rule['revision']}", rule["collection"]
        else:
            rules = {name: getattr(args, name) or [] for name in
                     ("sources", "ids", "categories", "tags", "event_types", "fields")}
            rules.update({name: getattr(args, name) for name in
                          ("start", "end", "direction", "minimum", "unit")})
            source, collection = "inline", None
        return tables.export_signals(args.db, args.output, rules, status=args.status,
                                     rule_source=source, collection=collection)
    if args.command in ("search", "stats", "group", "export"):
        rules = filters(args)
        plans = history(args.db, latest=True)
        if args.command == "export" and args.ids is not None:
            if rules or args.status:
                raise Invalid("--ids cannot be combined with filters")
            ids = sorted(args.ids.split(","))
            result = select(by_id(plans, ids), {})
            result["rules"] = {"ids": ids}
            for row in result["rows"]:
                row["reasons"].append({"rule": "id", "target": row["id"], "result": "match",
                                       "reason": "explicit ID"})
        else:
            result = select(plans, rules, args.status)
        if args.command == "export":
            if args.output.resolve() == args.db.resolve():
                raise Invalid("output cannot be the database")
            return export.write_new(args.output, args.format, result, args.by)
        if args.command == "group":
            if args.key is not None and not args.key.strip():
                raise Invalid("--key")
            return reports.group(result, args.by, args.key)
        if args.command == "stats":
            return reports.stats(result, args.by)
        return result
    if args.command == "fetch":
        return klibon.fetch(args.db, args.slug)
    if args.command == "collect":
        return klibon.collect(args.db, directory=args.directory, slugs=args.slug,
                              page_size=args.page_size, scope_revision=args.scope_revision)
    if args.command == "import":
        if args.batch is not None and args.source is not None:
            raise Invalid("--batch requires standard CSV or JSON")
        if args.source == "openaffiliate":
            return openaffiliate.load(args.db, args.path, args.version)
        if args.version is not None:
            raise Invalid("--version requires --source openaffiliate")
        if args.source == "klibon":
            return klibon.replay(args.db, args.path)
        rows = read_file(args.path)
        batch = None
        if args.batch is not None:
            try:
                batch = decode(args.batch.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError, RecursionError):
                raise Invalid("unreadable batch metadata") from None
        return save(args.db, rows, batch=batch)


def run_sync(args):
    from . import sync

    result = sync.status(args.db) if args.status else sync.synchronize(args.db, args.source)
    if result.report is not None:
        # Own the buffer so a failed write is handled here, with no retry at interpreter shutdown.
        with open(sys.stdout.fileno(), "wb", closefd=False) as stdout:
            stdout.write((canonical(result.report) + "\n").encode("utf-8"))
    if result.error is not None:
        print(f"sync: {result.error}", file=sys.stderr)
    elif result.exit_code:
        print(f"sync: {result.report['outcome'].lower()}", file=sys.stderr)
    return result.exit_code


def main():
    args = arguments()
    try:
        if args.command == "sync":
            return run_sync(args)
        result = execute(args)
        print(canonical(result))
    except (klibon.CollectionFailure, CheckFailure) as error:
        print(canonical(error.report))
        print(f"{args.command}: {error}", file=sys.stderr)
        return 3
    except Invalid as error:
        print(f"{args.command}: {error}", file=sys.stderr)
        return 2
    except Unavailable as error:
        print(f"{args.command}: {error}", file=sys.stderr)
        return 3
    except (OSError, sqlite3.Error, ValueError, RecursionError):
        print(f"{args.command}: storage or output failure", file=sys.stderr)
        return 3
    return 0
