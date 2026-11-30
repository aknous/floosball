"""
Gameplan module — pre-game coaching strategy + per-play defensive scheme selection.

OffensiveGameplan: run/pass ratio, gap distribution, pass depth, aggressiveness.
DefensiveGameplan: coverage type, blitz packages, run-stop focus, aggressiveness.
getDefensiveScheme(): per-play multipliers + coverage/blitz decisions.
adjustOffensiveGameplan(): halftime adjustment based on first-half offensive stats.
adjustDefensiveGameplan(): halftime adjustment based on what opponent's offense did.
"""

import random as _random
import numpy as np
from enum import Enum

from constants import RATING_SCALE_MIN, RATING_RANGE

# Master switch for ALL gameplan influence on play (the offensive weight mods in
# Game._applyGameplanMods AND the per-play defensive scheme below). Experiments
# toggle this to measure the gameplan system's total contribution; production
# leaves it True.
WIRING_ENABLED = True


# ---------------------------------------------------------------------------
# Coverage & Blitz enums
# ---------------------------------------------------------------------------

class CoverageType(Enum):
    """How the secondary covers receivers on a given play."""
    MAN = 'man'       # 1-on-1; individual matchups dominate
    ZONE = 'zone'     # Area-based; pooled coverage, soft spots between zones
    MATCH = 'match'   # Hybrid; start zone, switch to man when receiver enters zone

# a plan with no coach behind it (and the base plan): man about 30% of the time, as the NFL plays it (`generateDefensiveGameplan`)
COACHLESS_COVERAGE = {CoverageType.MAN: 0.30, CoverageType.ZONE: 0.52, CoverageType.MATCH: 0.18}

class BlitzPackage(Enum):
    """Who rushes the QB beyond the base DE pass rush."""
    BASE = 'base'           # DE only — no extra rushers
    LB_BLITZ = 'lb_blitz'   # DE + LB — TE left uncovered
    SAFETY_BLITZ = 'safety_blitz'  # DE + S — deep help gone, big play risk
    ALL_OUT = 'all_out'     # DE + LB + S — massive pressure, skeletal coverage


# ---------------------------------------------------------------------------
# Offensive Gameplan
# ---------------------------------------------------------------------------

# What a screen is measured against. `SCREEN_BLITZ_NORM` is `DefensiveGameplan.blitzFrequency`'s base
# rate: a defense blitzing more than its norm is a defense a back screen is for. `SCREEN_PRESSURE_NORM`
# is the share of dropbacks that end in a sack, a scramble or a throw under pressure in a normal game.
SCREEN_TROUBLE_GAIN = 2.0     # a passing game half as good as average -> full screen lean at best mind
SCREEN_MIN_DROPBACKS = 6      # fewer and the pressure read is noise
SCREEN_BLITZ_NORM = 0.25
SCREEN_PRESSURE_NORM = 0.20


class OffensiveGameplan:
    def __init__(self):
        self.runPassRatio: float = 0.5            # 0=all pass, 1=all run
        self.gapDistribution: dict = {'A-gap': 0.33, 'B-gap': 0.33, 'C-gap': 0.34}
        # (passDepthDistribution retired 2026-07 — it was never read; pass depth is
        #  driven by the play-weight table + passDepthBias below.)
        # Mid-game pass-depth bias (set by adjustOffensiveGameplan when a smart
        # coach senses the offense is stalling). +1 = full quick/short game to
        # move the chains; 0 = neutral. Consumed by Game._applyGameplanMods.
        self.passDepthBias: float = 0.0
        # ⚠️ SCREENS ARE AN ANSWER, SO THEY ARE CALLED FOR A REASON (owner, 2026-09-28: *"they're easy
        # completions for the QB. its something coaches should call if they're having trouble with the
        # passing game. and RB screens, if the defense is blitzing or theyre getting pressure often"*).
        # 0 = the base rate, 1 = the coach leaning on them. Set by adjustOffensiveGameplan, read by
        # Game._selectPassPlay.
        self.screenBias: float = 0.0              # receiver screens: the passing game is struggling
        self.rbScreenBias: float = 0.0            # back screens: the defense is getting after the passer
        self.bootBias: float = 0.0                # the bootleg: the defense is blitzing (`BOOT_BLITZ_NORM`)
        self.aggressiveness: float = 0.5          # affects 4th-down go-for-it thresholds


