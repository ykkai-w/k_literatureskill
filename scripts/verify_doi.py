#!/usr/bin/env python3
"""Compare supplied bibliography records with Crossref DOI metadata."""

import argparse
import html
import json
import math
import re
import sys
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from catalog import CARRIERS, clean_text, load_records, normalize_doi


API_BASE = "https://api.crossref.org/works/"
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
PUBLICATION_DATES = ("published-online", "published-print", "published", "issued", "posted")
OTHER_DATES = ("created", "deposited", "indexed", "accepted")
TYPE_MAP = {"JOUR": "journal-article", "CONF": "proceedings-article", "GEN": "posted-content"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def http_get(url, timeout):
    """Fixed public endpoint, no cookies, credentials, payload, or redirects."""
    if not url.startswith(API_BASE):
        raise ValueError("Only the Crossref works endpoint is supported.")
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "k_literatureskill/0.1"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise ValueError("Crossref response exceeded the size limit.")
            return response.status, dict(response.headers), body
    except HTTPError as error:
        # Error pages can contain unrelated data; do not read or echo them.
        status, headers = error.code, dict(error.headers or {})
        error.close()
        return status, headers, b""


def text_key(value):
    """Ignore display markup, case, whitespace, and common punctuation only."""
    value = html.unescape(re.sub(r"<[^>]*>", "", value))
    value = unicodedata.normalize("NFKC", value).casefold()
    value = "".join(" " if char in ".,:;!?\u2013\u2014\u2018\u2019\u201c\u201d\"" else char for char in value)
    return " ".join(value.split())


def text_list(value):
    return [clean_text(item) for item in value if isinstance(item, str) and clean_text(item)] if isinstance(value, list) else []


def date_parts(value):
    parts = value.get("date-parts") if isinstance(value, dict) else None
    if not isinstance(parts, list) or not parts or not isinstance(parts[0], list):
        return None
    date = parts[0]
    if (not 1 <= len(date) <= 3 or any(type(part) is not int for part in date)
            or not 1 <= date[0] <= 9999
            or (len(date) > 1 and not 1 <= date[1] <= 12)
            or (len(date) > 2 and not 1 <= date[2] <= 31)):
        return None
    return date[:]


def optional_doi(value):
    try:
        return normalize_doi(value)
    except ValueError:
        return None


def metadata_subset(message):
    """Retain comparison fields and deposited version/update hints, not full records."""
    dates = {key: parts for key in PUBLICATION_DATES + OTHER_DATES
             if (parts := date_parts(message.get(key))) is not None}
    result = {"doi": optional_doi(message.get("DOI")), "titles": text_list(message.get("title")),
              "type": clean_text(message["type"]) if isinstance(message.get("type"), str) else None,
              "venues": text_list(message.get("container-title")), "dates": dates}
    relations = []
    relation = message.get("relation")
    if isinstance(relation, dict):
        for kind, entries in relation.items():
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict) or entry.get("id-type") != "doi":
                    continue
                doi = optional_doi(entry.get("id"))
                if doi:
                    relations.append({"relation": clean_text(kind), "doi": doi})
    result["doi_relations"] = relations
    updates = {}
    for field in ("update-to", "updated-by"):
        entries = message.get(field)
        if not isinstance(entries, list):
            continue
        selected = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            row = {key: clean_text(entry[key]) for key in ("type", "label") if isinstance(entry.get(key), str)}
            doi = optional_doi(entry.get("DOI"))
            if doi:
                row["doi"] = doi
            date = date_parts(entry.get("updated"))
            if date:
                row["updated"] = date
            if row:
                selected.append(row)
        updates[field] = selected
    result["updates"] = updates
    # posted-content alone does not establish that a work is a preprint.
    if isinstance(message.get("subtype"), str):
        result["subtype"] = clean_text(message["subtype"])
    return result


def compare(record, doi, metadata):
    checks, notes = {}, []
    checks["doi"] = "match" if doi == metadata["doi"] else "mismatch"
    title = record.get("title")
    checks["title"] = ("missing_input" if not isinstance(title, str) or not title.strip()
                       else "missing_crossref" if not metadata["titles"]
                       else "match" if text_key(title) in [text_key(value) for value in metadata["titles"]]
                       else "mismatch")
    year = record.get("year")
    years = {parts[0] for key, parts in metadata["dates"].items() if key in PUBLICATION_DATES}
    if isinstance(year, bool) or not isinstance(year, (int, str)) or not re.fullmatch(r"[0-9]{4}", str(year).strip()):
        checks["year"] = "missing_or_invalid_input"
    elif not years:
        checks["year"] = "missing_crossref"
    elif int(str(year).strip()) not in years:
        checks["year"] = "mismatch"
    elif len(years) > 1:
        checks["year"] = "matches_one_publication_date"
        notes.append("Publication years differ across deposited dates; choose the date appropriate to the cited version.")
    else:
        checks["year"] = "match"
    carrier = record.get("carrier_type")
    expected_type = TYPE_MAP.get(CARRIERS.get(carrier.strip().lower())) if isinstance(carrier, str) else None
    checks["type"] = ("missing_or_invalid_input" if not expected_type else "missing_crossref" if not metadata["type"]
                      else "match" if expected_type == metadata["type"] else "mismatch")
    if expected_type == "posted-content" and metadata["type"] == "posted-content" and metadata.get("subtype") != "preprint":
        checks["type"] = "posted_content_subtype_needs_review"
    venue = record.get("venue")
    checks["venue"] = ("not_supplied" if venue in (None, "") else "invalid_input" if not isinstance(venue, str)
                       else "missing_crossref" if not metadata["venues"]
                       else "match" if text_key(venue) in [text_key(value) for value in metadata["venues"]]
                       else "mismatch")
    if metadata["doi_relations"]:
        notes.append("Deposited DOI relations are retained as hints; linked records were not fetched.")
    if metadata["updates"]:
        notes.append("Deposited update fields require review; no comprehensive correction or retraction check was performed.")
    review = any(value not in {"match", "not_supplied"} for value in checks.values()) or bool(metadata["updates"])
    return checks, notes, "needs_review" if review else "confirmed"


