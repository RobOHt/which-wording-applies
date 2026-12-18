"""Build the static dataset: every provision of the Income Tax Act, each wording it has had in Justice Canada's
consolidations since 2021, and for every change the amending Act section, its amending instruction and the
application or coming-into-force rule that says which taxation years the new wording governs.

Usage: python build.py [--sections 125,123.3,...] [--out ../site/data]
Reads the partial clone of github.com/justicecanada/laws-lois-xml (see gitdata.REPO).
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from actxml import parse_act  # noqa: E402
from annualxml import parse_annual  # noqa: E402
from gitdata import REPO, batch_read, git, history  # noqa: E402


def gitdata_repo() -> str:
    return REPO
from rules import covered_subsections, parse_rule  # noqa: E402

ACT_PATH = "eng/acts/I-3.3.xml"
RAW = "https://raw.githubusercontent.com/justicecanada/laws-lois-xml"
BLOB = "https://github.com/justicecanada/laws-lois-xml/blob"
RULE_WORDS = re.compile(r"appl(?:y|ies)|into force", re.I)
TEXT_LIMIT = 15000  # provisions longer than this keep their change history but not every full wording


# ---------------------------------------------------------------- citations
def parse_citation(cit: str) -> list[dict]:
    """'2022, c. 19, s. 21' -> [{year:2022, chapter:19, sections:['21'], french_only:False}].
    Handles 'ss. 126, 262, c. 40, s. 55' and '(F)' markers; ignores R.S. and older baseline items."""
    out = []
    for part in cit.split(";"):
        part = part.strip()
        m = re.match(r"^(\d{4}), (.*)$", part)
        if not m:
            continue
        year = int(m.group(1))
        rest = m.group(2)
        for cm in re.finditer(r"c\. (\d+)(?:, (?:Sch\. [IVX]+, )?ss?\. ([^c]+?))?(?=, c\. |$)", rest):
            chapter = int(cm.group(1))
            secs_raw = cm.group(2) or ""
            secs = []
            for s in re.split(r",\s*|\s+and\s+", secs_raw):
                s = s.strip()
                if not s:
                    continue
                sm = re.match(r"^(\d+(?:\.\d+)?)(\([0-9.]+\))?(\(F\)|\(E\))?$", s)
                if sm:
                    secs.append({"num": sm.group(1), "sub": (sm.group(2) or "").strip("()") or None, "lang_only": (sm.group(3) or "").strip("()") or None})
            out.append({"year": year, "chapter": chapter, "sections": secs})
    return out


# ---------------------------------------------------------------- provision references in amending instructions
REF = re.compile(
    r"\b(?i:sections?|subsections?|paragraphs?|subparagraphs?|clauses?|subclauses?)\s+"
    r"(?P<lab>\d+(?:\.\d+)*(?:\([0-9.]+\))?(?:\([a-z](?:\.\d+)?\))?(?:\([ivxl]+(?:\.\d+)?\))?(?:\([A-Z](?:\.\d+)?\))?(?:\([IVX]+(?:\.\d+)?\))?)"
)
DEF_REF = re.compile(r"\b(?i:the definitions?)\s+(?P<term>[a-z][^,;:]*?)\s+in\s+(?i:subsection|section)\s+(?P<lab>\d+(?:\.\d+)*(?:\([0-9.]+\))?)")


def instruction_targets(text: str, amended_text: str = "") -> list[str]:
    """ITA labels an amending instruction touches: 'The first formula in paragraph 125(5.1)(a) of the Act is
    replaced' -> ['125(5.1)(a)']; 'The Act is amended by adding the following after section 18.1:' -> the new
    section label from the amended text (18.1 is only the anchor); 'The definition X in subsection 248(1)' ->
    '248(1) "X"'."""
    labs: list[str] = []
    head, _, tail = text.partition(" amended by adding")
    for m in DEF_REF.finditer(head):
        labs.append(f'{m.group("lab")} "{m.group("term").strip()}"')
    for m in REF.finditer(head):
        lab = m.group("lab")
        if not any(x.startswith(lab + ' "') for x in labs):
            labs.append(lab)
    # relative references after the first full one: "Paragraphs 125(1)(a) and (b)" -> 125(1)(b)
    plain = [x for x in labs if '"' not in x]
    if plain:
        base = plain[0]
        for rm in re.finditer(r"(?:\band|,)\s+(\([A-Za-z0-9.]+\))", head):
            rel = rm.group(1)
            parent = re.sub(r"\([^()]*\)$", "", base)
            if parent and parent != base and parent + rel not in labs:
                labs.append(parent + rel)
    if tail and amended_text:
        # a new provision: its label is at the start of the amended text (after an optional marginal note)
        am = re.match(r"^\s*(?:[A-Z][^0-9(]{0,160}?\s)?(\d+(?:\.\d+)*|\([0-9.]+\)|\([a-z](?:\.\d+)?\))\s", amended_text)
        if am:
            new = am.group(1)
            if new.startswith("(") and plain:
                labs.append(plain[0] + new)
            elif not new.startswith("("):
                labs.append(new)
        if re.match(r"^\s*[a-z]", amended_text) and plain:
            # definitions added "in alphabetical order": the amended text starts with the defined term
            tm = re.match(r"^\s*([a-z][A-Za-z \-’']+?) (?:means|has the meaning|includes|of a|in respect of)", amended_text)
            if tm:
                labs.append(f'{plain[0]} "{tm.group(1).strip()}"')
    return labs


def other_act_subject(text: str) -> bool:
    """A rule whose subject is a provision of another Act or of the Regulations ("... of Schedule II to the Income Tax
    Regulations, as enacted by ...") never governs an Income Tax Act provision."""
    subject = re.split(r" (?:is|are) deemed| appl(?:y|ies)| comes? into force", text)[0]
    return bool(re.search(r"\b(?:of|to) the (?!Income Tax Act\b)[A-Z][A-Za-z,’' ]*(?:Act|Regulations|Code)\b", subject))


def unresolved_filter(rec: dict) -> bool:
    """True when the record singles out relevant amending subsections (so the others can be dropped)."""
    return any(a.get("relevant") for a in rec.get("amending", []))


def related(target: str, prov: str) -> bool:
    """True when an amendment to `target` can change the wording of provision `prov` (same, ancestor or descendant)."""
    t = target.split(" ")[0]
    p = prov.split(" ")[0]
    return p == t or p.startswith(t + "(") or t.startswith(p + "(") or (t == p.split("(")[0] and "(" not in t)


# ---------------------------------------------------------------- annual statutes
PARL = "https://www.parl.ca"
PARL_SESSIONS = {2025: ["45-1", "44-1"], 2026: ["45-1"], 2027: ["45-1"]}  # sessions that can enact a given year's chapters
UA = {"User-Agent": "which-wording-applies/0.1 (+https://github.com/RobOHt/which-wording-applies)"}


def http_get(url: str, cache_dir: str, name: str) -> bytes | None:
    """GET with an on-disk cache (bills and LEGISinfo records never change once a bill has royal assent)."""
    import urllib.error
    import urllib.request
    os.makedirs(cache_dir, exist_ok=True)
    f = os.path.join(cache_dir, re.sub(r"[^A-Za-z0-9_.-]", "_", name))
    if os.path.exists(f) and os.path.getsize(f) > 0:
        return open(f, "rb").read()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
            data = r.read()
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError):
        return None
    open(f, "wb").write(data)
    return data


