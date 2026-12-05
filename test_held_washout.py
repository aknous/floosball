"""A washing-out prospect with an open slot is held through the FA draft (owner, 2026-12-04).

"if a prospect might be able to fill a vacancy before washing, but the team has decided to
let them wash out (the bodie the dog scenario), keep them until they have already acquired
the player they wanted, and then let that player wash out. this gives them the assurance
that the worst player they'll get is the prospect they already have"

Prod season 17: the Midnights released Bodie The Dog (WR, 77) at step 3.78 with a WR slot
open, because the free agent they expected at pick 12 read ~82. Now he stays in the
pipeline: each FA draft turn the team promotes him if the best WR left on its board is no
better, and once the slot is filled by someone it wanted more he is released into the pool,
where the teams still picking can sign him.

Run: .venv/bin/python -m pytest -q test_held_washout.py
"""
import logging
logging.disable(logging.WARNING)

from constants import PROSPECT_DEVELOPMENT_WINDOW
from managers.frontOfficeBrain import FrontOfficeBrain
from managers.playerManager import PlayerManager, isHeldWashout

W = PROSPECT_DEVELOPMENT_WINDOW


class Pos:
    def __init__(s, v): s.value = v; s.name = {1: 'QB', 2: 'RB', 3: 'WR', 4: 'TE', 5: 'K'}[v]
    def __eq__(s, o): return getattr(o, 'value', None) == s.value
    def __hash__(s): return hash(s.value)


class Tier:
    def __init__(s, v): s.value = v; s.name = v


class Attrs:
    def __init__(s, r): s.skillRating = r


class P:
    def __init__(s, pid, rating, pos=3, prospect=False, seasons=0):
        s.id = pid; s.name = f"P{pid}"; s.position = Pos(pos)
        s.playerRating = float(rating); s.attributes = Attrs(rating)
        s.season = float(rating)
        s.willRetire = False; s.team = 'Free Agent'; s.freeAgentYears = 1
        s.is_prospect = prospect; s.prospect_seasons = seasons
        s.drafting_team_id = 20 if prospect else None
        s.playerTier = Tier('B'); s.term = 2; s.termRemaining = 2; s.previousTeam = 'Rookie'
        s.seasonsPlayed = 0


class T:
    def __init__(s, prospects, open_):
        s.id = 20; s.name = 'Midnights'; s.abbr = 'ANC'; s.coach = None
        s.prospects = list(prospects)
        s.rosterDict = {'qb': P(90, 80, 1), 'rb': P(91, 80, 2), 'wr1': P(92, 80, 3),
                        'wr2': P(95, 80, 3), 'te': P(93, 80, 4), 'k': P(94, 80, 5)}
        for slot in open_:
            s.rosterDict[slot] = None
        s._draftFilledSlots = set(); s.playerNumbersList = []

    def assignPlayerNumber(s, p): pass


class Brain:
    def seasonRating(self, player, coach=None, team=None):
        return player.season
    prospectTakesSlot = FrontOfficeBrain.prospectTakesSlot


class TM:
    def __init__(s, teams): s.teams = teams


class SC:
    def __init__(s, tm): s.tm = tm
    def getService(s, name): return s.tm if name == 'team_manager' else None


class Stub:
    def __init__(s, fas, teams=()):
        s.freeAgents = list(fas); s._faDraftBoards = {}; s._faBrain = Brain()
        s._prospectCommitments = {}
        s.serviceContainer = SC(TM(list(teams)))
    def _leftThisTeamThisOffseason(s, p, t): return False
    def _getPlayerTerm(s, p, **kw): return 3
    def promotionTerm(s, p): return 2
    def _currentSeasonNumber(s): return 0
    committedProspect = PlayerManager.committedProspect
    _promoteProspectIntoSlot = PlayerManager._promoteProspectIntoSlot


def _turn(team, pm, qbs=(), wrs=()):
    events = []
    complete = PlayerManager._attemptRosterFill(
        pm, team, [team], list(qbs), [], wrs, [], [], {}, [], eventLog=events)
    return complete, events


# --- step 3.78 ------------------------------------------------------------------------

def test_a_washout_with_an_open_slot_is_held_not_released():
    bodie = P(1, 77, pos=3, prospect=True, seasons=W - 1)
    team = T([bodie], ['wr2'])
    pm = Stub([], [team])
    result = PlayerManager._advanceProspectWindow(pm)
    assert bodie in team.prospects and bodie.is_prospect and isHeldWashout(bodie)
    assert bodie not in pm.freeAgents
    assert [h['name'] for h in result['held']] == ['P1'] and result['released'] == []


def test_a_washout_with_no_open_slot_is_released_as_before():
    bodie = P(1, 77, pos=3, prospect=True, seasons=W - 1)
    team = T([bodie], [])
    pm = Stub([], [team])
    result = PlayerManager._advanceProspectWindow(pm)
    assert bodie not in team.prospects and not bodie.is_prospect and bodie in pm.freeAgents
    assert [r['name'] for r in result['released']] == ['P1']


