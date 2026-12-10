"""Payroll: player salaries paid from the team Treasury (docs/TREASURY_PAYROLL_PLAN.md §5).

A contract carries a salary in Floobits a season, LOCKED when it is signed and paid at
every offseason payment run for the contract's term (`facilitiesManager.applyPaymentRun`
pays payroll before upkeep). Salary 0 means no salary: contracts signed before payroll
shipped are grandfathered, and so are the rosters a fresh league is created with.

The asking salary is share-denominated at signing, so new contracts track the league's
income, and convex in rating, so each point of roster quality costs more than the last.
That convexity is the main source of diminishing returns on money (G1).

⚠️ `player.salary` MEANS SOMETHING ONLY WHILE THE PLAYER IS ROSTERED. A player who walks
or is cut keeps the number until his next contract stamps a new one; everything that
reads payroll sums ROSTERED players, and the API shows a salary only for them.
"""
import logging

from constants import (POSITION_VALUE, SALARY_ENABLED, SALARIES_CHARGE_ENABLED, SALARY_MIN_SHARES, SALARY_FLOOR_RATING,
                       SALARY_TOP_SHARES, SALARY_EXPONENT, SALARY_PROSPECT_FRACTION)

from logger_config import get_logger
logger = get_logger('floosball.payroll')

ROSTER_SLOTS = ('qb', 'rb', 'wr1', 'wr2', 'te', 'k')

# The share unit new contracts are priced against. Set by the season manager at season
# start (last season's faucet, what everything in-season is priced against) and at
# offseason start (the season just finished, which next season is priced against).
_shareUnit = None


def setShareUnit(value: float) -> None:
    global _shareUnit
    _shareUnit = float(value) if value else None


def shareUnit() -> float:
    """The share unit for a signing made now. Falls back to the facility floor when the
    season manager has not set one (tests, tools), never to zero: a zero share unit
    would make every contract free."""
    if _shareUnit:
        return _shareUnit
    from constants import FACILITY_SHARE_UNIT_FLOOR
    return float(FACILITY_SHARE_UNIT_FLOOR)


def _positionKey(player) -> str:
    pos = getattr(player, 'position', None)
    return getattr(pos, 'name', None) or str(pos or '')


def salaryShares(rating: float, positionKey: str) -> float:
    """Asking salary in shares for a player of this rating at this position.

    minimum + top x position value x ((rating - floor) / (100 - floor)) ** exponent.
    The position term is the GM's own `POSITION_VALUE`, so a kicker asks what a kicker
    is worth to a team rather than a quarterback's price. The minimum is not scaled:
    it is the floor every roster spot costs.
    """
    span = max(1.0, 100.0 - float(SALARY_FLOOR_RATING))
    x = max(0.0, min(1.0, (float(rating or 0) - float(SALARY_FLOOR_RATING)) / span))
    posScale = float(POSITION_VALUE.get(positionKey, 1.0))
    return float(SALARY_MIN_SHARES) + float(SALARY_TOP_SHARES) * posScale * (x ** float(SALARY_EXPONENT))


def leagueBaseline(unit: float = None) -> int:
    """What the league pays every team at season start (docs/TREASURY_PAYROLL_PLAN.md §9,
    decision 7). Flat for every team, so every Floobit a fan brings lands on top. With
    payroll on it is share-denominated (`FUNDING_BASELINE_SHARES`), sized to a
    minimum-salary roster plus a modest facility set, and never under the old flat
    `FUNDING_BASELINE_PER_TEAM`."""
    from constants import FUNDING_BASELINE_PER_TEAM, FUNDING_BASELINE_SHARES
    flat = int(FUNDING_BASELINE_PER_TEAM)
    if not SALARY_ENABLED:
        return flat
    return max(flat, int(round(float(FUNDING_BASELINE_SHARES) * float(unit or shareUnit()))))


def minimumSalary(unit: float = None) -> int:
    """What the cheapest roster spot costs a season (G6: the league baseline covers six)."""
    return max(1, int(round(float(SALARY_MIN_SHARES) * float(unit or shareUnit()))))


def baseAskingSalary(player, unit: float = None) -> int:
    """The curve price alone: what the asking salary would be with no comparables."""
    unit = float(unit or shareUnit())
    shares = salaryShares(getattr(player, 'playerRating', 0) or 0, _positionKey(player))
    return max(minimumSalary(unit), int(round(shares * unit)))


def askingSalary(player, unit: float = None, prospect: bool = False) -> int:
    """The salary this player asks for a contract signed now, in Floobits a season: the
    curve price times the market rate of comparable contracts (`marketRate`).

    A prospect promoted onto the roster signs a cheap deal (`SALARY_PROSPECT_FRACTION`
    of the curve price, never under the minimum, comparables ignored): the draft stays the
    poor team's route to talent.

    `player._marketAsk`, set by the free agency market for a player it could not place,
    caps the ask for the rest of that FA step, so the hole-filling step after it signs him
    at the price he had fallen to rather than his full price.
    """
    base = baseAskingSalary(player, unit)
    minimum = minimumSalary(unit)
    if prospect:
        return max(minimum, int(round(base * float(SALARY_PROSPECT_FRACTION))))
    ask = int(round(base * marketRate(_positionKey(player), getattr(player, 'playerRating', 0) or 0)))
    capped = getattr(player, '_marketAsk', None)
    if capped is not None:
        ask = min(ask, int(capped))
    return max(minimum, ask)


