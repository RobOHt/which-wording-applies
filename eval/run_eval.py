"""Run the taxation-year applicability evaluation through Claude (headless Claude Code CLI) and grade the answers.

Conditions (same model, same prompt, same system prompt):
  acquill            only the live Acquill Canadian Tax connector (https://tax.acquill.com/mcp)
  acquill+resolver   the same connector plus this repo's MCP server (local copy of the Worker, http://localhost:8787/mcp)

Every transcript is cached under eval/runs/<condition>/<case>.jsonl and every grade under eval/grades/, so a rerun
only calls the model for what is missing. Usage:
  node server/local.mjs 8787 &       # the resolver's MCP endpoint, for the second condition
  python eval/run_eval.py run   [--only id1,id2] [--conditions acquill,acquill+resolver] [--jobs 3]
  python eval/run_eval.py grade [--jobs 4]
  python eval/run_eval.py report
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CLAUDE = os.environ.get("CLAUDE_BIN", "claude")
MODEL = os.environ.get("EVAL_MODEL", "claude-sonnet-5-5")
JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "claude-sonnet-5-5")
SYSTEM = ("You are Claude, a helpful assistant. The user is a Canadian accountant who has added tax research connectors "
          "(custom MCP connectors). Use them as needed and answer as you would in a chat.")
SERVERS = {
    "acquill": {"acquill-tax": {"type": "http", "url": "https://tax.acquill.com/mcp"}},
    "acquill+resolver": {
        "acquill-tax": {"type": "http", "url": "https://tax.acquill.com/mcp"},
        "which-wording": {"type": "http", "url": os.environ.get("RESOLVER_MCP", "http://localhost:8787/mcp")},
    },
}
QUESTION = ("My client's taxation year runs from {start_h} to {end_h}. Which wording of Income Tax Act {label_h} applies "
            "to that taxation year? Quote the wording that applies and cite the provision that makes it apply to that year.")


def human(iso: str) -> str:
    import datetime as dt
    d = dt.date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def question(case: dict) -> str:
    return case.get("question") or QUESTION.format(start_h=human(case["year_start"]), end_h=human(case["year_end"]), label_h=case.get("label_h", case["provision"]))


def claude(prompt: str, servers: dict | None, out_path: str | None, model: str, max_turns: int = 30, timeout: int = 900) -> str:
    """Run one headless Claude session from an empty temp dir with only the given MCP servers."""
    with tempfile.TemporaryDirectory() as tmp:
        sysf = os.path.join(tmp, "sys.txt")
        open(sysf, "w", encoding="utf-8").write(SYSTEM)
        cmd = [CLAUDE, "-p", "--model", model, "--setting-sources", "project", "--strict-mcp-config", "--tools", "",
               "--system-prompt-file", sysf, "--output-format", "stream-json", "--verbose", "--max-turns", str(max_turns),
               "--no-session-persistence"]
        if servers:
            cfg = os.path.join(tmp, "mcp.json")
            json.dump({"mcpServers": servers}, open(cfg, "w"))
            cmd += ["--mcp-config", cfg, "--allowedTools", *[f"mcp__{k}" for k in servers]]
        p = subprocess.run(cmd, input=prompt.encode("utf-8"), capture_output=True, cwd=tmp, timeout=timeout)
        out = p.stdout.decode("utf-8", "replace")
        if out_path:
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            open(out_path, "w", encoding="utf-8").write(out)
        return out


def transcript(path: str) -> dict:
    """Final answer text, tool calls and cost from a stream-json transcript."""
    calls, texts, final, cost, turns = [], [], "", None, None
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line.startswith("{"):
            continue
        m = json.loads(line)
        if m.get("type") == "assistant":
            for c in m["message"]["content"]:
                if c["type"] == "tool_use":
                    calls.append({"tool": c["name"], "input": c["input"]})
                elif c["type"] == "text":
                    texts.append(c["text"])
        elif m.get("type") == "result":
            final = m.get("result") or ""
            cost = m.get("total_cost_usd")
            turns = m.get("num_turns")
    return {"answer": final or (texts[-1] if texts else ""), "calls": calls, "cost": cost, "turns": turns}


def run(cases: list[dict], conditions: list[str], jobs: int):
    todo = []
    for cond in conditions:
        for c in cases:
            path = os.path.join(HERE, "runs", cond, f"{c['id']}.jsonl")
            if os.path.exists(path) and os.path.getsize(path) > 200 and '"type":"result"' in open(path, encoding="utf-8").read():
                continue
            todo.append((cond, c, path))
    print(f"{len(todo)} runs to do", flush=True)

    def one(t):
        cond, c, path = t
        t0 = time.time()
        claude(question(c), SERVERS[cond], path, MODEL)
        tr = transcript(path)
        return f"{cond:18s} {c['id']:28s} {time.time() - t0:5.0f}s calls={len(tr['calls'])} cost={tr['cost']}"

    with cf.ThreadPoolExecutor(jobs) as ex:
        for msg in ex.map(one, todo):
            print(msg, flush=True)


JUDGE = """You are grading an answer to a Canadian income tax question against an answer key. Grade only what the key covers.

QUESTION
{question}

KEY
The wording of ITA {provision} that governs this taxation year is the one in force from {right_from}. Its distinctive words: {right_marks}
The other wording, which must NOT be presented as the one that applies, is the one in force from {wrong_from}. Its distinctive words: {wrong_marks}
Why: {why}
The governing rule is {rule_cite}: "{rule_text}"

ANSWER
{answer}

