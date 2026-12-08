"""The film on the live game (owner, 2026-11-27: *"I want to start looking at getting this working on the front end"*).

Every field simulation of a live physical game can be taped as it runs (`physics_worker.onField` -> `tapeRun`, in the
worker), and the game turns each tape into the film page's own film item (`Game._filmTape` -> `filmItem`): the same
trimming the reel builder uses (`tools/viewer/film/reelcore.slim`) and the same row (`tools/viewer/film/build_reel.py`),
so the site's Watch view plays exactly what the film page plays.

⚠️ OFF UNLESS ASKED FOR (`FLOOS_FILM=1`). The tape costs time on every snap, and only the Watch view needs it.

⚠️ IT OBSERVES; IT DOES NOT STEER (`tools/viewer/export`'s own rule). The play is decided by the seed the game drew for it
(`physics_worker._run`); the tape reads the field after each step and consumes none of the game's randomness, and the film
past the whistle (`initiative.FILM_AFTER_WHISTLE`) runs only after the result is written.

⚠️ A PROTOTYPE'S IMPORT: the tape and the trimming still live in `tools/viewer/` and are imported from there. Before this
ships they belong in the engine proper."""
import logging
import math
import os
import sys

FILM_ENV = 'FLOOS_FILM'
HERE = os.path.dirname(os.path.abspath(__file__))
# ⚠️ SEVEN SECONDS FROM THE WHISTLE TO THE NEXT SNAP (owner, 2026-11-28: *"lets go with 7 so the games dont take a long
# time to complete"*). The Watch view plays every play and then exactly this gap (its `B_PACE`), and the game waits exactly
# the film plus this (`timingManager.waitBetweenPlays`, `extra`), so the two run in step: about 33 minutes a game.
POST_SECONDS = 7.0


# ⚠️ THE GAP IS REAL TIME, WITH A CUT (owner, 2026-11-28: *"I dont like the how the game feels like its in hurry up the entire
# time ... if a team is not actually in hurry up mode, then we show the teams huddling and then cut to when they're lining
# up again, with the amount of time used for the huddle taken off the clock. so the clock never actually moves faster"*).
# The game decides the gap before the next snap -- any timeout, the huddle, whether the offense stays at the line -- and
# writes it on the play before it (`gapFor`, `Game._filmGap`); the Watch view then plays it:
#   - a huddle: the whistle, a few seconds with the clock running as it does, the walk to the huddle, a cut, and the line-up
#     with the clock running again to the snap; the huddle's time comes off in the cut (`GAP_SECONDS` in all)
#   - no huddle (`Game._isNoHuddle`): no cut, everything in real time, the clock with it (the gap is the clock's own run)
#   - a timeout stops the clock where it is called, at the whistle, and adds its card and the walk to the sideline
# The game waits exactly the gap, so the two stay in step. ~150 gaps a game: each second here is ~2.5 minutes a game.
GAP_SECONDS = 8.0
TIMEOUT_SECONDS = 3.0           # the TIMEOUT card and the walk to the sidelines (the page's `BREAK_SECS` + its walk)
HURRY_MIN_SECONDS = 6.0         # no huddle: the gap is the clock's own run, but long enough to get to the line
HURRY_MAX_SECONDS = 20.0        # ...and no longer than this (a longer run is cut, as a huddle is)
SAY_LINGER_SECONDS = 2.0        # a huddle's gap after a play with a line said over it (`Game._filmGap`, owner 2026-12-07)


def gapFor(clockEnd, clockSnap, hurry, timeouts) -> dict:
    """The gap after a play, as the Watch view plays it: the clock at the whistle (`end`) and at the next snap (`snap`),
    the seconds that ran between (`ran`), whether the offense stayed at the line (`hurry`), the timeouts called in it
    (`to`, the break marks), and how long it lasts in real seconds (`secs`)."""
    end = float(clockEnd if clockEnd is not None else clockSnap)
    snap = float(clockSnap)
    ran = max(0.0, end - snap)
    hurry = bool(hurry) and ran > 0 and not timeouts
    if hurry:
        secs = min(HURRY_MAX_SECONDS, max(HURRY_MIN_SECONDS, ran))
    else:
        secs = GAP_SECONDS + TIMEOUT_SECONDS * len(timeouts or [])
    return {'end': end, 'snap': snap, 'ran': ran, 'hurry': hurry, 'to': list(timeouts or []), 'secs': secs}


