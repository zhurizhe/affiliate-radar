"""Public synthetic sync inputs and independent acceptance targets. No product imports."""
from copy import deepcopy
import json

TARGET_RULE = "7"  # AC-74. Schema 4, recompute rule-6 databases as well.
T1 = "2026-01-10T00:00:00.000000Z"
T2 = "2026-01-11T00:00:00.000000Z"
T3 = "2026-01-12T00:00:00.000000Z"
T4 = "2026-01-13T00:00:00.000000Z"
K, O = "klibon", "openaffiliate"
K_URL = "https://klibon.com/api/v1/open/programs?limit=100"
K_DETAIL = "https://klibon.com/api/v1/open/programs/A"
O_URL = "https://openaffiliate.dev/api/programs"
K_ID, O_ID, U_ID, OLD_ID = "klibon:A", "openaffiliate-api:A", "openaffiliate-api:U", "openaffiliate:A"
LICENSE = {"id": "CC-BY-4.0", "url": "https://creativecommons.org/licenses/by/4.0/",
           "attribution": "Klibon https://klibon.com/programs"}
K_FIELDS = ("category", "channel", "cookie_days", "merchant", "signup_url", "updated_at", "website")
K_COMMISSION_FIELDS = ("commission", "conditions", "duration", "recurring")
O_FIELDS = ("approval", "category", "channel", "commission", "conditions", "cookie_days", "duration", "event",
            "merchant", "payout", "program_status", "recurring", "restrictions", "signup_url", "tags",
            "updated_at", "verified", "verified_at", "website")
K_A = {"slug": "A", "name": "Pine", "url": "https://klibon.com/programs/A", "category": "backup",
       "cookie_days": 30, "updated_at": "2026-01-08T10:00:00Z", "terms": "15% one-time",
       "commission": {"type": "percent", "percent": 15, "recurring": False}}
O_A = {"slug": "A", "name": "Pine", "url": "https://example.org/A", "signupUrl": "https://example.org/join/A",
       "category": "backup", "network": "N1", "tags": ["backup"], "status": "active", "statusNote": None,
       "verified": True, "createdAt": "2025-12-01", "updatedAt": "2026-01-08", "lastVerifiedAt": "2026-01-07",
       "commission": {"mode": "percentage", "value": 30, "rate": "30%", "type": "one-time", "conditions": "per sale"},
       "cookieDays": 0, "approval": "manual", "payout": {"minimum": 25, "currency": "USD"}, "restrictions": []}
O_U = dict(deepcopy(O_A), slug="U", name="Elm", url="https://example.org/U", signupUrl="https://example.org/join/U",
           verified=False, commission=dict(O_A["commission"], value=80, rate="80%"))
for optional in ("lastVerifiedAt", "cookieDays", "approval", "payout"):
    del O_U[optional]
O_HEADERS = {"API-Version": "1", "Age": "0",
             "Cache-Control": "public, s-maxage=3600, stale-while-revalidate=86400"}


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def k_body(*rows, **extra):
    return dict(total=len(rows), limit=100, offset=0, license=deepcopy(LICENSE),
                programs=deepcopy(list(rows))) | extra


def o_body(*rows, **extra):
    return dict(total=len(rows), filters={}, programs=deepcopy(list(rows))) | extra


def reply(url, body=None, *, status=200, headers=None, wire=None, error=None):
    if wire is None:
        wire = "" if body is None else encode(body)
    return dict(url=url, wire=wire, status=status, headers={} if headers is None else headers, error=error)


def k(*rows, **extra):
    return reply(K_URL, k_body(*rows, **extra))


def o(*rows, headers=None, **extra):
    return reply(O_URL, o_body(*rows, **extra), headers=deepcopy(O_HEADERS if headers is None else headers))


def open_fee(value, **extra):
    return dict(deepcopy(O_A), commission=dict(O_A["commission"], value=value, rate=f"{value}%") | extra)


def timeout(url):
    return reply(url, error="timeout")


def paging():
    rows = [dict(K_A, slug=f"P{i:03}", url=f"https://klibon.com/programs/P{i:03}") for i in range(101)]
    return k(*rows[:100], total=101), reply(K_URL + "&offset=100", k_body(rows[100], total=101, offset=100))


def k_detail(**extra):
    return reply(K_DETAIL, dict(deepcopy(K_A), license=deepcopy(LICENSE), min_payout_amount=2300,
                                payout_currency="EUR", approval_mode="manual", promotion_rules="No ads",
                                products=[{"name": "Synthetic plan", "commission": {"type": "percent", "percent": 15}}]) | extra)


def full_row(at=T1, *, source="demo", slug="A", **extra):
    return dict(source=source, source_id=slug, merchant="Pine", source_url="https://example.org/record",
                observed_at=at, version="synthetic", license={"name": "CC0-1.0", "url": "https://example.org/license",
                "attribution": "Synthetic test", "changes": "synthetic"}, category="backup",
                commission={"mode": "percent", "amount": 30}, conditions="per sale", event="sale",
                recurring=False) | extra


# The native rule-save command validates this existing format.
UP_RULE = {"collection": {"kind": "database"}, "rules": {"fields": ["commission"], "direction": "up",
           "minimum": "20", "unit": "percentage_point"}}
UP = ("--field", "commission", "--direction", "up", "--minimum", "20", "--unit", "percentage_point")
