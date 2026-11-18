"""The team plan drives the rookie draft (docs/TEAM_PLAN.md).

Owner, 2026-11-06: "teams need to know their whole situation. who their prospects are at
each position, which roster players they want to resign, when they plan to promote their
prospects, what the free agent market looks like." And: "teams need to be looking at both
ratings, not just the overall. and coaches should have a preference."

Run: .venv/bin/python -m pytest -q test_team_plan.py
"""
import pytest
from floosball_player import Position
from managers.frontOfficeBrain import FrontOfficeBrain
from test_rookie_draft import FakePlayer, FakeTeam, Harness


class PlanBrain:
    """Projections from a per-name map (flat across seasons unless a list is given), a
    board that is plain rating, a league of `teams`, and a fixed side tilt."""

    def __init__(self, ratings, tilt=0.0, teams=None, arcs=None):
        self.ratings = ratings
        self.tilt = tilt
        self.teams = teams or []
        self.arcs = arcs or {}

    def _ceilingRating(self, player, team=None):
        r = self.ratings.get(player.name, player.playerRating)
        return float(r[-1] if isinstance(r, list) else r)

    def projectedRating(self, player, seasonsAhead, coach=None, team=None):
        r = self.ratings.get(player.name, player.playerRating)
        if isinstance(r, list):
            return float(r[min(len(r), seasonsAhead) - 1])
        return float(r)

    def decisionValue(self, player, coach=None, rng=None, team=None, **kw):
        return float(player.playerRating)

    def willSignWith(self, fa, team):
        return True

    def _leagueTeams(self):
        return self.teams

    def classifyArc(self, player):
        return self.arcs.get(player.name, 'prime')

    def sideTilt(self, team, coach=None):
        return self.tilt

    sideRating = FrontOfficeBrain.sideRating


def _starter(rating, position=Position.QB, name='Starter', term=3, pid=900):
    p = FakePlayer(pid, rating, position, name)
    p.termRemaining = term
    p.willRetire = False
    return p


def _freeAgent(pid, rating, position, name):
    fa = FakePlayer(pid, rating, position, name)
    fa.team = 'Free Agent'
    fa.willRetire = False
    return fa


def _pick(team, rookies, brain, intent=None, slot=5, pool=None):
    h = Harness(rookies)
    h.freeAgents = list(pool or [])
    return h.chooseRookiePick(brain, team, rookies, slot, intent=intent).name


def test_a_prospect_due_to_take_over_covers_the_position():
    """The Melons' case: a walk-year QB the GM will not re-sign covers next season only,
    and a prospect projected to 86 takes over after him, so a QB rookie adds almost
    nothing and the pick goes to the position with a hole."""
    team = FakeTeam(1, 'Melons')
    team.rosterDict = {'qb': _starter(86, term=1, name='Moonshine'),
                       'rb': _starter(70, Position.RB, name='Weak RB', pid=901)}
    prospect = FakePlayer(950, 79, Position.QB, 'Connery'); prospect.prospect_seasons = 1
    team.prospects = [prospect]
    rookies = [FakePlayer(1, 80, Position.QB, 'QB Rookie'), FakePlayer(2, 75, Position.RB, 'RB Rookie')]
    brain = PlanBrain({'Connery': [82, 85, 86], 'QB Rookie': [82, 85, 87], 'RB Rookie': [78, 82, 84]})
    assert _pick(team, rookies, brain, intent={}) == 'RB Rookie'
    # With no prospect behind him the QB slot opens after next season, and the QB is the pick.
    team.prospects = []
    assert _pick(team, rookies, brain, intent={}) == 'QB Rookie'
    print("PASS a prospect due to take over covers the position")