def filmEnabled() -> bool:
    return os.environ.get(FILM_ENV, '').strip().lower() in ('1', 'true', 'yes', 'on')


_MODS = {}


def _viewer():
    """The tape (`tools/viewer/export`) and the trimming (`tools/viewer/film/reelcore`), imported once per process."""
    if not _MODS:
        for p in (os.path.join(HERE, 'tools', 'viewer'), os.path.join(HERE, 'tools', 'viewer', 'film'), os.path.join(HERE, 'tools')):
            if p not in sys.path:
                sys.path.insert(0, p)
        level = logging.root.manager.disable
        import export
        import reelcore
        logging.disable(level)       # ⚠️ `export` silences all logging on import (a script's choice); the API's logs stay on
        _MODS['export'], _MODS['reelcore'] = export, reelcore
    return _MODS['export'], _MODS['reelcore']


def tapeRun(module, name, seed, args, kw):
    """`physics_worker._run` with the tape on: (result, tape or None). Runs in the worker, or inline."""
    EX, _ = _viewer()
    import initiative as I
    import physics_worker as PW
    tape = EX.Tape()
    keep = I.FILM_AFTER_WHISTLE
    EX._TAPE[0], I.FILM_AFTER_WHISTLE = tape, EX.AFTER_WHISTLE_SECONDS
    try:
        r = PW._run(module, name, seed, args, kw)
    finally:
        EX._TAPE[0], I.FILM_AFTER_WHISTLE = None, keep
    if tape.field is None:
        return r, None
    d = tape.payload({'kind': name})
    d['sides'] = {s: v.get('side') for s, v in (d.get('info') or {}).items()}
    d.pop('perception', None)
    d.pop('info', None)
    return r, d


# ── in the game's process ──────────────────────────────────────────────────────────────────────────────────────────

def tapeNames(game, name, args, result):
    """Who the named men on this field are (field slot -> player name), as `capture.py` names them: the six of each side
    on a play from scrimmage, the two kick units' own men on a kick."""
    p = getattr(game, 'play', None)
    off = getattr(getattr(p, 'offense', None), 'rosterDict', None) or {}
    dfn = getattr(getattr(p, 'defense', None), 'rosterDict', None) or {}
    names = {}
    if name in ('resolve', 'resolveRun', 'resolveKneel', 'resolveSpike'):
        for sl in ('qb', 'rb', 'wr1', 'wr2', 'te'):
            if off.get(sl) is not None:
                names[sl] = off[sl].name
        for fs, rs in {'s': 'qb', 'lb': 'rb', 'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te'}.items():
            if dfn.get(rs) is not None:
                names[fs] = dfn[rs].name
        return names
    byAbbr = {t.abbr: t for t in (game.homeTeam, game.awayTeam)}
    units = [a for a in args if isinstance(a, dict) and a.get('abbr') in byAbbr][:2]
    roles = result.get('roles') if isinstance(result, dict) else None
    return {'_units': [u['abbr'] for u in units], '_roles': roles or {}}


def kickNames(game, tape, pending):
    """A kick's names, once the tape says which side each slot was on."""
    units, roles = pending.get('_units') or [], pending.get('_roles') or {}
    byAbbr = {t.abbr: t for t in (game.homeTeam, game.awayTeam)}
    sides = tape.get('sides') or {}
    names = {}
    if len(units) == 2 and roles:
        kicker = 'k' if 'k' in roles else 'p'
        kickSide = sides.get(kicker)
        for sl, rs in roles.items():
            if not rs:
                continue
            unit = units[0] if sides.get(sl) == kickSide else units[1]
            pl = byAbbr[unit].rosterDict.get(rs)
            if pl is not None:
                names[sl] = pl.name
    return names


