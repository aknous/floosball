"""The free agency market (docs/FREE_AGENCY_MARKET_PLAN.md): players choose.

Pins the pure market (`faMarket.resolve`): held offers, match-or-beat bidding wars,
motive pulls, ties, opportunity players committing early, budgets, and that losing a war
never costs a team its backup.

Run: .venv/bin/python -m pytest -q test_fa_market.py
"""
import math
import random
from types import SimpleNamespace

import pytest

from managers import faMarket
from managers.faMarket import Want, resolve


def _run(asks, wants, motives=None, rank=None, pulls=None, room=None, minRaise=0.05):
    motives = motives or {}
    pulls = pulls or {}
    rank = rank or {}
    signings, events = resolve(asks, motives, wants, rank,
                               lambda pid, tid: pulls.get((pid, tid), 0.0),
                               room or {}, minRaise=minRaise)
    return {pid: (next(w.teamId for w in wants if w.wid == wid), sal)
            for pid, (wid, sal) in signings.items()}, events


def test_aLoneOfferSignsAtTheAsk():
    got, _ = _run({1: 1000}, [Want(0, teamId=10, slot='qb', posVal=1, candidates=[(1, 2000)])])
    assert got == {1: (10, 1000)}


def test_theBiggerWalkAwayPriceWinsTheWarAtAboutTheLosersPrice():
    wants = [Want(0, 10, 'qb', 1, candidates=[(1, 1500), (2, 900)]),
             Want(1, 20, 'qb', 1, candidates=[(1, 2400)])]
    got, events = _run({1: 1000, 2: 800}, wants, rank={10: 0, 20: 1})
    assert got[1][0] == 20
    assert 1500 <= got[1][1] <= 1500 + 50 + 1      # beat the loser's last raise by a step
    assert got[2] == (10, 800)                     # the loser took its backup
    assert any(e['over'] == 10 for e in events)    # it was outbid, and could answer


def test_matchingIsOnTheScoreSoTheHomeTeamPaysLess():
    # Player 1 gives his home team (10) a 200F discount. Team 20 will pay up to 1300.
    wants = [Want(0, 10, 'qb', 1, candidates=[(1, 1200)]),
             Want(1, 20, 'qb', 1, candidates=[(1, 1300)])]
    got, _ = _run({1: 1000}, wants, motives={1: 'hometown'}, pulls={(1, 10): 200.0},
                  rank={10: 1, 20: 0})
    # Team 20 tops out at a score of 1300; the home team matches it at 1100 and wins the tie
    # on the motive, so it never has to reach 1300.
    assert got[1] == (10, 1100)


def test_anExactTieGoesToTheWorseTeam():
    wants = [Want(0, 10, 'qb', 1, candidates=[(1, 1000)]),
             Want(1, 20, 'qb', 1, candidates=[(1, 1000)])]
    got, _ = _run({1: 1000}, wants, rank={10: 5, 20: 2})
    assert got[1] == (20, 1000)


def test_anOpportunityPlayerSignsTheFirstGoodOfferAndCannotBeOutbid():
    wants = [Want(0, 10, 'qb', 1, candidates=[(1, 900)]),
             Want(1, 20, 'qb', 1, candidates=[(1, 5000)])]
    got, _ = _run({1: 1000}, wants, motives={1: 'opportunity'}, rank={10: 0, 20: 1})
    assert got[1] == (10, 850)                     # 85% of his ask, from the team that asked first


def test_anOfferTheBudgetCannotCoverGoesDownTheList():
    wants = [Want(0, 10, 'qb', 1, candidates=[(1, 5000), (2, 900)])]
    got, _ = _run({1: 2000, 2: 600}, wants, room={10: 1000})
    assert got == {2: (10, 600)}


def test_aReleaseFreesItsSalaryForTheUpgrade():
    wants = [Want(0, 10, 'qb', 1, candidates=[(1, 5000)], release=99, releaseSalary=900)]
    got, _ = _run({1: 1500}, wants, room={10: 700})
    assert got == {1: (10, 1500)}                  # net cost 600 fits 700


