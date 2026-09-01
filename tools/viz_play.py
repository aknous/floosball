"""Rudimentary top-down view of a play as `field_state` resolves it.

    .venv/bin/python tools/viz_play.py

⚠️ WORTH ITS KEEP ALREADY. Reading positions out of number columns hid three faults that
were obvious the moment they were drawn: the QUARTERBACK sprinting 20 yards downfield
(`FieldState._defaultTarget` runs any ball carrier at the goal line, and `align()` hands
the QB the ball — correct in isolation, wrong for a dropback), a dig breaking AWAY from
the field, and the back standing still with no route at all.

x is downfield and runs up the page; y is lateral. Offense: Q R 1 2 T. Defense: e l c C S.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import initiative as I, field_state as fs

MARK = {'qb':'Q','rb':'R','wr1':'1','wr2':'2','te':'T',
        'de':'e','lb':'l','cb1':'c','cb2':'C','s':'S'}

def draw(f, title, depthFrom=-6, depthTo=30, wide=20):
    """x = downfield (rows), y = lateral (cols). Offense marks upper-case-ish, defense lower."""
    rows = []
    print(f"\n{title}")
    print("        " + "".join("|" if c % 10 == 0 else " " for c in range(-wide, wide+1)))
    for x in range(depthTo, depthFrom-1, -2):
        line = [' '] * (2*wide + 1)
        for a in f.actors.values():
            if abs(a.x - x) <= 1.0 and abs(a.y) <= wide:
                col = int(round(a.y)) + wide
                line[col] = MARK.get(a.slot, '?')
        marker = '=' if x == 0 else ' '
        print(f"  {x:3d} {marker} " + "".join(line))
    print("        " + "".join("|" if c % 10 == 0 else " " for c in range(-wide, wide+1)))
    print("          (y: left -22 .. +22)   '=' is the line of scrimmage")

def run(concept, rounds=5):
    f = fs.FieldState(lineOfScrimmage=0.0).align()
    for rs, ds in I._COVER_BY_RECEIVER.items():
        d = f.get(ds)
        if d is not None and f.get(rs) is not None:
            d.assignment = rs
    draw(f, "SNAP")
    for rnd in range(1, rounds+1):
        f.advance(targets={r['slot']: t for r in concept
                           for t in [I._routeTarget(f, r, rnd)] if t})
        draw(f, f"after round {rnd}")
    return f

if __name__ == '__main__':
    run([{'slot':'wr1','route':'go','speed':88.0},
         {'slot':'wr2','route':'slant','speed':84.0},
         {'slot':'te','route':'dig','speed':80.0}], rounds=4)
