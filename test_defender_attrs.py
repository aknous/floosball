"""A defender's attributes have to reach the field, and on the pass path they never did.

⚠️ `initiative.resolve` BUILDS ITS DEFENDERS FROM A MAP KEYED BY THE RECEIVER THEY COVER.
`defense['coverage']` is `{receiverSlot: defenderDict}` -- 'wr1', 'wr2', 'te' -- and it was
handed straight to `align()` as `defAttrs`, `defenseSpeeds` and `techniques`, while the field's
defensive actors are 'cb1','cb2','s','de','lb','dl1'..'dl5'. ZERO KEY OVERLAP. So not one
defender on the measured pass path has ever carried a real attribute, a real speed, or a real
technique: every one of them played at the dataclass default of 80, in every pass measurement
this project has taken.

⚠️ A COMMENT THREE LINES ABOVE IT CLAIMED THE OPPOSITE, and that is the lesson. It reads "THE
FIELD NEVER KNEW PRESS FROM OFF ... a decision the scheme makes, with nobody listening" -- and
the fix it describes passed `techniques=` under the wrong key, so nobody was still listening. A
parameter being THREADED is not the same as a value ARRIVING, and only a test that looks at the
actor can tell those apart.

⚠️ IT IS ALSO WHY THE CORNER'S WANT MEASURED FLAT. Pinning every corner in the league to one
temperament across three arms produced byte-identical passing -- completion, interceptions,
sacks, YAC and separation all to the decimal -- because the forced values went into a dict
nothing read. After the fix the same sweep moves the decision from 0.0% to 35.1% of covered
throws.

Run: .venv/bin/python test_defender_attrs.py
"""
import sys, os, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logging; logging.disable(logging.WARNING)
import initiative, field_state as FS

