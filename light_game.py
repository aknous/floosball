"""Light games: the physical engine plays whole games under the real play caller.

    .venv/bin/python light_game.py --games 40 [--out rows.json]

⚠️ WHY THIS EXISTS (owner, 2026-09-27: *"I just think its the best way to get real numbers instead
of just running from a static position every play, the data will be skewed"*). The run and pass
harnesses sample real NFL down, distance and field position and call the play with the game's own
logic, but they leave out everything a game carries that a table cannot: the clock, the score, the
coach, the gameplan, and the fact that third-and-long follows from the sim's OWN first two downs.
Here the real `Game` loop runs every snap -- downs, the clock, timeouts, the two-minute drill,
spikes, kneels, fourth-down calls, score-driven calling -- and only the RESOLUTION is the physical
engine, through the same seam (`play_resolver`) the legacy resolver sits behind.

What is NOT physical, and is left to the game's own models:
  - PUNTS put the receiving team on its own 20 (owner: *"if the play calls for a punt, just put the
    ball back at the 20 and start again"*). No punt, return or block is resolved.
  - FIELD GOALS, kickoffs, interception returns and fumble recoveries are the game's own.
  - The score is kept only because the play caller reads it.

⚠️ THE PERSONNEL IS THE STATIC HARNESS'S, DRAWN PER SNAP. Every snap builds its players exactly as
`realroster_check.buildPass` / `realrun_check.carry` do, from the real pools, so these numbers
compare directly with the static harness and differ only in the situation and the call. The teams
in the `Game` exist to call plays; they do not resolve them.

⚠️ CLOCK PRESERVATION IS THE GAME'S JUDGMENT, CARRIED ONTO THE FIELD. `Game._shouldTargetSideline`
(passed to the resolver as `play.targetSideline`) and `Game._isHurryUp` decide that the offense
wants the clock stopped; the field reads it as `clockOut` (a carrier gets out of bounds,
`field_state.clockOutAim`) and `sideline` (the passer reads the outside breaks first,
`initiative._progression`). The play's out-of-bounds and live-ball seconds go back to the game,
which stops or runs its clock on them.
"""
import argparse
import asyncio
import json
import random
import statistics as st
import sys

import playcall_nfl_check as PC            # the circular-import dance, stubbed team averages
import play_resolver as _seam
import initiative as I
import field_state as FS
import realroster_check as RC
import realrun_check as RN
import constants as C
from constants import RUN_CONCEPTS

FG = PC.FG
PT, PR, PassType = FG.PlayType, FG.PlayResult, FG.PassType
RC.VERBOSE = False

_CONCEPT_ON_FIELD = {'sweep': 'sweep', 'power': 'inside', 'draw': 'draw',
                     # the counter is not called on the field (owner, 2026-09-26) and the field
                     # always hands to the back, so a counter or a sneak runs as a downhill run
                     'counter': 'inside', 'sneak': 'inside'}


def _hashY(rng):
    r = rng.random()
    if r < RC.HASH_SHARES[0][1]:
        return -FS.HASH_Y
    if r < RC.HASH_SHARES[0][1] + RC.HASH_SHARES[1][1]:
        return FS.HASH_Y
    return (2.0 * rng.random() - 1.0) * FS.HASH_Y


def _downResult(play):
    if play.yardage >= play.game.yardsToEndzone:
        return PR.Touchdown
    if play.yardage >= play.game.yardsToFirstDown:
        return PR.FirstDown
    return FG.downPlayResult(play.game.down + 1)


