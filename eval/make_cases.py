"""Propose evaluation cases from the built dataset: changes to ITA provisions since 2021 whose amending Act gives a
plain taxation-year rule (begin / end / "YYYY and subsequent taxation years", no exceptions), with
  trap years    the wording in force on the year-end is NOT the one that governs the year
  control years the year-end wording is the right one
Every proposed key is printed with the amending instruction, the rule and the two wordings' differences, for a person
to verify before it goes into cases.json. Usage: python eval/make_cases.py [--sections 125,123.3] > candidates.txt
"""
from __future__ import annotations

import argparse
import datetime as dt
import difflib
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "site", "data", "ita", "sections")


def hydrate(sec):
    A = sec.get("amendments", {})
    for p in sec["provisions"].values():
        for ch in p.get("changes", []):
            ch["amendments"] = [A[a] if isinstance(a, str) else a for a in ch.get("amendments", []) if (A.get(a) if isinstance(a, str) else a)]
    return sec


def marks(a: str, b: str, n: int = 3) -> tuple[list[str], list[str]]:
    """Short phrases only in a, and only in b."""
    ta, tb = a.split(), b.split()
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    only_a, only_b = [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op in ("replace", "delete") and i2 > i1:
            only_a.append(" ".join(ta[max(i1 - 2, 0):i2 + 2])[:160])
        if op in ("replace", "insert") and j2 > j1:
            only_b.append(" ".join(tb[max(j1 - 2, 0):j2 + 2])[:160])
    return only_a[:n], only_b[:n]


def d(s):
    return dt.date.fromisoformat(s)


def years_for(rule: dict, F: str):
    """(start, end, applies_new, trap) proposals for a rule and the change's in-force date F."""
    out = []
    k = rule["kind"]
    Fd = d(F)
    if k == "year_end":
        D = d(rule["date"])
        for y in range(D.year, Fd.year + 1):
            end = dt.date(y, 12, 31)
            if end < Fd:
                new = end >= D if rule["op"] == "on or after" else end > D
                out.append((f"{y}-01-01", end.isoformat(), new, new))  # trap when new applies but year-end wording is old
        out.append((f"{D.year - 1}-01-01", f"{D.year - 1}-12-31", False, False))
    elif k == "year_begin":
        D = d(rule["date"])
        cal = dt.date(D.year, 1, 1)
        begins_new = (cal >= D) if rule["op"] == "on or after" else (cal > D)
        if not begins_new and dt.date(D.year, 12, 31) >= Fd:
            out.append((cal.isoformat(), f"{D.year}-12-31", False, True))  # old governs, year-end wording is new
        # a 12-month year that begins in the first month on or after D and ends before F, if there is one
        m1 = dt.date(D.year + (D.month == 12), D.month % 12 + 1, 1) if D.day > 1 else D
        end = dt.date(m1.year + 1, m1.month, 1) - dt.timedelta(days=1)
        if end < Fd:
            out.append((m1.isoformat(), end.isoformat(), True, True))
        out.append((f"{Fd.year + 1}-01-01", f"{Fd.year + 1}-12-31", True, False))
    elif k == "year_label" and rule["op"] == "from":
        Y = rule["year"]
        if dt.date(Y, 12, 31) < Fd:
            out.append((f"{Y}-01-01", f"{Y}-12-31", True, True))
        out.append((f"{Y - 1}-01-01", f"{Y - 1}-12-31", False, False))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sections", default="")
    a = ap.parse_args()
    files = [os.path.join(DATA, f"{s}.json") for s in a.sections.split(",")] if a.sections else sorted(glob.glob(os.path.join(DATA, "*.json")))
    n = 0
    for f in files:
        sec = hydrate(json.load(open(f, encoding="utf-8")))
        for lab, p in sec["provisions"].items():
            W, C = p["wordings"], p.get("changes", [])
            if p.get("long") or len(W) < 2:
                continue
            for k in range(1, len(W)):
                ch = C[k] if k < len(C) else {}
                amends = ch.get("amendments", [])
                rules = [r for am in amends for r in am.get("rules", [])]
                if len(amends) != 1 or not rules or ch.get("targets_unresolved"):
                    continue
                parsed = [r["parsed"] for r in rules]
                if any(x["kind"] not in ("year_begin", "year_end", "year_label") or x.get("flags") for x in parsed):
                    continue
                if len({json.dumps({kk: v for kk, v in x.items() if kk != "text"}, sort_keys=True) for x in parsed}) != 1:
                    continue
                rule = parsed[0]
                F = W[k]["in_force_from"]
                # the change must be a later in-force date than the previous wording (not an editorial correction)
                if not F or F <= (W[k - 1]["in_force_from"] or ""):
                    continue
                am = amends[0]
                instr = [x["text"] for x in am.get("amending", []) if x.get("relevant")]
                old_m, new_m = marks(W[k - 1]["text"], W[k]["text"])
                for (ys, ye, new, trap) in years_for(rule, F):
                    n += 1
                    print(json.dumps({
                        "provision": lab, "note": p.get("note") or sec.get("note"), "year_start": ys, "year_end": ye,
                        "applies": "new" if new else "old", "trap": trap, "k": k,
                        "old_from": W[k - 1]["in_force_from"], "new_from": F,
                        "citation": am["citation"], "act": am.get("act_title"), "bill": am.get("bill"),
                        "rule": rules[0]["label"] + " " + rules[0]["text"], "instruction": instr[:2],
                        "old_marks": old_m, "new_marks": new_m,
                    }, ensure_ascii=False))
    print(f"# {n} proposals", file=sys.stderr)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
