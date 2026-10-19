"""The edge rusher's chain by tier (owner, 2026-10-19, the tier check: *"yes start with the edge rusher"*): of the same
seeded real-roster dropbacks with the end (`de`) at a tier, how often he beats his blocker (`FieldState._rushMoveWins`),
how soon, and how many of those wins become his sack. Splits a steep sack curve into the win and what follows it.
Usage: python tools/nfl_reference/rush_chain.py N [tiers...]   (run from the repo root)"""
import sys
import random
import logging
import statistics as st
from multiprocessing import Pool

sys.path.insert(0, '.')
sys.path.insert(0, 'tools/nfl_reference')


def _one(args):
    tier, i, attr = args
    logging.disable(50)
    import tiers as T
    import realroster_check as RC
    import initiative
    import field_state as FS
    T.GROUP = attr
    wins = []
    orig = FS.FieldState._rushMoveWins
    if not getattr(FS.FieldState, '_spied', False):
        def spy(self, blocker, rusher, hold=None):
            won = orig(self, blocker, rusher, hold)
            if won and rusher.slot == 'de':
                FS.FieldState._wins.append(self.clock)
            return won
        FS.FieldState._rushMoveWins = spy
        step = FS.FieldState.step

        def stepSpy(self, *a, **kw):
            out = step(self, *a, **kw)
            de = self.actors.get('de') if hasattr(self, 'actors') else None
            if de is not None:
                tr = FS.FieldState._track
                prev = tr[-1][1] if tr else None
                if prev and not de.engagedWith:
                    b, qb = self.actors.get(prev), self.actors.get('qb')
                    if b is not None and qb is not None:
                        import math
                        FS.FieldState._releases.append((
                            round(math.hypot(b.x - de.x, b.y - de.y), 2), (b.downFor or 0.0) > 0.0,
                            math.hypot(de.x - qb.x, de.y - qb.y) < math.hypot(b.x - qb.x, b.y - qb.y),
                            getattr(b, 'handsOffUntil', 0.0) > self.clock - 0.1, type(FS.liveObjective(b)).__name__))
                FS.FieldState._track.append((self.clock, de.engagedWith, de.x, de.y))
            return out
        FS.FieldState.step = stepSpy
        rel = FS.FieldState._diceRelease

        def relSpy(self, rs, beaten):
            if rs == 'de' and rs in getattr(self, '_dice', {}):
                st_ = self._dice[rs]
                FS.FieldState._dr.append((round(self.clock, 2), bool(beaten), st_.get('won'),
                                          round(st_.get('depth') or 0.0, 2), self._diceCenter() is None))
            return rel(self, rs, beaten)
        FS.FieldState._diceRelease = relSpy
        FS.FieldState._spied = True
    FS.FieldState._wins = []
    FS.FieldState._track = []
    FS.FieldState._releases = []
    FS.FieldState._dr = []
    rng = random.Random(4242 * 1000003 + i)
    o, d, c, dep, _r, _q = RC.buildPass(rng)
    if 'de' in d['attrs']:
        T.setTier(d['attrs']['de'], tier)
        d['speeds']['de'] = T._speed(tier)
        cov = (d.get('coverage') or {}).get('te')
        if isinstance(cov, dict):
            T.setTier(cov, tier, skip=('route', 'technique'))
            if 'speed' in cov:
                cov['speed'] = T._speed(tier)
    r = initiative.resolve(o, d, c, dep, rng)
    w = list(FS.FieldState._wins)
    tr = FS.FieldState._track
    engaged = [t for t, e, _x, _y in tr if e]
    blockers = sorted({e for _t, e, _x, _y in tr if e})
    # how long he was blocked, and when he was last blocked before the play ended
    return (r['outcome'], r.get('sackedBy'), w[0] if w else None, len(engaged) / max(1, len(tr)),
            engaged[-1] if engaged else None, tr[-1][0] if tr else None, ','.join(blockers),
            list(FS.FieldState._releases), list(FS.FieldState._dr))


if __name__ == '__main__':
    n = int(sys.argv[1])
    rest = sys.argv[2:]
    attr = rest.pop(0) if rest and not rest[0][0].isdigit() else 'all'
    tiers = [float(x) for x in rest] or [60.0, 70.0, 80.0, 90.0, 99.0]
    with Pool(8) as p:
        for tier in tiers:
            rows = p.map(_one, [(tier, i, attr) for i in range(n)], chunksize=25)
            won = [r for r in rows if r[2] is not None]
            his = [r for r in rows if r[1] == 'de']
            fromWin = [r for r in won if r[1] == 'de']
            print('de %-8s %5.1f | beats his man %5.1f%% of dropbacks, first at %.2fs | his sacks %4.1f%% | of his wins '
                  '%4.1f%% become his sack | sacks %4.1f%%' % (
                      attr, tier, 100 * len(won) / n, st.median(r[2] for r in won) if won else 0.0,
                      100 * len(his) / n, 100 * len(fromWin) / max(1, len(won)),
                      100 * sum(r[0] == 'sack' for r in rows) / n), flush=True)
            free = [r for r in his if r[4] is None]
            late = [r[5] - r[4] for r in his if r[4] is not None]
            print('      blocked %.0f%% of his ticks | his sacks never blocked %d of %d; else freed %.2fs before the end | '
                  'blocked by %s' % (100 * st.mean(r[3] for r in rows), len(free), len(his), st.median(late) if late else 0.0,
                                     __import__('collections').Counter(r[6] for r in rows).most_common(4)), flush=True)
            rel = [x for r in his for x in r[7]]
            C = __import__('collections').Counter
            print('      releases on his sack plays %d: blocker down %d, rusher past him %d, hands just off %d, '
                  'blocker job %s, apart median %.2f yd' % (
                      len(rel), sum(x[1] for x in rel), sum(x[2] for x in rel), sum(x[3] for x in rel),
                      C(x[4] for x in rel).most_common(3), st.median(x[0] for x in rel) if rel else 0.0), flush=True)
            dr = [x for r in his for x in r[8]]
            print('      dice releases on his sack plays %d: won a rep %d (%s), passer out of the pocket %d, depth at release '
                  'median %.2f' % (len(dr), sum(x[1] for x in dr), C(x[2] for x in dr if x[1]).most_common(3),
                                   sum(x[4] for x in dr), st.median(x[3] for x in dr) if dr else 0.0), flush=True)
            drAll = [x for r in rows for x in r[8]]
            print('      dice on all plays: %d blocks ended, won %d (%.1f%% of dropbacks)' % (
                len(drAll), sum(x[1] for x in drAll), 100 * sum(x[1] for x in drAll) / n), flush=True)
            allrel = [x for r in rows for x in r[7]]
            print('      releases on all plays %d (%.2f a dropback): past him %d, down %d' % (
                len(allrel), len(allrel) / n, sum(x[2] for x in allrel), sum(x[1] for x in allrel)), flush=True)
