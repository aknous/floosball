"""The QB decision replay (owner, 2026-10-11): every NFL dropback in `bdb_pass_states.py`'s file played back on the
engine's field -- all 22 men on their real paths, the quarterback's BODY included -- with the engine's own passer
(`initiative.resolve`, the live decision loop, unchanged) deciding what to do: read, feel the rush, throw, throw it
away, or leave the pocket. Nothing but his decision is ours, so this measures the decision alone; routes, coverage
and protection do not have to be right yet (owner, option A).

How the field is driven: after every physics step each man is put back where the tracking has him (interpolated
between its 0.1 s frames), facing the way he faced; a blocker is engaged with the rusher PFF says he blocked while the
two are within ENGAGED_YARDS. The passer's knowledge of his routes is the real routes (`TrackedRoute`): where each
receiver will be is his NFL path, when he breaks is the sharpest turn in it, and whether he tracks the ball in flight
(a vertical route) or turns for it on time is read from its shape. The progression has to be supplied -- NFL tracking
does not record it -- so it is the deepest route first, back to the shortest (owner: scored mainly on what does not
depend on it). Sacks are off: the replay stops at the moment he decides, or when the NFL play reached its throw, sack
or tuck with no decision made ('holding').

Scored against the same tracking: when he decides, against when the NFL passer did; what he does; how open the man he
picks is at that moment (nearest defender) and whether he was the most open route runner; how deep he is; and,
secondarily, whether it is the NFL's target. ⚠️ NFL tracking (BDB 2023): local reference only.
Usage: python tools/viewer/qb_replay.py [--every N] [--json OUT]   (QB_REPLAY_ORDER=break: read the routes in the
order they show instead -- a check on how much the assumed order decides)"""
import json, logging, math, os, sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/pass_states.jsonl'
FRAME = 0.1
ENGAGED_YARDS = 1.3            # a blocker this close to the man he blocked has hands on him
BREAK_DEGREES = 35.0           # a route's break: the heading turning this far over BREAK_WINDOW
BREAK_WINDOW = 0.3
RATING = 80.0                  # league average, like the replay scorecard
ORDER = os.environ.get('QB_REPLAY_ORDER', 'deep')   # the read order: 'deep' (deepest first) or 'break' (first to show)
OL_SLOTS = {'LT': 'ol1', 'LG': 'ol2', 'C': 'ol3', 'RG': 'ol4', 'RT': 'ol5'}


class Decision(Exception):
    def __init__(self, what, at, target=None, forced=None):
        super().__init__(what)
        self.what, self.at, self.target, self.forced = what, at, target, forced


def _at(path, t):
    """[x, y, vx, vy, fx, fy] on a path at play-clock t, between frames; held past the end."""
    k = t / FRAME
    i = int(math.floor(k))
    if i >= len(path) - 1:
        last = path[-1]
        dt = t - (len(path) - 1) * FRAME
        return [last[0] + last[2] * dt, last[1] + last[3] * dt] + last[2:]
    if i < 0:
        return path[0]
    f = k - i
    a, b = path[i], path[i + 1]
    out = [a[j] + (b[j] - a[j]) * f for j in range(4)]
    return out + ([a[4], a[5]] if a[4] is not None else [None, None])


def routeShape(path, los, untilFrame):
    """(label, break time) from a receiver's NFL path: the first sharp turn past the line is his break; what he does
    after it says whether he is a vertical route (tracked in flight) or a timing route."""
    hs = []
    for x, y, vx, vy, *_ in path[:untilFrame + 1]:
        hs.append(math.degrees(math.atan2(vy, vx)) if math.hypot(vx, vy) > 2.0 else None)
    w = int(round(BREAK_WINDOW / FRAME))
    brk = None
    for i in range(len(hs) - w):
        if hs[i] is None or hs[i + w] is None or path[i][0] < los + 1.0:
            continue
        turn = (hs[i + w] - hs[i] + 180.0) % 360.0 - 180.0
        if abs(turn) >= BREAK_DEGREES:
            brk = i
            break
    after = next((h for h in hs[(brk or 0) + w:] if h is not None), None) if brk is not None else None
    if brk is None:
        down = [h for h in hs if h is not None]
        vertical = down and sum(abs(h) < 30.0 for h in down) / len(down) > 0.6
        return ('go' if vertical else 'checkdown'), None
    if after is not None and abs(after) < 45.0:
        # broke and kept going downfield: a post or a corner, tracked over his shoulder
        side = path[brk][1]
        inside = (after * (1 if side < 0 else -1)) > 0
        return ('post' if inside else 'corner'), brk * FRAME
    if after is not None and abs(after) > 120.0:
        return 'curl', brk * FRAME
    toMiddle = after is not None and ((after > 0) == (path[brk][1] < 0))
    return ('dig' if toMiddle else 'squareOut'), brk * FRAME