# ─── Comparable contracts (owner, 2026-11-01) ───────────────────────────────────────────
#
# "if a player signs for that high of a price, shouldnt that drive prices for other players?
# ... contracts are based on what a comparable player recently received. this should be an
# incentive to not overspend because that will make players more expensive"
#
# Every free agency market signing (and last-call deal) records its PREMIUM: the salary over
# the player's CURVE price (85% of it for an 'opportunity' player, who takes that by choice).
# The market rate is 1 plus the recency- and rating-weighted average premium of recent
# comparables, shrunk toward 1.0 by `FA_COMP_PRIOR` contracts at the curve price, and capped.
# It moves BOTH WAYS (owner, 2026-11-01): a bidding war pushes players like him up; a star who
# only signs late at a reduced price, or on a last-call deal, pulls them down, so prices settle
# where good players actually sign. ⚠️ It does not compound: it is an AVERAGE of recent
# contracts against the curve, shrunk toward the curve, so with no new signal it returns to
# the curve as contracts age out. (An earlier version measured against the curve while
# counting hometown discounts, opportunity deals and fill signings, every one of them below
# the curve, and drifted down every offseason; those personal discounts are not recorded or
# are normalized out.) Re-signs and hole fills are not recorded.
#
# Kept in memory as (season, position, rating, premium): loaded from `contract_signings` at
# the safe points the season manager already reads finances (`_refreshPayrollFinances`),
# appended live, written back after the FA step. ⚠️ NEVER a database read inside a signing:
# those run inside other open writes, and SQLite has one writer. Not loaded means no
# comparables, a market rate of 1.0.

_comps = []            # [(season, position, rating, premium)]
_compSeason = 0
_pendingContracts = []


def marketRate(positionKey: str, rating: float) -> float:
    """1 plus the weighted average premium recent comparable contracts paid over their ask,
    shrunk toward 1.0 by `FA_COMP_PRIOR` contracts at exactly the ask, and capped."""
    from constants import (FA_COMP_RECENCY, FA_COMP_RATING_WINDOW, FA_COMP_PRIOR,
                           FA_COMP_MIN, FA_COMP_MAX)
    num, den = 0.0, float(FA_COMP_PRIOR)
    for season, pos, r, premium in _comps:
        if pos != positionKey:
            continue
        near = 1.0 - abs(float(rating) - float(r)) / float(FA_COMP_RATING_WINDOW)
        if near <= 0:
            continue
        w = near * float(FA_COMP_RECENCY) ** max(0, _compSeason - season)
        num += w * (premium - 1.0)
        den += w
    return max(float(FA_COMP_MIN), min(float(FA_COMP_MAX), 1.0 + num / den))


def recordContract(player, salary: int, kind: str, season: int, ask: float = None) -> None:
    """A market contract was signed: its premium over `ask` counts as a comparable."""
    global _compSeason
    if not salariesActive() or not salary or not ask:
        return
    premium = float(salary) / max(1.0, float(ask))
    pos, rating = _positionKey(player), float(getattr(player, 'playerRating', 0) or 0)
    _compSeason = max(_compSeason, int(season or 0))
    _comps.append((int(season or 0), pos, rating, premium))
    _pendingContracts.append({'season': int(season or 0), 'player_id': getattr(player, 'id', None),
                              'position': pos, 'rating': rating, 'salary': int(salary),
                              'ask': int(round(ask)), 'premium': premium, 'kind': kind})


def flushContracts() -> int:
    """Write the contracts recorded since the last flush. Call where no write is open."""
    global _pendingContracts
    if not _pendingContracts:
        return 0
    rows, _pendingContracts = _pendingContracts, []
    try:
        from database.connection import get_session
        from database.models import ContractSigning
        session = get_session()
        try:
            session.add_all([ContractSigning(**r) for r in rows])
            session.commit()
        finally:
            session.close()
        return len(rows)
    except Exception as e:
        logger.warning(f"Payroll: could not save {len(rows)} contract(s): {e}")
        return 0


def loadContracts(season: int) -> None:
    """Load the comparables for an offseason running under `season` (its own contracts
    and the ones before it within `FA_COMP_SEASONS`). Flushes first so nothing recorded is
    lost. Call where no write is open."""
    global _comps, _compSeason
    from constants import FA_COMP_SEASONS
    flushContracts()
    try:
        from database.connection import get_session
        from database.models import ContractSigning
        session = get_session()
        try:
            rows = (session.query(ContractSigning)
                    .filter(ContractSigning.season > int(season) - int(FA_COMP_SEASONS),
                            ContractSigning.season <= int(season)).all())
            _comps = [(r.season, r.position, float(r.rating), float(r.premium)) for r in rows]
            _compSeason = int(season)
        finally:
            session.close()
    except Exception as e:
        logger.warning(f"Payroll: could not load comparable contracts: {e}")


# ─── When salaries start (owner, 2026-11-01) ───────────────────────────────────────────
#
# Salaries are charged only after the new funding (the share-denominated league baseline,
# gate revenue and the donation match) has run through one full season, so Treasuries are
# not still the old flat-baseline balances the first time payroll is due. The first season
# that creates its funding records under this code is stamped FIRST_FUNDED_KEY; its season
# end stamps SALARIES_FROM_KEY, and from that offseason on contracts carry a salary, the
# budget applies, the season-end check can cut and the re-sign limit comes off.
# `SALARY_ENABLED` stays the feature flag: the league baseline is share-denominated from
# the first funded season, since building Treasuries is that season's whole point.

FIRST_FUNDED_KEY = 'treasury_first_funded_season'
SALARIES_FROM_KEY = 'salaries_start_season'
_activeCache = (0.0, None)


def _readSetting(key):
    from database.connection import get_session
    from database.models import AppSetting
    session = get_session()
    try:
        row = session.query(AppSetting).filter_by(key=key).first()
        return row.value if row else None
    finally:
        session.close()


