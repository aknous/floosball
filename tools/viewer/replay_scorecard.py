"""The replay scorecard: every NFL head-on approach played out by the sim from the same moment (`drills.replayRep`),
and the two put side by side -- one table, measured after every change, so a fix that helps one row and hurts another
shows at once (owner, 2026-10-11).

The NFL side is what really happened from that moment (`tools/nfl_reference/bdb_headon_cut.py --states`): did that
defender get within a yard of the carrier, and was he named among the tacklers. ⚠️ BEING NAMED IS NOT BRINGING HIM
DOWN (2026-10-11). The play-by-play names every man in a shared tackle, AND the man who pushed him out of bounds -- from
the side or behind, a quarter of the plays its defender reached ended out of bounds with him named. So the sim's side
of that row is `credited`: he was holding the runner as he went down (`inOn`), or holding or on him as he went out
(`pushedOut`). Read the old way, against the sim's single tackler, it showed a ~20-point finishing gap from the side and
behind that was the counting, not the tackling.

The situations (`tools/nfl_reference/bdb_approach_states.py`): a lone defender closing with the meeting 0.6-1.1 s off,
HEAD ON (in front, coming the other way), from the SIDE, or from BEHIND -- one block each -- and GROUP moments, every
defender within 10 yd of the carrier with at least two near him (`bdb_group_states.py`, `drills.replayGroup`), no
blockers on either side's ledger: the NFL plays had them and the replays do not. And RUN plays (2017, BDB 2019,
`bdb2019_run_states.py`, `drills.replayRun`): from the HANDOFF, and from the first moment the carrier is 2+ yd PAST
THE LINE with a defender closing -- every player on the field, the offense blocking with a GENERIC block (`ReturnBlock`),
not the play's assignments.
Usage: python tools/viewer/replay_scorecard.py [--procs N] [--kinds headon,side,behind,group] [--everyone]
[--every N]  (every Nth moment of each kind)
[--set NAME=VALUE,...]  (an engine constant in `field_state` or `football_skills` for this run -- to switch a piece off
                         and see what it does; true/false/numbers)
[--json OUT]  (a summary per kind, for tables across runs)"""
import json, os, sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/approach_states.jsonl'
GROUP_STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/group_states.jsonl'
RUN_STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/run_states.jsonl'
KINDS = ('headon', 'side', 'behind', 'group', 'run_handoff', 'run_open')
TITLES = {'headon': 'HEAD ON (in front, coming the other way)', 'side': 'FROM THE SIDE (60-120 deg off his heading)',
          'behind': 'FROM BEHIND (chasing him)'}
DRIVE_MIN = 1.0          # the defender coming at the carrier himself (`bdb_headon_cut.DRIVE_MIN`)
TURNS = ((-180, -10, 'toward him'), (-10, 15, 'held his line'), (15, 30, '15-30 away'), (30, 45, '30-45 away'),
         (45, 181, '45+ away'))


EVERYONE = False         # replay the lone-defender moments with every defender on the field (`--everyone`)


def _apply(sets):
    """Set engine constants for this process (`--set`): NAME=VALUE, in `field_state` or else `football_skills`."""
    import field_state as FS
    import football_skills as SK
    for item in sets:
        name, val = item.split('=', 1)
        v = {'true': True, 'false': False, '1': True, '0': False}.get(val.lower())
        if v is None:
            v = float(val)
        mod = FS if hasattr(FS, name) else SK if hasattr(SK, name) else None
        if mod is None:
            raise SystemExit('--set: no constant %s in field_state or football_skills' % name)
        setattr(mod, name, v)


def _one(job):
    state, everyone, sets = job
    import logging
    logging.disable(logging.CRITICAL)
    if sets:
        _apply(sets)
    import drills as D
    kind = state.get('kind')
    if kind == 'group':
        return state, D.replayGroup(state)
    if kind in ('run_handoff', 'run_open'):
        return state, D.replayRun(state)
    return state, D.replayRep(state, everyone=everyone)


def pct(x, n):
    return '%3.0f%%' % (100.0 * x / n) if n else '   -'


