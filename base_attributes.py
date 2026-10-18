"""Base attributes: a player is drawn as a few bases, and the skills everything reads are drawn from them.

Design: `docs/BASE_ATTRIBUTES_DESIGN.md` (owner, 2026-10-18). Generation used to give every player one physical seed and one
mental seed and draw every attribute within a few points of its seed, so a back's speed, agility and power correlated
0.9 -- a good player was good at everything, and the spread between players in the engine was about twice the NFL's.
The NFL combine within position: speed ~ agility +0.3-0.5, speed ~ strength slightly negative (through weight).

Here, from a body talent and a mind talent (independent, as before):
  body bases  Speed, Quickness, Strength, Coordination  -- each its talent plus its own deviation, mixed by the talent
              link `r` (`BASE_TALENT_LINK`: 1 is the old one-number player, 0 independent bases); and Size, a base of
              build rather than ability, drawn without the talent
  mind bases  Reading, Composure, Daring
and each skill is a weighted mix of bases plus a small deviation of its own (`SKILL_OWN_SD`), on the attribute scale.
Behind `BASE_ATTRIBUTES` (off): the old generation stays the default until the measured league is agreed.
"""
import math
import os

import numpy as np

BASE_ATTRIBUTES = os.environ.get('FLOOS_BASE_ATTRIBUTES', '0') not in ('0', 'False')
# 0.20 (owner, 2026-10-18): swept 0.20 / 0.35 / 0.50 on the regenerated league -- 0.20 lands on the combine's speed ~ power
# and agility ~ power (backs -0.11 / +0.02 against -0.13 / -0.05) and the closest spread between backs (true sd 0.42
# yards a carry against the NFL's 0.37; 0.51 / 0.46 at the others)
BASE_TALENT_LINK = float(os.environ.get('FLOOS_BASE_LINK', '0.20'))    # correlation between two bases of a group
BASE_MEAN = 78.0                 # `constants.GEN_TRUESKILL_MEAN`: the league's level does not move
BASE_SD = float(os.environ.get('FLOOS_BASE_SD', '10.0'))               # each base's spread across players (to be widened)
SKILL_OWN_SD = 3.0               # a skill's own deviation from its bases (the old within-player spread)
SIZE_SPEED = 0.25                # rating points of speed lost per point of size above the mean (heavier is slower)
SIZE_AGILITY = 0.20              # ...and of agility
SKILL_FLOOR, SKILL_CEIL = 60.0, 100.0

BODY = ('Speed', 'Quickness', 'Strength', 'Coordination')
MIND = ('Reading', 'Composure', 'Daring')


def _z(value, mean=BASE_MEAN, sd=BASE_SD):
    return (float(value) - mean) / sd


def drawBases(bodyTalent, mindTalent, rng, link=None, sd=None):
    """A player's bases from his two talents (attribute scale), drawn with `rng` (a numpy Generator)."""
    r = BASE_TALENT_LINK if link is None else link
    s = BASE_SD if sd is None else sd
    a, b = math.sqrt(max(0.0, min(1.0, r))), math.sqrt(max(0.0, 1.0 - r))
    out = {}
    for group, talent in ((BODY, bodyTalent), (MIND, mindTalent)):
        zt = _z(talent)
        for name in group:
            out[name] = BASE_MEAN + s * (a * zt + b * float(rng.standard_normal()))
    out['Size'] = BASE_MEAN + s * float(rng.standard_normal())       # build, not ability: no talent in it
    return out


def skillsFromBases(bases, rng):
    """The skills the engine and the game read, from the bases: {skill: value}, clipped to the attribute range."""
    S, Q, St, C, Z = (bases[k] for k in ('Speed', 'Quickness', 'Strength', 'Coordination', 'Size'))
    R, Co, D = bases['Reading'], bases['Composure'], bases['Daring']
    big = Z - BASE_MEAN
    raw = {
        'speed': S - SIZE_SPEED * big,
        'agility': 0.9 * Q + 0.1 * S - SIZE_AGILITY * big,     # (0.8 / 0.2: speed ~ agility +0.56 for backs, combine +0.31)
        'power': 0.7 * St + 0.3 * Z,
        'hands': C,
        'reach': 0.7 * Z + 0.3 * C,
        'armStrength': 0.6 * St + 0.4 * C,
        'accuracy': C,
        'legStrength': 0.7 * St + 0.3 * C,
        'instinct': R,
        'focus': Co,
        'creativity': D,
        'discipline': Co - 0.3 * (D - BASE_MEAN),      # the bold are less disciplined: the gunslinger falls out
    }
    return {k: float(np.clip(v + SKILL_OWN_SD * float(rng.standard_normal()), SKILL_FLOOR, SKILL_CEIL))
            for k, v in raw.items()}


def drawSkills(bodyTalent, mindTalent, rng, link=None, sd=None):
    """Bases and skills for a new player (`floosball_player.PlayerAttributes.getPlayerAttributes`)."""
    bases = drawBases(bodyTalent, mindTalent, rng, link, sd)
    return bases, skillsFromBases(bases, rng)


