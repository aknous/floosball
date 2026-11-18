"""Players choose to stay on a lower salary (owner, 2026-11-18).

`SeasonManager._marketResigns`: a team that cannot afford its full re-sign offer offers
what its budget allows (never under the minimum); the player takes it or tests the market,
and only a player who accepts uses the budget.
"""
from types import SimpleNamespace

from managers import payroll, faMarket
from managers.seasonManager import SeasonManager


def _setup(monkeypatch, balance, accept):
    monkeypatch.setattr(payroll, 'salariesActive', lambda: True)
    monkeypatch.setattr(payroll, 'hasFinances', lambda tid: True)
    monkeypatch.setattr(payroll, 'financesOf', lambda tid: (0.0, 0.0))
    monkeypatch.setattr(payroll, 'balanceOf', lambda tid: balance)
    monkeypatch.setattr(payroll, 'schedule', lambda team, preDecrement=False, exclude=None: [])
    monkeypatch.setattr(payroll, 'rosterPlayers', lambda team: [])
    monkeypatch.setattr(payroll, 'minimumSalary', lambda unit=None: 60)
    monkeypatch.setattr(payroll, 'contractTerm', lambda pm, p, season: 1)
    monkeypatch.setattr(faMarket, 'acceptsResign', lambda p, salary, pull, season: accept(p, salary))
    sm = object.__new__(SeasonManager)
    sm.playerManager = None
    return sm


def _p(i):
    return SimpleNamespace(id=i, name=f"P{i}", playerRating=85)


def test_aTeamThatCannotAffordTheFullOfferOffersWhatItHas(monkeypatch):
    sm = _setup(monkeypatch, balance=500, accept=lambda p, s: True)
    a = _p(1)
    out = sm._marketResigns(SimpleNamespace(id=1, name='T'), [a], [a], {id(a): (800, 100)}, 15)
    assert out == [(a, 500, True, True)]


def test_aFullOfferThatFitsIsMadeInFull(monkeypatch):
    sm = _setup(monkeypatch, balance=1000, accept=lambda p, s: True)
    a = _p(1)
    out = sm._marketResigns(SimpleNamespace(id=1, name='T'), [a], [a], {id(a): (800, 100)}, 15)
    assert out == [(a, 800, True, False)]


def test_underTheMinimumThereIsNoOffer(monkeypatch):
    sm = _setup(monkeypatch, balance=50, accept=lambda p, s: True)
    a = _p(1)
    assert sm._marketResigns(SimpleNamespace(id=1, name='T'), [a], [a], {id(a): (800, 100)}, 15) == []


def test_aDeclinedOfferStillHoldsItsBudget(monkeypatch):
    # 1,000F. The first is offered his full 800 and declines, but his offer stands until the
    # market closes and he may still sign it, so the second gets only the 200 left: a
    # reduced offer (fixed 2026-11-18; spending the 800 twice left a payroll shortfall).
    sm = _setup(monkeypatch, balance=1000, accept=lambda p, s: p.id == 2)
    a, b = _p(1), _p(2)
    out = sm._marketResigns(SimpleNamespace(id=1, name='T'), [a, b], [a, b],
                            {id(a): (800, 0), id(b): (900, 0)}, 15)
    assert out[0] == (a, 800, False, False)
    assert out[1] == (b, 200, True, True)
