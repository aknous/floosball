"""A catch reads how the receiver is MOVING and how hard the ball was thrown.

⚠️ THE CATCH READ DISTANCE AND NEVER RELATIVE MOTION. `catchStretch` says how far he had to
reach; nothing said which way he was going when he got there. So a ball led into a receiver's
stride and one thrown behind him that he must reverse for were the SAME catch at the SAME odds
-- which contradicts the standing rule that a receiver preserves his velocity through a catch
unless an underthrow forces a reversal (owner, 2026-09-09).

⚠️ AND BALL SPEED WAS UNREAD THOUGH IT WAS ALWAYS THERE. `chooseFlight` already lets the
quarterback pick his flight time between the fastest ball his arm owns and the ballistic
slowest, so a bullet and a touch pass are already a DECISION -- nothing downstream could tell
them apart. Measured on the controlled population before this landed (arrivals the receiver
actually reached, gap <= 1.0 and stretch < 0.15, n=2744): completion by velocity carried AWAY
from the ball ran 0.750 / 0.803 / 0.727 across the populated bands -- flat, because no term
existed.

⚠️ THE HARD-BALL PENALTY IS AN INTERACTION WITH `hands`, NOT AN ADDITIVE TERM (owner,
2026-09-10). Additive taxes every receiver equally, which is the opposite of the point.

⚠️ ONE FUNCTION SERVES THE RECEIVER AND THE DEFENDER, per the governing rule that role decides
what BODY a man has and never what PHYSICS he gets. Only the skill attribute differs (`hands`
against `ballSkills`).

Run: .venv/bin/python test_catch_physics.py
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import field_state as FS

fails = []


def expect(label, cond):
    print(f"  [{'OK' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


class Body:
    """A man at the origin, running at `vxs` yards a second along +x."""
    def __init__(self, vxs=0.0, vys=0.0):
        self.x = self.y = 0.0
        self.vxs, self.vys = vxs, vys


AHEAD, BEHIND = (5.0, 0.0), (-5.0, 0.0)
# ⚠️ RELATIVE TO THE CLEAN SPEED, which is the league's average fastball (2026-09-25). These were
# 15 and 22 against a 17 yd/s bar; at the new bar 22 is a routine ball and 'hard' would test nothing.
SOFT, HARD = FS.CATCH_CLEAN_SPEED - 8.0, FS.CATCH_CLEAN_SPEED + 5.0

print("\n1. A ball behind him is harder BECAUSE HE IS MOVING")
still = FS.catchDifficulty(Body(0.0), BEHIND, SOFT, 80.0)
running = FS.catchDifficulty(Body(8.0), BEHIND, SOFT, 80.0)
expect('standing still, a ball behind him costs nothing extra', abs(still) < 1e-9)
expect('at full stride it costs real difficulty', running > 0.25)
expect('and the cost rises with his speed',
       FS.catchDifficulty(Body(8.0), BEHIND, SOFT, 80.0)
       > FS.catchDifficulty(Body(4.0), BEHIND, SOFT, 80.0) > 0.0)

print("\n2. Running AT the ball is never penalised")
expect('a ball led into his stride costs nothing',
       abs(FS.catchDifficulty(Body(8.0), AHEAD, SOFT, 80.0)) < 1e-9)
expect('...at any speed',
       abs(FS.catchDifficulty(Body(2.0), AHEAD, SOFT, 80.0)) < 1e-9)

print("\n3. It is the DIRECTION of travel, not the facing")
# Same body, same speed, ball on either side: only the sign of the closing term differs.
expect('behind costs more than ahead at identical speed',
       FS.catchDifficulty(Body(6.0), BEHIND, SOFT, 80.0)
       > FS.catchDifficulty(Body(6.0), AHEAD, SOFT, 80.0))

print("\n4. A hard ball is harder, and `hands` is what decides how much")
poor = FS.catchDifficulty(Body(), AHEAD, HARD, 62.0)
good = FS.catchDifficulty(Body(), AHEAD, HARD, 95.0)
expect('a bullet troubles poor hands', poor > 0.08)
expect('elite hands are very nearly immune to it', good < poor * 0.25)
expect('a soft ball troubles nobody',
       abs(FS.catchDifficulty(Body(), AHEAD, SOFT, 62.0)) < 1e-9)
expect('the penalty grows with ball speed',
       FS.catchDifficulty(Body(), AHEAD, FS.CATCH_CLEAN_SPEED + 5.0, 62.0)
       > FS.catchDifficulty(Body(), AHEAD, FS.CATCH_CLEAN_SPEED + 1.0, 62.0) > 0.0)

print("\n5. ⚠️ IT IS AN INTERACTION, NOT AN ADDITIVE TERM")
# If it were additive, the hard-ball cost would be the same whatever the hands.
gapPoor = (FS.catchDifficulty(Body(), AHEAD, HARD, 62.0)
           - FS.catchDifficulty(Body(), AHEAD, SOFT, 62.0))
gapGood = (FS.catchDifficulty(Body(), AHEAD, HARD, 95.0)
           - FS.catchDifficulty(Body(), AHEAD, SOFT, 95.0))
expect('the hard-ball cost DEPENDS on the hands catching it', gapPoor > gapGood * 3.0)

print("\n5b. A ball at his body is caught in stride, whatever side of centre it is on")
expect('a ball a few inches behind his centre costs nothing',
       abs(FS.catchDifficulty(Body(8.0), (-0.2, 0.0), SOFT, 80.0)) < 1e-9)
expect('...and one a full body past him costs the momentum',
       FS.catchDifficulty(Body(8.0), (-2.0 * FS.BODY_RADIUS, 0.0), SOFT, 80.0)
       >= FS.catchDifficulty(Body(8.0), BEHIND, SOFT, 80.0) - 1e-9)

print("\n6. One function, both men -- only the BODY differs")
src = open(FS.__file__).read()
expect('the receiver goes through it', 'catchDifficulty(r, b.at, ballSpeed, r.hands)' in src)
expect('the defender goes through the same one',
       'catchDifficulty(best, b.at, ballSpeed, best.ballSkills)' in src)
expect('ball speed is read from the ball, not assumed', '_bv = b.vel()' in src)

print("\n7. The constants name physical quantities (§14.1e)")
expect('a clean-catch SPEED', isinstance(FS.CATCH_CLEAN_SPEED, float))
expect('a rate per yard-per-second of ball speed', isinstance(FS.CATCH_HARD_PER_YDS, float))
expect('a rate per yard-per-second of his own velocity', isinstance(FS.CATCH_AWAY_PER_YDS, float))

print(f"\n{len(fails)} failed" if fails else "\nall good")
sys.exit(1 if fails else 0)
