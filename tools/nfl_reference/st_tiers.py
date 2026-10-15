"""The kicking game by player tier (2026-10-15; owner: *"lets move on to the skills"*). As `tiers.py` does for the offense:
the same seeded kicks with ONE man's ratings set to a tier -- every rating he carries (and his speed), or only his mind
(`mental`) or only his body (`physical`), the rest at 80 -- so the only difference between rows is that man.
  k  -- the kicker (he punts and kicks off too): field goals by distance, punts, kickoffs; his skills re-assigned for
        his tier as the league would (`skills.assign`)
  kr -- the returner (the most explosive of wr1, wr2 and the back, as the harness picks him; the other two are held
        below him so he stays the returner): punts fielded, fair caught, muffed, yards; kick returns
Usage: python tools/nfl_reference/st_tiers.py k|kr N [all|mental|physical] [tiers...]   (run from the repo root)"""
import os
import sys
import random
import logging
import statistics as st
from multiprocessing import Pool

TIERS = (60.0, 70.0, 80.0, 90.0, 99.0)
PRESSURE = 0.0                   # the game's pressure on every kick, 0-1 (`--pressure P`)
MENTAL = ('instinct', 'focus', 'discipline', 'poise', 'vision', 'creativity', 'xFactor', 'pressureHandling')
# archetypes (`profile:NAME` in place of a tier): the body at 80, the mind a mix
PROFILES = {
    'average': {},
    'bold': {'creativity': 95, 'xFactor': 95, 'discipline': 60},       # fields it tight, runs it out deep
    'careful': {'creativity': 65, 'xFactor': 65, 'discipline': 95},    # fair-catches, kneels it
    'reader': {'vision': 95, 'instinct': 95},                          # reads the coverage right
    'blind': {'vision': 60, 'instinct': 60},
    'focused': {'focus': 95}, 'jittery': {'focus': 60},
}


def setTier(d, tier, group):
    if isinstance(tier, str):
        prof = PROFILES[tier.split(':', 1)[1]]
        for k, v in list(d.items()):
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                d[k] = float(prof.get(k, 80.0))
                if k == 'pressureHandling':
                    d[k] = max(-10.0, min(10.0, (d[k] - 80.0) / 2.0))
        return
    for k, v in list(d.items()):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            mind = k in MENTAL
            v = tier if group == 'all' or (group == 'mental') == mind else 80.0
            # `pressureHandling` is a signed nerve (-10..+10), not a rating: 60 -> -10, 80 -> 0, 99 -> +9.5
            d[k] = max(-10.0, min(10.0, (v - 80.0) / 2.0)) if k == 'pressureHandling' else v


def _kicker(team, tier, group, rng):
    import types
    import skills as SK
    setTier(team['attrs']['k'], tier, group)
    if group != 'mental' and not isinstance(tier, str):
        team['speeds']['k'] = tier
    a = team['attrs']['k']
    ns = types.SimpleNamespace(accuracy=a.get('accuracy', 80), legStrength=a.get('legStrength', 75),
                               agility=a.get('agility', 80), power=a.get('power', 80))
    team['skills'] = set(SK.assign(ns, 'K', tier if (group != 'mental' and not isinstance(tier, str)) else 80.0, 4242))


def _returner(team, tier, group):
    import field_state as FS
    ra = team['attrs']
    ret = max(('wr1', 'wr2', 'rb'), key=lambda s: FS.burstRating(ra[s].get('agility', 80.0), ra[s].get('power', 80.0)))
    setTier(ra[ret], tier, group)
    if group != 'mental' and not isinstance(tier, str):
        team['speeds'][ret] = tier
    elif isinstance(tier, str):
        team['speeds'][ret] = 80.0
    for s in ('wr1', 'wr2', 'rb'):
        if s != ret:
            for k in ('agility', 'power'):
                ra[s][k] = min(float(ra[s].get(k, 80.0)), float(ra[ret].get(k, 80.0)) - 1.0)


def _one(args):
    pos, tier, kind, i, group, pressure = args
    global PRESSURE
    PRESSURE = pressure
    logging.disable(50)
    import punt as PU
    import fieldgoal as FG
    import kickoff as KO
    rng = random.Random(9 * 1000003 + i)
    if kind == 'fg':
        k, d, los, hy = FG.harnessFieldGoal(rng)
        _kicker(k, tier, group, rng)
        k['pressure'] = PRESSURE
        o = FG.resolveFieldGoal(k, d, rng, los=los, hashY=hy)
        return kind, {'dist': o.get('distance'), 'outcome': str(o.get('outcome'))}
    if kind == 'punt':
        k, r, los, hy = PU.harnessPunt(rng)
        if pos == 'k':
            _kicker(k, tier, group, rng)
        else:
            _returner(r, tier, group)
        o = PU.resolvePunt(k, r, rng, los=los, hashY=hy, fake=None)
        return kind, {x: o.get(x) for x in ('gross', 'net', 'hang', 'returnYards', 'spotReal', 'puntType')} | \
            {'outcome': str(o.get('outcome'))}
    k, r = KO.harnessKickoff(rng)[:2]
    if pos == 'k':
        _kicker(k, tier, group, rng)
    else:
        _returner(r, tier, group)
    o = KO.resolveKickoff(k, r, rng)
    return kind, {'outcome': str(o.get('outcome')), 'returnYards': o.get('returnYards'), 'td': bool(o.get('touchdown')),
                  'start': o.get('startYardLine')}


