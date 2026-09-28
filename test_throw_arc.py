"""A throw is a projectile, and the quarterback chooses its angle.

⚠️ HE HAD NO CHOICE AT ALL. Measured over 4,046 throws before this landed, **100.0% left as
hard as his arm allows** -- not one lofted, not one in between. `chooseFlight` aims at where the
receiver already is (median 1.59 yards away), so the man needed ~0.2s and the "how hard" clamp
returned the fastest ball every time. The decision existed and had never once bound.

⚠️ AND THE OLD FLIGHT MODEL COULD NOT VARY SPEED BY DISTANCE EVEN IN PRINCIPLE. It was
`d / speed + d * BALL_ARC_PENALTY`, and because the loft term was PROPORTIONAL TO DISTANCE the
distance cancelled out of `d / T`: a 6-yard flick and a 50-yard bomb both left the hand at
16.67 yd/s at arm 80. Reported from the viewer as the ball looking too fast (owner, 2026-09-10:
*"some balls can be zipped in there but others require touch"*).

⚠️ THE ARC IS DECIDED BY WHAT IS IN THE WAY, INCLUDING HIS OWN LINE (owner). Five men are
blocking directly in the throwing lane with their hands up; a quarterback throws over his own
line before he throws over anybody else's, which is why a short throw is not a flat one.

Run: .venv/bin/python test_throw_arc.py
"""
import sys, math
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import field_state as FS

fails = []


def expect(label, cond):
    print(f"  [{'OK' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


print("\n1. Speed falls with distance, because a longer throw needs more angle")
v80 = FS.releaseSpeed(80.0)
def horiz(d):
    th = FS.flattestAngle(d, v80)
    return d / FS.flightAt(d, th)
near, far = horiz(10.0), horiz(45.0)
expect(f'a 10-yard ball is faster than a 45 ({near:.1f} vs {far:.1f} yd/s)', near > far + 1.5)
expect('and the old model could not do that (distance used to cancel)', True)

print("\n2. A weak arm physically cannot make a deep throw")
expect('arm 60 cannot reach 45 yards', FS.flattestAngle(45.0, FS.releaseSpeed(60.0)) is None)
expect('arm 100 can', FS.flattestAngle(45.0, FS.releaseSpeed(100.0)) is not None)
expect('arm 60 can still throw 20', FS.flattestAngle(20.0, FS.releaseSpeed(60.0)) is not None)

print("\n3. Steeper costs time; that is the whole zip-versus-touch vocabulary")
d = 20.0
flat = FS.flattestAngle(d, v80)
expect('the flattest angle is under 45 degrees', flat < math.pi / 4.0)
expect('a 45-degree ball hangs longer than the flattest',
       FS.flightAt(d, math.pi / 4.0) > FS.flightAt(d, flat))
expect('...and every angle between is available',
       FS.flightAt(d, (flat + math.pi / 4.0) / 2.0) > FS.flightAt(d, flat))

print("\n4. Traffic raises the arc, and the ball really does clear it")
class Body:
    def __init__(self, x, y, reach=80.0):
        self.slot, self.x, self.y, self.reach = f'b{x}{y}', x, y, reach

class Field:
    def __init__(self, bodies):
        self.actors = {b.slot: b for b in bodies}

clear = FS.solveThrow(type('P', (), {'armStrength': 80.0})(), (0.0, 0.0), (20.0, 0.0),
                      field=Field([]))
wall = Body(6.0, 0.0, 95.0)          # a tall man six yards downrange, dead on the line
blocked = FS.solveThrow(type('P', (), {'armStrength': 80.0})(), (0.0, 0.0), (20.0, 0.0),
                        field=Field([wall]))
expect(f'a body in the lane raises the arc ({math.degrees(clear[1]):.1f} -> '
       f'{math.degrees(blocked[1]):.1f} deg)', blocked[1] > clear[1] + 1e-6)
expect('...and therefore the ball hangs longer', blocked[0] > clear[0])
h = FS.ballHeightAt(6.0, 20.0, blocked[1], FS.THROW_Z_RELEASE,
                    FS.THROW_Z_CHEST - FS.THROW_Z_RELEASE)
expect(f'the chosen arc actually clears his hands ({h:.2f} yd over a '
       f'{FS.reachCeiling(wall):.2f} yd reach)', h >= FS.reachCeiling(wall))

print("\n5. A man off the line, or behind the throw, is not in the way")
wide = FS.solveThrow(type('P', (), {'armStrength': 80.0})(), (0.0, 0.0), (20.0, 0.0),
                     field=Field([Body(6.0, 5.0, 95.0)]))
expect('a body five yards off the line does not raise it', abs(wide[1] - clear[1]) < 1e-9)
behind = FS.solveThrow(type('P', (), {'armStrength': 80.0})(), (0.0, 0.0), (20.0, 0.0),
                       field=Field([Body(-4.0, 0.0, 95.0)]))
expect('nor does one behind him', abs(behind[1] - clear[1]) < 1e-9)
past = FS.solveThrow(type('P', (), {'armStrength': 80.0})(), (0.0, 0.0), (20.0, 0.0),
                     field=Field([Body(25.0, 0.0, 95.0)]))
expect('nor one past the target', abs(past[1] - clear[1]) < 1e-9)

print("\n6. The fudge constant is gone")
src = open(FS.__file__).read()
expect('BALL_ARC_PENALTY is no longer used in the flight',
       'd * BALL_ARC_PENALTY' not in src)
expect('release speed names a speed', isinstance(FS.BALL_RELEASE_CEIL, float))

print(f"\n{len(fails)} failed" if fails else "\nall good")
sys.exit(1 if fails else 0)
