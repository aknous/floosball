"""Passing drills, the basics first (owner, 2026-10-11: *"start with the basics, just route running for receivers,
passing, and catching, no defenders yet. we can put some artificial obstacles that the receivers have to get around or
the QB has to avoid with their pass"*).

PITCH AND CATCH: a quarterback in the gun and one receiver, nobody else on the field. The receiver runs a route from the
engine's tree (`routes.ROUTE_TREE`, his `RunRoute` job), the engine's own passer reads him, times the throw and lets it
go (`initiative.resolve`, the live loop), and the ball flight and the catch are the game's (`field_state`). With no
defender every window is wide open, so what this measures is the throw and the catch themselves: how often the ball is
caught, and when it is not, why -- off target (out of his reach), dropped (in his reach, not held), feet out -- plus
when it comes out, how long it flies and where it is caught. The NFL's wide-open throws (the engine's own window
measure 75+ on the QB decision replay) complete 93% short and 81% intermediate.

Every man is league-average (`RATING`) unless a drill sweeps one. Usage:
    python tools/viewer/pass_drills.py [--reps N]       per-route table
    python tools/viewer/pass_drills.py --man [--reps N] against one man corner, press and off, beside the NFL
The Drill Room shows one rep of each route from each alignment (`pitchDrill`, registered in `drills.play`)."""
import dataclasses, json, logging, math, os, random, sys, time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

RATING = 80.0
LOS = 30.0                      # the line, own 30: room for every route and nothing near a goal line
QB_DEPTH = 5.0                  # in the gun
WIDE_Y = 12.0                   # split of a wide receiver from the ball (yd); the slot is SLOT_Y
SLOT_Y = 5.0
# the playbook's called drop for a route of each tier (`initiative_resolver._dropbackDepth`: 0 / 2 / 4 / 6 steps)
CALL_DEPTH = {'short': 3.0, 'medium': 5.0, 'long': 7.0, 'deep': 7.0}
# ⚠️ FROM THE GUN A DEEP ROUTE GETS THE LONG DROP (owner, 2026-10-13: *"fix the drill passer's deep-throw timing"*). The
# engine's gun drop for a called depth (`field_state.offenseJob`: its under-centre time at `GUN_DROP_PACE`) is 1.0 / 2.3 /
# 3.5 / 4.8 yd for 3 / 5 / 7 / 9; the NFL's gun passer drops 3.2 yd on a go, 3.0 on a post, 3.8 on a corner (BDB 2026,
# `dropback_distance`, traditional, medians) -- the long call's. On the deep call he set 9.8 deep at 2.88 s and threw
# a go at 3.17 (NFL 2.4).
MAN_GAP = {'press': 2.0, 'off': 5.3}   # yd deeper than his receiver at the snap (NFL medians, `bdb2026_man_separation`)
SEP_TIMES = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)   # receiver to his corner at these times (`bdb2026_man_separation.TIMES`)
AFTER_CATCH_SECONDS = 1.0        # he runs on this long after a catch, so the film shows it in his hands
SKIP_ROUTES = ('screen', 'nowScreen', 'rbScreen')     # a screen is a different play: blockers out in front
ATTRS = ('agility', 'power', 'tackling', 'reach', 'vision', 'instinct', 'discipline', 'creativity', 'xFactor', 'hands',
         'ballSkills', 'poise', 'focus', 'speed')


# ── what each job's decisions cost (owner, 2026-10-13: *"make sure decision making for each skill doesnt get too
# expensive"*). Every man's look goes through `FieldState._defaultTarget`; timed there, per job (the live objective's
# class), it is that skill's own cost, apart from the field stepping around it. `decisionCost` reads it off a rep's
# results.
def _timedDecisions(FS, costs):
    orig = FS.FieldState._defaultTarget

    def timed(self, a, before=None):
        t0 = time.perf_counter()
        out = orig(self, a, before)
        name = type(FS.liveObjective(a)).__name__ if FS.liveObjective(a) is not None else '-'
        c = costs.setdefault(name, [0, 0.0])
        c[0] += 1
        c[1] += time.perf_counter() - t0
        return out
    return orig, timed


def decisionCost(rows):
    """One line per job: ms per decision, and decisions per rep, over the reps' `decisions`."""
    tot = {}
    for r in rows:
        for k, (n, sec) in (r.get('decisions') or {}).items():
            t = tot.setdefault(k, [0, 0.0])
            t[0] += n
            t[1] += sec
    reps = max(1, sum(1 for r in rows if r.get('decisions')))
    return '  decision cost: ' + ' | '.join('%s %.3f ms x %.0f/rep' % (k, 1000.0 * sec / max(1, n), n / reps)
                                           for k, (n, sec) in sorted(tot.items(), key=lambda kv: -kv[1][1]))


def pitchConfigs():
    import routes as R
    return [(name, align) for name in R.ROUTE_TREE if name not in SKIP_ROUTES for align in ('wide', 'slot')]