class PhysicalResolver(_seam.PlayResolver):
    """Every scrimmage snap on the physical field; the play fields the game loop reads."""

    name = 'physical'

    def __init__(self, seed=7):
        self.rng = random.Random(seed)

    def _situation(self, play, sideline):
        g = play.game
        try:
            hurry = bool(g._isHurryUp())
        except Exception:
            hurry = False
        return {'down': g.down, 'ytg': min(g.yardsToFirstDown, g.yardsToEndzone),
                'toEndzone': float(g.yardsToEndzone), 'hashY': round(_hashY(self.rng), 2),
                'clockOut': bool(sideline or hurry), 'sideline': bool(sideline)}

    def passPlay(self, play, playKey):
        g = play.game
        sideline = bool(getattr(play, 'targetSideline', False))
        sit = self._situation(play, sideline)
        tier = (getattr(play, 'insights', {}) or {}).get('playCall') or 'short'
        if tier not in ('short', 'medium', 'long', 'deep'):
            tier = 'short'
        pool = [n for n in FG.PASS_POOLS_BY_TIER.get(tier, ()) if n in RC.CONCEPTS] or list(RC.CONCEPTS)
        name = playKey if playKey in RC.CONCEPTS else self.rng.choice(pool)
        keep = (RC.passSituation, RC.callPass)
        RC.passSituation = lambda _rng: sit
        RC.callPass = lambda _s, _rng: (name, tier)
        try:
            offense, defense, concept, depth, _r, _q = RC.buildPass(self.rng)
        finally:
            RC.passSituation, RC.callPass = keep
        r = I.resolve(offense, defense, concept, depth, rng=self.rng,
                      yardsToEndzone=sit['toEndzone'], hashY=sit['hashY'])

        off = play.offense.rosterDict
        play.playType = PT.Pass
        play.passer = off.get('qb')
        play.passType = getattr(PassType, tier, None)
        play.intendedPassTier = tier
        target = r.get('target')
        play.receiver = off.get(target) if target else None
        play.selectedTarget = play.receiver
        # what the passer faced, for the coach's re-plan (`Play._tallyPassFacing`): a fifth rusher
        # the protection did not account for is a blitz, and a throw under pressure is pressure
        play.blitzKind = 'lb' if any(d.get('blocker', 0) is None for d in defense.get('rushers', ())) else None
        play.passerPressured = bool(r.get('pressured'))
        play.isPassCompletion = play.isInterception = play.isSack = False
        play.passIsDropped = play.isFumble = play.isFumbleLost = False
        play.isInBounds = True
        outcome = r['outcome']
        if outcome == 'complete':
            play.isPassCompletion = True
            gained = int(round((r.get('airYards') or 0.0) + (r.get('yac') or 0.0)))
            play.yardage = min(gained, g.yardsToEndzone)
            play.isInBounds = not r.get('outOfBounds')
            _handFumble(play, r.get('carry') or {}, sit)
        elif outcome == 'interception':
            play.isInterception = True
            play.yardage = int(round(r.get('airYards') or 0.0))
            _handTurnover(play, r, sit)
        elif outcome == 'sack':
            play.isSack = True
            play.yardage = min(-1, int(round(r.get('sackYards') or -6)))
            _handFumble(play, r.get('carry') or {}, sit)        # a strip-sack
        elif outcome == 'scramble':
            # the game's own scramble: a pass play that became a run by the passer
            play.playType = PT.Run
            play.runner = play.passer
            play.isScramble = True
            play.yardage = min(int(round(r.get('rushYards') or 0.0)), g.yardsToEndzone)
            play.isInBounds = not r.get('outOfBounds')
        else:
            play.yardage = 0                       # incomplete or thrown away
        play._physical = {'kind': 'pass', 'outcome': outcome, 'tier': tier, 'concept': name,
                          'air': r.get('airYards'), 'yac': r.get('yac'),
                          'oob': bool(r.get('outOfBounds')), 'seconds': r.get('seconds'),
                          'clockOut': sit['clockOut'], 'sideline': sideline,
                          'route': None,
                          'ret': ({k: r['turnoverReturn'][k] for k in ('yards', 'touchdown', 'touchback', 'outOfBounds')}
                                  if r.get('turnoverReturn') else None),
                          'fumble': _fumbleRow(r.get('carry') or {})}
        play._physicalSeconds = max(float(r.get('seconds') or 0.0), float(r.get('tackleSeconds') or 0.0))
        play.playResult = _downResult(play)
        return r

    def runPlay(self, play):
        g = play.game
        sit = self._situation(play, False)
        concept = getattr(play, 'runConcept', None) or 'power'
        if concept not in RUN_CONCEPTS:
            concept = 'power'
        gaps = RUN_CONCEPTS[concept]['gaps']
        if concept == 'sneak' or not gaps:
            gaps = {'A-gap': 1.0}
        pick = self.rng.random() * sum(gaps.values())
        for gapType, w in gaps.items():
            pick -= w
            if pick <= 0:
                break
        side = 'left' if self.rng.random() < 0.5 else 'right'
        gap = f"{RN._GAP_ON_FIELD.get(gapType, 'B')}-{side}"
        fieldConcept = _CONCEPT_ON_FIELD.get(concept, 'inside')
        keep = (RN.runSituation, RN.callRun)
        RN.runSituation = lambda _rng: sit
        RN.callRun = lambda _s, _rng: (gap, fieldConcept, concept)
        try:
            off, dfn = RN.carry(self.rng)
        finally:
            RN.runSituation, RN.callRun = keep
        r = I.resolveRun(off, dfn, gap=gap, concept=fieldConcept, rng=self.rng,
                         formation=self.rng.choice(FS.RUN_FORMATIONS),
                         yardsToEndzone=sit['toEndzone'], hashY=sit['hashY'])
        play.playType = PT.Run
        play.runner = play.offense.rosterDict.get('rb')
        play.isFumble = play.isFumbleLost = False
        play.yardage = min(int(round(r['yards'])), g.yardsToEndzone)
        play.isInBounds = not r.get('outOfBounds')
        _handFumble(play, r, sit)
        play._physical = {'kind': 'run', 'outcome': 'run', 'concept': concept, 'fumble': _fumbleRow(r),
                          'oob': bool(r.get('outOfBounds')), 'seconds': r.get('seconds'),
                          'clockOut': sit['clockOut'], 'sideline': False}
        play._physicalSeconds = float(r.get('seconds') or 0.0)
        play.playResult = _downResult(play)
        return r


