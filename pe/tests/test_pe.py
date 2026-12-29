"""Deals and profiles on an invented register, without the network.    python3 -m unittest discover -s pe/tests"""
import gzip
import json
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import deals as D  # noqa: E402
import pages  # noqa: E402
import profiles as P  # noqa: E402
import sectors  # noqa: E402

SINCE = "2025-06-01"
# number: (name, created, industry codes)
COMPANIES = {
    "10": ("OAK TOPCO LIMITED", "2025-09-01", ["64209"]), "11": ("OAK BIDCO LIMITED", "2025-09-01", ["64209"]),
    "12": ("RIVERTON SOFTWARE LIMITED", "2010-01-01", ["62012"]), "13": ("RIVERTON IP LIMITED", "2012-01-01", ["62012"]),
    "14": ("LATER ADDON LIMITED", "2015-01-01", ["56101"]), "20": ("OLD HOLDING LIMITED", "2016-01-01", ["70100"]),
    "21": ("MOVED INSIDE LIMITED", "2011-01-01", ["70100"]), "30": ("ELM BIDCO LIMITED", "2026-05-01", ["64209"]),
    "40": ("NO GROUP SHOWN LIMITED", "2001-01-01", ["70100"]), "50": ("BOUGHT BEFORE RENAMING LIMITED", "2001-01-01", ["70100"]),
    "60": ("ZEMBLOW BIDCO LIMITED", "2025-10-01", ["64209"]), "61": ("ZEMBLOWE LIMITED", "2005-01-01", ["70100"]),
}
COMPANIES = {k.zfill(8): v for k, v in COMPANIES.items()}
FUND, FUND2, NEW = ("Larkmoor Capital LLP", "OC300001"), ("Larkmoor Fund II LP", "LP300002"), ("Tidewell Fund I LP", "LP300009")


def rec(company, owner, since, ended="", number=None):
    name, num = owner if isinstance(owner, tuple) else (COMPANIES[owner.zfill(8)][0].title(), owner.zfill(8))
    return D.Record(company.zfill(8), name, num if number is None else number, since, ended)


RECORDS = [
    rec("10", FUND, "2025-09-01"), rec("11", "10", "2025-09-01"),
    rec("12", "11", "2025-10-01"), rec("12", ("Old Parent Ltd", "00000099"), "2016-04-06", "2025-10-01"), rec("13", "12", "2016-04-06"),
    rec("14", "11", "2026-03-01"),
    rec("20", FUND, "2018-01-01"), rec("21", FUND, "2018-01-01", "2025-12-01"), rec("21", "20", "2025-12-01"),
    rec("30", FUND2, "2026-05-02"), rec("40", FUND, "2026-02-01", number=""), rec("50", ("Former Name LLP", "OC300001"), "2026-02-01"),
    rec("60", NEW, "2025-10-05"), rec("61", "60", "2025-11-01"),
]


