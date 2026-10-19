"""Do players differ? The spread between players, NFL against the sim (2026-10-14; owner: *"I am concerned that it seems
like player attributes dont create variation in behavior. the reason I wanted to go towards this physical model is so
that we can see the actual difference between players by how they play"*).

NFL: 2021-23 regular season play-by-play, one row per player-season -- passers with 250+ dropbacks, rushers with 120+
designed carries. Sim: real-roster dropbacks and carries (`realroster_check`, `realrun_check`), one row per player over
the whole run. Each stat is reported as the spread BETWEEN players with the luck of each player's sample taken out:
true sd = sqrt(var of player means - mean of each player's sampling variance), so a season of 500 attempts and a sim
sample of 100 are compared on the same footing. The sim side also reads how a stat follows the player's own rating.
Usage: python tools/nfl_reference/player_spread.py nfl | sim N [SEED]   (run from the repo root)"""
import os
import sys
import json
import math
import random
import logging
import statistics as st
from collections import defaultdict
from multiprocessing import Pool

D = '/Users/andrew/Projects/floosball/data/datasets/pbp'
CACHE = '/Users/andrew/Projects/floosball/data/datasets/derived/player_spread_nfl_2021_23.json'


def spread(groups, stat, noiseVar):
    """groups: {player: [play values]}; stat(values) -> the player's figure; noiseVar(values) -> its sampling variance.
    Returns p10 / p50 / p90 of the players' figures and the true sd between them."""
    figs = [(stat(v), noiseVar(v)) for v in groups.values() if v]
    xs = sorted(f for f, _ in figs)
    if len(xs) < 4:
        return None
    obs = st.pvariance(xs)
    noise = st.mean(n for _, n in figs)
    return {'n': len(xs), 'p10': xs[len(xs) // 10], 'p50': xs[len(xs) // 2], 'p90': xs[9 * len(xs) // 10],
            'trueSd': math.sqrt(max(0.0, obs - noise)), 'obsSd': math.sqrt(obs)}


def rate(v):
    return sum(v) / len(v)


def rateNoise(v):
    p = rate(v)
    return p * (1.0 - p) / len(v)


def mean(v):
    return st.mean(v)


def meanNoise(v):
    return st.pvariance(v) / len(v) if len(v) > 1 else 0.0


def summarise(passers, rushers):
    """passers: {id: {'comp': [0/1 per attempt], 'int': [...], 'ya': [yards per attempt], 'sack': [0/1 per dropback]}};
    rushers: {id: [yards per carry]}."""
    out = {}
    for k, (stat, noise) in (('comp%', (rate, rateNoise)), ('INT%', (rate, rateNoise)), ('Y/A', (mean, meanNoise)),
                             ('sack%', (rate, rateNoise))):
        key = {'comp%': 'comp', 'INT%': 'int', 'Y/A': 'ya', 'sack%': 'sack'}[k]
        out['QB ' + k] = spread({p: d[key] for p, d in passers.items()}, stat, noise)
    out['RB ypc'] = spread(rushers, mean, meanNoise)
    return out


def nfl():
    import pandas as pd
    cols = ['season', 'season_type', 'two_point_attempt', 'qb_dropback', 'qb_spike', 'passer_player_id', 'pass_attempt',
            'sack', 'qb_scramble', 'complete_pass', 'interception', 'yards_gained', 'air_yards', 'rush_attempt',
            'rusher_player_id', 'qb_kneel']
    t = pd.concat([pd.read_csv(os.path.join(D, 'play_by_play_%d.csv.gz' % y), usecols=cols, low_memory=False)
                   for y in (2021, 2022, 2023)])
    t = t[(t['season_type'] == 'REG') & (t['two_point_attempt'] != 1)]
    passers = defaultdict(lambda: {'comp': [], 'int': [], 'ya': [], 'sack': []})
    db = t[(t['qb_dropback'] == 1) & (t['qb_spike'] != 1) & (t['qb_scramble'] != 1) & t['passer_player_id'].notna()]
    for r in db.itertuples():
        d = passers[(r.season, r.passer_player_id)]
        d['sack'].append(1 if r.sack == 1 else 0)
        if r.pass_attempt == 1 and r.sack != 1:
            d['comp'].append(1 if r.complete_pass == 1 else 0)
            d['int'].append(1 if r.interception == 1 else 0)
            d['ya'].append(0.0 if math.isnan(r.yards_gained) else float(r.yards_gained))
    passers = {k: v for k, v in passers.items() if len(v['sack']) >= 250}
    rushers = defaultdict(list)
    ru = t[(t['rush_attempt'] == 1) & (t['qb_scramble'] != 1) & (t['qb_kneel'] != 1) & t['rusher_player_id'].notna()]
    for r in ru.itertuples():
        if not math.isnan(r.yards_gained):
            rushers[(r.season, r.rusher_player_id)].append(float(r.yards_gained))
    rushers = {k: v for k, v in rushers.items() if len(v) >= 120}
    out = summarise(passers, rushers)
    out.update(nflReceiversAndRushers())
    json.dump(out, open(CACHE, 'w'), indent=1)
    return out


def nflReceiversAndRushers():
    """(owner, 2026-10-18, the tier check: *"yes start with the NFL spreads"*) Receivers with 60+ targets a season and
    an average depth of target of 4+ air yards (the play-by-play has no positions; that leaves the backs out): catch
    rate, yards per target, YAC per catch. Pass rushers with 15+ quarterback hits a season (the regulars): sacks (a half
    sack as half) per dropback by the offenses his team faced -- a proxy, since snap counts are not here."""
    import pandas as pd
    cols = ['season', 'season_type', 'two_point_attempt', 'qb_dropback', 'qb_spike', 'pass_attempt', 'sack', 'qb_scramble',
            'complete_pass', 'yards_gained', 'air_yards', 'yards_after_catch', 'receiver_player_id', 'defteam',
            'sack_player_id', 'half_sack_1_player_id', 'half_sack_2_player_id', 'qb_hit_1_player_id', 'qb_hit_2_player_id']
    t = pd.concat([pd.read_csv(os.path.join(D, 'play_by_play_%d.csv.gz' % y), usecols=cols, low_memory=False)
                   for y in (2021, 2022, 2023)])
    t = t[(t['season_type'] == 'REG') & (t['two_point_attempt'] != 1)]
    rec = defaultdict(lambda: {'catch': [], 'ypt': [], 'yac': [], 'air': []})
    tg = t[(t['pass_attempt'] == 1) & (t['sack'] != 1) & t['receiver_player_id'].notna()]
    for r in tg.itertuples():
        d = rec[(r.season, r.receiver_player_id)]
        c = 1 if r.complete_pass == 1 else 0
        d['catch'].append(c)
        d['ypt'].append(0.0 if math.isnan(r.yards_gained) else float(r.yards_gained))
        if not math.isnan(r.air_yards):
            d['air'].append(float(r.air_yards))
        if c and not math.isnan(r.yards_after_catch):
            d['yac'].append(float(r.yards_after_catch))
    rec = {k: v for k, v in rec.items() if len(v['catch']) >= 60 and v['air'] and st.mean(v['air']) >= 4.0}
    out = {'WR catch%': spread({k: v['catch'] for k, v in rec.items()}, rate, rateNoise),
           'WR yds/target': spread({k: v['ypt'] for k, v in rec.items()}, mean, meanNoise),
           'WR YAC/catch': spread({k: v['yac'] for k, v in rec.items()}, mean, meanNoise)}
    db = t[(t['qb_dropback'] == 1) & (t['qb_spike'] != 1)]
    faced = db.groupby(['season', 'defteam']).size().to_dict()
    hits, sacks, team = defaultdict(int), defaultdict(float), {}
    for r in db.itertuples():
        for pid, w in ((r.sack_player_id, 1.0), (r.half_sack_1_player_id, 0.5), (r.half_sack_2_player_id, 0.5)):
            if isinstance(pid, str):
                sacks[(r.season, pid)] += w
                team[(r.season, pid)] = r.defteam
        for pid in (r.qb_hit_1_player_id, r.qb_hit_2_player_id):
            if isinstance(pid, str):
                hits[(r.season, pid)] += 1
                team.setdefault((r.season, pid), r.defteam)
    rush = {}
    for k, h in hits.items():
        if h >= 15 and k in team:
            n = faced.get((k[0], team[k]), 0)
            if n:
                s = sacks.get(k, 0.0)
                rush[k] = [1.0] * int(round(s)) + [0.0] * (n - int(round(s)))
    out['DE sacks/dropback'] = spread(rush, rate, rateNoise)
    return out


def _pass(args):
    i, seed = args
    logging.disable(50)
    import realroster_check as RC
    import initiative
    rng = random.Random(seed * 1000003 + i)
    o, d, c, dep, _r, qb = RC.buildPass(rng)
    r = initiative.resolve(o, d, c, dep, rng)
    tgt = r.get('target')
    rec = (c.get('receivers') or {}).get(tgt) if tgt in ('wr1', 'wr2', 'wr3', 'te') else None
    return (qb.get('player_id'), float(qb.get('overall_rating') or 0.0), float(qb.get('accuracy') or 0.0),
            r['outcome'], (r.get('airYards') or 0.0) + (r.get('yac') or 0.0),
            rec.get('pid') if rec else None, r.get('yac'),
            (d.get('attrs') or {}).get('de', {}).get('pid'), r.get('sackedBy') == 'de')


def _run(args):
    i, seed = args
    logging.disable(50)
    import realrun_check as RR
    import initiative as I
    import field_state as FS
    rng = random.Random(seed * 1000003 + 7 + i)
    off, dfn = RR.carry(rng)
    rb = off['attrs']['rb']
    who = (round(rb.get('agility', 0), 2), round(rb.get('power', 0), 2), round(rb.get('vision', 0), 2))
    gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
    y = I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))['yards']
    return (who, (rb.get('agility', 80) + rb.get('power', 80) + rb.get('vision', 80)) / 3.0, y)