def generateOffensiveGameplan(coach, offenseTeam, defenseTeam) -> OffensiveGameplan:
    """
    Build a pre-game offensive gameplan from coach scouting of the opponent.
    Falls back to neutral defaults if coach is None.
    """
    plan = OffensiveGameplan()
    if coach is None:
        return plan

    accuracy = (coach.offensiveMind - RATING_SCALE_MIN) / RATING_RANGE  # 0.0 at 60, 1.0 at 100
    noise = (1.0 - accuracy) * 0.25

    # Evaluate RB vs. opponent run defense
    rb = getattr(offenseTeam, 'rosterDict', {}).get('rb', None)
    rbPower = getattr(getattr(rb, 'attributes', None), 'power', 50) if rb else 50
    rbSpeed = getattr(getattr(rb, 'attributes', None), 'speed', 50) if rb else 50
    # Talent signal uses the RB's OVERALL offensive rating (not just power+speed)
    # so a genuinely elite back — receiving, vision, the works — leans the plan run.
    rbTalent = getattr(getattr(rb, 'attributes', None), 'overallRating', (rbPower + rbSpeed) / 2.0) if rb else 50
    oppRunDef = getattr(defenseTeam, 'defenseRunCoverageRating', 50)

    runAdvantage = (rbTalent - oppRunDef) / 100.0   # roughly -0.5 to +0.5
    # Stronger coefficient (0.3->0.5) + smaller ratio noise so a great RB isn't
    # washed out by a low-offensiveMind coach's randomness.
    ratioNoise = (1.0 - accuracy) * 0.10
    ratio = 0.5 + runAdvantage * 0.5 + np.random.normal(0, ratioNoise)
    # Talent floor for STUDS ONLY (>88 ~ 4-5-star): a genuinely elite back gets a
    # run-lean starting plan regardless of matchup/noise, so he's never handed a
    # pass-first script. Average/weak backs get no floor (their plan can be
    # pass-leaning). 90 -> 0.525, 96 -> 0.60, 100 -> 0.65. The live RB feed in
    # Game._applyMatchupMods is what keeps him fed if the run gets stuffed.
    talentFloor = (0.5 + (rbTalent - 88) / 80.0) if rbTalent > 88 else 0.0
    plan.runPassRatio = float(np.clip(max(ratio, talentFloor), 0.25, 0.80))

    # Gap distribution: speed back → edge (C-gap), power back → inside (A-gap)
    isSpeedBack = rbSpeed > rbPower
    if isSpeedBack:
        baseGaps = {'A-gap': 0.25, 'B-gap': 0.30, 'C-gap': 0.45}
    else:
        baseGaps = {'A-gap': 0.45, 'B-gap': 0.35, 'C-gap': 0.20}

    for gap in baseGaps:
        baseGaps[gap] = max(0.05, baseGaps[gap] + float(np.random.normal(0, noise * 0.3)))
    total = sum(baseGaps.values())
    plan.gapDistribution = {k: v / total for k, v in baseGaps.items()}

    plan.aggressiveness = (coach.aggressiveness - RATING_SCALE_MIN) / RATING_RANGE  # 0.0–1.0
    return plan


# ---------------------------------------------------------------------------
# Defensive Gameplan
# ---------------------------------------------------------------------------

class DefensiveGameplan:
    def __init__(self):
        self.blitzFrequency: float = 0.25         # base blitz rate
        self.runStopFocus: float = 0.5            # 0=pass-focused, 1=run-focused
        self.aggressiveness: float = 0.5          # affects turnover-forcing tendencies
        self.defensiveMind: float = 0.5           # smart-coach factor (0-1 normalized)
        # Coverage assignments: opponent receiver slot → defending player
        # e.g. {'wr1': <PlayerWR acting as CB>, 'wr2': <PlayerWR>, 'te': <PlayerRB as LB>, 'rb': <PlayerQB as S>}
        self.coverageAssignments: dict = {}
        # Pass rusher: the defensive end (TE playing DE)
        self.passRusher = None

        # --- Phase 4: coverage & blitz ---
        # Base coverage tendency weights (sum to 1.0)
        self.coverageTendency: dict = dict(COACHLESS_COVERAGE)
        # Blitz package weights when a blitz IS called (sum to 1.0)
        self.blitzPackageWeights: dict = {
            BlitzPackage.LB_BLITZ: 0.55,
            BlitzPackage.SAFETY_BLITZ: 0.30,
            BlitzPackage.ALL_OUT: 0.15,
        }


