"""Caught % by where the ball came down against the receiver, by route family (2026-10-12, the catch machine re-read
after route running). NFL Big Data Bowl 2026 analytics (2023 season), licensed, local reference only, read off
`bdb2026_throw_scatter.py`'s saved rows (`OUT`): the landing against where the target was at that moment, along his own
run (+ ahead of him) and across it.

The engine side is the catch machine's route stage (`tools/viewer/catch_machine.py routes`), which reports the same
table by the same families, bins and filters, so the two read line for line:
  OPEN       -- the nearest tracked defender at least OPEN_YARDS from him at the landing (the machine has none)
  DISTANCE   -- thrown under MAX_YARDS (the machine's route balls; its deep vertical releases are a table of their own)
  along      -- within ACROSS_FOR_ALONG of his line; across -- within ALONG_FOR_ACROSS of him along it
  ⚠️ EACH ON THE THROWS THAT CAN SAY IT. The tracking's "landing" is where the ball comes down, and a caught ball's runs
  on past his hands along the THROW -- so ahead / behind is read only on throws that cross his run (`cosRun` under
  CROSSING_COS) and wide only on throws along it (CROSSING_COS_ALONG and over), as the 2021 arrival was
  (`bdb_ball_arrival.py`). Unfiltered, a crosser read 83% caught with the ball 2-3 yd "across" him.
⚠️ Settled receivers (a hitch sat down) have no run to be ahead of or behind; the tracking's run is his last
direction of travel, as the machine's is.
Usage: python tools/nfl_reference/bdb2026_catch_by_route.py"""
import math
import pandas as pd

OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/throw_scatter_2023.jsonl'
OPEN_YARDS = 3.0
MAX_YARDS = 30.0
ACROSS_FOR_ALONG = 0.5
ALONG_FOR_ACROSS = 0.5
CROSSING_COS = 0.5               # ahead / behind: the throw crosses his run (|cos| of throw against run under this)
CROSSING_COS_ALONG = 0.7         # wide: the throw runs along it
# the NFL's route labels in the catch machine's families (`catch_machine.ROUTE_FAMILIES`)
FAMILIES = (('crossing', ('SLANT', 'IN', 'CROSS')), ('vertical', ('GO', 'POST', 'CORNER', 'WHEEL')),
            ('breaking out', ('OUT', 'FLAT')), ('settling', ('HITCH',)))
ALONG_BINS = ((-3.0, -2.0), (-2.0, -1.5), (-1.5, -1.0), (-1.0, -0.5), (-0.5, -0.25), (-0.25, 0.25), (0.25, 0.5),
              (0.5, 1.0), (1.0, 3.0))
ACROSS_BINS = ((0.0, 0.25), (0.25, 0.5), (0.5, 1.0), (1.0, 1.5), (1.5, 2.0), (2.0, 3.0))


def rows():
    """The NFL's open throws under MAX_YARDS: family, caught, along his run, across it."""
    r = pd.read_json(OUT, lines=True)
    r = r[(r['sep'] >= OPEN_YARDS) & (r['dist'] < MAX_YARDS)]
    fam = {lab: name for name, labs in FAMILIES for lab in labs}
    out = []
    for x in r.itertuples():
        f = fam.get(x.route)
        if f is None or x.alongRun != x.alongRun:
            continue
        across = math.sqrt(max(0.0, x.miss * x.miss - x.alongRun * x.alongRun))
        out.append(dict(family=f, caught=x.res == 'C', along=float(x.alongRun), across=across, cosRun=float(x.cosRun)))
    return out


def table(rs, family):
    """{('along'|'across', lo, hi): (caught share, n)} for one family (or every family, `None`)."""
    g = [r for r in rs if family is None or r['family'] == family]
    out = {}
    for lo, hi in ALONG_BINS:
        c = [r for r in g if lo <= r['along'] < hi and r['across'] < ACROSS_FOR_ALONG and r['cosRun'] < CROSSING_COS]
        out[('along', lo, hi)] = (sum(r['caught'] for r in c) / len(c) if c else None, len(c))
    for lo, hi in ACROSS_BINS:
        c = [r for r in g if lo <= r['across'] < hi and abs(r['along']) < ALONG_FOR_ACROSS
             and r['cosRun'] >= CROSSING_COS_ALONG]
        out[('across', lo, hi)] = (sum(r['caught'] for r in c) / len(c) if c else None, len(c))
    return out


def cell(v):
    share, n = v
    return '%4.0f%%/%-4d' % (100.0 * share, n) if share is not None else '%9s' % '-'


def report(rs, label):
    names = [n for n, _ in FAMILIES] + ['all']
    tabs = [table(rs, n if n != 'all' else None) for n in names]
    print('%s: caught %% / n by where the ball came down against him (open, under %.0f yd)' % (label, MAX_YARDS))
    print('  %-16s ' % 'ball' + ' '.join('%13s' % n for n in names))
    for lo, hi in ALONG_BINS:
        print('  %-16s ' % ('along %+.2f..%+.2f' % (lo, hi)) + ' '.join('%13s' % cell(t[('along', lo, hi)]) for t in tabs))
    for lo, hi in ACROSS_BINS:
        print('  %-16s ' % ('across %.2f..%.2f' % (lo, hi)) + ' '.join('%13s' % cell(t[('across', lo, hi)]) for t in tabs))


if __name__ == '__main__':
    report(rows(), 'NFL 2023')
