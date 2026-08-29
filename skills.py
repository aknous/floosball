"""Skills as owned abilities — what a player has LEARNED, on top of what he is.

Owner, 2026-08-28/29: players roll on base attributes, and on top of that they own skills.
"If a player LOSES the base head-to-head, a skill can give them a boost to make the play
anyway." Average and below-average players have one skill or none.

⚠️ "LOSE FIRST, THEN SPEND THE SKILL" IS THE LOAD-BEARING PART, and it is not how the sim
works today — a runner move is folded into the roll as a PRE-EMPTIVE bonus
(`carrierRating = bestVal + RUN_MOVE_BONUS`), one roll decides everything, and the miss is
a relabel applied afterwards. A post-loss save is different on three counts: it cannot
inflate the baseline (a player who WINS never spends it, so league rates barely move and
the recalibration is small, where a pre-roll bonus lifts everything and needed seven tuning
passes); it only fires in the moments worth watching; and it is legible — "he lost that rep
and got out of it anyway" is a sentence, "+7 to his contact rating" is not.

⚠️ THE RATING TRAP. Every attribute correlates +0.33 to +0.53 with overall rating, so
anything derived from attributes drifts into a rating ladder — every elite back becoming
the same elite back. The split that avoids it:

    QUALITY decides HOW MANY skills you have. IDENTITY decides WHICH ones.

So `skillCount` reads the rating and `affinity` never does. Affinity is built from
CONTRASTS between attributes rather than their levels, which is the one construction
measured to be rating-independent: a single attribute cluster correlates +0.53/+0.29 with
rating, while the contrast between clusters correlates +0.14.
"""
from typing import Dict, List, Optional
import random as _random

# ⚠️ BOTH THRESHOLDS ARE DESIGN CALLS, NOT DERIVATIONS, and the curve IS the feature.
# Measured against 192 rostered players (ratings 60-94, median 74): 32% own nothing, 40%
# own one, 23% own two, and EIGHT players in the league own three — rare enough that a fan
# could name them. At 86 rather than 88 the top tier would be roughly twice that.
SKILL_RATING_TIERS = ((88, 3), (80, 2), (72, 1))


def skillCount(rating: float) -> int:
    """How many. This is the ONLY place rating is allowed to be read."""
    for bar, n in SKILL_RATING_TIERS:
        if rating >= bar:
            return n
    return 0


# ── Two kinds of skill, and the difference is structural ─────────────────────
# ⚠️ A SAVE NEEDS A CONTEST TO LOSE, AND NOT EVERY POSITION HAS ONE (owner, 2026-08-29):
# "kickers will probably be pretty light since there isn't really a contest for their
# plays, they just do them or they don't. it makes sense that they can do more special
# abilities like coffin corners."
#
# That is exactly right and it is not a special case for kickers — it is a second kind:
#
#   SAVE     rescues a rep the player has ALREADY LOST. Requires a resolved contest with
#            a loser, so it belongs to carriers, receivers and quarterbacks under duress.
#            Gated by `attemptSave`, scaled by how badly the contest went.
#
#   ABILITY  unlocks something the player can DO that others cannot attempt at all, or
#            lifts a limit they are bound by. There is no contest and no deficit — you
#            either have it or you do not. A coffin corner, a pump fake, extra range.
#
# ⚠️ AN ABILITY MUST NEVER BE ROUTED THROUGH `attemptSave`. It has no deficit to scale by,
# so the deficit term would read 0 and hand every ability a flat SAVE_BASE roll — turning
# "he can do this" into "he does this 42% of the time", which is a different feature.
SAVE = 'save'
ABILITY = 'ability'


