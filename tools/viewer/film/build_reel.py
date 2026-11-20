"""A reel for the film page from a captured game: the drives named, in order, or the whole game (or list them with no drive numbers).
Usage: python build_reel.py game.json out.json [D1 D2 ... | all]"""
import json, sys, collections, gzip
d = json.load(open(sys.argv[1]))
H = d['home']['abbr']
tapes = collections.defaultdict(list)
for t in d['tapes']:
    tapes[t['_pid']].append(t)
drives, cur = [], []
for f in d['feed']:
    if cur and f['offense'] != cur[-1]['offense']:
        drives.append(cur); cur = []
    cur.append(f)
drives.append(cur)
if len(sys.argv) < 4 or sys.argv[3] == 'x' or not (sys.argv[3].isdigit() or sys.argv[3] == 'all'):
    print(d['home']['abbr'], d['away']['abbr'], d['final'])
    for i, dr in enumerate(drives):
        kinds = [t['kind'][7:] or 'pass' for f in dr for t in tapes.get(f['_pid'], [])]
        print(i, dr[0]['offense'], 'Q%d %s' % (dr[0]['quarter'], dr[0]['timeRemaining']), len(dr), ' '.join(f['playType'][:4] for f in dr),
              '| TD' if any(f['isTouchdown'] for f in dr) else '', '| kicks:', ' '.join(k for k in kinds if k in ('FieldGoal', 'Kickoff', 'Punt')))
    sys.exit()
RETURNS = ('resolveKickoff', 'resolvePunt')
KIND = {'resolve': 'pass', 'resolveRun': 'run', 'resolveKickoff': 'kickoff', 'resolvePunt': 'punt', 'resolveFieldGoal': 'kick'}
POS = {'qb': 'QB', 'rb': 'RB', 'hb': 'FB', 'wr1': 'WR', 'wr2': 'WR', 'te': 'TE', 'ol1': 'OL', 'ol2': 'OL', 'ol3': 'OL', 'ol4': 'OL', 'ol5': 'OL',
       'dl1': 'DL', 'dl2': 'DL', 'dl3': 'DL', 'dl4': 'DL', 'dl5': 'DL', 'de': 'DE', 'lb': 'LB', 'cb1': 'CB', 'cb2': 'CB', 's': 'S', 's2': 'S',
       'k': 'K', 'p': 'P', 'h': 'H', 'ls': 'LS', 'pr': 'R'}
HEAD_TURN_MIN = 30        # degrees: a head turned less than this off his hips is recorded as straight (`slim`)
SPOT_JUMP_YPS = 12.0     # yd/s: faster than any man runs, a carrier's step forward at the whistle is the spot (`slim`)


# ⚠️ THE TEAMS CHANGE ENDS EVERY QUARTER (owner, 2026-11-19: *"teams dont switch directions every quarter"*). The film had
# home attacking +x all game. Now home goes +x in the odd periods (Q1, Q3, and overtime's first) and -x in the even ones.
# The tape is in the offense's own frame, so this only moves where the page draws the play; which side has the ball is
# its own field, `off` (the page read it off `dir` before).
def attacks(offTeam, quarter):
    home = 1 if quarter % 2 else -1
    return home if offTeam == 0 else -home