def test_a_kept_walk_year_starter_covers_the_whole_horizon():
    team = FakeTeam(1, 'Club')
    star = _starter(90, term=1, name='Walk Year QB')
    team.rosterDict = {'qb': star, 'rb': _starter(72, Position.RB, name='RB', pid=901)}
    rookies = [FakePlayer(1, 80, Position.QB, 'QB Rookie'), FakePlayer(2, 75, Position.RB, 'RB Rookie')]
    brain = PlanBrain({'QB Rookie': [84, 88, 92], 'RB Rookie': [76, 80, 84]})
    assert _pick(team, rookies, brain, intent={star.id: True}) == 'RB Rookie'
    assert _pick(team, rookies, brain, intent={star.id: False}) == 'QB Rookie'
    print("PASS a starter the GM will re-sign covers the horizon")


def test_a_deep_free_agent_market_lowers_the_need():
    """Two open slots. At RB the team can expect an 86 free agent, so an 84-ceiling RB
    rookie adds nothing there; nobody is coming at TE."""
    team = FakeTeam(1, 'Club')
    team.rosterDict = {}
    rookies = [FakePlayer(1, 76, Position.RB, 'RB Rookie'), FakePlayer(2, 70, Position.TE, 'TE Rookie')]
    brain = PlanBrain({'RB Rookie': 84, 'TE Rookie': 80}, teams=[team])
    pool = [_freeAgent(800, 86, Position.RB, 'Market RB')]
    assert _pick(team, rookies, brain, pool=pool) == 'TE Rookie'
    assert _pick(team, rookies, brain) == 'RB Rookie'
    print("PASS a deep market at a position lowers the need there")


def test_the_market_is_what_is_left_at_this_teams_pick():
    """Owner, 2026-11-06: teams should "know where they will pick in the FA draft and know
    what quality players will be available then". Two teams ahead with an open RB slot
    take the 90 and the 88, so the third team plans on the 75; the first team in the
    order gets the 90."""
    first, second, me = (FakeTeam(i, f'Team{i}') for i in (1, 2, 3))
    for t in (first, second, me):
        t.rosterDict = {}
    brain = PlanBrain({}, teams=[first, second, me])
    h = Harness([])
    h.freeAgents = [_freeAgent(800 + i, r, Position.RB, f'FA {r}') for i, r in enumerate((90, 88, 75))]
    order = [first, second, me]
    assert h.positionPlan(brain, me, Position.RB, faOrder=order)[0][0]['player'].name == 'FA 75'
    assert h.positionPlan(brain, first, Position.RB, faOrder=order)[0][0]['player'].name == 'FA 90'
    print("PASS the market is what the teams ahead leave")


def test_two_open_slots_plan_on_two_different_free_agents():
    """The Melons' plan had one free agent in both WR slots."""
    me = FakeTeam(1, 'Club'); me.rosterDict = {}
    h = Harness([])
    h.freeAgents = [_freeAgent(800, 80, Position.WR, 'FA A'), _freeAgent(801, 74, Position.WR, 'FA B')]
    season1 = h.positionPlan(PlanBrain({}, teams=[me]), me, Position.WR, faOrder=[me])[0]
    assert sorted(x['player'].name for x in season1) == ['FA A', 'FA B']
    print("PASS two open slots plan on two different free agents")


def test_a_defense_minded_team_takes_the_defender():
    """Two RB rookies of equal overall, one the better defender. A balanced team takes
    the first on the tie-break; a team that weighs defense takes the defender."""
    team = FakeTeam(1, 'Club')
    team.rosterDict = {}
    a = FakePlayer(1, 80, Position.RB, 'Runner'); a.offensiveRating, a.defensiveRating = 88, 72
    b = FakePlayer(2, 80, Position.RB, 'Two Way'); b.offensiveRating, b.defensiveRating = 72, 88
    ratings = {'Runner': 80, 'Two Way': 80}
    assert _pick(team, [a, b], PlanBrain(ratings, tilt=0.8)) == 'Two Way'
    assert _pick(team, [a, b], PlanBrain(ratings, tilt=-0.8)) == 'Runner'
    print("PASS the side tilt picks the defender for a defense-minded team")


