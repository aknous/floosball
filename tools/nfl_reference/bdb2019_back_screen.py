"""Where the convoy is when the back catches a screen -- NFL (Big Data Bowl 2019, 2017 weeks 1-6, all 22 men tracked,
licensed, local reference only).

A back screen here is a completed pass to a RB/FB caught behind the line with at least two offensive linemen a yard or
more past it at the catch (linemen downfield on a ball caught behind the line is the screen's own signature). At the
`pass_outcome_caught` frame, measured in the screen's frame -- depth from the line, width OUTWARD toward the side he
caught it on, both relative to the back:
- the back: depth, width outside the nearer tackle's alignment at the snap, velocity up / out;
- the released linemen and tight ends (a yard or more past the line): how far ahead, how far outward of him, how many
  are level with or outside him;
- the nearest defensive lineman and how far behind / inside him he is; and the yards after the catch.
Usage: python -I tools/nfl_reference/bdb2019_back_screen.py [games]   (run from the repo root)"""
import collections, csv, glob, math, os, re, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2019_end_runs as E

OL = ('C', 'G', 'T', 'OG', 'OT')
DL = ('DE', 'DT', 'NT', 'DL')
BACKS = ('RB', 'FB', 'HB')


def q(v, p):
    v = sorted(v)
    return round(v[min(len(v) - 1, int(p * len(v)))], 2) if v else None


def candidates():
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(E.D, 'games.csv')))}
    out = {}
    for r in csv.DictReader(open(os.path.join(E.D, 'plays.csv'))):
        if r['PassResult'] != 'C' or r['isPenalty'] == 'TRUE' or r['PassLength'] in ('', 'NA'):
            continue
        if float(r['PassLength']) > 0.0:
            continue
        g = games.get(r['gameId'])
        if g is None:
            continue
        out[(r['gameId'], r['playId'])] = {'side': 'home' if r['possessionTeam'] == g['homeTeamAbbr'] else 'away',
                                           'yac': float(r['YardsAfterCatch']) if r['YardsAfterCatch'] not in ('', 'NA') else None,
                                           'yards': float(r['PlayResult']),
                                           'tacklers': re.findall(r'\(([^()]*)\)', r['playDescription'])[-1:]}
    return out


