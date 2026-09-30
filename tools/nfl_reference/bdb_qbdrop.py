"""NFL Big Data Bowl 2023: how deep the quarterback drops, by formation and time to throw.

Reference only -- the data is licensed for the competition and lives outside version control, in the
main checkout's data/datasets/ (excluded locally). Traditional dropbacks without play action, split
into the gun (SHOTGUN / EMPTY / PISTOL) and under centre (SINGLEBACK / I_FORM / JUMBO / WILDCAT).
Depth is behind the ball at the snap. Compare with `sim_qbdrop.py`.
Usage: python tools/nfl_reference/bdb_qbdrop.py [weeks]"""
import collections, csv, glob, os, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'
GUN = {'SHOTGUN', 'EMPTY', 'PISTOL'}
TIMES = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)

plays = {}
for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
    if r['dropBackType'] == 'TRADITIONAL' and r['pff_playAction'] == '0':
        plays[(r['gameId'], r['playId'])] = 'gun' if r['offenseFormation'] in GUN else 'under'

pos = {r['nflId']: r['officialPosition'] for r in csv.DictReader(open(os.path.join(D, 'players.csv')))}
frames = collections.defaultdict(lambda: collections.defaultdict(list))
weeks = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
for w in weeks[:int(sys.argv[1]) if len(sys.argv) > 1 else 2]:
    for r in csv.DictReader(open(w)):
        k = (r['gameId'], r['playId'])
        if k in plays:
            frames[k][int(r['frameId'])].append(r)

rows = []
for k, fr in frames.items():
    ids = sorted(fr)
    evs = {f: next((r['event'] for r in fr[f] if r['event'] not in ('None', '', 'NA')), None) for f in ids}
    snap = next((f for f in ids if evs[f] in ('ball_snap', 'autoevent_ballsnap')), None)
    throw = next((f for f in ids if evs[f] in ('pass_forward', 'autoevent_passforward')), None)
    if snap is None or throw is None or throw <= snap:
        continue
    ball = next((r for r in fr[snap] if r['team'] == 'football'), None)
    qbAt = lambda f: next((r for r in fr[f] if pos.get(r['nflId']) == 'QB'), None)
    q0 = qbAt(snap)
    if ball is None or q0 is None:
        continue
    left = q0['playDirection'] == 'left'
    los = float(ball['x'])
    depth = lambda r: (float(r['x']) - los) if left else (los - float(r['x']))
    row = {'kind': plays[k], 'tt': (throw - snap) / 10.0, 'd0': depth(q0)}
    qt = qbAt(throw)
    if qt is None:
        continue
    row['atThrow'] = depth(qt)
    for T in TIMES:
        f = snap + int(round(T * 10))
        q = qbAt(f) if f <= throw and f in fr else None
        if q is not None:
            row[T] = depth(q)
    rows.append(row)


def q(v):
    v = sorted(v)
    return ('p25 %.1f p50 %.1f p75 %.1f' % (v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4])) if v else '-'


for kind in ('gun', 'under'):
    sub = [r for r in rows if r['kind'] == kind]
    print('== NFL %s: %d dropbacks, depth at the snap %s' % (kind, len(sub), q([r['d0'] for r in sub])))
    print('  by time:  ' + '  '.join('t%.1f %.1f' % (T, st.median(r[T] for r in sub if T in r))
                                    for T in TIMES if sum(T in r for r in sub) >= 20))
    for lo, hi in ((0, 2.0), (2.0, 2.5), (2.5, 3.0), (3.0, 9.0)):
        b = [r for r in sub if lo <= r['tt'] < hi]
        if b:
            print('  thrown %.1f-%.1fs (%3d%%): depth at the throw %s' % (lo, hi, 100 * len(b) // len(sub), q([r['atThrow'] for r in b])))
