"""What a throw is worth to the passer: completion and interception rates by the window he reads.

The passer's throw decision (`initiative._throwValue`) weighs a throw by the outcome rates of THIS
engine -- the passer knowing the game he plays in. This measures them: for every aimed throw, the
projected window at release (`_fieldOpenness`, the same number the read uses) and the air depth of
the catch point, against what happened. Re-run it whenever the catch, coverage or read physics
changes, and paste the table it prints into `initiative.THROW_OUTCOMES`.

Also prints the value of an ordinary read (every read he makes, thrown to or not), which is what
holding for the next read is worth.

Run: .venv/bin/python pass_value_check.py [plays] [seed]
"""
import collections
import json
import logging
import random
import sys

logging.disable(logging.CRITICAL)
import realroster_check as RC
import initiative as I

RC.VERBOSE = False


def measure(n=2000, seed=21):
    rows, reads, cur = [], [], {}
    realThrow, realRead = I._resolveThrow, I._read

    def throw(st, rec, op, rng):
        f = st.field
        catch, _secs, _fl = I._timedCatch(f, f.get(rec['slot']), f.get('qb'), rec['slot'])
        cur.update(op=op, air=catch[0] - f.los, pressured=bool(getattr(st, 'pressuredNow', False)))
        return realThrow(st, rec, op, rng)

    def read(st, concept, k):
        out = realRead(st, concept, k)
        if out[0] is not None:
            f = st.field
            r = f.get(out[0]['slot'])
            catch, _s, _f = I._timedCatch(f, r, f.get('qb'), out[0]['slot'])
            sit = (st.concept.get('situation') if hasattr(st, 'concept') else None) or {}
            reads.append((out[1], catch[0] - f.los, sit.get('down'), sit.get('ytg'), sit.get('toEndzone')))
        return out

    I._resolveThrow, I._read = throw, read
    try:
        rng = random.Random(seed)
        for _ in range(n):
            cur.clear()
            o, d, con, dep, _r, _q = RC.buildPass(rng)
            # ⚠️ MEASURED UNDER THE PLAIN WINDOW BAR, NOT THE VALUE DECISION, so the table does not
            # feed on itself: outcomes by window are physics, and a policy built from the table
            # would otherwise choose which throws the table gets to see.
            con = dict(con)
            con['throwBar'] = None
            r = I.resolve(o, d, con, dep, rng)
            if 'op' in cur and r['outcome'] in ('complete', 'incomplete', 'interception'):
                gain = ((r.get('airYards') or 0.0) + (r.get('yac') or 0.0)
                        if r['outcome'] == 'complete' else 0.0)
                yac = (r.get('yac') or 0.0) if r['outcome'] == 'complete' else 0.0
                rows.append((cur['op'], cur['air'], r['outcome'], gain, yac, cur.get('pressured', False)))
    finally:
        I._resolveThrow, I._read = realThrow, realRead
    return rows, reads


def table(rows):
    out = {}
    for band in I.THROW_DEPTH_BANDS:
        name, lo, hi = band
        cells = []
        for a, b in zip(I.THROW_WINDOW_EDGES, I.THROW_WINDOW_EDGES[1:]):
            s = [x for x in rows if a <= x[0] < b and lo <= x[1] < hi]
            if not s:
                cells.append(None)
                continue
            c = sum(x[2] == 'complete' for x in s) / len(s)
            it = sum(x[2] == 'interception' for x in s) / len(s)
            g = [x[4] for x in s if x[2] == 'complete']      # yards AFTER the catch: the catch point is known
            cells.append((round(c, 3), round(it, 3), round(sum(g) / len(g), 1) if g else 0.0, len(s)))
        out[name] = cells
    return out


if __name__ == '__main__':
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 21
    rows, reads = measure(n, seed)
    print(json.dumps({'rows': rows, 'reads': reads}))
