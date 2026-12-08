"""The physical resolver: the live game's snaps played on the physical field (2026-10-20, `docs/PHYSICAL_RESOLVER_AUDIT.md`).

Moved out of the light-game harness (`light_game.py`, which now imports it) so the live sim can select it. The game loop
decides WHEN and WHAT is called -- downs, the clock, the score, the coach, the game plan -- and the field decides what
happens: every scrimmage snap (`PhysicalResolver`), and the kicks, fakes, defensive returns and play durations through
the hooks `install` puts on `Game` and `Play`.

⚠️ PER GAME, NOT PER PROCESS. Sixteen games run at once and each decides at kickoff whether it is physical
(`enabledForGame`: the `physical_resolver_enabled` app setting, `FLOOS_PHYSICAL_RESOLVER` over it), keeping that for the
whole game (`Game._choosePhysical`). The seam dispatches on the game's own resolver (`play_resolver.dispatch`) and every
hook falls through to the game's own method for a legacy game, so a legacy game runs exactly as it always has.
"""
import random
import sys
import play_resolver as _seam
import physics_worker as PW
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

import floosball_game as FG
import routes as ROUTES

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
    earns = getattr(play.game, '_earnsFirstDown', None)          # the true spot (`Game._partialYards`), else whole yards
    if (earns(play) if earns is not None else play.yardage >= play.game.yardsToFirstDown):
        return PR.FirstDown
    return FG.downPlayResult(play.game.down + 1)


def _gain(g, yards):
    """The field's exact gain as the box score's whole yards: the difference of the whole-yard spots either side of it
    (`Game.officialSpot`), so a ball downed 0.4 short of the goal line is not a touchdown. Whole yards off."""
    if not g._partialYards():
        return int(round(yards))
    return g.yardsToEndzone - g.officialSpot(g.trueYardsToEndzone() - float(yards))


