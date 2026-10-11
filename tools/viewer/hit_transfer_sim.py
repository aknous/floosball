"""The sim side of `tools/nfl_reference/bdb_hit_transfer.py`: how much of a first contact reaches the runner, measured
on the replay scorecard's catch moments (every defender on the field) exactly as the NFL tool measures the tracking --
the first moment any defender is within a yard, the line between them there, both men's velocity 0.2 s before and
0.3 s after projected on it, over what a full-mass sticking collision would give. Each row also says what the engine
did at that contact (`hit`): a full-body collision, a hands-first grab (`handsFirst`), a blocked man's arm, or no
collision at all.
Usage: python tools/viewer/hit_transfer_sim.py [OUT] [--every N]"""
import json, logging, math, os, sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'nfl_reference'))
STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/approach_states.jsonl'
BEFORE, AFTER = 0.2, 0.3


def one(s):
    logging.disable(logging.CRITICAL)
    import field_state as FS, drills as D
    from bdb_hit_transfer import transfer, bearingOf, LONE_YARDS
    hist, hits, mass = [], {}, {}
    orig, origCol = FS.FieldState.step, FS.collide

    def col(t, c, share=1.0):
        hits.setdefault(t.slot, share)
        return origCol(t, c, share)

    def snap(self):
        rb = self.get('rb')
        for m in [rb] + list(self.side(FS.DEFENSE)):
            mass.setdefault(m.slot, m.mass)
        hist.append((self.clock, (rb.x, rb.y, rb.vxs, rb.vys),
                     {d.slot: (d.x, d.y, d.vxs, d.vys) for d in self.side(FS.DEFENSE)},
                     {d.slot: getattr(d, 'bodyInLeft', 0.0) > 0.0 for d in self.side(FS.DEFENSE) if d.wrapping == 'rb'}))

    def step(self, *a, **k):
        if not hist:
            snap(self)
        out = orig(self, *a, **k)
        snap(self)
        return out
    FS.FieldState.step, FS.collide = step, col
    f0 = None
    try:
        D.replayRep(s, everyone=True)
    finally:
        FS.FieldState.step, FS.collide = orig, origCol
    for i, (t, c, ds, _w) in enumerate(hist):
        near = [(math.hypot(d[0] - c[0], d[1] - c[1]), slot) for slot, d in ds.items()]
        if near and min(near)[0] <= 1.0:
            f0 = i
            did = min(near)[1]
            break
    if f0 is None:
        return None
    t0 = hist[f0][0]
    at = lambda tt: min(range(len(hist)), key=lambda j: abs(hist[j][0] - tt))
    ib, ia = at(t0 - BEFORE), at(t0 + AFTER)
    ended = hist[-1][0] < t0 + AFTER - 1e-6
    cB, cA = hist[ib][1], hist[ia][1]
    dB, dA = hist[ib][2][did], hist[ia][2][did]
    c0, d0 = hist[f0][1], hist[f0][2][did]
    tr = transfer(cB[2:], (0.0, 0.0) if ended else cA[2:], dB[2:], dA[2:], c0[:2], d0[:2], mass['rb'], mass[did])
    if tr is None:
        return None
    lone = all(math.hypot(d[0] - h[1][0], d[1] - h[1][1]) > LONE_YARDS
               for h in hist[f0:ia + 1] for slot, d in h[2].items() if slot != did)
    if did not in hits:
        kind = 'none'
    elif any(h[3].get(did) for h in hist[f0:ia + 1]):
        kind = 'handsFirst'
    elif hits[did] < 1.0 - 1e-9:
        kind = 'arm'
    else:
        kind = 'body'
    tr.update(kind=s['kind'], gameId=s['gameId'], playId=s['playId'], lone=lone, ended=ended, hit=kind,
              bearing=bearingOf(cB[2:], c0[:2], d0[:2]))
    return tr


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    every = int(sys.argv[sys.argv.index('--every') + 1]) if '--every' in sys.argv else 4
    if '--every' in sys.argv:
        args = [a for a in args if a != str(every)]
    out = args[0] if args else None
    st_ = [json.loads(l) for l in open(STATES)]
    st_ = [x for k in ('headon', 'side', 'behind')
           for x in [y for y in st_ if y['kind'] == k and y['drive'] >= 1.0][::every]]
    with Pool(3) as p:
        rows = [r for r in p.map(one, st_, chunksize=4) if r]
    if out:
        with open(out, 'w') as fh:
            for r in rows:
                fh.write(json.dumps(r) + '\n')
    from bdb_hit_transfer import summarize
    summarize(rows, 'sim first contacts (0.2 s before -> 0.3 s after):')
    import statistics as st
    for hk in ('body', 'handsFirst', 'arm', 'none'):
        g = [r for r in rows if r['hit'] == hk and r['lone']]
        if len(g) >= 10:
            print('  lone, engine hit %-10s n %4d (%3.0f%%) | carrier share %.2f | tackler share %.2f | left %.2f'
                  % (hk, len(g), 100.0 * len(g) / max(1, sum(r['lone'] for r in rows)),
                     st.median(r['shareC'] for r in g), st.median(r['shareD'] for r in g),
                     st.median(r['left'] for r in g)))
