"""Light games: the physical engine plays whole games under the real play caller.

    .venv/bin/python light_game.py --games 40 [--out rows.json]

⚠️ WHY THIS EXISTS (owner, 2026-09-27: *"I just think its the best way to get real numbers instead
of just running from a static position every play, the data will be skewed"*). The run and pass
harnesses sample real NFL down, distance and field position and call the play with the game's own
logic, but they leave out everything a game carries that a table cannot: the clock, the score, the
coach, the gameplan, and the fact that third-and-long follows from the sim's OWN first two downs.
Here the real `Game` loop runs every snap -- downs, the clock, timeouts, the two-minute drill,
spikes, kneels, fourth-down calls, score-driven calling -- and only the RESOLUTION is the physical
engine, through the same seam (`play_resolver`) the legacy resolver sits behind.

What is NOT physical, and is left to the game's own models:
  - PUNTS put the receiving team on its own 20 (owner: *"if the play calls for a punt, just put the
    ball back at the 20 and start again"*). No punt, return or block is resolved.
  - FIELD GOALS, kickoffs, interception returns and fumble recoveries are the game's own.
  - The score is kept only because the play caller reads it.

⚠️ THE PERSONNEL IS THE STATIC HARNESS'S, DRAWN PER SNAP. Every snap builds its players exactly as
`realroster_check.buildPass` / `realrun_check.carry` do, from the real pools, so these numbers
compare directly with the static harness and differ only in the situation and the call. The teams
in the `Game` exist to call plays; they do not resolve them.

⚠️ CLOCK PRESERVATION IS THE GAME'S JUDGMENT, CARRIED ONTO THE FIELD. `Game._shouldTargetSideline`
(passed to the resolver as `play.targetSideline`) and `Game._isHurryUp` decide that the offense
wants the clock stopped; the field reads it as `clockOut` (a carrier gets out of bounds,
`field_state.clockOutAim`) and `sideline` (the passer reads the outside breaks first,
`initiative._progression`). The play's out-of-bounds and live-ball seconds go back to the game,
which stops or runs its clock on them.
"""
import argparse
import asyncio
import json
import random
import statistics as st
import sys

import playcall_nfl_check as PC            # the circular-import dance, stubbed team averages
import play_resolver as _seam
import initiative as I
import field_state as FS
import realroster_check as RC
import live_field as LF
import live_credit as LC
import live_powers as LP
import live_call as LCALL
import realrun_check as RN
import constants as C
from constants import RUN_CONCEPTS

FG = PC.FG
PT, PR, PassType = FG.PlayType, FG.PlayResult, FG.PassType
RC.VERBOSE = False

_CONCEPT_ON_FIELD = {'sweep': 'sweep', 'power': 'inside', 'draw': 'draw',
                     # the counter is not called on the field (owner, 2026-09-26), so it runs as a downhill
                     # run; a sneak is the quarterback's from the snap (`FS.QB_SNEAK`)
                     'counter': 'inside', 'sneak': 'sneak' if FS.QB_SNEAK else 'inside'}


def _hashY(rng):
    r = rng.random()
    if r < RC.HASH_SHARES[0][1]:
        return -FS.HASH_Y
    if r < RC.HASH_SHARES[0][1] + RC.HASH_SHARES[1][1]:
        return FS.HASH_Y
    return (2.0 * rng.random() - 1.0) * FS.HASH_Y


def _downResult(play):
    if play.yardage >= play.game.yardsToEndzone:
        return PR.Touchdown
    if play.yardage >= play.game.yardsToFirstDown:
        return PR.FirstDown
    return FG.downPlayResult(play.game.down + 1)


# ⚠️ THE SNAP IS PLAYED BY THE TWO TEAMS ON THE FIELD (2026-10-20, `docs/PHYSICAL_RESOLVER_AUDIT.md` A). Every snap was
# built from men drawn at random from the league, the rosters used only to credit the result; now the builders name the
# offense's and the defense's own players from their in-game attributes (`live_field.picker`). Off: the old draw.
LIVE_ROSTERS = __import__('os').environ.get('FLOOS_LIVE_ROSTERS', '1') not in ('0', 'False')
# ⚠️ AND THE PLAY IS CREDITED (audit B, C): the legacy resolver books every stat inside its own code, so a physical play
# booked touchdowns and kicks and nothing else (`live_credit`). Off: the old, uncredited play.
CREDIT_STATS = __import__('os').environ.get('FLOOS_CREDIT_STATS', '1') not in ('0', 'False')
# ⚠️ AND POWERS AND THE OUTCOME GLITCH ARE PLAYED ON THE FIELD (audit D, E): armed before the snap, spent after it for
# what fired (`live_powers`). Off: no power fires and no outcome glitch on a physical play.
POWERS_LIVE = __import__('os').environ.get('FLOOS_POWERS_LIVE', '1') not in ('0', 'False')


# ⚠️ THE GAME'S WEATHER REACHES THE FIELD (audit F): the five keys the legacy resolver applied inside its own code
# (`field_state.wx`). Off: a physical play with no weather.
WEATHER_LIVE = __import__('os').environ.get('FLOOS_WEATHER_LIVE', '1') not in ('0', 'False')
# ⚠️ AND THE DEFENSE'S GAME PLAN MAKES THE CALL (audit H): coverage, blitz and the run/pass guess (`live_call`).
# Off: the field's own call at the league's rates.
DEFENSE_CALL_LIVE = __import__('os').environ.get('FLOOS_DEFENSE_CALL_LIVE', '1') not in ('0', 'False')
WEATHER_KEYS = ('fumbleRate', 'sackRate', 'passAccuracy', 'visibility', 'footing')


def _weather(game):
    return {k: game.wx(k) for k in WEATHER_KEYS} if WEATHER_LIVE else None


