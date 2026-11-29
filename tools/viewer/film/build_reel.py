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
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from reelcore import RETURNS, KIND, POS, SCRIMMAGE, attacks, slim as _slim  # noqa: E402


def slim(t, f, every=2):
    return _slim(t, f['offense'], f['quarter'], H, every)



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
# ...and a roster captured before it carried personalities (the film's celebrations, 2026-11-27) gets them from there too
if not all(p.get('personality') for side in ('home', 'away') for p in (d[side].get('roster') or [])):
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import roster as RO
    found = RO.fromDatabase([d['home']['abbr'], d['away']['abbr']], os.getcwd())
    for side in ('home', 'away'):
        byName = {p['name']: p for p in found.get(d[side]['abbr']) or []}
        for p in d[side].get('roster') or []:
            if p['name'] in byName:
                p.setdefault('personality', byName[p['name']]['personality']); p.setdefault('discipline', byName[p['name']]['discipline'])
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
