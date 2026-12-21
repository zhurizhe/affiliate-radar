"""Project two already authorized snapshots into one flat input for both arms."""
import csv
import hashlib
import json
from pathlib import Path
import sys

import yaml


def field(value):
    return "" if value is None else str(value)


def project(listing, folder):
    raw = listing.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "1d90379b5ad315f26940c5d14a658f1ae9c89b08846bf32eed3b19346775efdb":
        raise ValueError("Klibon snapshot does not match the study")
    payload = json.loads(raw)
    programs = payload["programs"]
    if len(programs) != payload["total"] or payload["license"]["id"] != "CC-BY-4.0":
        raise ValueError("Incomplete or unlicensed Klibon input")
    items = []
    entries = []
    for path in sorted(folder.glob("*.yaml")):
        data = path.read_bytes()
        blob = hashlib.sha1(b"blob %d\0" % len(data) + data).digest()
        entries.append(b"100644 " + path.name.encode() + b"\0" + blob)
        items.append(yaml.safe_load(data))
    tree = b"".join(entries)
    if hashlib.sha1(b"tree %d\0" % len(tree) + tree).hexdigest() != "1ecddfcd325d3a321bf0614a300778c5386702b7":
        raise ValueError("OpenAffiliate programs tree does not match the study")
    for src, rows in (("K", programs), ("O", items)):
        for p in rows:
            c = p["commission"]
            payout = p.get("payout") or {}
            link = p["url"] if src == "K" else (
                "https://github.com/Affitor/open-affiliate/blob/"
                "6401a95b53aca875c1090d530bff574ecf5557f4/programs/" + p["slug"] + ".yaml"
            )
            yield list(map(field, [
                src, p["slug"], p["name"], p.get("category"), p.get("cookie_days"),
                p.get("network"), p.get("approval"), payout.get("minimum"), payout.get("currency"),
                c.get("type"), c.get("rate"), c.get("percent"), c.get("recurring"),
                p.get("terms"), link, p.get("updated_at"), p.get("verified"), p.get("kind"),
                c.get("amount"), c.get("currency"), p.get("last_verified_at"),
            ]))


if __name__ == "__main__":
    rows = list(project(Path(sys.argv[1]), Path(sys.argv[2])))
    if len(rows) != 415 or len({(r[0], r[1]) for r in rows}) != len(rows):
        raise ValueError("Unexpected count or duplicate identity")
    with Path(sys.argv[3]).open("x", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, delimiter="\t", lineterminator="\n")
        writer.writerow("src slug name category cookie_days network approval payout_min payout_currency commission_type rate percent recurring terms source_url updated_at verified kind amount currency last_verified_at".split())
        writer.writerows(rows)
