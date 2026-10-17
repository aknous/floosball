"""Where a quarterback is when he throws on a designed rollout -- NFL 2021 weeks 1-8 (Big Data Bowl 2023, licensed, local
reference only). Owner, 2026-10-16: *"the QB barely rolls out before passing the ball. can we look at the NFL data to see
where QBs roll out to before actually throwing?"*

For each dropback by type (designed rollout with and without play-action, traditional), the passer (PFF role 'Pass') at
the `pass_forward` frame: yards ACROSS from where he took the snap, yards BEHIND the line, seconds from the snap, and
his speed -- and how far across he was at 1.0 / 1.5 / 2.0 s.
Usage: python tools/nfl_reference/bdb_rollout_launch.py [weeks]"""
import csv
import glob
import os
import re
import sys
import collections
import statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'


def q(v, ps=(10, 25, 50, 75, 90)):
    v = sorted(x for x in v if x is not None)
    if not v:
        return '-'
    return ' '.join('p%d %.1f' % (p, v[min(len(v) - 1, int(len(v) * p / 100))]) for p in ps)


def main(weeks=8):
    kind = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        db = r['dropBackType'] or ''
        pa = r['pff_playAction'] == '1'
        k = ('rollout' if db.startswith('DESIGNED_ROLLOUT') else 'traditional' if db == 'TRADITIONAL' else None)
        if k:
            kind[(r['gameId'], r['playId'])] = k + (' + play-action' if pa else '')
    passer = {}
    for r in csv.DictReader(open(os.path.join(D, 'pffScoutingData.csv'))):
        if r['pff_role'] == 'Pass':
            passer[(r['gameId'], r['playId'])] = r['nflId']
    rows = collections.defaultdict(list)
    files = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in files[:weeks]:
        cur, buf = None, []

        def flush(k, buf):
            if k is None or k not in kind or k not in passer:
                return
            snap = next((int(r['frameId']) for r in buf if r['event'] in ('ball_snap', 'autoevent_ballsnap')), None)
            fwd = next((int(r['frameId']) for r in buf if r['event'] == 'pass_forward'), None)
            if snap is None or fwd is None:
                return
            ball = {int(r['frameId']): (float(r['x']), float(r['y'])) for r in buf if r['team'] == 'football'}
            qb = {int(r['frameId']): (float(r['x']), float(r['y']), float(r['s'])) for r in buf if r['nflId'] == passer[k]}
            if snap not in ball or snap not in qb or fwd not in qb:
                return
            left = buf[0]['playDirection'] == 'left'
            los = ball[snap][0]
            sx, sy = qb[snap][0], qb[snap][1]
            def across(f):
                return abs(qb[f][1] - sy) if f in qb else None
            depth = (qb[fwd][0] - los) if left else (los - qb[fwd][0])
            rows[kind[k]].append({'across': across(fwd), 'depth': depth, 't': (fwd - snap) / 10.0, 's': qb[fwd][2],
                                  'a10': across(snap + 10), 'a15': across(snap + 15), 'a20': across(snap + 20)})

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, buf)
                cur, buf = k, []
            buf.append(r)
        flush(cur, buf)
    for name in ('rollout + play-action', 'rollout', 'traditional + play-action', 'traditional'):
        g = rows.get(name, [])
        if not g:
            continue
        print('%s (n %d)' % (name, len(g)))
        print('   at the throw: across %s yd' % q([r['across'] for r in g]))
        print('                 behind the line %s yd' % q([r['depth'] for r in g]))
        print('                 thrown at %s s | speed %s yd/s' % (q([r['t'] for r in g], (25, 50, 75)), q([r['s'] for r in g], (25, 50, 75))))
        print('   across at 1.0 s %s | 1.5 s %s | 2.0 s %s' % (q([r['a10'] for r in g], (50,)), q([r['a15'] for r in g], (50,)),
                                                              q([r['a20'] for r in g], (50,))))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8)
