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


SKILLS = ('speed', 'agility', 'power', 'hands', 'reach', 'armStrength', 'accuracy', 'legStrength', 'instinct', 'focus',
          'creativity', 'discipline')


def drawSkillNoise(rng):
    """A skill's own deviation from its bases, drawn once and kept for his career, so the skills follow the bases as
    they develop (the same draw order as `skillsFromBases` draws them)."""
    return {k: SKILL_OWN_SD * float(rng.standard_normal()) for k in SKILLS}


def skillsFromBases(bases, rng=None, noise=None):
    """The skills the engine and the game read, from the bases: {skill: value}, clipped to the attribute range. With
    `noise` (`drawSkillNoise`) his own deviations; otherwise drawn from `rng`."""
    if noise is None:
        noise = drawSkillNoise(rng)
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
    return {k: float(np.clip(v + noise[k], SKILL_FLOOR, SKILL_CEIL)) for k, v in raw.items()}


def drawSkills(bodyTalent, mindTalent, rng, link=None, sd=None):
    """Bases and skills for a new player (`floosball_player.PlayerAttributes.getPlayerAttributes`)."""
    bases = drawBases(bodyTalent, mindTalent, rng, link, sd)
    return bases, skillsFromBases(bases, rng)


# ── development (step 4) ──────────────────────────────────────────────────────────────────────────────────────────────
# ⚠️ DEVELOPMENT MOVES THE BASES; THE SKILLS FOLLOW (`docs/BASE_ATTRIBUTES_DESIGN.md`, owner 2026-10-18: *"per-base age
# curves now"*). Each base runs the old single arc (`player_development`: rise toward its true value, a peak, a decline that
# steepens) on its own clock -- its peak a share of his longevity -- and at its own pace, so a veteran is slower but reads
# the game better. Per base: (peak share of longevity low, high; rise pace; decline pace; share of the rookie entry
# discount). One jitter per player places every peak, so the order holds for each man: Daring, Size, Speed, Quickness,
# Coordination, Strength, Composure, Reading.
#   Speed: NFL tracking (`tools/nfl_reference/bdb_speed_by_age.py`) -- top speed holds to about 25 and falls about 0.1 yd/s
#   a season after (cross-section, receivers 9.3 -> 8.5 and backs 9.7 -> 9.0 from 25 to 31; the same man 2021 -> 2023 a
#   further 0.15 yd/s a year past 27). One speed point is 0.035 yd/s, so about 3 points a season, ~15 by 30. The old arc
#   already loses that much; its peak (0.55-0.65 of longevity, ~26) was late.
#   The rest have no NFL measure here; their arcs are judgment, checked by what they do in the engine.
# `None` decline: holds after the peak (Size -- a frame does not shrink).
AGING = {
    'Speed':        (0.35, 0.45, 1.0, 1.0, 1.0),
    'Quickness':    (0.45, 0.55, 1.0, 0.9, 1.0),
    'Strength':     (0.60, 0.70, 1.0, 0.7, 1.0),
    'Coordination': (0.55, 0.65, 1.0, 0.6, 1.0),
    'Size':         (0.15, 0.25, 0.5, None, 0.3),
    'Reading':      (0.85, 0.95, 0.5, 0.15, 0.4),
    'Composure':    (0.70, 0.85, 0.6, 0.25, 0.3),
    'Daring':       (0.15, 0.30, 0.5, 0.20, 0.0),
}
BASE_HEADROOM = {'Size': 3}          # potential above true, per base (the others `constants.POTENTIAL_HEADROOM`)
BASE_FLOOR, BASE_CEIL = 40.0, 115.0  # a base is not an attribute: it may sit past the skills' 60-100


