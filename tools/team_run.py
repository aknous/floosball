"""Run the ball with REAL TEAMS, not a lucky dip from the league's player pool.

⚠️ `realrun_check.carry` DRAWS EACH SLOT INDEPENDENTLY (`rng.choice(P['RB'])`), so a carry is a
random back behind a random line against five unrelated defenders. That is the right control
for measuring a MECHANISM -- it averages the league out -- and it is the wrong test for whether
the sim produces FOOTBALL, because a real matchup is correlated: a good team is good at several
positions at once, and the interesting question is whether a strong front beats a weak one.

⚠️ AND THE PROJECT HAS PAID FOR THIS EXACT DISTINCTION BEFORE. `CLAUDE.md` records the sack
curve being tuned against "a synthetic harness of uniformly-seeded teams" whose matchup spread
"does not resemble a real league's" -- it reproduced neither the real mean nor the real tail and
ranked candidates differently. Same trap, one layer up: independent draws per SLOT wash out the
correlation between team-mates the same way uniform seeding washes out the correlation between
attributes.
"""
import collections
import random

import field_state as FS
import realroster_check as RR

P = RR.P


def _g(p, n, d=80.0):
    return float(p.get(n, d) or d)


def rosters():
    """{team_id: {position: [players]}} for every club in the league."""
    byTeam = collections.defaultdict(lambda: collections.defaultdict(list))
    for pos, pool in P.items():
        for p in pool:
            byTeam[p['team_id']][pos].append(p)
    return {t: v for t, v in byTeam.items()
            if all(v.get(k) for k in ('QB', 'RB', 'WR', 'TE'))}


def matchup(offTeam, defTeam, rng=None):
    """One club's offence against another club's defence, positions kept together."""
    rng = rng or random
    o, d = offTeam, defTeam
    offAttrs, offSpeeds = {}, {}
    wr = (o['WR'] + o['WR'])[:2]
    for slot, p in (('rb', o['RB'][0]), ('te', o['TE'][0]),
                    ('wr1', wr[0]), ('wr2', wr[1]), ('qb', o['QB'][0])):
        offAttrs[slot] = {'agility': _g(p, 'agility'), 'power': _g(p, 'power'),
                          'creativity': _g(p, 'creativity'), 'xFactor': _g(p, 'x_factor'),
                          'instinct': _g(p, 'instinct'), 'discipline': _g(p, 'discipline'),
                          'blocking': _g(p, 'blocking'), 'vision': _g(p, 'vision')}
        offSpeeds[slot] = _g(p, 'speed')
    # ⚠️ THE LINE IS THIS TEAM'S OWN, not the league's. Nameless by design, but a club's
    # blocking is a property OF THE CLUB -- drawing it from the pool is what makes a good
    # rushing team indistinguishable from a bad one.
    lineman = o['RB'][0]
    for slot in FS.OFFENSE_LINE:
        offAttrs[slot] = {'blocking': _g(lineman, 'blocking')}
        offSpeeds[slot] = 80.0
    defAttrs, defSpeeds = {}, {}
    for slot, pos, i in (('de', 'TE', 0), ('lb', 'RB', 0),
                         ('cb1', 'WR', 0), ('cb2', 'WR', 1), ('s', 'QB', 0)):
        pool = d[pos]
        p = pool[i % len(pool)]
        defAttrs[slot] = {'agility': _g(p, 'agility'), 'power': _g(p, 'power'),
                          'tackling': 0.5 * _g(p, 'power') + 0.3 * _g(p, 'speed')
                                      + 0.2 * _g(p, 'discipline'),
                          'discipline': _g(p, 'discipline'), 'instinct': _g(p, 'instinct'),
                          # ⚠️ see `realrun_check` -- a defender's temperament has to reach him.
                          'creativity': _g(p, 'creativity'), 'xFactor': _g(p, 'x_factor'),
                          'vision': _g(p, 'vision')}
        defSpeeds[slot] = _g(p, 'speed')
    front = d['TE'][0]
    for slot in FS.DEFENSE_LINE:
        defAttrs[slot] = {'agility': _g(front, 'agility'), 'power': _g(front, 'power'),
                          'tackling': 0.5 * _g(front, 'power') + 0.3 * _g(front, 'speed')
                                      + 0.2 * _g(front, 'discipline'),
                          'discipline': _g(front, 'discipline'),
                          'creativity': _g(front, 'creativity'),
                          'xFactor': _g(front, 'x_factor')}
        defSpeeds[slot] = _g(front, 'speed')
    return ({'attrs': offAttrs, 'speeds': offSpeeds},
            {'attrs': defAttrs, 'speeds': defSpeeds})


def runStrength(team):
    """A club's rushing quality, for ranking — the back and the blocking in front of him."""
    rb = team['RB'][0]
    return 0.5 * _g(rb, 'speed') + 0.3 * _g(rb, 'agility') + 0.2 * _g(rb, 'blocking')


def frontStrength(team):
    """A club's run defence — the front's power and the second level's tackling."""
    te, lb = team['TE'][0], team['RB'][0]
    return 0.5 * _g(te, 'power') + 0.3 * _g(lb, 'discipline') + 0.2 * _g(lb, 'speed')
