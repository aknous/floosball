"""The tackle is a struggle: legs against holds, spotted at forward progress.

Owner, 2026-09-24: *"lets work on the tackle as a real contest"*. Before this a wrap ended in one
step and the runner dragged his tackler nowhere; the hit alone could end it and a tackler could
only slow a runner, never drive him back.
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _pile(drive, speed=4.0, power=80.0):
    """A carrier going upfield at `speed`, one man wrapped on his front with this drive-back."""
    f = FS.FieldState(30.0).align()
    rb, d = f.get('rb'), f.get('lb')
    f.actors = {'rb': rb, 'lb': d}
    f.ballCarrier = 'rb'
    rb.x, rb.y, rb.power = 32.0, 0.0, power
    rb.vxs, rb.vys, rb.aimx, rb.aimy = speed, 0.0, 1.0, 0.0
    rb.heldV = (speed, 0.0)
    d.wrapping = 'rb'
    d.gripDrive = d.gripHold = drive
    d.gripMass = d.mass
    d.gripOffset = (FS.TACKLE_CONTACT_YARDS, 0.0)
    return f, rb


def _run(f, rb, seconds=2.0):
    """Step the pile with no luck in it (rng None: his legs are never taken by a roll)."""
    start, who = rb.x, None
    while f.clock < seconds and who is None:
        before = {s: a.pos for s, a in f.actors.items()}
        who = FS._drivePile(f, None, rb, [f.get('lb')], before, FS.STEP_SECONDS)
        f.clock += FS.STEP_SECONDS
    return rb.x - start, who, f.clock


class ThePileIsForces(unittest.TestCase):
    def testAStrongBackCarriesAnArmTackle(self):
        f, rb = _pile(drive=FS.carrierFight(FS.FieldState(30.0).align().get('rb')) * 0.4)
        gained, who, _t = _run(f, rb, seconds=1.0)
        self.assertIsNone(who, 'an arm tackle he out-drives does not stop him')
        self.assertGreater(gained, 2.0, f'he should carry him forward, gained {gained:.2f}')

    def testASquareHitDrivesHimBackButTheSpotIsForwardProgress(self):
        f, rb = _pile(drive=5000.0)
        gained, who, _t = _run(f, rb)
        self.assertEqual('lb', who, 'forward progress stopped: the whistle blows')
        self.assertGreaterEqual(gained, 0.0, 'driven back after contact costs him nothing')

    def testBeingStoppedIsNotBeingDown(self):
        f, rb = _pile(drive=5000.0, speed=0.5)
        before = {s: a.pos for s, a in f.actors.items()}
        who = FS._drivePile(f, None, rb, [f.get('lb')], before, FS.STEP_SECONDS)
        self.assertIsNone(who, 'a stopped runner is not down until progress has been stopped a beat')

    def testPowerCarriesFurther(self):
        weak = _run(*_pile(drive=900.0, power=65.0), seconds=0.8)[0]
        strong = _run(*_pile(drive=900.0, power=95.0), seconds=0.8)[0]
        self.assertGreater(strong, weak)


if __name__ == '__main__':
    unittest.main()
