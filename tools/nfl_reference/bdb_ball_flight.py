"""How hard and how high passes are thrown, and whether picked balls arrive short or long -- NFL (Big Data Bowl 2021,
licensed, local reference only) against the sim, measured the same way.

FLIGHT: the ball's ground distance from the release (NFL `pass_forward`) to the arrival (`pass_arrived`, else the first
outcome event), the flight time, and the average ground speed over it. The 2021 tracking has no ball height, so the arc
shows as flight time: at the same distance a longer flight is more air under it.
SHORT OR LONG: at the arrival, the ball's offset from the target (the offensive player nearest it) ALONG the line of
the throw -- negative short of him, positive past him. ⚠️ NFL positions are shoulder pads and the ball is caught in the
hands, so magnitudes read long (a completion sits ~1 yard off); compare the SIGN split, not the size.
Usage: python tools/nfl_reference/bdb_ball_flight.py nfl [weeks] | sim [dropbacks]   (run from the repo root)"""
import collections, csv, glob, math, os, random, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
BANDS = ((0, 5), (5, 10), (10, 15), (15, 20), (20, 25), (25, 30), (30, 35), (35, 40), (40, 99))


def report(name, rows):
    print('== %s: %d throws' % (name, len(rows)))
    print('  flight, by ground distance release -> arrival')
    for lo, hi in BANDS:
        g = [r for r in rows if lo <= r['dist'] < hi]
        if len(g) < 10:
            continue
        print('    %2d-%-3s yd %5d | flight p25 %.2f p50 %.2f p75 %.2f s | ground speed p25 %.1f p50 %.1f p75 %.1f yd/s' % (
            lo, hi if hi < 90 else '+', len(g), *[sorted(r['secs'] for r in g)[int(len(g) * q)] for q in (.25, .5, .75)],
            *[sorted(r['speed'] for r in g)[int(len(g) * q)] for q in (.25, .5, .75)]))
    print('  short or long: the ball along the throw from the target at arrival (- short, + long)')
    for lbl, f in (('completions', lambda r: r['out'] == 'C'), ('incompletions', lambda r: r['out'] == 'I'),
                   ('interceptions', lambda r: r['out'] == 'IN')):
        g = [r for r in rows if f(r)]
        if not g:
            continue
        v = sorted(r['along'] for r in g)
        print('    %-14s %5d | p25 %+.2f p50 %+.2f p75 %+.2f yd | short %3d%%  long %3d%%' % (
            lbl, len(g), v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4],
            100 * sum(1 for x in v if x < 0) // len(v), 100 * sum(1 for x in v if x > 0) // len(v)))
        for lo, hi in ((0, 10), (10, 20), (20, 99)):
            h = [r['along'] for r in g if lo <= r['dist'] < hi]
            if len(h) >= 10:
                print('      thrown %2d-%-3s yd %5d | short %3d%%  long %3d%%' % (
                    lo, hi if hi < 90 else '+', len(h), 100 * sum(1 for x in h if x < 0) // len(h),
                    100 * sum(1 for x in h if x > 0) // len(h)))


def _row(rel, arr, tgt, secs, out):
    dx, dy = arr[0] - rel[0], arr[1] - rel[1]
    d = math.hypot(dx, dy)
    if d < 0.5 or secs <= 0.0:
        return None
    ux, uy = dx / d, dy / d
    return {'dist': d, 'secs': secs, 'speed': d / secs, 'out': out,
            'along': (arr[0] - tgt[0]) * ux + (arr[1] - tgt[1]) * uy}


def nfl(weeks=17):
    home = {r['gameId']: r['homeTeamAbbr'] for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['passResult'] in ('C', 'I', 'IN') and r['isDefensivePI'] != 'TRUE'}
    rows = []
    files = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in files[:weeks]:
        cur, fr = None, collections.defaultdict(list)

        def flush(k, fr):
            if k is None or k not in plays:
                return
            p = plays[k]
            ids = sorted(fr)
            ev = {f: next((x['event'] for x in fr[f] if x['event'] not in ('None', '', 'NA')), None) for f in ids}
            rel = next((f for f in ids if ev[f] == 'pass_forward'), None)
            arr = next((f for f in ids if ev[f] == 'pass_arrived'), None)
            if arr is None:
                arr = next((f for f in ids if ev[f] in ('pass_outcome_caught', 'pass_outcome_incomplete',
                                                         'pass_outcome_interception')), None)
            if rel is None or arr is None or arr <= rel:
                return
            b0 = next((x for x in fr[rel] if x['team'] == 'football'), None)
            b1 = next((x for x in fr[arr] if x['team'] == 'football'), None)
            if b0 is None or b1 is None:
                return
            offSide = 'home' if p['possessionTeam'] == home.get(k[0]) else 'away'
            bx, by = float(b1['x']), float(b1['y'])
            mates = [x for x in fr[arr] if x['team'] == offSide and x['position'] != 'QB']
            if not mates:
                return
            t = min(mates, key=lambda x: math.hypot(float(x['x']) - bx, float(x['y']) - by))
            r = _row((float(b0['x']), float(b0['y'])), (bx, by), (float(t['x']), float(t['y'])),
                     (arr - rel) / 10.0, p['passResult'])
            if r is not None:
                rows.append(r)

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, fr)
                cur, fr = k, collections.defaultdict(list)
            fr[int(r['frameId'])].append(r)
        flush(cur, fr)
    report('NFL', rows)


def sim(n=3000):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realroster_check as RC
    RC.VERBOSE = False
    rec = {}
    origThrow = FS.FieldState.throw

    def throw(self, frm, to, at, seconds, *a, **k):
        qb = self.get(frm)
        rec['rel'] = (qb.x, qb.y) if qb is not None else None
        rec['secs'] = seconds
        return origThrow(self, frm, to, at, seconds, *a, **k)

    FS.FieldState.throw = throw
    origArr = FS._resolveArrival

    def arr(field, rng):
        b = field.ball
        if b is not None:
            mates = [m for m in field.side(FS.OFFENSE) if m.slot != 'qb']
            t = min(mates, key=lambda m: math.hypot(m.x - b.at[0], m.y - b.at[1])) if mates else None
            rec['arr'] = (b.at, (t.x, t.y) if t is not None else None)
        return origArr(field, rng)

    FS._resolveArrival = arr
    rows = []
    code = {'complete': 'C', 'incomplete': 'I', 'interception': 'IN'}
    for i in range(n):
        rec.clear()
        rng = random.Random(777 * 1000003 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
        if o['outcome'] not in code or not rec.get('rel') or not rec.get('arr') or rec['arr'][1] is None:
            continue
        r = _row(rec['rel'], rec['arr'][0], rec['arr'][1], rec['secs'], code[o['outcome']])
        if r is not None:
            rows.append(r)
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 3000)
    else:
        nfl(int(a[1]) if len(a) > 1 else 17)
