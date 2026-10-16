"""Play-action in the engine against the NFL's (`bdb_play_action.py`): the same real-roster dropbacks with the fake and
without it, and what the defense did with it.

Owner, 2026-10-16: *"we should also add some plays like play action ..."*. NFL 2021: play-action from the pocket 8.05 yd a
dropback against 6.20, sacks 7.2% against 6.4%, completion 60.7% against 60.6%. Reports sacks, completion, interceptions,
yards a dropback (completions' yards, scrambles' yards, sacks' losses), and how many defenders read run (`ReadPlay`).
Usage: python tools/nfl_reference/pa_check.py N   (run from the repo root)"""
import os
import sys
import random
import logging
from multiprocessing import Pool


def _one(args):
    i, pa = args
    logging.disable(50)
    sys.path.insert(0, '.')
    import realroster_check as RC
    import initiative as I
    import field_state as FS
    rng = random.Random(4242 * 1000003 + i)
    o, d, c, dep, _r, _q = RC.buildPass(rng)
    c = dict(c, playAction=pa)
    bit = [0]
    orig = FS.ReadPlay._live

    def spy(self, a, field):
        out = orig(self, a, field)
        if self.readAs == 'run' and not getattr(self, '_counted', False):
            self._counted = True
            bit[0] += 1
        return out
    FS.ReadPlay._live = spy
    try:
        r = I.resolve(o, d, c, dep, rng)
    finally:
        FS.ReadPlay._live = orig
    out = r['outcome']
    yds = 0.0
    if out == 'complete':
        yds = (r.get('airYards') or 0.0) + (r.get('yac') or 0.0)
    elif out == 'scramble':
        yds = r.get('rushYards') or 0.0
    elif out == 'sack':
        yds = -(r.get('sackYards') or 0.0)
    return out, yds, bit[0]


def report(rows):
    n = len(rows)
    att = [r for r in rows if r[0] in ('complete', 'incomplete', 'interception', 'throwaway')]
    return ('sack %4.1f%% | comp %4.1f%% | INT %3.1f%% | scramble %3.1f%% | yds/dropback %5.2f | read run %.2f men a play' % (
        100 * sum(r[0] == 'sack' for r in rows) / n, 100 * sum(r[0] == 'complete' for r in att) / max(1, len(att)),
        100 * sum(r[0] == 'interception' for r in att) / max(1, len(att)), 100 * sum(r[0] == 'scramble' for r in rows) / n,
        sum(r[1] for r in rows) / n, sum(r[2] for r in rows) / n))


if __name__ == '__main__':
    n = int(sys.argv[1])
    with Pool(4) as p:
        for pa in (False, True):
            rows = p.map(_one, [(i, pa) for i in range(n)], chunksize=25)
            print('%-12s %s' % ('play-action' if pa else 'dropback', report(rows)), flush=True)
    print('NFL 2021     dropback: sack 6.4%, comp 60.6%, 6.20 yd | play-action (pocket): sack 7.2%, comp 60.7%, 8.05 yd')
