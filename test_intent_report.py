"""Asking a player what he is doing changes nothing (`field_state.answers`).

Owner, 2026-10-15: *"fix the intent issue first"*. The film asks every man his intent every step, and five latches
answered by writing -- the passer's held reading of the rush, his once-a-play roll on running, when he got set, and a
receiver finding the ball or drilling on a scramble -- so a taped play could come out different from the same seed
untaped (9 dropbacks in 150; the film showed a catch under an "incomplete" label). This plays real snaps and, after every
step, asks every actor his intent, failing on any job, actor or random stream the question changed. It sweeps every
objective, so the next latch an intent trips is caught here rather than in the film.
"""
import logging
import os
import sys
import unittest

logging.disable(logging.CRITICAL)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools', 'viewer'))

import field_state as FS
import export as EX

PLAYS = (('pass', 12), ('run', 4), ('punt', 3), ('ko', 3), ('fg', 3))


def _state(o):
    # containers shallow-copied, everything else by identity: a job's own fields are what a question may not change
    return {k: (v.copy() if isinstance(v, (list, dict, set)) else v) for k, v in vars(o).items()}


def _changed(before, after):
    return sorted(k for k in set(before) | set(after)
                  if k not in before or k not in after or before[k] is not after[k] and before[k] != after[k])


class AskingChangesNothing(unittest.TestCase):
    def test_everyIntentIsAReport(self):
        found = []
        step = FS.FieldState.step

        def asked(fld, *a, **kw):
            out = step(fld, *a, **kw)
            rng = getattr(fld, 'rng', None)
            for slot, man in list(fld.actors.items()):
                if man.objective is None:
                    continue
                held = [man.objective, man] + ([FS.liveObjective(man)] if FS.liveObjective(man) is not man.objective else [])
                before = [_state(o) for o in held]
                rs = rng.getstate() if rng is not None and hasattr(rng, 'getstate') else None
                man.objective.intent(man, fld)
                for o, b in zip(held, before):
                    ch = _changed(b, _state(o))
                    if ch:
                        found.append((slot, type(o).__name__, ch))
                if rs is not None and rng.getstate() != rs:
                    found.append((slot, 'rng', type(FS.liveObjective(man)).__name__))
            return out

        FS.FieldState.step = asked
        try:
            for kind, n in PLAYS:
                for seed in range(20261000, 20261000 + n):
                    EX._play(kind, seed)
        finally:
            FS.FieldState.step = step
        self.assertEqual(found[:10], [], f'{len(found)} questions changed the play')

    def test_aQuestionLeavesNoMark(self):
        """The flag a question raises is lowered again, whatever the answer."""
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.align()
        f.assignObjectives(routes={'wr1': 'go'}, dropDepth=5.0)
        for slot, man in f.actors.items():
            if man.objective is not None:
                man.objective.intent(man, f)
        self.assertFalse(FS.asked(f))


if __name__ == '__main__':
    unittest.main()
