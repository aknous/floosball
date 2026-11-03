"""Out of patience on the move, a passer throws to his best man if that beats giving up the down -- whichever way he
reads (`initiative.SCRAMBLE_GIVES_UP_BY_VALUE`).

⚠️ THE PHI/STL FILM, Q2 12:02 (owner, 2026-11-02): *"the QB rolls out and throws the ball away, but where they ended up
there was no pressure ... it doesnt seem like they even tried"*. A window-rule passer gave up the down with his receiver
29.8 open and the nearest rusher 7.5 yd away.

Run: .venv/bin/python test_scramble_gives_up.py
"""
import logging
import types
import unittest
from unittest import mock

logging.disable(logging.CRITICAL)

import initiative as I


def _decide(value):
    st = types.SimpleNamespace(now=3.9, receivers=[{'slot': 'wr2'}], field=None)
    qb = types.SimpleNamespace(discipline=99.0, experience=99.0)
    passer = types.SimpleNamespace(scrambleAt=0.0)
    got = {}
    with mock.patch.object(I, '_throwableOnTheRun', return_value=True), \
            mock.patch.object(I, '_fieldOpenness', return_value=29.8), \
            mock.patch.object(I, '_seenOpenness', return_value=23.9), \
            mock.patch.object(I, '_byWindow', return_value=True), \
            mock.patch.object(I, '_windowHeTakes', return_value=27.0), \
            mock.patch.object(I, '_throwValue', return_value=value), \
            mock.patch.object(I, '_runOdds', return_value=0.0), \
            mock.patch.object(I, '_resolveThrow', side_effect=lambda *a, **k: got.setdefault('out', 'thrown')), \
            mock.patch.object(I, '_throwItAway', side_effect=lambda *a, **k: got.setdefault('out', 'away')):
        I._scrambleDecision(st, qb, passer, {}, types.SimpleNamespace(random=lambda: 0.99))
    return got.get('out')


class OutOfPatience(unittest.TestCase):
    def test_aManWorthTheThrowGetsIt(self):
        self.assertEqual(_decide(2.09), 'thrown')

    def test_nobodyWorthItHeThrowsItAway(self):
        self.assertEqual(_decide(-0.5), 'away')


if __name__ == '__main__':
    unittest.main()
