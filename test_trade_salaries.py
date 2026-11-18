"""Salaries in trades (owner, 2026-11-18): a trade moves a contract. The buyout charges only
unpaid seasons, a contract is worth the player less what his salary would buy, both teams
must be able to pay what a trade leaves them with, salary follows a player for the rest of
a paid season, and a seller may retain up to half of a traded player's salary for the rest
of his contract, paid even after the buyer cuts him.

Run with pytest (one file per process)."""
import os
import tempfile

os.environ.setdefault('DATABASE_DIR', tempfile.mkdtemp(prefix='floos_trade_salaries_'))

from types import SimpleNamespace                       # noqa: E402

import pytest                                           # noqa: E402

import trading                                          # noqa: E402
from managers import payroll, tradeManager              # noqa: E402
from managers.tradeManager import TradeMarket, Listing  # noqa: E402
from database.connection import init_db, get_session    # noqa: E402
from database.models import SalaryRetention             # noqa: E402
from managers.facilitiesManager import getTreasury, setTreasury  # noqa: E402

init_db()
UNIT = 5000.0


class Pos:
    def __init__(self, name, value):
        self.name, self.value = name, value


class Guy:
    def __init__(self, pid, name, rating, team=None, term=3, salary=0, pos=('QB', 1)):
        self.id, self.name = pid, name
        self.position = Pos(*pos)
        self.playerRating, self.term, self.termRemaining = rating, term, term
        self.salary = salary
        self.team, self.previousTeam = team, None
        self.willRetire, self.freeAgentYears, self.teamResignCount = False, 0, 0
        self.is_prospect, self.prospect_seasons, self.drafting_team_id = False, 0, None


class Club:
    def __init__(self, tid, name):
        self.id, self.name = tid, name
        self.rosterDict, self.prospects = {}, []

    def assignPlayerNumber(self, p):
        pass


class PM:
    freeAgents = []

    def promotionTerm(self, p):
        return 2

    def releasePlayerToFreeAgency(self, player, team, _h):
        player.team = 'Free Agent'
        for sl, held in list(team.rosterDict.items()):
            if held is player:
                team.rosterDict[sl] = None


class SM:
    def __init__(self):
        self.playerManager = PM()
        self.currentSeason = SimpleNamespace(seasonNumber=8)

    def _chargeCutFee(self, team, fee):
        from managers.facilitiesManager import chargeCutFee
        return chargeCutFee(team.id, fee)

    def _recordOffseasonEvent(self, eventType, **kw):
        pass


@pytest.fixture
def salaries(monkeypatch):
    monkeypatch.setattr(payroll, 'salariesActive', lambda: True)
    payroll.setShareUnit(UNIT)
    monkeypatch.setattr(payroll, '_payPhase', 'season')
    monkeypatch.setattr(payroll, '_comps', [])
    payroll.setIncomeAhead({})
    monkeypatch.setattr(tradeManager, '_mintTradedCard', lambda *a, **kw: None)
    monkeypatch.setattr(tradeManager, '_persistTrade', lambda m: 77)
    monkeypatch.setattr(tradeManager, '_recordTrade', lambda *a, **kw: None)
    monkeypatch.setattr(tradeManager, '_publishTrade', lambda *a, **kw: None)
    session = get_session()
    session.query(SalaryRetention).delete()
    session.commit()
    session.close()
    payroll.loadRetentions()
    yield
    payroll.setFinances({})
    payroll.setShareUnit(None)


def _treasury(tid, value=None):
    session = get_session()
    try:
        if value is not None:
            setTreasury(session, tid, value)
            session.commit()
        return getTreasury(session, tid)
    finally:
        session.close()


# ── which seasons are unpaid ───────────────────────────────────────────────────

def test_unpaid_runs_follow_the_payment_calendar(salaries, monkeypatch):
    p = Guy(1, 'P', 80, term=3)
    for phase, runs in (('season', 2), ('played', 2), ('unpaid', 3), ('ahead', 2)):
        monkeypatch.setattr(payroll, '_payPhase', phase)
        assert payroll.unpaidRuns(p) == runs, phase
    monkeypatch.setattr(payroll, '_payPhase', 'season')
    assert payroll.paidShareLeft(14) == pytest.approx(trading.seasonRemainingFraction(14))
    monkeypatch.setattr(payroll, '_payPhase', 'ahead')
    assert payroll.paidShareLeft(None) == 1.0
    monkeypatch.setattr(payroll, '_payPhase', 'unpaid')
    assert payroll.paidShareLeft(None) == 0.0


# ── what a salary costs ────────────────────────────────────────────────────────