class PhysicalResolver(_seam.PlayResolver):
    """Every scrimmage snap on the physical field; the play fields the game loop reads."""

    name = 'physical'

    def __init__(self, seed=7):
        self.rng = random.Random(seed)

    def _situation(self, play, sideline):
        g = play.game
        try:
            hurry = bool(g._isHurryUp())
        except Exception:
            hurry = False
        return {'down': g.down, 'ytg': min(g.yardsToFirstDown, g.yardsToEndzone),
                'toEndzone': float(g.yardsToEndzone), 'hashY': round(_hashY(self.rng), 2),
                'clockOut': bool(sideline or hurry), 'sideline': bool(sideline),
                'pressure': _pressure(g)}

    def passPlay(self, play, playKey):
        g = play.game
        sideline = bool(getattr(play, 'targetSideline', False))
        sit = self._situation(play, sideline)
        tier = (getattr(play, 'insights', {}) or {}).get('playCall') or 'short'
        if tier not in ('short', 'medium', 'long', 'deep'):
            tier = 'short'
        pool = [n for n in FG.PASS_POOLS_BY_TIER.get(tier, ()) if n in RC.CONCEPTS] or list(RC.CONCEPTS)
        name = playKey if playKey in RC.CONCEPTS else self.rng.choice(pool)
        if str(playKey or '').startswith('HailMary') and 'FourVerts' in RC.CONCEPTS:
            name, tier = 'FourVerts', 'deep'       # a heave: every receiver deep (the playbook's Hail Mary names no routes)
        keep = (RC.passSituation, RC.callPass, RC.PICK)
        RC.passSituation = lambda _rng: sit
        RC.callPass = lambda _s, _rng: (name, tier)
        RC.PICK = LF.picker(play.offense, play.defense) if LIVE_ROSTERS else None
        sch = LCALL.arm(play, sit, self.rng, 'pass') if DEFENSE_CALL_LIVE else None
        try:
            offense, defense, concept, depth, _r, _q = RC.buildPass(self.rng)
        finally:
            RC.passSituation, RC.callPass, RC.PICK = keep
            LCALL.disarm()
        call = LCALL.coverageCall(sch, self.rng) if DEFENSE_CALL_LIVE else None
        if call:
            defense['coverageType'] = call
        defense['front'] = RC.schemeFront(defense.get('front'), defensiveScheme(play.defense))
        powers, glitches = LP.arm(play, 'pass') if POWERS_LIVE else (None, None)
        r = I.resolve(offense, defense, concept, depth, rng=self.rng,
                      yardsToEndzone=sit['toEndzone'], hashY=sit['hashY'], powers=powers, glitches=glitches,
                      weather=_weather(g))

        off = play.offense.rosterDict
        play.playType = PT.Pass
        play.passer = off.get('qb')
        play.passType = getattr(PassType, tier, None)
        play.intendedPassTier = tier
        target = r.get('target')
        play.receiver = off.get(target) if target else None
        # the legacy target entry, which the clutch tag reads (`Game._evaluateClutchChoke`): the man, how open he was,
        # and the defender across from him (`initiative._COVER_BY_RECEIVER`, the defense's own roster behind him)
        cover = I._COVER_BY_RECEIVER.get(target) if target else None
        play.selectedTarget = ({'receiver': play.receiver, 'openness': r.get('openness'),
                                'actualOpenness': r.get('openness'),
                                'coveringDefender': LC.defender(play, cover) if cover else None}
                               if play.receiver is not None else None)
        # what the passer faced, for the coach's re-plan (`Play._tallyPassFacing`): a fifth rusher
        # the protection did not account for is a blitz, and a throw under pressure is pressure
        play.blitzKind = 'lb' if any(d.get('blocker', 0) is None for d in defense.get('rushers', ())) else None
        play.passerPressured = bool(r.get('pressured'))
        play.isPassCompletion = play.isInterception = play.isSack = False
        play.passIsDropped = play.isFumble = play.isFumbleLost = False
        play.isInBounds = True
        outcome = r['outcome']
        if outcome == 'complete':
            play.isPassCompletion = True
            gained = int(round((r.get('airYards') or 0.0) + (r.get('yac') or 0.0)))
            play.yardage = min(gained, g.yardsToEndzone)
            play.isInBounds = not r.get('outOfBounds')
            _handFumble(play, r.get('carry') or {}, sit)
        elif outcome == 'interception':
            play.isInterception = True
            play.yardage = int(round(r.get('airYards') or 0.0))
            _handTurnover(play, r, sit)
        elif outcome == 'sack':
            play.isSack = True
            play.yardage = min(-1, int(round(r.get('sackYards') or -6)))
            _handFumble(play, r.get('carry') or {}, sit)        # a strip-sack
        elif outcome == 'scramble':
            # the game's own scramble: a pass play that became a run by the passer
            play.playType = PT.Run
            play.runner = play.passer
            play.isScramble = True
            play.yardage = min(int(round(r.get('rushYards') or 0.0)), g.yardsToEndzone)
            play.isInBounds = not r.get('outOfBounds')
        else:
            play.yardage = 0                       # incomplete or thrown away
        play._physical = {'kind': 'pass', 'outcome': outcome, 'tier': tier, 'concept': name,
                          'air': r.get('airYards'), 'yac': r.get('yac'),
                          'oob': bool(r.get('outOfBounds')), 'seconds': r.get('seconds'),
                          'clockOut': sit['clockOut'], 'sideline': sideline,
                          'route': None,
                          'ret': ({k: r['turnoverReturn'][k] for k in ('yards', 'touchdown', 'touchback', 'outOfBounds')}
                                  if r.get('turnoverReturn') else None),
                          'fumble': _fumbleRow(r.get('carry') or {})}
        play._physicalSeconds = max(float(r.get('seconds') or 0.0), float(r.get('tackleSeconds') or 0.0))
        if play.isPassCompletion and not play.isFumbleLost:
            play.yardage = play._holdUpShortCap(play.yardage)    # darts: he pulls up short of a busting score
        play.playResult = _downResult(play)
        if CREDIT_STATS:
            LC.creditPass(play, r)
            LC.stampPressure(play)
            LC.narrate(play, r)
        if POWERS_LIVE:
            LP.settle(play, r)
        return r

    def runPlay(self, play):
        g = play.game
        sit = self._situation(play, False)
        concept = getattr(play, 'runConcept', None) or 'power'
        if concept not in RUN_CONCEPTS:
            concept = 'power'
        gaps = RUN_CONCEPTS[concept]['gaps']
        if concept == 'sneak' or not gaps:
            gaps = {'A-gap': 1.0}
        pick = self.rng.random() * sum(gaps.values())
        for gapType, w in gaps.items():
            pick -= w
            if pick <= 0:
                break
        side = 'left' if self.rng.random() < 0.5 else 'right'
        gap = f"{RN._GAP_ON_FIELD.get(gapType, 'B')}-{side}"
        fieldConcept = _CONCEPT_ON_FIELD.get(concept, 'inside')
        carrier = None
        if getattr(play, 'trickPlay', None) == 'reverse':
            # the play caller's reverse is an end-around on the field (`field_state.isEndAround`): the receiver on the
            # far side comes back across and takes it to this edge
            gap, fieldConcept = f'D-{side}', 'sweep'
            carrier = 'wr1' if side == 'right' else 'wr2'
        keep = (RN.runSituation, RN.callRun, RC.PICK)
        RN.runSituation = lambda _rng: sit
        RN.callRun = lambda _s, _rng: (gap, fieldConcept, concept)
        RC.PICK = LF.picker(play.offense, play.defense) if LIVE_ROSTERS else None
        if DEFENSE_CALL_LIVE:
            LCALL.arm(play, sit, self.rng, 'run')
        try:
            off, dfn = RN.carry(self.rng)
        finally:
            RN.runSituation, RN.callRun, RC.PICK = keep
            LCALL.disarm()
        dfn['front'] = RC.schemeFront(dfn.get('front'), defensiveScheme(play.defense))
        powers, glitches = LP.arm(play, 'run') if POWERS_LIVE else (None, None)
        r = I.resolveRun(off, dfn, gap=gap, concept=fieldConcept, rng=self.rng,
                         formation=self.rng.choice(FS.RUN_FORMATIONS),
                         yardsToEndzone=sit['toEndzone'], hashY=sit['hashY'], carrier=carrier,
                         powers=powers, glitches=glitches, weather=_weather(g))
        play.playType = PT.Run
        play.runner = play.offense.rosterDict.get(r.get('carrier') if r.get('carrier') in ('qb', 'wr1', 'wr2') else 'rb')
        if carrier:
            concept = 'endaround'
        play.isFumble = play.isFumbleLost = False
        play.yardage = min(int(round(r['yards'])), g.yardsToEndzone)
        play.isInBounds = not r.get('outOfBounds')
        _handFumble(play, r, sit)
        play._physical = {'kind': 'run', 'outcome': 'run', 'concept': concept, 'fumble': _fumbleRow(r),
                          'oob': bool(r.get('outOfBounds')), 'seconds': r.get('seconds'),
                          'clockOut': sit['clockOut'], 'sideline': False}
        play._physicalSeconds = float(r.get('seconds') or 0.0)
        if not play.isFumbleLost:
            play.yardage = play._holdUpShortCap(play.yardage)    # darts: he pulls up short of a busting score
        play.playResult = _downResult(play)
        if CREDIT_STATS:
            LC.creditRun(play, r)
            LC.stampPressure(play)
            LC.narrate(play, r)
        if POWERS_LIVE:
            LP.settle(play, r)
        return r


    def _clockPlay(self, play, kind):
        """A kneel or a spike on the field (`initiative.resolveKneel` / `resolveSpike`). The game has already
        set the play and run its clock (`Play.kneel` / `Play.spike`); the field says where the ball is spotted."""
        sit = self._situation(play, False)
        keep = RN.runSituation
        RN.runSituation = lambda _rng: sit
        try:
            off, dfn = RN.carry(self.rng)
        finally:
            RN.runSituation = keep
        if kind == 'kneel':
            r = I.resolveKneel(off, dfn, rng=self.rng)
            play.yardage = int(round(r['yards']))
        else:
            r = I.resolveSpike(off, dfn, rng=self.rng)
            play.yardage = 0
        play._physical = {'kind': kind, 'outcome': kind, 'seconds': r.get('seconds'), 'clockOut': False,
                          'sideline': False}
        return r

    def kneelPlay(self, play):
        return self._clockPlay(play, 'kneel')

    def spikePlay(self, play):
        return self._clockPlay(play, 'spike')


