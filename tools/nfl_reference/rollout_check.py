"""The rollout plays (`Boot`, `Sprint`) against the NFL's (`bdb_play_action.py`), on the same real-roster dropbacks as a
plain pass. NFL 2021: play-action rollouts sacked 2.7%, complete 71.0%, INT 1.4%, 6.82 yd a dropback (4.3% of dropbacks);
rollouts with no fake 1.4% / 57.4% / 1.5% / 3.52 (0.8%); a plain dropback 6.4% / 60.6% / 2.6% / 6.20.
Usage: python tools/nfl_reference/rollout_check.py N [plays...]   (run from the repo root)"""
import os
import sys
import random
import logging
import statistics as st
from multiprocessing import Pool


def _one(args):
    i, play = args
    logging.disable(50)
    sys.path.insert(0, '.')
    import realroster_check as RC
    import initiative as I
    rng = random.Random(4242 * 1000003 + i)
    call = RC.callPass
    if play:
        RC.callPass = lambda sit, _r: (play, 'medium')
    try:
        o, d, c, dep, _r, _q = RC.buildPass(rng)
    finally:
        RC.callPass = call
    r = I.resolve(o, d, c, dep, rng)
    out = r['outcome']
    yds = (((r.get('airYards') or 0) + (r.get('yac') or 0)) if out == 'complete' else (r.get('rushYards') or 0)
           if out == 'scramble' else -(r.get('sackYards') or 0) if out == 'sack' else 0.0)
    return out, yds, r.get('seconds'), r.get('target'), r.get('airYards')


def report(rows):
    n = len(rows)
    att = [r for r in rows if r[0] in ('complete', 'incomplete', 'interception', 'throwaway')]
    comp = [r for r in rows if r[0] == 'complete']
    return ('sack %4.1f%% | comp %4.1f%% | INT %3.1f%% | scramble %4.1f%% | throwaway %4.1f%% | yds/dropback %5.2f | '
            'time %.2f s | air %.1f yd' % (
                100 * sum(r[0] == 'sack' for r in rows) / n, 100 * len(comp) / max(1, len(att)),
                100 * sum(r[0] == 'interception' for r in att) / max(1, len(att)),
                100 * sum(r[0] == 'scramble' for r in rows) / n, 100 * sum(r[0] == 'throwaway' for r in rows) / n,
                sum(r[1] for r in rows) / n, st.mean(r[2] for r in rows if r[2]),
                st.mean([r[4] for r in comp if r[4] is not None] or [0.0])))


if __name__ == '__main__':
    n = int(sys.argv[1])
    plays = sys.argv[2:] or ['', 'Boot', 'Sprint']
    with Pool(4) as p:
        for play in plays:
            rows = p.map(_one, [(i, play) for i in range(n)], chunksize=25)
            print('%-9s %s' % (play or 'dropback', report(rows)), flush=True)
    print('NFL 2021  dropback 6.4 / 60.6 / 2.6 / 6.20 | PA rollout 2.7 / 71.0 / 1.4 / 6.82 | rollout 1.4 / 57.4 / 1.5 / 3.52')