def test_the_side_tilt_reads_the_coach_and_the_team():
    """`sideTilt`: the coach's lean (defensiveMind over offensiveMind) plus the team's
    league-relative need; a balanced team with a balanced coach reads 0."""
    class Coach:
        def __init__(self, off, dfn):
            self.offensiveMind, self.defensiveMind = off, dfn

    class T:
        def __init__(self, off, dfn, coach):
            self.offenseRating, self.defenseRating, self.coach = off, dfn, coach

    brain = FrontOfficeBrain.__new__(FrontOfficeBrain)
    league = [T(80, 80, None) for _ in range(5)]
    brain.leagueTeams = league
    teams = [T(80, 80, Coach(80, 80)), T(80, 80, Coach(60, 100)),
             T(80, 80, Coach(100, 60)), T(80, 70, Coach(80, 80))]
    balanced, defensive, offensive, weakDefense = (brain.sideTilt(t) for t in teams)
    assert balanced == 0.0
    assert defensive > 0, "a defensive coach weighs defense"
    assert offensive < 0, "an offensive coach weighs offense"
    assert weakDefense > 0, "a weak defense needs defense"
    print("PASS the side tilt reads the coach and the team")


def test_a_later_season_reads_the_market_after_this_fa_draft():
    """Owner, 2026-11-06: teams were "assuming they will all actually make it to FA even
    though most of them will probably get signed". With two other teams missing an RB,
    the two best free-agent RBs are gone by next offseason; what is left for later
    seasons is the third, plus other teams' expiring players their GMs will not keep."""
    other1, other2, me = FakeTeam(1, 'Other1'), FakeTeam(2, 'Other2'), FakeTeam(3, 'Club')
    other1.rosterDict, other2.rosterDict = {}, {}
    # The team's own RB covers next season and walks after it, so it shops a season later.
    me.rosterDict = {'rb': _starter(80, Position.RB, name='Leaving RB', term=1, pid=905)}
    brain = PlanBrain({}, teams=[other1, other2, me])
    h = Harness([])
    h.freeAgents = [_freeAgent(800 + i, r, Position.RB, f'FA {r}') for i, r in enumerate((90, 88, 75))]
    order = [me, other1, other2]
    levels = h.positionOutlook(brain, me, Position.RB, faOrder=order, intent={})
    assert levels == [80.0, 75.0, 75.0], levels
    # A free agent it signs this offseason stays: with no RB at all it takes the 90 (first
    # in the order) and keeps him.
    me.rosterDict = {}
    assert h.positionOutlook(brain, me, Position.RB, faOrder=order) == [90.0, 90.0, 90.0]
    print("PASS later seasons read the market after this FA draft")


def test_a_star_his_team_will_keep_is_not_on_the_later_market():
    """Owner, 2026-11-06: teams "cant assume players above a certain rating and age to
    still actually be available because their team is likely to resign them". Another
    team's RBs both have one season left: an 88 in his prime (assumed re-signed) and an 80.
    Two seasons out the market holds the 80, not the 88; with the other team's own
    re-sign read saying the 88 walks, he is there."""
    other, me = FakeTeam(1, 'Other'), FakeTeam(2, 'Club')
    star = _starter(88, Position.RB, name='Prime Star', term=2, pid=901)
    me.rosterDict = {}
    other.rosterDict = {'rb': star}
    brain = PlanBrain({}, teams=[other, me])
    h = Harness([])
    plan = h.positionPlan(brain, me, Position.RB, faOrder=[me, other])
    assert plan[2][0]['player'] is None and plan[2][0]['source'] != 'starter', plan[2]
    plain = _starter(80, Position.RB, name='Plain RB', term=2, pid=902)
    other.rosterDict = {'rb': plain}
    plan = h.positionPlan(PlanBrain({}, teams=[other, me]), me, Position.RB, faOrder=[me, other])
    assert plan[2][0]['player'] is plain, plan[2]
    # Ending after next season, the GM's own read decides.
    other.rosterDict = {'rb': _starter(88, Position.RB, name='Walking Star', term=1, pid=903)}
    plan = h.positionPlan(PlanBrain({}, teams=[other, me]), me, Position.RB, faOrder=[me, other],
                          intent={903: False})
    assert plan[1][0]['player'].name == 'Walking Star', plan[1]
    print("PASS a star his team will keep is not on the later market")


