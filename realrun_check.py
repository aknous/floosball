"""The run model over REAL rosters -- the run counterpart to `realroster_check.py`.

    .venv/bin/python realrun_check.py [seed]


⚠️ THIS EXISTS BECAUSE EVERY RUN MEASUREMENT BEFORE IT USED `resolveRun({}, {})` -- EMPTY
ROSTERS, so every player on the field was the default 80 and nothing could differ between
carries except the contact rolls. It is the same trap `CLAUDE.md` records for the sack
curve, where a synthetic harness of uniformly-seeded teams "reproduced neither the real mean
nor the real tail and ranked candidates differently".

⚠️ IT MOVED THE ANSWER. Measured on the same build: empty rosters give ypc 4.18 with a
longest run of 13; real rosters give ypc 4.26 -- football's own number -- and a longest of
29. A model that looks like it has no long tail may simply have no players.

⚠️ ONE SEED IS NOT A MEASUREMENT. Across ten seeds of 3,000 carries each, ypc has a standard
deviation of 0.21 (range 3.91 to 4.58), stuffs 0.90 points and the 4-6 yard band 0.31. So a
ypc difference under about 0.4 between two single-seed runs is NOISE, and several reported
during this build were exactly that. Average several seeds before believing a mean has moved;
`CLAUDE.md` records the same trap costing a confident +2.09 pts/game on a change that may have
done nothing to scoring.

⚠️ AND IT SHOWS WHAT DOES NOT VARY. The back's depth at each turn has a standard deviation
of 0.04, 0.37 and 0.78 yards over 3,000 real carries, so a carry is still largely decided by
WHICH TURN he is contacted on: turn 2 is about a yard, turn 3 about six. That is where the
residual spike at +1 and the low stuff rate both come from, and it is the next thing to
attack -- the front aligns as a flat wall at x=+1.0 and everyone crosses it at the same
moment.
"""
import sys, random, statistics as st, collections
import os
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import realroster_check as RR, initiative as I, field_state as FS
P = RR.P

# ⚠️ A RUN IS CALLED FOR A SITUATION TOO (owner, 2026-09-26, after the same fix for passes). The
# harness cycled the six gaps evenly -- a run outside the tackle as often as one up the middle --
# ran every carry as the default `inside` concept, and knew field position but no down or
# distance. A carry now draws a real NFL designed-run situation (nflverse 2023-24,
# data/nfl_run_situations.json) and the game's own concept weights call it (`RUN_CONCEPTS`, with
# the short-yardage tilt to power from `Game._selectRunConcept`), then a gap type from that
# concept's own mix. Mapped onto the field's gaps BY POSITION: the game's A gap (center-guard) is
# the field's 'B' at +/-1.1, its B gap (guard-tackle) the field's 'C' at +/-3.35, its C gap the
# field's 'D' outside the tackle -- the field's names run one off football's. Power runs as the
# field's `inside`; sweep, draw and counter are their own concepts. ⚠️ THE COUNTER IS NOT CALLED
# (owner, 2026-09-26: *"stop calling counters for now"*): its pull is too long for the back's
# timing and it measured 3.17 ypc against 3.89 for the same carries run straight (see the note in
# `field_state.offenseJob`). Its share goes to the other concepts in proportion. The sneak is left
# out (the field always hands to the back). Left out as in the pass harness: score, clock, coach
# and gameplan.
_RUN_SITUATIONS = None
_GAP_ON_FIELD = {'A-gap': 'B', 'B-gap': 'C', 'C-gap': 'D'}
_CONCEPT_ON_FIELD = {'sweep': 'sweep', 'power': 'inside', 'draw': 'draw', 'counter': 'counter'}
_NOT_CALLED = {'sneak', 'counter'}