def pitchRep(route, align, seed, mark=None, attrs=None, qbAttrs=None, cover=None, cbAttrs=None, gap=None, lever=0.0,
             job=None, safety=None, safetyAt=None, sAttrs=None, pair=None, rush=None, rollout=None, wideY=None):
    """One throw to one receiver on air -- or, with `cover` ('press' / 'off'), against one corner in man coverage, lined
    up as a game lines him up (head-up on his man at `CORNER_DEPTH_BY_TECHNIQUE`, `CoverMan` on him). Returns what
    happened, read off the engine's own outcome, and with a corner how far apart the two were (`SEP_TIMES`, the
    throw, the catch)."""
    import field_state as FS
    import initiative as I
    import routes as R
    rng = random.Random(seed)
    f = FS.FieldState(lineOfScrimmage=LOS, rng=rng, hashY=0.0)
    base = {k: RATING for k in ATTRS}
    rec = 'wr1'
    y = WIDE_Y if align == 'wide' else SLOT_Y
    if wideY is not None:
        y = wideY
    f.addActor('qb', FS.OFFENSE, LOS - QB_DEPTH, 0.0, dict(base, **(qbAttrs or {})), speed=RATING)
    f.addActor(rec, FS.OFFENSE, LOS - 0.5, y, dict(base, **(attrs or {})),
               speed=float((attrs or {}).get('speed', RATING)))
    qb, wr = f.get('qb'), f.get(rec)
    for k in ('armStrength', 'accuracy', 'vision', 'instinct', 'poise', 'discipline', 'focus', 'creativity', 'xFactor'):
        setattr(qb, k, float((qbAttrs or {}).get(k, RATING)))
    qb.reaction = FS.reactionOf(float(qb.instinct))
    tier = R.ROUTE_TREE[route]['tier']
    # ⚠️ A SECOND RECEIVER, THE OTHER SIDE (owner, 2026-10-13: *"the old safety seems to break for the receiver
    # immediately, possibly because theres only one receiver?"*). With one man on the field the deep middle has nothing to
    # choose between and the passer nothing to look away from. `pair`: route, its corner's cover/gap/lever and attributes,
    # and the read order.
    rec2, wr2, y2 = None, None, None
    if pair:
        rec2, y2 = 'wr2', (pair['y'] if pair.get('y') is not None else -y)
        f.addActor(rec2, FS.OFFENSE, LOS - 0.5, y2, dict(base, **(pair.get('attrs') or {})),
                   speed=float((pair.get('attrs') or {}).get('speed', RATING)))
        wr2 = f.get(rec2)
    # the game's own passer for this drop (`field_state.offenseJob`): the call's depth, and from the gun a steady retreat
    if pair:
        tier = max((tier, R.ROUTE_TREE[pair['route']]['tier']), key=lambda t: list(CALL_DEPTH).index(t))
    routesCalled = {rec: route, **({rec2: pair['route']} if pair else {})}
    qb.objective = FS.offenseJob(qb, FS.OffenseCall(kind='pass', routes=routesCalled,
                                                    dropDepth=CALL_DEPTH.get(tier, 5.0),
                                                    rollout=float(rollout or 0.0)), f)
    wr.objective = FS.RunRoute(route=route, stemY=y)
    if pair:
        wr2.objective = FS.RunRoute(route=pair['route'], stemY=y2)
    cb = None
    if cover:
        # ⚠️ AGAINST HIS RECEIVER AT THE NFL'S GAP, NOT THE GAME'S DEPTH (`MAN_GAP`): a game stands him a fixed depth
        # past the line, with its receivers ON the line, where the NFL's line up 1.3 yd behind it (BDB 2026, 2023,
        # targeted WRs at the snap, median) -- so a game's press corner is 1.0 yd off his man (NFL 2.0) and its off
        # corner 6.0 (NFL 5.3). The drill compares the coverage, so it starts from the NFL's alignment.
        inward = -1.0 if y > 0.0 else 1.0
        f.addActor('cb1', FS.DEFENSE, wr.x + (MAN_GAP[cover] if gap is None else gap), y + inward * lever,
                   dict(base, **(cbAttrs or {})),
                   speed=float((cbAttrs or {}).get('speed', RATING)))
        cb = f.get('cb1')
        cb.technique = cover
        cb.fx, cb.fy = -1.0, 0.0                       # facing the ball, as `align` stands the defence
        if COVER_FOLLOW or job == 'follow':
            import football_skills as _FK
            cb.objective = _FK.CoverFollow(mark=rec)      # follow him, then play the ball (`football_skills.CoverFollow`)
        elif COVER_RACE:
            import football_skills as _FK
            cb.objective = _FK.CoverRace(mark=rec)        # the coverage direction (`football_skills.CoverRace`)
        else:
            cb.objective = FS.CoverMan(mark=rec)
        if pair:
            inward2 = -1.0 if y2 > 0.0 else 1.0
            c2 = pair.get('cover', cover)
            f.addActor('cb2', FS.DEFENSE, wr2.x + (MAN_GAP[c2] if pair.get('gap') is None else pair['gap']),
                       y2 + inward2 * pair.get('lever', 0.0), dict(base, **(pair.get('cbAttrs') or {})),
                       speed=float((pair.get('cbAttrs') or {}).get('speed', RATING)))
            cb2 = f.get('cb2')
            cb2.technique = c2
            cb2.fx, cb2.fy = -1.0, 0.0
            import football_skills as _FK
            cb2.objective = _FK.CoverFollow(mark=rec2) if (COVER_FOLLOW or job == 'follow') else FS.CoverMan(mark=rec2)
    sf = None
    if safety:
        # Cover 1's deep middle, where the NFL's lines up (`safetyAt`: yd past the line, yd across from the ball toward
        # the receiver's side; `bdb2026_deep_safety.py`): the new skill (`football_skills.CoverDeep`) or the game's
        # deep help (`DeepHelp`, single high)
        sd, sacross = safetyAt if safetyAt is not None else (13.6, -1.0)
        f.addActor('s', FS.DEFENSE, LOS + sd, sacross * (1.0 if y > 0.0 else -1.0), dict(base, **(sAttrs or {})),
                   speed=float((sAttrs or {}).get('speed', RATING)))
        sf = f.get('s')
        sf.fx, sf.fy = -1.0, 0.0
        if safety == 'new':
            import football_skills as _FK
            sf.objective = _FK.CoverDeep()
        else:
            sf.objective = FS.DeepHelp(depth=sd)
    if rush:
        # ⚠️ A FREE RUSHER WHO COMES AFTER A WHILE (owner, 2026-10-13: *"add a defender that starts to pursue the QB after
        # a certain amount of time to force them to make a decision"*): lined up a yard off the ball at the left or right
        # edge (D gap) or up the middle, he stands until `rush['delay']`, then rushes (`RushPasser`).
        ry = {'left': FS.GAPS['D-left'], 'right': FS.GAPS['D-right'], 'middle': 0.0}[rush.get('side', 'right')]
        if rush.get('y') is not None:
            ry = rush['y']
        f.addActor('de', FS.DEFENSE, LOS + 1.0, ry, dict(base, **(rush.get('attrs') or {})),
                   speed=float((rush.get('attrs') or {}).get('speed', RATING)))
        de = f.get('de')
        de.fx, de.fy = -1.0, 0.0
        de.objective = DelayedRush(startAt=float(rush.get('delay', 1.5)))
    f.ballCarrier = 'qb'
    tracked = [k for k in (rec, rec2, 'cb1', 'cb2', 's', 'de', 'qb') if k and f.get(k) is not None]
    seps = []
    track = []
    concept = {'receivers': {k: {'route': v} for k, v in routesCalled.items()},
               'order': list(pair.get('order') or [rec, rec2]) if pair else [rec], 'patience': 1}
    qbDict = {k: float(getattr(qb, k, RATING)) for k in ('armStrength', 'accuracy', 'vision', 'instinct', 'poise',
                                                         'discipline', 'focus', 'creativity', 'xFactor', 'speed',
                                                         'agility', 'power')}
    st = I.PlayState.__new__(I.PlayState)
    st.__dict__.update(dict(rng=rng, concept=concept, depth=qb.objective.depth, round=0, ballOut=None, outcome=None,
                            target=None, openness=None, sackedBy=None, coverageCall='man', zoneCall=False,
                            carrierMoves=[], pressured=False, pressuredNow=False, forced=False, looks={}, yac=None,
                            sepAtCatch=None, airYards=None, tackleSeconds=None, flight=None, ballFlight=None,
                            throwQuality=None, overthrown=False, contested=None, tackledBy=None, interceptedBy=None,
                            pursuitSlots=[], pressures=0, busyUntil=0.0, now=0.0,
                            receivers=[dict(route=v, slot=k, jamRoundsLost=0, cushionPenalty=0.0, jamResolved=False)
                                       for k, v in routesCalled.items()],
                            qb=qbDict, defenders={}, los=LOS, field=f, blitzers=[], varied=None))
    got = {}
    saved = (I.PlayState, I._pocketContest, I.carryUntilDown, FS._resolveArrival, FS.BallInAir.__init__)
    origArrival, origBall = FS._resolveArrival, FS.BallInAir.__init__

    def arrival(field, rr):
        out = origArrival(field, rr)
        b = field.ball
        got['arrival'] = dict(kind=out[0], dR=round(out[2], 2) if out[2] is not None else None, at=round(field.clock, 2),
                              z=round(float(getattr(b, 'z', 0.0)), 2) if b is not None else None)
        r0 = field.get(rec)
        if out[2] is not None and r0 is not None and b is not None:
            # how he got to it: both hands, one hand at full stretch, or a dive past his standing reach
            z = float(getattr(b, 'z', 0.0))
            got['arrival']['hands'] = ('dive' if out[2] > FS.standingCatchReach(r0)
                                       else 'two hands' if out[2] <= FS.twoHandReach(r0, z) else 'one hand')
        r = field.get(rec)
        if b is not None and r is not None:
            got['arrival'].update(ballX=round(b.at[0], 2), ballY=round(b.at[1], 2), rx=round(r.x, 2), ry=round(r.y, 2))
        return out

    def ball(self, *a, **k):
        origBall(self, *a, **k)
        got.setdefault('release', round(f.clock, 2))
        got.setdefault('aimedAt', (round(self.at[0], 2), round(self.at[1], 2)))
        q = f.get('qb')
        got.setdefault('qbAt', (round(q.x, 2), round(q.y, 2)))
        got.setdefault('qbV', (round(q.vxs, 2), round(q.vys, 2)))

    origStep = FS.FieldState.step

    def logged(self, *a, **k):
        out = origStep(self, *a, **k)
        if self is f and cb is not None:
            seps.append((round(f.clock, 3), math.hypot(wr.x - cb.x, wr.y - cb.y)))
        if self is f and rush:
            de_ = f.get('de')
            if de_ is not None and de_.objective is not None and type(de_.objective).__name__ == 'Wait' \
                    and f.clock >= de_.objective.startAt - 1e-9:
                de_.objective = FS.RushPasser()          # his delay is up: now he is a rusher, and looks it
                de_.heldTarget = None
        if self is f and (sf is not None or rush or rollout):
            track.append(dict(t=f.clock, **{k: (f.get(k).x, f.get(k).y) for k in tracked if f.get(k) is not None}))
        return out

    FS.FieldState.step = logged
    I.PlayState = lambda *a, **k: st
    if not rush:
        I._pocketContest = lambda *a, **k: None      # nobody to get home; with a rusher the pocket is real
    # ⚠️ AFTER THE CATCH HE RUNS ON A MOMENT, ON THE ENGINE'S OWN CARRY (owner, 2026-10-12, watching the Drill Room: *"where
    # the ball ends up at the end of the drill rep is often shown away from the actual body of the receiver"*). The rep
    # stopped on the frame of the catch, and a catch is made where the ball first meets his hand -- up to a yard from his
    # middle with both hands, more with one -- so the film ended with the ball out at his fingertips. A second of carry
    # brings it in and shows him tuck it and go; the drill's yards are still the catch's.
    origCarry = I.carryUntilDown
    I.carryUntilDown = lambda field, carrier, rng, *a, **k: dict(
        origCarry(field, carrier, rng, maxSeconds=AFTER_CATCH_SECONDS), yards=0.0)
    FS._resolveArrival, FS.BallInAir.__init__ = arrival, ball
    costs = {}
    origTarget, FS.FieldState._defaultTarget = _timedDecisions(FS, costs)
    was = FS.BALANCE_ENABLED
    try:
        out = I.resolve({'qb': qbDict}, {}, concept, st.depth, rng=rng, maxSeconds=8.0)
    finally:
        I.PlayState, I._pocketContest, I.carryUntilDown, FS._resolveArrival, FS.BallInAir.__init__ = saved
        FS.FieldState._defaultTarget = origTarget
        FS.FieldState.step = origStep
        FS.BALANCE_ENABLED = was
    note = getattr(f, 'catchNote', None) or {}
    if note.get('kind') == 'broken up' and note.get('how') in ('hit', 'hands') and cb is not None:
        # ⚠️ FILM ONLY. Knocked loose, the corner reaches him inside the catch window (`field_state.CATCH_HIT_SECONDS`),
        # after the ball has arrived -- and the play is over at the arrival. The film runs on that long, the receiver
        # pulling up and the corner arriving, so it does not show the ball coming out with the corner two yards off.
        end = f.clock + FS.CATCH_HIT_SECONDS
        reach = 2.0 * FS.BODY_RADIUS + FS.armsOf(float(getattr(cb, 'reach', RATING)))
        raked = False
        while f.clock < end - 1e-6:
            # he runs on along his line and pulls up; the corner runs at him where he is now
            target = {rec: (wr.x + wr.vxs * 0.3, wr.y + wr.vys * 0.3), 'cb1': (wr.x, wr.y)}
            f.step(min(FS.STEP_SECONDS, end - f.clock), targets=target)
            gap = math.hypot(wr.x - cb.x, wr.y - cb.y)
            if mark is not None and not raked and gap <= reach:
                # his arm in at the ball in the receiver's hands, drawn as the film draws any reach (`export.Tape.reach`)
                raked = True
                mark('rakes at it', 'cb1', off=[round((f.realX(wr.x) - f.realX(cb.x)) * 10),
                                                round((f.realY(wr.y) - f.realY(cb.y)) * 10), 12],
                     hands='one', gap=round(gap, 2))
    sepAt = lambda t: (min(seps, key=lambda s_: abs(s_[0] - t))[1] if seps and t is not None and t <= seps[-1][0] + 1e-6
                       else None)
    coverInfo = {}
    if cb is not None:
        coverInfo = dict(cover=cover, sepThrow=sepAt(got.get('release')), sepCatch=sepAt((got.get('arrival') or {}).get('at')),
                         **{'sep%.1f' % t: sepAt(t) for t in SEP_TIMES})
        coverInfo = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in coverInfo.items()}
    arr = got.get('arrival') or {}
    if rush or rollout:
        coverInfo.update(_pressureInfo(track, got, out, rush or {}, LOS))
    if sf is not None:
        tg = out.get('target') or rec
        coverInfo.update(_safetyInfo(track, got.get('release'), arr.get('at'), got.get('aimedAt'), tg,
                                     'cb2' if tg == rec2 else 'cb1'))
        coverInfo['target'] = tg
        coverInfo['targetRoute'] = routesCalled.get(tg)
    return {'drill': 'pitch', 'route': route, 'align': align, 'outcome': out['outcome'],
            'why': note.get('kind') if out['outcome'] != 'complete' else 'caught',
            'release': got.get('release'), 'arrive': arr.get('at'),
            'flight': round(arr['at'] - got['release'], 2) if arr.get('at') is not None and got.get('release') else None,
            'air': round(out['airYards'], 1) if out.get('airYards') is not None else
                   (round(got['aimedAt'][0] - LOS, 1) if got.get('aimedAt') else None),
            'missBy': arr.get('dR'), 'ballZ': arr.get('z'), 'overthrown': out.get('overthrown'),
            'hands': arr.get('hands'),
            'throwQuality': out.get('throwQuality'), 'who': rec, 'decisions': costs, **coverInfo,
            # where it came down against where he was, along and across the throw (`bdb2026_throw_scatter.py`'s measure)
            **_scatter(got.get('qbAt'), arr)}


