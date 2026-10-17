"""Completion by air yards on rollouts and pocket dropbacks -- NFL 2021 weeks 1-8: the rollout and play-action tags from
Big Data Bowl 2023 (licensed, local reference only), joined on game and play to nflverse play-by-play for the air yards
(the 2023 tracking ends at the throw). Owner, 2026-10-17: the bootleg's completion (ours 62% against the NFL's 71).
Usage: python tools/nfl_reference/bdb_rollout_depth.py"""
import csv
import gzip
import os
import collections

D = '/Users/andrew/Projects/floosball/data/datasets'
BANDS = ((-99, 0), (0, 5), (5, 10), (10, 15), (15, 20), (20, 99))


def band(a):
    return next(b for b in BANDS if b[0] <= a < b[1])


def main():
    kind = {}
    for r in csv.DictReader(open(os.path.join(D, 'nfl-big-data-bowl-2023', 'plays.csv'))):
        db = r['dropBackType'] or ''
        k = ('PA rollout' if db.startswith('DESIGNED_ROLLOUT') and r['pff_playAction'] == '1' else
             'rollout' if db.startswith('DESIGNED_ROLLOUT') else
             'PA pocket' if db == 'TRADITIONAL' and r['pff_playAction'] == '1' else
             'traditional' if db == 'TRADITIONAL' else None)
        if k and r['passResult'] in ('C', 'I', 'IN'):
            kind[(r['gameId'], r['playId'])] = (k, r['passResult'])
    out = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    loc = collections.defaultdict(collections.Counter)
    for r in csv.DictReader(gzip.open(os.path.join(D, 'pbp', 'play_by_play_2021.csv.gz'), 'rt')):
        k = (r['old_game_id'], r['play_id'].split('.')[0])
        if k not in kind or r['air_yards'] in ('', 'NA'):
            continue
        name, res = kind[k]
        out[name][band(float(r['air_yards']))][res] += 1
        loc[name][r['pass_location']] += 1
    for name in ('PA rollout', 'rollout', 'PA pocket', 'traditional'):
        g = out.get(name)
        if not g:
            continue
        n = sum(sum(c.values()) for c in g.values())
        tot = collections.Counter()
        for c in g.values():
            tot.update(c)
        print('%s (n %d) complete %.1f%% picked %.1f%% | thrown %s' % (name, n, 100 * tot['C'] / n, 100 * tot['IN'] / n,
              {k: '%.0f%%' % (100 * v / n) for k, v in loc[name].most_common()}))
        for b in BANDS:
            c = g.get(b, collections.Counter())
            m = sum(c.values())
            if m:
                print('   %3s..%-3s yd  %4.1f%% of throws | complete %5.1f%% | picked %4.1f%%'
                      % (b[0] if b[0] > -99 else '', b[1] if b[1] < 99 else '', 100 * m / n, 100 * c['C'] / m, 100 * c['IN'] / m))


if __name__ == '__main__':
    main()
