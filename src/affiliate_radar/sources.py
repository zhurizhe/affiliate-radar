"""Explicit grants for a specific adapter version. Local research needs no grant refresh."""
from dataclasses import dataclass
from datetime import date, datetime, timezone
import os

from .files import batch
from .model import Invalid, require
from .store import save

COMMIT = "6401a95b53aca875c1090d530bff574ecf5557f4"
LIST_SHA = "1d90379b5ad315f26940c5d14a658f1ae9c89b08846bf32eed3b19346775efdb"


class Unavailable(Exception):
    """Safe external failure, with no remote payload."""


class DirectoryFailure(Unavailable):
    """Safe failure categories shared by complete-directory readers."""

    def __init__(self, stage, code, offset=None):
        self.failure = dict(stage=stage, code=code, offset=offset)
        super().__init__(f"{stage}: {code}")


@dataclass(frozen=True)
class Grant:
    source: str
    version: str
    license: str
    actions: frozenset
    online: bool = False
    expires: date | None = None

    def check(self, version, *, distribute=False):
        self.check_rights(version, distribute=distribute)
        require(not self.online or os.getenv("RADAR_OFFLINE") != "1", "offline mode")

    def check_rights(self, version, *, distribute=False):
        require(self.version == version, "source version")
        needed = {"read", "retain"}
        if distribute:
            needed.add("distribute")
        require(needed <= self.actions, "source action not permitted")
        if self.expires:
            require(datetime.now(timezone.utc).date() <= self.expires, "source permission expired")


ACTIONS = frozenset({"read", "retain", "distribute"})
ARCHIVE = Grant("openaffiliate", COMMIT, "CC-BY-SA-4.0", ACTIONS)
FROZEN = Grant("klibon", LIST_SHA, "CC-BY-4.0", ACTIONS)
LIVE = Grant("klibon", "v1", "CC-BY-4.0", ACTIONS | {"research"}, online=True)
# S03: About states the data can be used in your own product (attribution
# appreciated, not required) and README states MIT. Local retention and research
# only; the project never redistributes the data itself.
LIVE_OPENAFFILIATE: Grant | None = Grant(
    "openaffiliate-api", "api-v1", "MIT", frozenset({"read", "retain", "research"}), online=True)


def check_online_grant(grant, source, version, *, status=False):
    offline = os.getenv("RADAR_OFFLINE") == "1"
    if offline and not status:
        raise DirectoryFailure("permission", "offline")
    if grant is None or not {"read", "retain", "research"} <= grant.actions:
        raise DirectoryFailure("permission", "retain_unknown")
    if grant.source != source or grant.version != version or not grant.online:
        raise DirectoryFailure("permission", "grant_mismatch")
    try:
        if offline:
            grant.check_rights(version)
        else:
            grant.check(version)
    except Invalid:
        raise DirectoryFailure("permission", "grant_denied") from None
    return grant


def ingest(db, grant, version, read, *, metadata=None, _capture=None, _before_commit=None, _quarantine_identity=False):
    grant.check(version)

    def checked():
        for i, item in enumerate(read(), 1):
            if not isinstance(item, dict) or item.get("source") != grant.source or item.get("version") != version:
                raise Invalid(f"source identity at record {i}")
            license_info = item.get("license")
            require(isinstance(license_info, dict) and license_info.get("name") == grant.license,
                    f"source license at record {i}")
            yield f"record {i}", item

    items = list(checked())
    rows = batch(items) if items else []
    require(rows or metadata is not None, "empty input")
    grant.check(version)
    return save(db, rows, batch=metadata, _capture=_capture, _before_commit=_before_commit, _quarantine_identity=_quarantine_identity)