def salariesActive() -> bool:
    """Whether contracts carry salaries yet. Cached for a few seconds: an FA draft asks
    this for every signing. ⚠️ FAILS CLOSED to "not yet" when the setting cannot be read,
    which is the pre-payroll behavior every path already handles."""
    global _activeCache
    if not (SALARY_ENABLED and SALARIES_CHARGE_ENABLED):
        return False
    import time
    at, value = _activeCache
    if value is not None and time.time() - at < 5.0:
        return value
    try:
        value = _readSetting(SALARIES_FROM_KEY) is not None
    except Exception:
        value = False
    _activeCache = (time.time(), value)
    return value


def resignLimitActive() -> bool:
    """Whether the per-offseason re-sign limit (RESIGN_LIMIT_PER_OFFSEASON) applies. It
    does until salaries start; then the budget limits retention instead (owner,
    2026-11-18: "the limiting factor is now salaries"). The one definition: the re-sign
    step, the Front Office desk and the trade market all read it."""
    from constants import RESIGN_LIMIT_ENABLED
    return bool(RESIGN_LIMIT_ENABLED) and not salariesActive()


def resetSalariesActiveCache() -> None:
    global _activeCache
    _activeCache = (0.0, None)


def markFundedSeasonStarted(season: int, session) -> None:
    """A season created its funding records under this code. Only the first is kept.

    ⚠️ WRITES ON THE CALLER'S SESSION, which commits. The caller
    (`_initializeTeamFunding`) holds an open write, and SQLite has one writer: a second
    session here waits out the 30s busy_timeout and fails "database is locked" (measured on
    the first run), which also freezes the event loop the API shares."""
    if not (SALARY_ENABLED and SALARIES_CHARGE_ENABLED):
        return
    from database.models import AppSetting
    if session.query(AppSetting).filter_by(key=FIRST_FUNDED_KEY).first() is None:
        session.add(AppSetting(key=FIRST_FUNDED_KEY, value=str(int(season))))
        session.flush()
        logger.info(f"Payroll: season {season} is the first funded season; salaries start at its end")


def markSalariesStartIfDue(completedSeason: int) -> bool:
    """Season end: once the first funded season has been played through, salaries start.
    Returns True the moment they do."""
    if not (SALARY_ENABLED and SALARIES_CHARGE_ENABLED) or _readSetting(SALARIES_FROM_KEY) is not None:
        return False
    first = _readSetting(FIRST_FUNDED_KEY)
    if first is None or int(completedSeason) < int(first):
        return False
    from game_rules import _writeAppSetting
    _writeAppSetting(SALARIES_FROM_KEY, str(int(completedSeason)))
    resetSalariesActiveCache()
    logger.info(f"Payroll: salaries start this offseason (after season {completedSeason})")
    return True


# ─── The one-time Treasury reset (owner, 2026-11-18) ─────────────────────────────────────
#
# "a one time re-distribution to sort of reset treasuries. the richest teams should still
# stay the richest but the unfunded teams should have funds to play with now." Treasuries
# built up before payroll existed (measured on the season-15 snapshot: nine teams held
# 23,000-109,000F, sixteen held the ~1,500F baseline), and once salaries start, the
# baseline teams spend 55-60% of everything they have on payroll while the rich teams
# spend 1-2%. Once, at the season end where salaries start, before that offseason's
# re-signs: every team above a reserve pays a share of what it holds above it, and the
# pot is split equally among the teams below the reserve.

TREASURY_RESET_KEY = 'treasury_reset_season'


def payrollAheadEstimate(team) -> int:
    """At the payment run: what next season's payroll is likely to be. A contract that
    runs past this season counts at its salary; a slot whose contract ends after this
    season (or is empty) counts at the asking salary of the player in it, the price of
    keeping or replacing him."""
    roster = getattr(team, 'rosterDict', None) or {}
    total = 0
    for slot in ROSTER_SLOTS:
        p = roster.get(slot)
        if p is None:
            total += minimumSalary()
        elif int(getattr(p, 'termRemaining', 0) or 0) >= 2:
            total += salaryOf(p)
        else:
            total += int(askingSalary(p))
    return total + retainedOwed(getattr(team, 'id', None))


def sustainInputs(team) -> dict:
    """`income` and `payrollAhead` for the payment run's build rule
    (`facilitiesManager.resolvePaymentRun`), or nothing before salaries or without
    finances (the run then builds whatever the money reaches, as it always did)."""
    tid = getattr(team, 'id', None)
    if not salariesActive() or not hasFinances(tid):
        return {}
    try:
        income, _upkeep = financesOf(tid)
        return {'income': float(income), 'payrollAhead': float(payrollAheadEstimate(team))}
    except Exception:
        return {}


def planTreasuryReset(balances: dict, reserve: float, rate: float) -> dict:
    """PURE. {teamId: balance} -> {teamId: change}. Donors (above `reserve`) pay `rate`
    of what they hold above it; recipients (below it) share the pot equally. The order of
    balances never changes: the levy is proportional above one line and the grant is
    equal, and the grant is capped so no recipient passes the reserve or the poorest
    donor after the levy (the levy is scaled down to what the capped grant uses, so the
    changes always sum to zero)."""
    reserve, rate = float(reserve), max(0.0, min(1.0, float(rate)))
    donors = {t: b for t, b in balances.items() if b > reserve}
    recips = {t: b for t, b in balances.items() if b < reserve}
    if not donors or not recips or rate <= 0:
        return {t: 0 for t in balances}
    levy = {t: rate * (b - reserve) for t, b in donors.items()}
    pot = sum(levy.values())
    grant = pot / len(recips)
    lowestDonorAfter = min(b - levy[t] for t, b in donors.items())
    highest = max(recips.values())
    grant = max(0.0, min(grant, reserve - highest, lowestDonorAfter - highest - 1))
    used = grant * len(recips)
    scale = used / pot if pot else 0.0
    out = {t: 0 for t in balances}
    paid = 0
    for t in donors:
        out[t] = -int(round(levy[t] * scale))
        paid -= out[t]
    # Integer Floobits: the grant takes exactly what was paid, the remainder to the
    # poorest teams first, so no Floobit is made or lost.
    each, rem = divmod(paid, len(recips))
    for i, t in enumerate(sorted(recips, key=lambda t: (recips[t], t))):
        out[t] = each + (1 if i < rem else 0)
    return out


