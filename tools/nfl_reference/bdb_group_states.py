"""Multi-defender moments for the replay scorecard (`tools/viewer/replay_scorecard.py`) -- NFL Big Data Bowl 2021
(licensed, local reference only).

After the catch, the first moment on a play that the NEAREST defender is closing on the carrier with the meeting 0.6-1.1
s off and at least one more defender is within ISOLATED yards of the carrier -- the complement of the lone-defender
moments (`bdb_approach_states.py`). Every defender within GROUP_YARDS of the carrier goes into the state, each in the
sim's frame (`bdb_headon_cut.toSim`) with his NFL position; the offense besides the carrier is left out (the sim has no
open-field blocking skill yet, and a blocker standing still is not a blocker). What really happened from there: the play
ended in a tackle (not out of bounds or a touchdown), the yards the carrier gained after the moment, and whether any of
those defenders got within CONTACT_YARDS of him.

⚠️ THE STATES ARE NFL DATA: they go under `data/datasets/` (git-excluded) and are never committed.
⚠️ The NFL plays had blockers in them and the replays do not, so the yards are a reference, not a target.
Usage: python tools/nfl_reference/bdb_group_states.py OUT [weeks]"""
import json, math, os, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from bdb_contact_break import D, CONTACT_YARDS
from bdb_headon_cut import toSim, ISOLATED, WINDOW

STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/group_states.jsonl'
GROUP_YARDS = 10.0


def statesFor(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'), usecols=['gameId', 'playId', 'passResult'])
    complete = {(r.gameId, r.playId) for r in plays.itertuples() if r.passResult == 'C'}
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'o', 'dir', 'event', 'nflId', 'frameId', 'gameId', 'playId', 'team',
                                  'position', 'playDirection'])
        for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
            if (gid, pid) not in complete:
                continue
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
            for fr in range(int(catch), end + 1):
                if fr not in car.index or fr not in byFrame:
                    continue
                c = car.loc[fr]
                if c['s'] < 2.0:
                    continue
                near = byFrame[fr]
                dd = ((near['x'] - c['x']) ** 2 + (near['y'] - c['y']) ** 2) ** 0.5
                j = dd.idxmin()
                others = dd.drop(j)
                if not len(others) or float(others.min()) >= ISOLATED:
                    continue                                        # alone: that is the lone-defender scorecard
                d = near.loc[j]
                ch, dh = math.radians(c['dir']), math.radians(d['dir'])
                cvx, cvy = c['s'] * math.sin(ch), c['s'] * math.cos(ch)
                dvx, dvy = d['s'] * math.sin(dh), d['s'] * math.cos(dh)
                lx, ly = d['x'] - c['x'], d['y'] - c['y']
                n = math.hypot(lx, ly)
                if n < 1e-6:
                    continue
                closing = ((cvx - dvx) * lx + (cvy - dvy) * ly) / n
                if closing <= 0.5 or not (WINDOW[0] <= n / closing <= WINDOW[1]):
                    continue
                left = str(c['playDirection']) == 'left'
                group = near[dd <= GROUP_YARDS]
                ids = set(int(i) for i in group['nflId'])
                reached = False
                for f2 in range(fr, end + 1):
                    if f2 not in car.index or f2 not in byFrame:
                        continue
                    m = byFrame[f2]
                    m = m[m['nflId'].isin(ids)]
                    if len(m) and float((((m['x'] - car.loc[f2]['x']) ** 2 + (m['y'] - car.loc[f2]['y']) ** 2)
                                         ** 0.5).min()) <= CONTACT_YARDS:
                        reached = True
                        break
                x0 = toSim(c['x'], c['y'], c['dir'], c['s'], c['o'], left)['x']
                cE = car.loc[end] if end in car.index else car.iloc[-1]
                x1 = toSim(cE['x'], cE['y'], cE['dir'], cE['s'], cE['o'], left)['x']
                yield dict(kind='group', gameId=int(gid), playId=int(pid), week=w, carrier=int(cid),
                           rb=toSim(c['x'], c['y'], c['dir'], c['s'], c['o'], left),
                           defenders=[dict(toSim(r.x, r.y, r.dir, r.s, r.o, left), nflId=int(r.nflId),
                                           position=str(r.position)) for r in group.itertuples()],
                           seconds=(end - fr) / 10.0, ended=how, tackled=int(how == 'tackle'), reached=int(reached),
                           yards=x1 - x0)
                break


if __name__ == '__main__':
    out = sys.argv[1] if len(sys.argv) > 1 else STATES
    weeks = [int(a) for a in sys.argv[2:]] or list(range(1, 9))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w') as fh:
        for st in statesFor(weeks):
            fh.write(json.dumps(st) + '\n')
