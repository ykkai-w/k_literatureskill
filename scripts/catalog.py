#!/usr/bin/env python3
"""Audit supplied bibliography metadata and export RIS, entirely offline."""

import argparse
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urlsplit


CARRIERS = {
    "journal": "JOUR", "journal_article": "JOUR", "jour": "JOUR",
    "conference": "CONF", "conference_paper": "CONF", "conf": "CONF",
    "preprint": "GEN", "working_paper": "GEN", "gen": "GEN",
}
URL_QUERY_KEYS = frozenset({
    "id", "article_id", "articleid", "aid", "doi", "pii", "isbn", "issn",
    "pmid", "pmcid", "volume", "issue", "page", "lang",
})
DOI_PREFIX = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.I)
DOI_PATTERN = re.compile(r"10\.[0-9]{4,9}/[^\s]+\Z")
SENSITIVE_URL_COMPONENT = re.compile(
    r"(?:^|[/?;=&])(?:access_token|token|api_key|apikey|password|passwd|pwd|secret|"
    r"signature|sig|session_?id|session|jsessionid|cookie|authorization|auth)(?:[=/:]|$)",
    re.I,
)
PAGE_RANGE = re.compile(
    r"(?P<start>(?P<prefix>[a-z]*)[0-9]+)\s*[-–—]\s*(?P<end>(?P=prefix)[0-9]+)",
    re.I,
)
ROMAN_PAGE_RANGE = re.compile(r"(?P<start>[ivxlcdm]+)\s*[-–—]\s*(?P<end>[ivxlcdm]+)", re.I)


def clean_text(value):
    """Keep text on one RIS line, including Unicode line separators."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", value).split())


def normalize_doi(value):
    """Decode resolver paths once; preserve literal bare-DOI suffix characters."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError("DOI must be a string or null.")
    compact = "".join(value.split())
    if not compact:
        return None
    if re.match(r"^https?://", compact, re.I):
        parsed = urlsplit(compact)
        if parsed.query or parsed.fragment or parsed.username or parsed.password:
            raise ValueError("DOI URLs must not contain credentials, query, or fragment.")
        if parsed.hostname not in {"doi.org", "dx.doi.org"} or parsed.port is not None:
            raise ValueError("DOI URLs must use the DOI resolver host without a port.")
        # Browser-copied paths can encode slashes or parentheses. Decoding twice
        # would change a DOI whose literal suffix contains a percent sequence.
        normalized = unquote(parsed.path[1:], encoding="utf-8", errors="strict").lower()
    else:
        normalized = DOI_PREFIX.sub("", compact, count=1).lower()
    if not DOI_PATTERN.fullmatch(normalized) or re.search(r"[\x00-\x1f\x7f-\x9f]", normalized):
        raise ValueError("DOI must have a 10.<registrant>/<suffix> shape.")
    return normalized


def safe_url(value):
    """Allow public HTTP(S) URLs with only known bibliographic query keys."""
    if not isinstance(value, str) or not value.strip():
        return None
    candidate = value.strip()
    if any(char.isspace() or ord(char) < 32 or 127 <= ord(char) <= 159 for char in candidate):
        return None
    try:
        parsed = urlsplit(candidate)
        if (parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.fragment):
            return None
        # Reading port also catches malformed port syntax.
        parsed.port
        # Python 3.9 strict parsing rejects an empty query rather than returning [].
        query = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True) if parsed.query else []
        if any(key.lower() not in URL_QUERY_KEYS for key, _ in query):
            return None
        if any(SENSITIVE_URL_COMPONENT.search(component) for component in [unquote(parsed.path)] + [value for _, value in query]):
            return None
    except ValueError:
        return None
    return candidate


def load_records(path):
    with Path(path).open("r", encoding="utf-8-sig") as stream:
        document = json.load(stream)
    records = document.get("records") if isinstance(document, dict) else document
    if not isinstance(records, list):
        raise ValueError("Input must be a JSON list or an object with a records list.")
    return records


def author_names(value):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not value:
        raise ValueError("authors must be a nonempty list or a single author string.")
    names = []
    for author in value:
        if isinstance(author, str) and clean_text(author):
            names.append(clean_text(author))
        elif isinstance(author, dict):
            family, given = author.get("family"), author.get("given", "")
            if not isinstance(family, str) or not clean_text(family) or not isinstance(given, str):
                raise ValueError("Structured authors need a nonempty family and optional given string.")
            names.append(clean_text(family) + (", " + clean_text(given) if clean_text(given) else ""))
        else:
            raise ValueError("Each author must be a nonempty string or a family/given object.")
    return names


def page_fields(pages):
    """Split conventional ranges; retain other supplied locators as one SP."""
    matched = PAGE_RANGE.fullmatch(pages) or ROMAN_PAGE_RANGE.fullmatch(pages)
    if matched:
        return {"start_page": matched.group("start"), "end_page": matched.group("end")}
    return {"start_page": pages}


