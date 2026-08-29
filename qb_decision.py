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


# Skills this module knows about. Owned per player (see the plan's Part V): quality decides
# HOW MANY, identity decides WHICH.
ESCAPE = 'escape'
TUCK = 'tuck_and_run'

# Openness a target needs before it counts as a throw rather than a force.
THROW_BAR = 48.0
# ⚠️ Above this a receiver is taken NOW, whatever else is developing. Declining a wide-open
# man to wait is not patience, and without this guard better vision would start producing
# worse decisions than worse vision.
TAKE_IT_ANYWAY = 70.0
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
CHECKDOWN_UNDER_COLLAPSE = 0.12

# Bailing out (throwaway) is the disciplined alternative to forcing it.
BAIL_DISCIPLINE_PIVOT = 76.0
BAIL_DISCIPLINE_SLOPE = 0.022
BAIL_BASE = 0.5


class QbProfile:
    """Everything the walk needs to know about one quarterback.

    ⚠️ `skills` is the whole of the option-count model. An empty set is not a bug — a third
    of the league owns nothing, and that population is what makes the rest legible.
    """

    def __init__(self, vision=78.0, discipline=78.0, composure=0.0, skills=None,
                 mobility=78.0):
        self.vision = float(vision)
        self.discipline = float(discipline)
        # -1..+1, the confidence/determination state from the engine. ⚠️ This is the
        # "locked in versus checked out" axis, and it gates whether a skill is REACHED for
        # at all — a three-skill star having a bad afternoon plays like a one-skill one.
        self.composure = max(-1.0, min(1.0, float(composure)))
        self.skills: Set[str] = set(skills or ())
        self.mobility = float(mobility)

    def has(self, skill: str) -> bool:
        return skill in self.skills

    def reaches(self, rng) -> bool:
        """Does he actually go for it? Composure decides."""
        chance = 0.55 + 0.4 * self.composure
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
    best = _routes.bestAt(targets, checkpoint)
    if best is None:
        return False
    now = _routes.opennessAt(best.get('openness', 0) or 0, _tierOf(best), checkpoint)
    for later in range(checkpoint + 1, lastCheckpoint + 1):
        b = _routes.bestAt(targets, later)
        if b is None:
            continue
        if _routes.opennessAt(b.get('openness', 0) or 0, _tierOf(b), later) > now:
            return True
    return False


def willDefer(qb: QbProfile, targets, checkpoint, lastCheckpoint, rng) -> bool:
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
              + DEFER_DISCIPLINE_K * ((qb.discipline - BAIL_DISCIPLINE_PIVOT) / 24.0))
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


def willBail(qb: QbProfile, rng) -> bool:
    """Throw it away rather than force it. Discipline decides."""
    chance = BAIL_BASE + BAIL_DISCIPLINE_SLOPE * (qb.discipline - BAIL_DISCIPLINE_PIVOT)
    return rng.random() < max(0.02, min(0.97, chance))