def test_a_dry_later_market_assumes_this_years_quality():
    """A later season whose projected pool has run dry assumes a free agent of the
    quality this offseason offers at the team's pick, not replacement level: that pool
    cannot see deals ending beyond the horizon, cuts or new players."""
    o1, me, o2 = FakeTeam(1, 'Other1'), FakeTeam(2, 'Club'), FakeTeam(3, 'Other2')
    o1.rosterDict, o2.rosterDict = {}, {}
    me.rosterDict = {'rb': _starter(80, Position.RB, name='Leaving RB', term=1, pid=905)}
    brain = PlanBrain({}, teams=[o1, me, o2])
    h = Harness([])
    h.freeAgents = [_freeAgent(800, 78, Position.RB, 'FA 78'), _freeAgent(801, 74, Position.RB, 'FA 74')]
    plan = h.positionPlan(brain, me, Position.RB, faOrder=[o1, me, o2], intent={})
    # Season 1: the starter. This offseason the two other teams take both free agents, so
    # season 2's pool is empty; at this team's pick this year the 74 was there.
    assert plan[0][0]['source'] == 'starter'
    assert plan[1][0]['source'] == 'typical' and plan[1][0]['rating'] == 74.0, plan[1]
    print("PASS a dry later market assumes this year's quality")


def test_next_offseasons_market_is_what_this_one_leaves_plus_likely_walkers():
    """The draft-time re-sign read measures a walk-year player against next offseason's
    market: this offseason's free agents after the league fills its open slots, plus
    other teams' players whose deals end after next season and who are not stars in
    their prime (owner, 2026-11-06)."""
    a, b = FakeTeam(1, 'A'), FakeTeam(2, 'B')
    a.rosterDict = {}                                   # one open RB slot this offseason
    plain = _starter(80, Position.RB, name='Plain Walker', term=1, pid=910)
    star = _starter(88, Position.WR, name='Prime Star', term=1, pid=911)
    b.rosterDict = {'rb': plain, 'wr1': star}
    h = Harness([])
    best, rest = _freeAgent(800, 85, Position.RB, 'Best FA'), _freeAgent(801, 70, Position.RB, 'Rest FA')
    h.freeAgents = [best, rest]
    pool = h.projectedMarketPool(PlanBrain({}, teams=[a, b]), [a, b])
    names = {p.name for p in pool}
    assert 'Best FA' not in names and 'Rest FA' in names, names   # A signs the 85 now
    assert 'Plain Walker' in names and 'Prime Star' not in names, names
    print("PASS next offseason's market: what this one leaves plus likely walkers")


def _planWith(starter, prospect, ratings, settled=False, harness=None):
    team = FakeTeam(1, 'Club')
    team.rosterDict = {'qb': starter}
    team.prospects = [prospect] if prospect is not None else []
    h = harness or Harness([])
    return h.positionPlan(PlanBrain(ratings, teams=[team]), team, Position.QB, intent={},
                          settled=settled)


