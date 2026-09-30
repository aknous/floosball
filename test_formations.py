"""A formation is DATA. A new one is a value, not an edit to the engine.

⚠️ THE ENGINE HAD ONE FORMATION FOR EVERY PLAY IN FOOTBALL, and the tell was that the run call
reached in and moved the tight end at snap time -- a second formation expressed as a patch on
the first. Same for who a receiver blocks (`_STALK_BY_RECEIVER`), who rushes, who drops and who
reads (`RUSHERS` / `DEEP_HELP` / `SECOND_LEVEL`): all module constants the job reader consulted
directly, so "the split end cracks down instead of stalking" or "bring the safety and drop the
end" was an edit to `field_state.py` rather than a new call.

⚠️ THIS IS A DATA MOVE AND MUST NOT MOVE THE LEAGUE. Verified by dumping every actor's
alignment, front flag, technique and objective across 220 actor-states -- six gaps, two
concepts, three coverage techniques -- against a worktree at the previous commit: IDENTICAL.
The suite below pins the parts of that a diff cannot: that the defaults still reproduce the old
constants, and that a formation which is NOT the default actually changes where men stand.

⚠️ ONE ARTIFACT IS PRESERVED ON PURPOSE. A pressing corner stands at 1.0 yards, `align()`
derives `onTheLine` from that depth, and 1.0 clears the 2.5-yard front test -- so a press corner
is flagged "in the front", takes `FillGap` on a run and drops out of `edgeSetters`. Neither is
anything a corner does. It is reproduced here rather than fixed, so this change stays a data
move; case 6 pins it so the fix is a deliberate act with a failing test in front of it.

Run: .venv/bin/python test_formations.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import field_state as FS

fails = []
def expect(label, cond):
    print(f"  [{'OK' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


def run(**kw):
    f = FS.FieldState(25.0).align(techniques=kw.pop('techniques', None))
    f.callPlay(offense=kw.pop('offense', None), defense=kw.pop('defense', None))
    return f


print("\n1. The defaults reproduce the constants they replaced")
f = run(offense=FS.OffenseCall(kind='run', gap='B-right', carrier='rb'),
        defense=FS.DefenseCall(expects='run'))
# ⚠️ ELEVEN A SIDE (2026-09-24): the I's lead blocker is the blocking back; the tight end stays
# on the line.
te = f.get('hb')
expect('a run puts the lead back in the backfield',
       abs((te.x - f.los) + FS.LEAD_BACK_DEPTH) < 1e-9)
expect('and still slides him toward the hole',
       abs(te.y - FS.GAPS['B-right'] * FS.LEAD_BACK_GAP_SHARE) < 1e-9)
# ⚠️ "on the line" is the tackle's depth off the ball since the line stagger (`_inlineX`)
expect('and the tight end stays on the line', abs(f.get('te').x - (f.los + FS._inlineX())) < 1e-9)
f = run(offense=FS.OffenseCall(kind='pass'), defense=FS.DefenseCall())
expect('a pass leaves him on the line', abs(f.get('te').x - (f.los + FS._inlineX())) < 1e-9)

print("\n2. A NEW formation is a value, and it moves men")
heavy = FS.Formation('heavy', {**FS.OFFENSE_ALIGNMENT, 'wr2': (-3.0, 1.0), 'te': (0.0, -7.5)})
f = run(offense=FS.OffenseCall(kind='run', gap='B-right', formation=heavy),
        defense=FS.DefenseCall(expects='run'))
expect('the second receiver is now in the backfield', f.get('wr2').x < f.los)
expect('the tight end stays attached, wider', abs(f.get('te').y + 7.5) < 1e-9)
expect('and no engine constant was touched to do it',
       FS.OFFENSE_ALIGNMENT['wr2'] == (0.0, 16.0))

print("\n3. Who a receiver blocks rides on the call")
f = run(offense=FS.OffenseCall(kind='run', gap='B-right'), defense=FS.DefenseCall(expects='run'))
expect('the base set stalks the corner over him',
       FS.liveObjective(f.get('wr1')).stalk == 'cb1')
f = run(offense=FS.OffenseCall(kind='run', gap='B-right', stalk={'wr1': 'lb'}),
        defense=FS.DefenseCall(expects='run'))
expect('a call can send him at the linebacker instead',
       FS.liveObjective(f.get('wr1')).stalk == 'lb')
expect('and a receiver the call does not name leads the ball',
       FS.liveObjective(f.get('wr2')).stalk is None)

print("\n4. The FRONT decides who rushes and who drops")
f = run(offense=FS.OffenseCall(kind='pass'), defense=FS.DefenseCall())
expect('the end rushes in the base front', isinstance(f.get('de').objective, FS.RushPasser))
expect('the safety plays deep help', isinstance(f.get('s').objective, FS.DeepHelp))
f = run(offense=FS.OffenseCall(kind='pass'),
        defense=FS.DefenseCall(rush=('lb', 's') + FS.DEFENSE_LINE, deep=('de',)))
expect('a front that brings the safety makes him a rusher',
       isinstance(f.get('s').objective, FS.RushPasser))
expect('...and drops the end into the deep third',
       isinstance(f.get('de').objective, FS.DeepHelp))
expect('and RUSHERS itself is unchanged', 'de' in FS.RUSHERS and 's' not in FS.RUSHERS)

print("\n5. Press is a CALL now, not a rig keyword")
f = run(offense=FS.OffenseCall(kind='pass'),
        defense=FS.DefenseCall(coverage={'cb1': 'wr1'}, technique={'cb1': 'press'}))
expect('the called press walks him up', abs((f.get('cb1').x - f.los) - 1.0) < 1e-9)
expect('and labels him', f.get('cb1').technique == 'press')
f = run(techniques={'cb1': 'press'}, offense=FS.OffenseCall(kind='pass'),
        defense=FS.DefenseCall(coverage={'cb1': 'wr1'}))
expect('the setup keyword still survives standing the front up',
       abs((f.get('cb1').x - f.los) - 1.0) < 1e-9)

print("\n6. The preserved artifact -- a press corner reads as a front defender")
f = run(techniques={'cb1': 'press'}, offense=FS.OffenseCall(kind='run', gap='B-right'),
        defense=FS.DefenseCall(expects='run'))
cb = f.get('cb1')
expect('press depth still clears the front test (artifact, see the docstring)', cb.onTheLine)
expect('so he fills a gap from the numbers on a run',
       isinstance(FS.liveObjective(cb), FS.FillGap))
off = run(offense=FS.OffenseCall(kind='run', gap='B-right'), defense=FS.DefenseCall(expects='run'))
expect('an off corner does not', not off.get('cb1').onTheLine)

print(f"\n{len(fails)} failed" if fails else "\nall good")
sys.exit(1 if fails else 0)
