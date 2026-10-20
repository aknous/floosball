"""Awakened powers and the outcome glitch on a physical snap (2026-10-20, `docs/PHYSICAL_RESOLVER_AUDIT.md` D, E).

Owner, 2026-10-20: powers are a *"physical boost"* and the outcome glitch is *"a real event in the play"*. The legacy
resolver forced a power's outcome inside its own pass and run code and rewrote a glitched carrier's yardage after the
play; neither survives a physical resolver, which plays the snap on the field and then reports it.

Here the game ARMS the field before the snap and SETTLES after it:
- `arm(play, kind)` -- the charged powers of the men on the field (`Game._awakenedReadyFor`; a defender passes the
  game's own per-snap gate, `Game._pickReadyAwakenedDefender`), and an outcome glitch rolled for each offensive man who
  could carry, under the same gates as the legacy layer (cultivated or a Criticality, the per-game cap and cooldown, the
  trigger chance, the help chance, the stumble's guardrails). Field slots, for `initiative.resolve` / `resolveRun`.
- `settle(play, r)` -- what fired on the field (`powersFired`, `glitchFired`): a power that made its play is
  discharged through `Game._awakenedTryFire`, so the meter, the narration and the charge beats are the game's own; a
  glitch is recorded the way the legacy layer records one (text, anomaly event, the per-game count). A moment that never
  came spends nothing; neither does a power whose play still failed (a perfect ball nobody could reach).
"""
import random as _random

import live_field as LF

# offense: roster slot = field slot; defense: field slot -> roster slot
ROSTER_FROM_DEFENSE = LF.DEFENSE_FROM_ROSTER
DEFENSE_FROM_ROSTER = {v: k for k, v in LF.DEFENSE_FROM_ROSTER.items()}
OFFENSE_SITUATIONS = ('throw', 'scramble', 'run', 'catch')
SKILL_SLOTS = ('qb', 'rb', 'wr1', 'wr2', 'te')


def arm(play, kind):
    """(powers, glitches) for this snap, in field slots. `kind`: 'pass' or 'run'."""
    g = play.game
    powers, glitches = {}, {}
    off = getattr(play.offense, 'rosterDict', None) or {}
    if getattr(g, '_awakenedReady', None):
        for slot in SKILL_SLOTS:
            p = off.get(slot)
            if p is None:
                continue
            sits = tuple(s for s in OFFENSE_SITUATIONS if g._awakenedReadyFor(p, s))
            if sits:
                powers[slot] = sits
        situation = 'pick' if kind == 'pass' else 'strip'
        d = g._pickReadyAwakenedDefender(play.defense, situation)
        if d is not None:
            dfn = getattr(play.defense, 'rosterDict', None) or {}
            rslot = next((s for s, pl in dfn.items() if pl is d), None)
            fslot = DEFENSE_FROM_ROSTER.get(rslot)
            if fslot:
                powers[fslot] = powers.get(fslot, ()) + (situation,)
    for slot in SKILL_SLOTS:
        p = off.get(slot)
        k = _glitchFor(g, p) if p is not None else None
        if k:
            glitches[slot] = k
    play._glitchOnField = True          # the legacy layer leaves this play alone (`Game._maybeApplyL3Glitch`)
    return powers, glitches


