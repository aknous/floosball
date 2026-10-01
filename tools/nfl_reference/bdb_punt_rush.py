"""NFL Big Data Bowl 2022: rushing the punter.

Reference only -- licensed competition data, outside version control. From the play and PFF tables: how many men rush a
punt and how that depends on field position, how often each rush blocks it, and what a rush does to the punter's
operation time and the kick. Usage: python tools/nfl_reference/bdb_punt_rush.py"""
import csv, collections, os, statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'


def n(cell):
    return len([x for x in (cell or '').split(';') if x.strip() and x.strip() != 'NA'])


def f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def main():
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    rows = []
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if r['specialTeamsPlayType'] != 'Punt':
            continue
        k = (r['gameId'], r['playId'])
        sc = pff.get(k)
        if not sc:
            continue
        # yards from the kicking team's own goal line to the line of scrimmage
        side, num = r['yardlineSide'], f(r['yardlineNumber'])
        if num is None:
            continue
        own = num if side == r['possessionTeam'] else 100.0 - num
        rows.append({'rushers': n(sc['puntRushers']), 'blocked': r['specialTeamsResult'] == 'Blocked Punt',
                     'own': own, 'op': f(sc['operationTime']), 'hang': f(sc['hangTime']),
                     'length': f(r['kickLength']), 'snap': sc['snapDetail']})
    print('punts: %d, blocked %d' % (len(rows), sum(r['blocked'] for r in rows)))
    by = collections.defaultdict(list)
    for r in rows:
        by[min(r['rushers'], 6)].append(r)
    print('rushers  share   blocked  blocked%%  op p50  length p50')
    for k in sorted(by):
        v = by[k]
        ops = [r['op'] for r in v if r['op']]
        ln = [r['length'] for r in v if r['length']]
        print('  %s%-4s %5.1f%%  %5d    %5.2f%%   %4s    %4s' % (k, '+' if k == 6 else '', 100 * len(v) / len(rows),
              sum(r['blocked'] for r in v), 100 * sum(r['blocked'] for r in v) / len(v),
              '%.2f' % st.median(ops) if ops else '-', '%.0f' % st.median(ln) if ln else '-'))
    print('rushers by field position (kicking team at its own ...):')
    for lo, hi in ((0, 20), (20, 35), (35, 50), (50, 100)):
        v = [r for r in rows if lo <= r['own'] < hi]
        if not v:
            continue
        c = collections.Counter(min(r['rushers'], 6) for r in v)
        print('  own %2d-%2d (n=%4d): mean %.2f  none %4.1f%%  1-2 %4.1f%%  3-5 %4.1f%%  6+ %4.1f%%  blocked %.2f%%' % (
            lo, hi, len(v), st.mean(r['rushers'] for r in v), 100 * c[0] / len(v),
            100 * (c[1] + c[2]) / len(v), 100 * (c[3] + c[4] + c[5]) / len(v), 100 * c[6] / len(v),
            100 * sum(r['blocked'] for r in v) / len(v)))
    bad = collections.Counter(r['snap'] for r in rows if r['blocked'])
    print('snap on blocked punts:', dict(bad), ' all punts:', dict(collections.Counter(r['snap'] for r in rows).most_common(4)))


if __name__ == '__main__':
    main()
