"""Dataset statistics for the README: how often an amendment's application rule reaches back before (or waits after)
its in-force date, i.e. how often "the law as of a date" and "the law for a taxation year" part ways.
Counts distinct amending-Act sections behind changes consolidated since the first consolidation held."""
from __future__ import annotations

import collections
import glob
import json
import os
import sys

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "site", "data", "ita")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    meta = json.load(open(os.path.join(DATA, "meta.json"), encoding="utf-8"))
    first = meta["consolidations"][0]["commit_date"]
    provs = changed = 0
    amend = {}  # (citation, in_force) -> {kinds, dates}
    for f in glob.glob(os.path.join(DATA, "sections", "*.json")):
        sec = json.load(open(f, encoding="utf-8"))
        A = sec.get("amendments", {})
        for p in sec["provisions"].values():
            provs += 1
            if len(p["wordings"]) > 1:
                changed += 1
            for k, ch in enumerate(p.get("changes", [])):
                if k == 0:
                    continue
                F = ch.get("in_force")
                for aid in ch.get("amendments", []):
                    a = A.get(aid) if isinstance(aid, str) else aid
                    if not a or a.get("missing"):
                        continue
                    key = (a["citation"], F)
                    e = amend.setdefault(key, {"kinds": set(), "back": False, "forward": False, "same": False, "act": a.get("act_title")})
                    for r in a.get("rules", []):
                        pr = r.get("parsed") or {}
                        kind = pr.get("kind", "other")
                        e["kinds"].add(kind)
                        d = pr.get("date")
                        if kind in ("year_begin", "year_end", "in_force", "event") and d and F:
                            if d < F:
                                e["back"] = True
                            elif d > F:
                                e["forward"] = True
                            else:
                                e["same"] = True
                        if kind == "year_label" and F:
                            y = pr.get("year")
                            if y and f"{y}-12-31" < F:
                                e["back"] = True
    n = len(amend)
    back = sum(1 for e in amend.values() if e["back"])
    fwd = sum(1 for e in amend.values() if e["forward"] and not e["back"])
    kinds = collections.Counter(k for e in amend.values() for k in e["kinds"])
    out = {
        "consolidations": len(meta["consolidations"]), "first": first, "current_to": meta["current_to"],
        "provisions": provs, "provisions_changed_since_first": changed,
        "changes": meta["changes"], "changes_linked": meta["changes_linked"],
        "amending_sections_behind_changes": n,
        "reach_back_before_in_force": back, "wait_after_in_force_only": fwd,
        "rule_kinds": dict(kinds),
    }
    json.dump(out, open(os.path.join(DATA, "stats.json"), "w", encoding="utf-8"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