def resetTreasuriesIfDue(completedSeason: int) -> dict:
    """Season end: run the reset once, in the season whose end starts salaries. Returns
    {teamId: change} when it ran, else None. The marker is written in the same commit
    as the balances, so a restart can neither skip a half-done reset nor run it twice."""
    from constants import TREASURY_RESET_ENABLED, TREASURY_RESET_RESERVE_SHARES, TREASURY_RESET_RATE
    if not TREASURY_RESET_ENABLED or _readSetting(TREASURY_RESET_KEY) is not None:
        return None
    if _readSetting(SALARIES_FROM_KEY) != str(int(completedSeason)):
        return None
    import json
    from database.connection import get_session
    from database.models import AppSetting, TeamTreasury
    from managers import facilitiesManager
    session = get_session()
    try:
        unit = float(facilitiesManager.computeShareUnit(session, int(completedSeason)))
        reserve = float(TREASURY_RESET_RESERVE_SHARES) * unit
        rows = session.query(TeamTreasury).all()
        balances = {r.team_id: int(r.balance or 0) for r in rows}
        changes = planTreasuryReset(balances, reserve, TREASURY_RESET_RATE)
        for r in rows:
            r.balance = max(0, balances[r.team_id] + changes.get(r.team_id, 0))
        session.add(AppSetting(key=TREASURY_RESET_KEY, value=json.dumps({
            'season': int(completedSeason), 'reserve': int(reserve), 'rate': float(TREASURY_RESET_RATE),
            'changes': {str(t): c for t, c in changes.items() if c}})))
        session.commit()
        moved = sum(c for c in changes.values() if c > 0)
        logger.info(f"Payroll: Treasury reset after season {completedSeason}: {moved}F moved from "
                    f"{sum(1 for c in changes.values() if c < 0)} teams above {int(reserve)}F to "
                    f"{sum(1 for c in changes.values() if c > 0)} below it")
        return changes
    except Exception as e:
        session.rollback()
        logger.error(f"Treasury reset failed: {e}")
        return None
    finally:
        session.close()


def stampSalary(player, unit: float = None, prospect: bool = False) -> int:
    """Lock a salary onto a contract being signed now. Stamps 0 until salaries start."""
    player.salary = askingSalary(player, unit, prospect) if salariesActive() else 0
    return player.salary


def salaryOf(player) -> int:
    return int(getattr(player, 'salary', 0) or 0)


def rosterPlayers(team) -> list:
    roster = getattr(team, 'rosterDict', None) or {}
    return [roster.get(s) for s in ROSTER_SLOTS if roster.get(s) is not None]


def seasonPayroll(team) -> int:
    """What the coming payment run owes this team: the salaries of everyone on the
    roster, plus any salary it retained on players it traded away (`retainedOwed`)."""
    return sum(salaryOf(p) for p in rosterPlayers(team)) + retainedOwed(getattr(team, 'id', None))


def committedPayroll(team, seasonsAhead: int = 1, exclude=None) -> int:
    """Salary the roster is already committed to over the next `seasonsAhead` paid
    seasons, counting each contract only for the seasons it still runs.

    Read at the payment run (contracts already decremented for the offseason), a
    contract with `termRemaining` k is paid k more times, this run included.
    `exclude` is a set of player ids to leave out (a player being replaced).
    """
    exclude = exclude or set()
    total = 0
    for p in rosterPlayers(team):
        if id(p) in exclude or getattr(p, 'id', None) in exclude:
            continue
        runs = max(0, int(getattr(p, 'termRemaining', 0) or 0))
        total += salaryOf(p) * min(runs, int(seasonsAhead))
    return total


# ─── Budget: can a team afford a contract? (plan §5 "Budget") ───────────────────────────
#
# A team signs or re-signs a player only if its balance plus a cautious estimate of its
# income covers every committed salary for the rest of every contract AND the upkeep of
# its current facility levels. Paid season s (s = 1 is this offseason's payment run)
# must satisfy
#     sum(salary x min(runs, s)) + upkeep x s  <=  balance + income x (s - 1)
# because the balance is all the first run has; each later season adds a season of
# income before its run. Counting upkeep stops a signing from knocking a facility down
# by accident: a shortfall can then only come from income really dropping.

# {teamId: (incomeEstimate, upkeepPerSeason)}, set by the season manager each offseason.
_finances = {}


def setFinances(finances: dict) -> None:
    global _finances
    _finances = dict(finances or {})


def financesOf(teamId) -> tuple:
    return _finances.get(teamId, (0, 0))


def hasFinances(teamId) -> bool:
    """Whether this team's budget is known. ⚠️ FAILS OPEN: with no finances (they could
    not be read, or nothing has set them) the budget check is skipped rather than
    refusing every contract. Overspending is still caught: a payroll the season-end
    balance cannot cover forces cuts, and the payment run never pays into debt."""
    return teamId in _finances


def balanceOf(teamId) -> int:
    """The team's Treasury right now (cut fees move it during the offseason)."""
    try:
        from database.connection import get_session
        from managers.facilitiesManager import getTreasury
        session = get_session()
        try:
            return int(getTreasury(session, teamId))
        finally:
            session.close()
    except Exception:
        return 0