def drawPlayer(bodyTalent, mindTalent, rng, link=None, sd=None):
    """A new player's development state: {'bases' (today), 'trueBases' (what he grows into), 'potentialBases' (his
    ceiling), 'noise' (his skills' own deviations)} and his skills today."""
    from constants import POTENTIAL_HEADROOM
    bases = drawBases(bodyTalent, mindTalent, rng, link, sd)
    noise = drawSkillNoise(rng)
    potential = {k: v + float(rng.uniform(0.0, BASE_HEADROOM.get(k, POTENTIAL_HEADROOM))) for k, v in bases.items()}
    state = {'bases': dict(bases), 'trueBases': dict(bases), 'potentialBases': potential, 'noise': noise}
    return state, skillsFromBases(bases, noise=noise)


def stateOf(player):
    """His bases as the database stores them (`player_attributes.bases`), or None for a player of the old generation."""
    a = getattr(player, 'attributes', None)
    if not hasBases(player):
        return None
    return {'bases': dict(a.bases), 'trueBases': dict(a.trueBases), 'potentialBases': dict(a.potentialBases),
            'noise': dict(a.skillNoise)}


def loadState(player, state):
    """His bases from the database -- or none, which clears whatever his position class drew when he was built for
    loading (under the flag a constructor draws bases, and the stored skills are then written over them)."""
    a = player.attributes
    if state and state.get('bases') and state.get('trueBases'):
        a.bases, a.trueBases = dict(state['bases']), dict(state['trueBases'])
        a.potentialBases = dict(state.get('potentialBases') or state['trueBases'])
        a.skillNoise = {k: float(state.get('noise', {}).get(k, 0.0)) for k in SKILLS}
        a.size = a.bases.get('Size')
    else:
        a.bases = a.trueBases = a.potentialBases = a.skillNoise = None
        a.size = None


def hasBases(player):
    a = getattr(player, 'attributes', None)
    return bool(getattr(a, 'bases', None)) and bool(getattr(a, 'trueBases', None))


def _peakJitter(player):
    """0-1, fixed per player (seeded off his id like `PlayerDevelopment.peakSeason`): where in each base's peak window."""
    import random as _r
    pid = getattr(player, 'id', None)
    seed = int(pid) if pid else (abs(hash(getattr(player, 'name', ''))) % (2 ** 31))
    return _r.Random((seed * 2246822519 + 3266489917) & 0xFFFFFFFF).random()


def basePeakSeason(player, name):
    from constants import DEV_PEAK_SEASON_MIN
    lo, hi = AGING[name][0], AGING[name][1]
    longevity = getattr(player.attributes, 'longevity', 6) or 6
    return max(DEV_PEAK_SEASON_MIN if name != 'Size' else 1, round(longevity * (lo + (hi - lo) * _peakJitter(player))))


def developBases(player, devBias):
    """One offseason on his bases (`PlayerDevelopment.apply_offseason_training`), then his skills from them."""
    from player_development import PlayerDevelopment, CareerPhase
    a = player.attributes
    for name, (_lo, _hi, rise, decline, _disc) in AGING.items():
        ctx = PlayerDevelopment.careerContext(player, devBias, peak=basePeakSeason(player, name))
        if decline is None and ctx.phase != CareerPhase.RISING:
            continue
        change = PlayerDevelopment.developmentChange(a.bases[name], a.trueBases[name], a.potentialBases[name], ctx,
                                                     rise=rise, decline=decline or 0.0)
        a.bases[name] = float(np.clip(a.bases[name] + change, BASE_FLOOR, BASE_CEIL))
    syncSkills(player)


def applyEntryDiscount(player, discount):
    """A rookie debuts below his true bases (each by its share of the discount) and grows into them."""
    a = player.attributes
    for name, spec in AGING.items():
        a.bases[name] = float(np.clip(a.trueBases[name] - discount * spec[4], BASE_FLOOR, BASE_CEIL))
    syncSkills(player)


def applyLateBloom(player, bloom):
    """The late bloomer's jump on his body (`Player.applyLateBloom`): true and potential bases, every body base."""
    a = player.attributes
    for name in BODY:
        a.trueBases[name] = min(BASE_CEIL, a.trueBases[name] + bloom)
        a.potentialBases[name] = min(BASE_CEIL, a.potentialBases[name] + bloom)
    syncSkills(player)


