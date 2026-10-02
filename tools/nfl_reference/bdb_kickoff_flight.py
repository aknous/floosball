"""NFL Big Data Bowl 2022: a deep kickoff's flight, for the launch speed and angle tracking cannot see directly.

Reference only -- licensed competition data, outside version control. As for the field goal (`bdb_fg_flight.py`): the
ground track's SHAPE carries the launch angle, and where and when the ball comes down pins the rest. Prints, for deep
kicks (PFF kickType D), the median ground distance from the tee at each tenth of a second; the ball's ground speed over
the first half second; when and where it comes down (PFF `kickoff_land`) and when and where it is caught
(`kick_received`); then fits launch speed and angle through the field goal's measured drag (`fieldgoal.flight`,
`FG_DRAG`) against the median track, the landings and the catches, with the kick moment as a free offset (the event
frame sits a little before the foot meets the ball, `bdb_fg_flight.py`).
Usage: python tools/nfl_reference/bdb_kickoff_flight.py [2018|2019|2020 ...]"""
import csv, collections, math, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))


def main(seasons):
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Kickoff'}
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    deep = {k for k in plays if pff.get(k, {}).get('kickType') == 'D'}
    track = collections.defaultdict(list)
    speed0, lands, catches = [], [], []
    for season in seasons:
        balls = collections.defaultdict(dict)
        with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
            for r in csv.DictReader(fh):
                if r['team'] != 'football':
                    continue
                k = (r['gameId'], r['playId'])
                if k in deep:
                    balls[k][int(r['frameId'])] = (float(r['x']), float(r['y']), r['event'])
        for k, fr in balls.items():
            kf = next((f for f in sorted(fr) if fr[f][2] == 'kickoff'), None)
            if kf is None:
                continue
            x0, y0 = fr[kf][0], fr[kf][1]
            endF = next((f for f in sorted(fr) if f > kf and fr[f][2] in ('kickoff_land', 'kick_received', 'touchback',
                                                                          'out_of_bounds')), None)
            for off in range(0, 60):
                p = fr.get(kf + off)
                if p is None or (endF is not None and kf + off > endF):
                    break
                track[off].append(math.hypot(p[0] - x0, p[1] - y0))
            p5 = fr.get(kf + 5)
            if p5 is not None:
                speed0.append(math.hypot(p5[0] - x0, p5[1] - y0) / 0.5)
            if endF is not None:
                e = fr[endF]
                d = math.hypot(e[0] - x0, e[1] - y0)
                if e[2] == 'kickoff_land':
                    lands.append(((endF - kf) / 10.0, d))
                elif e[2] == 'kick_received':
                    catches.append(((endF - kf) / 10.0, d))
    offs = [o for o in sorted(track) if len(track[o]) >= 50]
    med = {o: st.median(track[o]) for o in offs}
    print('deep kicks: median ground distance from the tee at each 0.1 s (n at 0: %d)' % len(track[0]))
    print('  ' + ' '.join('%.1f' % med[o] for o in offs))
    print('ground speed over the first 0.5 s: p25 %.1f p50 %.1f p75 %.1f' % tuple(
        sorted(speed0)[int(p * len(speed0))] for p in (0.25, 0.5, 0.75)))
    for name, v in (('lands (untouched)', lands), ('caught', catches)):
        if v:
            print('%-18s n=%4d  time p50 %.2f  distance p50 %.1f  (p25 %.1f p75 %.1f)' % (
                name, len(v), st.median(t for t, d in v), st.median(d for t, d in v),
                sorted(d for t, d in v)[len(v) // 4], sorted(d for t, d in v)[3 * len(v) // 4]))
    fit(med, lands, catches)


def fit(med, lands, catches):
    """Launch speed and angle through the field goal's drag, against the median track and the median landing and catch."""
    import fieldgoal as F
    landT, landD = (st.median(t for t, d in lands), st.median(d for t, d in lands)) if lands else (None, None)
    catchT, catchD = (st.median(t for t, d in catches), st.median(d for t, d in catches)) if catches else (None, None)
    best = None
    for v10 in range(380, 520, 5):
        v = v10 / 10.0
        for ang in range(36, 66):
            path = F.flight(0.0, 0.0, v, ang, 0.0, until=6.0)
            for lag10 in range(0, 3):               # the event frame sits up to 0.2 s before contact
                lag = lag10 / 10.0
                def at(t):
                    t = t - lag
                    if t <= 0:
                        return 0.0, F.FG_CONTACT_Z
                    p = next((p for p in path if p[0] >= t), path[-1])
                    return p[1], p[3]
                err = sum((at(o / 10.0)[0] - m) ** 2 for o, m in med.items() if o >= 3) / max(1, len(med))
                if landT is not None:
                    err += 4.0 * (path[-1][1] - landD) ** 2 + 40.0 * (path[-1][0] + lag - landT) ** 2
                if catchT is not None:
                    d, z = at(catchT)
                    err += 2.0 * (d - catchD) ** 2 + 4.0 * (z - 1.2) ** 2
                if best is None or err < best[0]:
                    best = (err, v, ang, lag, path[-1][1], path[-1][0])
    err, v, ang, lag, land, hang = best
    print('fit through FG_DRAG %.4f: launch %.1f yd/s at %d degrees (%.0f mph), event %.1f s before contact; '
          'lands %.1f yd after %.2f s' % (F.FG_DRAG, v, ang, v * 2.045, lag, land, hang))


if __name__ == '__main__':
    main(sys.argv[1:] or ['2018'])
