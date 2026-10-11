"""Lone-defender approach moments for the replay scorecard (`tools/viewer/replay_scorecard.py`) -- NFL Big Data Bowl
2021 (licensed, local reference only).

After the catch, the first moment on a play that a lone defender (nobody else on his team within ISOLATED yards of the
carrier) is closing on the carrier with the meeting 0.6-1.1 s off (distance over closing speed), classed by where he is:
- HEADON: in front (within 60 deg of the carrier's heading) and coming the other way (his course 90+ deg off the
  carrier's) -- the same moments as `bdb_headon_cut.py`;
- SIDE: beside him (60-120 deg off his heading);
- BEHIND: chasing him (more than 120 deg off it).
One moment per play per kind. For each: both men in the sim's frame (`bdb_headon_cut.toSim`), every OTHER defender on
the field there too (`others`, with his NFL position -- a lone defender is alone within ISOLATED yards, not on the
field), and what really happened from there: that defender within CONTACT_YARDS of the carrier, named among the
tacklers, how the play ended and the yards after the moment.

⚠️ THE STATES ARE NFL DATA: they go under `data/datasets/` (git-excluded) and are never committed.
Usage: python tools/nfl_reference/bdb_approach_states.py OUT [weeks]"""
import json, math, os, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from bdb_contact_break import D, CONTACT_YARDS, initialLast, tacklersOf
from bdb_headon_cut import toSim, ISOLATED, CUT_LOOK, WINDOW

STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/approach_states.jsonl'


def kindOf(front, course):
    """Where the defender is: 'headon', 'side', 'behind', or None (in front but not coming the other way)."""
    if front >= 0.5:
        return 'headon' if course is not None and course <= 0.0 else None
    if front > -0.5:
        return 'side'
    return 'behind'


def statesFor(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'), usecols=['gameId', 'playId', 'playDescription', 'passResult'])
    plays = plays[plays['passResult'] == 'C']
    desc = {(r.gameId, r.playId): r.playDescription for r in plays.itertuples()}
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'o', 'dir', 'event', 'nflId', 'displayName', 'frameId', 'gameId',
                                  'playId', 'team', 'position', 'playDirection'])
        for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
            k = (gid, pid)
            if k not in desc:
                continue
            named = tacklersOf(desc[k])
            ev = p[p['event'].notna()]
            catch = ev[ev['event'] == 'pass_outcome_caught']['frameId'].min()
            endEv = ev[ev['event'].isin(['tackle', 'out_of_bounds', 'touchdown'])]
            if pd.isna(catch) or endEv.empty:
                continue
            end = int(endEv['frameId'].min())
            how = str(endEv.sort_values('frameId')['event'].iloc[0])
            ball = p[(p['team'] == 'football') & (p['frameId'] == catch)]
            ppl = p[p['nflId'].notna()]
            at = ppl[ppl['frameId'] == catch]
            if ball.empty or at.empty:
                continue
            offTeam = at[at['position'] == 'QB']['team']
            if offTeam.empty:
                continue
            offTeam = offTeam.iloc[0]
            bx, by = float(ball['x'].iloc[0]), float(ball['y'].iloc[0])
            mine = at[at['team'] == offTeam]
            cid = mine.loc[((mine['x'] - bx) ** 2 + (mine['y'] - by) ** 2).idxmin(), 'nflId']
            car = ppl[ppl['nflId'] == cid].set_index('frameId')
            dfn = ppl[ppl['team'] != offTeam]
            byFrame = {fr: g for fr, g in dfn.groupby('frameId')}
            done = set()
            for fr in range(int(catch), int(end) + 1 - CUT_LOOK):
                if len(done) == 3:
                    break
                if fr not in car.index or fr + CUT_LOOK not in car.index or fr not in byFrame:
                    continue
                c = car.loc[fr]
                if c['s'] < 2.0:
                    continue
                near = byFrame[fr]
                dd = ((near['x'] - c['x']) ** 2 + (near['y'] - c['y']) ** 2) ** 0.5
                j = dd.idxmin()
                others = dd.drop(j)
                if len(others) and float(others.min()) < ISOLATED:
                    continue
                d = near.loc[j]
                ch, dh = math.radians(c['dir']), math.radians(d['dir'])
                hx, hy = math.sin(ch), math.cos(ch)
                cvx, cvy = c['s'] * hx, c['s'] * hy
                dvx, dvy = d['s'] * math.sin(dh), d['s'] * math.cos(dh)
                lx, ly = d['x'] - c['x'], d['y'] - c['y']           # carrier to defender
                n = math.hypot(lx, ly)
                if n < 1e-6:
                    continue
                course = (cvx * dvx + cvy * dvy) / (c['s'] * d['s']) if d['s'] > 0.5 else None
                kind = kindOf((hx * lx + hy * ly) / n, course)
                if kind is None or kind in done:
                    continue
                closing = ((cvx - dvx) * lx + (cvy - dvy) * ly) / n
                if closing <= 0.5 or not (WINDOW[0] <= n / closing <= WINDOW[1]):
                    continue
                c2 = car.loc[fr + CUT_LOOK]
                turn = (float(c2['dir']) - float(c['dir']) + 540.0) % 360.0 - 180.0
                away = turn if (hx * ly - hy * lx) > 0.0 else -turn
                contact = False
                for f2 in range(fr, int(end) + 1):
                    if f2 not in car.index or f2 not in byFrame:
                        continue
                    m = byFrame[f2]
                    m = m[m['nflId'] == d['nflId']]
                    if m.empty:
                        continue
                    if math.hypot(float(m['x'].iloc[0]) - car.loc[f2]['x'],
                                  float(m['y'].iloc[0]) - car.loc[f2]['y']) <= CONTACT_YARDS:
                        contact = True
                        break
                il = initialLast(d['displayName'])
                left = str(c['playDirection']) == 'left'
                done.add(kind)
                cE = car.loc[end] if end in car.index else car.iloc[-1]
                x0 = toSim(c['x'], c['y'], c['dir'], c['s'], c['o'], left)['x']
                x1 = toSim(cE['x'], cE['y'], cE['dir'], cE['s'], cE['o'], left)['x']
                others = [dict(toSim(r.x, r.y, r.dir, r.s, r.o, left), nflId=int(r.nflId), position=str(r.position))
                          for r in near.itertuples() if int(r.nflId) != int(d['nflId'])]
                yield dict(kind=kind, gameId=int(gid), playId=int(pid), week=w, carrier=int(cid),
                           defender=int(d['nflId']), rb=toSim(c['x'], c['y'], c['dir'], c['s'], c['o'], left),
                           ss=toSim(d['x'], d['y'], d['dir'], d['s'], d['o'], left), seconds=(int(end) - fr) / 10.0,
                           contact=int(contact), made=int(bool(il and il in named)), turn=away,
                           drive=-(dvx * lx + dvy * ly) / n, gap=n, position=str(d['position']), others=others,
                           ended=how, tackled=int(how == 'tackle'), yards=x1 - x0)


if __name__ == '__main__':
    out = sys.argv[1] if len(sys.argv) > 1 else STATES
    weeks = [int(a) for a in sys.argv[2:]] or list(range(1, 9))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w') as fh:
        for st in statesFor(weeks):
            fh.write(json.dumps(st) + '\n')