_POSITION_ONLY = {'accuracy': ('QB', 'K'), 'armStrength': ('QB',), 'legStrength': ('K',)}
_SKILL_RATING = {
    'QB': lambda g: (g('armStrength') * 1.2 + g('accuracy') * 1.3 + g('agility') * 0.5) / 3.0,
    'RB': lambda g: (g('power') * 1.2 + g('speed') * 1.3 + g('agility') * 0.5) / 3.0,
    'WR': lambda g: (g('hands') * 1.2 + g('speed') * 1.3 + g('agility') * 0.5) / 3.0,
    'TE': lambda g: (g('power') * 1.2 + g('hands') * 1.3 + g('agility') * 0.5) / 3.0,
    'K': lambda g: (g('legStrength') + g('accuracy')) / 2.0,
}                                    # the `potentialSkillRating` formulas of each position class


def _positionName(player):
    pos = getattr(player, 'position', None)
    return getattr(pos, 'name', str(pos))


def syncSkills(player):
    """His skills today, his true skills and his potentials, from his bases, true bases and potential bases (the skill
    tiers `computeExpectedRating`, `computeCeilingRating`, the late bloom and the scouting read), then his ratings."""
    a = player.attributes
    pos = _positionName(player)
    now = skillsFromBases(a.bases, noise=a.skillNoise)
    true = skillsFromBases(a.trueBases, noise=a.skillNoise)
    pot = skillsFromBases(a.potentialBases, noise=a.skillNoise)
    for k in SKILLS:
        if pos not in _POSITION_ONLY.get(k, (pos,)):
            continue
        setattr(a, k, int(round(now[k])))
        cap = k[0].upper() + k[1:]
        if hasattr(a, 'trueSkill' + cap):
            setattr(a, 'trueSkill' + cap, int(round(true[k])))
            setattr(a, 'potential' + cap, int(round(max(pot[k], true[k]))))
    rating = _SKILL_RATING.get(pos)
    if rating is not None:
        a.potentialSkillRating = round(rating(lambda k: float(getattr(a, 'potential' + k[0].upper() + k[1:], 0) or 0)))
    a.size = a.bases['Size']
    if hasattr(player, 'updateRating'):
        player.updateRating()


# ── the one-shot regeneration of a player of the old generation (step 5) ──────────────────────────────────────────────
REGEN_RATING_TOLERANCE = 2       # rating points his card may move (owner, design: <= ~2)
REGEN_ATTEMPTS = 400
_TRAINED = (('speed', 'trueSkillSpeed', 'potentialSpeed'), ('power', 'trueSkillPower', 'potentialPower'),
            ('agility', 'trueSkillAgility', 'potentialAgility'), ('hands', 'trueSkillHands', 'potentialHands'),
            ('reach', 'trueSkillReach', 'potentialReach'), ('armStrength', 'trueSkillArmStrength', 'potentialArmStrength'),
            ('accuracy', 'trueSkillAccuracy', 'potentialAccuracy'),
            ('legStrength', 'trueSkillLegStrength', 'potentialLegStrength'))