def test_rating_for_salary_inverts_the_asking_curve(salaries):
    for rating in (72, 80, 88, 95):
        ask = payroll.askingSalary(Guy(1, 'P', rating))
        assert payroll.ratingForSalary(ask, 'QB') == pytest.approx(rating, abs=0.6)
    assert payroll.ratingForSalary(0, 'QB') == payroll.SALARY_FLOOR_RATING


def test_a_contract_is_worth_the_player_less_what_his_salary_buys(salaries):
    market = object.__new__(TradeMarket)
    market.week = None
    market.nowWeight = lambda team: 1.0
    team = Club(1, 'T')
    fair = Guy(1, 'Fair', 86, salary=payroll.askingSalary(Guy(9, 'x', 86)))
    cheap = Guy(2, 'Cheap', 86, salary=payroll.minimumSalary())
    value = trading.playerValue(86, 3, None, 1.0, 1.0)
    # Paid his market price, he is worth about his salary and no more (the minimum salary
    # buys a 68, one point over replacement, so a little is left).
    assert value - market._salaryCost(team, fair) == pytest.approx(0.0, abs=0.1 * value)
    # The same player on a minimum deal keeps almost all of his value.
    assert value - market._salaryCost(team, cheap) > 0.9 * value


def test_money_is_not_weighted_by_contention(salaries):
    market = object.__new__(TradeMarket)
    market.week = None
    p = Guy(1, 'P', 86, term=1, salary=payroll.askingSalary(Guy(9, 'x', 86)))
    market.nowWeight = lambda team: 1.0
    flat = market._salaryCost(Club(1, 'T'), p)
    market.nowWeight = lambda team: 1.5
    assert market._salaryCost(Club(1, 'T'), p) == pytest.approx(flat)
    # So on a one-season deal a contender sees a gain over his salary and a rebuilder
    # a loss: the contender takes on the salary, the rebuilder sheds it.
    assert trading.playerValue(86, 1, None, 1.5, 1.0) - flat > 0
    assert trading.playerValue(86, 1, None, 0.6, 1.0) - flat < 0


# ── budgets ────────────────────────────────────────────────────────────────────

def test_a_trade_must_fit_the_budget_unless_it_sheds_salary(salaries):
    team = Club(1, 'T')
    team.rosterDict = {'qb': Guy(1, 'Q', 80, term=3, salary=400)}
    payroll.setFinances({1: (300, 0)})
    # 400 a season for 2 unpaid runs against 1,000 and 300 income: it fits.
    assert payroll.tradeFits(team, balance=1000)
    # Taking on another 400 for 2 runs does not.
    assert not payroll.tradeFits(team, [(400, 2)], balance=1000)
    # Over budget already, a trade that lowers what it owes is still allowed.
    assert not payroll.tradeFits(team, balance=100)
    assert payroll.tradeFits(team, [(150, 2)], [team.rosterDict['qb']], balance=100)
    # Income still to come in season counts toward the next payment run.
    payroll.setIncomeAhead({1: 1000})
    assert payroll.tradeFits(team, [(400, 2)], balance=1000)


# ── retained salary ────────────────────────────────────────────────────────────

def test_retained_salary_is_owed_by_the_seller_until_paid_out(salaries):
    seller = Club(1, 'Seller')
    payroll.addRetention(55, 1, 2, 120, 2, season=8, tradeId=1)
    assert payroll.retainedSchedule(1) == [(120, 2)]
    assert (120, 2) in payroll.schedule(seller)
    assert payroll.seasonPayroll(seller) == 120          # owed at the payment run
    session = get_session()
    payroll.payRetentionRun(session)
    session.commit()
    payroll.loadRetentions(session)
    session.close()
    assert payroll.retainedSchedule(1) == [(120, 1)]
    payroll.endRetentionsFor(55)                         # he retired
    assert payroll.retainedSchedule(1) == []


