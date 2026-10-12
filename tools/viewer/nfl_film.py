"""The NFL Film: real head-on first contacts from the tracking, each followed by the sim's replay of the same moment,
in the Drill Room's page (owner, 2026-10-11: *"build the NFL film"*).

The NFL's head-on first man comes off the runner about a third of the time whatever the tracking factors say -- the
courses, his speed into him, how square he is, the runner's move just before, a blocker on him
(`bdb_first_contact_hold.py`) -- where the sim's holds. This puts the plays in front of the eye: the head-on replay
moments (`bdb_approach_states.py`) where the moment's defender (`ss`) got within a yard of the carrier (`rb`), most of
them ones where the two then came apart, some where he stayed on him, every NFL player on the field drawn from the
tracking from the moment to a second past the whistle; then the same moment played by the sim (`drills.replayRep`,
every defender on the field). ⚠️ NFL TRACKING (BDB 2021, licensed): the page is for looking at locally -- it is
git-ignored, and is never committed or published.
Usage: python tools/viewer/nfl_film.py [--apart N] [--held N]  -> tools/viewer/nfl_film.html"""
import json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'nfl_reference'))

import pandas as pd                                     # noqa: E402
import export                                           # noqa: E402  (installs the tape on FieldState.step)
import drills as D                                      # noqa: E402
import field_state as FS                                # noqa: E402
from bdb_contact_break import D as BDB, CONTACT_YARDS   # noqa: E402
from bdb_headon_cut import toSim                        # noqa: E402
from bdb_first_contact_hold import APART_YARDS          # noqa: E402

STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/approach_states.jsonl'
AFTER_FRAMES = 10                                       # a second past the whistle
_W = pd.read_csv(os.path.join(BDB, 'players.csv'), usecols=['nflId', 'weight'])
WEIGHT = {int(r.nflId): int(float(r.weight)) for r in _W.itertuples() if str(r.weight).replace('.', '').isdigit()}
KEYS = ('speed', 'agility', 'power', 'instinct', 'vision', 'discipline', 'creativity', 'xFactor', 'tackling',
        'blocking', 'hands', 'reach')


def _contact(car, dfd, start, end):
    """(first contact frame, came apart?) for the moment's defender, as `bdb_first_contact_hold.py` reads it."""
    first = None
    for f in range(start, end + 1):
        if f not in car.index or f not in dfd.index:
            continue
        d = math.hypot(car.loc[f]['x'] - dfd.loc[f]['x'], car.loc[f]['y'] - dfd.loc[f]['y'])
        if first is None and d <= CONTACT_YARDS:
            first = f
        elif first is not None and d > APART_YARDS and f < end:
            return first, True
    return first, False


def _nflTape(p, s, start, end, left, first, apart):
    """The tracking from the moment on, as a Drill Room play."""
    ppl = p[p['nflId'].notna()]
    car = ppl[ppl['nflId'] == s['carrier']]
    off = car['team'].iloc[0]
    slots, ids, info, taken = [], [], {}, {'rb', 'ss'}
    for nid, g in ppl.groupby('nflId'):
        r0 = g.iloc[0]
        pos = str(r0['position'])
        if nid == s['carrier']:
            slot = 'rb'
        elif nid == s['defender']:
            slot = 'ss'
        elif r0['team'] != off:
            slot = D._replaySlot(pos, taken)
        else:
            base, k = pos.lower() if pos == pos else 'o', 1
            while '%s%d' % (base, k) in taken:
                k += 1
            slot = '%s%d' % (base, k)
        taken.add(slot)
        slots.append(slot)
        ids.append(nid)
        info[slot] = {'side': FS.OFFENSE if r0['team'] == off else FS.DEFENSE, 'mass': WEIGHT.get(int(nid), 0),
                      'dummy': False,
                      'job': pos, 'wrap': '', 'shows': '', 'gap': '', 'man': None, 'name': str(r0['displayName']),
                      **{k: 0.0 for k in KEYS}}
    order = sorted(range(len(slots)), key=lambda i: slots[i])
    slots, ids = [slots[i] for i in order], [ids[i] for i in order]
    by = {nid: g.set_index('frameId') for nid, g in ppl.groupby('nflId')}
    frames, clock, last = [], [], {}
    for f in range(start, min(end + AFTER_FRAMES, int(ppl['frameId'].max())) + 1):
        row = []
        for slot, nid in zip(slots, ids):
            t = by[nid]
            if f not in t.index:
                row.extend(last.get(slot, (0, 0, 0, 0, export.NONE, export.NONE, 0, -1, 0)))   # a dropped frame
                continue
            r = t.loc[f]
            dr = float(r['dir']) if r['dir'] == r['dir'] else 0.0
            q = toSim(float(r['x']), float(r['y']), dr, float(r['s']), float(r['o']), left)
            face = math.degrees(math.atan2(q['fy'], q['fx'])) if q['fx'] is not None else 0.0
            last[slot] = (round(q['x'] * 10), round(q['y'] * 10), round(face), round(float(r['s']) * 10),
                          export.NONE, export.NONE, 16 if (slot == 'rb' and f <= end) else 0, -1, round(face))
            row.extend(last[slot])
        frames.append(row)
        clock.append(round((f - start) / 10.0, 2))
    events = []
    if s['ended'] == 'tackle' and s['made']:
        events.append({'t': end - start, 'kind': 'tackle', 'who': 'ss'})
    elif s['ended'] == 'out_of_bounds':
        events.append({'t': end - start, 'kind': 'outOfBounds', 'who': 'rb'})
    result = {'drill': 'nfl', 'situation': s['kind'], 'outcome': 'nfl', 'apart': apart,
              'contactAt': round((first - start) / 10.0, 1), 'nflEnded': s['ended'], 'nflMade': bool(s['made']),
              'nflYards': round(s['yards'], 1) if s.get('yards') is not None else None, 'week': s['week'],
              'gameId': s['gameId'], 'playId': s['playId'], 'who': 'rb'}
    return {'kind': 'drill', 'band': 'nfl', 'seed': 0, 'result': result, 'slots': slots, 'los': 0, 'info': info,
            'defenseCall': None, 'protection': None, 'hash': 0.0, 'clock': clock, 'frames': frames,
            'ball': [None] * len(frames), 'events': events, 'perception': {}}


