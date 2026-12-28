#!/usr/bin/env python3
"""Stop real firm names, notebook results and secrets from reaching the public repo. Standard library only.

    python3 tools/check_names.py --install    # once per clone: adds the Git hooks
    python3 tools/check_names.py --all        # check every file Git would publish, committed or not
    python3 tools/check_names.py --history    # check every commit on every branch

The hooks run it on each commit (files, file names, message) and again on each push (every new commit).
The names come from git-ignored lists, so this file holds none. If a list is missing the check fails: it
never passes because it had nothing to look for.

Blocks: a listed name, a notebook with results, a value from .env, a Databricks workspace address, a private path,
        a file it can't read as text.
Warns:  a listed name that is also an ordinary word or very short, because it is often a coincidence.
Can't:  recognise a name that isn't on a list yet.
"""
import csv
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORDS = Path("/usr/share/dict/words")
SUFFIX = re.compile(r"[\s,]+(limited|ltd|llp|lp|plc|inc|group)\.?$", re.I)
PRIVATE_PATH = re.compile(r"(^|/)(private|_archive|data|reports|\.databricks|\.venv)(/|$)|(^|/)\.env$|\.databrickscfg$")
WORKSPACE = re.compile(r"\bdbc-[0-9a-f]{8}-[0-9a-f]{4}\b|\badb-\d{10,}\.\d+\b", re.I)
HOOKS = {"pre-commit": "--staged", "commit-msg": '--message "$1"', "pre-push": "--push"}


# ---------- the private lists ----------

def firm_rules(path):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    return [r["firm"] for r in rows], [r["pattern"] for r in rows]


def fund(path):
    d = json.loads(path.read_text())
    return [d["label"], *d["search_terms"]], d["owner_patterns"]


def cases(path):
    d = json.loads(path.read_text())
    return list(d) + [n for c in d.values() for n in c["companies"]], []


def lines(path):
    """One name per line; # starts a comment; ; and | also separate names."""
    text = "\n".join(l.split("#")[0] for l in path.read_text().splitlines())
    return [n.strip() for n in re.split(r"[\n;|]", text)], []


def records(*fields):
    return lambda path: ([r[f] for r in map(json.loads, path.read_text().splitlines()) for f in fields if r.get(f)], [])


SOURCES = {
    "pe/private/inputs/known_names.txt": lines,
    "ch/private/inputs/firms.csv": firm_rules,
    "ch/private/inputs/target_fund.json": fund,
    "ch/private/inputs/target_portfolio.txt": lines,
    "ch/private/inputs/target_companies.json": cases,
    "shared/private/data/data_ads.jsonl": records("employer"),
    "shared/private/data/employers.jsonl": records("employer", "company", "number"),
}
ALLOW = "pe/private/inputs/allowed_names.txt"       # names that are fine in public, such as the job board itself


class Names:
    """Two sets of patterns: `block` for clear matches, `warn` for names that are ordinary words or very short."""

    def __init__(self, names, patterns=(), allowed=(), words=()):
        allowed = {a.lower() for a in allowed if a}
        block, warn = set(), set()
        for full in {" ".join(n.split()) for n in names if n and len(n.strip()) > 1}:
            core = full
            while SUFFIX.search(core):
                core = SUFFIX.sub("", core)
            if {full.lower(), core.lower()} & allowed:
                continue
            if full != core:
                block.add(full)
            weak = " " not in core and (len(core) < 4 or core.lower() in words)
            (warn if weak else block).add(core)
        self.block = self._any(block, re.I, patterns)
        self.warn = self._any(warn, 0)               # capitals must match, or "button" would warn everywhere
        self.count = len(block | warn)

    @staticmethod
    def _any(names, flags, patterns=()):
        parts = [r"(?<![A-Za-z0-9])" + r"[\s_-]+".join(map(re.escape, re.split(r"[\s_-]+", n))) + r"(?![A-Za-z0-9])"
                 for n in sorted(names, key=lambda n: (-len(n), n))]
        parts += [f"(?:{p})" for p in patterns]
        return re.compile("|".join(parts), flags) if parts else re.compile(r"(?!)")


def load(root=ROOT):
    missing = [s for s in SOURCES if not (root / s).is_file()]
    if missing:
        raise SystemExit("BLOCKED: can't check for real names, because these private lists are missing or out of reach:\n  "
                         + "\n  ".join(missing))
    names, patterns = [], []
    for source, read in SOURCES.items():
        n, p = read(root / source)
        if not any(n):
            raise SystemExit(f"BLOCKED: the private list {source} is empty.")
        names += n
        patterns += p
    allowed = lines(root / ALLOW)[0] if (root / ALLOW).is_file() else []
    words = {w for w in WORDS.read_text().lower().split()} if WORDS.is_file() else set()
    return Names(names, patterns, allowed, words)


def secrets(root=ROOT):
    env = root / ".env"
    pairs = [l.split("=", 1) for l in env.read_text().splitlines() if "=" in l and not l.startswith("#")] if env.is_file() else []
    return [v for v in (p[1].strip().strip("\"'") for p in pairs) if len(v) >= 8]


# ---------- the checks ----------

