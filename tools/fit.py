#!/usr/bin/env python3
"""Fit engine constants against a target distribution, instead of sweeping them by hand.

    .venv/bin/python tools/fit.py run                 # fit the run constants
    .venv/bin/python tools/fit.py run --evals 400     # longer search
    .venv/bin/python tools/fit.py run --score-only    # just score where things stand

⚠️ THIS EXISTS BECAUSE HAND-SWEEPING FINDS LOCAL ANSWERS AND CALLS THEM SETTLED. A whole
session went into `ARRIVAL_YARDS` at 1.5/1.7/1.9/2.2, then `DISRUPT_YARDS` at 2.4/2.1/1.9/1.8,
then the block decay at 7/9/11/13 -- one axis at a time. Those three interact, so a
one-at-a-time sweep structurally cannot see the interaction: every pass landed a value that
fixed one number and broke another, and each fix looked like progress.

⚠️ THE SEED IS FIXED DURING THE SEARCH AND HELD OUT FOR THE VERDICT. A noisy objective makes an
optimiser chase sampling noise -- `realrun_check` records ypc varying 3.91 to 4.58 across ten
seeds of the same build, which is larger than most of the effects being fitted. So the search
runs on `TRAIN_SEEDS` and the result is re-scored on `HOLDOUT_SEEDS` it has never seen. A fit
that only looks good on its training seeds is overfitted to the dice, and this reports both so
that is visible rather than assumed.

⚠️ CONSTANTS ARE SET AS MODULE ATTRIBUTES, NOT BY EDITING SOURCE. The engine reads these as
module globals at call time, so assignment is enough and no re-import is needed. ⚠️ THE
EXCEPTION IS A CONSTANT USED AS A DATACLASS FIELD DEFAULT (`LAST_LINE_CUSHION` is one) -- those
are captured when the class is defined and CANNOT be fitted this way. They come out silently
unchanged, which looks exactly like a parameter that does not matter. `_checkSettable` refuses
those rather than letting them read as inert.
"""
import argparse
import contextlib
import io
import math
import random
import statistics as st
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

with contextlib.redirect_stdout(io.StringIO()):
    import realrun_check as _rr                      # noqa: E402  (prints a table on import)
import initiative as I                               # noqa: E402
import field_state as FS                             # noqa: E402
# ⚠️ TWO HARNESSES, TWO DIFFERENT MODULES, AND THE NAMES ARE ONE LETTER APART.
# `realrun_check` is the RUN harness (`carry`); `realroster_check` is the PASS harness (`run`).
with contextlib.redirect_stdout(io.StringIO()):
    import realroster_check as _rp

TRAIN_SEEDS = (7, 23)
HOLDOUT_SEEDS = (3, 11, 41)


# ── what "right" looks like ─────────────────────────────────────────────────
# Real football, as shares of all carries. The bands are deliberately coarse: fitting a fine
# histogram rewards matching noise, and nobody can tell a 4.2-yard run from a 4.6-yard one.
RUN_TARGET = [
    (-99.0,  0.0, 'loss',  0.11),
    (  0.0,  1.0, '0-1',   0.09),
    (  1.0,  3.0, '1-3',   0.25),
    (  3.0,  7.0, '3-7',   0.30),
    (  7.0, 15.0, '7-15',  0.18),
    ( 15.0, 25.0, '15-25', 0.03),
    ( 25.0, 999., '25+',   0.04),
]
RUN_TARGET_YPC = 4.26

# ⚠️ THE MEAN IS A WEAK CONSTRAINT AND MUST NOT DOMINATE. `CLAUDE.md` records the sack curve
# costing this project exactly that lesson ("TUNE AGAINST THE SPREAD, NEVER THE MEAN"), and the
# run reproduced it: ypc read a healthy 4.26 while 66% of the yards came from 3.8% of carries.
# The shape carries the weight; ypc is a tiebreak between shapes that fit equally well.
YPC_WEIGHT = 0.35


