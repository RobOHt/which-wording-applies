// MCP contract tests against the local server (same handler as the Cloudflare Worker), on the built data.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { start } from '../server/local.mjs';

let server, base;
before(async () => { server = await start(0); base = `http://localhost:${server.address().port}/mcp`; });
after(() => server.close());

let n = 0;
async function rpc(method, params) {
  const r = await fetch(base, { method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream' }, body: JSON.stringify({ jsonrpc: '2.0', id: ++n, method, params }) });
  assert.equal(r.status, 200);
  return r.json();
}
const call = async (name, args) => (await rpc('tools/call', { name, arguments: args })).result;

test('initialize negotiates a protocol version and returns instructions', async () => {
  const r = await rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 't', version: '0' } });
  assert.equal(r.result.protocolVersion, '2025-06-18');
  assert.ok(r.result.capabilities.tools);
  assert.match(r.result.instructions, /application provisions/);
});

test('tools/list: two read-only tools, each titled and annotated', async () => {
  const { result } = await rpc('tools/list');
  assert.deepEqual(result.tools.map((t) => t.name), ['which_wording_applies', 'provision_history']);
  for (const t of result.tools) {
    assert.ok(t.title);
    assert.equal(t.annotations.readOnlyHint, true);
    assert.equal(t.annotations.destructiveHint, false);
  }
});

test('125(5.1)(a), calendar 2022: the $11,250 wording governs although the year-end wording is $90,000', async () => {
  const r = await call('which_wording_applies', { provision: 'paragraph 125(5.1)(a)', year_start: '2022-01-01', year_end: '2022-12-31' });
  assert.ok(!r.isError, r.content?.[0]?.text);
  const s = r.structuredContent;
  assert.equal(s.status, 'resolved');
  assert.match(s.applicable_wording.text, /\$11,250/);
  assert.equal(s.year_end_wording_differs, true);
  assert.ok(s.changes.some((c) => c.rules.some((x) => /begin on or after April 7, 2022/.test(x.rule) && x.verdict === 'no')));
});

test('123.3, calendar 2022: the substantive CCPC wording governs (taxation years that end on or after April 7, 2022)', async () => {
  const r = await call('which_wording_applies', { provision: '123.3', year_start: '2022-01-01', year_end: '2022-12-31' });
  const s = r.structuredContent;
  assert.equal(s.status, 'resolved');
  assert.match(s.applicable_wording.text, /substantive CCPC/);
  assert.equal(s.year_end_wording_differs, true);
  assert.ok(s.changes.some((c) => c.rules.some((x) => /S\.C\. 2024, c\. 15, s\. 31/.test(x.amending_act) && /end on or after April 7, 2022/.test(x.rule))));
});

test('impossible dates are refused, not rolled over', async () => {
  const r = await call('which_wording_applies', { provision: '123.3', year_start: '2025-03-01', year_end: '2026-02-30' });
  assert.equal(r.isError, true);
});

test('an unknown provision gets labels that start the same way', async () => {
  const r = await call('which_wording_applies', { provision: '125(5.1)(z)', year_start: '2022-01-01', year_end: '2022-12-31' });
  assert.equal(r.isError, true);
  assert.match(r.content[0].text, /125\(5\.1\)/);
});

test('provision_history lists wordings with the amending Act and its rule', async () => {
  const r = await call('provision_history', { provision: '125(5.1)(a)' });
  const s = r.structuredContent;
  assert.ok(s.wordings.length >= 2);
  assert.ok(s.wordings.at(-1).changed_by.some((a) => a.citation === 'S.C. 2022, c. 19, s. 21'));
});

test('GET is 405 and notifications get 202', async () => {
  assert.equal((await fetch(base)).status, 405);
  const r = await fetch(base, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', method: 'notifications/initialized' }) });
  assert.equal(r.status, 202);
});