def _assignCoverage(coach, defenseTeam, offenseTeam):
    """Assign individual defenders to opponent receivers.

    Defense positions (two-way):
      - defenseTeam WR1, WR2 → play CB (cover opponent WRs)
      - defenseTeam RB → plays LB (covers opponent TE)
      - defenseTeam QB → plays S (covers opponent RB / deep help)
      - defenseTeam TE → plays DE (pass rush, not coverage)

    Good coaches (high defensiveMind) match their best CB to the opponent's
    best WR. Poor coaches get it wrong ~60% of the time.
    """
    assignments = {}

    # Defensive players
    cb1 = getattr(defenseTeam, 'rosterDict', {}).get('wr1')  # CB
    cb2 = getattr(defenseTeam, 'rosterDict', {}).get('wr2')  # CB
    lb = getattr(defenseTeam, 'rosterDict', {}).get('rb')    # LB
    safety = getattr(defenseTeam, 'rosterDict', {}).get('qb') # S
    de = getattr(defenseTeam, 'rosterDict', {}).get('te')    # DE

    # Opponent receivers
    oppWr1 = getattr(offenseTeam, 'rosterDict', {}).get('wr1')
    oppWr2 = getattr(offenseTeam, 'rosterDict', {}).get('wr2')

    # Determine which CB is better at coverage
    if cb1 and cb2:
        cb1Cov = cb1.attributes.getDefensiveAttributes(cb1.position).get('coverage', 70)
        cb2Cov = cb2.attributes.getDefensiveAttributes(cb2.position).get('coverage', 70)
        bestCB, worstCB = (cb1, cb2) if cb1Cov >= cb2Cov else (cb2, cb1)

        # Determine which opponent WR is more dangerous
        oppWr1Rating = getattr(oppWr1, 'offensiveRating', 70) if oppWr1 else 70
        oppWr2Rating = getattr(oppWr2, 'offensiveRating', 70) if oppWr2 else 70
        bestOppSlot = 'wr1' if oppWr1Rating >= oppWr2Rating else 'wr2'
        worstOppSlot = 'wr2' if bestOppSlot == 'wr1' else 'wr1'

        # Coach quality determines if assignment is optimal
        if coach is not None:
            accuracy = (coach.defensiveMind - RATING_SCALE_MIN) / RATING_RANGE
            # Good coach: high chance of correct assignment
            # correctProb ranges from ~0.4 (worst coach) to ~1.0 (best coach)
            correctProb = 0.4 + accuracy * 0.6
            if _random.random() < correctProb:
                assignments[bestOppSlot] = bestCB
                assignments[worstOppSlot] = worstCB
            else:
                assignments[bestOppSlot] = worstCB
                assignments[worstOppSlot] = bestCB
        else:
            # No coach: random assignment
            assignments['wr1'] = cb1
            assignments['wr2'] = cb2
    else:
        # Fallback if missing CBs
        if cb1:
            assignments['wr1'] = cb1
        if cb2:
            assignments['wr2'] = cb2

    # LB covers opponent TE
    if lb:
        assignments['te'] = lb

    # Safety covers opponent RB (checkdowns / deep help)
    if safety:
        assignments['rb'] = safety

    return assignments, de


