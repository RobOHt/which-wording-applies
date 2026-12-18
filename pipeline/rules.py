"""Parse an application or coming-into-force rule from an amending Act into a structured rule.

The rule text is always kept verbatim; the structure only drives the verdict for a taxation year.
Kinds:
  year_begin   taxation years that begin {after|on or after|before} D        -> compare the year's first day
  year_end     taxation years that end {after|on or after|before} D          -> compare the year's last day
  year_label   the YYYY and subsequent taxation years / the YYYY taxation year -> compare the calendar year the taxation year ends in
  in_force     comes into force / is deemed to have come into force on D       -> wording changes on D (events before D keep the old wording)
  event        applies to gifts / dispositions / transactions ... after D       -> depends on the date of the event
  other        anything else (cross-references, Royal Assent of another Act, conditions) -> quoted, no verdict
Flags: has_exceptions ("However", "except"), foreign_affiliate, trust_years, election.
"""
from __future__ import annotations

import datetime as dt
import re

MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                      "September", "October", "November", "December"], 1)}
DATE = r"(?P<date>(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4})"
YEAR = r"(?P<year>(?:19|20)\d\d)"


MONTH_NAMES = "January|February|March|April|May|June|July|August|September|October|November|December"
# a date as drafted: "April 7, 2022", "March 2012" (a month) or "2021" (a year)
WHEN = rf"(?P<when>(?:{MONTH_NAMES}) \d{{1,2}}, \d{{4}}|(?:{MONTH_NAMES}) \d{{4}}|(?:19|20)\d\d)"


def to_iso(text: str) -> str:
    m = re.match(r"([A-Z][a-z]+) (\d{1,2}), (\d{4})", text)
    return dt.date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2))).isoformat()


def when_to_iso(when: str, op: str) -> str:
    """A drafted point in time as the boundary date for op: "after March 2012" = after 2012-03-31,
    "after 2021" = after 2021-12-31, "before 2022" = before 2022-01-01."""
    if re.match(r"^[A-Z][a-z]+ \d{1,2}, \d{4}$", when):
        return to_iso(when)
    m = re.match(r"^([A-Z][a-z]+) (\d{4})$", when)
    late = op in ("after", "on or before")
    if m:
        y, mo = int(m.group(2)), MONTHS[m.group(1)]
        if late:
            nxt = dt.date(y + (mo == 12), mo % 12 + 1, 1)
            return (nxt - dt.timedelta(days=1)).isoformat()
        return dt.date(y, mo, 1).isoformat()
    y = int(when)
    return dt.date(y, 12, 31).isoformat() if late else dt.date(y, 1, 1).isoformat()


def covered_subsections(text: str) -> list[str] | None:
    """Which subsections of the amending section a rule covers: "Subsections (1) and (3)" -> ["1","3"].
    Returns None when the rule names no subsections of its own section (for example "Section 21 applies ...")."""
    m = re.match(r"^(?:Subsections?|Paragraphs?)\s+(?P<list>(?:\(\d+(?:\.\d+)?\)(?:,\s*|\s+and\s+|\s+to\s+)?)+)", text)
    if not m:
        return None
    lst = m.group("list")
    nums = re.findall(r"\((\d+(?:\.\d+)?)\)", lst)
    out: list[str] = []
    # expand ranges "(1) to (4)"
    for a, b in re.findall(r"\((\d+)\)\s+to\s+\((\d+)\)", lst):
        out.extend(str(i) for i in range(int(a), int(b) + 1))
    for n in nums:
        if n not in out:
            out.append(n)
    return out