def runSituation(rng):
    """A real NFL designed-run situation: down, distance, yards to the end zone, and the hash."""
    global _RUN_SITUATIONS
    import bisect, json, os
    if _RUN_SITUATIONS is None:
        rows = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                           'data', 'nfl_run_situations.json')))['rows']
        total, cum = 0, []
        for down, ytg, yl, k in rows:
            total += k
            cum.append((total, down, ytg, yl))
        _RUN_SITUATIONS = (total, [c[0] for c in cum], cum)
    total, keys, cum = _RUN_SITUATIONS
    _, down, ytg, yl = cum[min(bisect.bisect_right(keys, rng.random() * total), len(cum) - 1)]
    r = rng.random()
    if r < RR.HASH_SHARES[0][1]:
        hashY = -FS.HASH_Y
    elif r < RR.HASH_SHARES[0][1] + RR.HASH_SHARES[1][1]:
        hashY = FS.HASH_Y
    else:
        hashY = (2.0 * rng.random() - 1.0) * FS.HASH_Y
    return {'down': down, 'ytg': min(ytg, yl), 'toEndzone': float(yl) - 0.5 + rng.random(),
            'hashY': round(hashY, 2)}


def callRun(sit, rng):
    """The game's run call on this situation: (field gap, field concept, the game's concept)."""
    from constants import RUN_CONCEPTS
    shortYardage = sit['ytg'] <= 2 or sit['toEndzone'] <= 5
    weights = {}
    for name, c in RUN_CONCEPTS.items():
        if name in _NOT_CALLED:
            continue
        w = c['base']
        if shortYardage:
            w *= 2.4 if name == 'power' else 0.35
        weights[name] = w
    pick = rng.random() * sum(weights.values())
    for name, w in weights.items():
        pick -= w
        if pick <= 0:
            break
    gaps = RUN_CONCEPTS[name]['gaps']
    if shortYardage and name == 'power':
        gaps = {'A-gap': 0.60, 'B-gap': 0.30, 'C-gap': 0.10}   # the game's short-yardage power mix
    pick = rng.random() * sum(gaps.values())
    for gapType, w in gaps.items():
        pick -= w
        if pick <= 0:
            break
    side = 'left' if rng.random() < 0.5 else 'right'
    return f"{_GAP_ON_FIELD[gapType]}-{side}", _CONCEPT_ON_FIELD[name], name


