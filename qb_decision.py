"""What a quarterback does at each checkpoint — the option menu, and who has it.

⚠️ THE LOAD-BEARING IDEA. A below-average quarterback is not choosing badly; **he has
fewer legal moves**, and the bad outcome is what is left when the menu runs out. That is
why nothing here has a "makes bad decisions" knob: escape and tuck are simply absent for a
QB who owns no skills, and a poor read leaves DEFER unavailable, so a collapsing pocket
with nobody open resolves to the only thing remaining.

Three things decide a cell, and they are deliberately separate:

  * **option count** — quality. Which outcomes are legal at all (owned skills).
  * **which option** — archetype. Pocket passers bail, athletes escape and tuck.
  * **whether he reaches** — state. A checked-out QB goes down holding one.

⚠️ DEFER IS AN OUTCOME OF ITS OWN and the important half. Holding the ball IS deferral, and
it has to be a real option with a real cost or the sequence collapses into a countdown
where bailing early always wins. What makes it a decision rather than a stall is that
routes develop (`routes.py`) while the pocket degrades (`pocket.py`) — the two clocks run
against each other and DEFER is the bet that the route wins the race.

⚠️ PURE, like the two clocks it consumes. No game object; the RNG is injected.
"""
from enum import Enum
from typing import Dict, List, Optional, Set
import random as _random

import pocket as _pocket
import routes as _routes
from pocket import Pocket


class Decision(Enum):
    """What the quarterback did. `DEFER` is internal — it never leaves the walk."""
    DEFER = 'defer'
    THROW = 'throw'                 # to a target that is genuinely open
    FORCE = 'force'                 # into coverage — the interception risk
    CHECKDOWN = 'checkdown'
    THROWAWAY = 'throwaway'
    ESCAPE = 'escape'               # skill — extends into the broken play
    SCRAMBLE = 'scramble'           # skill — tuck it and run
    SACK = 'sack'


# Skills this module knows about — IMPORTED, never re-declared. Owned per player (Part V):
# quality decides HOW MANY, identity decides WHICH.
#
# ⚠️ THESE WERE TWO SEPARATE VOCABULARIES AND THEY DID NOT MATCH: this module called the
# skill 'escape' while the catalogue calls it 'escape_and_throw', so the moment the engine
# started passing OWNED skills instead of deriving them from mobility, no quarterback
# would have owned escape and the whole broken-play phase would have gone silently dead
# again — the exact failure Part I had just been dug out of. One definition, kept in the
# module that owns the catalogue.
from skills import ESCAPE, TUCK       # noqa: F401  (re-exported for this module's callers)
ANTICIPATION = 'anticipation'

