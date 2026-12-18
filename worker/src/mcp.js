// MCP server (Streamable HTTP, stateless, JSON responses) for "Which wording applies".
// Shared by the Cloudflare Worker (worker/src/index.js) and the local Node server (server/local.mjs).
// `loadSection(sec)` returns the parsed site/data/ita/sections/<sec>.json, or null if there is no such section.

import { normalizeLabel, sectionOf, resolve, explain, validDate } from '../../site/js/resolver.js';

export const SERVER_INFO = { name: 'Which wording applies (ITA by taxation year)', version: '0.1.0' };
const PROTOCOLS = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05'];

const INSTRUCTIONS = [
  'Income Tax Act wording by taxation year, read from Justice Canada\'s consolidations since February 26, 2021 and the amending Acts\' own application provisions (annual statutes XML).',
  'Use which_wording_applies when the question is about a particular taxation year: the wording in force on a date is not always the wording that governs a year, because amendments can apply to years before or after their in-force date.',
  'Quote the application rule it returns (amending Act, section and subsection) and say when the status is split, depends, mixed or unclear: those need facts or a person to read the rule.',
  'Provisions are labelled like 125(5.1)(a), 123.3 or 248(1) "substantive CCPC". Not an official version; research material, not tax advice.',
].join('\n');

const TOOLS = [
  {
    name: 'which_wording_applies',
    title: 'Which wording applies to a taxation year',
    description: 'For an Income Tax Act provision and a taxation year, return the wording that governs that year, every amendment since 2021 with its amending Act\'s application or coming-into-force rule quoted, a verdict for each rule, and whether the wording in force on the year-end differs. Statuses: resolved, not_yet (provision added later), older (an earlier wording than 2021 governs), split (changed during the year), depends (by date of transactions), mixed or unclear (read the quoted rules).',
    inputSchema: {
      type: 'object',
      properties: {
        provision: { type: 'string', description: 'ITA provision, e.g. "125(5.1)(a)", "123.3", "18(1)(h)", or a definition such as 248(1) "substantive CCPC". Paragraph-level references are fine.' },
        year_start: { type: 'string', description: 'First day of the taxation year, YYYY-MM-DD' },
        year_end: { type: 'string', description: 'Last day of the taxation year, YYYY-MM-DD' },
      },
      required: ['provision', 'year_start', 'year_end'],
      additionalProperties: false,
    },
    annotations: { title: 'Which wording applies to a taxation year', readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false },
  },
  {
    name: 'provision_history',
    title: 'Wordings and amendments of a provision since 2021',
    description: 'Every wording an Income Tax Act provision has had in Justice Canada\'s consolidations since February 26, 2021, with in-force dates, and for each change the amending Act section, its amending instruction and its application rule (quoted).',
    inputSchema: {
      type: 'object',
      properties: {
        provision: { type: 'string', description: 'ITA provision, e.g. "125(5.1)(a)" or "123.3"' },
        include_text: { type: 'boolean', description: 'Include the full text of every wording (default false: only the current wording)' },
      },
      required: ['provision'],
      additionalProperties: false,
    },
    annotations: { title: 'Wordings and amendments of a provision since 2021', readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false },
  },
];

const ok = (id, result) => ({ jsonrpc: '2.0', id, result });
const fail = (id, code, message) => ({ jsonrpc: '2.0', id, error: { code, message } });
const toolError = (text) => ({ content: [{ type: 'text', text }], isError: true });

function amendmentsOut(change) {
  return (change.amendments || []).map((a) => ({
    citation: a.citation,
    act: a.act_title,
    bill: a.bill,
    royal_assent: a.assent,
    amending_instructions: (a.amending || []).filter((x) => x.relevant || !(x.targets || []).length).map((x) => `${x.label ? x.label + ' ' : ''}${x.text}`),
    application_rules: (a.rules || []).map((r) => ({ where: r.label || null, text: r.text })),
    rule_source: a.rule_source,
    text_source: a.text_source,
    source_xml: a.source_xml,
    missing: a.missing,
  }));
}

async function findProvision(loadSection, raw) {
  const label = normalizeLabel(raw);
  if (!label) return { error: 'provision is required, for example "125(5.1)(a)"' };
  const sec = sectionOf(label);
  const data = await loadSection(sec);
  if (!data) return { error: `There is no section ${sec} of the Income Tax Act in this dataset.` };
  const prov = data.provisions[label];
  if (!prov) {
    const near = Object.keys(data.provisions).filter((k) => k.startsWith(label.replace(/\)$/, ''))).slice(0, 15);
    return { error: `No provision labelled ${label} in section ${sec}.${near.length ? ' Labels that start the same way: ' + near.join(', ') : ''}` };
  }
  return { label, sec, data, prov };
}