class Deals(unittest.TestCase):
    def setUp(self):
        self.reg = D.Register(RECORDS, COMPANIES)
        self.own, direct = D.vehicles(self.reg, r"^larkmoor\b")
        self.first = D.came_in(self.reg, direct)
        self.found = {self.reg.name(d["company"]): d for g in D.groups(self.reg, self.own, direct, r"^larkmoor\b") for d in D.deals(self.reg, g, self.first, SINCE)}

    def test_kinds(self):
        self.assertEqual({k: v["kind"] for k, v in self.found.items()}, {
            "RIVERTON SOFTWARE LIMITED": "new investment", "LATER ADDON LIMITED": "add-on",
            "ELM BIDCO LIMITED": "set up, nothing bought yet", "NO GROUP SHOWN LIMITED": "bought, group unclear",
            "BOUGHT BEFORE RENAMING LIMITED": "bought, group unclear"})     # the firm's number counts, whatever name was used

    def test_details(self):
        d = self.found["RIVERTON SOFTWARE LIMITED"]
        self.assertEqual((d["date"], self.reg.name(d["buyer"]), d["sellers"]), ("2025-10-01", "OAK BIDCO LIMITED", ["Old Parent Ltd"]))

    def test_a_subsidiary_dates_from_when_its_parent_was_bought(self):
        self.assertEqual(self.first["00000013"], "2025-10-01")

    def test_a_move_inside_the_firm_is_not_a_deal(self):
        self.assertEqual(self.first["00000021"], "2018-01-01")

    def test_an_add_on_after_the_firm_swaps_its_own_entity_is_found(self):
        rows = [rec("10", FUND, "2025-09-01", "2025-10-01"), rec("10", FUND2, "2025-10-01"), rec("11", "10", "2025-09-01"),
                rec("12", "11", "2025-10-01"), rec("14", "12", "2026-03-01")]
        reg = D.Register(rows, COMPANIES)
        own, direct = D.vehicles(reg, "^larkmoor")
        first = D.came_in(reg, direct)
        self.assertEqual((first["00000010"], first["00000014"]), ("2025-09-01", "2026-03-01"))
        found = [d for g in D.groups(reg, own, direct, "^larkmoor") for d in D.deals(reg, g, first, SINCE)]
        self.assertEqual([(d["kind"], d["company"]) for d in found], [("new investment", "00000012"), ("add-on", "00000014")])

    def test_businesses_under_one_nominee_are_separate_investments(self):
        names = {**COMPANIES, "00000070": ("LARK NOMINEES LIMITED", "2010-01-01", [])}
        rows = [rec("70", FUND, "2016-04-06")] + [D.Record(c, "Lark Nominees Limited", "00000070", since, "") for c, since in (("00000040", "2018-01-01"), ("00000011", "2025-09-01"))]
        rows.append(rec("12", "11", "2025-10-01"))
        reg = D.Register(rows, names)
        own, direct = D.vehicles(reg, "^larkmoor")
        found = [d for g in D.groups(reg, own, direct, "^larkmoor") for d in D.deals(reg, g, D.came_in(reg, direct), SINCE)]
        self.assertEqual([(d["kind"], d["company"]) for d in found], [("new investment", "00000012")])

    def test_a_link_that_ended_first_does_not_count(self):
        reg = D.Register([rec("20", FUND, "2017-01-01", "2019-01-01"), rec("21", "20", "2020-01-01")], COMPANIES)
        self.assertNotIn("00000021", D.came_in(reg, D.vehicles(reg, "^larkmoor")[1]))

    def test_a_mistyped_number_does_not_pull_in_strangers(self):
        rows = [rec("20", ("Larkmoor Capital LLP", "00000000"), "2018-01-01")] + [rec(c, (f"Stranger {c} Ltd", "00000000"), "2018-01-01") for c in ("40", "50")]
        own, direct = D.vehicles(D.Register(rows, COMPANIES), "^larkmoor")
        self.assertEqual((own, len(direct)), ({}, 1))


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.paths = P.Paths(self.dir / "private")
        for d in ("inputs/portfolio", "rules", "data"):
            (self.paths.private / d).mkdir(parents=True)
        (self.paths.inputs / "firms.csv").write_text("name,status,watch,found_by,pattern,evidence,website,note\nLarkmoor,confirmed PE,yes,added by me,^larkmoor\\b,,,\n")
        self.paths.rules.write_text((HERE / "example" / "fund_rules.json").read_text())
        (self.paths.inputs / "portfolio" / "Larkmoor.csv").write_text("company,formerly\nNew Name,Zemblowe and Other Name\nNothing Like It,\n")
        self.paths.employers.write_text(json.dumps({"employer": "Riverton", "number": "00000012"}) + "\n")
        self.paths.ads.write_text(json.dumps({"employer": "Riverton", "title": "Data Engineer", "posted": "05/12/2025", "url": "u"}) + "\n")
        (self.paths.inputs / "announced.csv").write_text("firm,date,company,what,link\nLarkmoor,2026-05-01,Quillon,agreed to buy Quillon,u\n")
        (self.dir / "reg").mkdir()
        with gzip.open(self.dir / "reg" / "part01.jsonl.gz", "wt") as f:
            for r in RECORDS:
                f.write(json.dumps({"company_number": r.company, "data": {"name": r.owner, "notified_on": r.since, "ceased_on": r.ended or None,
                                    "identification": {"registration_number": r.number, "legal_form": ""}}}) + "\n")
        with gzip.open(self.dir / "all.gz", "wt") as f:
            for n, (name, created, sic) in COMPANIES.items():
                f.write(json.dumps({"number": n, "name": name, "sic": [s + " - x" for s in sic], "incorporated": "/".join(reversed(created.split("-")))}) + "\n")

    def build(self, today="2026-05-31", check=lambda found, old: {(d["company"], d["date"]): "people" for d in found}):
        P.build(self.dir / "reg", self.dir / "all.gz", self.paths, today, check)

    def ask(self, sql):
        con = sqlite3.connect(self.paths.db)
        self.addCleanup(con.close)
        return con.execute(sql).fetchall()

    def test_build(self):
        self.build()
        self.assertEqual(self.ask("select name, status, bought_12m, last_deal from firms order by name"),
                         [("Larkmoor", "confirmed PE", 4, "2026-03-01"), ("Tidewell", "candidate", 1, "2025-11-01")])
        self.assertEqual(self.ask("select firm, company, what from signals where kind like '%hires%'"), [("Larkmoor", "RIVERTON SOFTWARE LIMITED", "Data Engineer")])
        self.assertEqual(self.ask("select name from holdings where link <> 'register'"), [("ZEMBLOWE LIMITED",)])
        self.assertIn("RIVERTON SOFTWARE LIMITED", self.paths.names.read_text())

    def test_rebuild_keeps_first_seen_decisions_and_actions(self):
        self.build()
        con = sqlite3.connect(self.paths.db)
        con.execute("update firms set status = 'rejected' where name = 'Tidewell'")
        con.execute("insert into actions values ('2026-05-31', 'Larkmoor', 'x', 'wrote')")
        con.commit()
        con.close()
        self.build(today="2026-06-07")
        self.assertEqual(self.ask("select status, first_seen from firms where name = 'Tidewell'"), [("rejected", "2026-05-31")])
        self.assertEqual(self.ask("select distinct first_seen from deals"), [("2026-05-31",)])
        self.assertEqual(len(self.ask("select * from actions")), 1)
        self.assertEqual(len(list((self.paths.db.parent / "backups").glob("*.db"))), 1)

    def test_exclusions_never_appear(self):
        (self.paths.inputs / "exclusions.txt").write_text("Riverton\nOld Parent\n")
        self.build()
        for table in ("deals", "holdings", "signals"):
            self.assertNotIn("RIVERTON", str(self.ask(f"select * from {table}")))
        (self.paths.inputs / "exclusions.txt").write_text("Old Parent\n")
        self.build()
        self.assertNotIn("Old Parent", str(self.ask("select * from deals")))

    def test_pages(self):
        self.build()
        out = self.dir / "profiles"
        pages.write(self.paths.db, out)
        page = (out / "funds" / "larkmoor.md").read_text()
        self.assertIn("- Agreed to buy Quillon (1 May 2026)", page)
        self.assertIn("Oak Topco → Oak Bidco   created 1 Sep 2025", page)
        self.assertIn("─ Riverton Software   bought 1 Oct 2025", page)
        self.assertIn("Later Addon   add-on 1 Mar 2026", page)
        self.assertIn("Data Engineer", page)
        first = (out / "doc" / "firms-by-size.md").read_text()
        self.assertIn("[Larkmoor](../funds/larkmoor.md)", first)
        self.assertIn("## Revisit now and then", first)          # no fund size given
        waiting = (out / "doc" / "to-review.md").read_text()
        self.assertNotIn("Tidewell", waiting)                       # one purchase is too few to review
        self.assertIn("1 with fewer are left out", waiting)
        self.assertIn("| Tidewell | 3 |", pages.review([{"name": "Tidewell", "bought_12m": 3}], [], {"built": "2026-05-31"}))
        self.assertFalse((out / "funds" / "tidewell.md").exists())

    def funds(self, gbp_m, people=""):
        (self.paths.inputs / "funds.csv").write_text("firm,model,fund,size,gbp_m,closed,source,size_note,invests_in,says,data_people\n"
                                                     f"Larkmoor,yes,Fund II,£{gbp_m}m,{gbp_m},2025,larkmoor.example,,Software and IT,Software only,{people}\n")
        self.build()
        pages.write(self.paths.db, self.dir / "profiles")
        return [(self.dir / "profiles" / f).read_text() for f in ("doc/firms-by-size.md", "doc/companies.md", "funds/larkmoor.md")]

    def test_firms_are_grouped_by_size_then_sector(self):
        firms, companies, page = self.funds(700, "a data lead")
        self.assertIn("| **Software and IT** | [Larkmoor](../funds/larkmoor.md) ★ | £700m Fund II (2025) | Active in data | has a data lead;", firms.split("## Mid: ")[1])
        self.assertIn("Riverton Software", companies.split("## Owned by large firms")[0])
        self.assertIn("- **Where to look:** the firm and its companies", page)

    def test_a_large_firm_is_listed_through_its_companies(self):
        firms, companies, page = self.funds(9000, "a data lead")
        self.assertIn("Companies only", firms.split("## Large: ")[1])
        self.assertNotIn("Riverton Software", companies.split("## Owned by large firms")[0])
        self.assertIn("Riverton Software", companies.split("## Owned by large firms")[1])

    def test_a_second_outside_owner_makes_a_joint_venture(self):
        def owner(name, number):
            return {"owner": name, "owner_number": number, "ended": "", "since": "2020-01-01"}
        rows = [{"number": n, "name": name, "since": "2020-01-01", "created": "2010-01-01", "sector": "", "field": ""} for n, name in (("1", "QUILLON POWER LIMITED"), ("2", "ZEMBLOW LIMITED"))]
        owners = {"1": [owner("Larkmoor Fund II LP", "F"), owner("Fernhill Energy Ltd", "9")],
                  "2": [owner("Larkmoor Fund II LP", "F"), owner("Zemblow Corporation", "8"), owner("Acme Trustees Ltd", "7")]}
        g = pages.Group("Larkmoor", rows, owners, [], [], "2026-05-31")
        self.assertEqual([(n, partner) for _, n, partner in pages.shared({"name": "Larkmoor"}, [g], {"F"})], [("1", "Fernhill Energy")])

    def test_main_field(self):
        soft, care = sectors.field(["70100", "62012"]), sectors.field(["86900"])
        self.assertEqual((soft, care, sectors.field(["70100"])), ("Software and IT", "Healthcare", ""))
        self.assertEqual(sectors.main_field([([soft], True)] * 3 + [([care], True)]), soft)
        self.assertEqual(sectors.main_field([([soft], True)] * 2), sectors.SEVERAL)                 # too few to tell
        self.assertEqual(sectors.main_field([([care], False)] * 9 + [([soft], True)] * 3), soft)     # without a shell: one vote in all

    def test_a_rejected_name_is_listed_with_its_reason_and_not_raised_again(self):
        with open(self.paths.inputs / "firms.csv", "a") as f:
            f.write("Tidewell,rejected,no,Bidco search,^tidewell\\b,,,A property fund\n")
        self.build()
        pages.write(self.paths.db, self.dir / "profiles")
        self.assertEqual(self.ask("select name from firms where status = 'candidate'"), [])
        self.assertIn("| Tidewell | A property fund |", (self.dir / "profiles" / "doc" / "to-review.md").read_text())

    def test_a_fund_for_an_unlisted_firm_stops_the_build(self):
        (self.paths.inputs / "funds.csv").write_text("firm,gbp_m\nMistyped,700\n")
        with self.assertRaises(SystemExit):
            self.build()

    def test_the_page_shows_the_whole_portfolio_with_old_names(self):
        text = "\n".join(pages.owned([{"company": "New Name", "formerly": "Zemblowe"}, {"company": "Nothing Like It", "formerly": ""}]))
        self.assertIn("## Its companies: 2", text)
        self.assertIn("- New Name (FKA Zemblowe)\n- Nothing Like It", text)
        self.assertEqual(P.portfolio_names([{"company": "A", "formerly": "B, C and D"}]), ["A", "B", "C", "D"])

    def test_purchases_before_the_window_are_shown_but_companies_set_up_by_the_firm_are_not(self):
        def group(rows, owners):
            blank = {"sector": "", "field": "", "tech": 0}
            return pages.Group("Larkmoor", [{**blank, "number": n, "name": name, "since": since, "created": made} for n, name, since, made in rows], owners, [], [], "2026-06-01")
        owner = {"owner": "Larkmoor Abroad Inc", "owner_number": "", "since": "2024-03-01", "ended": ""}
        found = pages.earlier([group([("1", "OLD SHOP LIMITED", "2024-03-01", "2001-01-01")], {"1": [owner]}),
                               group([("2", "NEW ARM LIMITED", "2024-03-01", "2024-02-01")], {}),
                               group([("3", "RECENT LIMITED", "2026-03-01", "2001-01-01")], {})], "2025-06-01")
        self.assertEqual([(d, n, who) for d, _, n, who in found], [("2024-03-01", "1", "Larkmoor Abroad Inc")])

    def test_my_wording_changes_the_facts_but_not_my_notes(self):
        self.build()
        words, page = self.dir / "wording.json", self.dir / "profiles" / "funds" / "larkmoor.md"
        words.write_text(json.dumps({"## Activity": "## What is new"}))
        pages.write(self.paths.db, self.dir / "profiles")
        page.write_text(page.read_text() + "## Activity\n")
        pages.write(self.paths.db, self.dir / "profiles", words)
        facts, notes = page.read_text().split(pages.NOTES)
        self.assertIn("## What is new", facts)
        self.assertNotIn("## Activity", facts)
        self.assertIn("## Activity", notes)

    def test_a_structure_checked_by_hand_replaces_the_drawn_one(self):
        self.build()
        mine, page = self.dir / "structure", self.dir / "profiles" / "funds" / "larkmoor.md"
        mine.mkdir()
        pages.write(self.paths.db, self.dir / "profiles", structure=mine)
        self.assertIn("└─", page.read_text().split("## Structure")[1].split("\n## ")[0])
        (mine / "larkmoor.md").write_text("Checked by hand\n")
        pages.write(self.paths.db, self.dir / "profiles", structure=mine)
        self.assertEqual(page.read_text().split("## Structure")[1].split("\n## ")[0].strip(), "Checked by hand")

    def test_purchases_checked_by_hand_are_added_without_double_counting(self):
        self.build()
        mine, page = self.dir / "purchases", self.dir / "profiles" / "funds" / "larkmoor.md"
        mine.mkdir()
        count = lambda: int(re.search(r"\*\*(\d+) purchases?\*\*", page.read_text())[1])  # noqa: E731
        pages.write(self.paths.db, self.dir / "profiles", purchases=mine)
        before = count()
        (mine / "larkmoor.csv").write_text("date,number,company,bought_by,now\n2020-02-03,00000077,Quillhaven,Larkmoor Abroad Inc,dissolved\n"
                                           "2025-10-01,00000012,Riverton Software,Oak Bidco,\n")
        pages.write(self.paths.db, self.dir / "profiles", purchases=mine)
        self.assertEqual(count(), before + 1)
        self.assertIn("| 3 Feb 2020 | [Quillhaven]", page.read_text())

    def test_my_notes_survive_a_rebuild(self):
        self.build()
        page = self.dir / "profiles" / "funds" / "larkmoor.md"
        pages.write(self.paths.db, page.parents[1])
        page.write_text(page.read_text().replace("purchases in 12 months", "old facts") + "Spoke to them in May.\n\n## Another heading\nkept\n")
        pages.write(self.paths.db, page.parents[1])
        text = page.read_text()
        self.assertTrue(text.endswith("## My notes\n\nSpoke to them in May.\n\n## Another heading\nkept\n"))
        self.assertNotIn("old facts", text)
        page.write_text("only my own words")
        pages.write(self.paths.db, page.parents[1])
        self.assertEqual(page.read_text(), "only my own words")

    def test_names_are_readable(self):
        for raw, want in (("OAK (HOLDINGS) LIMITED", "Oak (Holdings)"), ("KERR'S BACK TO WORK LTD", "Kerr's Back to Work"), ("QZ LIMITED", "QZ")):
            self.assertEqual(pages.nice(raw), want)

    def test_a_failed_build_leaves_the_old_database(self):
        self.build()
        before = self.paths.db.read_bytes()

        def fail(*_):
            raise RuntimeError
        with self.assertRaises(RuntimeError):
            self.build(check=fail)
        self.assertEqual(self.paths.db.read_bytes(), before)

    def test_who_left(self):
        person, firm = {"kind": "individual-x", "ceased_on": "2026-01-10"}, {"kind": "corporate-x", "ceased_on": "2026-01-10"}
        for owners, want in (([person, firm], "people"), ([firm], "a company"), ([{"kind": "individual-x"}], "nobody then"), (None, "not checked")):
            self.assertEqual(P.who_left(owners, "2026-01-05"), want)


if __name__ == "__main__":
    unittest.main()
