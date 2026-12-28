"""Companies House scripts on invented data, without the network.    python3 -m unittest discover -s ch/tests"""
import gzip
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import api  # noqa: E402
import owners  # noqa: E402
import register  # noqa: E402


def record(company, name="", num="", **more):
    return {"company_number": company, "data": {"kind": "corporate-entity-person-with-significant-control", "name": name,
                                                "identification": {"registration_number": num}, "notified_on": "2026-01-01", **more}}


class Api(unittest.TestCase):
    def test_numbers_are_cleaned(self):
        for raw, want in ((" 123 456 ", "00123456"), ("oc301234", "OC301234"), ("n/a", ""), (None, ""), ("123456789", "")):
            self.assertEqual(api.number(raw), want)

    def test_people_are_never_named(self):
        o = api.owner({"kind": "individual-person-with-significant-control", "name": "A Person"})
        self.assertEqual(o, {"kind": "individual"})


class Below(unittest.TestCase):
    def test_lists_every_level_once_even_in_a_circle(self):
        down = {"A": [("B", "2025"), ("C", "2024")], "B": [("D", "2026")], "D": [("A", "2026"), ("C", "2026")]}
        self.assertEqual(owners.below("A", down), [(1, "C", "2024"), (1, "B", "2025"), (2, "D", "2026")])

    def test_ended_ownership_is_left_out(self):
        with tempfile.TemporaryDirectory() as d:
            with gzip.open(Path(d) / "part01.jsonl.gz", "wt") as f:
                for r in (record("00000002", "Top Ltd", "1"), record("00000003", "Top Ltd", "1", ceased_on="2026-02-01")):
                    f.write(json.dumps(r) + "\n")
            down, names = owners.links(d)
        self.assertEqual((down, names), ({"00000001": [("00000002", "2026-01-01")]}, {"00000001": "Top Ltd"}))


class Register(unittest.TestCase):
    def test_people_are_dropped_from_the_register(self):
        person = {"company_number": "00000009", "data": {"kind": "individual-person-with-significant-control", "name": "A Person"}}
        with tempfile.TemporaryDirectory() as d:
            def fetch(name, dest):
                with zipfile.ZipFile(dest, "w") as z:
                    z.writestr("x.txt", "\n".join(map(json.dumps, (person, record("00000002", "Top Ltd", "1")))))
            real, register.fetch = register.fetch, fetch
            self.addCleanup(setattr, register, "fetch", real)
            got = register.owners_part("p.zip", Path(d) / "part01.jsonl.gz")
            with gzip.open(Path(d) / "part01.jsonl.gz", "rt") as f:
                text = f.read()
        self.assertEqual((got["records"], got["kept"]), (2, 1))
        self.assertNotIn("A Person", text)

    def test_company_list_keeps_live_owned_companies_and_every_industry_on_request(self):
        head = "CompanyName, CompanyNumber,CompanyStatus,IncorporationDate,Accounts.AccountCategory," + ",".join(f"SICCode.SicText_{i}" for i in range(1, 5))
        rows = ["SOFT LTD,00000001,Active,01/02/2020,SMALL,62012 - Software,,,", "FOOD LTD,00000002,Active,01/02/2020,SMALL,56101 - Restaurants,,,",
                "GONE LTD,00000003,Liquidation,01/02/2020,SMALL,62012 - Software,,,", "FREE LTD,00000004,Active,01/02/2020,SMALL,62012 - Software,,,"]

        def fetch(name, dest):
            with zipfile.ZipFile(dest, "w") as z:
                z.writestr("x.csv", "\n".join([head, *rows]))
        real, register.fetch = register.fetch, fetch
        self.addCleanup(setattr, register, "fetch", real)
        wanted = {"00000001", "00000002", "00000003"}
        for every, want in ((False, ["SOFT LTD"]), (True, ["SOFT LTD", "FOOD LTD"])):
            self.assertEqual([k["name"] for k in register.tech_part("c.zip", wanted, every)[1]], want)


if __name__ == "__main__":
    unittest.main()