def verify_records(records, *, limit=10, timeout=10, get=http_get, sleep=time.sleep):
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50.")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or not 0 < timeout <= 15:
        raise ValueError("timeout must be greater than zero and at most 15 seconds.")
    if not isinstance(records, list):
        raise ValueError("records must be a list.")
    rows, requests, stopped = [], 0, False
    for index, record in enumerate(records[:limit], start=1):
        row = {"index": index, "id": None, "doi": None, "status": "invalid_input"}
        rows.append(row)
        if not isinstance(record, dict):
            row["reason"] = "Record must be an object."
            continue
        row["id"] = clean_text(record["id"]) if isinstance(record.get("id"), str) else None
        doi = optional_doi(record.get("doi"))
        if not doi:
            row["reason"] = "A valid DOI shape is required; no request was sent."
            continue
        row["doi"] = doi
        if stopped:
            row["status"] = "skipped_rate_limit"
            continue
        if requests:
            sleep(1)
        requests += 1
        try:
            status, headers, body = get(API_BASE + quote(doi, safe=""), timeout)
            row["http_status"] = status
            if status == 404:
                row.update(status="not_found_in_crossref", reason="Crossref returned 404; DOI existence or another registration agency was not checked.")
                continue
            if status == 429:
                row["status"] = "rate_limited"
                retry_after = next((value for key, value in headers.items() if key.lower() == "retry-after"), None)
                if isinstance(retry_after, str):
                    row["retry_after"] = clean_text(retry_after)[:100]
                stopped = True
                continue
            if status != 200:
                row["status"] = "http_error"
                continue
            document = json.loads(body)
            if (not isinstance(document, dict) or document.get("status") != "ok"
                    or document.get("message-type") != "work" or not isinstance(document.get("message"), dict)):
                raise ValueError("Expected a Crossref work response.")
            metadata = metadata_subset(document["message"])
            checks, notes, outcome = compare(record, doi, metadata)
            row.update(status=outcome, checks=checks, notes=notes, crossref=metadata)
            row["supplied"] = {key: clean_text(str(record[key])) for key in ("title", "year", "carrier_type", "venue")
                               if isinstance(record.get(key), (str, int)) and not isinstance(record[key], bool)}
        except (URLError, OSError, HTTPException):
            row.update(status="transport_error", reason="Connection, TLS, or timeout failure; no metadata judgment was made.")
        except (ValueError, UnicodeError):
            row.update(status="invalid_response", reason="Crossref response was unreadable, oversized, or not a work record.")
    return {"mode": "crossref_doi_metadata_check", "checked_at": datetime.now(timezone.utc).isoformat(),
            "source": "Crossref REST API", "record_count": len(records), "selected_count": len(rows),
            "omitted_by_limit": max(0, len(records) - limit), "request_count": requests,
            "status_counts": dict(Counter(row["status"] for row in rows)),
            "confirmation_scope": "Supplied DOI, title, publication year, carrier type, and venue when supplied.",
            "full_text_verified": False, "retraction_status_verified": False, "records": rows}


def run_to_file(records, output, **options):
    # Reserve the new path before network activity. Exclusive creation also
    # protects source paths and existing/dangling symlinks against replacement.
    with Path(output).open("x", encoding="utf-8", newline="\n") as stream:
        report = verify_records(records, **options)
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Existing catalog JSON list or {records: [...]}.")
    parser.add_argument("--output", type=Path, help="Create a new JSON result file; refuse existing paths.")
    parser.add_argument("--limit", type=int, default=10, choices=range(1, 51), metavar="1..50")
    parser.add_argument("--timeout", type=float, default=10, help="Per-request timeout in seconds, greater than 0 and at most 15.")
    args = parser.parse_args(argv)
    try:
        if not math.isfinite(args.timeout) or not 0 < args.timeout <= 15:
            raise ValueError("Invalid timeout.")
        records = load_records(args.input)
        options = {"limit": args.limit, "timeout": args.timeout}
        if args.output:
            report = run_to_file(records, args.output, **options)
            print(json.dumps({"output": str(args.output), "request_count": report["request_count"],
                              "status_counts": report["status_counts"]}, ensure_ascii=False))
        else:
            report = verify_records(records, **options)
            print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["records"] and all(row["status"] == "confirmed" for row in report["records"]) else 1
    except (OSError, ValueError, UnicodeError) as error:
        message = "Output already exists; no file was replaced and no request was sent." if isinstance(error, FileExistsError) else "Unable to process input/output. Check JSON, timeout, and file access."
        print(json.dumps({"error": message}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
