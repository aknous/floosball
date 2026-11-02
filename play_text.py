"""The play-by-play for a snap the physical field played, written from what the field recorded.

⚠️ EVERY PHRASE IS A FACT THE FIELD RECORDED (owner, 2026-10-26: *"I think we need to do a total re-work of the play
text"*). `Game.formatPlayText` was written for the legacy engine and kept narrating that engine's own labels after the
physical field took over the snaps: the "screen" and "crossing routes" flavor was rolled apart from the concept the field
ran (of 16 plays in one game reading "sets up a screen", 3 were screens, and two real screens read "crossing routes"), a
play-action fake was announced that the field never ran, a counter was called that the field plays as an inside run, and
the incompletion was guessed from the legacy openness scale. Here the sentence comes from the record
`physical_resolver` keeps (`play._physical['rec']`): the concept, the route the target ran, the arrival (`catchNote`), the
field's move log (moves, missed tackles, the pocket, a slide), who made the tackle and where the runner crossed the line.

Plain broadcast (owner's pick): one factual sentence, full names (the highlighter matches them,
`Game._involvedPlayerNames`), extras after a semicolon. No randomness: the text rolls nothing, so a game plays the same
whether or not anybody reads it.

Physical games only (owner): the legacy engine keeps its own text until it is retired.
"""
import live_field as _lf
import routes as _routes

_OFFENSE_SLOTS = ('qb', 'rb', 'wr1', 'wr2', 'te')

# a beaten tackler, as the carrier's clause says it (`field_state.CARRIER_MOVES`; 'power' is a surge through him)
_MOVE_ING = {'juke': 'juking', 'spin': 'spinning away from', 'stiff arm': 'stiff-arming', 'hurdle': 'hurdling',
             'truck': 'trucking', 'power': 'running through'}
_COUNT = {2: 'two', 3: 'three', 4: 'four'}
_MAX_NAMED_BEATS = 3     # past this many, the clause counts them: "breaking five tackles"

# ⚠️ THE FIELD'S "LEFT" IS THE OFFENSE'S RIGHT AS THE FILM DRAWS IT. The gaps put 'left' at negative y
# (`field_state.GAPS`), and the film page draws y as Z = -dir * y with Z growing toward the near sideline, which puts
# negative y on the offense's right hand whichever way it is going. The text follows the film -- what a reader can check.
_MIDDLE_YARDS = 1.5      # crossing within this of the ball: up the middle (the field's B gaps sit at 0.76)
_TACKLE_YARDS = 3.8      # ...within this: off tackle (the C gaps at 2.31); beyond it, around the end (D at 5.18)


def _name(play, slot):
    """The player at a field slot, or None for a man with no name (the linemen, the second safety, the fullback)."""
    if not slot:
        return None
    if slot in _OFFENSE_SLOTS:
        team, key = getattr(play, 'offense', None), slot
    else:
        team, key = getattr(play, 'defense', None), _lf.DEFENSE_FROM_ROSTER.get(slot)
    p = (getattr(team, 'rosterDict', None) or {}).get(key) if key else None
    return getattr(p, 'name', None)


def _yards(n):
    n = int(n)
    if n == 0:
        return 'for no gain'
    s = '' if abs(n) == 1 else 's'
    return f'for {n} yard{s}' if n > 0 else f'for a loss of {-n} yard{s}'


def _screenYards(n):
    n = int(n)
    if n == 0:
        return 'goes for no gain'
    s = '' if abs(n) == 1 else 's'
    return f'gains {n} yard{s}' if n > 0 else f'loses {-n} yard{s}'


def _routeLabel(rec):
    """What the target ran, in words: the route tree's own label, a double move named for the move it became."""
    route = rec.get('route')
    target = rec.get('target')
    if route and any(c == target and m == 'double move' for c, _t, m in rec.get('moveLog') or ()):
        route = _routes.DOUBLE_MOVES.get(route, route)
    return ((_routes.ROUTE_TREE.get(route) or {}).get('label')) if route else None


def _onRoute(label):
    if not label:
        return ''
    return ' in the flat' if label == 'flat' else f' on the {label}'


def _passerLead(rec):
    """What the passer did before he threw, as verbs (`field.moveLog` and the concept): the fake, the roll, stepping
    up, an escape, a pump fake."""
    out = []
    if rec.get('playAction'):
        out.append('fakes the handoff')
    if rec.get('rollout'):
        out.append('rolls right')            # both rollouts go right, away from the tight end (`PASS_CONCEPTS`)
    for c, _t, m in rec.get('moveLog') or ():
        if c != 'qb':
            continue
        verb = {'step up': 'steps up', 'escape': 'escapes the rush', 'pump fake': 'pump-fakes'}.get(m)
        if verb and verb not in out:
            out.append(verb)
    return out


