"""NFL Big Data Bowl 2022: how often a fielded kick is muffed, punts against kickoffs, by hang time. 2018-20.

Reference only -- licensed competition data, outside version control. A kick counts as FIELDED when the returner tried
to catch it: returned, fair-caught or muffed (the play description says MUFFS for every muff, whoever recovered).
Deep kickoffs only (PFF `kickType` D); punts of every kind. Usage: python tools/nfl_reference/bdb_muffs.py"""
import collections, csv, os

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'


def main():
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    tally = collections.defaultdict(lambda: [0, 0])
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        kind = r['specialTeamsPlayType']
        if kind not in ('Punt', 'Kickoff'):
            continue
        p = pff.get((r['gameId'], r['playId']), {})
        if kind == 'Kickoff' and p.get('kickType') != 'D':
            continue
        desc = r['playDescription'].upper()
        muff = 'MUFF' in desc
        fielded = muff or r['specialTeamsResult'] in ('Return', 'Fair Catch')
        if not fielded:
            continue
        try:
            hang = float(p.get('hangTime') or 'nan')
        except ValueError:
            hang = float('nan')
        band = 'hang ?' if hang != hang else 'hang <4.0' if hang < 4.0 else 'hang 4.0-4.5' if hang < 4.5 else 'hang 4.5+'
        for key in ((kind, 'all'), (kind, band), (kind, 'fair catch' if r['specialTeamsResult'] == 'Fair Catch' else
                                                  'not fair')):
            tally[key][0] += 1
            tally[key][1] += muff
    for (kind, band), (n, m) in sorted(tally.items()):
        print('%-8s %-14s fielded %5d  muffed %4d  %.2f%%' % (kind, band, n, m, 100.0 * m / max(1, n)))


if __name__ == '__main__':
    main()
