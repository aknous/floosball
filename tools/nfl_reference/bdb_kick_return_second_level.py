"""Past the first wave of a kickoff return: who is still in front of the returner -- NFL Big Data Bowl 2022 (2018 season;
licensed, local reference only). Owner, 2026-10-19 (light games): *"look at the kickoff return touchdowns"*. The sim's
returns are the NFL's in the middle (median ~18-22) but break free far more often: 50+ yards 5-6% of returns against 2.2%,
scoring 4.6% against 0.6%.

For each kickoff returned ('Return'): the returner (nearest the ball at `kick_received`), and the first frame he has gained
`PAST` yards from the catch: how many of the kicking team are still in front of him (toward his own goal line... i.e. between
him and the end zone he is running at) within `LANE` yards across, the nearest of them, and his speed; then how far the
return went (`kickReturnYardage`). `sim_kick_return_second_level.py` measures the sim the same way.
Usage: python tools/nfl_reference/bdb_kick_return_second_level.py"""
import csv
import math
import os
import statistics as st
from collections import defaultdict

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
PAST = 25.0
LANE = 15.0


def summarize(label, rows):
    got = [r for r in rows if r['front'] is not None]
    print('%s: %d returns, %d got %d+ yards (%.0f%%) | then: in front within %d yd across p50 %.0f (none %2.0f%%, one %2.0f%%), '
          'nearest in front p50 %.1f yd, his speed p50 %.1f | of those: 40+ %2.0f%%, 50+ %2.0f%%, TD %2.0f%%' % (
              label, len(rows), len(got), PAST, 100 * len(got) / max(1, len(rows)), LANE,
              st.median(r['front'] for r in got) if got else 0, 100 * sum(r['front'] == 0 for r in got) / max(1, len(got)),
              100 * sum(r['front'] == 1 for r in got) / max(1, len(got)),
              st.median(r['nearest'] for r in got if r['nearest'] is not None) if got else 0,
              st.median(r['speed'] for r in got) if got else 0,
              100 * sum(r['yards'] >= 40 for r in got) / max(1, len(got)), 100 * sum(r['yards'] >= 50 for r in got) / max(1, len(got)),
              100 * sum(r['td'] for r in got) / max(1, len(got))))
    if got and 'behind' in got[0]:
        print('    the kicking team then: in front in his lane %.1f, in front but wide %.1f, behind him %.1f, down %.1f (means)' % (
            st.mean(r['front'] for r in got), st.mean(r['aheadWide'] for r in got), st.mean(r['behind'] for r in got),
            st.mean(r.get('down', 0) for r in got)))


def main():
    plays = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if r['specialTeamsPlayType'] == 'Kickoff' and r['specialTeamsResult'] == 'Return':
            y = r.get('kickReturnYardage')
            plays[(r['gameId'], r['playId'])] = (float(y) if y not in ('', 'NA', None) else 0.0, r['possessionTeam'])
    games = {r['gameId']: (r['homeTeamAbbr'], r['visitorTeamAbbr']) for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    frames = defaultdict(lambda: defaultdict(list))
    for r in csv.DictReader(open(os.path.join(D, 'tracking2018.csv'))):
        k = (r['gameId'], r['playId'])
        if k in plays:
            frames[k][int(r['frameId'])].append(r)
    rows = []
    for k, fr in frames.items():
        yards, kicking = plays[k]
        home, away = games.get(k[0], ('', ''))
        kickSide = 'home' if kicking == home else 'away'
        rec = next((f for f in sorted(fr) if any(x['event'] == 'kick_received' for x in fr[f])), None)
        if rec is None:
            continue
        ball = next((x for x in fr[rec] if x['displayName'] == 'football'), None)
        if ball is None:
            continue
        bx, by = float(ball['x']), float(ball['y'])
        retTeam = [x for x in fr[rec] if x['team'] not in (kickSide, 'football')]
        if not retTeam:
            continue
        ret = min(retTeam, key=lambda x: math.hypot(float(x['x']) - bx, float(x['y']) - by))
        sgn = -1.0 if fr[rec][0]['playDirection'] == 'left' else 1.0   # the kicking team runs +x*sgn; the returner -x*sgn
        x0 = float(ret['x'])
        row = {'yards': yards, 'td': yards >= 90.0, 'front': None, 'nearest': None, 'speed': None}
        for f in sorted(fr):
            if f < rec:
                continue
            me = next((x for x in fr[f] if x['nflId'] == ret['nflId']), None)
            if me is None:
                continue
            gained = -sgn * (float(me['x']) - x0)
            if gained >= PAST:
                mx, my = float(me['x']), float(me['y'])
                cov = [x for x in fr[f] if x['team'] == kickSide]
                ahead = [x for x in cov if -sgn * (float(x['x']) - mx) > 0.0 and abs(float(x['y']) - my) <= LANE]
                row['front'] = len(ahead)
                row['aheadWide'] = sum(1 for x in cov if -sgn * (float(x['x']) - mx) > 0.0 and abs(float(x['y']) - my) > LANE)
                row['behind'] = sum(1 for x in cov if -sgn * (float(x['x']) - mx) <= 0.0)
                row['nearest'] = min((math.hypot(float(x['x']) - mx, float(x['y']) - my) for x in ahead), default=None)
                row['speed'] = float(me['s'])
                break
        rows.append(row)
    summarize('NFL 2018', rows)


if __name__ == '__main__':
    main()
