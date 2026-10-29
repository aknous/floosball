"""Game-format strategy layer (docs/GAME_FORMATS_PLAN.md).

One `Game` engine runs every format; the format-SPECIFIC logic (when the game
ends, how "far along" it is for win-probability, the win-condition possession
pull, per-format clock/tempo semantics, and any decision biases) lives here in a
pluggable policy object instead of scattered `if gameFormat == ...` branches.

The engine holds a `Game.format` (resolved from `gameRules.gameFormat`) and
delegates to it at a handful of seams:

  - `checkEarlyEnd(game)`      -> Optional[bool]  end BEFORE the standard clock/OT
                                                  logic (None = defer to standard)
  - `adjustGameProgress(g, p)` -> float           WP "how far along" (0..1)
  - `adjustWinProbability(...)`-> (homeWp, awayWp) win-condition possession pull
  - `consumesRealTime()`       -> bool            False = the engine's per-play
                                                  clock decrements are neutralized
  - `onPlayTick(game)`         -> None            once per play (after totalPlays++)
  - `matchPoint(game)`/`shouldPush(game)`         tempo/decision biases
  - `stateExtra(game)`         -> dict            extra game_state fields (UI)

Every base method is the STANDARD behavior, so a format only overrides what it
changes and `standard` is a pure pass-through — OFF stays byte-identical.
"""
from typing import Optional, Tuple

# Innings WP: points of scoring spread per √(remaining inning). Bigger = a lead is softer /
# more answerable. Tuned so a one-score lead reads ~60-75% with an at-bat or two left, not the
# ~90-100% the football score-logistic gave (which assumed a clock running the lead out).
INNINGS_WP_SPREAD = 6.5
# Peak weight of the ELO prior (at first pitch); fades to 0 as the at-bats run out, leaving a
# late innings game almost purely run-driven. A light blend — the run model already carries the
# softness, so this only nudges toward the stronger team.
INNINGS_WP_ELO_PRIOR = 0.35


def _cleanNum(v):
    """Round a possibly-fractional score for UI display, dropping float-accumulation
    noise (3.0000000000000018 -> 3) and a trailing .0 on whole numbers. Mirrors
    api_response_builders.cleanScore but kept local to avoid an api-layer import."""
    try:
        n = round(float(v or 0), 1)
    except (TypeError, ValueError):
        return v
    return int(n) if n == int(n) else n


def framePoints(game):
    """This frame's points for (home, away), at the precision the engine keeps its scores.

    ⚠️ A TIED FRAME WAS BEING AWARDED TO ONE SIDE, AND THE BOX SCORE SHOWED THE TIE. Every
    caller computed `game.homeScore - game._frameStartHome` inline and compared the raw
    floats. Scores are FRACTIONAL under a chaos ruleset -- `_randomChaosValue` returns
    `round(uniform(lo, hi), 1)`, so a touchdown can be worth 7.1 -- and subtracting two
    accumulated floats leaves an ulp behind: `27.8 - 20.7` is **7.100000000000001** against
    a home frame of exactly `7.1`. So `a > h`, the frame went to the away side, and
    `_cleanNum` rounded both to 7.1 for display. Reported from a frames game on a Criticality
    week as a frame that looked tied and was not halved.

    ⚠️ AND THE BOX SCORE WAS THE SMALLER HALF. Five decision helpers ran the same
    subtraction -- `_frameScoreDiff`, `_frameDecisionDiff`, `_framesMatchResultIfAdd`,
    `_framesLeadingNow` and `_chooseFramesConversion` -- so "am I leading this frame" and
    the whole `_framesFgWins` / `_framesFgFutile` family were answering off an ulp. A coach
    kicking to win a match he had already drawn is the same bug, one layer in.

    ⚠️ ROUNDING TO 2dp IS EXACT HERE, NOT A FUDGE. `_addScore` already keeps every running
    total at `round(x, 2)` and chaos values carry ONE decimal, so a real frame margin is
    always a multiple of 0.1 and can never hide under the rounding. One definition, because
    six copies of a comparison is how the two halves came to disagree in the first place.
    """
    h = round(game.homeScore - getattr(game, '_frameStartHome', 0), 2)
    a = round(game.awayScore - getattr(game, '_frameStartAway', 0), 2)
    return h, a