# ── The catalogue ────────────────────────────────────────────────────────────
# `axis` is the CONTRAST that makes a player the sort of player who owns this — never a
# level, for the reason in the module docstring. `attr` is what decides whether the save
# actually works once he spends it.
# ⚠️ NOTHING GOES IN HERE THAT THE ENGINE DOES NOT CONSUME. A catalogue entry with no
# call site looks identical to one that works — the player owns it, the UI can show it, and
# it never fires. That is the failure the weather vocabulary shipped with (ten authored
# keys read by nothing), and `test_player_skills.py` sweeps this map against the engine so
# a skill added without wiring fails rather than becoming a promise.
# Designed-but-unbuilt skills live in the PLAN, not here.
CATALOGUE: Dict[str, dict] = {
    # ── carriers: saves at the point of contact ──
    'stiff_arm':       {'kind': SAVE, 'positions': ('RB', 'WR', 'TE'), 'attr': 'power',
                        'axis': ('power', 'agility'), 'label': 'stiff arm'},
    'spin':            {'kind': SAVE, 'positions': ('RB', 'WR', 'TE'), 'attr': 'agility',
                        'axis': ('agility', 'power'), 'label': 'spin move'},
    'hurdle':          {'kind': SAVE, 'positions': ('RB', 'WR', 'TE'), 'attr': 'agility',
                        'axis': ('speed', 'power'), 'label': 'hurdle'},
    # ⚠️ `jump_cut` IS A GATE-1 SAVE ONLY. The three moves above are beat-the-tackler acts
    # and can happen at any level; a jump cut is avoiding a defender IN THE HOLE, which is
    # a fact about the line of scrimmage. `_resolveRunGates` resolves its three gates
    # separately, so a skill can attach to one of them.
    'jump_cut':        {'kind': SAVE, 'positions': ('RB',), 'attr': 'agility',
                        'axis': ('agility', 'speed'), 'label': 'jump cut'},
    'second_effort':   {'kind': SAVE, 'positions': ('RB', 'WR', 'TE'), 'attr': 'power',
                        'axis': ('power', 'speed'), 'label': 'second effort'},
    # ── receivers: saves on a ball that was not caught ──
    # `one_armed_catch` rescues a BAD THROW (the `bailouts` stat already counts exactly
    # this); `contested_catch` rescues a ball thrown into coverage. Different failures, so
    # different skills — a receiver who plucks bad balls is not the same player as one who
    # wins a jump ball.
    'one_armed_catch': {'kind': SAVE, 'positions': ('WR', 'TE', 'RB'), 'attr': 'reach',
                        'axis': ('reach', 'speed'), 'label': 'one-handed catch'},
    'contested_catch': {'kind': SAVE, 'positions': ('WR', 'TE'), 'attr': 'hands',
                        'axis': ('power', 'agility'), 'label': 'contested catch'},
    'toe_tap':         {'kind': SAVE, 'positions': ('WR', 'TE'), 'attr': 'agility',
                        'axis': ('agility', 'reach'), 'label': 'toe tap'},
    # ⚠️ THESE TWO NEEDED THE ROUTE TO TAKE TIME BEFORE THEY COULD EXIST. Openness used to
    # be one roll at the snap, so there was no BREAK to beat a defender at and no beat that
    # could be lost — which is why both sat designed-but-unbuilt. Now each checkpoint is
    # its own contest and they rescue one the receiver lost.
    #
    # They are separated by WHEN: a stutter step wins the beat you are on, a double move
    # sells one break to win a LATER one, so it only exists before the route peaks.
    'stutter_step':    {'kind': SAVE, 'positions': ('WR', 'TE'), 'attr': 'agility',
                        'axis': ('agility', 'speed'), 'label': 'stutter step'},
    'double_move':     {'kind': SAVE, 'positions': ('WR', 'TE'), 'attr': 'speed',
                        'axis': ('speed', 'reach'), 'label': 'double move'},
    # ⚠️ AN ABILITY, NOT A SAVE, AND THE DIFFERENCE IS WHEN IT HAPPENS. Laying out extends
    # a receiver's catch RANGE before the ball is resolved — it is something he can do, not
    # a rescue of a ball he already failed to catch. Routing it through `attemptSave` as
    # well would let one act be paid for twice on the same throw.
    'diving_catch':    {'kind': ABILITY, 'positions': ('WR', 'TE', 'RB'), 'attr': 'reach',
                        'axis': ('reach', 'power'), 'label': 'diving catch'},
    # ── quarterbacks ──
    # ⚠️ Both existing QB entries are ABILITIES, not saves: they unlock a branch of the
    # pocket walk (SCRAMBLE, ESCAPE) rather than rescuing a resolved contest. `pump_fake`
    # is the same kind and buys a checkpoint.
    'tuck_and_run':    {'kind': ABILITY, 'positions': ('QB',), 'attr': 'agility',
                        'axis': ('speed', 'armStrength'), 'label': 'tuck and run'},
    'escape_and_throw':{'kind': ABILITY, 'positions': ('QB',), 'attr': 'agility',
                        'axis': ('agility', 'power'), 'label': 'escape and throw'},
    'pump_fake':       {'kind': ABILITY, 'positions': ('QB',), 'attr': 'accuracy',
                        'axis': ('accuracy', 'speed'), 'label': 'pump fake'},
    # ⚠️ Both QB SAVES, unlike the three above them. They rescue a throw already spoiled —
    # by pressure, or by the receiver being covered — rather than unlocking a branch.
    'off_platform':    {'kind': SAVE, 'positions': ('QB',), 'attr': 'armStrength',
                        'axis': ('armStrength', 'agility'), 'label': 'off-platform throw'},
    'back_shoulder':   {'kind': SAVE, 'positions': ('QB',), 'attr': 'accuracy',
                        'axis': ('accuracy', 'agility'), 'label': 'back-shoulder throw'},
    # ⚠️ AN ABILITY, NOT A SAVE — nothing has been lost. He throws to where the receiver
    # WILL be, so he reads a route at the beat it is about to reach rather than the one it
    # is on. Also impossible before routes developed over time: throwing early only means
    # something once "early" is a different number from "late".
    'anticipation':    {'kind': ABILITY, 'positions': ('QB',), 'attr': 'accuracy',
                        'axis': ('accuracy', 'armStrength'), 'label': 'anticipation'},
    # ── kickers: abilities only, by the nature of the position ──
    'coffin_corner':   {'kind': ABILITY, 'positions': ('K',), 'attr': 'accuracy',
                        'axis': ('accuracy', 'legStrength'), 'label': 'coffin corner'},
    'long_range':      {'kind': ABILITY, 'positions': ('K',), 'attr': 'legStrength',
                        'axis': ('legStrength', 'accuracy'), 'label': 'long range'},
    # ⚠️ These two look alike and are not. `hang_time` puts the ball UP — more fair catches
    # AND more muffs, fewer return yards, because the coverage is there when it lands.
    # `knuckleball` makes it hard to HANDLE without hanging it, so it buys muffs alone and
    # no fair-catch benefit. A kicker who does one is not the other.
    'hang_time':       {'kind': ABILITY, 'positions': ('K',), 'attr': 'legStrength',
                        'axis': ('legStrength', 'agility'), 'label': 'hang time'},
    'knuckleball':     {'kind': ABILITY, 'positions': ('K',), 'attr': 'accuracy',
                        'axis': ('accuracy', 'power'), 'label': 'knuckleball'},
}


