"""The free agency market: a signing period where players choose
(docs/FREE_AGENCY_MARKET_PLAN.md, owner 2026-11-01).

Replaces the worst-first FA draft once salaries charge (`marketActive`). Each team offers
contracts to the free agents it wants; each player HOLDS the offer that scores best for
him (salary plus his motive's pull toward that team) and signs nothing until the market
closes; a team whose offer is surpassed can match or beat it, up to its walk-away price, or
move on down its list. Nothing locks until no team has a move left, so losing a bidding war
never costs a team its backup. Leftover players then lower their asking salary and the
market reopens for teams that still want someone; holes still open after the last pass are
filled by the FA draft's machinery with upgrades off (`seasonManager._processFreeAgency`).

Two layers, like `payroll.py`:
  - `resolve` is PURE: asking salaries, motives, team lists, budgets and pulls in; held
    offers and an event log out. Tested on its own (test_fa_market.py).
  - `runSigningPeriod` is the adapter: it builds every team's lists off its GM's board,
    prices motives off the league, executes the signings and conditional releases, and
    returns events in the FA draft's shape so the live feed and recap record them.
"""
import hashlib
import json
import logging
import math
import random
from dataclasses import dataclass, field

from constants import (FA_MARKET_ENABLED, FA_MARKET_ROUNDS, FA_ASK_DECAY, FA_MIN_RAISE,
                       FA_MAX_BID_EDGE, FA_MAX_BID_CAP, FA_LIST_LENGTH, FA_HOMETOWN_DISCOUNT, FA_WINNER_PULL,
                       FA_COMFORT_PULL, FA_OPPORTUNITY_ASK, FA_HISTORY_SEASONS,
                       FA_MOTIVE_PERSONALITY, FA_RESIGN_RESERVATION, FA_LOYALTY_PER_SEASON,
                       FA_LOYALTY_MAX, FA_RESIGN_OFFER_REACH, FA_PLAN_TOP)

from logger_config import get_logger
logger = get_logger('floosball.faMarket')

MOTIVES = ('hometown', 'winner', 'comfort', 'opportunity')
SLOTS = ('qb', 'rb', 'wr1', 'wr2', 'te', 'k')
POS_SLOTS = {1: ('qb',), 2: ('rb',), 3: ('wr1', 'wr2'), 4: ('te',), 5: ('k',)}


def marketActive() -> bool:
    """The signing period replaces the FA draft once salaries charge: without money a
    player has nothing to choose between."""
    from managers import payroll
    return bool(FA_MARKET_ENABLED) and payroll.salariesActive()


# ─── Motives ─────────────────────────────────────────────────────────────────────────────

def rollMotive(personality, rng) -> str:
    """Every motive starts at weight 1; a personality adds to the motives it leans toward."""
    weights = [1.0 + FA_MOTIVE_PERSONALITY.get(m, {}).get(personality or '', 0) for m in MOTIVES]
    return rng.choices(MOTIVES, weights=weights, k=1)[0]


def motiveOf(player) -> str:
    """This player's motive, rolled the first time it is needed on a seed fixed by his id,
    so every process gives him the same one. Persisted with the player (`fa_motive`)."""
    motive = getattr(player, 'faMotive', None)
    if motive in MOTIVES:
        return motive
    seed = int(hashlib.md5(f"fa_motive:{getattr(player, 'id', id(player))}".encode())
               .hexdigest()[:12], 16)
    personality = getattr(getattr(player, 'attributes', None), 'personality', None)
    motive = rollMotive(personality, random.Random(seed))
    try:
        player.faMotive = motive
    except Exception:
        pass
    return motive


def motivePull(motive: str, ask: int, *, isHome: bool, success: float, comfort: float) -> float:
    """Floobits of salary this player would give up to sign with a team: his motive is
    literally the discount he offers the teams he likes. `success` and `comfort` are the
    team's standing relative to the league, 0-1."""
    if motive == 'hometown':
        return FA_HOMETOWN_DISCOUNT * ask if isHome else 0.0
    if motive == 'winner':
        return FA_WINNER_PULL * ask * max(0.0, min(1.0, success))
    if motive == 'comfort':
        return FA_COMFORT_PULL * ask * max(0.0, min(1.0, comfort))
    return 0.0


# ─── The re-sign head start (owner, 2026-11-01) ──────────────────────────────────────────
#
# "teams should still get a head start on re-signing their own players though. players can
# choose to accept or go to free agency. teams can also decline to make an offer". Before
# the market opens, a team offers the walk-year players its GM wants to keep (or offers
# nothing); each player accepts or tests free agency, where his old team can still bid.

def reservation(player, season: int) -> float:
    """What this player thinks he is worth this offseason, as a share of his asking
    salary: drawn from his motive's range, on a seed fixed by player and season so the
    same offseason always gives the same answer."""
    motive = motiveOf(player)
    lo, hi = FA_RESIGN_RESERVATION.get(motive, (1.0, 1.0))
    seed = int(hashlib.md5(f"fa_reservation:{getattr(player, 'id', id(player))}:{season}".encode())
               .hexdigest()[:12], 16)
    return lo + (hi - lo) * random.Random(seed).random()


# ─── Loyalty (owner, 2026-11-01: favorite players should not jump teams every offseason) ──
#
# {playerId: (teamId, consecutive seasons there ending with the season just played)}, read
# from `player_season_stats` at the safe point the season manager reads finances
# (`_refreshPayrollFinances`), never inside a signing.
_tenure = {}


def loadTenure(season: int) -> None:
    """Each player's run of consecutive seasons with the team he played the latest one for.
    Call where no write is open."""
    global _tenure
    try:
        from sqlalchemy import text
        from database.connection import get_session
        session = get_session()
        try:
            rows = session.execute(text(
                "SELECT player_id, season, team_id FROM player_season_stats "
                "WHERE team_id IS NOT NULL AND season <= :s ORDER BY player_id, season DESC"),
                {'s': int(season)}).fetchall()
        finally:
            session.close()
        byPlayer = {}
        for pid, s, tid in rows:
            byPlayer.setdefault(pid, []).append((s, tid))
        out = {}
        for pid, seasons in byPlayer.items():
            team, n, expect = seasons[0][1], 0, seasons[0][0]
            for s, tid in seasons:
                if tid != team or s != expect:
                    break
                n += 1
                expect -= 1
            out[pid] = (team, n)
        _tenure = out
    except Exception as e:
        logger.warning(f"FA market: could not load tenure: {e}")


