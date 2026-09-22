"""Fit the run one stage at a time, the way a carry actually happens.

⚠️ A BLIND FIT OVER EVERY KNOB CANNOT TELL YOU WHY A BAND IS WRONG (owner, 2026-09-06: *"would
it make sense fix each stage one by one? make tweaks until the stuff rate is more reasonable,
then once the runner is getting past the line, make the second band feel right"*). Seven
parameters collapse into one scalar, so the search will happily trade a correct line for a
broken deep game -- both improve the same number. Staged, every step has a visible cause and a
knob that owns it.

⚠️ THE STAGES ARE THE ENGINE'S OWN. `_resolveRunGates` already models a carry as the line, the
second level and the open field; the bands are those gates seen from the outside.

⚠️ AND EACH STAGE IS MEASURED **CONDITIONALLY**, WHICH IS WHAT MAKES THE ORDERING WORK. The
bands are shares of ALL carries, so they are coupled: fix the stuff rate and the 7-15 band moves
without touching a knob, purely because more carries now reach the second level. Asking "GIVEN
he got past the line, what happens next" gives each stage an independent target, so an earlier
stage staying fixed cannot be undone by a later one.
"""
import statistics as st

import field_state as FS
import fit as F

# Real football, as CONDITIONAL shares — each stage given the carry survived the last one.
STAGES = [
    # name,           knobs,                                     targets: (label, lo, hi, share)
    ('the line', [
        (FS, 'RUN_DRIVE_BIAS',           0.00, 1.40),
        (FS, 'BLOCKED_AT_EVEN',          0.85, 1.00),
        (FS, 'RUN_BLOCK_DECAY_PER_SECOND', 1.5 / 0.75, 9.0 / 0.75),
     ], lambda ys: _cond(ys, None, [('loss', -99.0, 0.0, 0.11), ('0-1', 0.0, 1.0, 0.09)])),

    ('through the front', [
        (FS, 'MESH_SPEED_KEPT',          0.45, 0.95),
        (FS, 'DRAG_MAX',                 0.10, 0.60),
     ], lambda ys: _cond(ys, 1.0, [('1-3', 1.0, 3.0, 0.3125), ('3-7', 3.0, 7.0, 0.375)])),

    ('the second level', [
        (FS, 'SECOND_LEVEL_CUSHION',     3.0, 12.0),
        (FS, 'SECOND_LEVEL_HOLD',        4.0, 12.0),
        (FS, 'TACKLE_AT_EVEN',           0.70, 0.95),
     ], lambda ys: _cond(ys, 7.0, [('7-15', 7.0, 15.0, 0.72)])),

    ('the last man', [
        (FS, 'LAST_LINE_CUSHION',        8.0, 24.0),
        (FS, 'LAST_LINE_HOLD',           14.0, 28.0),
     ], lambda ys: _cond(ys, 15.0, [('15-25', 15.0, 25.0, 0.43)])),
]


def _cond(ys, floor, bands):
    """Squared error of each band as a share of the carries that REACHED this stage."""
    pool = ys if floor is None else [y for y in ys if y >= floor]
    if len(pool) < 30:
        return 9.9                                  # nobody got here; the stage is unmeasurable
    err = 0.0
    for _label, lo, hi, want in bands:
        got = sum(1 for y in pool if lo <= y < hi) / len(pool)
        err += (got - want) ** 2
    return err


def bandError(ys):
    """Absolute band error in percentage points — NO ypc term.

    ⚠️ `fit.shapeError` WEIGHTS YPC AND YPC IS NOT VALID IN THIS HARNESS. Every carry starts at
    the 25, so a breakaway runs exactly 75 yards to the end zone: 25+ runs average 73.3 against
    a real 35-40. Scored on shape error, a distribution with an EMPTY 15-25 band beat one that
    filled it, purely because its mean read better -- the exact failure this project's own
    fitter comment warns about, committed by the scoring function.
    """
    n = max(1, len(ys))
    err = 0.0
    for lo, hi, want in ((-99, 0, 11.0), (0, 1, 9.0), (1, 3, 25.0), (3, 7, 30.0),
                         (7, 15, 18.0), (15, 25, 3.0), (25, 999, 4.0)):
        err += abs(100.0 * sum(1 for y in ys if lo <= y < hi) / n - want)
    return err


def describe(ys):
    n = max(1, len(ys))
    out = []
    for label, lo, hi in (('loss', -99, 0), ('0-1', 0, 1), ('1-3', 1, 3), ('3-7', 3, 7),
                          ('7-15', 7, 15), ('15-25', 15, 25), ('25+', 25, 999)):
        out.append(f"{label} {100*sum(1 for y in ys if lo<=y<hi)/n:4.1f}%")
    return f"ypc {st.mean(ys):5.2f}  med {sorted(ys)[n//2]:4.1f}  " + "  ".join(out)
