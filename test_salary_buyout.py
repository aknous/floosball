"""Once salaries charge, a cut is a buyout of the salary still owed, and a prospect
promotion honors contracts like the free agency market (owner, 2026-11-18)."""
from types import SimpleNamespace

from managers import payroll
from managers.frontOfficeBrain import cutFeeFor
from managers.seasonManager import SeasonManager


def _salaries(monkeypatch, on=True):
    monkeypatch.setattr(payroll, 'salariesActive', lambda: on)
    monkeypatch.setattr(payroll, 'minimumSalary', lambda unit=None: 60)


def test_a_cut_costs_the_salary_still_owed(monkeypatch):
    _salaries(monkeypatch)
    # Between the contract countdown and the payment run every counted season is unpaid.
    monkeypatch.setattr(payroll, '_payPhase', 'unpaid')
    assert cutFeeFor(SimpleNamespace(termRemaining=2, salary=119, playerRating=78)) == 238
    # A contract signed before salaries owes the minimum for each season left.
    assert cutFeeFor(SimpleNamespace(termRemaining=3, salary=0, playerRating=90)) == 180
    assert cutFeeFor(SimpleNamespace(termRemaining=0, salary=500, playerRating=90)) == 0


def test_a_cut_never_buys_out_a_season_already_paid(monkeypatch):
    _salaries(monkeypatch)
    p = SimpleNamespace(termRemaining=2, salary=119, playerRating=78)
    # In season the payment run already paid this season: one season is owed.
    monkeypatch.setattr(payroll, '_payPhase', 'season')
    assert cutFeeFor(p) == 119
    # After the payment run the coming season is paid: the same.
    monkeypatch.setattr(payroll, '_payPhase', 'ahead')
    assert cutFeeFor(p) == 119
    # A walk-year player in season is owed nothing more.
    monkeypatch.setattr(payroll, '_payPhase', 'season')
    assert cutFeeFor(SimpleNamespace(termRemaining=1, salary=300, playerRating=85)) == 0


def test_before_salaries_the_surplus_fee_is_unchanged(monkeypatch):
    _salaries(monkeypatch, on=False)
    # The plan's priced table: a 72 with 1 season left is 250F.
    assert cutFeeFor(SimpleNamespace(termRemaining=1, salary=0, playerRating=72)) == 250


def test_a_promotion_only_buys_out_a_player_who_never_lived_up_to_his_deal(monkeypatch):
    _salaries(monkeypatch)
    sm = object.__new__(SeasonManager)
    sm.currentSeason = SimpleNamespace(seasonNumber=15)
    brain = SimpleNamespace(performanceMap={
        1: [(14, 85, 84), (15, 85, 83)],      # played to his billing
        2: [(14, 85, 70), (15, 85, 72)],      # never lived up to it
    })
    honored = SimpleNamespace(id=1, term=3, termRemaining=1)
    bust = SimpleNamespace(id=2, term=3, termRemaining=1)
    assert not sm._promotionMayBuyOut(brain, honored)
    assert sm._promotionMayBuyOut(brain, bust)
    _salaries(monkeypatch, on=False)
    assert sm._promotionMayBuyOut(brain, honored)            # before salaries: unchanged