def tenureWith(player, teamId) -> int:
    team, n = _tenure.get(getattr(player, 'id', None), (None, 0))
    return n if team == teamId and teamId is not None else 0


def loyaltyPull(player, teamId, ask: int) -> float:
    """Floobits of salary he gives up to stay with the team he has played for: a share of
    his ask per consecutive season there, capped."""
    return ask * min(float(FA_LOYALTY_MAX), float(FA_LOYALTY_PER_SEASON) * tenureWith(player, teamId))


def teamPull(player, team, ask: int, standing: tuple) -> float:
    """This player's pull toward `team` (Floobits): his motive plus his loyalty to the team
    he has played for, with `standing` from `teamStanding`."""
    success, comfort = standing
    tid = getattr(team, 'id', None)
    return motivePull(motiveOf(player), ask,
                      isHome=getattr(player, 'homeTeamId', None) == tid,
                      success=success.get(tid, 0.5), comfort=comfort.get(tid, 0.5)) \
        + loyaltyPull(player, tid, ask)


def resignOffer(player, team, standing: tuple, minimum: int) -> tuple:
    """(salary, pull): what a team offers a walk-year player it wants to keep, and his whole
    pull toward it (motive plus loyalty), which his decision weighs.

    It knows his motive and the range his sense of worth falls in, and offers enough to cover
    `FA_RESIGN_OFFER_REACH` of the way up that range, less what his MOTIVE gives it (a
    hometown discount is his to give), at least his ask less that and never more than
    `FA_MAX_BID_CAP` times his ask; never under the league minimum. ⚠️ LOYALTY IS NOT
    DISCOUNTED: taking it off the offer made loyalty a pay cut rather than a reason to stay,
    and retention did not move; it sits on top, on his side of the decision."""
    from managers import payroll
    ask = payroll.askingSalary(player)
    success, comfort = standing
    tid = getattr(team, 'id', None)
    motive = motivePull(motiveOf(player), ask, isHome=getattr(player, 'homeTeamId', None) == tid,
                        success=success.get(tid, 0.5), comfort=comfort.get(tid, 0.5))
    lo, hi = FA_RESIGN_RESERVATION.get(motiveOf(player), (1.0, 1.0))
    target = (lo + float(FA_RESIGN_OFFER_REACH) * (hi - lo)) * ask - motive
    salary = max(ask - motive, min(target, float(FA_MAX_BID_CAP) * ask))
    return max(int(minimum), int(math.ceil(salary))), motive + loyaltyPull(player, tid, ask)


def acceptsResign(player, salary: int, pull: float, season: int) -> bool:
    """Does he take his team's offer, or test free agency?"""
    from managers import payroll
    return salary + pull >= reservation(player, season) * payroll.askingSalary(player)


def teamStanding(teams, season: int, brain) -> tuple:
    return _teamStanding(teams, season, brain)


# ─── The pure market ─────────────────────────────────────────────────────────────────────

@dataclass
class Want:
    """One slot a team is shopping: an open slot, or an upgrade over `release`."""
    wid: int
    teamId: int
    slot: str
    posVal: int
    candidates: list = field(default_factory=list)   # [(playerId, maxBid)], best first
    release: object = None                           # incumbent id released if signed
    releaseSalary: int = 0
    releaseFee: int = 0                              # the cut fee that release costs
    terms: dict = field(default_factory=dict)        # {playerId: forced term}: a prospect's window


def resolve(asks: dict, motives: dict, wants: list, rank: dict, pull, room: dict,
            minRaise: float = FA_MIN_RAISE, opportunityAsk: float = FA_OPPORTUNITY_ASK,
            floors: dict = None):
    """Run one market pass to its close.

    asks:    {playerId: asking salary}
    motives: {playerId: motive}
    wants:   [Want]
    rank:    {teamId: tie order}, lower = the worse team, which wins an exact tie
    pull:    pull(playerId, teamId) -> Floobits
    room:    {teamId: Floobits a season the team can add in new salary (net of releases)}

    floors:  {playerId: score} the player already holds outside this market (his old
             team's standing re-sign offer, salary plus his pull toward it): an offer must
             beat it on his score, a tie going to the old team.

    Returns ({playerId: (wid, salary)}, events). An event is a dict with `kind`
    ('offer'), team, player, salary, and `over` (the team it displaced, or None).
    """
    byWid = {w.wid: w for w in wants}
    held = {}          # playerId -> (wid, salary, score)
    final = set()      # 'opportunity' players commit to the first good offer
    leading = {}       # wid -> playerId it currently holds
    pos = {w.wid: 0 for w in wants}
    done = set()
    outstanding = {}   # teamId -> committed Floobits a season across its held offers
    events = []

    def cost(w, salary):
        # A release frees his salary and costs the cut fee (counted here against the same
        # budget, a conservative read of a one-off charge).
        if w.release is None:
            return salary
        return salary - w.releaseSalary + w.releaseFee

    def winsTie(tid, holderTid, pid):
        a, b = pull(pid, tid), pull(pid, holderTid)
        if a != b:
            return a > b
        return rank.get(tid, 0) < rank.get(holderTid, 0)

    order = sorted(wants, key=lambda w: (rank.get(w.teamId, 0), w.wid))
    cap = 50 * max(1, sum(len(w.candidates) for w in wants)) + 100
    for _ in range(cap):
        changed = False
        for w in order:
            if w.wid in leading or w.wid in done:
                continue
            while pos[w.wid] < len(w.candidates):
                pid, maxBid = w.candidates[pos[w.wid]]
                ask = int(asks.get(pid, 0) or 0)
                cur = held.get(pid)
                if pid in final or (cur and byWid[cur[0]].teamId == w.teamId):
                    pos[w.wid] += 1        # committed elsewhere, or our own other slot
                    continue
                opening = ask * (opportunityAsk if motives.get(pid) == 'opportunity' else 1.0)
                p = pull(pid, w.teamId)
                if cur:
                    holderTid = byWid[cur[0]].teamId
                    needed = cur[2] - p + (0 if winsTie(w.teamId, holderTid, pid)
                                           else max(1.0, minRaise * ask))
                    salary = int(math.ceil(max(opening, needed)))
                else:
                    salary = int(math.ceil(opening))
                    if floors and pid in floors:
                        salary = max(salary, int(math.floor(floors[pid] - p)) + 1)
                c = cost(w, salary)
                if salary > maxBid or outstanding.get(w.teamId, 0) + c > room.get(w.teamId, float('inf')):
                    pos[w.wid] += 1        # out of his price range: next on the list
                    continue
                over = None
                if cur:
                    loser = byWid[cur[0]]
                    over = loser.teamId
                    leading.pop(loser.wid, None)
                    outstanding[loser.teamId] = outstanding.get(loser.teamId, 0) - cost(loser, cur[1])
                held[pid] = (w.wid, salary, salary + p)
                leading[w.wid] = pid
                outstanding[w.teamId] = outstanding.get(w.teamId, 0) + c
                if motives.get(pid) == 'opportunity':
                    final.add(pid)
                events.append({'kind': 'offer', 'team': w.teamId, 'player': pid,
                               'salary': salary, 'over': over})
                changed = True
                break
            else:
                done.add(w.wid)
        if not changed:
            break
    else:
        logger.warning("FA market: hit its pass cap before closing")
    return {pid: (wid, salary) for pid, (wid, salary, _s) in held.items()}, events


