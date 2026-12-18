// The evaluation's answer keys (eval/cases.json, worked out by hand from each amending Act's application rule) must
// agree with the resolver, which walks every change to the provision.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { resolve, hydrate } from '../site/js/resolver.js';

const cases = JSON.parse(fs.readFileSync(new URL('../eval/cases.json', import.meta.url), 'utf8'));
for (const c of cases) {
  test(`${c.id}: ${c.provision}, ${c.year_start} to ${c.year_end}`, () => {
    const sec = hydrate(JSON.parse(fs.readFileSync(new URL(`../site/data/ita/sections/${c.provision.split(/[(\s]/)[0]}.json`, import.meta.url), 'utf8')));
    const p = sec.provisions[c.provision];
    const r = resolve(p, c.year_start, c.year_end);
    assert.equal(r.status, 'resolved');
    assert.equal(p.wordings[r.applies].in_force_from, c.key.right_from);
    if (c.trap) assert.equal(r.naive_differs, true);
  });
}