# ── regenerating an existing player (the migration's method, and the harness's test league) ───────────────────────────
BODY_SKILLS_BY_POSITION = {
    'QB': ('arm_strength', 'accuracy', 'agility', 'speed', 'power', 'hands', 'reach'),
    'RB': ('speed', 'agility', 'power', 'hands', 'reach'),
    'WR': ('speed', 'agility', 'power', 'hands', 'reach'),
    'TE': ('speed', 'agility', 'power', 'hands', 'reach'),
    'K': ('leg_strength', 'accuracy', 'agility', 'speed', 'power', 'hands', 'reach'),
}
MIND_SKILLS = ('instinct', 'focus', 'creativity', 'discipline')
_COLUMN = {'armStrength': 'arm_strength', 'legStrength': 'leg_strength'}


def talentsOf(row, position):
    """His body and mind talents, fitted from his current skills (database columns): their means."""
    body = [float(row[k]) for k in BODY_SKILLS_BY_POSITION.get(position, BODY_SKILLS_BY_POSITION['RB'])
            if row.get(k) not in (None, 0, 0.0)]
    mind = [float(row[k]) for k in MIND_SKILLS if row.get(k) not in (None, 0, 0.0)]
    return (sum(body) / len(body) if body else BASE_MEAN), (sum(mind) / len(mind) if mind else BASE_MEAN)


def regenerateRow(row, position, playerId, link=None, sd=None):
    """A copy of a database attribute row with its skills redrawn from bases (seeded by his id, so reproducible), and the
    attributes derived from them recomputed the way `floosball_player` derives them. Position-only columns stay off for
    the positions that never had them (accuracy / arm for QB and K only, leg for K only)."""
    rng = np.random.default_rng(1000003 * int(playerId) + 7919)
    bt, mt = talentsOf(row, position)
    bases, skills = drawSkills(bt, mt, rng, link, sd)
    out = dict(row)
    for k, v in skills.items():
        col = _COLUMN.get(k, k)
        if col in ('arm_strength',) and position != 'QB':
            continue
        if col == 'accuracy' and position not in ('QB', 'K'):
            continue
        if col == 'leg_strength' and position != 'K':
            continue
        out[col] = round(v)
    pm = (out['instinct'] + out['creativity']) / 2.0
    xf = min(100.0, ((out['focus'] * 1.8) + (out['discipline'] * 1.2)) / 3.0
             + (float(out.get('confidence_modifier') or 0) * 2.2) + (float(out.get('determination_modifier') or 0) * 1.2) / 3.0
             + float(out.get('luck_modifier') or 0))
    out['play_making_ability'] = round(pm)
    out['x_factor'] = round(xf)
    out['route_running'] = round(((out['speed'] * 1.2) + out['agility'] + (xf * 0.8) + pm) / 4.0)
    out['vision'] = round((out['discipline'] + out['instinct'] + out['focus']) / 3.0)
    out['blocking'] = round(((out['power'] * 1.2) + (xf * 0.8)) / 2.0)
    out['overall_rating'] = round(overallRating(out, position))
    out['bases'] = bases
    out['size'] = bases['Size']               # his build, which the engine weighs him by (`field_state.Actor.mass`)
    return out


def overallRating(row, position):
    """`floosball_player`'s offensive overall: (skill x 3 + playMaking + xFactor) / 5, skill by position."""
    g = lambda k: float(row.get(k) or 0.0)
    skill = {
        'QB': (g('arm_strength') * 1.2 + g('accuracy') * 1.3 + g('agility') * 0.5) / 3.0,
        'RB': (g('speed') * 0.7 + g('power') * 1.3 + g('agility')) / 3.0,
        'WR': (g('speed') * 0.7 + g('hands') * 1.5 + g('agility') * 0.8) / 3.0,
        'TE': (g('power') * 1.3 + g('hands') + g('agility') * 0.7) / 3.0,
        'K': (g('leg_strength') + g('accuracy')) / 2.0,
    }.get(position, 0.0)
    return (skill * 3.0 + g('play_making_ability') + g('x_factor')) / 5.0


# ⚠️ THE RATING IS STRETCHED BACK TO TODAY'S SPREAD (owner, 2026-10-18: *"stretch the rating"*): (centre, today's centre,
# factor) per position, on the player rating tiers / cards / the front office read, measured on 1,500 new players a
# position from today's generator against base generation (unstretched), the same seeds. ⚠️ Measured on the existing
# league's OFFENSIVE overall the factors came out 1.3-1.6 and stretched new players past today's spread (sd 9.4 against
# 6.9 for QBs): the player rating averages offence and defence and spreads less. Re-measure whenever the talent link or
# the base spread moves.
RATING_STRETCH = {'QB': (77.2, 76.7, 1.24), 'RB': (77.2, 76.6, 1.35), 'WR': (76.8, 76.6, 1.26),
                  'TE': (76.9, 76.2, 1.35), 'K': (78.0, 77.5, 1.26)}     # at the talent link 0.20


def stretchRating(position, value):
    """A rating of base-drawn skills, stretched to today's spread: today's centre + factor x (value - its centre)."""
    c = RATING_STRETCH.get(position)
    if c is None or value is None:
        return value
    centre, today, k = c
    return int(round(max(0.0, min(100.0, today + k * (float(value) - centre)))))
