"""Where an NFL passer faces once he has thrown it -- NFL 2018 (Big Data Bowl 2021, licensed, local reference only), every
frame from `pass_forward` to the end of tracking, rollouts and scrambles left out. Owner, 2026-10-20: *"the QB is not looking
downfield, they are looking the other way"* (`field_state.LeadBlock.facing`).
Usage: python tools/nfl_reference/bdb_passer_after_release.py [weeks]"""
import os, sys, math, collections
import pandas as pd
D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
plays = pd.read_csv(os.path.join(D, 'plays.csv'), usecols=['gameId', 'playId', 'passResult', 'typeDropback'])
res = {(r.gameId, r.playId): (r.passResult, str(r.typeDropback)) for r in plays.itertuples()}
acc = collections.defaultdict(lambda: [0, 0]); byT = collections.defaultdict(lambda: [0, 0]); after = []
for w in range(1, (int(sys.argv[1]) if len(sys.argv) > 1 else 2) + 1):
    t = pd.read_csv(os.path.join(D, 'week%d.csv' % w), usecols=['gameId', 'playId', 'frameId', 'position', 'o', 'x', 'event', 'playDirection'])
    ev = t[t.event != 'None'].groupby(['gameId', 'playId', 'event']).frameId.min()
    q = t[t.position == 'QB']
    for (g, p), grp in q.groupby(['gameId', 'playId']):
        if grp.frameId.duplicated().any(): continue                 # two quarterbacks on the field
        if (g, p, 'pass_forward') not in ev: continue
        rel = ev[(g, p, 'pass_forward')]
        r, typ = res.get((g, p), (None, ''))
        if 'ROLLOUT' in typ or 'SCRAMBLE' in typ: continue
        grp = grp[grp.frameId >= rel]
        if len(grp) < 5: continue
        d = grp.playDirection.iloc[0]
        xs = list(grp.x * (-1 if d == 'left' else 1))
        after.append((len(grp) / 10.0, xs[-1] - xs[0]))
        for fr, o in zip(grp.frameId, grp.o):
            if o != o: continue
            back = math.sin(math.radians(o)) * (-1 if d == 'left' else 1) < 0
            acc[r][0] += back; acc[r][1] += 1
            tb = min(4.0, round((fr - rel) / 10.0 * 2) / 2)
            byT[tb][0] += back; byT[tb][1] += 1
for r, (b, n) in sorted(acc.items(), key=str): print('outcome %-2s facing his own end %5.1f%% of %d frames' % (r, 100 * b / n, n))
print('by seconds after the release:', ' '.join('%.1f:%.0f%%' % (k, 100 * v[0] / v[1]) for k, v in sorted(byT.items())))
after.sort(); print('tracked after the release: median %.1f s; his downfield move median %.1f yd' % (after[len(after) // 2][0], sorted(a[1] for a in after)[len(after) // 2]))