def regeneratePlayer(player, tolerance=REGEN_RATING_TOLERANCE, attempts=REGEN_ATTEMPTS):
    """A player of the old generation redrawn from bases (`docs/BASE_ATTRIBUTES_DESIGN.md`, *Existing players*): his two
    talents fitted from his skills today, so a star stays a star; his bases drawn around them from a seed fixed by his id
    (reproducible -- a restart before the save redoes the same draw); his true and potential bases keep the headroom he had
    (the mean of his skills' true-skill and potential gaps); redrawn until his player rating moves no more than
    `tolerance`, else the closest of `attempts`. Returns (rating before, rating after)."""
    a = player.attributes
    pos = _positionName(player)
    old = int(round(getattr(player, 'playerRating', 0) or 0))
    col = lambda k: _COLUMN.get(k, k)
    row = {col(k): getattr(a, k, 0) for k in SKILLS}
    bt, mt = talentsOf(row, pos)
    gaps = [(getattr(a, t, 0) or 0) - (getattr(a, c, 0) or 0) for c, t, _p in _TRAINED
            if pos in _POSITION_ONLY.get(c, (pos,)) and (getattr(a, t, 0) or 0) > 0]
    pots = [(getattr(a, p, 0) or 0) - (getattr(a, t, 0) or 0) for _c, t, p in _TRAINED
            if pos in _POSITION_ONLY.get(_c, (pos,)) and (getattr(a, t, 0) or 0) > 0]
    gapTrue = max(0.0, sum(gaps) / len(gaps)) if gaps else 0.0
    gapPot = max(0.0, sum(pots) / len(pots)) if pots else 0.0
    best = None
    for k in range(attempts):
        rng = np.random.default_rng(1000003 * int(getattr(player, 'id', 0) or 0) + 7919 + 104729 * k)
        bases = drawBases(bt, mt, rng)
        noise = drawSkillNoise(rng)
        true = {b: v + (gapTrue if b in BODY else 0.0) for b, v in bases.items()}
        pot = {b: v + (min(gapPot, BASE_HEADROOM['Size']) if b == 'Size' else gapPot if b in BODY else gapPot / 2.0)
               for b, v in true.items()}
        state = {'bases': bases, 'trueBases': true, 'potentialBases': pot, 'noise': noise}
        loadState(player, state)
        syncSkills(player)
        miss = abs(int(round(player.playerRating)) - old)
        if best is None or miss < best[0]:
            best = (miss, state)
        if miss <= tolerance:
            break
    loadState(player, best[1])
    syncSkills(player)
    return old, int(round(player.playerRating))


def withBases(player, which):
    """Context: his bases set to his true ('trueBases') or potential ('potentialBases') bases, skills and ratings with
    them -- the expected and ceiling ratings read through it -- restored after."""
    import contextlib

    @contextlib.contextmanager
    def ctx():
        a = player.attributes
        saved = dict(a.bases)
        try:
            a.bases = {k: max(saved[k], v) for k, v in getattr(a, which).items()}
            syncSkills(player)
            yield
        finally:
            a.bases = saved
            syncSkills(player)
    return ctx()


# ── experience (step 4b) ───────────────────────────────────────────────────────────────────────────────────────────────
EXPERIENCE_GAMES = 112.0         # four seasons of 28: about half by his third season, ~85% by his sixth (owner: steady)


def experienceOf(games):
    """His experience, 0 at his first game to 100, from his career games (regular season; every game the same)."""
    return 100.0 * (1.0 - math.exp(-max(0.0, float(games or 0)) / EXPERIENCE_GAMES))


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
# ⚠️ STEP 4 REFITTED IT ON CAREERS, NOT ON NEW PLAYERS: under per-base development a player's bases rise and fall
# together, so the stretch magnified the career arc as well as the gap between players, and the league's ratings (every
# season inside a career) came out wider and, for backs, lower than the old arc's -- RB 71.3 sd 7.8 against 73.2 sd 7.2.
# Refitted by `tools/career_check.py` (`FLOOS_FIT_STRETCH=1`, 1,500 careers a position) so the league's mean and spread
# are the old arc's; a new back now rates ~2 above today's at his true skill, since his speed fades sooner.
RATING_STRETCH = {'QB': (77.2, 76.8, 1.15), 'RB': (77.2, 78.7, 1.33), 'WR': (76.8, 77.8, 1.25),
                  'TE': (76.9, 75.5, 1.18), 'K': (78.0, 77.7, 1.19)}     # talent link 0.20, step-4 aging


def stretchRating(position, value):
    """A rating of base-drawn skills, stretched to today's spread: today's centre + factor x (value - its centre)."""
    c = RATING_STRETCH.get(position)
    if c is None or value is None:
        return value
    centre, today, k = c
    return int(round(max(0.0, min(100.0, today + k * (float(value) - centre)))))
