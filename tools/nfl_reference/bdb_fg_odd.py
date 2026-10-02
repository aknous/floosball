"""NFL Big Data Bowl 2022: the field goal snaps that were not a kick at the posts -- fakes, and misses returned. 2018-20.

Reference only -- licensed competition data, outside version control. Every field goal play's result; then the fakes
(`Non-Special Teams Result`) and any miss with a return, with their descriptions, distance and down/distance.
Usage: python tools/nfl_reference/bdb_fg_odd.py"""
import collections, csv, os

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'


def main():
    res = collections.Counter()
    odd = []
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if r['specialTeamsPlayType'] not in ('Field Goal', 'Extra Point'):
            continue
        res[(r['specialTeamsPlayType'], r['specialTeamsResult'])] += 1
        d = r['playDescription']
        if r['specialTeamsResult'] in ('Non-Special Teams Result', 'Return', 'Downed', 'Out of Bounds') \
                or (r['kickReturnYardage'] not in ('', 'NA') and r['specialTeamsResult'] != 'Blocked Kick Attempt'):
            odd.append((r['specialTeamsPlayType'], r['specialTeamsResult'], r['down'], r['yardsToGo'],
                        r['kickLength'], r['kickReturnYardage'], d[:150]))
    for k, n in sorted(res.items()):
        print('%-12s %-28s %5d' % (k[0], k[1], n))
    print()
    for o in odd:
        print(o)


if __name__ == '__main__':
    main()