# ⚠️ WHO ON THE FIELD IS WHO ON THE ROSTER, for the defense. A player's defensive position comes from his offensive
# one (QB->S, RB->LB, WR->CB, TE->DE); the second safety and the down linemen are nameless and credit nobody.
_DEFENSE_SLOT_TO_ROSTER = {'s': 'qb', 'lb': 'rb', 'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te'}


def _handTurnover(play, r, sit):
    """A physical return goes back to the game as the spot the ball ended at, the returner and his yards
    (`initiative.runItBack`); the game's own random return (`_resolveDefensiveReturn`) is skipped for it."""
    ret = r.get('turnoverReturn')
    if not ret:
        return
    g = play.game
    los = FS.GOAL_LINE - float(sit['toEndzone'])
    dfn = getattr(play, 'defense', None)
    who = (dfn.rosterDict.get(_DEFENSE_SLOT_TO_ROSTER.get(ret['by'])) if dfn is not None else None)
    play.interceptedBy = who if play.isInterception else getattr(play, 'interceptedBy', None)
    play.returner = who
    play.returnYardage = int(round(ret['yards']))
    if ret['touchdown']:
        play.yardage = -int(g.yardsToSafety)
    else:
        play.yardage = int(round(ret['spotX'] - los))
    play._physicalReturn = True


def _fumbleRow(c):
    f = c.get('fumble') if c else None
    if not f:
        return None
    return {'lost': bool(c.get('possessionLost')), 'recovery': f.get('recovery'), 'td': bool(c.get('touchdown')),
            'returnYards': float(f.get('returnYards') or 0.0)}


def _handFumble(play, c, sit):
    """A fumble on the physical field goes back to the game as where the ball ended and who has it
    (`initiative._afterFumble`): kept, it is a gain or loss to the spot; lost, it is the game's own turnover branch,
    with the recoverer's run already made (the game's random return is skipped, as for an interception)."""
    f = c.get('fumble') if c else None
    if not f:
        return
    g = play.game
    los = FS.GOAL_LINE - float(sit['toEndzone'])
    dfn = getattr(play, 'defense', None)
    roster = lambda slot: dfn.rosterDict.get(_DEFENSE_SLOT_TO_ROSTER.get(slot)) if dfn is not None and slot else None
    lost = bool(c.get('possessionLost'))
    play.isFumble, play.isFumbleLost = True, lost
    play.forcedFumbleBy = roster(f.get('forcedBy'))
    if not lost:
        if c.get('touchdown'):
            play.yardage = int(g.yardsToEndzone)
            if play.playType is PT.Pass and getattr(play, "receiver", None) is None:
                # ⚠️ A SACK FUMBLE THE OFFENSE SCOOPS AND SCORES (2026-10-19, the remeasure: seed 8116 raised in the game's
                # touchdown branch, which credits a pass touchdown to the receiver): there was no catch, so it is the
                # recoverer's run -- the passer's when a lineman, who has no roster slot, picked it up.
                off = getattr(play, 'offense', None)
                who = off.rosterDict.get(f.get('recoveredBy')) if off is not None and f.get('recoveredBy') else None
                play.playType = PT.Run
                play.runner = who or play.passer
        elif c.get('safety'):
            play.yardage = -int(g.yardsToSafety)
        else:
            play.yardage = min(int(round(c['spotReal'] - los)), int(g.yardsToEndzone) - 1)
        return
    play.returner = roster(f.get('recoveredBy'))
    play.returnYardage = int(round(f.get('returnYards') or 0.0))
    play._physicalReturn = True
    if c.get('touchdown'):
        play.yardage = -int(g.yardsToSafety)
    elif c.get('touchback'):
        play.yardage = int(g.yardsToEndzone)
    else:
        play.yardage = int(round(c['spotReal'] - los))


