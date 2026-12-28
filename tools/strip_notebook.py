#!/usr/bin/env python3
"""Git clean filter: remove results from a notebook, so query output never reaches the public repo.

Reads a notebook on stdin and writes it to stdout without outputs or run counts. The file on disk keeps its results.
Set up once per clone (used by the .gitattributes in each notebooks folder):
    git config filter.stripnotebook.clean "python3 tools/strip_notebook.py"
    git config filter.stripnotebook.required true
"""
import json
import sys

nb = json.loads(sys.stdin.buffer.read().decode("utf-8"))
for cell in nb.get("cells", []):
    cell["metadata"] = {}
    if cell.get("cell_type") == "code":
        cell["outputs"] = []
        cell["execution_count"] = None
    cell.pop("attachments", None)
keep = nb.get("metadata", {})
nb["metadata"] = {k: keep[k] for k in ("kernelspec",) if k in keep}
sys.stdout.buffer.write((json.dumps(nb, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
