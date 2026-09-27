import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify_doi.py"
sys.path.insert(0, str(SCRIPT.parent))
SPEC = importlib.util.spec_from_file_location("verify_doi", SCRIPT)
verify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify)


def record(**changes):
    result = {"id": "gu2020", "title": "Empirical Asset Pricing via Machine Learning", "year": 2020,
              "carrier_type": "journal", "venue": "The Review of Financial Studies", "doi": "10.1093/rfs/hhaa009"}
    result.update(changes)
    return result


def message(**changes):
    result = {"DOI": "10.1093/rfs/hhaa009", "title": ["Empirical Asset Pricing via Machine Learning"],
              "type": "journal-article", "container-title": ["The Review of Financial Studies"],
              "published-online": {"date-parts": [[2020, 2, 26]]},
              "published-print": {"date-parts": [[2020, 5]]}, "issued": {"date-parts": [[2020, 2, 26]]}}
    result.update(changes)
    return result


def fake_http(metadata=None, status=200, headers=None):
    calls = []

    def get(url, timeout):
        calls.append((url, timeout))
        return status, headers or {}, json.dumps({"status": "ok", "message-type": "work", "message": metadata if metadata is not None else message()}).encode()

    return get, calls


class VerifyDoiTests(unittest.TestCase):
    def check_one(self, supplied=None, metadata=None, **kwargs):
        get, _ = fake_http(metadata, **kwargs)
        return verify.verify_records([supplied or record()], get=get, sleep=lambda _: None)["records"][0]

    def test_match_real_bibliographic_fields_and_input_unchanged(self):
        supplied = record(doi="https://doi.org/10.1093/RFS/HHAA009", notes="PRIVATE", pdf_path="PRIVATE", official_url="https://secret.invalid/PRIVATE")
        before = json.dumps(supplied)
        metadata = message(abstract="DO NOT DUMP", author=[{"email": "DO NOT DUMP"}], URL="https://example.org/DO NOT DUMP")
        get, calls = fake_http(metadata)
        report = verify.verify_records([supplied], get=get)
        row = report["records"][0]
        self.assertEqual(row["status"], "confirmed")
        self.assertEqual(set(row["checks"].values()), {"match"})
        self.assertEqual(calls, [("https://api.crossref.org/works/10.1093%2Frfs%2Fhhaa009", 10)])
        self.assertEqual(json.dumps(supplied), before)
        self.assertNotIn("PRIVATE", json.dumps(report))
        self.assertNotIn("DO NOT DUMP", json.dumps(report))
        self.assertFalse(report["retraction_status_verified"])
        self.assertFalse(report["full_text_verified"])

    def test_doi_mismatch_is_review_even_with_matching_title(self):
        row = self.check_one(metadata=message(DOI="10.1093/rfs/other"))
        self.assertEqual(row["status"], "needs_review")
        self.assertEqual(row["checks"]["doi"], "mismatch")

    def test_encoded_resolver_url_is_not_double_encoded_in_request(self):
        get, calls = fake_http()
        report = verify.verify_records([record(doi="https://doi.org/10.1093/rfs%2Fhhaa009")], get=get)
        self.assertEqual(calls[0][0], "https://api.crossref.org/works/10.1093%2Frfs%2Fhhaa009")
        self.assertEqual(report["records"][0]["status"], "confirmed")

    def test_substantive_title_difference_is_not_fuzzy_matched(self):
        row = self.check_one(metadata=message(title=["Empirical Asset Pricing without Machine Learning"]))
        self.assertEqual(row["status"], "needs_review")
        self.assertEqual(row["checks"]["title"], "mismatch")
        row = self.check_one(metadata=message(title=["<i>EMPIRICAL</i> Asset Pricing via  Machine Learning."]))
        self.assertEqual(row["checks"]["title"], "match")

    def test_online_print_year_difference_is_visible_not_silently_corrected(self):
        row = self.check_one(metadata=message(**{"published-online": {"date-parts": [[2019, 12, 1]]}}))
        self.assertEqual(row["status"], "needs_review")
        self.assertEqual(row["checks"]["year"], "matches_one_publication_date")
        self.assertEqual(row["crossref"]["dates"]["published-online"], [2019, 12, 1])
        row = self.check_one(supplied=record(year=2026), metadata=message(created={"date-parts": [[2026]]}))
        self.assertEqual(row["checks"]["year"], "mismatch")

    def test_type_venue_and_missing_fields_need_review(self):
        row = self.check_one(metadata=message(type="posted-content", **{"container-title": ["Other Journal"]}))
        self.assertEqual(row["checks"]["type"], "mismatch")
        self.assertEqual(row["checks"]["venue"], "mismatch")
        self.assertEqual(self.check_one(metadata=message(title=[]))["status"], "needs_review")
        self.assertEqual(self.check_one(supplied=record(venue=None))["status"], "confirmed")

    def test_404_is_crossref_not_found_not_doi_nonexistence(self):
        row = self.check_one(status=404)
        self.assertEqual(row["status"], "not_found_in_crossref")
        self.assertIn("not checked", row["reason"])
        self.assertNotIn("crossref", row)

    def test_429_has_no_retry_and_stops_following_requests(self):
        get, calls = fake_http(status=429, headers={"Retry-After": "60"})
        report = verify.verify_records([record(), record(id="r2")], get=get, sleep=lambda _: self.fail("should stop"))
        self.assertEqual(len(calls), 1)
        self.assertEqual([row["status"] for row in report["records"]], ["rate_limited", "skipped_rate_limit"])
        self.assertEqual(report["records"][0]["retry_after"], "60")

    def test_network_errors_do_not_leak_exception_text(self):
        def unavailable(url, timeout):
            raise URLError("PRIVATE NETWORK DETAIL")
        report = verify.verify_records([record()], get=unavailable)
        self.assertEqual(report["records"][0]["status"], "transport_error")
        self.assertNotIn("PRIVATE", json.dumps(report))

    def test_invalid_input_never_sent_and_query_characters_encoded(self):
        get, calls = fake_http()
        report = verify.verify_records([record(doi=None), record(doi="https://evil.invalid/path"), record(doi="https://doi.org/10.1234/abc?token=PRIVATE"), "invalid"], get=get)
        self.assertFalse(calls)
        self.assertEqual(report["status_counts"], {"invalid_input": 4})
        self.assertNotIn("PRIVATE", json.dumps(report))
        verify.verify_records([record(doi="10.1234/a?b#c;d")], get=get)
        self.assertEqual(calls[0][0], "https://api.crossref.org/works/10.1234%2Fa%3Fb%23c%3Bd")

    def test_limit_serial_delay_and_timeout_validation(self):
        get, calls = fake_http()
        sleeps = []
        report = verify.verify_records([record(id=str(n)) for n in range(12)], get=get, sleep=sleeps.append)
        self.assertEqual((len(calls), len(sleeps), report["omitted_by_limit"]), (10, 9, 2))
        self.assertEqual(sleeps, [1] * 9)
        for options in ({"limit": 51}, {"limit": 0}, {"timeout": 16}, {"timeout": 0}, {"timeout": float("nan")}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                verify.verify_records([record()], get=get, **options)

    def test_update_and_version_hints_retained_without_fetching_urls(self):
        metadata = message(relation={"is-preprint-of": [{"id-type": "doi", "id": "10.1234/version"}],
                                     "other": [{"id-type": "uri", "id": "https://PRIVATE.invalid/"}]},
                           **{"update-to": [{"DOI": "10.1234/updated", "type": "correction", "updated": {"date-parts": [[2026, 1, 1]]}, "URL": "PRIVATE"}]})
        row = self.check_one(metadata=metadata)
        self.assertEqual(row["status"], "needs_review")
        self.assertEqual(row["crossref"]["doi_relations"], [{"relation": "is-preprint-of", "doi": "10.1234/version"}])
        self.assertEqual(row["crossref"]["updates"]["update-to"][0]["updated"], [2026, 1, 1])
        self.assertNotIn("PRIVATE", json.dumps(row))

    def test_redirects_are_disabled_and_other_http_errors_separate(self):
        self.assertIsNone(verify.NoRedirect().redirect_request(None, None, 302, "", {}, "https://elsewhere.invalid"))
        self.assertEqual(self.check_one(status=302)["status"], "http_error")
        self.assertEqual(self.check_one(status=503)["status"], "http_error")

    def test_bad_json_and_wrong_response_shape(self):
        for body in (b"PRIVATE invalid json", b"[]", b'{"status":"ok","message":{}}'):
            with self.subTest(body=body):
                report = verify.verify_records([record()], get=lambda *_: (200, {}, body))
                self.assertEqual(report["records"][0]["status"], "invalid_response")
                self.assertNotIn("PRIVATE", json.dumps(report))

    def test_existing_output_protected_before_network_and_source_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            source, output = Path(directory) / "records.json", Path(directory) / "result.json"
            source.write_text(json.dumps({"records": [record()]}), encoding="utf-8")
            before = source.read_bytes()
            get, calls = fake_http()
            report = verify.run_to_file(verify.load_records(source), output, get=get)
            self.assertEqual(json.loads(output.read_text())["records"][0]["status"], "confirmed")
            output_before = output.read_bytes()
            for path in (output, source):
                with self.assertRaises(FileExistsError):
                    verify.run_to_file([record()], path, get=lambda *_: self.fail("must not request"))
            self.assertEqual(output.read_bytes(), output_before)
            self.assertEqual(source.read_bytes(), before)
            self.assertEqual(report["request_count"], 1)
            with contextlib.redirect_stderr(io.StringIO()), patch.object(verify, "http_get", side_effect=AssertionError("must not request")):
                self.assertEqual(verify.main([str(source), "--output", str(output)]), 2)


if __name__ == "__main__":
    unittest.main()