def scorecard(pairs, title='HEAD ON'):
    n = len(pairs)
    if not n:
        return
    print('== %s: %d NFL moments replayed (defender coming at the carrier, meeting 0.6-1.1 s off)\n' % (title, n))
    nr = sum(s['contact'] for s, _ in pairs)
    sr = sum(r['reached'] for _, r in pairs)
    nm = sum(s['made'] for s, _ in pairs)
    st = sum(r['outcome'] == 'tackle' for _, r in pairs)
    credited = lambda r: bool(r.get('inOn', r.get('made', r['outcome'] == 'tackle')) or r.get('pushedOut'))
    sm = sum(credited(r) for _, r in pairs)
    print('                       NFL          sim')
    print('  defender within 1 yd %s         %s' % (pct(nr, n), pct(sr, n)))
    print('  credited with it     %s         %s  (in on the tackle, or put him out)' % (pct(nm, n), pct(sm, n)))
    print('  credited once reached %s        %s' % (pct(sum(s['made'] for s, _ in pairs if s['contact']), nr),
                                                    pct(sum(credited(r) for _, r in pairs if r['reached']), sr)))
    if 'tackled' in pairs[0][0]:
        print('  tackled by anyone    %s         %s' % (pct(sum(s['tackled'] for s, _ in pairs), n), pct(st, n)))
        print('  out of bounds        %s         %s' % (pct(sum(s['ended'] == 'out_of_bounds' for s, _ in pairs), n),
                                                        pct(sum(r['outcome'] == 'out' for _, r in pairs), n)))
        print('  yards after p25/50/75  %s   %s' % (quart([s['yards'] for s, _ in pairs]),
                                                    quart([r['yards'] for _, r in pairs])))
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
    print()


def quart(xs):
    import statistics as st
    return '-' if len(xs) < 4 else '%5.1f %5.1f %5.1f' % tuple(st.quantiles(xs, n=4))


def groupCard(pairs):
    n = len(pairs)
    if not n:
        return
    print('== GROUP (two or more defenders near him, all within 10 yd in): %d NFL moments replayed, no blockers\n' % n)
    print('                         NFL                    sim')
    for label, nfl, sim in (
            ('a defender within 1 yd', lambda s: s['reached'], lambda r: r['reached']),
            ('ended in a tackle', lambda s: s['tackled'], lambda r: r['outcome'] == 'tackle'),
            ('out of bounds', lambda s: s['ended'] == 'out_of_bounds', lambda r: r['outcome'] == 'out'),
            ('touchdown', lambda s: s['ended'] == 'touchdown', lambda r: r['outcome'] == 'touchdown')):
        print('  %-22s %s                   %s' % (label, pct(sum(bool(nfl(s)) for s, _ in pairs), n),
                                                  pct(sum(bool(sim(r)) for _, r in pairs), n)))
    print('  yards after p25/50/75  %s      %s' % (quart([s['yards'] for s, _ in pairs]),
                                                  quart([r['yards'] for _, r in pairs])))
    print('\n  by how many defenders:      NFL tackle  yards p50  |  sim tackle  yards p50')
    import statistics as st
    for lo, hi, name in ((2, 3, '2'), (3, 4, '3'), (4, 99, '4+')):
        g = [(s, r) for s, r in pairs if lo <= len(s['defenders']) < hi]
        if g:
            print('  %-4s n %4d                %s     %5.1f    |     %s     %5.1f' % (
                name, len(g), pct(sum(s['tackled'] for s, _ in g), len(g)), st.median([s['yards'] for s, _ in g]),
                pct(sum(r['outcome'] == 'tackle' for _, r in g), len(g)), st.median([r['yards'] for _, r in g])))
    print()


def runCard(pairs, kind):
    import statistics as st
    n = len(pairs)
    if not n:
        return
    if kind == 'run_handoff':
        print('== RUN, FROM THE HANDOFF: %d NFL runs replayed, every player, generic blocking\n' % n)
        ny, sy = [s['yards'] for s, _ in pairs], [r['yards'] for _, r in pairs]
        print('                         NFL       sim')
        print('  yards per carry        %5.2f     %5.2f' % (st.mean(ny), st.mean(sy)))
        print('  yards p25/50/75     %s  %s' % (quart(ny), quart(sy)))
        print('  stuffed (<= 0)         %s      %s' % (pct(sum(s['stuffed'] for s, _ in pairs), n),
                                                       pct(sum(r['yards'] <= 0 for _, r in pairs), n)))
        print('  10+ yards              %s      %s' % (pct(sum(y >= 10 for y in ny), n), pct(sum(y >= 10 for y in sy), n)))
        nf = [s['firstContact'] for s, _ in pairs if s['firstContact']]
        sf = [r['firstContact'] for _, r in pairs if r['firstContact']]
        print('  first contact, s after the handoff p25/50/75  %s  %s' % (quart([a for a, b in nf]),
                                                                          quart([a for a, b in sf])))
        print('  first contact, yd past the line    p25/50/75  %s  %s' % (quart([b for a, b in nf]),
                                                                          quart([b for a, b in sf])))
        print('  yards after first contact p50      %5.1f            %5.1f' % (
            st.median([s['yards'] - s['firstContact'][1] for s, _ in pairs if s['firstContact']]),
            st.median([r['yards'] - r['firstContact'][1] for _, r in pairs if r['firstContact']])))
    else:
        print('== RUN, PAST THE LINE (2+ yd, a defender closing): %d NFL moments replayed\n' % n)
        print('                         NFL       sim')
        print('  that defender within 1 yd  %s     %s' % (pct(sum(s['contact'] for s, _ in pairs), n),
                                                         pct(sum(bool(r['reached']) for _, r in pairs), n)))
        print('  ended in a tackle          %s     %s' % (pct(sum(s['ended'] == 'tackle' for s, _ in pairs), n),
                                                         pct(sum(r['outcome'] == 'tackle' for _, r in pairs), n)))
        print('  yards after p25/50/75   %s %s' % (quart([s['after'] for s, _ in pairs]),
                                                  quart([r['after'] for _, r in pairs])))
    outs = {}
    for _, r in pairs:
        outs[r['outcome']] = outs.get(r['outcome'], 0) + 1
    print('  sim outcomes:', outs)
    print()