def contractRuns(player, preDecrement: bool = False) -> int:
    """How many more payment runs a contract is paid at. Before the offseason's contract
    decrement (the re-sign step), the season just played still counts in termRemaining."""
    t = int(getattr(player, 'termRemaining', 0) or 0)
    return max(0, t - 1) if preDecrement else max(0, t)


def schedule(team, preDecrement: bool = False, exclude=None, skipRetiring: bool = True,
             unpaid: bool = False, retained: bool = True) -> list:
    """[(salary, runs)] for the roster's standing contracts, plus the salary this team
    retained on players it traded away (`retained`).

    `unpaid`: count each contract's runs as the payment runs it is still owed
    (`unpaidRuns`), whatever point of the season this is. The trade market uses it: it
    runs in season and after the payment run, where `termRemaining` counts a season
    already paid."""
    exclude = exclude or set()
    out = []
    for p in rosterPlayers(team):
        if id(p) in exclude:
            continue
        if skipRetiring and getattr(p, 'willRetire', False):
            continue
        sal = salaryOf(p)
        runs = unpaidRuns(p) if unpaid else contractRuns(p, preDecrement)
        if sal > 0 and runs > 0:
            out.append((sal, runs))
    if retained:
        out.extend(retainedSchedule(getattr(team, 'id', None)))
    return out


# ─── Which seasons of a contract are still unpaid ─────────────────────────────────────
#
# The payment run pays the COMING season's salaries in the offseason before it, after the
# contract countdown. So `termRemaining` counts one season that is already paid except in
# the window between the countdown (offseason step 3) and the payment run. The pay phase:
#     'season'  in season: the season being played is paid; the part still to play is
#               `seasonRemainingFraction(week)` of it
#     'played'  season end -> step 3: the season just played is still counted, paid, over
#     'unpaid'  step 3 -> payment run: every season counted is unpaid
#     'ahead'   after the payment run: the coming season is paid, all of it still to play
# The season manager moves it at season start, season end, the countdown and the run; a
# restart rebuilds it (`SeasonManager.restoreForOffseasonResume`).

PAY_PHASES = ('season', 'played', 'unpaid', 'ahead')
_payPhase = 'season'


def setPayPhase(phase: str) -> None:
    global _payPhase
    if phase in PAY_PHASES:
        _payPhase = phase


def payPhase() -> str:
    return _payPhase


def unpaidRuns(player) -> int:
    """How many more payment runs this contract is owed: what a buyout of it costs, and
    what a team taking him on in a trade will pay from its Treasury."""
    t = int(getattr(player, 'termRemaining', 0) or 0)
    return max(0, t - (0 if _payPhase == 'unpaid' else 1))


_settlementWeek = None


def setSettlementWeek(week) -> None:
    """The week trades are actually settling in, when it is later than the week they were
    agreed (a fan vote closes at the deadline): the player changes teams now, so the share
    of the season that follows him is counted from now."""
    global _settlementWeek
    _settlementWeek = int(week) if week else None


def paidShareLeft(week=None) -> float:
    """The part of a season already paid for that is still to be played: what a player's
    salary owes a team that takes him on now (salary follows the player)."""
    if _payPhase == 'season':
        from trading import seasonRemainingFraction
        if week is None:
            return 1.0
        if _settlementWeek:
            week = max(int(week), _settlementWeek)
        return float(seasonRemainingFraction(week))
    return 1.0 if _payPhase == 'ahead' else 0.0


# ─── Retained salary (owner, 2026-11-18) ──────────────────────────────────────────────
#
# A team trading a player away may keep paying part of his salary for the rest of his
# contract (`SalaryRetention`). The buyer's `player.salary` is lowered by the retained
# amount, so everything that reads a roster's payroll sees only the buyer's share; the
# seller's share is added here, to its schedule and its payment run. A retention runs for
# the contract's unpaid seasons at the trade and survives the buyer cutting or trading him
# (the NHL rule); it ends when paid out or when the player retires.
#
# Kept in memory as {teamId: [{'id', 'playerId', 'amount', 'runsLeft', 'toTeamId'}]},
# loaded at boot and after every write. ⚠️ Like the comparables, never a database read
# inside a trade.

_retentions = {}


def loadRetentions(session=None) -> None:
    """Read every live retention into memory."""
    global _retentions
    own = session is None
    try:
        if own:
            from database.connection import get_session
            session = get_session()
        from database.models import SalaryRetention
        out = {}
        for r in session.query(SalaryRetention).filter(SalaryRetention.runs_left > 0).all():
            out.setdefault(int(r.team_id), []).append({
                'id': r.id, 'playerId': int(r.player_id), 'amount': int(r.amount or 0),
                'runsLeft': int(r.runs_left or 0), 'toTeamId': r.to_team_id})
        _retentions = out
    except Exception as e:
        logger.warning(f"Could not load salary retentions: {e}")
    finally:
        if own and session is not None:
            session.close()


def retentionsOf(teamId) -> list:
    return [dict(r) for r in _retentions.get(teamId, []) if r['runsLeft'] > 0]


def retainedSchedule(teamId) -> list:
    """[(amount, runsLeft)] for the salary this team retained."""
    return [(r['amount'], r['runsLeft']) for r in _retentions.get(teamId, [])
            if r['amount'] > 0 and r['runsLeft'] > 0]


def retainedOwed(teamId) -> int:
    """What this team's retained salary costs at the coming payment run."""
    return sum(a for a, _runs in retainedSchedule(teamId))


def retainedOn(playerId) -> list:
    """Every live retention on this player (a player traded twice can carry two)."""
    return [dict(r, teamId=tid) for tid, rows in _retentions.items() for r in rows
            if r['playerId'] == playerId and r['runsLeft'] > 0]