# Openness a target needs before it counts as a throw rather than a force.
# ⚠️ CALIBRATED AGAINST THE ENGINE THIS LAYER REPLACES, not chosen for feel. The bar
# decides how much of the passing game falls through into the nobody-open cell, and that
# cell is where BOTH the throwaway and the interception come from — so the two move
# together and neither can be tuned alone. Measured over ~2,000 dropbacks an arm:
#
#   bar   throwaway   interception   (baseline: 0.52%, 0.40%)
#    42     3.57%        0.40%   <-- throwaway inside its 3-5% target, picks on baseline
#    45     4.18%        0.15%
#    48     5.41%        0.13%
#
# ⚠️ DO NOT TUNE THIS ON POINTS PER GAME. The same bar=48 arm measured 34.55 and 28.80 in
# two runs of 40 games, a 5.75-point swing at an unchanged setting — the documented
# between-league scoring variance swamps anything this constant does. The rate metrics are
# counted over thousands of dropbacks and are the only stable signal here.
# ⚠️ TUNED TO THE NFL BENCHMARK, NOT TO THE ENGINE'S OWN RATE — and the re-derive that
# settled this is the important part, because the baseline was never a valid target.
#
# `selectPassTarget` accepts a receiver on `perceivedOpenness >= 30 OR a "force it anyway"
# roll of 70-95%` per target. With three targets it therefore reaches its own throwaway
# branch at most 0.3^3 ~= 2.7% of the time, and only when EVERY receiver is under 30 —
# so the engine is STRUCTURALLY INCAPABLE of the 3-5% its own comment claims it is
# calibrated to. Measured: the bail CONDITION is satisfied on 10.2% of reads while
# throwaways come out at 0.03%, because the loop above it has already returned.
#
# ⚠️ SO DO NOT TUNE THIS LAYER TO MATCH THE ENGINE ARM. Three earlier re-tunes in this
# branch were chasing a number that was broken by construction, and the layer at ~3.7% is
# far CLOSER to real football than the engine has ever been.
#
#   bar 48 -> 3.01%    bar 51 -> 3.74%    bar 54 -> 4.72%
#
# ⚠️ RE-DERIVED AGAIN FOR THE PROGRESSION. Once the quarterback works his READS instead of
# scanning every receiver at every beat, only one or two men are live at a checkpoint
# rather than three — so "nobody open" happens far more often at the same bar, and
# throwaways jumped to 10.5%. The bar is a function of how many receivers he is actually
# looking at.
#   bar 34 -> 4.26%    bar 38 -> 5.15%    bar 42 -> 6.65%
THROW_BAR = 34.0
# ⚠️ Above this a receiver is taken NOW, whatever else is developing. Declining a wide-open
# man to wait is not patience, and without this guard better vision would start producing
# worse decisions than worse vision.
TAKE_IT_ANYWAY = 70.0
# ⚠️ A WIDE-OPEN MAN IS TAKEN — UNLESS SOMETHING MUCH BIGGER IS ABOUT TO COME OPEN. The flat
# bar could not see what was developing, so it ended 20% of shot plays at the first
# checkpoint: a quarterback on a Four Verticals took the open checkdown while the go route
# was two beats from breaking, every time it happened to be open early.
#
# ⚠️ THIS IS NOT "DECLINE OPEN RECEIVERS". The guard exists because passing up a genuinely
# open man to wait is a mistake nobody makes, and that stays true — the bar only rises when
# the coming option is worth MULTIPLES of what is available now, which on a shot play is
# exactly the situation the play was called for. At equal value it does not move at all.
TAKE_IT_ANYWAY_PATIENCE_RATIO = 2.5    # coming value must be this many times the current
TAKE_IT_ANYWAY_MAX = 88.0              # ...and even then he takes a truly uncovered man
# ⚠️ PRESSURE LOWERS THE BAR, it does not raise it. A quarterback with a defender arriving
# throws into a window he would have passed up on a clean first read — that is what being
# under pressure DOES. Raising it would model a QB who gets pickier as the pocket breaks.
# ⚠️ KEPT SMALL, AND THE FIRST DRAFT'S 6/12 WAS A REAL BUG. At that size a collapsing
# pocket dropped the bar so far that SOMETHING always cleared it, so the throw check
# pre-empted the collapse menu and escapes, scrambles and sacks never fired at all —
# measured at 0% across 24,000 dropbacks. The relief has to be a nudge; if it can rescue a
# collapsing pocket on its own, the collapse means nothing.
THROW_BAR_PRESSURE_RELIEF = {Pocket.CLEAN: 0.0, Pocket.PRESSURED: 3.0,
                             Pocket.COLLAPSING: 5.0}

# Reading that something better is still coming is a VISION check — and failing it is what
# makes a poor quarterback impatient rather than stupid.
DEFER_VISION_PIVOT = 78.0
DEFER_VISION_SLOPE = 0.02
# ⚠️ A MARGIN, so a rounding-level improvement is not worth a collapsing pocket. Waiting
# has a real cost and the upside has to clear it.
DEFER_VALUE_MARGIN = 1.15
# ⚠️ HOW MUCH BETTER, NOT MERELY WHETHER. The defer roll was flat — a quarterback passed up
# a checkdown for a marginally better dig exactly as readily as for a wide-open go route
# two beats away, because `somethingBetterIsComing` is a yes/no and the chance never saw
# the size of the prize. Measured on shot plays, he decided at the first checkpoint 40% of
# the time and threw deep on 5%, and raising the take-it-anyway bar did almost nothing
# because it only routed him into this roll, which then failed anyway.
#
# ⚠️ CAPPED, because a huge prize should make him patient and not clairvoyant — there is
# still a pocket collapsing around him, and at some point holding the ball is how you get
# hit rather than how you complete a deep ball.
DEFER_VALUE_SLOPE = 0.16     # per multiple of the current read's value
DEFER_VALUE_BONUS_MAX = 0.32
# ⚠️ THE POCKET IS WHY YOU WAIT OR DO NOT, AND THE ROLL USED TO BE BLIND TO IT. With clean
# protection there is no reason at all to bail out of a progression — the whole point of a
# deep drop is that the line buys the route time — and under pressure there is every
# reason. Measured with a state-blind roll: a designed deep shot became a checkpoint-1
# dump-off often enough to HALVE the long and deep share of the passing game (long
# 9.0% -> 5.6%, deep 1.7% -> 0.8%), which cost 5 points a game.
#
# COLLAPSING is listed for completeness and is nearly unreachable: the throw branch takes
# the completion outright when the pocket is collapsing rather than asking to defer.
DEFER_POCKET_BIAS = {Pocket.CLEAN: 0.25, Pocket.PRESSURED: -0.20, Pocket.COLLAPSING: -0.60}
DEFER_BASE = 0.55
# A disciplined QB waits; a gunslinger does not. `_undiscipline` is the willingness axis
# used everywhere else in the sim for audacity, and it correlates NEGATIVELY with reading
# ability, which is what keeps the grid from collapsing onto its diagonal.
DEFER_DISCIPLINE_K = 0.35

