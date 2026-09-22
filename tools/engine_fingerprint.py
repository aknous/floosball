"""Fingerprint the spatial engine: seeded plays, every body's position after every slice.

    .venv/bin/python tools/engine_fingerprint.py            # print the digest
    .venv/bin/python tools/engine_fingerprint.py --save F   # write it
    .venv/bin/python tools/engine_fingerprint.py --check F  # compare against a saved one

For refactors that must not change behaviour (e.g. converting the turn economy's per-round
units into seconds). Positions are rounded to 1e-6 yards so float re-association in a unit
conversion does not read as a behaviour change, while any real divergence -- a different
branch, a different roll -- shows up immediately and is located to the first play that moved.
"""
import sys, os, json, hashlib, random, logging
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
logging.disable(logging.CRITICAL)
import field_state as FS
import initiative as I
import test_initiative as T
import realrun_check as RR

PASS_PLAYS = 150
RUN_PLAYS = 150

_trace = []
_orig = FS.FieldState._advanceOnce
def _hooked(self, *a, **k):
    out = _orig(self, *a, **k)
    _trace.append(tuple((s, round(p.x, 6), round(p.y, 6)) for s, p in sorted(self.actors.items())))
    return out
FS.FieldState._advanceOnce = _hooked


def _summ(r):
    keep = {}
    for k, v in r.items():
        if isinstance(v, float):
            keep[k] = round(v, 6)
        elif isinstance(v, (int, str, bool, type(None))):
            keep[k] = v
    return keep


def fingerprint():
    plays = []
    rng = random.Random(4242)
    for i in range(PASS_PLAYS):
        _trace.clear()
        r = T._play(rng)
        plays.append(('pass', i, _summ(r), hashlib.sha1(repr(_trace).encode()).hexdigest()))
    rng = random.Random(4243)
    for i in range(RUN_PLAYS):
        _trace.clear()
        off, dfn = RR.carry(rng)
        r = I.resolveRun(off, dfn, gap=FS.GAP_ORDER[i % 6], rng=rng)
        plays.append(('run', i, _summ(r), hashlib.sha1(repr(_trace).encode()).hexdigest()))
    return plays


# Output keys renamed while retiring the turn economy: (old, new, old -> new value).
RENAMES = (('tackleTicks', 'tackleSeconds', lambda v: None if v is None else v * 0.75),
           ('ticks', 'seconds', lambda v: None if v is None else v * 0.75))


def _renamed(play):
    """Read a saved baseline under today's key names, so a rename is not a divergence."""
    kind, i, summ, trace = play
    summ = dict(summ)
    for old, new, conv in RENAMES:
        if old in summ:
            summ[new] = conv(summ.pop(old))
    return [kind, i, summ, trace]


def main():
    plays = fingerprint()
    digest = hashlib.sha1(json.dumps(plays, sort_keys=True, default=str).encode()).hexdigest()
    args = sys.argv[1:]
    if args[:1] == ['--save']:
        json.dump(plays, open(args[1], 'w'), default=str)
        print('saved', digest)
    elif args[:1] == ['--check']:
        base = json.load(open(args[1]))
        cur = json.loads(json.dumps(plays, default=str))
        for b, c in zip(base, cur):
            b = _renamed(b)
            if b != c:
                print('FIRST DIVERGENCE:', b[0], b[1])
                print('  was', b[2]); print('  now', c[2])
                print('  trace', 'same' if b[3] == c[3] else 'DIFFERENT')
                sys.exit(1)
        print('identical', digest)
    else:
        print(digest)


if __name__ == '__main__':
    main()