def _waitClass():
    import field_state as FS

    # ⚠️ HE WAITS AS A MAN STANDING STILL AND BECOMES A RUSHER WHEN HE GOES. A job is recognised by its name
    # (`field_state.isJob` -- what a watcher sees is behaviour): named a rusher from the snap, the passer felt a free
    # man six yards away as one coming at full speed and threw from the catch at 1.1-2.1 s whatever the delay; named
    # anything else he felt nobody even once he came, and was sacked standing at the top of his drop. `pitchRep`
    # swaps him to `RushPasser` at `startAt`.
    @dataclasses.dataclass
    class Wait(FS.Objective):
        """Stand where he is until `startAt`."""
        startAt: float = 1.5

        def target(self, a, field, at):
            return (a.x, a.y)

        def intent(self, a, field) -> str:
            return 'waiting to go'
    return Wait


_Wait = None


def DelayedRush(startAt=1.5):
    global _Wait
    if _Wait is None:
        _Wait = _waitClass()
    return _Wait(startAt=startAt)


def _pressureInfo(track, got, out, rush, los):
    """What the passer did with a free rusher on the way: the outcome, when, where he was, and for a throw how fast he
    was moving and which way against the throw (`bdb2026_throw_on_run.py`'s measures)."""
    info = dict(rushDelay=rush.get('delay'), rushSide=rush.get('side'), qbOutcome=out.get('outcome'),
                decidedAt=round(float(out.get('seconds') or 0.0), 2))
    rel = got.get('release')
    if rel is not None and got.get('qbV') is not None:
        vx, vy = got['qbV']
        sp = math.hypot(vx, vy)
        info['qbSpeed'] = round(sp, 2)
        qx, qy = got['qbAt']
        ax, ay = got.get('aimedAt') or (qx, qy)
        tx, ty = ax - qx, ay - qy
        tn = math.hypot(tx, ty)
        if sp > 0.5 and tn > 0.5:
            info['qbThrowAngle'] = round(math.degrees(math.acos(max(-1.0, min(1.0, (vx * tx + vy * ty) / (sp * tn))))), 1)
        info['qbDepth'] = round(los - qx, 2)
    if track and 'qb' in track[0]:
        info['qbAcross'] = round(abs(track[-1]['qb'][1] - track[0]['qb'][1]) if rel is None else
                                 abs(min(track, key=lambda t: abs(t['t'] - rel))['qb'][1] - track[0]['qb'][1]), 2)
    if track and 'qb' in track[0] and 'de' in track[0]:
        near = min(math.hypot(t['qb'][0] - t['de'][0], t['qb'][1] - t['de'][1]) for t in track
                   if rel is None or t['t'] <= rel + 1e-6)
        info['rusherClosest'] = round(near, 2)
    return info


