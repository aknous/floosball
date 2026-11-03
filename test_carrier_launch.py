"""A man carrying the ball builds speed at `field_state.CARRIER_LAUNCH_SHARE` of his launch (owner, 2026-11-03: *"yes switch
it on at 75%"*), and the forecast reads him the same way (`moverOf`).

Run: .venv/bin/python test_carrier_launch.py
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _rb(carrying):
    f = FS.FieldState(30.0).align()
    rb = f.get('rb')
    if carrying:
        f.ballCarrier = 'rb'
        rb.objective = FS.carrySkill()
    return f, rb


class HeBuildsSpeed(unittest.TestCase):
    def test_itIsOnAt75(self):
        self.assertEqual(FS.CARRIER_LAUNCH_SHARE, 0.75)

    def test_theForecastReadsACarrierAtTheShare(self):
        f, rb = _rb(True)
        _g, other = _rb(False)
        self.assertAlmostEqual(FS.moverOf(rb, f).launch, FS.moverOf(other, _g).launch * FS.CARRIER_LAUNCH_SHARE)

    def test_aManWithoutTheBallSprintsAsBefore(self):
        f, rb = _rb(False)
        self.assertAlmostEqual(FS.moverOf(rb, f).launch, FS.launchOf(rb.agility, rb.power))


if __name__ == '__main__':
    unittest.main()
