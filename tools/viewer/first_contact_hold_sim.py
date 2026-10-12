"""The sim side of `tools/nfl_reference/bdb_first_contact_hold.py`: once the moment's defender (`ss`) is within a yard
of the carrier, do they come apart (more than 2 yd apart with the play still on), and how does the play end. Replay
scorecard catch moments, every defender on the field. Also splits the sim's contacts by what the engine did at the
first touch: a body hit or hands first, and whether the grip was broken (`_loseGrip`) or the runner went down.
Usage: python tools/viewer/first_contact_hold_sim.py [--every N]"""
import json, logging, math, os, sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'nfl_reference'))
STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/approach_states.jsonl'


def one(s):
    logging.disable(logging.CRITICAL)
    import field_state as FS, drills as D
    from bdb_contact_break import CONTACT_YARDS
    from bdb_first_contact_hold import APART_YARDS
    rec = {'lost': 0, 'prev': None}
    orig, origLose = FS.FieldState.step, FS._loseGrip

    def lose(rb, a, *k, **kw):
        if a.slot == 'ss':
            rec['lost'] += 1
        return origLose(rb, a, *k, **kw)

    def step(self, *a, **k):
        rb, ss = self.get('rb'), self.get('ss')
        before = ((rb.x, rb.y, rb.vxs, rb.vys), (ss.x, ss.y, ss.vxs, ss.vys))
        rec.setdefault('hist', []).append((self.clock, math.atan2(rb.vys, rb.vxs), math.hypot(rb.vxs, rb.vys)))
        lx, ly = rb.x - ss.x, rb.y - ss.y
        ln = math.hypot(lx, ly) or 1.0
        squareNow = (ss.fx * lx + ss.fy * ly) / ln
        out = orig(self, *a, **k)
        d = math.hypot(rb.x - ss.x, rb.y - ss.y)
        if 'first' not in rec:
            if d <= CONTACT_YARDS:
                rec['first'], rec['x0'] = self.clock, rb.x
                from bdb_first_contact_hold import approachOf
                rec['course'], rec['drive'] = approachOf(*before)     # just before the step that brought them together
                rec['square'] = squareNow
                h1 = rec['hist'][-1]
                h0 = min(rec['hist'], key=lambda x: abs(x[0] - (h1[0] - 0.3)))
                rec['late'] = (abs(math.degrees((h1[1] - h0[1] + math.pi) % (2.0 * math.pi) - math.pi))
                               if h0[2] > 1.0 and h1[2] > 1.0 else None)
        elif 'apart' not in rec and d > APART_YARDS:
            rec['apart'] = self.clock
        if 'first' in rec and 'wrapped' not in rec and ss.wrapping == 'rb':
            rec['wrapped'] = 'hands' if getattr(ss, 'bodyInLeft', 0.0) > 0.0 else 'body'
        return out
    FS.FieldState.step, FS._loseGrip = step, lose
    try:
        r = D.replayRep(s, everyone=True)
    finally:
        FS.FieldState.step, FS._loseGrip = orig, origLose
    if 'first' not in rec:
        return None
    ended = 'tackle' if r['outcome'] == 'tackle' else 'out_of_bounds' if r['outcome'] == 'out' else r['outcome']
    credited = bool(r.get('inOn') or r.get('pushedOut'))
    from bdb_first_contact_hold import howOf
    apart = 'apart' in rec and rec['apart'] < r['seconds'] - 1e-6
    return dict(kind=s['kind'], apart=apart, apartAt=rec['apart'] - rec['first'] if apart else None,
                after=None,
                secs=r['seconds'] - rec['first'], how=howOf(ended, credited), wrapped=rec.get('wrapped', 'none'),
                lost=rec['lost'], x0=rec['x0'], yards=r['yards'], start=s['rb']['x'], course=rec.get('course'),
                drive=rec.get('drive'), late=rec.get('late'), square=rec.get('square'))


if __name__ == '__main__':
    every = int(sys.argv[sys.argv.index('--every') + 1]) if '--every' in sys.argv else 2
    st_ = [json.loads(l) for l in open(STATES)]
    st_ = [x for k in ('headon', 'side', 'behind')
           for x in [y for y in st_ if y['kind'] == k and y['drive'] >= 1.0][::every]]
    with Pool(3) as p:
        rows = [r for r in p.map(one, st_, chunksize=4) if r]
    for r in rows:
        r['after'] = r['start'] + r['yards'] - r['x0']   # where he ended, less where he was at first contact
    from bdb_first_contact_hold import summarize
    summarize(rows, 'sim, the moment\'s defender within 1.0 yd of the carrier:')
    import collections
    for kind in ('headon', 'side', 'behind'):
        g = [r for r in rows if r['kind'] == kind]
        c = collections.Counter((r['wrapped'], 'grip torn' if r['lost'] else 'kept') for r in g)
        print('  %-6s first touch: %s' % (kind, ', '.join('%s %s %.0f%%' % (w, l, 100.0 * v / len(g))
                                                         for (w, l), v in sorted(c.items()))))
