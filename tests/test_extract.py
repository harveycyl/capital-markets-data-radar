"""Fixture tests for the extraction rules. Run: python3 -m unittest discover -s tests"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from radar.extract import extract  # noqa: E402
from radar.normalise import clean_html, strip_pii  # noqa: E402

FIXTURES = json.loads((ROOT / "tests" / "fixtures" / "ads.json").read_text())


class TestFixtures(unittest.TestCase):
    def test_fixtures(self):
        for case in FIXTURES:
            f = extract({"jobId": 1, "_has_details": True, **case["ad"]})
            for k, v in case["expect"].items():
                with self.subTest(case=case["name"], field=k):
                    self.assertEqual(f[k], v)


class TestNormalise(unittest.TestCase):
    def test_strip_pii(self):
        self.assertEqual(strip_pii("Call 07700 900123 or 020 7946 0958, jo@agency.co.uk"), "Call [phone] or [phone], [email]")

    def test_clean_html(self):
        self.assertEqual(clean_html("<p>A &amp; B</p>"), "A & B")


if __name__ == "__main__":
    unittest.main()