def _joinAnd(items):
    return items[0] if len(items) == 1 else ', '.join(items[:-1]) + ' and ' + items[-1]


def _beats(play, rec, carrier):
    """What the ball carrier did to the tacklers, in order, as a clause in his own sentence: ', juking X and
    stiff-arming another'. A diving tackle a NAMED man missed is his doing, not the carrier's, and goes in `_misses`."""
    preds, slipped, nameless = [], 0, 0
    for c, t, m in rec.get('moveLog') or ():
        if c != carrier:
            continue
        if m in _MOVE_ING:
            tn = _name(play, t)
            if tn is None:
                tn = 'another' if nameless else 'a defender'
                nameless += 1
            preds.append(f'{_MOVE_ING[m]} {tn}')
        elif m == 'missed dive' and _name(play, t) is None:
            slipped += 1
    if slipped:
        preds.append('slipping a diving tackle' if slipped == 1 else
                     f'slipping {_COUNT.get(slipped, slipped)} diving tackles')
    total = len(preds) + max(0, slipped - 1)
    if not preds:
        return ''
    if total > _MAX_NAMED_BEATS:
        return f', breaking {_COUNT.get(total, total)} tackles'
    return ', ' + _joinAnd(preds)


def _misses(play, rec, carrier):
    """Named defenders who dove at the ball carrier and missed, after a semicolon: '; X missed a diving tackle'."""
    names = []
    for c, t, m in rec.get('moveLog') or ():
        tn = _name(play, t) if c == carrier and m == 'missed dive' else None
        if tn and tn not in names:
            names.append(tn)
    if not names:
        return ''
    return '; ' + _joinAnd(names) + (' missed a diving tackle' if len(names) == 1 else ' missed diving tackles')


def _extras(play, rec, carrier):
    return _misses(play, rec, carrier)


def _ending(play, rec, carrier):
    """How the carry ended: a fumble, a score, out of bounds, a slide or the tackle -- ', tackled by X'."""
    if getattr(play, 'isFumble', False):
        forced = getattr(getattr(play, 'forcedFumbleBy', None), 'name', None)
        if getattr(play, 'isFumbleLost', False):
            d = getattr(getattr(play, 'defense', None), 'abbr', 'the defense')
            return f', {forced} forces a fumble, {d} recover' if forced else f', fumbles, {d} recover'
        # ⚠️ WHO HAS IT, NOT "HE RECOVERS IT" (owner, 2026-10-29, film g31 Q1 0:26: a dropped pitch the quarterback fell
        # on read as the back recovering his own fumble). The man who came up with it, named when he is not the man who
        # fumbled; a lineman has no name in the box score, so it is his team's ball.
        by, got = getattr(play, 'fumbleBySlot', None), getattr(play, 'fumbleRecoveredSlot', None)
        if got and got != by:
            off = getattr(play, 'offense', None)
            who = getattr(getattr(off, 'rosterDict', {}).get(got), 'name', None) if off is not None else None
            return f', fumbles, {who} recovers' if who else f", fumbles, {getattr(off, 'abbr', 'the offense')} recover"
        return ', fumbles but recovers it'
    stretched = any(c == carrier and m == 'stretch' for c, _t, m in rec.get('moveLog') or ())
    if rec.get('touchdown'):
        return ', stretching the ball across the goal line' if stretched else ''
    tackler = _name(play, rec.get('tackledBy'))
    trip = any(c == carrier and m == 'trip tackle' for c, _t, m in rec.get('moveLog') or ())
    if rec.get('outOfBounds'):
        end = f', pushed out of bounds by {tackler}' if tackler else ', out of bounds'
    elif rec.get('slid'):
        end = ', then slides'
    elif tackler:
        # a man he beat who got back to him (`MOVE_LEAVES_A_SECOND_TRY`): true, and read as a typo when named twice
        beatHim = any(c == carrier and _name(play, t) == tackler and m in _MOVE_ING for c, t, m in rec.get('moveLog') or ())
        end = (', who recovers to make the tackle' if beatHim else
               f', tripped up by {tackler}' if trip else f', tackled by {tackler}')
    else:
        end = ''
    return (', stretching for extra yardage' if stretched else '') + end + _inches(play)


# ⚠️ INCHES (owner, 2026-10-28: *"in football theres the possibility of 'inches'"*): a physical game keeps where the ball
# and the line to gain really are (`Game._partialYards`), so a carry that ends under half a yard either side of the line
# says so. Read off the spot the play started from (`physical_resolver._settle`) and the distance it was snapped at.
INCHES = 0.5


