"""A reel for the film page from a captured game: the drives named, in order (or list them with no drive numbers).
Usage: python build_reel.py game.json out.json [D1 D2 ...]"""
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
if len(sys.argv) < 4 or sys.argv[3] == 'x' or not sys.argv[3].isdigit():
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
def slim(t, f, every=2):
    slots = t['slots']; n = len(slots); per = len(t['frames'][0]) // n
    offTeam = 0 if f['offense'] == H else 1
    team = []
    for s in slots:
        isOff = t['sides'].get(s) == 'offense'
        if t['kind'] in RETURNS:
            isOff = not isOff
        team.append(offTeam if isOff else 1 - offTeam)
    frames = []
    for i in range(0, len(t['frames']), every):
        fr, row = t['frames'][i], []
        for s in range(n):
            x, y, face, spd, ax, ay, flags, other = fr[s*per:s*per+8]
            row.extend((x, y, face, flags & (1 | 2 | 4 | 16), other))
        b = t['ball'][i]
        frames.append([row, b if b else None, round(t['clock'][i], 3)])
    keep = ('catch', 'tackle', 'interception', 'sack', 'recovery', 'dropped', 'broken up', 'throw away', 'out of bounds', 'fair catch',
            'missed dive', 'diving tackle', 'grip broken', 'pump fake', 'goes up', 'stretch', 'rakes at it', 'dive for ball')
    MOVES = ('juke', 'stiff arm', 'spin', 'hurdle')                    # the runner's moves the page draws (not releases, double moves)
    ev = [dict({'f': e['t'] // every, 'kind': e['kind'], 'who': slots.index(e['who']) if e.get('who') in slots else -1},
               **({'move': e['move']} if e['kind'] == 'move' else {}))
          for e in t['events'] if e.get('kind') in keep or (e.get('kind') == 'move' and e.get('move') in MOVES)]
    names = {str(slots.index(s)): nm for s, nm in (t.get('names') or {}).items() if s in slots}
    pos = [POS.get(s, '') for s in slots]
    if t['kind'] == 'resolveKickoff':
        pos = ['R' if s == 'pr' else ('K' if s == 'k' else '') for s in slots]
    return {'kind': KIND[t['kind']], 'team': team, 'pos': pos, 'slots': slots, 'los': t['los'], 'dir': 1 if offTeam == 0 else -1,
            'frames': frames, 'events': ev, 'names': names}
out = {'home': d['home'], 'away': d['away'], 'plays': []}
for f in [f for n in sys.argv[3:] for f in drives[int(n)]]:
    for t in tapes.get(f['_pid'], []):
        s = slim(t, f)
        row = {k: f[k] for k in ('quarter', 'timeRemaining', 'down', 'distance', 'yardLine', 'yardsToEndzone',
                                 'playType', 'yardsGained', 'text', 'isTouchdown', 'isTurnover', 'home', 'away', 'offense', 'names')}
        if s['kind'] == 'kickoff':
            row.update(text='%s kicks off' % f['offense'], playType='Kickoff', down=0, distance=0, yardsGained=None)
        row['film'] = s
        out['plays'].append(row)
raw = json.dumps(out, separators=(',', ':')).encode()
open(sys.argv[2], 'wb').write(raw)
for p in out['plays']:
    print('%-8s %s %s&%s %s' % (p['film']['kind'], p['offense'], p['down'], p['distance'], p['text'][:90]))
print('items %d | %.0f KB raw, %.0f KB gz' % (len(out['plays']), len(raw) / 1024, len(gzip.compress(raw)) / 1024))
