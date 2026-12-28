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
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORDS = Path("/usr/share/dict/words")
SUFFIX = re.compile(r"[\s,]+(limited|ltd|llp|lp|plc|inc|group)\.?$", re.I)
PRIVATE_PATH = re.compile(r"(^|/)(private|_archive|data|reports|\.databricks|\.venv)(/|$)|(^|/)\.env$|\.databrickscfg$")
WORKSPACE = re.compile(r"\bdbc-[0-9a-f]{8}-[0-9a-f]{4}\b|\badb-\d{10,}\.\d+\b", re.I)
HOOKS = {"pre-commit": "--staged", "commit-msg": '--message "$1"', "pre-push": "--push"}


# ---------- the private lists ----------

SOURCES = [
    "pe/private/names.txt",                 # written by pe/profiles.py from the database
    "pe/private/inputs/known_names.txt",    # names met since then, added by hand
]
ALLOW = "pe/private/inputs/allowed_names.txt"       # names that are fine in public, such as the job board itself
OLD = 14                                    # days before a stale names.txt is worth a warning
WORD = re.compile(r"[A-Za-z0-9]+")
GAP = re.compile(r"(?!\.\s)[\s_\-&'’()./]{1,3}")     # what may sit between two words of one name


def lines(path):
    """One name per line; # starts a comment."""
    return [n for n in (l.split("#")[0].strip() for l in path.read_text().splitlines()) if n]


class Names:
    """Finds listed names word by word, so ten thousand names cost no more than ten.

    A name made only of ordinary words counts when it is written with capitals. A single ordinary word or a very
    short one ("Button", "QZ") is only a warning, and only in the spelling the list uses.
    """

    def __init__(self, names, allowed=(), words=()):
        self.words = words
        self.allowed = {self.key(a) for a in allowed}
        self.block, self.warn, self.start = set(), set(), {}
        for full in {" ".join(n.split()) for n in names}:
            core = full
            while SUFFIX.search(core):
                core = SUFFIX.sub("", core)
            if not {self.key(full), self.key(core)} & self.allowed:
                for name in {full, core}:
                    self.add(name)
        self.count = len(self.block) + len(self.warn)

    @staticmethod
    def key(name):
        return tuple(w.lower() for w in WORD.findall(name))

    def ordinary(self, word):
        """In the dictionary, allowing for plurals and endings, which it leaves out."""
        return any(w in self.words for w in (word, re.sub("s$", "", word), re.sub("es$", "", word), re.sub("(ing|ed)$", "", word), re.sub("(ing|ed)$", "e", word)))

    def add(self, name):
        key = self.key(name)
        if len(key) == 1 and (len(key[0]) < 4 or self.ordinary(key[0])):
            if not (name.isupper() and len(name) > 3 or name.isdigit()):         # the register writes everything in capitals: that spelling says nothing
                self.warn.add(name)
        elif key:
            self.block.add(key)
            self.start.setdefault(key[0], set()).add(len(key))

    def find(self, line):
        """(clear matches, possible matches)"""
        found = list(WORD.finditer(line))
        low = [w[0].lower() for w in found]
        clear, unsure = [], []
        for i, w in enumerate(found):
            for n in sorted(self.start.get(low[i], ()), reverse=True):
                run = found[i:i + n]
                if tuple(low[i:i + n]) in self.block and all(GAP.fullmatch(line, a.end(), b.start()) for a, b in zip(run, run[1:])):
                    if all(self.ordinary(x[0].lower()) for x in run) and not all(x[0][0].isupper() or x[0][0].isdigit() for x in run):
                        continue
                    clear.append(line[w.start():run[-1].end()])
                    break
            else:
                if w[0] in self.warn:
                    unsure.append(w[0])
        return clear, unsure


def load(root=ROOT):
    missing = [s for s in SOURCES if not (root / s).is_file()]
    if missing:
        raise SystemExit("BLOCKED: can't check for real names, because these private lists are missing:\n  " + "\n  ".join(missing)
                         + "\nnames.txt is made by: python3 pe/profiles.py names")
    names = [lines(root / s) for s in SOURCES]
    if not names[0]:
        raise SystemExit(f"BLOCKED: the private list {SOURCES[0]} is empty.")
    age = (time.time() - (root / SOURCES[0]).stat().st_mtime) / 86400
    if age > OLD:
        print(f"  warning  the list of names is {age:.0f} days old; newer firms may be missing from it", file=sys.stderr)
    allowed = lines(root / ALLOW) if (root / ALLOW).is_file() else []
    words = set(WORDS.read_text().lower().split()) if WORDS.is_file() else set()
    return Names(names[0] + names[1], allowed, words)


def secrets(root=ROOT):
    env = root / ".env"
    pairs = [l.split("=", 1) for l in env.read_text().splitlines() if "=" in l and not l.startswith("#")] if env.is_file() else []
    return [v for v in (p[1].strip().strip("\"'") for p in pairs) if len(v) >= 8]


# ---------- the checks ----------

def look(where, text, names, keys):
    """Problems and warnings in one piece of text. Secrets are never printed."""
    bad, unsure = [], []
    for n, line in enumerate(text.splitlines(), 1):
        clear, maybe = names.find(line)
        bad += [f"{where}:{n}  name: {m}" for m in clear]
        unsure += [f"{where}:{n}  maybe a name: {m}" for m in maybe]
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