class ParlBills:
    """Amending Acts that Justice Canada has not yet published as annual-statute XML, read from the Parliament of
    Canada's text of the bill as passed at royal assent (same Bill Exchange XML). Chapter numbers come from LEGISinfo."""

    def __init__(self, cache_dir: str):
        self.cache_dir = cache_dir
        self.by_chapter: dict[tuple[int, int], dict] | None = None

    def _index(self, year: int):
        if self.by_chapter is None:
            self.by_chapter = {}
        for ps in PARL_SESSIONS.get(year, []):
            raw = http_get(f"{PARL}/legisinfo/en/bills/json?parlsession={ps}", self.cache_dir, f"session-{ps}.json")
            if not raw:
                continue
            for b in json.loads(raw):
                ra = (b.get("ReceivedRoyalAssentDateTime") or "")[:4]
                if ra != str(year) or not (b.get("BillDocumentTypeNameEn") or "").startswith("House Government"):
                    continue
                code = b["NumberCode"]
                one = http_get(f"{PARL}/legisinfo/en/bill/{ps}/{code.lower()}/json", self.cache_dir, f"bill-{ps}-{code}.json")
                if not one:
                    continue
                d = json.loads(one)[0]
                if d.get("StatuteYear") and d.get("StatuteChapter"):
                    pubs = d.get("Publications") or []
                    n = next((i + 1 for i, p in enumerate(pubs) if p.get("PublicationTypeNameEn") == "Royal Assent"), len(pubs))
                    self.by_chapter[(int(d["StatuteYear"]), int(d["StatuteChapter"]))] = {"session": ps, "code": code, "version": n,
                                                                                         "title": d.get("ShortTitleEn") or d.get("LongTitleEn"),
                                                                                         "assent": (d.get("ReceivedRoyalAssentDateTime") or "")[:10] or None}

    def get(self, year: int, chapter: int) -> dict | None:
        if self.by_chapter is None or not any(k[0] == year for k in self.by_chapter):
            self._index(year)
        b = (self.by_chapter or {}).get((year, chapter))
        if not b:
            return None
        p, s = b["session"].split("-")
        url = f"{PARL}/Content/Bills/{p}{s}/Government/{b['code']}/{b['code']}_{b['version']}/{b['code']}_E.xml"
        raw = http_get(url, self.cache_dir, f"{b['session']}-{b['code']}_{b['version']}_E.xml")
        if not raw:
            return None
        st = parse_annual(raw)
        if not st["info"].get("assent"):
            st["info"]["assent"] = b.get("assent")
        if not st["info"].get("short_title"):
            st["info"]["short_title"] = b.get("title")
        st["url"] = url
        st["source"] = f"Parliament of Canada, Bill {b['code']} ({b['session']}) as passed at royal assent; Justice Canada has not yet published S.C. {year}, c. {chapter} as annual-statute XML"
        return st


