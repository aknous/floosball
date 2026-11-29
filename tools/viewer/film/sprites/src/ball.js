// Floosball ball sheet — 16x16 cells, fixed colours (the ball is not dressed per team). Hand-placed pixels, outlined in code.
// Rows 0-3: the spiral with its nose at 0, 45, 90, 135 degrees (counter-clockwise from facing right), 4 spin frames each.
// Row 4: an end-over-end tumble for kicks. Row 5: the ball tucked at a carrier's chest. Row 6: a dead ball on its spot (the spiral's
// level frame, laces up: the same ball, the same size).
(function () {
  const COL = { '#': '#0b1220', h: '#b56d3a', b: '#8a4a1f', d: '#5c2e12', l: '#f8fafc', g: '#cbd5e1' };
  const N = 16;
  // '1' '2' '3' are where the laces sit as the ball spins (top, facing, underneath); otherwise they are leather
  const H0 = ['.h1111h.', 'bb2222bb', 'db3333bd', '.dddddd.'];
  const V90 = ['.hh.', 'hbbd', 'h126', 'h126', 'h126', 'h126', 'bbdd', '.dd.'];
  // 45 degrees, laid out on the diagonal: s = x + y runs across the ball, q = x - y along it
  const D45 = (() => {
    const r = []; for (let y = 0; y < 8; y++) { let row = ''; for (let x = 0; x < 8; x++) {
      const s = x + y, q = x - y, len = { 5: 3, 6: 5, 7: 6, 8: 5, 9: 3 }[s];
      if (len == null || Math.abs(q) > len) { row += '.'; continue; }
      if (s === 5) row += 'h'; else if (s === 9) row += 'd';
      else if (Math.abs(q) <= 2) row += String(s - 5);
      else row += s === 6 ? 'h' : s === 8 ? 'd' : 'b';
    } r.push(row); } return r;
  })();
  const flip = g => g.map(r => r.split('').reverse().join(''));
  const SHAPES = [H0, D45.map(r => r), V90, flip(D45)];
  const ELSE = { 1: 'h', 2: 'b', 3: 'b', 6: 'd' };                     // '6' is the underneath slot on a shaded edge
  const SLOT = { 1: 1, 2: 2, 3: 3, 6: 3 };
  // spin frame f: laces on top (f0), facing (f1), underneath in shade (f2), hidden (f3)
  function render(shape, f, lacesOn = true) {
    const g = []; for (let y = 0; y < N; y++) g.push(new Array(N).fill('.'));
    const w = shape[0].length, h = shape.length, ox = 8 - Math.ceil(w / 2), oy = 8 - Math.ceil(h / 2);
    shape.forEach((r, y) => { for (let x = 0; x < w; x++) {
      let ch = r[x]; if (ch === '.') continue;
      if ('1236'.includes(ch)) ch = lacesOn && SLOT[ch] === f + 1 ? (f === 2 ? 'g' : 'l') : ELSE[ch];
      g[oy + y][ox + x] = ch;
    } });
    const out = g.map(r => r.slice());
    for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
      if (g[y][x] !== '.') continue;
      if ([[1, 0], [-1, 0], [0, 1], [0, -1]].some(([dx, dy]) => g[y + dy] && g[y + dy][x + dx] && g[y + dy][x + dx] !== '.')) out[y][x] = '#';
    }
    return out.map(r => r.join(''));
  }
  const ROWS = [];
  SHAPES.forEach((s, k) => ROWS.push({ name: 'spiral', angle: k * 45, frames: [0, 1, 2, 3].map(f => render(s, f)) }));
  ROWS.push({ name: 'tumble', frames: SHAPES.map(s => render(s, 0)) });
  ROWS.push({ name: 'carry', frames: [render(['.hllh.', 'bbbbbb', '.dddd.'], 0)] });
  // the dead ball is the flying one at rest, laces up, the same size (owner, 2026-11-25: at the end of a play the ball "gets
  // smaller, seems to change to a different sprite" -- it was a smaller 8x5 drawing against the flight's 10x6)
  ROWS.push({ name: 'dead', frames: [render(H0, 0)] });

  const bottom = rows => { let y1 = 0; rows.forEach((r, y) => { if (/[^.]/.test(r)) y1 = y; }); return y1; };
  function meta() {
    return {
      cell: [N, N], anchor: [8, 8], scale: 1,
      animations: [
        { name: 'spiral', row: 0, rows: 4, angleStep: 45, frames: 4, fps: 14 },
        { name: 'tumble', row: 4, frames: 4, fps: 12 },
        { name: 'carry', row: 5, frames: 1 },
        { name: 'dead', row: 6, frames: 1, anchor: [8, bottom(ROWS[6].frames[0])] },
      ],
      fixed: { outline: COL['#'], lit: COL.h, leather: COL.b, shade: COL.d, laces: COL.l, lacesShade: COL.g },
    };
  }
  function paint(ctx, rows, ox, oy) {
    rows.forEach((r, y) => { for (let x = 0; x < r.length; x++) { const ch = r[x]; if (ch === '.') continue; ctx.fillStyle = COL[ch]; ctx.fillRect(ox + x, oy + y, 1, 1); } });
  }
  function sheet() {
    const c = document.createElement('canvas'); c.width = 4 * N; c.height = ROWS.length * N;
    const g = c.getContext('2d'); ROWS.forEach((r, row) => r.frames.forEach((f, i) => paint(g, f, i * N, row * N)));
    return c;
  }
  const api = { ROWS, meta, sheet, paint, N };
  if (typeof window !== 'undefined') window.FloosBall = api;
  if (typeof module !== 'undefined') module.exports = api;
})();
