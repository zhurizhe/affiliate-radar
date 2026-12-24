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


@dataclass(frozen=True)
class Grant:
    source: str
    version: str
    license: str
    actions: frozenset
    online: bool = False
    expires: date | None = None

    def check(self, version, *, distribute=False):
        require(self.version == version, "source version")
        needed = {"read", "retain"}
        if distribute:
            needed.add("distribute")
        require(needed <= self.actions, "source action not permitted")
        if self.expires:
            require(datetime.now(timezone.utc).date() <= self.expires, "source permission expired")
        require(not self.online or os.getenv("RADAR_OFFLINE") != "1", "offline mode")


ACTIONS = frozenset({"read", "retain", "distribute"})
ARCHIVE = Grant("openaffiliate", COMMIT, "CC-BY-SA-4.0", ACTIONS)
FROZEN = Grant("klibon", LIST_SHA, "CC-BY-4.0", ACTIONS)
LIVE = Grant("klibon", "v1", "CC-BY-4.0", ACTIONS, online=True)


def ingest(db, grant, version, read, *, metadata=None, _capture=None):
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
    return save(db, rows, batch=metadata, _capture=_capture)
