// node art/dress.mjs "$PWD/out/film_g64.html" art/teams.json OUTDIR   (from tools/viewer/film; then FLOOS_DRESSED=OUTDIR python art/gen3.py ...)
// The film page's own dressing of the player sheet (__filmTools.recoloured: kit + skin + shaded outline) for every club,
// home (team 0) and away (team 1), in all six skin tones: outdir/<ABBR>_<home|away>_<skin>.png
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync, readFileSync } from 'node:fs';

const [page, teamsPath, out] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const TEAMS = JSON.parse(readFileSync(teamsPath, 'utf8'));
const port = 9300 + Math.floor(Math.random() * 500);
const CH = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const chrome = spawn(CH, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${out}/.prof`, 'about:blank'], { stdio: 'ignore' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
let list;
for (let i = 0; i < 50; i++) { try { list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json(); if (list.length) break; } catch (e) {} await sleep(200); }
const ws = new WebSocket(list.find(t => t.type === 'page').webSocketDebuggerUrl);
await new Promise(r => ws.onopen = r);
let id = 0; const wait = {};
ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.id && wait[m.id]) { wait[m.id](m.result); delete wait[m.id]; } };
const send = (method, params = {}) => new Promise(r => { const i = ++id; wait[i] = r; ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async expr => (await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })).result.value;
await send('Page.enable'); await send('Runtime.enable');
let hook = null;
for (const t of TEAMS) {
  const kit = { color: t.color, secondaryColor: t.secondary, tertiaryColor: t.tertiary };
  if (hook) await send('Page.removeScriptToEvaluateOnNewDocument', { identifier: hook });
  hook = (await send('Page.addScriptToEvaluateOnNewDocument', { source: `(() => { const P = JSON.parse; const K = ${JSON.stringify(kit)};
    JSON.parse = function (s, r) { const v = P.call(this, s, r); if (v && v.home && v.away && v.plays) { Object.assign(v.home, K); Object.assign(v.away, K); } return v; }; })();` })).identifier;
  await send('Page.navigate', { url: 'file://' + page + '?k=' + t.abbr + '#play=0&pre=0' });
  for (let i = 0; i < 100 && (await ev('document.title')) !== 'ready'; i++) await sleep(100);
  for (const [side, team] of [['home', 0], ['away', 1]]) for (let s = 0; s < 6; s++) {
    const url = await ev(`window.__filmTools.recoloured(${team}, ${s}).toDataURL('image/png')`);
    writeFileSync(`${out}/${t.abbr}_${side}_${s}.png`, Buffer.from(url.split(',')[1], 'base64'));
  }
  console.log(t.abbr);
}
chrome.kill();
process.exit(0);
