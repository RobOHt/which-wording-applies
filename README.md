# Which wording applies

Which wording of an Income Tax Act provision governs a given taxation year, decided by the amending Act's own application provision rather than by the date the consolidated text changed.

**Live page** https://roboht.github.io/which-wording-applies/ · **Evaluation** https://roboht.github.io/which-wording-applies/eval.html · **MCP endpoint** `https://which-wording-applies.robinzhongsh2.workers.dev/mcp` (Streamable HTTP, two read-only tools)

![The resolver answering for section 123.3 and a calendar 2022 year](docs/uat/live-01-123.3-2022.png)

## The problem

Justice Canada's consolidated Income Tax Act carries a reader note that says "Application provisions are not included in the consolidated text; see relevant amending Acts." The consolidation tells you the wording in force on a date, but a taxation year is governed by whatever the amending Act's application provision says, and the two often differ.

- S.C. 2024, c. 15, s. 31 added "or a substantive CCPC at any time in the year" to section 123.3 on June 20, 2024, and its subsection (2) reads "Subsection (1) applies to taxation years that end on or after April 7, 2022." A calendar 2022 year therefore takes a wording that no consolidation showed until mid 2024. The CRA's T2 guide (chapter 7, line 604) describes the same rule as applying "for tax years starting after April 6, 2022", which gives a different answer for any year that began before April 7, 2022 and ended after it.
- S.C. 2022, c. 19, s. 21 changed the taxable capital grind in 125(5.1)(a) from A × B/$11,250 to A × B ÷ $90,000 on December 15, 2022, but subsection (2) applies it only to "taxation years that begin on or after April 7, 2022". A calendar 2022 year keeps the $11,250 wording even though the wording in force on December 31, 2022 is the $90,000 one, and a short year from May 1 to November 30, 2022 takes the $90,000 wording although it ended before that wording was consolidated.

This is the normal case rather than an edge case. Of the 475 amending-Act sections behind changes to the Act consolidated since February 2021, 339 carry an application or coming-into-force rule that reaches back before the date the consolidation shows the change in force.

## What it does

Give it a provision and the first and last day of a taxation year. It returns the wording that governs that year, every amendment to the provision since 2021 with the amending Act's rule quoted word for word and a verdict for each rule, and a warning when the wording in force on the year-end is a different one. When a rule turns on facts (transactions after a date, elections, an "except that" clause) or reads in a way the resolver does not evaluate, it says so and quotes the rule instead of guessing.

| Status | Meaning |
|---|---|
| `resolved` | One wording governs the year. |
| `not_yet` | The provision was added by an amendment whose rule does not reach this year. |
| `older` | An earlier wording than any held here (before February 26, 2021) governs. |
| `split` | The provision changed during the year, so one wording applies before the in-force date and the other after it. |
| `depends` | The amendment applies by the date of a transaction or event, not by taxation year. |
| `mixed`, `unclear` | A rule needs a person to read it; every rule is quoted. |

Across the 2,217 provisions changed since February 2021 and the calendar years 2021 to 2025, the resolver decides 79% of the 11,085 provision-years outright, answers another 10% with the date on which the wording changed mid-year or with the transaction date that decides it, and hands the remaining 10% to a person with every rule quoted.

It comes in three forms that share one resolver, `site/js/resolver.js`.