# ⚠️ WHO ON THE FIELD IS WHO ON THE ROSTER, for the defense. A player's defensive position comes from his offensive
# one (QB->S, RB->LB, WR->CB, TE->DE); the second safety and the down linemen are nameless and credit nobody.
_DEFENSE_SLOT_TO_ROSTER = {'s': 'qb', 'lb': 'rb', 'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te'}


def _handTurnover(play, r, sit):
    """A physical return goes back to the game as the spot the ball ended at, the returner and his yards
    (`initiative.runItBack`); the game's own random return (`_resolveDefensiveReturn`) is skipped for it."""
    ret = r.get('turnoverReturn')
    if not ret:
        return
    g = play.game
    los = FS.GOAL_LINE - float(sit['toEndzone'])
    dfn = getattr(play, 'defense', None)
    who = (dfn.rosterDict.get(_DEFENSE_SLOT_TO_ROSTER.get(ret['by'])) if dfn is not None else None)
    play.interceptedBy = who if play.isInterception else getattr(play, 'interceptedBy', None)
    play.returner = who
    play.returnYardage = int(round(ret['yards']))
    if ret['touchdown']:
        play.yardage = -int(g.yardsToSafety)
    else:
        play.yardage = int(round(ret['spotX'] - los))
    play._physicalReturn = True


def _fumbleRow(c):
    f = c.get('fumble') if c else None
    if not f:
        return None
    return {'lost': bool(c.get('possessionLost')), 'recovery': f.get('recovery'), 'td': bool(c.get('touchdown')),
            'returnYards': float(f.get('returnYards') or 0.0)}


