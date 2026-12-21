import unittest
from pathlib import Path

from app.tools import CalculatorError, DocumentSearch, calculate, extract_math_expression

DOCS = Path(__file__).resolve().parent.parent / "data" / "docs"


class CalculatorTests(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(calculate("2 + 3 * 4"), 14)
        self.assertEqual(calculate("(1200 / 12) * 0.18"), 18)
        self.assertEqual(calculate("sqrt(81)"), 9)

    def test_rejects_code_and_division_by_zero(self):
        with self.assertRaises(CalculatorError):
            calculate("__import__('os').system('echo hi')")
        with self.assertRaises(CalculatorError):
            calculate("1 / 0")

    def test_extract_expression_from_task(self):
        self.assertEqual(extract_math_expression("What is 45 * 12 plus tax?"), "45 * 12")
        self.assertIsNone(extract_math_expression("Explain membership billing"))


class DocumentSearchTests(unittest.TestCase):
    def setUp(self):
        self.search = DocumentSearch(DOCS)

    def test_finds_relevant_document_first(self):
        hits = self.search.search("membership billing payment webhooks idempotent")
        self.assertTrue(hits)
        self.assertEqual(hits[0].source, "membership-billing.md")
        self.assertGreater(hits[0].score, 0.5)
        self.assertIn("webhook", hits[0].snippet.lower())

    def test_no_match_returns_empty(self):
        self.assertEqual(self.search.search("quantum chromodynamics lattice gauge"), [])


if __name__ == "__main__":
    unittest.main()