def parse_rule(text: str, assent: str | None = None) -> dict:
    """Parse one rule. `assent` (ISO date of the amending Act's royal assent) resolves "the day on which this Act
    receives royal assent"."""
    t = re.sub(r"\s+", " ", text).strip()
    rule: dict = {"text": t, "kind": "other", "flags": []}
    work = t
    if assent:
        d = dt.date.fromisoformat(assent)
        drafted = f"{list(MONTHS)[d.month - 1]} {d.day}, {d.year}"
        work = re.sub(r"the day on which this Act receives royal assent", drafted, work)
    if re.search(r"\bthe later of\b|\bthe earlier of\b", work):
        rule["flags"].append("later_or_earlier_of")
        return rule
    main_t = re.split(r"(?<=\.)\s+(?=However|Despite|For the purpose|If )", work)[0]
    m = re.search(r"taxation years?(?: and fiscal periods)?(?: of [a-z ,]+?)? (?:that )?(?P<edge>begin|end|beginning|ending)s? "
                  r"(?P<op>on or after|after|before|on or before) " + WHEN, main_t)
    if m:
        edge = "begin" if m.group("edge").startswith("begin") else "end"
        op = m.group("op")
        rule.update(kind="year_begin" if edge == "begin" else "year_end", op=op, date=when_to_iso(m.group("when"), op))
        _flags(rule, t)
        return rule
    m = re.search(r"appl(?:y|ies)(?: in respect of| to| with respect to)(?: any| all)? (?P<what>[a-z][a-z ,\-’']+?)"
                  r" (?:(?:that (?:are |is )?)?(?:made|occur|occurs|acquired|paid|received|entered into|incurred|issued|initiated|filed|"
                  r"become|cease|ceases|disposed of|renounced(?: under [a-z\- ]+?)?)\s+)?(?:[a-z ]+? )?(?P<op>on or after|after|before|on or before) " + WHEN,
                  main_t)
    if m and "taxation year" not in m.group("what"):
        op = m.group("op")
        rule.update(kind="event", op=op, date=when_to_iso(m.group("when"), op), what=m.group("what").strip())
        _flags(rule, t)
        return rule
    t = work
    _flags(rule, t)
    # only the first sentence carries the main rule
    main = re.split(r"(?<=\.)\s+(?=However|Despite|For the purpose|If )", t)[0]

    m = re.search(r"taxation years? (?:of [a-z ,]+? )?that (?P<edge>begin|end)s? (?P<op>on or after|after|before|on or before) " + "(?:" + DATE + "|" + YEAR + ")", main)
    if m:
        edge, op = m.group("edge"), m.group("op")
        if m.group("date"):
            d = to_iso(m.group("date"))
        else:
            y = int(m.group("year"))
            # "begin after 2021" = begin on or after 2022-01-01; "end before 2022" = end on or before 2021-12-31
            d = dt.date(y, 12, 31).isoformat() if op in ("after", "on or before") else dt.date(y, 1, 1).isoformat()
        rule.update(kind="year_begin" if edge == "begin" else "year_end", op=op, date=d)
        return rule
    m = re.search(r"the " + YEAR + r" and (?:subsequent|later) taxation years", main)
    if m:
        rule.update(kind="year_label", op="from", year=int(m.group("year")))
        return rule
    m = re.search(r"the " + YEAR + r" taxation year\b", main)
    if m and "subsequent" not in main:
        rule.update(kind="year_label", op="only", year=int(m.group("year")))
        return rule
    m = re.search(r"(?:come|comes|came|is deemed to have come|are deemed to have come)(?:,)? into force(?: or (?:is|are) deemed to have come into force)?(?:,)? (?:on|immediately after the expiration of) " + DATE, main)
    if not m:
        m = re.search(r"deemed to have come into force(?:,)? (?:on|immediately after the expiration of) " + DATE, main)
    if m:
        d = dt.date.fromisoformat(to_iso(m.group("date")))
        if "immediately after the expiration of" in main:
            d = d + dt.timedelta(days=1)
        rule.update(kind="in_force", date=d.isoformat())
        return rule
    m = re.search(r"applies?(?: in respect of| to)(?: any| all)? (?P<what>[a-z][a-z ,\-]+?) (?:that (?:are |is )?(?:made|occur|occurs|acquired|paid|received|entered into|incurred|issued|begin|end)|made|acquired|paid|received|entered into|incurred|issued|occurring|that occur)?\s*(?P<op>on or after|after|before|on or before) " + "(?:" + DATE + "|" + YEAR + ")", main)
    if m and "taxation year" not in m.group("what"):
        if m.group("date"):
            d = to_iso(m.group("date"))
        else:
            y = int(m.group("year"))
            d = dt.date(y, 12, 31).isoformat() if m.group("op") in ("after", "on or before") else dt.date(y, 1, 1).isoformat()
        rule.update(kind="event", op=m.group("op"), date=d, what=m.group("what").strip())
        return rule
    m = re.search(r"applies? (?:after|on or after) " + DATE, main)
    if m:
        rule.update(kind="event", op="after", date=to_iso(m.group("date")), what="events")
        return rule
    if re.search(r"on the day on which (?:this Act|it) receives royal assent", main):
        rule.update(kind="in_force", date=None, on_assent=True)
        return rule
    return rule


