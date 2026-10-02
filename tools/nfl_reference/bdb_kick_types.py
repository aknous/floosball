"""NFL Big Data Bowl 2022: kickoffs by PFF kick type, and the free kicks after a safety. 2018-20.

Reference only -- licensed competition data, outside version control. For each `kickType`: how many, where the kick was
caught or came to rest (yards from the kicking team's line), the return, and the touchback share. Free kicks after a
safety are the kickoffs whose line is the kicking team's own 20 rather than its 35. Usage:
python tools/nfl_reference/bdb_kick_types.py"""
import collections, csv, os, statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def main():
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    rows = collections.defaultdict(list)
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if r['specialTeamsPlayType'] != 'Kickoff':
            continue
        p = pff.get((r['gameId'], r['playId']), {})
        own = r['yardlineSide'] == r['possessionTeam']
        line = _f(r['yardlineNumber'])
        spot = line if own else (100 - line if line is not None else None)
        kind = 'free kick (own %s)' % int(spot) if spot is not None and spot < 30 else 'kickoff'
        rows[(kind, p.get('kickType') or '?')].append((
            _f(r['kickLength']), _f(r['kickReturnYardage']), r['specialTeamsResult'], p.get('kickDirectionActual'),
            r['playDescription'][:110]))
    for (kind, kt), xs in sorted(rows.items(), key=lambda kv: (kv[0][0], -len(kv[1]))):
        lens = [x[0] for x in xs if x[0] is not None]
        rets = [x[1] for x in xs if x[1] is not None]
        res = collections.Counter(x[2] for x in xs)
        print('%-20s %-3s %5d  length p50 %5s  return p50 %5s  %s' % (
            kind, kt, len(xs), '%.0f' % st.median(lens) if lens else '-', '%.0f' % st.median(rets) if rets else '-',
            ', '.join('%s %d' % kv for kv in res.most_common(4))))
    print()
    for (kind, kt), xs in rows.items():
        if kind != 'kickoff':
            for x in xs[:4]:
                print(kind, kt, x[4])


if __name__ == '__main__':
    main()
