# End-to-end acceptance test, live site (2026-12-18)

Run against https://roboht.github.io/which-wording-applies/ in the T3 Code browser (Chromium, incognito profile so nothing came from cache), after the final deploy of the dataset current to November 29, 2026.

| # | Flow | Result | Screenshot |
|---|---|---|---|
| 0 | Home page loads the dataset summary (47 consolidations, 2,740 of 2,796 changes linked) and links to the evaluation | Pass | `live-00-home.png` |
| 1 | Preset "123.3, calendar 2022" | Pass. "The wording in force from June 20, 2024 applies", decided by S.C. 2024, c. 15, s. 31(2), with the warning that the December 31, 2022 wording is the 2016 one | `live-01-123.3-2022.png` |
| 2 | Preset "125(5.1)(a), calendar 2022", then "Compare with the year-end wording" | Pass. The 2019 ($11,250) wording applies, decided by S.C. 2022, c. 19, s. 21(2); the diff strikes "B ÷ $90,000" and highlights "B/$11,250", with its legend | `live-02-125-5.1-a-2022-diff.png` |
| 3 | Type `89(1) "low`, pick the suggestion, set May 1, 2022 to April 30, 2023, Resolve | Pass. Suggestion found from a partial quoted term; the June 20, 2024 wording applies under S.C. 2024, c. 15, s. 20(3); the URL updates for sharing | `live-03a-autocomplete.png`, `live-03b-typed-89-1-lrip.png` |
| 4 | Preset "125(5.1)(a), May to Nov 2022 short year" | Pass. The December 15, 2022 ($90,000) wording governs although the year ended before it was consolidated | (checked in the DOM) |
| 5 | Preset "18.2(2) EIFEL, calendar 2023" | Pass. "This provision does not apply to this year", decided by S.C. 2024, c. 15, s. 7(2), with a caveat that the rule's exception for straddling years must be read | `live-04-18.2-2-eifel-2023.png` |
| 6 | Preset "18(1)(h), calendar 2024" | Pass. The 2018 wording, current, no warning | (checked in the DOM) |
| 7 | Errors: `125(5.1)(z)`; a year that ends before it begins; a year longer than 53 weeks | Pass. "Did you mean 125(5.1)(a), 125(5.1)(b)?"; "The taxation year has to begin before it ends."; "A taxation year cannot be longer than 53 weeks (ITA 249.1)." | (checked in the DOM) |
| 8 | A 2026 amendment: 12(1)(t), calendar 2025 | Pass. The March 26, 2026 wording applies, decided by S.C. 2026, c. 3, s. 2(2) ("deemed to have come into force on April 16, 2024"), labelled as the Parliament of Canada's bill as passed at royal assent | `live-07-12-1-t-2025-parliament-bill.png` |
| 9 | Evaluation page | Pass. Scorecard (16/24 vs 24/24), 24 cases side by side, answers rendered from markdown, red badge for a wrong wording | `live-06-eval-123.3-answers.png` |
| 10 | Phone width (390 x 844) | Pass by measurement: the form stacks, every block sits inside the viewport and nothing scrolls sideways (document width 375 px). The T3 browser could not capture an image at that size while its window was hidden | (measured) |

The MCP endpoint is tested separately: contract tests in `test/mcp.test.mjs` against the local server, and the Worker run under workerd with `wrangler dev` (`which_wording_applies` for 125(5.1)(a), calendar 2022, returned `resolved`, the 2019 wording, `year_end_wording_differs: true`).