class GameFormat:
    """Standard football: cumulative score, higher wins at the end of regulation/OT.
    Every hook here is the identity/no-op the engine assumes by default."""

    # ⚠️ HOW MUCH FANTASY THIS FORMAT PRODUCES, AGAINST STANDARD = 1.0. The card power bar is
    # a fixed FP threshold frozen at mint, but the format is VOTED and changes week to week, so
    # a format that yields less fantasy silently makes every card in the league harder to
    # unlock -- and one that yields more makes every card easier. That is a difficulty swing
    # nobody chose and no card can see.
    #
    # ⚠️ MEASURED, NOT ASSERTED, AND THE MEASUREMENT CONTRADICTED THE GUESS. Over 40 full games
    # per format on matched rosters and seeds: darts (`bust`) was the suspected culprit and is
    # not -- it runs **1.06x the plays and 1.08x the fantasy** of standard. The real outlier is
    # Drive Clock (`play_limit`) at **0.78x plays / 0.80x FP**, and Innings runs HOT at 1.32x
    # (46.0 points a game against standard's 33.2). A 6-game pilot ranked these differently and
    # would have had darts at 0.82; the scales here come from the 40-game run.
    #
    # ⚠️ IT LIVES ON THE FORMAT, NOT IN A TABLE IN `constants.py`, because it is a fact about
    # how this format plays -- the same reason `stateExtra` is here. A new format that forgets
    # to set it gets 1.0, which is the honest default rather than a silent zero.
    fpScale: float = 1.0

    key = 'standard'
    label = 'Standard'

    # ── Rules the format REQUIRES ─────────────────────────────────────────────
    def bundledRules(self) -> dict:
        """Rule flags this format cannot work without, applied when it is resolved.

        A format is a strategy over the rules, but some formats have a PREREQUISITE — a
        mechanic without which their win condition is unreachable rather than merely
        different. Those belong to the format itself, not to whichever preset happened to
        turn it on, or the same format plays a different game depending on how it was
        activated.

        Only ever turns things ON. A format asserting what it needs is reasonable; a
        format silently switching off a rule the league voted for is not.
        """
        return {}

    # ── End condition ─────────────────────────────────────────────────────────
    def checkEarlyEnd(self, game) -> Optional[bool]:
        """Return True/False to decide the game BEFORE the engine's standard
        clock/OT logic, or None to defer to it (the default)."""
        return None

    def latchFinalMidPlay(self) -> bool:
        """Whether the engine may mark the game Final MID-PLAY (during a broadcast).
        True for clock-based formats (they only end when the clock hits 0, a stable
        moment). chess_clock ends on volatile score+budget conditions that a defensive
        score can flip within the same play, so it defers to the main loop's
        stable-state check instead of latching on a transient score."""
        return True

    # ── Game pressure ─────────────────────────────────────────────────────────
    def pressureQuarterClock(self, game) -> Tuple[int, int]:
        """The (quarter, clock-seconds) the pressure model should read for its
        primary 'how late / how decisive' axis. Default is the real clock/quarter —
        correct for standard and every format whose quarter advances off a real or
        synthetic clock (frames/play_limit/chess_clock/target). Clock-LESS formats
        (innings) leave the real quarter stuck at 1, so they override this to map
        their own period counters onto an effective quarter+clock."""
        return game.currentQuarter, game.gameClockSeconds

    # ── Win probability ───────────────────────────────────────────────────────
    # Win probability from the fitted clock model (`Game.clockModelWp`): the clock decides
    # the game. False for formats the score ends (target, darts), that run their own model
    # on top of the core (frames blends it, innings replaces it), or where the fit read
    # worse than the hand-built core (chess clock); those keep the hand-built core.
    clockWinProbability = True

    def adjustGameProgress(self, game, gameProgress: float) -> float:
        """Map elapsed-fraction (0 kickoff → 1 end of regulation). Formats where the
        score itself advances the game (target) push this higher as X nears."""
        return gameProgress

    def adjustWinProbability(self, game, homeWp: float, awayWp: float,
                             expectedPoints: float) -> Tuple[float, float]:
        """Apply a win-condition possession pull (e.g. target match point). Default
        leaves the engine's computed WP untouched."""
        return homeWp, awayWp

    # ── Clock / tempo semantics ───────────────────────────────────────────────
    def consumesRealTime(self) -> bool:
        """True: the game clock (and the seconds-unit Drive Clock) drain in real
        seconds (standard). False: the format drives the game clock itself (play_limit
        from a play counter, chess_clock from a budget), so the seconds-unit Drive
        Clock is moot under it (it would use the plays unit)."""
        return True

    def consumeTime(self, game, seconds: int) -> None:
        """Consume `seconds` of game time. Standard drains the game clock; play_limit
        no-ops (its clock is play-count driven); chess_clock drains the possessing
        team's budget and recomputes its synthetic clock."""
        if seconds > 0:
            game.gameClockSeconds = max(0, game.gameClockSeconds - seconds)

    def clampConsumption(self, game, seconds: int) -> int:
        """The part of `seconds` the clock may actually spend right now. Identity except
        in Frames, where no time crosses the current frame's buzzer."""
        return seconds

    def possessionReceiver(self, game, giver, receiver):
        """Which team gets the ball on a possession change. Default: the defense
        (`receiver`). chess_clock keeps it with the `giver` when the `receiver` is
        locked out (offense budget spent)."""
        return receiver

    def previewPossessionReceiver(self, game, giver, receiver):
        """Who WOULD get the ball on this possession change, without changing anything.
        Used to price a turnover play's win probability at the next possession before
        `Game.turnover()` runs. The default is `possessionReceiver`, which is pure for
        every format that does not override it with side effects. A format whose
        receiver cannot be read without changing state returns None, and the play is
        priced as it stands."""
        return self.possessionReceiver(game, giver, receiver)

    def suppressPunt(self, game) -> bool:
        """True → the offense should go for it on 4th down instead of punting. chess_clock
        returns this when the DEFENSE is locked out: a failed 4th down just hands the ball
        back at the offense's own 20 (the possession gate), so a punt only wastes a down.
        innings returns it always (a punt is an out for nothing)."""
        return False

    def isLastScoringChance(self, game, offense) -> bool:
        """True when `offense` has NO future possession to make up points after this one,
        so a FG that still leaves them trailing is futile and the 4th-down caller should
        push for the touchdown. Default False — clock formats detect the endgame via the
        game clock / chess-clock lockout instead; innings (no clock) needs this signal."""
        return False

    def newDriveYardsToEndzone(self, game):
        """A fixed yards-to-endzone for EVERY new possession, or None to use the natural
        spot. innings starts every drive at the batting team's own 20 (a fresh at-bat)."""
        return None

    def openingOffense(self, game):
        """The team that gets the opening possession, or None to keep the coin toss.
        innings forces the AWAY team to bat first (top) so HOME bats last and can
        walk it off."""
        return None

    def opensWithKickoff(self) -> bool:
        """Does each half open with a kickoff (`Game.playGame`: the coin toss, halftime)? ⚠️ THE GAME HAD NONE (owner,
        2026-10-23: yes to adding them): the coin toss and halftime handed the receiver the ball at its own 20. A format
        that decides possession its own way opts out -- innings starts every at-bat at the 20, frames at a frame boundary."""
        return True

    def onPeriodStart(self, game) -> None:
        """Called when a new quarter/OT period begins (and at kickoff). No-op unless a
        format tracks per-period state (play budgets, chess-clock synthetic clock)."""
        return None

    def onPlayTick(self, game) -> None:
        """Called once per SCRIMMAGE play, right after it's counted. No-op for
        clock-driven formats."""
        return None

    # ── Decision biases ───────────────────────────────────────────────────────
    def matchPoint(self, game) -> bool:
        """The team on offense can END the game in its favor on THIS possession."""
        return False

    def shouldPush(self, game) -> bool:
        """The offense should PUSH to end the game now (hurry-up / aggressive) rather
        than sit on a lead. Standard football has no such win-by-scoring race."""
        return False

    # ── Result / winner (the ONLY seam where a format decouples the winner from
    #    total points — frames uses this; every other format keeps most-points-wins) ──
    def winnerSide(self, game) -> str:
        """Who won: 'home', 'away', or 'tie'. Default = most cumulative points."""
        if game.homeScore > game.awayScore:
            return 'home'
        if game.awayScore > game.homeScore:
            return 'away'
        return 'tie'

    def resultDisplay(self, game):
        """The (home, away) values shown AS the final result / score string. Default =
        the point totals; frames shows frames-won."""
        return game.homeScore, game.awayScore

    def eloScores(self, game):
        """The (home, away) values ELO uses for its margin-of-victory. Default = the
        point totals; frames uses frames-won so the margin reflects the match result."""
        return game.homeScore, game.awayScore

    # ── Scoring interception (bust) ────────────────────────────────────────────
    def scorePoints(self, game, points):
        """Transform the points a scoring play awards before they're applied. Default =
        unchanged. bust ROUNDS to a whole number so a fractional score value can't make
        landing exactly on X impossible."""
        return points

    def voidsScore(self, game, team, points) -> bool:
        """True → VOID this score (don't apply the points; the scoring play becomes a
        no-score / turnover). Default never voids. bust voids a score that would push the
        team OVER the target X (you can't exceed X)."""
        return False

    def allowFieldGoal(self, game, fgPoints) -> bool:
        """Whether the offense may attempt a field goal right now. Default yes. bust
        forbids a FG that would OVERSHOOT X (a busted kick just wastes the down); a FG
        that lands on or under X is fine (exactly on X wins)."""
        return True

    def usesQuarterCoachAdjustments(self) -> bool:
        """Whether the adaptive mid-game coach re-plan fires at QUARTER boundaries.
        True for clock/quarter formats. frames returns False — its adjustment beat is
        at FRAME boundaries (which don't line up with quarters), so quarter re-plans
        would just double it up."""
        return True

    def periodEnd(self, game, forDefense: bool = False):
        """(kind, secs): the deadline the end-of-period clock decisions manage toward.

        kind: 'half' (end of Q2: the possession is free, so score at any margin),
        'game' (end of Q4: a lead is worth protecting and a deficit must be chased),
        'overtime', or None when no period ending is in play. secs is the time left
        to that deadline, as seen by the offense (or the defense, `forDefense`).
        Standard reads the quarter and the game clock, the same for both sides."""
        q = game.currentQuarter
        if q >= 5:
            return ('overtime', game.gameClockSeconds)
        if q == 4:
            return ('game', game.gameClockSeconds)
        if q == 2:
            return ('half', game.gameClockSeconds)
        return (None, game.gameClockSeconds)

    def halftimeTimeouts(self):
        """Timeouts each team is reset to at halftime, or None to leave them alone."""
        return 3

    def usesQuarterBreaks(self) -> bool:
        """Whether the format has QUARTER structure at all — quarter-start callouts
        ('Start Nth Quarter') and the two-minute warning. True for clock/quarter
        formats. frames returns False (its periods are frames, not quarters), so those
        quarter-flavored beats are suppressed there."""
        return True

    def awardFrames(self, game) -> None:
        """Commit any period boundaries the clock has crossed. No-op for every format
        except frames (see FramesFormat), where it's called from a settled between-plays
        checkpoint so an end-of-frame play's score lands in its own frame."""
        return None

    # ── Display ───────────────────────────────────────────────────────────────
    def stateExtra(self, game) -> dict:
        """Extra fields merged into the game_state broadcast (format-specific UI)."""
        return {}