def _handFumble(play, c, sit):
    """A fumble on the physical field goes back to the game as where the ball ended and who has it
    (`initiative._afterFumble`): kept, it is a gain or loss to the spot; lost, it is the game's own turnover branch,
    with the recoverer's run already made (the game's random return is skipped, as for an interception)."""
    f = c.get('fumble') if c else None
    if not f:
        return
    g = play.game
    los = FS.GOAL_LINE - float(sit['toEndzone'])
    dfn = getattr(play, 'defense', None)
    roster = lambda slot: dfn.rosterDict.get(_DEFENSE_SLOT_TO_ROSTER.get(slot)) if dfn is not None and slot else None
    lost = bool(c.get('possessionLost'))
    play.isFumble, play.isFumbleLost = True, lost
    play.forcedFumbleBy = roster(f.get('forcedBy'))
    if not lost:
        if c.get('touchdown'):
            play.yardage = int(g.yardsToEndzone)
        elif c.get('safety'):
            play.yardage = -int(g.yardsToSafety)
        else:
            play.yardage = min(int(round(c['spotReal'] - los)), int(g.yardsToEndzone) - 1)
        return
    play.returner = roster(f.get('recoveredBy'))
    play.returnYardage = int(round(f.get('returnYards') or 0.0))
    play._physicalReturn = True
    if c.get('touchdown'):
        play.yardage = -int(g.yardsToSafety)
    elif c.get('touchback'):
        play.yardage = int(g.yardsToEndzone)
    else:
        play.yardage = int(round(c['spotReal'] - los))


def _install(seed=7):
    _seam.register(PhysicalResolver(seed))
    _seam.use('physical')
    C.PUNT_BLOCK_ENABLED = False
    # the physical return has already run it back; the game's random return would run it back twice
    real = FG.Game._resolveDefensiveReturn
    if not getattr(real, '_physicalAware', False):
        def _resolveDefensiveReturn(self):
            if getattr(self.play, '_physicalReturn', False):
                return
            return real(self)
        _resolveDefensiveReturn._physicalAware = True
        FG.Game._resolveDefensiveReturn = _resolveDefensiveReturn

    origDuration = FG.Game.calculatePlayDuration

    def duration(self, playType, isInBounds=True):
        secs = getattr(self.play, '_physicalSeconds', None)
        if secs is not None and playType in (PT.Run, PT.Pass):
            return max(1, int(round(secs)))
        return origDuration(self, playType, isInBounds)
    FG.Game.calculatePlayDuration = duration

    # a punt puts the receiving team on its own 20: no kick, no return
    FG.Game.resolvePunt = lambda self, kicker, yte: (max(0, int(yte) - 20), 'standard', 'landed')
    FG.Game._resolvePuntReturn = lambda self, landing, puntType, team: {
        'action': 'fairCatch', 'returner': None, 'returnYards': 0, 'muffRecoveredBy': None}


def play(games, seed=20260927):
    """Play `games` light games; return one row per snap with the pre-snap state and what happened."""
    _install(seed)
    rng = random.Random(seed)
    random.seed(seed)
    PC.np.random.seed(seed)
    teams = []
    for t in range(32):
        team = PC._makeTeam(f'T{t}', f'T{t:02d}', 10000 + t * 100,
                            phys=rng.randint(74, 92), ment=rng.randint(74, 92),
                            defRun=rng.randint(70, 88), defPass=rng.randint(70, 88))
        team.id = t
        PC.np.random.seed(900 + t)
        team.coach.generateAttributes()
        teams.append(team)

    rows, current = [], {'game': None}
    original = FG.Game.playCaller

    def hooked(game):
        off = game.offensiveTeam
        isHome = off is game.homeTeam
        pre = dict(game=current['game'], down=game.down, ytg=game.yardsToFirstDown,
                   yte=game.yardsToEndzone, qtr=game.currentQuarter, qsecs=game.gameClockSeconds,
                   scoreDiff=((game.homeScore - game.awayScore) * (1 if isHome else -1)))
        game.play._physical = None
        original(game)
        p = game.play
        pt = getattr(p, 'playType', None)
        phys = getattr(p, '_physical', None) or {}
        kind = phys.get('kind') or ('fg' if pt is PT.FieldGoal else 'punt' if pt is PT.Punt else
                                    'kneel' if pt is PT.Kneel else 'spike' if pt is PT.Spike else
                                    'other')
        pre.update(kind=kind, outcome=phys.get('outcome'), yards=getattr(p, 'yardage', 0) or 0,
                   air=phys.get('air'), yac=phys.get('yac'), oob=phys.get('oob'),
                   seconds=phys.get('seconds'), clockOut=phys.get('clockOut'),
                   sideline=phys.get('sideline'), tier=phys.get('tier'),
                   concept=phys.get('concept'), result=str(getattr(p, 'playResult', '')),
                   ret=phys.get('ret'), fumble=phys.get('fumble'))
        rows.append(pre)

    FG.Game.playCaller = hooked
    try:
        for gi in range(games):
            home, away = rng.sample(teams, 2)
            game = FG.Game(home, away, gameRules=PC.GameRules(),
                           timingManager=PC.TimingManager(PC.TimingMode.FAST))
            game.id = gi
            current['game'] = gi
            asyncio.run(asyncio.wait_for(game.playGame(), timeout=600))
            print(f'  game {gi + 1}/{games}: {game.homeScore}-{game.awayScore}', file=sys.stderr)
    finally:
        FG.Game.playCaller = original
    return rows


