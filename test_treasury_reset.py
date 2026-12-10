"""The one-time Treasury reset when salaries start (owner, 2026-11-18). Run with pytest."""
import random

from managers import payroll
from managers.payroll import planTreasuryReset


def _order(b):
    return sorted(b, key=lambda t: (-b[t], t))


def test_money_moves_from_the_rich_to_the_poor_and_none_is_made():
    bal = {1: 100000, 2: 50000, 3: 20000, 4: 1500, 5: 1500}
    ch = planTreasuryReset(bal, 18000, 0.35)
    assert sum(ch.values()) == 0
    assert ch[1] < ch[2] < ch[3] < 0 < ch[4] == ch[5]


def test_the_richest_stay_the_richest():
    rng = random.Random(4)
    for _ in range(200):
        bal = {t: rng.choice([1500, 1500, rng.randint(1000, 150000)]) for t in range(32)}
        ch = planTreasuryReset(bal, 18000, rng.uniform(0.05, 0.9))
        after = {t: bal[t] + ch[t] for t in bal}
        assert sum(ch.values()) == 0
        for a in bal:
            for b in bal:
                if bal[a] > bal[b]:
                    assert after[a] >= after[b]


def test_no_recipient_passes_the_reserve():
    bal = {1: 1000000, 2: 17000}
    ch = planTreasuryReset(bal, 18000, 0.9)
    assert bal[2] + ch[2] <= 18000
    assert sum(ch.values()) == 0


def test_nothing_moves_without_both_sides():
    assert set(planTreasuryReset({1: 50000, 2: 40000}, 18000, 0.35).values()) == {0}
    assert set(planTreasuryReset({1: 1500, 2: 1500}, 18000, 0.35).values()) == {0}


def test_it_runs_once_and_only_in_the_season_salaries_start(monkeypatch):
    settings = {payroll.TREASURY_RESET_KEY: '{"season": 15}', payroll.SALARIES_FROM_KEY: '15'}
    monkeypatch.setattr(payroll, '_readSetting', lambda k: settings.get(k))
    assert payroll.resetTreasuriesIfDue(15) is None          # already ran
    settings.pop(payroll.TREASURY_RESET_KEY)
    assert payroll.resetTreasuriesIfDue(16) is None          # not the start season


# ─── The payment run builds only what the team can keep up ──────────────────────────────

from managers.facilitiesManager import resolvePaymentRun, upkeepCostFloobits

UNIT = 6000.0
FAC = [{'key': k, 'level': 2, 'upkeep_funded': 0} for k in
       ('training', 'scouting', 'recovery', 'locker_room', 'stadium')]
PROJ = [{'id': i, 'facility_key': f['key'], 'target_level': 3, 'cost_shares': 0.1, 'funded': 0}
        for i, f in enumerate(FAC)]


def _built(res):
    return sum(1 for p in res['projects'] if p['built'])


def test_without_finances_the_run_spends_what_it_has():
    res = resolvePaymentRun(FAC, PROJ, 6000, UNIT)
    assert _built(res) >= 4


def _tight(treasury, income):
    """A payroll that leaves income plus savings over the horizon exactly covering today's
    upkeep: any new level's upkeep tips it over."""
    from constants import FACILITY_SUSTAIN_SEASONS
    upkeepNow = sum(upkeepCostFloobits(2, UNIT) for _ in FAC)
    return income + (treasury - upkeepNow) / FACILITY_SUSTAIN_SEASONS - upkeepNow


def test_a_team_that_cannot_keep_a_level_up_does_not_build_it():
    res = resolvePaymentRun(FAC, PROJ, 6000, UNIT, income=1650, payrollAhead=_tight(6000, 1650))
    assert _built(res) == 0
    assert res['leftover'] > 5000


def test_a_team_with_income_to_spare_still_builds():
    res = resolvePaymentRun(FAC, PROJ, 6000, UNIT, income=20000, payrollAhead=2000)
    assert _built(res) >= 4


def test_savings_count_toward_keeping_a_level_up():
    ahead = _tight(3000, 1650)
    poor = resolvePaymentRun(FAC, PROJ, 3000, UNIT, income=1650, payrollAhead=ahead)
    rich = resolvePaymentRun(FAC, PROJ, 300000, UNIT, income=1650, payrollAhead=ahead)
    assert _built(poor) == 0 and _built(rich) >= 4