# ⚠️ THE CLOCK BETWEEN PHYSICAL PLAYS (owner, 2026-10-19: *"yes go ahead with the refit"*). The live ball is the field's
# own snap-to-whistle (`calculatePlayDuration`, below); the time between plays is still the game's model, and its dead-ball
# charge (`constants.DEAD_BALL_ADMIN_SECONDS`, a stand-in for the NFL's penalty clock -- measured 4 s a running-clock snap)
# was set at 2 as a trade against the derived play durations it was fitted with. Physical runs end sooner than those
# (median 2.7 s against 4-6; the run model is settled, owner: *"the run game is in decent shape"*), so at 2 the light games
# played 142 scrimmage snaps and 54.2 points a game (NFL ~123, 45.2). At the measured 4: 134.4 snaps and 48.3 +- 1.3
# points over 120 games, one-score games 55%, every per-play rate unmoved (6 s: 127 snaps). Physical plays only: the live
# game keeps its own 2 until the physical engine is its resolver.
# ⚠️ 8 ON THE REAL LEAGUE (owner, 2026-10-20: *"Accept ~42"*). On the league's own teams (`tools/parity_check.py`) the
# physical resolver ran 133.5 snaps from scrimmage at 4 s (NFL ~126) and 44.9 points; at 8 s, 124.0 snaps and 43.0
# points (12 s: 114, 41.8). Scoring stays near the NFL's because the passing is NFL-like (7.0 yd an attempt; legacy's
# 4.96 is why the league plays at ~35 today) -- the owner keeps it and recalibrates the economy rather than worse passing.
PHYSICAL_DEAD_BALL_SECONDS = int(__import__('os').environ.get('FLOOS_PHYSICAL_DEAD_BALL_SECS', '8'))


def _install(seed=7):
    _seam.register(PhysicalResolver(seed))
    _seam.use('physical')
    FG.DEAD_BALL_ADMIN_SECONDS = PHYSICAL_DEAD_BALL_SECONDS
    C.PUNT_BLOCK_ENABLED = False
    # the physical return has already run it back; the game's random return would run it back twice
    real = FG.Game._resolveDefensiveReturn
    if not getattr(real, '_physicalAware', False):
        def _resolveDefensiveReturn(self):
            if getattr(self.play, '_physicalReturn', False):
                return
            return real(self)
        _resolveDefensiveReturn._physicalAware = True
        FG.Game._resolveDefensiveReturn = _resolveDefensiveReturn

    origDuration = FG.Game.calculatePlayDuration

    def duration(self, playType, isInBounds=True):
        secs = getattr(self.play, '_physicalSeconds', None)
        if secs is not None and playType in (PT.Run, PT.Pass):
            return max(1, int(round(secs)))
        return origDuration(self, playType, isInBounds)
    FG.Game.calculatePlayDuration = duration

    if KICKS_PHYSICAL:
        _installKicks()
    else:
        # a punt puts the receiving team on its own 20: no kick, no return
        FG.Game.resolvePunt = lambda self, kicker, yte: (max(0, int(yte) - 20), 'standard', 'landed')
        FG.Game._resolvePuntReturn = lambda self, landing, puntType, team: {
            'action': 'fairCatch', 'returner': None, 'returnYards': 0, 'muffRecoveredBy': None}


# ── the kicks, on the physical field (2026-10-02) ─────────────────────────────────────────────────────────────────────
# ⚠️ THE GAME DECIDES WHEN TO KICK, THE FIELD DECIDES WHAT HAPPENS -- the same seam every snap goes through. Field goals
# (`Play.fieldGoalTry`), extra points (`Play.extraPointTry`), punts (`Game.resolvePunt` / `_resolvePuntReturn`) and
# kickoffs (at the game's own onside decision, `Game._shouldOnsideKick`, which the kickoff branch asks first) are
# resolved by `fieldgoal`, `punt` and `kickoff`. The personnel is drawn per kick from the real pools, as every snap's is.
# ⚠️ AND THE GAME HAS A WIND (`_gameWind`): one per game, fixed to the stadium, a day's draw at the field goal's measured
# strength (`fieldgoal.FG_WIND_SD`). Teams change ends every quarter, so the same wind is at a kicker's back in the first
# and third quarters and in his face in the second and fourth. This is the seam the weather engine will feed: a covered
# venue's calm, a venue's own wind. Punts fly without drag, so wind cannot touch them yet.
KICKS_PHYSICAL = True
_KICK_ROWS = []                  # one row a kick, for the report (`report`, 'kick:*' kinds)


def _logKick(game, kind, o, **extra):
    _KICK_ROWS.append(dict(game=getattr(game, 'id', None), kind='kick:' + kind, outcome=o.get('outcome'),
                           points=o.get('points'), possession=o.get('possession'), start=o.get('startYardLine'),
                           ret=o.get('returnYards'), td=bool(o.get('touchdown')), net=o.get('net'),
                           distance=o.get('distance'), seconds=o.get('seconds'), **extra))


def _kickRng(game):
    """The resolver's own stream, so a light game's kicks replay with its snaps."""
    return getattr(_seam.active(), 'rng', None) or random.Random(getattr(game, 'id', 0))


def _gameWind(game, rng):
    """This game's wind, (x, y) yd/s in the stadium's frame: drawn once, kept all game."""
    w = getattr(game, '_kickWind', None)
    if w is None:
        import fieldgoal as FGK
        w = (rng.gauss(0.0, FGK.FG_WIND_SD), rng.gauss(0.0, FGK.FG_WIND_SD))
        game._kickWind = w
    return w


def _windFor(game, team, rng):
    """The game's wind in `team`'s attacking frame: the home team attacks the stadium's +x in the first and third
    quarters (and overtime), the other way in the second and fourth."""
    wx, wy = _gameWind(game, rng)
    home = team is game.homeTeam
    sx = 1.0 if home == (game.currentQuarter in (1, 3) or game.currentQuarter >= 5) else -1.0
    return (sx * wx, sx * wy)


def _pressure(g) -> float:
    """The game's pressure on this snap, 0-1 (`Game.calculateGamePressure`: quarter, clock, score)."""
    try:
        return max(0.0, min(1.0, float(g.calculateGamePressure()) / 100.0))
    except Exception:
        return 0.0


def _kickTeams(rng, kickingTeam=None, receivingTeam=None):
    """The two units on a kick: the teams' own (`live_field.teamUnit`, audit K) -- before, league men drawn at random,
    the kicker's own leg and accuracy never reaching his kick -- or the harness's draws with no teams given."""
    import punt as PUK
    if LIVE_ROSTERS and kickingTeam is not None and receivingTeam is not None:
        return LF.teamUnit(kickingTeam), LF.teamUnit(receivingTeam)
    return PUK.harnessTeam(rng, RC.P), PUK.harnessTeam(rng, RC.P)


# ── fakes, at the game's own call (2026-10-02) ───────────────────────────────────────────────────────────────────────
# ⚠️ THE GAME DECIDES TO KICK; THE KICKING TEAM MAY DECIDE NOT TO. When the play caller sends the punt or field goal unit
# out on the final down, the coach may fake it, by the field's own rules (`punt.chooseFake`: short yardage, his own 30
# to their 35; `fieldgoal.chooseFake`: 4th and 4 or less) and his boldness, which is his `aggressiveness`. A fake is
# then played on the field (`punt.resolveFake` / `fieldgoal.resolveFake`) and handed back to the game as the run or
# pass it became, so the game's own run and pass handling scores it: the first down, the turnover on downs, the
# touchdown, the interception, the fumble.
FAKES_IN_GAMES = True