def statLine(pl):
    """A player's game line, in the order the film page reads it (`capture.statLine`)."""
    s_ = getattr(pl, 'gameStatsDict', None) or {}
    pa, ru, rc = s_.get('passing') or {}, s_.get('rushing') or {}, s_.get('receiving') or {}
    df, kk = s_.get('defense') or {}, s_.get('kicking') or {}
    v = [pa.get('comp', 0), pa.get('att', 0), pa.get('yards', 0), pa.get('tds', 0), pa.get('ints', 0),
         ru.get('carries', 0), ru.get('yards', 0), ru.get('tds', 0),
         rc.get('receptions', 0), rc.get('targets', 0), rc.get('yards', 0), rc.get('tds', 0),
         df.get('tackles', 0), df.get('sacks', 0), df.get('ints', 0),
         kk.get('fgs', 0), kk.get('fgAtt', 0), kk.get('xps', 0), kk.get('xpAtt', 0),
         s_.get('fantasyPoints', 0)]
    return [int(round(float(x or 0))) for x in v]


def statsSnapshot(game):
    return {t.abbr: {pl.name: statLine(pl) for pl in t.rosterDict.values() if pl is not None}
            for t in (game.homeTeam, game.awayTeam)}


def teamHeader(team):
    """A club as the film page's reel names it (`capture.py` + `roster.rosterOf`)."""
    _viewer()
    import roster as RO
    # `id`: the site tells the page which club its fans are rallying behind by id (`film_views.html`, `RALLY`)
    return {'id': getattr(team, 'id', None), 'abbr': team.abbr, 'name': team.name, 'city': getattr(team, 'city', ''), 'color': team.color,
            'secondaryColor': getattr(team, 'secondaryColor', None), 'tertiaryColor': getattr(team, 'tertiaryColor', None),
            'roster': RO.rosterOf(team)}


# ⚠️ THE PLAYER SAYS HIS REACTION ON THE FIELD (owner, 2026-12-04: *"I want to have actual speech bubbles on the players on
# the field with their end of play reactions"*). The play's personality reaction (`Game._buildPersonalityEvent`, spoken
# lines only: `PersonalityManager.composeReaction`) rides on its film item as `say`; the page finds him by name among the
# men on the tape (`f.names`) and puts the line in a bubble over his head after the whistle. A man not on the tape (the
# kicker on a try, say) says nothing.
SAY_MAX_CHARS = 140             # a longer line is cut at a word with an ellipsis: the bubble is a few words, not a speech


def postgameSays(quotes, winner):
    """The postgame lines (`Game._buildPostgameReactions`) as the broadcast says them at the final whistle: {name, line,
    team, won}, the winners' and the losers' in turn, a winner first."""
    rows = []
    for q in quotes or []:
        name, line = q.get('playerName'), (q.get('quote') or '').strip()
        if not name or not line:
            continue
        if len(line) > SAY_MAX_CHARS:
            line = line[:SAY_MAX_CHARS].rsplit(' ', 1)[0].rstrip(',;:') + '...'
        rows.append({'name': name, 'line': line, 'team': q.get('teamAbbr'), 'won': bool(q.get('won')),
                     'personality': q.get('personality'), 'mood': 'good' if q.get('won') else 'bad'})
    won, lost = [r for r in rows if r['won']], [r for r in rows if not r['won']]
    out = []
    for i in range(max(len(won), len(lost))):
        out += won[i:i + 1] + lost[i:i + 1]
    return out


def sayFor(p):
    ev = getattr(p, 'personalityEvent', None) if p is not None else None
    if not isinstance(ev, dict):
        return None
    name, line = ev.get('playerName'), (ev.get('quote') or '').strip()
    if not name or not line:
        return None
    if len(line) > SAY_MAX_CHARS:
        line = line[:SAY_MAX_CHARS].rsplit(' ', 1)[0].rstrip(',;:') + '...'
    # (and his face for it, `sprites/faces.png`: his personality's good or bad one, owner 2026-12-06)
    return {'name': name, 'line': line, 'personality': ev.get('personality'),
            'mood': 'bad' if ev.get('polarity') == 'negative' else 'good'}


