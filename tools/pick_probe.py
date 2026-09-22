"""What an interception looks like on real rosters: who, where, and why the ball went there.

    .venv/bin/python tools/pick_probe.py [n] [seed]

Wraps `resolveArrival` and `FieldState.throw` so every throw carries its context to the
arrival: the route, how open the target read at release, forced or overthrown, air yards,
and at arrival who was nearer the ball and by how much. Prints the interception rate split
by each of those, so a pick rate can be read as a SHAPE rather than a number.
"""
import sys, os, math, collections, logging
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
logging.disable(logging.CRITICAL)
import field_state as FS
import initiative as I
import realroster_check as R
R.VERBOSE = False

throws = []
_ctx = {}
_origThrow = FS.FieldState.throw
def _throw(self, frm, to, at, seconds, z=1.2):
    a = self.get(to)
    obj = FS.liveObjective(a) if a is not None else None
    cover = [d for d in self.side(FS.DEFENSE)]
    near = min(cover, key=lambda d: math.dist(d.pos, (a.x, a.y))) if a is not None and cover else None
    _ctx.clear()
    _ctx.update(to=to, route=getattr(obj, 'route', '?'), air=at[0] - self.los, secs=seconds,
                sepAtRelease=math.dist(near.pos, (a.x, a.y)) if near else 99.0,
                nearAtRelease=near.slot if near else None,
                broke=getattr(obj, 'brokeOn', None) is not None)
    return _origThrow(self, frm, to, at, seconds, z=z)
FS.FieldState.throw = _throw

_origArr = FS.resolveArrival
def _arr(field, rng):
    out = _origArr(field, rng)
    if _ctx:
        outcome, who, dR, dD = out
        throws.append(dict(_ctx, outcome=outcome, by=who, dR=dR, dD=dD))
    return out
FS.resolveArrival = _arr
I._fs.resolveArrival = _arr

_origOut = I._out
def _out(st, observer=None):
    r = _origOut(st, observer) if observer is not None else _origOut(st)
    if throws and 'forced' not in throws[-1]:
        throws[-1].update(forced=bool(st.forced), over=bool(st.overthrown),
                          openness=st.openness, tq=st.throwQuality)
    return r
I._out = _out


def split(label, key):
    groups = collections.defaultdict(lambda: [0, 0])
    for t in throws:
        g = groups[key(t)]
        g[0] += 1
        g[1] += t['outcome'] == 'intercepted'
    print(f"\n  INT% by {label}")
    for k, (n, p) in sorted(groups.items(), key=lambda kv: str(kv[0])):
        if n >= 20:
            print(f"    {str(k):24} {100*p/n:5.1f}%   n={n}")


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 777
    R.run(n=n, seed=seed)
    picks = [t for t in throws if t['outcome'] == 'intercepted']
    print(f"  throws {len(throws)}  picks {len(picks)} ({100*len(picks)/max(1,len(throws)):.2f}%)")
    split('route', lambda t: t['route'])
    split('thrown before the break', lambda t: t['broke'] is False)
    split('forced', lambda t: t.get('forced'))
    split('overthrown', lambda t: t.get('over'))
    split('separation at release (yd)', lambda t: min(4, int(t['sepAtRelease'])))
    split('air yards', lambda t: min(25, 5 * int(max(0, t['air']) // 5)))
    split('who picked it', lambda t: t['by'] if t['outcome'] == 'intercepted' else '-')
    if picks:
        dr = sorted(t['dR'] for t in picks); dd = sorted(t['dD'] for t in picks)
        k = len(picks)
        print(f"\n  on picks: receiver to ball p50 {dr[k//2]:.2f}  defender to ball p50 {dd[k//2]:.2f}")


if __name__ == '__main__':
    main()
