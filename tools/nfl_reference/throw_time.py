"""How long the passer holds it before he throws, by how deep the throw goes -- NFL against the sim (owner, 2026-10-19,
the tier check: receivers -- the sim throws at 2.3 s where the NFL throws at 2.7-2.9, so the coverage has dropped less
when the ball arrives).

NFL: Big Data Bowl 2021 (2018, every pass play, the whole play): seconds from `ball_snap` to `pass_forward`, joined to
the 2018 play-by-play for the air yards; the dropback type (`typeDropback`) and play action from the play-by-play.
Sim: real-roster dropbacks (`realroster_check`), the first moment a ball is in the air (`FieldState.ball`), and the
throw's air yards. Per air-yard band: throws, and the time to throw (p25 / median / p75).
Usage: python tools/nfl_reference/throw_time.py N   (FLOOS_REGEN_BASES=1 for the base-drawn league)"""
import os
import sys
import glob
import random
import logging
import statistics as st
from multiprocessing import Pool

sys.path.insert(0, os.getcwd())
D21 = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
PBP = '/Users/andrew/Projects/floosball/data/datasets/pbp/play_by_play_2018.csv.gz'
BANDS = ((-10, 0), (0, 5), (5, 10), (10, 15), (15, 20), (20, 30), (30, 99))


def nfl():
    import pandas as pd
    t = []
    for path in sorted(glob.glob(os.path.join(D21, 'week*.csv'))):
        w = pd.read_csv(path, usecols=['gameId', 'playId', 'event', 'frameId'])
        w = w[w['event'].isin(['ball_snap', 'pass_forward'])].drop_duplicates(['gameId', 'playId', 'event'])
        t.append(w)
    t = pd.concat(t).pivot_table(index=['gameId', 'playId'], columns='event', values='frameId').dropna()
    t['secs'] = (t['pass_forward'] - t['ball_snap']) / 10.0
    p = pd.read_csv(PBP, usecols=['old_game_id', 'play_id', 'air_yards', 'pass_attempt', 'sack', 'qb_scramble'],
                    low_memory=False)
    p = p[(p['pass_attempt'] == 1) & (p['sack'] != 1) & p['air_yards'].notna()]
    p['gameId'] = p['old_game_id'].astype('int64')
    p['playId'] = p['play_id'].astype('int64')
    j = t.reset_index().merge(p[['gameId', 'playId', 'air_yards']], on=['gameId', 'playId'])
    j = j[(j['secs'] > 0.3) & (j['secs'] < 8.0)]
    return [(float(a), float(s)) for a, s in zip(j['air_yards'], j['secs'])]


def _one(i):
    logging.disable(50)
    import field_state as FS
    import realroster_check as RC
    import initiative
    if not getattr(FS.FieldState, '_throwSpied', False):
        step = FS.FieldState.step

        def spy(self, *a, **kw):
            out = step(self, *a, **kw)
            if self.ball is not None and FS.FieldState._thrown is None:
                FS.FieldState._thrown = self.clock
            return out
        FS.FieldState.step = spy
        FS.FieldState._throwSpied = True
    FS.FieldState._thrown = None
    rng = random.Random(4242 * 1000003 + i)
    o, d, c, dep, _r, _q = RC.buildPass(rng)
    r = initiative.resolve(o, d, c, dep, rng)
    if r['outcome'] in ('complete', 'incomplete', 'interception') and FS.FieldState._thrown is not None \
            and r.get('airYards') is not None:
        return (float(r['airYards']), float(FS.FieldState._thrown))
    return None


def table(label, rows):
    print(label)
    print('  air yards   throws   share    p25   median   p75')
    for lo, hi in BANDS:
        b = sorted(s for a, s in rows if lo <= a < hi)
        if len(b) < 10:
            continue
        q = lambda f: b[int(f * (len(b) - 1))]
        print('  %3d-%-3d   %6d   %5.1f%%   %4.2f   %4.2f   %4.2f' % (lo, hi, len(b), 100 * len(b) / len(rows), q(0.25),
                                                                q(0.5), q(0.75)))
    s = sorted(x for _a, x in rows)
    print('  all       %6d            %4.2f   %4.2f   %4.2f' % (len(s), s[len(s) // 4], s[len(s) // 2],
                                                           s[3 * len(s) // 4]))


if __name__ == '__main__':
    n = int(sys.argv[1])
    table('NFL 2018 (BDB 2021), snap to pass forward', nfl())
    with Pool(8) as p:
        rows = [r for r in p.map(_one, range(n), chunksize=50) if r is not None]
    table('sim, snap to the ball in the air', rows)