SAFETY_BREAK_SPEED = 3.0         # yd/s at the landing spot after the release: he has broken on it (`bdb2026_deep_safety`)


def _safetyInfo(track, release, arrive, aimed, tg='wr1', tgCb='cb1'):
    """The deep safety, read as `bdb2026_deep_safety.py` reads the NFL's: his depth and how far over the target at the
    release, how far toward the ball's side he has moved by then, whether he is already running at the landing as it
    leaves and when he breaks after it, how far from the target when it gets there, and whether he is the closest.
    Also the target's own corner at the throw and the catch (`sepThrow`, `sepCatch`)."""
    if not track or release is None or tg not in track[0]:
        return {}
    at = lambda t: min(range(len(track)), key=lambda k: abs(track[k]['t'] - t))
    kr = at(release)
    s0, sr, wr_ = track[0]['s'], track[kr]['s'], track[kr][tg]
    lx, ly = aimed if aimed else wr_
    toward = 1.0 if ly >= s0[1] else -1.0
    out = dict(sDepthThrow=round(sr[0] - LOS, 2), sAboveTg=round(sr[0] - wr_[0], 2),
               sMovedAcross=round((sr[1] - s0[1]) * toward, 2), sDepth0=round(s0[0] - LOS, 2))
    if tgCb in track[kr]:
        c = track[kr][tgCb]
        out['sepThrow'] = round(math.hypot(wr_[0] - c[0], wr_[1] - c[1]), 2)

    def closing(k):
        j = max(1, min(len(track) - 1, k))
        dt = (track[j]['t'] - track[j - 1]['t']) or 1e-3
        (x1, y1), (x0, y0) = track[j]['s'], track[j - 1]['s']
        vx, vy = (x1 - x0) / dt, (y1 - y0) / dt
        dx, dy = lx - x1, ly - y1
        d = math.hypot(dx, dy) or 1e-6
        return (vx * dx + vy * dy) / d
    out['sClosingAtRelease'] = round(closing(kr), 2)
    brk = next((track[k]['t'] - release for k in range(kr + 1, len(track) - 1)
                if closing(k) >= SAFETY_BREAK_SPEED and closing(k + 1) >= SAFETY_BREAK_SPEED), None)
    out['sBreakAfter'] = round(brk, 2) if brk is not None else None
    if arrive is not None:
        w = track[at(arrive)]
        if tg in w:
            (wx, wy), (sx_, sy_) = w[tg], w['s']
            dS = math.hypot(wx - sx_, wy - sy_)
            dC = math.hypot(wx - w[tgCb][0], wy - w[tgCb][1]) if tgCb in w else None
            out.update(sToTgCatch=round(dS, 2), sClosest=bool(dC is None or dS < dC),
                       nearCatch=round(min(dS, dC) if dC is not None else dS, 2))
            if dC is not None:
                out['sepCatch'] = round(dC, 2)
    return out


_NFL_SAFETY = []


def _nflSafety(rng):
    """One NFL Cover 1 deep safety's alignment: (yd past the line, yd across from the middle of the field toward the
    throw's side), drawn from `bdb2026_deep_safety.py`'s (the deep man who is not the target's own man). ⚠️ FROM THE
    MIDDLE, NOT THE BALL (owner, 2026-10-13, deep help 2: *"the safety starts over closer to one side of the field so he
    cant get over to the other side"*): the NFL's ball is on a hash as often as not and the safety in the middle, so his
    offset from the ball read as an offset from the middle in a drill with the ball there."""
    if not _NFL_SAFETY:
        import pandas as pd
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'nfl_reference'))
        import bdb2026_deep_safety as DS
        nfl = pd.read_json(DS.OUT, lines=True)
        nfl = nfl[(nfl['coverage'] == 'COVER_1_MAN') & ~nfl['hisMan']]
        _NFL_SAFETY.extend(zip(nfl['depth0'].tolist(), nfl['acrossMiddle0'].tolist()))
    return rng.choice(_NFL_SAFETY)


# ⚠️ TWO RECEIVERS, ONE EACH SIDE, ROUTES THAT STRESS THE DEEP MIDDLE (owner, 2026-10-13): a vertical one side and a
# post or corner the other, so the deep man has to choose, and the passer looks at more than one man.
SAFETY_PAIRS = (('go', 'post'), ('seam', 'corner'), ('go', 'go'), ('post', 'corner'))


def safetyConfigs():
    """The Drill Room's deep help: a pair of routes, a wide receiver each side, against follow corners pressed or
    off, with a Cover 1 safety over the top."""
    return [(a, b, cover) for a, b in SAFETY_PAIRS for cover in ('press', 'off')]


SAFETY_DRILL_SEED = 7000


