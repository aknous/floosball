"""NFL Big Data Bowl 2023: how pass protection plays out, measured the way `sim_protection.py` measures
the sim. Reference only (see `bdb_scramble.py` for where the data lives and why it is not in the repo).

For every dropback, from the snap to its end (the throw, a sack, or the quarterback tucking it):
  * how long it lasted and how it ended, and how deep the quarterback was;
  * FIRST PRESSURE: the first time a rusher is within PRESSURE_YARDS of the quarterback -- when,
    whether that man lined up on the EDGE (outside the tackle) or INSIDE, whether he was blocked by
    anybody on the play, and where he came from relative to the quarterback: in FRONT, BESIDE him, or
    from BEHIND (bearing off straight downfield);
  * BLOCKS: each PFF-assigned blocker/rusher pair -- how long they stayed in contact (within
    CONTACT_YARDS), and when the rusher got past the blocker toward the quarterback, which shoulder.

Coordinates normalised so the offense moves toward +x; lateral positions measured from where the ball
was snapped. Usage: python tools/nfl_reference/bdb_protection.py [weeks]
"""
import csv, collections, math, os, sys, glob, json

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'
PRESSURE_YARDS = 2.0     # a rusher this close to the quarterback is pressuring him
CONTACT_YARDS = 1.5      # a blocker and his man this close are in contact
PATH_TIMES = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)
END_EVENTS = {'pass_forward', 'autoevent_passforward', 'qb_sack', 'qb_strip_sack', 'run'}

plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))}
pff = collections.defaultdict(dict)
for r in csv.DictReader(open(os.path.join(D, 'pffScoutingData.csv'))):
    pff[(r['gameId'], r['playId'])][r['nflId']] = r


def norm(r, los, by):
    x, y = float(r['x']), float(r['y'])
    if r['playDirection'] == 'left':
        x, y, los, by = 120.0 - x, 53.3 - y, 120.0 - los, 53.3 - by
    return x - los, y - by