def playRow(game, p):
    """The reel's row for a play (`build_reel.py`), from the play itself."""
    return {'quarter': getattr(p, 'quarter', 0), 'timeRemaining': getattr(p, 'timeRemaining', ''), 'down': getattr(p, 'down', 0),
            'distance': getattr(p, 'yardsTo1st', 0), 'toGo': getattr(p, 'trueToGo', None), 'yardLine': getattr(p, 'yardLine', ''),
            'yardsToEndzone': getattr(p, 'yardsToEndzone', None),
            'playType': getattr(getattr(p, 'playType', None), 'name', ''), 'yardsGained': getattr(p, 'yardage', 0),
            'text': getattr(p, 'playText', ''),
            'playResult': p.playResult.value if getattr(p, 'playResult', None) else None,
            # ⚠️ A TRY IS NOT A TOUCHDOWN (owner, 2026-12-07: *"need some callouts for two-point conversions"*): one run into
            # the end zone read as one on the page (TOUCHDOWN!, a replay); it carries its points instead (2, or a 3-5 rung)
            'isTouchdown': bool(getattr(p, 'isTd', False)) and not getattr(p, 'conversionPoints', None),
            'conversionPoints': getattr(p, 'conversionPoints', None),
            'isTurnover': bool(getattr(p, 'isFumbleLost', False) or getattr(p, 'isInterception', False)),
            'home': getattr(p, 'homeTeamScore', None), 'away': getattr(p, 'awayTeamScore', None),
            'offense': getattr(getattr(p, 'offense', None), 'abbr', ''),
            'names': (game._involvedPlayerNames(p) if hasattr(game, '_involvedPlayerNames') else []),
            'playNumber': getattr(p, 'playNumber', None),
            **gradeOf(game, p)}


def gradeOf(game, p):
    """What the engine already graded the play (owner, 2026-12-07: *"is there any way we can have callouts for things that
    already exist on plays? like big WP moving plays, momentum building plays, clutch/choke?"*), for the broadcast's
    callouts: the game's momentum after it (`momentum`, -100..100, home positive; the page reads the site's flame stages
    off it), the home side's win probability before and after it when it was a big play (`wp`, `Game._isBigPlay`), and the
    players credited with rising or folding under the pressure (`clutch`, `choke`, `Game._evaluateClutchChoke`)."""
    out = {'momentum': round(float(getattr(game, 'momentum', 0.0) or 0.0), 1)}
    if getattr(p, 'isBigPlay', False) and getattr(p, 'homeWinProbability', None) is not None:
        after = float(p.homeWinProbability)
        out['wp'] = [round(after - float(getattr(p, 'homeWpa', 0.0) or 0.0)), round(after)]
    if getattr(p, 'isClutchPlay', False) and getattr(p, 'clutchPerformers', None):
        out['clutch'] = list(p.clutchPerformers)
    if getattr(p, 'isChokePlay', False) and getattr(p, 'chokePerformers', None):
        out['choke'] = list(p.chokePerformers)
    return out


# ⚠️ A SLOW-MOTION REPLAY OF THE MOMENT THAT MADE A BIG PLAY (owner, 2026-11-28: *"What would be cool is a slo mo replay of
# big plays. Ideally just partial replays of the most important moments"*; chose touchdowns, turnovers, big gains and sacks
# on third and fourth down, the live view's own zoom, a wipe in the key team's colours). Since 2026-12-07 the whole play at
# speed, slowed through the moment (see the end of `replayFor`). The moment is the event that
# decided it, read off the tape's own events -- the pick, the strip, the last move or broken tackle that sprang the carrier,
# else the catch, else the dive over the line or the burst through the hole -- `REPLAY_BEFORE` seconds ahead of it to
# `REPLAY_AFTER` past it, at `REPLAY_RATE`. The page plays it after the whistle's call-outs and the game waits for it
# (`filmSeconds`): about six seconds a replay, well inside the 45 minutes a game may take (owner, same day).
REPLAY_RATE = 0.35               # of real speed
REPLAY_FULL_RATE = 1.0          # ...and the rest of the play, snap to whistle
REPLAY_TAIL = 0.6                # seconds on past the whistle when the moment ends before it
REPLAY_BEFORE = 1.0              # seconds of play before the moment
REPLAY_AFTER = 0.8               # ...and after it
REPLAY_WIPE = 1.0                # the wipe in and the wipe out, together (the page's 2 x `RP_HALF`)
REPLAY_PAST = 1.2       # ...and on past the whistle into what the page draws after it (the fall, the pile), at most
REPLAY_BIG_GAIN = 25             # yards: a run or catch this long gets one
REPLAY_SPRINGS = ('move', 'grip broken', 'missed dive')   # the carrier beating a man