def _safetyRep(route, route2, cover, seed, safety='new', job='follow', mark=None):
    """One rep of the two-receiver deep-help drill: each receiver and corner drawn as `_manDrillRep` draws them, an NFL
    alignment for each corner, the read order a coin flip, then the safety's NFL alignment (`_nflSafety`) from the same
    seed -- the same men whichever safety plays it."""
    rng = random.Random(seed * 7919 + 17)
    draw = lambda: {k: max(55.0, min(99.0, rng.gauss(RATING, MAN_SPREAD))) for k in MAN_SPREAD_ATTRS}
    gap, lever = _nflAlignment(cover, rng)
    wrA, cbA = draw(), draw()
    gap2, lever2 = _nflAlignment(cover, rng)
    wrB, cbB = draw(), draw()
    order = ['wr1', 'wr2'] if rng.random() < 0.5 else ['wr2', 'wr1']
    srng = random.Random(seed * 104729 + 3)
    sA = {k: max(55.0, min(99.0, srng.gauss(RATING, MAN_SPREAD))) for k in MAN_SPREAD_ATTRS}
    # ⚠️ IN THE MIDDLE, AT AN NFL DEPTH (owner, 2026-10-13, deep help 2: *"the safety starts over closer to one side of
    # the field so he cant get over to the other side where the throw goes"*). The NFL's single-high safety is shaded
    # (-4.2 to +2.5 yd off the middle, p25-p75) by the formation and the hash, and the passer reads the shade and throws
    # away from it (-0.8 median toward where the ball goes). This drill is one receiver each side with the ball in the
    # middle, and its passer does not read the safety: shaded at random, he started on the wrong side at random.
    depth, _across = _nflSafety(srng)
    at = (depth, 0.0)
    pair = dict(route=route2, cover=cover, gap=gap2, lever=lever2, attrs=wrB, cbAttrs=cbB, order=order)
    try:
        res = pitchRep(route, 'wide', seed, mark=mark, cover=cover, attrs=wrA, cbAttrs=cbA, gap=gap, lever=lever,
                       job=job, safety=safety, safetyAt=at, sAttrs=sA, pair=pair)
    except Exception as e:
        return dict(route=route, route2=route2, cover=cover, outcome='error', why=repr(e)[:160])
    res.update(route2=route2, firstRead=order[0], sSpeed=round(sA['speed']), safety=safety, cover=cover)
    return res


