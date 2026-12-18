// Local server: the static site at / and the MCP endpoint at /mcp, reading section data from disk.
// Used by the tests, the evaluation runs and local UAT. Usage: node server/local.mjs [port]
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { handleHttp } from '../worker/src/mcp.js';
import { hydrate } from '../site/js/resolver.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'site');
const port = Number(process.argv[2] || process.env.PORT || 8787);
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.png': 'image/png', '.svg': 'image/svg+xml' };

export async function loadSection(sec) {
  const f = path.join(root, 'data', 'ita', 'sections', `${sec}.json`);
  if (!f.startsWith(path.join(root, 'data'))) return null;
  try { return hydrate(JSON.parse(await fs.promises.readFile(f, 'utf8'))); } catch (e) { if (e.code === 'ENOENT') return null; throw e; }
}

export function start(p = port) {
  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, `http://localhost:${p}`);
    if (url.pathname === '/mcp' || url.pathname === '/mcp/') {
      const chunks = [];
      for await (const c of req) chunks.push(c);
      const body = chunks.length ? Buffer.concat(chunks) : undefined;
      const request = new Request(url, { method: req.method, headers: req.headers, body: ['GET', 'HEAD', 'OPTIONS'].includes(req.method) ? undefined : body });
      const response = await handleHttp(request, loadSection);
      res.writeHead(response.status, Object.fromEntries(response.headers));
      res.end(Buffer.from(await response.arrayBuffer()));
      return;
    }
    let f = path.join(root, decodeURIComponent(url.pathname));
    if (!f.startsWith(root)) { res.writeHead(403).end(); return; }
    if (fs.existsSync(f) && fs.statSync(f).isDirectory()) f = path.join(f, 'index.html');
    fs.readFile(f, (err, buf) => {
      if (err) { res.writeHead(404).end('Not found'); return; }
      res.writeHead(200, { 'Content-Type': TYPES[path.extname(f)] || 'application/octet-stream' });
      res.end(buf);
    });
  });
  return new Promise((resolve) => server.listen(p, () => resolve(server)));
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  start().then(() => console.log(`site http://localhost:${port}/  mcp http://localhost:${port}/mcp`));
}
