"""Does a hard cut beat a lone head-on defender? NFL Big Data Bowl 2021 (licensed, local reference only).

The engine experiment (2026-10-10): forced onto a line angled away from a head-on defender 0.6-1.1 s before the
meeting, the sim's runner was tackled 16% of the time at 45 deg and 36% at 30, against 76% on his own line. Before the
runner learns to exploit that, is the defender beaten that easily in real football?

After the catch, the first moment a lone defender (nobody else within ISOLATED yards of the carrier) is in front of the
carrier (within 60 deg of his heading), coming the other way (course 90+ deg off his), closing, with the meeting
0.6-1.1 s off (distance over closing speed) -- the window the engine experiment used. Then:
- the CUT: how far the carrier's direction turns over the next CUT_LOOK frames, signed AWAY from the defender's side;
- contact: that defender within CONTACT_YARDS of him at any frame before the play ends;
- made: that defender named among the play-by-play's tacklers.
Usage: python tools/nfl_reference/bdb_headon_cut.py [weeks]  (prints one row per approach; `--sum FILE...` totals;
`--states OUT weeks...` writes each approach's starting state for the replay scorecard, `tools/viewer/replay_scorecard.py`)

⚠️ THE STATES ARE NFL DATA: they go under `data/datasets/` (git-excluded) and are never committed."""
import json, math, os, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from bdb_contact_break import D, CONTACT_YARDS, initialLast, tacklersOf

ISOLATED = 5.0
CUT_LOOK = 5           # frames: 0.5 s
WINDOW = (0.6, 1.1)    # seconds to the meeting, as in the engine experiment
DRIVE_MIN = 1.0        # yd/s of his own speed toward the carrier: he is coming at him, not across
STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/headon_states.jsonl'
HALF_WIDTH = 160.0 / 6.0   # 26.67: half of 53.3 yd


def toSim(x, y, deg, s, o, left):
    """A tracking point in the sim's frame: x yards from the offense's own goal line toward the one it attacks, y across
    from the middle of the field; velocity and facing the same way (tracking `dir`/`o` are clockwise from +y)."""
    vx, vy = s * math.sin(math.radians(deg)), s * math.cos(math.radians(deg))
    fx, fy = (math.sin(math.radians(o)), math.cos(math.radians(o))) if o == o else (None, None)
    if left:
        return dict(x=110.0 - x, y=HALF_WIDTH - y, vx=-vx, vy=-vy, fx=None if fx is None else -fx,
                    fy=None if fy is None else -fy)
    return dict(x=x - 10.0, y=y - HALF_WIDTH, vx=vx, vy=vy, fx=fx, fy=fy)


def rowsFor(weeks):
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
            end = ev[ev['event'].isin(['tackle', 'out_of_bounds', 'touchdown'])]['frameId'].min()
            if pd.isna(catch) or pd.isna(end):
                continue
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
            for fr in range(int(catch), int(end) + 1 - CUT_LOOK):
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
                if n < 1e-6 or (hx * lx + hy * ly) / n < 0.5:
                    continue                                        # not in front of him
                if d['s'] > 0.5 and (cvx * dvx + cvy * dvy) / (c['s'] * d['s']) > 0.0:
                    continue                                        # not coming the other way (course under 90)
                closing = ((cvx - dvx) * lx + (cvy - dvy) * ly) / n
                if closing <= 0.5 or not (WINDOW[0] <= n / closing <= WINDOW[1]):
                    continue
                # the cut: his direction 0.5 s on, signed away from the side the defender is on
                c2 = car.loc[fr + CUT_LOOK]
                turn = (float(c2['dir']) - float(c['dir']) + 540.0) % 360.0 - 180.0   # + clockwise (toward +x of dir)
                side = hx * ly - hy * lx                                # > 0: defender to his left (counterclockwise)
                away = turn if side > 0.0 else -turn
                # dir is measured clockwise; a defender on his left is counterclockwise, so turning clockwise is away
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
                made = bool(il and il in named)
                drive = -(dvx * lx + dvy * ly) / n                     # his own speed toward the carrier
                left = str(c['playDirection']) == 'left'
                state = dict(gameId=int(gid), playId=int(pid), week=w, carrier=int(cid), defender=int(d['nflId']),
                             rb=toSim(c['x'], c['y'], c['dir'], c['s'], c['o'], left),
                             ss=toSim(d['x'], d['y'], d['dir'], d['s'], d['o'], left),
                             seconds=(int(end) - fr) / 10.0, contact=int(contact), made=int(made), turn=away,
                             drive=drive, gap=n)
                yield (away, int(contact), int(made), n, float(c['s']), float(d['s']), gid, pid, drive), state
                break                                               # the first such moment on the play


def summarize(rows):
    bins = ((-180, -10, 'toward him'), (-10, 15, 'held his line'), (15, 30, '15-30 away'), (30, 45, '30-45 away'),
            (45, 181, '45+ away'))
    print('lone head-on defender, meeting 0.6-1.1 s off: %d approaches' % len(rows))
    for lo, hi, name in bins:
        g = [r for r in rows if lo <= r[0] < hi]
        if not g:
            continue
        n = len(g)
        print('  %-14s n %4d  that defender reached him (<= %.0f yd) %3.0f%%   made the tackle %3.0f%%'
              % (name, n, CONTACT_YARDS, 100.0 * sum(r[1] for r in g) / n, 100.0 * sum(r[2] for r in g) / n))


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--sum':
        rows = []
        for f in sys.argv[2:]:
            for line in open(f):
                p = line.split()
                if len(p) in (8, 9):
                    rows.append((float(p[0]), int(p[1]), int(p[2]), float(p[8]) if len(p) == 9 else None))
        summarize(rows)
        if rows and rows[0][3] is not None:
            print('\n...only where he is coming at the carrier himself (his own speed toward him >= %.0f yd/s):' % DRIVE_MIN)
            summarize([r for r in rows if r[3] >= DRIVE_MIN])
    elif len(sys.argv) > 2 and sys.argv[1] == '--states':
        out = sys.argv[2]
        weeks = [int(a) for a in sys.argv[3:]] or list(range(1, 9))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, 'w') as fh:
            for _row, state in rowsFor(weeks):
                fh.write(json.dumps(state) + '\n')
    else:
        weeks = [int(a) for a in sys.argv[1:]] or list(range(1, 9))
        for r, _state in rowsFor(weeks):
            print('%.1f %d %d %.2f %.2f %.2f %d %d %.2f' % r, flush=True)