def safetyDrill(i, mark=None):
    """The Drill Room's deep help (`drills.play('safety', i)`): a pair of routes, one each side, against follow corners
    pressed or off, a Cover 1 safety over the top -- every rep twice, the new skill (`football_skills.CoverDeep`) then
    the game's (`DeepHelp`), the same men and alignment."""
    route, route2, cover = safetyConfigs()[(i // 2) % len(safetyConfigs())]
    which = 'old' if i % 2 else 'new'
    res = _safetyRep(route, route2, cover, SAFETY_DRILL_SEED + i // 2, safety=which, mark=mark)
    why = res.get('why')
    band = ('caught' if res['outcome'] == 'complete' else 'interception' if res['outcome'] == 'interception'
            else 'dropped' if why == 'dropped' else 'broken up' if why == 'broken up' else 'incomplete')
    import routes as R
    lab = lambda r: R.ROUTE_TREE[r].get('label', r)
    res.update(drill='safety', outcome=band, result=res['outcome'], label='%s / %s' % (lab(route), lab(route2)),
               rating=RATING, pairKey='safety-%d' % (i // 2))
    return res, {}


# ── the passer under a clock (owner, 2026-10-13: *"QB non throwing skills next. we need to teach QBs how to move and
# throw. we can add a defender that starts to pursue the QB after a certain amount of time to force them to make a
# decision"*). Two receivers, one each side, each with a follow corner, and one free rusher who comes after a delay.
PRESSURE_PAIRS = (('dig', 'curl'), ('go', 'comeback'))
PRESSURE_DELAYS = (1.0, 1.75, 2.5)
PRESSURE_SIDES = ('left', 'right', 'middle')


def pressureConfigs():
    return [(a, b, d, side) for a, b in PRESSURE_PAIRS for d in PRESSURE_DELAYS for side in PRESSURE_SIDES]


PRESSURE_DRILL_SEED = 8000


def _pressureRep(route, route2, delay, side, seed, mark=None, cover='off'):
    rng = random.Random(seed * 7919 + 17)
    draw = lambda: {k: max(55.0, min(99.0, rng.gauss(RATING, MAN_SPREAD))) for k in MAN_SPREAD_ATTRS}
    gap, lever = _nflAlignment(cover, rng)
    wrA, cbA = draw(), draw()
    gap2, lever2 = _nflAlignment(cover, rng)
    wrB, cbB = draw(), draw()
    order = ['wr1', 'wr2'] if rng.random() < 0.5 else ['wr2', 'wr1']
    pair = dict(route=route2, cover=cover, gap=gap2, lever=lever2, attrs=wrB, cbAttrs=cbB, order=order)
    try:
        res = pitchRep(route, 'wide', seed, mark=mark, cover=cover, attrs=wrA, cbAttrs=cbA, gap=gap, lever=lever,
                       job='follow', pair=pair, rush=dict(delay=delay, side=side))
    except Exception as e:
        return dict(route=route, route2=route2, outcome='error', why=repr(e)[:200])
    res.update(route2=route2, firstRead=order[0], cover=cover)
    return res


def pressureDrill(i, mark=None):
    """The Drill Room's pressure drill (`drills.play('pressure', i)`): the passer, a receiver each side against an off
    follow corner, and a free rusher who stands until his delay and then comes -- off the left edge, the right edge or
    up the middle. What the passer does with the time is his: step up, slide, leave the pocket, throw, run, throw it
    away -- or the sack."""
    route, route2, delay, side = pressureConfigs()[i % len(pressureConfigs())]
    res = _pressureRep(route, route2, delay, side, PRESSURE_DRILL_SEED + i, mark=mark)
    o = res.get('qbOutcome') or res.get('outcome')
    band = {'sack': 'sack', 'scramble': 'run', 'throwaway': 'thrown away'}.get(o) or (
        'caught' if res.get('outcome') == 'complete' else 'interception' if res.get('outcome') == 'interception'
        else 'incomplete')
    import routes as R
    lab = lambda r: R.ROUTE_TREE[r].get('label', r)
    res.update(drill='pressure', outcome=band, result=res.get('outcome'), label='%s / %s' % (lab(route), lab(route2)),
               rating=RATING)
    return res, {}


# ── throwing on the run (owner, 2026-10-13): a designed rollout toward two receivers working that side -- a wide one
# deep, a slot one short -- each against an off follow corner; rolling free, or with a backside rusher let go at 1.0 s.
ROLLOUT_PAIRS = (('corner', 'flat'), ('comeback', 'quickOut'), ('go', 'squareOut'))
ROLLOUT_CHASE = (None, 1.0)


def rolloutConfigs():
    return [(a, b, side, chase) for a, b in ROLLOUT_PAIRS for side in (1.0, -1.0) for chase in ROLLOUT_CHASE]


ROLLOUT_DRILL_SEED = 8500


def _rolloutRep(route, route2, side, chase, seed, mark=None, cover='off'):
    rng = random.Random(seed * 7919 + 17)
    draw = lambda: {k: max(55.0, min(99.0, rng.gauss(RATING, MAN_SPREAD))) for k in MAN_SPREAD_ATTRS}
    gap, lever = _nflAlignment(cover, rng)
    wrA, cbA = draw(), draw()
    gap2, lever2 = _nflAlignment(cover, rng)
    wrB, cbB = draw(), draw()
    y = WIDE_Y * side
    pair = dict(route=route2, cover=cover, gap=gap2, lever=lever2, attrs=wrB, cbAttrs=cbB, y=SLOT_Y * side,
                order=['wr2', 'wr1'])
    rush = dict(delay=chase, side='left' if side > 0 else 'right') if chase is not None else None
    try:
        res = pitchRep(route, 'wide', seed, mark=mark, cover=cover, attrs=wrA, cbAttrs=cbA, gap=gap, lever=lever,
                       job='follow', pair=pair, rush=rush, rollout=side, wideY=y)
    except Exception as e:
        return dict(route=route, route2=route2, outcome='error', why=repr(e)[:200])
    res.update(route2=route2, rolloutSide=side, chaseAt=chase, cover=cover)
    return res


def rolloutDrill(i, mark=None):
    """The Drill Room's throw on the run (`drills.play('rollout', i)`): a designed rollout (`OffenseCall.rollout`,
    `Passer.rolling`) toward a wide receiver deep and a slot receiver short, each against an off follow corner; free, or
    chased from the backside. He works his progression on the move, on its timing, to his side of the field."""
    route, route2, side, chase = rolloutConfigs()[i % len(rolloutConfigs())]
    res = _rolloutRep(route, route2, side, chase, ROLLOUT_DRILL_SEED + i, mark=mark)
    o = res.get('qbOutcome') or res.get('outcome')
    band = {'sack': 'sack', 'scramble': 'run', 'throwaway': 'thrown away'}.get(o) or (
        'caught' if res.get('outcome') == 'complete' else 'interception' if res.get('outcome') == 'interception'
        else 'incomplete')
    import routes as R
    lab = lambda r: R.ROUTE_TREE[r].get('label', r)
    res.update(drill='rollout', outcome=band, result=res.get('outcome'), label='%s / %s' % (lab(route), lab(route2)),
               rating=RATING)
    return res, {}


def pitchDrill(i, mark=None):
    """The Drill Room's pitch and catch (`drills.play('pitch', i)`): one rep of each route from `pitchConfigs`, the
    engine's passer dropping, reading his man, timing the throw and letting it go, and the receiver running the route
    and playing the ball -- nobody else on the field. The tape is taken off the field as it steps (`export._step`), the
    ball's flight with it. `outcome` is the Drill Room's band: caught, dropped, or incomplete (off target, out of
    bounds, never thrown)."""
    route, align = pitchConfigs()[i % len(pitchConfigs())]
    res = pitchRep(route, align, PITCH_DRILL_SEED + i, mark=mark)
    band = 'caught' if res['outcome'] == 'complete' else 'dropped' if res.get('why') == 'dropped' else 'incomplete'
    import routes as R
    res.update(outcome=band, result=res['outcome'], label=R.ROUTE_TREE[route].get('label', route), rating=RATING)
    return res, {}


PITCH_DRILL_SEED = 5000


# the engine's routes under the NFL's labels (`bdb2026_man_separation`)
NFL_LABEL = {'slant': 'SLANT', 'shallowCross': 'CROSS', 'drag': 'CROSS', 'dig': 'IN', 'quickOut': 'OUT',
             'squareOut': 'OUT', 'hitch': 'HITCH', 'curl': 'HITCH', 'stick': 'HITCH', 'comeback': 'HITCH',
             'corner': 'CORNER', 'post': 'POST', 'go': 'GO', 'seam': 'GO', 'flat': 'FLAT'}


COVER_FOLLOW = os.environ.get('FLOOS_COVER_FOLLOW', '0') not in ('0', 'False')   # the corner follows (`CoverFollow`)
COVER_RACE = os.environ.get('FLOOS_COVER_RACE', '0') not in ('0', 'False')   # the corner runs the race, not CoverMan
MAN_SPREAD = 6.0                 # sd of each attribute, receiver and corner, around RATING (`_manRep`)
MAN_SPREAD_ATTRS = ('speed', 'agility', 'power', 'instinct', 'discipline', 'vision', 'reach')
_NFL_ALIGN = {}


def _nflAlignment(cover, rng):
    """One NFL alignment for this coverage: (yd deeper than his receiver, yd shaded inside), drawn from the targeted
    wide receivers' (`bdb2026_man_separation`)."""
    if not _NFL_ALIGN:
        import pandas as pd
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'nfl_reference'))
        import bdb2026_man_separation as M
        nfl = pd.read_json(M.OUT, lines=True)
        nfl = nfl[nfl['pos'] == 'WR']
        for c, press in (('press', True), ('off', False)):
            g = nfl[nfl['press'] == press]
            _NFL_ALIGN[c] = list(zip(g['depthGap'].tolist(), g['leverage'].tolist()))
    return rng.choice(_NFL_ALIGN[cover])


def _manRep(args):
    """⚠️ EVERY REP IS A DIFFERENT MATCHUP. With two identical men at one alignment a route is fixed up to the throw,
    so twenty reps were one trajectory and a small change swung the table chaotically. Each rep draws its receiver and
    corner (`MAN_SPREAD` about `RATING`) and an NFL alignment, so the medians are over a population, like the NFL's."""
    logging.disable(logging.CRITICAL)
    route, cover, seed = args
    rng = random.Random(seed * 7919 + 17)
    draw = lambda: {k: max(55.0, min(99.0, rng.gauss(RATING, MAN_SPREAD))) for k in MAN_SPREAD_ATTRS}
    gap, lever = _nflAlignment(cover, rng)
    try:
        return pitchRep(route, 'wide', seed, cover=cover, attrs=draw(), cbAttrs=draw(), gap=gap, lever=lever)
    except Exception as e:
        return dict(route=route, cover=cover, outcome='error', why=repr(e)[:160])


def manConfigs():
    """The Drill Room's man coverage: every route the man table reads, against a press corner and an off one."""
    return [(route, cover) for route in NFL_LABEL for cover in ('press', 'off')]


MAN_DRILL_SEED = 6000


def manDrill(i, mark=None, job=None):
    """The Drill Room's man coverage (`drills.play('man', i)`): one rep of each route against one corner, press or off,
    drawn as the man table draws them (`_manRep`: a receiver and a corner about `RATING`, an NFL alignment). The engine's
    passer reads, times and throws; the corner covers (`CoverMan`). The band is what the ball did: caught, dropped,
    broken up, intercepted, or incomplete (off target, never thrown)."""
    route, cover = manConfigs()[i % len(manConfigs())]
    return _manDrillRep(route, cover, MAN_DRILL_SEED + i, mark, job)


def _manDrillRep(route, cover, seed, mark=None, job=None):
    rng = random.Random(seed * 7919 + 17)
    draw = lambda: {k: max(55.0, min(99.0, rng.gauss(RATING, MAN_SPREAD))) for k in MAN_SPREAD_ATTRS}
    gap, lever = _nflAlignment(cover, rng)
    wrA, cbA = draw(), draw()
    res = pitchRep(route, 'wide', seed, mark=mark, cover=cover, attrs=wrA, cbAttrs=cbA, gap=gap, lever=lever, job=job)
    why = res.get('why')
    band = ('caught' if res['outcome'] == 'complete' else 'interception' if res['outcome'] == 'interception'
            else 'dropped' if why == 'dropped' else 'broken up' if why == 'broken up' else 'incomplete')
    import routes as R
    res.update(drill='follow' if job == 'follow' else 'man', outcome=band, result=res['outcome'], label=R.ROUTE_TREE[route].get('label', route),
               gap=round(gap, 1), lever=round(lever, 1), wrSpeed=round(wrA['speed']), cbSpeed=round(cbA['speed']),
               rating=RATING)
    return res, {}


def followDrill(i, mark=None):
    """The man drill with the corner following his man and playing the ball (`football_skills.CoverFollow`): the same
    reps as `manDrill` -- route, alignment, players -- so the two can be watched side by side."""
    return manDrill(i, mark, job='follow')


# ⚠️ THE MAN TABLE'S WORST OFF COMEBACKS, TO WATCH (owner, 2026-10-13). Seeds as the table draws them (`_manRep`, the
# comeback row's reps), the five furthest from their man at the catch with the follow corner at c2f61f6d. Each is shown
# twice, the old corner (`CoverMan`) then the follow corner, the same receiver, corner and alignment.
TABLE_REPS = [('comeback', 'off', s) for s in (9527, 9897, 9083, 9120, 10082)]


def tableRepDrill(i, mark=None):
    route, cover, seed = TABLE_REPS[(i // 2) % len(TABLE_REPS)]
    res, extra = _manDrillRep(route, cover, seed, mark, job='follow' if i % 2 else None)
    res['tableRep'] = seed
    res['pairKey'] = 'tablerep-%d' % seed
    return res, extra


def manReport(reps):
    """MAN: every route from a wide split against one corner, pressed and off, beside the NFL's targeted wide receivers
    in man coverage (`bdb2026_man_separation.py`): separation from his man at each of SEP_TIMES and at the throw (yd,
    medians), when it was thrown, and how often it was caught."""
    import pandas as pd
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'nfl_reference'))
    import bdb2026_man_separation as M
    nfl = pd.read_json(M.OUT, lines=True)
    nfl = nfl[nfl['pos'] == 'WR']
    routes = [r for r in NFL_LABEL]
    jobs = [(route, cover, 9000 + 37 * k + i) for i, route in enumerate(routes) for cover in ('press', 'off')
            for k in range(reps)]
    with Pool(3) as p:
        rows = p.map(_manRep, jobs, chunksize=4)
    errs = [r for r in rows if r.get('outcome') == 'error']
    if errs:
        print('errors:', len(errs), errs[0]['why'])
    med = lambda v: '%5.2f' % (sorted(v)[len(v) // 2]) if v else '    -'
    print('MAN COVERAGE, one corner on one wide receiver, everyone rated %.0f, beside NFL targeted WRs in man (2023)'
          % RATING)
    print('  separation from his man (yd, medians) | %-5s' % 'n' + ' '.join('%6s' % ('%.1f s' % t) for t in SEP_TIMES)
          + ' | throw  at s | caught  picked  broken up')
    for route in routes:
        for cover in ('press', 'off'):
            g = [r for r in rows if r.get('route') == route and r.get('cover') == cover and r.get('outcome') != 'error']
            h = nfl[(nfl['route'] == NFL_LABEL[route]) & (nfl['press'] == (cover == 'press'))]
            n = len(g)
            if not n:
                continue
            cells = ' '.join('%6s' % med([r['sep%.1f' % t] for r in g if r.get('sep%.1f' % t) is not None])
                             for t in SEP_TIMES)
            print('  %-12s %-5s engine           | %-5d' % (route, cover, n) + cells
                  + ' | %s  %4.1f | %4.0f%%  %4.0f%%  %4.0f%%' % (
                      med([r['sepThrow'] for r in g if r.get('sepThrow') is not None]),
                      sorted(r['release'] for r in g if r.get('release'))[n // 2] if any(r.get('release') for r in g) else 0,
                      100.0 * sum(r['outcome'] == 'complete' for r in g) / n,
                      100.0 * sum(r['outcome'] == 'interception' for r in g) / n,
                      100.0 * sum(r.get('why') == 'broken up' for r in g) / n))
            if len(h) >= 15:
                cells = ' '.join('%6s' % ('%6.2f' % h['sep%.1f' % t].dropna().median()
                                          if h['sep%.1f' % t].notna().sum() >= 10 else '-') for t in SEP_TIMES)
                print('  %-12s %-5s NFL %-12s | %-5d' % ('', '', NFL_LABEL[route], len(h)) + cells
                      + ' | %5.2f  %4.1f | %4.0f%%' % (h['sepThrow'].median(), h['thrownAt'].median(),
                                                     100.0 * (h['res'] == 'C').mean()))
    print(decisionCost([r for r in rows if r.get('outcome') != 'error']))

def _scatter(qbAt, arr):
    if not qbAt or arr.get('ballX') is None:
        return {}
    bx, by, rx, ry = arr['ballX'], arr['ballY'], arr['rx'], arr['ry']
    fx, fy = bx - qbAt[0], by - qbAt[1]
    fn = math.hypot(fx, fy)
    if fn < 1.0:
        return {}
    fx, fy = fx / fn, fy / fn
    dx, dy = bx - rx, by - ry
    return {'dist': round(fn, 2), 'miss': round(math.hypot(dx, dy), 2), 'long': round(dx * fx + dy * fy, 2),
            'wide': round(abs(-dx * fy + dy * fx), 2)}


# ── ACCURACY: the throw alone, at a distance the drill chooses ───────────────────────────────────────────────────────
# A receiver on a go route from wide, nobody else, and the ball released at a set moment (`ACCURACY_RELEASES`) rather
# than when the passer decides -- so the throws come out at 10 to 45+ yards and the scatter can be read against the
# NFL's at the same distance (`bdb2026_throw_scatter.py`: where the ball came down against the target at that moment,
# along and across the throw). The throw itself is the engine's (`initiative._resolveThrow`: the lead, the flight, the
# error, the catch). The QB is set at ACCURACY_DROP and does not move once he is.
ACCURACY_RELEASES = (0.8, 1.2, 1.6, 2.0, 2.4, 2.8, 3.2, 3.6)
ACCURACY_DROP = 7.0


def accuracyRep(release, seed, qbAttrs=None, attrs=None, route='go', qbMove=None, rushAt=None):
    """`qbMove` (speed yd/s, (ux, uy)): the passer runs at that speed that way from the snap and throws on the move --
    the same receiver and release moment, so a difference is his movement alone."""
    import field_state as FS
    import initiative as I
    rng = random.Random(seed)
    f = FS.FieldState(lineOfScrimmage=LOS, rng=rng, hashY=0.0)
    base = {k: RATING for k in ATTRS}
    rec = 'wr1'
    f.addActor('qb', FS.OFFENSE, LOS - QB_DEPTH, 0.0, dict(base, **(qbAttrs or {})), speed=RATING)
    f.addActor(rec, FS.OFFENSE, LOS - 0.5, WIDE_Y, dict(base, **(attrs or {})), speed=RATING)
    qb, wr = f.get('qb'), f.get(rec)
    for k in ('armStrength', 'accuracy', 'vision', 'instinct', 'poise', 'discipline', 'focus', 'creativity', 'xFactor'):
        setattr(qb, k, float((qbAttrs or {}).get(k, RATING)))
    qb.reaction = FS.reactionOf(float(qb.instinct))
    qb.objective = FS.Passer(depth=ACCURACY_DROP)
    wr.objective = FS.RunRoute(route=route, stemY=WIDE_Y)
    f.ballCarrier = 'qb'
    qbDict = {k: float(getattr(qb, k, RATING)) for k in ('armStrength', 'accuracy', 'vision', 'instinct', 'poise',
                                                         'discipline', 'focus', 'creativity', 'xFactor', 'speed',
                                                         'agility', 'power')}
    st = I.PlayState.__new__(I.PlayState)
    receiver = dict(route=route, slot=rec, jamRoundsLost=0, cushionPenalty=0.0, jamResolved=False)
    st.__dict__.update(dict(rng=rng, concept={'receivers': {rec: {'route': route}}, 'order': [rec], 'patience': 1},
                            depth=ACCURACY_DROP, round=0, ballOut=None, outcome=None, target=None, openness=None,
                            sackedBy=None, coverageCall='man', zoneCall=False, carrierMoves=[], pressured=False,
                            pressuredNow=False, forced=False, looks={}, yac=None, sepAtCatch=None, airYards=None,
                            tackleSeconds=None, flight=None, ballFlight=None, throwQuality=None, overthrown=False,
                            contested=None, tackledBy=None, interceptedBy=None, pursuitSlots=[], pressures=0,
                            busyUntil=0.0, now=0.0, receivers=[receiver], qb=qbDict, defenders={}, los=LOS, field=f,
                            blitzers=[], varied=None))
    got = {}
    origArrival, origBall, origCarry = FS._resolveArrival, FS.BallInAir.__init__, I.carryUntilDown

    def arrival(field, rr):
        out = origArrival(field, rr)
        b, r = field.ball, field.get(rec)
        got['arrival'] = dict(kind=out[0], at=round(field.clock, 2), ballX=b.at[0], ballY=b.at[1], rx=r.x, ry=r.y,
                              z=float(getattr(b, 'z', 0.0)))
        return out

    def ball(self, *a, **k):
        origBall(self, *a, **k)
        q = f.get('qb')
        got.setdefault('qbAt', (q.x, q.y))
        got.setdefault('release', round(f.clock, 2))

    FS._resolveArrival, FS.BallInAir.__init__ = arrival, ball
    I.carryUntilDown = lambda *a, **k: {'yards': 0.0, 'seconds': 0.0}
    try:
        while f.clock + 1e-9 < release:
            if qbMove:
                q = f.get('qb')
                sp, (ux, uy) = qbMove
                q.chosenSpeed = sp
                f.step(targets={'qb': (q.x + ux * 10.0, q.y + uy * 10.0)})
            else:
                f.step()
        st.now = f.clock
        if rushAt is not None:
            # a free rusher `rushAt` yards from him as he starts his throw, coming off the far side -- out of the lane,
            # so the ball is not lofted over him
            q = f.get('qb')
            f.addActor('de', FS.DEFENSE, q.x + rushAt * 0.5, q.y - rushAt * 0.87, dict(base), speed=RATING)
            de = f.get('de')
            de.fx, de.fy = -0.5, 0.87
            de.objective = FS.RushPasser()
        out = I._resolveThrow(st, receiver, 96.0, rng)
    finally:
        FS._resolveArrival, FS.BallInAir.__init__, I.carryUntilDown = origArrival, origBall, origCarry
    arr = got.get('arrival') or {}
    return dict({'drill': 'accuracy', 'route': route, 'releaseAt': release, 'outcome': out['outcome'],
                 'why': (getattr(f, 'catchNote', None) or {}).get('kind') if out['outcome'] != 'complete' else 'caught',
                 'flight': round(arr['at'] - got['release'], 2) if arr.get('at') is not None and got.get('release') else None,
                 'ballZ': round(arr['z'], 2) if arr.get('z') is not None else None},
                **_scatter(got.get('qbAt'), {k: arr.get(k) for k in ('ballX', 'ballY', 'rx', 'ry')}))


def _accRep(args):
    logging.disable(logging.CRITICAL)
    release, seed = args
    try:
        return accuracyRep(release, seed)
    except Exception as e:
        return {'outcome': 'error', 'why': repr(e)[:160], 'releaseAt': release}


def _rep(args):
    logging.disable(logging.CRITICAL)
    route, align, seed = args
    try:
        return pitchRep(route, align, seed)
    except Exception as e:                               # a rep that cannot be thrown is a finding, not a crash
        return {'route': route, 'align': align, 'outcome': 'error', 'why': repr(e)[:120]}


def summary(rows):
    import collections, statistics as st
    print('PITCH AND CATCH on air: QB in the gun, one receiver, no defenders, everyone rated %.0f (%d throws)'
          % (RATING, len(rows)))
    allOut = collections.Counter(r['outcome'] for r in rows)
    print('  all routes: ' + ', '.join('%s %.0f%%' % (k, 100.0 * v / len(rows)) for k, v in allOut.most_common()))
    why = collections.Counter(r['why'] for r in rows if r['outcome'] != 'complete')
    print('  not caught, why: ' + ', '.join('%s %d' % (k, v) for k, v in why.most_common()))
    print('  %-12s %-5s %4s %5s | %-26s | %5s %5s %5s %5s' % ('route', 'align', 'n', 'caught', 'not caught: why',
                                                             'rel s', 'fly s', 'air', 'miss'))
    for (route, align), g in sorted(collections.defaultdict(list, {k: [r for r in rows if (r['route'], r['align']) == k]
                                                                   for k in {(r['route'], r['align']) for r in rows}}).items()):
        c = sum(r['outcome'] == 'complete' for r in g)
        w = collections.Counter(r['why'] for r in g if r['outcome'] != 'complete')
        med = lambda key: st.median([r[key] for r in g if r.get(key) is not None]) if any(r.get(key) is not None for r in g) else float('nan')
        print('  %-12s %-5s %4d %5.0f%% | %-26s | %5.2f %5.2f %5.1f %5.2f' % (
            route, align, len(g), 100.0 * c / len(g), ', '.join('%s %d' % kv for kv in w.most_common(3)),
            med('release'), med('flight'), med('air'), med('missBy')))


if __name__ == '__main__':
    reps = int(sys.argv[sys.argv.index('--reps') + 1]) if '--reps' in sys.argv else 30
    if '--accuracy' in sys.argv:
        jobs = [(t, 7000 * k + i) for i, t in enumerate(ACCURACY_RELEASES) for k in range(reps)]
        with Pool(3) as p:
            rows = p.map(_accRep, jobs, chunksize=8)
        errs = [r for r in rows if r['outcome'] == 'error']
        if errs:
            print('errors:', len(errs), errs[0]['why'])
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'nfl_reference'))
        import bdb2026_throw_scatter as T
        good = [dict(r, res='C' if r['outcome'] == 'complete' else 'I', sep=99.0) for r in rows if r.get('dist')]
        T.report(good, 'ACCURACY drill (go route, set releases, no defenders)')
        if '--json' in sys.argv:
            with open(sys.argv[sys.argv.index('--json') + 1], 'w') as fh:
                for r in rows:
                    fh.write(json.dumps(r) + '\n')
        sys.exit(0)
    if '--man' in sys.argv:
        manReport(reps)
        sys.exit(0)
    jobs = [(route, align, 1000 * k + i) for i, (route, align) in enumerate(pitchConfigs()) for k in range(reps)]
    with Pool(3) as p:
        rows = p.map(_rep, jobs, chunksize=8)
    summary(rows)
    if '--json' in sys.argv:
        with open(sys.argv[sys.argv.index('--json') + 1], 'w') as fh:
            for r in rows:
                fh.write(json.dumps(r) + '\n')
