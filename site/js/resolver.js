// Which wording of an Income Tax Act provision applies to a taxation year.
//
// Input: one provision entry from site/data/ita/sections/<section>.json (built by pipeline/build.py):
//   wordings[k] = { text, in_force_from, first_seen, last_seen, ... }   every wording since the 2021-02-26 consolidation
//   changes[k]  = { in_force, amendments: [{ citation, act_title, bill, assent, amending[], rules[{ text, parsed }] }] }
// changes[k] describes the amendment that produced wordings[k]; changes[0] is the amendment behind the oldest
// wording we hold (if it is recent enough to be linked).
//
// The consolidated text never says which taxation years an amendment governs: that is in the amending Act's own
// application provision ("Subsection (1) applies to taxation years that begin on or after April 7, 2022."). This
// module applies those rules to a taxation year. No rule is ever paraphrased: every verdict carries the rule's text.

const OPS = {
  'after': (a, b) => a > b,
  'on or after': (a, b) => a >= b,
  'before': (a, b) => a < b,
  'on or before': (a, b) => a <= b,
};

export const ISO = /^\d{4}-\d{2}-\d{2}$/;

export function validDate(s) {
  if (!ISO.test(s || '')) return false;
  const [y, m, d] = s.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === m - 1 && dt.getUTCDate() === d;
}

export function addDays(iso, n) {
  const [y, m, d] = iso.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + n));
  return dt.toISOString().slice(0, 10);
}

/** Normalize what a person or a model types into a provision label: "s. 125(5.1)(a)", "ITA 125 (5.1)(a)",
 *  "paragraph 125(5.1)(a)" -> "125(5.1)(a)". Definitions: 'substantive CCPC in 248(1)' -> '248(1) "substantive CCPC"'. */
export function normalizeLabel(input) {
  let s = String(input || '').trim();
  s = s.replace(/[“”«»]/g, '"').replace(/[’]/g, "'");
  const def = s.match(/^(?:the )?definition (?:of )?"?(.+?)"? in (?:subsection |section |s\. |ss\. )?(\d+(?:\.\d+)*(?:\([0-9.]+\))?)$/i)
    || s.match(/^"?(.+?)"? in (?:subsection |section |s\. )?(\d+(?:\.\d+)*(?:\([0-9.]+\))?)$/i);
  if (def && /[a-z]/i.test(def[1]) && !/^\d/.test(def[1])) return `${def[2].replace(/\s+/g, '')} "${def[1].trim()}"`;
  const q = s.match(/^(.*?)\s*"(.+)"\s*$/);
  if (q) return `${normalizeLabel(q[1])} "${q[2].trim()}"`;
  s = s.replace(/^(?:ITA|Income Tax Act)\s*,?\s*/i, '');
  s = s.replace(/^(?:ss?\.|sections?|subsections?|paragraphs?|subparagraphs?|clauses?|subclauses?)\s*/i, '');
  s = s.replace(/\s+/g, '');
  return s;
}

/** Section files store each amendment record once (section.amendments[id]) and changes refer to ids; swap the ids
 *  for the records, in place, once per load. */
export function hydrate(section) {
  if (!section || section.hydrated) return section;
  const A = section.amendments || {};
  for (const p of Object.values(section.provisions || {})) {
    for (const ch of p.changes || []) {
      ch.amendments = (ch.amendments || []).map((a) => (typeof a === 'string' ? A[a] : a)).filter(Boolean);
    }
  }
  section.hydrated = true;
  return section;
}