# ⚠️ INDECISION IS NOT PATIENCE, AND WITHOUT IT NOBODY EVER GETS SACKED.
# The first build had exactly one way to hold the ball: `willDefer`, which requires SEEING
# that something better is coming. A poor quarterback fails that read, so he decided at
# the first checkpoint every time — measured at an average checkpoint of 1.27 and **zero
# sacks in 24,000 dropbacks**, which is the opposite of the reported behaviour.
#
# Real quarterbacks hold the ball for two completely different reasons:
#
#   DEFER  — he sees the deep route coming and waits for it. Vision and discipline.
#   FREEZE — he sees nothing, decides nothing, and time passes anyway. The absence of both.
#
# They look identical from outside (the ball is still in his hands) and produce opposite
# outcomes, which is precisely the "locked in versus checked out" distinction. Freezing is
# what carries a bad quarterback into the collapse, and the sack is what he finds there.
FREEZE_BASE = 0.30
FREEZE_VISION_SLOPE = 0.012      # seeing the answer is what stops the freeze
FREEZE_COMPOSURE_K = 0.30        # checked out freezes; locked in commits

# ⚠️ THE CHECKDOWN IS NOT ALWAYS THERE, AND TREATING IT AS THOUGH IT WERE ABSORBED EVERY
# COLLAPSE. With the dump-off unconditionally available, a frozen quarterback in a broken
# pocket always found the back — checkdowns ran 30% on a beaten line and sacks stayed at
# zero. The existing engine already carries the honest number:
# `RB_CHECKDOWN_PRESSURE_CHANCE = 12`, "% of would-be sacks dumped to the RB instead".
# Mirrored here rather than re-derived, so the two cannot drift.
# ⚠️ THE CHECKDOWN IS A RELIEF VALVE, NOT THE DEFAULT CONCESSION, and treating it as the
# first thing a quarterback reaches for is the single most expensive mistake this layer can
# make. The engine it replaces dumps to the back on `wouldBeSacked AND a 12% roll` — about
# 0.6% of dropbacks. Making it the automatic bail produced 9-21%, fifteen to thirty times
# as many, every one of them a downfield throw turned into a two-yard flip, and it cost
# 4-5 points a game on its own.
#
# One rate, used everywhere a dump-off is possible, mirroring RB_CHECKDOWN_PRESSURE_CHANCE.
CHECKDOWN_RATE = 0.12
CHECKDOWN_UNDER_COLLAPSE = CHECKDOWN_RATE

# Bailing out (throwaway) is the disciplined alternative to forcing it.
BAIL_DISCIPLINE_PIVOT = 76.0
BAIL_DISCIPLINE_SLOPE = 0.022
BAIL_BASE = 0.5
# ⚠️ WHERE A THROWAWAY COMES FROM AND WHERE A FORCED THROW COMES FROM ARE NOT THE SAME
# POCKET, and a bail roll blind to the pocket makes them the same. Throwing the ball away
# is a CALM act — you need the time to find the sideline and the feet to get there — so it
# belongs to a clean pocket, while a quarterback about to be hit gets rid of it into
# coverage or does not get rid of it at all. Blind, the walk produced its throwaways and
# its forced throws in the same proportion everywhere, which is why pressure generated
# neither interceptions nor the reported behaviour.
#
# The two biases are deliberately opposite and roughly cancel: the throwaway rate holds its
# 3-5% target while MOVING to the clean pockets it belongs in, and the pressured dropbacks
# it vacates become forced throws.
BAIL_POCKET_BIAS = {Pocket.CLEAN: 0.12, Pocket.PRESSURED: -0.40, Pocket.COLLAPSING: -0.10}

# ⚠️ A THROWAWAY IS NEARLY FREE AT MIDFIELD AND NEARLY WORTHLESS AT THE GOAL LINE, and a
# field-position-blind bail roll cannot tell the two apart. Inside the ten the reward for
# putting it up is a TOUCHDOWN and the cost of an incompletion is one down, so a
# quarterback throws it into the end zone rather than into the bench.
#
# This was the whole scoring gap and nothing else. Measured by field position, the layer
# threw it away inside the 10 on 5.47% of pass plays against the engine's 0.88% — SIX
# TIMES as often — and the damage was almost perfectly localised there:
#
#                        baseline   layer
#   passing TD / game        1.20    0.93   (-22%)
#   rushing TD / game        0.63    0.66   (flat)
#   completion, inside 10   76.47%  68.36%
#   completion, league      69.04%  68.34%  (barely moved)
#
# The suppression ramps from nothing at the 20 to its full value at the goal line, so it
# never touches the midfield throwaway rate this layer was built to fix.
BAIL_REDZONE_YARDS = 20.0
BAIL_REDZONE_MAX_SUPPRESSION = 0.38