# ── legibility: can a fan tell two players apart? ───────────────────────────
# ⚠️ THE SHAPE OBJECTIVE HAS NO TERM FOR THIS, AND IT COST US ONE ALREADY. Fitting purely for
# distribution match chose `STEER_DANGER_WEIGHT` 0.748, at which the carrier's VISION is
# NON-MONOTONIC -- a sharp back reads worse than an average one -- because nothing in the score
# cared. Matching NFL rates and being able to see the difference between two players are
# different objectives, and the owner has said that where they conflict, legibility wins.
#
# ⚠️ MONOTONICITY IS THE HALF THAT MATTERS MOST. A 1.4x spread that runs backwards in the
# middle is worse than a 1.1x spread that runs the right way: a fan can live with a subtle
# difference, but not with the better player being worse. It is scored separately and hard.
#
# ⚠️ PROBE INSIDE THE LEAGUE'S OWN RANGE. Forcing blocking to 40 -- outside the 76-89 the pool
# actually contains -- reported a 3.6x sensitivity that says nothing about any real matchup, the
# same trap `CLAUDE.md` records costing the sack curve a whole tuning pass.
RUN_LEGIBILITY = [
    # attribute,  low,  mid,  high,  the spread a fan should be able to see
    ('speed',     75.0, 82.0, 88.0, 1.40),
    ('agility',   75.0, 82.0, 89.0, 1.40),
    ('vision',    73.0, 81.0, 90.0, 1.35),
    ('power',     74.0, 82.0, 90.0, 1.30),
]
LEGIBILITY_WEIGHT = 0.9
MONOTONIC_PENALTY = 0.5


