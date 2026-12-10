"""A star signed over a prospect gets his own deal, and money competes (owner, 2026-11-18).

Run with pytest."""
import types

from managers.frontOfficeBrain import FrontOfficeBrain
from managers import faMarket
from constants import FA_MAX_BID_CAP, FA_RICH_MAX_BID_CAP, PROSPECT_DEVELOPMENT_WINDOW


def _brain(projections):
    b = FrontOfficeBrain(types.SimpleNamespace())
    b.projectedRating = lambda p, k, coach=None, team=None: projections[p.name]
    return b


def _p(name, seasons=0):
    return types.SimpleNamespace(name=name, id=hash(name) % 10000, prospect_seasons=seasons, playerRating=70)


def test_a_stopgap_signs_through_the_prospects_window():
    b = _brain({'prospect': 84, 'vet': 80})
    assert b.prospectWindowTerm(_p('prospect', 1), _p('vet')) == PROSPECT_DEVELOPMENT_WINDOW - 1


def test_a_star_the_prospect_will_not_catch_signs_his_own_deal():
    b = _brain({'prospect': 82, 'star': 94})
    assert b.prospectWindowTerm(_p('prospect', 0), _p('star')) is None


def test_the_window_never_runs_under_one_season():
    b = _brain({'prospect': 90, 'vet': 80})
    assert b.prospectWindowTerm(_p('prospect', PROSPECT_DEVELOPMENT_WINDOW + 2), _p('vet')) == 1


def test_a_team_money_constrains_keeps_the_old_ceiling():
    assert faMarket.walkAwayPrice(1000, 300, 100, moneyWeight=1.0) == int(round(1000 * FA_MAX_BID_CAP))
    assert faMarket.walkAwayPrice(1000, 300, 100) == int(round(1000 * FA_MAX_BID_CAP))


def test_a_rich_team_pays_more_for_the_same_edge_up_to_the_rich_cap():
    poor = faMarket.walkAwayPrice(1000, 110, 100, moneyWeight=1.0)
    rich = faMarket.walkAwayPrice(1000, 110, 100, moneyWeight=0.25)
    assert rich > poor
    assert faMarket.walkAwayPrice(1000, 500, 100, moneyWeight=0.25) == int(round(1000 * FA_RICH_MAX_BID_CAP))


def test_rich_teams_bid_each_other_up():
    """Two rich teams after one star: the auction runs past the old 1.4x ceiling."""
    ask = 1000
    rich = faMarket.walkAwayPrice(ask, 200, 100, moneyWeight=0.25)
    wants = [faMarket.Want(wid=0, teamId=1, slot='wr1', posVal=3, candidates=[(7, rich)]),
             faMarket.Want(wid=1, teamId=2, slot='wr1', posVal=3, candidates=[(7, rich - 50)])]
    signings, _ev = faMarket.resolve({7: ask}, {7: 'winner'}, wants, {1: 0, 2: 1},
                                     lambda pid, tid: 0.0, {1: 1e6, 2: 1e6})
    wid, salary = signings[7]
    assert wid == 0 and salary > ask * FA_MAX_BID_CAP