def addRetention(playerId: int, teamId: int, toTeamId: int, amount: int, runs: int,
                 season: int, tradeId: int = None) -> None:
    """Record that `teamId` keeps paying `amount` a season of this player's salary for
    `runs` more payment runs."""
    amount, runs = int(amount or 0), int(runs or 0)
    if amount <= 0 or runs <= 0:
        return
    from database.connection import get_session
    from database.models import SalaryRetention
    session = get_session()
    try:
        session.add(SalaryRetention(player_id=int(playerId), team_id=int(teamId),
                                    to_team_id=toTeamId, amount=amount, runs_left=runs,
                                    trade_id=tradeId, season=int(season or 0)))
        session.commit()
        loadRetentions(session)
    except Exception as e:
        session.rollback()
        logger.error(f"Could not record a salary retention: {e}")
    finally:
        session.close()


def payRetentionRun(session) -> None:
    """The payment run has paid every retention once: one run fewer on each. Inside the
    payment run's own session; `loadRetentions` after its commit."""
    from database.models import SalaryRetention
    for r in session.query(SalaryRetention).filter(SalaryRetention.runs_left > 0).all():
        r.runs_left = int(r.runs_left) - 1


def endRetentionsFor(playerId: int) -> None:
    """The player retired: his contract is over, and so is any salary retained on it."""
    if not any(r['playerId'] == playerId for rows in _retentions.values() for r in rows):
        return
    from database.connection import get_session
    from database.models import SalaryRetention
    session = get_session()
    try:
        session.query(SalaryRetention).filter(SalaryRetention.player_id == int(playerId),
                                              SalaryRetention.runs_left > 0
                                              ).update({'runs_left': 0})
        session.commit()
        loadRetentions(session)
    except Exception as e:
        session.rollback()
        logger.error(f"Could not end retentions on player {playerId}: {e}")
    finally:
        session.close()


# ─── What salary buys (the trade market's exchange rate, owner 2026-11-18) ────────────

def ratingForSalary(salary: float, positionKey: str, unit: float = None) -> float:
    """The rating a free agent asking `salary` a season would have at this position: the
    asking-salary curve (with the comparables' market rate) run backwards. The minimum
    salary buys `SALARY_FLOOR_RATING`; nothing is worth more than 100."""
    unit = float(unit or shareUnit())
    salary = float(salary or 0)
    floor = float(SALARY_FLOOR_RATING)
    if salary <= minimumSalary(unit):
        return floor

    def ask(r):
        return max(minimumSalary(unit), salaryShares(r, positionKey) * unit * marketRate(positionKey, r))

    if salary >= ask(100.0):
        return 100.0
    lo, hi = floor, 100.0
    for _ in range(30):
        mid = (lo + hi) / 2.0
        if ask(mid) < salary:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def maxAffordable(contracts: list, term: int, balance: int, income: float, upkeep: float,
                  includeUpkeep: bool = True, seasons: int = None) -> int:
    """The largest salary a new contract of `term` seasons can carry on top of
    `contracts` ([(salary, runs)]) and still fit every paid season, or only the first
    `seasons` of them. Negative when the standing commitments already do not fit."""
    term = max(1, int(term))
    horizon = max([term] + [r for _s, r in contracts])
    if seasons:
        horizon = min(horizon, max(1, int(seasons)))
    best = None
    for s in range(1, horizon + 1):
        need = sum(sal * min(r, s) for sal, r in contracts)
        if includeUpkeep:
            need += upkeep * s
        have = balance + income * (s - 1)
        cap = (have - need) / min(term, s)
        best = cap if best is None else min(best, cap)
    return int(best if best is not None else balance)


def fits(contracts: list, balance: int, income: float, upkeep: float,
         includeUpkeep: bool = True) -> bool:
    """Whether standing contracts fit every paid season."""
    horizon = max([1] + [r for _s, r in contracts])
    for s in range(1, horizon + 1):
        need = sum(sal * min(r, s) for sal, r in contracts)
        if includeUpkeep:
            need += upkeep * s
        if need > balance + income * (s - 1):
            return False
    return True


# ─── Trades (owner, 2026-11-18): both teams must be able to pay what they take on ─────
#
# A trade changes two payrolls at once and was the one roster move nothing checked: a team
# could take on a salary it could not pay and only find out at the season-end payroll
# check, as a forced cut. `tradeFits` asks the budget question signings ask, over the
# contracts' UNPAID runs (the trade market runs in season and after the payment run, where
# `termRemaining` counts a season already paid), with Floobits that change hands now
# (`lump`: a buyout, the salary that follows a player for the rest of a paid season) taken
# off the balance first.
#
# In season the first payment run is paid from the season-end balance, not today's, so the
# season manager sets each team's income still to come before that run for the pass
# (`setIncomeAhead`: the rest of the gate and the season-end deposit, the projection the
# in-season payroll warning shows). Elsewhere nothing is still to come.

_incomeAhead = {}


def setIncomeAhead(amounts: dict) -> None:
    global _incomeAhead
    _incomeAhead = dict(amounts or {})


def budgetBalance(teamId, balance: int = None) -> int:
    """What this team's next payment run will have: its Treasury now (or `balance`) plus
    the income still to come before it."""
    now = balanceOf(teamId) if balance is None else int(balance)
    return now + int(_incomeAhead.get(teamId, 0) or 0)


def moveTreasury(fromTeamId, toTeamId, amount: int) -> int:
    """Pay `amount` from one Treasury to another, never into debt. Returns what moved."""
    amount = int(amount or 0)
    if amount < 0:
        return -moveTreasury(toTeamId, fromTeamId, -amount)
    if amount == 0 or fromTeamId is None:
        return 0
    from database.connection import get_session
    from managers.facilitiesManager import getTreasury, setTreasury, addTreasury
    session = get_session()
    try:
        bal = getTreasury(session, fromTeamId)
        paid = min(amount, bal)
        setTreasury(session, fromTeamId, bal - paid)
        if toTeamId is not None and paid:
            addTreasury(session, toTeamId, paid)
        session.commit()
        return paid
    except Exception as e:
        session.rollback()
        logger.error(f"Could not move {amount}F from team {fromTeamId} to {toTeamId}: {e}")
        return 0
    finally:
        session.close()