def test_a_prospect_does_not_push_out_a_contracted_starter_by_rating_alone():
    """A plan saved after the FA draft had the Melons starting Alanis Ratking, still a
    prospect, over their contracted receiver. An early-window prospect takes a starter's
    slot only with a clear edge (FO_CUT_UPGRADE_MARGIN, in rating at this position)."""
    kid = FakePlayer(950, 75, Position.QB, 'Kid'); kid.prospect_seasons = 0
    plan = _planWith(_starter(80, term=3), kid, {'Kid': 82, 'Starter': 80})
    assert [s[0]['source'] for s in plan] == ['starter', 'starter', 'prospect'], plan
    # (season 3 is his last window, where matching the starter is enough)
    kid = FakePlayer(951, 75, Position.QB, 'Kid'); kid.prospect_seasons = 0
    plan = _planWith(_starter(80, term=3), kid, {'Kid': 86, 'Starter': 80})
    assert plan[0][0]['source'] == 'prospect', plan
    print("PASS a prospect needs a clear edge to push out a contracted starter")


def test_on_his_last_window_matching_the_starter_is_enough():
    from constants import PROSPECT_DEVELOPMENT_WINDOW
    kid = FakePlayer(952, 75, Position.QB, 'Kid'); kid.prospect_seasons = PROSPECT_DEVELOPMENT_WINDOW - 1
    assert _planWith(_starter(80, term=3), kid, {'Kid': 80, 'Starter': 80})[0][0]['source'] == 'prospect'
    kid = FakePlayer(953, 75, Position.QB, 'Kid'); kid.prospect_seasons = PROSPECT_DEVELOPMENT_WINDOW - 1
    plan = _planWith(_starter(80, term=3), kid, {'Kid': 79, 'Starter': 80})
    assert all(s[0]['source'] == 'starter' for s in plan), plan
    print("PASS on his last window matching the starter is enough")


def test_a_free_agent_never_pushes_out_a_contracted_starter():
    """One WR under contract and one open slot: the plan signs ONE free agent for the open
    slot, the best, and keeps the starter, even with two better free agents available."""
    team = FakeTeam(1, 'Club')
    team.rosterDict = {'wr1': _starter(70, Position.WR, name='Starter WR', term=3)}
    h = Harness([])
    h.freeAgents = [_freeAgent(800, 85, Position.WR, 'FA 85'), _freeAgent(801, 80, Position.WR, 'FA 80')]
    season1 = h.positionPlan(PlanBrain({}, teams=[team]), team, Position.WR, faOrder=[team])[0]
    assert sorted(x['player'].name for x in season1) == ['FA 85', 'Starter WR'], season1
    print("PASS a free agent fills an open slot, never a contracted one")


def test_a_settled_season_one_promotes_nobody():
    """After the FA draft, nobody is promoted before next season."""
    kid = FakePlayer(954, 75, Position.QB, 'Kid'); kid.prospect_seasons = 0
    plan = _planWith(_starter(70, term=3), kid, {'Kid': 90, 'Starter': 70}, settled=True)
    assert plan[0][0]['source'] == 'starter' and plan[1][0]['source'] == 'prospect', plan
    print("PASS a settled season one promotes nobody")


def test_a_protected_starter_is_never_displaced():
    kid = FakePlayer(955, 75, Position.QB, 'Kid'); kid.prospect_seasons = 0
    h = Harness([])
    h.signedThisOffseason = lambda p: True
    plan = _planWith(_starter(70, term=3), kid, {'Kid': 95, 'Starter': 70}, harness=h)
    assert all(s[0]['source'] == 'starter' for s in plan), plan
    print("PASS a protected starter is never displaced")


class _SlotBrain(PlanBrain):
    """PlanBrain plus the FA draft's prospect-or-free-agent rule, a season rating from the
    projection map, and an aging-aware free agent value (`fav` per name, else rating)."""

    def __init__(self, ratings, teams=None, fav=None):
        super().__init__(ratings, teams=teams)
        self.fav = fav or {}

    def seasonRating(self, player, coach=None, team=None):
        return self.projectedRating(player, 1)

    def freeAgentValue(self, player, coach=None, rng=None, team=None):
        return float(self.fav.get(player.name, player.playerRating))

    prospectTakesSlot = FrontOfficeBrain.prospectTakesSlot


