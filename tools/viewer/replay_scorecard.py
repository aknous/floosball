"""The replay scorecard: every NFL head-on approach played out by the sim from the same moment (`drills.replayRep`),
and the two put side by side -- one table, measured after every change, so a fix that helps one row and hurts another
shows at once (owner, 2026-10-11).

The NFL side is what really happened from that moment (`tools/nfl_reference/bdb_headon_cut.py --states`): did that
defender get within a yard of the carrier, and was he named among the tacklers. ⚠️ "Made" is a FLOOR there --
teammates arrive and take tackles the replay's lone defender has to make himself -- so read reach as the clean
comparison and tackles as a bound. Usage: python tools/viewer/replay_scorecard.py [STATES] [--procs N]"""
import json, os, sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/headon_states.jsonl'
DRIVE_MIN = 1.0          # the defender coming at the carrier himself (`bdb_headon_cut.DRIVE_MIN`)
TURNS = ((-180, -10, 'toward him'), (-10, 15, 'held his line'), (15, 30, '15-30 away'), (30, 45, '30-45 away'),
         (45, 181, '45+ away'))


def _one(state):
    import logging
    logging.disable(logging.CRITICAL)
    import drills as D
    return state, D.replayRep(state)


def pct(x, n):
    return '%3.0f%%' % (100.0 * x / n) if n else '   -'


def scorecard(pairs):
    n = len(pairs)
    print('NFL head-on approaches replayed: %d (defender coming at the carrier, meeting 0.6-1.1 s off)\n' % n)
    nr = sum(s['contact'] for s, _ in pairs)
    sr = sum(r['reached'] for _, r in pairs)
    nm = sum(s['made'] for s, _ in pairs)
    st = sum(r['outcome'] == 'tackle' for _, r in pairs)
    print('                       NFL          sim')
    print('  defender within 1 yd %s         %s' % (pct(nr, n), pct(sr, n)))
    print('  tackled              %s (floor) %s' % (pct(nm, n), pct(st, n)))
    print('  made once reached    %s         %s' % (pct(sum(s['made'] for s, _ in pairs if s['contact']), nr),
                                                    pct(sum(r['outcome'] == 'tackle' for _, r in pairs if r['reached']), sr)))
    print('\n  by the runner\'s turn over 0.5 s (each side its own runner\'s turn):')
    print('                   NFL share  reached  made  |  sim share  reached  tackled')
    for lo, hi, name in TURNS:
        g = [s for s, _ in pairs if lo <= s['turn'] < hi]
        h = [r for _, r in pairs if r['turn'] is not None and lo <= r['turn'] < hi]
        print('  %-14s   %s     %s   %s |    %s     %s    %s' % (
            name, pct(len(g), n), pct(sum(s['contact'] for s in g), len(g)), pct(sum(s['made'] for s in g), len(g)),
            pct(len(h), n), pct(sum(r['reached'] for r in h), len(h)),
            pct(sum(r['outcome'] == 'tackle' for r in h), len(h))))
    both = sum(1 for s, r in pairs if s['contact'] and r['reached'])
    print('\n  case by case: NFL reached and sim reached %d of %d; NFL did not and sim did %d of %d' % (
        both, nr, sum(1 for s, r in pairs if not s['contact'] and r['reached']), n - nr))
    outs = {}
    for _, r in pairs:
        outs[r['outcome']] = outs.get(r['outcome'], 0) + 1
    print('  sim outcomes:', outs)


def main(argv):
    path = next((a for a in argv if not a.startswith('--') and not a.isdigit()), STATES)
    procs = int(argv[argv.index('--procs') + 1]) if '--procs' in argv else 3
    states = [json.loads(l) for l in open(path)]
    states = [s for s in states if s['drive'] >= DRIVE_MIN]
    with Pool(procs) as pool:
        pairs = pool.map(_one, states, chunksize=8)
    scorecard(pairs)


if __name__ == '__main__':
    main(sys.argv[1:])