# ⚠️ THE COLLAPSE MENU HAD NO FORCED THROW IN IT, and that is one defect showing up as two
# numbers. It ran scramble -> escape -> checkdown -> throwaway -> SACK, so a quarterback
# with a defender arriving could never throw it up into coverage — the single most
# recognisable interception in football. Every ball that should have been a pick was
# absorbed by the sack instead, which is exactly what the rates said: interceptions 40%
# light (0.29% of dropbacks against 0.51%) while sacks ran 39% heavy (4.80% against 3.46%).
#
# Getting it out with a defender on you is COMPOSURE, not discipline — discipline already
# decided whether he was willing to concede, one rung above. A composed quarterback throws
# it away or throws it up; a rattled one goes down holding it.
# Measured at 90 games an arm, with DEGRADE_BASE at 0.16: 0.38 gives an interception rate
# of 0.60% of dropbacks and 0.52 gives 0.72%, against a 0.55% baseline. Interceptions are
# ~25 events an arm at this volume, so treat anything inside ~0.15pp as Poisson noise and
# do not chase it.
FORCE_UNDER_DURESS_BASE = 0.45
FORCE_UNDER_DURESS_COMPOSURE_K = 0.30


class QbProfile:
    """Everything the walk needs to know about one quarterback.

    ⚠️ `skills` is the whole of the option-count model. An empty set is not a bug — a third
    of the league owns nothing, and that population is what makes the rest legible.
    """

    def __init__(self, vision=78.0, discipline=78.0, composure=0.0, skills=None,
                 mobility=78.0, archetype=None):
        self.vision = float(vision)
        self.discipline = float(discipline)
        # -1..+1, the confidence/determination state from the engine. ⚠️ This is the
        # "locked in versus checked out" axis, and it gates whether a skill is REACHED for
        # at all — a three-skill star having a bad afternoon plays like a one-skill one.
        self.composure = max(-1.0, min(1.0, float(composure)))
        self.skills: Set[str] = set(skills or ())
        self.mobility = float(mobility)
        # ⚠️ WHAT he reaches for, where `skills` is WHAT HE CAN and `composure` is WHETHER
        # HE DOES. Three separate questions, and collapsing any two loses the grid — an
        # archetype must never hand him an option he has not learned, or it becomes a
        # second ownership system competing with the first.
        self.archetype = archetype

    def has(self, skill: str) -> bool:
        return skill in self.skills

    def reaches(self, rng, option=None) -> bool:
        """Does he actually go for it? Composure decides, the archetype tilts.

        ⚠️ THE TILT IS DELIBERATELY MILD. A Scrambler who ALWAYS runs is not an archetype,
        he is a scripted player — this nudges a decision that was going to be made several
        ways anyway. And it multiplies an EXISTING chance, so a quarterback who does not own
        the skill still cannot reach for it: `skills` is what he CAN do, `composure` is
        whether he DOES, and the archetype only says WHICH he reaches for first.
        """
        chance = 0.55 + 0.4 * self.composure
        if option is not None and self.archetype:
            import archetypes as _arch
            chance *= _arch.duressBias(self.archetype, option)
        return rng.random() < max(0.05, min(0.98, chance))


def throwBar(state: Pocket) -> float:
    return THROW_BAR - THROW_BAR_PRESSURE_RELIEF.get(state, 0.0)


def _tierOf(target) -> str:
    route = target.get('route')
    return getattr(route, 'name', route)


def somethingBetterIsComing(targets: List[dict], checkpoint: int,
                            lastCheckpoint: int) -> bool:
    """Is a later checkpoint genuinely better than this one? A fact, not a read."""
    if checkpoint >= lastCheckpoint:
        return False
    # ⚠️ COMPARED ON VALUE, NOT ON OPENNESS. The engine samples openness identically for
    # every route depth, so peak openness at checkpoint 4 equals peak openness at
    # checkpoint 1 and nothing is ever "better" — measured live, the walk decided at an
    # average checkpoint of 1.36, threw short almost every time, and the passing game
    # collapsed into dump-offs. A deep route is worth waiting for because the completion
    # is worth four times the yards, not because the receiver gets more open.
    def _value(cp):
        return max((_routes.expectedValueOf(t, cp) for t in targets), default=0.0)
    now = _value(checkpoint)
    return any(_value(later) > now * DEFER_VALUE_MARGIN
               for later in range(checkpoint + 1, lastCheckpoint + 1))


