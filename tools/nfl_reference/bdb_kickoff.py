"""NFL Big Data Bowl 2022: kickoffs, from the play and PFF scouting tables (no tracking), 2018-20.

Reference only -- licensed competition data, outside version control. How a kickoff ends (the special-teams result),
how it is kicked (PFF kick type, length, hang time, direction), how it is fielded (contact type), what a return is
worth, and the onside kick: how often, and who comes up with it. Usage: python tools/nfl_reference/bdb_kickoff.py"""
import csv, collections, os, statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
KTYPE = {'D': 'deep', 'F': 'flat', 'K': 'kneel-free (squib)', 'O': 'obvious onside', 'P': 'pooch', 'Q': 'squib',
         'S': 'surprise onside', 'B': 'deep, bounced', 'NA': 'n/a'}


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def q(v, ps=(0.1, 0.25, 0.5, 0.75, 0.9)):
    v = sorted(v)
    if not v:
        return '-'
    return '  '.join('p%d %.1f' % (int(p * 100), v[min(len(v) - 1, int(p * len(v)))]) for p in ps) + \
        '  mean %.2f  (n=%d)' % (st.mean(v), len(v))


def main():
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Kickoff'}
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    print('kickoffs: %d' % len(plays))
    res = collections.Counter(r['specialTeamsResult'] for r in plays.values())
    for k, n in res.most_common():
        print('  %-30s %5d  %5.1f%%' % (k, n, 100 * n / len(plays)))
    kt = collections.Counter(pff[k]['kickType'] for k in plays if k in pff)
    print('kick type (PFF):', {KTYPE.get(a, a): n for a, n in kt.most_common()})
    for t in ('D', 'Q', 'K', 'P', 'F', 'O', 'S', 'B'):
        ks = [k for k in plays if k in pff and pff[k]['kickType'] == t]
        if not ks:
            continue
        r = collections.Counter(plays[k]['specialTeamsResult'] for k in ks)
        print('\n%s (%d): %s' % (KTYPE.get(t, t), len(ks), dict(r.most_common())))
        print('  kick length     ' + q([num(plays[k]['kickLength']) for k in ks if num(plays[k]['kickLength']) is not None]))
        print('  hang time       ' + q([num(pff[k]['hangTime']) for k in ks if num(pff[k]['hangTime'])]))
        ct = collections.Counter(pff[k]['kickContactType'] for k in ks)
        print('  contact         ', dict(ct.most_common(8)))
        dirs = collections.Counter(pff[k]['kickDirectionActual'] for k in ks)
        print('  direction       ', dict(dirs.most_common()))
    deep = [k for k in plays if k in pff and pff[k]['kickType'] == 'D']
    # where a deep kick comes down: the kick length from the kicking team's 35 (yards past the receiving goal line < 0)
    land = [65.0 - num(plays[k]['kickLength']) for k in deep if num(plays[k]['kickLength']) is not None]
    print('\ndeep kicks: landing, yards from the receiving goal line (negative = in the end zone)\n  ' + q(land))
    for lo, hi in ((-20, -5), (-5, 0), (0, 5), (5, 10), (10, 30)):
        ks = [k for k in deep if num(plays[k]['kickLength']) is not None and lo <= 65.0 - num(plays[k]['kickLength']) < hi]
        if ks:
            r = collections.Counter(plays[k]['specialTeamsResult'] for k in ks)
            ret = sum(n for a, n in r.items() if a == 'Return')
            print('  landing %3d..%3d: n=%4d  returned %4.1f%%  %s' % (lo, hi, len(ks), 100 * ret / len(ks),
                                                                  dict(r.most_common(4))))
    rets = [k for k in plays if plays[k]['specialTeamsResult'] == 'Return' and num(plays[k]['kickReturnYardage']) is not None]
    ry = [num(plays[k]['kickReturnYardage']) for k in rets]
    print('\nreturn yards     ' + q(ry))
    print('  20+ %.1f%%  30+ %.1f%%  40+ %.1f%%  TD %.2f%%' % tuple(
        100 * sum(1 for y in ry if y >= t) / len(ry) for t in (20, 30, 40, 100)))
    # where the return ends: kickLength from the 35 then the return
    start = [65.0 - num(plays[k]['kickLength']) + num(plays[k]['kickReturnYardage']) for k in rets
             if num(plays[k]['kickLength']) is not None]
    print('returned to (own yard line)  ' + q(start))
    form = collections.Counter(pff[k]['kickoffReturnFormation'] for k in plays if k in pff)
    print('return formation (PFF):', dict(form.most_common(8)))
    # onside: the kick type says it, the result says who got it
    ons = [k for k in plays if k in pff and pff[k]['kickType'] in ('O', 'S')]
    if ons:
        r = collections.Counter(plays[k]['specialTeamsResult'] for k in ons)
        print('\nonside kicks: %d  %s' % (len(ons), dict(r.most_common())))
        for t in ('O', 'S'):
            ks = [k for k in ons if pff[k]['kickType'] == t]
            rec = sum(1 for k in ks if plays[k]['specialTeamsResult'] == 'Kickoff Team Recovery')
            if ks:
                print('  %s: %d, kicking team recovers %d (%.0f%%)' % (KTYPE[t], len(ks), rec, 100 * rec / len(ks)))
        print('  length          ' + q([num(plays[k]['kickLength']) for k in ons if num(plays[k]['kickLength']) is not None]))
        print('  contact         ', dict(collections.Counter(pff[k]['kickContactType'] for k in ons).most_common()))


if __name__ == '__main__':
    main()
