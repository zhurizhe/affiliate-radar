"""Drive the real module or installed console script in a sealed child interpreter.

The only outbound transport is a script of HTTP messages at HTTPSHandler's wire
boundary. urllib keeps its real request building, HTTP errors and redirects. The
audit hook aborts any fallback socket, DNS lookup, native loader or child process.
Retain a machine-readable trace even when a CLI catches a simulated HTTP error.
"""
import errno
import fcntl
from datetime import datetime, timezone
from email.message import Message
import io
import json
import os
from pathlib import Path
import runpy
import sqlite3
import sys
import time
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import HTTPSHandler, ProxyHandler, urlopen


class SandboxViolation(BaseException):
    pass


class TestClock:
    def __init__(self, at):
        self.epoch = datetime.fromisoformat(at).timestamp()
        self.elapsed = 0.0

    def time(self):
        return self.epoch + self.elapsed

    def ticks(self):
        return self.elapsed

    def sleep(self, seconds):
        if seconds < 0:
            raise SandboxViolation("negative virtual sleep")
        self.elapsed += seconds

    def instant(self):
        return datetime.fromtimestamp(self.time(), timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


class Reply(io.BytesIO):
    def __init__(self, owner, req, step, call):
        wire = step["wire"].encode("utf-8")
        super().__init__(wire)
        self.url = req.full_url
        self.status = self.code = step["status"]
        self.msg = "synthetic status"
        self.headers = Message()
        for name, value in step["headers"].items():
            self.headers[name] = str(value)
        self.owner, self.call = owner, call

    def read(self, size=-1):
        self.call["reads"].append(size)
        if not 0 <= size <= 8_000_001:
            self.owner.deviations.append("unbounded HTTP read")
            raise SandboxViolation("unbounded HTTP read")
        payload = super().read(size)
        self.call["read_bytes"] += len(payload)
        if self.call["read_bytes"] > 8_000_001:
            self.owner.deviations.append("read past sentinel byte")
            raise SandboxViolation("read past sentinel byte")
        if self.tell() == self.getbuffer().nbytes:
            self.owner.hook("after_body")
        return payload

    def info(self):
        return self.headers

    def getcode(self):
        return self.code

    def geturl(self):
        return self.url


class Worker:
    def __init__(self, script, trace):
        self.script, self.trace = script, trace
        self.calls, self.sleeps, self.denials, self.deviations, self.hits = [], [], [], [], []
        self.clock = TestClock(script["at"])
        self.revoked = False

    def report(self):
        return dict(calls=self.calls, sleeps=self.sleeps, denials=self.denials,
                    deviations=self.deviations, hits=self.hits)

    def audit(self, event, args):
        if event == "fcntl.flock" and args[1] & fcntl.LOCK_EX and self.readonly:
            self.denials.append(event)
            raise SandboxViolation("exclusive lock during status")
        if event.startswith(("socket.", "ctypes.")) or event in {
            "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.fork", "os.forkpty",
        }:
            self.denials.append(event)
            raise SandboxViolation(event)

    def hook(self, point):
        hook = self.script.get("hook", {})
        if point != hook.get("point") or point in self.hits:
            return
        self.hits.append(point)
        action = hook["action"]
        if action == "revoke":
            self.revoked = True
        elif action == "error":
            raise sqlite3.OperationalError("synthetic transaction interruption")
        elif action == "exit":
            self.trace.write_text(json.dumps(self.report()), encoding="utf-8")
            os._exit(71)
        elif action == "pause":
            Path(hook["ready"]).write_text(point, encoding="utf-8")
            # A pipe handshake, with timeout enforced by the parent.
            with Path(hook["release"]).open(encoding="utf-8") as gate:
                if gate.read(1) != "x":
                    raise SandboxViolation("invalid barrier release")
        else:
            raise SandboxViolation("unknown lifecycle action")

    def sleep(self, seconds):
        self.sleeps.append(dict(at=self.clock.instant(), seconds=round(seconds, 9)))
        self.hook("wait")
        self.clock.sleep(seconds)

    def https(self, handler, req):
        position = len(self.calls)
        call = dict(url=req.full_url, method=req.get_method(),
                    headers={name.lower(): value for name, value in req.header_items()},
                    timeout=req.timeout, requested_at=self.clock.instant(), received_at=None,
                    status=None, reads=[], read_bytes=0)
        self.calls.append(call)
        if position >= len(self.script["wire"]) or req.full_url != self.script["wire"][position]["url"]:
            self.deviations.append("unexpected HTTPS request")
            raise SandboxViolation("unexpected HTTPS request")
        self.hook("request")
        step = self.script["wire"][position]
        if step["error"] == "timeout":
            raise URLError(TimeoutError(errno.ETIMEDOUT, "synthetic connection timeout"))
        call.update(received_at=self.clock.instant(), status=step["status"])
        return Reply(self, req, step, call)

    def sqlite_connection(self, real_connect, database, *args, **kwargs):
        worker = self

        class Connection(sqlite3.Connection):
            def execute(self, statement, parameters=(), /):
                sql = statement.strip().upper()
                if sql.startswith("INSERT") and "sync.v1.run." in str(parameters):
                    if '"RUNNING"' in str(parameters):
                        worker.hook("running")
                if "openaffiliate-api:" in str(parameters):
                    if sql.startswith("INSERT INTO OBSERVATIONS"):
                        result = super().execute(statement, parameters)
                        worker.hook("o_observation")
                        return result
                if (worker.script.get("hook", {}).get("point") == "o_reference" and self.in_transaction
                        and sql.startswith(("INSERT", "UPDATE")) and "sync.v1.run." in str(parameters)):
                    found = super().execute(
                        "SELECT count(*) FROM collection_batches WHERE json_extract(body,'$.source')='openaffiliate-api'"
                    ).fetchone()[0]
                    initial = worker.script["hook"].get("previous_batches", 0)
                    if found > initial:
                        worker.hook("o_reference")
                return super().execute(statement, parameters)

            def __exit__(self, exc_type, exc, tb):
                result = super().__exit__(exc_type, exc, tb)
                if exc_type is None:
                    self.after_commit()
                return result

            def commit(self):
                super().commit()
                self.after_commit()

            def after_commit(self):
                point = worker.script.get("hook", {}).get("point")
                if point not in ("k_committed", "o_committed"):
                    return
                try:
                    rows = super().execute("SELECT json_extract(body, '$.source') FROM collection_batches").fetchall()
                except sqlite3.OperationalError:
                    return
                counts = {source: rows.count((source,)) for source in ("klibon", "openaffiliate-api")}
                if counts["klibon"] == 1 and point == "k_committed":
                    worker.hook(point)
                elif counts["openaffiliate-api"] == 1 and point == "o_committed":
                    worker.hook(point)

        options = dict(kwargs, factory=Connection)
        return real_connect(database, *args, **options)

    def run(self, product, entry, argv):
        self.readonly = argv[-2:] == ["sync", "--status"]
        sys.addaudithook(self.audit)
        if entry == "guard":
            import socket
            results = []
            for operation in (lambda: socket.socket(socket.AF_INET, socket.SOCK_STREAM),
                              lambda: socket.getaddrinfo("guard.invalid", 443),
                              lambda: os.posix_spawn("/usr/bin/false", ["false"], {})):
                try:
                    operation()
                except SandboxViolation:
                    results.append("blocked")
            print(json.dumps(results))
            return
        if entry == "transport":
            with patch.object(HTTPSHandler, "https_open", lambda handler, req: self.https(handler, req)), \
                    patch.object(ProxyHandler, "__init__", lambda self, proxies=None: setattr(self, "proxies", {})):
                from urllib.request import Request
                request = Request(argv[0], headers={"API-Version": "1"})
                with urlopen(request, timeout=15) as response:
                    print(response.read(8_000_001).decode())
            return

        import datetime as std_datetime
        from contextlib import ExitStack
        from importlib import metadata, util

        clock = self.clock

        class FrozenDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls.fromtimestamp(clock.time(), tz)

            @classmethod
            def utcnow(cls):
                return cls.now(timezone.utc).replace(tzinfo=None)

        sys.path.insert(0, product)
        if util.find_spec("yaml") is not None:
            raise SandboxViolation("PyYAML leaked into CLI environment")
        if entry == "module" and list(metadata.distributions(path=[product])):
            raise SandboxViolation("installed distribution leaked into source CLI environment")

        with ExitStack() as stack:
            stack.enter_context(patch.object(std_datetime, "datetime", FrozenDatetime))
            stack.enter_context(patch.object(time, "time", clock.time))
            stack.enter_context(patch.object(time, "monotonic", clock.ticks))
            stack.enter_context(patch.object(time, "sleep", self.sleep))
            stack.enter_context(patch.object(HTTPSHandler, "https_open", lambda handler, req: self.https(handler, req)))
            # Avoid host proxy auto-detection even when the environment has no proxy variables.
            stack.enter_context(patch.object(ProxyHandler, "__init__", lambda self, proxies=None: setattr(self, "proxies", {})))
            if self.script.get("hook", {}).get("point") in {"running", "o_observation", "o_reference", "k_committed", "o_committed"}:
                real_connect = sqlite3.connect
                stack.enter_context(patch.object(sqlite3, "connect", lambda *a, **kw: self.sqlite_connection(real_connect, *a, **kw)))
            self.grants(stack)
            self.storage_faults(stack)
            sys.argv = [entry, *argv]
            if entry == "grant":
                from affiliate_radar import sources
                grant = sources.LIVE_OPENAFFILIATE
                grant.check("api-v1")
                denied = []
                for version, distribute in (("archive", False), ("api-v1", True)):
                    try:
                        grant.check(version, distribute=distribute)
                    except sources.Invalid:
                        denied.append(True)
                self.revoked = True
                try:
                    grant.check("api-v1")
                except sources.Invalid:
                    denied.append(True)
                print(json.dumps([grant.source, grant.online, sorted(grant.actions), denied]))
            elif entry == "module":
                runpy.run_module("affiliate_radar", run_name="__main__", alter_sys=True)
            elif entry == "legacy":
                from affiliate_radar.cli import main as cli_main
                raise SystemExit(cli_main())
            else:
                runpy.run_path(entry, run_name="__main__")

    def grants(self, stack):
        grant_mode = self.script.get("grant", "default")
        if grant_mode == "default":
            return
        from affiliate_radar import sources
        from dataclasses import replace
        worker = self

        class SyntheticGrant(sources.Grant):
            def check(self, version, *, distribute=False):
                if worker.revoked:
                    raise sources.Invalid("synthetic grant revoked")
                return super().check(version, distribute=distribute)

        # The future API adapter must share the versioned sources.Grant boundary.
        # This injection exists only in this child and never gives another URL access.
        actions = frozenset({"read", "retain", "research"}) if grant_mode == "synthetic" else frozenset()
        api_grant = SyntheticGrant("openaffiliate-api", "api-v1", "SYNTHETIC", actions, online=True)
        stack.enter_context(patch.object(sources, "LIVE_OPENAFFILIATE", api_grant, create=True))
        if grant_mode == "none":
            stack.enter_context(patch.object(sources, "LIVE", replace(sources.LIVE, actions=frozenset())))

    def storage_faults(self, stack):
        point = self.script.get("hook", {}).get("point")
        if point in {"backup", "migrate", "add", "meta"}:
            from affiliate_radar import store
            attribute = {"backup": "backup_locked", "migrate": "migrate", "add": "add", "meta": "set_meta"}[point]
            original = getattr(store, attribute)

            def failure(*args, **kwargs):
                if point in {"migrate", "add"}:
                    result = original(*args, **kwargs)
                    self.hook(point)
                    return result
                if point == "meta" and not str(args[1]).startswith("sync.v1.run."):
                    return original(*args, **kwargs)
                self.hook(point)

            stack.enter_context(patch.object(store, attribute, failure))


def main():
    spec, trace, product, entry, *args = sys.argv[1:]
    worker = Worker(json.loads(Path(spec).read_text(encoding="utf-8")), Path(trace))
    try:
        worker.run(product, entry, args)
    except ImportError as error:
        if entry != "module" or "No module named affiliate_radar.__main__" not in str(error):
            raise
        print(str(error), file=sys.stderr)
        raise SystemExit(1) from None
    finally:
        worker.trace.write_text(json.dumps(worker.report()), encoding="utf-8")


if __name__ == "__main__":
    main()