# ─── Roster planning (owner, 2026-11-01) ─────────────────────────────────────────────────
#
# "how do they know they shouldnt go after an expensive player because they will only be
# able to afford league minimum after that?" Before bidding, each team weighs its slots
# together: one option per slot it is shopping (a candidate, or nobody), the combination
# worth the most that fits its budget. The plan orders its lists (the planned target first)
# and caps each bid so it cannot spend what the other slots were planned to use.

def planRoster(options: list, budget: float, top: int = FA_PLAN_TOP, enumCap: int = 4000) -> list:
    """options: per slot, [(playerId, gain, cost)]: gain is how much better the roster gets
    (in the GM's board value), cost the budget it uses. Returns, per slot, (playerId or None,
    cost) for the combination with the most total gain whose cost fits `budget`, never the
    same player for two slots. Small: an exhaustive search over each slot's best `top`
    options; a greedy fill by gain per Floobit past `enumCap` combinations."""
    import itertools
    opts = [[(None, 0.0, 0.0)] + sorted((o for o in slot if o[1] > 0), key=lambda o: -o[1])[:top]
            for slot in options]
    combos = 1
    for o in opts:
        combos *= len(o)
    best, bestKey = [(None, 0.0)] * len(opts), (0.0, 0.0)
    if combos <= enumCap:
        for choice in itertools.product(*opts):
            pids = [c[0] for c in choice if c[0] is not None]
            if len(pids) != len(set(pids)):
                continue
            cost = sum(c[2] for c in choice)
            if cost > budget:
                continue
            key = (sum(c[1] for c in choice), -cost)
            if key > bestKey:
                bestKey, best = key, [(c[0], c[2]) for c in choice]
        return best
    chosen = [(None, 0.0, 0.0)] * len(opts)
    while True:
        spent = sum(c[2] for c in chosen)
        used = {c[0] for c in chosen if c[0] is not None}
        pick, pickRatio = None, 0.0
        for i, slot in enumerate(opts):
            for o in slot[1:]:
                if o[0] in used:
                    continue
                dGain, dCost = o[1] - chosen[i][1], o[2] - chosen[i][2]
                if dGain <= 0 or spent + dCost > budget:
                    continue
                ratio = dGain / max(1.0, dCost)
                if ratio > pickRatio:
                    pick, pickRatio = (i, o), ratio
        if pick is None:
            return [(c[0], c[2]) for c in chosen]
        chosen[pick[0]] = pick[1]


def seasonsOnDeal(player) -> int:
    """Seasons he has played on his current contract (read in the offseason, after the
    contract countdown)."""
    try:
        return max(0, int(getattr(player, 'term', 0) or 0) - int(getattr(player, 'termRemaining', 0) or 0))
    except (TypeError, ValueError):
        return 0


def buyoutAllowed(brain, player, season: int) -> bool:
    """Teams honor the contracts they sign (owner, 2026-11-17: "if multiple positions on
    rosters are turning over every season, that makes it hard for fans to have favorite
    players"). In the free agency market a player under contract can only be bought out
    (released for an upgrade, the cut fee paid) when he has never lived up to the deal:
    at least FA_BUYOUT_MIN_SEASONS seasons played on it with a record, and in most of the
    seasons on record he played at least FA_BUYOUT_UNDERPERFORM_MARGIN (a full star tier)
    below the rating he carried AND below the 3-star line (FO_RESIGN_MIN_RATING, the line
    a GM will not re-sign a walk-year player under). One bad season is not a reason ("has
    to be more than one season of underperforming"), and neither is a star playing like a
    good 4-star (owner, 2026-11-18): measured on prod seasons 11-14, the margin alone made
    11 of its 22 eligible players stars rated 88+; with the 3-star line, 1 of 12. The GM's
    history reaches back FO_PERF_HISTORY_SEASONS, so a longer deal is judged on its latest
    seasons."""
    from constants import (FA_BUYOUT_UNDERPERFORM_MARGIN, FA_BUYOUT_MIN_SEASONS,
                           FO_RESIGN_MIN_RATING)
    served = seasonsOnDeal(player)
    if served < int(FA_BUYOUT_MIN_SEASONS):
        return False
    pid = getattr(player, 'id', None)
    history = ((getattr(brain, 'performanceMap', None) or {}).get(pid) or []) if pid is not None else []
    onDeal = [(r, perf) for seasonNum, r, perf in history
              if season - served < int(seasonNum) <= season and r and perf]
    if len(onDeal) < int(FA_BUYOUT_MIN_SEASONS):
        return False
    under = sum(1 for r, perf in onDeal
                if float(r) - float(perf) >= float(FA_BUYOUT_UNDERPERFORM_MARGIN)
                and float(perf) < float(FO_RESIGN_MIN_RATING))
    return 2 * under > len(onDeal)