def generateDefensiveGameplan(coach, defenseTeam, offenseTeam) -> DefensiveGameplan:
    """
    Build a pre-game defensive gameplan from coach scouting of the opponent.
    Falls back to neutral defaults if coach is None.
    """
    plan = DefensiveGameplan()

    # Assign individual coverage even without a coach (random assignments)
    plan.coverageAssignments, plan.passRusher = _assignCoverage(coach, defenseTeam, offenseTeam)

    if coach is None:
        plan.coverageTendency = dict(COACHLESS_COVERAGE)
        return plan

    accuracy = (coach.defensiveMind - RATING_SCALE_MIN) / RATING_RANGE  # 0.0 at 60, 1.0 at 100
    noise = (1.0 - accuracy) * 0.20

    # Evaluate opponent backfield vs. passing threat
    rb = getattr(offenseTeam, 'rosterDict', {}).get('rb', None)
    qb = getattr(offenseTeam, 'rosterDict', {}).get('qb', None)

    rbRating = getattr(rb, 'playerRating', RATING_SCALE_MIN) if rb else RATING_SCALE_MIN
    qbRating = getattr(qb, 'playerRating', RATING_SCALE_MIN) if qb else RATING_SCALE_MIN
    rbThreat = (rbRating - RATING_SCALE_MIN) / RATING_RANGE  # 0.0–1.0
    qbThreat = (qbRating - RATING_SCALE_MIN) / RATING_RANGE  # 0.0–1.0

    baseRunFocus = 0.5 + (rbThreat - qbThreat) * 0.3
    plan.runStopFocus = float(np.clip(
        baseRunFocus + np.random.normal(0, noise),
        0.2, 0.8
    ))

    aggrNorm = (coach.aggressiveness - RATING_SCALE_MIN) / RATING_RANGE  # 0.0–1.0
    plan.blitzFrequency = float(np.clip(
        aggrNorm * 0.4 + float(np.random.normal(0, noise * 0.5)),
        0.05, 0.5
    ))

    plan.aggressiveness = aggrNorm
    plan.defensiveMind = accuracy

    # --- Coverage tendency ---
    # Smart coaches (high defensiveMind) use more match coverage;
    # aggressive coaches favor man; conservative coaches favor zone.
    defMindNorm = accuracy  # reuse already-computed accuracy (0.0–1.0)
    # ⚠️ MAN ABOUT 30% OF THE TIME, AS THE NFL PLAYS IT (owner, 2026-11-30: *"I'm also wondering if its part of bad
    # defensive schemes"*). These were man 0.35-0.55, so the league played man on 45% of dropbacks against the NFL's 29%
    # (BDB 2023 coverage calls), and Cover 1 was its most porous call. 60 games: man 45 -> 33%, passing TDs 3.35 -> 2.95
    # (NFL 2.97), Y/A 7.86 -> 7.30 (7.1), TDs from 50+ out 1.32 -> 0.98. Aggressive coaches still lean man.
    manWeight = 0.25 + aggrNorm * 0.12       # aggressive → more man
    zoneWeight = 0.45 + (1 - aggrNorm) * 0.15  # conservative → more zone
    matchWeight = 0.10 + defMindNorm * 0.15   # smart → more match
    covTotal = manWeight + zoneWeight + matchWeight
    plan.coverageTendency = {
        CoverageType.MAN: manWeight / covTotal,
        CoverageType.ZONE: zoneWeight / covTotal,
        CoverageType.MATCH: matchWeight / covTotal,
    }

    # --- Blitz package weights ---
    # Aggressive coaches use more all-out blitzes; smart coaches use
    # targeted LB blitzes (lower risk) more than safety blitzes.
    lbWeight = 0.50 + defMindNorm * 0.15
    safetyWeight = 0.30 + aggrNorm * 0.10
    allOutWeight = 0.10 + aggrNorm * 0.15
    blitzTotal = lbWeight + safetyWeight + allOutWeight
    plan.blitzPackageWeights = {
        BlitzPackage.LB_BLITZ: lbWeight / blitzTotal,
        BlitzPackage.SAFETY_BLITZ: safetyWeight / blitzTotal,
        BlitzPackage.ALL_OUT: allOutWeight / blitzTotal,
    }

    return plan


# ---------------------------------------------------------------------------
# Per-play defensive scheme
# ---------------------------------------------------------------------------

def _pickCoverage(defGameplan, down: int, yardsToGo: int, quarter: int,
                   scoreDiff: int, clockSeconds: int) -> CoverageType:
    """Choose coverage type for this play based on tendency + situation."""
    weights = dict(defGameplan.coverageTendency)

    # Situational overrides
    if down == 3 and yardsToGo > 7:
        # 3rd & long: zone to prevent big play, or match
        weights[CoverageType.ZONE] *= 1.5
        weights[CoverageType.MAN] *= 0.7
    elif down in (1, 2) and yardsToGo <= 3:
        # Short yardage: man coverage is fine, keep it tight
        weights[CoverageType.MAN] *= 1.3
    elif quarter >= 4 and scoreDiff > 7 and clockSeconds < 480:
        # Protecting lead: zone / prevent defense
        weights[CoverageType.ZONE] *= 1.8
        weights[CoverageType.MAN] *= 0.5
    elif quarter >= 4 and scoreDiff < -7 and clockSeconds < 480:
        # Trailing big: man up and blitz
        weights[CoverageType.MAN] *= 1.6
        weights[CoverageType.ZONE] *= 0.6

    choices = list(weights.keys())
    probs = np.array([weights[c] for c in choices], dtype=float)
    probs /= probs.sum()
    return choices[int(np.random.choice(len(choices), p=probs))]


