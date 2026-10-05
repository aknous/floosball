"""The pile on short-yardage and goal-line runs: does it ever go backward, and do the men who join it arrive driving into
it -- NFL (Big Data Bowl 2019, 2017 weeks 1-6, licensed, local reference only) against the sim.

Tracking cannot see who is pushing whom; it can see where bodies go. So, measured the same way on both sides (the
offense attacks +x; velocities in yards per second along x):
  * THE PILE: from first contact (a defender within a yard of the carrier) to the whistle -- how far the carrier gets
    past where he was at contact, how far he is driven back from the farthest point he reached (forward progress), and
    the share of that time he is moving backward (slower than -0.5 yd/s along x);
  * THE JOINERS: men of either side who were not within 1.5 yards of the carrier at first contact and get there before
    the whistle -- how many per run, their speed along x as they arrive, and how many arrive DRIVING IN: closing on the
    carrier at 0.5 yd/s or more and moving the way their side pushes (defense toward -x, offense toward +x) at 0.5 yd/s
    or more, averaged over the 0.3 s after they arrive.
Runs: designed handoffs snapped inside the 3 ('goal'), or on 3rd/4th with 1-2 to go ('short').
Usage: python tools/nfl_reference/bdb2019_pile.py nfl [games] | [FLAGS='NAME=0 ...'] sim [carries] [seed]"""
import collections, csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
CONTACT = 1.0
NEAR = 1.5
BACK = -0.5
DRIVE = 0.5
AFTER = 0.3


def q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))] if v else float('nan')


def report(rows, label):
    rows = [r for r in rows if r['contact']]
    n = len(rows)
    if not n:
        print(label, ': none')
        return
    print('%s: %d runs with contact' % (label, n))
    gain = [r['gain'] for r in rows]
    back = [r['back'] for r in rows]
    print('  the pile: carrier past his contact spot p25 %+.1f p50 %+.1f p75 %+.1f yd; driven back from his farthest '
          'point >= 0.5 yd on %.0f%% (>= 1 yd %.0f%%); moving backward %.0f%% of contact time' % (
              q(gain, .25), q(gain, .5), q(gain, .75), 100.0 * sum(b >= 0.5 for b in back) / n,
              100.0 * sum(b >= 1.0 for b in back) / n,
              100.0 * sum(r['backT'] for r in rows) / max(1e-9, sum(r['contactT'] for r in rows))))
    for side, word in (('def', 'defenders'), ('off', 'offense')):
        js = [j for r in rows for j in r['join'][side]]
        if not js:
            print('  %s joining: none' % word)
            continue
        ch = [j for j in js if j[3] is not None]
        print('  %s joining: %.2f a run; arriving at %+.1f yd/s along x (p50), closing %.1f; driving in %.0f%%' % (
            word, len(js) / n, q([j[0] for j in js], .5), q([j[1] for j in js], .5),
            100.0 * sum(j[2] for j in js) / len(js)))
        if ch:
            print('    the carrier along x, 0.3 s before -> after he arrives: p50 %+.2f -> %+.2f yd/s, change mean %+.2f '
                  '(p25 %+.2f, p75 %+.2f); carrier going backward after: %.0f%%' % (
                      q([j[4] for j in ch], .5), q([j[5] for j in ch], .5), st.mean(j[3] for j in ch),
                      q([j[3] for j in ch], .25), q([j[3] for j in ch], .75),
                      100.0 * sum(j[5] < BACK for j in ch) / len(ch)))
    print('  at the whistle within %.1f yd: defenders p50 %d, offense p50 %d' % (
        NEAR, q([r['endDef'] for r in rows], .5), q([r['endOff'] for r in rows], .5)))


