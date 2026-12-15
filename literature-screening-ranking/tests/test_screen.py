import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import screen


def normalize_records(rows):
    return [screen.normalize_record(row, index) for index, row in enumerate(rows, 1)]


class InputParsingTests(unittest.TestCase):
    def test_loads_csv_records_and_ignores_source_comment(self):
        csv_text = (
            "# synthetic source note\n"
            "Title,Year,DOI,Abstract\n"
            '"Quantum lesson",2024,10.1234/example.1,"A short abstract."\n'
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "records.csv"
            path.write_text(csv_text, encoding="utf-8")
            records = screen.load_records(path)

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["title"], "Quantum lesson")
        self.assertEqual(records[0]["year"], 2024)
        self.assertEqual(records[0]["doi"], "10.1234/example.1")

    def test_loads_json_records_and_marks_missing_fields_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "records.json"
            path.write_text(
                json.dumps({"records": [{"title": "Battery study", "year": 2025}]}),
                encoding="utf-8",
            )
            records = screen.load_records(path)

        self.assertEqual(records[0]["title"], "Battery study")
        self.assertEqual(records[0]["year"], 2025)
        self.assertEqual(records[0]["doi"], screen.UNKNOWN)
        self.assertEqual(records[0]["abstract"], screen.UNKNOWN)
        self.assertEqual(records[0]["authors"], screen.UNKNOWN)

    def test_parses_bibtex_with_nested_braces(self):
        bibtex = """@article{nested,
  title = {{scRNA-seq} Quality Control with Nested {RNA} Labels},
  year = {2025},
  abstract = {A {nested phrase} remains intact.}
}
"""
        records = screen.parse_bibtex(bibtex)

        self.assertEqual(len(records), 1)
        self.assertEqual(
            records[0]["title"],
            "{scRNA-seq} Quality Control with Nested {RNA} Labels",
        )
        self.assertEqual(records[0]["abstract"], "A {nested phrase} remains intact.")


class ScreeningTests(unittest.TestCase):
    def test_deduplicates_normalized_dois_and_matching_titles(self):
        records = normalize_records(
            [
                {"title": "DOI export one", "doi": "https://doi.org/10.1234/ABC"},
                {"title": "DOI export two", "doi": "doi:10.1234/abc"},
                {"title": "Title match: Study!"},
                {"title": "title match study"},
            ]
        )

        unique, merges, warnings = screen.deduplicate(records)

        self.assertEqual(len(unique), 2)
        self.assertEqual(len(merges), 2)
        self.assertCountEqual(
            [merge["match_methods"] for merge in merges], [["doi"], ["title"]]
        )
        self.assertEqual(warnings, [])

    def test_exclude_keyword_and_year_rules_exclude_matching_records(self):
        config = screen.build_config(
            {
                "exclude_keywords": ["editorial"],
                "year_min": 2020,
            }
        )
        records = normalize_records(
            [
                {"title": "Editorial on quantum learning", "year": 2022, "abstract": "Editorial."},
                {"title": "Old quantum study", "year": 2018, "abstract": "A study."},
            ]
        )

        first_rules, _, _ = screen.evaluate_rules(records[0], config)
        second_rules, _, _ = screen.evaluate_rules(records[1], config)
        first_status = {rule["rule"]: rule["status"] for rule in first_rules}
        second_status = {rule["rule"]: rule["status"] for rule in second_rules}

        self.assertEqual(first_status["exclude_keywords"], "excluded")
        self.assertEqual(second_status["year"], "excluded")

    def test_higher_keyword_relevance_ranks_first(self):
        config = screen.build_config(
            {
                "include_keywords": ["alpha", "beta", "gamma"],
                "weights": {
                    "keyword_relevance": 1,
                    "year_recency": 0,
                    "type_quality": 0,
                    "sample_size": 0,
                    "abstract_completeness": 0,
                },
                "thresholds": {"A": 0, "B": 0, "C": 0},
            }
        )
        records = normalize_records(
            [
                {"title": "Alpha study", "abstract": "A study."},
                {"title": "Alpha beta gamma study", "abstract": "A study."},
            ]
        )

        report = screen.screen_records(records, config)

        self.assertEqual(report["records"][0]["title"], "Alpha beta gamma study")
        self.assertGreater(report["records"][0]["score"], report["records"][1]["score"])

    def test_score_breakdown_contributions_sum_to_total(self):
        config = screen.build_config(
            {"include_keywords": ["quantum", "teaching"], "reference_year": 2026}
        )
        record = normalize_records(
            [
                {
                    "title": "Quantum teaching study",
                    "year": 2024,
                    "abstract": "This study evaluates quantum teaching.",
                    "type": "experimental study",
                    "sample_size": 40,
                }
            ]
        )

        result = screen.screen_records(record, config)["records"][0]
        contribution_sum = sum(
            result["score_breakdown"][dimension] for dimension in screen.DIMENSIONS
        )

        self.assertAlmostEqual(contribution_sum, result["score"], delta=1e-6)
        self.assertEqual(result["score_breakdown"]["total"], result["score"])

    def test_evidence_sentence_is_extracted_from_abstract(self):
        evidence = screen.evidence_sentence(
            "The first sentence is general. This study measures qubit learning. The last sentence is unrelated.",
            ["qubit"],
        )

        self.assertEqual(evidence, "This study measures qubit learning.")

    def test_assigns_all_grades_at_threshold_boundaries(self):
        thresholds = {"A": 75, "B": 50, "C": 20}

        self.assertEqual(screen.assign_grade(75, thresholds), "A")
        self.assertEqual(screen.assign_grade(50, thresholds), "B")
        self.assertEqual(screen.assign_grade(20, thresholds), "C")
        self.assertEqual(screen.assign_grade(19.999, thresholds), "excluded")

    def test_audit_counts_are_conserved_across_deduplication_and_exclusion(self):
        config = screen.build_config(
            {"include_keywords": ["alpha"], "year_min": 2020}
        )
        records = normalize_records(
            [
                {"title": "Alpha study", "year": 2024, "doi": "10.1234/a"},
                {"title": "Alpha study export", "year": 2024, "doi": "10.1234/A"},
                {"title": "Alpha old study", "year": 2018, "doi": "10.1234/b"},
                {"title": "Alpha later study", "year": 2022, "doi": "10.1234/c"},
            ]
        )

        meta = screen.screen_records(records, config)["meta"]

        self.assertEqual(meta["input_count"], 4)
        self.assertEqual(meta["duplicates_removed"], 1)
        self.assertEqual(meta["deduplicated_count"], 3)
        self.assertEqual(meta["excluded_count"], 1)
        self.assertEqual(sum(meta["grade_counts"].values()), meta["deduplicated_count"])
        self.assertEqual(
            meta["input_count"],
            meta["duplicates_removed"] + meta["excluded_count"] + meta["candidate_count"],
        )
        self.assertTrue(meta["steps"][-1]["conservation_passed"])
        for step in meta["steps"][:-1]:
            self.assertEqual(step["input_count"], step["removed_count"] + step["output_count"])


if __name__ == "__main__":
    unittest.main()