def _simTape(s):
    """The same moment played by the sim, taped like any drill."""
    tape = export.Tape()
    export._TAPE[0] = tape
    try:
        r = D.replayRep(s, mark=tape.mark, everyone=True)
    finally:
        export._TAPE[0] = None
    out = r['outcome'] if r['outcome'] in ('tackle', 'out') else 'missed'
    result = {'drill': 'replay', 'situation': s['kind'], 'outcome': out, 'yards': r['yards'], 'seconds': r['seconds'],
              'madeBy': r['by'], 'defenders': 1 + len(s.get('others') or []), 'who': 'rb',
              'nflEnded': s.get('ended'), 'nflYards': round(s['yards'], 1) if s.get('yards') is not None else None,
              'nflMade': bool(s.get('made')), 'gameId': s['gameId'], 'playId': s['playId']}
    return tape.payload({'kind': 'drill', 'band': out, 'seed': 0, 'result': result})


def main(nApart=20, nHeld=8):
    want = {}
    for line in open(STATES):
        s = json.loads(line)
        if s['kind'] == 'headon' and s['drive'] >= 1.0 and s['contact']:
            want.setdefault(s['week'], {}).setdefault((s['gameId'], s['playId']), []).append(s)
    picked = {'apart': [], 'held': []}
    for w in sorted(want):
        if len(picked['apart']) >= nApart and len(picked['held']) >= nHeld:
            break
        df = pd.read_csv(os.path.join(BDB, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'dir', 'o', 'event', 'nflId', 'displayName', 'frameId', 'gameId',
                                  'playId', 'team', 'position', 'playDirection'])
        for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
            if (gid, pid) not in want[w]:
                continue
            ev = p[p['event'].notna()]
            endEv = ev[ev['event'].isin(['tackle', 'out_of_bounds', 'touchdown'])]
            if endEv.empty:
                continue
            end = int(endEv['frameId'].min())
            for s in want[w][(gid, pid)]:
                car = p[p['nflId'] == s['carrier']].set_index('frameId')
                dfd = p[p['nflId'] == s['defender']].set_index('frameId')
                start = end - int(round(s['seconds'] * 10))
                first, apart = _contact(car, dfd, start, end)
                if first is None:
                    continue
                key = 'apart' if apart else 'held'
                if len(picked[key]) >= (nApart if apart else nHeld):
                    continue
                left = str(car['playDirection'].iloc[0]) == 'left'
                picked[key].append((s, _nflTape(p, s, start, end, left, first, apart)))
    plays = []
    for n, (s, nfl) in enumerate(picked['apart'] + picked['held'], 1):
        sim = _simTape(s)
        nfl['seed'] = sim['seed'] = n                    # the pair's number, shown on both
        plays.append(nfl)
        plays.append(sim)
    counts = {}
    for p in plays:
        counts[('drill', p['band'])] = counts.get(('drill', p['band']), 0) + 1
    doc = {'v': 2, 'step': FS.STEP_SECONDS, 'pool': len(plays), 'drills': True, 'paired': True,
           'gaps': [[g, FS.frontGapY(g)] for g in FS.FRONT_GAP_LADDER],
           'counts': [{'kind': k, 'band': b, 'n': n} for (k, b), n in sorted(counts.items())], 'plays': plays}
    data = json.dumps(doc, separators=(',', ':')).replace('</', '<\\/')
    page = open(os.path.join(HERE, 'page.html')).read()
    html = page.replace('/*__PLAYS__*/null', data).replace('<title>Film Room</title>', '<title>NFL Film</title>', 1)
    out = os.path.join(HERE, 'nfl_film.html')
    with open(out, 'w') as fh:
        fh.write(html)
    print('%d NFL plays (%d came apart, %d held) + their sim replays -> %s (%.1f MB)'
          % (len(picked['apart']) + len(picked['held']), len(picked['apart']), len(picked['held']), out,
             os.path.getsize(out) / 1e6))


if __name__ == '__main__':
    get = lambda flag, d: int(sys.argv[sys.argv.index(flag) + 1]) if flag in sys.argv else d
    main(get('--apart', 20), get('--held', 8))
