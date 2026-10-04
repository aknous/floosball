"""The pass harness, quick: `realroster_check.py`'s dropbacks (real rosters, NFL-sampled situations), fewer of them and
spread over worker processes, with the standard error beside each number so a difference can be read against the noise.

    .venv/bin/python tools/pass_quick.py [dropbacks=3000] [seed=777] [workers=3]

⚠️ 18,000 dropbacks in one process is about an hour (owner, 2026-10-04: *"this pass test harness is too heavy"*). 3,000 over
three workers is a few minutes, and the standard errors say what that buys: about +/-0.5 points on the sack and completion
rates. For a before/after, run both with the SAME seed -- the plays are the same plays, so the difference is the change,
not the draw. ⚠️ Keep to three workers: the machine's limit for measurement processes (owner).
"""
import collections, math, os, statistics as st, sys, time
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _work(args):
    n, seed = args
    sys.path.insert(0, ROOT)
    os.chdir(ROOT)
    import logging; logging.disable(logging.CRITICAL)
    import realroster_check as RC
    o, pr, rows, rq, qbb, _n = RC.run(n=n, seed=seed)
    return dict(o), pr, rows, {k: list(v) for k, v in rq.items()}, {k: list(v) for k, v in qbb.items()}, n


def _se(p, n):
    return 100.0 * math.sqrt(max(p * (1 - p), 1e-9) / max(1, n))


def main(n=3000, seed=777, workers=3):
    workers = max(1, min(3, workers))
    chunks = [(n // workers + (1 if i < n % workers else 0), seed + 1000 * i) for i in range(workers)]
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=workers) as ex:
        parts = list(ex.map(_work, chunks))
    o = collections.Counter(); pr = 0; rows = []; total = 0
    rq = collections.defaultdict(lambda: [0, 0]); qbb = collections.defaultdict(lambda: [0, 0])
    for po, ppr, prows, prq, pqbb, pn in parts:
        o.update(po); pr += ppr; rows += prows; total += pn
        for k, v in prq.items():
            rq[k][0] += v[0]; rq[k][1] += v[1]
        for k, v in pqbb.items():
            qbb[k][0] += v[0]; qbb[k][1] += v[1]
    att = o['complete'] + o['incomplete'] + o['interception']
    yac = [y for _s, y, _a in rows]
    per = [a + y for _s, y, a in rows]
    print(f"\n=== pass harness, quick: {total} dropbacks, seed {seed}, {workers} workers, {time.time() - t0:.0f}s ===\n")
    print(f"  {'':<17}{'value':>8}{'+/- se':>9}{'NFL':>8}")
    for lbl, p, base, nfl in (('sack %', o['sack'] / total, total, 7.0),
                              ('pressure %', pr / total, total, 35.0),
                              ('press->sack', o['sack'] / max(1, pr), pr, 20.0),
                              ('completion %', o['complete'] / max(1, att), att, 65.0),
                              ('INT % of att', o['interception'] / max(1, att), att, 2.3)):
        print(f"  {lbl:<17}{100 * p:>8.2f}{_se(p, base):>9.2f}{nfl:>8.1f}")
    for lbl, v, nfl in (('YAC mean', yac, 4.7), ('yds/completion', per, 11.2)):
        se = st.stdev(v) / math.sqrt(len(v)) if len(v) > 1 else float('nan')
        print(f"  {lbl:<17}{st.mean(v):>8.2f}{se:>9.2f}{nfl:>8.1f}")
    print("\n  sack% by PASS RUSH:  ", "  ".join(f"{b} {100 * rq[b][1] / rq[b][0]:.2f}%" for b in ('poor', 'mid', 'elite') if rq[b][0]))
    print("  sack% by QB PRESENCE:", "  ".join(f"{b} {100 * qbb[b][1] / qbb[b][0]:.2f}%" for b in ('poor', 'mid', 'elite') if qbb[b][0]))


if __name__ == '__main__':
    a = sys.argv[1:]
    main(int(a[0]) if a else 3000, int(a[1]) if len(a) > 1 else 777, int(a[2]) if len(a) > 2 else 3)
