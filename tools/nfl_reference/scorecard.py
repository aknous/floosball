"""The fitting scorecard: the passing and running games against the NFL, one table (2026-10-14, the fitting stage; owner:
*"lets start with the main fitting stage"*).

NFL: 2021-23 regular season (nflverse play-by-play), computed once and cached (`nfl`). Sim: real-roster dropbacks
(`realroster_check.buildPass`) and carries (`realrun_check.carry`) through the full engine (`sim N`). The same reading on
both sides:
  dropbacks  -- sacked, scrambled (the sim's tuck): shares of all dropbacks
  aimed      -- every pass thrown (no sacks, spikes): aDOT, completion, interception, yards per attempt, and by air
                yards (the intended depth: nflverse `air_yards`, the sim's `aimYards`). ⚠️ THROWAWAYS: nflverse gives one
                an air-yards depth, so it cannot be told from any other incompletion and sits in the NFL's bands wherever it
                was thrown. The sim's have no aimed depth, so they count in the totals (completion, INT, Y/A) but not in
                the bands -- counted at the line, all 131 of 4,000 fell into 0-5 and read that band 8 points low. The
                sim's bands are therefore a point or two kind to it.
  YAC        -- per completion: mean, median, p90, the share of 10+
  runs       -- designed runs (no scrambles, kneels): yards per carry, stuffed (no gain or a loss), 20+, quartiles
Usage: python tools/nfl_reference/scorecard.py nfl | sim N [SEED]   (run from the repo root)"""
import os
import sys
import json
import random
import logging
import statistics as st
from multiprocessing import Pool

D = '/Users/andrew/Projects/floosball/data/datasets/pbp'
CACHE = '/Users/andrew/Projects/floosball/data/datasets/derived/scorecard_nfl_2021_23.json'
BANDS = ((-10, 0), (0, 5), (5, 10), (10, 15), (15, 20), (20, 30), (30, 99))


def _q(v, ps=(25, 50, 75, 90)):
    v = sorted(v)
    return {('p%d' % p): float(v[min(len(v) - 1, int(len(v) * p / 100))]) for p in ps}


def summarise(drops, aimed, comps, runs):
    """drops: outcome per dropback ('sack' / 'scramble' / 'aimed'); aimed: (air, complete, int, yards, yac or None);
    comps: yac per completion; runs: yards per designed run."""
    n = len(drops)
    out = {'dropbacks': n,
           'sack%': 100.0 * drops.count('sack') / n,
           'scramble%': 100.0 * drops.count('scramble') / n}
    m = len(aimed)
    out.update({'aimed': m, 'aDOT': st.mean(a[0] for a in aimed if a[0] is not None),
                'comp%': 100.0 * sum(a[1] for a in aimed) / m, 'INT%': 100.0 * sum(a[2] for a in aimed) / m,
                'Y/A': st.mean(a[3] for a in aimed)})
    for lo, hi in BANDS:
        g = [a for a in aimed if a[0] is not None and lo <= a[0] < hi]
        k = 'air %d-%s' % (lo, hi if hi < 90 else '+')
        if g:
            out[k] = {'share%': 100.0 * len(g) / sum(1 for a in aimed if a[0] is not None), 'comp%': 100.0 * sum(a[1] for a in g) / len(g),
                      'INT%': 100.0 * sum(a[2] for a in g) / len(g), 'Y/A': st.mean(a[3] for a in g),
                      'YAC': st.mean([a[4] for a in g if a[1] and a[4] is not None] or [0.0])}
    out['YAC'] = {'mean': st.mean(comps), '10+%': 100.0 * sum(y >= 10 for y in comps) / len(comps), **_q(comps, (50, 90))}
    out['runs'] = {'n': len(runs), 'ypc': st.mean(runs), 'stuffed%': 100.0 * sum(y <= 0 for y in runs) / len(runs),
                   '20+%': 100.0 * sum(y >= 20 for y in runs) / len(runs), **_q(runs)}
    return out