def test_losingTheStarDoesNotCostTheBackup():
    # Team 10 wants the star (1), else player 2. Team 20 outbids it for the star. Team 30
    # was already holding player 2 when team 10 came back for him: team 10 out-scores it.
    wants = [Want(0, 10, 'qb', 1, candidates=[(1, 1200), (2, 1400)]),
             Want(1, 20, 'qb', 1, candidates=[(1, 3000)]),
             Want(2, 30, 'qb', 1, candidates=[(2, 1000)])]
    got, _ = _run({1: 1000, 2: 900}, wants, rank={10: 0, 20: 1, 30: 2})
    assert got[1][0] == 20
    assert got[2][0] == 10
    # Team 30 raised to 990 (its next raise would pass its 1000 limit); team 10, the worse
    # team, matched it and wins the tie.
    assert got[2][1] == 990


def test_aTeamDoesNotBidAgainstItselfForTwoSlots():
    wants = [Want(0, 10, 'wr1', 3, candidates=[(1, 2000), (2, 2000)]),
             Want(1, 10, 'wr2', 3, candidates=[(1, 2000), (2, 2000)])]
    got, _ = _run({1: 1000, 2: 900}, wants)
    assert got == {1: (10, 1000), 2: (10, 900)}


def test_aCrowdedMarketCloses():
    rng = random.Random(7)
    asks = {p: rng.randint(60, 3000) for p in range(60)}
    wants = []
    for t in range(32):
        cands = rng.sample(range(60), 8)
        wants.append(Want(t, t, 'qb', 1, candidates=[(p, int(asks[p] * rng.uniform(1.0, 2.0))) for p in cands]))
    got, _ = _run(asks, wants, rank={t: t for t in range(32)})
    teams = [tid for tid, _s in got.values()]
    assert len(teams) == len(set(teams))           # one player per want
    for pid, (tid, sal) in got.items():
        assert sal >= asks[pid]


def test_walkAwayPriceGrowsWithTheEdgeOverTheNextOption():
    assert faMarket.walkAwayPrice(1000, 50, 50) == 1000
    assert faMarket.walkAwayPrice(1000, 60, 50) > 1000


def test_noBiddingWarGoesPastTheCap():
    import constants
    assert faMarket.walkAwayPrice(1000, 500, 10) == round(1000 * constants.FA_MAX_BID_CAP)


def test_aMotiveIsStableAndLeansOnPersonality():
    p = SimpleNamespace(id=4242, faMotive=None, attributes=SimpleNamespace(personality='wholesome'))
    m = faMarket.motiveOf(p)
    assert m in faMarket.MOTIVES and p.faMotive == m
    assert faMarket.motiveOf(SimpleNamespace(id=4242, faMotive=None,
                                             attributes=SimpleNamespace(personality='wholesome'))) == m
    rng = random.Random(1)
    draws = [faMarket.rollMotive('wholesome', rng) for _ in range(4000)]
    assert draws.count('hometown') > 1.5 * draws.count('comfort')


def test_motivePulls():
    assert faMarket.motivePull('hometown', 1000, isHome=True, success=0, comfort=0) == pytest.approx(200)
    assert faMarket.motivePull('hometown', 1000, isHome=False, success=1, comfort=1) == 0
    assert faMarket.motivePull('winner', 1000, isHome=False, success=0.5, comfort=0) == pytest.approx(100)
    assert faMarket.motivePull('comfort', 1000, isHome=False, success=0, comfort=1) == pytest.approx(200)
    assert faMarket.motivePull('opportunity', 1000, isHome=True, success=1, comfort=1) == 0


# ── the re-sign head start (owner, 2026-11-01) ─────────────────────────────────────────

def _walkYear(pid, motive, rating=86, home=None):
    return SimpleNamespace(id=pid, faMotive=motive, homeTeamId=home, playerRating=rating,
                           position=SimpleNamespace(name='WR'),
                           attributes=SimpleNamespace(personality=None))


def test_aPlayersSenseOfHisWorthIsStableAndInHisMotivesRange():
    from managers.payroll import setShareUnit
    setShareUnit(5000)
    p = _walkYear(7, 'winner')
    r = faMarket.reservation(p, 13)
    assert r == faMarket.reservation(p, 13)
    assert 0.95 <= r <= 1.15
    assert faMarket.reservation(_walkYear(8, 'opportunity'), 13) == pytest.approx(0.85)