def test_one_open_slot_holds_only_the_better_washout():
    better = P(1, 77, pos=3, prospect=True, seasons=W - 1)
    worse = P(2, 70, pos=3, prospect=True, seasons=W - 1)
    team = T([worse, better], ['wr2'])
    pm = Stub([], [team])
    PlayerManager._advanceProspectWindow(pm)
    assert better in team.prospects and worse in pm.freeAgents


def test_a_slot_committed_to_another_prospect_is_not_a_vacancy():
    bodie = P(1, 77, pos=3, prospect=True, seasons=W - 1)
    planned = P(2, 74, pos=3, prospect=True, seasons=0)
    team = T([bodie, planned], ['wr2'])
    pm = Stub([], [team])
    pm._prospectCommitments = {team.id: {planned.id: 1}}
    PlayerManager._advanceProspectWindow(pm)
    assert bodie in pm.freeAgents and planned in team.prospects


def test_a_held_washout_does_not_count_against_the_pipeline_cap():
    bodie = P(1, 77, pos=3, prospect=True, seasons=W)
    team = T([bodie], ['wr2'])
    assert PlayerManager.countTeamProspectsAtPosition(Stub([]), team, Pos(3)) == 0


# --- the FA draft ---------------------------------------------------------------------

def test_signing_the_player_it_wanted_releases_the_held_washout_into_the_draft():
    bodie = P(1, 77, pos=3, prospect=True, seasons=W)
    team = T([bodie], ['wr2'])
    star = P(3, 88, pos=3)
    wrs = [star]
    pm = Stub([star], [team])
    complete, events = _turn(team, pm, wrs=wrs)
    assert team.rosterDict['wr2'] is star and complete
    # released, into the pool AND the draft's working list so later teams can sign him
    assert bodie not in team.prospects and not bodie.is_prospect
    assert bodie in pm.freeAgents and bodie in wrs and bodie.team == 'Free Agent'
    assert [e['player'] for e in events if e['type'] == 'prospect_release'] == ['P1']
    # an ordinary deal, not capped at a window that is already over
    assert star.term == 3


def test_the_held_washout_is_the_floor():
    bodie = P(1, 77, pos=3, prospect=True, seasons=W)
    team = T([bodie], ['wr2'])
    weaker = P(3, 72, pos=3)
    pm = Stub([weaker], [team])
    complete, events = _turn(team, pm, wrs=[weaker])
    assert team.rosterDict['wr2'] is bodie and complete
    assert weaker.team == 'Free Agent'
    assert not [e for e in events if e['type'] == 'prospect_release']


def test_held_while_the_team_picks_elsewhere_then_promoted_when_the_best_is_gone():
    bodie = P(1, 77, pos=3, prospect=True, seasons=W)
    team = T([bodie], ['qb', 'wr2'])
    qb = P(3, 90, pos=1)
    wr = P(4, 82, pos=3)
    pm = Stub([qb, wr], [team])
    wrs = [wr]
    _turn(team, pm, qbs=[qb], wrs=wrs)          # takes the QB first
    assert team.rosterDict['qb'] is qb and bodie in team.prospects
    wrs.remove(wr); pm.freeAgents.remove(wr)    # another team signs the 82 before their turn
    late = P(5, 70, pos=3)
    wrs.append(late); pm.freeAgents.append(late)
    complete, _ = _turn(team, pm, wrs=wrs)
    assert team.rosterDict['wr2'] is bodie and complete


def test_the_end_of_the_draft_releases_any_still_held():
    bodie = P(1, 77, pos=3, prospect=True, seasons=W)
    team = T([bodie], ['wr2'])
    pm = Stub([], [team])
    PlayerManager.releaseHeldWashouts(pm, [team])               # slot still open: kept
    assert bodie in team.prospects
    out = PlayerManager.releaseHeldWashouts(pm, [team], everyone=True)
    assert [r['name'] for r in out] == ['P1'] and bodie in pm.freeAgents
    assert pm._heldWashoutReleases == out


def test_a_newer_prospect_losing_the_slot_does_not_take_the_floor_with_him():
    """Replay of prod season 17: the Midnights drafted Babel Nutley (WR, 73 today, the
    better projection this season). He lost the slot to a 76 free agent, and the 76 was
    signed over Bodie The Dog (77) before Bodie was released. The held washout is the
    floor, whoever else is in the pipeline."""
    bodie = P(1, 77, pos=3, prospect=True, seasons=W)
    nutley = P(2, 73, pos=3, prospect=True, seasons=0)
    nutley.season = 79                      # better projection, worse today
    team = T([nutley, bodie], ['wr2'])
    doodles = P(3, 76, pos=3)
    doodles.season = 80                     # beats Nutley both ways, not Bodie today
    pm = Stub([doodles], [team])
    complete, _ = _turn(team, pm, wrs=[doodles])
    assert team.rosterDict['wr2'] is bodie and complete
    assert nutley in team.prospects and doodles.team == 'Free Agent'
