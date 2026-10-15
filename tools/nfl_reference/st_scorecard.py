"""The kicking game against the NFL (2026-10-15; owner: *"before arsenals, we should revisit special teams skills and
plays"*). NFL: 2018-20 regular-season play-by-play -- the kickoff rules the sim plays (`kickoff.py`) -- punts from the
kicking team's own 10 to the opponent's 45 (the harness's range), field goals by distance, kickoffs. Sim: the real-roster
harnesses (`harnessPunt`, `harnessFieldGoal`, `harnessKickoff`) through `resolvePunt`, `resolveFieldGoal`,
`resolveKickoff`. Usage: python tools/nfl_reference/st_scorecard.py N   (run from the repo root)"""
import os
import sys
import json
import random
import logging
import statistics as st
from multiprocessing import Pool

D = '/Users/andrew/Projects/floosball/data/datasets/pbp'
CACHE = '/Users/andrew/Projects/floosball/data/datasets/derived/st_scorecard_nfl_2018_20.json'
FG_BANDS = ((18, 30), (30, 40), (40, 50), (50, 70))


def nfl():
    if os.path.exists(CACHE):
        return json.load(open(CACHE))
    import pandas as pd
    cols = ['season_type', 'play_type', 'yardline_100', 'kick_distance', 'return_yards', 'punt_blocked', 'punt_fair_catch',
            'touchback', 'punt_downed', 'punt_out_of_bounds', 'punt_inside_twenty', 'field_goal_result', 'return_touchdown',
            'fumble_lost', 'kickoff_attempt', 'punt_attempt', 'field_goal_attempt', 'kickoff_returner_player_id',
            'punt_returner_player_id', 'own_kickoff_recovery', 'kickoff_inside_twenty', 'desc']
    t = pd.concat([pd.read_csv(os.path.join(D, 'play_by_play_%d.csv.gz' % y), usecols=cols, low_memory=False)
                   for y in (2018, 2019, 2020)])
    t = t[t['season_type'] == 'REG']
    out = {}
    p = t[(t['punt_attempt'] == 1) & (t['yardline_100'] >= 45) & (t['yardline_100'] <= 90)]
    p = p[~p['desc'].str.contains('No Play', na=False)]
    n = len(p)
    ret = p[p['return_yards'].notna() & (p['punt_fair_catch'] != 1) & (p['touchback'] != 1) & (p['punt_downed'] != 1)
            & (p['punt_out_of_bounds'] != 1) & (p['punt_blocked'] != 1) & p['punt_returner_player_id'].notna()]
    gross = p[p['punt_blocked'] != 1]['kick_distance'].dropna()
    net = (p['kick_distance'].fillna(0) - p['return_yards'].fillna(0) - 20 * p['touchback'].fillna(0))[p['punt_blocked'] != 1]
    out['punt'] = {'n': n, 'gross': gross.mean(), 'net': net.mean(),
                   'returned%': 100 * len(ret) / n, 'fair catch%': 100 * (p['punt_fair_catch'] == 1).mean(),
                   'downed%': 100 * (p['punt_downed'] == 1).mean(), 'out of bounds%': 100 * (p['punt_out_of_bounds'] == 1).mean(),
                   'touchback%': 100 * (p['touchback'] == 1).mean(), 'blocked%': 100 * (p['punt_blocked'] == 1).mean(),
                   'yards a return': ret['return_yards'].mean(), 'return TD%': 100 * (p['return_touchdown'] == 1).mean(),
                   'inside 20%': 100 * (p['punt_inside_twenty'] == 1).mean()}
    f = t[t['field_goal_attempt'] == 1]
    f = f[~f['desc'].str.contains('No Play', na=False)]
    fg = {'n': len(f), 'blocked%': 100 * (f['field_goal_result'] == 'blocked').mean()}
    for lo, hi in FG_BANDS:
        b = f[(f['kick_distance'] >= lo) & (f['kick_distance'] < hi)]
        fg['made %d-%d%%' % (lo, hi - 1)] = 100 * (b['field_goal_result'] == 'made').mean()
        fg['blocked %d-%d%%' % (lo, hi - 1)] = 100 * (b['field_goal_result'] == 'blocked').mean()
    out['fg'] = fg
    k = t[(t['kickoff_attempt'] == 1) & ~t['desc'].str.contains('onside', case=False, na=False)]
    k = k[~k['desc'].str.contains('No Play', na=False)]
    kr = k[k['kickoff_returner_player_id'].notna() & (k['touchback'] != 1)]
    out['ko'] = {'n': len(k), 'touchback%': 100 * (k['touchback'] == 1).mean(), 'returned%': 100 * len(kr) / len(k),
                 'yards a return': kr['return_yards'].mean(), 'return TD%': 100 * (k['return_touchdown'] == 1).mean(),
                 'gross': k['kick_distance'].mean()}
    json.dump(out, open(CACHE, 'w'), indent=1)
    return out


