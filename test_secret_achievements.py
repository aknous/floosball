"""Secret achievement fixes (2026-12-01 review).

  * Giant Slayer read `FantasyRoster` / `FantasyRosterPlayer`, which the fantasy/cards
    fusion left unwritten, so it could never fire (0 earns on prod in 17 seasons). It now
    reads the lineup banked with the week's card bonus, as does Blank.
  * Completist and Full Spectrum asked for a "base" card. The bottom two editions were
    renamed (standard -> base, base -> metallic), so "base" became the free floor print and
    both asked for the starter print of a diamond-level player.
  * Faithful went to every dormant account with a favorite team; it now needs a sign-in
    during the season.
  * Blank's bar (20 FP) was below every full-lineup week on prod since season 13.

Run: .venv/bin/python -m pytest -q test_secret_achievements.py
"""

import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import logging
logging.disable(logging.CRITICAL)

import managers  # noqa: F401  (breaks the floosball_game circular import)


def _source(path):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), path)) as fh:
        return fh.read()


class CollectibleEditionTests(unittest.TestCase):
    def test_set_completion_counts_every_pack_edition_and_not_the_floor_print(self):
        from managers.achievementManager import COLLECTIBLE_EDITIONS
        from managers.cardManager import EDITION_BASE_WEIGHTS
        packEditions = {e for e, w in EDITION_BASE_WEIGHTS.items() if w > 0}
        floorEditions = {e for e, w in EDITION_BASE_WEIGHTS.items() if w == 0}
        self.assertEqual(set(COLLECTIBLE_EDITIONS), packEditions)
        self.assertFalse(set(COLLECTIBLE_EDITIONS) & floorEditions)

    def test_descriptions_name_the_metallic_print(self):
        src = _source("database/connection.py")
        for key in ("full_spectrum", "completist"):
            m = re.search(r'"key": "%s".*?"description": "([^"]+)"' % key, src, re.S)
            self.assertIsNotNone(m, key)
            self.assertIn("metallic", m.group(1))
            self.assertNotIn("base", m.group(1))


class BankedLineupTests(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from database.models import Base, WeeklyCardBonus, FantasyRoster
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine, tables=[
            FantasyRoster.__table__, WeeklyCardBonus.__table__])
        self.session = sessionmaker(bind=self.engine)()
        self.WCB = WeeklyCardBonus

    def tearDown(self):
        self.session.close()

    def _add(self, userId, week, payload):
        self.session.add(self.WCB(roster_id=userId, user_id=userId, season=5, week=week,
                                  bonus_fp=0.0, breakdowns_json=json.dumps(payload)))
        self.session.commit()

    def test_reads_the_new_and_old_breakdown_formats(self):
        from managers.seasonManager import SeasonManager
        ids = [11, 12, 13, 14, 15, 16]
        self._add(1, 3, {"breakdowns": [{"playerId": p} for p in ids], "equationSummary": {}})
        self._add(2, 3, [{"playerId": p} for p in ids])
        self.assertEqual(SeasonManager._bankedLineupPlayerIds(self.session, 1, 5, 3), ids)
        self.assertEqual(SeasonManager._bankedLineupPlayerIds(self.session, 2, 5, 3), ids)

    def test_skips_rows_without_a_player_and_dedupes(self):
        from managers.seasonManager import SeasonManager
        self._add(1, 4, {"breakdowns": [{"playerId": 7}, {"playerId": 7}, {"playerId": 0},
                                        {"cardName": "Lemons"}]})
        self.assertEqual(SeasonManager._bankedLineupPlayerIds(self.session, 1, 5, 4), [7])

    def test_no_banked_row_is_an_empty_lineup(self):
        from managers.seasonManager import SeasonManager
        self.assertEqual(SeasonManager._bankedLineupPlayerIds(self.session, 9, 5, 1), [])


class HookSourceTests(unittest.TestCase):
    def setUp(self):
        self.src = _source("managers/seasonManager.py")

    def _block(self, marker, length=1600):
        i = self.src.index(marker)
        return self.src[i:i + length]

    def test_giant_slayer_reads_the_banked_lineup(self):
        block = self._block("# Secret hook — Giant Slayer")
        self.assertIn("_bankedLineupPlayerIds", block)
        self.assertNotIn("FantasyRosterPlayer", block)

    def test_blank_uses_the_raised_bar_and_the_banked_lineup(self):
        from constants import BLANK_MAX_WEEK_FP
        self.assertGreater(BLANK_MAX_WEEK_FP, 20)
        block = self._block("# Secret — Blank", 700)
        self.assertIn("BLANK_MAX_WEEK_FP", block)
        self.assertIn("_bankedLineupPlayerIds", block)

    def test_faithful_requires_a_sign_in_this_season(self):
        block = self._block("# Faithful — favorite team missed playoffs", 1400)
        self.assertIn("last_login_at >= seasonStart", block)


class WeeklyCrownTests(unittest.TestCase):
    """Lion's Share (#1 in half the regular-season weeks) and Wire to Wire (every week),
    counted from the first-place weekly prize rows."""

    def setUp(self):
        from types import SimpleNamespace
        from unittest import mock
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from database.models import Base, CurrencyTransaction
        from managers.seasonManager import SeasonManager
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine, tables=[CurrencyTransaction.__table__])
        self.session = sessionmaker(bind=engine)()
        self.CT = CurrencyTransaction
        # An empty schedule falls back to the 28-week regular season.
        self.sm = SimpleNamespace(currentSeason=SimpleNamespace(schedule=[]))
        self.sm._weeklyFirstPlaceCount = SeasonManager._weeklyFirstPlaceCount.__get__(self.sm)
        self.check = SeasonManager._checkWeeklyCrownSecrets.__get__(self.sm)
        self.unlocked = []
        patcher = mock.patch("managers.achievementManager.unlockSecret",
                             side_effect=lambda s, uid, key: self.unlocked.append(key))
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.session.close()

    def _win(self, week, rank=1, season=17, userId=247):
        # Same description the prize award writes.
        self.session.add(self.CT(user_id=userId, amount=150, balance_after=0, transaction_type='leaderboard_weekly',
                                 description=f'Week {week} leaderboard #{rank}',
                                 season=season, week=week))
        self.session.commit()

    def test_thirteen_wins_unlock_nothing(self):
        for w in range(1, 14):
            self._win(w)
        self.check(self.session, 247, 17)
        self.assertEqual(self.unlocked, [])

    def test_half_the_weeks_unlocks_lions_share_only(self):
        for w in range(1, 15):
            self._win(w)
        self.check(self.session, 247, 17)
        self.assertEqual(self.unlocked, ["lions_share"])

    def test_every_week_unlocks_both(self):
        for w in range(1, 29):
            self._win(w)
        self.check(self.session, 247, 17)
        self.assertEqual(self.unlocked, ["lions_share", "wire_to_wire"])

    def test_other_ranks_seasons_and_users_do_not_count(self):
        for w in range(1, 14):
            self._win(w)
        self._win(14, rank=10)            # "#10" is not first place
        self._win(15, rank=2)
        self._win(16, season=16)          # another season
        self._win(17, userId=999)         # another user
        self.check(self.session, 247, 17)
        self.assertEqual(self.unlocked, [])

    def test_hook_sits_after_the_prize_row_is_written(self):
        src = _source("managers/seasonManager.py")
        prize = src.index("description=f'Week {week} leaderboard #{weekRank}'")
        hook = src.index("self._checkWeeklyCrownSecrets(session, userId, season)")
        self.assertLess(prize, hook)


if __name__ == "__main__":
    unittest.main()
