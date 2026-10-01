"""NFL Big Data Bowl 2022: punts, from the play and PFF scouting tables (no tracking).

Reference only -- licensed competition data, outside version control. How a punt is operated (snap and operation
time), how it is kicked (distance, hang time, direction), how it is fielded (PFF's kick contact type), how it ends
(the special-teams result) and what a return is worth. Usage: python tools/nfl_reference/bdb_punt.py"""
import csv, collections, os, statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
# PFF kick contact types
CONTACT = {'CC': 'clean catch', 'BB': 'bounced backward', 'BF': 'bounced forward', 'BOG': 'bobbled on the ground',
           'BC': 'bobbled catch', 'CFFG': 'caught after a fumble on the ground', 'DEZ': 'directly into the end zone',
           'ICC': 'caught in the end zone', 'KTB': 'kicked toward the bounce', 'KTC': 'kick team catch',
           'KTF': 'kick team knocked forward', 'MBC': 'muffed by a blocker, caught', 'MBDR': 'muffed by a blocker, recovered',
           'OOB': 'out of bounds'}


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def q(v, ps=(0.1, 0.25, 0.5, 0.75, 0.9)):
    v = sorted(v)
    return '  '.join('p%d %.2f' % (int(p * 100), v[min(len(v) - 1, int(p * len(v)))]) for p in ps) + '  mean %.2f' % st.mean(v)


def main():
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Punt'}
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    print('punts: %d' % len(plays))
    res = collections.Counter(r['specialTeamsResult'] for r in plays.values())
    for k, n in res.most_common():
        print('  %-28s %5d  %5.1f%%' % (k, n, 100 * n / len(plays)))
    ok = [k for k, r in plays.items() if r['specialTeamsResult'] not in ('Non-Special Teams Result', 'Blocked Punt')]
    snap = [num(pff[k]['snapTime']) for k in ok if k in pff and num(pff[k]['snapTime'])]
    oper = [num(pff[k]['operationTime']) for k in ok if k in pff and num(pff[k]['operationTime'])]
    hang = [num(pff[k]['hangTime']) for k in ok if k in pff and num(pff[k]['hangTime'])]
    dist = [num(plays[k]['kickLength']) for k in ok if num(plays[k]['kickLength'])]
    print('snap seconds        ' + q(snap))
    print('operation seconds   ' + q(oper))
    print('hang time           ' + q(hang))
    print('kick length (gross) ' + q(dist))
    # distance against hang: does a longer punt hang longer
    pairs = [(num(plays[k]['kickLength']), num(pff[k]['hangTime'])) for k in ok
             if k in pff and num(plays[k]['kickLength']) and num(pff[k]['hangTime'])]
    for lo, hi in ((0, 40), (40, 45), (45, 50), (50, 55), (55, 90)):
        h = [b for a, b in pairs if lo <= a < hi]
        if h:
            print('  length %2d-%2d: hang p50 %.2f  (n=%d)' % (lo, hi, st.median(h), len(h)))
    kt = collections.Counter(pff[k]['kickType'] for k in ok if k in pff)
    print('kick type (PFF):', dict(kt.most_common()))
    dirs = collections.Counter((pff[k]['kickDirectionIntended'], pff[k]['kickDirectionActual']) for k in ok if k in pff)
    hit = sum(n for (a, b), n in dirs.items() if a == b and a != 'NA')
    tot = sum(n for (a, b), n in dirs.items() if a != 'NA')
    print('direction: intended L/C/R %s, landed where intended %.0f%%' % (
        dict(collections.Counter(pff[k]['kickDirectionIntended'] for k in ok if k in pff)), 100 * hit / max(1, tot)))
    ct = collections.Counter(pff[k]['kickContactType'] for k in ok if k in pff)
    print('how it was fielded (PFF):')
    for k, n in ct.most_common():
        print('  %-5s %-36s %5d  %5.1f%%' % (k, CONTACT.get(k, ''), n, 100 * n / sum(ct.values())))
    ret = [num(plays[k]['kickReturnYardage']) for k in ok if plays[k]['specialTeamsResult'] == 'Return'
           and num(plays[k]['kickReturnYardage']) is not None]
    print('return yards        ' + q(ret))
    print('  returns of 20+: %.1f%%, touchdowns %d' % (100 * sum(y >= 20 for y in ret) / len(ret),
                                                     sum('TOUCHDOWN' in plays[k]['playDescription'].upper() for k in ok
                                                         if plays[k]['specialTeamsResult'] == 'Return')))
    net = [num(plays[k]['playResult']) for k in ok if num(plays[k]['playResult']) is not None]
    print('net (play result)   ' + q(net))
    g = collections.Counter(len([x for x in (pff[k]['gunners'] or '').split(';') if x.strip() and x != 'NA'])
                            for k in ok if k in pff)
    v = collections.Counter(len([x for x in (pff[k]['vises'] or '').split(';') if x.strip() and x != 'NA'])
                            for k in ok if k in pff)
    r = collections.Counter(len([x for x in (pff[k]['puntRushers'] or '').split(';') if x.strip() and x != 'NA'])
                            for k in ok if k in pff)
    print('gunners per punt', dict(sorted(g.items())), ' vises', dict(sorted(v.items())), ' rushers', dict(sorted(r.items())))
    # where it was punted from and what happened: inside the 20, touchbacks, by field position
    for lo, hi in ((0, 40), (40, 50), (50, 60), (60, 100)):
        sub = [k for k in ok if lo <= 100 - num(plays[k]['absoluteYardlineNumber'] or 0) < hi or False]
    print('blocked punts: %d (%.2f%%)' % (res['Blocked Punt'], 100 * res['Blocked Punt'] / len(plays)))


if __name__ == '__main__':
    main()
