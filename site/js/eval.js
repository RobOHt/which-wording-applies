const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const NAMES = { acquill: 'Acquill connector alone', 'acquill+resolver': 'Acquill connector plus the resolver' };
const BADGE = { right: ['yes', 'right wording'], wrong: ['bad', 'wrong wording'], hedged: ['other', 'did not commit'], none: ['other', 'no wording'], ungraded: ['other', 'ungraded'] };

// Claude's answers are markdown; render the few constructs they use, after escaping everything.
function md(text) {
  return esc(text).split('\n').map((line) => {
    let l = line.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
    if (/^&gt;\s?/.test(l)) return `<span class="q">${l.replace(/^&gt;\s?/, '')}</span>`;
    if (/^#{1,4}\s/.test(l)) return `<strong>${l.replace(/^#{1,4}\s/, '')}</strong>`;
    if (/^\s*[-*]\s/.test(l)) return l.replace(/^(\s*)[-*]\s/, '$1• ');
    return l;
  }).join('\n');
}

function pct(a, b) { return b ? `${Math.round((100 * a) / b)}%` : '–'; }

async function main() {
  const r = await fetch('eval/results.json');
  if (!r.ok) { document.getElementById('meta').textContent = 'No results yet.'; return; }
  const d = await r.json();
  const conds = Object.keys(d.summary);
  const traps = d.case_list.filter((c) => c.trap).length;
  document.getElementById('meta').textContent = `${d.cases} questions (${traps} where the wording in force on the year-end is not the one that governs the year), model ${d.model}, graded by ${d.judge}, run ${d.generated}.`;
  let h = `<table class="score"><thead><tr><th>Condition</th><th>Right wording</th><th>On the trap questions</th><th>Wrong wording</th><th>Did not commit</th><th>Cited the application rule</th><th>Stated the rule correctly</th><th>Said it could not verify</th></tr></thead><tbody>`;
  for (const c of conds) {
    const s = d.summary[c];
    h += `<tr><td>${esc(NAMES[c] || c)}</td><td class="n">${s.right}/${s.n} (${pct(s.right, s.n)})</td><td class="n">${s.trap_right}/${s.trap_n}</td><td class="n">${s.wrong}</td><td class="n">${s.hedged + (s.none || 0)}</td><td class="n">${s.rule_cited}</td><td class="n">${s.rule_stated_correctly}</td><td class="n">${s.says_unverified}</td></tr>`;
  }
  h += `</tbody></table>`;
  h += `<p class="fine">"Right wording" means the answer says the key's wording governs the year. The key for every question was derived from the amending Act's application provision and checked by hand; the grader sees the key, both wordings' distinctive words and the rule, and returns a JSON verdict. Transcripts are in the repository so any grade can be checked.</p>`;
  document.getElementById('summary').innerHTML = h;

  const byCase = {};
  for (const row of d.rows) (byCase[row.case] ||= {})[row.condition] = row;
  let out = '';
  for (const c of d.case_list) {
    out += `<article class="case"><header><h3>ITA ${esc(c.provision)}, taxation year ${esc(c.year_start)} to ${esc(c.year_end)}${c.trap ? ' · trap' : ''}</h3>
      <p>Key: the wording in force from ${esc(c.key.right_from)} governs (not the one from ${esc(c.key.wrong_from)}). ${esc(c.key.rule_cite)}: “${esc(c.key.rule_text)}”</p>
      <p><a href="./?p=${encodeURIComponent(c.provision)}&start=${c.year_start}&end=${c.year_end}">Open in the resolver</a></p></header><div class="runs">`;
    for (const cond of conds) {
      const row = (byCase[c.id] || {})[cond];
      if (!row) { out += `<div class="run"><h4>${esc(NAMES[cond] || cond)}</h4><p>Not run.</p></div>`; continue; }
      const [cls, label] = BADGE[row.applies] || BADGE.ungraded;
      out += `<div class="run"><h4>${esc(NAMES[cond] || cond)}</h4>
        <div><span class="badge ${cls}">${esc(label)}</span>${row.rule_cited ? '<span class="badge yes">rule cited</span>' : ''}${row.says_unverified ? '<span class="badge other">unverified</span>' : ''}</div>
        <p class="fine">${esc(row.note || '')}</p>
        <div class="calls">Tools called: ${esc((row.calls || []).join(', ') || 'none')}</div>
        <details><summary>Claude's answer</summary><pre>${md(row.answer || '')}</pre></details></div>`;
    }
    out += `</div><details style="padding:0 16px 12px"><summary class="fine">Question asked</summary><p>${esc(c.question)}</p></details></article>`;
  }
  document.getElementById('cases').innerHTML = out;
}
main();
