"""NFL Combine results (nflverse, public; local copy in data/datasets, not committed): the times the Drill Room's
combine drills are judged against.

Owner, 2026-10-09: *"are there any agility drills we can create and have players run through and time to make sure
they match what we'd expect an nfl player would perform in the same drill?"* -- the 40-yard dash, the 20-yard shuttle
(5-10-5) and the 3-cone (L-drill), the only agility drills with standardized public times. Per position: percentiles
of each, and the share of invitees who ran it (the faster ones skip drills less, so the low tail is thinner).

Usage: python tools/nfl_reference/combine_reference.py"""
import csv
import statistics as st

PATH = '/Users/andrew/Projects/floosball/data/datasets/nflverse_combine.csv'
GROUPS = {
    'QB': ('QB',), 'RB': ('RB', 'FB'), 'WR': ('WR',), 'TE': ('TE',),
    'S': ('S', 'FS', 'SS', 'SAF'), 'CB': ('CB', 'DB'), 'LB': ('LB', 'OLB', 'ILB'), 'DE': ('DE', 'EDGE'),
    'K': ('K', 'P'),
}
DRILLS = ('forty', 'shuttle', 'cone')
PCTS = (10, 25, 50, 75, 90)


def load():
    out = {g: {d: [] for d in DRILLS} for g in GROUPS}
    with open(PATH) as fh:
        for r in csv.DictReader(fh):
            for g, poss in GROUPS.items():
                if r['pos'] in poss:
                    for d in DRILLS:
                        try:
                            v = float(r[d])
                        except (TypeError, ValueError):
                            continue
                        out[g][d].append(v)
    return out


def percentile(xs, p):
    """`p`th percentile of the TIMES, where p10 is the fastest tenth (a low time)."""
    q = st.quantiles(xs, n=100)
    return q[p - 1]


def table():
    """{group: {drill: {pct: seconds}}} -- p10 = fast."""
    data = load()
    return {g: {d: {p: percentile(v, p) for p in PCTS} for d, v in ds.items() if len(v) >= 30} for g, ds in data.items()}


def main():
    data = load()
    for d in DRILLS:
        print('\n== %s (seconds; p10 is the fastest tenth)' % d)
        for g, ds in data.items():
            v = ds[d]
            if len(v) < 30:
                continue
            print('   %-3s n %4d  ' % (g, len(v)) + '  '.join('p%d %.2f' % (p, percentile(v, p)) for p in PCTS))


if __name__ == '__main__':
    main()