def kindOf(skill: str) -> Optional[str]:
    entry = CATALOGUE.get(skill)
    return entry.get('kind') if entry else None

# The two the pocket layer consumes, named so `qb_decision` need not know the catalogue.
TUCK = 'tuck_and_run'
ESCAPE = 'escape_and_throw'


# ⚠️ POSITION ARRIVES IN THREE SHAPES and getting it wrong fails SILENTLY as "nobody owns
# anything". `players.position` is stored as the enum's INT (QB=1 .. K=5), the engine holds
# a `Position` enum, and roster code passes lowercase slot names. A first pass compared the
# int against 'RB' and every one of 192 rostered players came back with zero skills, which
# reads exactly like a rating curve set too high.
_POS_BY_INT = {1: 'QB', 2: 'RB', 3: 'WR', 4: 'TE', 5: 'K'}


def positionName(position) -> str:
    if isinstance(position, int):
        return _POS_BY_INT.get(position, '')
    name = getattr(position, 'name', position)
    return str(name).upper()


# ⚠️ THE ENGINE NAMES THESE DIFFERENTLY — `RUNNER_MOVES` is keyed 'stiff arm' (with a
# space) while the catalogue is keyed 'stiff_arm'. Kept here rather than in the engine so
# there is one translation and not two: a mismatched skill name fails SILENTLY as 'nobody
# owns anything', which has already cost this feature once (qb_decision called escape
# 'escape' where the catalogue calls it 'escape_and_throw').
RUNNER_MOVE_SKILLS = {'stiff arm': 'stiff_arm', 'spin': 'spin', 'hurdle': 'hurdle'}


def skillForMove(moveName: str) -> Optional[str]:
    return RUNNER_MOVE_SKILLS.get(moveName)


def moveForSkill(skill: str) -> Optional[str]:
    for move, key in RUNNER_MOVE_SKILLS.items():
        if key == skill:
            return move
    return None


def eligible(position) -> List[str]:
    pos = positionName(position)
    return [k for k, v in CATALOGUE.items() if pos in v['positions']]


def _attr(attrs, name: str) -> float:
    return float(getattr(attrs, name, 0) or 0)