def defensiveScheme(team) -> str:
    """The team's base defensive front, '43' or '34' (`FS.SCHEME_FRONTS`) -- its identity, which belongs to its COACH
    (owner, 2026-10-05: *"the scheme belongs to the coach"*; `floosball_coach.coachScheme`). A team that changes coach
    changes scheme. A team with no coach (a test fixture) gets a stable one from its name."""
    coach = getattr(team, 'coach', None)
    if coach is not None:
        import floosball_coach
        return floosball_coach.coachScheme(coach)
    import zlib
    return '34' if zlib.crc32(str(getattr(team, 'name', '')).encode()) % 2 else '43'


def _fakeBoldness(team):
    coach = getattr(team, 'coach', None)
    return max(0.0, min(1.0, (float(getattr(coach, 'aggressiveness', 80.0)) - 60.0) / 40.0))


def _applyFake(play, o, los, roles, fakeOf):
    """A fake's result as the game's run or pass. `roles` maps the field's slots to roster slots."""
    g = play.game
    off, dfn = play.offense.rosterDict, getattr(play, 'defense', None)
    who = lambda fieldSlot, team: team.rosterDict.get(roles.get(fieldSlot)) if team is not None and fieldSlot else None
    yte = int(g.yardsToEndzone)
    sit = {'toEndzone': float(yte)}
    play.isFumble = play.isFumbleLost = False
    play.isPassCompletion = play.isInterception = play.isSack = play.passIsDropped = False
    play.isInBounds = True
    play.isFake, play.fakeOf, play.fakeKind = True, fakeOf, o.get('fake')
    gain = float(o.get('gain') or 0.0)
    if o.get('target') is not None:
        play.playType = PT.Pass
        play.passer = off.get('k') if fakeOf == 'punt' else off.get('qb')
        play.receiver = who(o['target'], play.offense)
        play.selectedTarget = {"receiver": play.receiver} if play.receiver is not None else None   # the legacy target entry
        if o.get('intercepted'):
            play.isInterception = True
            play.interceptedBy = who(o['intercepted'], dfn)
            play.returner = play.interceptedBy
            play._physicalReturn = True
            spot = o.get('spotReal')
            play.yardage = (-int(g.yardsToSafety) if o.get('touchdown')
                            else int(round(float(spot) - los)) if spot is not None else 0)
        elif o.get('caught'):
            play.isPassCompletion = True
            play.yardage = yte if o.get('touchdown') and not o.get('possessionLost') else min(int(round(gain)), yte)
            _handFumble(play, o, dict(sit))
        else:
            play.yardage = 0
    else:
        play.playType = PT.Run
        play.runner = who(o.get('carrier'), play.offense)
        play.yardage = yte if o.get('touchdown') and not o.get('possessionLost') else min(int(round(gain)), yte)
        _handFumble(play, o, dict(sit))
    play.playResult = _downResult(play)


def _maybeFake(g):
    """After the play caller: a punt or field goal on the final down the kicking team may fake."""
    play = g.play
    if play is None or play.playType not in (PT.Punt, PT.FieldGoal) or g.down != g.gameRules.downsPerSeries:
        return
    import fieldgoal as FGK
    import punt as PUK
    rng = _kickRng(g)
    kicking, receiving = _kickTeams(rng, g.offensiveTeam, g.defensiveTeam)
    kicking['boldness'] = _fakeBoldness(g.offensiveTeam)
    yte = float(g.yardsToEndzone)
    ytg = min(g.yardsToFirstDown, g.yardsToEndzone)
    los = FS.GOAL_LINE - yte
    if play.playType is PT.Punt:
        kind = PUK.chooseFake(kicking, los, ytg, rng)
        if kind is None:
            return
        receiving['call'] = PUK.returnCall(rng)
        o = PUK.resolveFake(kicking, receiving, rng, kind, los=los, ytg=ytg, hashY=_hashY(rng))
        fakeOf = 'punt'
    else:
        kind = FGK.chooseFake(kicking, ytg, rng)
        if kind is None:
            return
        o = FGK.resolveFake(kicking, receiving, rng, kind, los=los, ytg=ytg, hashY=_hashY(rng))
        fakeOf = 'fg'
    _logKick(g, 'fake', o, fakeOf=fakeOf, fakeKind=kind, ytg=ytg)
    _applyFake(play, o, los, o.get('roles') or {}, fakeOf)