def replayFor(row):
    """The replay a play gets, or None: {t0, t1, rate, focus (actor index or -1 for the ball), side (the key team's
    film team), why, secs (what it adds to the gap)}."""
    f = row.get('film') or {}
    fr, ev, kind = f.get('frames') or [], f.get('events') or [], f.get('kind')
    if not fr or kind == 'kick':
        return None                              # field goals and tries have the kicker's camera instead
    team, off = f.get('team') or [], f.get('off', 0)
    dur = float(fr[-1][2])
    at = lambda e: float(fr[max(0, min(len(fr) - 1, int(e.get('f', 0))))][2])
    side = lambda k: team[k] if 0 <= k < len(team) else off
    whistle = next((e for e in reversed(ev) if e.get('kind') == 'whistle'), None)
    catch = next((e for e in ev if e.get('kind') == 'catch'), None)
    pick = catch if catch is not None and side(catch.get('who', -1)) != off else None
    td, turnover = bool(row.get('isTouchdown')), bool(row.get('isTurnover'))
    gain = row.get('yardsGained')
    big = kind in ('run', 'pass') and isinstance(gain, (int, float)) and gain >= REPLAY_BIG_GAIN
    sack = (whistle is not None and whistle.get('how') == 'sacked' and int(row.get('down') or 0) >= 3)
    if not (td or turnover or big or sack):
        return None
    moment, endAt = None, None
    if turnover:
        fum = next((e for e in ev if e.get('kind') == 'fumble'), None)
        rec = next((e for e in ev if e.get('kind') == 'recovery'), None)
        if pick is not None:
            moment = (at(pick), pick['who'], side(pick['who']), 'interception')
        elif fum is not None:
            k = rec['who'] if rec is not None else -1
            moment = (at(fum), -1, side(k) if k >= 0 else 1 - off, 'fumble')
            # ⚠️ ON TO THE MAN WHO FALLS ON IT (owner, 2026-11-29: *"when there's a fumble, the replay stops just as the
            # recoverer gets to the ball"*): the strip and then the recovery
            if rec is not None:
                endAt = at(rec) + REPLAY_AFTER
    if moment is None and sack and not td:
        k = whistle.get('by', whistle.get('who', -1))
        moment = (at(whistle) - 0.2, whistle.get('who', -1), 1 - off if kind in ('run', 'pass') else side(k), 'sack')
        endAt = at(whistle) + 1.0               # (the QB taken down: past the whistle, `REPLAY_PAST`)
    if moment is None:
        carrier = whistle.get('who', -1) if whistle is not None else -1
        key = side(carrier) if carrier >= 0 else off
        after = at(catch) if catch is not None else 0.0
        springs = [e for e in ev if e.get('kind') in REPLAY_SPRINGS and at(e) >= after - 1e-6
                   and (whistle is None or at(e) <= at(whistle))]
        if springs:
            e = springs[-1]
            moment = (at(e), carrier, key, 'move')
        elif catch is not None:
            moment = (at(catch), catch['who'], key, 'catch')
        else:
            dive = next((e for e in ev if e.get('kind') in ('dive for the line', 'stretch')), None)
            if dive is not None:
                moment = (at(dive), carrier, key, 'dive')
            elif td and whistle is not None:
                moment = (at(whistle) - 0.3, carrier, key, 'goal line')
            else:
                moment = (_burst(f, fr, carrier), carrier, key, 'burst')
    if moment is None or moment[0] is None:
        return None
    te, focus, who, why = moment
    # ⚠️ PAST THE WHISTLE (owner, 2026-11-29: a sack's replay *"ends just as the defender gets to the QB"*): the tape stops
    # at the whistle, and the man going down is the page's (`postGap`), so the replay runs on into it, `REPLAY_PAST` at most
    # ⚠️ THE WHOLE PLAY, SLOWED AT THE MOMENT (owner, 2026-12-07: *"the replay needs to be the entire play, not just a
    # snippet of the play"*): from the snap to the whistle and on into the fall (`REPLAY_PAST`), at `REPLAY_FULL_RATE`, and
    # through the moment that decided it (`s0`-`s1`) at `REPLAY_RATE`.
    s0 = max(0.0, te - REPLAY_BEFORE)
    s1 = min(dur + REPLAY_PAST, max(te + REPLAY_AFTER, endAt if endAt is not None else 0.0))
    if s1 - s0 < 0.6:
        return None
    t0, t1 = 0.0, max(s1, min(dur + REPLAY_PAST, dur + REPLAY_TAIL))
    secs = s0 / REPLAY_FULL_RATE + (s1 - s0) / REPLAY_RATE + (t1 - s1) / REPLAY_FULL_RATE + REPLAY_WIPE
    return {'t0': round(t0, 3), 't1': round(t1, 3), 'rate': REPLAY_RATE, 'full': REPLAY_FULL_RATE,
            's0': round(s0, 3), 's1': round(s1, 3), 'focus': focus, 'side': who, 'why': why, 'secs': round(secs, 3)}


