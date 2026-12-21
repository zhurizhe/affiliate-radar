"""Only the byte-verified programs/ tree from the approved historical commit."""
import hashlib
import re

from .model import Invalid, require
from .sources import ARCHIVE, COMMIT, ingest

TREE = "1ecddfcd325d3a321bf0614a300778c5386702b7"
BASE = f"https://github.com/Affitor/open-affiliate/blob/{COMMIT}/programs/"
LICENSE = dict(name="CC-BY-SA-4.0", url="https://creativecommons.org/licenses/by-sa/4.0/",
               attribution="OpenAffiliate " + BASE, changes="normalized facts")


def git_object(kind, payload):
    return hashlib.sha1(kind + b" %d\0" % len(payload) + payload).digest()


def verified_tree(folder):
    try:
        paths = sorted(folder.iterdir())
        require(len(paths) == 350, "unexpected OpenAffiliate file count")
        files = {}
        entries = []
        for path in paths:
            require(not path.is_symlink() and path.is_file() and path.suffix == ".yaml"
                    and path.stat().st_size <= 100_000, "unexpected OpenAffiliate file")
            payload = path.read_bytes()
            files[path.stem] = payload
            entries.append(b"100644 " + path.name.encode() + b"\0" + git_object(b"blob", payload))
        require(git_object(b"tree", b"".join(entries)).hex() == TREE, "OpenAffiliate tree mismatch")
        return files
    except OSError:
        raise Invalid("unreadable OpenAffiliate directory") from None


def fee(commission):
    mode, rate = commission["type"], commission["rate"]
    if mode in {"tiered", "hybrid"}:
        return dict(mode=mode, rate=rate)
    if re.fullmatch(r"\d+%", rate):
        return dict(mode="percent", amount=int(rate[:-1]))
    if re.fullmatch(r"\$\d+(?:,\d{3})*", rate):
        return dict(mode="fixed", amount=int(rate[1:].replace(",", "")), currency=commission["currency"])
    return dict(mode="conditional", rate=rate)


def source_date(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def convert(data):
    c, payout = data["commission"], data["payout"]
    raw = dict(commission=c, payout=payout, kind=data.get("kind"), restrictions=data.get("restrictions"))
    recurring = {"one-time": False, "recurring": True}.get(c["type"], dict(state="UNKNOWN", reason="mixed terms"))
    return dict(source="openaffiliate", source_id=data["slug"], version=COMMIT,
                merchant=data["name"], source_url=BASE + data["slug"] + ".yaml",
                observed_at="2026-12-19T10:58:23Z", license=LICENSE, raw=raw,
                website=data["url"], signup_url=data["signup_url"], category=data.get("category"),
                tags=data["tags"], channel=data.get("network"), commission=fee(c),
                recurring=recurring, duration=c.get("duration"), conditions=c.get("conditions"),
                cookie_days=data.get("cookie_days"), approval=data.get("approval"),
                payout=(dict(amount=payout["minimum"], currency=payout["currency"])
                        if payout.get("minimum") is not None else None),
                restrictions=data.get("restrictions"), verified=data.get("verified"),
                verified_at=source_date(data.get("last_verified_at")), updated_at=source_date(data.get("updated_at")))


def load(db, folder, version):
    def read():
        files = verified_tree(folder)
        try:
            import yaml
        except ImportError:
            raise Invalid("install the openaffiliate extra (PyYAML)") from None
        for slug, content in files.items():
            try:
                data = yaml.safe_load(content)
                require(data["slug"] == slug, "OpenAffiliate slug mismatch")
                yield convert(data)
            except (yaml.YAMLError, KeyError, TypeError):
                raise Invalid("invalid OpenAffiliate YAML") from None

    return ingest(db, ARCHIVE, version, read)
