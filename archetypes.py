"""What a player DOES when the play breaks down — derived, never assigned.

Owner, 2026-08-28: "not all QBs will pull down the ball and run, some might just throw the
ball away, some might take the sack (kind of an anti-flair, mostly for low rated players),
some might roll out and try to make a play."

⚠️ THE WHOLE DESIGN CONSTRAINT IN ONE LINE: BUILD THE ARCHETYPE FROM A CONTRAST, NEVER FROM
A CLUSTER. Generation makes good players good at everything, so every single attribute
correlates with overall rating (+0.33 to +0.53 measured over the league) and any
single-attribute archetype is a rating ladder wearing a costume. This codebase has already
been bitten by exactly that: `flairOf` correlates +0.77 with `instinct`, which is why the
audible grid uses `_undiscipline` instead.

But the attributes fall into two clusters that correlate NEGATIVELY with each other, and
the contrast between them is nearly free of quality. Measured over 192 rostered players:

    mental cluster alone        +0.53 with rating   — a ladder
    physical cluster alone      +0.29               — a ladder
    mental MINUS physical       -0.20               — a STYLE axis
    pressure handling           -0.06               — a second style axis
    the two axes against each   +0.09               — genuinely independent

⚠️ AND THE OWNER'S FOUR EXAMPLES LAND IN THE 2x2 UNPROMPTED, which is the encouraging part:
the axes were chosen from the correlation structure, not from his list.

⚠️ "TAKING THE SACK IS FOR LOW-RATED PLAYERS" AND RATING-NEUTRALITY LOOK CONTRADICTORY AND
ARE NOT:

    The ARCHETYPE decides WHAT you do under duress.
    The RATING decides HOW OFTEN you are under duress at all.

A well-rated Statue rarely faces a collapsed pocket with nobody open; when he does, he goes
down. A poor one faces it on a third of his dropbacks. The sack-taker therefore reads as a
low-rated trait in the box score — which is what a viewer notices — without the archetype
being a rating proxy. If archetypes were assigned by rating, every bad quarterback would be
the same bad quarterback.
"""
from typing import Optional

# The two clusters. ⚠️ Membership is the measured correlation structure, not a taxonomy —
# `accuracy` sits with the PHYSICAL group because that is how it behaves in the data.
MENTAL = ('creativity', 'xFactor', 'discipline', 'instinct', 'focus', 'vision')
PHYSICAL = ('agility', 'speed', 'accuracy')

# ⚠️ MEASURED PIVOTS, NOT ZERO. The raw contrast runs -26 to +57 with a median of 21.4
# because the mental cluster averages higher than the physical one league-wide, so
# splitting at 0 would call almost everybody a pocket player. Taken from 192 rostered
# players; re-measure if generation moves.
STYLE_PIVOT = 21.4          # mental-minus-physical above this = pocket, below = athlete
COMPOSURE_PIVOT = 0.0       # pressureHandling at or above this = composed

# ── The four ────────────────────────────────────────────────────────────────
# Named for what they DO, which is the only thing the archetype decides.
IMPROVISER = 'improviser'   # athlete + composed — rolls out and makes a play
SCRAMBLER = 'scrambler'     # athlete + rattled  — pulls it down and runs
TECHNICIAN = 'technician'   # pocket  + composed — throws it away
STATUE = 'statue'           # pocket  + rattled  — takes the sack

LABELS = {IMPROVISER: 'Improviser', SCRAMBLER: 'Scrambler',
          TECHNICIAN: 'Technician', STATUE: 'Statue'}
ALL = (IMPROVISER, SCRAMBLER, TECHNICIAN, STATUE)


def _mean(attrs, names) -> float:
    vals = [float(getattr(attrs, n, 0) or 0) for n in names]
    return sum(vals) / len(vals) if vals else 0.0


def styleAxis(attrs) -> float:
    """Positive = pocket player, negative = athlete. Centred on the measured pivot."""
    return (_mean(attrs, MENTAL) - _mean(attrs, PHYSICAL)) - STYLE_PIVOT


def composureAxis(attrs) -> float:
    """Positive = composed under duress."""
    return float(getattr(attrs, 'pressureHandling', 0) or 0) - COMPOSURE_PIVOT


def archetypeOf(attrs) -> str:
    pocket = styleAxis(attrs) >= 0
    composed = composureAxis(attrs) >= 0
    if pocket:
        return TECHNICIAN if composed else STATUE
    return IMPROVISER if composed else SCRAMBLER


def labelFor(archetype: str) -> str:
    return LABELS.get(archetype, str(archetype))


# ── What each one reaches for when the pocket goes ──────────────────────────
# ⚠️ MULTIPLIERS ON EXISTING DECISIONS, NOT NEW BRANCHES. The duress menu already exists
# and is already gated on owning the skill — an archetype must not hand a quarterback an
# option he has not learned, or it becomes a second, competing ownership system.
#
# ⚠️ AND THEY ARE DELIBERATELY MILD. A Scrambler who ALWAYS runs is not an archetype, it is
# a scripted player; these tilt a decision that was already going to be made several ways.
# Each column multiplies the chance that option is taken when it comes up.
DURESS_BIAS = {
    IMPROVISER: {'escape': 1.55, 'scramble': 0.85, 'throwaway': 0.95, 'sack': 0.80},
    SCRAMBLER:  {'escape': 0.85, 'scramble': 1.60, 'throwaway': 0.80, 'sack': 0.90},
    TECHNICIAN: {'escape': 0.90, 'scramble': 0.75, 'throwaway': 1.45, 'sack': 0.85},
    STATUE:     {'escape': 0.70, 'scramble': 0.70, 'throwaway': 0.85, 'sack': 1.50},
}


def duressBias(archetype: str, option: str) -> float:
    return DURESS_BIAS.get(archetype, {}).get(option, 1.0)