def _burst(f, fr, carrier):
    """When the carrier gets three yards past the line (a long run with nothing in the tape to show for it)."""
    if carrier is None or carrier < 0:
        return None
    xs0, xs1 = fr[0][0], fr[-1][0]
    if not xs0 or not xs1 or len(xs0) <= carrier * 5 or len(xs1) <= carrier * 5:
        return None
    los = float(f.get('los', 0))
    fwd = 1.0 if float(xs1[carrier * 5]) >= float(xs0[carrier * 5]) else -1.0   # the way he went: a long gain is forward
    for row in fr:
        xs = row[0]
        if xs and len(xs) > carrier * 5 and (float(xs[carrier * 5]) - los) * fwd >= 30.0:
            return float(row[2]) + 0.4
    return None


# ⚠️ A PUNT TOUCHBACK ROLLS INTO THE END ZONE ON THE BROADCAST (owner, 2026-12-02: *"the ball never actually gets to the
# endzone on touchbacks, it always stops short, which is confusing"*). The engine decides the touchback the moment the rolling
# ball crosses the goal line (`punt._untouched`) and the tape ends there, the ball still bouncing on the line. The tape
# carries on here for the viewer only -- the ball on its last line, slowing, its bounce dying; the players easing up off
# their last speeds -- so the engine's play is untouched and the game still waits for the whole tape (`filmSeconds`).
TOUCHBACK_ROLL_SECONDS = 1.0
TOUCHBACK_ROLL_DECEL = 8.0       # yd/s^2 a bouncing, skidding ball loses
TOUCHBACK_EASE_SECONDS = 0.35    # how fast the players come off their speed, after the whistle


