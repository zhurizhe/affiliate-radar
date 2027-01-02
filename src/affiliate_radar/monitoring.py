"""Validate optional monitoring evidence independently of immutable legacy bodies."""
from .model import FIELDS, Invalid, canonical, check_links, check_metadata, instant, link, require, text

EXTENSIONS = {"program_status", "status_evidence", "observation_kind"}


def extensions(row, observed_at):
    result = {}
    if row.get("observation_kind") is not None:
        require(row["observation_kind"] in ("list", "detail"), "observation_kind")
        result["observation_kind"] = row["observation_kind"]
    if "program_status" in row:
        value = row["program_status"]
        if value is None:
            box = {"state": "UNKNOWN"}
        elif isinstance(value, str):
            box = {"state": "OBSERVED", "value": value}
        else:
            require(isinstance(value, dict) and not set(value).difference({"state", "value", "reason", "url"}), "program_status")
            box = dict(value)
        require(box.get("state") in ("OBSERVED", "UNKNOWN", "ESTIMATED", "NA"), "program_status state")
        if box["state"] in ("OBSERVED", "ESTIMATED"):
            require(box.get("value") in ("ACTIVE", "CLOSED"), "program_status value")
        else:
            require("value" not in box, "program_status value")
        if "reason" in box:
            require(text(box["reason"]), "program_status reason")
        if "url" in box:
            link(box["url"], "program_status url")
        result["program_status"] = box
    if row.get("status_evidence") is not None:
        evidence = row["status_evidence"]
        require(isinstance(evidence, dict) and not set(evidence).difference({"quote", "url", "observed_at", "version"}), "status_evidence")
        require(text(evidence.get("quote")), "status_evidence quote")
        link(evidence.get("url"), "status_evidence url")
        require(instant(evidence.get("observed_at")) == observed_at, "status_evidence time")
        require(evidence.get("version") is None or text(evidence["version"]), "status_evidence version")
        require(result.get("program_status", {}).get("state") in ("OBSERVED", "ESTIMATED"), "status_evidence status")
        result["status_evidence"] = dict(evidence, observed_at=observed_at)
    if result.get("program_status", {}).get("state") == "OBSERVED":
        require("status_evidence" in result, "observed status requires evidence")
    check_metadata(result)
    check_links(result)
    try:
        canonical(result).encode("utf-8")
    except (UnicodeError, ValueError):
        raise Invalid("monitoring encoding") from None
    return result


def batch_metadata(value):
    require(isinstance(value, dict), "batch metadata")
    allowed = {"batch_id", "attempt_id", "source", "source_version", "scope", "scope_revision",
               "started_at", "completed_at", "outcome", "list_coverage", "detail_coverage", "field_coverage", "rejected"}
    require(not set(value).difference(allowed), "batch metadata fields")
    result = dict(value)
    for field in ("batch_id", "source"):
        require(text(result.get(field)), "batch " + field)
    for field in ("attempt_id", "source_version"):
        require(result.get(field) is None or text(result[field]), "batch " + field)
    partial = result.get("outcome") == "PARTIAL"
    require(result.get("outcome") in ("SUCCESS", "PARTIAL"), "batch outcome")
    require(partial == ("rejected" in result), "batch rejected records")
    require(isinstance(result.get("scope"), dict) and result["scope"], "batch scope")
    require(type(result.get("scope_revision")) is int and result["scope_revision"] > 0, "batch scope_revision")
    for field in ("started_at", "completed_at"):
        result[field] = instant(result.get(field), "batch " + field)
    require(result["started_at"] <= result["completed_at"], "batch time range")
    for field in ("list_coverage", "detail_coverage"):
        coverage = result.get(field)
        if coverage is None:
            continue
        require(isinstance(coverage, dict) and isinstance(coverage.get("ids"), list)
                and all(text(x) for x in coverage["ids"])
                and len(set(coverage["ids"])) == len(coverage["ids"])
                and coverage.get("complete") is (not partial or field != "list_coverage"), "batch " + field)
    if partial:
        coverage = result.get("list_coverage")
        rejected = result["rejected"]
        require(isinstance(coverage, dict) and isinstance(rejected, list) and rejected,
                "partial directory evidence")
        ids = coverage["ids"]
        rejected_ids = []
        for row in rejected:
            require(isinstance(row, dict) and set(row) == {"id", "reason", "old", "new"}
                    and row["reason"] == "identity_conflict" and text(row["id"])
                    and row["id"].startswith(result["source"] + ":"), "rejected identity")
            fields_old, fields_new = row["old"], row["new"]
            require(isinstance(fields_old, dict) and isinstance(fields_new, dict)
                    and fields_old.keys() == fields_new.keys() and fields_old
                    and set(fields_old) <= {"merchant", "channel", "market", "source_url"}
                    and all(text(fields_old[k]) and text(fields_new[k]) and fields_old[k] != fields_new[k]
                            for k in fields_old), "rejected identity fields")
            rejected_ids.append(row["id"].split(":", 1)[1])
        require(ids == sorted(ids) and rejected_ids == sorted(set(rejected_ids))
                and not set(ids).intersection(rejected_ids)
                and coverage.get("count") == len(ids)
                and coverage.get("failed_count") == len(rejected)
                and coverage.get("requested_count") == coverage.get("total") == len(ids) + len(rejected),
                "partial directory counts")
    fields = result.get("field_coverage", {})
    require(isinstance(fields, dict) and not set(fields).difference({"list", "detail"}), "field_coverage")
    for kind, names in fields.items():
        require(isinstance(names, list) and all(isinstance(x, str) and x in (*FIELDS, "merchant", "program_status") for x in names)
                and len(names) == len(set(names)), "field_coverage fields")
        require(result.get(kind + "_coverage") is not None, "field_coverage kind")
    check_metadata(result)
    check_links(result)
    try:
        canonical(result).encode("utf-8")
    except (UnicodeError, ValueError):
        raise Invalid("monitoring encoding") from None
    return result
