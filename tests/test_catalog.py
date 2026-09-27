import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/catalog.py"
SPEC = importlib.util.spec_from_file_location("catalog", SCRIPT)
catalog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(catalog)


def record(**changes):
    result = {"id": "r1", "title": "A Paper", "authors": [{"family": "张", "given": "三"}, {"family": "Smith", "given": "Jane"}], "year": 2026, "carrier_type": "journal", "doi": "10.1234/AbC"}
    result.update(changes)
    return result


class CatalogTests(unittest.TestCase):
    def test_doi_url_duplicates_preserve_input(self):
        records = [record(doi=" https://doi.org/10.1234/AbC "), record(id="r2", doi="doi: 10.1234/abc"), record(id="r3", doi="http://dx.doi.org/10.1234/ABC")]
        before = json.dumps(records)
        report, _ = catalog.audit(records)
        self.assertTrue(report["ok"])
        self.assertEqual(report["duplicate_doi_groups"], [{"doi": "10.1234/abc", "record_indexes": [1, 2, 3]}])
        self.assertEqual(json.dumps(records), before)
        self.assertEqual(catalog.normalize_doi("10.1234/example.(x);."), "10.1234/example.(x);.")

    def test_unicode_authors_and_carrier_types(self):
        records = [record(venue="测试期刊", publisher="出版社"), record(id="r2", carrier_type="conference_paper", authors=["王五", "Research Group"]), record(id="r3", carrier_type="working_paper", authors="Institute of Statistics")]
        report, prepared = catalog.audit(records)
        self.assertTrue(report["ok"])
        ris = catalog.render_ris(prepared)
        self.assertIn("AU  - 张, 三\nAU  - Smith, Jane\n", ris)
        self.assertIn("JO  - 测试期刊\n", ris)
        self.assertIn("PB  - 出版社\n", ris)
        self.assertIn("AU  - 王五\nAU  - Research Group\n", ris)
        self.assertEqual([line for line in ris.splitlines() if line.startswith("TY  -")], ["TY  - JOUR", "TY  - CONF", "TY  - GEN"])

    def test_encoded_doi_urls_are_decoded_once_for_matching_and_export(self):
        encoded = "https://doi.org/10.1093%2Frfs%2Fhhaa009"
        records = [record(doi=encoded), record(id="r2", doi="10.1093/rfs/hhaa009")]
        before = json.dumps(records)
        report, prepared = catalog.audit(records)
        self.assertTrue(report["ok"])
        self.assertEqual(report["duplicate_doi_groups"][0]["record_indexes"], [1, 2])
        self.assertIn("DO  - 10.1093/rfs/hhaa009\n", catalog.render_ris(prepared))
        self.assertEqual(json.dumps(records), before)
        self.assertEqual(catalog.normalize_doi("https://dx.doi.org/10.1234/a%28b%29"), "10.1234/a(b)")
        self.assertEqual(catalog.normalize_doi("https://doi.org/10.1234/a%252Fb"), "10.1234/a%2fb")
        self.assertEqual(catalog.normalize_doi("10.1234/a%2Fb"), "10.1234/a%2fb")

    def test_decoded_doi_url_controls_and_wrong_hosts_are_rejected(self):
        for value in ("https://doi.org/10.1234/a%20b", "https://doi.org/10.1234/a%0Ab", "https://doi.org/10.1234/a%FF", "https://doi.org.evil.invalid/10.1234/abc", "https://doi.org:444/10.1234/abc"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                catalog.normalize_doi(value)

    def test_chinese_names_are_not_guessed_or_split(self):
        report, prepared = catalog.audit([record(authors=["欧阳修", "张三", {"family": "司马", "given": "光"}, "中国统计研究组"])])
        self.assertTrue(report["ok"])
        self.assertEqual([line for line in catalog.render_ris(prepared).splitlines() if line.startswith("AU  -")], ["AU  - 欧阳修", "AU  - 张三", "AU  - 司马, 光", "AU  - 中国统计研究组"])

    def test_optional_volume_issue_and_page_ranges(self):
        for pages, start, end in (("123-129", "123", "129"), ("S1–S9", "S1", "S9"), ("iii—xii", "iii", "xii"), ("123-9", "123", "9")):
            with self.subTest(pages=pages):
                report, prepared = catalog.audit([record(volume=12, issue="Suppl 1", pages=pages)])
                self.assertTrue(report["ok"])
                ris = catalog.render_ris(prepared)
                self.assertIn("VL  - 12\n", ris)
                self.assertIn("IS  - Suppl 1\n", ris)
                self.assertIn("SP  - " + start + "\nEP  - " + end + "\n", ris)

    def test_article_numbers_and_unrecognized_page_strings_are_preserved(self):
        for pages in ("100804", 100804, "e100804", "e100804-1", "1, 4–8"):
            with self.subTest(pages=pages):
                report, prepared = catalog.audit([record(pages=pages)])
                self.assertTrue(report["ok"])
                ris = catalog.render_ris(prepared)
                self.assertIn("SP  - " + str(pages) + "\n", ris)
                self.assertNotIn("EP  -", ris)
                self.assertNotIn("VL  -", ris)
                self.assertNotIn("IS  -", ris)
        for fields in ({}, {"volume": None, "issue": "", "pages": " "}):
            report, prepared = catalog.audit([record(**fields)])
            self.assertTrue(report["ok"])
            self.assertFalse(any(line.startswith(("VL  -", "IS  -", "SP  -", "EP  -")) for line in catalog.render_ris(prepared).splitlines()))

    def test_invalid_optional_bibliographic_fields(self):
        for field, value in (("volume", True), ("issue", []), ("pages", {"start": 1})):
            with self.subTest(field=field):
                report, _ = catalog.audit([record(**{field: value})])
                self.assertFalse(report["ok"])
                self.assertIn("invalid_" + field, [issue["code"] for issue in report["records"][0]["issues"]])

    def test_duplicate_dois_are_reported_but_all_records_exported(self):
        records = [record(title="First", doi="10.1234/ABC"), record(id="r2", title="Second", doi="https://doi.org/10.1234/abc")]
        report, prepared = catalog.audit(records)
        self.assertEqual(report["duplicate_doi_groups"][0]["record_indexes"], [1, 2])
        ris = catalog.render_ris(prepared)
        self.assertEqual(ris.count("DO  - 10.1234/abc\n"), 2)
        self.assertEqual([line for line in ris.splitlines() if line.startswith("TI  -")], ["TI  - First", "TI  - Second"])

    def test_missing_doi_candidates_do_not_merge(self):
        records = [record(doi=None), record(id="r2", title=" a   paper ", year="2026")]
        report, prepared = catalog.audit(records)
        self.assertTrue(report["ok"])
        self.assertEqual(report["title_year_candidates"][0]["record_indexes"], [1, 2])
        self.assertEqual(report["records"][0]["issues"][0]["code"], "missing_doi")
        self.assertEqual(catalog.render_ris(prepared).count("ER  -\n"), 2)
        self.assertEqual(catalog.render_ris(prepared).count("DO  -"), 1)

    def test_canonical_unicode_titles_are_candidates_without_rewriting_text(self):
        records = [record(title="Caf\u00e9 因子与收益预测", doi=None),
                   record(id="r2", title="Cafe\u0301\u00a0因子与收益预测")]
        before = json.dumps(records, ensure_ascii=False)
        report, prepared = catalog.audit(records)
        self.assertTrue(report["ok"])
        self.assertEqual(report["title_year_candidates"], [
            {"title": "caf\u00e9 因子与收益预测", "year": "2026", "record_indexes": [1, 2]}])
        self.assertEqual(json.dumps(records, ensure_ascii=False), before)
        ris = catalog.render_ris(prepared)
        self.assertIn("TI  - Caf\u00e9 因子与收益预测\n", ris)
        self.assertIn("TI  - Cafe\u0301 因子与收益预测\n", ris)
        self.assertEqual(ris.count("ER  -\n"), 2)

    def test_title_candidate_normalization_preserves_distinct_symbols_and_years(self):
        for left, right in (("Risk x²", "Risk x2"), ("Type Ⅰ", "Type I"),
                            ("Café factor", "Cafe factor")):
            with self.subTest(left=left, right=right):
                report, _ = catalog.audit([record(title=left, doi=None),
                                           record(id="r2", title=right)])
                self.assertEqual(report["title_year_candidates"], [])
        report, _ = catalog.audit([record(title="Café factor", doi=None),
                                   record(id="r2", title="Cafe\u0301 factor", year=2025)])
        self.assertEqual(report["title_year_candidates"], [])

    def test_ris_separator_injection_cannot_create_record_or_tag(self):
        attack = "Normal\r\nER  -\nTY  - BOOK\u2028N1  - injected\x85UR  - secret"
        report, prepared = catalog.audit([record(title=attack, authors=[attack], venue=attack, publisher=attack, volume=attack, issue=attack, pages=attack, notes="DO NOT EXPORT", password="DO NOT EXPORT", pdf_path="DO NOT EXPORT")])
        self.assertTrue(report["ok"])
        lines = catalog.render_ris(prepared).splitlines()
        self.assertEqual(sum(line.startswith("TY  -") for line in lines), 1)
        self.assertEqual(sum(line.startswith("ER  -") for line in lines), 1)
        self.assertEqual(sum(line.startswith("UR  -") for line in lines), 1)
        self.assertFalse(any(line.startswith("N1  -") for line in lines))
        self.assertNotIn("DO NOT EXPORT", "\n".join(lines))

    def test_urls_with_credentials_or_secrets_are_not_exported(self):
        for url in ("https://user:secret@example.org/paper", "https://example.org/paper?token=secret", "https://example.org/paper?Signature=secret", "https://example.org/paper#secret", "file:///secret", "https://example.org/paper\nN1  - secret", "https://example.org/paper;jsessionid=secret", "https://example.org/paper%3Bjsessionid%3Dsecret", "https://example.org/token/secret/paper", "https://example.org/paper?id=https%3A%2F%2Fexample.org%2F%3Ftoken%3Dsecret"):
            with self.subTest(url=url):
                report, prepared = catalog.audit([record(official_url=url)])
                self.assertTrue(report["ok"])
                self.assertIn("url_omitted", [issue["code"] for issue in report["records"][0]["issues"]])
                self.assertNotIn("secret", json.dumps(report))
                self.assertNotIn("secret", catalog.render_ris(prepared))
                self.assertIn("UR  - https://doi.org/10.1234/abc", catalog.render_ris(prepared))
        self.assertEqual(catalog.safe_url("https://example.org/article?id=123&lang=en"), "https://example.org/article?id=123&lang=en")

    def test_real_official_urls_without_queries_are_preserved(self):
        urls = ["https://academic.oup.com/rfs/article/33/5/2223/5758276", "https://tjyj.cbpt.cnki.net/portal/journal/portal/client/paper/3339f8cc1fe6f6e98108476417e6495a"]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(catalog.safe_url(url), url)
                report, prepared = catalog.audit([record(official_url=url)])
                self.assertTrue(report["ok"])
                self.assertNotIn("url_omitted", [issue["code"] for issue in report["records"][0]["issues"]])
                self.assertIn("UR  - " + url + "\n", catalog.render_ris(prepared))

    def test_doi_url_query_is_not_misread_as_suffix(self):
        report, _ = catalog.audit([record(doi="https://doi.org/10.1234/abc?token=secret")])
        self.assertFalse(report["ok"])
        self.assertNotIn("secret", json.dumps(report))

    def test_required_fields_and_duplicate_ids(self):
        report, _ = catalog.audit([record(), record(title="", year=True, authors=[]), "invalid"])
        self.assertFalse(report["ok"])
        self.assertIn("duplicate_id", [issue["code"] for issue in report["records"][0]["issues"]])

    def test_export_exclusive_utf8_source_read_only_and_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "records.json", root / "export.ris"
            data = json.dumps({"records": [record()]}, ensure_ascii=False).encode("utf-8")
            source.write_bytes(data)
            first = subprocess.run([sys.executable, str(SCRIPT), "ris", str(source), str(output)], capture_output=True, text=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(json.loads(first.stdout)["exported_records"], 1)
            content = output.read_bytes()
            self.assertIn("张, 三", content.decode("utf-8"))
            second = subprocess.run([sys.executable, str(SCRIPT), "ris", str(source), str(output)], capture_output=True, text=True)
            self.assertEqual(second.returncode, 2)
            self.assertEqual(output.read_bytes(), content)
            self.assertEqual(source.read_bytes(), data)
            with self.assertRaises(FileExistsError):
                catalog.export_ris([record()], source)
            self.assertEqual(source.read_bytes(), data)
            check = subprocess.run([sys.executable, str(SCRIPT), "audit", str(source)], capture_output=True, text=True)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertFalse(json.loads(check.stdout)["source_authenticity_verified"])

    def test_list_input_and_invalid_json_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "records.json"
            source.write_text(json.dumps([record()]), encoding="utf-8")
            self.assertEqual(catalog.load_records(source), [record()])
            source.write_text("secret invalid json", encoding="utf-8")
            check = subprocess.run([sys.executable, str(SCRIPT), "audit", str(source)], capture_output=True, text=True)
            self.assertEqual(check.returncode, 2)
            self.assertFalse(json.loads(check.stdout)["ok"])
            self.assertNotIn("secret", check.stdout + check.stderr)


if __name__ == "__main__":
    unittest.main()
