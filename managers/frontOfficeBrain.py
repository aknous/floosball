"""Autonomous Front Office — the GM brain.

The sim decides; fans express sentiment; sentiment tips the GM's hand in
proportion to that GM's own `fanTrust`. This module owns the VALUATION half of
that idea plus the re-sign decision built on top of it.

See docs/AUTONOMOUS_FRONT_OFFICE_PLAN.md (Part A).

The one idea everything here rests on:

    perceivedValue(player) = a scouting-gated, arc-aware, FORWARD-LOOKING
                             projection x POSITION_VALUE

"Forward-looking" is what makes a GM good or bad at their job. A player's value
is what they will be worth NEXT season, not what the rating says today:

  - developing — young, real headroom left below POTENTIAL, about to rise.
    Worth MORE than today's number, and worth more still to a GM who can
    actually coach them up.
  - prime      — at or near the ceiling, not yet declining. Worth today's number.
  - regressing — past the longevity clock, falling off next season. Worth LESS
    than today's number.

Growth is coach-driven and only happens on a roster, so the old
debut-below-trueSkill tier was retired (plan Part F): players enter at their
real ability and climb toward potential only once signed.

`scouting` gates how much of that arc a GM actually SEES. A sharp scout reads
the projection; a poor one judges on the current number and eats the error —
so they overpay to keep a fading vet and let an ascender walk. Those are
genuinely bad personnel decisions that fall out of the attribute rather than
being scripted.

Phase 1 scope: valuation + the re-sign decider. Cut-for-upgrade and the
best-first assessment sweep land in the next pass; fan sentiment (Part D) wires
into `sentimentTilt` once the ratings layer exists.
"""

import logging
import statistics
from random import gauss

import os as _os
# A/B: soften destination preference from a hard veto into a ranking penalty.
# FLOOS_SOFT_APPEAL=1 lets any player sign anywhere, but a club below the player's
# Appeal demand values them lower, so they go to a club that suits them when one
# exists and still get signed when none does. Off by default.
_SOFT_APPEAL = _os.environ.get('FLOOS_SOFT_APPEAL', '1') != '0'
# ⚠️ 0.90, NOT THE 0.75 THIS SHIPPED WITH (owner, 2026-09-13). Measured, 0.75 is a 25%
# discount and not a gentle tilt at all: a club a veteran does not suit would still take a
# 71-rated rookie who does over that veteran until he reached **95**, 24 rating points
# better. That is a veto wearing a preference's name. At 0.90 the crossover is **8 points**,
# which is a club weighing fit against talent rather than refusing to look. 0.95 puts it at 4.
_SOFT_APPEAL_PENALTY = float(_os.environ.get('FLOOS_SOFT_APPEAL_PENALTY', '0.90'))

import math
from constants import (
    FO_CONTRACT_VALUE_ENABLED,
    POSITION_VALUE,
    VENUE_PHASE_POSITIONS,
    VENUE_POSITION_WEIGHT,
    FO_SCOUT_VISION_FLOOR, FO_SCOUT_VISION_CEILING, FO_SCOUT_NOISE_MAX, FO_SCOUT_NOISE_FLOOR,
    FO_CEILING_CREDIT, FO_DEVELOPING_HEADROOM,
    FO_RESIGN_SURPLUS_MARGIN, FO_RESIGN_MIN_RATING, FO_FA_CONTENTION, FO_RESIGN_CONTINUITY_RATING,
    FO_CUT_ENABLED, FO_CUT_UPGRADE_MARGIN, FO_CUT_MAX_PER_TEAM,
    FO_CUT_MIN_CONFIDENCE,
    SENTIMENT_MAX_VALUE_SWING,
    FO_SCOUT_FACILITY_ENABLED, FO_SCOUT_WINNERS_CURSE_CORRECTION,
    FO_SCOUT_INCUMBENT_NOISE_SCALE,
    FO_PERF_ENABLED, FO_PERF_DEADBAND, FO_PERF_WEIGHT, FO_PERF_MAX_ADJUST,
    FO_PERF_SINGLE_SEASON_TRUST, FO_PERF_HISTORY_SEASONS,
    GM_ACTIVE_WEEK,
    FA_PREFERENCE_ENABLED, FA_PREF_MAX_DEMAND, FA_PREF_VET_FULL_SEASONS,
    FA_PREF_VET_WEIGHT, FA_PREF_JITTER,
    CUT_FEE_RATE, REPLACEMENT_RATING,
    FO_ATTITUDE_ENABLED, FO_ATTITUDE_NEUTRAL, FO_ATTITUDE_PENALTY_PER_POINT,
    FO_ATTITUDE_ROOM_SENSITIVITY, FO_ATTITUDE_ROOM_MIN, FO_ATTITUDE_ROOM_MAX,
    SENTIMENT_BAR_MAX_RAISE, SENTIMENT_BAR_MIN_SCALE,
    FO_STANDING_ENABLED, FO_STANDING_HORIZON_SEASONS, FO_RESULTS_WEIGHT,
    FO_RESULTS_PERF_SCALE, FO_RESULTS_TEAM_SCALE, FO_RESULTS_TEAM_SHARE,
    FO_MOVE_ON_SHIFT, FO_PROSPECT_LAST_WINDOW_BAR, FO_PROSPECT_LAST_WINDOW_TODAY_GAP,
)

logger = logging.getLogger(__name__)

# Career-arc labels. Also surfaced for logging / future UI so a GM's reasoning
# is legible ("let them walk — regressing") rather than an opaque number.
ARC_DEVELOPING = 'developing'
ARC_PRIME = 'prime'
ARC_REGRESSING = 'regressing'


def _clamp(value, low, high):
    return max(low, min(high, value))


def _atLeastOneSurvives(upgrades: int, trials: int, p: float) -> float:
    """P(fewer than `upgrades` of `trials` independent picks land on this position).

    The number of clubs ahead that take a player here is Binomial(trials, p), so
    at least one upgrade is still on the board exactly when that count comes in
    under the number of upgrades. Written out rather than pulled from a library
    because the loop is a handful of terms and the codebase has no scipy.
    """
    if upgrades <= 0:
        return 0.0
    if trials <= 0 or p <= 0.0:
        return 1.0          # nobody picks before us; whatever exists is ours
    p = min(1.0, float(p))
    if upgrades > trials:
        return 1.0          # more upgrades than there are picks to consume them
    # P(X <= upgrades - 1), X ~ Binomial(trials, p), by the recurrence
    # term(k+1) = term(k) * (n-k)/(k+1) * p/(1-p) to avoid factorials.
    if p >= 1.0:
        return 0.0
    term = (1.0 - p) ** trials
    total = term
    for k in range(0, upgrades - 1):
        term *= (trials - k) / (k + 1) * (p / (1.0 - p))
        total += term
    return _clamp(total, 0.0, 1.0)


def sideNeedTilt(team, teams) -> float:
    """How badly this team needs DEFENSE rather than offense, -1 .. +1: positive means its
    defense lags its offense against the league's, negative the reverse, 0 for a balanced
    team (and for one simply bad at both, which has no particular need).

    ONE definition, read by the trade market (`TradeMarket.needTilt`) and the team plan
    (`FrontOfficeBrain.sideTilt`). Measured relative to the league so a weak team does not
    read a phantom need; scaled by TRADE_NEED_SENSITIVITY, capped at TRADE_NEED_MAX_TILT."""
    from constants import TRADE_NEED_SENSITIVITY, TRADE_NEED_MAX_TILT
    offs = [float(getattr(t, 'offenseRating', 0) or 0) for t in teams or []]
    defs = [float(getattr(t, 'defenseRating', 0) or 0) for t in teams or []]
    offs = [o for o in offs if o > 0]
    defs = [dv for dv in defs if dv > 0]
    if not offs or not defs:
        return 0.0
    meanOff, meanDef = sum(offs) / len(offs), sum(defs) / len(defs)
    myOff = float(getattr(team, 'offenseRating', 0) or 0)
    myDef = float(getattr(team, 'defenseRating', 0) or 0)
    if meanOff <= 0 or meanDef <= 0 or myOff <= 0 or myDef <= 0:
        return 0.0
    offGap = (meanOff - myOff) / meanOff
    defGap = (meanDef - myDef) / meanDef
    return max(-TRADE_NEED_MAX_TILT,
               min(TRADE_NEED_MAX_TILT, (defGap - offGap) * TRADE_NEED_SENSITIVITY))


def isScoutable(player) -> bool:
    """Is this player a draft prospect — someone every club is GUESSING about?

    An upcoming rookie (this season's draft class) and a pipeline prospect both
    qualify: neither has played a professional snap for anybody, so his ceiling is a
    scouted opinion rather than an observation. Everyone else has a record.
    """
    return bool(getattr(player, 'is_upcoming_rookie', False)
                or getattr(player, 'is_prospect', False))


def cutFeeFor(player) -> int:
    """Floobits a club owes its own Treasury to cut this player.

        cutFee = remainingSeasons x (rating - REPLACEMENT_RATING) x CUT_FEE_RATE

    ⚠️ IT PRICES WHAT IS BEING THROWN AWAY, not the player. Both terms matter and
    for different reasons. `remainingSeasons` is the control being discarded — a
    club walking away from four years of an elite player is destroying far more
    than one walking away from a filler's last season. Surplus over replacement is
    there because a club cutting a 65 is not cutting anything a free agent cannot
    replace, so it should cost nothing.

    ⚠️ FLOORED AT ZERO. A player at or below replacement costs nothing to cut, and
    the fee is never negative — it must not become a way to EARN Treasury.

    ⚠️ `remainingSeasons` IS `termRemaining` WITH NO OFF-BY-ONE. A player in his final
    season still has a season being thrown away. Checked against the plan's own priced
    table: a 72 with 1 year left is 1 x 5 x 50 = 250F, an 84 with 2 is 1,700F, a 96
    with 3 is 4,350F — all three reproduce exactly. (Whether to cut a walk-year player
    at all is the CALLER's question, not the fee's: the prospect last-chance skips him
    because he vacates on his own.)

    One definition, shared by the prospect last-chance cut and (once it ships) the
    in-season roster window, so the two cannot drift. See docs/TRADING_PLAN.md §3.7.
    """
    if player is None:
        return 0
    seasons = max(0, int(getattr(player, 'termRemaining', 0) or 0))
    # ⚠️ ONCE SALARIES CHARGE, A CUT IS A BUYOUT OF THE SALARY STILL OWED (owner,
    # 2026-11-18). The surplus fee was sized for Treasuries with nothing else to pay for:
    # on a prod-snapshot sim the Tuesdays cut a 78 WR earning 119F a season with 2 seasons
    # left for 1,100F, two-thirds of their Treasury, then came up 448F short of payroll.
    # Every payroll shortfall in two runs followed a cut like it. The player's salary for
    # each season left on his deal (the minimum for a contract signed before salaries).
    # ⚠️ ONLY THE SEASONS NOT YET PAID (`payroll.unpaidRuns`). The payment run pays each
    # season in the offseason before it, so in season, and after the run, the season
    # `termRemaining` counts first is already paid; charging it again overcharged every
    # in-season trade cut and every cut after the run by a season.
    try:
        from managers import payroll
        if payroll.salariesActive():
            unpaid = payroll.unpaidRuns(player)
            if unpaid <= 0:
                return 0
            return int(unpaid * max(payroll.salaryOf(player), payroll.minimumSalary()))
    except Exception:
        pass
    surplus = float(getattr(player, 'playerRating', 0) or 0) - REPLACEMENT_RATING
    if seasons <= 0 or surplus <= 0:
        return 0
    return int(round(seasons * surplus * CUT_FEE_RATE))


def positionValue(player, venueBias: float = 0.0) -> float:
    """POSITION_VALUE multiplier for a player's position. Unknown/missing
    positions fall back to 1.0 so a valuation never silently zeroes out.

    `venueBias` is the GM's own stadium leaning toward the run (+) or the pass (-),
    from stadiumManager.phaseBias. A GM who plays fourteen games a year somewhere the
    ball will not travel should be buying backs and blocking tight ends, not
    quarterbacks — and the reverse where the air is clean.

    ⚠️ The bias is measured against the LEAGUE, not against neutral. Weather suppresses
    throwing far more often than running, so an absolute reading made 20 of 32 venues
    run-favoring and would have devalued quarterbacks league-wide rather than giving
    each team an identity.
    """
    pos = getattr(player, 'position', None)
    name = (getattr(pos, 'name', None) or str(pos or '')).upper()
    base = POSITION_VALUE.get(name, 1.0)
    if not venueBias:
        return base
    side = VENUE_PHASE_POSITIONS.get(name, 0)
    if not side:
        return base
    return base * (1.0 + VENUE_POSITION_WEIGHT * float(venueBias) * side)