def _teamProspect(pid, rating, position, name):
    p = FakePlayer(pid, rating, position, name)
    p.is_prospect = True
    p.is_upcoming_rookie = False
    p.prospect_seasons = 0
    return p


def test_a_team_ahead_promotes_the_prospect_it_just_drafted():
    """Owner, 2026-11-13: teams must revise their plan after the rookie draft for the
    prospect they just drafted. Season 14: the Curd drafted Velvet Blowtorch (TE 88) a pick
    ahead of the Strangers, who still planned as if the Curd would sign Trixie Tectonic
    (80) and left them a 74, so they drafted a TE for a hole that was not there. A team
    ahead whose prospect takes its open slot leaves the best free agent for the next team;
    one whose prospect would lose the slot to a free agent still signs him."""
    ahead, me = FakeTeam(1, 'Curd'), FakeTeam(2, 'Strangers')
    for t in (ahead, me):
        t.rosterDict = {}
    h = Harness([])
    h.freeAgents = [_freeAgent(800, 80, Position.TE, 'Trixie'), _freeAgent(801, 74, Position.TE, 'Tuggenay')]
    order = [ahead, me]

    ahead.prospects = [_teamProspect(700, 88, Position.TE, 'Blowtorch')]
    brain = _SlotBrain({}, teams=order)
    assert h.positionPlan(brain, me, Position.TE, faOrder=order)[0][0]['player'].name == 'Trixie'

    h._planMarketCache = {}
    ahead.prospects = [_teamProspect(701, 68, Position.TE, 'Lunchbox')]
    brain = _SlotBrain({'Lunchbox': 72}, teams=order)
    assert h.positionPlan(brain, me, Position.TE, faOrder=order)[0][0]['player'].name == 'Tuggenay'
    print("PASS a team ahead promotes the prospect it just drafted")


def test_the_market_ranks_free_agents_as_the_fa_board_does():
    """Season 14: the Exoticos' plan counted on TeeTee Moonshine (86, declining) and passed
    on Bleeb Refurb for him, then their FA board, which counts aging (`freeAgentValue`),
    took the MVP Ocean Emerson (77). The plan's market uses the board's own value."""
    me = FakeTeam(1, 'Exoticos'); me.rosterDict = {}
    h = Harness([])
    h.freeAgents = [_freeAgent(800, 86, Position.QB, 'Moonshine'), _freeAgent(801, 77, Position.QB, 'Emerson')]
    brain = _SlotBrain({}, teams=[me], fav={'Moonshine': 70.0, 'Emerson': 78.0})
    assert h.positionPlan(brain, me, Position.QB, faOrder=[me])[0][0]['player'].name == 'Emerson'
    print("PASS the market ranks free agents as the FA board does")


def test_a_rookie_pick_looks_five_seasons_ahead_the_last_two_at_half():
    """Owner, 2026-11-13: teams should see that after 3 seasons a prospect has more upside
    than an aging or steady veteran. A rookie's gain counts over ROOKIE_PLAN_HORIZON_SEASONS,
    seasons past FO_STANDING_HORIZON_SEASONS at ROOKIE_PLAN_LATE_SEASON_WEIGHT. Open slot,
    nobody in the market (replacement 67), a flat 80 rookie: 13 a season."""
    from constants import (FO_STANDING_HORIZON_SEASONS, ROOKIE_PLAN_HORIZON_SEASONS,
                           ROOKIE_PLAN_LATE_SEASON_WEIGHT, REPLACEMENT_RATING)
    from managers.frontOfficeBrain import positionValue
    team = FakeTeam(1, 'Club'); team.rosterDict = {}; team.prospects = []
    h = Harness([]); h.freeAgents = []
    rookie = FakePlayer(1, 80, Position.QB, 'Kid')
    brain = PlanBrain({}, teams=[team])
    gain = 80 - float(REPLACEMENT_RATING)
    expected = gain * (FO_STANDING_HORIZON_SEASONS
                       + ROOKIE_PLAN_LATE_SEASON_WEIGHT * (ROOKIE_PLAN_HORIZON_SEASONS - FO_STANDING_HORIZON_SEASONS))
    assert abs(h.rookiePlanValue(brain, team, rookie, faOrder=[team]) - expected * positionValue(rookie)) < 1e-6
    print("PASS a rookie pick looks five seasons ahead")