def corr(xs, ys):
    mx, my = st.mean(xs), st.mean(ys)
    sx, sy = math.sqrt(sum((x - mx) ** 2 for x in xs)), math.sqrt(sum((y - my) ** 2 for y in ys))
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy) if sx > 0 and sy > 0 else float('nan')


def sim(n, seed=4242):
    sys.path.insert(0, '.')
    with Pool(4) as p:
        ps = p.map(_pass, [(i, seed) for i in range(n)], chunksize=25)
        rs = p.map(_run, [(i, seed) for i in range(n)], chunksize=25)
    passers = defaultdict(lambda: {'comp': [], 'int': [], 'ya': [], 'sack': [], 'rating': 0.0, 'acc': 0.0})
    receivers = defaultdict(lambda: {'catch': [], 'ypt': [], 'yac': []})
    ends = defaultdict(list)
    for pid, rating, acc, out, yards, rpid, yac, dePid, deSack in ps:
        if dePid is not None:
            ends[dePid].append(1 if deSack else 0)
        if rpid is not None and out in ('complete', 'incomplete', 'interception'):
            w = receivers[rpid]
            w['catch'].append(1 if out == 'complete' else 0)
            w['ypt'].append(yards if out == 'complete' else 0.0)
            if out == 'complete':
                w['yac'].append(yac or 0.0)
        d = passers[pid]
        d['rating'], d['acc'] = rating, acc
        if out == 'scramble':
            continue
        d['sack'].append(1 if out == 'sack' else 0)
        if out in ('complete', 'incomplete', 'interception', 'throwaway'):
            d['comp'].append(1 if out == 'complete' else 0)
            d['int'].append(1 if out == 'interception' else 0)
            d['ya'].append(yards if out == 'complete' else 0.0)
    rushers, rbRating = defaultdict(list), {}
    for who, rating, y in rs:
        rushers[who].append(y)
        rbRating[who] = rating
    out = summarise(passers, rushers)
    # (owner, 2026-10-19, the tier check: receivers) wide receivers and tight ends with 40+ targets in the run
    rec = {k: v for k, v in receivers.items() if len(v['catch']) >= 40}
    out['WR catch%'] = spread({k: v['catch'] for k, v in rec.items()}, rate, rateNoise)
    out['WR yds/target'] = spread({k: v['ypt'] for k, v in rec.items()}, mean, meanNoise)
    out['WR YAC/catch'] = spread({k: v['yac'] for k, v in rec.items()}, mean, meanNoise)
    # (owner, 2026-10-19, the tier check: the edge rusher) the named end's own sacks per dropback he rushed
    out['DE sacks/dropback'] = spread({k: v for k, v in ends.items() if len(v) >= 100}, rate, rateNoise)
    q = [d for d in passers.values() if len(d['comp']) >= 20]
    out['follows rating'] = {
        'QB comp% ~ accuracy': corr([d['acc'] for d in q], [rate(d['comp']) for d in q]),
        'QB Y/A ~ overall': corr([d['rating'] for d in q], [mean(d['ya']) for d in q]),
        'QB INT% ~ overall': corr([d['rating'] for d in q], [rate(d['int']) for d in q]),
        'RB ypc ~ agility/power/vision': corr([rbRating[k] for k in rushers], [mean(v) for v in rushers.values()]),
        'sample per QB / RB': (st.mean(len(d['comp']) for d in q), st.mean(len(v) for v in rushers.values()))}
    return out