class TargetFormat(GameFormat):
    """First to X points wins — a walk-off the instant a team reaches the target, any
    quarter. If nobody reaches X the clock still bounds it and the higher score wins."""
    key = 'target'
    clockWinProbability = False
    label = 'Target'

    def _target(self, game) -> int:
        return getattr(game.gameRules, 'targetScore', 30)

    def checkEarlyEnd(self, game) -> Optional[bool]:
        tgt = self._target(game)
        if game.homeScore >= tgt or game.awayScore >= tgt:
            return True
        return None

    def adjustGameProgress(self, game, gameProgress: float) -> float:
        # A near-target lead is "late game" even with clock left: a 24-0 lead in a
        # first-to-30 game reads ~0.80 done. Inert at 0-0.
        tgt = float(self._target(game))
        if tgt > 0:
            return max(gameProgress,
                       min(1.0, max(game.homeScore, game.awayScore) / tgt))
        return gameProgress

    def adjustWinProbability(self, game, homeWp, awayWp, expectedPoints):
        # Match point: a team on offense that can reach X THIS possession is pulled
        # toward winning like a late-game go-ahead drive, ramped by how reachable X is
        # (expected points vs points still needed). Regulation only; OT handled below.
        if game.currentQuarter >= 5 or game.offensiveTeam is None:
            return homeWp, awayWp
        off = game.offensiveTeam
        offScore = game.homeScore if off is game.homeTeam else game.awayScore
        need = self._target(game) - offScore
        if 0 < need <= game._maxPossession():
            reach = min(1.0, max(0.0, expectedPoints / max(1.0, float(need))))
            pull = 0.6 * reach
            targetWp = 99 if (off is game.homeTeam) else 1
            homeWp = homeWp + (targetWp - homeWp) * pull
            awayWp = 100 - homeWp
        return homeWp, awayWp

    def matchPoint(self, game) -> bool:
        off = game.offensiveTeam
        if off is None:
            return False
        offScore = game.homeScore if off is game.homeTeam else game.awayScore
        need = self._target(game) - offScore
        return 0 < need <= game._maxPossession()

    def shouldPush(self, game) -> bool:
        # Trailing / tied / one-score lead → always push to reach X. With a
        # comfortable lead only an aggressive coach goes for the outright win; a
        # conservative one burns the clock (falls through to normal burn logic).
        if not self.matchPoint(game):
            return False
        off = game.offensiveTeam
        offScore = game.homeScore if off is game.homeTeam else game.awayScore
        oppScore = game.awayScore if off is game.homeTeam else game.homeScore
        if (offScore - oppScore) <= game._oneScore():
            return True
        coach = getattr(off, 'coach', None)
        aggr = getattr(coach, 'aggressiveness', 80) if coach else 80
        return aggr >= 80

    def stateExtra(self, game) -> dict:
        tgt = self._target(game)
        return {'gameFormatInfo': {
            'format': 'target', 'targetScore': tgt,
            'homeToGo': max(0, tgt - game.homeScore),
            'awayToGo': max(0, tgt - game.awayScore),
        }}


class PlayLimitFormat(GameFormat):
    """No game clock: each quarter is a fixed number of PLAYS (`playsPerQuarter`).
    Implemented with a SYNTHETIC clock — the engine's clock machinery, WP, and the
    entire time-based decision tree are reused unchanged (kneel-to-end and late-game
    aggression translate because "plays remaining" is proportional to "seconds
    remaining"). Each play drains one slice so exactly `playsPerQuarter` plays end a
    quarter; the standard clock/OT end conditions then fire off the synthetic clock."""

    fpScale = 0.8   # a hard play cap is a hard cap on fantasy: 0.78x the plays of a standard game
    key = 'play_limit'
    label = 'Play Limit'

    def budget(self, game) -> int:
        return max(1, int(getattr(game.gameRules, 'playsPerQuarter', 30)))

    def _periodSeconds(self, game) -> int:
        return (game.gameRules.overtimeLengthSeconds if game.currentQuarter >= 5
                else game.gameRules.quarterLengthSeconds)

    def consumesRealTime(self) -> bool:
        return False

    def consumeTime(self, game, seconds: int) -> None:
        # No-op: the game clock is driven by the play counter in onPlayTick.
        return None

    def onPeriodStart(self, game) -> None:
        game._playLimitQuarterPlays = 0

    def onPlayTick(self, game) -> None:
        # Drive the synthetic clock from a format-owned per-period play counter (NOT
        # totalPlays, which also counts conversions), so exactly `budget` scrimmage
        # plays take the period clock from full to 0.
        game._playLimitQuarterPlays = getattr(game, '_playLimitQuarterPlays', 0) + 1
        budget = self.budget(game)
        frac = min(1.0, game._playLimitQuarterPlays / budget)
        game.gameClockSeconds = max(0, round(self._periodSeconds(game) * (1.0 - frac)))

    def stateExtra(self, game) -> dict:
        budget = self.budget(game)
        used = min(budget, max(0, getattr(game, '_playLimitQuarterPlays', 0)))
        return {'playLimit': {
            'active': True, 'playsPerQuarter': budget,
            'playsThisQuarter': used, 'playsRemaining': max(0, budget - used),
        }}


class ChessClockFormat(GameFormat):
    """Per-team offense-time budget. Each team drains its own budget only while it
    possesses the ball; when its budget hits 0 it's LOCKED OUT — it can't take the
    ball again, and the other team keeps it to the end. The game ends when both
    budgets are spent. Cumulative score, highest wins.

    Implemented with a SYNTHETIC clock (like play_limit): the game clock is scaled so
    4 quarters span the TOTAL budget (both teams), which keeps gameClockSeconds in the
    0..quarterLength range WP + halftime expect. The individual budgets are a parallel
    overlay that drives the possession gate. A leader that hogs the ball drains its own
    budget faster and hands the trailer uncontested late possessions — the strategic
    axis. Budgets are ignored in OT (a fresh sudden-death period on the synthetic clock)."""
    key = 'chess_clock'
    # The game clock here is driven by each team's budget, and the fitted clock model read it
    # as overconfident (a 91% state won 79%) where the hand-built core was calibrated.
    clockWinProbability = False
    label = 'Chess Clock'

    def _budget(self, game) -> int:
        return max(1, int(getattr(game.gameRules, 'offenseClockBudgetSeconds', 1080)))

    def _totalBudget(self, game) -> int:
        return 2 * self._budget(game)

    # Budget accessors default to the full budget, so any call BEFORE the game loop
    # inits them (e.g. the season manager's pre-game WP) reads "not locked out".
    def _homeBudget(self, game):
        return getattr(game, '_chessHomeBudget', self._budget(game))

    def _awayBudget(self, game):
        return getattr(game, '_chessAwayBudget', self._budget(game))

    def consumesRealTime(self) -> bool:
        return False

    def latchFinalMidPlay(self) -> bool:
        return False

    def consumeTime(self, game, seconds: int) -> None:
        """The game clock runs exactly as in a standard game; the OFFENSE's budget ticks
        down by the same amount.

        ⚠️ THIS USED TO RUN THE OTHER WAY ROUND — the budget was the real clock and the
        displayed game clock was DERIVED from it (`_chessQuarterSpent`, a quarter ending
        when totalBudget/4 of offense time had been spent). That inversion is why a
        cheaper snap stalled the period: less budget spent meant less game clock, so
        making clock-stopping plays cheap ran the play count from 110 to 143 a game.

        Owner's model, which is the simple one: "there's a regular game clock, just like a
        standard rule game; each team has their own clock which is the amount of time they
        can spend on offensive plays; whatever time ticks off the game clock when a team is
        on offense is the amount that ticks off their chess clock." So the chess clock is a
        MIRROR of the game clock while you have the ball, not a second timer driving it.

        Two things fall out for free. A stopped game clock costs NOBODY anything — the
        huddle is free because the clock is not running, which is what a chess clock
        actually means. And the period ends on the game clock like every other format, so
        no amount of cheap snaps can stall it.
        """
        if seconds <= 0:
            return
        # The clock the whole game runs on, standard behaviour.
        game.gameClockSeconds = max(0, game.gameClockSeconds - seconds)
        if game.currentQuarter >= 5:
            return          # OT: budgets are already spent
        # ...and the same seconds off whoever is holding the ball.
        if game.offensiveTeam is game.homeTeam:
            game._chessHomeBudget = max(0, self._homeBudget(game) - seconds)
        elif game.offensiveTeam is game.awayTeam:
            game._chessAwayBudget = max(0, self._awayBudget(game) - seconds)

    def _lockedOut(self, game, team) -> bool:
        if team is game.homeTeam:
            return self._homeBudget(game) <= 0
        if team is game.awayTeam:
            return self._awayBudget(game) <= 0
        return False

    def suppressPunt(self, game) -> bool:
        # If the DEFENSE is locked out, a failed 4th down just returns the ball to the
        # offense at its own 20 (the gate), so punting only wastes a down — go for it.
        return game.currentQuarter < 5 and self._lockedOut(game, game.defensiveTeam)

    def possessionReceiver(self, game, giver, receiver):
        # A locked-out team can't take the ball back — the giver keeps it (fresh drive
        # at its own 20). Gate is off in OT. If both are spent the game is ending.
        if game.currentQuarter >= 5:
            return receiver
        if self._lockedOut(game, receiver) and not self._lockedOut(game, giver):
            return giver
        return receiver

    def checkEarlyEnd(self, game):
        # A locked-out team that is TRAILING can never catch up (no offense left) → the
        # game is decided the instant that's true, whether it locked out first (losing)
        # or fell behind after (the opponent scored past it). If both are spent and
        # someone leads, likewise over. A tie returns None so the standard Q4->OT path
        # runs. OT (>=5) defers to standard sudden-death.
        if game.currentQuarter >= 5:
            return None
        hLock = self._homeBudget(game) <= 0
        aLock = self._awayBudget(game) <= 0
        diff = game.homeScore - game.awayScore
        if hLock and diff < 0:            # home depleted and trailing
            return True
        if aLock and diff > 0:            # away depleted and trailing
            return True
        if hLock and aLock and diff != 0:  # both depleted, decided
            return True
        return None

    def onPeriodStart(self, game) -> None:
        game._chessQuarterSpent = 0
        if game.currentQuarter == 1:
            b = self._budget(game)
            game._chessHomeBudget = b
            game._chessAwayBudget = b

    def adjustWinProbability(self, game, homeWp, awayWp, expectedPoints):
        # A locked-out team can't score again. If it isn't leading, it's nearly done;
        # if it leads, the other team still has budget to try to catch up (leave WP).
        if game.currentQuarter >= 5:
            return homeWp, awayWp
        hLock = self._homeBudget(game) <= 0
        aLock = self._awayBudget(game) <= 0
        if hLock == aLock:
            return homeWp, awayWp
        diff = game.homeScore - game.awayScore
        if hLock and diff <= 0:        # home can't score & isn't ahead → away all but won
            homeWp = min(homeWp, 4.0)
            awayWp = 100 - homeWp
        elif aLock and diff >= 0:       # away can't score & isn't ahead → home all but won
            awayWp = min(awayWp, 4.0)
            homeWp = 100 - awayWp
        return homeWp, awayWp

    def stateExtra(self, game) -> dict:
        return {'chessClock': {
            'active': True,
            'homeBudget': max(0, round(getattr(game, '_chessHomeBudget', 0))),
            'awayBudget': max(0, round(getattr(game, '_chessAwayBudget', 0))),
            'homeLockedOut': getattr(game, '_chessHomeBudget', 1) <= 0,
            'awayLockedOut': getattr(game, '_chessAwayBudget', 1) <= 0,
        }}