def _settle(play, yards, endY=None):
    """Where the ball really is after the play (`Game._settleTrueSpot`), once the whole yards are final: the field's
    exact spot, unless something else set the whole yards (a sack's yard, the darts hold-up), then that whole yard.
    And across the field: where he went down, kept between the hashes (outside them, or out of bounds, it goes to the
    nearer one); a ball not caught goes back to where it was snapped."""
    g = play.game
    if not g._partialYards():
        return
    play._trueSpotBefore = g.trueYardsToEndzone()
    after = play._trueSpotBefore - float(yards)
    if g.officialSpot(after) != g.yardsToEndzone - int(play.yardage or 0):
        after = float(g.yardsToEndzone - int(play.yardage or 0))
    play._trueSpotAfter = after
    snapY = getattr(play, '_snapHashY', None)
    if endY is None or snapY is None:
        play._spotY = snapY
    else:
        play._spotY = max(-FS.HASH_Y, min(FS.HASH_Y, float(endY) + float(snapY)))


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
        # ⚠️ THE BALL IS SPOTTED WHERE THE LAST PLAY ENDED (owner, 2026-10-28: *"yes fix the lateral spot"*), not on a
        # hash drawn afresh each snap: between the hashes where he went down, on the nearer hash when he went down
        # outside them or out of bounds, and back where it was on a ball not caught (`_settle`). A new possession, a
        # kick or a score draws a hash as before (`Game.snapY` is None).
        hashY = g.snapY() if g._partialYards() else None
        if hashY is None:
            hashY = _hashY(self.rng)
        play._snapHashY = round(hashY, 2)
        return {'down': g.down, 'ytg': min(g.yardsToFirstDown, g.yardsToEndzone),
                'toEndzone': g.trueYardsToEndzone(), 'hashY': round(hashY, 2),
                'clockOut': bool(sideline or hurry), 'sideline': bool(sideline),
                'finalDown': bool(g._isFinalDown()),        # short of the marker is a turnover (`field_state.mustReachMarker`)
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
        defense['spy'] = _spyCall(play, self.rng)
        powers, glitches = LP.arm(play, 'pass') if POWERS_LIVE else (None, None)
        r = PW.onField('initiative', 'resolve', self.rng, offense, defense, concept, depth,
                      yardsToEndzone=sit['toEndzone'], hashY=sit['hashY'], powers=powers, glitches=glitches,
                      weather=_weather(g))

        off = play.offense.rosterDict
        play.playType = PT.Pass
        play.passer = off.get('qb')
        play.passType = getattr(PassType, tier, None)
        play.intendedPassTier = tier
        target = r.get('target')
        # a tipped ball caught by somebody else is his catch (`initiative._liveTip`)
        catcher = r.get('caughtBy') if r.get('outcome') == 'complete' and r.get('caughtBy') else target
        play.receiver = off.get(catcher) if catcher else None
        # ⚠️ THE ROUTE HE THREW, NOT THE CALL (2026-10-20, the film page): the quarterback reads the concept and takes
        # whoever is open, so a deep call can end in a checkdown -- and the play text ("goes deep to") and the game's
        # pass-by-tier count read `passType` as the throw (`initiative_resolver`, the legacy `selectedTarget['route']`).
        # The call stays in `intendedPassTier`; a sack or a ball thrown away keeps it here too.
        route = ((concept.get('receivers') or {}).get(target) or {}).get('route') if target else None
        thrown = (ROUTES.ROUTE_TREE.get(route) or {}).get('tier')
        if thrown in FG._TIER_TO_PASSTYPE:
            play.passType = FG._TIER_TO_PASSTYPE[thrown]
        # the legacy target entry, which the clutch tag reads (`Game._evaluateClutchChoke`): the man, how open he was,
        # and the defender across from him (`initiative._COVER_BY_RECEIVER`, the defense's own roster behind him)
        cover = I._COVER_BY_RECEIVER.get(target) if target else None
        play.selectedTarget = ({'receiver': play.receiver, 'openness': r.get('openness'),
                                'actualOpenness': r.get('openness'),
                                'coveringDefender': LC.defender(play, cover) if cover else None}
                               if play.receiver is not None else None)
        # what the passer faced, for the coach's re-plan (`Play._tallyPassFacing`): a fifth rusher
        # the protection did not account for is a blitz, and a throw under pressure is pressure
        play.blitzKind = r.get('blitz') or ('lb' if any(d.get('blocker', 0) is None for d in defense.get('rushers', ())) else None)
        _dfn = getattr(play, 'defense', None)
        play.blitzedBy = next((_dfn.rosterDict.get(_DEFENSE_SLOT_TO_ROSTER[b]) for b in (r.get('blitzers') or ())
                               if _dfn is not None and b in _DEFENSE_SLOT_TO_ROSTER), None)
        play.passerPressured = bool(r.get('pressured'))
        play.isPassCompletion = play.isInterception = play.isSack = False
        play.passIsDropped = play.isFumble = play.isFumbleLost = False
        play.isInBounds = True
        outcome = r['outcome']
        if outcome == 'complete':
            play.isPassCompletion = True
            exact = (r.get('airYards') or 0.0) + (r.get('yac') or 0.0)
            play.yardage = min(_gain(g, exact), g.yardsToEndzone)
            play.isInBounds = not r.get('outOfBounds')
            _handFumble(play, r.get('carry') or {}, sit)
        elif outcome == 'interception':
            play.isInterception = True
            play.yardage = int(round(r.get('airYards') or 0.0))
            _handTurnover(play, r, sit)
        elif outcome == 'sack':
            play.isSack = True
            exact = r.get('sackYards') if r.get('sackYards') is not None else -6.0
            play.yardage = min(-1, _gain(g, exact))
            _handFumble(play, r.get('carry') or {}, sit)        # a strip-sack
        elif outcome == 'scramble':
            # the game's own scramble: a pass play that became a run by the passer
            play.playType = PT.Run
            play.runner = play.passer
            play.isScramble = True
            exact = r.get('rushYards') or 0.0
            play.yardage = min(_gain(g, exact), g.yardsToEndzone)
            play.isInBounds = not r.get('outOfBounds')
        else:
            exact = 0.0
            play.yardage = 0                       # incomplete or thrown away
        concept = dict(concept, _qbAccuracy=(offense.get('qb') or {}).get('accuracy'))
        play._physical = {'kind': 'pass', 'outcome': outcome, 'tier': tier, 'concept': name,
                          'air': r.get('airYards'), 'yac': r.get('yac'),
                          'oob': bool(r.get('outOfBounds')), 'seconds': r.get('seconds'),
                          'clockOut': sit['clockOut'], 'sideline': sideline,
                          'route': None,
                          'ret': ({k: r['turnoverReturn'][k] for k in ('yards', 'touchdown', 'touchback', 'outOfBounds')}
                                  if r.get('turnoverReturn') else None),
                          'fumble': _fumbleRow(r.get('carry') or {}),
                          'rec': _passRecord(r, concept, name, target, route)}
        play._physicalSeconds = max(float(r.get('seconds') or 0.0), float(r.get('tackleSeconds') or 0.0))
        if play.isPassCompletion and not play.isFumbleLost:
            play.yardage = play._holdUpShortCap(play.yardage)    # darts: he pulls up short of a busting score
        if outcome != 'interception':
            _settle(play, exact, r.get('endY') if outcome in ('complete', 'sack', 'scramble') else None)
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
        r = PW.onField('initiative', 'resolveRun', self.rng, off, dfn, gap=gap, concept=fieldConcept,
                         formation=self.rng.choice(FS.RUN_FORMATIONS),
                         yardsToEndzone=sit['toEndzone'], hashY=sit['hashY'], carrier=carrier,
                         powers=powers, glitches=glitches, weather=_weather(g))
        play.playType = PT.Run
        play.runner = play.offense.rosterDict.get(r.get('carrier') if r.get('carrier') in ('qb', 'wr1', 'wr2') else 'rb')
        if carrier:
            concept = 'endaround'
        play.isFumble = play.isFumbleLost = False
        play.yardage = min(_gain(g, r['yards']), g.yardsToEndzone)
        play.isInBounds = not r.get('outOfBounds')
        _handFumble(play, r, sit)
        play._physical = {'kind': 'run', 'outcome': 'run', 'concept': concept, 'fumble': _fumbleRow(r),
                          'oob': bool(r.get('outOfBounds')), 'seconds': r.get('seconds'),
                          'clockOut': sit['clockOut'], 'sideline': False, 'rec': _runRecord(r)}
        play._physicalSeconds = float(r.get('seconds') or 0.0)
        if not play.isFumbleLost:
            play.yardage = play._holdUpShortCap(play.yardage)    # darts: he pulls up short of a busting score
        _settle(play, r['yards'], r.get('endY'))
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
        # ⚠️ THROUGH THE WORKER LIKE EVERY OTHER SNAP (owner, 2026-11-02: *"the film doesnt seem to show kneeling plays, I
        # also havent seen any spikes either"*). Called directly, a kneel or a spike never passed `physics_worker.onField`,
        # which is where the film tapes a snap (`tools/viewer/film/capture.py`), so no game film ever had one.
        r = PW.onField('initiative', 'resolveKneel' if kind == 'kneel' else 'resolveSpike', self.rng, off, dfn)
        play.yardage = int(round(r['yards'])) if kind == 'kneel' else 0
        play._physical = {'kind': kind, 'outcome': kind, 'seconds': r.get('seconds'), 'clockOut': False,
                          'sideline': False}
        return r

    def kneelPlay(self, play):
        return self._clockPlay(play, 'kneel')

    def spikePlay(self, play):
        return self._clockPlay(play, 'spike')


# ⚠️ WHAT THE FIELD DID, KEPT FOR THE PLAY TEXT (owner, 2026-10-26: *"I think we need to do a total re-work of the play
# text"*). The text was written from the legacy engine's own labels -- a "screen" or "crossing routes" rolled apart from
# the concept the field ran, a play-action fake the field never saw -- so it read one play while the film showed another.
# `play_text` writes the sentence from these facts alone.
def _passRecord(r, concept, name, target, route):
    return {'kind': 'pass', 'outcome': r.get('outcome'), 'concept': name, 'target': target, 'route': route,
            'playAction': bool(concept.get('playAction')), 'rollout': concept.get('rollout'),
            'screen': concept.get('screen'), 'catchNote': r.get('catchNote'),
            'pressured': bool(r.get('pressured')), 'sackedBy': r.get('sackedBy'),
            'blitz': r.get('blitz'), 'blitzers': list(r.get('blitzers') or ()),
            'interceptedBy': r.get('interceptedBy'), 'tackledBy': r.get('tackledBy'),
            'outOfBounds': bool(r.get('outOfBounds')), 'slid': bool(r.get('slid')),
            'touchdown': bool((r.get('carry') or {}).get('touchdown')), 'moveLog': list(r.get('moveLog') or ()),
            # what made the throw, for the harnesses (`light_game`): the passer's accuracy, the spread he threw with
            'arrivalSep': r.get('arrivalSep'), 'missCause': r.get('missCause'), 'dropParts': r.get('dropParts'),
            'catchChance': r.get('catchChance'),
            'arrivalAir': r.get('arrivalAir'), 'intendedAir': r.get('intendedAir'),
            'throwawayWhy': r.get('throwawayWhy'), 'outOfPocket': r.get('outOfPocket'), 'throwSpeed': r.get('throwSpeed'), 'releaseAt': r.get('releaseAt'),
            'coverage': r.get('coverage'),
            'qbAccuracy': (concept.get('_qbAccuracy')), 'releaseSigma': r.get('releaseSigma'),
            'throwFlinch': r.get('throwFlinch'), 'airYards': r.get('airYards'),
            'tipped': bool(r.get('tipped')), 'caughtBy': r.get('caughtBy'), 'battedBy': r.get('battedBy')}


def _runRecord(r):
    return {'kind': 'run', 'concept': r.get('concept'), 'carrier': r.get('carrier'), 'handedFrom': r.get('handedFrom'),
            'crossY': r.get('crossY') if r.get('crossY') is not None else r.get('endY'), 'tackledBy': r.get('tackledBy'), 'outOfBounds': bool(r.get('outOfBounds')),
            'slid': bool(r.get('slid')), 'touchdown': bool(r.get('touchdown')), 'safety': bool(r.get('safety')),
            'moveLog': list(r.get('moveLog') or ())}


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
    # ⚠️ A RETURN FUMBLED BACK IS THE OFFENSE'S BALL (owner, 2026-12-07, game 161 Q3 10:00: *"strangers throw an
    # interception, then the intercepting team fumbles it on the return and the strangers recover, but then the waffles
    # still have possession"*). `runItBack` reported it (`fumbledBack`, `theyScored`) and nothing read it, so the pick
    # stood. The passer keeps his interception; the offense has a new series where the ball ended (`Game`'s turnover
    # branch steps aside for `turnoverWonBack`), or the touchdown if they took it in.
    if ret.get('fumbledBack'):
        play.turnoverWonBack = True
        play.turnoverWonBackScored = bool(ret.get('theyScored'))
        play.returnYardage = 0
        if play.turnoverWonBackScored:
            play.yardage = int(g.yardsToEndzone)
            _settle(play, float(play.yardage), None)
        else:
            exact = float(ret['spotX'] - los)
            play.yardage = max(1 - int(g.yardsToSafety), min(int(g.yardsToEndzone) - 1, int(round(exact))))
            _settle(play, exact, None)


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
    # who fumbled it and who came up with it, by the field's slots (the play text names a recoverer who is not the man
    # who put it on the ground, `play_text._ending`)
    play.fumbleBySlot, play.fumbleRecoveredSlot = f.get('by'), f.get('recoveredBy')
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


# ── selecting it, per game ──────────────────────────────────────────────────────────────────────────────────────────
# The switch is `constants.physicalResolverEnabled` (read by `Game._choosePhysical` without importing this module).
_PATCHED = (('Game', '_resolveDefensiveReturn'), ('Game', 'calculatePlayDuration'), ('Game', 'playCaller'),
            ('Game', '_prependPreSnapBeat'), ('Play', 'fieldGoalTry'), ('Play', 'extraPointTry'),
            ('Game', 'resolvePunt'), ('Game', '_resolvePuntReturn'), ('Game', '_shouldOnsideKick'))
_INSTALLED = {'done': False}


def _isPhysical(obj) -> bool:
    game = obj if isinstance(obj, FG.Game) else getattr(obj, 'game', None)
    return bool(getattr(game, '_physical', False))


def _perGame(new, orig):
    """A hook that plays the physical version for a physical game and the game's own for any other."""
    def hook(self, *a, **kw):
        return (new if _isPhysical(self) else orig)(self, *a, **kw)
    hook._physicalHook = True
    return hook


def install(seed=None):
    """Register the resolver and put the hooks on `Game` and `Play`, once a process. Every hook falls through to the
    game's own method for a game that is not physical."""
    if _INSTALLED['done']:
        return
    import random as _r
    _seam.register(PhysicalResolver(seed if seed is not None else _r.SystemRandom().randrange(1 << 30)))
    before = {(c, n): getattr(getattr(FG, c), n) for c, n in _PATCHED}
    _patch()
    for (c, n), orig in before.items():
        cls = getattr(FG, c)
        new = getattr(cls, n)
        if new is not orig:
            setattr(cls, n, _perGame(new, orig))
    _INSTALLED['done'] = True


def startGame(game) -> None:
    """A physical game at kickoff: the hooks in place, its own resolver and its own dead-ball clock."""
    install()
    game._resolverName = 'physical'
    game._deadBallAdminSeconds = PHYSICAL_DEAD_BALL_SECONDS


def _install(seed=7):
    """The light-game harness: every game physical, the resolver seeded for replay."""
    import os
    install(seed)
    FG.Game._physicalDefault = True
    _seam.use('physical')
    # a harness computes inline unless asked (`physics_worker`): a module flag a drill sets at runtime never reaches a
    # spawned worker, and inline and worker give the same plays
    os.environ.setdefault('FLOOS_PHYSICS_WORKERS', '0')


def _patch():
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
    """The physical resolver's own stream, so a light game's kicks replay with its snaps. (Read off the registered
    resolver, not the active one: in the live sim the active one is the legacy, which has no stream, and a fresh
    `Random(game id)` every call handed every kick of a game the same draws.)"""
    res = _seam._RESOLVERS.get('physical')
    return getattr(res, 'rng', None) or random.Random(getattr(game, 'id', 0))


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


# ⚠️ A DEFENSIVE COACH SPIES A QUARTERBACK WHO CAN RUN (owner, 2026-12-07: a spy *"would be a scheme that coaches would
# employ for mobile QBs"*). Per pass snap, with odds that grow with the passer's speed past the league's middle (`SPY_SPEED`
# to `SPY_SPEED_FULL`) and with the coach's read of it -- his defensive mind, his adaptability and his scouting -- up to
# `SPY_RATE_MAX`. A pocket passer is never spied. The man is chosen on the field (`initiative`: the middle linebacker).
SPY_ENABLED = __import__('os').environ.get('FLOOS_SPY', '1') not in ('0', 'False')
SPY_SPEED, SPY_SPEED_FULL = 78.0, 94.0
SPY_RATE_MAX = 0.4


def _spyCall(play, rng) -> bool:
    if not SPY_ENABLED:
        return False
    qb = play.offense.rosterDict.get('qb') if getattr(play, 'offense', None) is not None else None
    if qb is None:
        return False
    speed = float(getattr(getattr(qb, 'attributes', None), 'speed', None) or getattr(qb, 'speed', 0.0) or 0.0)
    mobile = max(0.0, min(1.0, (speed - SPY_SPEED) / (SPY_SPEED_FULL - SPY_SPEED)))
    if mobile <= 0.0:
        return False
    coach = getattr(play.defense, 'coach', None)
    read = 0.5
    if coach is not None:
        read = max(0.0, min(1.0, (sum(float(getattr(coach, k, 80)) for k in ('defensiveMind', 'adaptability', 'scouting')) / 3.0
                                  - 60.0) / 40.0))
    return rng.random() < SPY_RATE_MAX * mobile * (0.3 + 0.7 * read)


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
        o = PW.onField('punt', 'resolveFake', rng, kicking, receiving, kind=kind, los=los, ytg=ytg, hashY=_hashY(rng))
        fakeOf = 'punt'
    else:
        kind = FGK.chooseFake(kicking, ytg, rng)
        if kind is None:
            return
        o = PW.onField('fieldgoal', 'resolveFake', rng, kicking, receiving, kind=kind, los=los, ytg=ytg, hashY=_hashY(rng))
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
        o = PW.onField('fieldgoal', 'resolveFieldGoal', rng, kicking, defending, los=los, hashY=hy)
        self.awakenedFire = None
        if (POWERS_LIVE and o['points'] <= 0 and not o['outcome'].startswith('blocked') and self.kicker is not None
                and g._awakenedReadyFor(self.kicker, 'kick')):
            # ⚠️ HIS POWER, ON A KICK THAT WOULD MISS (the legacy rule: never spent on one already good, never on a
            # block): he strikes it again, true and long (`fieldgoal.FG_POWER_SPEED`), and the film is that kick
            o2 = PW.onField('fieldgoal', 'resolveFieldGoal', rng, {**kicking, 'perfect': True}, defending, los=los, hashY=hy)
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
        o = PW.onField('fieldgoal', 'resolveFieldGoal', rng, kicking, defending, los=FS.GOAL_LINE - FGK.XP_LINE_TO_GOAL, hashY=0.0, kind='xp')
        self.isXpGood = o['points'] > 0
        self._physicalKick = o
        if self.kicker is not None:
            (self.kicker.addExtraPoint if self.isXpGood else self.kicker.addMissedExtraPoint)(g.isRegularSeasonGame)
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
        o = PW.onField('punt', 'resolvePunt', rng, kicking, receiving, los=los, hashY=_hashY(rng), fake=None)
        self._physicalPunt = o
        _logKick(self, 'punt', o, landing=o.get('landingReal'))
        # the next snap, from the receiving team's own goal
        final = FS.GOAL_LINE - float(o['spotReal']) if o.get('spotReal') is not None else 100.0 - float(yte)
        if o.get('outcome') == 'touchback':
            return int(round(yte)), 'standard', 'touchback'
        ret = float(o.get('returnYards') or 0.0) if (o.get('outcome') or '').startswith('return') else 0.0
        landing = final - ret
        self._physicalPuntLanding = landing
        # ⚠️ A SHANK IS SAID (owner, 2026-12-07, game 147 Q1 13:19: *"was that a shanked punt?"* -- it was: off the foot at
        # ~13 yd/s, 17 degrees off line, 7 yards). The kick rolls its shank (`punt.kickPunt`) and this returned 'landed'
        # for every punt, so the play read "punts 7 yards" and the broadcast's SHANKED! call (which reads the text) never
        # came. 'shank' changes only the words (`_puntText`); only 'touchback' is read anywhere else.
        return int(round(yte - landing)), o.get('puntType') or 'standard', ('shank' if o.get('shank') else 'landed')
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
        o = PW.onField('kickoff', 'resolveKickoff', rng, kicking, receiving, kind=kind, safety=safety)
        self._physicalKickoff = o
        # ⚠️ THE FILM SAYS WHAT KIND OF KICK AND WHO CAME UP WITH IT (owner, 2026-12-07: *"we need to have callouts for on side
        # kicks. just saw one where the kicking team actually recovered and I couldnt actually tell what happened until i saw
        # who had the ball on the next play"*): on the kickoff's tape, for its row (`Game._filmFlush`) and the broadcast's call
        for t in reversed(getattr(self, '_filmPending', None) or []):
            if t.get('kind') == 'resolveKickoff' and 'kick' not in t:
                t['kick'] = {'kind': kind, 'recovered': (kickingTeam if o.get('possession') == 'kicking' else receivingTeam).abbr}
                break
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
            if self.currentQuarter >= 5:
                # ⚠️ OVERTIME OPENS WITH A KICKOFF NOW (owner, 2026-10-23), so a return score has to obey its rule: taken back
                # by the kicking team it is a defensive score and a walk-off; by the receiver it is his possession, and the
                # other side still gets one in the first period (`checkOvertimeEnd`). Any score ends a later period.
                lost = bool(o.get('possessionLost'))
                if not lost and scorer is getattr(self, 'otFirstPossTeam', None):
                    self.otFirstPossComplete = True
                if self.checkOvertimeEnd(defensiveScore=lost):
                    self.otSecondPossComplete = True
                    self.offensiveTeam, self.defensiveTeam = other, scorer
                    self._otEndedOnKick = True
                    return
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
        # a half's opening kick is a kickoff whatever the last play of the half was (a safety on it is not a free kick here)
        startsHalf = bool(getattr(self, '_kickStartsHalf', False))
        safety = not startsHalf and bool(getattr(getattr(self, 'play', None), 'isSafety', False))
        onside = False if (safety or startsHalf) else original(self)
        kickoffOnField(self, self.defensiveTeam, self.offensiveTeam, onside=onside, safety=safety)
        return False
    FG.Game._shouldOnsideKick = shouldOnsideKick