def report(pos, rows, kinds=('fg', 'punt', 'ko')):
    g = lambda kind: [o for k, o in rows if k == kind]
    P, F, K = g('punt'), g('fg'), g('ko')
    live = [o for o in P if not o['outcome'].startswith('blocked')]
    ret = [o for o in P if o['outcome'].startswith('return')]
    kr = [o for o in K if o['outcome'].startswith('return')]
    pct = lambda xs, f: 100.0 * sum(1 for o in xs if f(o)) / max(1, len(xs))
    if pos == 'k' and kinds == ('fg',):
        fg = []
        for lo, hi in ((18, 30), (30, 40), (40, 50), (50, 70)):
            b = [o for o in F if o['dist'] is not None and lo <= o['dist'] < hi]
            fg.append('%3.0f' % pct(b, lambda o: o['outcome'] == 'good'))
        return 'FG made %s%% (18-29/30-39/40-49/50+), all %4.1f%%' % ('/'.join(fg), pct(F, lambda o: o['outcome'] == 'good'))
    if pos == 'k':
        fg = []
        for lo, hi in ((18, 30), (30, 40), (40, 50), (50, 70)):
            b = [o for o in F if o['dist'] is not None and lo <= o['dist'] < hi]
            fg.append('%3.0f' % pct(b, lambda o: o['outcome'] == 'good'))
        return ('FG made %s%% | punt gross %4.1f net %4.1f hang %3.1f in20 %4.1f%% oob %3.1f%% returned %4.1f%% | '
                'KO touchback %4.1f%%') % (
            '/'.join(fg), st.mean(o['gross'] for o in live if o['gross']), st.mean(o['net'] for o in live if o['net'] is not None),
            st.mean(o['hang'] for o in live if o['hang']),
            pct(P, lambda o: o['spotReal'] is not None and o['spotReal'] >= 80 and 'touchback' not in o['outcome']
                and not o['outcome'].startswith('blocked')),
            pct(P, lambda o: 'out of bounds' in o['outcome']), pct(P, lambda o: o['outcome'].startswith('return')),
            pct(K, lambda o: o['outcome'].startswith('touchback')))
    return ('punts fielded %4.1f%% fair %4.1f%% muffed %3.1f%% | %4.1f yd a punt return | kick returns %4.1f yd, '
            'p25 %2.0f p50 %2.0f p75 %2.0f, TD %3.1f%% of returns') % (
        pct(P, lambda o: o['outcome'].startswith('return')), pct(P, lambda o: o['outcome'].startswith('fair')),
        pct(P, lambda o: 'muff' in o['outcome']),
        st.mean((o['returnYards'] or 0) for o in ret) if ret else 0.0,
        st.mean((o['returnYards'] or 0) for o in kr) if kr else 0.0,
        *(sorted((o['returnYards'] or 0) for o in kr)[int(q * len(kr))] for q in (0.25, 0.5, 0.75)),
        pct(kr, lambda o: o['td']))


if __name__ == '__main__':
    sys.path.insert(0, '.')
    pos, n = sys.argv[1], int(sys.argv[2])
    rest = sys.argv[3:]
    pressure = 0.0
    if '--pressure' in rest:
        at = rest.index('--pressure')
        pressure = float(rest[at + 1])
        del rest[at:at + 2]
    kinds_ = None
    if '--fg' in rest:
        rest.remove('--fg')
        kinds_ = ('fg',)
    group = rest.pop(0) if rest and rest[0] in ('all', 'mental', 'physical') else 'all'
    tiers = [x if x.startswith('profile:') else float(x) for x in rest] or TIERS
    kinds = kinds_ or (('fg', 'punt', 'ko') if pos == 'k' else ('punt', 'ko'))
    with Pool(4) as p:
        for tier in tiers:
            rows = p.map(_one, [(pos, tier, kind, i, group, pressure) for kind in kinds for i in range(n)], chunksize=20)
            print('%-2s %-8s %-16s p%.1f | %s' % (pos, group, tier, pressure, report(pos, rows, kinds)), flush=True)