def _pickBlitz(defGameplan, down: int, yardsToGo: int, quarter: int,
               scoreDiff: int, clockSeconds: int) -> BlitzPackage:
    """Choose blitz package for this play (called only when blitz triggers)."""
    weights = dict(defGameplan.blitzPackageWeights)

    # Situational adjustments
    if down == 3 and yardsToGo > 10:
        # 3rd & very long: all-out is tempting but risky
        weights[BlitzPackage.ALL_OUT] *= 0.6
        weights[BlitzPackage.LB_BLITZ] *= 1.3
    elif quarter >= 4 and scoreDiff < -7 and clockSeconds < 300:
        # Desperate: all-out more likely
        weights[BlitzPackage.ALL_OUT] *= 1.8
        weights[BlitzPackage.SAFETY_BLITZ] *= 1.3
    elif quarter >= 4 and scoreDiff > 7:
        # Protecting lead: conservative blitz (LB only)
        weights[BlitzPackage.ALL_OUT] *= 0.3
        weights[BlitzPackage.SAFETY_BLITZ] *= 0.5
        weights[BlitzPackage.LB_BLITZ] *= 1.5

    choices = list(weights.keys())
    probs = np.array([weights[c] for c in choices], dtype=float)
    probs /= probs.sum()
    return choices[int(np.random.choice(len(choices), p=probs))]


def getDefensiveScheme(defGameplan, down: int, yardsToGo: int, fieldPos: int,
                       scoreDiff: int, quarter: int, clockSeconds: int) -> dict:
    """
    Return per-play rating multipliers plus coverage type and blitz package
    based on the defensive gameplan and current game situation.

    Returns dict with keys:
        runDefMult, passDefMult, passRushMult (floats)
        coverageType (CoverageType)
        blitzPackage (BlitzPackage or None)
    """
    neutral = {
        'runDefMult': 1.0, 'passDefMult': 1.0, 'passRushMult': 1.0,
        'coverageType': CoverageType.MAN, 'blitzPackage': None,
    }
    if defGameplan is None or not WIRING_ENABLED:
        return dict(neutral)

    blitz = defGameplan.blitzFrequency
    runFocus = defGameplan.runStopFocus
    aggr = defGameplan.aggressiveness

    runDefMult = 1.0
    passDefMult = 1.0
    passRushMult = 1.0

    # --- Pick coverage type ---
    coverageType = _pickCoverage(defGameplan, down, yardsToGo, quarter,
                                  scoreDiff, clockSeconds)

    # Coverage type effects on multipliers
    if coverageType == CoverageType.MAN:
        # Man: strong against short/quick passes, weaker vs crossing routes
        passDefMult += 0.05
    elif coverageType == CoverageType.ZONE:
        # Zone: softer individual coverage, but better against broken plays
        passDefMult -= 0.05
        runDefMult += 0.05   # zone defenders read and react to run
    elif coverageType == CoverageType.MATCH:
        # Match: hybrid, slight bonus to both but requires good safety play
        passDefMult += 0.03
        runDefMult += 0.02

    # --- Situational multiplier adjustments ---
    # ⚠️ INSIDE THE 20 THE FIELD ITSELF DOES THIS (Play._fieldCompression /
    # _compressOpenness, measured from NFL tracking). The flat red-zone bump below
    # (+0.15 pass D, +0.10 run D) was a stand-in for it and would charge it twice. And
    # the short-yardage stack's -0.15 pass D is a MIDFIELD fact (a loaded box is soft
    # behind it) that reached every goal-to-go from the 3 and every two-point try,
    # making a pass at the goal line EASIER — the opposite of football, where a short
    # throw there arrives with half the separation it has at midfield.
    from constants import GOAL_LINE_COMPRESSION_ENABLED
    redZone = fieldPos >= 80
    fieldDoesIt = GOAL_LINE_COMPRESSION_ENABLED and redZone
    if down == 3 and yardsToGo > 7:
        passDefMult += 0.15
        runDefMult -= 0.10
        passRushMult -= 0.10
    elif yardsToGo <= 3:
        # Short yardage — stack the box. This used to read `down in (1, 2)`,
        # which left 3rd- and 4th-and-short matching NO branch at all: the
        # defense stacked on 1st-and-2 but played neutral on 4th-and-1, the
        # single most run-committed situation in football. Late downs now get
        # the stack, and get MORE of it, because a stop there ends the drive.
        _lateDownStack = 1.0 if down <= 2 else 1.35
        runDefMult += 0.25 * _lateDownStack
        if not fieldDoesIt:
            passDefMult -= 0.15
        passRushMult += 0.10
    elif redZone:
        if not fieldDoesIt:
            passDefMult += 0.15
            runDefMult += 0.10
    elif quarter == 4 and scoreDiff > 7 and clockSeconds < 480:
        passDefMult += 0.20
        passRushMult -= 0.10
    elif quarter == 4 and scoreDiff < -7 and clockSeconds < 480:
        passRushMult += 0.30 * aggr
        passDefMult -= 0.15

    # --- Blitz decision ---
    blitzPackage = None
    if _random.random() < blitz:
        blitzPackage = _pickBlitz(defGameplan, down, yardsToGo, quarter,
                                   scoreDiff, clockSeconds)
        # Blitz effects
        if blitzPackage == BlitzPackage.LB_BLITZ:
            passRushMult += 0.25
            passDefMult -= 0.10  # TE is uncovered
        elif blitzPackage == BlitzPackage.SAFETY_BLITZ:
            passRushMult += 0.30
            passDefMult -= 0.20  # deep coverage gone
        elif blitzPackage == BlitzPackage.ALL_OUT:
            passRushMult += 0.50
            passDefMult -= 0.35  # skeletal coverage, any completion = big

    # Apply base run/pass focus from gameplan
    runDefMult += (runFocus - 0.5) * 0.50
    passDefMult += (0.5 - runFocus) * 0.50

    return {
        'runDefMult': max(0.5, runDefMult),
        'passDefMult': max(0.5, passDefMult),
        'passRushMult': max(0.5, passRushMult),
        'coverageType': coverageType,
        'blitzPackage': blitzPackage,
    }