def _forced(attr, val, seed, n):
    """ypc with one attribute of the ball carrier pinned, everything else real."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        off, dfn = _rr.carry(rng)
        if attr == 'speed':
            off['speeds']['rb'] = val
        else:
            off['attrs']['rb'][attr] = val
        out.append(I.resolveRun(off, dfn, gap=FS.GAP_ORDER[i % 6], rng=rng)['yards'])
    return st.mean(out) if out else 0.0


def legibilityError(seeds, n):
    """How far each attribute is from being visible, plus a hard penalty for running backwards."""
    err = 0.0
    for attr, lo, mid, hi, want in RUN_LEGIBILITY:
        a = st.mean(_forced(attr, lo, s, n) for s in seeds)
        m = st.mean(_forced(attr, mid, s, n) for s in seeds)
        b = st.mean(_forced(attr, hi, s, n) for s in seeds)
        if a <= 0.05:
            err += 4.0
            continue
        err += ((b / a - want) / want) ** 2
        if not (a < m < b):
            err += MONOTONIC_PENALTY          # the better player has to be better
    return err / max(1, len(RUN_LEGIBILITY))


def legibilityReport(seeds, n):
    print(f'    {"attribute":>10}  {"low":>6}  {"mid":>6}  {"high":>6}  {"spread":>7}  {"want":>5}')
    for attr, lo, mid, hi, want in RUN_LEGIBILITY:
        a = st.mean(_forced(attr, lo, s, n) for s in seeds)
        m = st.mean(_forced(attr, mid, s, n) for s in seeds)
        b = st.mean(_forced(attr, hi, s, n) for s in seeds)
        flag = '' if a < m < b else '   <- NOT monotonic'
        print(f'    {attr:>10}  {a:6.2f}  {m:6.2f}  {b:6.2f}  {b/max(a,.01):6.2f}x  {want:5.2f}{flag}')


# ── the parameters ──────────────────────────────────────────────────────────
# (module, name, low, high). Bounds are "what could be defensible", not "near where it is" --
# a bound drawn tightly around today's value can only confirm today's value.
RUN_PARAMS = [
    (FS, 'MESH_SPEED_KEPT',         0.30, 1.00),
    (FS, 'CONTEST_RADIUS',          1.20, 4.00),
    (FS, 'TRAFFIC_SLOWEST',         0.25, 0.95),
    (FS, 'TRAFFIC_REACH',           2.00, 9.00),
    # ⚠️ `DAYLIGHT_DEVIATION_COST` AND `DAYLIGHT_CORRIDOR` WERE FITTED KNOBS THAT CHANGED
    # NOTHING. The first fed only `daylightLane`, which had no callers and is now deleted; the
    # second feeds `laneClearance`, which survives only as a DISPLAY metric for the viewer. The
    # fitter has been spending evaluations tuning a number that reaches no outcome -- which is
    # the same silent-default family as a dataclass default, and exactly what `_checkSettable`
    # exists to catch. It cannot see this one, because the constant IS read, just not by
    # anything that matters.
    (FS, 'DRIVE_YARDS_PER_SECOND',  0.40 / 0.75, 2.20 / 0.75),
    # the steering model -- how hard he trades straight-line progress for a cleaner way
    (FS, 'STEER_DANGER_CUTOFF',     0.40, 0.99),
    (FS, 'STEER_DANGER_WEIGHT',     0.10, 1.10),
    (FS, 'STEER_LOOKAHEAD',         0.60, 3.00),
    (FS, 'STEER_MOMENTUM',          0.00, 0.90),
    # drag -- how much a body in the way costs, and how far its influence reaches
    (FS, 'DRAG_REACH',              1.20, 5.00),
    (FS, 'DRAG_WIDTH',              0.80, 2.60),
    (FS, 'DRAG_MAX',                0.10, 0.75),
    (FS, 'DRAG_ACTIVE',             1.00, 2.60),
]


# ── the pass side ───────────────────────────────────────────────────────────
# ⚠️ THE PASS TARGETS ARE RATES, NOT A DISTRIBUTION, so the objective is shaped differently
# from the run's: each is a relative error against a published football number, weighted by how
# confidently we know it. `realroster_check` carries these targets in its own report.
#
# ⚠️ AND `press->sack` IS NOT INDEPENDENT -- it is sacks divided by pressures, so fitting all
# three of sack / pressure / conversion triple-counts the same two quantities. It is included
# at a LOW weight as a shape check rather than a third constraint.
PASS_TARGET = [
    ('sack',       7.0,  1.0),
    ('pressure',  35.0,  1.0),
    ('convert',   20.0,  0.3),
    ('completion', 65.0, 0.8),
    ('int',        2.3,  0.5),
    ('yac',        4.7,  0.4),
]

PASS_PARAMS = [
    (I,  'ARRIVAL_YARDS',          1.00, 2.60),
    (I,  'DISRUPT_YARDS',          1.00, 3.20),
    (FS, 'BLOCK_DECAY_PER_TICK',   3.00, 18.0),
    (I,  'ESCAPE_AT_PIVOT',        0.40, 0.95),
    (I,  'ESCAPE_SWING',           0.002, 0.030),
    (I,  'ESCAPE_RUSHER_SWING',    0.001, 0.020),
    (I,  'ESCAPE_SECOND_EFFORT',   0.10, 0.90),
    (I,  'ESCAPE_SECONDS',         0.10 * 0.75, 0.95 * 0.75),
    (I,  'DEFAULT_THROW_BAR',      22.0, 48.0),
]


def passRates(seed, n):
    """The live rates, straight out of the real-roster harness."""
    with contextlib.redirect_stdout(io.StringIO()):
        o, pr, rows, _rq, _qbb, N = _rp.run(n=n, seed=seed)
    att = max(1, o['complete'] + o['incomplete'] + o['interception'])
    yac = [y for _s, y, _a in rows]
    return {
        'sack': 100.0 * o['sack'] / max(1, N),
        'pressure': 100.0 * pr / max(1, N),
        'convert': 100.0 * o['sack'] / max(1, pr),
        'completion': 100.0 * o['complete'] / att,
        'int': 100.0 * o['interception'] / att,
        'yac': st.mean(yac) if yac else 0.0,
    }


def passError(rates):
    err = 0.0
    for name, want, weight in PASS_TARGET:
        err += weight * ((rates[name] - want) / max(1e-6, want)) ** 2
    return err


def passScore(seeds, n):
    return st.mean(passError(passRates(s, n)) for s in seeds)


def passReport(seeds, n, label):
    r = [passRates(s, n) for s in seeds]
    avg = {k: st.mean(x[k] for x in r) for k in r[0]}
    print(f'  {label}: error {passError(avg):.4f}')
    print(f'    {"":>11}  {"model":>7}  {"real":>6}')
    for name, want, _w in PASS_TARGET:
        print(f'    {name:>11}  {avg[name]:7.2f}  {want:6.1f}')


def _checkSettable(params):
    """Refuse a parameter the engine will not actually read back.

    ⚠️ A CONSTANT CAPTURED AS A DATACLASS DEFAULT IS FITTED SILENTLY AND IGNORED. Assigning to
    the module global changes nothing, every trial scores identically on that axis, and the
    optimiser reports it as unimportant -- which is indistinguishable from a parameter that
    genuinely does not matter, and far more dangerous, because it looks like an answer.
    """
    import inspect
    bad = []
    for mod, name, _lo, _hi in params:
        if not hasattr(mod, name):
            bad.append(f'{mod.__name__}.{name} does not exist')
            continue
        src = inspect.getsource(mod)
        # a field default reads `something: type = NAME` inside a dataclass
        if f'= {name}\n' in src and f'{name} = ' in src:
            for line in src.splitlines():
                s = line.strip()
                if s.endswith(f'= {name}') and ':' in s.split('=')[0]:
                    bad.append(f'{mod.__name__}.{name} is a dataclass field default '
                               f'({s!r}) -- captured at class definition, cannot be fitted')
    if bad:
        raise SystemExit('  refusing to fit:\n    ' + '\n    '.join(bad))


# ── measuring ───────────────────────────────────────────────────────────────
def carries(seed, n):
    rng = random.Random(seed)
    out = []
    for i in range(n):
        off, dfn = _rr.carry(rng)
        out.append(I.resolveRun(off, dfn, gap=FS.GAP_ORDER[i % 6], rng=rng)['yards'])
    return out


def shapeError(ys):
    """How far this distribution is from football, plus a weak pull on the mean."""
    n = max(1, len(ys))
    err = 0.0
    for lo, hi, _name, want in RUN_TARGET:
        got = sum(1 for y in ys if lo <= y < hi) / n
        err += (got - want) ** 2
    ypc = st.mean(ys) if ys else 0.0
    err += YPC_WEIGHT * ((ypc - RUN_TARGET_YPC) / RUN_TARGET_YPC) ** 2
    return err


LEGIBILITY_ON = True            # --shape-only turns it off


def score(seeds, n):
    err = st.mean(shapeError(carries(s, n)) for s in seeds)
    if LEGIBILITY_ON:
        # ⚠️ The probes run at a REDUCED sample, because they cost four extra arms per
        # evaluation and the spread is a much coarser quantity than the histogram is.
        err += LEGIBILITY_WEIGHT * legibilityError(seeds[:1], max(60, n // 4))
    return err


def report(seeds, n, label):
    ys = [y for s in seeds for y in carries(s, n)]
    tot = len(ys)
    print(f'  {label}: ypc {st.mean(ys):5.2f} (real {RUN_TARGET_YPC})   error {shapeError(ys):.4f}')
    print(f'    {"band":>6}  {"model":>6}  {"real":>5}')
    for lo, hi, name, want in RUN_TARGET:
        got = 100.0 * sum(1 for y in ys if lo <= y < hi) / tot
        print(f'    {name:>6}  {got:5.1f}%  {100*want:4.0f}%  {"#" * int(got / 2 + 0.5)}')


# ── fitting ─────────────────────────────────────────────────────────────────
def apply(params, values):
    for (mod, name, _lo, _hi), v in zip(params, values):
        setattr(mod, name, float(v))


def snapshot(params):
    return [getattr(mod, name) for mod, name, _lo, _hi in params]


def fit(params, evals, n, scorer=None):
    from scipy.optimize import differential_evolution
    _checkSettable(params)
    start = snapshot(params)
    calls = [0]

    def objective(v):
        apply(params, v)
        calls[0] += 1
        s = (scorer or score)(TRAIN_SEEDS, n)
        if calls[0] % 25 == 0:
            print(f'    {calls[0]:4d} evals   best-so-far probe {s:.4f}', flush=True)
        return s

    bounds = [(lo, hi) for _mod, _name, lo, hi in params]
    res = differential_evolution(objective, bounds, maxiter=max(1, evals // (len(params) * 5)),
                                 popsize=5, tol=0.01, seed=1, polish=False,
                                 init='sobol', mutation=(0.4, 1.0), recombination=0.8)
    apply(params, res.x)
    return start, list(res.x), res.fun


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('what', choices=['run', 'pass'])
    ap.add_argument('--evals', type=int, default=250)
    ap.add_argument('--carries', type=int, default=400, dest='n')
    ap.add_argument('--score-only', action='store_true')
    ap.add_argument('--shape-only', action='store_true', help='ignore legibility')
    a = ap.parse_args()

    global LEGIBILITY_ON
    LEGIBILITY_ON = not a.shape_only
    isPass = a.what == 'pass'
    params = PASS_PARAMS if isPass else RUN_PARAMS
    rep = passReport if isPass else report
    sc = passScore if isPass else score
    print(f'  {len(params)} parameters, {a.n} plays per seed, '
          f'train {TRAIN_SEEDS} / holdout {HOLDOUT_SEEDS}\n')
    rep(HOLDOUT_SEEDS, a.n, 'BEFORE (holdout)')
    if not isPass:
        print('\n  can a fan tell two backs apart?')
        legibilityReport(HOLDOUT_SEEDS[:1], max(120, a.n // 3))
    if a.score_only:
        return

    startHoldErr = sc(HOLDOUT_SEEDS, a.n)
    print(f'\n  fitting ({a.evals} evaluations)...', flush=True)
    start, best, trainErr = fit(params, a.evals, a.n, sc)
    holdErr = sc(HOLDOUT_SEEDS, a.n)

    # ⚠️ THE VERDICT IS "DID THE HOLDOUT IMPROVE", NOT A TRAIN/HOLDOUT RATIO. A ratio alone
    # calls a good fit overfitted whenever both errors are small: the pass fit came back at
    # train 0.018 / holdout 0.087 -- a 5.8x ratio, flagged -- having taken the holdout from
    # 2.167, a 25x improvement on seeds it had never seen. That is the definition of
    # generalising, and the ratio said do not ship it.
    #
    # ⚠️ THE RATIO IS STILL WORTH REPORTING, because a wide one means the exact values are
    # partly fitted to the training dice even when the direction is right -- re-fit with more
    # samples per evaluation before trusting any single constant.
    better = holdErr < startHoldErr
    tight = holdErr < trainErr * 1.5
    verdict = ('generalises' if better and tight else
               'GENERALISES, values noisy — re-fit with more samples' if better else
               'NO IMPROVEMENT ON HELD-OUT SEEDS — do not ship')
    print(f'\n  holdout {startHoldErr:.4f} -> {holdErr:.4f}   (train {trainErr:.4f})'
          f'   {verdict}\n')
    print(f'  {"parameter":>26}  {"was":>7}  {"fitted":>7}')
    for (mod, name, lo, hi), s, b in zip(params, start, best):
        edge = '  <- AT BOUND' if abs(b - lo) < 1e-6 or abs(b - hi) < 1e-6 else ''
        print(f'  {name:>26}  {s:7.3f}  {b:7.3f}{edge}')
    print()
    rep(HOLDOUT_SEEDS, a.n, 'AFTER  (holdout)')
    print('\n  ⚠️ nothing was written to disk. Copy the values across deliberately.')


if __name__ == '__main__':
    main()
