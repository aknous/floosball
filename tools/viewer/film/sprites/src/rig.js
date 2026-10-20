// Floosball player rig v2 — every row of players.png in KEY colours. 32x32 cells, anchor (16,30), facing right.
// The body tapers: domed pads over the helmet's chin, chest to waist, hips flaring into the thighs.
// Lean bends through the spine (pads move most, hips least) instead of sliding the torso as one block.
(function () {
  const KEY = { H: '#ff0000', h: '#ff8080', Y: '#ffff00', J: '#00ff00', j: '#008000', T: '#ff8000', P: '#0000ff', p: '#000080',
    S: '#00ffff', s: '#008080', K: '#ff00ff', k: '#800080', '#': '#0b1220', m: '#94a3b8', n: '#5b6577', c: '#111827', b: '#7a3d14', l: '#f8fafc',
    B: '#9a5427', D: '#4a240e' };
  const N = 32;

  function Part() { this.px = new Map(); }
  Part.prototype.put = function (x, y, ch) { if (x >= 0 && y >= 0 && x < N && y < N) this.px.set(x + ',' + y, ch); };
  Part.prototype.rect = function (x, y, w, h, ch) { for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) this.put(x + i, y + j, ch); };
  Part.prototype.line = function (x0, y0, x1, y1, w, ch) {
    const n = Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0), 1);
    for (let i = 0; i <= n; i++) {
      const x = Math.round(x0 + (x1 - x0) * i / n), y = Math.round(y0 + (y1 - y0) * i / n);
      if (w >= 3) { this.put(x, y, ch); this.put(x - 1, y, ch); this.put(x + 1, y, ch); this.put(x, y - 1, ch); this.put(x, y + 1, ch); }
      else if (w === 2) { this.put(x, y, ch); this.put(x + 1, y, ch); this.put(x, y + 1, ch); this.put(x + 1, y + 1, ch); }
      else this.put(x, y, ch);
    }
  };
  // outline where the cell is empty or held by a group listed in `over`; then fill
  function composite(g, part, grp, over) {
    for (const k of part.px.keys()) {
      const [x, y] = k.split(',').map(Number);
      [[1, 0], [-1, 0], [0, 1], [0, -1]].forEach(([dx, dy]) => {
        const X = x + dx, Y = y + dy;
        if (X < 0 || Y < 0 || X >= N || Y >= N || part.px.has(X + ',' + Y)) return;
        const c = g[Y][X];
        if (!c || over.includes(c[1])) g[Y][X] = ['#', grp];
      });
    }
    for (const [k, ch] of part.px) { const [x, y] = k.split(',').map(Number); g[y][x] = [ch, grp]; }
  }

  function foot(pt, ax, ay, kind) {
    const F = 'c';
    if (kind === 'heelup') { pt.rect(ax - 1, ay + 1, 2, 1, F); pt.rect(ax, ay + 2, 2, 1, F); pt.rect(ax + 1, ay + 3, 2, 1, F); }
    else if (kind === 'hang') { pt.rect(ax - 1, ay + 1, 3, 1, F); pt.rect(ax - 1, ay + 2, 2, 1, F); }
    else if (kind === 'kick') { pt.rect(ax - 2, ay - 1, 2, 3, F); }
    else if (kind === 'toeup') { pt.rect(ax - 1, ay + 1, 4, 1, F); pt.rect(ax - 1, ay + 2, 2, 1, F); pt.put(ax + 2, ay, F); }
    else pt.rect(ax - 1, ay + 1, 4, 2, F);
  }
  function leg(hx, hy, L, dark) {
    const pt = new Part();
    pt.line(L.k[0], L.k[1], L.a[0], L.a[1], 3, dark ? 's' : 'S');
    if (!dark) {                                                          // the sock band, a third of the way down the shin
      const n = Math.max(Math.abs(L.a[0] - L.k[0]), Math.abs(L.a[1] - L.k[1]), 1), t = Math.min(2, n) / n;
      const bx = Math.round(L.k[0] + (L.a[0] - L.k[0]) * t), by = Math.round(L.k[1] + (L.a[1] - L.k[1]) * t);
      const flat = Math.abs(L.a[0] - L.k[0]) > Math.abs(L.a[1] - L.k[1]);
      [-1, 0, 1].forEach(d => flat ? pt.put(bx, by + d, 'T') : pt.put(bx + d, by, 'T'));
    }
    pt.line(hx, hy, L.k[0], L.k[1], 3, dark ? 'p' : 'P');
    if (!dark) pt.line(hx, hy, L.k[0], L.k[1], 1, 'J');                  // the pants stripe, in the jersey colour
    foot(pt, L.a[0], L.a[1], L.f || 'flat');
    return pt;
  }
  // arms: hand and elbow are absolute; the sleeve caps the upper arm at the pad's edge
  function arm(sx, sy, ex, ey, hx, hy, dark) {
    const pt = new Part(), sk = dark ? 'k' : 'K', jr = dark ? 'j' : 'J';
    pt.line(sx, sy, ex, ey, 2, sk);
    pt.line(ex, ey, hx, hy, 2, sk);
    const cx = Math.round(sx + (ex - sx) * 0.4), cy = Math.round(sy + (ey - sy) * 0.4);
    pt.line(sx, sy, cx, cy, 3, jr);
    return pt;
  }
  // the spine: how far each row of the torso leans forward
  const bend = (L, y) => Math.round(L * Math.max(0, Math.min(1, (21 - y) / 8)));
  // a true profile: widths are the body's depth, front to back, so nothing reads as turned toward or away
  const TORSO = [            // [row, x0, x1, fill]
    [11, 13, 19, 'T'],       // pad crown, the shoulder stripe
    [12, 12, 20, 'J'],       // pads overhang the chest front and back
    [13, 12, 20, 'J'],
    [14, 13, 20, 'J'],
    [15, 13, 19, 'j'],       // the pads' shadow across the chest
    [16, 13, 19, 'J'],
    [17, 14, 19, 'J'],       // the waist
    [18, 14, 19, 'J'],
    [19, 14, 19, 'T'],       // the belt
    [20, 14, 19, 'P'],       // the seat stays in line with the waist
    [21, 14, 19, 'P'],
    [22, 15, 19, 'p'],       // the shorts' hem in shadow
  ];
  function torso(L, C) {
    const pt = new Part();
    // shift each row by the spine, then iron out one-row bumps and dents the rounding leaves on either edge
    const rows = TORSO.map(([y, x0, x1, f]) => { const s = bend(L, y); return { y, x0: x0 + s, x1: x1 + s, f }; });
    ['x0', 'x1'].forEach(e => { for (let i = 1; i < rows.length - 1; i++) if (rows[i - 1][e] === rows[i + 1][e] && rows[i][e] !== rows[i - 1][e]) rows[i][e] = rows[i - 1][e]; });
    rows.forEach(({ y, x0, x1, f }) => { for (let x = x0; x <= x1; x++) pt.put(x, y + C, f); });
    // a little volume, all of it horizontal so the body never reads as turned: the seat and the small of the back
    const at = y => rows.find(r => r.y === y);
    [17, 18].forEach(y => pt.put(at(y).x0, y + C, 'j'));
    [20, 21].forEach(y => pt.put(at(y).x0, y + C, 'p'));
    pt.put(at(12).x1, 12 + C, 'j'); pt.put(at(13).x1, 13 + C, 'j');   // the pad's front edge rolls under
    // the side number: two trim-coloured strokes behind the arm, too small to read but read as a number
    ['T.T', 'T.T', 'T.T'].forEach((r, i) => { const y = 15 + i, x0 = at(y).x1 - 5;
      for (let x = 0; x < r.length; x++) if (r[x] === 'T') pt.put(x0 + x, y + C, 'T'); });
    return pt;
  }
  function helmet(L, head, C) {
    const pt = new Part(), hx = 13 + bend(L, 8) + head, hy = 4 + C;
    // shell: crown and brow run to the front; below the brow the shell stops at the ear and the face is open
    pt.rect(hx + 1, hy, 6, 1, 'H'); pt.rect(hx, hy + 1, 8, 2, 'H'); pt.rect(hx, hy + 3, 5, 3, 'H'); pt.rect(hx + 1, hy + 6, 4, 1, 'H');
    pt.rect(hx + 2, hy + 1, 4, 1, 'h'); pt.rect(hx + 1, hy + 2, 2, 1, 'h'); pt.put(hx + 1, hy + 3, 'h');   // the dome catches the light
    pt.put(hx + 3, hy + 1, 'l');                                                                               // a specular dot
    pt.rect(hx + 2, hy, 4, 1, 'Y');
    pt.put(hx + 3, hy + 4, 'n');                                                                               // the ear hole
    // the face, with an eye, behind the cage
    pt.rect(hx + 5, hy + 3, 3, 3, 'K'); pt.put(hx + 6, hy + 3, '#'); pt.put(hx + 5, hy + 5, 'k');
    // the cage stands off the face: a lit bar over a shadowed one, joined at the front
    pt.rect(hx + 6, hy + 4, 4, 1, 'm'); pt.rect(hx + 5, hy + 6, 5, 1, 'n'); pt.rect(hx + 9, hy + 3, 1, 3, 'm'); pt.put(hx + 9, hy + 6, 'n');
    return pt;
  }
  // the carrying arm: upper arm down to the ribs, a thin forearm under the ball, the hand cupping its nose
  function tuckArm(S) {
    const pt = new Part(), [sx, sy] = S;
    pt.line(sx - 1, sy, sx - 2, sy + 4, 2, 'K');
    pt.line(sx - 1, sy + 5, sx + 4, sy + 5, 1, 'K');
    pt.rect(sx + 5, sy + 4, 2, 2, 'K');
    pt.line(sx - 1, sy, sx - 1, sy + 1, 3, 'J');
    return pt;
  }
  function ball(hx, hy) { const pt = new Part(); pt.rect(hx - 2, hy - 3, 4, 3, 'b'); pt.put(hx - 3, hy - 2, 'b'); pt.put(hx + 2, hy - 2, 'b'); pt.rect(hx - 1, hy - 2, 2, 1, 'l'); return pt; }

  // pose (all joints absolute except arm offsets): { L, head, C, farLeg, nearLeg: {k,a,f}, farArm, nearArm: {e,h} offsets from the shoulder, ball }
  function draw(p) {
    const g = []; for (let y = 0; y < N; y++) g.push(new Array(N).fill(null));
    const C = p.C || 0, L = p.L || 0, hy = 21 + C, sb = bend(L, 13);
    const FS = [15 + sb, 13 + C], NS = [17 + sb, 13 + C];               // both shoulders on the centre line
    const armAbs = (S, A) => [S[0], S[1], S[0] + A.e[0], S[1] + A.e[1], S[0] + A.h[0], S[1] + A.h[1]];
    composite(g, leg(16, hy, p.farLeg, true), 0, []);
    composite(g, arm(...armAbs(FS, p.farArm), true), 0, [0]);
    composite(g, torso(L, C), 1, [0]);
    composite(g, helmet(L, p.head || 0, C), 2, [0]);
    composite(g, leg(17, hy, p.nearLeg, false), 3, [0]);
    const na = armAbs(NS, p.nearArm);
    if (p.tuck) {                                                         // the ball tucked against the chest, under the forearm
      const bp = new Part(), bx = NS[0] + 1, by = 14 + C;
      ['.BBBB.', 'bblllb', '.DDDD.'].forEach((r, j) => { for (let i = 0; i < 6; i++) if (r[i] !== '.') bp.put(bx + i, by + j, r[i]); });
      composite(g, bp, 4, [0, 1, 3]);
    }
    composite(g, p.tuck ? tuckArm(NS) : arm(...na, false), 5, p.tuck ? [0, 4] : [0]);
    if (p.ball) composite(g, ball(na[4], na[5]), 6, [0, 1, 2, 3, 5]);
    let rows = g.map(r => r.map(c => c ? c[0] : '.'));
    if (p.turn) rows = laidDown(rows, p.lift || 0);
    return rows.map(r => r.join(''));
  }
  // dive and down: the upright figure turned a quarter clockwise (head to the right), centred on the anchor
  function laidDown(rows, lift) {
    const r = []; for (let y = 0; y < N; y++) r.push(new Array(N).fill('.'));
    for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) r[x][N - 1 - y] = rows[y][x];
    let x0 = N, x1 = 0, y1 = 0;
    for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) if (r[y][x] !== '.') { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
    const dx = 16 - Math.round((x0 + x1) / 2), dy = 30 - lift - y1, o = [];
    for (let y = 0; y < N; y++) { o.push(new Array(N).fill('.')); for (let x = 0; x < N; x++) { const sx = x - dx, sy = y - dy; if (sx >= 0 && sy >= 0 && sx < N && sy < N) o[y][x] = r[sy][sx]; } }
    return o;
  }

  // ── the page's own pose numbers (film_views.html POSE), converted to joints ──
  // P_(lean, crouch, back[hip dx, foot dx, lift], front, armB[hand dx, dy], armF, extra)
  const P_ = (L, C, back, front, armB, armF, extra) => Object.assign({ L, C, back, front, armB, armF }, extra || {});
  const POSE = {
    stand: [P_(0, 0, [-1, -2, 0], [1, 2, 0], [-1, 6], [1, 6]), P_(0, 1, [-1, -2, 0], [1, 2, 0], [-1, 5], [1, 5])],
    block: [P_(2, 2, [-2, -6, 0], [2, 3, 0], [5, 1], [6, 0]), P_(3, 2, [-2, -7, 0], [2, 2, 0], [6, 1], [7, 0])],
    throw: [P_(-1, 0, [-2, -4, 0], [2, 4, 0], [3, 3], [-5, -5], { ball: true }), P_(2, 0, [-2, -5, 1], [2, 4, 0], [-3, 4], [6, -4])],
    reach: [P_(0, -1, [-1, -1, 1], [1, 1, 1], [0, -10], [2, -10])],
    celebrate: [P_(0, 0, [-2, -3, 0], [2, 3, 0], [-4, -9], [4, -9]), P_(0, -2, [-1, -1, 2], [1, 1, 2], [-4, -10], [4, -10])],
    kneel: [{ L: 1, C: 5, farLeg: { k: [13, 29], a: [9, 29], f: 'kick' }, nearLeg: { k: [21, 24], a: [21, 28], f: 'flat' },
      farArm: { e: [1, 3], h: [3, 5] }, nearArm: { e: [1, 3], h: [3, 4] } }],
    dive: [P_(0, 0, [0, -2, 0], [0, -4, 0], [1, -10], [2, -10], { turn: true, lift: 4 })],
    down: [P_(0, 0, [0, -1, 0], [0, 1, 0], [-1, 6], [1, 6], { turn: true, lift: 0 })],
    stiffarm: [P_(1, 0, [-1, -5, 2], [1, 5, 0], [2, 3], [7, -1]), P_(2, 0, [0, -2, 1], [0, 4, 0], [2, 3], [8, 0])],
    juke: [P_(-1, 1, [-4, -5, 0], [3, 5, 0], [-3, 3], [4, 2]), P_(2, 2, [-1, -6, 2], [1, 3, 0], [4, 4], [-2, 5])],
    spin: [P_(0, 1, [-2, -3, 0], [2, 3, 0], [-5, 1], [5, 1]), P_(0, 1, [0, -1, 0], [0, 1, 0], [-6, 0], [6, 0]),
      P_(-1, 1, [2, 3, 0], [-2, -3, 0], [5, 1], [-5, 1]), P_(0, 0, [-1, -4, 1], [1, 4, 0], [-3, 3], [3, 3])],
    hurdle: [P_(1, 2, [-1, -3, 0], [1, 3, 0], [2, 2], [3, 1]), P_(1, 0, [-1, -6, 4], [1, 6, 5], [3, -2], [4, -2]), P_(1, 1, [-1, -2, 0], [1, 3, 0], [2, 4], [3, 4])],
    leap: [P_(0, 0, [-1, -1, 2], [1, 1, 3], [0, -10], [2, -10]), P_(0, 0, [0, 0, 4], [0, 1, 4], [1, -11], [2, -11])],
    stretch: [P_(4, 4, [-3, -7, 0], [2, 4, 0], [6, 2], [8, 1])],
    pumpfake: [P_(1, 0, [-2, -4, 0], [2, 4, 0], [3, 3], [3, -6], { ball: true })],
    swipe: [P_(2, 1, [-2, -5, 0], [2, 3, 0], [3, 3], [7, 4])],
  };
  function fromPage(q) {
    if (q.farLeg) return q;
    const C = q.C, hipY = 21 + C;
    const legOf = s => {
      const hx = 16 + s[0], fx = 16 + s[1], fy = 29 - s[2];
      return { k: [Math.round((hx + fx) / 2 + 1), Math.round((hipY + fy) / 2)], a: [fx, fy - 1], f: s[2] > 0 ? 'hang' : 'flat' };
    };
    // the page measures hands from shoulders at 16+L±3, y 14+C; ours sit on the centre line at 15/17, y 13+C
    const sb = bend(q.L, 13);
    const armOf = (hand, near) => {
      const psx = 16 + q.L + (near ? 3 : -3), hx = psx + hand[0], hy = 14 + C + hand[1];
      const sx = (near ? 17 : 15) + sb, sy = 13 + C, h = [hx - sx, hy - sy];
      return { e: [Math.round(h[0] / 2), Math.round(h[1] / 2) + (h[1] > 2 ? 1 : 0)], h };
    };
    return { L: q.L, C, turn: q.turn, lift: q.lift, ball: q.ball, farLeg: legOf(q.back), nearLeg: legOf(q.front), farArm: armOf(q.armB, false), nearArm: armOf(q.armF, true) };
  }

  // ── the cycles: one leg's phase table, the far leg half a cycle behind; each arm swings against its own leg ──
  const RUN = {
    L: 2, head: 0, fps: 18,
    bob: [0, 1, 0, -1, 0, 1, 0, -1],
    leg: [
      { k: [20, 24], a: [21, 28], f: 'toeup' },  // contact
      { k: [19, 25], a: [18, 28], f: 'flat' },   // down
      { k: [17, 25], a: [15, 28], f: 'flat' },   // passing
      { k: [15, 24], a: [12, 27], f: 'heelup' }, // toe-off
      { k: [15, 23], a: [11, 23], f: 'kick' },   // heel kick
      { k: [18, 22], a: [14, 24], f: 'kick' },   // recovery
      { k: [20, 22], a: [18, 25], f: 'hang' },   // knee drive
      { k: [21, 23], a: [21, 26], f: 'toeup' },  // reach
    ],
    arm: [
      { e: [-4, 3], h: [-3, 7] }, { e: [-3, 4], h: [-1, 7] }, { e: [-1, 4], h: [1, 7] }, { e: [1, 4], h: [4, 3] },
      { e: [2, 3], h: [5, 1] }, { e: [1, 4], h: [4, 3] }, { e: [-1, 4], h: [1, 6] }, { e: [-3, 3], h: [-2, 6] },
    ],
  };
  const JOG = {
    L: 1, head: 0, fps: 12,
    bob: [0, 1, 0, 0, 0, 1, 0, 0],
    leg: [
      { k: [19, 25], a: [20, 28], f: 'toeup' },  // contact
      { k: [18, 25], a: [17, 28], f: 'flat' },   // down
      { k: [17, 25], a: [15, 28], f: 'flat' },   // passing
      { k: [15, 25], a: [13, 27], f: 'heelup' }, // toe-off
      { k: [15, 24], a: [12, 25], f: 'kick' },   // a low heel kick
      { k: [17, 23], a: [14, 26], f: 'hang' },   // recovery
      { k: [19, 23], a: [17, 26], f: 'hang' },   // knee forward
      { k: [20, 24], a: [20, 27], f: 'toeup' },  // reach
    ],
    arm: [
      { e: [-3, 4], h: [-2, 7] }, { e: [-2, 4], h: [0, 7] }, { e: [0, 4], h: [2, 7] }, { e: [1, 4], h: [4, 4] },
      { e: [1, 4], h: [4, 3] }, { e: [1, 4], h: [3, 5] }, { e: [-1, 4], h: [1, 7] }, { e: [-3, 4], h: [-2, 7] },
    ],
  };
  const WALK = {
    L: 0, head: 0, fps: 8.4,
    bob: [1, 1, 0, 0, 1, 1, 0, 0],
    leg: [
      { k: [19, 25], a: [20, 28], f: 'toeup' },  // heel strike
      { k: [18, 25], a: [18, 28], f: 'flat' },   // load
      { k: [17, 25], a: [16, 28], f: 'flat' },   // mid stance
      { k: [16, 25], a: [14, 28], f: 'flat' },   // push
      { k: [15, 25], a: [13, 27], f: 'heelup' }, // toe-off
      { k: [16, 24], a: [14, 27], f: 'hang' },   // lift
      { k: [18, 24], a: [18, 26], f: 'hang' },   // swing
      { k: [19, 24], a: [20, 27], f: 'toeup' },  // reach
    ],
    arm: [
      { e: [-2, 4], h: [-3, 8] }, { e: [-1, 4], h: [-2, 8] }, { e: [0, 4], h: [0, 8] }, { e: [1, 4], h: [1, 8] },
      { e: [1, 4], h: [3, 7] }, { e: [1, 4], h: [2, 8] }, { e: [0, 4], h: [0, 8] }, { e: [-1, 4], h: [-2, 8] },
    ],
  };
  const CYCLES = { run: RUN, jog: JOG, walk: WALK };
  // carrying: the same legs and far arm; the near arm cradles the ball, the elbow in at the ribs, the hand over the nose
  const TUCK = { e: [0, 4], h: [4, 2] };
  function cycleFrame(cy, i, carry) {
    const n = cy.leg.length, far = (i + n / 2) % n;
    return draw({ L: cy.L, head: cy.head, C: cy.bob[i], nearLeg: cy.leg[i], farLeg: cy.leg[far],
      nearArm: carry ? TUCK : cy.arm[far], farArm: cy.arm[i], tuck: carry });
  }

  // the sheet's rows, in the page's order; the new rows go last so no existing row moves
  const ROWS = ['stand', 'run', 'walk', 'block', 'throw', 'reach', 'celebrate', 'kneel', 'dive', 'down',
    'stiffarm', 'juke', 'spin', 'hurdle', 'leap', 'stretch', 'pumpfake', 'swipe', 'jog', 'runCarry', 'jogCarry'];
  function frames(name) {
    const cm = /^(run|jog|walk)Carry$/.exec(name);
    if (cm) { const cy = CYCLES[cm[1]]; return cy.leg.map((_, i) => cycleFrame(cy, i, true)); }
    if (CYCLES[name]) { const cy = CYCLES[name]; return cy.leg.map((_, i) => cycleFrame(cy, i)); }
    return POSE[name].map(q => draw(fromPage(q)));
  }
  const fpsOf = name => { const b = name.replace(/Carry$/, ''); return CYCLES[b] ? CYCLES[b].fps : undefined; };
  function sheet() { return ROWS.map((name, row) => ({ name, row, frames: frames(name), fps: fpsOf(name) })); }
  function paint(ctx, rows, ox, oy) {
    rows.forEach((r, y) => { for (let x = 0; x < r.length; x++) { const ch = r[x]; if (ch === '.') continue; ctx.fillStyle = KEY[ch]; ctx.fillRect(ox + x, oy + y, 1, 1); } });
  }
  const api = { KEY, CYCLES, ROWS, frames, sheet, paint, draw };
  if (typeof window !== 'undefined') window.FloosRig = api;
  if (typeof module !== 'undefined') module.exports = api;
})();
