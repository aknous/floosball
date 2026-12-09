"""The defenders in front of a catch-and-run -- NFL completions (Big Data Bowl 2019, 2017 weeks 1-6, every player tracked,
licensed, local reference only) against the sim's real league, recorded the same way and measured by one function
(owner, 2026-12-08: *"yes go ahead"*, after `bdb2019_yac_pursuit.py` found the NFL keeps a man ~3 yd in front of a loose
runner where the sim's fall away: 3.1 against 5.3 yd at 10 yd after the catch, 8.9 at 20).

Plays: completions that went 10+ yd after the catch with 40+ yd to the goal line at the catch. Every play is a track at
0.1 s from the catch to the end, in the runner's frame (x = yards past the catch point, the offense going +x).
(1) THE MEN IN FRONT AT THE CATCH (deeper than the catch, within `FRONT_YARDS`): at +0.5 / 1.0 / 1.5 / 2.0 s, their speed,
    their closing speed on the runner, how well they are aimed (the cosine between where they run and where the runner
    will be `LEAD` s on: 1 = cutting him off, 0 = across, below = away), the distance to him, the share still in front,
    and the share who ever get within `REACH` yd of him.
(2) WHEN A MAN GETS TO HIM in the open (`REACH` yd, at least `OPEN_YARDS` after the catch): does the play end within a
    second, how far the runner goes on from there, and whether he goes 10+ more; split by where the man came from.
Usage: python tools/nfl_reference/bdb2019_yac_front.py nfl OUT.json | sim GAMES SEED OUT.json [src.db] | report A.json B.json"""
import collections, csv, glob, json, math, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2019'
FRONT_YARDS = 25.0
REACH = 1.5
OPEN_YARDS = 5.0
LEAD = 1.0
MARKS = (0.5, 1.0, 1.5, 2.0)


def group(p):
    p = (p or '').upper()
    if p.startswith('CB') or p == 'DB':
        return 'CB'
    if p.startswith('S') or p in ('FS', 'SS'):
        return 'S'
    if 'LB' in p:
        return 'LB'
    return 'DL'


