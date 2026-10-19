"""How long a play is live, snap to whistle -- NFL Big Data Bowl 2021 (2018 season, every pass play, the whole play;
licensed, local reference only). Owner, 2026-10-19 (light games): *"how is time being kept? ... now we have essentially
real time plays, is that being used to drain the clock?"* -- the physical engine's live-ball seconds drain the game clock
in light games; this is what the NFL's are.

Snap (`ball_snap`) to the first end event after it: tackle, out of bounds, touchdown, incompletion, sack, a QB slide or
kneel, or the last frame. By outcome: complete in bounds / out of bounds, incomplete, sack, interception, QB run.
Usage: python tools/nfl_reference/bdb_play_duration.py [weeks]"""
import csv
import glob
import os
import re
import statistics as st
import sys
from collections import defaultdict

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
END = ('tackle', 'out_of_bounds', 'touchdown', 'pass_outcome_incomplete', 'qb_sack', 'qb_strip_sack', 'qb_slide',
       'fumble_offense_recovered', 'fumble_defense_recovered', 'safety')


def main(weeks):
    plays = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        plays[(r['gameId'], r['playId'])] = r['passResult']
    dur = defaultdict(list)
    files = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in files[:weeks]:
        ev = defaultdict(dict)
        last = defaultdict(int)
        for r in csv.DictReader(open(w)):
            if r['displayName'] != 'Football':
                continue
            k = (r['gameId'], r['playId'])
            f = int(r['frameId'])
            last[k] = max(last[k], f)
            ev[k].setdefault(r['event'], f)
        for k, e in ev.items():
            snap = e.get('ball_snap')
            if snap is None:
                continue
            ends = [(f, n) for n, f in e.items() if n in END and f > snap]
            f, how = min(ends) if ends else (last[k], 'last')
            res = plays.get(k, '')
            kind = {'C': 'complete', 'I': 'incomplete', 'S': 'sack', 'IN': 'interception', 'R': 'qb run'}.get(res, res)
            if kind == 'complete':
                kind += ', out of bounds' if how == 'out_of_bounds' else ', touchdown' if how == 'touchdown' else ', in bounds'
            dur[kind].append((f - snap) / 10.0)
    allx = []
    for kind in sorted(dur, key=lambda k: -len(dur[k])):
        xs = sorted(dur[kind])
        allx += xs
        if len(xs) >= 20:
            print('%-28s n %5d | mean %4.1f  p10 %4.1f  p50 %4.1f  p90 %4.1f s' % (
                kind, len(xs), st.mean(xs), xs[len(xs) // 10], xs[len(xs) // 2], xs[9 * len(xs) // 10]))
    print('all pass plays: mean %.1f s' % st.mean(allx))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 4)
