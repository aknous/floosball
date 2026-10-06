"""The sim's pass protection measured the way `bdb_protection.py` measures the NFL's.

Static-harness dropbacks (`realroster_check.buildPass`), recorded every step from the snap to the end of
the dropback: the throw (the ball leaves his hand), a sack, or a tuck. Rushers are the defenders on a
`RushPasser` job at the snap, blockers the offense on `PassBlock` / `ProtectPocket`, and a block pair
is any blocker/rusher engagement that formed during the dropback (the sim's own assignment).
Usage: python tools/nfl_reference/sim_protection.py N [START] [FLAG=0|1 ...]  (run from the repo root)
"""
import random, logging, sys, os, math, collections, json
sys.path.insert(0, '.')
sys.path.insert(0, os.path.dirname(__file__))
logging.disable(50)
import field_state as FS, initiative as I, realroster_check as RC
RC.VERBOSE = False

PRESSURE_YARDS = 2.0
CONTACT_YARDS = 1.5
PATH_TIMES = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)

args = [a for a in sys.argv[1:] if '=' not in a and not a.startswith('--')]
n = int(args[0]) if args else 400
start = int(args[1]) if len(args) > 1 else 0
for kv in (a for a in sys.argv[1:] if '=' in a):
    k, v = kv.split('=')
    setattr(I if hasattr(I, k) and not hasattr(FS, k) else FS, k, v not in ('0', 'False'))

rec = {}
origStep = FS.FieldState.step
origAssign = FS.FieldState.assignCarryObjectives


def step(self, *a, **k):
    if 'snapY' not in rec:
        c = self.get('ol3') or self.get('qb')
        rec['snapY'] = c.y
        rec['los'] = self.los
        # (collected across the dropback, not at the snap: a lineman is still inside his read
        # (`ReadPlay`) on the first step, and only shows as a rusher once it resolves)
        rec['rushers'], rec['blockers'] = set(), set()
        rec['tackles'] = [abs(m.y - c.y) for m in self.side(FS.OFFENSE) if m.slot in ('ol1', 'ol5')]
        rec['frames'] = []
        rec['pairs'] = set()
    r = origStep(self, *a, **k)
    if rec.get('ended'):
        return r
    for m in self.actors.values():
        job = FS.liveObjective(m)
        if m.side == FS.DEFENSE and isinstance(job, FS.RushPasser):
            rec['rushers'].add(m.slot)
        elif m.side == FS.OFFENSE and isinstance(job, (FS.PassBlock, FS.ProtectPocket)):
            rec['blockers'].add(m.slot)
    fr = {m.slot: (m.x - rec['los'], m.y - rec['snapY']) for m in self.actors.values()}
    rec['frames'].append((self.clock, fr))
    rec.setdefault('eng', []).append((self.clock, {m.slot: m.engagedWith for m in self.side(FS.DEFENSE)}))
    for b in rec['blockers']:
        m = self.get(b)
        if m is not None and m.engagedWith in rec['rushers']:
            rec['pairs'].add((b, m.engagedWith))
            rec.setdefault('held', collections.Counter())[(b, m.engagedWith)] += 1
    if self.ball is not None:
        rec['ended'] = 'throw'
    return r


def assign(self, carrier, gap=None, plaster=False, **kw):
    if carrier == 'qb' and plaster and not rec.get('ended'):
        rec['ended'] = 'scramble'
    return origAssign(self, carrier, gap, plaster, **kw)


FS.FieldState.step = step
FS.FieldState.assignCarryObjectives = assign


