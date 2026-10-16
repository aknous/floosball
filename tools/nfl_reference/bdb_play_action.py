"""Play-action and the play-action rollout against the blitz, NFL 2021 weeks 1-8 (Big Data Bowl 2023: plays.csv's
`pff_playAction` and `dropBackType`, pffScoutingData's roles: a blitz is five or more rushers).

Owner, 2026-10-16: *"we should also add some plays like play action that make the QB roll out of the pocket, make it
something coaches call when the defense is blitzing often"*. Reports how often each is called and how it does -- sacks,
completion, yards a dropback -- against four rushers and against five or more.
Usage: python tools/nfl_reference/bdb_play_action.py"""
import csv
import collections

BASE = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023/'


def main():
    rush = collections.Counter()
    with open(BASE + 'pffScoutingData.csv') as f:
        for r in csv.DictReader(f):
            if r['pff_role'] == 'Pass Rush':
                rush[(r['gameId'], r['playId'])] += 1
    rows = collections.defaultdict(lambda: collections.Counter())
    with open(BASE + 'plays.csv') as f:
        for r in csv.DictReader(f):
            key = (r['gameId'], r['playId'])
            if key not in rush or not r['passResult']:
                continue
            pa = r['pff_playAction'] == '1'
            db = r['dropBackType'] or ''
            roll = db.startswith('DESIGNED_ROLLOUT')
            kind = ('PA rollout' if pa and roll else 'PA pocket' if pa else 'rollout, no PA' if roll else 'dropback')
            blitz = 'blitz (5+)' if rush[key] >= 5 else 'four or fewer'
            res = r['passResult']
            try:
                yds = float(r['playResult'] or 0)
            except ValueError:
                yds = 0.0
            for k in ((kind, blitz), (kind, 'all'), ('all', blitz)):
                c = rows[k]
                c['n'] += 1
                c['sack'] += res == 'S'
                c['att'] += res in ('C', 'I', 'IN')
                c['comp'] += res == 'C'
                c['int'] += res == 'IN'
                c['scr'] += res == 'R'
                c['yds'] += yds
    tot = rows[('all', 'blitz (5+)')]['n'] + rows[('all', 'four or fewer')]['n']
    print('dropbacks %d; blitzed %.1f%%' % (tot, 100 * rows[('all', 'blitz (5+)')]['n'] / tot))
    for kind in ('dropback', 'PA pocket', 'PA rollout', 'rollout, no PA'):
        for b in ('all', 'four or fewer', 'blitz (5+)'):
            c = rows[(kind, b)]
            if not c['n']:
                continue
            print('%-15s %-14s n=%5d (%4.1f%% of all) | sack %4.1f%% | comp %4.1f%% | INT %3.1f%% | yds/dropback %4.2f' % (
                kind, b, c['n'], 100 * c['n'] / tot, 100 * c['sack'] / c['n'], 100 * c['comp'] / max(1, c['att']),
                100 * c['int'] / max(1, c['att']), c['yds'] / c['n']))


if __name__ == '__main__':
    main()
