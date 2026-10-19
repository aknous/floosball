"""Base attributes step 5: a player of the old generation regenerated from bases keeps his card (rating within
`REGEN_RATING_TOLERANCE`), the same draw every time (seeded by his id), his bases round-trip through the stored form, and
loading a player with none clears whatever his constructor drew. The rating stretch belongs only to base-drawn skills."""
import unittest

import base_attributes as BA
import floosball_player as FP


def oldPlayer(cls, pid, seed=82):
    flag = BA.BASE_ATTRIBUTES
    BA.BASE_ATTRIBUTES = False
    try:
        p = cls(seed, seed - 4)
    finally:
        BA.BASE_ATTRIBUTES = flag
    p.id = pid
    p.updateRating()
    return p


class Regeneration(unittest.TestCase):
    def testHisCardHolds(self):
        for i, cls in enumerate((FP.PlayerQB, FP.PlayerRB, FP.PlayerWR, FP.PlayerTE, FP.PlayerK) * 8):
            p = oldPlayer(cls, 500 + i, 66 + (i * 7) % 30)
            before, after = BA.regeneratePlayer(p)
            self.assertTrue(BA.hasBases(p))
            self.assertLessEqual(abs(after - before), BA.REGEN_RATING_TOLERANCE, cls.__name__)
            self.assertEqual(after, p.playerRating)

    def testTheSameDrawEveryTime(self):
        a, b = oldPlayer(FP.PlayerWR, 77), oldPlayer(FP.PlayerWR, 77)
        b.attributes.__dict__.update({k: v for k, v in a.attributes.__dict__.items() if not isinstance(v, dict)})
        b.updateRating()
        BA.regeneratePlayer(a)
        BA.regeneratePlayer(b)
        self.assertEqual(BA.stateOf(a), BA.stateOf(b))

    def testTheStoredFormRoundTrips(self):
        p = oldPlayer(FP.PlayerRB, 31)
        BA.regeneratePlayer(p)
        state, speed, rating = BA.stateOf(p), p.attributes.speed, p.playerRating
        q = oldPlayer(FP.PlayerRB, 31)
        # what the database restores besides his bases (his personality modifiers feed xFactor)
        q.attributes.__dict__.update({k: v for k, v in p.attributes.__dict__.items() if not isinstance(v, dict)})
        BA.loadState(q, state)
        BA.syncSkills(q)
        self.assertEqual(BA.stateOf(q), state)
        self.assertEqual((q.attributes.speed, q.playerRating), (speed, rating))

    def testLoadingNoBasesClearsTheConstructorsDraw(self):
        flag = BA.BASE_ATTRIBUTES
        BA.BASE_ATTRIBUTES = True
        try:
            p = FP.PlayerTE(80, 80)
        finally:
            BA.BASE_ATTRIBUTES = flag
        self.assertTrue(BA.hasBases(p))
        BA.loadState(p, None)
        self.assertFalse(BA.hasBases(p))
        self.assertIsNone(BA.stateOf(p))

    def testAnOldPlayerIsNotStretched(self):
        flag = BA.BASE_ATTRIBUTES
        try:
            BA.BASE_ATTRIBUTES = False
            p = oldPlayer(FP.PlayerQB, 9, 90)
            plain = p.playerRating
            BA.BASE_ATTRIBUTES = True
            p.updateRating()
            self.assertEqual(p.playerRating, plain)
        finally:
            BA.BASE_ATTRIBUTES = flag


if __name__ == '__main__':
    unittest.main()
