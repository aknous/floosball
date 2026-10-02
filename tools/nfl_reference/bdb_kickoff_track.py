"""NFL Big Data Bowl 2022: kickoffs from tracking -- where the two units stand and how they move. One season.

Reference only -- licensed competition data, outside version control. In the KICKING team's frame (+x toward the
receiving goal, the ball on the tee at x = 0): both units at the kick; the kicking team's run-up; the deep kick's
flight (time to the catch, where it is caught); where the return team's front line has retreated to and where the
coverage is when the returner catches it; how long a return lasts; and onside kicks (the ball's travel, who is near it).
Usage: python tools/nfl_reference/bdb_kickoff_track.py [2018|2019|2020]"""
import csv, collections, math, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'


def q(v, ps=(0.1, 0.25, 0.5, 0.75, 0.9)):
    v = sorted(v)
    if not v:
        return '-'
    return '  '.join('p%d %.2f' % (int(p * 100), v[min(len(v) - 1, int(p * len(v)))]) for p in ps) + '  (n=%d)' % len(v)


def main(season='2018'):
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Kickoff'}
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    frames = collections.defaultdict(list)
    with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
        for r in csv.DictReader(fh):
            k = (r['gameId'], r['playId'])
            if k in plays:
                frames[k].append(r)
    events = collections.Counter()
    kAlign = collections.defaultdict(list)          # kicking team at the kick, by width rank: (depth, width)
    rAlign = collections.defaultdict(list)          # return team at the kick, by depth rank
    runUp = []                                      # kicking team: how far behind the ball 1.0 s before the kick
    catchT, catchX, catchY = [], [], []
    frontAtCatch, coverAtCatch, nearestAtCatch, coverDepthAtCatch = [], [], [], []
    returnSecs = []
    coverSpeed = []
    onside = []
    oK, oR = collections.defaultdict(list), collections.defaultdict(list)   # onside: both units at the kick
    for k, rows in frames.items():
        g = games.get(k[0])
        if g is None:
            continue
        kickTeam = 'home' if g['homeTeamAbbr'] == plays[k]['possessionTeam'] else 'away'
        sign = 1.0 if rows[0]['playDirection'] == 'right' else -1.0
        byF = collections.defaultdict(list)
        for r in rows:
            byF[int(r['frameId'])].append(r)
            if r['event'] not in ('None', ''):
                events[r['event']] += 1
        evF = {}
        for f in sorted(byF):
            for r in byF[f]:
                if r['event'] not in ('None', '') and r['event'] not in evF:
                    evF[r['event']] = f
        kf = evF.get('kickoff') or evF.get('onside_kick') or evF.get('free_kick')
        if kf is None:
            continue
        ball0 = next((r for r in byF[kf] if r['team'] == 'football'), None)
        if ball0 is None:
            continue
        bx, by = float(ball0['x']), float(ball0['y'])
        X = lambda r: (float(r['x']) - bx) * sign
        Y = lambda r: (float(r['y']) - by) * sign
        kt = [r for r in byF[kf] if r['team'] == kickTeam]
        rt = [r for r in byF[kf] if r['team'] not in (kickTeam, 'football')]
        kind = pff.get(k, {}).get('kickType')
        if kind == 'D' and len(kt) == 11 and len(rt) == 11:
            for i, r in enumerate(sorted(kt, key=lambda r: float(r['y']))):
                kAlign[i].append((X(r), float(r['y']) - by))
            for i, r in enumerate(sorted(rt, key=X)):
                rAlign[i].append((X(r), abs(Y(r))))
            before = byF.get(kf - 10, [])
            for r in before:
                if r['team'] == kickTeam:
                    runUp.append(X(r))
        if kind == 'D':
            cf = evF.get('kick_received')
            if cf is not None:
                ballC = next((r for r in byF[cf] if r['team'] == 'football'), None)
                if ballC is not None:
                    catchT.append((cf - kf) / 10.0)
                    catchX.append((float(ballC['x']) - bx) * sign)
                    catchY.append((float(ballC['y']) - by) * sign)
                    rtC = [r for r in byF[cf] if r['team'] not in (kickTeam, 'football')]
                    ktC = [r for r in byF[cf] if r['team'] == kickTeam]
                    cxb = (float(ballC['x']) - bx) * sign
                    # the return team's front eight at the kick: how far in front of the catch they are now
                    front = sorted(rt, key=X)[:8]
                    ids = {r['nflId'] for r in front}
                    for r in rtC:
                        if r['nflId'] in ids:
                            frontAtCatch.append(cxb - X(r))
                    dists = sorted(math.hypot(float(r['x']) - float(ballC['x']), float(r['y']) - float(ballC['y']))
                                   for r in ktC)
                    if dists:
                        nearestAtCatch.append(dists[0])
                        coverAtCatch.append(st.median(dists))
                    for r in ktC:
                        coverDepthAtCatch.append(cxb - X(r))
                        coverSpeed.append(float(r['s']))
                    end = min((evF[e] for e in ('tackle', 'out_of_bounds', 'touchdown') if e in evF), default=None)
                    if end is not None and end > cf:
                        returnSecs.append((end - cf) / 10.0)
        if kind == 'O' and len(kt) == 11 and len(rt) == 11:
            # the side it is kicked to is +width: read off where the ball ends
            endB = [r for f in sorted(byF) for r in byF[f] if r['team'] == 'football'][-1:]
            side = 1.0 if endB and Y(endB[0]) >= 0.0 else -1.0
            for i, r in enumerate(sorted(kt, key=lambda r: Y(r) * side)):
                oK[i].append((X(r), Y(r) * side))
            for i, r in enumerate(sorted(rt, key=X)):
                oR[i].append((X(r), Y(r) * side))
        if kind in ('O', 'S'):
            # the ball: where it is 10 yards out, when, and who is nearest it then
            path = [(f, next((r for r in byF[f] if r['team'] == 'football'), None)) for f in sorted(byF) if f >= kf]
            path = [(f, b) for f, b in path if b is not None]
            ten = next(((f, b) for f, b in path if X(b) >= 10.0), None)
            stop = None
            for (f0, b0), (f1, b1) in zip(path, path[1:]):
                if math.hypot(float(b1['x']) - float(b0['x']), float(b1['y']) - float(b0['y'])) < 0.05:
                    stop = (f1, b1)
                    break
            res = plays[k]['specialTeamsResult']
            rec = 'kicking' if res == 'Kickoff Team Recovery' else 'receiving'
            near = None
            if ten is not None:
                f, b = ten
                pk = min(math.hypot(float(r['x']) - float(b['x']), float(r['y']) - float(b['y'])) for r in byF[f]
                         if r['team'] == kickTeam)
                pr = min(math.hypot(float(r['x']) - float(b['x']), float(r['y']) - float(b['y'])) for r in byF[f]
                         if r['team'] not in (kickTeam, 'football'))
                near = (pk, pr)
            onside.append(((ten[0] - kf) / 10.0 if ten else None, near, rec, kind, Y(path[-1][1]) if path else None))
    print('events:', dict(events.most_common(14)))
    print('\nKICKING team at the kick (deep kicks), by width from the ball: depth / width')
    for i in sorted(kAlign):
        v = kAlign[i]
        print('  #%2d depth p50 %5.1f  width p50 %6.1f' % (i, st.median(d for d, w in v), st.median(w for d, w in v)))
    print('  1.0 s before the kick, kicking team depth (behind = negative): ' + q(runUp))
    print('\nRETURN team at the kick (deep kicks), by depth from the ball: depth / |width|')
    for i in sorted(rAlign):
        v = rAlign[i]
        print('  #%2d depth p50 %5.1f  |width| p50 %5.1f  (p10 %4.1f p90 %4.1f)' % (
            i, st.median(d for d, w in v), st.median(w for d, w in v), sorted(w for d, w in v)[len(v) // 10],
            sorted(w for d, w in v)[9 * len(v) // 10]))
    print('\ndeep kick caught (returned or not): seconds after the kick ' + q(catchT))
    print('  where, yards from the tee ' + q(catchX))
    print('  where, width ' + q(catchY))
    print('  the front eight at the catch, yards in front of the returner ' + q(frontAtCatch))
    print('  coverage at the catch: nearest ' + q(nearestAtCatch))
    print('  coverage at the catch: median man ' + q(coverAtCatch))
    print('  coverage at the catch: yards short of the returner ' + q(coverDepthAtCatch))
    print('  coverage speed at the catch (yd/s) ' + q(coverSpeed))
    print('  return: seconds from the catch to the end ' + q(returnSecs))
    for name, al in (('KICKING team at an onside kick (width toward the kick side +)', oK),
                     ('RETURN team at an onside kick, by depth (width toward the kick side +)', oR)):
        print('\n' + name)
        for i in sorted(al):
            v = al[i]
            print('  #%2d depth p50 %5.1f  width p50 %6.1f  (n=%d)' % (i, st.median(d for d, w in v),
                                                                     st.median(w for d, w in v), len(v)))
    print('\nonside kicks: %d' % len(onside))
    for t, near, rec, kind, w in onside:
        print('  %s  10 yds at %s  nearest kicking/receiving then %s  -> %s  (width at end %s)' % (
            kind, '%.1f s' % t if t is not None else '-', '%.1f / %.1f' % near if near else '-', rec,
            '%.1f' % w if w is not None else '-'))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '2018')