def _owedTotal(contracts: list) -> int:
    return sum(int(sal) * int(runs) for sal, runs in contracts)


def tradeFits(team, incoming=(), outgoing=(), lump: int = 0, openSlots: int = 0,
              balance: int = None) -> bool:
    """Whether this team can still pay every contract it holds after a trade.

    incoming:  [(salary, runs)] the contracts it takes on (its share of them)
    outgoing:  players leaving its roster (traded or cut)
    lump:      Floobits it pays out now (negative when it receives them)
    openSlots: roster slots it will have to fill, each held back at the minimum salary

    ⚠️ A TEAM ALREADY OVER ITS BUDGET MAY STILL TRADE TO SHED SALARY. Refusing it every
    trade would leave the season-end forced cut as its only way out, so a trade that does
    not fit is allowed when it lowers what the team owes in total.

    ⚠️ FAILS OPEN, like every payroll check: salaries off or finances unknown, it fits."""
    tid = getattr(team, 'id', None)
    if not salariesActive() or not hasFinances(tid):
        return True
    income, upkeep = financesOf(tid)
    leaving = {id(p) for p in outgoing or ()}
    before = schedule(team, unpaid=True)
    after = schedule(team, unpaid=True, exclude=leaving) + [
        (int(sal), int(runs)) for sal, runs in (incoming or ()) if sal > 0 and runs > 0]
    reserve = [(minimumSalary(), 1)] * max(0, int(openSlots))
    if fits(after + reserve, budgetBalance(tid, balance) - int(lump), income, upkeep):
        return True
    return _owedTotal(after) + int(lump) < _owedTotal(before)


def tradeRoom(team, outgoing=(), lump: int = 0, openSlots: int = 0, runs: int = 1,
              balance: int = None) -> int:
    """The largest salary a season this team can take on in a trade, for a contract owed
    `runs` more payment runs. Large when salaries do not charge or finances are unknown."""
    tid = getattr(team, 'id', None)
    if not salariesActive() or not hasFinances(tid):
        return 10 ** 9
    income, upkeep = financesOf(tid)
    leaving = {id(p) for p in outgoing or ()}
    contracts = schedule(team, unpaid=True, exclude=leaving)
    contracts += [(minimumSalary(), 1)] * max(0, int(openSlots))
    return maxAffordable(contracts, max(1, int(runs)), budgetBalance(tid, balance) - int(lump),
                         income, upkeep)


def contractTerm(playerManager, player, season: int) -> int:
    """The term a contract signed now runs, rolled from a seed fixed by the player and
    the season, so the re-sign decision (and the Front Office desk, which projects it)
    prices the same deal step 3 then signs."""
    import hashlib
    import random
    seed = int(hashlib.md5(f"contract:{getattr(player, 'id', id(player))}:{season}".encode())
               .hexdigest()[:12], 16)
    # ⚠️ A PLAN RE-SIGN IS SIZED ON THE GM'S READ OF HIM, NOT HIS RATING (owner,
    # 2026-11-13). The tier roll read the rating alone, so the Waffles re-signed Tuck
    # Marberry (QB, rated 76, performance 94-98 four seasons running) on a coin flip of
    # one to three seasons and got one. The re-sign decision already credits how he
    # played (`_resultsCredit`, rating points); the deal's tier reads rating + credit.
    entry = _planEntry(playerManager, player, season)
    tierRating = None
    if entry is not None and len(entry) > 3:
        tierRating = float(getattr(player, 'playerRating', 0) or 0) + float(entry[3] or 0)
    try:
        if tierRating is not None:
            roll = int(playerManager._getPlayerTerm(player, rng=random.Random(seed),
                                                    tierRating=tierRating))
        else:
            roll = int(playerManager._getPlayerTerm(player, rng=random.Random(seed)))
    except TypeError:
        roll = int(playerManager._getPlayerTerm(player))    # a term roll with no seed hook
    return planFittedTerm(playerManager, player, season, roll)


def _planEntry(playerManager, player, season: int):
    """This offseason's plan record for a re-sign, `(season, held, horizon, credit,
    teamId)`, or None (`SeasonManager._resignDecision`). A record from another season, or
    for a team the player is no longer with (he walked and is signing elsewhere), is
    ignored: it describes his old team's plan, not this deal."""
    entry = (getattr(playerManager, '_planResignTerms', None) or {}).get(getattr(player, 'id', None))
    if not entry or entry[0] != season:
        return None
    if len(entry) > 4 and entry[4] is not None:
        if getattr(getattr(player, 'team', None), 'id', None) != entry[4]:
            return None
    return entry


def planFittedTerm(playerManager, player, season: int, roll: int) -> int:
    """A re-sign's term fitted to the team plan (owner, 2026-11-13: "teams should re-sign
    players for the amount of time that fits their plans"). The re-sign decision records
    how many seasons, from next season, the plan with him re-signed keeps him in his slot
    (`SeasonManager._resignDecision` -> `playerManager._planResignTerms`). The deal runs
    the smaller of that and the tier roll: the plan only ever SHORTENS a deal, so a player
    it replaces is not signed past the season he is replaced, while one it keeps signs for
    his usual roll (longer deals would thin the walk years the trade market runs on;
    owner, 2026-11-13), however long, since the plan cannot see past its horizon. No record (not a plan re-sign, or another season's), or no
    seasons in the plan (kept on a fan verdict against it): the tier roll."""
    entry = _planEntry(playerManager, player, season)
    if entry is None:
        return roll
    held, horizon = int(entry[1]), int(entry[2])
    # ⚠️ Kept through the whole horizon means the plan sees no replacement, not that it
    # wants him for exactly that long: capping there cut every 4-6 season star deal to 3.
    if held <= 0 or held >= horizon:
        return roll
    return max(1, min(int(roll), held))