def rollIntoEndZone(row):
    """Extend a punt touchback's tape (in place) so the ball is seen to roll into the end zone."""
    f = row.get('film') or {}
    if f.get('kind') != 'punt' or 'touchback' not in (row.get('text') or '').lower():
        return
    fr = f.get('frames') or []
    if len(fr) < 2 or not fr[-1][1] or not fr[-2][1]:
        return
    b0, b1 = fr[-2][1], fr[-1][1]
    if b1[0] >= 1010:                     # tenths: already a yard into the end zone
        return
    dt = float(fr[-1][2]) - float(fr[-2][2])
    if dt <= 1e-6:
        return
    vx, vy = (b1[0] - b0[0]) / dt, (b1[1] - b0[1]) / dt
    sp = math.hypot(vx, vy)
    if sp < 1.0:
        return
    ux, uy = vx / sp, vy / sp
    p0, p1 = fr[-2][0], fr[-1][0]
    n = len(p1) // 5
    pv = [((p1[5 * k] - p0[5 * k]) / dt, (p1[5 * k + 1] - p0[5 * k + 1]) / dt) for k in range(n)]
    t0, x, y, z0 = float(fr[-1][2]), float(b1[0]), float(b1[1]), float(b1[2])
    steps = max(1, int(round(TOUCHBACK_ROLL_SECONDS / dt)))
    for j in range(1, steps + 1):
        t = j * dt
        # the ball: its speed bleeds off (tenths/s), and it never goes past the end line and a yard
        s = max(0.0, sp - TOUCHBACK_ROLL_DECEL * 10.0 * t)
        dist = (sp * sp - s * s) / (2.0 * TOUCHBACK_ROLL_DECEL * 10.0)
        bx, by = x + ux * dist, y + uy * dist
        if bx > 1110:
            bx, by = 1110, y + uy * (1110 - x) / max(1e-6, ux)
        bz = max(0.0, z0 * (1.0 - t / 0.4)) * abs(math.cos(math.pi * t / 0.2))
        # the players: off their last speed, easing to a stop
        ease = TOUCHBACK_EASE_SECONDS * (1.0 - math.exp(-t / TOUCHBACK_EASE_SECONDS))
        pos = list(p1)
        for k in range(n):
            pos[5 * k] = int(round(p1[5 * k] + pv[k][0] * ease))
            pos[5 * k + 1] = int(round(p1[5 * k + 1] + pv[k][1] * ease))
        fr.append([pos, [int(round(bx)), int(round(by)), int(round(bz)), int(round(bx)), int(round(by))], round(t0 + t, 3)])


# ⚠️ A REPLAY IS THE VIEWER'S, NOT THE GAME'S (owner, 2026-12-06: *"for replays, make it be optional. on a big play, show a
# replay button that allows the viewer to replay that play. the game continues on, and they can rejoin the live broadcast
# when they finish the replay"*). The game used to wait a replay's seconds after every big play (`filmSeconds`) while the
# page played it to everyone; now the page offers it, a viewer who takes it steps out of the broadcast and back, and the
# game does not wait for it.
REPLAY_IN_WAIT = False


def filmSeconds(items) -> float:
    """How long the film page takes to play these items to the whistle, and its walk-back after: the next snap waits for
    it (owner, 2026-10-20). Not any replay (`REPLAY_IN_WAIT`)."""
    secs = 0.0
    for it in items or []:
        fr = (it.get('film') or {}).get('frames') or []
        if fr:
            secs += float(fr[-1][2]) + POST_SECONDS + (float((it.get('replay') or {}).get('secs') or 0.0) if REPLAY_IN_WAIT else 0.0)
    return secs


# ── the Watch page (served by the API: `GET /api/games/{id}/watch`) ─────────────────────────────────────────────────
FILM_DIR = os.path.join(HERE, 'tools', 'viewer', 'film')
ASSET_DIR = os.path.join(FILM_DIR, 'out', 'assets')
# the stands cheering, by club (`art/bgs.py`): the page's bgs 6-17 the home fans (h), 18-29 the visitors' (a), two frames a level
CHEER_FILES = ['bg%d%s%d.webp' % (t, k, c) for k in ('h', 'a') for t in range(6) for c in (0, 1)]
ART_FILES = (['fx.json', 'fx.png'] + ['bg%d.webp' % t for t in range(6)] + CHEER_FILES
             + ['kick%d.webp' % t for t in range(6)] + ['kick0d.webp'] + ['kicktop%d.webp' % t for t in (3, 4, 5)])
_DRAWING = set()
_DRAW_SLOTS = None          # matchups drawn at a time (`DRAW_AT_ONCE`): a week's sixteen, then the next week's, are queued at once
DRAW_AT_ONCE = 3            # (`SeasonManager._drawWatchArt`); a draw is one process, and the game itself runs on two


def artReady(home, away) -> bool:
    d = os.path.join(ASSET_DIR, '%s_%s' % (home, away))
    return all(os.path.exists(os.path.join(d, f)) for f in ART_FILES)