def main(nGames=999):
    pl = list(csv.DictReader(open(os.path.join(E.D, 'players.csv'))))
    pos = {r['nflId']: r['PositionAbbr'] for r in pl}
    short = {r['nflId']: (r['FirstName'][:1] + '.' + r['LastName']).replace(' ', '') for r in pl}
    ps = candidates()
    rows = []
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        for k, fr in E.track(path, {k for k in ps if k[0] == gid}).items():
            p = ps[k]
            ids = sorted(fr)
            ev = {}
            for f in ids:
                for v in fr[f].values():
                    if v[3] not in ('NA', ''):
                        ev.setdefault(v[3], f)
            snap, cf = ev.get('ball_snap'), ev.get('pass_outcome_caught')
            if snap is None or cf is None or 'ball' not in fr[snap] or 'ball' not in fr[cf] or cf - 1 not in fr:
                continue
            side = p['side']
            off = {x: v for x, v in fr[snap].items() if x != 'ball' and v[2] == side}
            sx = 1.0 if st.mean(v[0] for v in off.values()) < fr[snap]['ball'][0] else -1.0
            los, by0 = fr[snap]['ball'][0], fr[snap]['ball'][1]
            bx, byy = fr[cf]['ball'][:2]
            mine = [x for x, v in fr[cf].items() if x != 'ball' and v[2] == side]
            car = min(mine, key=lambda x: math.hypot(fr[cf][x][0] - bx, fr[cf][x][1] - byy))
            if pos.get(car) not in BACKS:
                continue
            dep = lambda v: (v[0] - los) * sx
            if dep(fr[cf][car]) >= 0.0:
                continue
            rel = [x for x in mine if pos.get(x) in OL and dep(fr[cf][x]) >= 1.0]
            if len(rel) < 2:
                continue
            ry = fr[cf][car][1]
            out = 1.0 if ry >= by0 else -1.0                      # outward = the side of the ball he caught it on
            w = lambda v: (v[1] - by0) * out                       # width from the ball at the snap, outward
            tackles = [w(fr[snap][x]) for x in off if pos.get(x) in OL and x in fr[snap]]
            tackle = max(tackles) if tackles else 0.0
            prev = fr[cf - 1].get(car)
            if prev is None:
                continue
            vup = (fr[cf][car][0] - prev[0]) * sx * 10.0
            vout = (fr[cf][car][1] - prev[1]) * out * 10.0
            convoy = [x for x in mine if x != car and pos.get(x) in OL + ('TE',) and dep(fr[cf][x]) >= 1.0]
            cv = [(dep(fr[cf][x]) - dep(fr[cf][car]), w(fr[cf][x]) - w(fr[cf][car])) for x in convoy]
            dls = [x for x, v in fr[cf].items() if x != 'ball' and v[2] != side and pos.get(x) in DL]
            dl = min(((math.hypot(fr[cf][x][0] - fr[cf][car][0], fr[cf][x][1] - fr[cf][car][1]),
                       dep(fr[cf][x]) - dep(fr[cf][car]), w(fr[cf][x]) - w(fr[cf][car])) for x in dls), default=None)
            dfn = [x for x, v in fr[cf].items() if x != 'ball' and v[2] != side]
            near = sorted(math.hypot(fr[cf][x][0] - fr[cf][car][0], fr[cf][x][1] - fr[cf][car][1]) for x in dfn)
            names = [nm.strip().replace(' ', '') for t in p['tacklers'] for nm in re.split(r'[;,]', t)]
            tk = [x for x in dfn if short.get(x) in names]
            tkPos = pos.get(tk[0]) if tk else None
            tkAt = None
            if tk:
                v = fr[cf][tk[0]]
                tkAt = (math.hypot(v[0] - fr[cf][car][0], v[1] - fr[cf][car][1]), dep(v) - dep(fr[cf][car]))
            end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown') if e in ev and ev[e] > cf), default=ids[-1])
            after = {}
            for dt in (5, 10, 15, 20):
                f = cf + dt
                if f > end or f not in fr or car not in fr[f] or f - 1 not in fr or car not in fr[f - 1]:
                    continue
                v, u = fr[f][car], fr[f - 1][car]
                here = [x for x in dls if x in fr[f] and x in fr[f - 1]]
                nx = min(here, key=lambda x: math.hypot(fr[f][x][0] - v[0], fr[f][x][1] - v[1]), default=None)
                dlNear = math.hypot(fr[f][nx][0] - v[0], fr[f][nx][1] - v[1]) if nx else None
                dlSp = math.hypot(fr[f][nx][0] - fr[f - 1][nx][0], fr[f][nx][1] - fr[f - 1][nx][1]) * 10.0 if nx else None
                after[dt] = (dep(v) - dep(fr[cf][car]), w(v) - w(fr[cf][car]), math.hypot(v[0] - u[0], v[1] - u[1]) * 10.0, dlNear, dlSp)
            pf = ev.get('pass_forward')
            atThrow = None
            if pf is not None and pf in fr and pf - 1 in fr and car in fr[pf]:
                v = fr[pf][car]
                here = [x for x in dls if x in fr[pf] and x in fr[pf - 1]]
                nx = min(here, key=lambda x: math.hypot(fr[pf][x][0] - v[0], fr[pf][x][1] - v[1]), default=None)
                if nx:
                    atThrow = ((pf - snap) / 10.0, (cf - pf) / 10.0, math.hypot(fr[pf][nx][0] - v[0], fr[pf][nx][1] - v[1]),
                               math.hypot(fr[pf][nx][0] - fr[pf - 1][nx][0], fr[pf][nx][1] - fr[pf - 1][nx][1]) * 10.0,
                               dep(fr[pf][nx]), fr[pf][nx][0] * sx - fr[pf - 1][nx][0] * sx)
            rows.append({'atThrow': atThrow, 'after': after, 'near': near[0] if near else None, 'near5': sum(d <= 5.0 for d in near), 'tk': tkPos, 'tkAt': tkAt,
                         'depth': dep(fr[cf][car]), 'outTackle': w(fr[cf][car]) - tackle, 'vup': vup, 'vout': vout,
                         'cv': cv, 'dl': dl, 'yac': p['yac'], 'yards': p['yards'],
                         'sideline': 26.67 - abs(ry - 26.67)})
    n = len(rows)
    print('== NFL back screens (BDB 2019, a completed pass to a back behind the line, 2+ linemen released): %d' % n)
    if not n:
        return
    yac = [r['yac'] for r in rows if r['yac'] is not None]
    print('  yards after the catch %.2f (median %s), play %.2f, 10+ %d%%' % (
        st.mean(yac), q(yac, .5), st.mean(r['yards'] for r in rows), 100 * sum(r['yards'] >= 10 for r in rows) // n))
    print('  the back at the catch: depth %s, %s yd outside the tackle, moving up %s out %s yd/s, %s yd from the sideline' % (
        q([r['depth'] for r in rows], .5), q([r['outTackle'] for r in rows], .5), q([r['vup'] for r in rows], .5),
        q([r['vout'] for r in rows], .5), q([r['sideline'] for r in rows], .5)))
    allc = [c for r in rows for c in r['cv']]
    print('  released blockers: %.1f a play | ahead of him p25/50/75 %s/%s/%s | outward of him %s/%s/%s' % (
        len(allc) / n, q([c[0] for c in allc], .25), q([c[0] for c in allc], .5), q([c[0] for c in allc], .75),
        q([c[1] for c in allc], .25), q([c[1] for c in allc], .5), q([c[1] for c in allc], .75)))
    print('  a blocker level with or outside him (within 1 yd inside): %d%% of plays | the outermost blocker outward of him: %s (p25 %s, p75 %s)' % (
        100 * sum(any(c[1] >= -1.0 for c in r['cv']) for r in rows) // n,
        q([max(c[1] for c in r['cv']) for r in rows if r['cv']], .5), q([max(c[1] for c in r['cv']) for r in rows if r['cv']], .25),
        q([max(c[1] for c in r['cv']) for r in rows if r['cv']], .75)))
    print('  nearest defender at the catch %s yd | defenders within 5 yd %.2f a play' % (
        q([r['near'] for r in rows if r['near'] is not None], .5), sum(r['near5'] for r in rows) / n))
    kinds = collections.Counter(('DL' if r['tk'] in DL else 'LB' if r['tk'] in ('LB', 'ILB', 'OLB', 'MLB') else
                                 'DB' if r['tk'] in ('CB', 'S', 'SS', 'FS', 'DB') else 'none/other') for r in rows)
    print('  tackled by (play description): %s' % dict(kinds.most_common()))
    t = [r['tkAt'] for r in rows if r['tkAt']]
    print('  the tackler at the catch: %s yd off, %s yd ahead of him' % (q([x[0] for x in t], .5), q([x[1] for x in t], .5)))
    t = [r['atThrow'] for r in rows if r['atThrow']]
    print('  thrown %s s after the snap, in the air %s s | nearest defensive lineman to the back at the throw: %s yd, moving %s yd/s, %s yd from the line (moving %s yd/s toward his own goal)' % (
        q([x[0] for x in t], .5), q([x[1] for x in t], .5), q([x[2] for x in t], .5), q([x[3] for x in t], .5),
        q([x[4] for x in t], .5), q([-x[5] * 10 for x in t], .5)))
    for dt in (5, 10, 15, 20):
        a = [r['after'][dt] for r in rows if dt in r['after']]
        print('  %.1f s after the catch (%d still up): gained %s up, %s out | speed %s | nearest defensive lineman %s yd at %s yd/s' % (
            dt / 10, len(a), q([x[0] for x in a], .5), q([x[1] for x in a], .5), q([x[2] for x in a], .5),
            q([x[3] for x in a if x[3] is not None], .5), q([x[4] for x in a if x[4] is not None], .5)))
    d = [r['dl'] for r in rows if r['dl']]
    print('  nearest defensive lineman: %s yd off | %s yd ahead of him (neg = behind) | %s outward' % (
        q([x[0] for x in d], .5), q([x[1] for x in d], .5), q([x[2] for x in d], .5)))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 999)
