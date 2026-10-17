"""The path a quarterback takes on a designed rollout -- NFL 2021 weeks 1-8 (Big Data Bowl 2023, licensed, local reference
only). Owner, 2026-10-16: *"it needs to be more of a single motion, where the QB goes from the handoff right to an arc out
of the pocket"*.

Median position every 0.25 s from the snap, until the throw: yards BEHIND the line, yards ACROSS toward the side he ends
up on (negative = the fake side), and his speed.
Usage: python tools/nfl_reference/bdb_rollout_path.py [weeks]"""
import csv
import glob
import os
import re
import sys
import collections

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'
STEPS = [i * 0.25 for i in range(1, 13)]


def med(v):
    v = sorted(v)
    return v[len(v) // 2] if v else None


def main(weeks=8):
    kind = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if (r['dropBackType'] or '').startswith('DESIGNED_ROLLOUT'):
            kind[(r['gameId'], r['playId'])] = 'play-action rollout' if r['pff_playAction'] == '1' else 'rollout'
    passer = {(r['gameId'], r['playId']): r['nflId'] for r in csv.DictReader(open(os.path.join(D, 'pffScoutingData.csv')))
              if r['pff_role'] == 'Pass'}
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    files = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in files[:weeks]:
        cur, buf = None, []

        def flush(k, buf):
            if k not in kind or k not in passer:
                return
            snap = next((int(r['frameId']) for r in buf if r['event'] in ('ball_snap', 'autoevent_ballsnap')), None)
            fwd = next((int(r['frameId']) for r in buf if r['event'] == 'pass_forward'), None)
            ball = {int(r['frameId']): float(r['x']) for r in buf if r['team'] == 'football'}
            qb = {int(r['frameId']): (float(r['x']), float(r['y']), float(r['s'])) for r in buf if r['nflId'] == passer[k]}
            if snap is None or fwd is None or snap not in ball or snap not in qb or fwd not in qb:
                return
            left = buf[0]['playDirection'] == 'left'
            los, sy = ball[snap], qb[snap][1]
            side = 1.0 if qb[fwd][1] >= sy else -1.0
            for t in STEPS:
                f = snap + int(round(t * 10))
                if f > fwd or f not in qb:
                    break
                x, y, s = qb[f]
                out[kind[k]][t].append(((x - los) if left else (los - x), (y - sy) * side, s))

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, buf)
                cur, buf = k, []
            buf.append(r)
        flush(cur, buf)
    for name, g in out.items():
        print(name)
        for t in STEPS:
            v = g.get(t, [])
            if len(v) < 20:
                break
            print('  %.2f s  n %3d | deep %4.1f | across %5.1f | %3.1f yd/s'
                  % (t, len(v), med([a[0] for a in v]), med([a[1] for a in v]), med([a[2] for a in v])))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8)
