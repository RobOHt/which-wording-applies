// Cloudflare Worker: the remote MCP endpoint at /mcp. Section data is read from the GitHub Pages site and cached.
import { handleHttp } from './mcp.js';
import { hydrate } from '../../site/js/resolver.js';

const SITE = 'https://roboht.github.io/which-wording-applies/';
const memo = new Map(); // small per-isolate cache of parsed sections

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const base = (env.DATA_BASE || SITE + 'data/ita/sections/');
    const loadSection = async (sec) => {
      if (memo.has(sec)) return memo.get(sec);
      const u = base + encodeURIComponent(sec) + '.json';
      const key = new Request(u);
      let r = await caches.default.match(key);
      if (!r) {
        r = await fetch(u, { cf: { cacheTtl: 3600, cacheEverything: true } });
        if (r.status === 404) return null;
        if (!r.ok) throw new Error(`section data returned HTTP ${r.status}`);
        ctx.waitUntil(caches.default.put(key, r.clone()));
      }
      const data = hydrate(await r.json());
      if (memo.size > 40) memo.delete(memo.keys().next().value);
      memo.set(sec, data);
      return data;
    };
    if (url.pathname === '/mcp' || url.pathname === '/mcp/') return handleHttp(request, loadSection);
    if (url.pathname === '/' || url.pathname === '') return Response.redirect(SITE, 302);
    if (url.pathname === '/health') return Response.json({ ok: true, data: base });
    return new Response('Not found. The MCP endpoint is /mcp.', { status: 404 });
  },
};