# ─── When a team can't make payroll (plan §5) ───────────────────────────────────────────

def nextSeasonPayroll(team) -> int:
    """At season end (before the offseason's contract decrement): the salaries the
    coming payment run will owe for players who stay under contract. Walk-year and
    retiring players are not owed; their slots are refilled in the offseason."""
    return sum(sal for sal, _runs in schedule(team, preDecrement=True))


def chooseForcedCuts(entries: list, gap: int) -> list:
    """Who a team that cannot cover next season's payroll cuts to close `gap`.

    entries: [{'player', 'salary', 'value', 'protected'}] (value = the GM's own value).

    The fewest unprotected players, with the least value lost, whose salaries close the
    gap; usually one expensive player, sometimes two cheaper ones if that costs less.
    When every unprotected player together cannot close it, protected players are added
    from least to most valuable until it closes. Then nobody whose salary is no longer
    needed is cut: protected players are kept back first, most valuable first, then
    unprotected ones the same way. Returns the entries to cut.
    """
    if gap <= 0:
        return []
    paid = [e for e in entries if int(e.get('salary', 0) or 0) > 0]
    unprotected = [e for e in paid if not e.get('protected')]
    protected = [e for e in paid if e.get('protected')]

    best = None
    n = len(unprotected)
    for mask in range(1, 1 << n):
        chosen = [unprotected[i] for i in range(n) if (mask >> i) & 1]
        if sum(e['salary'] for e in chosen) < gap:
            continue
        key = (len(chosen), sum(e['value'] for e in chosen))
        if best is None or key < best[0]:
            best = (key, chosen)
    if best is not None:
        return best[1]

    # Last resort: everyone unprotected, then protected players least valuable first.
    cut = list(unprotected)
    total = sum(e['salary'] for e in cut)
    for e in sorted(protected, key=lambda e: e['value']):
        if total >= gap:
            break
        cut.append(e)
        total += e['salary']

    # No unneeded cuts.
    for group in ([e for e in cut if e.get('protected')], [e for e in cut if not e.get('protected')]):
        for e in sorted(group, key=lambda e: -e['value']):
            if total - e['salary'] >= gap:
                cut.remove(e)
                total -= e['salary']
    return cut


# ─── The in-season warning (plan §5, "Warn fans during the season") ─────────────────────
#
# The season-end check (`seasonManager._enforcePayrollAtSeasonEnd`) cuts players when the
# balance cannot cover `nextSeasonPayroll`. It runs right after the season-end fan
# deposit, so the balance it reads is today's Treasury plus the gate revenue still to
# come this regular season plus that deposit (and the league's match on it). The warning
# projects exactly that, so it fires only where the check would.

def projectSeasonEndBalance(balance: int, gateSoFar: int, gateWeeks: int, weeksLeft: int,
                            deposit: int) -> int:
    """Today's Treasury, plus the rest of this season's gate at the rate earned so far,
    plus the season-end deposit."""
    rate = (float(gateSoFar) / gateWeeks) if gateWeeks > 0 else 0.0
    return int(round(int(balance) + rate * max(0, int(weeksLeft)) + int(deposit)))


def seasonEndDeposit(session, teamId: int, season: int, shareUnit: float) -> int:
    """What this team's fans would deposit at season end at their CURRENT Floobit
    balances (`team_funding_pct` of each), plus the league's match on it. An estimate:
    fans earn and spend before then."""
    import math
    from constants import DEFAULT_FUNDING_PCT, DONATION_MATCH_ENABLED
    from database.models import User
    from database.repositories.card_repositories import CurrencyRepository
    from managers import gateRevenue
    repo = CurrencyRepository(session)
    total = 0
    for user in session.query(User).filter(User.favorite_team_id == teamId).all():
        pct = getattr(user, 'team_funding_pct', DEFAULT_FUNDING_PCT)
        pct = max(0, min(100, DEFAULT_FUNDING_PCT if pct is None else pct))
        currency = repo.getByUser(user.id)
        amount = math.floor((currency.balance if currency else 0) * pct / 100.0)
        if amount <= 0:
            continue
        total += amount
        if DONATION_MATCH_ENABLED:
            _basis, match = gateRevenue.matchFor(
                amount, gateRevenue.matchedBasisThisSeason(session, user.id, season), shareUnit)
            total += match
    return int(total)


def payrollOutlook(session, team, season: int, regularSeasonWeeks: int,
                   shareUnit: float) -> dict:
    """Whether this team is on course to fall short of next season's payroll at the
    season-end check. None with payroll off or nothing owed."""
    if not salariesActive() or team is None:
        return None
    owed = nextSeasonPayroll(team)
    if owed <= 0:
        return None
    from database.models import TreasuryIncome
    from managers import facilitiesManager, gateRevenue
    balance = int(facilitiesManager.getTreasury(session, team.id))
    gateSoFar, gateWeeks = gateRevenue.weeklyIncomeThisSeason(session, team.id, season)
    weeksLeft = max(0, int(regularSeasonWeeks) - gateWeeks)
    deposit = seasonEndDeposit(session, team.id, season, shareUnit)
    projected = projectSeasonEndBalance(balance, gateSoFar, gateWeeks, weeksLeft, deposit)
    return {
        'owedNextSeason': owed,
        'projectedBalance': projected,
        'shortBy': max(0, owed - projected),
    }