def walk(sequence: List[Pocket], targets: List[dict], qb: QbProfile,
         hasCheckdown: bool = True, mustThrow: bool = False, rng=None) -> Dict:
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
        best = _routes.bestAt(targets, i)
        openness = (_routes.opennessAt(best.get('openness', 0) or 0, _tierOf(best), i)
                    if best else 0.0)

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
            if (openness >= TAKE_IT_ANYWAY
                    or isFinal
                    or state is Pocket.COLLAPSING
                    or not willDefer(qb, targets, i, n, r)):
                return _out(Decision.THROW, i, best, sequence)
            continue                      # passed up an adequate throw for a better one

        # 2. Not final: is something better coming, and does he see it?
        if not isFinal:
            # ⚠️ A COLLAPSING POCKET IS DECIDED HERE AND NOT DEFERRED PAST. There is no
            # next checkpoint to defer INTO if he is on the ground, so escape is checked
            # before the read — and a QB without it has already run out of menu, which is
            # the option-count model doing its work rather than a special case.
            if state is Pocket.COLLAPSING:
                if qb.has(ESCAPE) and qb.reaches(r):
                    return _out(Decision.ESCAPE, i, None, sequence)
                if qb.has(TUCK) and qb.reaches(r):
                    return _out(Decision.SCRAMBLE, i, None, sequence)
                # Out of skills. The dump-off is the last rescue and it is rarely there —
                # unconditional availability absorbed every collapse and kept sacks at zero.
                # ⚠️ `mustThrow` forbids CONCEDING the ball, not being sacked. A sack
                # is not a choice, and a QB going down on fourth down is a real outcome —
                # but voluntarily dumping it off or throwing it away is exactly what the
                # flag exists to prevent.
                if hasCheckdown and not mustThrow and r.random() < CHECKDOWN_UNDER_COLLAPSE:
                    return _out(Decision.CHECKDOWN, i, None, sequence)
                if not mustThrow and willBail(qb, r):
                    return _out(Decision.THROWAWAY, i, None, sequence)
                # ⚠️ Nothing is written here either — every option above has been ruled
                # out by not owning a skill or not being composed enough to reach for one.
                return _out(Decision.SACK, i, None, sequence)
            elif willDefer(qb, targets, i, n, r):
                continue                      # patient: something better is coming
            elif willFreeze(qb, r):
                continue                      # indecisive: nothing is coming and he waits anyway
            if state is Pocket.CLEAN:
                # Clean pocket, nothing better coming, nobody open: he has time and no
                # target. Forcing it here is the impatient throw.
                if mustThrow or not willBail(qb, r):
                    return _out(Decision.FORCE, i, best, sequence)
                return _out(Decision.THROWAWAY, i, None, sequence)
            if hasCheckdown and not mustThrow:
                return _out(Decision.CHECKDOWN, i, None, sequence)
            if not mustThrow and willBail(qb, r):
                return _out(Decision.THROWAWAY, i, None, sequence)
            return _out(Decision.FORCE, i, best, sequence)

        # 3. Final checkpoint — DEFER is gone, so the menu is what he owns.
        return _out(_final(state, qb, best, hasCheckdown, mustThrow, r), i, best, sequence)

    return _out(Decision.THROWAWAY, n, None, sequence)


def _final(state: Pocket, qb: QbProfile, best, hasCheckdown, mustThrow, rng) -> Decision:
    """The last moment. Nothing is coming, so this is purely what is available."""
    if mustThrow:
        return Decision.FORCE
    if state is Pocket.COLLAPSING:
        # ⚠️ THE SACK IS WHAT REMAINS, not a behaviour that was written. Every other
        # option here is gated on owning a skill or on being composed enough to reach for
        # it, so a QB with neither has one outcome left. That is how "taking the sack is
        # for low-rated players" becomes true without being coded.
        if qb.has(TUCK) and qb.reaches(rng):
            return Decision.SCRAMBLE
        if qb.has(ESCAPE) and qb.reaches(rng):
            return Decision.ESCAPE
        if hasCheckdown and rng.random() < CHECKDOWN_UNDER_COLLAPSE:
            return Decision.CHECKDOWN
        if willBail(qb, rng):
            return Decision.THROWAWAY
        return Decision.SACK
    if state is Pocket.PRESSURED:
        if qb.has(TUCK) and qb.reaches(rng):
            return Decision.SCRAMBLE
        if willBail(qb, rng):
            return Decision.THROWAWAY
        return Decision.FORCE
    # Clean pocket, nobody open, nothing coming: the disciplined bail or the impatient
    # throw. This is the interception cell.
    if hasCheckdown and willBail(qb, rng):
        return Decision.CHECKDOWN
    if willBail(qb, rng):
        return Decision.THROWAWAY
    return Decision.FORCE


def _out(decision: Decision, checkpoint: int, target, sequence) -> Dict:
    return {
        'decision': decision,
        'checkpoint': checkpoint,
        'target': target,
        'heldTooLong': _pocket.heldTooLong(sequence, checkpoint - 1),
    }
