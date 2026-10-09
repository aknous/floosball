"""What predicts the first man to reach a catcher failing to bring him down -- NFL Big Data Bowl 2021 (licensed, local
reference only). The same contacts as `bdb_contact_break.py` (the first defender within CONTACT_YARDS after the catch,
'made' = named among the play-by-play's tacklers), split by what physics would say decides it:

- the angle he came from (bearing off the carrier's heading: front < 60, side, behind > 120 deg);
- the carrier's speed at contact, and the defender's CLOSING speed along the line between them;
- the carrier's MOMENTUM against the defender's (weight x speed, from players.csv);
- the weight ratio alone.

⚠️ "Not named" is an UPPER BOUND on broken tackles: a man within a yard may have been passing, blocked, or simply not
credited. Read the gradients, not the level. Usage: python tools/nfl_reference/bdb_contact_break_factors.py [weeks]"""
import collections, math, os, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from bdb_contact_break import D, CONTACT_YARDS, initialLast, tacklersOf, side


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'), usecols=['gameId', 'playId', 'playDescription', 'passResult'])
    plays = plays[plays['passResult'] == 'C']
    desc = {(r.gameId, r.playId): r.playDescription for r in plays.itertuples()}
    wt = {int(r.nflId): float(r.weight) for r in pd.read_csv(os.path.join(D, 'players.csv')).itertuples()
          if str(r.weight).replace('.', '').isdigit()}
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
            for fr in range(int(catch), int(end) + 1):
                if fr not in car.index:
                    continue
                c = car.loc[fr]
                near = dfn[dfn['frameId'] == fr]
                if near.empty:
                    continue
                dd = ((near['x'] - c['x']) ** 2 + (near['y'] - c['y']) ** 2) ** 0.5
                j = dd.idxmin()
                if dd[j] > CONTACT_YARDS:
                    continue
                d = near.loc[j]
                ch, dh = math.radians(c['dir']), math.radians(d['dir'])
                cvx, cvy = c['s'] * math.sin(ch), c['s'] * math.cos(ch)
                dvx, dvy = d['s'] * math.sin(dh), d['s'] * math.cos(dh)
                lx, ly = c['x'] - d['x'], c['y'] - d['y']
                n = math.hypot(lx, ly) or 1.0
                closing = ((dvx - cvx) * lx + (dvy - cvy) * ly) / n
                hx, hy = math.sin(ch), math.cos(ch)
                bearing = math.degrees(math.acos(max(-1.0, min(1.0, (hx * -lx + hy * -ly) / n))))
                il = initialLast(d['displayName'])
                wc, wd = wt.get(int(cid)), wt.get(int(d['nflId']))
                rows.append(dict(side=side(bearing), made=(il in named) if il else False, cs=float(c['s']),
                                 closing=closing, wc=wc, wd=wd,
                                 mom=(wc * c['s']) / max(1e-6, wd * d['s']) if wc and wd and d['s'] > 0.1 else None))
                break
        print('  week %d: %d contacts' % (w, len(rows)), flush=True)

    def table(title, key, edges):
        print('\n== by %s' % title)
        for lo, hi in zip(edges[:-1], edges[1:]):
            g = [r for r in rows if r[key] is not None and lo <= r[key] < hi]
            if len(g) >= 30:
                print('   %6.2f-%-6.2f n %4d  first man makes it %4.0f%%' % (lo, hi, len(g),
                                                                         100.0 * sum(r['made'] for r in g) / len(g)))
    print('\n== by angle')
    for sd in ('front', 'side', 'behind'):
        g = [r for r in rows if r['side'] == sd]
        print('   %-6s n %4d  first man makes it %4.0f%%' % (sd, len(g), 100.0 * sum(r['made'] for r in g) / len(g)))
    table('the carrier\'s speed at contact (yd/s)', 'cs', [0, 2, 4, 6, 8, 12])
    table('the defender\'s closing speed (yd/s)', 'closing', [-6, 0, 1, 2, 3, 4, 6, 12])
    for r in rows:
        r['wr'] = r['wc'] / r['wd'] if r['wc'] and r['wd'] else None
    table('weight, carrier / defender', 'wr', [0.6, 0.85, 0.95, 1.05, 1.15, 1.6])
    table('momentum, carrier / defender (weight x speed)', 'mom', [0, 0.5, 0.8, 1.25, 2, 4, 100])


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-4'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks)