def deferValueBonus(targets, checkpoint, lastCheckpoint) -> float:
    """How much more willing he is to wait, given how much bigger the coming play is."""
    def value(cp):
        return max((_routes.expectedValueOf(t, cp) for t in targets), default=0.0)
    now = value(checkpoint)
    if now <= 0:
        return 0.0
    coming = max((value(cp) for cp in range(checkpoint + 1, lastCheckpoint + 1)), default=0.0)
    if coming <= now:
        return 0.0
    return min(DEFER_VALUE_BONUS_MAX, DEFER_VALUE_SLOPE * (coming / now - 1.0))


def willDefer(qb: QbProfile, targets, checkpoint, lastCheckpoint, rng, pocket=None) -> bool:
    """⚠️ THE READ THAT SEPARATES A PATIENT QB FROM AN IMPATIENT ONE.

    Deferring is only correct when something better really is coming — but SEEING that is
    a vision check, and failing it is why a poor quarterback throws early with a clean
    pocket rather than waiting for the route that was about to break open. This finally
    gives `vision` a real job.
    """
    if not somethingBetterIsComing(targets, checkpoint, lastCheckpoint):
        return False
    chance = (DEFER_BASE
              + DEFER_VISION_SLOPE * (qb.vision - DEFER_VISION_PIVOT)
              + DEFER_DISCIPLINE_K * ((qb.discipline - BAIL_DISCIPLINE_PIVOT) / 24.0)
              + DEFER_POCKET_BIAS.get(pocket, 0.0)
              + deferValueBonus(targets, checkpoint, lastCheckpoint))
    return rng.random() < max(0.02, min(0.97, chance))


def willFreeze(qb: QbProfile, rng) -> bool:
    """He holds it without a reason to — the indecisive hold, not the patient one.

    ⚠️ THIS IS THE PATH TO THE SACK. Every other outcome is a decision; this is the
    absence of one, and it is the only way a quarterback who cannot read the field ends up
    still holding the ball when the pocket goes.
    """
    chance = (FREEZE_BASE
              - FREEZE_VISION_SLOPE * (qb.vision - DEFER_VISION_PIVOT)
              - FREEZE_COMPOSURE_K * qb.composure)
    return rng.random() < max(0.0, min(0.9, chance))


def redZoneBailSuppression(yardsToEndzone) -> float:
    """How much less willing he is to give the down up, this close to the end zone."""
    if yardsToEndzone is None or yardsToEndzone >= BAIL_REDZONE_YARDS:
        return 0.0
    closeness = (BAIL_REDZONE_YARDS - max(0.0, yardsToEndzone)) / BAIL_REDZONE_YARDS
    return BAIL_REDZONE_MAX_SUPPRESSION * closeness


def willBail(qb: QbProfile, rng, pocket=None, yardsToEndzone=None) -> bool:
    """Throw it away rather than force it.

    Discipline decides, the pocket sets the price, and the field position says what the
    down is worth giving up.
    """
    chance = (BAIL_BASE
              + BAIL_DISCIPLINE_SLOPE * (qb.discipline - BAIL_DISCIPLINE_PIVOT)
              + BAIL_POCKET_BIAS.get(pocket, 0.0)
              - redZoneBailSuppression(yardsToEndzone))
    # A Technician throws it away; a Scrambler is looking for a way out instead.
    if qb.archetype:
        import archetypes as _arch
        chance *= _arch.duressBias(qb.archetype, 'throwaway')
    return rng.random() < max(0.02, min(0.97, chance))


def forcesItUnderDuress(qb: QbProfile, rng) -> bool:
    """He is going down. Does the ball come out anyway?

    ⚠️ THE ANSWER USED TO BE ALWAYS NO — see FORCE_UNDER_DURESS_BASE. This is the throw
    that produces the classic interception, and its absence was being paid for twice, in
    the pick rate and in the sack rate.
    """
    chance = FORCE_UNDER_DURESS_BASE + FORCE_UNDER_DURESS_COMPOSURE_K * qb.composure
    return rng.random() < max(0.02, min(0.97, chance))