# ── NFL ──
def nfl():
    home = {r['gameId']: r['homeTeamAbbr'] for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    posOf = {r['nflId']: group(r['PositionAbbr']) for r in csv.DictReader(open(os.path.join(D, 'players.csv')))}
    plays = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if r['PassResult'] != 'C' or r['isSTPlay'] == 'TRUE' or r['isPenalty'] == 'TRUE':
            continue
        try:
            yac = float(r['YardsAfterCatch'])
        except ValueError:
            continue
        if yac >= 10:
            plays[(r['gameId'], r['playId'])] = {'side': 'home' if r['possessionTeam'] == home.get(r['gameId']) else 'away',
                                                 'yac': yac, 'td': 'TOUCHDOWN' in r['playDescription'].upper()}
    out = []
    for path in sorted(glob.glob(os.path.join(D, 'tracking_gameId_*.csv'))):
        gid = os.path.basename(path)[16:26]
        want = {k for k in plays if k[0] == gid}
        if not want:
            continue
        fr = collections.defaultdict(lambda: collections.defaultdict(dict))
        with open(path) as fh:
            for r in csv.DictReader(fh):
                k = (r['gameId'], r['playId'])
                if k in want and r['x'] != 'NA':
                    fr[k][int(r['frame.id'])]['ball' if r['team'] == 'ball' else r['nflId']] = (
                        float(r['x']), float(r['y']), r['team'], r['event'])
        for k, F in fr.items():
            p = plays[k]
            ids = sorted(F)
            ev = {}
            for f in ids:
                for v in F[f].values():
                    if v[3] not in ('NA', ''):
                        ev.setdefault(v[3], f)
            snap, catch = ev.get('ball_snap'), ev.get('pass_outcome_caught')
            if snap is None or catch is None or 'ball' not in F[snap] or 'ball' not in F[catch]:
                continue
            ends = {e: ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown', 'fumble') if e in ev and ev[e] > catch}
            end = min(ends.values()) if ends else ids[-1]
            side = p['side']
            off = [v for kk, v in F[snap].items() if kk != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(v[0] for v in off) < F[snap]['ball'][0] else -1.0
            b = F[catch]['ball']
            car = min((x for x, v in F[catch].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(F[catch][x][0] - b[0], F[catch][x][1] - b[1]))
            cx0, cy0 = F[catch][car][0], F[catch][car][1]
            room = ((110.0 if sx > 0 else 10.0) - cx0) * sx
            track = []
            for f in ids:
                if f < catch or f > end or car not in F[f] or f - 1 not in F or car not in F[f - 1]:
                    continue
                P = lambda x, g: ((F[g][x][0] - cx0) * sx, (F[g][x][1] - cy0) * sx)
                cx, cy = P(car, f)
                px, py = P(car, f - 1)
                defs = []
                for x, v in F[f].items():
                    if x == 'ball' or v[2] == side or x not in F[f - 1]:
                        continue
                    dx, dy = P(x, f)
                    qx, qy = P(x, f - 1)
                    defs.append((x, round(dx, 2), round(dy, 2), round((dx - qx) * 10, 2), round((dy - qy) * 10, 2), posOf.get(x, 'DL')))
                track.append((round((f - catch) / 10.0, 2), round(cx, 2), round(cy, 2), round((cx - px) * 10, 2), round((cy - py) * 10, 2), defs))
            if track:
                out.append({'yac': p['yac'], 'td': p['td'], 'room': room, 'tackled': 'tackle' in ends and end == ends['tackle'],
                            'track': track})
        print('  %s %d' % (gid, len(out)), file=sys.stderr, flush=True)
    return out


# ── sim: the real league, physical resolver ──
def sim(games, seed, src, league='/dev/null'):
    sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.join(os.getcwd(), 'tools'))
    import field_state as FS
    import initiative as I
    rec, out = {}, []
    orig = FS.FieldState.step

    def step(self, *a, **k):
        r = orig(self, *a, **k)
        if not rec.get('pass') or rec.get('fid') not in (None, id(self)):
            return r
        c = self.get(self.ballCarrier) if self.ballCarrier else None
        if c is None or c.side != FS.OFFENSE or self.ballCarrier == 'qb' or self.ball is not None:
            return r
        if 'cx0' not in rec:
            rec.update(fid=id(self), cx0=c.x, cy0=c.y, t0=self.clock, next=self.clock, room=FS.GOAL_LINE - c.x, track=[])
        if self.clock + 1e-6 < rec['next']:
            rec['xLast'] = c.x
            return r
        rec['next'] += 0.1
        cx0, cy0 = rec['cx0'], rec['cy0']
        defs = [(d.slot, round(d.x - cx0, 2), round(d.y - cy0, 2), round(d.vxs, 2), round(d.vys, 2),
                 group(d.slot.rstrip('0123456789'))) for d in self.side(FS.DEFENSE) if d.downFor <= 0.0]
        rec['track'].append((round(self.clock - rec['t0'], 2), round(c.x - cx0, 2), round(c.y - cy0, 2),
                             round(c.vxs, 2), round(c.vys, 2), defs))
        rec['xLast'] = c.x
        return r
    FS.FieldState.step = step
    oRes = I.resolve

    def resolve(*a, **k):
        rec.clear(); rec['pass'] = True
        o = oRes(*a, **k)
        if rec.get('cx0') is not None and isinstance(o, dict) and o.get('outcome') == 'complete':
            yac = rec.get('xLast', rec['cx0']) - rec['cx0']
            if yac >= 10:
                td = bool(o.get('touchdown')) or rec.get('xLast', 0) >= FS.GOAL_LINE
                oob = bool(o.get('outOfBounds'))
                out.append({'yac': yac, 'td': td, 'room': rec['room'], 'tackled': not td and not oob, 'track': rec['track']})
        rec.clear()
        return o
    I.resolve = resolve
    import parity_check as PCK
    PCK.play('physical', games, seed, league, src)
    return out


# ── one measure for both ──
def at(track, t):
    i = min(range(len(track)), key=lambda j: abs(track[j][0] - t))
    return track[i] if abs(track[i][0] - t) <= 0.06 else None


def report(name, plays):
    plays = [p for p in plays if p['room'] >= 40 and len(p['track']) > 3]
    print('== %s: %d catch-and-runs (10+ yd after the catch, 40+ yd of room) | went 20+ %.0f%%, scored %.0f%%' % (
        name, len(plays), 100 * sum(p['yac'] >= 20 for p in plays) / len(plays), 100 * sum(p['td'] for p in plays) / len(plays)))
    # (1) the men in front at the catch
    stats = {m: collections.defaultdict(list) for m in MARKS}
    reached, nFront, byPos = [], [], collections.Counter()
    for p in plays:
        tr = p['track']
        t0 = tr[0]
        front = {d[0]: d for d in t0[5] if d[1] > t0[1] and math.hypot(d[1] - t0[1], d[2] - t0[2]) <= FRONT_YARDS}
        nFront.append(len(front))
        for d in front.values():
            byPos[d[5]] += 1
        for slot in front:
            got = False
            for s in tr:
                for d in s[5]:
                    if d[0] == slot and math.hypot(d[1] - s[1], d[2] - s[2]) <= REACH:
                        got = True
            reached.append(got)
        for m in MARKS:
            s = at(tr, m)
            if s is None:
                continue
            fut = at(tr, m + LEAD) or tr[-1]
            for d in s[5]:
                if d[0] not in front:
                    continue
                rx, ry = s[1] - d[1], s[2] - d[2]
                dist = math.hypot(rx, ry) or 1e-6
                sp = math.hypot(d[3], d[4])
                close = ((d[3] - s[3]) * rx + (d[4] - s[4]) * ry) / dist
                ax, ay = fut[1] - d[1], fut[2] - d[2]
                an = math.hypot(ax, ay) or 1e-6
                aim = (d[3] * ax + d[4] * ay) / (an * sp) if sp > 0.5 else None
                g = stats[m]
                g['speed'].append(sp); g['close'].append(close); g['dist'].append(dist)
                g['ahead'].append(1.0 if d[1] > s[1] else 0.0)
                if aim is not None:
                    g['aim'].append(aim)
    print('  in front at the catch: %.2f a play (CB %.2f, S %.2f, LB %.2f, DL %.2f) | each one ever within %.1f yd of him: %.0f%%' % (
        st.mean(nFront), *(byPos[k] / len(plays) for k in ('CB', 'S', 'LB', 'DL')), REACH, 100 * sum(reached) / max(1, len(reached))))
    for m in MARKS:
        g = stats[m]
        if g['speed']:
            print('    +%.1f s: speed %.1f | closing on him %+.1f | aimed at where he will be (cos) %.2f | distance %.1f | still in front %.0f%%' % (
                m, st.median(g['speed']), st.median(g['close']), st.median(g['aim']) if g['aim'] else float('nan'),
                st.median(g['dist']), 100 * st.mean(g['ahead'])))
    # (2) the first man to get to him in the open
    rows = []
    for p in plays:
        tr = p['track']
        for s in tr:
            if s[1] < OPEN_YARDS:
                continue
            hit = [d for d in s[5] if math.hypot(d[1] - s[1], d[2] - s[2]) <= REACH]
            if hit:
                d = min(hit, key=lambda d: math.hypot(d[1] - s[1], d[2] - s[2]))
                cs = math.hypot(s[3], s[4]) or 1e-6
                rx, ry = d[1] - s[1], d[2] - s[2]
                a = math.degrees(math.acos(max(-1, min(1, (rx * s[3] + ry * s[4]) / ((math.hypot(rx, ry) or 1e-6) * cs)))))
                frm = 'front' if a < 45 else ('behind' if a >= 135 else 'side')
                endT = tr[-1][0]
                rows.append({'from': frm, 'ends1': p['tackled'] and endT - s[0] <= 1.0, 'more': p['yac'] - s[1], 'pos': d[5],
                             'speed': cs})
                break
    if rows:
        print('  first man to get to him (%.1f yd, %d+ yd after the catch): %.0f%% of plays | play over within 1 s %.0f%% | '
              'he goes on a median %.1f yd, 10+ more %.0f%%' % (
                  REACH, OPEN_YARDS, 100 * len(rows) / len(plays), 100 * st.mean(r['ends1'] for r in rows),
                  st.median(r['more'] for r in rows), 100 * st.mean(r['more'] >= 10 for r in rows)))
        for frm in ('front', 'side', 'behind'):
            g = [r for r in rows if r['from'] == frm]
            if g:
                print('    from %-6s %3d (%2.0f%%): over within 1 s %.0f%% | goes on %.1f yd | 10+ more %.0f%% | runner %.1f yd/s' % (
                    frm, len(g), 100 * len(g) / len(rows), 100 * st.mean(r['ends1'] for r in g), st.median(r['more'] for r in g),
                    100 * st.mean(r['more'] >= 10 for r in g), st.median(r['speed'] for r in g)))
    print('  nobody got to him in the open: %.0f%% of plays (of those, scored %.0f%%)' % (
        100 * (len(plays) - len(rows)) / len(plays),
        100 * st.mean([p['td'] for p in plays if not any(
            s[1] >= OPEN_YARDS and any(math.hypot(d[1] - s[1], d[2] - s[2]) <= REACH for d in s[5]) for s in p['track'])] or [0])))


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[0] == 'nfl':
        rows = nfl()
        json.dump(rows, open(a[1], 'w'))
        report('NFL (BDB 2019)', rows)
    elif a[0] == 'sim':
        src = a[4] if len(a) > 4 else os.path.join(os.getcwd(), 'data', 'floosball.db')
        rows = sim(int(a[1]), int(a[2]), src, a[3] + '.league.json')
        json.dump(rows, open(a[3], 'w'))
        report('sim', rows)
    else:
        for f in a[1:]:
            report(os.path.basename(f), json.load(open(f)))