def _inches(play):
    before, after = getattr(play, '_trueSpotBefore', None), getattr(play, '_trueSpotAfter', None)
    toGo = getattr(play, 'trueToGo', None)
    if before is None or after is None or toGo is None or after <= 0.0:
        return ''
    if getattr(play, 'yardsTo1st', None) == 'Goal':
        return ', inches short of the goal line' if after < INCHES else ''
    margin = (before - after) - toGo
    if -INCHES < margin < 0.0:
        return ', inches short of the marker'
    if 0.0 <= margin < INCHES:
        return ', moving the chains by inches'
    return ''


def _catchHow(rec):
    note = rec.get('catchNote') or {}
    if note.get('kind') != 'catch how':
        return ''
    tags = str(note.get('how') or '').split()
    style = next((t for t in ('diving', 'leaping') if t in tags), None)
    great = bool(note.get('great'))            # one he had little chance to hold (`field_state.GREAT_CATCH_CHANCE`)
    if 'toe tap' in str(note.get('how') or ''):
        return ', a great toe-tap catch on the sideline' if great else ', toe-tapping the sideline'
    if 'tipped' in tags:
        return ', caught off a deflection'
    if great:
        if style and 'contested' in tags:
            return f', a spectacular {style} catch in traffic'
        if style:
            return f', a spectacular {style} catch'
        return ', a great catch in traffic' if 'contested' in tags else ', a great catch'
    if style and 'contested' in tags:
        return f', a {style} catch in traffic'
    if style:
        return f', a {style} catch'
    if 'contested' in tags:
        return ', a contested catch'
    return ''


def _blitz(play, rec):
    """⚠️ THE BLITZ IS SAID WHEN IT GOT THERE (owner, 2026-11-02: *"do defenses blitz ever?"*): a man the protection was
    not told about came (`initiative.PlayState.blitzSent`), and the passer felt it -- sacked, hurried or flushed. A blitz
    the protection picked up changes nothing a reader sees, and the legacy text kept the same rule (`Game.formatPlayText`).
    The named man who came, else the package: an all-out blitz is said as one whoever led it."""
    sent = rec.get('blitzers') or ()
    if not sent or not (rec.get('outcome') in ('sack', 'scramble') or rec.get('pressured')):
        return ''
    if rec.get('blitz') == 'allOut':
        return 'All-out blitz! '
    who = next((n for n in (_name(play, b) for b in sent) if n), None)
    return f'{who} is blitzing! ' if who else 'Blitz! '


