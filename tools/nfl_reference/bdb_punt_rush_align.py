"""NFL Big Data Bowl 2022: where a punt rush lines up, by how many rush.

Reference only -- licensed competition data, outside version control. At `ball_snap`, each PFF-listed punt rusher's
depth off the ball and width from it, with width signed so the side holding MORE rushers is positive (the overload
side). Per rush size: how the rushers split between the two sides, and their widths sorted from the overload edge in.
Usage: python tools/nfl_reference/bdb_punt_rush_align.py [2018|2019|2020]"""
import csv, collections, os, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'


def rushers(cell):
    out = set()
    for x in (cell or '').split(';'):
        x = x.strip()
        if x and x != 'NA':
            team, _sp, num = x.partition(' ')
            out.add((team, num))
    return out


def main(season='2018'):
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Punt'}
    snap = collections.defaultdict(list)
    with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
        for r in csv.DictReader(fh):
            if r['event'] == 'ball_snap' and (r['gameId'], r['playId']) in plays:
                snap[(r['gameId'], r['playId'])].append(r)
    splits = collections.defaultdict(collections.Counter)
    widths = collections.defaultdict(lambda: collections.defaultdict(list))
    depths = collections.defaultdict(list)
    for k, rows in snap.items():
        rs = rushers(pff.get(k, {}).get('puntRushers'))
        ball = next((r for r in rows if r['team'] == 'football'), None)
        if not rs or ball is None:
            continue
        sign = 1.0 if rows[0]['playDirection'] == 'right' else -1.0
        bx, by = float(ball['x']), float(ball['y'])
        poss = plays[k]['possessionTeam']
        men = []
        for r in rows:
            if r['team'] == 'football':
                continue
            # tracking says home/away; PFF names the club: a rusher is a non-possession man whose number is listed
            if any(num == r['jerseyNumber'] and team != poss for team, num in rs):
                men.append(((float(r['x']) - bx) * sign, (float(r['y']) - by) * sign))
        n = len(men)
        if n == 0:
            continue
        left, right = sum(y < 0 for _d, y in men), sum(y > 0 for _d, y in men)
        flip = -1.0 if left > right else 1.0
        ys = sorted((y * flip for _d, y in men), reverse=True)
        bucket = '6+' if n >= 6 else str(n)
        splits[bucket][(max(left, right), min(left, right))] += 1
        for i, y in enumerate(ys):
            widths[bucket][i].append(y)
        depths[bucket].extend(d for d, _y in men)
    for b in sorted(splits, key=lambda s: (len(s), s)):
        total = sum(splits[b].values())
        print('%s rushers (%d punts): split %s   depth p50 %.1f' % (
            b, total, ', '.join('%d-%d %d%%' % (a, c, 100 * m // total) for (a, c), m in splits[b].most_common(4)),
            st.median(depths[b])))
        print('    width from the overload edge in: ' + '  '.join(
            '%.1f' % st.median(widths[b][i]) for i in sorted(widths[b]) if len(widths[b][i]) >= total // 3))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '2018')
