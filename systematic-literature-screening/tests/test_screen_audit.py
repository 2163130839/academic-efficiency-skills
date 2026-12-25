import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "screen_audit.py"
spec = importlib.util.spec_from_file_location("screen_audit", SCRIPT)
screen_audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(screen_audit)


class ScreenAuditTests(unittest.TestCase):
    def protocol(self):
        return {
            "version": "v-test",
            "research_question": "synthetic question",
            "databases": ["SyntheticIndex"],
            "fields": ["title", "abstract"],
            "date_from": 2015,
            "date_to": 2026,
            "languages": ["en"],
            "query": "adult nutrient",
            "searched_on": "2026-12-24",
        }

    def criterion_input(self, records, include=None, exclude=None):
        return {
            "protocol": self.protocol(),
            "include_criteria": include if include is not None else [
                {"code": "INC-POP", "description": "adult", "keywords_any": ["adult"], "keywords_all": []},
                {"code": "INC-TOPIC", "description": "nutrient", "keywords_any": ["nutrient"], "keywords_all": []},
            ],
            "exclude_criteria": exclude if exclude is not None else [],
            "records": records,
        }

    def record(self, record_id, title="Synthetic adult nutrient study", abstract="Synthetic adult nutrient evidence.", **extra):
        value = {
            "id": record_id,
            "title": title,
            "abstract": abstract,
            "doi": f"10.1000/{record_id}",
            "year": 2020,
            "language": "en",
            "source": "SyntheticIndex",
            "version_type": "journal",
        }
        value.update(extra)
        return value

    def by_id(self, result, record_id):
        return next(record for record in result["records"] if record["id"] == record_id)

    def test_normalize_doi_removes_url_whitespace_and_case(self):
        self.assertEqual(
            screen_audit.normalize_doi(" HTTPS://doi.org/10.1000/ AbC-1 "),
            "10.1000/abc-1",
        )

    def test_doi_duplicate_is_marked_and_basis_is_preserved(self):
        first = self.record("r1", abstract="Full synthetic adult nutrient abstract.", doi="10.1000/dup")
        second = self.record("r2", title="Different export title", abstract="", doi="https://doi.org/10.1000/DUP")
        result = screen_audit.audit_snapshot(self.criterion_input([first, second]))
        self.assertEqual(result["audit"]["after_dedup"], 1)
        self.assertEqual(self.by_id(result, "r2")["duplicate_of"], "r1")
        self.assertEqual(result["dedup_groups"][0]["match_basis"], ["doi_match"])

    def test_title_duplicate_marks_preprint_journal_variants_and_doi_warning(self):
        preprint = self.record("pre", title="Synthetic Title: A Study", doi="10.1000/pre", version_type="preprint")
        journal = self.record("journal", title="Synthetic Title A Study", doi="10.1000/journal", version_type="journal")
        result = screen_audit.audit_snapshot(self.criterion_input([preprint, journal]))
        group = result["dedup_groups"][0]
        self.assertEqual(group["match_basis"], ["title_match"])
        self.assertEqual(group["version_variants"], ["journal", "preprint"])
        self.assertIn("doi_conflict", group["warning"])
        self.assertIn("doi_conflict", self.by_id(result, "pre")["warning"])

    def test_exclusion_is_checked_before_include(self):
        criteria = [{"code": "EXC-ANIMAL", "description": "animal", "keywords_any": ["animal"], "keywords_all": []}]
        item = self.record("animal", title="Synthetic adult animal nutrient study", abstract="Animal evidence about adult nutrient exposure.")
        result = screen_audit.audit_snapshot(self.criterion_input([item], exclude=criteria))
        screened = self.by_id(result, "animal")
        self.assertEqual(screened["decision"], "exclude")
        self.assertIn("EXC-ANIMAL", screened["reason_codes"])
        self.assertNotIn("INC-POP", screened["reason_codes"])

    def test_include_requires_all_include_criteria(self):
        item = self.record("included")
        result = screen_audit.audit_snapshot(self.criterion_input([item]))
        screened = self.by_id(result, "included")
        self.assertEqual(screened["decision"], "include")
        self.assertEqual(screened["reason_codes"], ["INC-POP", "INC-TOPIC"])

    def test_missing_include_criterion_is_exclusion_with_miss_code(self):
        item = self.record(
            "missing",
            title="Synthetic adult study",
            abstract="This synthetic adult-only observation lacks the topic term.",
        )
        result = screen_audit.audit_snapshot(self.criterion_input([item]))
        screened = self.by_id(result, "missing")
        self.assertEqual(screened["decision"], "exclude")
        self.assertIn("MISS-INC-TOPIC", screened["reason_codes"])

    def test_missing_abstract_needs_manual_review_when_title_cannot_finish_criteria(self):
        item = self.record("no-abstract", title="Synthetic adult record", abstract="")
        result = screen_audit.audit_snapshot(self.criterion_input([item]))
        screened = self.by_id(result, "no-abstract")
        self.assertEqual(screened["decision"], "manual_review")
        self.assertIn("NEED-ABSTRACT", screened["reason_codes"])
        self.assertEqual(screened["evidence_sentence"], "unknown")

    def test_date_and_language_are_direct_exclusions(self):
        old = self.record("old", title="Synthetic old record", year=2010)
        french = self.record("french", title="Synthetic French record", language="fr")
        result = screen_audit.audit_snapshot(self.criterion_input([old, french]))
        self.assertIn("EXC-DATE", self.by_id(result, "old")["reason_codes"])
        self.assertIn("EXC-LANG", self.by_id(result, "french")["reason_codes"])
        self.assertEqual(self.by_id(result, "old")["decision"], "exclude")
        self.assertEqual(self.by_id(result, "french")["decision"], "exclude")

    def test_evidence_sentence_is_an_exact_abstract_substring(self):
        abstract = "A neutral opening sentence. This synthetic adult nutrient result is the hit. A final sentence."
        item = self.record("evidence", abstract=abstract)
        result = screen_audit.audit_snapshot(self.criterion_input([item]))
        sentence = self.by_id(result, "evidence")["evidence_sentence"]
        self.assertEqual(sentence, "This synthetic adult nutrient result is the hit.")
        self.assertIn(sentence, abstract)

    def test_cohen_kappa_uses_three_screening_categories(self):
        records = [
            {"reviewer_a": "include", "reviewer_b": "include"},
            {"reviewer_a": "include", "reviewer_b": "include"},
            {"reviewer_a": "exclude", "reviewer_b": "exclude"},
            {"reviewer_a": "exclude", "reviewer_b": "maybe"},
        ]
        agreement = screen_audit.compute_agreement(records)
        self.assertEqual(agreement["n"], 4)
        self.assertAlmostEqual(agreement["agreement_rate"], 0.75)
        self.assertAlmostEqual(agreement["kappa"], 0.6)

    def test_conflict_type_and_arbitration(self):
        resolved = self.record("resolved", reviewer_a="include", reviewer_b="exclude", arbitration="include")
        pending = self.record("pending", title="Synthetic pending record", reviewer_a="exclude", reviewer_b="maybe", arbitration=None)
        result = screen_audit.audit_snapshot(self.criterion_input([resolved, pending]))
        resolved_output = self.by_id(result, "resolved")
        pending_output = self.by_id(result, "pending")
        self.assertEqual(resolved_output["conflict"]["conflict_type"], "include_vs_exclude")
        self.assertEqual(resolved_output["final_decision"], "include")
        self.assertEqual(pending_output["conflict"]["conflict_type"], "exclude_vs_maybe")
        self.assertEqual(pending_output["final_decision"], "pending_arbitration")
        self.assertEqual(result["audit"]["pending_arbitration"], 1)

    def test_audit_counts_close_after_dedup(self):
        result = screen_audit.audit_snapshot(json.loads((ROOT / "examples" / "example-input.json").read_text(encoding="utf-8")))
        audit = result["audit"]
        self.assertEqual(audit["input_count"], 9)
        self.assertEqual(audit["duplicates_removed"], 2)
        self.assertEqual(audit["after_dedup"], 7)
        self.assertEqual(audit["included"], 2)
        self.assertEqual(audit["excluded"], 3)
        self.assertEqual(audit["manual_review"], 2)
        self.assertTrue(audit["closure_check"])

    def test_cli_bad_input_returns_nonzero_and_stderr_reason(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_text("{}", encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(SCRIPT), "--input", str(path)],
                text=True,
                capture_output=True,
                check=False,
            )
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("protocol", completed.stderr)


if __name__ == "__main__":
    unittest.main()
