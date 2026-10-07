"""Interceptions on pressured throws against clean ones -- Big Data Bowl 2023 (licensed, local reference only).

A dropback is PRESSURED when PFF charted a hit, hurry or sack on any rusher (`pffScoutingData.csv`). Throws are passes that
were thrown (`passResult` C / I / IN); a scramble dropback is counted apart, since the throw came on the run.
Usage: python tools/nfl_reference/bdb_pressure_int.py"""
import collections, csv, os

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'


def main():
    pressed = collections.defaultdict(bool)
    for r in csv.DictReader(open(os.path.join(D, 'pffScoutingData.csv'))):
        if r['pff_role'] == 'Pass Rush' and '1' in (r['pff_hit'], r['pff_hurry'], r['pff_sack']):
            pressed[(r['gameId'], r['playId'])] = True
    rows = collections.Counter()
    for p in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        k = (p['gameId'], p['playId'])
        res = p['passResult']
        kind = 'scramble' if p['dropBackType'].startswith('SCRAMBLE') else ('pressured' if pressed[k] else 'clean')
        rows[(kind, 'dropback')] += 1
        if res in ('C', 'I', 'IN'):
            rows[(kind, 'throw')] += 1
            rows[(kind, res)] += 1
        elif res == 'S':
            rows[(kind, 'sack')] += 1
    tt = sum(rows[(k, 'throw')] for k in ('clean', 'pressured', 'scramble'))
    print('== NFL 2021 weeks 1-8: %d throws, INT %.1f%%' % (tt, 100 * sum(rows[(k, 'IN')] for k in ('clean', 'pressured', 'scramble')) / tt))
    for k in ('clean', 'pressured', 'scramble'):
        t = max(1, rows[(k, 'throw')])
        print('  %-10s %5d throws (%4.1f%%) | INT %4.1f%% | complete %4.1f%% | sacked on %4.1f%% of these dropbacks' % (
            k, rows[(k, 'throw')], 100 * rows[(k, 'throw')] / tt, 100 * rows[(k, 'IN')] / t, 100 * rows[(k, 'C')] / t,
            100 * rows[(k, 'sack')] / max(1, rows[(k, 'dropback')])))


if __name__ == '__main__':
    main()
