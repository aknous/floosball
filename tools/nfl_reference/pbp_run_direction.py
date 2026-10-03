"""nflverse play-by-play 2024: designed runs by where they were run -- how far, how often stuffed or broken, how often out
of bounds. Public data (nflverse), kept outside version control with the tracking sets.

Designed runs only: `play_type == 'run'`, not a scramble, not a kneel, not a QB run (sneaks and keepers are their own
play). Gap is nflverse's `run_gap` (guard / tackle / end; blank = up the middle). Usage:
python tools/nfl_reference/pbp_run_direction.py"""
import collections, csv, gzip, os, statistics as st

F = '/Users/andrew/Projects/floosball/data/datasets/play_by_play_2024.csv.gz'


def main():
    rows = collections.defaultdict(list)
    with gzip.open(F, 'rt') as fh:
        for r in csv.DictReader(fh):
            if r['play_type'] != 'run' or r['qb_scramble'] == '1' or r['qb_kneel'] == '1':
                continue
            if r['rusher_player_id'] and r['rusher_player_id'] == r['passer_player_id']:
                continue
            try:
                y = float(r['yards_gained'])
            except ValueError:
                continue
            gap = r['run_gap'] or ('middle' if r['run_location'] == 'middle' else 'NA')
            if gap == 'NA':
                continue
            rows[gap].append((y, r['out_of_bounds'] == '1', r['first_down'] == '1'))
    total = sum(len(v) for v in rows.values())
    print('designed runs %d' % total)
    for gap in ('middle', 'guard', 'tackle', 'end'):
        v = rows.get(gap, [])
        if not v:
            continue
        ys = sorted(x[0] for x in v)
        n = len(ys)
        print('%-7s %5d (%4.1f%%)  ypc %.2f  p50 %.1f  p90 %.1f  stuffed %.1f%%  10+ %.1f%%  20+ %.1f%%  out of bounds %.1f%%'
              % (gap, n, 100.0 * n / total, st.mean(ys), ys[n // 2], ys[int(0.9 * n)],
                 100.0 * sum(y <= 0 for y in ys) / n, 100.0 * sum(y >= 10 for y in ys) / n,
                 100.0 * sum(y >= 20 for y in ys) / n, 100.0 * sum(x[1] for x in v) / n))
    end = rows.get('end', [])
    if end:
        print('end runs, out of bounds by gain:')
        for lo, hi in ((-99, 0), (1, 3), (4, 6), (7, 9), (10, 14), (15, 19), (20, 99)):
            b = [x for x in end if lo <= x[0] <= hi]
            if b:
                print('  %3d..%-3d %5d  out %.1f%%' % (lo, hi, len(b), 100.0 * sum(x[1] for x in b) / len(b)))


if __name__ == '__main__':
    main()
