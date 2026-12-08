// Floosball player rig v3 — every row of players.png in KEY colours. 32x32 cells, anchor (16,30), facing right.
// The body tapers: domed pads over the helmet's chin, chest to waist, hips flaring into the thighs.
// Lean bends through the spine (pads move most, hips least) instead of sliding the torso as one block.
// ⚠️ v3: THE JERSEY IS ONE BLOCK OF THE TEAM'S COLOUR (owner, 2026-11-18). v2 covered a 7-px torso with the trim: a
// whole sleeve, a rib number and the pad crown, and then the arm over it, so the jersey colour barely survived and a club
// read as its secondary. Now the sleeve is the jersey with a one-row trim cuff, there is no rib number in profile (a
// true profile shows neither the chest nor the back number; the front and back views in `views.py` keep theirs:
// *"agreed on dropping the number in profile, it looks much cleaner"*), and the trim is the collar, the sleeve's stripe,
// the belt and the sock band. The helmet is a plain shell (see `helmet`).
(function () {
  const KEY = { H: '#ff0000', h: '#ff8080', Y: '#ffff00', J: '#00ff00', j: '#008000', T: '#ff8000', P: '#0000ff', p: '#000080',
    S: '#00ffff', s: '#008080', K: '#ff00ff', k: '#800080', '#': '#0b1220', m: '#94a3b8', n: '#5b6577', c: '#111827', b: '#7a3d14', l: '#f8fafc',
    B: '#9a5427', D: '#4a240e', Q: '#ff0080', e: '#800000' };     // e: `helmetDark`, the shell in shadow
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
  // outline where the cell is empty or held by a group listed in `over`; then fill. A pixel whose colour is in `bare`
  // throws no outline (the face and the facemask: see `helmet`)
  // ⚠️ NO BLACK LINE WHERE A NEAR PART CROSSES A FAR LIMB (owner, 2026-11-18, the profiles' turn at the front and back
  // views' ruling of 2026-10-30, *"weird black splotches"*). The far leg and far arm are group 0. An outline laid over
  // them is inside the figure, and the page only shades the outline on the OUTSIDE (`shadeEdges`), so it stayed the raw
  // outline colour: the only near-black pixels on the man, as specks inside the legs and beside the far arm. The far
  // limb is already drawn in its shadow tones, which is what separates it, so a near part now throws no outline onto a
  // far limb's own pixels. It still takes over the far limb's outline where the two meet, and the ball and the carrying
  // arm keep their outline against the body.
  function composite(g, part, grp, over, bare) {
    for (const [k, ch0] of part.px) {
      if (bare && bare.includes(ch0)) continue;
      const [x, y] = k.split(',').map(Number);
      [[1, 0], [-1, 0], [0, 1], [0, -1]].forEach(([dx, dy]) => {
        const X = x + dx, Y = y + dy;
        if (X < 0 || Y < 0 || X >= N || Y >= N || part.px.has(X + ',' + Y)) return;
        const c = g[Y][X];
        if (!c || (over.includes(c[1]) && !(c[1] === 0 && c[0] !== '#'))) g[Y][X] = ['#', grp];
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
    else if (kind === 'point') { pt.rect(ax + 1, ay, 2, 2, F); pt.put(ax + 3, ay, F); }               // toes driven forward
    else if (kind === 'pointUp') { pt.rect(ax + 1, ay - 1, 2, 2, F); pt.put(ax + 2, ay - 2, F); }      // toes up, the leg high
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
    if (!dark) pt.line(hx, hy, L.k[0], L.k[1], 1, 'Q');                  // the pants piping (`piping`: the secondary)
    foot(pt, L.a[0], L.a[1], L.f || 'flat');
    return pt;
  }
  // arms: hand and elbow are absolute. The sleeve is the jersey's colour and ends in one stripe of the trim.
  // ⚠️ EVERY PIXEL OF THE UPPER ARM IS SLEEVE, STRIPE OR SKIN BY HOW FAR IT IS FROM THE SHOULDER (owner, 2026-11-18: *"the
  // stripes sometimes seem to extend into the skin tone pixels, and the orientation of the stripes dont seem to match the
  // angle of the arm/shoulder. there are some frames where there random skin pixels on the jersey"*). The sleeve used to be
  // a rounded blob laid over a square-edged arm, which left corners of skin showing through it, and the stripe was a
  // fixed horizontal or vertical dash stamped on afterwards, whatever the arm's angle. Now the distance is measured along
  // the arm with its direction snapped to upright, level or a true diagonal: up to `S` is sleeve, the next step is the
  // stripe, the rest is skin. So nothing nearer the shoulder than the stripe can be skin, the stripe is the boundary
  // between the two, and it runs ACROSS the arm: a row on a hanging arm, a column on a reaching one, a diagonal on one
  // swung back. The sleeve stands a pixel proud of the 2-px arm, as far as the stripe, so the stripe is the sleeve's width.
  // ⚠️ AN ARM IS TWO PIXELS THICK ACROSS ITS OWN RUN, AT ANY ANGLE (owner, 2026-11-19: *"in some of the positions the arms look
  // a bit thick, almost club like, and I think thats because of the angle they're drawn and the stepping of the pixels"*).
  // It was a 2 x 2 block stamped at each step, which is two wide only when the arm hangs or is held level: on a diagonal
  // the blocks overlap into a stair three wide, so a pumping or reaching arm was half as thick again as a hanging one, and
  // the sleeve round it thicker still. Now each step is one pixel and a second beside it, level on a steep limb and below
  // on a shallow one; the sleeve stands one more pixel proud on each side, as far as the stripe. A 2 x 2 hand on the end
  // was tried and brought the club back; the arm ends as it runs.
  function arm(sx, sy, ex, ey, hx, hy, dark) {
    const pt = new Part(), sk = dark ? 'k' : 'K', jr = dark ? 'j' : 'J';
    const steps = (x0, y0, x1, y1) => { const n = Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0), 1), o = [];
      for (let i = 0; i <= n; i++) o.push([Math.round(x0 + (x1 - x0) * i / n), Math.round(y0 + (y1 - y0) * i / n)]); return o; };
    const steep = (x0, y0, x1, y1) => Math.abs(y1 - y0) >= Math.abs(x1 - x0);
    const fs = steep(ex, ey, hx, hy);
    steps(ex, ey, hx, hy).forEach(([x, y]) => { pt.put(x, y, sk); pt.put(x + (fs ? 1 : 0), y + (fs ? 0 : 1), sk); });   // the forearm and hand
    // the arm is as long as it was: the old block reached a pixel past the hand going down or forward, and the ball is
    // placed against that; and the elbow stays a full 2 x 2, so no notch opens where the arm bends
    if (fs && hy >= ey) { pt.put(hx, hy + 1, sk); pt.put(hx + 1, hy + 1, sk); }
    if (!fs && hx >= ex) { pt.put(hx + 1, hy, sk); pt.put(hx + 1, hy + 1, sk); }
    const elbow = [[0, 0], [1, 0], [0, 1], [1, 1]];
    elbow.forEach(([p, q]) => pt.put(ex + p, ey + q, sk));
    const dx = ex - sx, dy = ey - sy, gx = Math.sign(dx), gy = Math.sign(dy) || 1, r = Math.abs(dx) / (Math.abs(dy) || 0.001);
    const diag = r >= 0.6 && r <= 1.7, upright = r < 0.6;
    const along = (X, Y) => diag ? (X - sx) * gx + (Y - sy) * gy : upright ? (Y - sy) * gy : (X - sx) * gx;
    const S = diag ? 3 : 2, mat = d => d <= S ? jr : d === S + 1 ? 'T' : sk;
    const us = steep(sx, sy, ex, ey), ux = us ? 1 : 0, uy = us ? 0 : 1;
    elbow.forEach(([p, q]) => pt.put(ex + p, ey + q, mat(along(ex + p, ey + q))));
    steps(sx, sy, ex, ey).forEach(([x, y]) => { [0, 1].forEach(t => pt.put(x + ux * t, y + uy * t, mat(along(x + ux * t, y + uy * t)))); });
    steps(sx, sy, ex, ey).forEach(([x, y]) => { [-1, 2].forEach(t => { const X = x + ux * t, Y = y + uy * t, d = along(X, Y); if (d <= S + 1 && d >= 0) pt.put(X, Y, mat(d)); }); });
    return pt;
  }
  // the spine: how far each row of the torso leans forward
  const bend = (L, y) => Math.round(L * Math.max(0, Math.min(1, (21 - y) / 8)));
  // a true profile: widths are the body's depth, front to back, so nothing reads as turned toward or away
  // ⚠️ THE BODY IS SHADED SO THE ARM HAS SOMETHING TO STAND AGAINST (owner, 2026-11-18: *"the shoulder area is a mess. its
  // still hard to tell what is shoulder, what is sleeve and arm. I think the frames where the player is reaching forward
  // looks the best in that regard"*). A reaching arm has grass behind it. A hanging one was a jersey-coloured sleeve on a
  // jersey-coloured chest with nothing between them, and stripes on it only decorated the confusion. So, with no new
  // outline (edging the arm in a darker tone was tried and made the torso busier):
  //   - the rear `SHADOW` (3) columns of the body, from under the pads to the belt, are the jersey's shadow tone, and the
  //     shadow's edge leans with the spine. The sleeve stays lit, so it is a shape in front of a darker body;
  //   - the pads' two rows are lit right across: a cap over the shaded body. The dark band across the chest is gone;
  //   - ⚠️ THE NECKLINE IS A COLLAR THAT HOOKS DOWN AT THE THROAT, NOT A LINE ACROSS THE SHOULDERS (owner: *"the other
  //     weird thing is this straight white line on top of the shoulders"*, then *"I do like the neckline color, it breaks
  //     up the primary jersey color nicely, I think my issue with it is that its just a straight line"*). The trim ran the
  //     full width of the pad crown. It is now four pixels under the chin and one a row lower at the front (`NECK`),
  //     with the pads in the jersey's colour either side.
  const SHADOW = 3, NECK = [[11, 2, 5], [12, 6, 6]];      // NECK: [row, first, last] in pixels from the back of the pads
  const TORSO = [            // [row, x0, x1, fill]
    [11, 13, 19, 'J'],       // the pad crown; the collar sits in the middle of it
    // ⚠️ THE PADS OVERHANG THE CHEST IN FRONT ONLY (owner, 2026-11-18: *"the shoulder pads seem a bit bulbous"*). They also
    // stood 2 px out behind the back (x 12, the waist at 14), a hump right under the helmet, and with the sleeve now the
    // jersey's colour the pads and sleeve ran together into one round mass. The back of the pads is flush with the chest.
    // ⚠️ FLUSH IN FRONT AS WELL WAS TRIED AND TAKEN BACK (owner, 2026-11-18). In the sprint the lean drops the chest back on the
    // row where the pads end, which he saw as *"a large bulge under the chin"*; flush pads cured it, and he ruled: *"I think
    // this is worse. its very blocky looking now. it lost the roundedness that did work before"*. The round front stays, one
    // row shorter: proud of the chest for two rows (12, 13), then stepping in, so in the sprint the front falls away a pixel
    // a row instead of two at once. Offered beside the same two rows set a row lower; he chose this (*"lets go with A"*).
    [12, 13, 20, 'J'],       // pads overhang the chest in front
    [13, 13, 20, 'J'],
    [14, 13, 19, 'J'],       // back in line with the chest: the round front is two rows, not three (below)
    [15, 13, 19, 'J'],
    [16, 13, 19, 'J'],
    [17, 14, 19, 'J'],       // the waist
    [18, 14, 19, 'J'],
    [19, 14, 19, 'T'],       // the belt
    [20, 14, 19, 'P'],       // the seat stays in line with the waist
    [21, 14, 19, 'P'],
    [22, 15, 19, 'p'],       // the shorts' hem in shadow
  ];
  // the hinge: how far each row above the belt drops when a man bends at the hips (D at the pads, nothing at the belt)
  const hinge = (D, y) => Math.round(D * Math.max(0, Math.min(1, (19 - y) / 8)));
  function torso(L, C, D = 0) {
    const pt = new Part(), Y = y => y + C + hinge(D, y);
    // shift each row by the spine, then iron out one-row bumps and dents the rounding leaves on either edge
    const rows = TORSO.map(([y, x0, x1, f]) => { const s = bend(L, y); return { y, x0: x0 + s, x1: x1 + s, f }; });
    ['x0', 'x1'].forEach(e => { for (let i = 1; i < rows.length - 1; i++) if (rows[i - 1][e] === rows[i + 1][e] && rows[i][e] !== rows[i - 1][e]) rows[i][e] = rows[i - 1][e]; });
    rows.forEach(({ y, x0, x1, f }) => { for (let x = x0; x <= x1; x++) pt.put(x, Y(y), f); });
    const at = y => rows.find(r => r.y === y), back = at(14).x0 - bend(L, 14);
    // the back of the body in shadow, its edge leaning with the spine; the seat's back edge likewise
    rows.forEach(({ y, x0, x1 }) => { if (y < 14 || y > 18) return; for (let x = x0; x < Math.min(x1, back + bend(L, y) + SHADOW); x++) pt.put(x, Y(y), 'j'); });
    [20, 21].forEach(y => pt.put(at(y).x0, Y(y), 'p'));
    NECK.forEach(([y, a, b]) => { const x0 = 13 + bend(L, y); for (let x = x0 + a; x <= Math.min(x0 + b, at(y).x1); x++) pt.put(x, Y(y), 'T'); });
    return pt;
  }
  // ⚠️ A PLAIN SHELL IN PROFILE, AND STILL ONE BAR (owner, 2026-11-18). The centre stripe sat on the crown's top row as
  // four pixels of the accent: *"looks like just a circle on the top"*. From the side a centre stripe is only the edge
  // of the dome, and run right over the crown it read as a headband; a side decal was the other choice. The owner chose
  // the plain shell, so the stripe is drawn where it can be seen, on the front and back views (`views.py`). The shell is
  // a rounder dome with a shadow tone (`e`, helmetDark) under the back of it. The facemask is unchanged: *"Id like to
  // keep it just a traditional single bar. the cages just dont look right in the pixel style"*.
  // ⚠️ THE FACE AND THE BAR CARRY NO OUTLINE (owner, 2026-11-18: *"the facemask has these weird pixels above and below it
  // on the right end of the bar that kind of makes it looks like its an apparatus covering the players face"*, and then
  // *"the issue is the outline ... even the players skin tone pixels extends too far out. this outline makes sense for
  // most of the sprite, like the helmet shell and the uniform ... but certain areas like the face and the facemask maybe
  // shouldnt have this outline"*). The page shades every outer outline pixel to a darker tone of what it touches
  // (`shadeEdges`), so the outline round the bar became more bar -- a row under it, a pixel above its tip and one beyond
  // it -- and the outline down the front of the face became more face. `FACE_BARE` pixels throw no outline: the face is
  // its own three pixels, the bar is one row with a clear gap under its tip, and the chin shows below it as it does on
  // the front view. The shell keeps its outline, brow included.
  const FACE_BARE = 'Kkm';
  const SHELL = [
    '..HHHH...',       // the crown
    '.HhlhHHH.',       // the dome catches the light; a specular dot
    'HHhHHHHH.',
    'HHhHHK#K.',       // the brow; below it the shell stops at the ear and the face is open, with an eye
    'eHHnHKKK.',       // the ear hole
    'eeHHnmmmm',       // the single bar, from the jaw of the shell across the mouth and a pixel past the face
    '.eeHHkK..',       // the shell rolls under at the back, in shadow; the chin, under the bar
  ];
  // ⚠️ THE HEAD TURNS ON THE BODY (owner, 2026-11-19: *"players heads need to be able to swivel based on where they are
  // looking. for example receivers and corners running downfield but looking back at the ball. or players running
  // laterally along the field but looking 90 degrees from their direction of movement"*). The engine turns each man's
  // head up to `field_state.HEAD_TURN_DEGREES` (110) off his hips and the tape records it (`look`). A row named with a
  // `Look` suffix (`runLookBack`, `standLookToward`, ...) is the same body with another head: looking BACK (the profile
  // shell mirrored, over the same neck), TOWARD the camera (the front view's head, `views.py`), or AWAY from it (the back
  // view's head, with the stripe). The page swaps the row in when his head is turned well off his body (`headRow`).
  const SHELL_BACK = SHELL.map(r => r.split('').reverse().join(''));    // shell one column right of the profile's: drawn at hx - 1
  // (the face opening six wide, as `views.py`'s front head: owner, 2026-11-28, *"the face on sprite helmet face opening
  // looks a bit too narrow"*)
  const SHELL_TOWARD = [
    '.HHYYHH.',
    'HhhYYHHH',
    'HhHYYHHH',
    'HK#KK#KH',        // the eyes
    'HKKKKKKe',
    'Hmmmmmme',        // the bar, side to side
    '.HkKKke.',        // the chin, the shell's jaw either side (owner: the corners filled in looked *"too squared off at the shoulders"*)
  ];
  const SHELL_AWAY = [
    '.HHYYHH.',
    'HhhYYHHH',
    'HhHYYHHH',
    'HHHYYHHH',
    'HHHYYHHe',
    'HHHYYHHe',
    '.HHHHHe.',
  ];
  let LOOK = '';                                                         // '', 'Back', 'Toward', 'Away': set by `framesOf`
  function helmet(L, head, C) {
    const pt = new Part(), hy = 4 + C;
    let hx = 13 + bend(L, 8) + head, shell = SHELL;
    if (LOOK === 'Back') { shell = SHELL_BACK; hx -= 1; }
    else if (LOOK === 'Toward') shell = SHELL_TOWARD;
    else if (LOOK === 'Away') shell = SHELL_AWAY;
    shell.forEach((r, j) => { for (let i = 0; i < r.length; i++) if (r[i] !== '.') pt.put(hx + i, hy + j, r[i]); });
    return pt;
  }
  // the carrying arm: upper arm down to the ribs, a thin forearm under the ball, the hand cupping its nose
  function tuckArm(S) {
    const pt = new Part(), [sx, sy] = S;
    pt.line(sx - 1, sy, sx - 2, sy + 4, 2, 'K');
    pt.line(sx - 1, sy + 5, sx + 4, sy + 5, 1, 'K');
    pt.rect(sx + 5, sy + 4, 2, 2, 'K');
    pt.line(sx - 1, sy, sx - 1, sy + 2, 3, 'J'); pt.rect(sx - 2, sy + 3, 3, 1, 'T');   // the sleeve and its stripe, as `arm` draws them on a hanging arm
    return pt;
  }
  function ball(hx, hy) { const pt = new Part(); pt.rect(hx - 2, hy - 3, 4, 3, 'b'); pt.put(hx - 3, hy - 2, 'b'); pt.put(hx + 2, hy - 2, 'b'); pt.rect(hx - 1, hy - 2, 2, 1, 'l'); return pt; }

  // pose (all joints absolute except arm offsets): { L, head, C, farLeg, nearLeg: {k,a,f}, farArm, nearArm: {e,h} offsets from the shoulder, ball }
  // ⚠️ A FAR ARM THAT WOULD ONLY SHOW A SLIVER IS NOT DRAWN (owner, 2026-11-18: *"in some of the middle running frames the
  // midsection and rear arm all kind of get jumbled and messy"*). Through the middle of a stride the far arm barely clears
  // the chest: a pixel or two of dark skin at the front edge of the body, hard against the jersey and the near arm since
  // the black line between a near part and a far limb went. With `farArmMin` the frame is drawn with and without the far
  // arm, and it stays only if that many pixels of its skin show; the cycles ask for 6, so it appears at the top of its
  // forward swing and is behind the body the rest of the time.
  function draw(p) {
    if (p.farArmMin && !p.noFarArm) {
      const a = drawRaw(p), b = drawRaw(Object.assign({}, p, { noFarArm: true }));
      let n = 0; for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) if (a[y][x] === 'k' && b[y][x] !== 'k') n++;
      return n >= p.farArmMin ? a : b;
    }
    return drawRaw(p);
  }
  function drawRaw(p) {
    const g = []; for (let y = 0; y < N; y++) g.push(new Array(N).fill(null));
    const C = p.C || 0, L = p.L || 0, D = p.D || 0, hy = 21 + C, sb = bend(L, 13);
    const FS = [15 + sb, 13 + C + hinge(D, 13)], NS = [17 + sb, 13 + C + hinge(D, 13)];   // both shoulders on the centre line
    const armAbs = (S, A) => [S[0], S[1], S[0] + A.e[0], S[1] + A.e[1], S[0] + A.h[0], S[1] + A.h[1]];
    composite(g, leg(16, hy, p.farLeg, true), 0, []);
    if (!p.noFarArm) composite(g, arm(...armAbs(FS, p.farArm), true), 0, [0]);
    composite(g, torso(L, C, D), 1, [0]);
    const na = armAbs(NS, p.nearArm);
    // ⚠️ A NEAR ARM RAISED OVERHEAD GOES UP BEHIND THE HELMET, AND AN ARM BESIDE THE FACE IS SHADED (owner, 2026-11-19: *"there's
    // also a problem where the arm is covering the players face, the skin tones merge together"*). The face has no outline
    // (his ruling of 2026-11-18), so an arm drawn across it was skin on skin: in the overhead reaches, the leap and the
    // celebration the near arm hid the mask and ran into the face. Raised (the hand eight rows or more above the
    // shoulder), it is now drawn before the helmet, which keeps the face and the bar whole; and wherever a near arm's
    // skin still lies against the face, that edge of the arm is the skin's shadow tone (below). Sending the arm straight up
    // over the shell instead was tried and hid the eye. The front-on reaches' far hand was the same fault at eye level,
    // and is now under the chin, above the near hand (`POSE.reach`).
    const behind = !p.turn && !p.tuck && !p.tee && !p.carryAt && !p.ball && na[5] <= NS[1] - 8;
    if (behind) composite(g, arm(...na, false), 5, [0]);
    composite(g, helmet(L, p.head || 0, C + hinge(D, 8)), 2, [0], FACE_BARE);
    composite(g, leg(17, hy, p.nearLeg, false), 3, [0]);
    if (p.tuck) {                                                         // the ball tucked against the chest, under the forearm
      const bp = new Part(), bx = NS[0] + 1, by = 14 + C;
      ['.BBBB.', 'bblllb', '.DDDD.'].forEach((r, j) => { for (let i = 0; i < 6; i++) if (r[i] !== '.') bp.put(bx + i, by + j, r[i]); });
      composite(g, bp, 4, [0, 1, 3]);
    }
    if (p.farTuck) {                                                      // the ball under the FAR arm (`stiffarm`): at the belly, the far forearm under it and the far hand over its nose, all behind the near arm
      const bp = new Part(), bx = NS[0] + 1, by = 15 + C;
      ['.BBBB.', 'bblllb', '.DDDD.'].forEach((r, j) => { for (let i = 0; i < 6; i++) if (r[i] !== '.') bp.put(bx + i, by + j, r[i]); });
      composite(g, bp, 4, [0, 1, 3]);
      const fa = new Part(); fa.line(bx - 1, by + 3, bx + 3, by + 3, 1, 'k'); fa.rect(bx + 4, by + 2, 2, 2, 'k');
      composite(g, fa, 7, [0, 4]);
    }
    if (p.carryAt) {                                                      // the carried ball held out in the hands (`lunge`): the near hand closes over its back half
      const bp = new Part(), [bx, by] = p.carryAt;
      ['.BBBB.', 'bblllb', '.DDDD.'].forEach((r, j) => { for (let i = 0; i < 6; i++) if (r[i] !== '.') bp.put(bx + i, by + j, r[i]); });
      composite(g, bp, 4, [0, 1, 3]);
    }
    if (!behind) composite(g, p.tuck ? tuckArm(NS) : arm(...na, false), 5, p.tuck || p.tee || p.carryAt ? [0, 4] : [0]);
    // where the near arm lies against the bare face, the arm's edge beside it is in the skin's shadow tone
    const faceAt = (x, y) => { const d = g[y] && g[y][x]; return d && d[1] === 2 && (d[0] === 'K' || d[0] === 'k'); };
    const edge = [];
    for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
      const c = g[y][x]; if (!c || c[1] !== 5 || c[0] !== 'K') continue;
      if ([[1, 0], [-1, 0], [0, 1], [0, -1]].some(([a, b]) => faceAt(x + a, y + b))) edge.push([x, y]);
    }
    edge.forEach(([x, y]) => { g[y][x] = ['k', 5]; });
    if (p.ball) composite(g, ball(na[4], na[5]), 6, [0, 1, 2, 3, 5]);
    if (p.ballAt) composite(g, ball(p.ballAt[0], p.ballAt[1]), 6, [0, 1, 2, 3, 5]);
    if (p.tee) {                                                          // the held ball, stood on its point, the holder's finger on top
      const bp = new Part(), [bx, by] = p.tee;
      bp.rect(bx, by, 2, 1, 'B'); bp.rect(bx - 1, by + 1, 3, 1, 'b'); bp.rect(bx - 1, by + 2, 1, 2, 'b'); bp.rect(bx, by + 2, 1, 2, 'l');
      bp.rect(bx + 1, by + 2, 1, 2, 'D'); bp.rect(bx, by + 4, 2, 1, 'D');
      composite(g, bp, 4, [0, 1, 2, 3]);
    }
    let rows = g.map(r => r.map(c => c ? c[0] : '.'));
    if (p.turn) rows = laidDown(rows, p.lift || 0);
    return rows.map(r => r.join(''));
  }
  // dive and down: the upright pose turned a quarter clockwise (head to the right), centred on the anchor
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
    // the block: sunk a pixel lower, and BOTH hands on the man. The far arm lay exactly behind the near one, so it read as
    // a one-armed punch; it now reaches the same distance two rows higher, and the near arm is level and a whole arm long (8)
    // where the second frame's was 9 (the audit, 2026-11-18)
    block: [P_(2, 3, [-2, -6, 0], [2, 3, 0], [11, -3], [5, -1]), P_(3, 3, [-2, -7, 0], [2, 2, 0], [12, -3], [6, -1])],
    // ⚠️ AN ENGAGED MAN ON THE MOVE KEEPS HIS FEET GOING (owner, 2026-12-08: *"on the pass rush, i often see blockers and
    // rusher colliding and then just sliding backwards, their legs dont move at all"*). The block is two still frames, and a
    // pair locked up moves at a median 2 yd/s in a pass rush (a tenth over 4), so the blocker slid back and the rusher slid
    // after him on planted feet. The block's body and hands on short chop steps, the stagger kept: each foot plants ahead,
    // is driven back under him, lifts and steps up again, the two half a cycle apart. Played forward for a man driving into
    // his man; the page plays it backward for one giving ground, so the lifted foot steps back (`film_views.html` `blockStep`).
    blockStep: [P_(2, 3, [-2, -7, 0], [2, 5, 0], [11, -3], [5, -1]), P_(2, 3, [-2, -5, 3], [2, 3, 0], [11, -3], [6, -1]),
                P_(2, 3, [-2, -4, 0], [2, 2, 0], [12, -3], [5, -1]), P_(2, 3, [-2, -5, 0], [2, 3, 3], [11, -3], [6, -1])],
    throw: [P_(-1, 0, [-2, -4, 0], [2, 4, 0], [3, 3], [-5, -5], { ball: true }), P_(2, 0, [-2, -5, 1], [2, 4, 0], [-3, 4], [6, -4])],
    // ⚠️ REACH IS FOUR FRAMES: WHERE THE BALL IS, AND WHETHER HE IS MOVING (owner, 2026-11-18: *"what is reach used for?
    // reaching for a catch out in front?"*, then *"yes lets do all three"* heights). It was one frame, arms straight
    // overhead with the legs together, and the page shows it for every catch, drop, pass broken up, defender's miss and
    // shotgun snap: a chest-high ball was caught over his head, and a running man snapped to attention for it (the
    // *"weird slide right at the catch point"* of 2026-11-01). The page picks the frame from the ball's height at his
    // hands and his speed (`reachFrame` in film_views.html); a ball below the knee is still `stretch`.
    //   0  in front, set: feet planted, knees soft, the hands out at face height, one high and one low. Also the
    //      quarterback's shotgun snap
    //   1  in front, in stride: the same hands on running legs
    //   2  overhead, set: the old frame, for a ball above the helmet
    //   3  overhead, in stride: reaching up and ahead on running legs
    reach: [
      { L: 1, C: 1, farLeg: { k: [15, 25], a: [13, 28], f: 'flat' }, nearLeg: { k: [19, 25], a: [19, 28], f: 'flat' },
        farArm: { e: [3, 0], h: [7, -3] }, nearArm: { e: [3, 1], h: [7, -1] } },
      { L: 2, C: 0, farLeg: { k: [15, 23], a: [11, 23], f: 'kick' }, nearLeg: { k: [20, 24], a: [21, 28], f: 'toeup' },
        farArm: { e: [3, 0], h: [7, -3] }, nearArm: { e: [3, 1], h: [7, -1] } },
      P_(0, -1, [-1, -1, 1], [1, 1, 1], [0, -10], [2, -10]),
      { L: 2, C: 0, farLeg: { k: [15, 23], a: [11, 23], f: 'kick' }, nearLeg: { k: [20, 24], a: [21, 28], f: 'toeup' },
        farArm: { e: [1, -4], h: [3, -9] }, nearArm: { e: [3, -3], h: [6, -8] } },
    ],
    celebrate: [P_(0, 0, [-2, -3, 0], [2, 3, 0], [-4, -9], [4, -9]), P_(0, -2, [-1, -1, 2], [1, 1, 2], [-4, -10], [4, -10])],
    kneel: [{ L: 1, C: 5, farLeg: { k: [13, 29], a: [9, 29], f: 'kick' }, nearLeg: { k: [21, 24], a: [21, 28], f: 'flat' },
      farArm: { e: [1, 3], h: [3, 5] }, nearArm: { e: [1, 3], h: [3, 4] } }],
    // ⚠️ DIVE AND DOWN ARE POSES, NOT THE STANDING MAN TURNED FLAT (owner, 2026-11-18, on an audit of every row). Both
    // were the upright figure a quarter turn over: a rigid plank, the dive floating level 4 px up, and the page uses
    // `dive` for a diving tackle, a missed dive, a dive for the ball or the line, a tackled man on his way down and a
    // tackler hanging on. They are still drawn upright and laid down by `laidDown` (so upright FORWARD becomes DOWN on
    // the sheet and upright UP becomes his head's end), but as their own poses, joints absolute:
    //   dive: head-first. The spine's lean puts the head and arms low and the hips higher; both arms reach forward of
    //         the face, down toward the turf or a man's legs; the legs trail up behind. 2 px clear of the ground.
    //   down: on his front (the owner chose this over lying on his back with a knee up: it follows the head-first fall
    //         and leads into `kneel`). The near arm lies on the turf under his head, the far hand reaches past the
    //         helmet, the far leg is straight with the toes down, and the near heel is kicked up.
    dive: [{ L: 3, C: 0, turn: true, lift: 2, farLeg: { k: [14, 25], a: [11, 27], f: 'heelup' }, nearLeg: { k: [16, 25], a: [14, 28], f: 'heelup' },
      farArm: { e: [3, -3], h: [6, -7] }, nearArm: { e: [3, -2], h: [7, -6] } }],
    down: [{ L: 0, C: 0, turn: true, lift: 0, farLeg: { k: [15, 25], a: [14, 28], f: 'flat' }, nearLeg: { k: [17, 25], a: [12, 25], f: 'kick' },
      farArm: { e: [1, -5], h: [3, -10] }, nearArm: { e: [3, 1], h: [3, -5] } }],
    // ⚠️ THE CARRIER'S MOVES HOLD THE BALL (owner, 2026-11-18, from the audit of every row). `stiffarm`, `juke` and `hurdle`
    // swung both arms free and the page pasted its ball on the chest, where no arm held it. Each now draws the ball in
    // (`tuck`: under the near arm, as the carry rows; `farTuck`: under the far arm), and the page draws none over them.
    //   stiffarm: the near arm is the stiff arm, level at the shoulder, so the ball goes under the FAR arm at the belly.
    //             The arm is 6 px out, then 8: 8 is a whole arm here. It was 9 and 10 (*"the second stiff arm frame has
    //             the arm looking unnaturally long"*), and the second frame also stepped a pixel at the elbow.
    //   juke:     the near arm tucks the ball; the far arm swings out behind on the plant and forward on the cut.
    stiffarm: [P_(1, 0, [-1, -5, 2], [1, 5, 0], [2, 3], [4, -1], { farTuck: true }), P_(2, 0, [0, -2, 1], [0, 4, 0], [2, 3], [6, -1], { farTuck: true })],
    juke: [P_(-1, 1, [-4, -5, 0], [3, 5, 0], [-3, 3], [0, 0], { tuck: true }), P_(2, 2, [-1, -6, 2], [1, 3, 0], [4, 4], [0, 0], { tuck: true })],
    // ⚠️ THE SPIN TURNS, AND `views.py` WRITES ITS ROW (owner, 2026-11-18, from the audit: four profile frames with the arms
    // opening and closing, and nothing turned). The sheet's `spin` is side, back, other side, front: these two profile
    // frames (the plant, and the step through, which `views.py` mirrors to face the other way) with a back view and a
    // front view from `views.py` between them, the ball tucked in all four. So `frames('spin')` is only the two profile
    // halves, and `rig_rows.py` refuses to write the row: run `views.py`.
    spin: [
      { L: 0, C: 1, tuck: true, farLeg: { k: [13, 25], a: [12, 28], f: 'flat' }, nearLeg: { k: [20, 25], a: [20, 28], f: 'flat' },
        farArm: { e: [-3, 2], h: [-6, 3] }, nearArm: { e: [0, 4], h: [4, 2] } },
      { L: 1, C: 1, tuck: true, farLeg: { k: [18, 25], a: [18, 28], f: 'flat' }, nearLeg: { k: [15, 25], a: [13, 27], f: 'heelup' },
        farArm: { e: [-3, 2], h: [-6, 3] }, nearArm: { e: [0, 4], h: [4, 2] } },
    ],
    // hurdle: the ball tucked under the near arm throughout. ⚠️ IN THE AIR THE LEGS ARE FULL LENGTH AND BENT LIKE LEGS (owner,
    // 2026-11-18: *"the second hurdle frame makes the player look short"*, then of the first redraw *"definitely better but
    // the legs still look a bit unnatural"*). The page-style pose put both feet 4-5 px up and 6 px out from hips they hang
    // 8 px below, so each leg was about 6 px long: stubs under a full-size body. The first redraw had them full length but
    // as the splits: the lead leg a flat bar from the hip and the trail leg folded up on itself. The owner chose the tucked
    // hurdle over a bounding stride: the lead knee high with the shin hanging under it and the foot forward, the trail
    // thigh back and down with its shin level behind, and the far arm back against the lead leg.
    hurdle: [P_(1, 2, [-1, -3, 0], [1, 3, 0], [2, 2], [0, 0], { tuck: true }),
      { L: 2, C: 0, tuck: true, farLeg: { k: [12, 24], a: [8, 25], f: 'kick' }, nearLeg: { k: [21, 20], a: [23, 24], f: 'toeup' },
        farArm: { e: [-2, 2], h: [-5, 2] }, nearArm: { e: [0, 4], h: [4, 2] } },
      P_(1, 1, [-1, -2, 0], [1, 3, 0], [2, 4], [0, 0], { tuck: true })],
    leap: [P_(0, 0, [-1, -1, 2], [1, 1, 3], [0, -10], [2, -10]), P_(0, 0, [0, 0, 4], [0, 1, 4], [1, -11], [2, -11])],
    // ⚠️ STRETCH IS THE LOW BALL; THE LUNGE WITH THE BALL IS ITS OWN ROW (owner, 2026-11-18: *"the arm in the below the knee
    // stretch looks a bit odd, I think because of the 1 pixel offset around the elbow"*, then *"B for the low ball, and a
    // new one for stretching with the ball"*). One frame served both a catch below the knee and a carrier lunging for the
    // line. Its arm asked for a slope so shallow that it came out level with one step at the elbow, it ran off the cell's
    // right edge (the hand lost a pixel and its outline), and the far arm showed as stray pixels by the body.
    //   stretch: both arms on a true diagonal, forward and down, the hands at about knee height where that ball is.
    //   lunge:   the same sunk, leaning body with the arms straight and level and the ball held out on the hands, its
    //            nose past them (`carryAt`). The page plays it for the engine's 'stretch' move and draws no ball of
    //            its own over it.
    stretch: [{ L: 4, C: 4, farLeg: { k: [12, 27], a: [9, 28], f: 'flat' }, nearLeg: { k: [20, 27], a: [20, 28], f: 'flat' },
      farArm: { e: [4, 3], h: [7, 6] }, nearArm: { e: [3, 3], h: [6, 6] } }],
    lunge: [{ L: 4, C: 4, farLeg: { k: [12, 27], a: [9, 28], f: 'flat' }, nearLeg: { k: [20, 27], a: [20, 28], f: 'flat' },
      farArm: { e: [3, 1], h: [5, 1] }, nearArm: { e: [2, 0], h: [5, 0] }, carryAt: [25, 15] }],
    // the pump fake is the release (`throw` frame 1) with the ball still in his hand: out ahead of the facemask, where the
    // old pose held it across the front of the helmet and hid the face (the audit, 2026-11-18)
    pumpfake: [P_(2, 0, [-2, -5, 1], [2, 4, 0], [-3, 4], [6, -4], { ball: true })],
    // the swipe's arm reached seven columns ahead of him, a pixel more than a level arm; five (owner, 2026-11-19: *"the mid
    // reaching one also looks strange"*)
    swipe: [P_(2, 1, [-2, -5, 0], [2, 3, 0], [3, 3], [5, 4])],
    // ── the celebrations, by personality (owner, 2026-11-25, the arcade plan: stoic, performative, fiery) ──
    // the stoic hands the ball to the official: held out in front at the chest, then offered a little farther
    handBall: [
      { L: 0, C: 0, farLeg: { k: [15, 25], a: [14, 28], f: 'flat' }, nearLeg: { k: [18, 25], a: [19, 28], f: 'flat' },
        farArm: { e: [-1, 4], h: [-1, 7] }, nearArm: { e: [2, 3], h: [5, 3] }, ball: true },
      { L: 1, C: 0, farLeg: { k: [15, 25], a: [14, 28], f: 'flat' }, nearLeg: { k: [18, 25], a: [19, 28], f: 'flat' },
        farArm: { e: [-1, 4], h: [-1, 7] }, nearArm: { e: [3, 2], h: [7, 2] }, ball: true },
    ],
    // the spike: the ball up over his head, then slammed down in front of him (the page bounces it off the turf)
    spike: [
      { L: -1, C: 0, farLeg: { k: [14, 25], a: [12, 28], f: 'flat' }, nearLeg: { k: [19, 25], a: [21, 28], f: 'flat' },
        farArm: { e: [-3, 1], h: [-6, 0] }, nearArm: { e: [1, -5], h: [2, -10] }, ball: true },
      { L: 3, C: 2, farLeg: { k: [13, 25], a: [11, 28], f: 'heelup' }, nearLeg: { k: [20, 25], a: [21, 28], f: 'flat' },
        farArm: { e: [-3, 2], h: [-6, 1] }, nearArm: { e: [3, 4], h: [5, 8] } },
    ],
    // the first-down point: the arm cocked up by the helmet, then thrown out level toward the end zone he attacks
    pointFwd: [
      { L: 0, C: 0, farLeg: { k: [15, 25], a: [14, 28], f: 'flat' }, nearLeg: { k: [19, 25], a: [20, 28], f: 'flat' },
        farArm: { e: [-1, 4], h: [-1, 7] }, nearArm: { e: [2, -3], h: [1, -7] } },
      { L: 1, C: 0, farLeg: { k: [14, 25], a: [13, 28], f: 'flat' }, nearLeg: { k: [20, 25], a: [21, 28], f: 'flat' },
        farArm: { e: [-2, 3], h: [-3, 6] }, nearArm: { e: [4, -1], h: [8, -1] } },
    ],
    // the flex: chest out, both arms curled up at the shoulder, one in front of him and one behind; the second frame
    // squeezes, sunk a pixel with the fists a pixel higher
    flex: [
      { L: -1, C: 0, farLeg: { k: [14, 25], a: [12, 28], f: 'flat' }, nearLeg: { k: [19, 25], a: [21, 28], f: 'flat' },
        farArm: { e: [-5, 0], h: [-6, -5] }, nearArm: { e: [5, 0], h: [6, -5] } },
      { L: -1, C: 1, farLeg: { k: [14, 25], a: [12, 28], f: 'flat' }, nearLeg: { k: [19, 25], a: [21, 28], f: 'flat' },
        farArm: { e: [-5, -1], h: [-6, -6] }, nearArm: { e: [5, -1], h: [6, -6] } },
    ],
    // the high-step into the end zone: upright and leaning back, the knees driven up to the waist in turn, the ball held
    // up in the near hand
    highStep: [
      { L: -1, C: 0, farLeg: { k: [16, 25], a: [15, 28], f: 'flat' }, nearLeg: { k: [21, 19], a: [22, 24], f: 'hang' },
        farArm: { e: [-3, 2], h: [-5, 0] }, nearArm: { e: [2, -4], h: [3, -9] }, ball: true },
      { L: -1, C: 1, farLeg: { k: [16, 25], a: [15, 28], f: 'flat' }, nearLeg: { k: [19, 24], a: [19, 28], f: 'toeup' },
        farArm: { e: [-3, 3], h: [-5, 2] }, nearArm: { e: [2, -4], h: [3, -9] }, ball: true },
      { L: -1, C: 0, farLeg: { k: [20, 19], a: [21, 24], f: 'hang' }, nearLeg: { k: [17, 25], a: [17, 28], f: 'flat' },
        farArm: { e: [-3, 0], h: [-4, -3] }, nearArm: { e: [2, -4], h: [3, -9] }, ball: true },
      { L: -1, C: 1, farLeg: { k: [18, 24], a: [18, 28], f: 'toeup' }, nearLeg: { k: [17, 25], a: [17, 28], f: 'flat' },
        farArm: { e: [-3, 3], h: [-5, 2] }, nearArm: { e: [2, -4], h: [3, -9] }, ball: true },
    ],
  };
  // ── the kicking game ──
  // ⚠️ A FOOT ON ITS TOES ('heelup') HANGS THREE ROWS UNDER ITS ANKLE, SO THE ANKLE GOES ON ROW 27, NOT 28: at 28 the toes are on
  // row 31, a pixel under the ground, and the cell cuts their outline off. The follow-throughs below and `TAKE_KNEE`'s
  // first frame had it (the audit, 2026-11-18).
  // field goal (kick): the plant beside the ball with the leg cocked behind, the strike through it, the follow-through
  // high and leaning back on the toes of the plant foot; arms out for balance throughout
  const KICK = [
    { L: 1, C: 0, farLeg: { k: [18, 25], a: [18, 28], f: 'flat' }, nearLeg: { k: [15, 25], a: [11, 25], f: 'kick' },
      farArm: { e: [3, 1], h: [6, -1] }, nearArm: { e: [-3, 2], h: [-6, 2] } },
    { L: 0, C: 0, farLeg: { k: [18, 25], a: [18, 28], f: 'flat' }, nearLeg: { k: [19, 25], a: [22, 27], f: 'point' },
      farArm: { e: [3, 0], h: [6, -2] }, nearArm: { e: [-3, 1], h: [-6, 0] } },
    { L: -1, C: 0, farLeg: { k: [17, 25], a: [17, 27], f: 'heelup' }, nearLeg: { k: [21, 20], a: [24, 17], f: 'pointUp' },
      farArm: { e: [3, -1], h: [5, -4] }, nearArm: { e: [-3, 1], h: [-6, -1] } },
  ];
  // punt: the ball held out at the waist in both hands, the drop and strike (the ball on the foot), the leg straight
  // and above the waist on the follow-through
  const PUNT = [
    { L: 1, C: 0, farLeg: { k: [16, 25], a: [15, 28], f: 'flat' }, nearLeg: { k: [19, 25], a: [20, 28], f: 'flat' },
      farArm: { e: [2, 3], h: [5, 4] }, nearArm: { e: [2, 3], h: [5, 4] }, ball: true },
    { L: 0, C: 0, farLeg: { k: [17, 25], a: [17, 28], f: 'flat' }, nearLeg: { k: [20, 23], a: [23, 23], f: 'pointUp' },
      farArm: { e: [3, 0], h: [6, -1] }, nearArm: { e: [-2, 2], h: [-5, 2] }, ballAt: [24, 21] },
    { L: -1, C: 0, farLeg: { k: [17, 25], a: [17, 27], f: 'heelup' }, nearLeg: { k: [21, 18], a: [24, 13], f: 'pointUp' },
      farArm: { e: [3, -1], h: [5, -4] }, nearArm: { e: [-3, 1], h: [-6, -1] } },
  ];
  // the holder, down on his back knee seven yards deep: hands out for the snap, then the ball stood on the turf with a
  // finger on top
  const HOLD = [
    { L: 1, C: 5, farLeg: { k: [13, 29], a: [9, 29], f: 'kick' }, nearLeg: { k: [21, 24], a: [21, 28], f: 'flat' },
      farArm: { e: [3, 2], h: [6, 2] }, nearArm: { e: [3, 2], h: [6, 3] } },
    { L: 2, C: 5, farLeg: { k: [13, 29], a: [9, 29], f: 'kick' }, nearLeg: { k: [21, 24], a: [21, 28], f: 'flat' },
      farArm: { e: [2, 4], h: [4, 6] }, nearArm: { e: [3, 3], h: [6, 6] }, tee: [24, 26] },
  ];
  // ── set before the snap ──
  // a receiver's two-point stance: inside foot forward and flat, back foot on its toes, knees bent, chest out over the
  // front knee, arms cocked like a sprinter's (the near arm back, the far arm forward). Frame 1 sinks a pixel.
  const SET = [0, 1].map(v => ({ L: 3, C: 2 + v,
    farLeg: { k: [14, 25], a: [11, 27], f: 'heelup' }, nearLeg: { k: [21, 25 + v], a: [21, 28], f: 'flat' },
    farArm: { e: [2, 3], h: [5, 1] }, nearArm: { e: [-2, 3], h: [-2, 6] } }));
  // a defender's ready stance, drawn row by row: feet square, a soft bend in the knees, the back flat and tipped forward
  // from the hips with a rounded seat, the head up, and arms of normal length (8 px) with the hands resting just above
  // the knees. Frame 1 rocks the body a pixel lower; the feet stay put
  function ready(v) {
    const g = []; for (let y = 0; y < N; y++) g.push(new Array(N).fill(null));
    const C = v;
    const L = (h, k, a, dark) => leg(h[0], h[1] + C, { k: [k[0], k[1] + C], a, f: 'flat' }, dark);
    composite(g, L([14, 20], [16, 24], [14, 28], true), 0, []);
    // arms hang nearly straight with the elbow a pixel behind the line (never ahead of it, which reads as hyperextended)
    const fa = new Part(); fa.line(18, 15 + C, 17, 18 + C, 2, 'k'); fa.line(17, 19 + C, 18, 21 + C, 2, 'k');
    composite(g, fa, 0, [0]);
    const t = new Part(), R = (y, x0, x1, f) => t.rect(x0, y + C, x1 - x0 + 1, 1, f);
    R(13, 18, 20, 'J');                                                     // the pad crown
    R(14, 16, 21, 'J'); R(15, 15, 21, 'J'); R(16, 14, 20, 'J'); R(17, 13, 19, 'J');
    // the seat: in line with the back, not pushed out behind it
    R(18, 12, 12, 'P'); R(18, 13, 13, 'T'); R(18, 14, 18, 'J');
    R(19, 12, 13, 'P'); R(19, 14, 14, 'T'); R(19, 15, 16, 'j');
    R(20, 12, 15, 'P'); R(21, 13, 15, 'P'); R(21, 13, 13, 'p');
    R(17, 17, 19, 'j'); R(18, 17, 18, 'j');                                 // the belly in shadow
    composite(g, t, 1, [0]);
    composite(g, helmet(0, 5, 4 + C), 2, [0], FACE_BARE);                              // up and forward of the pads, eyes downfield
    composite(g, L([14, 20], [18, 24], [17, 28], false), 3, [0]);
    const na = new Part();
    na.line(19, 15 + C, 18, 18 + C, 2, 'K'); na.line(18, 19 + C, 19, 21 + C, 2, 'K');
    na.rect(19, 22 + C, 2, 1, 'K');                                         // the hand, resting on the front of the thigh above the knee
    na.line(19, 15 + C, 19, 16 + C, 3, 'J'); na.rect(18, 17 + C, 3, 1, 'T');   // the sleeve and its stripe
    composite(g, na, 4, [0, 3]);
    return g.map(r => r.map(c => c ? c[0] : '.').join(''));
  }

  // ⚠️ THE BACKPEDAL IS THE READY STANCE ON THE MOVE (owner, 2026-11-19). The sheet had no row for a defender giving ground
  // with his eyes on the play: he jogged facing the way he was looking, feet stepping forward while he slid backward. A
  // first version stood upright on the jog's legs run in reverse; he ruled *"backpedal should probably be more of a crouch
  // position, like the ready position"*, and of this one, *"I think so, i'll have to see it fully in action, but lets
  // keep it for now"*. So: the READY stance's body (hips sunk, the back flat and tipped forward, the helmet up), on short
  // steps that reach BACK and touch down on the toes, the hands off the thighs and carried in front. Sharing the stance's
  // body, he does not change shape going from set into it. The page shows it for a man moving against his facing
  // (`film_views.html`, `rev`). NOT YET SEEN IN A FILM: the step length and the speed are first guesses.
  const BP_LEG = [
    { k: [18, 24], a: [17, 28], f: 'flat' },    // under him
    { k: [18, 24], a: [18, 28], f: 'toeup' },   // he rolls back off it, the toe coming up
    { k: [18, 23], a: [17, 26], f: 'hang' },    // lifts
    { k: [16, 23], a: [14, 26], f: 'hang' },    // reaches back
    { k: [15, 24], a: [12, 27], f: 'heelup' },  // touches down on its toes
    { k: [15, 24], a: [13, 28], f: 'flat' },    // lands
    { k: [16, 24], a: [14, 28], f: 'flat' },    // the body comes back over it
    { k: [17, 24], a: [16, 28], f: 'flat' },    // and is under him again
  ];
  const BP_BOB = [1, 1, 0, 0, 1, 1, 0, 0];
  function backpedal(i) {
    const g = []; for (let y = 0; y < N; y++) g.push(new Array(N).fill(null));
    const C = BP_BOB[i], far = (i + 4) % 8, sw = [0, 0, 1, 1, 0, 0, -1, -1][i];
    const L = (q, dark) => leg(14, 20 + C, { k: [q.k[0], q.k[1] + (q.f === 'flat' || q.f === 'toeup' ? C : 0)], a: q.a, f: q.f }, dark);
    composite(g, L(BP_LEG[far], true), 0, []);
    const fa = new Part(); fa.line(18, 15 + C, 17, 17 + C, 2, 'k'); fa.line(17, 18 + C, 20, 18 + C, 2, 'k');
    composite(g, fa, 0, [0]);
    const t = new Part(), R = (y, x0, x1, f) => t.rect(x0, y + C, x1 - x0 + 1, 1, f);
    R(13, 18, 20, 'J');
    R(14, 16, 21, 'J'); R(15, 15, 21, 'J'); R(16, 14, 20, 'J'); R(17, 13, 19, 'J');
    R(18, 12, 12, 'P'); R(18, 13, 13, 'T'); R(18, 14, 18, 'J');
    R(19, 12, 13, 'P'); R(19, 14, 14, 'T'); R(19, 15, 16, 'j');
    R(20, 12, 15, 'P'); R(21, 13, 15, 'P'); R(21, 13, 13, 'p');
    R(17, 17, 19, 'j'); R(18, 17, 18, 'j');
    composite(g, t, 1, [0]);
    composite(g, helmet(0, 5, 4 + C), 2, [0], FACE_BARE);
    composite(g, L(BP_LEG[i], false), 3, [0]);
    const na = new Part();
    na.line(19, 15 + C, 18, 17 + C, 2, 'K'); na.line(18, 18 + C, 21, 18 + C + sw, 2, 'K');   // the elbow back, the forearm out in front
    na.line(19, 15 + C, 19, 16 + C, 3, 'J'); na.rect(18, 17 + C, 3, 1, 'T');
    composite(g, na, 4, [0, 3]);
    return g.map(r => r.map(c => c ? c[0] : '.').join(''));
  }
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
    return { L: q.L, C, turn: q.turn, lift: q.lift, ball: q.ball, tuck: q.tuck, farTuck: q.farTuck, farLeg: legOf(q.back), nearLeg: legOf(q.front), farArm: armOf(q.armB, false), nearArm: armOf(q.armF, true) };
  }

  // ── the cycles: one leg's phase table, the far leg half a cycle behind; each arm swings against its own leg ──
  // ⚠️ THE SPRINT LEANS; ITS ARMS SWING STRAIGHT (owner, 2026-11-18). The audit had it nearly upright (lean 2), so it leans 3.
  // A bent-elbow pump was tried with it the same day and taken back: at 2 px wide an arm bent in front of the body is not
  // a stroke but a lump of skin on the jersey (*"the midsection and rear arm all kind of get jumbled and messy"*). The
  // arms are the straight swing they were, one clean stroke a frame. `runCarry` shares the legs and the far arm.
  const RUN = {
    L: 3, head: 0, fps: 18,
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
      // ⚠️ THE RUN'S AND THE JOG'S ARMS KEEP THEIR LENGTH (owner, 2026-11-19). They are longer than the standing arm, as the
      // walk's were before it was shortened, and the same cut was mocked up for both: *"no, keep the arm length, the
      // shorter ones are a bit stubby"*. Do not shorten them to match.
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
      // ⚠️ THE WALK'S ARMS ARE THE LENGTH OF THE STANDING ARM (owner, 2026-11-19: *"there's a couple where the arms look too
      // long. I think its the walking motion, the rear arm is reaching down to the shins which looks weird"*). The hand hung
      // eight rows below the shoulder, the standing man's six, so swung back it reached the knee.
      { e: [-2, 3], h: [-3, 6] }, { e: [-1, 3], h: [-2, 6] }, { e: [0, 3], h: [0, 6] }, { e: [1, 3], h: [1, 6] },
      { e: [1, 3], h: [3, 5] }, { e: [1, 3], h: [2, 6] }, { e: [0, 3], h: [0, 6] }, { e: [-1, 3], h: [-2, 6] },
    ],
  };
  const CYCLES = { run: RUN, jog: JOG, walk: WALK };
  // carrying: the same legs and far arm; the near arm cradles the ball, the elbow in at the ribs, the hand over the nose
  const TUCK = { e: [0, 4], h: [4, 2] };
  function cycleFrame(cy, i, carry) {
    const n = cy.leg.length, far = (i + n / 2) % n;
    return draw({ L: cy.L, head: cy.head, C: cy.bob[i], farArmMin: 6, nearLeg: cy.leg[i], farLeg: cy.leg[far],
      nearArm: carry ? TUCK : cy.arm[far], farArm: cy.arm[i], tuck: carry });
  }

  // ── the three-point stance: the sunk torso (shoulders an arm's length off the turf, a flat back level with the hips,
  // knees deeply bent, feet staggered on their toes), the helmet forward of the pads, and a thin forearm from under the
  // pad to a small fist on the turf
  function stance(v) {
    const g = []; for (let y = 0; y < N; y++) g.push(new Array(N).fill(null));
    const C = v ? 1 : 0;                                                    // frame 1 settles a pixel; feet and hand stay put
    const legP = (hip, knee, ank, dark) => leg(hip[0], hip[1] + C, { k: [knee[0], knee[1] + C], a: ank, f: 'heelup' }, dark);
    composite(g, legP([11, 22], [12, 25], [8, 27], true), 0, []);         // the back foot, staggered
    const fa = new Part(); fa.line(17, 21 + C, 16, 24 + C, 2, 'k'); fa.line(16, 25 + C, 13, 25 + C, 1, 'k');   // far forearm across the thigh
    composite(g, fa, 0, [0]);
    // the torso lies flat: seat at the back, a vertical belt, the jersey running forward under the pads
    const t = new Part();
    [[19, 10, 12], [20, 9, 12], [21, 9, 12], [22, 9, 12], [23, 10, 12]].forEach(([y, x0, x1]) => t.rect(x0, y + C, x1 - x0 + 1, 1, 'P'));
    t.put(9, 22 + C, 'p'); t.rect(10, 23 + C, 3, 1, 'p');
    t.rect(13, 19 + C, 1, 5, 'T');
    [[19, 14, 18], [20, 14, 20], [21, 14, 21], [22, 14, 21], [23, 14, 20]].forEach(([y, x0, x1]) => t.rect(x0, y + C, x1 - x0 + 1, 1, 'J'));
    t.rect(14, 23 + C, 6, 1, 'j');                                          // the belly in shadow
    t.rect(16, 18 + C, 4, 1, 'J'); t.rect(15, 19 + C, 6, 1, 'J');           // the pad crown, facing up
    composite(g, t, 1, [0]);
    composite(g, helmet(0, 6, 10 + C), 2, [0], FACE_BARE);                             // set into the front of the pads, eyes downfield
    composite(g, legP([12, 22], [15, 25], [13, 27], false), 3, [0]);
    // the down arm: a sleeve tucked under the pad with its cuff, a 2-px forearm (lit front, shaded back), a 2-px fist on the turf
    const h = new Part();
    h.rect(21, 22 + C, 2, 1, 'J'); h.rect(21, 23 + C, 2, 1, 'T');
    // the forearm angles forward to the fist (it was a vertical post straight down from the pad: the audit, 2026-11-18)
    for (let y = 24 + C; y <= 28; y++) { const x = [21, 22, 22, 23, 24][y - 24 - C] || 24; h.put(x, y, 'k'); h.put(x + 1, y, 'K'); }
    h.rect(24, 29, 2, 2, 'K'); h.put(24, 30, 'k');
    composite(g, h, 4, [0, 1, 3]);
    return g.map(r => r.map(c => c ? c[0] : '.').join(''));
  }

  // ── the slide (owner, 2026-10-28: *"we need to make a sliding animation for when a qb or any player goes down
  // voluntarily. right now it uses the diving frame and it just looks like they fall over"*): feet first, giving himself
  // up. Frame 0 drops onto the hip, the lead leg reaching out low and the trail leg folding under; frame 1 slides seated
  // on the turf, the lead leg out flat with the toe up, the trail knee up, leaning back with a hand down behind him and
  // the ball tucked to his chest. Joints absolute (the hip sits at 21 + C), as `kneel` and the kicks are.
  const SLIDE = [
    { L: -2, C: 4, tuck: true, farLeg: { k: [15, 28], a: [11, 29], f: 'kick' }, nearLeg: { k: [21, 27], a: [25, 28], f: 'toeup' },
      farArm: { e: [-3, 3], h: [-6, 6] }, nearArm: { e: [1, 3], h: [3, 4] } },
    { L: -4, C: 7, tuck: true, farLeg: { k: [20, 25], a: [22, 28], f: 'flat' }, nearLeg: { k: [22, 28], a: [27, 28], f: 'toeup' },
      farArm: { e: [-2, 4], h: [-4, 8] }, nearArm: { e: [1, 3], h: [3, 4] } },
  ];
  // ── taking a knee (owner, 2026-11-02: *"the kneel should be its own sprite. right now the QB just falls over"*): the
  // quarterback in the victory formation, the ball tucked to his chest in both arms. Frame 0 sinks, the back knee
  // bending toward the turf; frame 1 is down on the back knee, the front shin upright, the ball kept. Joints absolute
  // (the hip sits at 21 + C), as `kneel` and `hold` are.
  const TAKE_KNEE = [
    { L: 1, C: 3, tuck: true, farLeg: { k: [14, 27], a: [10, 27], f: 'heelup' }, nearLeg: { k: [20, 23], a: [20, 28], f: 'flat' },
      farArm: { e: [1, 3], h: [4, 3] }, nearArm: { e: [1, 3], h: [3, 4] } },
    { L: 1, C: 5, tuck: true, farLeg: { k: [13, 29], a: [9, 29], f: 'kick' }, nearLeg: { k: [21, 24], a: [21, 28], f: 'flat' },
      farArm: { e: [1, 3], h: [4, 3] }, nearArm: { e: [1, 3], h: [3, 4] } },
  ];
  // the sheet's rows, in the page's order; the new rows go last so no existing row moves
  const ROWS = ['stand', 'run', 'walk', 'block', 'throw', 'reach', 'celebrate', 'kneel', 'dive', 'down',
    'stiffarm', 'juke', 'spin', 'hurdle', 'leap', 'stretch', 'pumpfake', 'swipe', 'jog', 'runCarry', 'jogCarry', 'stance', 'kick', 'punt', 'hold', 'set', 'ready', 'backpedal', 'blockStep'];
  // ⚠️ NO BLACK PIXEL IS LEFT INSIDE THE JERSEY (owner, 2026-11-18: *"the road whites have random black pixels on the chest
  // and arms"*). Every part throws its outline into the empty cells round it, so where two parts meet at a corner (the
  // top of a forearm leaving the chest, the step under the pads, the ball against the body, the lineman's arm against
  // his side) their outlines sit two deep. The page shades only the outline pixels that touch the grass (`shadeEdges`);
  // the one behind stayed the outline's near-black. On a dark jersey that is a crease. On a road white it is a black
  // dot, the more so since the edge beside it now stays white. So an outline pixel that touches no empty cell and does
  // touch the jersey becomes the jersey's shadow tone: a crease in every kit, grey on white. A pixel that also touches
  // the helmet or the mask is left alone (the line under the helmet stays), and so is one that touches only a sock
  // band. The eye touches no jersey.
  // It runs until nothing changes, because three outlines can meet (chest, forearm and the crease between them) and the
  // innermost pixel touches the jersey only once the others have turned. From the second pass on a pixel beside the ball
  // or the pants is left: those are the ball's own outline and the line at the belt, and the pass would creep along them.
  function creases(rows) {
    const N4 = [[1, 0], [-1, 0], [0, 1], [0, -1]], jersey = c => c === 'J' || c === 'j';
    let g = rows.map(r => r.split(''));
    for (let pass = 0; pass < 4; pass++) {
      const at = (x, y) => (g[y] && g[y][x]) || '.', out = g.map(r => r.slice()); let changed = 0;
      for (let y = 0; y < g.length; y++) for (let x = 0; x < g[y].length; x++) {
        if (g[y][x] !== '#') continue;
        const nb = N4.map(([a, b]) => at(x + a, y + b));
        if (nb.includes('.') || nb.some(c => 'HhemnY'.includes(c))) continue;
        if (pass && nb.some(c => 'BDblPpQ'.includes(c))) continue;
        // trim counts when it is the jersey's own (the belt, the collar, a sleeve's stripe), which touches the jersey; a sock band does not
        const trim = !pass && N4.some(([a, b]) => at(x + a, y + b) === 'T' && N4.some(([p, q]) => jersey(at(x + a + p, y + b + q))));
        if (nb.some(jersey) || trim) { out[y][x] = 'j'; changed++; }
      }
      g = out; if (!changed) break;
    }
    // ⚠️ BESIDE AN ARM THE CREASE IS THE ARM'S SHADOW TONE, NOT THE JERSEY'S (owner, 2026-11-19). On the front and back views
    // the jersey's shadow between arm and body read, on a road white, as more jersey (*"it just makes the player look wider
    // in the midsection"*); he chose the skin's shadow there (*"the arms are a better size"*) and asked for the profiles to
    // match: *"can we review the profile sprites and make sure skin tones get this same treatment?"* So a pixel turned
    // above that touches skin, or is joined to one that does, is `k`: the shaded side of the arm.
    const turned = new Set(), key = (x, y) => x + ',' + y;
    for (let y = 0; y < g.length; y++) for (let x = 0; x < g[y].length; x++) if (g[y][x] !== rows[y][x]) turned.add(key(x, y));
    const skinAt = (x, y) => g[y] && (g[y][x] === 'K' || g[y][x] === 'k') && !turned.has(key(x, y));
    const arm = new Set(), todo = [];
    turned.forEach(p => { const [x, y] = p.split(',').map(Number); if (N4.some(([a, b]) => skinAt(x + a, y + b))) { arm.add(p); todo.push([x, y]); } });
    while (todo.length) { const [x, y] = todo.pop(); N4.forEach(([a, b]) => { const q = key(x + a, y + b); if (turned.has(q) && !arm.has(q)) { arm.add(q); todo.push([x + a, y + b]); } }); }
    arm.forEach(p => { const [x, y] = p.split(',').map(Number); g[y][x] = 'k'; });
    // And an outline pixel shut in beside skin with no jersey near it (a hand against the pants or the belt, one arm
    // against the other) is the arm's shadow too: on white pants it was the same black dot. Beside the ball, the helmet or
    // the mask it stays, as their edge; the eye is beside the helmet.
    const h = g.map(r => r.slice()), hat = (x, y) => (h[y] && h[y][x]) || '.';
    for (let y = 0; y < h.length; y++) for (let x = 0; x < h[y].length; x++) {
      if (h[y][x] !== '#') continue;
      const nb = N4.map(([a, b]) => hat(x + a, y + b));
      if (nb.includes('.') || nb.some(c => 'HhemnYBDbl'.includes(c))) continue;
      if (nb.some(c => c === 'K' || c === 'k')) g[y][x] = 'k';
    }
    return g.map(r => r.join(''));
  }
  // the rows that get a turned head, and the heads they get (`helmet`); `views.py` adds Right and Left to its own rows
  const LOOK_ROWS = ['stand', 'run', 'jog', 'walk', 'runCarry', 'jogCarry', 'backpedal'];
  const LOOKS = ['Back', 'Toward', 'Away'];
  const HEAD_ROWS = [].concat(...LOOK_ROWS.map(b => LOOKS.map(l => b + 'Look' + l)));
  function frames(name) {
    const lk = /^(.*)Look(Back|Toward|Away)$/.exec(name);
    if (!lk) return framesOf(name).map(creases);
    LOOK = lk[2];
    try { return framesOf(lk[1]).map(creases); } finally { LOOK = ''; }
  }
  function framesOf(name) {
    if (name === 'stance') return [stance(0)];                          // the set poses hold still: one frame, no idle
    if (name === 'kick') return KICK.map(draw);
    if (name === 'punt') return PUNT.map(draw);
    if (name === 'hold') return HOLD.map(draw);
    if (name === 'set') return [draw(SET[0])];
    if (name === 'slide') return SLIDE.map(draw);
    if (name === 'takeKnee') return TAKE_KNEE.map(draw);
    if (name === 'ready') return [ready(0)];
    if (name === 'backpedal') return BP_LEG.map((_, i) => backpedal(i));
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
  const api = { KEY, CYCLES, ROWS, HEAD_ROWS, frames, sheet, paint, draw };
  if (typeof window !== 'undefined') window.FloosRig = api;
  if (typeof module !== 'undefined') module.exports = api;
})();
