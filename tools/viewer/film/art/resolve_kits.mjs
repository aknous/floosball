// node art/resolve_kits.mjs KITROOM_HTML OUT_JSON   (from tools/viewer/film; KITROOM_HTML is `python build.py --kitroom REEL OUT`)
// Every club's whole home and away kit as the film page dresses it (`kitOf`: the hand-set parts in `kits.json`, the rest
// worked out), written as {ABBR: {home: {part: colour}, away: {...}}}. The site's own pages read it (the player page's
// jersey, `team_kits.py`), so they wear what the broadcast draws without a second copy of the colour rules.
import { spawn } from 'node:child_process';
import { writeFileSync, rmSync } from 'node:fs';
const [page, out] = process.argv.slice(2);
const port = 9600 + Math.floor(Math.random() * 300), prof = out + '.prof';
const chrome = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`, 'about:blank'], { stdio: 'ignore' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
let list; for (let i = 0; i < 50; i++) { try { list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json(); if (list.length) break; } catch (e) {} await sleep(200); }
const ws = new WebSocket(list.find(t => t.type === 'page').webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
let id = 0; const wait = {};
ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.id && wait[m.id]) { wait[m.id](m.result); delete wait[m.id]; } };
const send = (method, params = {}) => new Promise(r => { const i = ++id; wait[i] = r; ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async e => (await send('Runtime.evaluate', { expression: e, returnByValue: true })).result.value;
await send('Runtime.enable'); await send('Page.enable');
await send('Page.navigate', { url: 'file://' + page });
let kits = null;
for (let i = 0; i < 100 && !kits; i++) { await sleep(150); kits = await ev('window.__kitResolve ? window.__kitResolve() : null'); }
if (!kits) { console.error('the kit room never came up'); process.exit(1); }
const o = {}; kits.forEach(k => { o[k.abbr] = { home: k.home, away: k.away }; });
writeFileSync(out, JSON.stringify(o, null, 1) + '\n');
console.log(`${kits.length} clubs -> ${out}`);
chrome.kill('SIGKILL'); await sleep(300); try { rmSync(prof, { recursive: true, force: true }); } catch (e) {}
process.exit(0);
