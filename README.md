# Which wording applies

Which wording of an Income Tax Act provision governs a given taxation year, decided by the amending Act's own application provision rather than by the date the consolidation changed.

**Live:** https://roboht.github.io/which-wording-applies/

Justice Canada's consolidated Income Tax Act says so itself: "Application provisions are not included in the consolidated text; see relevant amending Acts." The wording in force on a date is therefore not always the wording that governs a taxation year. S.C. 2024, c. 15, s. 31 added "substantive CCPC" to section 123.3 on June 20, 2024, and its subsection (2) makes that wording apply to "taxation years that end on or after April 7, 2022", so a calendar 2022 year takes a wording that no consolidation showed until 2024. S.C. 2022, c. 19, s. 21 changed the taxable capital grind in 125(5.1)(a) from $11,250 to $90,000 on December 15, 2022, but only for "taxation years that begin on or after April 7, 2022", so a calendar 2022 year keeps the old wording although the wording in force on December 31, 2022 is the new one.

This project reads the three official sources that settle those questions, all published by Justice Canada at [github.com/justicecanada/laws-lois-xml](https://github.com/justicecanada/laws-lois-xml):

1. every consolidation of the Act since February 26, 2021 (47 versions), which gives each wording a provision has had and the date it came into force;
2. the amendment history on each section (`HistoricalNoteSubItem`), which names the amending Act and section behind each change;
3. the amending Acts as enacted (annual statutes XML), whose `amending` subsections name the provision they change and whose application or coming-into-force subsections say which taxation years the change governs.

The resolver applies those rules to a taxation year, quotes each one, and says so plainly when a rule turns on facts (transactions after a date, elections, exceptions) or needs a person to read it.

It comes in three forms that share one resolver (`site/js/resolver.js`):

- the web page (GitHub Pages);
- an MCP server (`worker/`, Streamable HTTP, stateless) with two read-only tools, `which_wording_applies` and `provision_history`, built to sit next to the [Acquill Canadian Tax](https://tax.acquill.com) connector;
- the static dataset (`data/ita/sections/<section>.json`), rebuilt every week by GitHub Actions from Justice Canada's repository.

More detail, the evaluation and the test results follow below as they land.

## Running it locally

```sh
# data: a blob-filtered clone of Justice Canada's XML repo plus every consolidation of the ITA
git clone --filter=blob:none --no-checkout https://github.com/justicecanada/laws-lois-xml.git .cache/laws-lois-xml
mkdir -p .cache/ita-versions
git -C .cache/laws-lois-xml log --format=%H -- eng/acts/I-3.3.xml | xargs -P 8 -I{} curl -sS --compressed -o .cache/ita-versions/{}.xml https://raw.githubusercontent.com/justicecanada/laws-lois-xml/{}/eng/acts/I-3.3.xml
git -C .cache/laws-lois-xml checkout HEAD -- annual-statutes-lois-annuelles/en
ITA_CACHE=.cache/ita-versions python pipeline/build.py --out site/data   # about 10 minutes

node server/local.mjs 8787    # the page at http://localhost:8787/ and the MCP endpoint at http://localhost:8787/mcp
npm test                      # resolver, MCP contract and real-case tests
```

## Licence

Code: MIT. The legislative text in the dataset contains information licensed under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada). It is not an official version of the Income Tax Act or of any amending Act, and nothing here is tax advice.
