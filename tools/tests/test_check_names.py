"""The name check, tried on a throwaway repo with invented names.    python3 -m unittest discover -s tools/tests"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import check_names as cn  # noqa: E402

LISTS = {
    "pe/private/inputs/known_names.txt": "Larkmoor Capital  # invented\nButton\nQZ Limited\nHarbour Light Ltd\nGreenlisted Search\n",
    "pe/private/inputs/allowed_names.txt": "Greenlisted Search\n",
    "ch/private/inputs/firms.csv": "firm,kind,pattern\nOakvane,PE,\\boakvane\\b\n",
    "ch/private/inputs/target_fund.json": json.dumps({"label": "ZZQ", "search_terms": ["ZZQ Equity"], "owner_patterns": ["\\bzzq\\b"]}),
    "ch/private/inputs/target_portfolio.txt": "Fernbyte|Fern Labs;Tidewell\n",
    "ch/private/inputs/target_companies.json": json.dumps({"Mossgate": {"companies": ["99123456"]}}),
    "shared/private/data/data_ads.jsonl": json.dumps({"employer": "Pinecrest Foods Ltd"}) + "\n",
    "shared/private/data/employers.jsonl": json.dumps({"employer": "Pinecrest Foods", "company": "PINECREST FOODS LTD", "number": "99654321"}) + "\n",
}


class CheckNames(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
        self.repo = self.tmp / "repo"
        (self.repo / "tools").mkdir(parents=True)
        shutil.copy(TOOLS / "check_names.py", self.repo / "tools")
        for path, text in LISTS.items():
            self.write(path, text)
        self.write(".gitignore", "private/\n.env\n")
        self.write(".env", "KEY=sup3rsecretvalue\n")
        self.git("init", "-q", "-b", "main")
        self.git("init", "-q", "--bare", str(self.tmp / "remote"))
        self.git("remote", "add", "origin", str(self.tmp / "remote"))
        self.run_ok([sys.executable, "tools/check_names.py", "--install"])
        self.git("add", ".")
        self.git("commit", "-qm", "start")

    def write(self, path, text):
        f = self.repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(text) if isinstance(text, bytes) else f.write_text(text)

    def run_(self, args):
        return subprocess.run(args, cwd=self.repo, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)

    def run_ok(self, args):
        r = self.run_(args)
        self.assertEqual(r.returncode, 0, r.stdout)
        return r.stdout

    def git(self, *args):
        return self.run_ok(["git", *args])

    def commit(self, path, text, message="change", *options):
        self.write(path, text)
        self.run_(["git", "add", "-f", path])
        r = self.run_(["git", "commit", "-qm", message, *options])
        self.run_(["git", "reset", "-q"])
        return r

    def blocked(self, r, why):
        self.assertNotEqual(r.returncode, 0, "should have been blocked")
        self.assertIn(why, r.stdout)

    def test_names_are_blocked_however_they_are_written(self):
        for text in ("Larkmoor Capital", "LARKMOOR CAPITAL LLP", "larkmoor-capital.html", "larkmoor_capital", "owned by Oakvane.", "zzq",
                     "Fern  Labs", "Pinecrest Foods", "QZ Limited", "Harbour Light", "no. 99123456", "99654321"):
            with self.subTest(text):
                self.blocked(self.commit("a.md", text + "\n"), "BLOCKED")

    def test_ordinary_text_passes(self):
        for text in ("press the button", "Larkmoor", "a harbour with light", "Greenlisted Search", "zzqx", "199123456"):
            with self.subTest(text):
                r = self.commit("a.md", text + "\n")
                self.assertEqual(r.returncode, 0, r.stdout)

    def test_ordinary_word_names_only_warn(self):
        r = self.commit("a.md", "Button and QZ\n")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("maybe a name: Button", r.stdout)
        self.assertIn("maybe a name: QZ", r.stdout)

    def test_message_and_file_name(self):
        self.blocked(self.commit("a.md", "fine\n", "add Oakvane"), "commit message")
        self.blocked(self.commit("oakvane.md", "fine\n"), "file name")

    def test_notebook_results(self):
        nb = {"cells": [{"cell_type": "code", "source": ["1"], "outputs": [{"text": "1"}]}]}
        self.blocked(self.commit("a.ipynb", json.dumps(nb)), "results")
        nb["cells"][0]["outputs"] = []
        self.assertEqual(self.commit("a.ipynb", json.dumps(nb)).returncode, 0)

    def test_private_places_secrets_and_unreadable_files(self):
        self.blocked(self.commit("x/private/a.md", "fine\n"), "private location")
        r = self.commit("a.md", "sup3rsecretvalue\n")
        self.blocked(r, "a value from .env")
        self.assertNotIn("sup3rsecretvalue", r.stdout)
        self.blocked(self.commit("a.md", "https://dbc-" + "12345678-abcd.cloud\n"), "workspace address")
        self.blocked(self.commit("a.xlsx", b"PK\x03\x04\x00\xff"), "plain text")

    def test_checks_what_is_staged_not_what_is_on_disk(self):
        self.write("a.md", "Oakvane\n")
        self.git("add", "a.md")
        self.write("a.md", "clean\n")
        self.blocked(self.run_(["git", "commit", "-qm", "x"]), "Oakvane")

    def test_missing_list_blocks(self):
        (self.repo / "ch/private/inputs/firms.csv").unlink()
        self.blocked(self.commit("a.md", "fine\n"), "missing or out of reach")

    def test_missing_tool_blocks(self):
        (self.repo / "tools/check_names.py").unlink()
        self.blocked(self.commit("a.md", "fine\n"), "not on this branch")

    def test_push_catches_a_commit_that_skipped_the_hooks_even_if_later_removed(self):
        self.git("push", "-q", "origin", "main")
        self.assertEqual(self.commit("a.md", "Oakvane\n", "x", "--no-verify").returncode, 0)
        self.assertEqual(self.commit("a.md", "clean\n", "y").returncode, 0)
        self.blocked(self.run_(["git", "push", "origin", "main"]), "Oakvane")

    def test_clean_push_and_branch_name(self):
        self.git("push", "-q", "origin", "main")
        self.git("push", "-q", "origin", "main:tidy")
        self.blocked(self.run_(["git", "push", "origin", "main:oakvane"]), "branch name")


if __name__ == "__main__":
    unittest.main()