def slim(t, f, every=2):
    slots = t['slots']; n = len(slots); per = len(t['frames'][0]) // n
    offTeam = 0 if f['offense'] == H else 1
    team = []
    for s in slots:
        isOff = t['sides'].get(s) == 'offense'
        if t['kind'] in RETURNS:
            isOff = not isOff
        team.append(offTeam if isOff else 1 - offTeam)
    # ⚠️ THE TAPE IS CENTRED ON THE BALL: the engine moves the sidelines for a hash snap, so the middle of the field is at
    # y = -hash (`fieldgoal.resolveFieldGoal`). Shifted here, a play sits on its real hash and a kick lines up with the posts.
    hy = round((t.get('hash') or 0.0) * 10)
    # ⚠️ THE SPOT IS NOT WHERE HE IS (owner, 2026-11-01, the BOS/BUF film, Q1 10:10: *"forward progress correctly spots the ball
    # to where they got to before getting pushed back, but at the tackle it snaps the ball carrier back up to the spot of
    # forward progress"*). Down, the engine moves the carrier to the farthest he got (`field_state` `pileBest`), so a man
    # driven back three yards jumped forward three in the whistle's frame. From the whistle on (and the frames just before it) he stays where he went down:
    # a step forward faster than `SPOT_JUMP_YPS` there is the spot, not him (the next snap is spotted from the play).
    tf = [list(fr) for fr in t['frames']]
    wh = next((e for e in t['events'] if e.get('kind') == 'whistle' and e.get('who') in slots), None)
    if wh is not None:
        ci = slots.index(wh['who'])
        for i in range(max(1, wh['t'] - 3), len(tf)):        # (he is moved to it a frame before the whistle is marked)
            dt = max(1e-3, t['clock'][i] - t['clock'][i - 1])
            x0, y0, x1, y1 = tf[i - 1][ci*per], tf[i - 1][ci*per+1], tf[i][ci*per], tf[i][ci*per+1]
            # ⚠️ EITHER WAY ALONG THE FIELD (owner, 2026-11-19, the CHI/PIT film, Q3 4:44: a punt returner driven back five
            # yards jumped back up to his forward progress as he went down). A returner's forward is -x on the tape, and
            # only a jump toward +x was caught.
            if abs(x1 - x0) / 10.0 > max(1.0, SPOT_JUMP_YPS * dt):
                tf[i][ci*per], tf[i][ci*per+1] = x0, y0
    # ⚠️ HIS HEAD, OFF HIS HIPS (owner, 2026-11-19: *"players heads need to be able to swivel based on where they are
    # looking"*). The tape's ninth number is where his eyes point (`export`, `field_state.lookOf`). Each frame carries a
    # fourth element, one per man: the head's turn off his facing in whole degrees, positive to his left, and 0 for a turn
    # under `HEAD_TURN_MIN` (most of the time), so the list stays small. The page turns the sprite's head with it (`headRow`).
    frames = []
    for i in range(0, len(t['frames']), every):
        fr, row, look = tf[i], [], []
        for s in range(n):
            x, y, face, spd, ax, ay, flags, other = fr[s*per:s*per+8]
            row.extend((x, y + hy, face, flags & (1 | 2 | 4 | 16 | 64), other))
            turn = ((fr[s*per+8] - face + 180) % 360) - 180 if per > 8 else 0
            look.append(turn if abs(turn) >= HEAD_TURN_MIN else 0)
        b = t['ball'][i]
        if b:
            b = [b[0], b[1] + hy, b[2], b[3], b[4] + hy]
        frames.append([row, b if b else None, round(t['clock'][i], 3)] + ([look] if any(look) else []))
    keep = ('catch', 'tackle', 'interception', 'sack', 'recovery', 'dropped', 'broken up', 'throw away', 'out of bounds', 'fair catch',
            'missed dive', 'diving tackle', 'grip broken', 'pump fake', 'goes up', 'stretch', 'rakes at it', 'dive for ball',
            'dive for the line', 'reaches', 'kneel',
            'whistle', 'fumble')
    MOVES = ('juke', 'stiff arm', 'spin', 'hurdle')                    # the runner's moves the page draws (not releases, double moves)
    # a great catch rides the catch (`field_state.GREAT_CATCH_CHANCE`); a ball he went and got and lost rides the drop
    greatBy = {e.get('who') for e in t['events'] if e.get('kind') == 'catch how' and e.get('great')}
    # a drop or a breakup that somebody then caught or picked off was a tip, not the end of it (`initiative._liveTip`)
    lastTake = max((e['t'] for e in t['events'] if e.get('kind') in ('catch', 'interception')), default=-1)
    # a catch hit loose while he is still securing it (`field_state.jarOnContact`): the frame it comes out, on the catch
    jarAt = {}
    for c in (e for e in t['events'] if e.get('kind') == 'catch'):
        j = next((e for e in t['events'] if e.get('kind') == 'broken up' and e.get('how') == 'hit' and e['t'] >= c['t']
                  and e.get('on') == c.get('who')), None)
        if j is not None:
            jarAt[c['t']] = j['t']
    ev = [dict({'f': e['t'] // every, 'kind': e['kind'], 'who': slots.index(e['who']) if e.get('who') in slots else -1},
               **({'move': e['move']} if e['kind'] == 'move' else {}),
               **({'great': 1} if e['kind'] == 'catch' and e.get('who') in greatBy else {}),
               **({'effort': 1} if e['kind'] == 'dropped' and e.get('effort') else {}),
               **({'batted': 1} if e['kind'] == 'broken up' and e.get('how') == 'batted' else {}),
               **({'loose': jarAt[e['t']] // every} if e['kind'] == 'catch' and e['t'] in jarAt else {}),
               **({'jar': 1} if e['kind'] == 'broken up' and e['t'] in jarAt.values() else {}),
               **({'tip': 1} if e['kind'] in ('dropped', 'broken up') and e['t'] < lastTake else {}),
               **({'off': e['off']} if e['kind'] in ('catch', 'dropped', 'reaches') and e.get('off') else {}),   # where the ball met him (`export.Tape.reach`)
               # ...and a defender's hands on a ball he knocked away (`export.Tape.handsOn`: `reachWho` is the man the hands are)
               **({'off': e['off']} if e['kind'] == 'broken up' and e.get('off') and e.get('reachWho') == e.get('who') else {}),
               **({'how': e['how'], 'by': slots.index(e['by']) if e.get('by') in slots else -1,
                   'hands': [slots.index(h) for h in e.get('hands', []) if h in slots]} if e['kind'] == 'whistle' and 'how' in e else {}))
          for e in t['events'] if e.get('kind') in keep or (e.get('kind') == 'move' and e.get('move') in MOVES)]
    names = {str(slots.index(s)): nm for s, nm in (t.get('names') or {}).items() if s in slots}
    pos = [POS.get(s, '') for s in slots]
    if t['kind'] == 'resolveKickoff':
        pos = ['R' if s == 'pr' else ('K' if s == 'k' else '') for s in slots]
    # a fake punt or field goal is a play from scrimmage out of a kick formation: a pass if he threw it, a run if not
    kind = KIND.get(t['kind']) or ('pass' if any(e.get('kind') == 'throw' for e in t['events']) else 'run')
    # ⚠️ THE BALL SITS ON THE TEE UNTIL IT IS KICKED (owner, 2026-11-02: *"on kickoffs, theres no ball sitting on a tee, the
    # kicker kicks at nothing and then the ball flies"*). The engine makes the ball at the kick (`kickoff.kickDeep` and the
    # onside and squib balls start at the tee, (tee, 0)), so the tape has none before it. A kick off the tee is one where the
    # kicker reached the tee by the kick; a free kick punted from the hand after a safety is not, and gets no tee.
    tee = None
    if t['kind'] == 'resolveKickoff' and 'k' in slots:
        i0 = next((i for i, b in enumerate(t['ball']) if b), None)
        if i0:
            kx, ky = t['frames'][i0 - 1][slots.index('k')*per:slots.index('k')*per+2]
            if ((kx - t['los'])**2 + ky**2) ** 0.5 <= 20:          # tenths: within two yards of the tee
                tee = [t['los'], hy, round(t['clock'][i0], 3)]   # where, and when the ball first leaves it
    return {'kind': kind, 'team': team, 'pos': pos, 'slots': slots, 'los': t['los'], 'dir': attacks(offTeam, f['quarter']), 'off': offTeam,
            'frames': frames, 'events': ev, 'names': names, **({'hangFlag': True} if t.get('hangFlag') else {}),
            **({'tee': tee} if tee else {})}
SCRIMMAGE = ('resolve', 'resolveRun')
def nextSnap(f):
    """Where the game snapped next, when its next play is from scrimmage: a reel skips plays, so the page cannot tell from
    the reel alone where the men should gather after a dead ball (a touchback, an incompletion)."""
    i = d['feed'].index(f)
    if i + 1 >= len(d['feed']):
        return None
    f2 = d['feed'][i + 1]
    ts = tapes.get(f2['_pid'], [])
    if not ts or ts[0]['kind'] not in SCRIMMAGE:
        return None
    if f2['quarter'] != f['quarter']:
        return None                                                    # the teams change ends: no walk up to the next line
    return {'los': ts[0]['los'], 'dir': attacks(0 if f2['offense'] == H else 1, f2['quarter'])}
# each club's players and their ratings (`roster.py`): from the capture, or for a game captured before it kept them, from
# the league database as it is now
if not (d['home'].get('roster') and d['away'].get('roster')):
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import roster as RO
    found = RO.fromDatabase([d['home']['abbr'], d['away']['abbr']], os.getcwd())
    for side in ('home', 'away'):
        d[side].setdefault('roster', found.get(d[side]['abbr']))
out = {'home': d['home'], 'away': d['away'], 'plays': []}
A = d['away']['abbr']
# ⚠️ A HALF OR AN OVERTIME PERIOD OPENS WITH A KICKOFF (owner, 2026-10-23), AND THE CAPTURE FILES A TAPE UNDER THE PLAY THE GAME
# HELD WHEN IT RAN: the opening kick under no play at all (so it was dropped), the second half's under the last play of the
# second quarter (so it read "Q2 0:00" in that play's team colours). A kickoff whose next play is in a later period is that
# period's opening kick: its quarter, its full clock, kicked by the side that does not snap next.
def periodNext(f):
    i = d['feed'].index(f)
    nx = d['feed'][i + 1] if i + 1 < len(d['feed']) else None
    return nx if nx is not None and nx['quarter'] != f['quarter'] else None
def periodClock(q):
    return '10:00' if q >= 5 else '15:00'
opening = [t for t in d['tapes'] if t['kind'] == 'resolveKickoff' and t['_pid'] not in {x['_pid'] for x in d['feed']}]
for f in ([f for dr in drives for f in dr] if sys.argv[3] == 'all' else [f for n in sys.argv[3:] for f in drives[int(n)]]):
    if f is d['feed'][0] and opening:                                  # the opening kickoff: before any play, so under none
        f0 = dict(f, quarter=1, timeRemaining='15:00', offense=A if f['offense'] == H else H, home=0, away=0, names=[])
        s0 = slim(opening[0], f0)
        first = tapes.get(f['_pid'], [])                                  # where the game snaps after it: the first play
        s0['next'] = {'los': first[0]['los'], 'dir': attacks(0 if f['offense'] == H else 1, 1)} if first and first[0]['kind'] in SCRIMMAGE else None
        r0 = {k: f0[k] for k in ('quarter', 'timeRemaining', 'down', 'distance', 'yardLine', 'yardsToEndzone',
                                 'playType', 'yardsGained', 'text', 'isTouchdown', 'isTurnover', 'home', 'away', 'offense', 'names')}
        r0.update(text='%s kicks off' % f0['offense'], playType='Kickoff', down=0, distance=0, yardsGained=None,
                  isTouchdown=False, isTurnover=False, before=[0, 0], playResult=None, film=s0)
        out['plays'].append(r0)
    ts = tapes.get(f['_pid'], [])
    for t in ts:
        nxp = periodNext(f) if t['kind'] == 'resolveKickoff' else None
        fk = dict(f, offense=A if nxp['offense'] == H else H, quarter=nxp['quarter']) if nxp else f
        s = slim(t, fk)
        s['next'] = nextSnap(f) if t is ts[-1] else None               # a field goal's next play is the kickoff in its own feed row
        row = {k: f[k] for k in ('quarter', 'timeRemaining', 'down', 'distance', 'yardLine', 'yardsToEndzone',
                                 'playType', 'yardsGained', 'text', 'isTouchdown', 'isTurnover', 'home', 'away', 'offense', 'names')}
        if f.get('toGo') is not None:
            row['toGo'] = f['toGo']                                    # the true distance to the line to gain (partial yards)
        # ⚠️ THE SCORE BEFORE THE PLAY TOO (owner, 2026-10-23: a safety *"doesnt look like a safety was scored"*): the feed's
        # score is the one after it, so the page showed the points from the snap and nothing changed when they were scored
        i = d['feed'].index(f)
        prev = d['feed'][i - 1] if i > 0 else None
        row['before'] = [prev['home'], prev['away']] if prev else [0, 0]
        row['playResult'] = f.get('playResult')
        if s['kind'] == 'kickoff':
            row.update(text='%s kicks off' % fk['offense'], playType='Kickoff', down=0, distance=0, yardsGained=None, offense=fk['offense'])
            if nxp:
                row.update(quarter=nxp['quarter'], timeRemaining=periodClock(nxp['quarter']))
            row.update(before=[f['home'], f['away']], playResult=None)  # the kick after a score: the points are on the board
        row['film'] = s
        if f.get('stats'):
            row['stats'] = f['stats']                                   # every player's game line after this play (`capture.py`)
        out['plays'].append(row)
raw = json.dumps(out, separators=(',', ':')).encode()
open(sys.argv[2], 'wb').write(raw)
for p in out['plays']:
    print('%-8s %s %s&%s %s' % (p['film']['kind'], p['offense'], p['down'], p['distance'], p['text'][:90]))
print('items %d | %.0f KB raw, %.0f KB gz' % (len(out['plays']), len(raw) / 1024, len(gzip.compress(raw)) / 1024))
