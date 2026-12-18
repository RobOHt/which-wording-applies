"""Parse a Justice Canada consolidated Act XML file (e.g. eng/acts/I-3.3.xml) into provisions.

Every provision (section, subsection, paragraph, subparagraph, clause, subclause, definition) gets:
  label        canonical label, e.g. "125(5.1)(a)" or '248(1) "personal or living expenses"'
  section      the section it belongs to, e.g. "125"
  kind         Section, Subsection, Paragraph, ...
  note         marginal note (heading) if any
  fid / id     lims:fid (stable across versions) and lims:id (changes when amended)
  inforce      lims:inforce-start-date of the element itself
  latest       newest lims:inforce-start-date anywhere inside the element (when its wording last changed)
  text         the provision's full wording, nested items on their own indented lines

Each section also carries its HistoricalNote entries (amendment history) with their dates and enact ids.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

LIMS = "{http://justice.gc.ca/lims}"

PROVISION_TAGS = ["Section", "Subsection", "Paragraph", "Subparagraph", "Clause", "Subclause", "Subsubclause"]
SKIP_TAGS = {"HistoricalNote", "MarginalNote", "Label", "Footnote", "FootnoteRef", "ReaderNote"}
CONTINUED_PREFIX = "Continued"


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def inline_text(el) -> str:
    """Flatten an inline element (Text, MarginalNote, ...) to plain text, skipping footnote markers."""
    parts = []

    def walk(e):
        t = local(e.tag)
        if t in ("FootnoteRef", "Footnote"):
            if e.tail:
                parts.append(e.tail)
            return
        if e.text:
            parts.append(e.text)
        for c in e:
            walk(c)
        if e is not el and e.tail:
            parts.append(e.tail)

    walk(el)
    return norm("".join(parts))


def child_text(el, name: str) -> str:
    for c in el:
        if local(c.tag) == name:
            return inline_text(c)
    return ""


def attr(el, name: str) -> str | None:
    return el.get(LIMS + name)


def newest_inforce(el) -> str | None:
    """Newest lims:inforce-start-date on the element or any descendant (ignores HistoricalNote)."""
    best = attr(el, "inforce-start-date")
    stack = list(el)
    while stack:
        e = stack.pop()
        if local(e.tag) == "HistoricalNote":
            continue
        d = e.get(LIMS + "inforce-start-date")
        if d and (best is None or d > best):
            best = d
        stack.extend(list(e))
    return best


def render(el, depth: int = 0) -> list[str]:
    """Render a provision-like element to indented lines."""
    lines: list[str] = []
    pad = "  " * depth
    tag = local(el.tag)
    label = child_text(el, "Label")
    head = (label + " ") if label else ""
    first = True

    def emit(text: str, d: int = depth):
        nonlocal first, head
        text = norm(text)
        if not text:
            return
        if first:
            lines.append(("  " * d) + head + text)
            first = False
            head = ""
        else:
            lines.append(("  " * d) + text)

    for c in el:
        t = local(c.tag)
        if t in SKIP_TAGS:
            continue
        if t == "Text":
            emit(inline_text(c))
        elif t in PROVISION_TAGS or t in ("Definition", "FormulaParagraph", "Item", "Provision"):
            if first and head:
                lines.append(pad + head.strip())
                first = False
                head = ""
            lines.extend(render(c, depth + 1))
        elif t == "FormulaGroup":
            if first and head:
                lines.append(pad + head.strip())
                first = False
                head = ""
            lines.extend(render_formula_group(c, depth + 1))
        elif t == "Repealed":
            emit(inline_text(c))
        elif t.startswith(CONTINUED_PREFIX):
            for cc in c:
                if local(cc.tag) == "Text":
                    emit(inline_text(cc))
                elif local(cc.tag) == "FormulaGroup":
                    lines.extend(render_formula_group(cc, depth + 1))
        elif t in ("List",):
            for item in c:
                lines.extend(render(item, depth + 1))
        elif t in ("TableGroup", "Table"):
            emit("[table] " + inline_text(c))
        else:
            txt = inline_text(c)
            if txt:
                emit(txt)
    if first and head:
        lines.append(pad + head.strip())
    return lines


def render_formula_group(el, depth: int) -> list[str]:
    lines = []
    pad = "  " * depth
    for c in el:
        t = local(c.tag)
        if t == "Formula":
            lines.append(pad + inline_text(c))
        elif t == "FormulaConnector":
            lines.append(pad + inline_text(c))
        elif t == "FormulaDefinition":
            term = child_text(c, "FormulaTerm")
            body = []
            sub = []
            for cc in c:
                tt = local(cc.tag)
                if tt == "Text":
                    body.append(inline_text(cc))
                elif tt == "FormulaParagraph":
                    sub.extend(render(cc, depth + 1))
                elif tt == "FormulaGroup":
                    sub.extend(render_formula_group(cc, depth + 1))
                elif tt.startswith(CONTINUED_PREFIX):
                    for x in cc:
                        if local(x.tag) == "Text":
                            sub.append("  " * (depth + 1) + inline_text(x))
            lines.append(pad + norm(f"{term} {' '.join(body)}"))
            lines.extend(sub)
        elif t == "FormulaParagraph":
            lines.extend(render(c, depth))
        elif t == "FormulaGroup":
            lines.extend(render_formula_group(c, depth))
    return lines


def definition_term(el) -> str:
    for c in el:
        if local(c.tag) == "Text":
            for x in c.iter():
                if local(x.tag) in ("DefinedTermEn", "DefinedTermFr"):
                    return norm("".join(x.itertext()))
    return ""


def parse_act(xml_bytes: bytes) -> dict:
    root = ET.fromstring(xml_bytes)
    meta = {
        "current_date": attr(root, "current-date"),
        "pit_date": attr(root, "pit-date"),
        "last_amended": attr(root, "lastAmendedDate"),
        "title": "",
    }
    st = root.find("Identification/ShortTitle")
    if st is not None:
        meta["title"] = norm("".join(st.itertext()))
    stages = root.find("Identification/BillHistory/Stages")
    if stages is not None:
        y, m, d = (stages.findtext("Date/YYYY"), stages.findtext("Date/MM"), stages.findtext("Date/DD"))
        if y and m and d:
            meta["consolidation_date"] = f"{y}-{int(m):02d}-{int(d):02d}"

    body = root.find("Body")
    provisions: dict[str, dict] = {}
    sections: dict[str, dict] = {}
    headings: dict[int, str] = {}

    def add(el, label: str, kind: str, section: str, parent: str | None):
        provisions[label] = {
            "label": label,
            "section": section,
            "kind": kind,
            "parent": parent,
            "note": child_text(el, "MarginalNote"),
            "fid": attr(el, "fid"),
            "id": attr(el, "id"),
            "inforce": attr(el, "inforce-start-date"),
            "latest": newest_inforce(el),
            "text": "\n".join(render(el)),
        }

    def walk(el, prefix: str, section: str, parent: str | None):
        for c in el:
            t = local(c.tag)
            if t in PROVISION_TAGS[1:]:
                lab = child_text(c, "Label")
                if not lab:
                    continue
                full = prefix + lab
                add(c, full, t, section, parent)
                walk(c, full, section, full)
            elif t == "Definition":
                term = definition_term(c)
                if not term:
                    continue
                full = f'{prefix} "{term}"'
                add(c, full, "Definition", section, parent)
                walk(c, full + " ", section, full)
            elif t.startswith(CONTINUED_PREFIX) or t in ("FormulaGroup",):
                continue

    if body is None:
        return {"meta": meta, "provisions": provisions, "sections": sections}

    for el in body:
        t = local(el.tag)
        if t == "Heading":
            level = int(el.get("level", "1") or 1)
            headings[level] = norm("".join((el.find("TitleText") if el.find("TitleText") is not None else el).itertext()))
            for k in list(headings):
                if k > level:
                    del headings[k]
            continue
        if t != "Section":
            continue
        lab = child_text(el, "Label")
        if not lab:
            continue
        add(el, lab, "Section", lab, None)
        notes = []
        for hn in el.iter():
            if local(hn.tag) == "HistoricalNoteSubItem":
                notes.append({
                    "citation": inline_text(hn),
                    "inforce": attr(hn, "inforce-start-date"),
                    "enacted": attr(hn, "enacted-date"),
                    "enact_id": attr(hn, "enactId"),
                })
        sections[lab] = {
            "label": lab,
            "note": child_text(el, "MarginalNote"),
            "part_of": " > ".join(headings[k] for k in sorted(headings)),
            "history": notes,
        }
        walk(el, lab, lab, lab)
    return {"meta": meta, "provisions": provisions, "sections": sections}


if __name__ == "__main__":
    import json
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    data = parse_act(open(sys.argv[1], "rb").read())
    print(json.dumps(data["meta"], indent=1))
    print("provisions", len(data["provisions"]), "sections", len(data["sections"]))
    for lab in sys.argv[2:]:
        p = data["provisions"].get(lab)
        print("=" * 80)
        print(json.dumps({k: v for k, v in (p or {}).items() if k != "text"}, ensure_ascii=False))
        print((p or {}).get("text", "<missing>")[:2500])
        sec = data["sections"].get((p or {}).get("section", ""), {})
        print("history:", [h for h in sec.get("history", []) if (h.get("inforce") or "") >= "2019-06"])
