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
import live_field as LF
import live_credit as LC
import live_powers as LP
import live_call as LCALL
import realrun_check as RN
import constants as C
from constants import RUN_CONCEPTS

import physical_resolver as PHYS
from physical_resolver import *  # noqa: F401,F403  (the harness reads the resolver's flags)
from physical_resolver import FG, PT, FS, _KICK_ROWS, _install

def recordRows(rows, current):
    """Wrap `Game.playCaller` so every snap appends one row to `rows` (the shape `report` reads), tagged with
    `current['game']`. Returns the original, to put back. Shared with `tools/parity_check.py --rows`."""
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
                   ret=phys.get('ret'), fumble=phys.get('fumble'),
                   note=((phys.get('rec') or {}).get('catchNote') or {}).get('kind'),
                   great=bool(((phys.get('rec') or {}).get('catchNote') or {}).get('great')),
                   tipped=bool((phys.get('rec') or {}).get('tipped')), batted=(phys.get('rec') or {}).get('battedBy'),
                   effort=bool(((phys.get('rec') or {}).get('catchNote') or {}).get('effort')),
                   bpath=((phys.get('rec') or {}).get('catchNote') or {}).get('path'),
                   bdetail=((phys.get('rec') or {}).get('catchNote') or {}).get('detail'),
                   sep=(phys.get('rec') or {}).get('arrivalSep'), miss=(phys.get('rec') or {}).get('missCause'),
                   dparts=(phys.get('rec') or {}).get('dropParts'),
                   cchance=(phys.get('rec') or {}).get('catchChance'),
                   landAir=(phys.get('rec') or {}).get('arrivalAir'), aimAir=(phys.get('rec') or {}).get('intendedAir'),
                   awayWhy=(phys.get('rec') or {}).get('throwawayWhy'),
                   oop=(phys.get('rec') or {}).get('outOfPocket'),
                   qbSpeed=(phys.get('rec') or {}).get('throwSpeed'),
                   releaseAt=(phys.get('rec') or {}).get('releaseAt'),
                   moves=[m[2] for m in ((phys.get('rec') or {}).get('moveLog') or ()) if m and m[0] == (phys.get('rec') or {}).get('target')],
                   target=(phys.get('rec') or {}).get('target'), route=(phys.get('rec') or {}).get('route'),
                   coverage=(phys.get('rec') or {}).get('coverage'),
                   airRec=(phys.get('rec') or {}).get('airYards'),
                   pressured=(phys.get('rec') or {}).get('pressured'), flinch=(phys.get('rec') or {}).get('throwFlinch'),
                   acc=(phys.get('rec') or {}).get('qbAccuracy'), sigma=(phys.get('rec') or {}).get('releaseSigma'),
                   # what the game clock was charged for the live ball (`calculatePlayDuration`): the whistle -- for a
                   # catch the tackle after it, where `seconds` is the catch
                   drained=getattr(p, '_physicalSeconds', None))
        rows.append(pre)

    FG.Game.playCaller = hooked
    return original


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
    _KICK_ROWS.clear()
    original = recordRows(rows, current)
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
    rows.extend(_KICK_ROWS)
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
    # ⚠️ HOW A PASS FAILED, NOT ONLY HOW OFTEN (2026-10-26, drops): league completion can be right because three wrong
    # rates cancel -- too many drops and breakups, too few balls nobody could catch. NFL 2023, FTN charting (nflverse), as
    # a share of attempts: dropped 3.7, defensed 9.6, not catchable 13.9, thrown away 4.1.
    att = [r for r in passes if r['outcome'] in ('complete', 'incomplete', 'interception', 'throwaway')]
    if att:
        inc = [r for r in att if r['outcome'] == 'incomplete']
        # a ball he went and got but could not hold is FTN's not-catchable, not a drop (`field_state.GREAT_CATCH_CHANCE`)
        noteOf = lambda r: 'off target' if (r.get('note') == 'dropped' and r.get('effort')) else r.get('note')
        mix = lambda k: pct(sum(noteOf(r) == k for r in inc), len(att))
        print(f"  INCOMPLETIONS of {len(att)} attempts: dropped {mix('dropped'):.1f}%, broken up {mix('broken up'):.1f}%, "
              f"off target {mix('off target'):.1f}% (of it, got to but not held {pct(sum(bool(r.get('effort')) for r in inc), len(att)):.1f}), "
              f"thrown away {pct(sum(r['outcome'] == 'throwaway' for r in att), len(att)):.1f}%, "
              f"other {pct(sum(noteOf(r) not in ('dropped', 'broken up', 'off target') for r in inc), len(att)):.1f}%   "
              f"NFL 3.7 / 9.6 / 13.9 / 4.1")
        nG = len({r.get('game') for r in passes}) or 1
        # ⚠️ TIPPED BALLS (`initiative._liveTip`), against NFL tracking (BDB 2021, 2018 weeks 1-8): 2.2% of attempts tipped,
        # 1.9% at or behind the line; of tipped balls 8% caught, 12% intercepted; 11% of interceptions off a tip
        live = [r for r in att if r.get('tipped') or r.get('batted')]
        bat = [r for r in att if r.get('batted')]
        ints = [r for r in att if r['outcome'] == 'interception']
        if att:
            print(f"  TIPPED {pct(len(live), len(att)):.2f}% of attempts (batted at the line {pct(len(bat), len(att)):.2f}%): "
                  f"caught {pct(sum(r['outcome'] == 'complete' for r in live), len(live) or 1):.0f}%, "
                  f"intercepted {pct(sum(r['outcome'] == 'interception' for r in live), len(live) or 1):.0f}%; "
                  f"{pct(sum(bool(r.get('tipped') or r.get('batted')) for r in ints), len(ints) or 1):.0f}% of interceptions off a tip"
                  f"   NFL 2.2% (1.9), 8%, 12%; 11%")
        print(f"  GREAT CATCHES {sum(bool(r.get('great')) for r in att)}: {sum(bool(r.get('great')) for r in att) / nG:.2f} a game")
    rets = [r['ret'] for r in passes if r.get('ret')]
    if rets:
        ry = sorted(x['yards'] for x in rets)
        print(f"  INT RETURNS {len(rets)}: {st.mean(ry):.1f} yds (median {ry[len(ry) // 2]:.1f}), "
              f"TD {pct(sum(x['touchdown'] for x in rets), len(rets)):.1f}%, 20+ {pct(sum(y >= 20 for y in ry), len(ry)):.0f}%, "
              f"out of bounds {pct(sum(x['outOfBounds'] for x in rets), len(rets)):.0f}%   NFL 12.6 (5.3), 10.7%, 28%, 16%")
    # ⚠️ BY PLAY TYPE, EACH OVER ITS OWN PLAYS (2026-10-19, the fumbles). This read every fumble -- sack fumbles included --
    # over runs and catches alone, against a quoted 60-65% lost, and showed 2.3% of touches, 46% lost: like for like the
    # league was on the NFL's (0.90% against 1.00%, 50% lost against 53%). NFL 2021-23 regular season, nflverse play-by-play.
    cats = (('designed runs', runs, 0.78, 58), ('scrambles', [r for r in passes if r['outcome'] == 'scramble'], 1.37, 48),
            ('completions', comp, 1.21, 51), ('sacks', [r for r in passes if r['outcome'] == 'sack'], 12.96, 52),
            ('runs + catches', runs + comp, 1.00, 53))
    print("  FUMBLES                  plays  fumbled  lost of them  returned TD   NFL fumbled / lost")
    for lbl, g, nflF, nflL in cats:
        f = [r for r in g if r.get('fumble')]
        lostN = sum(bool(r['fumble'].get('lost')) for r in f)
        print(f"  {lbl:<22}{len(g):7d}  {pct(len(f), len(g)):6.2f}%  {pct(lostN, len(f)):8.0f}%  "
              f"{sum(bool(r['fumble'].get('td')) for r in f):9d}     {nflF:5.2f}% / {nflL}%")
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
    kicks = lambda k: [r for r in rows if r['kind'] == 'kick:' + k]
    fgs, xps, punts, kos, ons = kicks('fg'), kicks('xp'), kicks('punt'), kicks('ko'), kicks('onside')
    others = {k: kicks(k) for k in ('pooch', 'squib', 'safety')}
    fakes = kicks('fake')
    if fgs or xps or punts or kos:
        print("  KICKS (physical)")
    if fgs:
        print(f"  field goals {len(fgs)}: good {pct(sum((r['points'] or 0) > 0 for r in fgs), len(fgs)):.1f}%, "
              f"blocked {pct(sum((r['outcome'] or '').startswith('blocked') for r in fgs), len(fgs)):.1f}%, "
              f"distance p50 {sorted(r['distance'] or 0 for r in fgs)[len(fgs) // 2]:.0f}   NFL 2018-20 ~84% good")
    if xps:
        print(f"  extra points {len(xps)}: good {pct(sum((r['points'] or 0) > 0 for r in xps), len(xps)):.1f}%   NFL 93.6")
    if punts:
        nets = [r['net'] for r in punts if r.get('net') is not None]
        print(f"  punts {len(punts)}: net {st.mean(nets) if nets else 0:.1f}, blocked "
              f"{pct(sum((r['outcome'] or '').startswith('blocked') for r in punts), len(punts)):.1f}%, returned "
              f"{pct(sum((r['outcome'] or '').startswith('return') for r in punts), len(punts)):.0f}%   NFL net 42")
    if kos:
        tb = pct(sum(r['outcome'] == 'touchback' for r in kos), len(kos))
        rr = [r['ret'] for r in kos if (r['outcome'] or '').startswith('return') and r.get('ret') is not None]
        st_ = [r['start'] for r in kos if r.get('possession') == 'receiving' and r.get('start') is not None]
        print(f"  kickoffs {len(kos)}: touchback {tb:.0f}%, returns {len(rr)} (p50 "
              f"{sorted(rr)[len(rr) // 2] if rr else 0:.1f} yds, TD {sum(r['td'] for r in kos)}), drive starts at the "
              f"{st.mean(st_) if st_ else 0:.1f}   NFL touchback 61%, return p50 21, start ~25")
    for k, rs in others.items():
        if rs:
            st_ = [r['start'] for r in rs if r.get('possession') == 'receiving' and r.get('start') is not None]
            print(f"  {k} kicks {len(rs)}: receiving team starts at the {st.mean(st_) if st_ else 0:.1f}, kicking team "
                  f"keeps {sum(r.get('possession') == 'kicking' for r in rs)}, return TD {sum(r['td'] for r in rs)}")
    if fakes:
        for of in ('punt', 'fg'):
            fs = [r for r in fakes if r.get('fakeOf') == of]
            if fs:
                print(f"  fake {of}s {len(fs)}: " + ', '.join(sorted(f"{r['fakeKind']} {(r['outcome'] or '').split(', ')[-1]}"
                                                                   for r in fs)))
    if ons:
        print(f"  onside kicks {len(ons)}: kicking team recovers "
              f"{pct(sum(r.get('possession') == 'kicking' for r in ons), len(ons)):.0f}%   NFL 8-14%")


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