def _flags(rule: dict, t: str) -> None:
    flags = rule["flags"]

    def add(f):
        if f not in flags:
            flags.append(f)

    if re.search(r"\bHowever\b|\bexcept\b", t):
        add("has_exceptions")
    if re.search(r"foreign affiliate", t):
        add("foreign_affiliate")
    if re.search(r"\btrust taxation years\b", t):
        add("trust_years")
    if re.search(r"\belects?\b|\belection\b", t):
        add("election")


def _cmp(value: str, op: str, date: str) -> bool:
    return {"after": value > date, "on or after": value >= date, "before": value < date, "on or before": value <= date}[op]


def applies(rule: dict, year_start: str, year_end: str) -> dict:
    """Verdict of one rule for a taxation year [year_start, year_end] (ISO dates).
    Returns {"verdict": "yes"|"no"|"split"|"depends"|"unknown", "why": str}."""
    k = rule.get("kind")
    if k == "year_begin":
        ok = _cmp(year_start, rule["op"], rule["date"])
        return {"verdict": "yes" if ok else "no",
                "why": f"the year begins {year_start}, and the rule covers years that begin {rule['op']} {rule['date']}"}
    if k == "year_end":
        ok = _cmp(year_end, rule["op"], rule["date"])
        return {"verdict": "yes" if ok else "no",
                "why": f"the year ends {year_end}, and the rule covers years that end {rule['op']} {rule['date']}"}
    if k == "year_label":
        y = int(year_end[:4])
        ok = y >= rule["year"] if rule["op"] == "from" else y == rule["year"]
        span = f"the {rule['year']} and later taxation years" if rule["op"] == "from" else f"the {rule['year']} taxation year"
        return {"verdict": "yes" if ok else "no",
                "why": f"the year ends in {y}, and the rule covers {span} (read as years ending in that calendar year)"}
    if k == "in_force":
        d = rule.get("date")
        if not d:
            return {"verdict": "unknown", "why": "in force on royal assent; compare with the assent date"}
        if d <= year_start:
            return {"verdict": "yes", "why": f"in force from {d}, on or before the first day of the year"}
        if d > year_end:
            return {"verdict": "no", "why": f"in force from {d}, after the last day of the year"}
        return {"verdict": "split", "why": f"in force from {d}, during the year: the earlier wording governs before {d} and the new wording from {d}"}
    if k == "event":
        d, op = rule["date"], rule["op"]
        if op in ("after", "on or after"):
            if _cmp(year_start, op, d) or (op == "after" and year_start > d):
                return {"verdict": "yes", "why": f"applies to {rule.get('what', 'events')} {op} {d}, and the whole year is after that"}
            if year_end < d or (op == "after" and year_end <= d):
                return {"verdict": "no", "why": f"applies to {rule.get('what', 'events')} {op} {d}, which is after the year"}
        return {"verdict": "depends", "why": f"applies to {rule.get('what', 'events')} {op} {d}: depends on when each one happened in the year"}
    return {"verdict": "unknown", "why": "this rule is not one the resolver reads automatically; read it"}


if __name__ == "__main__":
    import json
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    rules = json.load(open(sys.argv[1], encoding="utf-8"))
    kinds = {}
    for r in rules:
        k = parse_rule(r["text"])["kind"]
        kinds[k] = kinds.get(k, 0) + 1
    print(kinds, "of", len(rules))
    for r in rules:
        p = parse_rule(r["text"])
        if p["kind"] == "other":
            print("OTHER:", r["text"][:200])
