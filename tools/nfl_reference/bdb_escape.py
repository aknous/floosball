"""When an NFL passer leaves the pocket -- Big Data Bowl 2023 (licensed, local reference only).

Scramble dropbacks (`dropBackType` SCRAMBLE*), no play action. THE ESCAPE is the first moment after he has dropped (1.5
yards deeper than at the snap) that his speed stays over 3 yd/s for 0.3 s while he is still behind the line. At that
moment: seconds since the snap, the nearest rusher's distance, and that rusher's time to reach him at the rate they are
closing (distance / closing speed) -- the same 'time-to-pressure' the sim's passer feels -- and where the passer is (depth,
width from the ball, inside or outside the tackles).
Usage: python tools/nfl_reference/bdb_escape.py [weeks]"""
import collections, csv, glob, math, os, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'


def q(v, ps=(25, 50, 75)):
    v = sorted(x for x in v if x is not None)
    if not v:
        return '-'
    return ' '.join('p%d %.2f' % (p, v[min(len(v) - 1, int(len(v) * p / 100))]) for p in ps)


def main(weeks=8):
    plays = {(r['gameId'], r['playId']) for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['dropBackType'].startswith('SCRAMBLE') and r['pff_playAction'] == '0'}
    role, lined = collections.defaultdict(dict), collections.defaultdict(dict)
    for r in csv.DictReader(open(os.path.join(D, 'pffScoutingData.csv'))):
        k = (r['gameId'], r['playId'])
        if k in plays:
            role[k][r['nflId']] = r['pff_role']
            lined[k][r['nflId']] = r['pff_positionLinedUp']
    out = []
    files = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in files[:weeks]:
        cur, rows = None, []

        def flush(k, rows):
            if k is None or k not in plays:
                return
            snap = next((int(r['frameId']) for r in rows if r['event'] in ('ball_snap', 'autoevent_ballsnap')), None)
            if snap is None:
                return
            fr = collections.defaultdict(dict)
            for r in rows:
                fr[int(r['frameId'])][r['nflId']] = r
            ball = next((r for r in rows if int(r['frameId']) == snap and r['team'] == 'football'), None)
            rl = role.get(k, {})
            qb = next((n for n, x in rl.items() if x == 'Pass'), None)
            if ball is None or qb is None:
                return
            right = rows[0]['playDirection'] == 'right'
            los, by = float(ball['x']), float(ball['y'])
            depth = lambda x: (los - x) if right else (x - los)          # + = behind the line
            tw = [abs(float(fr[snap][n]['y']) - by) for n, p in lined.get(k, {}).items() if p in ('LT', 'RT') and n in fr[snap]]
            box = max(tw) + 0.5 if tw else 3.5
            q0 = fr[snap].get(qb)
            if q0 is None:
                return
            d0 = depth(float(q0['x']))
            fids = sorted(f for f in fr if f >= snap)
            for i, f in enumerate(fids):
                qq = fr[f].get(qb)
                if qq is None or depth(float(qq['x'])) < d0 + 1.5 and (f - snap) < 10:
                    continue
                if depth(float(qq['x'])) <= 0.0:
                    break
                ok = all(fr[g].get(qb) is not None and float(fr[g][qb]['s']) > 3.0 for g in range(f, f + 4))
                if not ok:
                    continue
                qx, qy = float(qq['x']), float(qq['y'])
                qvx = float(qq['s']) * math.sin(math.radians(float(qq['dir'])))
                qvy = float(qq['s']) * math.cos(math.radians(float(qq['dir'])))
                best, gap0 = None, None
                for n, x in fr[f].items():
                    if rl.get(n) != 'Pass Rush':
                        continue
                    dx, dy = qx - float(x['x']), qy - float(x['y'])
                    gap = math.hypot(dx, dy)
                    vx = float(x['s']) * math.sin(math.radians(float(x['dir'])))
                    vy = float(x['s']) * math.cos(math.radians(float(x['dir'])))
                    closing = ((vx - qvx) * dx + (vy - qvy) * dy) / max(1e-6, gap)
                    t = gap / closing if closing > 0.2 else None
                    if gap0 is None or gap < gap0:
                        gap0 = gap
                    if t is not None and (best is None or t < best):
                        best = t
                out.append({'t': (f - snap) / 10.0, 'gap': gap0, 'ttp': best, 'depth': depth(qx),
                            'outside': abs(qy - by) > box})
                break

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, rows)
                cur, rows = k, []
            rows.append(r)
        flush(cur, rows)
    print('== NFL: %d scramble dropbacks with an escape found' % len(out))
    print('  escape at %s s after the snap' % q([o['t'] for o in out]))
    print('  nearest rusher %s yd away' % q([o['gap'] for o in out]))
    print('  his time to reach the passer (distance / closing) %s s; nobody closing on %d%%' % (
        q([o['ttp'] for o in out]), 100 * sum(1 for o in out if o['ttp'] is None) // max(1, len(out))))
    print('  passer %s yd deep, outside the tackles %d%%' % (q([o['depth'] for o in out]),
                                                           100 * sum(1 for o in out if o['outside']) // max(1, len(out))))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8)