def table(nflS, simS):
    print('  %-12s | %-34s | %-34s' % ('', 'NFL  p10 / p50 / p90   true sd', 'sim  p10 / p50 / p90   true sd'))
    for k in ('QB comp%', 'QB Y/A', 'QB INT%', 'QB sack%', 'RB ypc', 'WR catch%', 'WR yds/target', 'WR YAC/catch',
              'DE sacks/dropback'):
        a, b = nflS.get(k), simS.get(k)
        pct = k.endswith('%') or k.endswith('/dropback')
        f = (lambda x: '%5.1f' % (100 * x)) if pct else (lambda x: '%5.2f' % x)
        cell = lambda s: ('%s %s %s   %s' % (f(s['p10']), f(s['p50']), f(s['p90']), f(s['trueSd']))) if s else '-'
        print('  %-12s | %-34s | %-34s' % (k, cell(a), cell(b)))
    for k, v in simS['follows rating'].items():
        print('  sim: %-32s %s' % (k, ('%+.2f' % v) if isinstance(v, float) else ('%.0f / %.0f' % v)))


if __name__ == '__main__':
    if sys.argv[1] == 'nfl':
        print(json.dumps(nfl(), indent=1))
    else:
        nflS = json.load(open(CACHE)) if os.path.exists(CACHE) else nfl()
        table(nflS, sim(int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 4242))