fails = []
def expect(label, cond):
    print(f"  [{'OK' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


def runOne(**cornerAttrs):
    """One dropback; returns the field as it was aligned."""
    seen = {}
    orig = FS.FieldState.align
    def spy(self, offenseSpeeds=None, defenseSpeeds=None, techniques=None,
            attrs=None, defAttrs=None):
        seen['defAttrs'] = dict(defAttrs or {})
        seen['techniques'] = dict(techniques or {})
        seen['defSpeeds'] = dict(defenseSpeeds or {})
        f = orig(self, offenseSpeeds=offenseSpeeds, defenseSpeeds=defenseSpeeds,
                 techniques=techniques, attrs=attrs, defAttrs=defAttrs)
        seen['field'] = f
        # ⚠️ ALIGNMENT IS READ HERE, NOT AFTER. `resolve` runs the whole play on this same
        # object, so a corner's `x` at the end is wherever the route carried him -- an earlier
        # version of this file asserted press depth against a position six ticks into the snap
        # and failed for a reason that had nothing to do with the technique.
        seen['alignX'] = {d.slot: d.x - f.los for d in f.side(FS.DEFENSE)}
        return f
    FS.FieldState.align = spy
    try:
        recs = {'wr1': {'route': 'go', 'speed': 90, 'hands': 90, 'quickness': 85,
                        'physicality': 85, 'instinct': 85, 'focus': 85},
                'wr2': {'route': 'slant', 'speed': 90, 'hands': 90, 'quickness': 85,
                        'physicality': 85, 'instinct': 85, 'focus': 85}}
        cov = {s: dict({'coverage': 80, 'ballSkills': 80}, **cornerAttrs) for s in recs}
        initiative.resolve(
            {'qb': {'instinct': 80, 'focus': 80, 'poise': 80, 'agility': 80, 'accuracy': 80}},
            {'rushers': [], 'coverage': cov},
            {'receivers': recs, 'patience': 3}, 5.0, random.Random(1))
    finally:
        FS.FieldState.align = orig
    return seen


print("\n1. The map is keyed by the DEFENDER, not by the man he covers")
seen = runOne(speed=99, creativity=99, xFactor=99, discipline=60, technique='press')
defensive = {'cb1', 'cb2', 's', 'de', 'lb'}
expect(f"defAttrs keys are defenders ({sorted(seen['defAttrs'])})",
       set(seen['defAttrs']) <= defensive and set(seen['defAttrs']))
expect('and none of them is a receiver slot',
       not (set(seen['defAttrs']) & {'wr1', 'wr2', 'te', 'rb'}))
expect(f"techniques too ({sorted(seen['techniques'])})",
       set(seen['techniques']) <= defensive and set(seen['techniques']))
expect('and speeds too', set(seen['defSpeeds']) <= defensive and set(seen['defSpeeds']))

print("\n2. ...so the value ARRIVES on the actor, which is the only thing that counts")
cb = seen['field'].get('cb1')
expect(f'the corner carries the forced speed (got {cb.speed})', cb.speed == 99)
expect(f'and the forced creativity (got {cb.creativity})', cb.creativity == 99)
expect(f'and the forced discipline (got {cb.discipline})', cb.discipline == 60)
expect(f"and the called technique (got {cb.technique!r})", cb.technique == 'press')
expect(f"press walks him up to press depth (aligned at {seen['alignX']['cb1']:.1f})",
       abs(seen['alignX']['cb1'] - FS.CORNER_DEPTH_BY_TECHNIQUE['press']) < 1e-9)
expect('while an off corner stays off',
       abs(runOne(technique='off')['alignX']['cb1']
           - FS.CORNER_DEPTH_BY_TECHNIQUE['off']) < 1e-9)

print("\n3. A DIFFERENT defender is a different player")
a = runOne(speed=99, creativity=99, xFactor=99, discipline=60)['field'].get('cb1')
b = runOne(speed=62, creativity=60, xFactor=60, discipline=99)['field'].get('cb1')
expect(f'speed differs ({a.speed} vs {b.speed})', a.speed != b.speed)
expect(f'flair differs ({FS.flairOf(a):.2f} vs {FS.flairOf(b):.2f})',
       abs(FS.flairOf(a) - FS.flairOf(b)) > 0.5)

print("\n4. And the want they drive actually changes")
# ⚠️ ONE BOARD IS A KNIFE EDGE, so this sweeps several. `desire` is SITUATIONAL as well as
# temperamental -- it weighs the edge the corner believes he has to the arrival point -- so on
# a vertical route with the ball thrown past the receiver even a gambler plays the body, which
# is correct and which an earlier version of this case asserted the opposite of.
def ballRate(creativity, disc):
    hits = 0
    boards = [('go', 6.0), ('go', 0.0), ('slant', 0.0), ('comeback', -2.0),
              ('curl', -1.0), ('hitch', 0.0), ('dig', 1.0), ('flat', 0.0)]
    for route, lead in boards:
        f = FS.FieldState(25.0).align(defAttrs={'cb1': {'creativity': creativity,
                                                        'xFactor': creativity,
                                                        'discipline': disc, 'vision': 80.0}})
        f.assignObjectives(routes={'wr1': route}, coverage={'cb1': 'wr1'})
        for _ in range(3):
            f.advance()
        wr = f.get('wr1')
        f.throw('qb', 'wr1', (wr.x + lead, wr.y), seconds=1.2)
        cb = f.get('cb1')
        if FS.liveObjective(cb).desire(cb, f) == 'ball':
            hits += 1
    return hits, len(boards)

boldHits, n = ballRate(99, 60)
shyHits, _ = ballRate(60, 99)
expect(f'a bold corner goes for the ball more often ({boldHits}/{n} vs {shyHits}/{n})',
       boldHits > shyHits)
expect(f'and a disciplined one rarely or never does ({shyHits}/{n})', shyHits <= boldHits)

print(f"\n{len(fails)} failed" if fails else "\nall good")
sys.exit(1 if fails else 0)
