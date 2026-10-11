"""What the Carry skill decides in the replay scorecard's catch moments (every defender on the field), read by read
(2026-10-11, the head-on defender): his course, the line he chose, the best line, what the line along his own course
was worth, and whether he switched. The sim's runner swerves hard in the first half second and then partly comes
back (`headon_line_sim.py`) where the NFL's bends smoothly; this says which of value, the switch rule or the steering
does it. Usage: python tools/viewer/carry_decisions.py [--every N] [--kinds headon,side,behind]"""
import json, logging, math, os, statistics as st, sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/approach_states.jsonl'


def _off(a, b):
    return (a - b + 180.0) % 360.0 - 180.0


def one(s):
    logging.disable(logging.CRITICAL)
    import football_skills as SK, drills as D
    reads = []
    orig = SK.Carry._target

    def tgt(self, a, pic, at):
        before = self.heading
        juke0 = self.juke is not None or self.cutback is not None
        out = orig(self, a, pic, at)
        if juke0 or not self.lines or self.juke is not None:
            return out                       # mid-move, or no read this call
        sp = math.hypot(a.vxs, a.vys)
        course = math.degrees(math.atan2(a.vys, a.vxs)) if sp > 0.5 else (before or 0.0)
        best = max(self.lines, key=lambda ln: ln.yards)
        straight = min(self.lines, key=lambda ln: abs(_off(ln.heading, course)))
        reads.append(dict(t=round(pic.clock, 3), course=course, chosen=self.heading, best=best.heading,
                          bestYards=best.yards, straightYards=straight.yards, worth=self.worth,
                          switched=before is not None and before != self.heading, first=before is None,
                          ends=best.ends, speed=sp, chosenSpeed=a.chosenSpeed))
        return out
    SK.Carry._target = tgt
    try:
        r = D.replayRep(s, everyone=True)
    finally:
        SK.Carry._target = orig
    if not reads:
        return None
    # signed like the line tools: + away from the side the moment's defender started on
    rb, ss = s['rb'], s['ss']
    h0 = math.atan2(rb['vy'], rb['vx'])
    away = -1.0 if (math.cos(h0) * (ss['y'] - rb['y']) - math.sin(h0) * (ss['x'] - rb['x'])) > 0.0 else 1.0
    for x in reads:
        for k in ('course', 'chosen', 'best'):
            if x[k] is not None:
                x[k + 'Off'] = _off(x[k], math.degrees(h0)) * away
    return dict(kind=s['kind'], reads=reads, outcome=r['outcome'], reached=r['reached'])


def summarize(rows):
    for kind in ('headon', 'side', 'behind'):
        g = [r for r in rows if r['kind'] == kind]
        if len(g) < 10:
            continue
        first = [r['reads'][0] for r in g]
        gaps = [b['t'] - a['t'] for r in g for a, b in zip(r['reads'], r['reads'][1:])]
        print('== %s: %d replays, reads every %.2f s (p50)' % (kind, len(g), st.median(gaps) if gaps else 0.0))
        jump = [abs(_off(x['chosen'], x['course'])) for x in first]
        print('  first read: the line he takes is %.0f deg off his course (p50; p25 %.0f, p75 %.0f), %.0f%% of them 20+ deg'
              % (st.median(jump), *st.quantiles(jump, n=4)[::2], 100.0 * sum(j >= 20 for j in jump) / len(jump)))
        gain = [x['bestYards'] - x['straightYards'] for x in first]
        print('     worth over holding his course: p25/50/75 %+.1f %+.1f %+.1f yd | planted (braking to cut) %.0f%%'
              % (*st.quantiles(gain, n=4), 100.0 * sum(x['chosenSpeed'] is not None for x in first) / len(first)))
        print('     turned toward + (away from his side) %.0f%% of first reads' % (
            100.0 * sum(x['chosenOff'] - x['courseOff'] > 0 for x in first) / len(first)))
        sw = [sum(x['switched'] for x in r['reads'] if x['t'] <= 1.0) for r in g]
        rev = []
        for r in g:
            n, last = 0, None
            for x in r['reads']:
                if x['t'] > 1.0 or not x['switched']:
                    continue
                d = 1.0 if _off(x['chosen'], x['course']) > 0 else -1.0
                if last is not None and d != last:
                    n += 1
                last = d
            rev.append(n)
        size = [abs(_off(b['chosen'], a['chosen'])) for r in g for a, b in zip(r['reads'], r['reads'][1:])
                if b['switched'] and b['t'] <= 1.0]
        print('  first second: line changes per play p50 %.0f (mean %.1f, %.0f%% change at least once) | size of a change '
              'p50 %.0f deg | the change reverses direction in %.0f%% of plays'
              % (st.median(sw), st.mean(sw), 100.0 * sum(n > 0 for n in sw) / len(sw), st.median(size) if size else 0.0,
                 100.0 * sum(n > 0 for n in rev) / len(rev)))
        for mark in (0.25, 0.5, 0.75):
            xs = [min(r['reads'], key=lambda x: abs(x['t'] - mark)) for r in g]
            print('  at %.2f s: course %+.0f, chosen line %+.0f, best line %+.0f (p50, off the moment\'s heading, + away)'
                  % (mark, st.median(x['courseOff'] for x in xs), st.median(x['chosenOff'] for x in xs),
                     st.median(x['bestOff'] for x in xs)))


if __name__ == '__main__':
    every = int(sys.argv[sys.argv.index('--every') + 1]) if '--every' in sys.argv else 2
    kinds = sys.argv[sys.argv.index('--kinds') + 1].split(',') if '--kinds' in sys.argv else ['headon']
    st_ = [json.loads(l) for l in open(STATES)]
    st_ = [x for k in kinds for x in [y for y in st_ if y['kind'] == k and y['drive'] >= 1.0][::every]]
    with Pool(3) as p:
        rows = [r for r in p.map(one, st_, chunksize=4) if r]
    summarize(rows)