def audit(records):
    rows, prepared = [], []
    doi_groups, title_groups, id_groups = defaultdict(list), defaultdict(list), defaultdict(list)
    for index, record in enumerate(records, start=1):
        row = {"index": index, "id": None, "normalized_doi": None, "issues": []}
        rows.append(row)
        normalized = {}
        prepared.append(normalized)

        def issue(level, code, message):
            row["issues"].append({"level": level, "code": code, "message": message})

        if not isinstance(record, dict):
            issue("error", "invalid_record", "Each record must be a JSON object.")
            continue
        for field in ("id", "title"):
            value = record.get(field)
            if not isinstance(value, str) or not clean_text(value):
                issue("error", "invalid_" + field, field + " must be a nonempty string.")
            else:
                normalized[field] = clean_text(value)
        row["id"] = normalized.get("id")
        if row["id"]:
            id_groups[row["id"]].append(index)
        try:
            normalized["authors"] = author_names(record.get("authors"))
        except ValueError as error:
            issue("error", "invalid_authors", str(error))
        year = record.get("year")
        if isinstance(year, bool) or not isinstance(year, (int, str)) or not re.fullmatch(r"[0-9]{4}", str(year).strip()) or str(year).strip() == "0000":
            issue("error", "invalid_year", "year must be a four-digit year, as an integer or string.")
        else:
            normalized["year"] = str(year).strip()
        carrier = record.get("carrier_type")
        if not isinstance(carrier, str) or carrier.strip().lower() not in CARRIERS:
            issue("error", "invalid_carrier_type", "carrier_type must identify a journal, conference, or preprint.")
        else:
            normalized["ris_type"] = CARRIERS[carrier.strip().lower()]
        try:
            normalized["doi"] = normalize_doi(record.get("doi"))
            row["normalized_doi"] = normalized["doi"]
            if normalized["doi"]:
                doi_groups[normalized["doi"]].append(index)
            else:
                issue("warning", "missing_doi", "No DOI supplied; this does not establish that no DOI exists.")
        except ValueError as error:
            issue("error", "invalid_doi", str(error))
        for field in ("venue", "publisher"):
            value = record.get(field)
            if value is None or value == "":
                continue
            if not isinstance(value, str):
                issue("error", "invalid_" + field, field + " must be a string when supplied.")
            else:
                normalized[field] = clean_text(value)
        for field in ("volume", "issue", "pages"):
            value = record.get(field)
            if value is None or value == "":
                continue
            if isinstance(value, bool) or not isinstance(value, (str, int)):
                issue("error", "invalid_" + field, field + " must be a string or integer when supplied.")
                continue
            value = clean_text(str(value))
            if value:
                if field == "pages":
                    normalized.update(page_fields(value))
                else:
                    normalized[field] = value
        url = record.get("official_url")
        normalized["official_url"] = safe_url(url)
        if url not in (None, "") and not normalized["official_url"]:
            issue("warning", "url_omitted", "official_url was omitted: it is malformed or outside the public URL policy.")
        if normalized.get("title") and normalized.get("year"):
            # NFC joins equivalent accents without folding distinct math symbols.
            title_key = unicodedata.normalize("NFC", normalized["title"]).casefold()
            title_groups[(title_key, normalized["year"])].append(index)

    for indexes in id_groups.values():
        if len(indexes) > 1:
            for index in indexes:
                rows[index - 1]["issues"].append({"level": "error", "code": "duplicate_id", "message": "Local record id must be unique."})
    duplicates = [{"doi": doi, "record_indexes": indexes} for doi, indexes in doi_groups.items() if len(indexes) > 1]
    candidates = [
        {"title": title, "year": year, "record_indexes": indexes}
        for (title, year), indexes in title_groups.items()
        if len(indexes) > 1 and any(not rows[index - 1]["normalized_doi"] for index in indexes)
    ]
    result = {
        "mode": "offline_metadata_audit", "source_authenticity_verified": False,
        "record_count": len(records),
        "ok": not any(issue["level"] == "error" for row in rows for issue in row["issues"]),
        "records": rows, "duplicate_doi_groups": duplicates, "title_year_candidates": candidates,
    }
    return result, prepared


def render_ris(prepared):
    lines = []
    for record in prepared:
        lines.append("TY  - " + record["ris_type"])
        lines.extend("AU  - " + name for name in record["authors"])
        for tag, field in (("TI", "title"), ("JO", "venue"), ("PY", "year"),
                           ("VL", "volume"), ("IS", "issue"), ("SP", "start_page"),
                           ("EP", "end_page"), ("PB", "publisher"), ("DO", "doi")):
            if record.get(field):
                lines.append(tag + "  - " + clean_text(record[field]))
        url = record.get("official_url")
        if not url and record.get("doi"):
            url = "https://doi.org/" + quote(record["doi"], safe="/")
        if url:
            lines.append("UR  - " + url)
        lines.extend(("ER  -", ""))
    return "\n".join(lines) + ("\n" if lines else "")


def export_ris(records, path):
    report, prepared = audit(records)
    if not report["ok"]:
        raise ValueError("Metadata errors prevent RIS export; run audit to inspect them.")
    content = render_ris(prepared)
    # Exclusive creation also protects source files, existing files, and symlinks.
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("audit", help="Print an offline JSON metadata report; never modify input.")
    check.add_argument("input", type=Path)
    export = commands.add_parser("ris", help="Export UTF-8 RIS to a new file; existing output is never replaced.")
    export.add_argument("input", type=Path)
    export.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    try:
        records = load_records(args.input)
        if args.command == "audit":
            report, _ = audit(records)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["ok"] else 2
        report = export_ris(records, args.output)
        print(json.dumps({"output": str(args.output), "exported_records": report["record_count"], "source_authenticity_verified": False}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, UnicodeError) as error:
        # Do not echo raw input/URLs/JSON parser excerpts to diagnostics.
        message = "Output already exists; no file was replaced." if isinstance(error, FileExistsError) else "Unable to process input/output. Check JSON shape, required fields, encoding, and file access."
        print(json.dumps({"ok": False, "error": message}), file=sys.stdout if args.command == "audit" else sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
