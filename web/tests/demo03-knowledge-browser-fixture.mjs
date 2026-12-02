// Disposable browser fixture for the actual Knowledge components/proxy.
// NOT hosted authorization, real records, provider login, or database evidence.
// Run: node tests/demo03-knowledge-browser-fixture.mjs
// Stop with Ctrl-C. Uses only synthetic data and fixed loopback origins.
import { createServer } from 'node:http';
import { spawn, spawnSync } from 'node:child_process';
import { cpSync, mkdtempSync, symlinkSync, existsSync } from 'node:fs';
import { tmpdir, homedir } from 'node:os';
import { join, resolve } from 'node:path';

const web = resolve(import.meta.dirname, '..');
const scratch = mkdtempSync(join(process.env.TMPDIR || tmpdir(), 'demo03-knowledge-'));
for (const name of ['src', 'public', 'local-workspace', 'next.config.ts', 'tsconfig.json', 'next-env.d.ts', 'package.json']) {
  if (existsSync(join(web, name))) cpSync(join(web, name), join(scratch, name), { recursive: true });
}
symlinkSync(join(web, 'node_modules'), join(scratch, 'node_modules'), 'dir');
let native = process.env.NEXT_TEST_NATIVE_DIR;
if (!native && process.platform === 'linux') {
  const archive = join(homedir(), '.cache/next-swc/swc-linux-x64-gnu-16.4.6.tgz');
  if (!existsSync(archive)) throw new Error('Use an existing matching Linux SWC via NEXT_TEST_NATIVE_DIR; no downloads are performed.');
  const extracted = spawnSync('tar', ['xzf', archive, '-C', scratch]);
  if (extracted.status !== 0) throw new Error('Could not extract cached SWC');
  native = join(scratch, 'package');
}
let denied = false;
const requests = [];
const record = {
  record_id: 'fixture-approved', title: 'Browser fixture retention policy', scope_id: 'fixture-team', validation_state: 'approved',
  source_id: 'fixture-source', source_version_id: 'fixture-version', source_version: 'v1', extraction_id: 'fixture-extraction',
  content_sha256: 'a'.repeat(64), extractor_name: 'fixture', extractor_version: '1',
  source_location: 'fixture://retention#paragraph=1', content: 'Fixture employee files are retained for seven years.',
};
const { scope_id, validation_state, content, ...source } = record;
const backend = createServer((req, res) => {
  const url = new URL(req.url, 'http://fixture.invalid');
  res.setHeader('content-type', 'application/json');
  res.setHeader('cache-control', 'no-store');
  if (url.pathname === '/__fixture/deny') { denied = url.searchParams.get('enabled') === '1'; return res.end(JSON.stringify({ denied })); }
  if (url.pathname === '/__fixture/observed') return res.end(JSON.stringify(requests));
  requests.push({ method: req.method, path: url.pathname, query: url.searchParams.toString() });
  if (req.method !== 'GET' || req.headers['x-dev-identity'] !== 'fixture-browser-reader') { res.statusCode = 401; return res.end('{}'); }
  if (denied) { res.statusCode = 403; return res.end('{}'); }
  let value;
  if (url.pathname === '/v1/organizations/structure') value = { nodes: [
    { node_id: 'fixture-team', display_name: 'Fixture exact team', node_type: 'team', parent_node_id: null },
    { node_id: 'fixture-empty', display_name: 'Fixture empty scope', node_type: 'team', parent_node_id: null },
  ], relationships: [] };
  else if (url.pathname === '/v1/knowledge') value = [record];
  else if (url.pathname === '/v1/knowledge/search') value = { status: 'supported', answer: 'Fixture employee files are retained for seven years.', citations: [{ ...source, excerpt: content }] };
  else if (url.pathname === '/v1/knowledge/fixture-approved') value = record;
  else if (url.pathname === '/v1/sources/fixture-approved') value = source;
  else { res.statusCode = 404; value = {}; }
  res.end(JSON.stringify(value));
});
await new Promise(resolve => backend.listen(0, '127.0.0.1', resolve));
const backendOrigin = `http://127.0.0.1:${backend.address().port}`;
const next = spawn(process.execPath, [join(web, 'node_modules/next/dist/bin/next'), 'dev', '--webpack', '--hostname', '127.0.0.1', '--port', '3117'], {
  cwd: scratch, stdio: 'inherit', env: { ...process.env, NODE_ENV: 'development', NEXT_TEST_NATIVE_DIR: native || '', NEXT_TELEMETRY_DISABLED: '1',
    BRI_UI_AUTH_MODE: 'synthetic', BRI_UI_DEV_IDENTITY: 'fixture-browser-reader', BRI_API_ORIGIN: backendOrigin,
    NEXT_PUBLIC_SUPABASE_URL: '', NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: '' },
});
function close() { next.kill(); backend.closeAllConnections(); backend.close(); }
process.on('SIGINT', close);
process.on('SIGTERM', close);
next.on('exit', code => { backend.close(); process.exitCode = code || 0; });
console.log(`Disposable fixture: http://127.0.0.1:3117/knowledge (scratch ${scratch}); controls ${backendOrigin}/__fixture/deny?enabled=1 and /__fixture/observed`);
