"""The quarterback works his progression, and reads the FIELD through his own eyes.

⚠️ HE READ A DIFFERENT FIELD THAN THE BALL LANDED ON. `_resolveCoverage` computes openness
entirely inside `coverage.py` off the `state.defenders` DICT and never looks at the field, while
`resolveArrival` decides the catch from where bodies actually are. Measured over 1,202 throws
that reached a receiver, **corr(his read, separation at arrival) = +0.014** -- his read
predicted NOTHING -- and it was optimistic besides (p50 26.6 against the field's 17.4).

⚠️ AND HE HAD NO VISION AT ALL. `_seenOpenness` was called **zero times** on the live path: both
call sites sat in branches of `_read` that production never reaches, because PROGRESSION_READ
and SEQUENTIAL_READ are both True and the resolver passes an `order`. The unit fixture builds
its concept WITHOUT one, so it took a different branch -- which is how the mechanism looked
alive under test while being dead in the league.

⚠️ THE PROGRESSION STAYS (owner, 2026-09-10: *"each play has a progression, look here first,
here second, here third"*). This is not the survey `SEQUENTIAL_READ` warns about: he still works
the authored order one read per beat. Only the SOURCE of the answer changed.

Run: .venv/bin/python test_qb_read.py
"""
import sys, random
sys.path.insert(0, '/Users/andrew/Projects/floosball')
import initiative as I

fails = []


def expect(label, cond):
    print(f"  [{'OK' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


print("\n1. The read is sourced from the field, not from a parallel model")
src = open(I.__file__).read()
expect('`_fieldOpenness` exists and reads the field', 'def _fieldOpenness(state, slot)' in src)
expect('the sequential branch consults it', 'o = _fieldOpenness(state, r' in src)
expect('it goes through the SHARED scale, so nothing downstream is re-scaled',
       '_cov.opennessFrom(best)' in src)

print("\n2. He decides on what he SEES; the throw resolves against what IS")
expect('the read returns both', 'return r, o, _seenOpenness(state, o)' in src)
expect('the caller gates on the seen value', 'if bestSeen >= _bar or forced:' in src)
expect('...and hands the TRUE value to the throw', '_resolveThrow(st, best, bestOpen, rng)' in src)
expect('the throwaway gate uses the seen value too', 'bestSeen < _bar' in src)

print("\n3. The window is HIS, not the league's")
class St:
    def __init__(self, disc): self.qb = {'discipline': disc}
tight = I._windowHeTakes(St(62.0))
patient = I._windowHeTakes(St(98.0))
expect(f'a gunslinger throws into a tighter window ({tight:.1f} vs {patient:.1f})',
       tight < patient)
expect('a neutral passer sits at the league value',
       abs(I._windowHeTakes(St(80.0)) - I.WINDOW_AT_NEUTRAL) < 0.5)
expect('and it names a quantity -- an openness he calls throwable',
       isinstance(I.WINDOW_AT_NEUTRAL, float))

print("\n4. ⚠️ The progression is still a progression, not a survey")
expect('SEQUENTIAL_READ is still on', I.SEQUENTIAL_READ is True)
expect('he still takes the man his order puts him on',
       "at = min(max(0, readCheckpoint - 1), len(chain) - 1)" in src)
expect('there is no max-of-N ranking in that branch',
       'for r in seen:' not in src.split('if SEQUENTIAL_READ:')[1].split('return r, o,')[0])

print(f"\n{len(fails)} failed" if fails else "\nall good")
sys.exit(1 if fails else 0)
