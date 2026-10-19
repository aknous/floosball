"""Experience (base attributes 4b, `field_state.experienced`): earned by games, around the league's average man, and it
moves decisions -- a fake is seen through more often by a veteran -- while a man with no experience recorded is the average
man, so every fixture fitted with average players is unchanged."""
import unittest

import field_state as FS
import floosball_player as FP
import base_attributes as BA


@unittest.skipUnless(FS.EXPERIENCE, 'experience is off (FLOOS_EXPERIENCE=0)')
class Experience(unittest.TestCase):
    def setUp(self):
        self.mean = FS.EXPERIENCE_MEAN
        FS.setLeagueExperience(58.0)

    def tearDown(self):
        FS.setLeagueExperience(self.mean)

    def testGrowsWithGamesAndNeverPassesAHundred(self):
        self.assertEqual(BA.experienceOf(0), 0.0)
        self.assertAlmostEqual(BA.experienceOf(BA.EXPERIENCE_GAMES), 63.2, places=1)
        self.assertLess(BA.experienceOf(10_000), 100.0001)
        self.assertLess(BA.experienceOf(28), BA.experienceOf(84))

    def testTheAverageManAndAManWithNoRecordAreUnchanged(self):
        self.assertEqual(FS.experienced({}, 80.0), 80.0)
        self.assertEqual(FS.experienced({'experience': None}, 80.0), 80.0)
        self.assertAlmostEqual(FS.experienced({'experience': 58.0}, 80.0), 80.0)

    def testARookieReadsWorseAndAVeteranBetter(self):
        rookie, vet = FS.experienced({'experience': 0.0}, 80.0), FS.experienced({'experience': 100.0}, 80.0)
        self.assertLess(rookie, 80.0)
        self.assertGreater(vet, 80.0)
        self.assertAlmostEqual(vet - rookie, 2.0 * FS.EXPERIENCE_SWING)

    def testAPlayersExperienceIsHisCareerGames(self):
        p = FP.PlayerRB(80, 80)
        self.assertEqual(p.experience, 0.0)
        p.careerStatsDict['gp'] = 112
        self.assertAlmostEqual(p.experience, BA.experienceOf(112))

    def testAVeteranSeesThroughAFakeMoreOften(self):
        class Fake:
            shows = 'run'

        def rate(exp):
            a = FS.Actor('lb', FS.DEFENSE, 0.0, 0.0, instinct=75.0, experience=exp)
            return sum(FS.seesThrough(a, Fake(), t * 0.37) for t in range(3000)) / 3000.0

        self.assertGreater(rate(100.0), rate(0.0) + 0.02)


if __name__ == '__main__':
    unittest.main()