def _installKicks():
    import fieldgoal as FGK
    import punt as PUK
    import kickoff as KOK

    if FAKES_IN_GAMES and not getattr(FG.Game.playCaller, '_fakeAware', False):
        caller = FG.Game.playCaller

        def playCaller(self):
            r = caller(self)
            _maybeFake(self)
            return r
        playCaller._fakeAware = True
        FG.Game.playCaller = playCaller
        prepend = FG.Game._prependPreSnapBeat

        def prependPreSnapBeat(self, text):
            text = prepend(self, text)
            p = self.play
            if text and getattr(p, 'isFake', False):
                return ('Fake punt! ' if p.fakeOf == 'punt' else 'Fake field goal! ') + text
            return text
        FG.Game._prependPreSnapBeat = prependPreSnapBeat

    def fieldGoalTry(self):
        g = self.game
        rng = _kickRng(g)
        self.kicker = self.offense.rosterDict['k']
        dist = self.yardsToEndzone + 17
        self.fgDistance = dist
        kicking, defending = _kickTeams(rng, self.offense, self.defense)
        kicking['wind'] = _windFor(g, self.offense, rng)
        kicking['pressure'] = _pressure(g)
        if WEATHER_LIVE:
            kicking['accuracyMult'] = g.wx('fgAccuracy')
        los = FS.GOAL_LINE - float(self.yardsToEndzone)
        hy = _hashY(rng)
        o = FGK.resolveFieldGoal(kicking, defending, rng, los=los, hashY=hy)
        self.awakenedFire = None
        if (POWERS_LIVE and o['points'] <= 0 and not o['outcome'].startswith('blocked') and self.kicker is not None
                and g._awakenedReadyFor(self.kicker, 'kick')):
            # ⚠️ HIS POWER, ON A KICK THAT WOULD MISS (the legacy rule: never spent on one already good, never on a
            # block): he strikes it again, true and long (`fieldgoal.FG_POWER_SPEED`), and the film is that kick
            o2 = FGK.resolveFieldGoal({**kicking, 'perfect': True}, defending, rng, los=los, hashY=hy)
            if o2['points'] > 0:
                o = o2
                self.awakenedFire = g._awakenedTryFire('kick', self.kicker)
        self.isFgBlocked = o['outcome'].startswith('blocked')
        self.isFgGood = o['points'] > 0
        self._physicalKick = o
        if self.kicker is not None:
            self.kicker.addFgAttempt(g.isRegularSeasonGame)
            if self.isFgGood:
                self.kicker.addFg(dist, g.isRegularSeasonGame)
                kd = self.kicker.gameStatsDict.get('kicking', {})
                if dist > kd.get('longest', 0):
                    kd['longest'] = dist              # the kicker's longest (`live_credit`: the legacy kick wrote it)
            else:
                self.kicker.addMissedFg(dist, g.isRegularSeasonGame)
        self.insights['fg'] = {'distance': dist, 'isGood': self.isFgGood, 'verdict': o.get('verdict'),
                               'physical': True}
        _logKick(g, 'fg', o)
    FG.Play.fieldGoalTry = fieldGoalTry

    def extraPointTry(self, offense):
        g = self.game
        rng = _kickRng(g)
        self.kicker = offense.rosterDict['k']
        kicking, defending = _kickTeams(rng, offense, g.defensiveTeam if g.offensiveTeam is offense else g.offensiveTeam)
        kicking['wind'] = _windFor(g, offense, rng)
        kicking['pressure'] = _pressure(g)
        if WEATHER_LIVE:
            kicking['accuracyMult'] = g.wx('fgAccuracy')
        o = FGK.resolveFieldGoal(kicking, defending, rng, los=FS.GOAL_LINE - FGK.XP_LINE_TO_GOAL, hashY=0.0, kind='xp')
        self.isXpGood = o['points'] > 0
        self._physicalKick = o
        if self.kicker is not None:
            (self.kicker.addExtraPoint if self.isXpGood else self.kicker.addMissedExtraPoint)()
        if o.get('defensePoints'):
            other = g.defensiveTeam if g.offensiveTeam is offense else g.offensiveTeam
            g._addScore(other, o['defensePoints'])
        _logKick(g, 'xp', o)
    FG.Play.extraPointTry = extraPointTry

    def resolvePunt(self, kicker, yte):
        rng = _kickRng(self)
        kicking, receiving = _kickTeams(rng, self.offensiveTeam, self.defensiveTeam)
        kicking['ytg'] = self.yardsToFirstDown
        if WEATHER_LIVE:
            kicking['distanceMult'] = self.wx('puntDistance')
        los = FS.GOAL_LINE - float(yte)
        o = PUK.resolvePunt(kicking, receiving, rng, los=los, hashY=_hashY(rng), fake=None)
        self._physicalPunt = o
        _logKick(self, 'punt', o, landing=o.get('landingReal'))
        # the next snap, from the receiving team's own goal
        final = FS.GOAL_LINE - float(o['spotReal']) if o.get('spotReal') is not None else 100.0 - float(yte)
        if o.get('outcome') == 'touchback':
            return int(round(yte)), 'standard', 'touchback'
        ret = float(o.get('returnYards') or 0.0) if (o.get('outcome') or '').startswith('return') else 0.0
        landing = final - ret
        self._physicalPuntLanding = landing
        return int(round(yte - landing)), o.get('puntType') or 'standard', 'landed'
    FG.Game.resolvePunt = resolvePunt

    def resolvePuntReturn(self, landing, puntType, team):
        o = getattr(self, '_physicalPunt', None) or {}
        out = o.get('outcome') or ''
        returner = team.rosterDict.get(o.get('returner')) if o.get('returner') else None
        if out.startswith('return'):
            return {'action': 'touchdown' if o.get('touchdown') else 'return', 'returner': returner,
                    'returnYards': int(round(o.get('returnYards') or 0.0)), 'muffRecoveredBy': None}
        if out.startswith('muffed'):
            return {'action': 'muff', 'returner': returner, 'returnYards': 0,
                    'muffRecoveredBy': 'kicking' if o.get('possessionLost') else 'receiving'}
        return {'action': 'fairCatch', 'returner': returner if out == 'fair catch' else None, 'returnYards': 0,
                'muffRecoveredBy': None}
    FG.Game._resolvePuntReturn = resolvePuntReturn

    original = FG.Game._shouldOnsideKick

    def kickoffOnField(self, kickingTeam, receivingTeam, onside=False, safety=False, again=0):
        """One kickoff on the field, and where it leaves the ball. A return for a score is followed by its try and
        then, as in the game, by the scorer kicking off: the field again (`again` guards the loop)."""
        rng = _kickRng(self)
        kicking, receiving = _kickTeams(rng, kickingTeam, receivingTeam)
        kw = _windFor(self, kickingTeam, rng)
        kicking['wind'] = (-kw[0], -kw[1])           # the kickoff is played in the return team's frame
        score = lambda t: self.homeScore if t is self.homeTeam else self.awayScore
        kind = 'onside' if onside else KOK.kickoffChoice(self.currentQuarter, self.gameClockSeconds,
                                                          score(kickingTeam) - score(receivingTeam), rng,
                                                          boldness=None if safety else _fakeBoldness(kickingTeam))
        o = KOK.resolveKickoff(kicking, receiving, rng, kind=kind, safety=safety)
        self._physicalKickoff = o
        _logKick(self, 'safety' if safety else 'ko' if kind == 'deep' else kind, o)
        secs = int(round(o.get('seconds') or 0.0))
        if secs:
            self.consumeGameTime(min(secs, self.gameClockSeconds))
        length = self.gameRules.fieldLength
        if o.get('touchdown'):
            # a return for a score: the points and the try, then the scorer kicks off
            scorer = kickingTeam if o.get('possessionLost') else receivingTeam
            other = receivingTeam if scorer is kickingTeam else kickingTeam
            self._addScore(scorer, self.gameRules.touchdownPoints)
            self._attemptConversion(scorer, other, trackPtsAllowed=False)
            self.offensiveTeam, self.defensiveTeam = other, scorer
            if again < 3 and self.gameClockSeconds > 0:
                return kickoffOnField(self, scorer, other, onside=original(self), again=again + 1)
            self.yardsToEndzone = length - int(KOK.KICKOFF_TOUCHBACK)
        else:
            if o.get('possession') == 'kicking':
                self.offensiveTeam, self.defensiveTeam = kickingTeam, receivingTeam
            else:
                self.offensiveTeam, self.defensiveTeam = receivingTeam, kickingTeam
            self.yardsToEndzone = max(1, length - int(round(o['startYardLine'])))
        self.yardsToSafety = length - self.yardsToEndzone
        self.down = 1
        self.yardsToFirstDown = self._freshSeriesDistance()

    def shouldOnsideKick(self):
        """The kickoff, on the field. The receiving team already has the ball at its own 20 (`turnover`); this puts it
        where the kickoff left it, with whoever has it, and returns False so the game's own onside roll is not made.
        ⚠️ AFTER A SAFETY IT IS A FREE KICK FROM THE KICKING TEAM'S 20 (`KOK.SAFETY_KICK_FROM`), punted or off the tee,
        and never onside here: the game sends a safety to the same kickoff branch as any score, and the play still on
        the game is the safety."""
        safety = bool(getattr(getattr(self, 'play', None), 'isSafety', False))
        onside = False if safety else original(self)
        kickoffOnField(self, self.defensiveTeam, self.offensiveTeam, onside=onside, safety=safety)
        return False
    FG.Game._shouldOnsideKick = shouldOnsideKick