def affinity(attrs, skill: str) -> float:
    """How much this player is the SORT of player who owns this. Never reads rating.

    ⚠️ A CONTRAST, NOT A LEVEL. `power` alone would hand every skill to the best players
    and the identity would be a rating ladder wearing nine names; `power - agility` says
    what KIND of athlete he is, which is what picking WHICH is supposed to mean.
    """
    hi, lo = CATALOGUE[skill]['axis']
    return _attr(attrs, hi) - _attr(attrs, lo)


def assign(attrs, position, rating: float, playerId: int = 0) -> List[str]:
    """The skills this player owns. Deterministic in (attributes, position, id).

    ⚠️ Seeded on the PLAYER, not on a shared stream, so a player's skills are a fact about
    him rather than an artifact of when he happened to be generated — and so a backfill
    over an existing league produces the same answer as generation would have.
    """
    n = skillCount(rating)
    pool = eligible(position)
    if n <= 0 or not pool:
        return []
    rng = _random.Random(playerId * 7919 + 13)
    # ⚠️ The jitter separates NEAR-TIES, which is most of the league; it is deliberately
    # small against the affinity spread, so it never overrules a genuine preference — a
    # powerful back still gets the stiff arm every time. A distinctly built player
    # therefore has a predictable set, and that is identity working rather than failing.
    ranked = sorted(pool, key=lambda s: -(affinity(attrs, s) + rng.gauss(0.0, 3.0)))
    return sorted(ranked[:n])


def has(skills, skill: str) -> bool:
    return bool(skills) and skill in skills


def labelFor(skill: str) -> str:
    entry = CATALOGUE.get(skill)
    return entry['label'] if entry else str(skill)


# ── The save ─────────────────────────────────────────────────────────────────
# ⚠️ REACHED ONLY AFTER THE CONTEST IS LOST. The caller must have already resolved the base
# head-to-head and lost it; this decides whether the skill rescues the rep anyway. Sized so
# a save is a real event and not a formality — a player who owns the skill and is good at
# it still fails more often than he succeeds.
# ⚠️ `deficit` IS IN PERCENTAGE POINTS OF THE CONTEST — the margin the roll missed the
# threshold by, on the engine's 1-100 scale. Stating the scale matters: the first version
# said only 'per point the contest was lost by' and was sized as though a deficit were a
# handful of points, when a LOST rep averages a margin near 35. At K=0.014 that put every
# save on the floor and moves landed on 2.1% of contests against a ~30% design rate.
#
# Sized so a rep lost NARROWLY is very rescuable and one lost comprehensively is not:
#   deficit  5 -> ~0.38    deficit 35 -> ~0.16    deficit 60 -> the floor
SAVE_BASE = 0.42
SAVE_ATTR_PIVOT = 78.0
SAVE_ATTR_SLOPE = 0.010
SAVE_DEFICIT_K = 0.0075
SAVE_MIN = 0.02
SAVE_MAX = 0.80


def saveChance(attrs, skill: str, deficit: float = 0.0) -> float:
    """P(the skill rescues a rep that was already lost), given how badly it was lost.

    ⚠️ Scaled by the DEFICIT so a skill cannot rescue anything. Losing a rep narrowly is
    what a stiff arm is for; being beaten comprehensively is not, and without this term the
    save turns every blowout into a highlight.
    """
    if skill not in CATALOGUE:
        return 0.0
    chance = (SAVE_BASE
              + SAVE_ATTR_SLOPE * (_attr(attrs, CATALOGUE[skill]['attr']) - SAVE_ATTR_PIVOT)
              - SAVE_DEFICIT_K * max(0.0, float(deficit)))
    return max(SAVE_MIN, min(SAVE_MAX, chance))


def attemptSave(attrs, skills, candidates, deficit: float, rng) -> Optional[str]:
    """The best owned skill among `candidates` tries to rescue the rep. Returns it or None.

    ⚠️ ONE ATTEMPT, not one per owned skill. Rolling each in turn means a three-skill
    player gets three bites and the top tier becomes untouchable — the count is meant to
    say what he CAN do, not how many times he may try.
    """
    # ⚠️ ABILITIES ARE REFUSED HERE. They have no contest and therefore no deficit, so the
    # deficit term would read 0 and hand every ability a flat SAVE_BASE roll — turning "he
    # can do this" into "he does this 42% of the time".
    owned = [s for s in (candidates or [])
             if has(skills, s) and CATALOGUE.get(s, {}).get('kind') == SAVE]
    if not owned:
        return None
    best = max(owned, key=lambda s: saveChance(attrs, s, deficit))
    return best if rng.random() < saveChance(attrs, best, deficit) else None
