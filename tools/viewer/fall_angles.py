"""How long the engine's passes hang and how steeply they come down, against the NFL (2026-10-12). Before the catch is
made to depend on a ball's fall, the engine's balls have to fall like NFL ones.

NFL: BDB 2021 (2018), every open throw (`bdb_deep_catch.py` writes `derived/deep_catch_2018.jsonl`): hang = pass_forward
to the arrival, air = the ball's ground distance, and the fall ESTIMATED from a drag-free arc released and caught at
one height, atan(g T / 2 / (air / T)). Engine: the pitch-and-catch drill (the engine's passer picks the moment and the
flight, `pass_drills.pitchRep`) and the accuracy drill (go routes released at set moments), with the SAME estimate --
so the two compare like for like -- and the engine's TRUE angle at the arrival off its own arc (released at
`THROW_Z_RELEASE`, arriving at the ball's height).
Usage: python tools/viewer/fall_angles.py PITCH.jsonl ACCURACY.jsonl"""
import json, math, statistics as st, sys

G = 32.174 / 3.0
Z0 = 2.3
NFL = '/Users/andrew/Projects/floosball/data/datasets/derived/deep_catch_2018.jsonl'
BANDS = ((5, 10), (10, 15), (15, 20), (20, 30), (30, 45), (45, 70))


def est(air, T):
    return math.degrees(math.atan2(G * T / 2.0, max(0.1, air / T)))


def true(air, T, z):
    vh = air / T
    vz0 = (z - Z0 + 0.5 * G * T * T) / T
    return math.degrees(math.atan2(abs(vz0 - G * T), vh))


def q(xs):
    xs = sorted(xs)
    return (xs[len(xs) // 10], xs[len(xs) // 2], xs[9 * len(xs) // 10]) if xs else (float('nan'),) * 3


def main(paths):
    nfl = [json.loads(l) for l in open(NFL)]
    nfl = [(r['air'], r['hang']) for r in nfl if r.get('air') and r.get('hang')]
    sims = []
    for p in paths:
        for l in open(p):
            r = json.loads(l)
            if r.get('dist') and r.get('flight'):
                sims.append((r['dist'], r['flight'], r.get('ballZ') or 1.2))
    print('hang time (s) and fall angle (deg) by how far the ball travelled, p10 / p50 / p90')
    print('%-9s | %-30s | %-30s | %s' % ('air yd', 'NFL 2018: hang | fall est.', 'engine: hang | fall est.', 'engine true fall'))
    for lo, hi in BANDS:
        n = [(a, t) for a, t in nfl if lo <= a < hi]
        s = [(a, t, z) for a, t, z in sims if lo <= a < hi]
        nh, nf = q([t for _a, t in n]), q([est(a, t) for a, t in n])
        sh, sf = q([t for _a, t, _z in s]), q([est(a, t) for a, t, _z in s])
        tf = q([true(a, t, z) for a, t, z in s])
        print('%-9s | %4.2f %4.2f %4.2f | %2.0f %2.0f %2.0f (%4d) | %4.2f %4.2f %4.2f | %2.0f %2.0f %2.0f (%4d) | %2.0f %2.0f %2.0f'
              % ('%d-%d' % (lo, hi), *nh, *nf, len(n), *sh, *sf, len(s), *tf))


if __name__ == '__main__':
    main(sys.argv[1:])