def summary(pairs, kinds):
    """Per kind: the sim's numbers, and the NFL's beside them."""
    import statistics as st
    out = {}
    for kind in kinds:
        g = [(s, r) for s, r in pairs if s.get('kind', 'headon') == kind]
        if not g:
            continue
        n = len(g)
        if kind == 'group':
            out[kind] = dict(n=n, reach=sum(r['reached'] for _, r in g) / n, tackled=sum(r['outcome'] == 'tackle' for _, r in g) / n,
                             yards=st.median(r['yards'] for _, r in g), nflReach=sum(s['reached'] for s, _ in g) / n,
                             nflTackled=sum(s['tackled'] for s, _ in g) / n, nflYards=st.median(s['yards'] for s, _ in g))
        elif kind.startswith('run'):
            continue
        else:
            sr = [r for _, r in g if r['reached']]
            nr = [s for s, _ in g if s['contact']]
            out[kind] = dict(n=n, reach=len(sr) / n,
                             madeReached=sum(bool(r.get('inOn') or r.get('pushedOut')) for r in sr) / max(1, len(sr)),
                             tackled=sum(r['outcome'] == 'tackle' for _, r in g) / n,
                             out=sum(r['outcome'] == 'out' for _, r in g) / n, yards=st.median(r['yards'] for _, r in g),
                             nflReach=len(nr) / n, nflMadeReached=sum(s['made'] for s in nr) / max(1, len(nr)),
                             nflTackled=sum(s.get('tackled', 0) for s, _ in g) / n,
                             nflYards=st.median(s.get('yards', 0.0) for s, _ in g))
    return out


def main(argv):
    values = {argv[i + 1] for i, a in enumerate(argv[:-1]) if a.startswith('--')}
    path = next((a for a in argv if not a.startswith('--') and a not in values), STATES)
    procs = int(argv[argv.index('--procs') + 1]) if '--procs' in argv else 3
    kinds = argv[argv.index('--kinds') + 1].split(',') if '--kinds' in argv else KINDS
    everyone = '--everyone' in argv
    if everyone:
        print('(lone-defender moments replayed WITH every defender on the field)\n')
    states = [json.loads(l) for l in open(path)]
    states = [s for s in states if s['drive'] >= DRIVE_MIN and s.get('kind', 'headon') in kinds]
    if 'group' in kinds and os.path.exists(GROUP_STATES):
        states += [json.loads(l) for l in open(GROUP_STATES)]
    if any(k.startswith('run') for k in kinds) and os.path.exists(RUN_STATES):
        states += [st for st in map(json.loads, open(RUN_STATES)) if st['kind'] in kinds]
    every = int(argv[argv.index('--every') + 1]) if '--every' in argv else 1
    if every > 1:
        states = [st for k in kinds for st in [x for x in states if x.get('kind', 'headon') == k][::every]]
        print('(every %dth moment: %d replays)\n' % (every, len(states)))
    sets = [x for x in argv[argv.index('--set') + 1].split(',') if x] if '--set' in argv else []
    if sets:
        print('(with %s)\n' % ', '.join(sets))
    pairs = []
    with Pool(procs) as pool:
        for i, pair in enumerate(pool.imap_unordered(_one, [(st, everyone, sets) for st in states], chunksize=4)):
            pairs.append(pair)
            if (i + 1) % 50 == 0:
                print('  ... %d of %d' % (i + 1, len(states)), file=sys.stderr, flush=True)
    if '--json' in argv:
        json.dump(summary(pairs, kinds), open(argv[argv.index('--json') + 1], 'w'), indent=1)
    for kind in kinds:
        g = [(s, r) for s, r in pairs if s.get('kind', 'headon') == kind]
        if kind == 'group':
            groupCard(g)
        elif kind.startswith('run'):
            runCard(g, kind)
        else:
            scorecard(g, TITLES.get(kind, kind))


if __name__ == '__main__':
    main(sys.argv[1:])