def test_aHometownPlayerTakesHisDiscountAndAWinnerTestsAWeakTeam():
    from managers.payroll import setShareUnit
    setShareUnit(5000)
    team = SimpleNamespace(id=3)
    weak = ({3: 0.0}, {3: 0.0})          # no success, no facilities to speak of
    homeAccepts = winnerAccepts = 0
    for pid in range(200):
        home = _walkYear(1000 + pid, 'hometown', home=3)
        sal, pull = faMarket.resignOffer(home, team, weak, minimum=50)
        homeAccepts += faMarket.acceptsResign(home, sal, pull, 13)
        win = _walkYear(2000 + pid, 'winner')
        sal, pull = faMarket.resignOffer(win, team, weak, minimum=50)
        winnerAccepts += faMarket.acceptsResign(win, sal, pull, 13)
    assert homeAccepts == 200            # offered his ask less his discount; he settles at 85-100%
    # Wants 95-115% of his ask and this team has no pull for him. The team offers half way up
    # that range (FA_RESIGN_OFFER_REACH), so he takes it about half the time.
    assert 70 <= winnerAccepts <= 130


def test_theOfferIsTheAskLessThePull():
    from managers.payroll import setShareUnit, askingSalary
    setShareUnit(5000)
    p = _walkYear(9, 'hometown', home=3)
    sal, pull = faMarket.resignOffer(p, SimpleNamespace(id=3), ({}, {}), minimum=50)
    assert sal == math.ceil(askingSalary(p) - pull) and pull == pytest.approx(0.2 * askingSalary(p))


def test_theCutFeeCountsAgainstTheUpgrade():
    # Same upgrade as `test_aReleaseFreesItsSalaryForTheUpgrade` (net 600 fits 700), but
    # the release now costs a 200F cut fee, so it no longer fits.
    wants = [Want(0, 10, 'qb', 1, candidates=[(1, 5000)], release=99, releaseSalary=900,
                  releaseFee=200)]
    got, _ = _run({1: 1500}, wants, room={10: 700})
    assert got == {}


# ── retention (owner, 2026-11-01: aim for ~60% of walk-year players staying) ───────────

def test_loyaltyGrowsWithTenureAndIsCapped(monkeypatch):
    monkeypatch.setattr(faMarket, '_tenure', {1: (3, 2), 2: (3, 9), 3: (4, 5)})
    p1, p2, p3 = (SimpleNamespace(id=i) for i in (1, 2, 3))
    assert faMarket.loyaltyPull(p1, 3, 1000) == pytest.approx(100)      # 2 seasons x 5%
    assert faMarket.loyaltyPull(p2, 3, 1000) == pytest.approx(200)      # capped at 20%
    assert faMarket.loyaltyPull(p3, 3, 1000) == 0                       # another team's player


def test_aWantedPlayerIsOfferedPartWayUpHisRange(monkeypatch):
    from managers.payroll import setShareUnit, askingSalary
    import constants
    setShareUnit(5000)
    monkeypatch.setattr(faMarket, '_tenure', {})
    p = _walkYear(21, 'winner')
    ask = askingSalary(p)
    sal, pull = faMarket.resignOffer(p, SimpleNamespace(id=3), ({3: 0.0}, {3: 0.0}), minimum=50)
    lo, hi = constants.FA_RESIGN_RESERVATION['winner']
    assert pull == 0
    assert sal == math.ceil((lo + constants.FA_RESIGN_OFFER_REACH * (hi - lo)) * ask)


def test_loyaltyMakesAWinnerStayWithHisTeam(monkeypatch):
    from managers.payroll import setShareUnit
    setShareUnit(5000)
    team = SimpleNamespace(id=3)
    weak = ({3: 0.0}, {3: 0.0})
    monkeypatch.setattr(faMarket, '_tenure', {3000 + i: (3, 4) for i in range(200)})
    stays = 0
    for i in range(200):
        p = _walkYear(3000 + i, 'winner')
        sal, pull = faMarket.resignOffer(p, team, weak, minimum=50)
        stays += faMarket.acceptsResign(p, sal, pull, 13)
    assert stays == 200      # four seasons there: a 20% loyalty pull covers his whole range