def _joiners(frames, car, fc, end, sideOf, sx, dt):
    """frames: {f: {id: (x, y)}}; returns {'def': [(vx, closing, driving)], 'off': [...]}."""
    def pos(f, who):
        return frames.get(f, {}).get(who)
    out = {'def': [], 'off': []}
    c0 = pos(fc, car)
    if c0 is None:
        return out
    ids = sorted(frames)
    for who, side in sideOf.items():
        if who == car:
            continue
        p0 = pos(fc, who)
        if p0 is None or math.hypot(p0[0] - c0[0], p0[1] - c0[1]) <= NEAR:
            continue
        fa = next((f for f in ids if fc < f <= end and pos(f, who) and pos(f, car)
                   and math.hypot(pos(f, who)[0] - pos(f, car)[0], pos(f, who)[1] - pos(f, car)[1]) <= NEAR), None)
        if fa is None:
            continue
        span = [f for f in ids if fa <= f <= fa + AFTER / dt + 1e-9 and pos(f, who) and pos(f, car)]
        if len(span) < 2:
            continue
        f0, f1 = span[0], span[-1]
        t = (f1 - f0) * dt
        if t <= 0:
            continue
        vx = sx * (pos(f1, who)[0] - pos(f0, who)[0]) / t
        d0 = math.hypot(pos(f0, who)[0] - pos(f0, car)[0], pos(f0, who)[1] - pos(f0, car)[1])
        d1 = math.hypot(pos(f1, who)[0] - pos(f1, car)[0], pos(f1, who)[1] - pos(f1, car)[1])
        closing = (d0 - d1) / t
        # arriving speed: from the frame before arrival to it
        prev = max((f for f in ids if f < fa and pos(f, who)), default=None)
        vxa = sx * (pos(fa, who)[0] - pos(prev, who)[0]) / ((fa - prev) * dt) if prev is not None else vx
        sgn = -1.0 if side == 'def' else 1.0
        driving = closing >= DRIVE and sgn * vx >= DRIVE
        # what the carrier does before and after he arrives: the pile's own answer to whether he pushed it
        def carVx(fs):
            fs = [f for f in fs if pos(f, car)]
            if len(fs) < 2 or fs[-1] == fs[0]:
                return None
            return sx * (pos(fs[-1], car)[0] - pos(fs[0], car)[0]) / ((fs[-1] - fs[0]) * dt)
        before = carVx([f for f in ids if fa - AFTER / dt - 1e-9 <= f <= fa])
        after = carVx([f for f in ids if fa <= f <= fa + AFTER / dt + 1e-9])
        change = (after - before) if (before is not None and after is not None) else None
        out[side].append((vxa, closing, driving, change, before, after))
    return out


def _pile(series, sx, los, dt):
    """series: [(f, x)] for the carrier from contact to the whistle."""
    if not series:
        return None
    d = [sx * (x - los) for _f, x in series]
    best = max(d)
    backT = 0.0
    for (f0, x0), (f1, x1) in zip(series, series[1:]):
        if sx * (x1 - x0) / ((f1 - f0) * dt) < BACK:
            backT += (f1 - f0) * dt
    return d[-1] - d[0], best - d[-1], backT, (series[-1][0] - series[0][0]) * dt


