// Cross-check every hand-written key in eval/cases.json against the resolver, which considers every change to the
// provision (the keys were written from one named amendment). Prints each provision's full change history.
import fs from 'node:fs';
import { resolve, hydrate } from '../site/js/resolver.js';
const cases = JSON.parse(fs.readFileSync('eval/cases.json', 'utf8'));
let agree = 0;
for (const c of cases) {
  const sec = hydrate(JSON.parse(fs.readFileSync(`site/data/ita/sections/${c.provision.split(/[(\s]/)[0]}.json`, 'utf8')));
  const p = sec.provisions[c.provision];
  const r = resolve(p, c.year_start, c.year_end);
  const got = r.status === 'resolved' ? p.wordings[r.applies].in_force_from : r.status;
  const ok = got === c.key.right_from;
  agree += ok;
  console.log(`${ok ? 'AGREE   ' : 'DISAGREE'} ${c.id}: key ${c.key.right_from}, resolver ${got} (${r.status})`);
  if (!ok || p.wordings.length > 2) {
    p.wordings.forEach((w, k) => {
      const ch = p.changes[k] || {};
      const rules = (ch.amendments || []).flatMap((a) => (a.rules || []).map((x) => `${a.citation}${x.label}: ${x.text.slice(0, 120)}`));
      console.log(`     w${k} from ${w.in_force_from}: ${rules.join(' || ') || '(no linked amendment)'}`);
    });
    for (const s of r.steps) console.log(`     step change ${s.change} in force ${s.in_force}: ${s.verdict}${s.baseline ? ' (baseline)' : ''}`);
  }
}
console.log(`${agree}/${cases.length} keys agree with the resolver`);