# ---------------------------------------------------------------------------
# Halftime adjustments
# ---------------------------------------------------------------------------

def adjustOffensiveGameplan(plan: OffensiveGameplan, coach, offStats: dict, confidence: float = 1.0) -> None:
    """
    Mutate plan in-place based on first-half offensive performance.

    offStats keys: runPlays, runYards, passAttempts, passYards

    High-adaptability coaches make larger corrections; low-adaptability coaches
    stay closer to the original gameplan.

    `confidence` (0-1) scales the magnitude of every correction — used by the
    mid-game re-plan to shrink adjustments made on a thin sample (few plays) so a
    fluky quarter doesn't yank the plan. Defaults to 1.0 (the halftime call, which
    has a full half of data, is unchanged).
    """
    if coach is None or plan is None:
        return

    adaptFactor = (coach.adaptability - RATING_SCALE_MIN) / RATING_RANGE  # 0.0 at 60, 1.0 at 100

    ypc = offStats['runYards'] / max(1, offStats['runPlays'])
    ypa = offStats['passYards'] / max(1, offStats['passAttempts'])

    # Signal: how far above/below average each attack was (YPC avg ~4, YPA avg ~6)
    runSignal = max(-1.0, min(1.0, (ypc - 4.0) / 4.0))
    passSignal = max(-1.0, min(1.0, (ypa - 6.0) / 6.0))

    # Shift runPassRatio toward what worked; max shift ±0.25 at full adaptability
    shift = (runSignal - passSignal) * adaptFactor * 0.25 * confidence
    plan.runPassRatio = float(np.clip(plan.runPassRatio + shift, 0.25, 0.75))

    # If run game was consistently stuffed, diversify away from the overused gap
    if ypc < 3.0 and offStats['runPlays'] >= 5 and adaptFactor > 0.25:
        overusedGap = max(plan.gapDistribution, key=plan.gapDistribution.get)
        newDist = dict(plan.gapDistribution)
        redirectAmount = adaptFactor * 0.18 * confidence
        newDist[overusedGap] = max(0.20, newDist[overusedGap] - redirectAmount)
        others = [g for g in newDist if g != overusedGap]
        for g in others:
            newDist[g] = newDist[g] + redirectAmount / len(others)
        total = sum(newDist.values())
        plan.gapDistribution = {k: v / total for k, v in newDist.items()}

    # Stalling offense -> a SMART coach dials into a quick, high-percentage passing
    # game (move the chains, build rhythm) instead of pressing deep. Knowing the
    # plan isn't working is easy; knowing HOW to fix it is the offensive mind — so
    # the quality of this shift is gated by offensiveMind. A low-offensiveMind
    # coach flails (near-zero bias); a sharp one finds the quick game. Fires only
    # when BOTH attacks are below average (nothing is working); otherwise the bias
    # relaxes so the offense rides its normal (and deep) looks.
    offMindFactor = max(0.0, min(1.0, (coach.offensiveMind - RATING_SCALE_MIN) / RATING_RANGE))
    if runSignal < 0 and passSignal < 0:
        stall = min(1.0, (abs(runSignal) + abs(passSignal)) / 2.0)  # how replacement-level it looks
        target = min(1.0, offMindFactor * adaptFactor * stall * confidence * 1.6)
    else:
        target = 0.0
    # Ease toward the target rather than snapping, so a single fluky window doesn't
    # over-commit and a recovering offense unwinds the quick game smoothly.
    plan.passDepthBias = float(np.clip(plan.passDepthBias + (target - plan.passDepthBias) * 0.6, 0.0, 1.0))

    # ⚠️ SCREENS ANSWER TWO DIFFERENT PROBLEMS (owner, 2026-09-28). A receiver screen is an easy
    # completion, so it is what a coach reaches for when the passing game is struggling; a back screen
    # lets the rush in and throws over it, so it is the answer to a defense that is blitzing or
    # getting to the passer. Knowing the answer is the offensive mind, the same gate as the quick
    # game above; how firmly a thin sample is believed is `confidence`. Both ease toward their target
    # rather than snapping, so a recovering offense unwinds them.
    screenTarget = min(1.0, offMindFactor * max(0.0, -passSignal) * confidence * SCREEN_TROUBLE_GAIN)
    plan.screenBias = float(np.clip(plan.screenBias + (screenTarget - plan.screenBias) * 0.6, 0.0, 1.0))
    dropbacks = offStats.get('dropbacks', 0)
    rbTarget = 0.0
    if dropbacks >= SCREEN_MIN_DROPBACKS:
        blitzRate = offStats.get('blitzesFaced', 0) / dropbacks
        pressureRate = offStats.get('pressures', 0) / dropbacks
        heat = max((blitzRate - SCREEN_BLITZ_NORM) / SCREEN_BLITZ_NORM,
                   (pressureRate - SCREEN_PRESSURE_NORM) / SCREEN_PRESSURE_NORM)
        rbTarget = min(1.0, offMindFactor * max(0.0, heat) * confidence)
    plan.rbScreenBias = float(np.clip(plan.rbScreenBias + (rbTarget - plan.rbScreenBias) * 0.6, 0.0, 1.0))
    # ⚠️ THE BOOTLEG ANSWERS THE BLITZ (owner, 2026-10-16): the offense rolls the launch point away from the extra rusher.
    # The blitz alone, not pressure: a four-man rush getting home is the line's problem, a fifth man is the call's.
    bootTarget = 0.0
    if dropbacks >= SCREEN_MIN_DROPBACKS:
        from constants import BOOT_BLITZ_NORM
        blitzRate = offStats.get('blitzesFaced', 0) / dropbacks
        bootTarget = min(1.0, offMindFactor * max(0.0, (blitzRate - BOOT_BLITZ_NORM) / BOOT_BLITZ_NORM) * confidence)
    plan.bootBias = float(np.clip(getattr(plan, 'bootBias', 0.0) + (bootTarget - getattr(plan, 'bootBias', 0.0)) * 0.6,
                                  0.0, 1.0))