def test_a_star_whose_deal_ends_in_the_long_view_is_assumed_kept():
    """Past the standard horizon nobody has decided: a starter the market rule would keep
    (84+, not regressing) holds his slot to the end of a rookie's view, so a rookie behind
    a star does not read as filling a hole. A regressing one leaves when his deal ends."""
    team = FakeTeam(1, 'Club'); team.prospects = []
    star = _starter(88, Position.QB, name='Star', term=2)
    team.rosterDict = {'qb': star}
    h = Harness([]); h.freeAgents = []
    brain = PlanBrain({}, teams=[team])
    plan = h.positionPlan(brain, team, Position.QB, faOrder=[team], horizon=5)
    assert all(s[0]['player'] is star for s in plan), plan
    assert h.positionPlan(brain, team, Position.QB, faOrder=[team])[2][0]['player'] is not star
    brain = PlanBrain({}, teams=[team], arcs={'Star': 'regressing'})
    plan = h.positionPlan(brain, team, Position.QB, faOrder=[team], horizon=5)
    assert plan[2][0]['player'] is not star, plan
    print("PASS a star whose deal ends in the long view is assumed kept")


def test_with_salaries_the_plan_counts_only_free_agents_the_team_can_pay(monkeypatch):
    """Owner, 2026-11-18: a team plans on the free agent it can pay at his asking salary,
    not a bargain the market might throw up. The same 86 RB that covers the position when
    the team can afford him leaves the need open when it cannot."""
    from managers import payroll
    monkeypatch.setattr(payroll, 'salariesActive', lambda: True)
    monkeypatch.setattr(payroll, 'hasFinances', lambda tid: True)
    monkeypatch.setattr(payroll, 'financesOf', lambda tid: (0.0, 0.0))
    monkeypatch.setattr(payroll, 'schedule', lambda team, preDecrement=False, exclude=None: [])
    monkeypatch.setattr(payroll, 'askingSalary', lambda p, unit=None, prospect=False: 500)
    team = FakeTeam(1, 'Club')
    team.rosterDict = {}
    rookies = [FakePlayer(1, 76, Position.RB, 'RB Rookie'), FakePlayer(2, 70, Position.TE, 'TE Rookie')]
    brain = PlanBrain({'RB Rookie': 84, 'TE Rookie': 80}, teams=[team])
    pool = [_freeAgent(800, 86, Position.RB, 'Market RB')]
    monkeypatch.setattr(payroll, 'balanceOf', lambda tid: 5000)
    assert _pick(team, rookies, brain, pool=pool) == 'TE Rookie'
    monkeypatch.setattr(payroll, 'balanceOf', lambda tid: 300)
    assert _pick(team, rookies, brain, pool=pool) == 'RB Rookie'


def test_continuity_keeps_a_starter_unless_the_replacement_is_clearly_better(monkeypatch):
    from managers import payroll
    from constants import FO_RESIGN_CONTINUITY_RATING
    brain = object.__new__(FrontOfficeBrain)
    brain.planResignTerms = {7: (3, 3, 0.0)}
    p = FakePlayer(7, 80, Position.QB, 'Walk Year QB')
    monkeypatch.setattr(payroll, 'resignLimitActive', lambda: False)
    allowance = brain._continuityAllowance(p)
    assert allowance == pytest.approx(FO_RESIGN_CONTINUITY_RATING * 3 * 1.0, rel=0.2)
    monkeypatch.setattr(payroll, 'resignLimitActive', lambda: True)
    assert brain._continuityAllowance(p) == 0.0          # the re-sign limit still decides