def nfl(nGames=999):
    import bdb2019_end_runs as E
    ps = E.plays()
    kind = {}
    for r in csv.DictReader(open(os.path.join(E.D, 'plays.csv'))):
        k = (r['gameId'], r['playId'])
        try:
            num, down, ytg = int(r['yardlineNumber']), int(r['down']), int(r['yardsToGo'])
        except ValueError:
            continue
        if r['yardlineSide'] != r['possessionTeam'] and num <= 3:
            kind[k] = 'goal'
        elif down >= 3 and ytg <= 2:
            kind[k] = 'short'
    ps = {k: v for k, v in ps.items() if k in kind}
    rows = collections.defaultdict(list)
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        want = {k for k in ps if k[0] == gid}
        if not want:
            continue
        for k, fr in E.track(path, want).items():
            ids = sorted(fr)
            ev = {}
            for f in ids:
                for v in fr[f].values():
                    if v[3] not in ('NA', ''):
                        ev.setdefault(v[3], f)
            snap, hand = ev.get('ball_snap'), ev.get('handoff')
            if snap is None or hand is None or 'ball' not in fr[snap]:
                continue
            end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown') if e in ev), default=ids[-1])
            side = ps[k]['side']
            ball = fr[snap]['ball']
            off = [v for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(v[0] for v in off) < ball[0] else -1.0
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            fc = None
            for f in ids:
                if hand <= f <= end and car in fr[f]:
                    c = fr[f][car]
                    if any(math.hypot(v[0] - c[0], v[1] - c[1]) <= CONTACT for w, v in fr[f].items()
                           if w != 'ball' and v[2] != side):
                        fc = f
                        break
            row = {'contact': fc is not None}
            if fc is not None:
                series = [(f, fr[f][car][0]) for f in ids if fc <= f <= end and car in fr[f]]
                gain, back, backT, ct = _pile(series, sx, ball[0], 0.1)
                frames = {f: {w: (v[0], v[1]) for w, v in fr[f].items() if w != 'ball'} for f in ids if fc <= f <= end}
                sideOf = {w: ('off' if v[2] == side else 'def') for w, v in fr[fc].items() if w != 'ball'}
                c = fr[end].get(car) if end in fr else None
                row.update(gain=gain, back=back, backT=backT, contactT=ct,
                           join=_joiners(frames, car, fc, end, sideOf, sx, 0.1),
                           endDef=sum(1 for w, v in fr[end].items() if c and w != 'ball' and v[2] != side
                                      and math.hypot(v[0] - c[0], v[1] - c[1]) <= NEAR),
                           endOff=sum(1 for w, v in fr[end].items() if c and w != 'ball' and v[2] == side and w != car
                                      and math.hypot(v[0] - c[0], v[1] - c[1]) <= NEAR))
            rows[kind[k]].append(row)
    report(rows['goal'], 'NFL, snapped inside the 3')
    report(rows['short'], 'NFL, 3rd/4th and 1-2')


def sim(n=300, seed=11):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realrun_check as RN
    for kv in os.environ.get('FLAGS', '').split():
        k, v = kv.split('=')
        setattr(FS, k, v not in ('0', 'False'))
    rng = random.Random(seed)
    rows = collections.defaultdict(list)
    tries = 0
    while min(len(rows['goal']), len(rows['short'])) < n and tries < 200000:
        tries += 1
        off, dfn = RN.carry(rng)
        sit = off.get('situation')
        if not sit:
            continue
        kd = 'goal' if sit['toEndzone'] <= 3.0 else ('short' if sit['down'] >= 3 and sit['ytg'] <= 2 else None)
        if kd is None or len(rows[kd]) >= n:
            continue
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else ('B-right', 'inside')
        rec = {'frames': {}, 'fc': None, 'car': None}

        def obs(field, phase, _r=rec):
            c = field.get(field.ballCarrier) if field.ballCarrier and field.ballCarrier != 'qb' else None
            if c is None or c.side != FS.OFFENSE:
                return
            f = round(field.clock / field.sliceSeconds) if hasattr(field, 'sliceSeconds') else len(_r['frames'])
            if _r['fc'] is None and any(math.hypot(a.x - c.x, a.y - c.y) <= CONTACT for a in field.side(FS.DEFENSE)):
                _r['fc'], _r['car'], _r['los'] = f, c.slot, field.los
                _r['side'] = {a.slot: ('off' if a.side == FS.OFFENSE else 'def') for a in field.actors.values()}
            if _r['fc'] is not None:
                _r['frames'][f] = {a.slot: (a.x, a.y) for a in field.actors.values() if a.downFor <= 0.0 or a.slot == c.slot}
                _r['dt'] = field.sliceSeconds if hasattr(field, 'sliceSeconds') else 0.0625

        I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS),
                     yardsToEndzone=sit['toEndzone'], observer=obs)
        row = {'contact': rec['fc'] is not None}
        if rec['fc'] is not None and rec['frames']:
            fr, car, fc, dt = rec['frames'], rec['car'], rec['fc'], rec['dt']
            end = max(fr)
            series = [(f, fr[f][car][0]) for f in sorted(fr) if car in fr[f]]
            gain, back, backT, ct = _pile(series, 1.0, rec['los'], dt)
            c = fr[end].get(car)
            row.update(gain=gain, back=back, backT=backT, contactT=ct,
                       join=_joiners(fr, car, fc, end, rec['side'], 1.0, dt),
                       endDef=sum(1 for w, p in fr[end].items() if rec['side'].get(w) == 'def'
                                  and math.hypot(p[0] - c[0], p[1] - c[1]) <= NEAR),
                       endOff=sum(1 for w, p in fr[end].items() if rec['side'].get(w) == 'off' and w != car
                                  and math.hypot(p[0] - c[0], p[1] - c[1]) <= NEAR))
        rows[kd].append(row)
    report(rows['goal'], 'sim, snapped inside the 3')
    report(rows['short'], 'sim, 3rd/4th and 1-2')


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 300, int(a[2]) if len(a) > 2 else 11)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999)
