import { test } from 'node:test';
import assert from 'node:assert/strict';
import { normalizeLabel, sectionOf, ruleVerdict, resolve, validDate, wordingInForce } from '../site/js/resolver.js';

// Fixtures shaped like site/data/ita/sections/*.json, with the real rules quoted from the amending Acts.
const grind = {
  label: '125(5.1)(a)',
  wordings: [
    { text: '(a) the amount determined by the formula A × B ÷ $11,250 ...', in_force_from: '2019-01-01' },
    { text: '(a) the amount determined by the formula A × B ÷ $90,000 ...', in_force_from: '2022-12-15' },
  ],
  changes: [
    { in_force: '2019-01-01', amendments: [] },
    {
      in_force: '2022-12-15',
      amendments: [{
        citation: 'S.C. 2022, c. 19, s. 21', act_title: 'Fall Economic Statement Implementation Act, 2022', bill: 'C-32', assent: '2022-12-15',
        rules: [{ label: '(2)', text: 'Subsection (1) applies to taxation years that begin on or after April 7, 2022.', parsed: { kind: 'year_begin', op: 'on or after', date: '2022-04-07', flags: [] } }],
      }],
    },
  ],
};

const art = {
  label: '123.3',
  wordings: [
    { text: '123.3 ... by a corporation that is throughout the year a Canadian-controlled private corporation ...', in_force_from: '2016-12-15' },
    { text: '123.3 ... throughout the year — or a substantive CCPC at any time in the year — ...', in_force_from: '2024-06-20' },
  ],
  changes: [
    { in_force: '2016-12-15', amendments: [] },
    {
      in_force: '2024-06-20',
      amendments: [{
        citation: 'S.C. 2024, c. 15, s. 31', act_title: 'Fall Economic Statement Implementation Act, 2023', bill: 'C-59', assent: '2024-06-20',
        rules: [{ label: '(2)', text: 'Subsection (1) applies to taxation years that end on or after April 7, 2022.', parsed: { kind: 'year_end', op: 'on or after', date: '2022-04-07', flags: [] } }],
      }],
    },
  ],
};

test('labels people and models type are normalized', () => {
  assert.equal(normalizeLabel('s. 125(5.1)(a)'), '125(5.1)(a)');
  assert.equal(normalizeLabel('ITA 125 (5.1) (a)'), '125(5.1)(a)');
  assert.equal(normalizeLabel('paragraph 18(1)(h)'), '18(1)(h)');
  assert.equal(normalizeLabel('Income Tax Act section 123.3'), '123.3');
  assert.equal(normalizeLabel('the definition substantive CCPC in subsection 248(1)'), '248(1) "substantive CCPC"');
  assert.equal(normalizeLabel('248(1) “substantive CCPC”'), '248(1) "substantive CCPC"');
  assert.equal(sectionOf('125(5.1)(a)'), '125');
  assert.equal(sectionOf('248(1) "substantive CCPC"'), '248');
});

test('impossible dates are rejected, not rolled over', () => {
  assert.equal(validDate('2026-02-30'), false);
  assert.equal(validDate('2024-02-29'), true);
  assert.equal(validDate('2023-02-29'), false);
  assert.throws(() => resolve(grind, '2022-01-01', '2026-02-30'));
  assert.throws(() => resolve(grind, '2022-12-31', '2022-01-01'));
  assert.throws(() => resolve(grind, '2021-01-01', '2022-12-31'), /53 weeks/);
});

test('125(5.1)(a): a calendar 2022 year keeps the $11,250 wording although the year-end wording is $90,000', () => {
  const r = resolve(grind, '2022-01-01', '2022-12-31');
  assert.equal(r.status, 'resolved');
  assert.equal(r.applies, 0);
  assert.equal(r.naive.year_end, 1);
  assert.equal(r.naive_differs, true);
});

test('125(5.1)(a): a year that begins May 1, 2022 takes the $90,000 wording', () => {
  const r = resolve(grind, '2022-05-01', '2023-04-30');
  assert.equal(r.applies, 1);
  assert.equal(r.naive_differs, false);
});

test('125(5.1)(a): a short year May 1 to Nov 30, 2022 takes the $90,000 wording before it was consolidated', () => {
  const r = resolve(grind, '2022-05-01', '2022-11-30');
  assert.equal(r.applies, 1);
  assert.equal(r.naive.year_end, 0);
  assert.equal(r.naive_differs, true);
});

test('123.3: a December 31, 2022 year-end takes the substantive CCPC wording (end on or after April 7, 2022)', () => {
  const r = resolve(art, '2022-01-01', '2022-12-31');
  assert.equal(r.status, 'resolved');
  assert.equal(r.applies, 1);
  assert.equal(r.naive.year_end, 0);
  assert.equal(r.naive_differs, true);
});

test('123.3: a year that ended March 31, 2022 keeps the earlier wording', () => {
  const r = resolve(art, '2021-04-01', '2022-03-31');
  assert.equal(r.applies, 0);
});

test('rule kinds give the expected verdicts', () => {
  assert.equal(ruleVerdict({ kind: 'year_label', op: 'from', year: 2023 }, '2022-07-01', '2023-06-30').verdict, 'yes');
  assert.equal(ruleVerdict({ kind: 'year_label', op: 'from', year: 2023 }, '2022-01-01', '2022-12-31').verdict, 'no');
  assert.equal(ruleVerdict({ kind: 'in_force', date: '2023-03-28' }, '2023-01-01', '2023-12-31').verdict, 'split');
  assert.equal(ruleVerdict({ kind: 'in_force', date: '2023-03-28' }, '2023-04-01', '2024-03-31').verdict, 'yes');
  assert.equal(ruleVerdict({ kind: 'event', op: 'after', date: '2024-06-24', what: 'dispositions' }, '2024-01-01', '2024-12-31').verdict, 'depends');
  assert.equal(ruleVerdict({ kind: 'event', op: 'after', date: '2024-06-24', what: 'dispositions' }, '2025-01-01', '2025-12-31').verdict, 'yes');
  assert.equal(ruleVerdict({ kind: 'event', op: 'after', date: '2024-06-24', what: 'dispositions' }, '2023-01-01', '2023-12-31').verdict, 'no');
  assert.equal(ruleVerdict({ kind: 'other' }, '2023-01-01', '2023-12-31').verdict, 'unknown');
});

test('an amendment in force during the year splits the year', () => {
  const p = {
    wordings: [{ text: 'old', in_force_from: '2019-01-01' }, { text: 'new', in_force_from: '2023-03-28' }],
    changes: [{ in_force: '2019-01-01', amendments: [] }, { in_force: '2023-03-28', amendments: [{ citation: 'x', rules: [{ text: 'is deemed to have come into force on March 28, 2023.', parsed: { kind: 'in_force', date: '2023-03-28', flags: [] } }] }] }],
  };
  const r = resolve(p, '2023-01-01', '2023-12-31');
  assert.equal(r.status, 'split');
  assert.deepEqual(r.candidates, [0, 1]);
});

test('wordingInForce mirrors an "as of" lookup', () => {
  assert.equal(wordingInForce(grind, '2022-12-14'), 0);
  assert.equal(wordingInForce(grind, '2022-12-15'), 1);
});
