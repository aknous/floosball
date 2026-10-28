"""Stats from a physical play (2026-10-20, `docs/PHYSICAL_RESOLVER_AUDIT.md` B and C).

The legacy resolver credits every stat inside its own pass and run code, so a game on the physical resolver booked
touchdowns and kicks and nothing else -- no attempts, yards, carries, targets, receptions, tackles, sacks, picks or
breakups; no team yards allowed. Over six light games: 21 of the legacy's 68 player stat keys, 6 of its 11 team
aggregates. Everything downstream reads them: the box score, fantasy, cards, awards, records, WPA.

Here the physical result is credited through the same calls the legacy resolver makes (`addPassAttempt`, `addCarry`,
`stat_tracker.add_tackle`, `addAdvanced`, `gameDefenseStats` ...), so the keys are the ones every reader already knows,
and the who-did-what fields are written onto the play (`tackledBy`, `sackedBy`, `passIsDropped`).

⚠️ A DEFENDER WITH NO NAME GETS NO LINE. The defense is the offense's five skill players' other side (`live_field`); the
linemen, the extra rushers and the second safety have nobody behind them, so what they do counts for the team
(`gameDefenseStats`) and for no player.
"""
import live_field as LF

try:
    from constants import BAD_THROW_THRESHOLD as _BAD, GOOD_THROW_THRESHOLD as _GOOD
except Exception:                                     # pragma: no cover
    _BAD, _GOOD = 45, 76


def _cat():
    from stat_tracker import StatCategory
    return StatCategory


def defender(play, fieldSlot):
    """The defense's player at this field slot, or None for a man with no name."""
    slot = LF.DEFENSE_FROM_ROSTER.get(fieldSlot) if fieldSlot else None
    team = getattr(play, 'defense', None)
    return (getattr(team, 'rosterDict', None) or {}).get(slot) if slot else None


def _adv(p, cat, key, n, reg):
    if p is not None and n:
        try:
            p.addAdvanced(cat, key, n, reg)
        except Exception:
            pass


def _tracker(p, method, reg):
    t = getattr(p, 'stat_tracker', None) if p is not None else None
    if t is not None:
        getattr(t, method)(reg)


def _long(p, cat, yards):
    d = (getattr(p, 'gameStatsDict', None) or {}).get(cat) if p is not None else None
    if not d:
        return
    if yards >= 20:
        d['20+'] = d.get('20+', 0) + 1
    if yards > d.get('longest', 0):
        d['longest'] = yards


def _half(play, key, n):
    g = play.game
    if g.currentQuarter > 2 or not n:
        return
    side = 'home' if play.offense is g.homeTeam else 'away'
    name = side + key
    setattr(g, name, getattr(g, name, 0) + n)


def _tackle(play, fieldSlot, yards, reg):
    who = defender(play, fieldSlot)
    play.tackledBy = who
    _tracker(who, 'add_tackle', reg)
    if who is not None and yards <= 0:
        _tracker(who, 'add_tfl', reg)


def _fumble(play, carrier, fum, reg, receiving=False):
    """The ball came out: who forced it, and the fumble on the man who lost it."""
    if not fum:
        return
    forcer = defender(play, fum.get('forcedBy'))
    play.forcedFumbleBy = forcer or getattr(play, 'forcedFumbleBy', None)
    _tracker(forcer, 'add_forced_fumble', reg)
    if receiving:
        _tracker(carrier, 'add_receiving_fumble', reg)
    if getattr(play, 'isFumbleLost', False):
        if carrier is not None and not receiving:
            carrier.addFumble(reg)
        play.defense.gameDefenseStats['fumRec'] += 1


def creditRun(play, r):
    """A designed run, a scramble, or a kneel's carry: the carrier's line, the tackler's, the team's."""
    reg = play.game.isRegularSeasonGame
    rb = play.runner
    yards = int(play.yardage or 0)
    if rb is not None:
        rb.addRushYards(yards, reg)
        rb.addCarry(reg)
        SC = _cat()
        _adv(rb, SC.RUSHING, 'yardsAfterContact', max(0, int(round(r.get('afterContact') or 0.0))), reg)
        _adv(rb, SC.RUSHING, 'stuffs', 1 if yards <= 0 else 0, reg)
        _adv(rb, SC.RUSHING, 'moveAttempts', len(r.get('moves') or r.get('carrierMoves') or ()), reg)
        held = set(r.get('wrappedBy') or ())
        _adv(rb, SC.RUSHING, 'tackleAttempts', len(held), reg)
        _adv(rb, SC.RUSHING, 'brokenTackles', len(held - {r.get('tackledBy')}), reg)
        _long(rb, 'rushing', yards)
    play.defense.gameDefenseStats['runYardsAlwd'] += yards
    play.defense.gameDefenseStats['totalYardsAlwd'] += yards
    _half(play, 'HalfRunPlays', 1)
    _half(play, 'HalfRunYards', yards)
    _tackle(play, r.get('tackledBy'), yards, reg)
    _fumble(play, rb, r.get('fumble') or (r.get('carry') or {}).get('fumble'), reg)