def look(where, text, names, keys):
    """Problems and warnings in one piece of text. Secrets are never printed."""
    bad, unsure = [], []
    for n, line in enumerate(text.splitlines(), 1):
        for m in names.block.finditer(line):
            bad.append(f"{where}:{n}  name: {m[0]}")
        for m in names.warn.finditer(line):
            unsure.append(f"{where}:{n}  maybe a name: {m[0]}")
        if WORKSPACE.search(line):
            bad.append(f"{where}:{n}  Databricks workspace address")
        if any(k in line for k in keys):
            bad.append(f"{where}:{n}  a value from .env")
    return bad, unsure


def check_file(path, raw, names, keys, label=""):
    where = label + path
    bad, unsure = look(f"{where} (file name)", path, names, keys)
    if PRIVATE_PATH.search(path):
        bad.append(f"{where}  is in a private location")
    try:
        text = raw.decode("utf-8")
        if "\0" in text:
            raise ValueError
    except ValueError:
        return bad + [f"{where}  isn't plain text, so it can't be checked"], unsure
    if path.endswith(".ipynb"):
        try:
            cells = json.loads(text).get("cells", [])
            if any(c.get("outputs") or c.get("attachments") for c in cells):
                bad.append(f"{where}  notebook still has results in it")
            text = "\n".join("".join(c.get("source", [])) for c in cells) + "\n" + text
        except ValueError:
            bad.append(f"{where}  isn't a readable notebook")
    b, u = look(where, text, names, keys)
    return bad + b, unsure + u


def git(*args, root=ROOT):
    return subprocess.run(["git", *args], cwd=root, check=True, stdout=subprocess.PIPE).stdout


def paths(raw):
    return [p for p in raw.decode("utf-8", "surrogateescape").split("\0") if p]


def staged(root):
    for p in paths(git("diff", "--cached", "--name-only", "--diff-filter=d", "--no-renames", "-z", root=root)):
        yield p, git("show", f":{p}", root=root), ""


def everything(root):
    """Files as Git would store them, so notebook results count only if the filter wouldn't remove them."""
    for p in sorted(set(paths(git("ls-files", "-co", "--exclude-standard", "-z", root=root)))):
        if (root / p).is_file():
            blob = git("hash-object", "-w", f"--path={p}", p, root=root).decode().strip()
            yield p, git("cat-file", "blob", blob, root=root), ""


def commits(ids, root):
    seen = set()
    for c in ids:
        yield "commit message", git("log", "-1", "--format=%B", c, root=root), f"{c[:7]} "
        for entry in paths(git("diff-tree", "--root", "-r", "-m", "--no-commit-id", "--no-renames", "--diff-filter=d",
                               "-z", c, root=root)):
            if entry.startswith(":"):
                blob, is_link = entry.split()[3], entry.split()[1] == "160000"
            elif not is_link and (blob, entry) not in seen:
                seen.add((blob, entry))
                yield entry, git("cat-file", "blob", blob, root=root), f"{c[:7]} "


def pushed(refs, root):
    """New commits in a push. `refs` is what Git hands the pre-push hook."""
    ids = []
    for line in refs.splitlines():
        ref, local, remote_ref, _ = line.split()
        yield "branch name", remote_ref.encode(), ""
        if set(local) != {"0"}:
            ids += git("rev-list", local, "--not", "--remotes", root=root).decode().split()
    yield from commits(dict.fromkeys(ids), root)


def install(root):
    folder = root / git("rev-parse", "--git-path", "hooks", root=root).decode().strip()
    folder.mkdir(parents=True, exist_ok=True)
    for hook, option in HOOKS.items():
        f = folder / hook
        if f.exists() and "check_names.py" not in f.read_text():
            raise SystemExit(f"{f} already exists and isn't ours: add the check to it by hand.")
        f.write_text("#!/bin/sh\n# added by tools/check_names.py --install\n"
                     'tool="$(git rev-parse --show-toplevel)/tools/check_names.py"\n'
                     '[ -f "$tool" ] || { echo "BLOCKED: tools/check_names.py is not on this branch, so names can\'t be checked." >&2; exit 1; }\n'
                     f'exec /usr/bin/env python3 "$tool" {option}\n')
        f.chmod(0o755)
    print("Hooks added: " + ", ".join(HOOKS))


def main(args, root=ROOT):
    mode = args[0] if args else ""
    if mode == "--install":
        return install(root)
    if mode == "--staged":
        items = staged(root)
    elif mode == "--message" and len(args) == 2:
        items = [("commit message", Path(args[1]).read_bytes(), "")]
    elif mode == "--push":
        items = pushed(sys.stdin.read(), root)
    elif mode == "--all":
        items = everything(root)
    elif mode == "--history":
        items = commits(git("rev-list", "--all", root=root).decode().split(), root)
    else:
        raise SystemExit(__doc__)
    names, keys = load(root), secrets(root)
    bad, unsure, n = [], [], 0
    for path, raw, label in items:
        n += 1
        b, u = check_file(path, raw, names, keys, label)
        bad += b
        unsure += u
    for u in dict.fromkeys(unsure):
        print("  warning  " + u, file=sys.stderr)
    for b in dict.fromkeys(bad):
        print("  BLOCKED  " + b, file=sys.stderr)
    if bad:
        raise SystemExit(f"\nStopped: {len(dict.fromkeys(bad))} problem(s). Fix them, or if a name is fine in public, add it to {ALLOW}.")
    print(f"Name check passed: {n} item(s) against {names.count} names.", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1:])
