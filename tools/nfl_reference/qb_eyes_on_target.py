"""How long the passer has been on his man when he lets it go -- NFL against the sim (owner, 2026-10-19, the tier check:
the safety). The NFL's deep safeties drift toward the throw from ~0.6 s before it (`bdb2026_safety_slide.py`); the sim's
do not move, and widening their read of the passer's eyes did not help -- the cue may not be there to read.

NFL: Big Data Bowl 2026 (2023, every frame to the throw): the passer's orientation (`o`) within `FACING_DEGREES` of the
line to the targeted receiver (`player_to_predict`), and how long it has been so, unbroken, at the last frame. A body's
orientation, not his eyes -- the nearest the tracking comes. Sim: real-roster dropbacks (`realroster_check`), how long
his eyes (`Passer.eyes`) had been on the man the ball went to when it left his hand.
Usage: python tools/nfl_reference/qb_eyes_on_target.py N   (FLOOS_REGEN_BASES=1 for the base-drawn league)"""
import glob
import logging
import math
import os
import random
import statistics as st
import sys
from multiprocessing import Pool

sys.path.insert(0, os.getcwd())
D = '/Users/andrew/Projects/floosball/data/datasets/114239_nfl_competition_files_published_analytics_final'
FACING_DEGREES = 30.0


def nfl():
    import pandas as pd
    out = []
    for path in sorted(glob.glob(os.path.join(D, 'train', 'input_2023_w0[1-6].csv'))):
        t = pd.read_csv(path, usecols=['game_id', 'play_id', 'frame_id', 'player_position', 'player_to_predict',
                                       'player_role', 'x', 'y', 'o'])
        for (_g, _p), play in t.groupby(['game_id', 'play_id']):
            qb = play[play['player_position'] == 'QB'].sort_values('frame_id')
            tgt = play[play['player_role'] == 'Targeted Receiver']
            if qb.empty or tgt.empty:
                continue
            tg = tgt.set_index('frame_id')
            run = 0
            for r in qb.iloc[::-1].itertuples():
                if r.frame_id not in tg.index:
                    break
                tx, ty = float(tg.loc[r.frame_id, 'x']), float(tg.loc[r.frame_id, 'y'])
                # tracking `o`: 0 deg is +y, clockwise
                want = math.degrees(math.atan2(tx - r.x, ty - r.y)) % 360.0
                off = abs((float(r.o) - want + 180.0) % 360.0 - 180.0)
                if off > FACING_DEGREES:
                    break
                run += 1
            out.append(run / 10.0)
    return out


def _one(i):
    logging.disable(50)
    import field_state as FS
    import realroster_check as RC
    import initiative
    rec = {}
    if not getattr(FS.FieldState, '_eyesSpied', False):
        step = FS.FieldState.step

        def spy(self, *a, **kw):
            q = self.get('qb')
            job = getattr(q, 'objective', None) if q is not None else None
            if self.ball is None and job is not None and hasattr(job, 'eyes'):
                FS.FieldState._eyes = (job.eyes, getattr(job, 'shownSince', None), self.clock)
            return step(self, *a, **kw)
        FS.FieldState.step = spy
        FS.FieldState._eyesSpied = True
    FS.FieldState._eyes = None
    rng = random.Random(4242 * 1000003 + i)
    o, d, c, dep, _r, _q = RC.buildPass(rng)
    r = initiative.resolve(o, d, c, dep, rng)
    e = FS.FieldState._eyes
    if r['outcome'] not in ('complete', 'incomplete', 'interception') or e is None or e[1] is None:
        return None
    return (e[2] - e[1]) if e[0] == r.get('target') else 0.0


def table(label, xs):
    xs = sorted(xs)
    q = lambda f: xs[int(f * (len(xs) - 1))]
    print('%s: %d throws | on his man when he lets it go: p25 %.2f  median %.2f  p75 %.2f s | under 0.3 s %2.0f%%, '
          '0.6 s+ %2.0f%%' % (label, len(xs), q(0.25), q(0.5), q(0.75), 100 * sum(x < 0.3 for x in xs) / len(xs),
                             100 * sum(x >= 0.6 for x in xs) / len(xs)))


if __name__ == '__main__':
    table('NFL 2023, facing his target', nfl())
    with Pool(8) as p:
        rows = [x for x in p.map(_one, range(int(sys.argv[1])), chunksize=50) if x is not None]
    table('sim, eyes on his target', rows)
