"""The sim side of `tools/nfl_reference/bdb_headon_line.py`: the runner's line from each replay-scorecard moment (every
defender on the field) -- his turn away from the moment's defender and his speed at the marks, and the closest that
defender gets. Usage: python tools/viewer/headon_line_sim.py [--every N]"""
import json, logging, os, sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'nfl_reference'))
STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/approach_states.jsonl'


def one(s):
    logging.disable(logging.CRITICAL)
    import field_state as FS, drills as D
    from bdb_headon_line import lineOf
    car, dfd = [], []
    orig = FS.FieldState.step

    def snap(self):
        rb, ss = self.get('rb'), self.get('ss')
        car.append((self.clock, (rb.x, rb.y, rb.vxs, rb.vys)))
        dfd.append((ss.x, ss.y, ss.vxs, ss.vys))

    def step(self, *a, **k):
        if not car:
            snap(self)
        out = orig(self, *a, **k)
        snap(self)
        return out
    FS.FieldState.step = step
    try:
        D.replayRep(s, everyone=True)
    finally:
        FS.FieldState.step = orig
    if not car:
        return None                          # nothing to play: he starts over the sideline or the goal line
    # resample at 0.1 s, the tracking's frame: the last step at or before each tenth
    out, out2, j, k = [], [], 0, 0
    while k * 0.1 <= car[-1][0] + 1e-9:
        while j + 1 < len(car) and car[j + 1][0] <= k * 0.1 + 1e-9:
            j += 1
        out.append(car[j][1])
        out2.append(dfd[j])
        k += 1
    row = lineOf(out, out2, 0.1)
    row.update(kind=s['kind'], gameId=s['gameId'], playId=s['playId'])
    return row


if __name__ == '__main__':
    every = int(sys.argv[sys.argv.index('--every') + 1]) if '--every' in sys.argv else 2
    st_ = [json.loads(l) for l in open(STATES)]
    st_ = [x for k in ('headon', 'side', 'behind')
           for x in [y for y in st_ if y['kind'] == k and y['drive'] >= 1.0][::every]]
    with Pool(3) as p:
        rows = [r for r in p.map(one, st_, chunksize=4) if r]
    from bdb_headon_line import summarize
    summarize(rows, 'sim, from the moment:')
