"""NFL Big Data Bowl 2022: what blockers do in space -- the return team on punt and kickoff returns.

Reference only -- licensed competition data, outside version control. All 22 players are tracked on special teams, so
every return-team player after the catch is a blocker in space for a ball carrier: the closest thing in the BDB sets
to a run's blockers downfield. Every 0.5 s from the catch to the end of the play, each return-team player is put in
one class, first that fits:
  engaged  -- an opponent within ENGAGED_YARDS (a block, or about to be one)
  between  -- in the lane between an opponent (within THREAT_YARDS of the returner) and the returner: projected onto the
              opponent->returner segment between 15% and 95% of the way, within LANE_YARDS of it
  ahead    -- in front of the returner (along his heading) by up to AHEAD_YARDS, within WIDE_YARDS of his line
  out      -- none of the above
Compare with `sim_escort.py`. Usage: python tools/nfl_reference/bdb_escort.py [max plays]"""
import csv, collections, math, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
ENGAGED_YARDS = 1.5
THREAT_YARDS = 12.0
LANE_YARDS = 2.0
AHEAD_YARDS = 10.0
WIDE_YARDS = 6.0
CAUGHT = ('punt_received', 'kick_received')
ENDS = ('tackle', 'out_of_bounds', 'touchdown', 'fumble')


def classify(p, carrier, cvx, cvy, opponents):
    """One blocker's class this instant. p, carrier: (x, y); opponents: [(x, y)]."""
    near = min((math.hypot(o[0] - p[0], o[1] - p[1]) for o in opponents), default=99.0)
    if near <= ENGAGED_YARDS:
        return 'engaged'
    for o in opponents:
        sx, sy = carrier[0] - o[0], carrier[1] - o[1]
        sl = math.hypot(sx, sy)
        if sl < 1e-6 or sl > THREAT_YARDS:
            continue
        t = ((p[0] - o[0]) * sx + (p[1] - o[1]) * sy) / (sl * sl)
        if 0.15 <= t <= 0.95 and abs(((p[0] - o[0]) * -sy + (p[1] - o[1]) * sx) / sl) <= LANE_YARDS:
            return 'between'
    cs = math.hypot(cvx, cvy)
    if cs > 0.5:
        ux, uy = cvx / cs, cvy / cs
        ax, ay = p[0] - carrier[0], p[1] - carrier[1]
        along = ax * ux + ay * uy
        if 0.0 <= along <= AHEAD_YARDS and abs(-ax * uy + ay * ux) <= WIDE_YARDS:
            return 'ahead'
    return 'out'


def report(label, counts, n):
    tot = sum(counts.values())
    print('%s: %d blocker-samples over %d plays' % (label, tot, n))
    print('  ' + '  '.join('%s %.0f%%' % (k, 100 * counts[k] / max(1, tot)) for k in ('engaged', 'between', 'ahead', 'out')))


def measure(maxPlays):
    plays = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if r['specialTeamsResult'] == 'Return' and r['returnerId'] not in ('NA', ''):
            plays[(r['gameId'], r['playId'])] = r['returnerId'].split(';')[0]
    frames = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in csv.DictReader(open(os.path.join(D, 'tracking2018.csv'))):
        k = (r['gameId'], r['playId'])
        if k in plays:
            frames[k][int(r['frameId'])].append(r)
            if len(frames) > maxPlays:
                break
    counts = collections.Counter()
    n = 0
    for k, fr in frames.items():
        ret = plays[k]
        ids = sorted(fr)
        ev = {i: next((r['event'] for r in fr[i] if r['event'] not in ('None', '')), None) for i in ids}
        c0 = next((i for i in ids if ev[i] in CAUGHT), None)
        if c0 is None:
            continue
        end = next((i for i in ids if i > c0 and ev[i] in ENDS), ids[-1])
        rr = next((r for r in fr[c0] if r['nflId'] == ret), None)
        if rr is None:
            continue
        team = rr['team']
        n += 1
        for i in range(c0, end + 1, 5):
            rows = fr.get(i)
            if not rows:
                continue
            c = next((r for r in rows if r['nflId'] == ret), None)
            if c is None:
                continue
            th = math.radians(float(c['dir'])) if c['dir'] not in ('NA', '') else 0.0
            cvx, cvy = float(c['s']) * math.sin(th), float(c['s']) * math.cos(th)
            cp = (float(c['x']), float(c['y']))
            opp = [(float(r['x']), float(r['y'])) for r in rows if r['team'] not in (team, 'football')]
            for r in rows:
                if r['team'] == team and r['nflId'] != ret:
                    counts[classify((float(r['x']), float(r['y'])), cp, cvx, cvy, opp)] += 1
    return counts, n


def measureInterceptions(weeks=17):
    """The same classes on BDB 2021 interception returns: the defense blocking for the man who picked it off.
    ⚠️ 2021 does not track offensive linemen, so the opponents are the quarterback and the skill players only -- a
    defender blocking a lineman reads as `out`, and `engaged` is a floor."""
    import glob, re
    D21 = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
    picks = {(r['gameId'], r['playId']) for r in csv.DictReader(open(os.path.join(D21, 'plays.csv'))) if r['passResult'] == 'IN'}
    frames = collections.defaultdict(lambda: collections.defaultdict(list))
    files = sorted(glob.glob(os.path.join(D21, 'week*.csv')), key=lambda f: int(re.findall(r'\d+', os.path.basename(f))[0]))
    for w in files[:weeks]:
        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k in picks:
                frames[k][int(r['frameId'])].append(r)
    counts, n = collections.Counter(), 0
    for k, fr in frames.items():
        ids = sorted(fr)
        ev = {i: next((r['event'] for r in fr[i] if r['event'] not in ('None', '')), None) for i in ids}
        p0 = next((i for i in ids if ev[i] == 'pass_outcome_interception'), None)
        if p0 is None:
            continue
        end = next((i for i in ids if i > p0 and ev[i] in ENDS), ids[-1])
        qbTeam = {r['team'] for r in fr[ids[0]] if r['position'] == 'QB'}
        ball = next((r for r in fr[p0] if r['team'] == 'football'), None)
        dfn = [r for r in fr[p0] if r['team'] not in qbTeam and r['team'] != 'football']
        if ball is None or not dfn or not qbTeam:
            continue
        ret = min(dfn, key=lambda r: math.hypot(float(r['x']) - float(ball['x']), float(r['y']) - float(ball['y'])))['nflId']
        n += 1
        for i in range(p0, end + 1, 5):
            rows = fr.get(i)
            c = next((r for r in rows or () if r['nflId'] == ret), None)
            if c is None:
                continue
            th = math.radians(float(c['dir'])) if c['dir'] not in ('NA', '') else 0.0
            cvx, cvy = float(c['s']) * math.sin(th), float(c['s']) * math.cos(th)
            opp = [(float(r['x']), float(r['y'])) for r in rows if r['team'] in qbTeam]
            for r in rows:
                if r['team'] not in qbTeam and r['team'] != 'football' and r['nflId'] != ret:
                    counts[classify((float(r['x']), float(r['y'])), (float(c['x']), float(c['y'])), cvx, cvy, opp)] += 1
    return counts, n


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'int':
        counts, n = measureInterceptions(int(sys.argv[2]) if len(sys.argv) > 2 else 17)
        report('NFL interception returns (no offensive linemen tracked)', counts, n)
    else:
        counts, n = measure(int(sys.argv[1]) if len(sys.argv) > 1 else 400)
        report('NFL punt/kick returns', counts, n)