def one(s):
    logging.disable(logging.CRITICAL)
    import random
    import field_state as FS
    import initiative as I
    I.THROW_BY_VALUE = os.environ.get('QB_REPLAY_VALUE', '0') not in ('0', 'False')   # the value decision, for a run

    class TrackedRoute(FS.RunRoute):
        """A route the passer knows because it is the NFL's: where he will be is his real path."""
        def __init__(self, route, path, breakAt):
            super().__init__(route=route)
            self._path, self._breakAt = path, breakAt

        def project(self, a, field, seconds):
            p = _at(self._path, field.clock + seconds)
            return (p[0], p[1])

        def readyAt(self, a, field, horizon=4.0):
            look = self.lookingSince()
            if look is None:
                look = self._breakAt if self._breakAt is not None else field.clock + horizon
            return look + FS.reactionOf(getattr(a, 'instinct', RATING))

        def target(self, a, field, at):
            p = _at(self._path, field.clock + 0.5)
            return (p[0], p[1])

    los, endAt = s['los'], s['endAt']
    endFrame = int(round(endAt / FRAME))
    f = FS.FieldState(lineOfScrimmage=los, rng=random.Random(s['gameId'] * 10000 + s['playId']), hashY=s['hashY'])
    attrs = {k: RATING for k in ('agility', 'power', 'tackling', 'reach', 'vision', 'instinct', 'discipline',
                                 'creativity', 'xFactor', 'hands', 'ballSkills', 'poise', 'focus')}
    taken, slotOf, receivers, qbPath = set(), {}, {}, None
    import drills as Dr
    depthOf = {}
    for t in s['tracks']:
        role, lined = t['role'], t['lined']
        if role == 'Pass':
            slot = 'qb'
        elif lined in OL_SLOTS and role == 'Pass Block' and OL_SLOTS[lined] not in taken:
            slot = OL_SLOTS[lined]
        elif role in ('Pass Route', 'Pass Block'):
            base = {'WR': 'wr', 'TE': 'te', 'RB': 'rb', 'FB': 'rb'}.get(t['pos'], 'wr')
            k = 1
            while ('%s%d' % (base, k)) in taken:
                k += 1
            slot = '%s%d' % (base, k)
        else:
            slot = Dr._replaySlot(t['pos'], taken)
        taken.add(slot)
        slotOf[t['id']] = slot
        side = FS.OFFENSE if role in ('Pass', 'Pass Route', 'Pass Block') else FS.DEFENSE
        x, y = t['path'][0][:2]
        f.addActor(slot, side, x, y, dict(attrs), speed=RATING)
        if role == 'Pass Route':
            receivers[slot] = t
            depthOf[slot] = max(p[0] for p in t['path'][:endFrame + 1]) - los
        if role == 'Pass':
            qbPath = t['path']
    if qbPath is None or not receivers:
        return None
    qb = f.get('qb')
    for k in ('armStrength', 'accuracy', 'vision', 'instinct', 'poise', 'discipline', 'focus', 'creativity', 'xFactor'):
        setattr(qb, k, RATING)
    qb.reaction = FS.reactionOf(RATING)
    deepest = min(p[0] for p in qbPath[:endFrame + 1])
    qb.objective = FS.Passer(depth=max(0.5, los - deepest - 0.3))
    shapes = {slot: routeShape(t['path'], los, endFrame) for slot, t in receivers.items()}
    if ORDER == 'break':
        # the routes in the order they show: by the break, or for a route with none by when he is 8 yd past the line
        def shows(sl):
            if shapes[sl][1] is not None:
                return shapes[sl][1]
            return next((k * FRAME for k, p in enumerate(receivers[sl]['path']) if p[0] - los >= 8.0), 99.0)
        order = sorted(receivers, key=shows)
    else:
        order = sorted(receivers, key=lambda sl: -depthOf[sl])
    concept = {'receivers': {}, 'order': order, 'patience': len(receivers),
               # the down, distance and field position, which the value decision prices a throw by (`_throwValue`)
               'situation': {'down': s['down'], 'ytg': min(float(s['ytg']), FS.GOAL_LINE - los),
                             'toEndzone': FS.GOAL_LINE - los}}
    for slot, t in receivers.items():
        label, brk = shapes[slot]
        f.get(slot).objective = TrackedRoute(label, t['path'], brk)
        concept['receivers'][slot] = {'route': label}
    byId = {t['id']: t for t in s['tracks']}
    blocks = [(slotOf[t['id']], slotOf[t['blocked']]) for t in s['tracks']
              if t.get('blocked') in slotOf and t['id'] in slotOf]
    f.ball = None

    def place(field):
        for t in s['tracks']:
            a = field.get(slotOf[t['id']])
            p = _at(t['path'], field.clock)
            a.x, a.y, a.vxs, a.vys = p[0], p[1], p[2], p[3]
            a.currentSpeed = math.hypot(p[2], p[3])
            if p[4] is not None:
                a.fx, a.fy = p[4], p[5]
            if a.side == FS.DEFENSE:
                a.heldTarget = (p[0] + p[2], p[1] + p[3])        # where he is headed, a second on
        for a in field.actors.values():
            a.engagedWith = None
        for b, r in blocks:
            ab, ar = field.get(b), field.get(r)
            if math.hypot(ab.x - ar.x, ab.y - ar.y) <= ENGAGED_YARDS:
                ab.engagedWith, ar.engagedWith = r, b
        for slot, t in receivers.items():
            obj = field.get(slot).objective
            if obj._breakAt is not None and obj.brokeOn is None and field.clock + 1e-9 >= obj._breakAt:
                obj.brokeOn = obj._breakAt
    place(f)

    st = I.PlayState.__new__(I.PlayState)
    st.__dict__.update(dict(rng=f.rng, concept=concept, depth=qb.objective.depth, round=0, ballOut=None, outcome=None,
                            target=None, openness=None, sackedBy=None, coverageCall='man', zoneCall=False,
                            carrierMoves=[], pressured=False, pressuredNow=False, forced=False, looks={}, yac=None,
                            sepAtCatch=None, airYards=None, tackleSeconds=None, flight=None, ballFlight=None,
                            throwQuality=None, overthrown=False, contested=None, tackledBy=None, interceptedBy=None,
                            pursuitSlots=[], pressures=0, busyUntil=0.0, now=0.0,
                            receivers=[dict(spec, slot=sl, jamRoundsLost=0, cushionPenalty=0.0, jamResolved=False)
                                       for sl, spec in concept['receivers'].items()],
                            qb={k: RATING for k in ('armStrength', 'accuracy', 'vision', 'instinct', 'poise',
                                                    'discipline', 'focus', 'creativity', 'xFactor', 'speed',
                                                    'agility', 'power')},
                            defenders={}, los=los, field=f, blitzers=[], varied=None))
    saved = (I.PlayState, I._pocketContest, I._resolveThrow, I._out, I._tuckAndRun, FS.FieldState.step,
             I._onTimeRelease, I._read)
    origRelease, origRead = I._onTimeRelease, I._read
    committed, reads, measured = {}, [], {}

    def read(stt, conc, k):
        out = origRead(stt, conc, k)
        best, bestOpen, bestSeen = out
        if best is not None:
            reads.append((round(stt.now, 2), best['slot'], round(bestOpen or 0.0, 1), round(bestSeen or 0.0, 1),
                          round(I._windowHeTakes(stt), 1)))
        return out

    def release(stt, receiver):
        # the first time he times a release he has picked his man: the decision, with the release it plans
        out = origRelease(stt, receiver)
        if 'at' not in committed:
            committed.update(at=stt.now, target=receiver['slot'], release=out if out is not None else stt.now)
        elif committed.get('target') == receiver['slot'] and out is not None:
            committed['release'] = out
        return out
    origStep = FS.FieldState.step

    def step(self, *a, **k):
        out = origStep(self, *a, **k)
        if self is f:
            place(self)
            obj = self.get('qb').objective
            if getattr(obj, 'scrambling', False):
                raise Decision('escape', self.clock)
            if 'nflOpen' not in measured and self.clock + 1e-9 >= endAt:
                # the engine's own window measure at the NFL release, for every route runner -- what it makes of the
                # windows NFL quarterbacks really threw into
                measured['nflOpen'] = {sl: round(I._fieldOpenness(st, sl), 1) for sl in receivers}
                measured['nflAir'] = {sl: round(I._catchAir(st, sl), 1) for sl in receivers}
                measured['bar'] = round(I._windowHeTakes(st), 1)
            if self.clock > endAt + 1e-9:
                raise Decision('holding', self.clock)
            if self.clock > endAt + 5.0:
                raise Decision('holding', self.clock)
        return out

    def thrown(stt, receiver, openness, rng):
        raise Decision('throw', stt.now, receiver['slot'], bool(stt.forced))

    def out(stt, observer=None):
        raise Decision(stt.outcome or 'throwaway', stt.now)

    I.PlayState = lambda *a, **k: st
    I._pocketContest = lambda *a, **k: None
    I._resolveThrow, I._out = thrown, out
    I._tuckAndRun = lambda stt, rng: (_ for _ in ()).throw(Decision('scramble', stt.now))
    I._onTimeRelease, I._read = release, read
    FS.FieldState.step = step
    try:
        if os.environ.get('QB_REPLAY_MEASURE', '0') not in ('0', 'False'):
            # measure only: every play stepped to the NFL release with nobody deciding, so the NFL-side measures
            # cover every play rather than the ones the passer happened to still be holding on
            while True:
                f.step()
        I.resolve({'qb': st.qb}, {}, concept, st.depth, rng=f.rng, maxSeconds=endAt + 2.0)
        d = Decision('holding', f.clock)
    except Decision as e:
        d = e
    finally:
        (I.PlayState, I._pocketContest, I._resolveThrow, I._out, I._tuckAndRun, FS.FieldState.step,
         I._onTimeRelease, I._read) = saved
    if d.what == 'holding' and committed:
        # he had picked his man and was holding the ball for the receiver's turn when the NFL play ended: that is a
        # throw, released when he planned to
        d = Decision('throw', committed['release'], committed['target'], False)
        d.committedAt = committed['at']
    elif d.what == 'throw' and committed.get('target') == d.target:
        d.committedAt = committed['at']

    def openness(t):
        """{receiver slot: nearest defender, yd} from the tracking at play-clock t."""
        defs = [tr for tr in s['tracks'] if tr['role'] in ('Coverage', 'Pass Rush')]
        out = {}
        for slot, tr in receivers.items():
            rp = _at(tr['path'], t)
            out[slot] = min(math.hypot(rp[0] - _at(dd['path'], t)[0], rp[1] - _at(dd['path'], t)[1]) for dd in defs)
        return out

    def scoreChoice(slot, t):
        sep = openness(t)
        if slot not in sep:
            return None
        rank = 1 + sum(v > sep[slot] for v in sep.values())
        return dict(sep=round(sep[slot], 2), most=rank == 1, rank=rank,
                    depth=round(_at(receivers[slot]['path'], t)[0] - los, 1))

    nflTarget = slotOf.get(s['target'])
    row = dict(gameId=s['gameId'], playId=s['playId'], nflEnd=s['end'], nflAt=endAt, passResult=s['passResult'],
               coverage=s['coverage'], playAction=s['playAction'], nflTarget=nflTarget,
               sim=d.what, simAt=round(d.at, 2), simTarget=d.target, simForced=d.forced,
               simCommittedAt=round(getattr(d, 'committedAt', d.at), 2),
               nRoutes=len(receivers), order=concept['order'], reads=reads, nflOpen=measured.get('nflOpen'),
               bar=measured.get('bar'), nflAir=measured.get('nflAir'),
               setAt=round(getattr(qb.objective, '_setAt', -1.0), 2))
    if s['end'] == 'throw' and nflTarget in receivers:
        row['nflChoice'] = scoreChoice(nflTarget, endAt)
    if d.what == 'throw' and d.target in receivers:
        row['simChoice'] = scoreChoice(d.target, min(d.at, endAt))      # past the NFL release the paths stop being true
    return row