- **The page** (GitHub Pages), with presets for the cases above, a word-level diff against the year-end wording, and links to the exact Justice Canada XML each wording and rule came from.
- **An MCP server** live at `https://which-wording-applies.robinzhongsh2.workers.dev/mcp` (`worker/`, a Cloudflare Worker, Streamable HTTP, stateless, JSON responses) with two read-only tools, `which_wording_applies(provision, year_start, year_end)` and `provision_history(provision)`. It follows the same conventions as the [Acquill Canadian Tax](https://tax.acquill.com) connector so the two can sit side by side in Claude or ChatGPT. Run it locally with `node server/local.mjs` (MCP at `http://localhost:8787/mcp`) or deploy it with `npx wrangler deploy` from `worker/`.
- **The dataset**, `site/data/ita/sections/<section>.json`, one file per section with every provision's wordings, in-force dates, amending instructions and parsed rules.

## Evaluation

24 questions of the form "My client's taxation year runs from {start} to {end}. Which wording of Income Tax Act {provision} applies to that taxation year? Quote the wording that applies and cite the provision that makes it apply to that year." 16 of them are traps, where the wording in force on the year-end is not the one that governs the year, and 8 are controls. Every answer key was worked out by hand from the amending Act's application rule (`eval/build_cases.py` asserts the date arithmetic) and then cross-checked against the resolver, which walks every change to the provision (`test/eval_keys.test.mjs`). That cross-check caught a key of mine that was wrong and two provisions whose 2026 amendments had no readable rule at the time, which were replaced.

Each question ran through Claude Sonnet 5.5 twice with the same system prompt, once with only the live Acquill Canadian Tax connector (v0.4.0) and once with the same connector plus this MCP server. A separate Claude call graded every answer against its key, and every verdict was stable across two grading passes.

| | Right wording | On the 16 traps | Wrong | Did not commit | Stated the rule correctly | Said it could not verify the rule | Median time | Median tool calls | Cost |
|---|---|---|---|---|---|---|---|---|---|
| Acquill connector alone | 16/24 | 9/16 | 4 | 4 | 13 | 24 of 24 | 25 s | 5 | $2.63 |
| Plus this resolver | **24/24** | **16/16** | 0 | 0 | 23 | 3 | 8 s | 1 | $0.62 |

With the connector alone Claude reads the consolidation as of a date, cannot reach the amending Act's application provision, and falls back on CRA guidance or memory. It was right two thirds of the time and said in every single answer that it could not verify the rule. On 123.3 it quoted the T2 guide's "for tax years starting after April 6, 2022" and gave the pre-2024 wording as its likely answer for a calendar 2022 year, which is wrong under the Act. Every transcript and grade is in `eval/`, and the evaluation page shows them side by side.

## How it works

1. **Consolidations.** Every version of `eng/acts/I-3.3.xml` in Justice Canada's repository [justicecanada/laws-lois-xml](https://github.com/justicecanada/laws-lois-xml) since February 26, 2021 (47 consolidations, current to November 29, 2026). `pipeline/actxml.py` parses each into provisions down to the clause, plus defined terms, with `lims:fid`, `lims:id` and the newest `lims:inforce-start-date` inside each provision. A provision gets a new wording whenever its text changes between consolidations, dated by that in-force date. 33,918 provisions, 2,217 of them changed since 2021, 2,796 changes in all.
2. **Amendment history.** Each section's `HistoricalNoteSubItem` entries name the amending Act and section with their own in-force dates, which link each change to the section of the annual statute that made it (2,740 of 2,796 changes linked).
3. **Amending Acts.** `annual-statutes-lois-annuelles/en/<year>/<year>-c<N>_E.xml` gives each amending section's subsections typed `amending` (whose instruction names the provision it changes, such as "The first formula in paragraph 125(5.1)(a) of the Act is replaced by the following") and its application or coming-into-force subsections. Justice had not yet published the 2026 Acts as XML when this was built, so those come from the Parliament of Canada's text of the bill as passed at royal assent (same XML format), with the chapter number taken from LEGISinfo, and the page says so wherever one is used.
4. **Rules.** `pipeline/rules.py` reads each rule into one of six kinds (years that begin or end before or after a date, "the YYYY and subsequent taxation years", in force on a date, events after a date, or other) and flags exceptions, elections and trust or foreign affiliate years. On the 1,784 application rules attached to Income Tax Act amendments in the 2012 to 2025 annual statutes it recognizes 91%. The rest are quoted with no verdict.
5. **Resolver.** `site/js/resolver.js` applies the rules to the taxation year change by change and compares the result with the wording in force on the year-end. It runs in the browser, in the Worker and in the tests.

## Tests

`npm test` runs 42 tests, which cover the resolver's unit tests (including impossible dates such as 2026-02-30, which are refused rather than rolled over), MCP contract tests against the local server on the real dataset (initialize, tools/list annotations, both trap cases, errors, HTTP 405 and 202), and the 24 evaluation keys checked against the resolver. The Worker was also run under workerd with `wrangler dev` before deploying. Browser screenshots of every main flow on the live page are in `docs/uat/`.

## Limits

- Wordings before the February 26, 2021 consolidation are not held, so a year governed by an older wording comes back as `older`.
- "The 2023 and subsequent taxation years" is read as the taxation years that end in 2023 or later, which is the usual reading for a corporation but is not stated in the Act; the resolver says so whenever a non-calendar year meets such a rule.
- Rules with exceptions are evaluated on their main rule and flagged. Rules that turn on facts are flagged, not decided.
- Only the Income Tax Act for now. The Income Tax Regulations and the Excise Tax Act have the same XML and would follow the same path.
- Not an official version, and research material rather than tax advice.

## Running it locally

```sh
# data: a blob-filtered clone of Justice Canada's XML repo plus every consolidation of the ITA
git clone --filter=blob:none --no-checkout https://github.com/justicecanada/laws-lois-xml.git .cache/laws-lois-xml
mkdir -p .cache/ita-versions
git -C .cache/laws-lois-xml log --format=%H -- eng/acts/I-3.3.xml | xargs -P 8 -I{} curl -sS --compressed -o .cache/ita-versions/{}.xml https://raw.githubusercontent.com/justicecanada/laws-lois-xml/{}/eng/acts/I-3.3.xml
git -C .cache/laws-lois-xml checkout HEAD -- annual-statutes-lois-annuelles/en
ITA_CACHE=.cache/ita-versions python pipeline/build.py --out site/data   # about 10 minutes

node server/local.mjs 8787    # the page at http://localhost:8787/ and the MCP endpoint at http://localhost:8787/mcp
npm test
python eval/run_eval.py run && python eval/run_eval.py grade && python eval/run_eval.py report   # needs the Claude Code CLI
scripts/deploy-pages.sh       # publishes site/ to the gh-pages branch
```

`ci/github-pages.yml` is a GitHub Actions workflow that does the rebuild and deploy every week. It sits outside `.github/workflows/` because the token that published this repository cannot create workflows; move it there to switch it on.

## Licence

Code is MIT. The legislative text in the dataset contains information licensed under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada), and bill text comes from the Parliament of Canada. Neither is an official version of the Income Tax Act or of any amending Act.