class InningsFormat(GameFormat):
    """Baseball-style, try-driven — no game clock. Each team BATS until `triesPerInning`
    (3) TRIES, then teams switch; play `inningsPerGame` (3) innings, most points wins.
    A TRY = any possession that ENDS (a score, a punt, or a turnover), so an at-bat is
    up to 3 drives — the batting team keeps getting the ball at its own 20 until it uses
    3 tries, banking whatever it scores, then hands over. The AWAY team bats first (top);
    the HOME team bats last (bottom) and can WALK IT OFF: once it's the bottom of the
    final (or an extra) inning and HOME is ahead, HOME has won and doesn't need to bat.
    Extra innings on a tie. The engine's clock/quarter loop is left INERT (the clock
    never drains); the game is driven by the try/inning counters via the possession gate."""

    fpScale = 1.32   # measured 46.0 points a game against standard's 33.2 -- the bar RISES so the gate stays the same gamble
    key = 'innings'
    clockWinProbability = False
    label = 'Innings'
    EXTRA_INNINGS_CAP = 5   # accept a tie after this many extra innings (anti-stalemate)

    def _innings(self, game) -> int:
        return max(1, int(getattr(game.gameRules, 'inningsPerGame', 3)))

    def _tries(self, game) -> int:
        return max(1, int(getattr(game.gameRules, 'triesPerInning', 3)))

    def pressureQuarterClock(self, game):
        """Map the try/inning counters onto an effective (quarter, seconds) for the
        pressure model — the real clock/quarter are inert here. Innings-remaining sets
        the quarter (final inning → Q4, then count back; extra innings → Q5/OT), and
        how deep into the at-bat (bottom half + outs used) drains a synthetic clock."""
        N = self._innings(game)
        inning = getattr(game, '_inningsNumber', 1)
        if inning > N:            # extra innings — every at-bat decides
            return 5, 0
        # Final inning → Q4, second-to-last → Q3, … (clamped so long games ramp only
        # over their final few innings, like a real 4th-quarter push).
        effQ = max(1, 4 - (N - inning))
        T = self._tries(game)
        half = getattr(game, '_inningsHalf', 'top')
        tries = getattr(game, '_inningsTries', 0)
        consumed = min(1.0, ((0 if half == 'top' else T) + tries) / (2 * T))
        return effQ, int(round(900 * (1 - consumed)))

    def consumesRealTime(self) -> bool:
        return False

    def consumeTime(self, game, seconds: int) -> None:
        return None   # no game clock — the loop is try-driven

    def latchFinalMidPlay(self) -> bool:
        return False   # ends on score+inning conditions a defensive score can flip

    def suppressPunt(self, game) -> bool:
        return True    # a punt is a try for nothing; going for it is strictly better

    def isLastScoringChance(self, game, offense) -> bool:
        # The batting team is on its LAST try of its FINAL at-bat — no possession to come.
        # A FG that doesn't tie/take the lead here is futile, so the 4th-down caller should
        # go for the TD. The current inning/half already implies which team bats (top = away,
        # bottom = home), and offense IS that team, so the inning/try state is sufficient.
        # Covers regulation AND extra innings (inning >= N), and both halves. Non-last tries
        # / earlier innings return False so a team with a future at-bat can still kick.
        lastTry = getattr(game, '_inningsTries', 0) >= self._tries(game) - 1
        lastInning = getattr(game, '_inningsNumber', 1) >= self._innings(game)
        return lastTry and lastInning

    def newDriveYardsToEndzone(self, game):
        return game.gameRules.fieldLength - 20   # every at-bat starts at own 20

    def openingOffense(self, game):
        return game.awayTeam   # away bats first (top) → home bats last (bottom)

    def opensWithKickoff(self) -> bool:
        return False           # every at-bat starts at the batting team's own 20

    def onPeriodStart(self, game) -> None:
        if game.currentQuarter == 1:
            game._inningsNumber = 1
            game._inningsHalf = 'top'
            game._inningsTries = 0
            game._inningsContinue = False
            game._inningsContinues = 0

    def previewPossessionReceiver(self, game, giver, receiver):
        # possessionReceiver spends tries, flips the half, writes feed markers and re-runs
        # both gameplans, so it cannot be asked "what if". No preview: innings prices a
        # possession-ending play as it stands.
        return None

    def possessionReceiver(self, game, giver, receiver):
        # ⚠️ THE `giver` IS NOT ALWAYS THE BATTING TEAM, AND EVERYTHING BELOW ASSUMED IT WAS.
        # `Game.turnover(offense, defense, ...)` means "this side is handing the ball over",
        # and on a DEFENSIVE SCORE the engine correctly passes the SCORING team as the giver
        # — in standard football the team that just scored kicks off, so the scorer gives and
        # the scored-on team receives. Innings reinterprets `giver` as "whose at-bat this
        # is", and on a pick-six those are OPPOSITE TEAMS.
        #
        # ⚠️ SO A PICK-SIX HANDED THE BALL BACK TO THE TEAM THAT JUST SCORED, inside the
        # other team's half, and spent one of the BATTING team's tries doing it. Reported by
        # a user; found in production game 1630 (Sand Dollars 81, Strangers 10), where the
        # feed reads:
        #     i2 bottom try1  NYS 20   Turnover! ... picked off ... Pick six!
        #     i2 bottom try2  SND 20   Bernie Plackett takes the pitch ...
        # Bottom of the second is the STRANGERS' at-bat and Sand Dollars are on offense in
        # it. That is the 38-point inning on the line score.
        #
        # ⚠️ THE CONTROL IS IN THE SAME GAME: a plain interception one inning earlier
        # (i1 bottom try2, no score) correctly left the batting team on offense at try3,
        # because that path calls `turnover(offensiveTeam, defensiveTeam, ...)` with the
        # giver genuinely batting. Only the defensive-SCORE path swaps the pair.
        #
        # The at-bat is a property of the INNING, not of who last touched the ball, so it is
        # read from the half — the same rule `openingOffense` and the batting-change marker
        # already use (top = away bats, bottom = home). Fixing it here rather than at the
        # call site keeps the engine's argument order correct for every other format.
        # ⚠️ BOTH SIDES COME FROM THE HALF, not from the arguments. Deriving the fielding
        # team as "whichever of giver/receiver is not batting" degenerates the moment the
        # batting team is neither of them, and a caller that nominates the wrong pair is
        # exactly the bug being fixed -- so the gate must not depend on the pair at all.
        _top = getattr(game, '_inningsHalf', 'top') == 'top'
        batting = game.awayTeam if _top else game.homeTeam
        notBatting = game.homeTeam if _top else game.awayTeam
        giver = batting
        # One-shot: set when this resolution inserts an inning-style feed marker (a batting
        # change or an extended try), so the post-score "next try" marker knows to stay
        # quiet. A flag, not a peek at the feed head — an interleaved entry (a rally line,
        # say) used to hide the marker and let a duplicate through.
        game._inningsMarked = False
        # Conversion-gated continuation (docs/INNINGS_REDESIGN_PLAN.md): a TD whose TOP
        # conversion was MADE keeps the batting team's at-bat alive WITHOUT consuming a try
        # (baseball-style — scoring doesn't make an out). `_inningsContinue` is set by the
        # conversion resolver; a per-at-bat safety cap stops a freak no-miss streak hanging
        # the game. Everything else (kick / lesser rung / miss / failed drive) consumes a try.
        if getattr(game, '_inningsContinue', False):
            game._inningsContinue = False
            from constants import INNINGS_MAX_CONTINUATIONS
            cont = getattr(game, '_inningsContinues', 0)
            if cont < INNINGS_MAX_CONTINUATIONS:
                game._inningsContinues = cont + 1
                # Mark the extended at-bat in the play feed, styled like the inning marker
                # (batting team made its top conversion and keeps batting — no try spent).
                try:
                    _ev = {
                        'text': f"{giver.abbr}: Try extended!",
                        '_type': 'inning',
                        'quarter': getattr(game, 'currentQuarter', 1),
                        'timeRemaining': '',
                    }
                    game.gameFeed.insert(0, {'event': _ev})
                    game._inningsMarked = True
                    # Hand the event to the drive loop to BROADCAST. Inserting into the
                    # feed here only reaches clients that refetch over REST, and the
                    # _inningsMarked flag suppresses the "next try" marker that would
                    # otherwise have carried the socket update.
                    game._inningsMarkerEvent = _ev
                except Exception:
                    pass
                return giver   # keep batting — same at-bat, try NOT consumed
            # cap reached → fall through and consume a try like any other outcome
        game._inningsContinue = False   # clear any stale flag before a normal resolution
        # Every OTHER possession-end is a TRY used by the batting team (the giver). Under 3
        # tries they keep batting; at 3 the at-bat flips to the other team.
        tries = getattr(game, '_inningsTries', 0) + 1
        if tries < self._tries(game):
            game._inningsTries = tries
            return giver
        game._inningsTries = 0
        game._inningsContinues = 0   # at-bat over → reset the continuation counter
        if getattr(game, '_inningsHalf', 'top') == 'top':
            game._inningsHalf = 'bottom'
        else:
            game._inningsHalf = 'top'
            game._inningsNumber = getattr(game, '_inningsNumber', 1) + 1
        # Mark the batting change in the play feed (like a new quarter) — unless this flip
        # just ended the final inning (the game is about to end, no new at-bat).
        _endFlip = (game._inningsHalf == 'top' and game._inningsNumber > self._innings(game))
        if not _endFlip:
            try:
                _bat = game.homeTeam if game._inningsHalf == 'bottom' else game.awayTeam
                _lbl = ('Bottom' if game._inningsHalf == 'bottom' else 'Top') + f" {game._inningsNumber}"
                _ev = {
                    'text': f"{_lbl}, {_bat.abbr} up",
                    '_type': 'inning',
                    'quarter': game.currentQuarter,
                    'timeRemaining': '',
                }
                game.gameFeed.insert(0, {'event': _ev})
                game._inningsMarked = True
                game._inningsMarkerEvent = _ev   # broadcast by the drive loop
            except Exception:
                pass
        # The at-bat is over and the teams switch — give the coaches a moment to
        # regroup, like a manager between innings. innings leaves the clock inert (no
        # advanceQuarter), so this is its ONLY mid-game coach-adjustment beat. Skip the
        # flip that just completed the final inning (the game is about to end).
        gameEnding = (game._inningsHalf == 'top'
                      and game._inningsNumber > self._innings(game))
        if not gameEnding:
            try:
                game._maybeReadjustGameplans('inning')
            except Exception:
                pass
        # ⚠️ THE OTHER TEAM, not the caller's `receiver` — on a defensive score the caller's
        # receiver IS the team that was batting, so returning it would flip the at-bat and
        # then hand the ball straight back to the same side.
        return notBatting

    def checkEarlyEnd(self, game):
        N = self._innings(game)
        inning = getattr(game, '_inningsNumber', 1)
        half = getattr(game, '_inningsHalf', 'top')
        # WALK-OFF: HOME bats last (bottom). Once it's the bottom of the final (or an
        # extra) inning and HOME is ahead, HOME has won — it needn't bat / keep batting.
        if half == 'bottom' and inning >= N and game.homeScore > game.awayScore:
            return True
        # A full inning just completed (back at the TOP with 0 tries, past N innings):
        # decided ends it; a tie goes to extra innings (until the anti-stalemate cap).
        if half == 'top' and getattr(game, '_inningsTries', 0) == 0 and inning > N:
            if game.homeScore != game.awayScore:
                return True
            if inning > N + self.EXTRA_INNINGS_CAP:
                return True   # accept a tie after too many extra innings
        return None

    def displayInning(self, game) -> int:
        """The inning number to SHOW. The flip that ends the final inning increments the
        counter to N+1 before the game-over check reads it (that increment is what tells
        `checkEarlyEnd` an inning completed), so a game decided in regulation would
        otherwise finish reading "inning 4". Clamp only while parked on that boundary
        state with the game actually over — extra innings really are inning N+1, and a
        game still sitting there undecided is tied and heading to extras."""
        N = self._innings(game)
        inning = getattr(game, '_inningsNumber', 1)
        if self._pastFinalInning(game):
            return inning - 1
        return inning

    def _pastFinalInning(self, game) -> bool:
        """Parked on the post-final-flip boundary with the game already decided — the
        counter has rolled to N+1/top but no at-bat is going to be played there."""
        return bool(getattr(game, '_inningsNumber', 1) > self._innings(game)
                    and getattr(game, '_inningsHalf', 'top') == 'top'
                    and getattr(game, '_inningsTries', 0) == 0
                    and self.checkEarlyEnd(game))

    def displayHalf(self, game) -> str:
        """The half to SHOW, paired with `displayInning`. On the post-final-flip boundary
        the raw half has already rolled over to 'top' of the inning that never gets played;
        clamping the inning without clamping the half leaves the two describing DIFFERENT
        at-bats, and consumers that ask "has the home team batted this inning yet?" (the
        line score) then hide the whole bottom half of the final inning. The last at-bat
        actually played there is the BOTTOM of the clamped inning."""
        if self._pastFinalInning(game):
            return 'bottom'
        return getattr(game, '_inningsHalf', 'top')

    def adjustGameProgress(self, game, gameProgress: float) -> float:
        # Progress = fraction of the scheduled innings played (completed innings +
        # current half + tries within it), so WP reads late innings as "late game".
        total = self._innings(game)
        inning = getattr(game, '_inningsNumber', 1)
        halfFrac = 0.5 if getattr(game, '_inningsHalf', 'top') == 'bottom' else 0.0
        tryFrac = (getattr(game, '_inningsTries', 0) / self._tries(game)) * 0.5
        done = (inning - 1) + halfFrac + tryFrac
        return max(gameProgress, min(1.0, done / total))

    def adjustWinProbability(self, game, homeWp, awayWp, expectedPoints):
        """Innings WP: a run-differential model, not the football score-logistic. The standard
        model's steepness ramps with game progress because a clock is running out — so a single
        mid-game score spiked WP toward 100%. But innings gives the trailing team a GUARANTEED
        at-bat to answer, so a lead is worth less the more at-bats remain and only firms up as
        the innings run out. Replaces the passed WP entirely (that model overstates a lead here);
        the game-over 100/0 is still forced upstream by the isGameOver clamp."""
        import math
        N = max(1, self._innings(game))
        inning = getattr(game, '_inningsNumber', 1)
        halfFrac = 0.5 if getattr(game, '_inningsHalf', 'top') == 'bottom' else 0.0
        tryFrac = (getattr(game, '_inningsTries', 0) / max(1, self._tries(game))) * 0.5
        done = min(float(N), (inning - 1) + halfFrac + tryFrac)
        remaining = max(0.25, N - done)   # at-bats still to play (in inning units)
        scoreDiff = game.homeScore - game.awayScore
        # The scoring still to come spreads ~ sqrt(remaining), so early a lead is soft and it
        # hardens as the at-bats disappear (INNINGS_WP_SPREAD ~ points of scoring per √inning).
        z = scoreDiff / (INNINGS_WP_SPREAD * math.sqrt(remaining))
        inningsWp = 100.0 / (1.0 + math.exp(-max(-8.0, min(8.0, z))))
        # The run model already softens an early lead (via the √remaining spread), so the ELO
        # prior is just a light blend that fades as the at-bats run out — NOT the standard
        # model's progress-weighting, which would double-flatten early scores toward 50%.
        eloDiff = (getattr(game, 'homeTeamElo', None) or 1500) - (getattr(game, 'awayTeamElo', None) or 1500)
        eloWp = 100.0 / (1.0 + 10 ** (-eloDiff / 400.0))
        priorWeight = INNINGS_WP_ELO_PRIOR * (remaining / N)
        home = priorWeight * eloWp + (1.0 - priorWeight) * inningsWp
        return home, 100.0 - home

    def stateExtra(self, game) -> dict:
        ls = getattr(game, '_inningsLineScore', None) or {'home': {}, 'away': {}}
        inning = self.displayInning(game)
        # Always show the full scheduled slate of innings (1..inningsPerGame), plus any
        # extra innings reached — future innings render blank on the frontend.
        maxInn = max([inning, self._innings(game)] + list(ls['home'].keys()) + list(ls['away'].keys()))
        innNums = list(range(1, int(maxInn) + 1))
        return {'innings': {
            'active': True,
            'inning': inning,
            'half': self.displayHalf(game),
            'tries': getattr(game, '_inningsTries', 0),
            'inningsPerGame': self._innings(game),
            'triesPerInning': self._tries(game),
            'lineScore': {
                'innings': innNums,
                'home': [ls['home'].get(i, 0) for i in innNums],
                'away': [ls['away'].get(i, 0) for i in innNums],
            },
        }}