def _glitchFor(g, carrier):
    """The legacy outcome glitch's gates, before the snap: 'surge', 'stumble' or None."""
    if not g._anomalyAttentionLoaded:
        g._loadAnomalyAttention()
    if not g._anomalyEnabled or not g._anomalyAttention or getattr(carrier, 'id', None) is None:
        return None
    cultivated = (g._anomalyState.get(carrier.id, 'stable') in ('rampant', 'awakened')
                  and g._anomalyAttention.get(carrier.id, 0.0) > 0)
    if not g._criticalityActive and not cultivated:
        return None
    from constants import (ANOMALY_GLITCH_MAX_PER_GAME, ANOMALY_GLITCH_COOLDOWN_PLAYS, ANOMALY_L3_TRIGGER_PROB,
                           ANOMALY_L3_HELP_CHANCE, ANOMALY_L3_MAX_NEG_PER_TEAM, ANOMALY_L3_LATE_QUARTER,
                           ANOMALY_L3_CLOSE_MARGIN, CRITICALITY_L3_FLOOR_FRACTION)
    if g._glitchCountThisGame >= max(1, round(ANOMALY_GLITCH_MAX_PER_GAME * g._anomalyIntensity)):
        return None
    playNum = getattr(g.play, 'playNumber', None)
    if playNum is not None and playNum - g._lastGlitchPlayNumber < ANOMALY_GLITCH_COOLDOWN_PLAYS:
        return None
    prob = ANOMALY_L3_TRIGGER_PROB * g._criticalityMultiplier * g._anomalyIntensity
    if g._criticalityActive and not cultivated:
        prob *= CRITICALITY_L3_FLOOR_FRACTION
    if _random.random() >= prob:
        return None
    if _random.random() < ANOMALY_L3_HELP_CHANCE:
        return 'surge'
    # the stumble's guardrails that can be read before the snap (the field only stumbles him short of the marker)
    if g.down >= g.gameRules.downsPerSeries:
        return None
    if g._l3NegByTeam.get(g.offensiveTeam.name, 0) >= ANOMALY_L3_MAX_NEG_PER_TEAM:
        return None
    if g.currentQuarter >= ANOMALY_L3_LATE_QUARTER and abs(g.homeScore - g.awayScore) <= ANOMALY_L3_CLOSE_MARGIN:
        return None
    return 'stumble'


def _player(play, fieldSlot, situation):
    if situation in ('pick', 'strip'):
        return (getattr(play.defense, 'rosterDict', None) or {}).get(ROSTER_FROM_DEFENSE.get(fieldSlot))
    return (getattr(play.offense, 'rosterDict', None) or {}).get(fieldSlot)


def _madeIt(play, situation) -> bool:
    """Did the play the power fired on succeed the way the power promises."""
    if situation == 'pick':
        return bool(getattr(play, 'isInterception', False))
    if situation == 'strip':
        return bool(getattr(play, 'isFumble', False))
    if situation in ('throw', 'catch'):
        return bool(getattr(play, 'isPassCompletion', False))
    return (getattr(play, 'yardage', 0) or 0) > 0          # run, scramble: he got somewhere


def settle(play, r):
    """Spend and narrate what fired on the field."""
    g = play.game
    for slot, situation in (r.get('powersFired') or ()):
        if getattr(play, 'awakenedFire', None):
            break                                           # one fire narrates a play, as in the legacy resolver
        p = _player(play, slot, situation)
        if p is None or not _madeIt(play, situation):
            continue
        fire = g._awakenedTryFire(situation, p)
        if fire:
            play.awakenedFire = fire
            if situation in ('pick', 'strip'):
                play._awakenedDefender = p
    gf = r.get('glitchFired')
    if gf:
        _recordGlitch(play, gf[0], gf[1])


def _recordGlitch(play, slot, kind):
    """The legacy layer's record of a glitch: its line on the play, the per-game count, the anomaly event."""
    g = play.game
    carrier = (getattr(play.offense, 'rosterDict', None) or {}).get(slot)
    if carrier is None:
        return
    from floosball_game import _LAYER_3_SURGE_GLITCHES, _LAYER_3_STUMBLE_GLITCHES
    pool = _LAYER_3_SURGE_GLITCHES if kind == 'surge' else _LAYER_3_STUMBLE_GLITCHES
    line = _random.choice(pool).format(player=carrier.name)
    play.glitchText, play.glitchPlayerId, play.glitchPlayerName = line, carrier.id, carrier.name
    play.glitchLayer, play._l3Fired = 'signature', True
    g._glitchCountThisGame += 1
    playNum = getattr(play, 'playNumber', None)
    if playNum is not None:
        g._lastGlitchPlayNumber = playNum
    if kind == 'stumble':
        team = g.offensiveTeam.name
        g._l3NegByTeam[team] = g._l3NegByTeam.get(team, 0) + 1
    try:
        from database.connection import get_session
        from database.models import AnomalyEvent
        session = get_session()
        try:
            session.add(AnomalyEvent(player_id=carrier.id, season=g.seasonNumber or 0, week=g.week or 0,
                                     game_id=g.id, play_number=playNum, layer='signature',
                                     ability='glitch_surge' if kind == 'surge' else 'glitch_stumble',
                                     play_text=line, during_thinning=(g._criticalityMultiplier > 1.0)))
            session.commit()
        finally:
            session.close()
    except Exception:
        pass
