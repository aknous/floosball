"""Does the football change when the physics step does?

    .venv/bin/python tools/step_invariance.py 0.25 0.125 0.0625 [--pass N] [--run N]

Runs the same seeded real-roster pass plays and carries at each step size and prints the
headline numbers side by side, with wall-clock time. A model is only continuous if these
agree; any line that drifts is somewhere the engine still depends on how often it samples.
"""
import sys, os, time, random, statistics as st, logging, subprocess, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
logging.disable(logging.CRITICAL)


def measure(step, nPass, nRun):
    import field_state as FS
    import initiative as I
    import realroster_check as R
    import realrun_check as RR
    FS.STEP_SECONDS = step
    R.VERBOSE = False
    t0 = time.time()
    o, pr, rows, rq, qbb, n = R.run(n=nPass, seed=777)
    tp = time.time() - t0
    att = o['complete'] + o['incomplete'] + o['interception']
    rng = random.Random(11)
    ys = []
    t0 = time.time()
    for i in range(nRun):
        off, dfn = RR.carry(rng)
        ys.append(I.resolveRun(off, dfn, gap=FS.GAP_ORDER[i % 6], rng=rng)['yards'])
    tr = time.time() - t0
    ys.sort()
    return {'step': step,
            'sack%': 100 * o['sack'] / n, 'pressure%': 100 * pr / n,
            'comp%': 100 * o['complete'] / max(1, att), 'INT%': 100 * o['interception'] / max(1, att),
            'throwaway%': 100 * o['throwaway'] / n,
            'YAC': st.mean([y for _s, y, _a in rows]) if rows else 0.0,
            'ypc': st.mean(ys), 'stuff%': 100 * sum(y <= 0 for y in ys) / len(ys),
            'p50': ys[len(ys) // 2], 'p90': ys[int(0.9 * len(ys))],
            'ms/pass': 1000 * tp / nPass, 'ms/run': 1000 * tr / nRun}


def main():
    args = sys.argv[1:]
    nPass = int(args[args.index('--pass') + 1]) if '--pass' in args else 2000
    nRun = int(args[args.index('--run') + 1]) if '--run' in args else 800
    if '--one' in args:
        print(json.dumps(measure(float(args[args.index('--one') + 1]), nPass, nRun)))
        return
    steps = [float(a) for a in args if not a.startswith('--') and a.replace('.', '', 1).isdigit()
             and args[args.index(a) - 1] not in ('--pass', '--run')]
    rows = []
    for s in steps:        # a fresh process per step, so no module state carries across
        out = subprocess.run([sys.executable, __file__, '--one', str(s), '--pass', str(nPass),
                              '--run', str(nRun)], capture_output=True, text=True)
        rows.append(json.loads(out.stdout.strip().splitlines()[-1]))
    keys = [k for k in rows[0] if k != 'step']
    print(f"{'step':>12}" + ''.join(f"{r['step']:>10.4f}" for r in rows))
    for k in keys:
        print(f"{k:>12}" + ''.join(f"{r[k]:>10.2f}" for r in rows))


if __name__ == '__main__':
    main()