def readableAt(targets: List[dict], checkpoint: int) -> List[dict]:
    """The receivers the quarterback is actually ON at this beat.

    ⚠️ A PASS PLAY IS TIMED AND HE WORKS A PROGRESSION. The first build scanned every
    receiver at every checkpoint and threw to whoever happened to be most open, which is not
    how a pass play works — on a Four Verticals the go route was competing with the
    checkdown at the first beat, when it is not his read yet. That is why the deep game
    could not be tuned from the defer path: the outlet was never supposed to be his first
    read, so making him decline it was fixing the wrong end.

    A read is live once the play has reached it: reads open in order, and he keeps the ones
    he has already passed (a receiver who came open late is still there). `readOrder` is set
    by the concept; without one, everybody is live, which is the old behaviour and what the
    tests and the broken play rely on.
    """
    ordered = [t for t in targets if t.get('readOrder') is not None]
    if not ordered:
        return targets
    live = [t for t in ordered if t['readOrder'] <= checkpoint]
    # Always at least the primary, so the first beat is never blank.
    if not live:
        live = [min(ordered, key=lambda t: t['readOrder'])]
    # Anything with no read order at all is an outlet and stays available.
    return live + [t for t in targets if t.get('readOrder') is None]


def walk(sequence: List[Pocket], targets: List[dict], qb: QbProfile,
         hasCheckdown: bool = True, mustThrow: bool = False, rng=None,
         yardsToEndzone=None) -> Dict:
    """Walk the checkpoints and return what happened.

    Returns `{'decision', 'checkpoint', 'target', 'heldTooLong'}`. `checkpoint` is
    1-based — the moment he committed.
    """
    r = rng or _random
    n = len(sequence)
    if n == 0:
        return {'decision': Decision.THROWAWAY, 'checkpoint': 0, 'target': None,
                'heldTooLong': False}

    for i in range(1, n + 1):
        state = sequence[i - 1]
        isFinal = (i == n)
        # ⚠️ TWO READS, AND THEY ANSWER DIFFERENT QUESTIONS. `throwable` is who he throws to
        # (open enough, then most valuable); `best` is the most open man on the field, which
        # is what the FORCE and defer paths want. Collapsing them into one gave the ball to
        # the shortest route nearly every time.
        # ⚠️ `anticipation` READS ONE BEAT AHEAD, which is what throwing before the break
        # means — he puts it where the man WILL be. An ABILITY and not a save: nothing has
        # been lost, he simply sees it sooner. Bounded to ONE checkpoint, because reading
        # the whole play at its peak is not anticipation, it is clairvoyance.
        _readAt = i
        if qb.has(ANTICIPATION) and i < n:
            _ahead = _routes.bestThrowableAt(targets, i + 1, throwBar(sequence[i - 1]))
            if _ahead is not None:
                _here = _routes.bestThrowableAt(targets, i, throwBar(sequence[i - 1]))
                if (_here is None
                        or _routes.expectedValueOf(_ahead, i + 1)
                        > _routes.expectedValueOf(_here, i)):
                    _readAt = i + 1
        _live = readableAt(targets, i)
        throwable = _routes.bestThrowableAt(_live, _readAt, throwBar(sequence[i - 1]))
        best = throwable if throwable is not None else _routes.bestAt(_live, i)
        _openAt = _readAt if throwable is not None else i
        # ⚠️ FORCING IT MEANS THROWING TO THE MAN YOU WANTED, INTO THE COVERAGE HE IS IN —
        # so the forced target is the most VALUABLE read, never the most open one. Handing
        # FORCE the most-open receiver makes it a safe throw wearing a dangerous name, and
        # it took the interception with it: measured over 4,687 dropbacks, picks fell
        # 0.51% -> 0.02% of dropbacks, because after the throw bar EVERY pass in the game
        # went to a receiver who was genuinely open. A tight window is where a pick comes
        # from, and the sim is required to hold its interception rate.
        forced = (max(targets, key=lambda t: _routes.expectedValueOf(t, i))
                  if targets else None)
        openness = _routes.opennessOf(best, _openAt) if best else 0.0

        # 1. Someone is open enough — throw it. Pressure widens what counts as open, but
        #    only slightly (see THROW_BAR_PRESSURE_RELIEF).
        #
        # ⚠️ AN ADEQUATE THROW MUST NOT PRE-EMPT A BETTER ONE, or "hold for the deep shot"
        # cannot happen. This check used to return unconditionally, so the FIRST target to
        # clear the bar was always taken — measured on a four-checkpoint shot play, the
        # walk never once reached checkpoint 4, because the long route cleared at 3 and the
        # deep route it was waiting on was never read. A patient quarterback passing up a
        # marginal completion for a real one is the whole point of the deep drop.
        #
        # ⚠️ BUT A WIDE-OPEN RECEIVER IS ALWAYS TAKEN. Declining one to wait for something
        # else is not patience, it is a mistake no quarterback makes, and without this
        # guard high vision would start producing worse decisions than low vision.
        if best is not None and openness >= throwBar(state):
            # See TAKE_IT_ANYWAY_PATIENCE_RATIO: the bar for "just take it" rises when
            # something far more valuable is developing, and only then.
            takeBar = TAKE_IT_ANYWAY
            if not isFinal:
                nowValue = _routes.expectedValueOf(best, _openAt) if best else 0.0
                comingValue = max((_routes.expectedValueOf(t, cp)
                                   for t in targets for cp in range(i + 1, n + 1)),
                                  default=0.0)
                if nowValue > 0 and comingValue > nowValue * TAKE_IT_ANYWAY_PATIENCE_RATIO:
                    takeBar = TAKE_IT_ANYWAY_MAX
            if (openness >= takeBar
                    or isFinal
                    or state is Pocket.COLLAPSING
                    or not willDefer(qb, targets, i, n, r, state)):
                return _out(Decision.THROW, i, best, sequence)
            continue                      # passed up an adequate throw for a better one

        # 2. Not final: is something better coming, and does he see it?
        if not isFinal:
            # ⚠️ A COLLAPSING POCKET IS DECIDED HERE AND NOT DEFERRED PAST. There is no
            # next checkpoint to defer INTO if he is on the ground, so escape is checked
            # before the read — and a QB without it has already run out of menu, which is
            # the option-count model doing its work rather than a special case.
            if state is Pocket.COLLAPSING:
                if qb.has(ESCAPE) and qb.reaches(r, 'escape'):
                    return _out(Decision.ESCAPE, i, None, sequence)
                if qb.has(TUCK) and qb.reaches(r, 'scramble'):
                    return _out(Decision.SCRAMBLE, i, None, sequence)
                # Out of skills. The dump-off is the last rescue and it is rarely there —
                # unconditional availability absorbed every collapse and kept sacks at zero.
                # ⚠️ `mustThrow` forbids CONCEDING the ball, not being sacked. A sack
                # is not a choice, and a QB going down on fourth down is a real outcome —
                # but voluntarily dumping it off or throwing it away is exactly what the
                # flag exists to prevent.
                if hasCheckdown and not mustThrow and r.random() < CHECKDOWN_UNDER_COLLAPSE:
                    return _out(Decision.CHECKDOWN, i, None, sequence)
                if not mustThrow and willBail(qb, r, state, yardsToEndzone):
                    return _out(Decision.THROWAWAY, i, None, sequence)
                # He is not conceding it, so the ball comes out into coverage or it does
                # not come out at all.
                if forcesItUnderDuress(qb, r):
                    return _out(Decision.FORCE, i, forced, sequence)
                # ⚠️ Nothing is written here either — every option above has been ruled
                # out by not owning a skill, not being composed enough to reach for one,
                # or not getting the ball out with a defender arriving.
                return _out(Decision.SACK, i, None, sequence)
            elif willDefer(qb, targets, i, n, r, state):
                continue                      # patient: something better is coming
            elif willFreeze(qb, r):
                continue                      # indecisive: nothing is coming and he waits anyway
            if state is Pocket.CLEAN:
                # Clean pocket, nothing better coming, nobody open: he has time and no
                # target. Forcing it here is the impatient throw.
                if mustThrow or not willBail(qb, r, state, yardsToEndzone):
                    return _out(Decision.FORCE, i, forced, sequence)
                return _out(Decision.THROWAWAY, i, None, sequence)
            # ⚠️ CONCEDING IS ONE DECISION, AND ROLLING IT TWICE MAKES IT ALMOST CERTAIN.
            # This used to check down UNCONDITIONALLY whenever a back was available and
            # only then roll for the throwaway, so a pressured quarterback with nobody open
            # essentially never threw the ball into a window. The engine it replaced threw
            # into sub-48 coverage on 18.4% of dropbacks; this walk managed 3.9%, and the
            # interception rate went with it (0.51% -> 0.02% of dropbacks) — a guardrail
            # the sim is not allowed to move.
            #
            # So: bail or throw, decided ONCE. Only then does the dump-off beat the
            # throwaway, because a back in the flat is the better of the two concessions.
            if not mustThrow and willBail(qb, r, state, yardsToEndzone):
                if hasCheckdown and r.random() < CHECKDOWN_RATE:
                    return _out(Decision.CHECKDOWN, i, None, sequence)
                return _out(Decision.THROWAWAY, i, None, sequence)
            return _out(Decision.FORCE, i, forced, sequence)

        # 3. Final checkpoint — DEFER is gone, so the menu is what he owns.
        return _out(_final(state, qb, best, hasCheckdown, mustThrow, r, yardsToEndzone),
                        i, best, sequence)

    return _out(Decision.THROWAWAY, n, None, sequence)


