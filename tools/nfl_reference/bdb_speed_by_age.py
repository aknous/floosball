"""Top speed and burst by age -- NFL tracking, the same man season to season.
Owner, 2026-10-18: base attributes step 4, *"measure age curves against the NFL (top speed by age)"*.

A player-season's top speed is the mean of his three fastest games (each game's fastest frame, frames above 11.5 yd/s
dropped as tracking spikes); his burst the same over acceleration (frames above 11 yd/s2 dropped). Three games at least.
Sources, all keyed by the same nflId:
  2018, 2019, 2020 special teams (BDB 2022) -- every man on the field, coverage and returns: the same context each year,
                                               so it is the one used season over season;
  2018 passing plays (BDB 2021, full plays) and 2021 passing plays (BDB 2023, weeks 1-8) -- a second, three-year look.
Age is on September 1 of the season. Two tables: the cross-section (mean by age, by position group), and the change in
the same man from one season to the next by his age, which cancels his talent and the survivor bias of the cross-section.
Usage: python tools/nfl_reference/bdb_speed_by_age.py  (writes data/datasets/derived/speed_by_age.json)"""
import os
import json
import statistics as st
from collections import defaultdict

D = '/Users/andrew/Projects/floosball/data/datasets'
OUT = os.path.join(D, 'derived', 'speed_by_age.json')
SPIKE_S, SPIKE_A = 11.5, 11.0
GROUP = {'WR': 'WR', 'CB': 'DB', 'SS': 'DB', 'FS': 'DB', 'S': 'DB', 'DB': 'DB', 'RB': 'RB', 'HB': 'RB', 'FB': 'RB',
         'TE': 'TE', 'QB': 'QB', 'ILB': 'LB', 'MLB': 'LB', 'OLB': 'LB', 'LB': 'LB', 'DE': 'DL', 'DT': 'DL', 'NT': 'DL',
         'T': 'OL', 'G': 'OL', 'C': 'OL', 'OT': 'OL', 'OG': 'OL', 'K': 'K', 'P': 'K', 'LS': 'OL'}


def gameMaxima(path, season, sink):
    """Each (nflId, gameId)'s fastest frame and biggest acceleration, into sink[(nflId, season, src)]."""
    import pandas as pd
    cols = None
    for chunk in pd.read_csv(path, usecols=lambda c: c in ('nflId', 'gameId', 's', 'a', 'nfl_id', 'game_id'),
                             chunksize=4_000_000):
        chunk = chunk.rename(columns={'nfl_id': 'nflId', 'game_id': 'gameId'})
        chunk = chunk[chunk['nflId'].notna()]
        s = chunk[chunk['s'] <= SPIKE_S].groupby(['nflId', 'gameId'])['s'].max()
        a = chunk[chunk['a'] <= SPIKE_A].groupby(['nflId', 'gameId'])['a'].max()
        for (pid, gid), v in s.items():
            d = sink[(int(pid), int(gid))]
            d['s'] = max(d.get('s', 0.0), float(v))
            d['season'] = season
        for (pid, gid), v in a.items():
            d = sink[(int(pid), int(gid))]
            d['a'] = max(d.get('a', 0.0), float(v))
    print('  read', os.path.basename(path), flush=True)


def players():
    import pandas as pd
    out = {}
    for sub, posCol in (('nfl-big-data-bowl-2021', 'position'), ('nfl-big-data-bowl-2022', 'Position'),
                        ('nfl-big-data-bowl-2023', 'officialPosition')):
        t = pd.read_csv(os.path.join(D, sub, 'players.csv'))
        for r in t.itertuples():
            pid = int(getattr(r, 'nflId'))
            born = isoDate(str(getattr(r, 'birthDate') or ''))
            pos = str(getattr(r, posCol) or '')
            d = out.setdefault(pid, {'born': None, 'pos': pos})
            d['born'] = d['born'] or born
    import glob
    for path in sorted(glob.glob(os.path.join(D, '114239_nfl_competition_files_published_analytics_final', 'train',
                                              'input_2023_w0[1-8].csv'))):
        t = pd.read_csv(path, usecols=['nfl_id', 'player_birth_date', 'player_position']).drop_duplicates('nfl_id')
        for r in t.itertuples():
            d = out.setdefault(int(r.nfl_id), {'born': None, 'pos': str(r.player_position)})
            d['born'] = d['born'] or isoDate(str(r.player_birth_date))
    return out


