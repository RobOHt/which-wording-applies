import { normalizeLabel, sectionOf, resolve, validDate, hydrate } from './resolver.js';

const DATA = 'data/ita/';
const $ = (id) => document.getElementById(id);
const form = $('q'), provIn = $('prov'), startIn = $('start'), endIn = $('end'), out = $('out'), sug = $('suggest');
const sections = new Map();
let meta = null, index = [];

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = (iso) => {
  if (!iso) return '';
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-CA', { year: 'numeric', month: 'long', day: 'numeric', timeZone: 'UTC' });
};

async function json(url) {
  const r = await fetch(url);
  if (!r.ok) throw Object.assign(new Error(`HTTP ${r.status} for ${url}`), { status: r.status });
  return r.json();
}

async function loadSection(sec) {
  if (!sections.has(sec)) sections.set(sec, json(`${DATA}sections/${encodeURIComponent(sec)}.json`).then(hydrate).catch((e) => { sections.delete(sec); throw e; }));
  return sections.get(sec);
}

// ---------------------------------------------------------------- autocomplete
let active = -1;
function suggestions(q) {
  const raw = q.trim().toLowerCase().replace(/[“”]/g, '"');
  if (!raw) return [];
  // "89(1) "low", 89(1) low rate, 248(1) substantive: a label followed by words of a defined term (quote optional)
  const split = raw.match(/^((?:s\.|ss\.|section|subsection|paragraph|ita)?\s*\d[^\s"]*)\s*"?\s*([a-z].*?)"?$/);
  const lab = split ? normalizeLabel(split[1]).toLowerCase() : normalizeLabel(raw).toLowerCase();
  const words = split ? split[2].trim() : '';
  const termOnly = !split && !/\d/.test(raw) && raw.length > 2;
  const starts = [], other = [];
  for (const row of index) {
    const L = row[0].toLowerCase();
    if (words) {
      if (L.startsWith(lab) && L.includes(words)) starts.push(row);
    } else if (termOnly) {
      if (L.includes(`"${raw}`)) starts.push(row);
      else if ((row[2] || '').toLowerCase().includes(raw)) other.push(row);
    } else if (L.startsWith(lab)) starts.push(row);
    if (starts.length > 60) break;
  }
  starts.sort((a, b) => a[0].length - b[0].length);
  return [...starts, ...other].slice(0, 12);
}
function showSuggest() {
  const rows = suggestions(provIn.value);
  active = -1;
  if (!rows.length) { sug.hidden = true; sug.innerHTML = ''; return; }
  sug.innerHTML = rows.map((r, i) => `<li role="option" data-i="${i}" data-lab="${esc(r[0])}"><span class="lab">${esc(r[0])}</span><span class="note">${esc(r[2] || '')}${r[3] > 1 ? ` · ${r[3]} wordings since 2021` : ''}</span></li>`).join('');
  sug.hidden = false;
}
provIn.addEventListener('input', showSuggest);
provIn.addEventListener('keydown', (e) => {
  const items = [...sug.querySelectorAll('li')];
  if (sug.hidden || !items.length) return;
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    active = (active + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
    items.forEach((li, i) => li.setAttribute('aria-selected', String(i === active)));
  } else if (e.key === 'Enter' && active >= 0) {
    e.preventDefault();
    provIn.value = items[active].dataset.lab;
    sug.hidden = true;
  } else if (e.key === 'Escape') sug.hidden = true;
});
sug.addEventListener('mousedown', (e) => {
  const li = e.target.closest('li');
  if (li) { provIn.value = li.dataset.lab; sug.hidden = true; }
});
provIn.addEventListener('blur', () => setTimeout(() => (sug.hidden = true), 120));

// ---------------------------------------------------------------- diff (word level)
function diff(a, b) {
  const tok = (s) => s.split(/(\s+)/).filter((x) => x !== '');
  const A = tok(a), B = tok(b);
  if (A.length * B.length > 8e6) return null;
  const m = A.length, n = B.length;
  const L = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
  for (let i = m - 1; i >= 0; i--) for (let j = n - 1; j >= 0; j--) L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  let i = 0, j = 0, html = '';
  while (i < m && j < n) {
    if (A[i] === B[j]) { html += esc(A[i]); i++; j++; }
    else if (L[i + 1][j] >= L[i][j + 1]) { html += `<del>${esc(A[i])}</del>`; i++; }
    else { html += `<ins>${esc(B[j])}</ins>`; j++; }
  }
  while (i < m) html += `<del>${esc(A[i++])}</del>`;
  while (j < n) html += `<ins>${esc(B[j++])}</ins>`;
  return html;
}

// ---------------------------------------------------------------- rendering
function decisive(res) {
  // the step that decided the answer: the last applying change, or the first that does not apply
  const real = res.steps.filter((s) => !s.correction);
  const yes = real.filter((s) => s.verdict === 'yes' && !s.baseline).pop();
  const no = real.find((s) => s.verdict === 'no');
  return { yes, no };
}
function ruleLine(it) {
  if (!it.rule) return '';
  const a = it.amendment;
  return `${esc(a.citation)}${it.rule.label ? esc(it.rule.label) : ''}: “${esc(it.rule.text)}”`;
}

function headline(label, prov, res) {
  const W = prov.wordings;
  switch (res.status) {
    case 'resolved': {
      const cur = res.applies === W.length - 1;
      return [cur ? 'ok' : 'ok', `The wording in force from ${fmt(W[res.applies].in_force_from)} applies`,
        cur ? 'This is the current wording.' : `This is not the current wording: a later amendment does not reach this year.`];
    }
    case 'not_yet': return ['warn', 'This provision does not apply to this year', 'It was added by an amendment whose application rule does not reach this taxation year.'];
    case 'older': return ['warn', 'An earlier wording applies', 'The amendment behind the oldest wording held here (consolidations since February 26, 2021) does not reach this year, so an even earlier wording governs.'];
    case 'split': return ['warn', 'The provision changed during this year', 'One wording governs before the in-force date and the other after it.'];
    case 'depends': return ['warn', 'It depends on when the transactions or events happened', 'The amendment applies by the date of a transaction or event, not by taxation year.'];
    case 'mixed': return ['bad', 'The amendments apply out of order for this year', 'A later amendment applies and an earlier one does not, so no single consolidated wording is right.'];
    default: return ['bad', 'A rule needs a person to read it', 'At least one application rule is not one the resolver evaluates. It is quoted below.'];
  }
}

function render(label, data, prov, res, ys, ye) {
  const W = prov.wordings;
  const [tone, h, sub] = headline(label, prov, res);
  const { yes, no } = decisive(res);
  const key = (res.status === 'resolved' && res.applies > 0 ? yes : no) || yes || no;
  const keyItem = key && key.items && key.items.find((it) => it.rule) ;
  let html = `<div class="card">
    <div class="verdict ${tone}">
      <div class="kicker">ITA ${esc(label)}${prov.note ? ` · ${esc(prov.note)}` : ''} · taxation year ${fmt(ys)} to ${fmt(ye)}</div>
      <h2>${esc(h)}</h2>
      <p>${esc(sub)}${keyItem ? ` Decided by ${ruleLine(keyItem)}` : ''}</p>
      ${(res.caveats || []).map((c) => `<p class="caveat">Caveat: ${esc(c)}.</p>`).join('')}
    </div>`;
  if (res.naive_differs && res.naive.year_end >= 0) {
    html += `<div class="asof"><strong>The law as of the year-end shows a different wording.</strong> Reading ITA ${esc(label)} as of ${fmt(ye)} gives the wording in force from ${fmt(W[res.naive.year_end].in_force_from)}, which is not the one that governs this taxation year.</div>`;
  }
  // steps
  html += `<div class="section-body"><h3>Why, change by change</h3>`;
  const shown = res.steps.filter((s) => s.items?.length || s.correction || s.fallback);
  if (!shown.length) html += `<p>No amendment to this provision since the oldest consolidation held here (${fmt(meta.consolidations[0].commit_date)}) needs to be applied, so the wording below governs.</p>`;
  for (const s of shown) {
    const cls = s.verdict === 'yes' ? 'yes' : s.verdict === 'no' ? 'no' : 'other';
    html += `<div class="step ${cls}"><div class="when">${s.baseline ? 'Amendment behind the oldest wording held here' : 'Change'}, in force ${fmt(s.in_force)}</div>`;
    if (s.correction || s.fallback) {
      html += `<div class="v"><span class="badge ${cls}">${esc(s.verdict)}</span>${esc(s.why)}</div></div>`;
      continue;
    }
    const seen = new Set();
    for (const it of s.items) {
      const a = it.amendment;
      if (!seen.has(a.citation)) {
        seen.add(a.citation);
        html += `<div class="act">${esc(a.citation)}${a.act_title ? `, ${esc(a.act_title)}` : ''}${a.bill ? ` (Bill ${esc(a.bill)}, royal assent ${fmt(a.assent)})` : ''}</div>`;
        for (const am of (a.amending || []).filter((x) => x.relevant || !x.targets?.length)) {
          html += `<div class="instr">${esc(am.label)} ${esc(am.text)}${am.new_text ? ` <em>${esc(am.new_text.slice(0, 260))}${am.new_text.length > 260 ? '…' : ''}</em>` : ''}</div>`;
        }
        if (a.source_xml) {
          const parl = (a.text_source || '').startsWith('Parliament');
          html += `<div class="src"><a href="${esc(a.source_xml)}">${parl ? 'Bill as passed at royal assent (Parliament of Canada)' : 'Amending Act XML (Justice Canada)'}</a> · ${esc(a.rule_source || '')}${parl ? ' · Justice Canada has not yet published this Act as annual-statute XML' : ''}</div>`;
        }
      }
      if (it.rule) html += `<blockquote>${esc(it.rule.label)} ${esc(it.rule.text)}</blockquote>`;
      html += `<div class="v"><span class="badge ${it.verdict === 'yes' ? 'yes' : it.verdict === 'no' ? 'no' : 'other'}">${esc(it.verdict)}</span>${esc(it.why)}.${it.exceptions ? ' The rule has an exception or proviso: read it in full.' : ''}</div>`;
    }
    html += `</div>`;
  }
  html += `</div>`;
  // wording
  html += `<div class="section-body"><h3>The wording</h3>`;
  if (prov.long) {
    html += `<p>This provision is long (${W[W.length - 1].chars.toLocaleString()} characters), so this page keeps its change history but not every full wording. Pick a subsection, paragraph or definition inside it to read the text.</p>`;
  } else {
    const pick = res.status === 'resolved' ? res.applies : (res.candidates[0] ?? W.length - 1);
    const tabs = W.map((w, k) => `<button type="button" data-k="${k}" aria-pressed="${k === pick}">${k === res.applies ? 'Applies · ' : ''}from ${esc(w.in_force_from)}</button>`).join('');
    const canDiff = res.naive_differs && res.naive.year_end >= 0 && res.status === 'resolved';
    html += `<div class="tabs">${tabs}${canDiff ? `<button type="button" data-diff="1" aria-pressed="false">Compare with the year-end wording</button>` : ''}</div>`;
    html += `<pre class="text" id="wording">${esc(W[pick].text)}</pre>`;
    html += `<p class="src" id="legend" hidden>Struck through: words only in the wording in force on the year-end. Highlighted: words only in the wording that governs this year.</p>`;
    html += `<p class="src">From the consolidation of ${fmt(W[pick].first_seen)}${W[pick].first_current_to ? ` (current to ${esc(W[pick].first_current_to)})` : ''} · <a href="${esc(W[pick].xml)}">consolidated Act XML at that version</a></p>`;
  }
  html += `</div>`;
  // timeline
  html += `<div class="section-body"><h3>Every wording since February 2021</h3><ul class="timeline">`;
  W.forEach((w, k) => {
    const ch = (prov.changes || [])[k] || {};
    const cites = [...new Set((ch.amendments || []).map((a) => a.citation))].join('; ');
    html += `<li><span class="d">from ${esc(w.in_force_from)}</span><span>${k === res.applies ? '<span class="applies">Applies to this year. </span>' : ''}${k === W.length - 1 ? 'Current wording. ' : ''}${cites ? `Changed by ${esc(cites)}. ` : k === 0 ? 'Oldest wording held here. ' : ''}First consolidated ${esc(w.first_seen)}.</span></li>`;
  });
  html += `</ul></div></div>`;
  out.innerHTML = html;
  // tab behaviour
  out.querySelectorAll('.tabs button').forEach((b) => b.addEventListener('click', () => {
    out.querySelectorAll('.tabs button').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    const pre = $('wording');
    const legend = $('legend');
    if (b.dataset.diff) {
      const d = diff(W[res.naive.year_end].text, W[res.applies].text);
      pre.innerHTML = d ?? esc(W[res.applies].text);
      if (legend) legend.hidden = !d;
    } else {
      pre.textContent = W[Number(b.dataset.k)].text;
      if (legend) legend.hidden = true;
    }
  }));
}

function showError(msg) {
  out.innerHTML = `<div class="err">${msg}</div>`;
}

async function run(rawLabel, ys, ye, push = true) {
  const label = normalizeLabel(rawLabel);
  if (!label) return;
  if (!validDate(ys) || !validDate(ye)) return showError('Enter real dates for the start and end of the taxation year.');
  const sec = sectionOf(label);
  let data;
  try {
    data = await loadSection(sec);
  } catch (e) {
    return showError(e.status === 404 ? `There is no section ${esc(sec)} in this dataset. Check the number, or pick one from the suggestions.` : `Could not load section ${esc(sec)}: ${esc(e.message)}`);
  }
  const prov = data.provisions[label];
  if (!prov) {
    let near = Object.keys(data.provisions).filter((k) => k.startsWith(label.replace(/\)$/, ''))).slice(0, 12);
    if (!near.length) {
      // offer the parent's own parts: 125(5.1)(z) -> 125(5.1)(a), 125(5.1)(b)
      const parent = label.replace(/\([^()]*\)$/, '');
      near = Object.keys(data.provisions).filter((k) => k.startsWith(parent + '(') && !k.slice(parent.length).replace(/^\([^()]*\)/, '').length).slice(0, 12);
    }
    return showError(`No provision labelled <strong>${esc(label)}</strong> in section ${esc(sec)}.${near.length ? ' Did you mean ' + near.map((k) => `<a href="?p=${encodeURIComponent(k)}&start=${ys}&end=${ye}">${esc(k)}</a>`).join(', ') + '?' : ''}`);
  }
  let res;
  try {
    res = resolve(prov, ys, ye);
  } catch (e) {
    const friendly = {
      'year_start is after year_end': 'The taxation year has to begin before it ends.',
      'a taxation year cannot be longer than 53 weeks (ITA 249.1)': 'A taxation year cannot be longer than 53 weeks (ITA 249.1).',
    }[e.message] || e.message;
    return showError(esc(friendly));
  }
  render(label, data, prov, res, ys, ye);
  if (push) history.replaceState(null, '', `?p=${encodeURIComponent(label)}&start=${ys}&end=${ye}`);
  document.title = `ITA ${label}, ${ys} to ${ye} · Which wording applies`;
}

form.addEventListener('submit', (e) => {
  e.preventDefault();
  sug.hidden = true;
  run(provIn.value, startIn.value, endIn.value);
});

async function init() {
  try {
    [meta, index] = await Promise.all([json(`${DATA}meta.json`), json(`${DATA}index.json`)]);
    const c = meta.consolidations;
    $('currency').textContent = `Income Tax Act consolidations from ${fmt(c[0].commit_date)} to the update of ${fmt(c[c.length - 1].commit_date)} (current to ${meta.current_to}), ${c.length} versions, with ${meta.changes_linked.toLocaleString('en-CA')} of ${meta.changes.toLocaleString('en-CA')} changes linked to their amending Act. Not an official version.`;
  } catch (e) {
    $('currency').textContent = 'Could not load the dataset: ' + e.message;
  }
  const q = new URLSearchParams(location.search);
  const p = q.get('p');
  startIn.value = q.get('start') || '2022-01-01';
  endIn.value = q.get('end') || '2022-12-31';
  if (p) {
    provIn.value = p;
    run(p, startIn.value, endIn.value, false);
  }
}
init();