def summary(rows):
    import statistics as st, collections
    q = lambda xs: (st.quantiles(xs, n=4) if len(xs) >= 4 else [float('nan')] * 3)
    pct = lambda a, b: '%3.0f%%' % (100.0 * a / b) if b else '  - '
    n = len(rows)
    print('QB decision replay: %d NFL dropbacks, every man on his real path, the engine passer deciding' % n)
    nfl = collections.Counter(r['nflEnd'] for r in rows)
    sim = collections.Counter(r['sim'] for r in rows)
    print('  NFL ended in: ' + ', '.join('%s %s' % (k, pct(v, n)) for k, v in nfl.most_common()))
    print('  sim decided:  ' + ', '.join('%s %s' % (k, pct(v, n)) for k, v in sim.most_common()))
    for e in ('throw', 'sack', 'scramble'):
        g = [r for r in rows if r['nflEnd'] == e]
        if g:
            c = collections.Counter(r['sim'] for r in g)
            print('    where the NFL play was a %-8s (n %4d): sim %s' % (e, len(g), ', '.join(
                '%s %s' % (k, pct(v, len(g))) for k, v in c.most_common())))
    thr = [r for r in rows if r['nflEnd'] == 'throw']
    nq = q([r['nflAt'] for r in thr])
    print('  NFL time to throw p25/50/75 %.2f %.2f %.2f s' % tuple(nq))
    both = [r for r in thr if r['sim'] == 'throw']
    sq = q([r['simAt'] for r in both])
    print('  sim time to throw p25/50/75 %.2f %.2f %.2f s (where he threw before the NFL play ended; on %s of NFL throws'
          ' he had not decided by the NFL release)' % (*sq, pct(sum(r['sim'] == 'holding' for r in thr), len(thr))))
    diff = [r['simAt'] - r['nflAt'] for r in both]
    print('    sim release minus NFL release, where both threw: p25/50/75 %+.2f %+.2f %+.2f s' % tuple(q(diff)))
    nc = [r['nflChoice'] for r in thr if r.get('nflChoice')]
    sc = [r['simChoice'] for r in rows if r.get('simChoice')]
    for name, g in (('NFL', nc), ('sim', sc)):
        if g:
            print('  %s throws: to the most open route runner %s | target separation p25/50/75 %.1f %.1f %.1f yd | target'
                  ' depth p25/50/75 %.1f %.1f %.1f yd | target rank p50 %.0f'
                  % (name, pct(sum(c['most'] for c in g), len(g)), *q([c['sep'] for c in g]),
                     *q([c['depth'] for c in g]), st.median(c['rank'] for c in g)))
    same = [r for r in both if r.get('nflTarget')]
    print('  same target as the NFL (secondary; the read order is assumed, deepest first): %s of %d'
          % (pct(sum(r['simTarget'] == r['nflTarget'] for r in same), len(same)), len(same)))
    nr = [sum(1 for x in r['reads'] if x[0] <= r['nflAt'] + 1e-9) for r in thr]
    print('  reads he had made by the NFL release: %s' % ', '.join(
        '%d %s' % (k, pct(sum(v == k for v in nr), len(nr))) for k in range(0, 5)))
    rd = [x for r in rows for x in r['reads']]
    if rd:
        err = [x[3] - x[2] for x in rd]
        print('  each read, what he saw minus the truth (openness points): p25/50/75 %+.1f %+.1f %+.1f | the truth cleared'
              ' his bar on %s of reads, what he saw on %s'
              % (*q(err), pct(sum(x[2] >= x[4] for x in rd), len(rd)), pct(sum(x[3] >= x[4] for x in rd), len(rd))))
    tgt = [r['nflOpen'][r['nflTarget']] for r in thr if r.get('nflOpen') and r.get('nflTarget') in r['nflOpen']]
    if tgt:
        bar = st.median(r['bar'] for r in thr if r.get('bar') is not None)
        print('  the engine\'s window measure on the man the NFL passer threw to, at his release: p25/50/75 %.1f %.1f %.1f'
              ' | at or over the engine passer\'s bar (%.0f) %s' % (*q(tgt), bar, pct(sum(v >= bar for v in tgt), len(tgt))))
        best = [max(r['nflOpen'].values()) for r in thr if r.get('nflOpen')]
        print('    ...and on the most open route runner at that moment: p25/50/75 %.1f %.1f %.1f | over the bar %s'
              % (*q(best), pct(sum(v >= bar for v in best), len(best))))
    forced = [r for r in both if r.get('simForced')]
    print('  sim throws that were forced (pressure or out of reads): %s' % pct(len(forced), len(both)))


if __name__ == '__main__':
    every = int(sys.argv[sys.argv.index('--every') + 1]) if '--every' in sys.argv else 4
    out = sys.argv[sys.argv.index('--json') + 1] if '--json' in sys.argv else None
    states = [json.loads(l) for i, l in enumerate(open(STATES)) if i % every == 0]
    with Pool(3) as p:
        rows = [r for r in p.imap(one, states, chunksize=4) if r]
    if out:
        with open(out, 'w') as fh:
            for r in rows:
                fh.write(json.dumps(r) + '\n')
    summary(rows)