def isoDate(text):
    """'1990-09-10' or '03/02/1978' as 'YYYY-MM-DD'; None otherwise."""
    text = text.strip()
    if len(text) >= 10 and text[4] == '-':
        return text[:10]
    parts = text.split('/')
    if len(parts) == 3 and len(parts[2]) == 4:
        return '%s-%02d-%02d' % (parts[2], int(parts[0]), int(parts[1]))
    return None


def ageOn(born, season):
    y, m, d = (int(x) for x in born.split('-'))
    return season - y - ((m, d) > (9, 1))


def topOf(vals):
    vals = sorted(vals, reverse=True)
    return st.mean(vals[:3]) if len(vals) >= 3 else None


def build():
    sources = [('st', 2018, os.path.join(D, 'nfl-big-data-bowl-2022', 'tracking2018.csv')),
               ('st', 2019, os.path.join(D, 'nfl-big-data-bowl-2022', 'tracking2019.csv')),
               ('st', 2020, os.path.join(D, 'nfl-big-data-bowl-2022', 'tracking2020.csv'))]
    sources += [('pass', 2018, os.path.join(D, 'nfl-big-data-bowl-2021', 'week%d.csv' % w)) for w in range(1, 18)]
    # Snap to throw only, both: 2021 (BDB 2023) and 2023 (BDB 2026), weeks 1-8 each so the best-three-games statistic sees
    # the same number of games.
    sources += [('pre', 2021, os.path.join(D, 'nfl-big-data-bowl-2023', 'week%d.csv' % w)) for w in range(1, 9)]
    sources += [('pre', 2023, os.path.join(D, '114239_nfl_competition_files_published_analytics_final', 'train',
                                           'input_2023_w%02d.csv' % w)) for w in range(1, 9)]
    rows = {}
    old = json.load(open(OUT)) if os.path.exists(OUT) else []
    for r in old:
        if r['src'] == 'st' or (r['src'] == 'pass' and r['season'] == 2018):
            rows['%s|%d|%d' % (r['src'], r['id'], r['season'])] = r
    for src in ('st', 'pass', 'pre'):
        if any(r['src'] == src for r in rows.values()):
            continue
        sink = defaultdict(dict)
        for s, season, path in sources:
            if s == src and os.path.exists(path):
                gameMaxima(path, season, sink)
        per = defaultdict(lambda: {'s': [], 'a': []})
        for (pid, gid), d in sink.items():
            k = (pid, d['season'])
            if 's' in d:
                per[k]['s'].append(d['s'])
            if 'a' in d:
                per[k]['a'].append(d['a'])
        for (pid, season), d in per.items():
            top, burst = topOf(d['s']), topOf(d['a'])
            if top is not None:
                rows['%s|%d|%d' % (src, pid, season)] = {'src': src, 'id': pid, 'season': season, 'top': top,
                                                         'burst': burst, 'games': len(d['s'])}
    meta = players()
    for r in rows.values():
        m = meta.get(r['id'], {})
        r['group'] = GROUP.get(m.get('pos', ''), 'other')
        r['age'] = ageOn(m['born'], r['season']) if m.get('born') else None
    json.dump(list(rows.values()), open(OUT, 'w'))
    return list(rows.values())


