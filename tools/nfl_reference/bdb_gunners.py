"""NFL Big Data Bowl 2022: gunners against vises on punts.

Reference only -- licensed competition data, outside version control. PFF names each punt's gunners and vises (team and
jersey); the tracking follows them. For every punt with two gunners, from the snap:
  * RELEASE: the first moment the gunner is past every vise on his side (further downfield than all of them), and the
    first moment no vise is within arm's reach (1.5 yd) -- he may get past before he is clear, or clear before past;
  * PACE: how far downfield he is at 1, 2, 3 and 4 s after the snap, and his speed;
  * HOW MANY VISES were on him (the vises on his half of the field at the snap);
  * ARRIVAL: the nearer gunner's distance to the returner when it is caught.
Usage: python tools/nfl_reference/bdb_gunners.py [2018|2019|2020]"""
import csv, collections, math, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
ARMS = 1.5


def q(v, ps=(10, 25, 50, 75, 90)):
    v = sorted(v)
    if not v:
        return '-'
    return '  '.join('p%d %.1f' % (p, v[min(len(v) - 1, int(p / 100 * len(v)))]) for p in ps) + '  (n=%d)' % len(v)


def _who(cell):
    out = []
    for part in (cell or '').split(';'):
        part = part.strip()
        if part and part != 'NA':
            team, _, num = part.rpartition(' ')
            out.append((team, num))
    return out


def main(season='2018'):
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Punt'}
    want = {}
    for k, p in plays.items():
        sc = pff.get(k)
        if not sc or k[0] not in games:
            continue
        g, v = _who(sc['gunners']), _who(sc['vises'])
        if len(g) == 2 and v:
            want[k] = (g, v)
    frames = collections.defaultdict(lambda: collections.defaultdict(dict))
    events = collections.defaultdict(dict)
    direction = {}
    with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
        for r in csv.DictReader(fh):
            k = (r['gameId'], r['playId'])
            if k not in want:
                continue
            f = int(r['frameId'])
            if r['event'] not in ('None', ''):
                events[k].setdefault(r['event'], f)
            direction[k] = r['playDirection']
            if r['team'] == 'football':
                frames[k][f]['ball'] = (float(r['x']), float(r['y']))
                continue
            g = games[k[0]]
            abbr = g['homeTeamAbbr'] if r['team'] == 'home' else g['visitorTeamAbbr']
            frames[k][f][(abbr, r['jerseyNumber'])] = (float(r['x']), float(r['y']), float(r['s']))
    release, clear, pace, speed4, vcount, arrival = [], [], collections.defaultdict(list), [], collections.Counter(), []
    relByCount = collections.defaultdict(list)
    for k, (gunners, vises) in want.items():
        ev = events.get(k, {})
        snap = ev.get('ball_snap')
        if snap is None or k not in frames:
            continue
        fr = frames[k]
        sign = 1.0 if direction[k] == 'right' else -1.0
        ids = sorted(fr)
        first = fr.get(snap, {})
        for gid in gunners:
            if gid not in first:
                continue
            gx0, gy0, _ = first[gid]
            mine = [v for v in vises if v in first and (first[v][1] - 26.65) * (gy0 - 26.65) > 0]
            vcount[len(mine)] += 1
            rel = clr = None
            for f in ids:
                if f < snap or gid not in fr[f]:
                    continue
                gx, gy, gs = fr[f][gid]
                t = (f - snap) / 10.0
                vs = [fr[f][v] for v in mine if v in fr[f]]
                if rel is None and vs and all((gx - vx) * sign > 0.0 for vx, vy, _ in vs):
                    rel = t
                if clr is None and vs and all(math.hypot(gx - vx, gy - vy) > ARMS for vx, vy, _ in vs):
                    clr = t
                for mark in (1.0, 2.0, 3.0, 4.0):
                    if abs(t - mark) < 0.05:
                        pace[mark].append((gx - gx0) * sign)
                        if mark == 4.0:
                            speed4.append(gs)
            if rel is not None:
                release.append(rel)
                relByCount[len(mine)].append(rel)
            if clr is not None:
                clear.append(clr)
        catch = ev.get('punt_received') or ev.get('fair_catch')
        if catch is not None and catch in fr and 'ball' in fr[catch]:
            bx, by = fr[catch]['ball']
            gs_ = [fr[catch][g] for g in gunners if g in fr[catch]]
            if gs_:
                arrival.append(min(math.hypot(x - bx, y - by) for x, y, _ in gs_))
    print('punts with two gunners and vises: %d' % len(want))
    print('vises on a gunner at the snap:', dict(sorted(vcount.items())))
    print('seconds until past every vise   ' + q(release))
    for n, v in sorted(relByCount.items()):
        print('   with %d vise(s)              ' % n + q(v))
    print('seconds until clear of the vises' + q(clear))
    for mark in (1.0, 2.0, 3.0, 4.0):
        print('downfield at %.0f s               ' % mark + q(pace[mark]))
    print('speed at 4 s (yd/s)             ' + q(speed4))
    print('nearer gunner to the ball at the catch ' + q(arrival))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '2018')
