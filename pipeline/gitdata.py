"""Read files from the partial clone of github.com/justicecanada/laws-lois-xml (blob-filtered), via git."""
from __future__ import annotations

import os
import re
import subprocess

REPO = os.environ.get("LAWS_REPO", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".cache", "laws-lois-xml"))


def git(*args: str, binary: bool = False):
    out = subprocess.run(["git", "-C", REPO, *args], capture_output=True, check=True)
    return out.stdout if binary else out.stdout.decode("utf-8", "replace")


def show(rev: str, path: str) -> bytes:
    return git("show", f"{rev}:{path}", binary=True)


def history(path: str) -> list[dict]:
    """Commits that touched `path`, oldest first, with the 'current to' date from the commit message."""
    log = git("log", "--format=%H%x09%cs%x09%B%x1e", "--", path)
    out = []
    for rec in log.split("\x1e"):
        rec = rec.strip()
        if not rec:
            continue
        sha, date, msg = (rec.split("\t", 2) + ["", ""])[:3]
        m = re.search(r"current to ([A-Z][a-z]+ \d{1,2}, \d{4})", msg)
        out.append({"sha": sha, "commit_date": date, "current_to": m.group(1) if m else None, "message": msg.strip().splitlines()[0] if msg.strip() else ""})
    return list(reversed(out))


def annual_paths(lang: str = "en") -> list[str]:
    names = git("ls-tree", "-r", "--name-only", "HEAD", f"annual-statutes-lois-annuelles/{lang}").split()
    return [n for n in names if n.endswith(".xml")]


def batch_read(paths: list[str], rev: str = "HEAD") -> dict[str, bytes]:
    """Read many blobs at once with git cat-file --batch (fetches missing blobs on demand)."""
    proc = subprocess.Popen(["git", "-C", REPO, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    out = {}
    for p in paths:
        proc.stdin.write(f"{rev}:{p}\n".encode())
        proc.stdin.flush()
        header = proc.stdout.readline().decode()
        parts = header.split()
        if len(parts) < 3 or parts[1] == "missing":
            continue
        size = int(parts[2])
        data = proc.stdout.read(size)
        proc.stdout.read(1)
        out[p] = data
    proc.stdin.close()
    proc.wait()
    return out