export function sectionOf(label) {
  return normalizeLabel(label).split(/[("\s]/)[0];
}

/** Verdict of one parsed rule for a taxation year. Mirrors pipeline/rules.py applies(). */
export function ruleVerdict(rule, yearStart, yearEnd) {
  const k = rule && rule.kind;
  if (k === 'year_begin') {
    const ok = OPS[rule.op](yearStart, rule.date);
    return { verdict: ok ? 'yes' : 'no', why: `the year begins ${yearStart}; the rule covers taxation years that begin ${rule.op} ${rule.date}` };
  }
  if (k === 'year_end') {
    const ok = OPS[rule.op](yearEnd, rule.date);
    return { verdict: ok ? 'yes' : 'no', why: `the year ends ${yearEnd}; the rule covers taxation years that end ${rule.op} ${rule.date}` };
  }
  if (k === 'year_label') {
    const y = Number(yearEnd.slice(0, 4));
    const ok = rule.op === 'from' ? y >= rule.year : y === rule.year;
    const span = rule.op === 'from' ? `the ${rule.year} and subsequent taxation years` : `the ${rule.year} taxation year`;
    return { verdict: ok ? 'yes' : 'no', why: `the year ends in ${y}; the rule covers ${span} (read as the taxation years that end in those calendar years)`, reading: 'year_label' };
  }
  if (k === 'in_force') {
    const d = rule.date;
    if (!d) return { verdict: 'unknown', why: 'in force on royal assent; compare the assent date with the year' };
    if (d <= yearStart) return { verdict: 'yes', why: `in force from ${d}, on or before the first day of the year` };
    if (d > yearEnd) return { verdict: 'no', why: `in force from ${d}, after the last day of the year` };
    return { verdict: 'split', why: `in force from ${d}, during the year: the earlier wording governs before ${d} and the new wording from ${d}`, date: d };
  }
  if (k === 'event') {
    const { date: d, op } = rule;
    const what = rule.what || 'events';
    if (op === 'after' || op === 'on or after') {
      if (OPS[op](yearStart, d)) return { verdict: 'yes', why: `applies to ${what} ${op} ${d}; the whole year is after that` };
      if (!OPS[op](yearEnd, d)) return { verdict: 'no', why: `applies to ${what} ${op} ${d}; that is after the year` };
    } else {
      if (OPS[op](yearEnd, d)) return { verdict: 'yes', why: `applies to ${what} ${op} ${d}; the whole year is before that` };
      if (!OPS[op](yearStart, d)) return { verdict: 'no', why: `applies to ${what} ${op} ${d}; the whole year is after that` };
    }
    return { verdict: 'depends', why: `applies to ${what} ${op} ${d}: depends on when each one happened during the year`, date: d };
  }
  return { verdict: 'unknown', why: 'this rule needs a person to read it (it is not one of the patterns the resolver evaluates)' };
}

/** Combine every rule of every amending Act behind one change into a single verdict. */
export function changeVerdict(change, yearStart, yearEnd) {
  const items = [];
  for (const a of change.amendments || []) {
    if (a.missing) { items.push({ amendment: a, rule: null, verdict: 'unknown', why: a.missing }); continue; }
    for (const r of a.rules || []) {
      const v = ruleVerdict(r.parsed || {}, yearStart, yearEnd);
      if ((r.parsed?.flags || []).includes('has_exceptions') && v.verdict !== 'unknown') v.exceptions = true;
      items.push({ amendment: a, rule: r, ...v });
    }
  }
  if (!items.length) {
    // no amending Act linked (Justice editorial correction, or a French-only change): fall back to the in-force date
    const v = ruleVerdict({ kind: 'in_force', date: change.in_force }, yearStart, yearEnd);
    return { verdict: v.verdict, why: `no amending Act linked to this change; using its in-force date (${change.in_force})`, items: [], fallback: true };
  }
  const vs = new Set(items.map(i => i.verdict));
  let verdict;
  if (vs.size === 1) verdict = items[0].verdict;
  else if (vs.has('yes') && vs.has('no')) verdict = 'mixed';
  else if (vs.has('unknown')) verdict = 'unknown';
  else if (vs.has('depends')) verdict = 'depends';
  else if (vs.has('split')) verdict = 'split';
  else verdict = 'unknown';
  return { verdict, items };
}

/** Index of the wording in force on a date (the "as of" reading), or -1 if older than the data. */
export function wordingInForce(prov, date) {
  const W = prov.wordings;
  let idx = -1;
  for (let k = 0; k < W.length; k++) {
    if ((W[k].in_force_from || '0000-00-00') <= date) idx = k;
  }
  return idx;
}

/** Resolve which wording of `prov` applies to the taxation year [yearStart, yearEnd]. */
export function resolve(prov, yearStart, yearEnd) {
  if (!validDate(yearStart) || !validDate(yearEnd)) throw new Error('year_start and year_end must be real dates (YYYY-MM-DD)');
  if (yearStart > yearEnd) throw new Error('year_start is after year_end');
  if (addDays(yearStart, 371) < yearEnd) throw new Error('a taxation year cannot be longer than 53 weeks (ITA 249.1)');
  const W = prov.wordings;
  const C = prov.changes || [];
  const steps = [];
  let idx = 0;
  let blocked = null; // first change that does not apply
  const open = [];   // changes that split the year or depend on facts
  let unclear = false;
  let mixed = false;
  // Baseline: does the amendment behind the oldest wording we hold apply to this year? Only a clear "no" changes
  // the answer (an older wording governs, or the provision did not exist yet for this year); anything else is
  // reported as a caveat on the oldest wording.
  let older = false;
  const caveats = [];
  // (amending Acts too old to be in the annual-statute XML only ever sit behind the oldest wording; they are skipped)
  if (C[0] && (C[0].amendments || []).some((a) => !a.missing)) {
    const v0 = changeVerdict({ ...C[0], amendments: C[0].amendments.filter((a) => !a.missing) }, yearStart, yearEnd);
    steps.push({ change: 0, in_force: C[0].in_force, baseline: true, ...v0 });
    if (v0.verdict === 'no') older = true;
    else if (v0.verdict !== 'yes') caveats.push(`the amendment that produced the oldest wording held here has a rule the resolver cannot evaluate (${v0.verdict}); it is quoted below`);
  }
  for (let k = 1; k < W.length; k++) {
    const ch = C[k] || { in_force: W[k].in_force_from, amendments: [] };
    const correction = (W[k].in_force_from || '') === (W[k - 1].in_force_from || '') && !(ch.amendments || []).length;
    if (correction) {
      steps.push({ change: k, in_force: ch.in_force, verdict: 'yes', correction: true, why: 'the wording changed in a later consolidation without a new amendment (an editorial correction by Justice Canada), so the corrected wording replaces the earlier one', items: [] });
      idx = k;
      continue;
    }
    const v = changeVerdict(ch, yearStart, yearEnd);
    steps.push({ change: k, in_force: ch.in_force, ...v });
    if (v.verdict === 'yes') {
      if (blocked !== null) mixed = true;
      idx = k;
    } else if (v.verdict === 'no') {
      if (blocked === null) blocked = k;
    } else if (v.verdict === 'split' || v.verdict === 'depends') {
      open.push(k);
    } else {
      unclear = true;
    }
  }
  const naiveEnd = wordingInForce(prov, yearEnd);
  const naiveStart = wordingInForce(prov, yearStart);
  let status = 'resolved';
  if (older && idx === 0 && !open.length) status = prov.added ? 'not_yet' : 'older';
  if (open.length) status = steps.find(s => s.change === open[0])?.verdict === 'split' ? 'split' : 'depends';
  if (unclear) status = 'unclear';
  if (mixed) status = 'mixed';
  const calendar = yearStart.slice(5) === '01-01' && yearEnd.slice(5) === '12-31' && yearStart.slice(0, 4) === yearEnd.slice(0, 4);
  // Only the changes that decide the answer can make a caveat worth raising: the change that produced the governing
  // wording, the first later change that does not reach the year, and any change left open.
  const decisive = new Set(open);
  if (status === 'resolved') {
    decisive.add(idx);
    if (blocked !== null) decisive.add(blocked);
  } else if (status === 'not_yet' || status === 'older') decisive.add(0);
  else steps.forEach((s) => decisive.add(s.change));
  for (const s of steps) {
    if (s.change > 0 && (C[s.change] || {}).targets_unresolved && decisive.has(s.change)) {
      caveats.push(`for the change in force ${s.in_force}, the amending instructions did not name this provision precisely, so every rule of that amending section is shown`);
    }
    if (!decisive.has(s.change)) continue;
    const exc = (s.items || []).find((it) => it.exceptions && (it.verdict === 'yes' || it.verdict === 'no'));
    if (exc) {
      caveats.push(`the rule for the change in force ${s.in_force} (${exc.amendment.citation}${exc.rule?.label || ''}) has an exception or proviso ("except that", "However"); the verdict follows its main rule, so read the exception before relying on it`);
    }
    if (!calendar && (s.items || []).some((it) => it.reading === 'year_label')) {
      caveats.push(`a rule for the change in force ${s.in_force} names taxation years by calendar year ("the YYYY and subsequent taxation years"); for a year that is not the calendar year, the resolver reads it as the taxation years that end in that calendar year, which is the usual reading but not stated in the Act, so confirm it`);
    }
  }
  const result = {
    status,
    applies: status === 'resolved' ? idx : null,
    candidates: status === 'resolved' ? [idx] : [...new Set([idx, ...open, ...open.map(k => k - 1).filter(k => k >= 0)])].sort((a, b) => a - b),
    steps,
    caveats,
    naive: { year_end: naiveEnd, year_start: naiveStart },
  };
  result.naive_differs = (status === 'resolved' && naiveEnd !== idx) || (status === 'not_yet' && naiveEnd >= 0) || (status === 'older' && naiveEnd >= 0);
  return result;
}

/** Plain-language summary of a resolution, for the MCP tool and the page. */
export function explain(label, prov, res, yearStart, yearEnd) {
  const lines = [];
  const W = prov.wordings;
  const yr = `taxation year ${yearStart} to ${yearEnd}`;
  const cite = (a) => `${a.citation}${a.act_title ? ` (${a.act_title}${a.bill ? `, Bill ${a.bill}` : ''}, royal assent ${a.assent})` : ''}`;
  if (res.status === 'resolved') {
    const w = W[res.applies];
    lines.push(`For the ${yr}, ITA ${label} applies in the wording in force from ${w.in_force_from}${res.applies === W.length - 1 ? ' (the current wording)' : ''}.`);
  } else if (res.status === 'not_yet') {
    lines.push(`For the ${yr}, ITA ${label} does not apply at all: it was added by an amendment whose application rule does not reach this year.`);
  } else if (res.status === 'older') {
    lines.push(`For the ${yr}, an older wording of ITA ${label} applies than any consolidation since February 26, 2021 holds: the amendment behind the oldest wording here does not apply to this year.`);
  } else if (res.status === 'split') {
    lines.push(`For the ${yr}, ITA ${label} changed part way through the year: the earlier wording governs before the in-force date and the new wording after it.`);
  } else if (res.status === 'depends') {
    lines.push(`For the ${yr}, which wording of ITA ${label} applies depends on the dates of the transactions or events the amendment names.`);
  } else if (res.status === 'mixed') {
    lines.push(`For the ${yr}, the amendments to ITA ${label} apply out of order (a later one applies and an earlier one does not), so no single consolidated wording is right; read the amending provisions below.`);
  } else {
    lines.push(`For the ${yr}, at least one application rule for ITA ${label} needs a person to read it; the rules are quoted below.`);
  }
  for (const s of res.steps) {
    if (s.correction) { lines.push(`- Change in force ${s.in_force}: ${s.why}.`); continue; }
    if (s.fallback) { lines.push(`- Change in force ${s.in_force}: ${s.why}; verdict ${s.verdict}.`); continue; }
    for (const it of s.items) {
      if (!it.rule) { lines.push(`- ${it.amendment.citation}: ${it.why}.`); continue; }
      lines.push(`- ${cite(it.amendment)}${it.rule.label ? `, ${it.rule.label}` : ''}: "${it.rule.text}" Verdict for this year: ${it.verdict} (${it.why}).`);
    }
  }
  for (const c of res.caveats || []) lines.push(`Caveat: ${c}.`);
  if (res.naive_differs) {
    lines.push(`Note: the wording in force on the last day of the year (${yearEnd}) is a different one (in force from ${W[res.naive.year_end]?.in_force_from}), so reading the law "as of" the year-end would give the wrong wording here.`);
  }
  return lines.join('\n');
}
