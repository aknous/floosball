"""How far long or short NFL throws come down, by distance (2026-10-12, the throwing machine). BDB 2026 analytics (2023
season), licensed, local reference only; reads the rows `bdb2026_throw_scatter.py` writes (`derived/throw_scatter_2023.jsonl`).

`long` is the landing point against the target at that moment, along the throw (+ past him). The landing point is exact
and only HIS position is frame-quantized, so on a CROSSING throw (he runs across it, |cos| < CROSS) the long/short
reading carries no timing; on an IN-LINE throw (|cos| > INLINE, the verticals) he can speed up or ease off under the
ball, which shrinks what is left -- a floor on the throw's own error there, not its size. Open throws (no defender
within 3 yd at the landing), every outcome. The centre sits short of zero because a ball is met in the hands, in front
of his chest (and on a caught ball the landing IS the hands); the SPREAD is the throw.
Usage: python tools/nfl_reference/bdb2026_distance_error.py"""
import json, statistics as st

ROWS = '/Users/andrew/Projects/floosball/data/datasets/derived/throw_scatter_2023.jsonl'
CROSS, INLINE = 0.4, 0.7
BANDS = ((5, 10), (10, 15), (15, 20), (20, 30), (30, 45), (45, 70))


def q(xs, p):
    xs = sorted(xs)
    return xs[int(p * (len(xs) - 1))]


def table(rows, label):
    print('  %s' % label)
    print('    %-8s %5s | %-30s | %-6s | %-17s | %s' % ('air yd', 'n', 'long p10 / p25 / p50 / p75 / p90', 'IQR',
                                                      'past 3+ / short 3+', 'caught: past 3+ / within / short 3+'))
    for lo, hi in BANDS:
        g = [r for r in rows if lo <= r['dist'] < hi]
        if len(g) < 20:
            continue
        L = [r['long'] for r in g]
        past = [r for r in g if r['long'] > 3.0]
        short = [r for r in g if r['long'] < -3.0]
        mid = [r for r in g if -3.0 <= r['long'] <= 3.0]
        c = lambda h: ('%.0f%%' % (100.0 * sum(r['res'] == 'C' for r in h) / len(h))) if len(h) >= 5 else '-'
        print('    %-8s %5d | %+5.2f %+5.2f %+5.2f %+5.2f %+5.2f   | %5.2f  | %4.0f%% / %4.0f%%     | %s / %s / %s'
              % ('%d-%d' % (lo, hi), len(g), q(L, 0.1), q(L, 0.25), q(L, 0.5), q(L, 0.75), q(L, 0.9),
                 q(L, 0.75) - q(L, 0.25), 100.0 * len(past) / len(g), 100.0 * len(short) / len(g), c(past), c(mid), c(short)))


def main():
    rows = [json.loads(l) for l in open(ROWS)]
    rows = [r for r in rows if r['sep'] >= 3.0 and r.get('cosRun') is not None]
    print('NFL 2023, open throws: where the ball came down ALONG the throw against the receiver (+ past him), yd')
    table([r for r in rows if r['cosRun'] < CROSS], 'CROSSING throws (|cos| < %.1f): no timing in it' % CROSS)
    table([r for r in rows if r['cosRun'] > INLINE], 'IN-LINE throws (|cos| > %.1f): his speeding up / easing off is in it' % INLINE)
    table(rows, 'ALL open throws')


if __name__ == '__main__':
    main()