def test_settlement_moves_the_contract_and_the_money(salaries):
    seller, buyer = Club(1, 'Sellers'), Club(2, 'Buyers')
    sold = Guy(101, 'Sold QB', 85, seller, term=3, salary=600)
    old = Guy(102, 'Old QB', 70, buyer, term=1, salary=100)     # walk year: free to cut
    seller.rosterDict, buyer.rosterDict = {'qb': sold}, {'qb': old}
    repl = Guy(103, 'Street QB', 66, 'Free Agent', term=1)
    payroll.setFinances({1: (2000, 0), 2: (2000, 0)})
    _treasury(1, 1000)
    _treasury(2, 3000)
    tradeManager._findBackfill = lambda *a, **kw: ('free_agent', repl)
    winner = tradeManager.Bid(buyer, [], 10.0, retain=0.25, retainCost=1.0)
    listing = Listing(seller, sold, 'expiring_surplus', 1.0, 0.0)
    week = 14
    share = payroll.paidShareLeft(week)
    manifest = tradeManager.settleTrade(SM(), listing, winner, season=8, week=week)
    assert manifest is not None
    assert buyer.rosterDict['qb'] is sold
    # The buyer pays 75% of his salary from now on; the seller keeps 25% for his 2 runs.
    assert sold.salary == 450
    assert payroll.retainedSchedule(1) == [(150, 2)]
    assert manifest['aGave'][0]['retainedSalary'] == 150
    # Salary follows the player: the buyer repays the seller its share of the rest of
    # this paid season. The seller's backfill is paid his share of it now.
    follow = int(round(share * 450))
    backfillPay = int(round(share * payroll.salaryOf(repl)))
    assert _treasury(2) == 3000 - follow
    assert _treasury(1) == 1000 + follow - backfillPay
    # The retention survives the buyer cutting him: it is the seller's, not the roster's.
    buyer.rosterDict['qb'] = None
    assert payroll.retainedSchedule(1) == [(150, 2)]


def test_a_buyer_that_cannot_pay_is_refused(salaries):
    seller, buyer = Club(1, 'Sellers'), Club(2, 'Buyers')
    sold = Guy(101, 'Sold QB', 85, seller, term=3, salary=900)
    old = Guy(102, 'Old QB', 70, buyer, term=1, salary=100)
    seller.rosterDict, buyer.rosterDict = {'qb': sold}, {'qb': old}
    payroll.setFinances({1: (0, 0), 2: (0, 0)})
    _treasury(1, 1000)
    _treasury(2, 1000)
    tradeManager._findBackfill = lambda *a, **kw: ('free_agent', Guy(103, 'S', 66, 'Free Agent', 1))
    winner = tradeManager.Bid(buyer, [], 10.0)
    listing = Listing(seller, sold, 'expiring_surplus', 1.0, 0.0)
    # 900 for 2 unpaid runs is 1,800 against 1,000 and no income.
    assert tradeManager.settleTrade(SM(), listing, winner, season=8, week=14, dryRun=True) is None


def test_the_seller_retains_just_enough_for_the_buyer_to_pay(salaries):
    market = object.__new__(TradeMarket)
    market.week = None
    market.nowWeight = lambda team: 1.0
    payroll.setPayPhase('unpaid')
    seller, buyer = Club(1, 'Sellers'), Club(2, 'Buyers')
    sold = Guy(101, 'Sold QB', 85, seller, term=2, salary=1000)
    buyer.rosterDict = {'qb': None, 'rb': None, 'wr1': None, 'wr2': None, 'te': None, 'k': None}
    market._weakestAt = lambda b, p: None
    market._balanceOf = lambda team: 1500
    payroll.setFinances({2: (0, 0)})
    listing = Listing(seller, sold, 'expiring_surplus', 1.0, 0.0)
    # Open slots hold back a minimum each: 1,500 - 5 x 50 = 1,250 over 2 runs = 625 a
    # season, so the buyer can take 62.5% of 1,000: the seller keeps 40% (the next step).
    plan = market._retentionFor(listing, buyer, gross=1000.0, displaced=0.0, term=2)
    assert plan is not None
    retain, buyerSal, _cost = plan
    assert retain == pytest.approx(0.40)
    assert buyerSal == 600
    # Past half, no retention lets it pay.
    market._balanceOf = lambda team: 600
    assert market._retentionFor(listing, buyer, gross=1000.0, displaced=0.0, term=2) is None


def test_a_team_that_can_easily_pay_minds_salary_less(salaries):
    market = object.__new__(TradeMarket)
    market.week = None
    market.nowWeight = lambda team: 1.0
    p = Guy(1, 'P', 86, term=2, salary=500)
    team = Club(1, 'T')
    payroll.setFinances({1: (0, 0)})
    market._balanceOf = lambda t: 400          # under one season's salary: the deal binds
    tight = market._salaryCost(team, p)
    market2 = object.__new__(TradeMarket)
    market2.week = None
    market2.nowWeight = lambda t: 1.0
    market2._balanceOf = lambda t: 100000      # could pay it 100 times over
    rich = market2._salaryCost(team, p)
    from constants import FA_RICH_BAR_FLOOR
    assert rich == pytest.approx(tight * FA_RICH_BAR_FLOOR)