def upgradeBar(bar: float, room: float, cost: float, minimum: int) -> float:
    """The value a free agent must add over the starter he would replace, for a team with
    `room` Floobits a season to spend on an upgrade costing `cost` (his salary plus the cut
    fee, less the released player's salary). The GM's own bar (`bar`) while the deal takes
    a real share of the budget; falling as the team could pay for it many times over, to
    FA_RICH_BAR_FLOOR of the bar at FA_RICH_ROOM_MULT times (owner, 2026-11-17: rich teams
    sat on 20,000-130,000F Treasuries with full rosters while stars went unsigned). The
    bar only guards against churn the money would be better spent avoiding; a team with
    nothing else to spend on can take any real upgrade. Never below zero: an upgrade
    still has to be one. No finances (`room` infinite, the budget fails open) keeps the
    GM's bar."""
    from constants import FA_RICH_ROOM_MULT, FA_RICH_BAR_FLOOR
    if room == float('inf') or room <= 0:
        return bar
    ratio = float(room) / max(float(minimum), float(cost), 1.0)
    t = max(0.0, min(1.0, (ratio - 1.0) / max(1e-9, float(FA_RICH_ROOM_MULT) - 1.0)))
    return max(0.0, bar * (1.0 - t * (1.0 - float(FA_RICH_BAR_FLOOR))))


def lastCallOffer(ask: int, spend: float, minimum: int, openSlot: bool) -> int:
    """A team's last-call offer: what its budget can spend, never above his ask. For an
    OPEN slot never under the minimum: the fill step after the market signs someone into
    that slot at the minimum whatever the budget says (upkeep unpaid if it must), so the
    team can always offer this player the minimum instead."""
    offer = int(min(ask, spend)) if spend != float('inf') else int(ask)
    return max(offer, int(minimum)) if openSlot else offer


def lastCallComparable(salary: int, reference: float) -> int:
    """The salary a last-call deal counts at as a comparable contract. A deal signed near
    the minimum says what a leftover team could afford, not what he is worth, so it counts
    at no less than FA_LAST_CALL_FLOOR of his curve price (`reference`): prices still fall
    for players like him without collapsing."""
    from constants import FA_LAST_CALL_FLOOR
    return max(int(salary or 0), int(round(float(FA_LAST_CALL_FLOOR) * float(reference or 0))))


def walkAwayPrice(ask: int, value: float, nextValue: float, moneyWeight: float = 1.0) -> int:
    """The most a team pays: the asking salary, scaled up by how much better this player
    is than its next option (`FA_MAX_BID_EDGE`), never past `FA_MAX_BID_CAP` times it.

    ⚠️ MONEY COMPETES (owner, 2026-11-18). `moneyWeight` is what a Floobit is worth to
    this team, 1.0 while a deal takes a real share of its budget, down to
    FA_RICH_BAR_FLOOR for a team that could pay it many times over (`upgradeBar`, the
    same rule its upgrade bar uses). The premium over the ask is divided by it, so a rich
    team will pay up to four times the premium a poor one would, never past
    FA_RICH_MAX_BID_CAP times the ask. Before, every bid stopped at 1.4x whatever the
    Treasury, so above some balance every team bid the same ceiling and money bought
    nothing: payroll bound half the league and was free for the other half."""
    from constants import FA_RICH_MAX_BID_CAP
    edge = max(0.0, (value - nextValue) / max(1.0, abs(nextValue)))
    w = max(1e-3, min(1.0, float(moneyWeight)))
    cap = min(float(FA_RICH_MAX_BID_CAP), 1.0 + (float(FA_MAX_BID_CAP) - 1.0) / w)
    return int(round(ask * min(cap, 1.0 + FA_MAX_BID_EDGE * edge / w)))


# ─── The adapter: one signing period in a real league ────────────────────────────────────

def _teamStanding(teams, season: int, brain) -> tuple:
    """({teamId: recent success 0-1}, {teamId: Appeal 0-1}), each relative to the league."""
    def _recent(titles):
        n = 0
        for t in titles or []:
            try:
                s = int(str(t).split()[-1])
            except (ValueError, IndexError):
                continue
            if s > season - FA_HISTORY_SEASONS:
                n += 1
        return n

    raw, appeal = {}, {}
    for t in teams:
        stats = getattr(t, 'seasonTeamStats', None) or {}
        w, l = float(stats.get('wins', 0) or 0), float(stats.get('losses', 0) or 0)
        winPct = w / (w + l) if (w + l) else 0.5
        raw[t.id] = (3 * _recent(getattr(t, 'floosbowlChampionships', None))
                     + 2 * _recent(getattr(t, 'leagueChampionships', None))
                     + _recent(getattr(t, 'divisionTitles', None)) + 2 * winPct)
        try:
            appeal[t.id] = float(brain.teamAppeal(t))
        except Exception:
            appeal[t.id] = 0.0

    def _norm(d):
        lo, hi = min(d.values(), default=0), max(d.values(), default=0)
        return {k: ((v - lo) / (hi - lo) if hi > lo else 0.5) for k, v in d.items()}
    return _norm(raw), _norm(appeal)


def _room(team, payroll) -> float:
    """Floobits a season this team can add in new salary: the budget check
    (`payroll.maxAffordable`, facility upkeep counted) priced as one two-season deal.
    No finances (the budget fails open) means no limit."""
    tid = getattr(team, 'id', None)
    if not payroll.hasFinances(tid):
        return float('inf')
    income, upkeep = payroll.financesOf(tid)
    contracts = payroll.schedule(team)
    return max(0, payroll.maxAffordable(contracts, 2, payroll.balanceOf(tid), income, upkeep))


REASONS = {
    'hometown': 'returns to his hometown team',
    'winner': 'wants to win',
    'comfort': 'likes the facilities',
    'opportunity': 'jumps at the chance',
}