def analyse(key, frames):
    p = plays.get(key)
    roles = pff.get(key)
    if p is None or not roles:
        return None
    ids = sorted(frames)
    ev = {f: next((r['event'] for r in frames[f] if r['event'] not in ('None', '')), None) for f in ids}
    snap = next((f for f in ids if ev[f] in ('ball_snap', 'autoevent_ballsnap')), None)
    if snap is None:
        return None
    end = next((f for f in ids if f > snap and ev[f] in END_EVENTS), None)
    if end is None:
        return None
    ball = next((r for r in frames[snap] if r['team'] == 'football'), None)
    if ball is None:
        return None
    # the line of scrimmage is where the ball was snapped (the play table's yard line is NA on some plays)
    los, by = float(ball['x']), float(ball['y'])
    pos = collections.defaultdict(dict)                 # nflId -> frame -> (x, y)
    for f in ids:
        if f < snap or f > end:
            continue
        for r in frames[f]:
            if r['nflId'] not in ('NA', ''):
                pos[r['nflId']][f] = norm(r, los, by)
    qbId = next((n for n, rr in roles.items() if rr['pff_role'] == 'Pass'), None)
    if qbId is None or qbId not in pos:
        return None
    rushers = [n for n, rr in roles.items() if rr['pff_role'] == 'Pass Rush' and n in pos]
    blockers = [n for n, rr in roles.items() if rr['pff_role'] == 'Pass Block' and n in pos]
    tackles = [pos[n][snap][1] for n, rr in roles.items()
               if rr['pff_role'] == 'Pass Block' and rr['pff_positionLinedUp'] in ('LT', 'RT') and snap in pos[n]]
    box = max((abs(y) for y in tackles), default=3.0)
    blockedBy = collections.defaultdict(list)
    for n in blockers:
        t = roles[n].get('pff_nflIdBlockedPlayer')
        if t and t != 'NA':
            blockedBy[t].append(n)
    endKind = {'qb_sack': 'sack', 'qb_strip_sack': 'sack', 'run': 'scramble'}.get(ev[end], 'throw')
    if p.get('passResult') == 'S':
        endKind = 'sack'          # a scramble that ended behind the line is a sack (the play-by-play's own call)
    out = {'secs': (end - snap) / 10.0, 'end': endKind, 'qbDepth': pos[qbId][end][0] if end in pos[qbId] else None}
    # first pressure
    for f in range(snap, end + 1):
        q = pos[qbId].get(f)
        if q is None:
            continue
        best = None
        for n in rushers:
            r = pos[n].get(f)
            if r is None:
                continue
            d = math.hypot(r[0] - q[0], r[1] - q[1])
            if d <= PRESSURE_YARDS and (best is None or d < best[0]):
                best = (d, n, r)
        if best is not None:
            _d, n, r = best
            bearing = math.degrees(math.atan2(abs(r[1] - q[1]), r[0] - q[0]))   # 0 = straight downfield of him
            y0 = pos[n].get(snap, r)[1]
            out['pressure'] = {'t': (f - snap) / 10.0,
                               'edge': abs(y0) > box,
                               'blocked': n in blockedBy,
                               'from': 'front' if bearing < 60 else ('side' if bearing <= 120 else 'behind'),
                               'bearing': bearing, 'who': n}
            sys.path.insert(0, os.path.dirname(__file__))
            from protection_report import respond
            qp = [((ff - snap) / 10.0, pos[qbId][ff]) for ff in range(snap, end + 1) if ff in pos[qbId]]
            rp = [((ff - snap) / 10.0, pos[n][ff]) for ff in range(snap, end + 1) if ff in pos[n]]
            bps = [[((ff - snap) / 10.0, pos[bb][ff]) for ff in range(snap, end + 1) if ff in pos[bb]] for bb in blockers]
            out['response'] = respond(qp, rp, (f - snap) / 10.0, box, bps)
            from protection_report import closeIn
            rps = [[((ff - snap) / 10.0, pos[rr][ff]) for ff in range(snap, end + 1) if ff in pos[rr]] for rr in rushers]
            out['close'] = closeIn(qp, rps, (f - snap) / 10.0)
            from protection_report import lastYard
            out['lastYard'] = lastYard(qp, rp, bps, (f - snap) / 10.0)
            break
    # blocks
    blocks = []
    for r in rushers:
        for b in blockedBy.get(r, ()):
            contact, first, beat = 0, None, None
            for f in range(snap, end + 1):
                bp, rp = pos[b].get(f), pos[r].get(f)
                if bp is None or rp is None:
                    continue
                if math.hypot(bp[0] - rp[0], bp[1] - rp[1]) <= CONTACT_YARDS:
                    contact += 1
                    if first is None:
                        first = f
                if first is not None and beat is None and rp[0] < bp[0] - 0.5:
                    beat = ('inside' if abs(rp[1]) < abs(bp[1]) else 'outside', (f - snap) / 10.0)
            if first is not None:
                from protection_report import firstLevel, afterLevel
                _p = lambda who: [((ff - snap) / 10.0, pos[who][ff]) for ff in range(snap, end + 1) if ff in pos[who]]
                tl = firstLevel(_p(b), _p(r), _p(qbId), (first - snap) / 10.0)
                level = afterLevel(_p(b), _p(r), _p(qbId), tl) if tl is not None else None
                after = None
                if beat is not None:
                    from protection_report import afterBeat
                    path = lambda who: [((ff - snap) / 10.0, pos[who][ff]) for ff in range(snap, end + 1) if ff in pos[who]]
                    after = afterBeat(path(b), path(r), path(qbId), beat[1])
                blocks.append({'contact': contact / 10.0, 'firstAt': (first - snap) / 10.0,
                               'beat': beat[0] if beat else None, 'beatAt': beat[1] if beat else None,
                               'edge': abs(pos[r][snap][1]) > box if snap in pos[r] else None, 'after': after,
                               'rusher': r, 'level': level, 'levelAt': tl, 'endAt': (end - snap) / 10.0,
                               'wide': (abs(pos[r][snap][1]) - box) if snap in pos[r] else None,
                               'line': roles[b].get('pff_positionLinedUp') in ('LT', 'LG', 'C', 'RG', 'RT'),
                               'inContact': __import__('protection_report').inContact(
                                   _p(b), _p(r), _p(qbId), (first - snap) / 10.0, tl)})
    out['blocks'] = blocks
    from protection_report import closeIn
    _qp = [((ff - snap) / 10.0, pos[qbId][ff]) for ff in range(snap, end + 1) if ff in pos[qbId]]
    _rps = [[((ff - snap) / 10.0, pos[rr][ff]) for ff in range(snap, end + 1) if ff in pos[rr]] for rr in rushers]
    out['reachInfo'] = closeIn(_qp, _rps, 0.0) if _qp else None
    # the edge rush over time: where each edge rusher, his blocker and the quarterback are
    paths = []
    for r in rushers:
        if snap not in pos[r] or abs(pos[r][snap][1]) <= box:
            continue
        side = 1.0 if pos[r][snap][1] > 0 else -1.0
        b = (blockedBy.get(r) or [None])[0]
        row = {}
        for T in PATH_TIMES:
            f = snap + int(round(T * 10))
            if f > end or f not in pos[r] or f not in pos[qbId]:
                break
            rp, qp = pos[r][f], pos[qbId][f]
            bp = pos[b].get(f) if b else None
            row[T] = {'rDepth': rp[0], 'rWide': rp[1] * side - box, 'qbDepth': qp[0],
                      'toQb': math.hypot(rp[0] - qp[0], rp[1] - qp[1]),
                      'bDepth': bp[0] if bp else None, 'bWide': (bp[1] * side - box) if bp else None}
        paths.append(row)
    out['edgePaths'] = paths
    # the pocket over time: each lineman's depth and his distance from the quarterback
    ring = []
    for n, rr in roles.items():
        grp = {'LT': 'tackle', 'RT': 'tackle', 'LG': 'guard', 'RG': 'guard', 'C': 'center'}.get(rr.get('pff_positionLinedUp'))
        if grp is None or n not in pos:
            continue
        row = {'grp': grp}
        for T in PATH_TIMES:
            f = snap + int(round(T * 10))
            if f > end or f not in pos[n] or f not in pos[qbId]:
                break
            bp, qp = pos[n][f], pos[qbId][f]
            row[T] = {'depth': bp[0], 'toQb': math.hypot(bp[0] - qp[0], bp[1] - qp[1])}
        ring.append(row)
    out['ring'] = ring
    # where everybody lined up at the snap: depth from the ball, width outside his own tackle
    al = {'qbDepth': pos[qbId][snap][0] if snap in pos[qbId] else None, 'box': box, 'rush': []}
    for r in rushers:
        if snap in pos[r]:
            d0, y0 = pos[r][snap]
            al['rush'].append({'edge': abs(y0) > box, 'depth': d0, 'outside': abs(y0) - box})
    grpOf = {'LT': 'tackle', 'RT': 'tackle', 'LG': 'guard', 'RG': 'guard', 'C': 'center'}
    al['ol'] = [{'grp': grpOf[rr['pff_positionLinedUp']], 'depth': pos[n][snap][0], 'width': abs(pos[n][snap][1])}
                for n, rr in roles.items()
                if rr.get('pff_positionLinedUp') in grpOf and n in pos and snap in pos[n]]
    out['align'] = al
    out['doubles'] = [{'edge': abs(pos[r][snap][1]) > box, 'n': len(blockedBy.get(r, ()))}
                      for r in rushers if snap in pos[r]]
    return out