class FramesFormat(GameFormat):
    """Match play (golf/snooker frames). The game is split into `framesPerGame` equal
    time frames; whoever OUTSCORES the other WITHIN a frame wins it (+1), a tied frame
    is HALVED (1/2 each). Most frames won wins the match — total points are irrelevant
    to the result (a lopsided frame is worth the same +1 as a squeaker). Frames tied at
    the end → total-points tiebreak; still tied → OT. The clock/quarter/OT loop runs
    NORMALLY; frames are a time-based OVERLAY, and only the WINNER is decided differently.
    """
    key = 'frames'
    clockWinProbability = False
    label = 'Frames'

    def _frames(self, game) -> int:
        return max(1, int(getattr(game.gameRules, 'framesPerGame', 6)))

    def _regSeconds(self, game) -> int:
        return int(game.gameRules.quartersPerGame * game.gameRules.quarterLengthSeconds)

    def usesQuarterCoachAdjustments(self) -> bool:
        return False   # frames adjust between FRAMES, not quarters

    def usesQuarterBreaks(self) -> bool:
        return False   # frames have no quarters — no quarter callouts or 2-min warning

    def opensWithKickoff(self) -> bool:
        return False   # each frame's possession is set at the frame boundary
    def halftimeTimeouts(self):
        return None    # timeouts reset per FRAME (FRAMES_TIMEOUTS_PER_FRAME), not per half

    def periodEnd(self, game, forDefense: bool = False):
        """Every frame ending is a period ending (owner, 2026-10-09). With
        FRAMES_END_WINDOW_SECS of the frame left or less, the deadline is the FRAME buzzer
        and it is a 'game' ending: a frame lead is worth protecting, a frame deficit must
        be chased.

        ⚠️ A FRAME OUT OF REACH IS A 'half' ENDING FOR THE SIDE BEHIND IN IT, AND ONLY
        THAT SIDE. When the trailing side cannot catch up in the time left, the frame is
        decided and only the total score is still at stake (it breaks a frames tie), so
        that side plays the frame out the way a standard half ends: score if you can,
        field goals included, using its timeouts. The side ahead stays a 'game' ending,
        which is the owner's frame-leader rule (2026-07-22): keep playing, without
        urgency, and never stop the clock to do it. Never in the final frame, where a
        decided frame decides the match (or, with the frames level, the total score is
        already the margin `_frameDecisionDiff` hands every decision). Overtime is past
        all frames and reads as standard."""
        if game.currentQuarter >= 5:
            return super().periodEnd(game, forDefense)
        secs = game._frameSecsRemaining()
        if secs is None:
            return super().periodEnd(game, forDefense)
        from constants import FRAMES_END_WINDOW_SECS
        if secs > FRAMES_END_WINDOW_SECS:
            return (None, secs)
        isFinal = int(getattr(game, '_frameIndex', 0)) >= self._frames(game) - 1
        if not isFinal and self._frameSettled(game, secs):
            h, a = framePoints(game)
            sideIsHome = (game.offensiveTeam is game.homeTeam) != bool(forDefense)
            behind = (h < a) if sideIsHome else (a < h)
            if behind:
                return ('half', secs)
        return ('game', secs)

    @staticmethod
    def _frameSettled(game, secs) -> bool:
        """The frame's result can no longer change: the side behind in it cannot catch up
        in the time left. The same reach ladder `_isGarbageTime` uses for the end of Q4."""
        h, a = framePoints(game)
        deficit = abs(h - a)
        if deficit == 0:
            return False
        if secs <= 120:
            return deficit > 2 * game._maxPossession()
        return deficit > 3 * game._oneScore()

    def _elapsed(self, game) -> int:
        # Regulation seconds elapsed (capped at the full game; OT is past all frames).
        total = self._regSeconds(game)
        if game.currentQuarter >= 5:
            return total
        q = game.gameRules.quarterLengthSeconds
        return min(total, (game.currentQuarter - 1) * q + (q - game.gameClockSeconds))

    def latchFinalMidPlay(self) -> bool:
        return False   # the final frame's winner can shift on the last play's score

    def secsToFrameEnd(self, game):
        """Seconds until the buzzer of the frame now being played, or None in overtime.
        Measured from the frame the game is IN (`_frameIndex`, which `awardFrames` advances
        between plays), not from the elapsed time, so a play that ends exactly on the buzzer
        reads 0 until the frame is committed rather than a fresh 10:00. Rounded UP: with a
        frame length that is not a whole number of seconds (7 frames is 514.3s), rounding
        down would leave the clock short of the boundary with nothing allowed to reach it."""
        if game.currentQuarter >= 5:
            return None
        import math
        N = self._frames(game)
        frameLen = self._regSeconds(game) / N if N else 0
        if not frameLen:
            return None
        idx = min(N - 1, int(getattr(game, '_frameIndex', 0)))
        return max(0, int(math.ceil((idx + 1) * frameLen - self._elapsed(game) - 1e-9)))

    def clampConsumption(self, game, seconds: int) -> int:
        """⚠️ NO CLOCK TIME CROSSES A FRAME'S BUZZER (fixed 2026-10-19). Frames 1, 2, 4 and
        5 end in the middle of a quarter, so the quarter clock never stopped a huddle or a
        play at their buzzer: the pre-snap huddle ran past 0:00, the snap still counted in
        the old frame (the award waits for a settled between-plays board), and every second
        of the overrun came out of the NEXT frame. Measured on prod season 11 week 1: 50 of
        73 frame endings overran, 39s a game, up to 46s; 18 snaps came after the buzzer and
        three field goals were kicked there (a leader at 0:06 taking a 40s clock-killing
        huddle). Now a frame ends the way a quarter does: the huddle stops one second short
        so the snap gets off with time on it (the standard pre-snap guarantee), and a play
        in progress stops spending clock at the buzzer."""
        if seconds <= 0:
            return seconds
        toEnd = self.secsToFrameEnd(game)
        if toEnd is None:
            return seconds
        if getattr(game, '_inPreSnap', False):
            toEnd = max(0, toEnd - 1)
        return min(seconds, toEnd)

    def consumeTime(self, game, seconds: int) -> None:
        super().consumeTime(game, seconds)   # normal game-clock drain ONLY.
        # Frame AWARDS are NOT done here anymore. This drain runs mid-play, BEFORE
        # _addScore applies a scoring play's points, so awarding here read a pre-score
        # board and leaked an end-of-frame play's points into the next frame. The game
        # loop calls awardFrames() at a settled between-plays checkpoint instead.

    def awardFrames(self, game) -> None:
        """Commit every frame whose time boundary the clock has now crossed, reading a
        SETTLED score (called between plays, after _addScore applies the last play's
        points). Idempotent — keyed on _frameIndex vs elapsed, so repeat calls are
        no-ops. The final frame commits when the clock reaches 0 at end of regulation."""
        N = self._frames(game)
        frameLen = self._regSeconds(game) / N
        target = min(N, int(self._elapsed(game) / frameLen)) if frameLen else N
        awarded = False
        while getattr(game, '_frameIndex', 0) < target:
            h, a = framePoints(game)
            if h > a:
                game._framesWonHome = getattr(game, '_framesWonHome', 0.0) + 1
                winner = 'home'
            elif a > h:
                game._framesWonAway = getattr(game, '_framesWonAway', 0.0) + 1
                winner = 'away'
            else:
                game._framesWonHome = getattr(game, '_framesWonHome', 0.0) + 0.5
                game._framesWonAway = getattr(game, '_framesWonAway', 0.0) + 0.5
                winner = 'tie'
            # Record the completed frame's points + winner for the box-score line.
            if not hasattr(game, '_frameResults'):
                game._frameResults = []
            game._frameResults.append({'home': h, 'away': a, 'winner': winner})
            game._frameStartHome = game.homeScore
            game._frameStartAway = game.awayScore
            game._frameIndex = getattr(game, '_frameIndex', 0) + 1
            awarded = True
        # A frame just ended (and it's not the game-ending final frame) — give the
        # coaches a moment to regroup between frames, like a break in match play, and flag
        # the boundary so the game loop resets possession (the frame is over, the next
        # frame kicks off to the alternating team). Reuses the adaptive, adaptability-gated
        # mid-game re-plan (frame boundaries don't line up with quarters).
        if awarded and getattr(game, '_frameIndex', 0) < N:
            game._frameBoundaryPending = True
            self._resetFrameTimeouts(game)
            try:
                game._maybeReadjustGameplans('frame')
            except Exception:
                pass

    @staticmethod
    def _resetFrameTimeouts(game) -> None:
        from constants import FRAMES_TIMEOUTS_PER_FRAME
        game.homeTimeoutsRemaining = FRAMES_TIMEOUTS_PER_FRAME
        game.awayTimeoutsRemaining = FRAMES_TIMEOUTS_PER_FRAME

    def onPeriodStart(self, game) -> None:
        if game.currentQuarter == 1:
            self._resetFrameTimeouts(game)
            game._frameIndex = 0
            game._frameStartHome = 0
            game._frameStartAway = 0
            game._framesWonHome = 0.0
            game._framesWonAway = 0.0

    def checkEarlyEnd(self, game):
        # Match clinched (like a golf match "3 & 2"): if the trailing team can't win enough
        # of the frames still to be decided to even TIE the frames, the match is over. A
        # tie is still winnable (it defers to the points tiebreak), so only end when the
        # trailer literally can't reach the leader's frames-won even by sweeping the rest.
        N = self._frames(game)
        fh = getattr(game, '_framesWonHome', 0.0)
        fa = getattr(game, '_framesWonAway', 0.0)
        remaining = N - int(getattr(game, '_frameIndex', 0))   # frames not yet decided (incl. current)
        if remaining >= 0 and (fa + remaining < fh or fh + remaining < fa):
            return True
        # End of regulation: the match is decided by frames won; a frames tie falls to
        # the total-points tiebreak; if BOTH are tied, defer (None) so it goes to OT.
        if game.currentQuarter == 4 and game.gameClockSeconds <= 0:
            fh = getattr(game, '_framesWonHome', 0.0)
            fa = getattr(game, '_framesWonAway', 0.0)
            if fh != fa:
                return True
            if game.homeScore != game.awayScore:
                return True
            return None   # frames AND points tied -> OT
        return None

    def winnerSide(self, game) -> str:
        fh = getattr(game, '_framesWonHome', 0.0)
        fa = getattr(game, '_framesWonAway', 0.0)
        if fh > fa:
            return 'home'
        if fa > fh:
            return 'away'
        # frames tied -> total-points tiebreak
        if game.homeScore > game.awayScore:
            return 'home'
        if game.awayScore > game.homeScore:
            return 'away'
        return 'tie'

    def resultDisplay(self, game):
        return (getattr(game, '_framesWonHome', 0.0), getattr(game, '_framesWonAway', 0.0))

    def eloScores(self, game):
        return (getattr(game, '_framesWonHome', 0.0), getattr(game, '_framesWonAway', 0.0))

    def adjustWinProbability(self, game, homeWp, awayWp, expectedPoints):
        # Frames-based WP: the point-logistic WP is meaningless here (points don't win
        # the match). Home's edge = frames-won lead + the current frame's lean, damped
        # by how many frames remain. Keep a light touch of the ELO/point prior early.
        import math
        N = self._frames(game)
        fh = getattr(game, '_framesWonHome', 0.0)
        fa = getattr(game, '_framesWonAway', 0.0)
        curH = game.homeScore - getattr(game, '_frameStartHome', 0)
        curA = game.awayScore - getattr(game, '_frameStartAway', 0)
        curLean = 0.5 if curH > curA else -0.5 if curA > curH else 0.0
        remaining = max(1, N - getattr(game, '_frameIndex', 0))
        lead = (fh - fa) + curLean
        z = lead / (0.7 * math.sqrt(remaining))
        framesWp = 100.0 / (1.0 + math.exp(-z))
        # Blend: mostly frames, a little of the incoming (ELO+form) prior, fading as the
        # match progresses so late frames are almost purely frames-driven.
        priorWeight = 0.30 * (remaining / N)
        home = priorWeight * homeWp + (1 - priorWeight) * framesWp
        return home, 100.0 - home

    def stateExtra(self, game) -> dict:
        idx = getattr(game, '_frameIndex', 0)
        N = self._frames(game)
        # Time remaining in the current 10-min frame (the mini-game clock).
        frameLen = self._regSeconds(game) / N if N else 0
        frameRem = self.secsToFrameEnd(game)
        if frameRem is None:   # overtime: past all frames (the UI shows the OT clock)
            frameRem = int(round(frameLen)) if frameLen else 0
        # Frames + points BOTH tied at the end of regulation -> the match goes to standard,
        # points-decided OVERTIME (checkEarlyEnd defers to OT; winnerSide breaks the still-
        # level frames on points), NOT a 7th frame. Flag it so the UI shows the OT clock
        # instead of a frozen "Frame N / 10:00" — in OT _elapsed caps at regulation, so the
        # frame clock would otherwise read a full frame on every play.
        overtime = game.currentQuarter >= 5
        # Frames-tie tiebreak: when the frames won are level, the match is decided by
        # TOTAL POINTS (winnerSide). Surface it so a 3-3 frames final doesn't look like a
        # silent tie — the UI can say "level on frames, decided by points". Live: shows the
        # current points edge; final: the deciding margin. None when frames aren't level or
        # points are also tied (→ OT).
        fh = getattr(game, '_framesWonHome', 0.0)
        fa = getattr(game, '_framesWonAway', 0.0)
        tiebreak = None
        if fh == fa and game.homeScore != game.awayScore:
            tiebreak = {
                'decidedByPoints': True,
                'homePoints': _cleanNum(game.homeScore),
                'awayPoints': _cleanNum(game.awayScore),
                'winner': 'home' if game.homeScore > game.awayScore else 'away',
            }
        return {'frames': {
            'tiebreak': tiebreak,
            'active': True,
            'overtime': overtime,
            'framesPerGame': N,
            'currentFrame': min(N, idx + 1),
            'frameClock': game.formatTime(frameRem),
            'framesWonHome': _cleanNum(getattr(game, '_framesWonHome', 0.0)),
            'framesWonAway': _cleanNum(getattr(game, '_framesWonAway', 0.0)),
            'frameHome': _cleanNum(framePoints(game)[0]),
            'frameAway': _cleanNum(framePoints(game)[1]),
            # Per-frame line: completed frames (points + winner); the current frame's
            # in-progress points are frameHome/frameAway, future frames render blank.
            'frameResults': [{'home': _cleanNum(r.get('home')), 'away': _cleanNum(r.get('away')),
                              'winner': r.get('winner')} for r in getattr(game, '_frameResults', [])],
        }}