def runSigningPeriod(pm, teams: list, brain, season: int, freeAgencyOrder: list,
                     freeAgencyDict: dict, leagueHighlights: list) -> list:
    """Run the whole signing period on the live league. Returns events in the FA draft's
    shape ('pick', 'cut') plus 'market' lines for the log and feed. Rosters change in
    place; holes left at the end are the caller's to fill."""
    from managers import payroll
    from managers.playerManager import isCutProtected, signedThisOffseason, fanVerdict
    from managers.frontOfficeBrain import cutFeeFor
    from managers.facilitiesManager import chargeCutFee

    events = []
    rank = {}
    for i, t in enumerate(freeAgencyOrder or teams):
        rank[getattr(t, 'id', None)] = i
    for t in teams:
        rank.setdefault(t.id, len(rank))
        if getattr(t, '_draftFilledSlots', None) is None:
            t._draftFilledSlots = set()
    byId = {t.id: t for t in teams}
    success, comfort = _teamStanding(teams, season, brain)
    released = {t.id: set() for t in teams}        # players a team let go in this market
    asks = {}
    unsignedPasses = {}                            # passes a player has gone unsigned

    # ⚠️ A DECLINED RE-SIGN OFFER STAYS OPEN UNTIL THE MARKET CLOSES (owner, 2026-11-18).
    # A player who turned his team down used to lose that offer outright, and about half of
    # them ended on a minimum one-season deal elsewhere (one turned down 896F and signed for
    # 65F). Now his old team holds the slot and the salary (`_standingOffer`, set by the
    # re-sign step): another team must beat it on his score, salary plus pull, in any pass
    # or the last call, and if nobody does he takes it. Testing the market can only leave
    # him better off. ⚠️ Closing it after the first pass locked a player into a reduced
    # offer the later, cheaper passes or the last call would have beaten (an 86 QB took 90F
    # for three seasons after a quiet first pass).
    standing = {}                                  # playerId -> (team, slot, salary, score, term)
    for f in pm.freeAgents:
        so = getattr(f, '_standingOffer', None)
        team = byId.get((so or {}).get('teamId'))
        if not so or team is None or getattr(f, 'willRetire', False):
            continue
        taken = {v[1] for v in standing.values() if v[0] is team}
        slot = next((sl for sl in POS_SLOTS.get(f.position.value, ())
                     if team.rosterDict.get(sl) is None and sl not in taken), None)
        if slot is None:
            logger.info(f"FA market: the {team.name}'s offer to {f.name} lapses, no open slot")
            continue
        standing[f.id] = (team, slot, int(so['salary']), float(so['score']), int(so['term']))

    # The team's own prospect takes an open slot first when he beats the best free agent
    # it could sign there (`prospectTakesSlot`, unchanged from the FA draft).
    for team in teams:
        coach = getattr(team, 'coach', None)
        heldForOffer = {v[1] for v in standing.values() if v[0] is team}
        for posVal, slots in POS_SLOTS.items():
            for slot in slots:
                if team.rosterDict.get(slot) is not None or slot in heldForOffer:
                    continue                    # filled, or held for a standing offer
                pros = [p for p in (getattr(team, 'prospects', None) or [])
                        if getattr(p, 'is_prospect', False) and p.position.value == posVal]
                if not pros:
                    continue
                # The prospect the team plan has taking over keeps the slot (docs/TEAM_PLAN.md).
                from managers.playerManager import PlayerManager
                committed = PlayerManager.committedProspect(pm, team, pros)
                best = committed or max(pros, key=lambda p: brain.seasonRating(p, coach, team))
                fas = [f for f in pm.freeAgents if f.position.value == posVal
                       and not getattr(f, 'willRetire', False)]
                bestFa = max(fas, key=lambda f: brain.decisionValue(f, coach, team=team), default=None)
                try:
                    takes = committed is not None or brain.prospectTakesSlot(best, bestFa, coach, team)
                except Exception:
                    takes = bestFa is None
                if takes:
                    pm._promoteProspectIntoSlot(team, best, slot, freeAgencyDict,
                                                leagueHighlights, events)

    def sign(team, f, slot, salary, term, releaseId, passLabel, motive, pullValue, ask):
        """Sign `f` into `slot` (releasing `releaseId` there first, cut fee charged). False,
        and nothing changed, if the fee cannot be paid or the slot is not free."""
        teamAbbr = getattr(team, 'abbr', team.name[:3].upper())
        releasedName = None
        if releaseId is not None:
            inc = team.rosterDict.get(slot)
            if inc is not None and inc.id == releaseId:
                fee = int(cutFeeFor(inc))
                if not chargeCutFee(team.id, fee):
                    logger.info(f"FA market: {team.name} cannot pay the {fee}F cut fee to "
                                f"release {inc.name}; {f.name} stays on the market")
                    return False
                faLists = {k: [p for p in pm.freeAgents if p.position.value == v]
                           for k, v in (('qb', 1), ('rb', 2), ('wr', 3), ('te', 4), ('k', 5))}
                pm.releasePlayerToFreeAgency(inc, team, faLists)
                inc.termRemaining = 0
                released[team.id].add(inc.id)
                releasedName = inc.name
                events.append({'type': 'cut', 'team': team.name, 'teamAbbr': teamAbbr,
                               'playerId': inc.id, 'player': inc.name,
                               'position': inc.position.name,
                               'rating': round(getattr(inc, 'playerRating', 0), 1),
                               'tier': getattr(getattr(inc, 'playerTier', None), 'name', ''),
                               'slot': slot, 'forPlayer': f.name, 'fee': fee})
        if team.rosterDict.get(slot) is not None:
            logger.warning(f"FA market: {team.name} {slot} not free for {f.name}; skipped")
            return False
        wasHome = getattr(f, 'previousTeam', None) == team.name
        if f in pm.freeAgents:
            pm.freeAgents.remove(f)
        f.team = team
        f.freeAgentYears = 0
        team.rosterDict[slot] = f
        team._draftFilledSlots.add(slot)
        team.assignPlayerNumber(f)
        f.term = int(term)
        f.termRemaining = f.term
        f.salary = int(salary) if payroll.salariesActive() else 0
        # A comparable contract, measured against his CURVE price (85% of it for an
        # 'opportunity' player, who takes that by choice), so prices move both ways: a
        # bidding war pushes players like him up, a star who only signs at a reduced price
        # pulls them down. The shrink toward 1.0 in `payroll.marketRate` anchors it to the
        # curve, so it cannot run away in either direction.
        reference = payroll.baseAskingSalary(f) * (FA_OPPORTUNITY_ASK if motive == 'opportunity' else 1.0)
        if passLabel != 'standing offer':      # a re-sign, which records no comparable
            counted = lastCallComparable(f.salary, reference) if passLabel == 'last call' else f.salary
            payroll.recordContract(f, counted, 'lastcall' if passLabel == 'last call' else 'market',
                                   season, ask=reference)
        if passLabel == 'last call':
            reason = 'one-season deal'
        elif passLabel == 'standing offer':
            reason = 'nobody beat his old offer'
        else:
            reason = REASONS[motive] if pullValue > 0 or motive == 'opportunity' else 'for the money'
        freeAgencyDict[f"{team.name}_{f.name}"] = {
            'name': f.name, 'pos': f.position.name, 'rating': f.attributes.skillRating,
            'tier': f.playerTier.value, 'term': f.term,
            'previousTeam': getattr(f, 'previousTeam', 'Rookie'), 'roster': 'Starting'}
        text = (f"{f.name} ({f.position.name}) {'re-signs with' if wasHome else 'signs with'} "
                f"the {team.name}, {f.term} season(s) at {f.salary}F: {reason}")
        leagueHighlights.insert(0, {'event': {'text': text}})
        events.append({'type': 'pick', 'team': team.name, 'teamAbbr': teamAbbr,
                       'playerId': f.id, 'player': f.name, 'position': f.position.name,
                       'rating': round(f.playerRating, 1), 'tier': f.playerTier.name,
                       'slot': slot, 'salary': f.salary, 'motive': motive,
                       'reason': reason, 'isResign': wasHome, 'market': True})
        logger.info(f"FA market {passLabel}: {text}")
        logger.info("FA market signing: " + json.dumps({
            'season': season, 'pass': passLabel, 'team': teamAbbr, 'playerId': f.id, 'player': f.name,
            'position': f.position.name, 'rating': round(f.playerRating, 1), 'motive': motive,
            'ask': int(ask), 'salary': f.salary, 'term': f.term, 'reason': reason,
            'returning': wasHome, 'released': releasedName}))
        return True

    for passNo in range(1, max(1, FA_MARKET_ROUNDS) + 1):
        pool = [f for f in pm.freeAgents if not getattr(f, 'willRetire', False)
                and getattr(f, 'id', None) is not None]
        if not pool:
            break
        # Re-priced every pass: the curve price times the market rate of comparable
        # contracts, which this market's own signings have just moved (an overpay raises
        # the players like him), less what he has dropped for going unsigned.
        for f in pool:
            asks[f.id] = max(payroll.minimumSalary(), int(round(
                payroll.askingSalary(f) * (1.0 - FA_ASK_DECAY) ** unsignedPasses.get(f.id, 0))))
        motives = {f.id: motiveOf(f) for f in pool}
        poolById = {f.id: f for f in pool}

        def pull(pid, tid):
            f = poolById[pid]
            return motivePull(motives[pid], asks[pid],
                              isHome=getattr(f, 'homeTeamId', None) == tid,
                              success=success.get(tid, 0.5), comfort=comfort.get(tid, 0.5)) \
                + loyaltyPull(f, tid, asks[pid])

        wants, wid = [], 0
        room = {}
        holding = {}                               # teamId -> {slot: salary} it is holding
        for pid, (t, sl, sal, _score, _term) in standing.items():
            holding.setdefault(t.id, {})[sl] = sal
        for team in teams:
            coach = getattr(team, 'coach', None)
            heldHere = holding.get(team.id, {})
            room[team.id] = _room(team, payroll) - sum(heldHere.values())
            values = {}

            def value(p):
                # A free agent is priced over the contract he would sign (owner,
                # 2026-11-01): his average projected value across its seasons. A
                # starter is valued on next season, and the keep-or-replace standing
                # (`starterStanding`) carries his decline over the horizon.
                if p.id not in values:
                    if p.id in poolById:
                        values[p.id] = float(brain.contractValue(
                            p, payroll.contractTerm(pm, p, season), coach, team=team))
                    else:
                        values[p.id] = float(brain.decisionValue(p, coach, team=team))
                return values[p.id]

            drafts = []

            def eligible(f):
                if f.id in released[team.id]:
                    return False            # not back the same offseason he was let go
                if f.id in standing and standing[f.id][0] is team:
                    return False            # its offer to him already stands
                if (getattr(f, 'previousTeam', None) == team.name and fanVerdict(f) == 'walk'):
                    return False            # his own fans wanted him gone
                return True

            for posVal, slots in POS_SLOTS.items():
                fas = sorted((f for f in pool if f.position.value == posVal and eligible(f)),
                             key=value, reverse=True)
                if not fas:
                    continue
                pros = [p for p in (getattr(team, 'prospects', None) or [])
                        if getattr(p, 'is_prospect', False) and p.position.value == posVal]
                for slot in slots:
                    inc = team.rosterDict.get(slot)
                    if slot in heldHere:
                        continue                # held for a standing re-sign offer
                    if inc is None:
                        # An open slot: anyone, best first. Signed over the team's own
                        # prospect, the deal covers the seasons left on his window.
                        # ⚠️ The window caps a free agent's deal only while the team
                        # expects the prospect to catch him by then
                        # (`brain.prospectWindowTerm`): a star signs his own deal.
                        cands = fas[:FA_LIST_LENGTH]
                        term = {}
                        if pros:
                            best = max(pros, key=lambda p: brain.seasonRating(p, coach, team))
                            for f in cands:
                                t = brain.prospectWindowTerm(best, f, coach, team)
                                if t:
                                    term[f.id] = int(t)
                        baseline, release, relSal, relFee = None, None, 0, 0
                    else:
                        # An upgrade: never anyone signed or re-signed this offseason,
                        # filled in this market, or cut-protected.
                        if (slot in team._draftFilledSlots or signedThisOffseason(inc)
                                or isCutProtected(inc, season)
                                or not buyoutAllowed(brain, inc, season)):
                            continue
                        baseline = value(inc) + float(brain.starterStanding(inc, team, coach))
                        bar = (getattr(pm, '_faCutBars', None) or {}).get(team.id, 6.0)
                        term, release, relSal = {}, inc.id, payroll.salaryOf(inc)
                        relFee = int(cutFeeFor(inc))
                        cands = [f for f in fas if value(f) - baseline >= upgradeBar(
                            bar, room[team.id], asks[f.id] - relSal + relFee,
                            payroll.minimumSalary())][:FA_LIST_LENGTH]
                    if not cands:
                        continue
                    if baseline is None:
                        # Skipping an open slot leaves it to the fill step after the market,
                        # which signs the cheapest player left: that is what a signing beats.
                        cheapest = min(fas, key=lambda f: asks[f.id])
                        floor = value(cheapest)
                    drafts.append({'slot': slot, 'posVal': posVal, 'cands': cands, 'term': term,
                                   'release': release, 'relSal': relSal, 'relFee': relFee,
                                   'base': baseline if baseline is not None else floor,
                                   'open': baseline is None})

            # THE ROSTER PLAN: one option per slot, the most gain that fits the budget once
            # every open slot has its minimum held back.
            if drafts:
                minimum = payroll.minimumSalary()
                openSlots = sum(1 for s in SLOTS if team.rosterDict.get(s) is None and s not in heldHere)
                budget = room[team.id] - minimum * openSlots

                def costOf(d, f, salary):
                    if d['open']:
                        return salary - minimum
                    return salary - d['relSal'] + d['relFee']

                plan = planRoster([[(f.id, value(f) - d['base'], costOf(d, f, asks[f.id])) for f in d['cands']]
                                   for d in drafts], budget)
                slack = budget - sum(c for _p, c in plan)
                logger.info("FA market plan: " + json.dumps({
                    'season': season, 'pass': passNo, 'team': getattr(team, 'abbr', team.name),
                    'budget': None if budget == float('inf') else int(budget),
                    'slots': [{'slot': d['slot'], 'upgrade': not d['open'],
                               'target': poolById[t].name if t is not None else None,
                               'cost': int(c)} for d, (t, c) in zip(drafts, plan)]}))
                for d, (target, plannedCost) in zip(drafts, plan):
                    # This slot may spend what the plan gave it plus whatever no slot was
                    # planned to use; never what the team's other slots were planned to.
                    avail = plannedCost + slack
                    byValue = d['cands']
                    ranked = []
                    for i, f in enumerate(byValue):
                        nxt = value(byValue[i + 1]) if i + 1 < len(byValue) else d['base']
                        walk = walkAwayPrice(asks[f.id], value(f), nxt, moneyWeight=upgradeBar(
                            1.0, room[team.id], costOf(d, f, asks[f.id]), minimum))
                        cap = asks[f.id] + (avail - costOf(d, f, asks[f.id]))
                        floorAsk = asks[f.id] * (FA_OPPORTUNITY_ASK if motives[f.id] == 'opportunity' else 1.0)
                        maxBid = int(min(walk, cap)) if cap != float('inf') else walk
                        gain = value(f) - d['base']
                        if gain <= 0 or maxBid < floorAsk:
                            continue
                        ranked.append((f.id, maxBid, gain / max(1.0, costOf(d, f, asks[f.id]))))
                    # The planned target first, then the rest by value per Floobit.
                    ranked.sort(key=lambda r: (r[0] != target, -r[2]))
                    if not ranked:
                        continue
                    wants.append(Want(wid=wid, teamId=team.id, slot=d['slot'], posVal=d['posVal'],
                                      candidates=[(pid, mb) for pid, mb, _r in ranked],
                                      release=d['release'], releaseSalary=d['relSal'],
                                      releaseFee=d['relFee'], terms=d['term']))
                    wid += 1

        floors = {pid: v[3] for pid, v in standing.items()}
        signings, offers = resolve(asks, motives, wants, rank, pull, room, floors=floors)
        for e in offers:
            f = poolById[e['player']]
            t = byId[e['team']]
            line = (f"{t.name} {'outbid the ' + byId[e['over']].name + ' for' if e['over'] else 'offered'} "
                    f"{f.name} ({f.position.name}, {round(f.playerRating)}): {e['salary']}F")
            events.append({'type': 'market', 'team': t.name, 'teamAbbr': getattr(t, 'abbr', ''),
                           'player': f.name, 'playerId': f.id, 'salary': e['salary'],
                           'over': byId[e['over']].name if e['over'] else None, 'text': line})
            # One structured line per offer, so a run can be read back offer by offer.
            logger.info("FA market offer: " + json.dumps({
                'season': season, 'pass': passNo, 'team': getattr(t, 'abbr', t.name), 'playerId': f.id,
                'player': f.name, 'position': f.position.name, 'rating': round(f.playerRating, 1),
                'motive': motives[f.id], 'ask': asks[f.id], 'salary': e['salary'],
                'over': getattr(byId[e['over']], 'abbr', None) if e['over'] else None}))
        # ⚠️ NO EARLY EXIT ON A QUIET PASS. It used to stop at the first pass with no
        # signings, before the decay below ran, so a star too dear in pass 1 never got the
        # cheaper passes and sat unsigned (a 96 kicker and a 94 QB, synthetic-fan run).

        byWid = {w.wid: w for w in wants}
        for pid, (wantId, salary) in sorted(signings.items(), key=lambda kv: rank.get(byWid[kv[1][0]].teamId, 0)):
            w = byWid[wantId]
            team, f = byId[w.teamId], poolById[pid]
            sign(team, f, w.slot, salary, w.terms.get(pid) or payroll.contractTerm(pm, f, season), w.release,
                 passNo, motives[pid], pull(pid, team.id), asks[pid])
        signedIds = set(signings)
        # Signed elsewhere: his old team's slot and money are free for the next pass.
        standing = {pid: v for pid, v in standing.items() if pid not in signedIds}
        for f in pool:
            if f.id not in signedIds:
                unsignedPasses[f.id] = unsignedPasses.get(f.id, 0) + 1
        logger.info(f"FA market pass {passNo}: {len(signings)} signing(s), {len(offers)} offer(s)")
    # THE LAST CALL (owner, 2026-11-01: "we really need to fix the problem of high skill
    # players not getting signed. we cant just have rosters get filled with cheap mid
    # talent"). Every unsigned player rated FA_LAST_CALL_MIN_RATING or more, best first, gets
    # a one-season offer from each team with a hole at his position or that he would
    # upgrade (the market's own rules: the GM's bar, nobody signed this offseason, no
    # protected player, the cut fee), at what its budget can spend after holding a minimum
    # salary back for its other open slots, never above his ask. A team with an open slot
    # can always offer the minimum: the fill step after the market signs someone into that
    # slot at the minimum anyway (2026-11-17: on a prod snapshot, 5-7 players rated 84+ went
    # unsigned by the third salaried offseason while fanless teams with open slots, ~0F of
    # room, filled them with ~65-rated players). He takes the best offer by salary plus his
    # pull rather than sit out a season, an exact tie to the worse team. Next offseason he
    # is back at his full price.
    from constants import FA_LAST_CALL_ENABLED, FA_LAST_CALL_MIN_RATING
    if FA_LAST_CALL_ENABLED:
        minimum = payroll.minimumSalary()
        lcValues = {}

        def lcValue(team, p):
            key = (team.id, p.id)
            if key not in lcValues:
                lcValues[key] = float(brain.decisionValue(p, getattr(team, 'coach', None), team=team))
            return lcValues[key]

        leftovers = sorted((f for f in pm.freeAgents if not getattr(f, 'willRetire', False)
                            and getattr(f, 'id', None) is not None
                            and float(getattr(f, 'playerRating', 0) or 0) >= FA_LAST_CALL_MIN_RATING),
                           key=lambda f: -float(f.playerRating))
        for f in leftovers:
            ask = payroll.askingSalary(f)
            # He takes the best offer rather than sit out a season, down to the minimum.
            floor = minimum
            motive = motiveOf(f)
            best = None
            why = {'released': 0, 'noSlot': 0, 'belowBar': 0, 'belowFloor': 0, 'offers': 0}
            bestShort = None
            heldSlots = {}                      # slots held for standing offers, by team
            for pid2, (t2, sl2, *_rest) in standing.items():
                heldSlots.setdefault(t2.id, set()).add(sl2)
            for team in teams:
                if f.id in released[team.id] or (
                        getattr(f, 'previousTeam', None) == team.name and fanVerdict(f) == 'walk'):
                    why['released'] += 1
                    continue
                if f.id in standing and standing[f.id][0] is team:
                    continue                    # its standing offer is his fallback below
                slots = POS_SLOTS[f.position.value]
                openHere = [sl for sl in slots if team.rosterDict.get(sl) is None
                            and sl not in heldSlots.get(team.id, ())]
                coach = getattr(team, 'coach', None)
                if openHere:
                    slot, releaseId, relSal, fee = openHere[0], None, 0, 0
                else:
                    held = [(sl, team.rosterDict.get(sl)) for sl in slots
                            if sl not in team._draftFilledSlots
                            and not signedThisOffseason(team.rosterDict.get(sl))
                            and not isCutProtected(team.rosterDict.get(sl), season)
                            and buyoutAllowed(brain, team.rosterDict.get(sl), season)]
                    if not held:
                        why['noSlot'] += 1
                        continue
                    slot, inc = min(held, key=lambda h: lcValue(team, h[1]))
                    baseline = lcValue(team, inc) + float(brain.starterStanding(inc, team, coach))
                    bar = (getattr(pm, '_faCutBars', None) or {}).get(team.id, 6.0)
                    releaseId, relSal, fee = inc.id, payroll.salaryOf(inc), int(cutFeeFor(inc))
                    if lcValue(team, f) - baseline < upgradeBar(
                            bar, _room(team, payroll), ask - relSal + fee, minimum):
                        why['belowBar'] += 1
                        continue
                otherOpen = sum(1 for sl in SLOTS if team.rosterDict.get(sl) is None) - (1 if releaseId is None else 0)
                spend = _room(team, payroll) - minimum * max(0, otherOpen) + (relSal - fee if releaseId else 0)
                offer = lastCallOffer(ask, spend, minimum, openSlot=releaseId is None)
                if offer < floor:
                    why['belowFloor'] += 1
                    if bestShort is None or offer > bestShort:
                        bestShort = offer
                    continue
                why['offers'] += 1
                p = teamPull(f, team, ask, (success, comfort))
                key = (offer + p, -rank.get(team.id, 0))
                if best is None or key > best[0]:
                    best = (key, team, slot, offer, releaseId, p)
            logger.info("FA last call: " + json.dumps({
                'season': season, 'playerId': f.id, 'player': f.name, 'position': f.position.name,
                'rating': round(float(f.playerRating), 1), 'ask': int(ask), 'floor': int(floor),
                'bestShortOffer': bestShort, 'signed': best is not None, **why}))
            if best is not None and f.id in standing and best[0][0] <= standing[f.id][3]:
                best = None                      # his old team's offer is still the best
            if best is not None:
                _key, team, slot, offer, releaseId, p = best
                if sign(team, f, slot, offer, 1, releaseId, 'last call', motive, p, ask):
                    standing.pop(f.id, None)

    # Nobody beat his old team's standing offer: he takes it.
    for pid, (t, sl, sal, _score, term) in list(standing.items()):
        f = next((x for x in pm.freeAgents if getattr(x, 'id', None) == pid), None)
        if f is None:
            continue
        ask = payroll.askingSalary(f)
        sign(t, f, sl, sal, term, None, 'standing offer', motiveOf(f),
             teamPull(f, t, ask, (success, comfort)), ask)
    # Whoever the market could not place keeps the price he fell to for the hole-filling
    # step that follows (`payroll.askingSalary` honors `_marketAsk`), instead of jumping
    # back to his full price: a star nobody could afford signs cheaper rather than sitting.
    for f in pm.freeAgents:
        if getattr(f, 'id', None) in unsignedPasses:
            f._marketAsk = max(payroll.minimumSalary(), int(round(
                payroll.askingSalary(f) * (1.0 - FA_ASK_DECAY) ** unsignedPasses[f.id])))
    return events