def _final(state: Pocket, qb: QbProfile, best, hasCheckdown, mustThrow, rng,
           yardsToEndzone=None) -> Decision:
    """The last moment. Nothing is coming, so this is purely what is available."""
    if mustThrow:
        return Decision.FORCE
    if state is Pocket.COLLAPSING:
        # ⚠️ THE SACK IS WHAT REMAINS, not a behaviour that was written. Every other
        # option here is gated on owning a skill or on being composed enough to reach for
        # it, so a QB with neither has one outcome left. That is how "taking the sack is
        # for low-rated players" becomes true without being coded.
        # ⚠️ ESCAPE IS TRIED BEFORE TUCK, AND THE OTHER ORDER STARVES IT TO NOTHING. TUCK
        # asks for LESS mobility (76) than ESCAPE (82), so every quarterback who can escape
        # can also run — testing TUCK first means escape only ever fires when the tuck roll
        # happens to fail. Measured: of the collapses reaching a quarterback who OWNED
        # escape (81.8% of them, since the median mobility at collapse is 83 against a
        # threshold of 82), the split was scramble 17 to escape 1.
        #
        # It is also backwards as football. Escaping the pocket is extending the play to
        # keep LOOKING; tucking it is what he does when that produces nothing — which is
        # precisely the ladder `broken_play.resolve` walks, and it cannot be reached from
        # a decision that never fires.
        if qb.has(ESCAPE) and qb.reaches(rng, 'escape'):
            return Decision.ESCAPE
        if qb.has(TUCK) and qb.reaches(rng, 'scramble'):
            return Decision.SCRAMBLE
        if hasCheckdown and rng.random() < CHECKDOWN_UNDER_COLLAPSE:
            return Decision.CHECKDOWN
        if willBail(qb, rng, state, yardsToEndzone):
            return Decision.THROWAWAY
        if forcesItUnderDuress(qb, rng):
            return Decision.FORCE
        return Decision.SACK
    if state is Pocket.PRESSURED:
        # ⚠️ THIS BRANCH HAD NO ESCAPE IN IT AT ALL, and it is where nearly every scramble
        # comes from — PRESSURED is far more common than COLLAPSING, so a pocket that was
        # merely disturbed sent every mobile quarterback straight to tucking it. Escaping
        # is MORE available here than under a full collapse, not less: he still has a
        # moment, which is exactly what buying another look requires.
        #
        # Its absence made `broken_play.resolve` unreachable — 0 broken plays in 4,027
        # dropbacks — so the whole off-script phase was dead code reached through a
        # decision that could not fire.
        if qb.has(ESCAPE) and qb.reaches(rng):
            return Decision.ESCAPE
        if qb.has(TUCK) and qb.reaches(rng, 'scramble'):
            return Decision.SCRAMBLE
        if willBail(qb, rng, state, yardsToEndzone):
            return Decision.THROWAWAY
        return Decision.FORCE
    # Clean pocket, nobody open, nothing coming: the disciplined bail or the impatient
    # throw. This is the interception cell.
    #
    # ⚠️ ONE BAIL ROLL, for the reason above — two consecutive rolls of the same predicate
    # square the odds of conceding and left forcing at (1-p)^2.
    if willBail(qb, rng, state, yardsToEndzone):
        if hasCheckdown and rng.random() < CHECKDOWN_RATE:
            return Decision.CHECKDOWN
        return Decision.THROWAWAY
    return Decision.FORCE


def _out(decision: Decision, checkpoint: int, target, sequence) -> Dict:
    """⚠️ `openness` IS THE DEVELOPED READ, AND IT HAS TO LEAVE THIS MODULE.

    The whole route model says a deep route is not there yet at checkpoint 1 and a short
    route is gone by checkpoint 3 — and none of that reached the engine, which scores the
    catch and the interception off the RAW openness the receiver peaks at. So a forced
    throw into coverage was resolved as a throw to an open man: measured, raising the bar
    took forced throws from 3.7% of dropbacks to 8.2% and the interception rate did not
    move at all (0.26% -> 0.23%), because every one of those throws was being priced as
    though the receiver were wide open.

    At a receiver's OWN peak this is exactly the raw value, so an ordinary throw is
    unchanged and only the early and the late ones are repriced.
    """
    openness = None
    if target is not None and checkpoint >= 1:
        openness = _routes.opennessOf(target, checkpoint)
    return {
        'decision': decision,
        'checkpoint': checkpoint,
        'target': target,
        'openness': openness,
        'heldTooLong': _pocket.heldTooLong(sequence, checkpoint - 1),
    }
