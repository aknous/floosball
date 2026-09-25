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
sys.path.insert(0,'/Users/andrew/Projects/floosball')
import realroster_check as RR, initiative as I, field_state as FS
P = RR.P

def carry(rng):
    rb = rng.choice(P['RB']); te = rng.choice(P['TE'])
    wr1, wr2 = rng.choice(P['WR']), rng.choice(P['WR'])
    qb = rng.choice(P['QB'])
    g = lambda p, n, d=80.0: float(p.get(n, d) or d)
    offAttrs, offSpeeds = {}, {}
    for slot, p in (('rb', rb), ('te', te), ('wr1', wr1), ('wr2', wr2), ('qb', qb)):
        offAttrs[slot] = {'agility': g(p,'agility'), 'power': g(p,'power'),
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
        b = rng.choice(P['RB'])
        offAttrs[slot] = {'blocking': g(b,'blocking')}
        offSpeeds[slot] = 80.0
    defAttrs, defSpeeds = {}, {}
    for slot, pool in (('de','TE'), ('lb','RB'), ('cb1','WR'), ('cb2','WR'), ('s','QB')):
        d = rng.choice(P[pool])
        defAttrs[slot] = {'agility': g(d,'agility'), 'power': g(d,'power'),
                          'tackling': 0.5*g(d,'power')+0.3*g(d,'speed')+0.2*g(d,'discipline'),
                          'discipline': g(d,'discipline'), 'instinct': g(d,'instinct'),
                          # ⚠️ A DEFENDER GAMBLES WITH THESE AND THE HARNESS NEVER SENT THEM.
                          # `CoverMan.desire` decides whether he goes for the ball or the man
                          # off flair, so with these defaulted every corner in the measured
                          # league had the identical temperament -- the same silence that hid
                          # the tight end's blocking for the life of this file.
                          'creativity': g(d,'creativity'), 'xFactor': g(d,'x_factor'),
                          'vision': g(d,'vision')}
        defSpeeds[slot] = g(d,'speed')
    for slot in FS.DEFENSE_LINE:
        d = rng.choice(P['TE'])
        defAttrs[slot] = {'agility': g(d,'agility'), 'power': g(d,'power'),
                          'tackling': 0.5*g(d,'power')+0.3*g(d,'speed')+0.2*g(d,'discipline'),
                          'discipline': g(d,'discipline'),
                          'creativity': g(d,'creativity'), 'xFactor': g(d,'x_factor')}
        defSpeeds[slot] = g(d,'speed')
    # ⚠️ THE ELEVENTH A SIDE, DRAWN LAST so every draw above lands on the same player it always
    # did. The blocking back is a tight end's body that only blocks; the second safety is drawn
    # from the same pool the first one is (S<-QB).
    h = rng.choice(P['TE'])
    offAttrs['hb'] = {'agility': g(h,'agility'), 'power': g(h,'power'),
                      'blocking': g(h,'blocking'), 'discipline': g(h,'discipline')}
    offSpeeds['hb'] = g(h,'speed')
    d = rng.choice(P['QB'])
    defAttrs['s2'] = {'agility': g(d,'agility'), 'power': g(d,'power'),
                      'tackling': 0.5*g(d,'power')+0.3*g(d,'speed')+0.2*g(d,'discipline'),
                      'discipline': g(d,'discipline'), 'instinct': g(d,'instinct'),
                      'creativity': g(d,'creativity'), 'xFactor': g(d,'x_factor'),
                      'vision': g(d,'vision')}
    defSpeeds['s2'] = g(d,'speed')
    sit = RR.situation(rng) if RR.SITUATIONS else None
    return ({'attrs': offAttrs, 'speeds': offSpeeds, 'situation': sit},
            {'attrs': defAttrs, 'speeds': defSpeeds})

if __name__ == "__main__":
    rng = random.Random(int(sys.argv[1]) if len(sys.argv)>1 else 7)
    ys=[]; depth=collections.defaultdict(list)
    for i in range(3000):
        off, dfn = carry(rng)
        def obs(field, phase, _d=depth):
            _d[field.tick].append(field.get('rb').x - field.los)
        r = I.resolveRun(off, dfn, gap=FS.GAP_ORDER[i % 6], rng=rng, observer=obs,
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
