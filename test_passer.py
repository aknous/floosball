"""The quarterback decides what to do about the rush, and it is his decision.

⚠️ HE WAS THE ONLY POSITION IN THE ENGINE WITH NO AGENCY, and the most impactful one in it --
`FLOOS_POS_FORCE` measures him at +2.52 wins, roughly double a running back. His objective was
`Dropback`: fifteen lines, retreat and hold, and the only objective in the file with no
`desire`. Every real decision he made lived in `initiative.py` as procedural resolver code the
actor engine could not see, and "throw it away" was not a decision at all -- it was a value
assigned to `st.outcome` when nothing else had worked, so he could not choose to eat one and no
attribute could make him better or worse at choosing.

⚠️ HE DECIDES ON WHAT HE FEELS, NOT WHAT IS TRUE. `pocketRead` is vision-scaled and already able
to be wrong: a blind passer feels a clean pocket while a free rusher closes, a jumpy one flushes
from a pocket that was fine. Case 3 pins that the attribute is actually read.

⚠️ AND `poise` WAS NOT ON THE FIELD AT ALL -- a key on `initiative`'s quarterback dict that never
reached an `Actor`, so every passer in the league would have panicked in unison. Fourth
attribute this session found being read after never being plumbed. Case 4 pins the wiring.

Run: .venv/bin/python test_passer.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logging; logging.disable(logging.WARNING)
import field_state as FS

fails = []
def expect(label, cond):
    print(f"  [{'OK' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


def wants(felt, poise=80, agility=80, flair=80, held=2.0, discipline=80):
    real = FS.pocketRead
    FS.pocketRead = lambda f, q, rng=None: felt
    try:
        o = FS.Passer(depth=5.0); o.held = held
        a = FS.Actor(slot='qb', side=FS.OFFENSE, x=0, y=0, poise=poise,
                     agility=agility, creativity=flair, xFactor=flair, discipline=discipline)
        return o.desire(a, None)
    finally:
        FS.pocketRead = real


print("\n1. A clean pocket is worked, not fled")
expect('feels nothing -> hold', wants(None) == 'hold')
expect('plenty of time -> hold', wants(2.0) == 'hold')

print("\n2. Pressure forces a decision, and poise decides how late")
expect('a jumpy passer bails at 1.4s', wants(1.4, poise=62) != 'hold')
expect('a neutral one still holds there', wants(1.4, poise=80) == 'hold')
expect('a poised one holds at 0.7s', wants(0.7, poise=95) == 'hold')
expect('a neutral one does not', wants(0.7, poise=80) != 'hold')

print("\n2b. Discipline decides whether he gives up the down or stands in (owner, 2026-09-24)")
expect('a disciplined passer throws it away as soon as he must act',
       wants(1.0, discipline=100) == 'away')
expect('a reckless one stands in with the same clock',
       wants(1.0, discipline=60) == 'stand')
expect('and even he gives it up at the last instant',
       wants(0.0, discipline=65) == 'away')
expect('standing in is not the same as working a clean pocket', wants(2.0) == 'hold')

print("\n3. What he does about it is his athleticism and his nerve")
expect('a mobile, bold passer runs', wants(0.3, poise=95, agility=95, flair=95) == 'escape')
expect('a statue gets rid of it', wants(0.3, poise=62, agility=62, flair=62) == 'away')

print("\n4. ...and he will not throw one away before he has looked")
# under pressure but before he has looked he stands in ('stand'; 'hold' is a clean pocket now)
expect('early in the down he stands in instead', wants(0.3, poise=62, agility=62, held=0.0) == 'stand')
expect('later in the down he lets it go', wants(0.3, poise=62, agility=62, held=2.0) == 'away')

print("\n5. `poise` reaches the field at all")
f = FS.FieldState(25.0).align(attrs={'qb': {'poise': 95.0}})
expect(f'the actor carries it (got {f.get("qb").poise})', f.get('qb').poise == 95.0)
g = FS.FieldState(25.0).align(attrs={'qb': {'focus': 70.0}})
expect(f'and falls back to focus when poise is absent (got {g.get("qb").poise})',
       g.get('qb').poise == 70.0)

print("\n6. He is handed the objective on a pass, and HandOff on a run")
f = FS.FieldState(25.0).align()
f.assignObjectives(routes={'wr1': 'go'}, coverage={'cb1': 'wr1'})
expect('a pass gives him Passer', isinstance(FS.liveObjective(f.get('qb')), FS.Passer))
g = FS.FieldState(25.0).align()
g.assignRunObjectives(gap='B-right', carrier='rb')
# the quarterback holds the ball at a run's snap and hands it off at the mesh (2026-09-23)
expect('a run gives him HandOff', isinstance(FS.liveObjective(g.get('qb')), FS.HandOff))

print(f"\n{len(fails)} failed" if fails else "\nall good")
sys.exit(1 if fails else 0)