def carry(rng):
    rb = RR.draw(rng, 'RB', ('off', 'rb')); te = RR.draw(rng, 'TE', ('off', 'te'))
    wr1, wr2 = RR.draw(rng, 'WR', ('off', 'wr1')), RR.draw(rng, 'WR', ('off', 'wr2'))
    qb = RR.draw(rng, 'QB', ('off', 'qb'))
    g = lambda p, n, d=80.0: float(p.get(n, d) or d)
    offAttrs, offSpeeds = {}, {}
    for slot, p in (('rb', rb), ('te', te), ('wr1', wr1), ('wr2', wr2), ('qb', qb)):
        offAttrs[slot] = {'agility': g(p,'agility'), 'power': g(p,'power'), **RR._sizeOf(p),
                          'creativity': g(p,'creativity'), 'xFactor': g(p,'x_factor'),
                          'instinct': g(p,'instinct'), 'discipline': g(p,'discipline'),
                          # ⚠️ THE TIGHT END IS THE RUNNER'S LEAD BLOCKER AND HIS BLOCKING
                          # NEVER REACHED THE FIELD. Production weights this attribute at 26%
                          # of the line contest on every carry; the harness was handing over
                          # agility and power and letting `blocking` default to 80, so every
                          # tight end in the league blocked identically.
                          'blocking': g(p,'blocking'),
                          'vision': g(p,'vision')}
        offSpeeds[slot] = g(p,'speed')
    # the line: nameless, league average, with real spread on the blocking attribute
    for slot in FS.OFFENSE_LINE:
        b = RR.draw(rng, 'RB', ('off', 'line'))
        offAttrs[slot] = {'blocking': g(b,'blocking')}
        offSpeeds[slot] = 80.0
    # ⚠️ ONE BUILDER FOR EVERY DEFENDER (`realroster_check.defenderAttrs`), in the same draw order
    # as before, so the pass and run fields cannot describe the same defender two ways.
    defAttrs, defSpeeds = {}, {}
    for slot, pool in (('de','TE'), ('lb','RB'), ('cb1','WR'), ('cb2','WR'), ('s','QB')):
        d = RR.draw(rng, pool, ('def', slot))
        defAttrs[slot] = RR.defenderAttrs(d)
        defSpeeds[slot] = g(d,'speed')
    for slot in FS.DEFENSE_LINE:
        d = RR.draw(rng, 'TE', ('def', slot))
        defAttrs[slot] = RR.defenderAttrs(d)
        defSpeeds[slot] = g(d,'speed')
    # ⚠️ THE ELEVENTH A SIDE, DRAWN LAST so every draw above lands on the same player it always
    # did. The blocking back is a tight end's body that only blocks; the second safety is drawn
    # from the same pool the first one is (S<-QB).
    h = RR.draw(rng, 'TE', ('off', 'hb'))
    offAttrs['hb'] = {'agility': g(h,'agility'), 'power': g(h,'power'),
                      'blocking': g(h,'blocking'), 'discipline': g(h,'discipline')}
    offSpeeds['hb'] = g(h,'speed')
    d = RR.draw(rng, 'QB', ('def', 's2'))
    defAttrs['s2'] = RR.defenderAttrs(d)
    defSpeeds['s2'] = g(d,'speed')
    call = None
    if RR.SITUATIONS:
        sit = runSituation(rng)
        call = callRun(sit, rng)
    else:
        sit = None
    expects = ((RR.EXPECTS_CALL if RR.EXPECTS_CALL is not None else RR.defenseExpects(sit, rng))
               if (sit is not None and RR.DEFENSE_READS) else None)
    return ({'attrs': offAttrs, 'speeds': offSpeeds, 'situation': sit, 'call': call},
            {'attrs': defAttrs, 'speeds': defSpeeds, 'expects': expects,
             'front': RR.defenseFront(sit, expects) if expects else None})

if __name__ == "__main__":
    rng = random.Random(int(sys.argv[1]) if len(sys.argv)>1 else 7)
    ys=[]; depth=collections.defaultdict(list)
    for i in range(3000):
        off, dfn = carry(rng)
        def obs(field, phase, _d=depth):
            _d[field.tick].append(field.get('rb').x - field.los)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        r = I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, observer=obs,
                         formation=rng.choice(FS.RUN_FORMATIONS))
        ys.append(r['yards'])
    ys.sort(); n=len(ys)
    print(f"  REAL ROSTERS, {n} carries")
    print(f"    ypc {st.mean(ys):5.2f}   stuffs {100*sum(1 for y in ys if y<=0)/n:4.1f}%"
          f"   20+ {100*sum(1 for y in ys if y>=20)/n:4.1f}%   4-6yd {100*sum(1 for y in ys if 4<=y<=6)/n:4.1f}%")
    print(f"    p10 {ys[n//10]:4.1f}  p25 {ys[n//4]:4.1f}  p50 {ys[n//2]:4.1f}  p75 {ys[3*n//4]:4.1f}  p90 {ys[int(.9*n)]:4.1f}  max {ys[-1]:3.0f}")
    print(f"    real: ypc 4.26, stuffs ~18%, 20+ ~2.5%, 4-6yd ~17%, p50 3.0, p90 10.0")
    print(f"\n    the back's depth by turn (sd was 0.02-0.26 with empty rosters):")
    for t in sorted(depth)[:5]:
        v=depth[t]
        print(f"      turn {t}: mean {st.mean(v):+6.2f}   sd {st.pstdev(v):5.2f}   n={len(v)}")