def drawArt(home, away):
    """Draw a matchup's stadium and effects (`art/bgs.py`, `art/fxsheet.py`) in the background, once: about a minute and
    a half, so the first Watch page of a matchup draws its own plain field until it is done."""
    key = '%s_%s' % (home, away)
    if key in _DRAWING or artReady(home, away):
        return
    _DRAWING.add(key)
    import subprocess
    import threading

    global _DRAW_SLOTS
    if _DRAW_SLOTS is None:
        _DRAW_SLOTS = threading.Semaphore(DRAW_AT_ONCE)

    def run():
        try:
            with _DRAW_SLOTS:
                d = os.path.join(ASSET_DIR, key)
                for script in ('bgs.py', 'fxsheet.py'):
                    subprocess.run([sys.executable, os.path.join(FILM_DIR, 'art', script), home, away, d], check=True,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            logging.getLogger(__name__).exception('film: the art for %s was not drawn', key)
        finally:
            _DRAWING.discard(key)
    threading.Thread(target=run, daemon=True, name='film-art-' + key).start()


def artUrls(home, away, base='/api'):
    """A matchup's art as the Watch page loads it ({fx, bgs, kicks}), or None until it is drawn (`drawArt`). ⚠️ ALSO ON
    THE PAGE'S POLL (owner, 2026-11-29: *"many games dont have the stadium rendered"*): a page opened before its stadium
    was drawn kept the plain field for the whole game; now it takes the art when it is ready."""
    import json
    if not artReady(home, away):
        return None
    url = '%s/film/art/%s_%s/' % (base, home, away)
    d = os.path.join(ASSET_DIR, '%s_%s' % (home, away))
    fx = json.load(open(os.path.join(d, 'fx.json')))
    # ⚠️ EACH FILE'S URL CARRIES WHEN IT WAS DRAWN (2026-12-07, the sidelines redrawn): the art is served for a day
    # (`/api/film/art`), so a stadium drawn again under the same name stayed the old one in any browser that had it
    def v(f):
        try:
            return '%s%s?v=%d' % (url, f, int(os.path.getmtime(os.path.join(d, f))))
        except OSError:
            return url + f
    fx['image'] = v('fx.png')
    return {'fx': fx,
            'bgs': [v('bg%d.webp' % t) for t in range(6)] + [v(f) for f in CHEER_FILES],
            'kicks': [v(f) for f in ['kick%d.webp' % t for t in range(6)] + ['kick0d.webp'] + ['kicktop%d.webp' % t for t in (3, 4, 5)]]}


def watchPage(game, base='/api', poll=2.0) -> str:
    """The film page for a game in progress: the game so far, the art by URL when it is drawn, and live mode on."""
    import json
    _viewer()
    import build as B
    h, a = game.homeTeam.abbr, game.awayTeam.abbr
    reel = dict(game.filmHeader(), plays=list(getattr(game, 'filmItems', None) or []))
    page = open(os.path.join(FILM_DIR, 'film_views.html')).read()
    page = page.replace('__INTRO__', '')
    page = page.replace('__REEL__', json.dumps(reel, separators=(',', ':')).replace('</', '<\\/'))
    page = page.replace('__SPRITES__', B.sheet_json('players')).replace('__BALL__', B.sheet_json('ball')).replace('__FACES__', B.sheet_json('faces'))
    art = artUrls(h, a, base)
    if art:
        page = page.replace('__FX__', json.dumps(art['fx'])).replace('__BG__', json.dumps(art['bgs'])).replace('__KICK__', json.dumps(art['kicks']))
    else:
        drawArt(h, a)
        page = page.replace('__FX__', 'null').replace('__BG__', '[]').replace('__KICK__', '[]')
    page = page.replace('__DEMO__', '{}').replace('__CRESTS__', json.dumps(B.crests(reel)))
    page = page.replace('__LIVE__', json.dumps({'gameId': game.id, 'base': base, 'poll': poll}))
    page = page.replace('__KITS__', B.kits_json())
    return page
