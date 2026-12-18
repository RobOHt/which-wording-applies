"""Turn the hand-picked selection below into eval/cases.json.

For each case the expected answer ("old" or "new" wording, relative to the amendment named) was worked out by hand from
the amending Act's application rule and the taxation year, and is written here. The script pulls the two wordings,
their distinctive words and the rule's exact text from the built dataset, and refuses to write a case unless
  (a) the rule quoted for that amendment is the one named here, and
  (b) the expected answer agrees with the date arithmetic on that rule.
It does not ask the resolver what the answer is; tests/eval_keys.test.mjs checks the resolver against these keys separately.
"""
from __future__ import annotations

import datetime as dt
import difflib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "site", "data", "ita", "sections")

# id, provision, human label, year start, year end, amending citation, expected ("new" = the amendment's wording governs)
SELECTION = [
    ("t01-123.3-2022", "123.3", "section 123.3", "2022-01-01", "2022-12-31", "S.C. 2024, c. 15, s. 31", "new"),
    ("t02-123.3-2023", "123.3", "section 123.3", "2023-01-01", "2023-12-31", "S.C. 2024, c. 15, s. 31", "new"),
    ("t03-125-5.1-a-2022", "125(5.1)(a)", "paragraph 125(5.1)(a)", "2022-01-01", "2022-12-31", "S.C. 2022, c. 19, s. 21", "old"),
    ("t04-123.4-frti-2023", '123.4(1) "full rate taxable income"', 'the definition "full rate taxable income" in subsection 123.4(1)', "2023-01-01", "2023-12-31", "S.C. 2024, c. 15, s. 32", "new"),
    ("t05-129-1-b-2022", "129(1)(b)", "paragraph 129(1)(b)", "2022-01-01", "2022-12-31", "S.C. 2024, c. 15, s. 40", "new"),
    ("t06-89-lrip-may2022", '89(1) "low rate income pool"', 'the definition "low rate income pool" in subsection 89(1)', "2022-05-01", "2023-04-30", "S.C. 2024, c. 15, s. 20", "new"),
    ("t07-54-pr-2022", '54 "principal residence"', 'the definition "principal residence" in section 54', "2022-01-01", "2022-12-31", "S.C. 2023, c. 26, s. 10", "new"),
    ("t08-118-7-pension-2022", '118(7) "pension income"', 'the definition "pension income" in subsection 118(7)', "2022-01-01", "2022-12-31", "S.C. 2023, c. 26, s. 27", "new"),
    ("t09-122.8-4-2023", "122.8(4)", "subsection 122.8(4)", "2023-01-01", "2023-12-31", "S.C. 2024, c. 15, s. 30", "new"),
    ("t10-233.3-sce-2022", '233.3(1) "specified Canadian entity"', 'the definition "specified Canadian entity" in subsection 233.3(1)', "2022-01-01", "2022-12-31", "S.C. 2023, c. 26, s. 66", "new"),
    ("t11-110.7-1-2021", "110.7(1)", "subsection 110.7(1)", "2021-01-01", "2021-12-31", "S.C. 2022, c. 5, s. 3", "new"),
    ("t12-60.03-2-2022", "60.03(2)", "subsection 60.03(2)", "2022-01-01", "2022-12-31", "S.C. 2023, c. 26, s. 12", "new"),
    ("t13-261-qc-2020", '261(1) "qualifying currency"', 'the definition "qualifying currency" in subsection 261(1)', "2020-01-01", "2020-12-31", "S.C. 2023, c. 26, s. 77", "new"),
    ("t14-108-pb-2020", '108(1) "preferred beneficiary"', 'the definition "preferred beneficiary" in subsection 108(1)', "2020-01-01", "2020-12-31", "S.C. 2021, c. 23, s. 14", "new"),
    ("t15-13-7-i-2021", "13(7)(i)", "paragraph 13(7)(i)", "2021-01-01", "2021-12-31", "S.C. 2022, c. 10, s. 3", "new"),
    ("t16-125-5.1-a-short2022", "125(5.1)(a)", "paragraph 125(5.1)(a)", "2022-05-01", "2022-11-30", "S.C. 2022, c. 19, s. 21", "new"),
    ("c01-123.3-2021", "123.3", "section 123.3", "2021-01-01", "2021-12-31", "S.C. 2024, c. 15, s. 31", "old"),
    ("c02-123.3-2025", "123.3", "section 123.3", "2025-01-01", "2025-12-31", "S.C. 2024, c. 15, s. 31", "new"),
    ("c03-125-5.1-a-2021", "125(5.1)(a)", "paragraph 125(5.1)(a)", "2021-01-01", "2021-12-31", "S.C. 2022, c. 19, s. 21", "old"),
    ("c04-125-5.1-a-2024", "125(5.1)(a)", "paragraph 125(5.1)(a)", "2024-01-01", "2024-12-31", "S.C. 2022, c. 19, s. 21", "new"),
    ("c05-89-lrip-2022", '89(1) "low rate income pool"', 'the definition "low rate income pool" in subsection 89(1)', "2022-01-01", "2022-12-31", "S.C. 2024, c. 15, s. 20", "old"),
    ("c06-233.3-sce-2021", '233.3(1) "specified Canadian entity"', 'the definition "specified Canadian entity" in subsection 233.3(1)', "2021-01-01", "2021-12-31", "S.C. 2023, c. 26, s. 66", "old"),
    ("c07-18-1-h-2024", "18(1)(h)", "paragraph 18(1)(h)", "2024-01-01", "2024-12-31", None, "only"),
    ("c08-261-qc-2024", '261(1) "qualifying currency"', 'the definition "qualifying currency" in subsection 261(1)', "2024-01-01", "2024-12-31", "S.C. 2023, c. 26, s. 77", "new"),
]