def venueBiasFor(team) -> float:
    """The run/pass leaning of this team's home stadium, or 0.0 if unknown.

    Fails to neutral on ANY problem: a valuation must never depend on the venue file
    being loadable.
    """
    if team is None:
        return 0.0
    try:
        from managers.stadiumManager import getStadiumManager
        return getStadiumManager().phaseBias(getattr(team, 'id', None))
    except Exception:
        return 0.0


# Re-sign priority for a player his fans clearly want: above any value-based priority,
# so the re-sign cap reaches him first.
FAN_KEEP_PRIORITY = 1.0e6


class FrontOfficeBrain:
    """Per-league GM brain. Stateless between calls except for the injected
    playerManager, so it can be constructed cheaply wherever it's needed."""

    def __init__(self, playerManager, sentimentMap=None, performanceMap=None):
        self.playerManager = playerManager
        # {playerId: -1.0..+1.0}, already rater-gated. Injected (not queried
        # per player) because the sweep values every roster on every team and
        # per-player lookups would be an N+1 in the offseason hot path. Absent
        # or unknown players read neutral, so the brain works unchanged with no
        # sentiment layer at all.
        self.sentimentMap = sentimentMap or {}
        # {playerId: [(season, ratingThatSeason, performanceThatSeason), ...]}, newest
        # last. Injected like sentimentMap so the brain stays free of database access.
        self.performanceMap = performanceMap or {}
        # {(gmKey, playerId): standard-normal draw} — this GM's SETTLED opinion
        # of a player, held for as long as the brain lives (one offseason; see
        # seasonManager._foBrainForOffseason). See _scoutError.
        self._scoutBeliefs: dict = {}
        # {teamId: {'refused': {playerId}, 'poorFit': {playerId}}} — why a player is off (or
        # discounted on) this club's board, written by buildDraftBoard. See the note there:
        # without it, a player who declined a club is indistinguishable to a reader from a
        # player the club simply did not rate.
        self.preferenceNotes: dict = {}
        # When in the league's calendar this brain is evaluating. Only the PROSPECT
        # path reads them — a draft prospect's scouted band narrows as the season runs
        # (prospect_scouting.bandWidth), so the brain has to know where it is standing.
        # Defaults keep every existing caller working unchanged: season 0 and the
        # deadline week, i.e. a fully-sharpened read, which is the right assumption in
        # the offseason where the brain spends most of its life.
        self.season: int = 0
        self.week: int = int(GM_ACTIVE_WEEK)

    # ---------------------------------------------------------------- arc

    def classifyArc(self, player) -> str:
        """Where the player sits on their career curve. Reads POTENTIAL headroom
        for the rise and `computeRetirementOdds` for the fall — the same age
        clock the sim already retires players on, so the GM and the sim agree
        about who is old. Decline wins ties: a vet with headroom left is still
        fading, not developing.

        Keyed on potential, NOT the retired `trueSkill` tier (Part F removed it:
        players now enter at their real ability and climb toward potential only
        while rostered, under a coach). Requires FO_DEVELOPING_HEADROOM of real
        room, since nearly every player carries a point or two of slack and
        "developing" should mean a genuine climb ahead."""
        current = int(getattr(player, 'playerRating', 0) or 0)

        yearsPast = self._yearsPastLongevity(player)
        if yearsPast >= 0:
            return ARC_REGRESSING

        # ⚠️ DEVELOPING MEANS STILL RISING, NOT "BELOW HIS CEILING" (2026-11-02). A player
        # past his peak season loses attributes every offseason while his potential stays
        # put, so his headroom GROWS as he ages, and the headroom test alone labeled him
        # developing. Measured on the season-11 prod snapshot: 62 of 146 "developing"
        # starters were at or past their peak, 35 of them projected to fall next season,
        # and every seller priced their later seasons ABOVE today (Frig Lagotis, RB 90 in
        # season 10, sim projection 87, read at 93.5). The same mislabel made all 11
        # 'opening' windows. Past his peak and short of longevity, he is in his prime.
        if self._isPastPeak(player):
            return ARC_PRIME
        if self._ceilingRating(player) - current >= FO_DEVELOPING_HEADROOM:
            return ARC_DEVELOPING
        return ARC_PRIME

    @staticmethod
    def _isPastPeak(player) -> bool:
        """At or past his peak season on the development clock (`PlayerDevelopment`):
        the point from which the offseason develops him downward. The same line
        `projectedRatingPastPeak` draws, read without computing the projection."""
        if getattr(getattr(player, 'attributes', None), 'longevity', None) is not None:
            try:
                from player_development import PlayerDevelopment as _PD, CareerPhase
                return _PD.careerContext(player, 0).phase != CareerPhase.RISING
            except Exception:
                pass
        fn = getattr(player, 'projectedRatingPastPeak', None)
        if not callable(fn):
            return False
        try:
            return fn(0) is not None
        except Exception:
            return False

    def _yearsPastLongevity(self, player) -> int:
        """Seasons past the player's personal longevity clock (negative = still
        short of it). Sourced from computeRetirementOdds so there is exactly one
        definition of "old" in the codebase."""
        try:
            _chance, _eligible, yearsPast = self.playerManager.computeRetirementOdds(player)
            return int(yearsPast)
        except Exception:
            # A player with no attributes (or a stub in a test) is treated as
            # mid-career rather than ancient — the safe default.
            return -99

    def _expectedRating(self, player) -> int:
        """Rating the player naturally grows into (trueSkill level)."""
        fn = getattr(player, 'computeExpectedRating', None)
        if not callable(fn):
            return int(getattr(player, 'playerRating', 0) or 0)
        try:
            return int(fn())
        except Exception:
            return int(getattr(player, 'playerRating', 0) or 0)

    def _ceilingRating(self, player, team=None) -> int:
        """Rating the player reaches only with good development (potential), as THIS team
        sees it.

        ⚠️ IT IS A READ, NOT THE TRUTH, for anyone whose hidden talent is not fully revealed
        (docs/PROSPECT_UNCERTAINTY_PLAN.md): the public consensus plus the part of the
        shift this team's scouting sees (`projectionFor`). A draft prospect also carries
        this club's standing scouting error (`prospect_scouting.believedPotential`), drawn
        once and held, so a GM who overrates a player overrates him consistently. A
        player with nothing hidden reads as before: his real potential.
        """
        try:
            _exp, ceiling = self.projectionFor(player, team)
            ceiling = int(round(ceiling))
        except Exception:
            return int(getattr(player, 'playerRating', 0) or 0)
        if team is None or not isScoutable(player):
            return ceiling
        try:
            from prospect_scouting import believedPotential
            return int(round(believedPotential(
                ceiling, getattr(team, 'id', None) or 0,
                getattr(player, 'id', 0) or 0, self.season,
                self.scoutingVision(getattr(team, 'coach', None), team), self.week)))
        except Exception:
            return ceiling

    def expectedFor(self, player, team=None) -> float:
        """The rating this team expects the player to grow into (his trueSkill level), as
        it sees him; see `projectionFor`."""
        try:
            return float(self.projectionFor(player, team)[0])
        except Exception:
            return float(getattr(player, 'playerRating', 0) or 0)

    # ---------------------------------------------------------- projection

    def trueForwardRating(self, player, coach=None, team=None) -> float:
        """What the player is ACTUALLY worth next season, before the GM's own
        scouting error is applied. This is ground truth — `perceivedValue` is
        what a given GM manages to see of it."""
        current = float(getattr(player, 'playerRating', 0) or 0)

        # ⚠️ PAST HIS PEAK, THE SIM'S OWN DEVELOPMENT ANSWERS (2026-10-09). This used to
        # be a separate guess: hold until longevity, then shed 6% a season past it, the
        # whole accumulated amount taken in ONE season and capped at 40%. Measured against
        # the sim over 9,099 career offseasons it was wrong both ways. Decline starts the
        # season after a player's peak (~60% of longevity), so for 3-4 seasons the GM
        # forecast growth (+1 to +1.5) for a player losing 1-1.5 a season. And past
        # longevity the sim never takes more than ~2 rating points a season (only the
        # trained physical attributes age, floored at 80% of peak), while the guess took
        # 4 to 28. Now it is the offseason's rules at their average, so the two cannot
        # drift apart.
        nextSeason = self._nextSeasonRatingPastPeak(player, coach, team)
        if nextSeason is not None:
            return float(nextSeason)

        arc = self.classifyArc(player)
        if arc == ARC_DEVELOPING:
            ceiling = float(self._ceilingRating(player, team))
            # How much of the remaining ceiling gap this GM expects to realise.
            # Growth is coach-driven, so a strong developer rationally values
            # raw talent higher than a weak one does — the plan's second-order
            # effect (sharp scout + good developer takes on the project player).
            devLean = self.developmentLean(coach, team)
            return current + (ceiling - current) * FO_CEILING_CREDIT * devLean

        return current

    def _nextSeasonRatingPastPeak(self, player, coach=None, team=None):
        """The sim's expected rating next season for a player at or past his peak
        season; None for one still rising (or anything that cannot be projected), which
        the caller values on its developing/prime reading instead."""
        compute = getattr(player, 'projectedRatingPastPeak', None)
        if not callable(compute):
            return None
        devBias = self._devBiasFor(coach, team)
        # Cached for the brain's life (one offseason): every team values every player,
        # several passes over, and a projection costs ~50us against the old formula's
        # near-nothing. Keyed on what it reads, so a player whose rating or clock moved
        # is projected afresh.
        key = (getattr(player, 'id', None) or id(player), devBias,
               getattr(player, 'playerRating', None), getattr(player, 'seasonsPlayed', None),
               getattr(player, 'prospect_seasons', None))
        cache = self.__dict__.setdefault('_nextSeasonCache', {})
        if key in cache:
            return cache[key]
        try:
            result = compute(devBias)
        except Exception:
            result = None
        cache[key] = result
        return result

    @staticmethod
    def _devBiasFor(coach, team) -> int:
        """The devBias the offseason applies for this coach and Training Facility (it only
        moves the overshoot chance at the peak season; decline ignores it)."""
        devRating = getattr(coach, 'playerDevelopment', None) or 80
        from player_development import PlayerDevelopment as _PD
        training = 0.0
        if team is not None:
            try:
                training = float(team.facilityEffect('dev_bonus') or 0.0)
            except Exception:
                training = 0.0
        return int(round(_PD.developmentBias(devRating, training)))

    def _ratingAfterSeasons(self, player, seasons: int, coach=None, team=None):
        """The sim's expected rating `seasons` offseasons from now
        (`Player.projectedRatingAfterSeasons`), cached like `_nextSeasonRatingPastPeak`.
        None when it cannot be projected."""
        compute = getattr(player, 'projectedRatingAfterSeasons', None)
        if not callable(compute):
            return None
        devBias = self._devBiasFor(coach, team)
        key = (getattr(player, 'id', None) or id(player), devBias, int(seasons),
               getattr(player, 'playerRating', None), getattr(player, 'seasonsPlayed', None),
               getattr(player, 'prospect_seasons', None))
        cache = self.__dict__.setdefault('_ratingAfterSeasonsCache', {})
        if key not in cache:
            try:
                cache[key] = compute(int(seasons), devBias)
            except Exception:
                cache[key] = None
        return cache[key]

    def agingSeen(self, coach, team=None) -> float:
        """The share of a past-peak player's projected decline this GM credits: half
        for everyone (age is public), the rest by scouting vision."""
        return 0.5 + 0.5 * self.scoutingVision(coach, team)

    def seenForward(self, player, forward: float, coach=None, team=None) -> float:
        """The forward rating this GM acts on, from `forward` (a projection already read
        through this team's eyes).

        ⚠️ SCOUTING IS ALREADY INSIDE A GROWTH READ, SO IT IS NOT CHARGED AGAIN (2026-11-02).
        `projectionFor` takes out the hidden talent this team cannot see and
        `_ceilingRating` carries its prospect scouting error; blending the result toward
        today's rating by vision a second time made a vision-0.25 GM credit a quarter of
        growth the public consensus sees in full. Aging is the sim's public rules at their
        average, so it is seen as `_agingDrag` sees it: half by everyone, the rest by
        scouting."""
        current = float(getattr(player, 'playerRating', 0) or 0)
        forward = float(forward)
        if self._isPastPeak(player):
            return current + (forward - current) * self.agingSeen(coach, team)
        return forward

    def _attrLean(self, coach, attr: str, bonus: float = 0.0) -> float:
        """Normalize a 60-100 coach attribute to 0.0-1.0. A missing coach reads
        as neutral-average rather than incompetent, so an unmanaged team still
        makes middling-sane decisions.

        `bonus` is added to the raw attribute BEFORE normalizing — that's how
        the Scouting Department buys vision (see scoutingVision). A coach with
        no bonus behaves exactly as before."""
        if coach is None and not bonus:
            return 0.5
        raw = float(getattr(coach, attr, 80) or 80) + float(bonus or 0.0)
        span = FO_SCOUT_VISION_CEILING - FO_SCOUT_VISION_FLOOR
        if span <= 0:
            return 0.5
        return _clamp((raw - FO_SCOUT_VISION_FLOOR) / span, 0.0, 1.0)

    def scoutingVision(self, coach, team=None) -> float:
        """How much of a player's forward arc, and of a prospect's hidden talent, this
        front office actually sees (0..1).

        ⚠️ FACILITIES CARRY 60% (owner, 2026-10-30: fans control the facilities and have
        no say over the coach, so the Scouting Department has to matter). The GM's own
        `scouting` lean is SCOUT_VISION_COACH_SHARE (0.4) of it and the department's
        FACILITY_CATALOG value (0..1) the rest, above a floor every GM reads at
        (SCOUT_VISION_FLOOR, 0.25): the best coach with a level-5 department sees
        everything, the worst coach with one 0.70, the best coach with none 0.55.
        It used to be additive points with the coach spanning the whole range alone, so
        most department levels changed nothing for a GM already near the top.
        """
        from constants import SCOUT_VISION_COACH_SHARE, SCOUT_VISION_FLOOR
        coachLean = self._attrLean(coach, 'scouting')
        dept = 0.0
        if FO_SCOUT_FACILITY_ENABLED and team is not None:
            try:
                dept = float(team.facilityEffect('scouting_bonus') or 0.0)
            except Exception:
                dept = 0.0
        if team is None:
            # No team to read a department from (a bare valuation): the coach alone, on
            # the scale he had before, so a teamless call is not silently half-blind.
            return coachLean
        blend = SCOUT_VISION_COACH_SHARE * coachLean + (1.0 - SCOUT_VISION_COACH_SHARE) * dept
        return _clamp(SCOUT_VISION_FLOOR + (1.0 - SCOUT_VISION_FLOOR) * blend, 0.0, 1.0)

    def developmentLean(self, coach, team=None) -> float:
        """How much of a player's remaining growth this team expects to realise (0..1):
        its development environment, coach plus Training Facility, as a share of the best
        possible (player_development.developmentBias). Facilities carry 60% of it (owner,
        2026-10-30), the same split the offseason develops players with. With no team, the
        coach's playerDevelopment lean alone, as before."""
        if team is None:
            return self._attrLean(coach, 'playerDevelopment')
        from constants import DEV_BIAS_COACH_MAX, FACILITY_CATALOG
        from player_development import PlayerDevelopment as _PD
        try:
            training = float(team.facilityEffect('dev_bonus') or 0.0)
        except Exception:
            training = 0.0
        devRating = getattr(coach, 'playerDevelopment', None) if coach is not None else None
        best = DEV_BIAS_COACH_MAX + max(FACILITY_CATALOG['training']['levels'])
        return _clamp(_PD.developmentBias(devRating if devRating is not None else 80, training) / best, 0.0, 1.0)

    def projectionFor(self, player, team=None, coach=None):
        """(expected, ceiling) as this team sees the player: the public consensus plus
        the part of his hidden talent its scouting sees (Player.projectionFor). With no
        team, the public consensus. Expected is what he grows into, ceiling what he
        reaches with good development."""
        fn = getattr(player, 'projectionFor', None)
        if not callable(fn):
            exp = getattr(player, 'computeExpectedRating', None)
            ceil = getattr(player, 'computeCeilingRating', None)
            cur = float(getattr(player, 'playerRating', 0) or 0)
            return (float(exp()) if callable(exp) else cur, float(ceil()) if callable(ceil) else cur)
        vision = 0.0
        if team is not None:
            vision = self.scoutingVision(coach if coach is not None else getattr(team, 'coach', None), team)
        # Cached for the brain's life, keyed on what the projection reads, like
        # `_nextSeasonRatingPastPeak`: the team plan asks for the same players' projections
        # thousands of times a pass (a profiled in-season trade pass spent 7s here).
        key = (getattr(player, 'id', None) or id(player), round(float(vision), 4),
               getattr(player, 'playerRating', None), getattr(player, 'offensiveRating', None),
               getattr(player, 'defensiveRating', None), getattr(player, 'seasonsPlayed', None),
               getattr(player, 'prospect_seasons', None),
               # development luck moves true skill and potential, not always the rating
               getattr(getattr(player, 'attributes', None), 'potentialSkillRating', None),
               getattr(player, 'talentShift', getattr(player, 'talent_shift', None)))
        cache = self.__dict__.setdefault('_projectionCache', {})
        if key in cache:
            return cache[key]
        e, c = fn(vision)
        cache[key] = (float(e), float(c))
        return cache[key]

    # ------------------------------------------------------------- value

    def perceivedValue(self, player, coach=None, rng=None, team=None) -> float:
        """What THIS GM believes the player is worth, position-weighted.

        The GM's read is the forward projection as this team sees it (`seenForward`:
        hidden talent by scouting vision, aging half public), plus a held scouting error
        that shrinks as vision rises, so a poor scout is wrong in a direction rather
        than just fuzzy.

        `rng` is injectable so tests can make a valuation deterministic.
        """
        if player is None:
            return 0.0
        current = float(getattr(player, 'playerRating', 0) or 0)
        forward = self.trueForwardRating(player, coach, team)

        vision = self.scoutingVision(coach, team)
        seen = self.seenForward(player, forward, coach, team)

        # Error shrinks to zero as vision approaches 1.
        # ⚠️ And it shrinks further for a player this club already has. A GM has watched
        # its own starter in practice for years; it has watched a free agent on tape. The
        # large noise exists to make per-team BOARDS differ, which is about strangers, and
        # applying it to an incumbent is what let clubs release their best walk-year
        # player and re-sign two lesser ones.
        # ⚠️ A PROSPECT'S ERROR IS ALREADY IN HIS CEILING AND MUST NOT BE CHARGED
        # TWICE. `_ceilingRating` returned this club's standing BELIEF about him
        # (prospect_scouting), which is the uncertainty — layering the generic scout
        # error on top would price him as doubly unknown and, worse, would reintroduce
        # exactly the divergence between what the GM pays and what the fan is shown
        # that reading the belief was meant to close.
        if team is not None and isScoutable(player):
            sigma = 0.0
        else:
            sigma = self._noiseSigma(vision, forward - current)
            if self._isIncumbent(player, team):
                sigma *= FO_SCOUT_INCUMBENT_NOISE_SCALE
        seen += self._scoutError(player, coach, sigma, rng)

        # ⚠️ Applied to the RATING, before position weighting, so a divergent kicker is
        # still scaled by what a kicker is worth. Adding it after would let production
        # smuggle a kicker past a quarterback.
        seen += self.performanceAdjustment(player)

        return max(0.0, seen) * positionValue(player, venueBiasFor(team))

    @staticmethod
    def _isIncumbent(player, team) -> bool:
        """Is this player already on this club's roster?

        ⚠️ Compared by NAME, not by object identity. `player.team` is sometimes the Team
        and sometimes its name (a free agent carries the literal string 'Free Agent'),
        so an identity test silently returns False for half the league and the discount
        would apply to nobody.
        """
        if player is None or team is None:
            return False
        pt = getattr(player, 'team', None)
        if pt is None:
            return False
        ptName = getattr(pt, 'name', pt)
        if not isinstance(ptName, str):
            return False
        return ptName == getattr(team, 'name', None)

    @staticmethod
    def _noiseSigma(vision: float, arcGap: float = None) -> float:
        """Spread of this GM's misjudgement, in rating points.

        ⚠️ HE IS WRONG ABOUT THE PROJECTION, NOT ABOUT THE SHEET. `arcGap` is how far the
        player's forward rating sits from today's number -- the only part of a valuation that
        is actually a guess. A flat spread over the whole rating made a bad GM blind rather
        than bad: measured, a scouting-60 front office ranked a 2-star WR above a 5-star RB
        **28.5%** of the time, and an average one **11.4%**, because RB's 0.72 position
        weight compresses a 22-point talent gap to 11.6 board points and a +-12 blanket
        swamps it. `FO_SCOUT_NOISE_FLOOR` keeps a small irreducible read error so two boards
        still differ, and it is deliberately far too small to cross a tier.

        Called with no `arcGap` it keeps the old blanket, which is what
        `bestReplacementValue`'s winner's-curse correction wants: that term prices the spread
        of a whole POOL of candidates, not one player's arc.
        """
        if arcGap is None:
            return FO_SCOUT_NOISE_MAX * (1.0 - vision)
        return (1.0 - vision) * min(FO_SCOUT_NOISE_MAX,
                                    FO_SCOUT_NOISE_FLOOR + abs(float(arcGap)))

    @staticmethod
    def _gmKey(coach):
        """Identity of the front office holding an opinion. Falls back to the
        object's identity for an unsaved coach, and to a shared key for no coach
        at all — an unmanaged team is one anonymous evaluator, not many."""
        if coach is None:
            return 0
        return getattr(coach, 'id', None) or id(coach)

    def _scoutError(self, player, coach, sigma: float, rng=None) -> float:
        """This GM's misjudgement of this player — DRAWN ONCE and then held.

        A GM who overrates a player has to overrate them consistently: when
        deciding whether to cut the incumbent they are replacing, when ranking
        the draft board, and when actually making the pick. Re-rolling made a
        GM's "opinion" a fresh dice throw at every question, so the same club
        could cut a starter for a free agent it then declined to sign.

        Holding the draw is also what makes a bad evaluator LEGIBLE, which is
        the point of the attribute: the mistake persists, gets acted on, and
        the team lives with the player it signed.

        ⚠️ An injected `rng` BYPASSES the cache. That is the deterministic /
        distribution-sampling path tests use, where repeated calls are meant to
        produce a spread. Production never passes one.
        """
        if sigma <= 0:
            return 0.0
        if rng is not None:
            return rng.gauss(0, sigma)
        pid = getattr(player, 'id', None)
        if pid is None:
            return gauss(0, sigma)
        key = (self._gmKey(coach), pid)
        draw = self._scoutBeliefs.get(key)
        if draw is None:
            # Stored as a STANDARD normal so the same opinion rescales cleanly
            # if this GM's vision changes (a Scouting Department upgrade).
            draw = gauss(0, 1.0)
            self._scoutBeliefs[key] = draw
        return draw * sigma

    def sentimentTilt(self, player, coach=None) -> float:
        """Fan sentiment x this GM's `fanTrust`, in perceivedValue points.

        The plan's core constraint: sentiment TIPS CLOSE CALLS and must never
        force a clearly-bad move. So the swing is capped at
        SENTIMENT_MAX_VALUE_SWING and scaled by BOTH how strongly fans feel
        (-1..+1) and how much this GM listens (`fanTrust` 60-100 -> 0..1).

        The two extremes are the design's whole point:
          - fanTrust 60  -> tilt 0. This GM ignores the fans entirely and
            trusts their own read.
          - fanTrust 100 -> full swing. A populist who churns fan-villains and
            keeps darlings, and regrets it.
        """
        pid = getattr(player, 'id', None)
        sentiment = self.sentimentMap.get(pid, 0.0) if pid is not None else 0.0
        if not sentiment:
            return 0.0
        trust = self._attrLean(coach, 'fanTrust')
        return sentiment * trust * SENTIMENT_MAX_VALUE_SWING

    def performanceAdjustment(self, player) -> float:
        """Rating points to add or subtract because production disagrees with the sheet.

        ⚠️ A DEADBAND, NOT A WEIGHT (owner). A 90 playing like an 85 tells you nothing;
        inside FO_PERF_DEADBAND this returns exactly 0.0, so ordinary variation cannot
        move a decision. Only a 90 playing like a 75 — or a 75 playing like a 90 — is
        evidence, and then only the part PAST the band counts.

        ⚠️ ONE SEASON IS AN OUTLIER, TWO IS A PATTERN. A lone divergent season is
        discounted by FO_PERF_SINGLE_SEASON_TRUST. Seasons that disagree with each
        other cancel, because the mean divergence is what is tested — a player who was
        20 over one year and 20 under the next reads as noise, which is what he is.

        Divergence is measured per season against the rating the player CARRIED THAT
        SEASON, not against today's number. Judging a 27-year-old's rookie form against
        his current sheet would score every developed player as a chronic underachiever.
        """
        if not FO_PERF_ENABLED:
            return 0.0
        pid = getattr(player, 'id', None)
        if pid is None:
            return 0.0
        history = self.performanceMap.get(pid) or []
        if not history:
            return 0.0
        recent = history[-int(FO_PERF_HISTORY_SEASONS):]
        divergences = [float(perf) - float(rating)
                       for _season, rating, perf in recent
                       if rating and perf]
        if not divergences:
            return 0.0

        mean = sum(divergences) / len(divergences)
        if abs(mean) <= FO_PERF_DEADBAND:
            return 0.0
        # Only the excess past the band is evidence.
        excess = mean - math.copysign(FO_PERF_DEADBAND, mean)

        trust = 1.0 if len(divergences) > 1 else FO_PERF_SINGLE_SEASON_TRUST
        adjust = excess * FO_PERF_WEIGHT * trust
        return _clamp(adjust, -FO_PERF_MAX_ADJUST, FO_PERF_MAX_ADJUST)

    def attitudeAdjustment(self, player, team=None) -> float:
        """Value points a difficult player costs, because the damage is REAL and the
        sim already models it.

        `seasonManager._propagateAttitudeContagion` runs every week and drags each
        starter's confidence and determination toward the room's average attitude. The
        front office could not see any of that — it never read `attitude` once — so it
        would happily sign an 85 who was quietly costing his teammates a rating point
        each. Rostered attitude spans 35-100 (median 72) and team rooms span 20 points,
        so this is a live spread, not a rounding term.

        ⚠️ ONE-SIDED, PENALTY ONLY. A leader who lifts the room is a real effect too,
        but only the penalty half has a measured anchor, and a symmetric bonus would
        inflate the whole league's value scale for no evidence. The comparisons that
        matter are differences (`replacement - incumbent`), where uniform deflation
        cancels anyway.

        ⚠️ IT IS NOT POSITION-WEIGHTED, AND THAT IS DELIBERATE — the opposite call to
        `performanceAdjustment`, which is applied to the rating BEFORE the position
        multiplier so a divergent kicker is still scaled by what a kicker is worth.
        Production is position-scoped; LOCKER-ROOM DAMAGE IS NOT. A toxic kicker poisons
        the room exactly as much as a toxic quarterback, so the hit is a flat number of
        board points — which correctly looms larger against a low-value position.
        """
        if not FO_ATTITUDE_ENABLED or player is None:
            return 0.0
        attrs = getattr(player, 'attributes', None)
        attitude = getattr(attrs, 'attitude', None) if attrs is not None else None
        if attitude is None:
            attitude = getattr(player, 'attitude', None)
        if not attitude:
            return 0.0              # unknown attitude reads as neutral, never as toxic
        below = FO_ATTITUDE_NEUTRAL - float(attitude)
        if below <= 0:
            return 0.0
        return -below * FO_ATTITUDE_PENALTY_PER_POINT * self._roomFactor(team)

    @staticmethod
    def _roomFactor(team) -> float:
        """How much this locker room amplifies or absorbs a difficult player.

        Mirrors the drift's own blend — `(avgAttitude x 3 + coachAttitude) / 4` — so the
        pricing and the damage read the same room. ⚠️ A neutral room, or no team at all,
        returns exactly 1.0, so the penalty's anchor table is reproduced unchanged and
        the room can only ever scale a penalty that was already correct.
        """
        if team is None:
            return 1.0
        try:
            starters = [p for p in (getattr(team, 'rosterDict', None) or {}).values()
                        if p is not None]
            if len(starters) < 4:
                return 1.0
            total = 0.0
            for p in starters:
                attrs = getattr(p, 'attributes', None)
                total += float(getattr(attrs, 'attitude', 80) or 80)
            avg = total / len(starters)
            coach = getattr(team, 'coach', None)
            coachAttitude = float(getattr(coach, 'attitude', 80) or 80) if coach else 80.0
            room = (avg * 3 + coachAttitude) / 4
        except Exception:
            return 1.0
        factor = 1.0 + (FO_ATTITUDE_NEUTRAL - room) * FO_ATTITUDE_ROOM_SENSITIVITY
        return _clamp(factor, FO_ATTITUDE_ROOM_MIN, FO_ATTITUDE_ROOM_MAX)

    def sentimentBarScale(self, player, coach=None) -> float:
        """Multiplier on THE SURPLUS A DEPARTURE MUST CLEAR.

        ⚠️ THE OBVIOUS WIRING MEASURABLY DOES NOTHING, which is the whole finding.
        Letting a beloved player's `sentimentTilt` raise his own club's valuation leaves
        every buyer's clearing price IDENTICAL across the full tilt range, because the
        selling club's constraint never binds: it is losing him for nothing, so any
        offer beats keeping him and only the counterparty can refuse. Raising the BAR is
        the version that bites.

        ⚠️ IT DOES NOT REPLACE `sentimentTilt`, and merging the two would be a
        regression. Where a club chooses AMONG players — which walk-year men a scarce
        re-sign slot goes to, whose name sits where on a draft board — the value is what
        sets the ORDER and the order IS the decision; a bar there is nearly inert,
        because `FO_RESIGN_SURPLUS_MARGIN` is 0.5 and essentially everything clears it.
        Two questions, two places. Callers use exactly one.

        Returned as a multiplier so it composes with any bar: a departure the fans hate
        must clear more, one they want clears less, and it is floored well above zero so
        an unpopular player is never free to move.
        """
        tilt = self.sentimentTilt(player, coach)
        if not tilt or not SENTIMENT_MAX_VALUE_SWING:
            return 1.0
        # Back out the signed strength (sentiment x fanTrust) the tilt encodes, so the
        # bar and the value scale off ONE sentiment reading rather than two.
        strength = _clamp(tilt / SENTIMENT_MAX_VALUE_SWING, -1.0, 1.0)
        return max(SENTIMENT_BAR_MIN_SCALE, 1.0 + strength * SENTIMENT_BAR_MAX_RAISE)

    def decisionValue(self, player, coach=None, rng=None, team=None,
                      includeSentiment: bool = True) -> float:
        """perceivedValue, the attitude cost, and the sentiment tilt — the number
        decisions use.

        ⚠️ `includeSentiment=False` is for a caller that expresses sentiment on ITS BAR
        instead (see `sentimentBarScale`). Counting it in both places would price one
        fan opinion twice. Everything that ranks players against each other leaves it on.
        """
        value = (self.perceivedValue(player, coach, rng=rng, team=team)
                 + self.attitudeAdjustment(player, team))
        if includeSentiment:
            value += self.sentimentTilt(player, coach)
        if _SOFT_APPEAL and team is not None and player is not None:
            # Below the player's Appeal demand this club is a worse fit, so it ranks
            # them lower — it does NOT lose the right to sign them. Under the hard
            # gate a low-Appeal club simply could not sign any veteran at all.
            try:
                if self.teamAppeal(team) < self.appealDemand(player):
                    value *= _SOFT_APPEAL_PENALTY
            except Exception:
                pass
        return value

    # ---------------------------------------------------------- re-sign

    # ------------------------------------------------------- starter standing

    def starterStanding(self, starter, team=None, coach=None) -> float:
        """Value points to add to a STARTER's side when the question is whether to keep
        him or replace him (with a prospect, or by letting him walk at re-sign).
        Positive = harder to replace. (owner, 2026-10-10)

        Two terms, each weighed by this GM's own attributes:
          - aging (`_agingDrag`, playerDevelopment): a past-peak starter's decline over
            the rest of the commitment, which his one-season value does not see.
          - results (`_resultsCredit`, adaptability): whether he played past or below
            his rating last season, amplified when the team's record agrees.
        Fans already enter through `decisionValue` (the tilt, scaled by fanTrust) and the
        verdict rules, and aggressiveness moves the BAR (`moveOnBar`), not the value.
        In the same units as `decisionValue` (position-weighted), so it adds to it.
        """
        if not FO_STANDING_ENABLED or starter is None:
            return 0.0
        points = self._agingDrag(starter, coach, team) + self._resultsCredit(starter, team, coach)
        if not points:
            return 0.0
        return points * positionValue(starter, venueBiasFor(team))

    # ------------------------------------------------------------ team plan

    def projectedRating(self, player, seasonsAhead: int, coach=None, team=None) -> float:
        """The rating this team expects from the player `seasonsAhead` seasons from now
        (0 = today), for the team plan (docs/TEAM_PLAN.md).

        Past his peak: the sim's aging at its average, season by season
        (`_ratingAfterSeasons`: a decline steepens as it does in the sim), seen as
        `agingSeen` sees it. Prime: flat until his peak season passes, then the same
        aging (decline only, since the sim's growth would reveal hidden talent).
        Developing: each season
        realises the same share f = FO_CEILING_CREDIT x development lean of what is left
        to this team's read of his ceiling, the compounding `_growthBeyondNextSeason`
        uses, so season 1 is `trueForwardRating` and it never passes the ceiling."""
        current = float(getattr(player, 'playerRating', 0) or 0)
        k = max(0, int(seasonsAhead or 0))
        if k == 0 or player is None:
            return current
        key = (getattr(player, 'id', None) or id(player), k, getattr(team, 'id', None),
               id(coach) if coach is not None else None, current,
               getattr(player, 'seasonsPlayed', None), getattr(player, 'prospect_seasons', None))
        cache = self.__dict__.setdefault('_projectedRatingCache', {})
        if key not in cache:
            cache[key] = self._projectedRatingUncached(player, k, current, coach, team)
        return cache[key]

    def _projectedRatingUncached(self, player, k, current, coach, team) -> float:
        nextSeason = self._nextSeasonRatingPastPeak(player, coach, team)
        if nextSeason is not None:
            step = float(nextSeason) - current
            if k == 1:
                if step >= 0:
                    return float(nextSeason)   # the peak season's overshoot, once
                return current + step * self.agingSeen(coach, team)
            # ⚠️ THE SIM'S AGING SEASON BY SEASON, NOT NEXT SEASON'S STEP REPEATED (owner,
            # 2026-11-13: teams should know who is rising, falling or steady). A decline
            # steepens each season past the peak, and next season's step held flat
            # understates it more the further out a plan looks.
            later = self._ratingAfterSeasons(player, k, coach, team)
            if later is None:
                return float(nextSeason) if step >= 0 else current + step * k * self.agingSeen(coach, team)
            delta = float(later) - current
            return current + (delta * self.agingSeen(coach, team) if delta < 0 else delta)
        # Still rising: grows (developing) or holds (prime) until his peak season, then
        # declines. ⚠️ THE PEAK COMES INSIDE THE PLAN (owner, 2026-11-13: teams should
        # know who is rising, falling or steady). A developing player was projected to
        # climb toward his ceiling every season, and a prime one held flat, however close
        # their peak was, so a receiver two seasons from it read as still rising in season
        # 5 where the sim has him declining.
        growSeasons, decline = k, 0.0
        try:
            from player_development import PlayerDevelopment as _PD
            throughPeak = int(_PD.peakSeason(player)) - int(_PD.careerSeasons(player)) + 1
            if k > throughPeak >= 1:
                growSeasons = throughPeak - 1
                later = self._ratingAfterSeasons(player, k, coach, team)
                atPeak = self._ratingAfterSeasons(player, throughPeak, coach, team)
                if later is not None and atPeak is not None:
                    # Only the decline is read off the sim (its growth would reveal hidden
                    # talent), seen as aging is.
                    decline = min(0.0, float(later) - float(atPeak)) * self.agingSeen(coach, team)
        except Exception:
            growSeasons, decline = k, 0.0
        try:
            if self.classifyArc(player) != ARC_DEVELOPING:
                return current + decline
            ceiling = float(self._ceilingRating(player, team))
        except Exception:
            return current
        if ceiling <= current:
            return current + decline
        f = _clamp(FO_CEILING_CREDIT * self.developmentLean(coach, team), 0.0, 1.0)
        return ceiling - (ceiling - current) * (1.0 - f) ** growSeasons + decline

    def _leagueTeams(self):
        teams = getattr(self, 'leagueTeams', None)
        if teams:
            return teams
        try:
            tm = self.playerManager.serviceContainer.getService('team_manager')
            return list(getattr(tm, 'teams', None) or [])
        except Exception:
            return []

    def sideTilt(self, team, coach=None) -> float:
        """How much this team weighs DEFENSE over offense when it judges a player, -1 ..
        +1 (owner, 2026-11-06: "teams need to be looking at both ratings, not just the
        overall. and coaches should have a preference"). Its need (`sideNeedTilt`, its
        offense and defense against the league's) plus the coach's lean: defensiveMind
        against offensiveMind over FO_SIDE_COACH_SPAN, times FO_SIDE_COACH_WEIGHT. A
        balanced team with a balanced coach reads 0, i.e. plain overall ratings."""
        from constants import FO_SIDE_COACH_SPAN, FO_SIDE_COACH_WEIGHT, TRADE_NEED_MAX_TILT
        if team is None:
            return 0.0
        cache = self.__dict__.setdefault('_sideTiltCache', {})
        key = getattr(team, 'id', None)
        key = id(team) if key is None else key
        if key in cache:
            return cache[key]
        need = sideNeedTilt(team, self._leagueTeams())
        coach = coach if coach is not None else getattr(team, 'coach', None)
        lean = 0.0
        if coach is not None:
            gap = (float(getattr(coach, 'defensiveMind', 80) or 80)
                   - float(getattr(coach, 'offensiveMind', 80) or 80))
            lean = _clamp(gap / float(FO_SIDE_COACH_SPAN), -1.0, 1.0) * FO_SIDE_COACH_WEIGHT
        tilt = _clamp(need + lean, -TRADE_NEED_MAX_TILT, TRADE_NEED_MAX_TILT)
        cache[key] = tilt
        return tilt

    def sideRating(self, player, rating: float, tilt: float) -> float:
        """`rating` read through a side tilt: rating + tilt x (defense - offense) / 2, the
        trade market's `ratingFor`. A player with no split (a kicker) is unchanged."""
        off = float(getattr(player, 'offensiveRating', 0) or 0)
        dfn = float(getattr(player, 'defensiveRating', 0) or 0)
        if off <= 0 or dfn <= 0 or not tilt:
            return float(rating)
        return float(rating) + float(tilt) * (dfn - off) / 2.0

    def freeAgentValue(self, player, coach=None, rng=None, team=None) -> float:
        """A free agent's value when he is weighed against a team's own player:
        `decisionValue` plus the same aging term a starter's standing carries
        (`_agingDrag` over FO_STANDING_HORIZON_SEASONS, position-weighted).

        ⚠️ BOTH SIDES OF A KEEP-OR-REPLACE CALL COUNT AGE (owner, 2026-11-06: "teams do
        need to take player age into account"). The incumbent's side has carried his
        decline through `starterStanding` since 2026-10-10, while the free agent was
        priced on next season alone, so an aging free agent always looked better than
        he would play over the deal. Prod snapshot, season 13: the Melons planned to let
        TeeTee Moonshine (86 QB, his fourth season) walk for Riverdale Dreamcast, an 81
        in his 13th, who led by under a point before his own decline (-1.4) was counted.
        A rising or prime free agent is unchanged."""
        value = self.decisionValue(player, coach, rng=rng, team=team)
        if not FO_STANDING_ENABLED or player is None:
            return value
        drag = self._agingDrag(player, coach, team)
        if not drag:
            return value
        return value + drag * positionValue(player, venueBiasFor(team))

    def _agingDrag(self, starter, coach=None, team=None) -> float:
        """Rating points (<= 0) for a past-peak starter's decline beyond next season.

        His value already prices next season (`_nextSeasonRatingPastPeak`, the sim's own
        aging rules at their average); the decline is extended over the remaining
        FO_STANDING_HORIZON_SEASONS - 1 seasons at that same rate, which understates it
        (decline steepens) rather than inventing a curve.
        ⚠️ SEEN BY EVERY GM, SHARPER BY A GOOD SCOUT: age is public, so the floor is half
        the decline; scouting vision supplies the other half. A poor scout is not blind
        to a veteran getting old, only to how fast.
        Weighed by playerDevelopment (2 x lean, so a neutral GM is 1.0): a development
        GM believes in the curve, in both directions.
        """
        try:
            nextSeason = self._nextSeasonRatingPastPeak(starter, coach, team)
        except Exception:
            nextSeason = None
        if nextSeason is None:
            return 0.0
        current = float(getattr(starter, 'playerRating', 0) or 0)
        decline = max(0.0, current - float(nextSeason))
        if decline <= 0:
            return 0.0
        extraSeasons = max(0, int(FO_STANDING_HORIZON_SEASONS) - 1)
        seen = self.agingSeen(coach, team)
        weight = 2.0 * self._attrLean(coach, 'playerDevelopment')
        return -decline * extraSeasons * seen * weight

    def _resultsCredit(self, starter, team=None, coach=None) -> float:
        """Rating points for how last season went: did he play to his rating, and did the
        team win with him.

        `c` is his performance minus the rating he carried that season, over
        FO_RESULTS_PERF_SCALE (clamped to +-1); `t` is the team's win% over .500, over
        FO_RESULTS_TEAM_SCALE (clamped). The team term only AMPLIFIES what he did, in the
        direction he did it: won and he played well -> more credit; lost and he played
        badly -> more blame; a good player on a losing team keeps less of his credit and a
        poor one on a winner takes less of the blame (he was carried).
        Read only from the season just played, since a stale season is not "how it went".
        Weighed by adaptability (2 x lean): a GM who reacts to evidence.
        """
        pid = getattr(starter, 'id', None)
        perfMap = getattr(self, 'performanceMap', None) or {}
        history = (perfMap.get(pid) or []) if pid is not None else []
        if not history:
            return 0.0
        seasonNum, rating, perf = history[-1]
        season = getattr(self, 'season', 0)
        if season and int(seasonNum) != int(season):
            return 0.0
        if not rating or not perf:
            return 0.0
        c = _clamp((float(perf) - float(rating)) / FO_RESULTS_PERF_SCALE, -1.0, 1.0)
        winPct = self._teamWinPct(team)
        t = 0.0 if winPct is None else _clamp((winPct - 0.5) / FO_RESULTS_TEAM_SCALE, -1.0, 1.0)
        weight = 2.0 * self._attrLean(coach, 'adaptability')
        return FO_RESULTS_WEIGHT * (c + FO_RESULTS_TEAM_SHARE * t * abs(c)) * weight

    @staticmethod
    def _teamWinPct(team):
        """The team's win% in the season just played, or None with no games.
        ⚠️ The record lives in `seasonTeamStats`; a Team has no `wins` attribute."""
        if team is None:
            return None
        stats = getattr(team, 'seasonTeamStats', None) or {}
        try:
            wins = float(stats.get('wins', 0) or 0)
            losses = float(stats.get('losses', 0) or 0)
            ties = float(stats.get('ties', 0) or 0)
        except Exception:
            return None
        played = wins + losses + ties
        return (wins + 0.5 * ties) / played if played else None

    def moveOnBar(self, coach, base: float, floor: float = None) -> float:
        """The value a replacement must beat the starter by: `base`, moved by this GM's
        aggressiveness (FO_MOVE_ON_SHIFT each way, 0 at a neutral 80). Aggressive lowers
        it, conservative raises it. `floor` keeps a bar from going below a point that
        would mean replacing a man with someone worse where that is never wanted."""
        agg = self._attrLean(coach, 'aggressiveness')
        bar = float(base) + (1.0 - 2.0 * agg) * FO_MOVE_ON_SHIFT
        return max(bar, floor) if floor is not None else bar

    def prospectEdgeOver(self, prospect, starter, team=None, coach=None) -> float:
        """How far this GM rates the prospect above the starter, standing included. The
        caller compares it to `moveOnBar`. One definition for the promotion pass and the
        re-sign check, so the two cannot disagree about the same pair of players.

        ⚠️ BOTH SIDES OVER THE SAME HORIZON (owner, 2026-10-17). The starter's standing
        extends a past-peak decline over FO_STANDING_HORIZON_SEASONS, while each value
        prices next season only, so a prospect's growth counted for one season against
        three of the starter's decline. `_growthBeyondNextSeason` adds the rest of the
        horizon to whichever side is still developing."""
        return (self.decisionValue(prospect, coach, team=team)
                + self._growthBeyondNextSeason(prospect, team, coach)
                - self.decisionValue(starter, coach, team=team)
                - self._growthBeyondNextSeason(starter, team, coach)
                - self.starterStanding(starter, team, coach))

    def _growthBeyondNextSeason(self, player, team=None, coach=None) -> float:
        """Value points (>= 0) for a DEVELOPING player's growth after next season, over
        the rest of FO_STANDING_HORIZON_SEASONS: the mirror of `_agingDrag`.

        Next season's value (`trueForwardRating`) credits a share f of the gap to this
        team's read of his ceiling, f = FO_CEILING_CREDIT x the GM's playerDevelopment
        lean. Each later season realises the same share of what is left, so the extra
        over the horizon H is gap x ((1-f) - (1-f)^H), which never passes the ceiling.
        Scouting is already in the ceiling read (`seenForward`), so it is not applied
        again; position-weighted like the value it adds to.
        A player at or past his peak gets nothing here (his decline is `_agingDrag`)."""
        if not FO_STANDING_ENABLED or player is None:
            return 0.0
        if self._nextSeasonRatingPastPeak(player, coach, team) is not None:
            return 0.0
        try:
            if self.classifyArc(player) != ARC_DEVELOPING:
                return 0.0
            current = float(getattr(player, 'playerRating', 0) or 0)
            gap = max(0.0, float(self._ceilingRating(player, team)) - current)
        except Exception:
            return 0.0
        if gap <= 0:
            return 0.0
        horizon = max(1, int(FO_STANDING_HORIZON_SEASONS))
        f = _clamp(FO_CEILING_CREDIT * self.developmentLean(coach, team), 0.0, 1.0)
        extra = gap * ((1.0 - f) - (1.0 - f) ** horizon)
        if extra <= 0:
            return 0.0
        return extra * positionValue(player, venueBiasFor(team))

    def contractTermAdjustment(self, player, seasons: int, coach=None, team=None) -> float:
        """Value points to add to `decisionValue` so it prices a contract of `seasons`
        seasons rather than next season alone (owner, 2026-11-01: a free agent on a
        three-year deal was priced at what he would be next year, ignoring the declining
        or rising years after it).

        The value of the deal is his AVERAGE projected value over its seasons, since its
        cost is a salary every season. Season k's level relative to next season:
          - past his peak: - (k-1) x d, where d is next season's projected decline (the
            sim's own aging at its average; extended at that rate, which understates a
            steepening decline rather than inventing a curve). Seen as `_agingDrag` sees
            it: age is public, so half the decline at least, the rest by scouting vision,
            weighed by the GM's playerDevelopment lean.
          - developing: gap x ((1-f) - (1-f)^k), the same compounding share of the gap to
            his ceiling `_growthBeyondNextSeason` uses (scouting is in the ceiling read).
        A one-season deal (or a prime player) adjusts by nothing. Position-weighted like
        the value it adds to."""
        if not FO_CONTRACT_VALUE_ENABLED or player is None:
            return 0.0
        seasons = int(seasons or 1)
        if seasons <= 1:
            return 0.0
        try:
            nextSeason = self._nextSeasonRatingPastPeak(player, coach, team)
        except Exception:
            nextSeason = None
        current = float(getattr(player, 'playerRating', 0) or 0)
        if nextSeason is not None:
            d = max(0.0, current - float(nextSeason))
            if d <= 0:
                return 0.0
            seen = self.agingSeen(coach, team)
            weight = 2.0 * self._attrLean(coach, 'playerDevelopment')
            points = -d * (seasons - 1) / 2.0 * seen * weight
        else:
            try:
                if self.classifyArc(player) != ARC_DEVELOPING:
                    return 0.0
                gap = max(0.0, float(self._ceilingRating(player, team)) - current)
            except Exception:
                return 0.0
            if gap <= 0:
                return 0.0
            f = _clamp(FO_CEILING_CREDIT * self.developmentLean(coach, team), 0.0, 1.0)
            levels = [gap * ((1.0 - f) - (1.0 - f) ** k) for k in range(1, seasons + 1)]
            points = sum(levels) / seasons
        return points * positionValue(player, venueBiasFor(team))

    def contractValue(self, player, seasons: int, coach=None, team=None) -> float:
        """`decisionValue` over a contract of `seasons` seasons (see
        `contractTermAdjustment`): the number a team prices a free agent with."""
        return (self.decisionValue(player, coach, team=team)
                + self.contractTermAdjustment(player, seasons, coach, team))

    def seasonRating(self, player, coach=None, team=None) -> float:
        """The rating this GM expects from the player in the coming season: next season's
        projection (`trueForwardRating`: growth toward his ceiling, or the sim's aging past
        his peak) as this team sees it (`seenForward`), without the scouting noise. Used where the question is simply who will be the better player
        this season (owner, 2026-10-17), e.g. two prospects for one slot."""
        current = float(getattr(player, 'playerRating', 0) or 0)
        try:
            forward = float(self.trueForwardRating(player, coach, team))
        except Exception:
            return current
        return self.seenForward(player, forward, coach, team)

    def expectedFreeAgent(self, position, team=None, coach=None, pickDepth=0, pool=None):
        """The free agent this team can realistically sign at `position`: the
        `pickDepth`-th on its own board (decisionValue order) among players who would
        sign here, are not retiring, and did not just leave this team. None if the
        position will be picked clean first. The player, not his value, so a caller can
        ask how good he is (`prospectTakesSlot`)."""
        if pool is None:
            pool = getattr(self.playerManager, 'freeAgents', None) or []
        teamName = getattr(team, 'name', None)
        cands = []
        for fa in pool:
            if fa is None or getattr(fa, 'position', None) != position:
                continue
            if getattr(fa, 'willRetire', False):
                continue
            if team is not None and not self.willSignWith(fa, team):
                continue
            if (teamName is not None and getattr(fa, 'previousTeam', None) == teamName
                    and getattr(fa, 'freeAgentYears', 1) == 0):
                continue
            cands.append(fa)
        cands.sort(key=lambda fa: -self.decisionValue(fa, coach, team=team))
        depth = max(0, int(pickDepth or 0))
        return cands[depth] if depth < len(cands) else None

    def prospectTakesSlot(self, prospect, freeAgent, coach=None, team=None) -> bool:
        """Should this team fill an open slot with its prospect rather than this free
        agent? (owner, 2026-10-17.) Yes unless the free agent is better today AND better
        this season: a prospect who is already as good, or who projects to be as good
        once this offseason's development lands (`seasonRating`), takes the slot.
        Otherwise the free agent signs, for the seasons left on the prospect's window
        (the FA draft's job), and the choice comes back when that contract ends."""
        if freeAgent is None:
            return True
        if (float(getattr(prospect, 'playerRating', 0) or 0)
                >= float(getattr(freeAgent, 'playerRating', 0) or 0)):
            return True
        return (self.seasonRating(prospect, coach, team)
                >= self.seasonRating(freeAgent, coach, team))

    def prospectWindowTerm(self, prospect, freeAgent, coach=None, team=None):
        """How long a free agent signed into an open slot over this prospect should run:
        the seasons left on the prospect's window if the team expects the prospect to be
        at least as good as him by the time that window ends (the deal ends when the
        prospect gets his last look and the team chooses then), or None, his normal deal.

        ⚠️ A STAR IS NOT A STOPGAP (owner, 2026-11-18). The window cap applied to every
        free agent signed over a prospect, so with 1.5 prospects drafted per team nearly
        every star in the market signed for 1-3 seasons: a 95 WR rolled 5 and signed for
        3, while the prospect behind him would never have passed him. Compared on this
        team's projection of both players at the window's end (`projectedRating`)."""
        from constants import PROSPECT_DEVELOPMENT_WINDOW
        left = max(1, int(PROSPECT_DEVELOPMENT_WINDOW) - int(getattr(prospect, 'prospect_seasons', 0) or 0))
        if freeAgent is None:
            return left
        try:
            mine = float(self.projectedRating(prospect, left, coach, team))
            theirs = float(self.projectedRating(freeAgent, left, coach, team))
        except Exception:
            return left
        return left if mine >= theirs else None

    def gateRatingOf(self, starter, coach=None) -> float:
        """The starter's rating for the today-gates a prospect must pass: today's rating,
        or next season's projection if he is past his peak and declining (owner,
        2026-10-17). A rising or prime starter is still measured as he is today, so a
        clearly better player in his prime is never cut for a projection."""
        today = float(getattr(starter, 'playerRating', 0) or 0)
        nextSeason = self._nextSeasonRatingPastPeak(starter, coach)
        if nextSeason is not None and float(nextSeason) < today:
            return float(nextSeason)
        return today

    def roughlyMatches(self, prospect, starter, coach=None) -> bool:
        """Is the prospect within FO_PROSPECT_LAST_WINDOW_TODAY_GAP of the starter
        (`gateRatingOf`)? The last-window floor under the value comparison."""
        return (float(getattr(prospect, 'playerRating', 0) or 0)
                >= self.gateRatingOf(starter, coach) - FO_PROSPECT_LAST_WINDOW_TODAY_GAP)

    def ratedAtLeast(self, prospect, starter, coach=None, strictly=False) -> bool:
        """Is the prospect rated at least (or strictly above, `strictly`) the starter
        (`gateRatingOf`)? The earlier-window and re-sign floor."""
        mine = float(getattr(prospect, 'playerRating', 0) or 0)
        theirs = self.gateRatingOf(starter, coach)
        return mine > theirs if strictly else mine >= theirs

    def prospectReplacesStarter(self, prospect, starter, team=None, coach=None,
                                finalWindow: bool = False) -> bool:
        """Would this GM put the prospect in the starter's place?

        On the prospect's LAST window he only has to roughly match the starter: on value
        (FO_PROSPECT_LAST_WINDOW_BAR) and within half a tier (`roughlyMatches`: today,
        or next season for a declining starter), because the alternative is losing him
        for nothing.
        Otherwise he must clear the ordinary cut margin. Either bar moves with the GM's
        aggressiveness. The rated-higher-today rule for an earlier window, and every
        protection on the starter, are the caller's."""
        if finalWindow and not self.roughlyMatches(prospect, starter, coach):
            return False
        base = FO_PROSPECT_LAST_WINDOW_BAR if finalWindow else FO_CUT_UPGRADE_MARGIN
        return self.prospectEdgeOver(prospect, starter, team, coach) >= self.moveOnBar(coach, base)

    def bestReplacementValue(self, player, coach=None, pool=None, rng=None,
                             pickDepth=0, team=None) -> float:
        """Value of the replacement this team can REALISTICALLY sign at the
        player's position.

        Deliberately NOT the league-best free agent. The FA draft is worst-first
        and only one team can sign any given player, so if every team measured
        its incumbent against the same top free agent, all 24 would conclude
        their starter was replaceable and the entire league would let its
        incumbents walk. Instead a team looks `pickDepth` players down the board
        — how far depends on its own slot in the worst-first order — which makes
        cutting a genuine gamble for a good team and cheap for a bad one.

        Retiring free agents are excluded: they cannot actually be signed. So
        are players who wouldn't sign HERE — that's the point of settling
        destination preference before the draft rather than during it. A club
        with no facilities must not cut its veteran on the strength of an
        upgrade who was never going to take the call.

        Returns 0.0 when the position is picked clean before this team's turn,
        which correctly means "nobody to replace them with, keep them".
        """
        if pool is None:
            pool = getattr(self.playerManager, 'freeAgents', None) or []
        pos = getattr(player, 'position', None)
        values = []
        for fa in pool:
            if fa is None or fa is player:
                continue
            if getattr(fa, 'position', None) != pos:
                continue
            if getattr(fa, 'willRetire', False):
                continue
            if team is not None and not self.willSignWith(fa, team):
                continue
            values.append(self.freeAgentValue(fa, coach, rng=rng, team=team))
        if not values:
            return 0.0
        values.sort(reverse=True)
        depth = max(0, int(pickDepth))
        if depth >= len(values):
            return 0.0      # position picked clean before this team's turn
        return self._deWinnersCurse(values, depth,
                                    self._noiseSigma(self.scoutingVision(coach, team))
                                    * positionValue(player))

    @staticmethod
    def _deWinnersCurse(values, depth: int, sigma: float) -> float:
        """Correct the value of a player SELECTED FOR BEING THE HIGHEST-RATED.

        Picking the best of N noisy reads does not give an unbiased estimate of
        that player — it preferentially finds whoever this GM happened to
        overrate, so the market always looks better than it is and looks better
        the DEEPER the pool. Measured before this existed: an average scout read
        a 20-man pool as **+6.1** above its actual best player and cut a clearly
        superior incumbent 20% of the time, rising to +16.2 and 60% for a poor
        scout. That put the decision on the size of the free agent pool rather
        than on any player in it — the same two men were kept 100% of the time in
        a thin pool and 8% in a deep one.

        ⚠️ The fix belongs HERE and not in `perceivedValue`, because the noise is
        wanted on the ORDERING — two GMs reaching for different men is a design
        goal (see buildDraftBoard). It is only wrong on the scalar that gets
        compared against a fixed threshold.

        Standard shrink-to-the-mean: how much of the pool's spread is real
        talent rather than misjudgement decides how much of the gap survives.
        It needs no tuning knob because it reads both terms off the data —
        a perfect scout (sigma 0) is untouched, and a pool of interchangeable
        players seen through heavy noise collapses to its mean, which is the
        honest answer to "who can I get".

        The incumbent is deliberately NOT shrunk: they were never selected for
        looking good, so their single read is already unbiased. The asymmetry
        here is what cancels the asymmetry in how the two sides were chosen.
        """
        selected = values[depth]
        if sigma <= 0 or len(values) < 2 or not FO_SCOUT_WINNERS_CURSE_CORRECTION:
            return selected
        noiseVar = sigma * sigma
        spreadVar = statistics.pvariance(values)
        # Whatever spread is left once misjudgement is accounted for is real.
        talentVar = max(0.0, spreadVar - noiseVar)
        keep = talentVar / (talentVar + noiseVar)
        mean = statistics.fmean(values)
        return mean + (selected - mean) * keep

    # ------------------------------------------------- destination preference

    def appealDemand(self, player) -> float:
        """The minimum team Appeal this player will sign for.

        AGE ONLY. Rating is not an input here, and no longer needs to be: money
        now buys talent through PAYROLL instead (docs/TREASURY_PAYROLL_PLAN.md §5),
        a convex asking salary every team must be able to pay, which reverses the
        old rule that the league must not stratify by treasury ON PURPOSE. Adding
        rating here as well would make the best players refuse poor teams on top of
        being unaffordable to them. Keyed on service time, what Appeal buys you is
        veterans.

        The per-player jitter is scaled by the veteran term, so rookies cluster
        at zero (they go anywhere for a shot) while two equally old players can
        want quite different things. Deterministic in the player id so a
        player's preference doesn't change between calls, or between a
        pre-draft board and the pick that acts on it.
        """
        seasons = float(getattr(player, 'seasonsPlayed', 0) or 0)
        vet = _clamp(seasons / max(1.0, FA_PREF_VET_FULL_SEASONS), 0.0, 1.0)

        # Stable per-player draw in -1..+1. hash() is salted per process, so
        # the id is folded by hand to keep this reproducible across runs.
        pid = int(getattr(player, 'id', 0) or 0)
        spread = (((pid * 2654435761) % 1000) / 1000.0 - 0.5) * 2.0

        base = vet * FA_PREF_VET_WEIGHT + spread * FA_PREF_JITTER * vet
        return FA_PREF_MAX_DEMAND * _clamp(base, 0.0, 1.0)

    def teamAppeal(self, team) -> float:
        """This team's Appeal — the weighted facility sum. One definition,
        shared with the Front Office readout."""
        try:
            from managers.facilitiesManager import computeAppeal
            facilities = dict(getattr(team, 'facilities', None) or {})
            # Calibration switch, the same one `Team.facilityEffect` reads: forced
            # facilities count at level 5 on even-id teams and 0 on odd-id ones.
            forced = _os.environ.get('FLOOS_FACILITY_FORCE')
            if forced:
                from constants import FACILITY_CATALOG, FACILITY_MAX_LEVEL
                even = (getattr(team, 'id', 0) or 0) % 2 == 0
                for key in FACILITY_CATALOG:
                    if forced == 'all' or key in forced.split(','):
                        facilities[key] = FACILITY_MAX_LEVEL if even else 0
            return float(computeAppeal(facilities))
        except Exception:
            return 0.0

    def willSignWith(self, player, team) -> bool:
        """Would this player join this team at all?

        Checked ONCE, before the draft, so a GM never ranks or plans a cut
        around a player who was never going to come. Nothing downstream asks a
        player to reconsider mid-draft."""
        if not FA_PREFERENCE_ENABLED or team is None or player is None:
            return True
        if _SOFT_APPEAL:
            # Preference, not veto: a player would rather play than sit out, so
            # nobody is excluded from a board. The cost of a poor fit is applied
            # in decisionValue instead.
            return True
        return self.teamAppeal(team) >= self.appealDemand(player)

    def buildDraftBoard(self, team, pool, coach=None, rng=None, alsoValue=None,
                        incumbents=None):
        """This team's own ranking of the free agents who would sign here.

        Two teams see two different boards: the order is `decisionValue`, which
        is scouting-gated and carries that GM's own error, so one club's top
        target is another's fifth choice. The scouting error is drawn ONCE here
        rather than per pick, so a team's board doesn't reshuffle underneath it
        between rounds.

        `alsoValue` (the team's own prospects) is priced onto the SAME board
        without the willingness check — they're already here, so there's nothing
        to agree to. They have to share the board's currency: decisionValue is
        position-weighted and a raw playerRating is not, so scoring prospects
        the old way would have made every cross-position comparison at pick time
        a unit mismatch.

        `incumbents` (the team's rostered starters) are priced the same way PLUS their
        `starterStanding`, because the only thing their board value is read for is the
        draft's cut-for-upgrade, which is a keep-or-replace decision like any other
        (owner, 2026-10-10).

        Returns {playerId: value}. Free agents who won't sign here are absent,
        which is what keeps them out of both the ranking and the
        cut-for-upgrade math.
        """
        board = {}
        # ⚠️ WHY A PLAYER IS OFF THE BOARD HAS TO SURVIVE THE BOARD BUILD (owner, 2026-09-13:
        # *"if a player does refuse a team, we need to make that known somehow so fans dont
        # think their team just completely missed a player"*). This is the ONLY place the
        # question is asked, and a filtered-out player is otherwise indistinguishable from a
        # player the GM simply rated low -- which is exactly what a fan watching a 5-star go
        # unpicked would assume.
        #
        # ⚠️ IT RECORDS THE POOR FIT IN BOTH MODES, not just refusals. Under `_SOFT_APPEAL`
        # nobody is ever refused, so a refusal-only record would go permanently empty the day
        # that flag is thrown and the feature would quietly die. `refused` is the hard gate
        # turning a player away; `poorFit` is the soft one discounting him. A reader wants the
        # same sentence either way: this club is not where he wants to be.
        refused, poorFit = set(), set()
        for fa in pool or []:
            if fa is None or getattr(fa, 'willRetire', False):
                continue
            pid0 = getattr(fa, 'id', None)
            if pid0 is not None and FA_PREFERENCE_ENABLED:
                try:
                    if self.teamAppeal(team) < self.appealDemand(fa):
                        (poorFit if _SOFT_APPEAL else refused).add(pid0)
                except Exception:
                    pass
            if not self.willSignWith(fa, team):
                continue
            pid = getattr(fa, 'id', None)
            if pid is None:
                continue
            board[pid] = self.freeAgentValue(fa, coach, rng=rng, team=team)
        for p in alsoValue or []:
            pid = getattr(p, 'id', None)
            if p is None or pid is None:
                continue
            board[pid] = self.decisionValue(p, coach, rng=rng, team=team)
        for p in incumbents or []:
            pid = getattr(p, 'id', None)
            if p is None or pid is None:
                continue
            board[pid] = (self.decisionValue(p, coach, rng=rng, team=team)
                          + self.starterStanding(p, team, coach))
        # Hung on the brain rather than returned, so no caller signature changes and a caller
        # that does not care is unaffected.
        self.preferenceNotes[getattr(team, 'id', None)] = {'refused': refused,
                                                           'poorFit': poorFit}
        return board

    def upgradeConfidence(self, player, coach=None, pool=None, rng=None,
                          teamsAhead=0, team=None, margin=None,
                          incumbentBonus: float = 0.0) -> float:
        """P(this club ends up with someone BETTER at this slot) — not P(it gets
        the particular man it wants).

        ⚠️ THIS IS THE QUESTION THE CUT DECISION SHOULD HAVE BEEN ASKING. It used
        to price ONE free agent (`bestReplacementValue`, the pickDepth-th best)
        and cut if that player beat the incumbent. Measured, the club then signed
        that exact player **8%** of the time — 92% went elsewhere — so the whole
        decision rested on an outcome that almost never happened, and cut results
        came out a coin flip (44% better / 46% worse) no matter how honest the
        valuation was. A club does not need the man it wants. It needs SOMEONE
        better than the man it has.

        So: count how many free agents clear the incumbent by the cut margin,
        then ask how likely it is that at least one of them is still on the board
        when this club is on the clock. Each of the `teamsAhead` clubs picking
        first takes a player at this position with probability
        `FO_FA_CONTENTION`, so the number consumed is Binomial(teamsAhead, p) and
        the answer is P(consumed < upgrades).

        The behaviour this produces is the intuitive one, and it falls out rather
        than being scripted: a club with a genuinely POOR starter is safe to cut
        (much of the pool beats him, so some of it survives any run on the
        position), while a club with a decent starter is not (only the top few
        beat him, and the top of the board always goes). That is also why the
        old model failed hardest exactly where it mattered — the top is the part
        that is never there.

        Returns 0.0 when nothing in the pool is an upgrade, which correctly reads
        as "there is no move to make here".

        `incumbentBonus` is added to the incumbent's side (the re-sign path passes his
        `starterStanding`), so a starter who won games playing past his rating takes a
        bigger upgrade to replace, and a fading one a smaller.
        """
        if margin is None:
            margin = FO_CUT_UPGRADE_MARGIN
        if pool is None:
            pool = getattr(self.playerManager, 'freeAgents', None) or []
        pos = getattr(player, 'position', None)
        incumbent = self.decisionValue(player, coach, rng=rng, team=team) + incumbentBonus

        upgrades = 0
        for fa in pool:
            if fa is None or fa is player:
                continue
            if getattr(fa, 'position', None) != pos:
                continue
            if getattr(fa, 'willRetire', False):
                continue
            if team is not None and not self.willSignWith(fa, team):
                continue
            if self.freeAgentValue(fa, coach, rng=rng, team=team) - incumbent >= margin:
                upgrades += 1
        if upgrades <= 0:
            return 0.0
        return _atLeastOneSurvives(upgrades, max(0, int(teamsAhead)),
                                   FO_FA_CONTENTION)

    def faTeamsAhead(self, team, faOrder=None) -> int:
        """How many clubs pick BEFORE this one in the worst-first FA draft.

        The raw index, where `faPickDepth` returns the discounted estimate built
        from it. The confidence model needs the count of independent chances to
        lose a player, not the expected number lost.
        """
        if not faOrder or team is None:
            return 0
        try:
            return int(list(faOrder).index(team))
        except ValueError:
            return 0

    def faPickDepth(self, team, faOrder=None) -> int:
        """How far down the FA board this team should expect to be shopping.

        Derived from its index in the worst-first FA order, discounted by
        FO_FA_CONTENTION because not every team ahead needs the same position.
        A missing/short order degrades to 0 (shop the top of the board), which
        is the pre-existing behavior rather than a silent surprise.
        """
        if not faOrder or team is None:
            return 0
        try:
            index = list(faOrder).index(team)
        except ValueError:
            return 0
        return int(index * FO_FA_CONTENTION)

    def _planResignRead(self, player, team, coach=None):
        """(gain, coverer) for a walk-year starter from the team plan (docs/TEAM_PLAN.md,
        stage 2), or None when there is no plan context (`planContext`, set by
        `SeasonManager._resignDecision`). `gain` is what keeping him adds to his
        position's outlook over the horizon (the plan with him re-signed minus without),
        plus his results credit for the seasons he holds the slot, position-weighted:
        the same units as `starterStanding`. `coverer` is the prospect or expected rookie
        who takes his slot in the plan without him (None when it goes to the market)."""
        ctx = getattr(self, 'planContext', None)
        pm = self.playerManager
        plan = getattr(pm, 'positionPlan', None)
        if not ctx or team is None or player is None or not callable(plan):
            return None
        pid = getattr(player, 'id', None)
        posValue = getattr(getattr(player, 'position', None), 'value', None)
        base = dict(ctx.get('intent') or {})
        extra = next((r for r in ctx.get('draftees') or []
                      if getattr(getattr(r, 'position', None), 'value', None) == posValue), None)
        shift, order = ctx.get('shift', 1), ctx.get('faOrder')
        try:
            pm._planMarketCache = {}
            withPlan = plan(self, team, player.position, {**base, pid: True}, shift,
                            extra=extra, faOrder=order)
            pm._planMarketCache = {}
            without = plan(self, team, player.position, {**base, pid: False}, shift,
                           extra=extra, faOrder=order)
        except Exception:
            return None
        gain = sum(sum(h['rating'] for h in a) - sum(h['rating'] for h in b)
                   for a, b in zip(withPlan, without))
        held = sum(1 for season in withPlan if any(h['player'] is player for h in season))
        credit = 0.0
        try:
            credit = float(self._resultsCredit(player, team, coach))
            gain += credit * held
        except Exception:
            pass
        # How long the plan wants him: the seasons he holds the slot from next season on,
        # until someone in the plan takes it, and his results credit, which sizes the deal
        # (`planResignTerms`, read by `payroll.contractTerm`).
        run = 0
        for season in withPlan:
            if not any(h['player'] is player for h in season):
                break
            run += 1
        if pid is not None:
            terms = getattr(self, 'planResignTerms', None)
            if terms is None:
                terms = self.planResignTerms = {}
            terms[pid] = (run, len(withPlan), credit)
        coverer = None
        for a, b in zip(withPlan, without):
            inWith = {id(h['player']) for h in a if h['player'] is not None}
            for h in b:
                if h['source'] in ('prospect', 'rookie') and h['player'] is not None \
                        and id(h['player']) not in inWith:
                    coverer = h['player']
                    break
            if coverer is not None:
                break
        return gain * positionValue(player, venueBiasFor(team)), coverer

    def rankResignCandidates(self, expiring, coach=None, pool=None, rng=None,
                             pickDepth=0, team=None, teamsAhead=0, internal=None,
                             lastChance=None):
        """Rank walk-year incumbents by how much they beat the best replacement
        at their own position ("surplus").

        This is the comparative test from the plan: a scarce re-sign slot is
        only worth spending when keeping the incumbent genuinely beats going to
        the market. A player the market can replace is allowed to walk even if
        they are good, and a modest player with no replacement behind them is worth
        keeping.

        Returns [(player, surplus)] sorted best-first, already filtered to
        those clearing FO_RESIGN_SURPLUS_MARGIN.

        ⚠️ WITH A PLAN CONTEXT THE TEAM PLAN DECIDES (stage 2, docs/TEAM_PLAN.md): a
        player's priority is what keeping him adds to his position's plan
        (`_planResignRead`), which already holds every alternative (prospects and when
        they would be promoted, an expected rookie, the free agent left at the pick,
        aging and growth, the offense/defense tilt), so the internal-coverage pass and
        the free-agent survival odds below are not used. Fan verdicts and the star floor
        still apply first. Without a context (a bare call) the comparison below runs.
        """
        if (getattr(self, 'planContext', None) and team is not None
                and callable(getattr(getattr(self, 'playerManager', None), 'positionPlan', None))):
            return self._rankResignsByPlan(expiring, coach, team, rng)
        # ⚠️ THE CLUB'S OWN REPLACEMENTS COME FIRST (owner, 2026-10-02). `internal` is its
        # prospects plus the rookies it expects to draft before free agency. One that beats
        # a walk-year player by the margin makes him certainly replaceable: the club does
        # not need the market, it already has the man. Reported: the Strangers held the
        # #1 pick with two top QBs in the class (89 and 93 today) and re-signed a 74 QB
        # for three seasons, which then left the rookie no slot to be promoted into. Each
        # alternative covers ONE incumbent at his position, the weakest first.
        coveredIds = set()
        # {incumbent id: the internal alternative covering him}, read by the re-sign step
        # to record the team plan's commitment (docs/TEAM_PLAN.md, stage 3).
        self.lastCoverage = {}
        byPos = {}
        for alt in internal or []:
            posV = getattr(getattr(alt, 'position', None), 'value', None)
            byPos.setdefault(posV, []).append(
                (self.decisionValue(alt, coach, rng=rng, team=team), alt))
        for posV, altValues in byPos.items():
            altValues.sort(key=lambda va: -va[0])
            incumbents = sorted(
                [pl for pl in expiring
                 if getattr(getattr(pl, 'position', None), 'value', None) == posV],
                key=lambda pl: self.decisionValue(pl, coach, rng=rng, team=team)
                + self.starterStanding(pl, team, coach))
            for pl, (altValue, alt) in zip(incumbents, altValues):
                # ⚠️ THE SAME WEIGHING AS THE PROMOTION PASS (`prospectEdgeOver`): the
                # starter's standing (aging, results) on his side, the bar moved by this
                # GM's aggressiveness, so the re-sign and the promotion cannot disagree
                # about the same two players.
                # ⚠️ AND AT LEAST AS GOOD TODAY. Walking a starter cannot be undone, and a
                # prospect's edge here is a projection, a belief. Without this the Sodas
                # let a 76 QB walk for a 66 prospect they projected higher.
                # ⚠️ EXCEPT A PROSPECT ON HIS LAST CHANCE (`lastChance`, ids of prospects
                # whose final promotion is this offseason's FA kickoff): weighed as that
                # promotion will weigh him, roughly matching on value and today's rating.
                # Re-signing the starter over him otherwise decides the promotion before it
                # happens, and the prospect is lost for nothing (Midnights, season 8-9).
                if id(alt) in (lastChance or ()):
                    covers = self.prospectReplacesStarter(alt, pl, team, coach,
                                                          finalWindow=True)
                else:
                    covers = (self.prospectEdgeOver(alt, pl, team, coach)
                              >= self.moveOnBar(coach, FO_RESIGN_SURPLUS_MARGIN)
                              and self.ratedAtLeast(alt, pl, coach))
                if covers:
                    coveredIds.add(id(pl))
                    self.lastCoverage[getattr(pl, 'id', None)] = alt

        from managers.playerManager import fanVerdict
        ranked = []
        for player in expiring:
            if id(player) in coveredIds:
                continue
            # Clear fan ratings decide (`FAN_VERDICT_*`): wanted, he is kept ahead of
            # everyone (stars and replaceability aside); not wanted, he walks.
            verdict = fanVerdict(player, getattr(self, 'sentimentMap', None) or {})
            if verdict == 'walk':
                continue
            if verdict == 'keep':
                ranked.append((player, FAN_KEEP_PRIORITY
                               + self.decisionValue(player, coach, rng=rng, team=team)))
                continue
            if not self.worthResigningOnStars(player, coach, team):
                continue
            # Who he is beyond his rating (owner, 2026-10-10): a fading veteran is worth
            # less over a new contract, one who won games playing past his rating more.
            standing = self.starterStanding(player, team, coach)
            incumbent = self.decisionValue(player, coach, rng=rng, team=team) + standing
            # ⚠️ WHAT WOULD I ACTUALLY LOSE, not "does one named free agent beat him".
            # This used to price `bestReplacementValue` — the pickDepth-th best on the
            # board — and let the incumbent walk whenever that one player won. It is the
            # same flaw the CUT side carried before `upgradeConfidence` replaced it:
            # measured, a club signs that specific man 8% of the time, so the decision
            # rested on an outcome that almost never happened. Fans reported clubs
            # letting their best walk-year player go and re-signing two lesser ones;
            # measured, a walked player out-rated a kept one in 65% of team-seasons and
            # a quarter of those were not explicable by position weighting.
            # An aggressive GM counts a smaller upgrade as worth moving on for, but
            # never a worse player (floor 0).
            replaceable = self.upgradeConfidence(
                player, coach=coach, pool=pool, rng=rng,
                teamsAhead=teamsAhead, team=team,
                margin=self.moveOnBar(coach, FO_RESIGN_SURPLUS_MARGIN, floor=0.0),
                incumbentBonus=standing)
            # Expected loss from letting him go: what he is worth, times how likely it
            # is that nobody better is actually there when this club picks.
            # ⚠️ This is what stops a star walking on paper depth. A great player is
            # beaten by very few free agents, and the top of any board goes first, so
            # his replaceability is near zero and he ranks by his own value. A modest
            # player is beaten by most of the pool, so some of it survives any run on
            # the position and he is genuinely replaceable — which is the value-over-
            # replacement logic the old code intended and did not implement.
            priority = incumbent * (1.0 - replaceable)
            if priority >= FO_RESIGN_SURPLUS_MARGIN:
                ranked.append((player, priority))
        ranked.sort(key=lambda pair: -pair[1])
        return ranked

    def _rankResignsByPlan(self, expiring, coach, team, rng=None):
        """`rankResignCandidates` read from the team plan. Records `lastCoverage` for
        every walk-year starter whose slot the plan gives to a prospect or rookie, which
        the re-sign step turns into a commitment if he walks."""
        from managers.playerManager import fanVerdict
        self.lastCoverage = {}
        self.planResignTerms = {}
        ranked = []
        bar = self.moveOnBar(coach, FO_RESIGN_SURPLUS_MARGIN, floor=0.0)
        for player in expiring:
            read = self._planResignRead(player, team, coach)
            gain, coverer = read if read is not None else (None, None)
            if coverer is not None:
                self.lastCoverage[getattr(player, 'id', None)] = coverer
            verdict = fanVerdict(player, getattr(self, 'sentimentMap', None) or {})
            if verdict == 'walk':
                continue
            if verdict == 'keep':
                ranked.append((player, FAN_KEEP_PRIORITY
                               + self.decisionValue(player, coach, rng=rng, team=team)))
                continue
            if not self.worthResigningOnStars(player, coach, team):
                continue
            if gain is None:
                continue
            if gain > bar - self._continuityAllowance(player, team):
                ranked.append((player, gain))
        ranked.sort(key=lambda pair: -pair[1])
        return ranked

    def _continuityAllowance(self, player, team=None) -> float:
        """How much better the plan without a walk-year starter must be before the team lets
        him go (owner, 2026-11-18: keep a player unless the replacement is clearly better).
        FO_RESIGN_CONTINUITY_RATING (half a star tier) for each season he would hold the slot
        (`planResignTerms`, from `_planResignRead`), position-weighted: the units of the
        plan's gain. Only once salaries charge: until then the re-sign limit decides how
        many stay, and this would only reorder who."""
        try:
            from managers import payroll
            if payroll.resignLimitActive():
                return 0.0
            run = (getattr(self, 'planResignTerms', None) or {}).get(getattr(player, 'id', None))
            held = int(run[0]) if run else 0
            return (float(FO_RESIGN_CONTINUITY_RATING) * max(0, held)
                    * positionValue(player, venueBiasFor(team)))
        except Exception:
            return 0.0

    def worthResigningOnStars(self, player, coach=None, team=None) -> bool:
        """The simple floor under every re-sign (`FO_RESIGN_MIN_RATING`): a player under 3
        stars walks, unless he is DEVELOPING and this team projects him to 3 stars or
        better. The projection is his mature skill (`computeExpectedRating`) plus the
        credited share of the gap to this team's read of his ceiling, the same read the
        trade market prices a rising player on."""
        rating = float(getattr(player, 'playerRating', 0) or 0)
        if rating >= FO_RESIGN_MIN_RATING:
            return True
        try:
            if self.classifyArc(player) != ARC_DEVELOPING:
                return False
            expected = self.expectedFor(player, team)
            ceiling = float(self._ceilingRating(player, team))
            devLean = float(self.developmentLean(coach, team))
            projected = max(rating, expected + max(0.0, ceiling - expected)
                            * FO_CEILING_CREDIT * devLean)
        except Exception:
            return False
        return projected >= FO_RESIGN_MIN_RATING

    def chooseResigns(self, expiring, limit, coach=None, pool=None, rng=None,
                      pickDepth=0, team=None, teamsAhead=0, internal=None,
                      lastChance=None):
        """The re-sign decision: at most `limit` keepers, best surplus first.

        `limit` is the caller's — RESIGN_LIMIT_PER_OFFSEASON is a parity
        guardrail this brain deliberately does NOT relitigate. The brain only
        changes WHO fills the slots, never how many there are.

        ⚠️ Pass `team`. Without it the replacement side is priced against free
        agents who would refuse this club, and the Scouting Department's vision
        bonus silently does not apply — see bestReplacementValue.
        """
        if limit <= 0:
            return []
        return [p for p, _priority in self.rankResignCandidates(
            expiring, coach=coach, pool=pool, rng=rng,
            pickDepth=pickDepth, team=team, teamsAhead=teamsAhead,
            internal=internal, lastChance=lastChance)[:limit]]

    # -------------------------------------------------------------- cuts

    def rankCutCandidates(self, team, coach=None, pool=None, rng=None, pickDepth=0,
                          teamsAhead=0):
        """Rank players worth CUTTING, biggest upgrade first.

        Only players still UNDER CONTRACT are considered. A walk-year player who
        loses the re-sign comparison already leaves on their own, so cutting them
        would be redundant churn — and a retiring player vacates anyway.

        The comparison is the same one re-sign uses (incumbent vs the
        replacement realistically available at this team's FA slot), just with a
        larger margin: letting someone walk is free, cutting someone under
        contract opens a hole the worst-first draft may not let you fill.

        Returns [(player, slot, upgrade)] sorted best-upgrade-first.
        """
        ranked = []
        roster = getattr(team, 'rosterDict', None) or {}
        for slot, player in roster.items():
            if player is None:
                continue
            if getattr(player, 'willRetire', False):
                continue                      # vacates on its own
            if (getattr(player, 'termRemaining', 0) or 0) <= 1:
                continue                      # walk-year: retention decides them
            # ⚠️ A prospect promoted in this same offseason has not played a down for the
            # club that just committed to him. The sweep runs before promotions today, so
            # this is a guard rather than a live fix — but "promoted, therefore not
            # cuttable" has to hold at every decider that reaches a roster, or it gets
            # re-broken the next time the step order moves (and it has moved).
            # ⚠️ `self.season` IS THE BRAIN'S OWN CALENDAR, stamped by
            # `_foBrainForOffseason` from `currentSeason.seasonNumber` — the same number
            # the promotion stamps with. Reaching through `self.playerManager` for it
            # instead would work and is worse: it couples the brain to a manager it
            # otherwise only asks about players, and every partial mock of that manager
            # in the tests would need a new method. The default of 0 matches no stamp,
            # so an unstamped brain simply leaves the player cuttable.
            from managers.playerManager import isCutProtected, fanVerdict, signedThisOffseason
            if isCutProtected(player, self.season):
                continue
            if signedThisOffseason(player):
                continue                      # signed or re-signed this offseason
            verdict = fanVerdict(player, getattr(self, 'sentimentMap', None) or {})
            if verdict == 'keep':
                continue                      # his fans want him: never cut
            disliked = verdict == 'walk'
            # ⚠️ SENTIMENT IS ON THE BAR HERE, NOT IN THE VALUE. A cut is a DEPARTURE,
            # and on a departure the club's own valuation is the side that does not
            # bind — so a beloved player raises the upgrade the club must be confident
            # of before it moves him, rather than pretending he is a better player than
            # he is. `includeSentiment=False` is what stops one fan opinion being
            # counted twice. (Re-signs and draft boards keep the value-side tilt: there
            # the club is choosing AMONG players and the order is the decision.)
            # Who he is beyond his rating (owner, 2026-10-10): the same standing and
            # aggressiveness-moved bar the re-sign and promotion decisions use, so a
            # starter one path keeps is not one another path cuts.
            standing = self.starterStanding(player, team, coach)
            incumbent = self.decisionValue(player, coach, rng=rng, team=team,
                                           includeSentiment=False) + standing
            replacement = self.bestReplacementValue(player, coach, pool=pool,
                                                    rng=rng, pickDepth=pickDepth,
                                                    team=team)
            upgrade = replacement - incumbent
            # A player his fans clearly do not want clears the lowest bar there is.
            barScale = (SENTIMENT_BAR_MIN_SCALE if disliked
                        else self.sentimentBarScale(player, coach))
            margin = self.moveOnBar(coach, FO_CUT_UPGRADE_MARGIN, floor=0.0)
            if upgrade < margin * barScale:
                continue
            # ⚠️ AND the club must be CONFIDENT it can actually come away better
            # off. The size of the gap says the move is worth making; this says
            # it is likely to survive contact with a worst-first draft that has
            # already taken the top of the board 92% of the time.
            confidence = self.upgradeConfidence(
                player, coach=coach, pool=pool, rng=rng,
                teamsAhead=teamsAhead, team=team, margin=margin,
                incumbentBonus=standing)
            if confidence < FO_CUT_MIN_CONFIDENCE:
                continue
            ranked.append((player, slot, upgrade, disliked))
        # Disliked players first, then the biggest upgrade.
        ranked.sort(key=lambda r: (not r[3], -r[2]))
        return [(p, sl, up) for p, sl, up, _d in ranked]

    def chooseCuts(self, team, coach=None, pool=None, rng=None, pickDepth=0,
                   teamsAhead=0):
        """Players this GM cuts in anticipation of signing an upgrade.

        Capped at FO_CUT_MAX_PER_TEAM, biggest upgrade first. The plan called
        for this to be uncapped — real upgrades are scarce, every team fishes
        the same finite pool, and worst-first FA order means a cut may not be
        replaced, so churn was expected to self-limit. It did not, and the cap
        was added; this docstring claimed otherwise until 2026-08-13.

        ⚠️ The cap is a BACKSTOP, not the brake. What actually decides how many
        cuts happen is whether the replacement estimate is honest — see
        `_deWinnersCurse`, without which a deep pool sent nearly every team to
        the cap and a thin one produced none.
        """
        if not FO_CUT_ENABLED:
            return []
        ranked = self.rankCutCandidates(team, coach=coach, pool=pool,
                                        rng=rng, pickDepth=pickDepth,
                                        teamsAhead=teamsAhead)
        if FO_CUT_MAX_PER_TEAM is not None:
            ranked = ranked[:FO_CUT_MAX_PER_TEAM]   # biggest upgrades first
        return [(p, slot) for p, slot, _u in ranked]