def _one(args):
    kind, i = args
    logging.disable(50)
    import punt as PU
    import fieldgoal as FG
    import kickoff as KO
    rng = random.Random(9 * 1000003 + i)
    if kind == 'punt':
        k, r, los, hy = PU.harnessPunt(rng)
        o = PU.resolvePunt(k, r, rng, los=los, hashY=hy, fake=None)
        return kind, {x: o.get(x) for x in ('gross', 'net', 'outcome', 'returnYards', 'spotReal', 'landingReal')}
    if kind == 'fg':
        k, d, los, hy = FG.harnessFieldGoal(rng)
        o = FG.resolveFieldGoal(k, d, rng, los=los, hashY=hy)
        return kind, {'dist': o.get('distance'), 'outcome': o.get('outcome')}
    h = KO.harnessKickoff(rng)
    o = KO.resolveKickoff(h[0], h[1], rng)
    return kind, {x: o.get(x) for x in ('outcome', 'returnYards', 'touchdown', 'landingReal', 'startYardLine')}


def sim(n):
    with Pool(4) as p:
        rows = p.map(_one, [(k, i) for k in ('punt', 'fg', 'ko') for i in range(n)], chunksize=10)
    g = lambda kind: [o for k, o in rows if k == kind]
    P, F, K = g('punt'), g('fg'), g('ko')
    oc = lambda o: str(o.get('outcome') or '')
    blocked = [o for o in P if oc(o).startswith('blocked')]
    live = [o for o in P if not oc(o).startswith('blocked')]
    ret = [o for o in P if oc(o).startswith('return')]
    out = {'punt': {'n': len(P), 'gross': st.mean(o['gross'] for o in live if o['gross'] is not None),
                    'net': st.mean(o['net'] for o in live if o['net'] is not None),
                    'returned%': 100 * len(ret) / len(P), 'fair catch%': 100 * sum(oc(o).startswith('fair') for o in P) / len(P),
                    'downed%': 100 * sum(oc(o).startswith('downed') for o in P) / len(P),
                    'out of bounds%': 100 * sum('out of bounds' in oc(o) for o in P) / len(P),
                    'touchback%': 100 * sum('touchback' in oc(o) for o in P) / len(P),
                    'blocked%': 100 * len(blocked) / len(P),
                    'yards a return': st.mean((o['returnYards'] or 0) for o in ret) if ret else 0.0,
                    'return TD%': 100 * sum('touchdown' in oc(o) for o in P) / len(P),
                    'inside 20%': 100 * sum(o.get('spotReal') is not None and o['spotReal'] >= 80 and not oc(o).startswith('blocked')
                                            and 'touchback' not in oc(o) for o in P) / len(P)},
           'fg': {'n': len(F), 'blocked%': 100 * sum(oc(o).startswith('blocked') for o in F) / len(F)}}
    for lo, hi in FG_BANDS:
        b = [o for o in F if o['dist'] is not None and lo <= o['dist'] < hi]
        out['fg']['made %d-%d%%' % (lo, hi - 1)] = 100 * sum(oc(o) == 'good' for o in b) / max(1, len(b))
        out['fg']['blocked %d-%d%%' % (lo, hi - 1)] = 100 * sum(oc(o).startswith('blocked') for o in b) / max(1, len(b))
    kr = [o for o in K if oc(o).startswith('return')]
    out['ko'] = {'n': len(K), 'touchback%': 100 * sum(oc(o).startswith('touchback') for o in K) / len(K),
                 'returned%': 100 * len(kr) / len(K),
                 'yards a return': st.mean((o['returnYards'] or 0) for o in kr) if kr else 0.0,
                 'return TD%': 100 * sum(bool(o.get('touchdown')) for o in K) / len(K)}
    out['outcomes'] = {k: dict(__import__('collections').Counter(oc(o) for o in v).most_common(12)) for k, v in
                       (('punt', P), ('fg', F), ('ko', K))}
    return out


if __name__ == '__main__':
    sys.path.insert(0, '.')
    N, S = nfl(), sim(int(sys.argv[1]) if len(sys.argv) > 1 else 1000)
    for part in ('punt', 'fg', 'ko'):
        print('== %s  (NFL n %d, sim n %d)' % (part, N[part]['n'], S[part]['n']))
        for k, v in N[part].items():
            if k != 'n' and k in S[part]:
                print('  %-18s %7.2f %7.2f  %+6.2f' % (k, v, S[part][k], S[part][k] - v))
    print('sim outcomes:')
    for k, v in S['outcomes'].items():
        print(' ', k, v)