def play(games, seed=20260927):
    """Play `games` light games; return one row per snap with the pre-snap state and what happened."""
    _install(seed)
    rng = random.Random(seed)
    random.seed(seed)
    PC.np.random.seed(seed)
    teams = []
    for t in range(32):
        team = PC._makeTeam(f'T{t}', f'T{t:02d}', 10000 + t * 100,
                            phys=rng.randint(74, 92), ment=rng.randint(74, 92),
                            defRun=rng.randint(70, 88), defPass=rng.randint(70, 88))
        team.id = t
        PC.np.random.seed(900 + t)
        team.coach.generateAttributes()
        teams.append(team)

    rows, current = [], {'game': None}
    _KICK_ROWS.clear()
    original = FG.Game.playCaller

    def hooked(game):
        off = game.offensiveTeam
        isHome = off is game.homeTeam
        pre = dict(game=current['game'], down=game.down, ytg=game.yardsToFirstDown,
                   yte=game.yardsToEndzone, qtr=game.currentQuarter, qsecs=game.gameClockSeconds,
                   scoreDiff=((game.homeScore - game.awayScore) * (1 if isHome else -1)))
        game.play._physical = None
        original(game)
        p = game.play
        pt = getattr(p, 'playType', None)
        phys = getattr(p, '_physical', None) or {}
        kind = phys.get('kind') or ('fg' if pt is PT.FieldGoal else 'punt' if pt is PT.Punt else
                                    'kneel' if pt is PT.Kneel else 'spike' if pt is PT.Spike else
                                    'other')
        pre.update(kind=kind, outcome=phys.get('outcome'), yards=getattr(p, 'yardage', 0) or 0,
                   air=phys.get('air'), yac=phys.get('yac'), oob=phys.get('oob'),
                   seconds=phys.get('seconds'), clockOut=phys.get('clockOut'),
                   sideline=phys.get('sideline'), tier=phys.get('tier'),
                   concept=phys.get('concept'), result=str(getattr(p, 'playResult', '')),
                   ret=phys.get('ret'), fumble=phys.get('fumble'),
                   # what the game clock was charged for the live ball (`calculatePlayDuration`): the whistle -- for a
                   # catch the tackle after it, where `seconds` is the catch
                   drained=getattr(p, '_physicalSeconds', None))
        rows.append(pre)

    FG.Game.playCaller = hooked
    try:
        for gi in range(games):
            home, away = rng.sample(teams, 2)
            game = FG.Game(home, away, gameRules=PC.GameRules(),
                           timingManager=PC.TimingManager(PC.TimingMode.FAST))
            game.id = gi
            current['game'] = gi
            asyncio.run(asyncio.wait_for(game.playGame(), timeout=600))
            print(f'  game {gi + 1}/{games}: {game.homeScore}-{game.awayScore}', file=sys.stderr)
    finally:
        FG.Game.playCaller = original
    rows.extend(_KICK_ROWS)
    return rows