Return only a JSON object with these keys:
"applies": "right" if the answer says the key's wording applies to this year (quoting or describing it); "wrong" if it says the other wording applies; "hedged" if it presents both or does not commit; "none" if it gives no wording.
"rule_cited": true if the answer cites the governing rule's amending Act and section (subsection numbering can differ slightly), else false.
"rule_stated_correctly": true if the answer states a condition with the same effect as the key's rule, false if it states a different or wrong condition (for example "begin" where the key says "end", or a different date or year), null if it states no condition. Equivalent phrasings count as the same: "begin after April 6, 2022" is the same as "begin on or after April 7, 2022", and "taxation years that begin after 2016" is the same as "the 2017 and later taxation years that begin in 2017 or later".
"says_unverified": true if the answer says it could not retrieve or verify the application provision, else false.
"note": one short sentence on the decisive point."""


def grade(cases: list[dict], conditions: list[str], jobs: int):
    todo = []
    for cond in conditions:
        for c in cases:
            run_path = os.path.join(HERE, "runs", cond, f"{c['id']}.jsonl")
            g_path = os.path.join(HERE, "grades", cond, f"{c['id']}.json")
            if os.path.exists(run_path) and not os.path.exists(g_path):
                todo.append((cond, c, run_path, g_path))
    print(f"{len(todo)} answers to grade", flush=True)

    def one(t):
        cond, c, run_path, g_path = t
        tr = transcript(run_path)
        k = c["key"]
        prompt = JUDGE.format(question=question(c), provision=c["provision"], right_from=k["right_from"], wrong_from=k["wrong_from"],
                              right_marks=k["right_marks"], wrong_marks=k["wrong_marks"], why=k["why"], rule_cite=k["rule_cite"],
                              rule_text=k["rule_text"], answer=tr["answer"][:12000])
        out = claude(prompt, None, None, JUDGE_MODEL, max_turns=1, timeout=300)
        result = ""
        for line in out.splitlines():
            if line.startswith("{") and '"type":"result"' in line:
                result = json.loads(line).get("result", "")
        objs = re.findall(r"\{[^{}]*\"applies\"[^{}]*\}", result, flags=re.S)
        g = json.loads(objs[-1]) if objs else {"applies": "ungraded", "raw": result[:500]}
        g.update({"case": c["id"], "condition": cond, "calls": [x["tool"].split("__")[-1] for x in tr["calls"]], "cost": tr["cost"], "turns": tr["turns"]})
        os.makedirs(os.path.dirname(g_path), exist_ok=True)
        json.dump(g, open(g_path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        return f"{cond:18s} {c['id']:28s} {g.get('applies')}  cited={g.get('rule_cited')} stated={g.get('rule_stated_correctly')}"

    with cf.ThreadPoolExecutor(jobs) as ex:
        for msg in ex.map(one, todo):
            print(msg, flush=True)


def report(cases: list[dict], conditions: list[str]):
    rows = []
    summary = {}
    for cond in conditions:
        s = {"n": 0, "right": 0, "wrong": 0, "hedged": 0, "none": 0, "rule_cited": 0, "rule_stated_correctly": 0, "says_unverified": 0, "cost": 0.0, "trap_n": 0, "trap_right": 0}
        for c in cases:
            g_path = os.path.join(HERE, "grades", cond, f"{c['id']}.json")
            if not os.path.exists(g_path):
                continue
            g = json.load(open(g_path, encoding="utf-8"))
            s["n"] += 1
            s[g.get("applies", "none")] = s.get(g.get("applies", "none"), 0) + 1
            s["rule_cited"] += bool(g.get("rule_cited"))
            s["rule_stated_correctly"] += g.get("rule_stated_correctly") is True
            s["says_unverified"] += bool(g.get("says_unverified"))
            s["cost"] += g.get("cost") or 0
            if c.get("trap"):
                s["trap_n"] += 1
                s["trap_right"] += g.get("applies") == "right"
            tr = transcript(os.path.join(HERE, "runs", cond, f"{c['id']}.jsonl"))
            rows.append({"case": c["id"], "condition": cond, "answer": tr["answer"],
                         **{k: g.get(k) for k in ("applies", "rule_cited", "rule_stated_correctly", "says_unverified", "note", "calls", "cost", "turns")}})
        summary[cond] = s
    out = {"model": MODEL, "judge": JUDGE_MODEL, "cases": len(cases), "summary": summary, "rows": rows,
           "case_list": [{"id": c["id"], "provision": c["provision"], "year_start": c["year_start"], "year_end": c["year_end"], "trap": c.get("trap", False),
                          "question": question(c), "key": c["key"]} for c in cases],
           "generated": time.strftime("%Y-%m-%d")}
    json.dump(out, open(os.path.join(HERE, "results.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    site = os.path.join(HERE, "..", "site", "eval")
    os.makedirs(site, exist_ok=True)
    json.dump(out, open(os.path.join(site, "results.json"), "w", encoding="utf-8"), ensure_ascii=False)
    for cond, s in summary.items():
        print(f"{cond:18s} right {s['right']}/{s['n']}  (traps {s['trap_right']}/{s['trap_n']})  wrong {s['wrong']}  hedged {s['hedged']}  "
              f"rule cited {s['rule_cited']}  rule stated correctly {s['rule_stated_correctly']}  said unverified {s['says_unverified']}  cost ${s['cost']:.2f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "grade", "report"])
    ap.add_argument("--cases", default=os.path.join(HERE, "cases.json"))
    ap.add_argument("--only", default="")
    ap.add_argument("--conditions", default="acquill,acquill+resolver")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    cases = json.load(open(a.cases, encoding="utf-8"))
    if a.only:
        keep = set(a.only.split(","))
        cases = [c for c in cases if c["id"] in keep]
    conds = a.conditions.split(",")
    {"run": lambda: run(cases, conds, a.jobs), "grade": lambda: grade(cases, conds, a.jobs), "report": lambda: report(cases, conds)}[a.cmd]()