class BustFormat(GameFormat):
    """Darts — land EXACTLY on the target X to win. A score that would push you OVER X is
    VOIDED (no points) and turns the ball over, so a greedy TD that overshoots wastes the
    drive; you can never exceed X. Reaching exactly X wins; if the clock expires first the
    higher score (both <= X) wins. Score values are forced to WHOLE NUMBERS so landing on
    X is always possible, and Sideline Goals is bundled on so the 1-pt hoops let you land
    precisely. The clock/quarter loop runs normally — only scoring + the win condition
    change. The decision tree inverts: near X, don't kick a busting FG or chase a busting
    TD — dink the exact remainder with a FG / hoop."""
    key = 'bust'
    clockWinProbability = False
    label = 'Darts'

    def bundledRules(self) -> dict:
        """⚠️ THE 1-POINT HOOP IS A PREREQUISITE, NOT A GARNISH, and this class only
        CLAIMED to bundle it — the flag lived in the commented-out rule-vote preset, so
        darts activated any other way ran without it.

        Without a 1-pointer the smallest score is a 3-point field goal, so a team sitting
        on X-1 or X-2 can never land on X at all: the win condition is unreachable from
        the two positions closest to winning. Measured over 40 games at X=18, hoops off
        against hoops on:

            landed exactly on X          8%  ->  78%
            team-scores stranded at X-1/X-2   38  ->  12
            ties                          3  ->   0

        i.e. without them darts is not a game about landing on a number, it is ordinary
        football with a ceiling, decided by the clock. The engine already special-cases
        this format for hoop range (`floosball_game` ~:4542), which is the same intent
        expressed in the one place it could not be forgotten.
        """
        return {'sidelineGoalsEnabled': True}

    def _target(self, game) -> int:
        return int(getattr(game.gameRules, 'targetScore', 18))

    def dartsLive(self, game) -> bool:
        """Are the darts rules in force right now? FALSE IN OVERTIME.

        ⚠️ OVERTIME REVERTS TO STANDARD FOOTBALL — next score wins once both teams have had
        a possession, and the sideline hoops are off (owner, 2026-08-24).

        ⚠️ BUSTING HAS TO GO WITH THE HOOPS; IT IS NOT A SEPARATE CHOICE. `bundledRules`
        above already spells out why: without a 1-point hoop the smallest score is a
        3-point field goal, so a team on X-1 or X-2 cannot land on X at all. In regulation
        that merely strands a drive. In an overtime ENTERED FROM A TIE it strands the whole
        PERIOD, because both teams sit on the same unreachable number — verified directly
        at X=24: tied at 23, NO score of any kind is legal (field goal, touchdown, either
        conversion and a safety all bust), and tied at 22 only a safety is.

        ⚠️ IT IS A TIE, NOT A HANG. `playGame`'s `MAX_OT_PERIODS` (5) backstop accepts a tie
        rather than looping, so the failure mode is five scoreless overtimes and a draw. Not
        an endless game — but not a game either, and NOT rare: measured over 1,000 games,
        18 reached overtime and **4 of those entered at 23-23 or 22-22**, i.e. 0.40% of all
        games, about 1.8 a season across a 448-game schedule. Tie scores cluster right up
        against the target, which is what makes this a real case rather than a freak one.

        So the target stops governing entirely: no bust, no hoops, no first-to-X walk-off.
        ⚠️ THE PRICE, ACCEPTED KNOWINGLY (owner, 2026-08-24, choosing this over two
        alternatives that preserve the target): an overtime final CAN exceed it — 21 plus a
        touchdown reads 27 at X=24, and about 1% of games finish above X. The rejected
        options were keeping bust always (inviolable target, ~1.8 scoreless-tie games a
        season) and dropping the target only once provably unreachable (over-target finals
        confined to 0.40%, at the cost of a rule that switches mid-period).
        """
        return not (getattr(game, 'isOvertime', False)
                    or getattr(game, 'currentQuarter', 1) >= 5)

    def scorePoints(self, game, points):
        return int(round(points))   # whole numbers only — a fractional score can't land on X

    def voidsScore(self, game, team, points) -> bool:
        if not self.dartsLive(game):
            return False            # overtime is standard football — nothing busts
        cur = game.homeScore if team is game.homeTeam else game.awayScore
        return (cur + points) > self._target(game)

    def bustNeed(self, game, team) -> int:
        cur = game.homeScore if team is game.homeTeam else game.awayScore
        return self._target(game) - cur

    def allowFieldGoal(self, game, fgPoints) -> bool:
        if not self.dartsLive(game):
            return True             # overtime: an ordinary kick, and it wins the game
        off = getattr(game, 'offensiveTeam', None)
        if off is None:
            return True
        return self.bustNeed(game, off) >= int(round(fgPoints))

    def stateExtra(self, game) -> dict:
        """The darts breakdown, for the live board AND for the persisted box score.

        ⚠️ THIS CLASS HAD NO stateExtra AT ALL, so it inherited the base `{}` and
        `_applyFormatStateToRow` wrote nothing — measured, `games.format_state` was NULL
        on all 192 darts games of the season. That column exists precisely so a finished
        game can still say how it was played, and it is NOT backfillable: the state is
        only ever computed live.

        ⚠️ WORSE THAN A MISSING BOX SCORE, because the client fell back to the LEAGUE'S
        CURRENT ruleset for the target. The rules are votable, so a finished darts game
        re-rendered against whatever is live now: vote the format away and the darts row
        vanishes from games that were played under it; vote the target from 24 to 18 and
        every historical game claims it was chasing 18. Emitting the game's own target is
        what lets a reader trust the number.

        `landed` is the one fact the scores cannot carry on their own — whether the game
        ENDED on the target or ran out of clock. Reconstructing it afterwards means
        comparing a final score against a target nobody recorded, which is the same
        problem one layer down.
        """
        tgt = self._target(game)
        home = _cleanNum(game.homeScore)
        away = _cleanNum(game.awayScore)
        landed = 'home' if home == tgt else 'away' if away == tgt else None
        return {'gameFormatInfo': {
            'format': 'bust',
            'targetScore': tgt,
            'homeToGo': max(0, tgt - game.homeScore),
            'awayToGo': max(0, tgt - game.awayScore),
            # None while the game is live and nobody has landed yet; on a final it is the
            # difference between winning the format and merely leading when time ran out.
            'landed': landed,
            # ⚠️ Darts rules are OFF in overtime — no busting, no hoops, next score wins —
            # so a game that reached OT was not decided by the target at all.
            'overtime': game.currentQuarter >= 5,
            # The 1-point hoops are the precision instrument the format is built around
            # (see bundledRules), and nothing else in the box score counts them.
            'homeHoops': int(getattr(game, 'homeSidelineGoals', 0) or 0),
            'awayHoops': int(getattr(game, 'awaySidelineGoals', 0) or 0),
        }}

    def checkEarlyEnd(self, game):
        # Reached exactly X → win (the standard higher-score winner picks that team).
        # ⚠️ DEFERS IN OVERTIME, and it has to. `isGameOver` consults this BEFORE the
        # overtime logic, so a first-to-X walk-off would end the period the instant a team
        # landed on the target — even with the opponent's guaranteed possession still
        # owed, which is exactly the rule overtime is supposed to follow. Standing down
        # here hands the decision to `checkOvertimeEnd`, where it belongs.
        if not self.dartsLive(game):
            return None
        X = self._target(game)
        if game.homeScore == X or game.awayScore == X:
            return True
        return None

    def adjustGameProgress(self, game, gameProgress: float) -> float:
        # Nearing X is "late game" (a lead near X reads decisive). Scores never exceed X.
        X = self._target(game)
        if X > 0:
            return max(gameProgress, min(1.0, max(game.homeScore, game.awayScore) / X))
        return gameProgress


_FORMATS = {f.key: f for f in (GameFormat(), TargetFormat(), PlayLimitFormat(),
                               ChessClockFormat(), InningsFormat(), FramesFormat(),
                               BustFormat())}


def getFormat(key: Optional[str]) -> GameFormat:
    """Resolve a `gameFormat` string to its (shared, stateless) strategy object.
    Unknown / None falls back to standard."""
    return _FORMATS.get(key or 'standard', _FORMATS['standard'])