def adjustDefensiveGameplan(plan: DefensiveGameplan, coach, oppOffStats: dict, confidence: float = 1.0,
                            oppConcepts: dict = None) -> None:
    """
    Mutate plan in-place based on what the opponent's offense did in the first half.

    oppOffStats keys: runPlays, runYards, passAttempts, passYards,
                      wr1Yards (optional), wr2Yards (optional)
    oppConcepts: cumulative run-concept usage by the opponent offense
                 {power, draw, counter, sweep} — the D-coach reads these
                 tendencies and counters them (Phase 1b).

    `confidence` (0-1) scales every correction — the mid-game re-plan passes a
    sub-1.0 value when acting on a thin sample. Defaults to 1.0 (halftime call
    unchanged).
    """
    if coach is None or plan is None:
        return

    adaptFactor = (coach.adaptability - RATING_SCALE_MIN) / RATING_RANGE  # 0.0 at 60, 1.0 at 100

    # --- Counter the opponent's RUN-CONCEPT tendencies (playbook cat-and-mouse) ---
    # Shift the plan toward what BEATS each concept the offense leans on, scaled by
    # how adaptable the D-coach is. Draws punish the blitz -> blitz less; power/draws
    # hit inside -> stack the box; counters punish over-pursuit -> play disciplined;
    # sweeps need the edge sealed -> pursue harder. (counter vs sweep tug aggression
    # opposite ways, so a mixed ground game can't be fully taken away.)
    if oppConcepts:
        from constants import DEF_COUNTER_STRENGTH, DEF_COUNTER_MIN_RUNS
        _total = sum(oppConcepts.values())
        if _total >= DEF_COUNTER_MIN_RUNS:
            fdraw = oppConcepts.get('draw', 0) / _total
            fcounter = oppConcepts.get('counter', 0) / _total
            fsweep = oppConcepts.get('sweep', 0) / _total
            fpower = oppConcepts.get('power', 0) / _total
            # A team that keeps sneaking gets the box stacked on it. Weighted
            # ABOVE power because the sneak is the most interior run there is —
            # there is nowhere else to look — and because the sneak concept is
            # punished hardest by exactly this (edge.runFocus -0.55). Without
            # this the D-coach never learned the tendency: sneaks weren't in
            # the counter terms at all, so a team could sneak every short down
            # unopposed.
            fsneak = oppConcepts.get('sneak', 0) / _total
            a = adaptFactor * confidence * DEF_COUNTER_STRENGTH
            plan.blitzFrequency = float(np.clip(plan.blitzFrequency - a * fdraw * 0.9, 0.05, 0.50))
            plan.runStopFocus = float(np.clip(
                plan.runStopFocus + a * (fpower + fsneak * 1.3 + fdraw * 0.5) * 0.7, 0.20, 0.80))
            plan.aggressiveness = float(np.clip(plan.aggressiveness + a * (fsweep - fcounter) * 0.8, 0.0, 1.0))

    oppYPC = oppOffStats['runYards'] / max(1, oppOffStats['runPlays'])
    oppYPA = oppOffStats['passYards'] / max(1, oppOffStats['passAttempts'])

    runThreat = max(-1.0, min(1.0, (oppYPC - 4.0) / 4.0))
    passThreat = max(-1.0, min(1.0, (oppYPA - 6.0) / 6.0))

    # Shift run/pass focus toward stopping what the opponent did well
    focusShift = (runThreat - passThreat) * adaptFactor * 0.30 * confidence
    plan.runStopFocus = float(np.clip(plan.runStopFocus + focusShift, 0.20, 0.80))

    # Blitz more if opponent QB struggled, less if they thrived
    blitzShift = -passThreat * adaptFactor * 0.15 * confidence
    plan.blitzFrequency = float(np.clip(plan.blitzFrequency + blitzShift, 0.05, 0.50))

    # --- Coverage tendency adjustment ---
    # If opponent's passing game thrived → shift toward more zone (prevent big plays)
    # If opponent's passing game struggled → keep man (keep the pressure on)
    if adaptFactor > 0.3:
        if passThreat > 0.3:
            # Opponent passing well → more zone to take away deep shots
            shift = passThreat * adaptFactor * 0.15 * confidence
            plan.coverageTendency[CoverageType.ZONE] += shift
            plan.coverageTendency[CoverageType.MAN] -= shift * 0.7
            plan.coverageTendency[CoverageType.MATCH] -= shift * 0.3
        elif passThreat < -0.3:
            # Opponent struggling to pass → more man, keep it tight
            shift = abs(passThreat) * adaptFactor * 0.10 * confidence
            plan.coverageTendency[CoverageType.MAN] += shift
            plan.coverageTendency[CoverageType.ZONE] -= shift
        # Renormalize
        covTotal = sum(plan.coverageTendency.values())
        if covTotal > 0:
            plan.coverageTendency = {k: max(0.05, v / covTotal)
                                      for k, v in plan.coverageTendency.items()}
            covTotal2 = sum(plan.coverageTendency.values())
            plan.coverageTendency = {k: v / covTotal2
                                      for k, v in plan.coverageTendency.items()}

    # CB swap: if one WR is torching their assigned CB, high-adaptability coach swaps
    wr1Yards = oppOffStats.get('wr1Yards', 0)
    wr2Yards = oppOffStats.get('wr2Yards', 0)
    yardGap = abs(wr1Yards - wr2Yards)
    if yardGap > 40 and adaptFactor > 0.4 and plan.coverageAssignments:
        cb1 = plan.coverageAssignments.get('wr1')
        cb2 = plan.coverageAssignments.get('wr2')
        if cb1 and cb2:
            # Swap: the WR getting torched gets the other CB
            plan.coverageAssignments['wr1'] = cb2
            plan.coverageAssignments['wr2'] = cb1