def test_aReSignBudgetCanLookOnlyAtTheFirstSeasons():
    from managers import payroll
    # 1,000F now, 200F a season of income: a 600F, 4-season deal fits two seasons, not four.
    assert payroll.maxAffordable([], 4, 1000, 200, 0) < 600
    assert payroll.maxAffordable([], 4, 1000, 200, 0, seasons=2) >= 600


# ── roster planning (owner, 2026-11-01) ────────────────────────────────────────────────

def test_aTightBudgetSpreadsOverItsHolesInsteadOfOneStar():
    # Three holes, 3,000F. A star (gain 30, 2,600F) leaves only scraps for the other two;
    # three solid players (gain 15 each, 900F) add up to more.
    slots = [[(1, 30.0, 2600), (2, 15.0, 900)], [(3, 15.0, 900)], [(4, 15.0, 900)]]
    assert faMarket.planRoster(slots, 3000) == [(2, 900), (3, 900), (4, 900)]


def test_aRichTeamTakesTheStar():
    slots = [[(1, 30.0, 2600), (2, 15.0, 900)], [(3, 15.0, 900)], [(4, 15.0, 900)]]
    assert faMarket.planRoster(slots, 10000)[0] == (1, 2600)


def test_aStarWorthGuttingTheRestForIsTaken():
    slots = [[(1, 60.0, 2600), (2, 15.0, 900)], [(3, 15.0, 900)]]
    assert faMarket.planRoster(slots, 3000) == [(1, 2600), (None, 0)]


def test_thePlanNeverPicksOnePlayerTwice():
    # Two WR slots both want player 1 most.
    slots = [[(1, 20.0, 500), (2, 10.0, 400)], [(1, 20.0, 500), (3, 8.0, 300)]]
    plan = faMarket.planRoster(slots, 5000)
    picked = [p for p, _c in plan if p is not None]
    assert len(picked) == len(set(picked)) and 1 in picked


def test_nothingThatFitsMeansNoTarget():
    assert faMarket.planRoster([[(1, 20.0, 5000)]], 1000) == [(None, 0)]


def test_theGreedyFallbackRespectsTheBudget():
    slots = [[(10 * i + j, float(20 - j), 400 + 100 * j) for j in range(6)] for i in range(6)]
    plan = faMarket.planRoster(slots, 2500, enumCap=10)
    assert sum(c for _p, c in plan) <= 2500
    assert sum(1 for p, _c in plan if p is not None) >= 4


def test_anOpenSlotCanAlwaysOfferTheMinimumInTheLastCall():
    # A fanless team with ~0F of room still fills an open slot at the minimum afterwards,
    # so it can offer an unsigned star that minimum instead.
    assert faMarket.lastCallOffer(900, 0, 64, openSlot=True) == 64
    assert faMarket.lastCallOffer(900, -500, 64, openSlot=True) == 64
    assert faMarket.lastCallOffer(900, 300, 64, openSlot=True) == 300
    assert faMarket.lastCallOffer(200, 300, 64, openSlot=True) == 200      # never above his ask
    assert faMarket.lastCallOffer(200, float('inf'), 64, openSlot=True) == 200
    # An upgrade has no slot the fill step would pay for: only what the budget allows.
    assert faMarket.lastCallOffer(900, 0, 64, openSlot=False) == 0


def test_aCheapLastCallDealCountsAtTheFloorAsAComparable():
    from constants import FA_LAST_CALL_FLOOR
    assert faMarket.lastCallComparable(64, 900) == round(FA_LAST_CALL_FLOOR * 900)
    assert faMarket.lastCallComparable(700, 900) == 700


def test_theUpgradeBarFallsForATeamThatCanEasilyPay():
    from constants import FA_RICH_ROOM_MULT, FA_RICH_BAR_FLOOR
    bar = 6.0
    assert faMarket.upgradeBar(bar, 500, 500, 64) == bar                      # takes all its room
    assert faMarket.upgradeBar(bar, 0, 500, 64) == bar                        # broke
    assert faMarket.upgradeBar(bar, float('inf'), 500, 64) == bar            # no finances
    rich = faMarket.upgradeBar(bar, 500 * FA_RICH_ROOM_MULT, 500, 64)
    assert rich == pytest.approx(bar * FA_RICH_BAR_FLOOR)
    assert faMarket.upgradeBar(bar, 500 * FA_RICH_ROOM_MULT * 10, 500, 64) == pytest.approx(rich)
    mid = faMarket.upgradeBar(bar, 500 * (1 + FA_RICH_ROOM_MULT) / 2, 500, 64)
    assert rich < mid < bar
    # A deal costing nothing net is judged against the minimum, not a zero.
    assert faMarket.upgradeBar(bar, 64, -200, 64) == bar