def creditPass(play, r):
    """A dropback: the passer's, the target's and the defense's lines from what the field decided."""
    reg = play.game.isRegularSeasonGame
    SC = _cat()
    qb, rcv = play.passer, play.receiver
    outcome = r.get('outcome')
    if outcome == 'sack':
        who = defender(play, r.get('sackedBy'))
        play.sackedBy = who
        _tracker(who, 'add_defensive_sack', reg)
        _tracker(who, 'add_tackle', reg)
        _tracker(who, 'add_tfl', reg)
        play.defense.gameDefenseStats['sacks'] += 1
        _adv(qb, SC.PASSING, 'sacked', 1, reg)
        _fumble(play, qb, (r.get('carry') or {}).get('fumble'), reg)
        return
    if outcome == 'scramble':
        creditRun(play, {**(r.get('carry') or {}), 'tackledBy': r.get('tackledBy'), 'moves': r.get('carrierMoves')})
        return
    if qb is None:
        return
    qb.addPassAttempt(reg)
    if outcome == 'throwaway':
        qb.addMissedPass(reg)
        return
    # the throw, at release: its quality and its depth, whatever became of it
    tq = r.get('throwQuality')
    if tq is not None:
        _adv(qb, SC.PASSING, 'throws', 1, reg)
        _adv(qb, SC.PASSING, 'throwQualitySum', int(round(tq)), reg)
        _adv(qb, SC.PASSING, 'badThrows', 1 if tq < _BAD else 0, reg)
        _adv(qb, SC.PASSING, 'goodThrows', 1 if tq >= _GOOD else 0, reg)
    air = r.get('aimYards') if r.get('aimYards') is not None else r.get('intendedAir')
    if air is not None:
        _adv(qb, SC.PASSING, 'airYardsSum', int(round(air)), reg)
    contested = bool(r.get('contested'))
    if rcv is not None:
        rcv.addRcvPassTarget(reg)
        _adv(rcv, SC.RECEIVING, 'contestedTargets', 1 if contested else 0, reg)
    note = r.get('catchNote') or {}
    if outcome == 'complete':
        yards = int(play.yardage or 0)
        qb.addPassYards(yards, reg)
        qb.addCompletion(reg)
        if rcv is not None:
            rcv.addReception(reg)
            rcv.addReceiveYards(yards, reg)
            rcv.addYAC(int(round(r.get('yac') or 0.0)), reg)
            _adv(rcv, SC.RECEIVING, 'contestedCatches', 1 if contested else 0, reg)
            _adv(rcv, SC.RECEIVING, 'bailouts', 1 if (tq is not None and tq < _BAD) else 0, reg)
            _adv(rcv, SC.RECEIVING, 'greatCatches', 1 if note.get('great') else 0, reg)
            _long(rcv, 'receiving', yards)
        _long(qb, 'passing', yards)
        play.defense.gameDefenseStats['passYardsAlwd'] += yards
        play.defense.gameDefenseStats['totalYardsAlwd'] += yards
        if rcv is not None and rcv is play.offense.rosterDict.get('wr1'):
            _half(play, 'HalfWr1Yards', yards)
        elif rcv is not None and rcv is play.offense.rosterDict.get('wr2'):
            _half(play, 'HalfWr2Yards', yards)
        _tackle(play, r.get('tackledBy'), yards, reg)
        _fumble(play, rcv, (r.get('carry') or {}).get('fumble'), reg, receiving=True)
        return
    if outcome == 'interception':
        qb.addInterception(reg)
        qb.addMissedPass(reg)
        play.defense.gameDefenseStats['ints'] += 1
        who = defender(play, r.get('interceptedBy'))
        if who is not None:
            play.interceptedBy = who
        _tracker(who, 'add_defensive_int', reg)
        return
    # incomplete: dropped, broken up, or never his to catch -- a ball he went and got but could not hold is no drop
    if note.get('kind') == 'dropped' and not note.get('effort') and rcv is not None:
        rcv.addPassDrop(reg)
        play.passIsDropped = True
        return
    qb.addMissedPass(reg)
    if note.get('kind') == 'broken up':
        _tracker(defender(play, note.get('by')), 'add_pass_breakup', reg)


def stampPressure(play):
    """The pressure inputs the clutch / choke tag reads (`Game._evaluateClutchChoke`), as the legacy resolver set them:
    the game's pressure, the passer's and the receiver's pressure modifiers on a pass, the runner's on a run."""
    gp = float(getattr(play.game, 'gamePressure', 0.0) or 0.0)
    play.gamePressure = gp
    mod = lambda p: p.attributes.getPressureModifier(gp) if p is not None and hasattr(p, 'attributes') else 0
    if getattr(play, 'runner', None) is not None and getattr(play, 'isScramble', False) is False \
            and str(getattr(play, 'playType', '')).endswith('Run'):
        play.keyPressureMod = mod(play.runner)
        play.clutchPlayerName = play.runner.name
    else:
        play.qbPressureMod = mod(getattr(play, 'passer', None))
        play.rcvPressureMod = mod(getattr(play, 'receiver', None))


def narrate(play, r):
    """What the play-by-play reads that the legacy resolver wrote inside its own code (audit J): the throw's quality and
    the target's openness on the legacy scale (covered under 45, wide open 60+: the defender's margin to the ball at the
    arrival, 1.5 yd reading 45 and 4 yd 60), pressure on a throwaway, the runner's move, a diving catch."""
    ins = getattr(play, 'insights', None)
    if isinstance(ins, dict) and str(getattr(play, 'playType', '')).endswith('Pass'):
        sep = r.get('sepAtCatch')
        openness = None if sep is None else max(0.0, min(100.0, 45.0 + (float(sep) - 1.5) * 6.0))
        ins['pass'] = {**(ins.get('pass') or {}), 'throwQuality': r.get('throwQuality'),
                       'rcvActualOpenness': openness, 'protectionDiff': -10 if r.get('pressured') else 0}
    moves = r.get('moves') or r.get('carrierMoves') or ()
    named = [m for m in moves if m in ('stiff arm', 'spin', 'hurdle')]
    if named:
        play.runnerMove = named[0]
    note = r.get('catchNote') or {}
    if note.get('kind') == 'catch how' and 'diving' in str(note.get('how') or ''):
        play._diveCatch = True