def report(rows, games):
    runs = [r for r in rows if r['kind'] == 'run']
    passes = [r for r in rows if r['kind'] == 'pass']
    att = [r for r in passes if r['outcome'] in ('complete', 'incomplete', 'interception', 'throwaway')]
    comp = [r for r in att if r['outcome'] == 'complete']
    ys = sorted(r['yards'] for r in runs)
    n = len(ys)
    pct = lambda k, tot: 100.0 * k / tot if tot else 0.0
    print(f"\n{games} light games, {len(rows)} snaps ({len(rows) / games:.0f} a game): "
          f"{len(runs)} runs, {len(passes)} dropbacks, "
          f"{sum(r['kind'] == 'punt' for r in rows)} punts, {sum(r['kind'] == 'fg' for r in rows)} FGs")
    print("  RUNS                     sim     NFL")
    for lbl, v, real in (('yards per carry', st.mean(ys), 4.26), ('median', ys[n // 2], 3.0),
                         ('90th percentile', ys[9 * n // 10], 10.0),
                         ('stuffed (<=0)', pct(sum(y <= 0 for y in ys), n), 18.0),
                         ('20+ yards', pct(sum(y >= 20 for y in ys), n), 2.5),
                         ('out of bounds', pct(sum(bool(r['oob']) for r in runs), n), 7.9)):
        print(f"  {lbl:<22}{v:7.2f}{real:8.1f}")
    print("  PASSES")
    ya = sum(r['yards'] for r in comp) / len(att) if att else 0
    for lbl, v, real in (('sack %', pct(sum(r['outcome'] == 'sack' for r in passes), len(passes)), 7.0),
                         ('scramble %', pct(sum(r['outcome'] == 'scramble' for r in passes), len(passes)), None),
                         ('completion %', pct(len(comp), len(att)), 65.0),
                         ('INT % of att', pct(sum(r['outcome'] == 'interception' for r in att), len(att)), 2.3),
                         ('yards / attempt', ya, 7.1),
                         ('yards / catch', st.mean(r['yards'] for r in comp) if comp else 0, 11.2),
                         ('yards after catch', st.mean(r['yac'] for r in comp if r['yac'] is not None) if comp else 0, 4.7),
                         ('catches out of bounds', pct(sum(bool(r['oob']) for r in comp), len(comp)), 20.1)):
        print(f"  {lbl:<22}{v:7.2f}{'' if real is None else f'{real:8.1f}'}")
    sc = [r for r in passes if r['outcome'] == 'scramble']
    if sc:
        sy = sorted(r['yards'] for r in sc)
        print(f"  SCRAMBLES {len(sc)}: {st.mean(sy):.2f} yds (median {sy[len(sy) // 2]}), "
              f"10+ {pct(sum(y >= 10 for y in sy), len(sy)):.1f}%, out of bounds "
              f"{pct(sum(bool(r['oob']) for r in sc), len(sc)):.1f}%   NFL 7.9 (6), 29%, 35%")
    rets = [r['ret'] for r in passes if r.get('ret')]
    if rets:
        ry = sorted(x['yards'] for x in rets)
        print(f"  INT RETURNS {len(rets)}: {st.mean(ry):.1f} yds (median {ry[len(ry) // 2]:.1f}), "
              f"TD {pct(sum(x['touchdown'] for x in rets), len(rets)):.1f}%, 20+ {pct(sum(y >= 20 for y in ry), len(ry)):.0f}%, "
              f"out of bounds {pct(sum(x['outOfBounds'] for x in rets), len(rets)):.0f}%   NFL 12.6 (5.3), 10.7%, 28%, 16%")
    # ⚠️ BY PLAY TYPE, EACH OVER ITS OWN PLAYS (2026-10-19, the fumbles). This read every fumble -- sack fumbles included --
    # over runs and catches alone, against a quoted 60-65% lost, and showed 2.3% of touches, 46% lost: like for like the
    # league was on the NFL's (0.90% against 1.00%, 50% lost against 53%). NFL 2021-23 regular season, nflverse play-by-play.
    cats = (('designed runs', runs, 0.78, 58), ('scrambles', [r for r in passes if r['outcome'] == 'scramble'], 1.37, 48),
            ('completions', comp, 1.21, 51), ('sacks', [r for r in passes if r['outcome'] == 'sack'], 12.96, 52),
            ('runs + catches', runs + comp, 1.00, 53))
    print("  FUMBLES                  plays  fumbled  lost of them  returned TD   NFL fumbled / lost")
    for lbl, g, nflF, nflL in cats:
        f = [r for r in g if r.get('fumble')]
        lostN = sum(bool(r['fumble'].get('lost')) for r in f)
        print(f"  {lbl:<22}{len(g):7d}  {pct(len(f), len(g)):6.2f}%  {pct(lostN, len(f)):8.0f}%  "
              f"{sum(bool(r['fumble'].get('td')) for r in f):9d}     {nflF:5.2f}% / {nflL}%")
    # by down
    print("  BY DOWN          plays  pass%   ypc  comp%   Y/A")
    for d in (1, 2, 3, 4):
        rr = [r for r in runs if r['down'] == d]
        pp = [r for r in passes if r['down'] == d]
        aa = [r for r in pp if r['outcome'] in ('complete', 'incomplete', 'interception', 'throwaway')]
        cc = [r for r in aa if r['outcome'] == 'complete']
        if not rr and not pp:
            continue
        print(f"  down {d}          {len(rr) + len(pp):5d}  {pct(len(pp), len(rr) + len(pp)):5.1f}"
              f"  {st.mean(r['yards'] for r in rr) if rr else 0:5.2f}  {pct(len(cc), len(aa)):5.1f}"
              f"  {sum(r['yards'] for r in cc) / len(aa) if aa else 0:5.2f}")
    # clock mode
    co = [r for r in runs + passes if r['clockOut']]
    coc = [r for r in co if r['kind'] == 'pass' and r['outcome'] == 'complete']
    cor = [r for r in co if r['kind'] == 'run' or r['outcome'] == 'scramble']
    print(f"  CLOCK MODE: {len(co)} snaps ({pct(len(co), len(runs) + len(passes)):.1f}%), "
          f"sideline calls {sum(bool(r['sideline']) for r in co)}; catches out of bounds "
          f"{pct(sum(bool(r['oob']) for r in coc), len(coc)):.0f}% of {len(coc)}, carries out "
          f"{pct(sum(bool(r['oob']) for r in cor), len(cor)):.0f}% of {len(cor)}")
    kicks = lambda k: [r for r in rows if r['kind'] == 'kick:' + k]
    fgs, xps, punts, kos, ons = kicks('fg'), kicks('xp'), kicks('punt'), kicks('ko'), kicks('onside')
    others = {k: kicks(k) for k in ('pooch', 'squib', 'safety')}
    fakes = kicks('fake')
    if fgs or xps or punts or kos:
        print("  KICKS (physical)")
    if fgs:
        print(f"  field goals {len(fgs)}: good {pct(sum((r['points'] or 0) > 0 for r in fgs), len(fgs)):.1f}%, "
              f"blocked {pct(sum((r['outcome'] or '').startswith('blocked') for r in fgs), len(fgs)):.1f}%, "
              f"distance p50 {sorted(r['distance'] or 0 for r in fgs)[len(fgs) // 2]:.0f}   NFL 2018-20 ~84% good")
    if xps:
        print(f"  extra points {len(xps)}: good {pct(sum((r['points'] or 0) > 0 for r in xps), len(xps)):.1f}%   NFL 93.6")
    if punts:
        nets = [r['net'] for r in punts if r.get('net') is not None]
        print(f"  punts {len(punts)}: net {st.mean(nets) if nets else 0:.1f}, blocked "
              f"{pct(sum((r['outcome'] or '').startswith('blocked') for r in punts), len(punts)):.1f}%, returned "
              f"{pct(sum((r['outcome'] or '').startswith('return') for r in punts), len(punts)):.0f}%   NFL net 42")
    if kos:
        tb = pct(sum(r['outcome'] == 'touchback' for r in kos), len(kos))
        rr = [r['ret'] for r in kos if (r['outcome'] or '').startswith('return') and r.get('ret') is not None]
        st_ = [r['start'] for r in kos if r.get('possession') == 'receiving' and r.get('start') is not None]
        print(f"  kickoffs {len(kos)}: touchback {tb:.0f}%, returns {len(rr)} (p50 "
              f"{sorted(rr)[len(rr) // 2] if rr else 0:.1f} yds, TD {sum(r['td'] for r in kos)}), drive starts at the "
              f"{st.mean(st_) if st_ else 0:.1f}   NFL touchback 61%, return p50 21, start ~25")
    for k, rs in others.items():
        if rs:
            st_ = [r['start'] for r in rs if r.get('possession') == 'receiving' and r.get('start') is not None]
            print(f"  {k} kicks {len(rs)}: receiving team starts at the {st.mean(st_) if st_ else 0:.1f}, kicking team "
                  f"keeps {sum(r.get('possession') == 'kicking' for r in rs)}, return TD {sum(r['td'] for r in rs)}")
    if fakes:
        for of in ('punt', 'fg'):
            fs = [r for r in fakes if r.get('fakeOf') == of]
            if fs:
                print(f"  fake {of}s {len(fs)}: " + ', '.join(sorted(f"{r['fakeKind']} {(r['outcome'] or '').split(', ')[-1]}"
                                                                   for r in fs)))
    if ons:
        print(f"  onside kicks {len(ons)}: kicking team recovers "
              f"{pct(sum(r.get('possession') == 'kicking' for r in ons), len(ons)):.0f}%   NFL 8-14%")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=20)
    ap.add_argument('--out')
    ap.add_argument('--seed', type=int, default=20260927)
    ap.add_argument('--report', nargs='*', help='report saved row files instead of playing')
    ap.add_argument('--set', nargs='*', default=[], help='engine flags, e.g. QB_PROTECTS_HIMSELF=0')
    a = ap.parse_args()
    for kv in a.set:
        k, v = kv.split('=')
        setattr(FS, k, v not in ('0', 'False', 'false'))
    if a.report:
        rows = [r for f in a.report for r in json.load(open(f))]
        report(rows, len({(f, r['game']) for f in a.report for r in json.load(open(f))}))
        return
    rows = play(a.games, seed=a.seed)
    if a.out:
        json.dump(rows, open(a.out, 'w'))
    report(rows, a.games)


if __name__ == '__main__':
    main()