def test_aContractIsBoughtOutOnlyWhenThePlayerNeverLivedUpToIt():
    from constants import FA_BUYOUT_UNDERPERFORM_MARGIN as m
    bad = min(85 - m, 75)
    brain = SimpleNamespace(performanceMap={
        1: [(15, 85, bad)],                              # one bad season
        2: [(14, 85, bad), (15, 85, bad)],               # two of two
        3: [(13, 85, bad), (14, 85, 85), (15, 85, bad)], # two of three
        4: [(13, 85, bad), (14, 85, 85), (15, 85, 84)],  # one of three
        5: [(13, 85, bad), (14, 85, 85), (15, 85, bad)],
        6: [(15, 85, bad)],                              # earlier deal seasons unrecorded
    })
    def p(i, term, left):
        return SimpleNamespace(id=i, term=term, termRemaining=left)
    assert not faMarket.buyoutAllowed(brain, p(1, 3, 2), 15)     # one season on the deal
    assert not faMarket.buyoutAllowed(brain, p(2, 3, 2), 15)     # a bad season but only one on this deal
    assert faMarket.buyoutAllowed(brain, p(2, 3, 1), 15)
    assert faMarket.buyoutAllowed(brain, p(3, 4, 1), 15)
    assert not faMarket.buyoutAllowed(brain, p(4, 4, 1), 15)
    # Only the seasons on THIS deal count: a bad 13 predates a deal two seasons old.
    assert not faMarket.buyoutAllowed(brain, p(5, 3, 1), 15)
    assert faMarket.buyoutAllowed(brain, p(5, 4, 1), 15)
    assert not faMarket.buyoutAllowed(brain, p(6, 3, 1), 15)     # one season on record
    assert not faMarket.buyoutAllowed(brain, SimpleNamespace(id=9, term=4, termRemaining=1), 15)


def test_aStarPlayingLikeAGoodFourStarIsNotBoughtOut():
    """Owner, 2026-11-18: a 5-star playing like a still-good 4-star is no buyout. He must
    also play under the 3-star line, the one a GM will not re-sign a walk-year player under."""
    from constants import FA_BUYOUT_UNDERPERFORM_MARGIN as m, FO_RESIGN_MIN_RATING as line
    brain = SimpleNamespace(performanceMap={
        1: [(14, 92, 92 - m), (15, 92, 92 - m)],               # 92 playing like an 84
        2: [(14, 90, line - 1), (15, 90, line - 2)],           # 90 playing like a 2-star
        3: [(14, 80, line - 1), (15, 80, line - 1)],           # under the line, not a tier under
    })
    p = lambda i: SimpleNamespace(id=i, term=3, termRemaining=1)
    assert not faMarket.buyoutAllowed(brain, p(1), 15)
    assert faMarket.buyoutAllowed(brain, p(2), 15)
    assert not faMarket.buyoutAllowed(brain, p(3), 15)


def test_aStandingOfferMustBeBeatenOnHisScore():
    """Owner, 2026-11-18: a player who turned down his team keeps its offer as a floor; a
    new team must beat it on salary plus pull, a tie going to the old team."""
    want = [Want(0, 20, 'qb', 1, candidates=[(1, 2000)])]
    # His old offer scores 1,200: the new team opens above it, not at his 1,000 ask.
    got, _ = resolve({1: 1000}, {1: 'winner'}, want, {20: 0}, lambda pid, tid: 0.0, {},
                     floors={1: 1200})
    assert got[1] == (0, 1201)
    # A team whose walk-away price cannot beat it makes no offer: he keeps the old one.
    poor = [Want(0, 20, 'qb', 1, candidates=[(1, 1150)])]
    got, _ = resolve({1: 1000}, {1: 'winner'}, poor, {20: 0}, lambda pid, tid: 0.0, {},
                     floors={1: 1200})
    assert got == {}