def nfl():
    import pandas as pd
    cols = ['qb_dropback', 'pass_attempt', 'sack', 'qb_scramble', 'air_yards', 'complete_pass', 'interception',
            'yards_gained', 'yards_after_catch', 'season_type', 'two_point_attempt', 'qb_spike', 'rush_attempt',
            'qb_kneel', 'pass_location']
    t = pd.concat([pd.read_csv(os.path.join(D, 'play_by_play_%d.csv.gz' % y), usecols=cols, low_memory=False)
                   for y in (2021, 2022, 2023)])
    t = t[(t['season_type'] == 'REG') & (t['two_point_attempt'] != 1)]
    db = t[(t['qb_dropback'] == 1) & (t['qb_spike'] != 1)]
    drops = []
    for r in db.itertuples():
        if r.sack == 1:
            drops.append('sack')
        elif r.qb_scramble == 1:
            drops.append('scramble')
        else:
            drops.append('aimed')
    a = db[(db['pass_attempt'] == 1) & (db['sack'] != 1) & db['air_yards'].notna()]
    aimed = list(zip(a['air_yards'], a['complete_pass'] == 1, a['interception'] == 1, a['yards_gained'].fillna(0),
                     [None if pd.isna(y) else y for y in a['yards_after_catch']]))
    comps = a[a['complete_pass'] == 1]['yards_after_catch'].dropna().tolist()
    r = t[(t['rush_attempt'] == 1) & (t['qb_scramble'] != 1) & (t['qb_kneel'] != 1)]
    out = summarise(drops, aimed, comps, r['yards_gained'].dropna().tolist())
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(out, open(CACHE, 'w'), indent=1)
    return out


def _pass(i_seed):
    i, seed = i_seed
    logging.disable(50)
    import realroster_check as RC
    import initiative
    rng = random.Random(seed * 1000003 + i)
    o, d, c, dep, _r, _q = RC.buildPass(rng)
    r = initiative.resolve(o, d, c, dep, rng)
    return (r['outcome'], r.get('aimYards'), r.get('airYards'), r.get('yac'))


def _run(i_seed):
    i, seed = i_seed
    logging.disable(50)
    import realrun_check as RC
    import initiative as I
    import field_state as FS
    rng = random.Random(seed * 1000003 + 7 + i)
    off, dfn = RC.carry(rng)
    gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
    return I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))['yards']


def sim(n, seed=4242):
    sys.path.insert(0, '.')
    with Pool(4) as p:
        ps = p.map(_pass, [(i, seed) for i in range(n)], chunksize=25)
        rs = p.map(_run, [(i, seed) for i in range(n)], chunksize=25)
    drops, aimed, comps = [], [], []
    for out, aim, air, yac in ps:
        if out == 'sack':
            drops.append('sack')
        elif out == 'scramble':
            drops.append('scramble')
        elif out == 'throwaway':
            drops.append('aimed')
            aimed.append((None, False, False, 0.0, None))     # in the totals, not the bands (above)
        elif out in ('complete', 'incomplete', 'interception') and aim is not None:
            drops.append('aimed')
            yards = ((air or 0.0) + (yac or 0.0)) if out == 'complete' else 0.0
            aimed.append((aim, out == 'complete', out == 'interception', yards, (yac or 0.0) if out == 'complete' else None))
            if out == 'complete':
                comps.append(yac or 0.0)
    return summarise(drops, aimed, comps, rs)


def table(nflS, simS):
    def row(name, a, b, fmt='%.2f'):
        print('  %-26s %9s %9s %+9.2f' % (name, fmt % a, fmt % b, b - a))
    print('  %-26s %9s %9s %9s' % ('', 'NFL', 'sim', 'gap'))
    print('DROPBACKS (%d sim)' % simS['dropbacks'])
    for k in ('sack%', 'scramble%'):
        row(k, nflS[k], simS[k], '%.1f')
    print('AIMED PASSES (%d sim)' % simS['aimed'])
    for k in ('aDOT', 'comp%', 'INT%', 'Y/A'):
        row(k, nflS[k], simS[k])
    for lo, hi in BANDS:
        k = 'air %d-%s' % (lo, hi if hi < 90 else '+')
        if k in nflS and k in simS:
            for m in ('share%', 'comp%', 'INT%', 'Y/A', 'YAC'):
                row('%-10s %s' % (k, m), nflS[k][m], simS[k][m])
    print('YAC PER COMPLETION')
    for k in ('mean', 'p50', 'p90', '10+%'):
        row(k, nflS['YAC'][k], simS['YAC'][k])
    print('DESIGNED RUNS (%d sim)' % simS['runs']['n'])
    for k in ('ypc', 'stuffed%', '20+%', 'p25', 'p50', 'p75', 'p90'):
        row(k, nflS['runs'][k], simS['runs'][k])


if __name__ == '__main__':
    if sys.argv[1] == 'nfl':
        print(json.dumps(nfl(), indent=1)[:2000])
    else:
        nflS = json.load(open(CACHE)) if os.path.exists(CACHE) else nfl()
        table(nflS, sim(int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 4242))