class Statutes:
    def __init__(self):
        self.cache: dict[tuple[int, int], dict | None] = {}
        self.paths = {}
        names = git("ls-tree", "-r", "--name-only", "HEAD", "annual-statutes-lois-annuelles/en").split()
        for n in names:
            m = re.search(r"/(\d{4})-c(\d+)_[Ee]\.xml$", n)
            if m:
                self.paths[(int(m.group(1)), int(m.group(2)))] = n
        self.sha = git("rev-parse", "HEAD").strip()
        self.parl = ParlBills(os.environ.get("PARL_CACHE", os.path.join(os.path.dirname(gitdata_repo()), "parl")))

    def get(self, year: int, chapter: int) -> dict | None:
        key = (year, chapter)
        if key in self.cache:
            return self.cache[key]
        path = self.paths.get(key)
        if not path:
            st = self.parl.get(year, chapter) if year >= 2025 else None
            self.cache[key] = st
            return st
        raw = batch_read([path])[path]
        st = parse_annual(raw)
        st["path"] = path
        st["url"] = f"{BLOB}/{self.sha}/{path}"
        st["source"] = "Justice Canada annual statutes XML"
        self.cache[key] = st
        return st


def standalone_rules(st: dict, num: str) -> list[dict]:
    """Coming-into-force sections elsewhere in the Act that name section `num` ('Section 21', 'Sections 18 to 25')."""
    out = []
    n = float(num) if re.match(r"^\d+(\.\d+)?$", num) else None
    for sec in st["sections"]:
        if sec["type"] == "amending":
            continue
        blocks = sec["subsections"] or [{"label": "", "text": sec["text"], "type": sec["type"]}]
        for sub in blocks:
            t = sub["text"]
            if not RULE_WORDS.search(t):
                continue
            hit = False
            for m in re.finditer(r"\b[Ss]ections? (\d+(?:\.\d+)?)(?: to (\d+(?:\.\d+)?))?", t):
                a = float(m.group(1))
                b = float(m.group(2)) if m.group(2) else a
                if n is not None and a <= n <= b:
                    hit = True
            for m in re.finditer(r"\b[Ss]ubsections? (\d+(?:\.\d+)?)\(", t):
                if m.group(1) == num:
                    hit = True
            if hit:
                out.append({"where": f"s. {sec['num']}{sub.get('label') or ''}", "text": t})
    return out


