  // ── civilians: coaches, staff and officials on the player rig's joints and cycles ──
  // No helmet and no pads: a bare head (hair or a cap), a narrow shirt with a collar, long slacks to the shoe.
  // Extra keys: A/a hair or cap (+shade), V cap bill, E headset, Z stripe (black), B belt, G/g clipboard, O pole, R pole marker.
  const CIV_TORSO = [        // [row, x0, x1, fill]
    [12, 15, 18, 'T'],       // the collar
    [13, 14, 19, 'J'],
    [14, 14, 19, 'J'],
    [15, 14, 19, 'J'],
    [16, 14, 19, 'J'],
    [17, 14, 19, 'J'],
    [18, 14, 19, 'J'],
    [19, 14, 19, 'B'],       // the belt
    [20, 14, 19, 'P'],
    [21, 14, 19, 'P'],
    [22, 15, 19, 'p'],
  ];
  function civTorso(L, C, s) {
    const pt = new Part(), Y = y => y + C;
    const rows = CIV_TORSO.map(([y, x0, x1, f]) => { const b = bend(L, y); return { y, x0: x0 + b, x1: x1 + b, f }; });
    rows.forEach(({ y, x0, x1, f }) => {
      let e = x1;
      if (s.belly && y >= 16 && y <= 18) e += 1;                         // a coach's belly over the belt
      for (let x = x0; x <= e; x++) {
        let ch = f;
        if (s.stripes && f === 'J') ch = (x % 3 === 0) ? 'Z' : 'J';
        if (s.stripes && f === 'T') ch = 'Z';
        pt.put(x, Y(y), ch);
      }
    });
    rows.filter(r => r.f === 'J').forEach(r => { if (!s.stripes || r.x0 % 3 !== 0) pt.put(r.x0, Y(r.y), 'j'); });   // the back in shadow
    pt.rect(16 + bend(L, 11), Y(11), 2, 1, 'K');                         // the neck
    return pt;
  }
  function civHead(L, head, C, s) {
    const pt = new Part(), hx = 14 + bend(L, 8) + head, hy = 5 + C;
    pt.rect(hx, hy + 1, 6, 5, 'K'); pt.rect(hx + 1, hy, 4, 1, 'K'); pt.rect(hx + 1, hy + 6, 4, 1, 'K');
    pt.put(hx + 6, hy + 3, 'K');                                           // the nose
    pt.put(hx, hy + 5, 'k'); pt.put(hx + 1, hy + 6, 'k');                  // the jaw at the back, in shadow
    pt.put(hx + 1, hy + 3, 'k'); pt.put(hx + 1, hy + 4, 'k');              // the ear
    pt.put(hx + 4, hy + 3, '#');                                           // the eye
    if (s.cap) {
      pt.rect(hx + 1, hy - 1, 4, 1, 'A'); pt.rect(hx, hy, 6, 1, 'A'); pt.rect(hx, hy + 1, 6, 1, 'a');
      pt.rect(hx + 6, hy + 1, 2, 1, 'V');                                  // the bill
      pt.put(hx + 2, hy - 1, 'l');                                         // light on the crown
      pt.put(hx, hy + 2, 'A');                                             // hair below the cap at the back
    } else if (s.hair) {
      pt.rect(hx + 1, hy - 1, 4, 1, 'A'); pt.rect(hx, hy, 6, 1, 'A'); pt.rect(hx, hy + 1, 3, 1, 'A');
      pt.put(hx, hy + 2, 'A'); pt.put(hx + 2, hy - 1, 'a');
    }
    if (s.headset) {
      pt.rect(hx + 1, hy + 2, 2, 3, 'E');                                  // the earcup
      pt.line(hx + 3, hy + 5, hx + 6, hy + 5, 1, 'E');                     // the mic boom
    }
    return pt;
  }
  function civLeg(hx, hy, L, dark) {
    const pt = new Part();
    pt.line(L.k[0], L.k[1], L.a[0], L.a[1], 2, dark ? 'p' : 'P');
    pt.line(hx, hy, L.k[0], L.k[1], 3, dark ? 'p' : 'P');
    foot(pt, L.a[0], L.a[1], L.f || 'flat');
    return pt;
  }
  function civDraw(p, s) {
    const g = []; for (let y = 0; y < N; y++) g.push(new Array(N).fill(null));
    const C = p.C || 0, L = p.L || 0, D = p.D || 0, hy = 21 + C, sb = bend(L, 13);
    const FS = [15 + sb, 13 + C + hinge(D, 13)], NS = [17 + sb, 13 + C + hinge(D, 13)];
    const armAbs = (S, A) => [S[0], S[1], S[0] + A.e[0], S[1] + A.e[1], S[0] + A.h[0], S[1] + A.h[1]];
    const LEG = s.player ? leg : civLeg;
    composite(g, LEG(16, hy, p.farLeg, true), 0, []);
    composite(g, arm(...armAbs(FS, p.farArm), true), 0, [0]);
    composite(g, s.player ? torso(L, C, D) : civTorso(L, C, s), 1, [0]);
    composite(g, civHead(L, p.head || 0, C + hinge(D, 8), s), 2, [0]);
    composite(g, LEG(17, hy, p.nearLeg, false), 3, [0]);
    const na = armAbs(NS, p.nearArm);
    if (s.pole) {                                                          // the chain pole, held upright in front
      const pp = new Part(), px = na[4] + 1;
      pp.line(px, 1, px, 29, 1, 'O');
      if (s.box) { pp.rect(px - 3, 0, 7, 6, 'R'); }
      else { pp.rect(px - 1, 0, 3, 3, 'R'); }
      composite(g, pp, 4, [0, 1, 2, 3]);
    }
    composite(g, arm(...na, false), 5, [0, 4]);
    if (s.sheet) {                                                         // the play sheet in the near hand
      const sp = new Part(); sp.rect(na[4] - 1, na[5] - 3, 3, 4, 'G'); sp.rect(na[4] + 1, na[5] - 3, 1, 4, 'g');
      composite(g, sp, 6, [0, 1, 2, 3, 5]);
    }
    if (s.helmetInHand) {                                                  // a bench player carries his helmet
      const hp = new Part(), x = na[4] - 2, y = na[5] - 1;
      hp.rect(x + 1, y, 4, 1, 'H'); hp.rect(x, y + 1, 6, 3, 'H'); hp.rect(x + 1, y + 1, 2, 1, 'h'); hp.rect(x + 2, y, 2, 1, 'Y');
      hp.rect(x + 1, y + 4, 4, 1, 'H'); hp.put(x + 5, y + 2, 'm'); hp.put(x + 5, y + 3, 'm');
      composite(g, hp, 6, [0, 1, 2, 3, 5]);
    }
    let rows = g.map(r => r.map(c => c ? c[0] : '.'));
    return rows.map(r => r.join(''));
  }
  const CIV_POSE = {
    stand: POSE.stand,
    celebrate: POSE.celebrate,
    frustrated: [P_(0, 0, [-1, -2, 0], [1, 2, 0], [-2, -9], [2, -9]), P_(0, 1, [-1, -2, 0], [1, 2, 0], [-1, -9], [1, -9])],
    clap: [P_(0, 0, [-1, -2, 0], [1, 2, 0], [3, 1], [6, 1]), P_(0, 0, [-1, -2, 0], [1, 2, 0], [5, 0], [4, 0])],
    hold: [P_(0, 0, [-1, -2, 0], [1, 2, 0], [3, 2], [4, 2]), P_(0, 1, [-1, -2, 0], [1, 2, 0], [3, 1], [4, 1])],
    kneel: POSE.kneel,
  };
  const HOLD_ARM = { e: [2, 3], h: [4, 2] };
  function civFrames(s, name) {
    if (name === 'walk' || name === 'walkHold') {
      return WALK.leg.map((_, i) => {
        const n = WALK.leg.length, far = (i + n / 2) % n;
        const hold = name === 'walkHold';
        return civDraw({ L: WALK.L, head: 0, C: WALK.bob[i], nearLeg: WALK.leg[i], farLeg: WALK.leg[far],
          nearArm: hold ? HOLD_ARM : WALK.arm[far], farArm: hold ? { e: [1, 3], h: [3, 3] } : WALK.arm[i] }, s);
      });
    }
    return CIV_POSE[name].map(q => civDraw(fromPage(q), s));
  }
