"""Parse a Justice Canada annual statute XML file (Bill Exchange DTD, e.g. annual-statutes-lois-annuelles/en/2022/2022-c19_E.xml).

Returns the statute's identity and its top-level sections in order, each with:
  num          section number in the amending Act ("21")
  type         "amending", "CIF", "transitional" or None
  act          the Act being amended under the heading in force at that point ("Income Tax Act", ...)
  text         the section's own text when it has no subsections
  subsections  [{label: "(1)", num: "1", type, text, amended_text}]
Standalone coming-into-force sections are kept too, so a rule for section 21 can be found elsewhere in the Act.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from actxml import inline_text, local, norm

ACT_HEADING = re.compile(
    r"^(?P<cite>(?:R\.S\.(?:C\.)?,? (?:\d{4}, )?c\. [A-Z0-9.\-]+(?: \(\d+(?:st|nd|rd|th) Supp\.\))?"
    r"|S\.C\. \d{4}, c\. \d+|\d{4}, c\. \d+(?:, s\. \d+)?|C\.R\.C\.,? c\. \d+|SOR/\d{2,4}-\d+))\s*"
    r"(?P<title>[A-Z].*?(?:Act|Regulations|Code|Rules)(?:, \d{4})?(?: \(\w+\))?)$"
)


def amended_summary(el) -> str:
    """Plain text of an AmendedText block (the new wording put into the amended Act)."""
    parts = []
    for c in el.iter():
        t = local(c.tag)
        if t == "Label" and c.text:
            parts.append(c.text.strip())
        elif t in ("Text", "FormulaText", "MarginalNote") :
            parts.append(inline_text(c))
    return norm(" ".join(p for p in parts if p))


def sub_record(el) -> dict:
    lab = ""
    text = []
    amended = []
    for c in el:
        t = local(c.tag)
        if t == "Label":
            lab = norm("".join(c.itertext()))
        elif t == "Text":
            text.append(inline_text(c))
        elif t == "AmendedText":
            amended.append(amended_summary(c))
        elif t in ("Paragraph", "Subparagraph"):
            # paragraphs of a CIF rule ("except that (a) ... (b) ...") are part of its text
            text.append(norm(" ".join(x for x in (inline_text(cc) if local(cc.tag) in ("Label", "Text") else "" for cc in c.iter()) if x)))
        elif t.startswith("Continued"):
            text.append(inline_text(c))
        elif t == "FormulaGroup":
            text.append(norm(" ".join(inline_text(x) for x in c.iter() if local(x.tag) in ("FormulaText", "FormulaConnector", "FormulaTerm") or (local(x.tag) == "Text"))))
    m = re.match(r"\((\d+(?:\.\d+)?)\)", lab)
    return {
        "label": lab,
        "num": m.group(1) if m else lab.strip("()"),
        "type": el.get("type"),
        "text": norm(" ".join(text)),
        "amended_text": norm(" ".join(amended))[:4000],
    }


def parse_annual(xml_bytes: bytes) -> dict:
    root = ET.fromstring(xml_bytes)
    ident = root.find("Identification")
    info = {"bill": "", "short_title": "", "long_title": "", "assent": None, "parliament": ""}
    if ident is not None:
        info["bill"] = norm(ident.findtext("BillNumber") or "")
        st = ident.find("ShortTitle")
        info["short_title"] = norm("".join(st.itertext())) if st is not None else ""
        lt = ident.find("LongTitle")
        info["long_title"] = norm("".join(lt.itertext())) if lt is not None else ""
        p = ident.find("Parliament")
        if p is not None:
            info["parliament"] = f"{norm(p.findtext('Number') or '')}-{norm(p.findtext('Session') or '')}"
        for stg in ident.iter("Stages"):
            if stg.get("stage") == "assented-to":
                y, m, d = stg.findtext("Date/YYYY"), stg.findtext("Date/MM"), stg.findtext("Date/DD")
                if y and m and d:
                    info["assent"] = f"{y}-{int(m):02d}-{int(d):02d}"
    if not info["short_title"]:
        # some bills carry the short title in the body ("This Act may be cited as ...")
        txt = norm("".join(root.itertext()))
        m = re.search(r"This Act may be cited as the ([^.]+?)\.", txt)
        if m:
            info["short_title"] = m.group(1)

    body = root.find("Body")
    sections = []
    act = None
    if body is None:
        return {"info": info, "sections": sections}
    for el in body:
        t = local(el.tag)
        if t == "Heading":
            title = norm(" ".join(x.strip() for x in el.itertext() if x.strip()))
            m = ACT_HEADING.match(title.replace(" ", " "))
            if m:
                act = m.group("title").strip()
            elif re.match(r"^PART \d+", title) and "Amendments to the" not in title:
                act = None if not re.search(r"Act|Regulations", title) else act
            continue
        if t != "Section":
            continue
        num = ""
        own_text = []
        subs = []
        amended = []
        for c in el:
            ct = local(c.tag)
            if ct == "Label":
                num = norm("".join(c.itertext()))
            elif ct == "Text":
                own_text.append(inline_text(c))
            elif ct == "Subsection":
                subs.append(sub_record(c))
            elif ct == "AmendedText":
                amended.append(amended_summary(c))
        sections.append({
            "num": num,
            "type": el.get("type"),
            "act": act,
            "note": norm(el.findtext("MarginalNote") or ""),
            "text": norm(" ".join(own_text)),
            "amended_text": norm(" ".join(amended))[:4000],
            "subsections": subs,
        })
    return {"info": info, "sections": sections}


if __name__ == "__main__":
    import json
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    data = parse_annual(open(sys.argv[1], "rb").read())
    print(json.dumps(data["info"], ensure_ascii=False))
    for want in sys.argv[2:]:
        for s in data["sections"]:
            if s["num"] == want:
                print(json.dumps(s, ensure_ascii=False, indent=1)[:3000])