def amendment_record(st: dict, num: str, prov: str) -> dict:
    """The amending section `num` of statute `st` as it concerns provision `prov`."""
    sec = next((s for s in st["sections"] if s["num"] == num and s["type"] in ("amending", None, "transitional", "CIF")), None)
    info = st["info"]
    rec = {
        "act_title": info.get("short_title") or info.get("long_title"),
        "bill": info.get("bill"),
        "parliament": info.get("parliament"),
        "assent": info.get("assent"),
        "section": num,
        "source_xml": st["url"],
        "text_source": st.get("source"),
        "amending": [],
        "rules": [],
        "rule_source": None,
    }
    if sec is None:
        rec["rule_source"] = "section not found in the annual statute XML"
        return rec
    if not sec["subsections"]:
        rec["amending"].append({"label": "", "text": sec["text"], "new_text": sec["amended_text"], "targets": instruction_targets(sec["text"], sec["amended_text"])})
    amending = [s for s in sec["subsections"] if s["type"] == "amending" or (s["type"] is None and not RULE_WORDS.search(s["text"]))]
    rule_subs = [s for s in sec["subsections"] if s not in amending and RULE_WORDS.search(s["text"])]
    rel_nums = []
    for s in amending:
        tg = instruction_targets(s["text"], s["amended_text"])
        is_rel = any(related(t, prov) for t in tg)
        if is_rel:
            rel_nums.append(s["num"])
        rec["amending"].append({"label": s["label"], "text": s["text"], "new_text": s["amended_text"], "targets": tg, "relevant": is_rel})
    if amending and not rel_nums:
        # could not tell which subsection touched this provision: keep every amending subsection as relevant
        rel_nums = [s["num"] for s in amending]
        rec["targets_unresolved"] = True
    for r in rule_subs:
        cov = covered_subsections(r["text"])
        # a rule that names a provision of the amended Act ("Paragraph 12(1)(t) of the Income Tax Act, as enacted by
        # subsection (2), is deemed ...") only counts for that provision, its parts and its parents
        named = instruction_targets(r["text"].split(" is deemed")[0].split(" applies")[0].split(" apply")[0].split(" come")[0])
        if (named and not any(related(t, prov) for t in named)) or other_act_subject(r["text"]):
            continue
        if cov is None or any(c in rel_nums for c in cov):
            rec["rules"].append({"label": r["label"], "text": r["text"], "covers": cov, "parsed": parse_rule(r["text"], info.get("assent"))})
    if rec["rules"]:
        rec["rule_source"] = "application provision in the amending section"
    else:
        extra = []
        for e in standalone_rules(st, num):
            named = instruction_targets(e["text"].split(" is deemed")[0].split(" applies")[0].split(" apply")[0].split(" come")[0])
            if (named and not any(related(t, prov) for t in named)) or other_act_subject(e["text"]):
                continue
            extra.append(e)
        for e in extra:
            rec["rules"].append({"label": e["where"], "text": e["text"], "covers": None, "parsed": parse_rule(e["text"], info.get("assent"))})
        if extra:
            rec["rule_source"] = "coming-into-force provision elsewhere in the amending Act"
        else:
            rec["rule_source"] = "none: in force on royal assent (Interpretation Act, s. 5(2))"
            rec["rules"].append({"label": "", "text": f"No application or coming-into-force provision for this section, so it came into force on royal assent, {info.get('assent')}.",
                                 "covers": None, "parsed": {"kind": "in_force", "date": info.get("assent"), "flags": ["default_assent"], "text": ""}})
    return rec