async function callTool(name, args, loadSection) {
  args = args || {};
  if (name === 'which_wording_applies') {
    const { year_start: ys, year_end: ye } = args;
    if (!validDate(ys) || !validDate(ye)) return toolError('year_start and year_end must be real dates in YYYY-MM-DD form (for example 2022-01-01 and 2022-12-31).');
    const f = await findProvision(loadSection, args.provision);
    if (f.error) return toolError(f.error);
    let res;
    try { res = resolve(f.prov, ys, ye); } catch (e) { return toolError(e.message); }
    const W = f.prov.wordings;
    const pick = res.status === 'resolved' ? res.applies : null;
    const structured = {
      provision: f.label,
      heading: f.prov.note || f.data.note || null,
      taxation_year: { start: ys, end: ye },
      status: res.status,
      applicable_wording: pick === null ? null : { in_force_from: W[pick].in_force_from, is_current: pick === W.length - 1, text: W[pick].text, first_consolidated: W[pick].first_seen, source_xml: W[pick].xml },
      candidate_wordings: pick === null ? res.candidates.map((k) => ({ in_force_from: W[k]?.in_force_from, text: W[k]?.text })) : undefined,
      wording_in_force_on_year_end: res.naive.year_end >= 0 ? { in_force_from: W[res.naive.year_end].in_force_from } : null,
      year_end_wording_differs: !!res.naive_differs,
      changes: res.steps.map((s) => ({
        in_force: s.in_force,
        oldest_wording_held: !!s.baseline,
        verdict: s.verdict,
        editorial_correction: !!s.correction,
        rules: (s.items || []).map((it) => ({ amending_act: it.amendment.citation, act: it.amendment.act_title, bill: it.amendment.bill, royal_assent: it.amendment.assent, rule: it.rule ? `${it.rule.label ? it.rule.label + ' ' : ''}${it.rule.text}` : null, verdict: it.verdict, why: it.why, has_exceptions: !!it.exceptions })),
      })),
      caveats: res.caveats,
      text_omitted: f.prov.long ? 'This provision is long; ask for a subsection, paragraph or definition to get its full wording.' : undefined,
      sources: 'Justice Canada, github.com/justicecanada/laws-lois-xml (consolidated Act history and annual statutes). Contains information licensed under the Open Government Licence – Canada. Not an official version.',
    };
    let text = explain(f.label, f.prov, res, ys, ye);
    if (pick !== null && W[pick].text) text += `\n\nWording that applies (in force from ${W[pick].in_force_from}):\n${W[pick].text}`;
    return { content: [{ type: 'text', text }], structuredContent: structured };
  }
  if (name === 'provision_history') {
    const f = await findProvision(loadSection, args.provision);
    if (f.error) return toolError(f.error);
    const W = f.prov.wordings;
    const C = f.prov.changes || [];
    const structured = {
      provision: f.label,
      heading: f.prov.note || f.data.note || null,
      wordings: W.map((w, k) => ({
        in_force_from: w.in_force_from,
        first_consolidated: w.first_seen,
        last_consolidated: w.last_seen,
        is_current: k === W.length - 1,
        text: args.include_text || k === W.length - 1 ? w.text : undefined,
        changed_by: amendmentsOut(C[k] || {}),
      })),
      note: 'In-force dates are Justice Canada\'s point-in-time dates. Which taxation years each change governs is in its application rules; use which_wording_applies for a given year.',
    };
    const lines = [`ITA ${f.label}${f.prov.note ? ` (${f.prov.note})` : ''}: ${W.length} wording${W.length > 1 ? 's' : ''} since the February 26, 2021 consolidation.`];
    W.forEach((w, k) => {
      const am = amendmentsOut(C[k] || {});
      lines.push(`- In force from ${w.in_force_from}${k === W.length - 1 ? ' (current)' : ''}${am.length ? `: ${am.map((a) => `${a.citation}${a.application_rules.length ? ' — ' + a.application_rules.map((r) => `"${r.text}"`).join(' ') : ''}`).join('; ')}` : ''}`);
    });
    return { content: [{ type: 'text', text: lines.join('\n') }], structuredContent: structured };
  }
  return toolError(`Unknown tool ${name}`);
}

/** Handle one JSON-RPC message (or notification). Returns a response object, or null for notifications. */
export async function handleMessage(msg, loadSection) {
  if (!msg || msg.jsonrpc !== '2.0' || typeof msg.method !== 'string') return fail(msg?.id ?? null, -32600, 'Invalid Request');
  const { id, method, params } = msg;
  const isNotification = id === undefined;
  if (isNotification) return null;
  switch (method) {
    case 'initialize': {
      const asked = params?.protocolVersion;
      const protocolVersion = PROTOCOLS.includes(asked) ? asked : PROTOCOLS[1];
      return ok(id, { protocolVersion, capabilities: { tools: { listChanged: false } }, serverInfo: SERVER_INFO, instructions: INSTRUCTIONS });
    }
    case 'ping': return ok(id, {});
    case 'tools/list': return ok(id, { tools: TOOLS });
    case 'tools/call': {
      try {
        return ok(id, await callTool(params?.name, params?.arguments, loadSection));
      } catch (e) {
        return ok(id, toolError(`Internal error: ${e.message}`));
      }
    }
    case 'resources/list': return ok(id, { resources: [] });
    case 'prompts/list': return ok(id, { prompts: [] });
    default: return fail(id, -32601, `Method not found: ${method}`);
  }
}

/** Handle an HTTP request to /mcp. Works with the Fetch API Request/Response (Workers, Node 18+). */
export async function handleHttp(request, loadSection) {
  const cors = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'content-type, mcp-protocol-version, mcp-session-id, authorization', 'Access-Control-Allow-Methods': 'POST, GET, OPTIONS' };
  if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
  if (request.method === 'GET') return new Response('This MCP endpoint speaks Streamable HTTP with JSON responses; send JSON-RPC with POST.', { status: 405, headers: { ...cors, Allow: 'POST, OPTIONS' } });
  if (request.method !== 'POST') return new Response('Method not allowed', { status: 405, headers: cors });
  let body;
  try {
    body = await request.json();
  } catch {
    return Response.json(fail(null, -32700, 'Parse error'), { status: 400, headers: cors });
  }
  if (Array.isArray(body)) {
    const outs = (await Promise.all(body.map((m) => handleMessage(m, loadSection)))).filter(Boolean);
    return outs.length ? Response.json(outs, { headers: cors }) : new Response(null, { status: 202, headers: cors });
  }
  const res = await handleMessage(body, loadSection);
  if (!res) return new Response(null, { status: 202, headers: cors });
  return Response.json(res, { headers: cors });
}