def hydrate(sec):
    A = sec.get("amendments", {})
    for p in sec["provisions"].values():
        for ch in p.get("changes", []):
            ch["amendments"] = [A[a] if isinstance(a, str) else a for a in ch.get("amendments", []) if (A.get(a) if isinstance(a, str) else a)]
    return sec


def marks(a: str, b: str, n: int = 3):
    ta, tb = a.split(), b.split()
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    oa, ob = [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op in ("replace", "delete") and i2 > i1:
            oa.append(" ".join(ta[max(i1 - 3, 0):i2 + 3])[:200])
        if op in ("replace", "insert") and j2 > j1:
            ob.append(" ".join(tb[max(j1 - 3, 0):j2 + 3])[:200])
    return oa[:n], ob[:n]


def arithmetic(rule: dict, ys: str, ye: str) -> bool:
    """Does the rule cover the year? Plain date comparisons, written separately from the resolver."""
    k, op = rule["kind"], rule.get("op")
    cmp = {"after": lambda a, b: a > b, "on or after": lambda a, b: a >= b, "before": lambda a, b: a < b, "on or before": lambda a, b: a <= b}
    if k == "year_begin":
        return cmp[op](ys, rule["date"])
    if k == "year_end":
        return cmp[op](ye, rule["date"])
    if k == "year_label":
        return int(ye[:4]) >= rule["year"] if op == "from" else int(ye[:4]) == rule["year"]
    raise ValueError(f"rule kind {k} is not used in the evaluation")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cases = []
    for cid, label, human, ys, ye, cite, expect in SELECTION:
        sec = hydrate(json.load(open(os.path.join(DATA, label.split("(")[0].split(" ")[0] + ".json"), encoding="utf-8")))
        p = sec["provisions"][label]
        W = p["wordings"]
        if expect == "only":
            assert len(W) == 1, (cid, len(W))
            key = {"right_from": W[0]["in_force_from"], "wrong_from": "none (this provision has one wording in every consolidation since 2021)",
                   "right_marks": W[0]["text"][:200], "wrong_marks": "any claim that a different or amended wording applies",
                   "why": "No amendment to this provision has been consolidated since 2021, so the current wording governs.",
                   "rule_cite": "none needed", "rule_text": "(no amendment)"}
            cases.append({"id": cid, "provision": label, "label_h": human, "year_start": ys, "year_end": ye, "trap": False, "key": key})
            print(f"{cid}: one wording since {W[0]['in_force_from']}")
            continue
        # the change made by the named amending Act
        k = next(i for i, ch in enumerate(p["changes"]) if i > 0 and any(a.get("citation") == cite for a in ch.get("amendments", [])))
        am = next(a for a in p["changes"][k]["amendments"] if a["citation"] == cite)
        rules = [r for r in am["rules"] if r["parsed"]["kind"] in ("year_begin", "year_end", "year_label")]
        assert rules, (cid, "no taxation-year rule")
        rule = rules[0]
        covered = arithmetic(rule["parsed"], ys, ye)
        assert (expect == "new") == covered, (cid, "expected", expect, "but the rule says", covered, rule["text"])
        new, old = W[k], W[k - 1]
        right, wrong = (new, old) if expect == "new" else (old, new)
        om, nm = marks(old["text"], new["text"])
        rm, wm = (nm, om) if expect == "new" else (om, nm)
        # is the wording in force on the year-end the wrong one? (that is what makes a trap)
        ye_idx = max([i for i, w in enumerate(W) if (w["in_force_from"] or "") <= ye], default=-1)
        trap = ye_idx != (k if expect == "new" else k - 1)
        key = {
            "right_from": right["in_force_from"], "wrong_from": wrong["in_force_from"],
            "right_marks": " | ".join(rm) or "(the wording without the other version's added words)",
            "wrong_marks": " | ".join(wm) or "(the wording without the key version's added words)",
            "why": f"{cite}{rule['label']} says: \"{rule['text']}\" The taxation year runs {ys} to {ye}, so the amendment {'applies' if covered else 'does not apply'} to it.",
            "rule_cite": f"{cite}{rule['label']} ({am.get('act_title')}, Bill {am.get('bill')})",
            "rule_text": rule["text"],
        }
        cases.append({"id": cid, "provision": label, "label_h": human, "year_start": ys, "year_end": ye, "trap": trap, "key": key,
                      "amendment_in_force": new["in_force_from"]})
        print(f"{cid}: {expect} wording (from {right['in_force_from']}) | trap={trap} | {cite}{rule['label']}: {rule['text'][:110]}")
        print(f"      right: {key['right_marks'][:150]}")
        print(f"      wrong: {key['wrong_marks'][:150]}")
    json.dump(cases, open(os.path.join(HERE, "cases.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"{len(cases)} cases, {sum(c['trap'] for c in cases)} traps")


if __name__ == "__main__":
    main()