# ---------------------------------------------------------------- main build
def build(sections_filter: set[str] | None, out_dir: str, max_versions: int | None = None):
    t0 = time.time()
    hist = history(ACT_PATH)
    if max_versions:
        hist = hist[-max_versions:]
    print(f"{len(hist)} consolidations of the ITA, {hist[0]['commit_date']} to {hist[-1]['commit_date']}", flush=True)
    wordings: dict[str, list[dict]] = {}
    last_text: dict[str, str] = {}
    meta_last = None
    latest = None
    versions = []
    cache = os.environ.get("ITA_CACHE", os.path.join(os.path.dirname(gitdata_repo()), "ita-versions"))
    for i, h in enumerate(hist):
        cached = os.path.join(cache, f"{h['sha']}.xml")
        if os.path.exists(cached) and os.path.getsize(cached) > 1_000_000:
            raw = open(cached, "rb").read()
        else:
            raw = batch_read([ACT_PATH], rev=h["sha"])[ACT_PATH]
        act = parse_act(raw)
        meta = act["meta"]
        v = {"sha": h["sha"], "commit_date": h["commit_date"], "current_to": h["current_to"], "consolidation": meta.get("consolidation_date"),
             "xml": f"{BLOB}/{h['sha']}/{ACT_PATH}"}
        versions.append(v)
        for lab, p in act["provisions"].items():
            if sections_filter and p["section"] not in sections_filter:
                continue
            txt = p["text"]
            if last_text.get(lab) == txt:
                w = wordings[lab][-1]
                w["last_seen"] = i
                continue
            last_text[lab] = txt
            wordings.setdefault(lab, []).append({
                "text": txt, "latest": p["latest"], "inforce": p["inforce"], "fid": p["fid"], "id": p["id"],
                "first_seen": i, "last_seen": i, "note": p["note"], "kind": p["kind"],
            })
        meta_last = meta
        latest = act
        print(f"  [{i + 1}/{len(hist)}] {h['commit_date']} consolidation {meta.get('consolidation_date')} "
              f"({len(act['provisions'])} provisions) {time.time() - t0:.0f}s", flush=True)

    statutes = Statutes()
    os.makedirs(os.path.join(out_dir, "ita", "sections"), exist_ok=True)
    index = []
    by_section: dict[str, dict] = {}
    n_changes = n_linked = 0
    for lab, ws in wordings.items():
        p = latest["provisions"].get(lab)
        sec_label = p["section"] if p else lab.split("(")[0].split(" ")[0]
        sec = latest["sections"].get(sec_label, {})
        hist_items = sec.get("history", [])
        changes = []
        # Each wording after the first came from a change. The oldest wording we hold is linked too, unless its
        # date only matches Justice's baseline history item (the single item listing every amendment up to the
        # 2019 point-in-time system), which says nothing reliable about this provision.
        for k, w in enumerate(ws):
            d = w["latest"]
            cands = [hn for hn in hist_items if hn.get("inforce") == d] if d else []
            recs = []
            for hn in cands:
                cits = parse_citation(hn["citation"])
                baseline = hn["citation"].startswith("R.S.") or hn["citation"].count(";") >= 2 or len(cits) > 2
                if baseline:
                    if k > 0:
                        cits = cits[-1:]
                    else:
                        continue
                for c in cits:
                    st = statutes.get(c["year"], c["chapter"])
                    for s in c["sections"]:
                        if s.get("lang_only") == "F":
                            continue
                        if st is None:
                            recs.append({"citation": f"S.C. {c['year']}, c. {c['chapter']}, s. {s['num']}", "section": s["num"], "inforce": hn.get("inforce"),
                                         "missing": f"S.C. {c['year']}, c. {c['chapter']} is not in Justice's annual statutes XML yet", "amending": []})
                            continue
                        rec = amendment_record(st, s["num"], lab)
                        rec["citation"] = f"S.C. {c['year']}, c. {c['chapter']}, s. {s['num']}"
                        rec["inforce"] = hn.get("inforce")
                        rec["enacted"] = hn.get("enacted")
                        rec["enact_id"] = hn.get("enact_id")
                        recs.append(rec)
            # keep the amending sections whose instructions name this provision (or an ancestor or descendant);
            # if none can be told apart, keep them all and say so
            rel = [r for r in recs if any(a.get("relevant") for a in r.get("amending", []))]
            amends = rel if rel else recs
            unresolved = bool(recs) and not rel
            if k > 0:
                n_changes += 1
                if amends:
                    n_linked += 1
            # store each distinct amendment record once per section file and refer to it by id
            S = by_section.setdefault(sec_label, {"section": sec_label, "note": sec.get("note", ""), "part_of": sec.get("part_of", ""), "amendments": {}, "provisions": {}})
            ids = []
            for r in amends:
                slim = dict(r)
                slim["amending"] = [dict(a, new_text=(a.get("new_text") or "")[:600]) for a in r.get("amending", []) if a.get("relevant") or not unresolved_filter(r)]
                key = hashlib.sha1(json.dumps(slim, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
                S["amendments"][key] = slim
                ids.append(key)
            changes.append({"wording": k, "in_force": d, "amendments": ids, "first_wording": k == 0,
                            "targets_unresolved": unresolved, "unlinked": not amends})
        long = max(len(w["text"]) for w in ws) > TEXT_LIMIT
        entry = {
            "label": lab,
            "kind": ws[-1]["kind"],
            "note": ws[-1]["note"],
            "added": ws[0]["first_seen"] > 0,
            "long": long,
            "wordings": [{
                "text": None if long else w["text"], "chars": len(w["text"]), "in_force_from": w["latest"],
                "first_seen": versions[w["first_seen"]]["commit_date"], "first_current_to": versions[w["first_seen"]]["current_to"],
                "last_seen": versions[w["last_seen"]]["commit_date"], "last_current_to": versions[w["last_seen"]]["current_to"],
                "xml": versions[w["first_seen"]]["xml"],
            } for w in ws],
            "changes": changes,
            "repealed_or_gone": p is None,
        }
        S = by_section.setdefault(sec_label, {"section": sec_label, "note": sec.get("note", ""), "part_of": sec.get("part_of", ""), "amendments": {}, "provisions": {}})
        S["provisions"][lab] = entry
        index.append([lab, sec_label, ws[-1]["note"] or "", len(ws)])

    for s, S in by_section.items():
        fn = os.path.join(out_dir, "ita", "sections", f"{s}.json")
        with open(fn, "w", encoding="utf-8") as f:
            json.dump(S, f, ensure_ascii=False, separators=(",", ":"))
    meta_out = {
        "act": "Income Tax Act (R.S.C., 1985, c. 1 (5th Supp.))",
        "source": "github.com/justicecanada/laws-lois-xml",
        "consolidations": versions,
        "current_to": versions[-1]["current_to"],
        "built_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "annual_statutes_sha": statutes.sha,
        "provisions": len(index),
        "changes": n_changes,
        "changes_linked": n_linked,
        "licence": "Contains information licensed under the Open Government Licence – Canada. Not an official version.",
    }
    with open(os.path.join(out_dir, "ita", "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta_out, f, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "ita", "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, separators=(",", ":"))
    print(f"done: {len(index)} provisions, {n_changes} changes since the first consolidation, {n_linked} linked to an amending Act, {time.time() - t0:.0f}s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sections", default="")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "site", "data"))
    ap.add_argument("--max-versions", type=int, default=0)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    build(set(a.sections.split(",")) if a.sections else None, a.out, a.max_versions or None)
