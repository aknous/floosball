"""How open the target is when the ball leaves the passer's hand, by air yards and coverage -- NFL against the sim
(owner, 2026-10-20: *"coverage at medium depth"*). The sim's medium throws (10-15 air yards) complete ~8 points above the
NFL's, and its target is a yard more open at the release (median 3.4 yd against 2.4, `bdb_window.py`).

NFL: Big Data Bowl 2026 (2023 season; licensed, local reference only) -- the last input frame (the throw): the
'Targeted Receiver' and his nearest defender, the pass's air yards (`pass_length`), PFF's coverage (`team_coverage_type`,
man or zone) and the result. Sim: real-roster dropbacks (`realroster_check.buildPass`), at the release: the target and
his nearest defender, the aimed air yards, the coverage called.
Usage: python tools/nfl_reference/bdb2026_release_window.py nfl | sim N   (FLOOS_REGEN_BASES=1 for the base-drawn league)"""
import csv
import glob
import logging
import math
import os
import random
import statistics as st
import sys
from collections import defaultdict

sys.path.insert(0, os.getcwd())
D = '/Users/andrew/Projects/floosball/data/datasets/114239_nfl_competition_files_published_analytics_final'
BANDS = ((0, 5), (5, 10), (10, 15), (15, 20), (20, 99))
MAN = {'cover1', 'cover2man', 'cover0', 'COVER_1_MAN', 'COVER_0_MAN', 'COVER_2_MAN'}


def report(label, rows):
    print(label)
    for lo, hi in BANDS:
        for cov in ('all', 'man', 'zone'):
            g = [r for r in rows if lo <= r['air'] < hi and (cov == 'all' or r['cov'] == cov)]
            if len(g) < 20:
                continue
            s = sorted(r['sep'] for r in g)
            print('  air %2d-%-2s %-4s n %5d | separation at the release p25 %.1f p50 %.1f p75 %.1f | under 2 yd %3.0f%% | complete %3.0f%%' % (
                lo, hi if hi < 90 else '+', cov, len(g), s[len(s) // 4], s[len(s) // 2], s[3 * len(s) // 4],
                100 * sum(x < 2 for x in s) / len(s), 100 * sum(r['comp'] for r in g) / len(g)))
    wz = defaultdict(list)
    for r in rows:
        if 10 <= r['air'] < 20 and r['cov'] == 'zone':
            wz[r['who']].append(r)
    print('  zone, 10-20 air yd, the nearest defender at the release: ' + ' | '.join('%s %.0f%% at %.1f yd' % (
        k, 100 * len(v) / sum(len(x) for x in wz.values()), st.median(x['sep'] for x in v)) for k, v in sorted(wz.items(), key=lambda kv: -len(kv[1])) if len(v) >= 10))
    by = defaultdict(list)
    for r in rows:
        if 10 <= r['air'] < 15:
            by[r['type']].append(r)
    print('  10-15 air yd by coverage: ' + ' | '.join('%s n %d sep %.1f comp %.0f%%' % (
        k, len(v), st.median(x['sep'] for x in v), 100 * sum(x['comp'] for x in v) / len(v)) for k, v in sorted(by.items(), key=lambda kv: -len(kv[1])) if len(v) >= 20))


def nfl():
    sup = {(r['game_id'], r['play_id']): r for r in csv.DictReader(open(os.path.join(D, 'supplementary_data.csv')))}
    rows = []
    for path in sorted(glob.glob(os.path.join(D, 'train', 'input_2023_w*.csv'))):
        plays = defaultdict(list)
        for r in csv.DictReader(open(path)):
            plays[(r['game_id'], r['play_id'])].append(r)
        for k, fr in plays.items():
            s = sup.get(k)
            if s is None or s['pass_result'] not in ('C', 'I', 'IN') or s['pass_length'] in ('', 'NA'):
                continue
            last = max(int(r['frame_id']) for r in fr)
            at = [r for r in fr if int(r['frame_id']) == last]
            t = next((r for r in at if r['player_role'] == 'Targeted Receiver'), None)
            ds = [r for r in at if r['player_side'] == 'Defense']
            if t is None or not ds:
                continue
            dn = min(ds, key=lambda d: math.hypot(float(d['x']) - float(t['x']), float(d['y']) - float(t['y'])))
            sep = math.hypot(float(dn['x']) - float(t['x']), float(dn['y']) - float(t['y']))
            pos = dn['player_position']
            rows.append({'who': 'CB' if pos == 'CB' else 'S' if pos in ('FS', 'SS', 'S', 'DB') else 'LB' if 'LB' in pos else 'DL',
                         'air': float(s['pass_length']), 'sep': sep, 'comp': s['pass_result'] == 'C',
                         'cov': 'man' if s['team_coverage_man_zone'] == 'MAN_COVERAGE' else 'zone',
                         'type': s['team_coverage_type'] or '?'})
    report('NFL 2023 (BDB 2026)', rows)


def _one(i):
    logging.disable(logging.CRITICAL)
    import field_state as FS, initiative as I, realroster_check as RC
    rec = {}
    real = FS.FieldState.step

    def step(self, *a, **kw):
        if self.ball is not None and 'sep' not in rec and getattr(self.ball, 'to', None):
            r = self.get(self.ball.to)
            if r is not None:
                dn = min(self.side(FS.DEFENSE), key=lambda d: math.hypot(d.x - r.x, d.y - r.y))
                rec['sep'] = math.hypot(dn.x - r.x, dn.y - r.y)
                sl = dn.slot
                rec['who'] = ('CB' if sl.startswith('cb') else 'S' if sl.startswith('s') else 'LB' if sl.startswith('lb') else 'DL') + \
                    ':' + type(FS.liveObjective(dn)).__name__
        return real(self, *a, **kw)
    FS.FieldState.step = step
    try:
        rng = random.Random(9900001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
    finally:
        FS.FieldState.step = real
    if 'sep' not in rec or o['outcome'] not in ('complete', 'incomplete', 'interception') or o.get('aimYards') is None:
        return None
    cov = str(o.get('coverage'))
    return {'who': rec['who'], 'air': float(o['aimYards']), 'sep': rec['sep'], 'comp': o['outcome'] == 'complete',
            'cov': 'man' if cov in MAN else 'zone', 'type': cov}


if __name__ == '__main__':
    if sys.argv[1] == 'nfl':
        nfl()
    else:
        from multiprocessing import Pool
        with Pool(8) as p:
            report('sim', [r for r in p.map(_one, range(int(sys.argv[2])), chunksize=50) if r])