results = []
weeks = sorted(glob.glob(os.path.join(D, 'week*.csv')))[:int(sys.argv[1]) if len(sys.argv) > 1 else 8]
for w in weeks:
    cur, frames = None, collections.defaultdict(list)
    for r in csv.DictReader(open(w)):
        k = (r['gameId'], r['playId'])
        if k != cur:
            if cur is not None:
                a = analyse(cur, frames)
                if a:
                    results.append(a)
            cur, frames = k, collections.defaultdict(list)
        frames[int(r['frameId'])].append(r)
    if cur is not None:
        a = analyse(cur, frames)
        if a:
            results.append(a)

if '--json' in sys.argv:
    print(json.dumps(results))
    sys.exit(0)
sys.path.insert(0, os.path.dirname(__file__))
from protection_report import report, edgeReport, ringReport, alignReport, doubleReport, responseReport
if '--response' in sys.argv:
    report('NFL', results)
    responseReport('NFL', results)
    from protection_report import beatenReport, closeInReport
    beatenReport('NFL', results)
    closeInReport('NFL', results)
    from protection_report import lastYardReport, levelReport
    lastYardReport('NFL', results)
    levelReport('NFL', results)
    from protection_report import survivalReport
    survivalReport('NFL', results)
    from protection_report import contactReport
    contactReport('NFL', results)
    ringReport('NFL', results)
    sys.exit(0)
alignReport('NFL', results)
report('NFL', results)
edgeReport('NFL', results)
ringReport('NFL', results)
doubleReport('NFL', results)
