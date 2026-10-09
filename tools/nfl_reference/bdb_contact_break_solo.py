"""Does the first man to reach a catcher make the tackle -- ALONE, or with help? NFL Big Data Bowl 2021 (licensed, local
reference only). The same contacts as `bdb_contact_break.py` (the first defender within CONTACT_YARDS after the catch;
'made' = named among the play-by-play's tacklers, assists included), split by how many DIFFERENT defenders came within
CONTACT_YARDS of the catcher between that first contact and the whistle.

Owner, 2026-10-09: *"are those NFL numbers purely for runners on a breakaway, or do they include when they are
navigating or engaged with other players, which allows for another to tackle from behind?"* They include help: the
first man is credited if he is among the named tacklers, so a man who held the runner up while a teammate finished him
counts as making it.

⚠️ AND NEITHER ROW IS A CLEAN ONE-ON-ONE RATE, because the split is conditioned on what happened next. When the first
man fails, a second defender usually gets to the runner later, so that play lands in "with help" -- "alone" is left
holding mostly his successes. Measured, eight weeks: alone 84 / 92 / 96% (front / side / behind), with help 61 / 62 /
63%. The single-defender break rate the drills would want cannot be read out of this data; the drills are judged on
whether the behaviour looks like football (owner, 2026-10-09). Usage: python tools/nfl_reference/bdb_contact_break_solo.py [weeks]"""
import math, os, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from bdb_contact_break import D, CONTACT_YARDS, initialLast, tacklersOf, side


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'), usecols=['gameId', 'playId', 'playDescription', 'passResult'])
    plays = plays[plays['passResult'] == 'C']
    desc = {(r.gameId, r.playId): r.playDescription for r in plays.itertuples()}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'dir', 'event', 'nflId', 'displayName', 'frameId', 'gameId', 'playId',
                                  'team', 'position'])
        for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
            k = (gid, pid)
            if k not in desc:
                continue
            named = tacklersOf(desc[k])
            if not named:
                continue
            ev = p[p['event'].notna()]
            catch = ev[ev['event'] == 'pass_outcome_caught']['frameId'].min()
            end = ev[ev['event'].isin(['tackle', 'out_of_bounds'])]['frameId'].min()
            if pd.isna(catch) or pd.isna(end):
                continue
            ball = p[(p['team'] == 'football') & (p['frameId'] == catch)]
            ppl = p[p['nflId'].notna()]
            at = ppl[ppl['frameId'] == catch]
            if ball.empty or at.empty:
                continue
            bx, by = float(ball['x'].iloc[0]), float(ball['y'].iloc[0])
            offTeam = at[at['position'] == 'QB']['team']
            if offTeam.empty:
                continue
            offTeam = offTeam.iloc[0]
            mine = at[at['team'] == offTeam]
            cid = mine.loc[((mine['x'] - bx) ** 2 + (mine['y'] - by) ** 2).idxmin(), 'nflId']
            car = ppl[ppl['nflId'] == cid].set_index('frameId')
            dfn = ppl[ppl['team'] != offTeam]
            first, touched = None, set()
            for fr in range(int(catch), int(end) + 1):
                if fr not in car.index:
                    continue
                c = car.loc[fr]
                near = dfn[dfn['frameId'] == fr]
                if near.empty:
                    continue
                dd = ((near['x'] - c['x']) ** 2 + (near['y'] - c['y']) ** 2) ** 0.5
                inside = near[dd <= CONTACT_YARDS]
                if inside.empty:
                    continue
                touched.update(int(v) for v in inside['nflId'])
                if first is None:
                    j = dd.idxmin()
                    dman = near.loc[j]
                    hr = math.radians(c['dir'])
                    hx, hy = math.sin(hr), math.cos(hr)
                    bx2, by2 = dman['x'] - c['x'], dman['y'] - c['y']
                    n = math.hypot(bx2, by2) or 1.0
                    bearing = math.degrees(math.acos(max(-1.0, min(1.0, (hx * bx2 + hy * by2) / n))))
                    first = (dman['displayName'], bearing)
            if first is None:
                continue
            il = initialLast(first[0])
            rows.append(dict(side=side(first[1]), made=(il in named) if il else False, touched=len(touched)))
        print('  week %d: %d contacts' % (w, len(rows)), flush=True)
    print('\n== the first man to reach the catcher: does he make the tackle, alone or with help?')
    for label, pick in (('alone (nobody else within a yard)', lambda r: r['touched'] == 1),
                        ('with help (2+ defenders within a yard)', lambda r: r['touched'] >= 2)):
        print('  %s' % label)
        for sd in ('front', 'side', 'behind'):
            g = [r for r in rows if r['side'] == sd and pick(r)]
            if g:
                print('     from %-6s n %4d  first man makes it %4.0f%%' % (sd, len(g), 100.0 * sum(r['made'] for r in g) / len(g)))


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-4'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks)