def analyse(outcome):
    frames = rec.get('frames') or []
    if not frames:
        return None
    # ⚠️ ONE MAN PER BLOCKER, THE ONE HE BLOCKED LONGEST -- as PFF assigns the NFL's (`pff_nflIdBlockedPlayer`). Every pair
    # that ever touched counted a double team's helper and a brush in passing as blocks of their own, and a third of the
    # "rusher level with his blocker" pairs were not engaged with each other at all.
    held = rec.get('held') or collections.Counter()
    best = {}
    for (b, r), n in held.items():
        if b not in best or n > held[(b, best[b])]:
            best[b] = r
    rec['pairs'] = {(b, r) for b, r in best.items()}
    endKind = 'sack' if outcome == 'sack' else rec.get('ended') or ('throw' if outcome in ('complete', 'incomplete', 'interception', 'throwaway') else outcome)
    if endKind not in ('throw', 'sack', 'scramble'):
        return None
    t0 = frames[0][0]
    box = max(rec['tackles'] or [3.0])
    out = {'secs': frames[-1][0] - t0 + FS.STEP_SECONDS, 'end': endKind, 'qbDepth': frames[-1][1]['qb'][0]}
    blocked = {r for _b, r in rec['pairs']}
    snapPos = frames[0][1]
    for t, fr in frames:
        q = fr['qb']
        best = None
        for r in rec['rushers']:
            p = fr.get(r)
            if p is None:
                continue
            d = math.hypot(p[0] - q[0], p[1] - q[1])
            if d <= PRESSURE_YARDS and (best is None or d < best[0]):
                best = (d, r, p)
        if best is not None:
            _d, r, p = best
            bearing = math.degrees(math.atan2(abs(p[1] - q[1]), p[0] - q[0]))
            out['pressure'] = {'t': t - t0 + FS.STEP_SECONDS, 'edge': abs(snapPos[r][1]) > box,
                               'blocked': r in blocked,
                               'from': 'front' if bearing < 60 else ('side' if bearing <= 120 else 'behind'),
                               'bearing': bearing, 'who': r}
            from protection_report import respond
            qp = [(tt - t0 + FS.STEP_SECONDS, ff['qb']) for tt, ff in frames]
            rp = [(tt - t0 + FS.STEP_SECONDS, ff[r]) for tt, ff in frames if r in ff]
            bps = [[(tt - t0 + FS.STEP_SECONDS, ff[bb]) for tt, ff in frames if bb in ff] for bb in rec['blockers']]
            out['response'] = respond(qp, rp, t - t0 + FS.STEP_SECONDS, box, bps)
            from protection_report import closeIn
            rps = [[(tt - t0 + FS.STEP_SECONDS, ff[rr]) for tt, ff in frames if rr in ff] for rr in rec['rushers']]
            out['close'] = closeIn(qp, rps, t - t0 + FS.STEP_SECONDS)
            from protection_report import lastYard
            eng = [(tt - t0 + FS.STEP_SECONDS, e.get(r)) for tt, e in rec.get('eng', [])]
            out['lastYard'] = lastYard(qp, rp, bps, t - t0 + FS.STEP_SECONDS, eng)
            break
    blocks = []
    for b, r in rec['pairs']:
        contact, first, beat, last = 0.0, None, None, t0
        for t, fr in frames:
            dt = t - last
            last = t
            bp, rp = fr.get(b), fr.get(r)
            if bp is None or rp is None:
                continue
            if math.hypot(bp[0] - rp[0], bp[1] - rp[1]) <= CONTACT_YARDS:
                contact += dt
                if first is None:
                    first = t
            if first is not None and beat is None and rp[0] < bp[0] - 0.5:
                beat = ('inside' if abs(rp[1]) < abs(bp[1]) else 'outside', t - t0 + FS.STEP_SECONDS)
        if first is not None:
            from protection_report import firstLevel, afterLevel
            _p = lambda who: [(tt - t0 + FS.STEP_SECONDS, ff[who]) for tt, ff in frames if who in ff]
            tl = firstLevel(_p(b), _p(r), _p('qb'), first - t0 + FS.STEP_SECONDS)
            level = afterLevel(_p(b), _p(r), _p('qb'), tl) if tl is not None else None
            after = None
            if beat is not None:
                from protection_report import afterBeat
                path = lambda who: [(tt - t0 + FS.STEP_SECONDS, ff[who]) for tt, ff in frames if who in ff]
                after = afterBeat(path(b), path(r), path('qb'), beat[1])
            blocks.append({'contact': contact, 'firstAt': first - t0, 'beat': beat[0] if beat else None,
                           'beatAt': beat[1] if beat else None, 'edge': abs(snapPos[r][1]) > box, 'after': after,
                           'rusher': r, 'level': level, 'levelAt': tl, 'endAt': frames[-1][0] - t0 + FS.STEP_SECONDS,
                           'wide': abs(snapPos[r][1]) - box,
                           'line': b in FS.OFFENSE_LINE,
                           'inContact': __import__('protection_report').inContact(
                               _p(b), _p(r), _p('qb'), first - t0 + FS.STEP_SECONDS, tl)})
    out['blocks'] = blocks
    from protection_report import closeIn
    _qp = [(tt - t0 + FS.STEP_SECONDS, ff['qb']) for tt, ff in frames]
    _rps = [[(tt - t0 + FS.STEP_SECONDS, ff[rr]) for tt, ff in frames if rr in ff] for rr in rec['rushers']]
    out['reachInfo'] = closeIn(_qp, _rps, 0.0)
    paths = []
    for r in rec['rushers']:
        if abs(snapPos[r][1]) <= box:
            continue
        side = 1.0 if snapPos[r][1] > 0 else -1.0
        b = next((bb for bb, rr in rec['pairs'] if rr == r), None)
        row = {}
        for T in PATH_TIMES:
            fr = next((f for t, f in frames if t - t0 + FS.STEP_SECONDS >= T - 1e-6), None)
            if fr is None:
                break
            rp, qp = fr[r], fr['qb']
            bp = fr.get(b) if b else None
            row[T] = {'rDepth': rp[0], 'rWide': rp[1] * side - box, 'qbDepth': qp[0],
                      'toQb': math.hypot(rp[0] - qp[0], rp[1] - qp[1]),
                      'bDepth': bp[0] if bp else None, 'bWide': (bp[1] * side - box) if bp else None}
        paths.append(row)
    out['edgePaths'] = paths
    ring = []
    for b in ('ol1', 'ol2', 'ol3', 'ol4', 'ol5'):
        if b not in snapPos:
            continue
        row = {'grp': {'ol1': 'tackle', 'ol5': 'tackle', 'ol2': 'guard', 'ol4': 'guard', 'ol3': 'center'}[b]}
        for T in PATH_TIMES:
            fr = next((f for t, f in frames if t - t0 + FS.STEP_SECONDS >= T - 1e-6), None)
            if fr is None:
                break
            bp, qp = fr[b], fr['qb']
            row[T] = {'depth': bp[0], 'toQb': math.hypot(bp[0] - qp[0], bp[1] - qp[1])}
        ring.append(row)
    out['ring'] = ring
    al = {'qbDepth': snapPos['qb'][0], 'box': box, 'rush': []}
    for r in rec['rushers']:
        d0, y0 = snapPos[r]
        al['rush'].append({'edge': abs(y0) > box, 'depth': d0, 'outside': abs(y0) - box})
    grpOf = {'ol1': 'tackle', 'ol5': 'tackle', 'ol2': 'guard', 'ol4': 'guard', 'ol3': 'center'}
    al['ol'] = [{'grp': g, 'depth': snapPos[s][0], 'width': abs(snapPos[s][1])} for s, g in grpOf.items() if s in snapPos]
    out['align'] = al
    out['doubles'] = [{'edge': abs(snapPos[r][1]) > box, 'n': len({b for b, rr in rec['pairs'] if rr == r})}
                      for r in rec['rushers'] if r in snapPos]
    return out


results = []
for i in range(n):
    rec.clear()
    rng = random.Random(6600001 + start + i)
    of, d, con, dep, _r, _q = RC.buildPass(rng)
    o = I.resolve(of, d, con, dep, rng)
    a = analyse(o['outcome'])
    if a:
        results.append(a)

if '--json' in sys.argv:
    print(json.dumps(results))
else:
    from protection_report import report, edgeReport, ringReport, alignReport, doubleReport, responseReport
    if '--response' in sys.argv:
        report('sim', results)
        responseReport('sim', results)
        from protection_report import beatenReport, closeInReport
        beatenReport('sim', results)
        closeInReport('sim', results)
        from protection_report import lastYardReport, levelReport
        lastYardReport('sim', results)
        levelReport('sim', results)
        from protection_report import survivalReport
        survivalReport('sim', results)
        from protection_report import contactReport
        contactReport('sim', results)
        ringReport('sim', results)
        sys.exit(0)
    alignReport('sim', results)
    report('sim', results)
    edgeReport('sim', results)
    ringReport('sim', results)
    doubleReport('sim', results)