def report(rows, games):
    runs = [r for r in rows if r['kind'] == 'run']
    passes = [r for r in rows if r['kind'] == 'pass']
    att = [r for r in passes if r['outcome'] in ('complete', 'incomplete', 'interception', 'throwaway')]
    comp = [r for r in att if r['outcome'] == 'complete']
    ys = sorted(r['yards'] for r in runs)
    n = len(ys)
    pct = lambda k, tot: 100.0 * k / tot if tot else 0.0
    print(f"\n{games} light games, {len(rows)} snaps ({len(rows) / games:.0f} a game): "
          f"{len(runs)} runs, {len(passes)} dropbacks, "
          f"{sum(r['kind'] == 'punt' for r in rows)} punts, {sum(r['kind'] == 'fg' for r in rows)} FGs")
    print("  RUNS                     sim     NFL")
    for lbl, v, real in (('yards per carry', st.mean(ys), 4.26), ('median', ys[n // 2], 3.0),
                         ('90th percentile', ys[9 * n // 10], 10.0),
                         ('stuffed (<=0)', pct(sum(y <= 0 for y in ys), n), 18.0),
                         ('20+ yards', pct(sum(y >= 20 for y in ys), n), 2.5),
                         ('out of bounds', pct(sum(bool(r['oob']) for r in runs), n), 7.9)):
        print(f"  {lbl:<22}{v:7.2f}{real:8.1f}")
    print("  PASSES")
    ya = sum(r['yards'] for r in comp) / len(att) if att else 0
    for lbl, v, real in (('sack %', pct(sum(r['outcome'] == 'sack' for r in passes), len(passes)), 7.0),
                         ('scramble %', pct(sum(r['outcome'] == 'scramble' for r in passes), len(passes)), None),
                         ('completion %', pct(len(comp), len(att)), 65.0),
                         ('INT % of att', pct(sum(r['outcome'] == 'interception' for r in att), len(att)), 2.3),
                         ('yards / attempt', ya, 7.1),
                         ('yards / catch', st.mean(r['yards'] for r in comp) if comp else 0, 11.2),
                         ('yards after catch', st.mean(r['yac'] for r in comp if r['yac'] is not None) if comp else 0, 4.7),
                         ('catches out of bounds', pct(sum(bool(r['oob']) for r in comp), len(comp)), 20.1)):
        print(f"  {lbl:<22}{v:7.2f}{'' if real is None else f'{real:8.1f}'}")
    sc = [r for r in passes if r['outcome'] == 'scramble']
    if sc:
        sy = sorted(r['yards'] for r in sc)
        print(f"  SCRAMBLES {len(sc)}: {st.mean(sy):.2f} yds (median {sy[len(sy) // 2]}), "
              f"10+ {pct(sum(y >= 10 for y in sy), len(sy)):.1f}%, out of bounds "
              f"{pct(sum(bool(r['oob']) for r in sc), len(sc)):.1f}%   NFL 7.9 (6), 29%, 35%")
    rets = [r['ret'] for r in passes if r.get('ret')]
    if rets:
        ry = sorted(x['yards'] for x in rets)
        print(f"  INT RETURNS {len(rets)}: {st.mean(ry):.1f} yds (median {ry[len(ry) // 2]:.1f}), "
              f"TD {pct(sum(x['touchdown'] for x in rets), len(rets)):.1f}%, 20+ {pct(sum(y >= 20 for y in ry), len(ry)):.0f}%, "
              f"out of bounds {pct(sum(x['outOfBounds'] for x in rets), len(rets)):.0f}%   NFL 12.6 (5.3), 10.7%, 28%, 16%")
    fum = [r for r in rows if r.get('fumble')]
    touches = [r for r in runs] + [r for r in passes if r['outcome'] == 'complete']
    if touches:
        lostN = sum(r['fumble']['lost'] for r in fum)
        print(f"  FUMBLES {len(fum)} = {pct(len(fum), len(touches)):.2f}% of carries and catches, lost {lostN} "
              f"({pct(lostN, len(fum)) if fum else 0:.0f}%), {sum(r['fumble']['td'] for r in fum)} returned for a score, "
              f"{lostN / games:.2f} lost a game   NFL ~1.1% of touches, 60-65% lost")
    # by down
    print("  BY DOWN          plays  pass%   ypc  comp%   Y/A")
    for d in (1, 2, 3, 4):
        rr = [r for r in runs if r['down'] == d]
        pp = [r for r in passes if r['down'] == d]
        aa = [r for r in pp if r['outcome'] in ('complete', 'incomplete', 'interception', 'throwaway')]
        cc = [r for r in aa if r['outcome'] == 'complete']
        if not rr and not pp:
            continue
        print(f"  down {d}          {len(rr) + len(pp):5d}  {pct(len(pp), len(rr) + len(pp)):5.1f}"
              f"  {st.mean(r['yards'] for r in rr) if rr else 0:5.2f}  {pct(len(cc), len(aa)):5.1f}"
              f"  {sum(r['yards'] for r in cc) / len(aa) if aa else 0:5.2f}")
    # clock mode
    co = [r for r in runs + passes if r['clockOut']]
    coc = [r for r in co if r['kind'] == 'pass' and r['outcome'] == 'complete']
    cor = [r for r in co if r['kind'] == 'run' or r['outcome'] == 'scramble']
    print(f"  CLOCK MODE: {len(co)} snaps ({pct(len(co), len(runs) + len(passes)):.1f}%), "
          f"sideline calls {sum(bool(r['sideline']) for r in co)}; catches out of bounds "
          f"{pct(sum(bool(r['oob']) for r in coc), len(coc)):.0f}% of {len(coc)}, carries out "
          f"{pct(sum(bool(r['oob']) for r in cor), len(cor)):.0f}% of {len(cor)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=20)
    ap.add_argument('--out')
    ap.add_argument('--seed', type=int, default=20260927)
    ap.add_argument('--report', nargs='*', help='report saved row files instead of playing')
    ap.add_argument('--set', nargs='*', default=[], help='engine flags, e.g. QB_PROTECTS_HIMSELF=0')
    a = ap.parse_args()
    for kv in a.set:
        k, v = kv.split('=')
        setattr(FS, k, v not in ('0', 'False', 'false'))
    if a.report:
        rows = [r for f in a.report for r in json.load(open(f))]
        report(rows, len({(f, r['game']) for f in a.report for r in json.load(open(f))}))
        return
    rows = play(a.games, seed=a.seed)
    if a.out:
        json.dump(rows, open(a.out, 'w'))
    report(rows, a.games)


if __name__ == '__main__':
    main()