def report(rows):
    rows = [r for r in rows if r['age'] is not None and 21 <= r['age'] <= 36]
    groups = ('WR', 'DB', 'RB', 'TE', 'LB', 'QB', 'DL')
    for src in ('st', 'pass', 'pre'):
        print('\nCROSS-SECTION (%s): mean top speed yd/s by age  [n]' % src)
        print('  age  ' + ''.join('%11s' % g for g in groups))
        for age in range(21, 37):
            cells = []
            for g in groups:
                v = [r['top'] for r in rows if r['src'] == src and r['group'] == g and r['age'] == age]
                cells.append('%6.2f [%3d]' % (st.mean(v), len(v)) if len(v) >= 8 else '%11s' % '-')
            print('  %3d  ' % age + ''.join(cells))
    # The same man, one season to the next (special teams 2018-19-20), and the three-year passing look per season.
    by = defaultdict(dict)
    for r in rows:
        by[(r['src'], r['id'])][r['season']] = r
    skill = {'WR', 'DB', 'RB', 'TE', 'LB'}
    pairs = defaultdict(list)            # the tracking's own drift from one season to the next, every age together
    for (src, pid), seasons in by.items():
        for y, r in seasons.items():
            if src == 'st' and r['group'] in skill and y + 1 in seasons:
                pairs[y].append(seasons[y + 1]['top'] - r['top'])
    drift = {y: st.mean(v) for y, v in pairs.items()}
    print('\nspecial teams, mean change per season over every age (the tracking drift):',
          ', '.join('%d-%d %+.3f' % (y, y + 1, d) for y, d in sorted(drift.items())))
    for key, label in (('top', 'top speed yd/s'),):
        print('\nTHE SAME MAN, %s per season less the season pair\'s drift (special teams), and 2021 -> 2023 snap to '
              'throw per season (raw)' % label)
        print('  age   st n  st mean  st median    pre n  pre mean  pre median')
        ages = defaultdict(lambda: {'st': [], 'pre': []})
        for (src, pid), seasons in by.items():
            for y, r in seasons.items():
                if r['group'] not in skill:
                    continue
                if src == 'st' and y + 1 in seasons:
                    ages[r['age']]['st'].append(seasons[y + 1][key] - r[key] - drift[y])
                if src == 'pre' and y == 2021 and 2023 in seasons:
                    ages[r['age']]['pre'].append((seasons[2023][key] - r[key]) / 2.0)
        for age in range(21, 36):
            a = ages[age]
            f = lambda v, fn: '%+7.3f' % fn(v) if len(v) >= 10 else '%7s' % '-'
            if len(a['st']) >= 10 or len(a['pre']) >= 10:
                print('  %3d  %5d  %s  %s     %5d  %s  %s' % (age, len(a['st']), f(a['st'], st.mean), f(a['st'], st.median),
                                                          len(a['pre']), f(a['pre'], st.mean), f(a['pre'], st.median)))
    for key, label in (('top', 'top speed yd/s'), ('burst', 'burst yd/s2')):
        print('\nTHE SAME MAN, change in %s per season, by his age at the first season' % label)
        print('  age   st n   st mean   st sd     pass n  pass mean/yr')
        ages = defaultdict(lambda: {'st': [], 'pass': []})
        for (src, pid), seasons in by.items():
            for y, r in seasons.items():
                if r['group'] not in skill or r[key] is None:
                    continue
                if src == 'st' and y + 1 in seasons and seasons[y + 1][key] is not None:
                    ages[r['age']]['st'].append(seasons[y + 1][key] - r[key])
                if src == 'pass' and y == 2018 and 2021 in seasons and seasons[2021][key] is not None:
                    ages[r['age']]['pass'].append((seasons[2021][key] - r[key]) / 3.0)
        cum = 0.0
        for age in range(21, 36):
            a = ages[age]
            if len(a['st']) < 10 and len(a['pass']) < 10:
                continue
            m = st.mean(a['st']) if len(a['st']) >= 10 else float('nan')
            sd = st.pstdev(a['st']) if len(a['st']) >= 10 else float('nan')
            pm = st.mean(a['pass']) if len(a['pass']) >= 10 else float('nan')
            print('  %3d  %5d   %+7.3f   %6.3f    %5d   %+7.3f' % (age, len(a['st']), m, sd, len(a['pass']), pm))


if __name__ == '__main__':
    rows = build()
    report(rows)