def _pass(play, rec):
    qb = _name(play, 'qb') or 'The quarterback'
    target = rec.get('target')
    rcv = _name(play, target) or 'his target'
    label = _routeLabel(rec)
    screen = label == 'screen'
    lead = _passerLead(rec)
    pressured = rec.get('pressured') and not lead
    outcome = rec.get('outcome')
    # the yards the play went for; a lost fumble's yardage is the net of the return, so the return goes back in (as the
    # legacy text does)
    yds = int(getattr(play, 'yardage', 0) or 0)
    if getattr(play, 'isFumbleLost', False):
        yds += int(getattr(play, 'returnYardage', 0) or 0)

    if outcome == 'sack':
        sacker = _name(play, rec.get('sackedBy'))
        by = f' by {sacker}' if sacker else ''
        if getattr(play, 'isFumble', False):
            return f'{qb} is sacked{by}' + _ending(play, rec, 'qb')
        return f'{qb} is sacked{by} {_yards(min(0, yds))}'
    if outcome == 'scramble':
        verb = 'escapes the rush and scrambles' if 'escapes the rush' in lead else 'scrambles'
        return f'{qb} {verb} {_yards(yds)}' + _beats(play, rec, 'qb') + _ending(play, rec, 'qb') + _extras(play, rec, 'qb')
    if outcome == 'throwaway' or not target:
        if lead:
            return f"{qb} {_joinAnd(lead + ['throws it away'])}"
        return ('Under pressure, ' if pressured else '') + f'{qb} throws it away'

    thing = label or 'pass'
    if outcome == 'complete' and rec.get('caughtBy') and rec.get('caughtBy') != target:
        # a tipped ball caught by somebody else (`initiative._liveTip`)
        catcher = rec.get('caughtBy')
        off = _name(play, (rec.get('catchNote') or {}).get('off')) or rcv
        main = f"{qb}'s pass to {rcv} deflects off {off} into the hands of {_name(play, catcher)} {_yards(yds)}"
        return main + _beats(play, rec, catcher) + _ending(play, rec, catcher) + _extras(play, rec, catcher)
    if outcome == 'complete':
        if label == 'checkdown':
            main = f'{qb} checks down to {rcv} {_yards(yds)}'
        elif screen and not lead:
            main = f"{qb}'s screen to {rcv} {_screenYards(yds)}"
        elif lead:
            main = f"{qb} {_joinAnd(lead + [f'hits {rcv}{_onRoute(label)} {_yards(yds)}'])}"
        else:
            main = f'{qb} hits {rcv}{_onRoute(label)} {_yards(yds)}'
        if pressured and not screen:
            main = 'Under pressure, ' + main
        return main + _catchHow(rec) + _beats(play, rec, target) + _ending(play, rec, target) + _extras(play, rec, target)

    # not caught: dropped, broken up, off target, picked -- what the field said happened at the arrival
    note = rec.get('catchNote') or {}
    kind = note.get('kind')
    if outcome == 'interception':
        d = _name(play, rec.get('interceptedBy'))
        how = str(note.get('how') or '') if kind == 'pick how' else ''
        tipped = _name(play, note.get('off')) if 'tipped' in how else None
        result = ((f'intercepted by {d}' if d else 'intercepted') + (f' off {tipped}\'s hands' if tipped else '')
                  + (', a diving pick' if 'diving' in how else '')
                  + (', stepping in front of it' if 'undercut' in how else ''))
    elif kind == 'dropped' and note.get('effort'):
        result = 'off his fingertips'          # he went and got it and could not hold on: no drop
    elif kind == 'dropped':
        result = 'dropped'
    elif kind == 'broken up':
        d = _name(play, note.get('by'))
        verb = {'hands': 'knocked away', 'hit': 'jarred loose', 'batted': 'batted down at the line'}.get(note.get('how'), 'broken up')
        result = f'{verb} by {d}' if d else verb
    elif kind == 'off target':
        result = 'off target'
    elif kind == 'feet out':
        # he came down with it, but not in bounds (`field_state.feetComeDown`)
        by = note.get('by')
        result = 'caught, but out of bounds' if by == target else f'caught out of bounds by {_name(play, by) or "the defense"}'
    else:
        result = 'incomplete'
    flat = thing == 'flat'                     # "a pass to X in the flat", never "the flat to X"
    if lead or pressured:
        aimed = f'to {rcv} in the flat' if flat else f"{'a' if thing == 'pass' else 'the'} {thing} to {rcv}"
        opener = (f"{qb} {_joinAnd(lead + [f'throws {aimed}'])}" if lead else f'Under pressure, {qb} throws {aimed}')
        if result == 'incomplete':
            return f'{opener}, incomplete'
        return f"{opener}, but it's {result}"
    aimed = f"{qb}'s pass to {rcv} in the flat" if flat else f"{qb}'s {thing} to {rcv}"
    if result == 'incomplete':
        return f'{aimed} falls incomplete'
    return f'{aimed} is {result}'


def _lane(rec):
    y = rec.get('crossY')
    if y is None:
        return ''
    side = 'right' if y < 0 else 'left'
    if abs(y) < _MIDDLE_YARDS:
        return 'up the middle'
    if abs(y) < _TACKLE_YARDS:
        return f'off {side} tackle'
    return f'around {side} end'


def _run(play, rec):
    carrier = rec.get('carrier') or 'rb'
    who = _name(play, carrier) or 'The ball carrier'
    yds = int(getattr(play, 'yardage', 0) or 0)
    if getattr(play, 'isFumbleLost', False):
        yds += int(getattr(play, 'returnYardage', 0) or 0)
    lane = _lane(rec)
    concept = rec.get('concept')
    if concept == 'sneak':
        main = f'{who} sneaks {_yards(yds)}'
    else:
        how = ('takes the reverse' if rec.get('handedFrom') else
               'takes the pitch' if concept == 'sweep' else
               'takes the draw' if concept == 'draw' else 'runs')
        if not lane and yds < 0:
            main = f'{who} is stopped in the backfield {_yards(yds)}' if how == 'runs' else \
                f'{who} {how} and is stopped in the backfield {_yards(yds)}'
        else:
            main = f'{who} {how}{" " + lane if lane else ""} {_yards(yds)}'
    return main + _beats(play, rec, carrier) + _ending(play, rec, carrier) + _extras(play, rec, carrier)


def describe(play):
    """The sentence for a snap the physical field played, or None when it did not play one (a legacy game, a kick, a
    kneel, a spike): the caller then writes its own."""
    phys = getattr(play, '_physical', None)
    rec = phys.get('rec') if isinstance(phys, dict) else None
    if not rec:
        return None
    try:
        return _blitz(play, rec) + _pass(play, rec) if rec.get('kind') == 'pass' else _run(play, rec)
    except Exception:
        return None                          # a narrator never ends the play: the legacy text stands in
