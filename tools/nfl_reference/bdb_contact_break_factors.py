"""What predicts the first man to reach a catcher failing to bring him down -- NFL Big Data Bowl 2021 (licensed, local
reference only). The same contacts as `bdb_contact_break.py` (the first defender within CONTACT_YARDS after the catch,
'made' = named among the play-by-play's tacklers), split by what physics would say decides it:

- the angle he came from (bearing off the carrier's heading: front < 60, side, behind > 120 deg);
- the carrier's speed at contact, and the defender's CLOSING speed along the line between them;
- the carrier's MOMENTUM against the defender's (weight x speed, from players.csv);
- the weight ratio alone;
- HEIGHT, carrier minus defender (inches): the shorter man is naturally lower, a proxy for the owner's "low man wins"
  (2026-10-09) -- contact height itself is not in two-dimensional tracking;
- SQUARED UP: the defender's facing (`o`) against the bearing from him to the carrier, as a cosine (1 = his chest on
  the man, 0 = side-on, negative = turned away) -- the owner's "if they arent able to square up the runner at their
  approach angle then the runner has a better chance of slipping past them".
- APPROACH (owner, 2026-10-09: *"I also wonder if the issue is the pursuit angle, the defender is approaching at the
  wrong angle and isnt able to make solid contact and drive through the runner, and instead has to resort to bring
  them down with their arms"*): the angle between his course and the carrier's (180 = head-on, 90 = across him, 0 =
  running alongside the same way), and his own speed INTO the carrier (his velocity on the line to him -- driving
  through, against arriving alongside).

⚠️ "Not named" is an UPPER BOUND on broken tackles: a man within a yard may have been passing, blocked, or simply not
credited. Read the gradients, not the level. Usage: python tools/nfl_reference/bdb_contact_break_factors.py [weeks]"""
import collections, math, os, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from bdb_contact_break import D, CONTACT_YARDS, initialLast, tacklersOf, side


HOLD_LOOK = 5          # frames after first contact to read how it went (0.5 s)


def st2q(xs):
    import statistics as _st
    return '-' if len(xs) < 4 else '%.1f %.1f %.1f' % tuple(_st.quantiles(xs, n=4))


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'), usecols=['gameId', 'playId', 'playDescription', 'passResult'])
    plays = plays[plays['passResult'] == 'C']
    desc = {(r.gameId, r.playId): r.playDescription for r in plays.itertuples()}
    pl = pd.read_csv(os.path.join(D, 'players.csv'))
    wt = {int(r.nflId): float(r.weight) for r in pl.itertuples() if str(r.weight).replace('.', '').isdigit()}

    def inches(h):
        h = str(h)
        if '-' in h:
            f, i = h.split('-')
            return 12 * int(f) + int(i)
        return int(h) if h.isdigit() else None
    ht = {int(r.nflId): inches(r.height) for r in pl.itertuples()}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'o', 'dir', 'event', 'nflId', 'displayName', 'frameId', 'gameId',
                                  'playId', 'team', 'position'])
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
                # the nearest OTHER defender to the carrier at the moment of contact: decided before anything
                # happens, so a split on it is not conditioned on how the contact went (`bdb_contact_break_solo.py`'s
                # split was, and its 'alone' row kept mostly the successes)
                others = dd.drop(j)
                help_ = float(others.min()) if len(others) else 99.0
                ch, dh = math.radians(c['dir']), math.radians(d['dir'])
                cvx, cvy = c['s'] * math.sin(ch), c['s'] * math.cos(ch)
                dvx, dvy = d['s'] * math.sin(dh), d['s'] * math.cos(dh)
                lx, ly = c['x'] - d['x'], c['y'] - d['y']
                n = math.hypot(lx, ly) or 1.0
                closing = ((dvx - cvx) * lx + (dvy - cvy) * ly) / n
                hx, hy = math.sin(ch), math.cos(ch)
                bearing = math.degrees(math.acos(max(-1.0, min(1.0, (hx * -lx + hy * -ly) / n))))
                il = initialLast(d['displayName'])
                # how the contact went in the next HOLD_LOOK frames: how long THIS defender stayed within CONTACT_YARDS
                # (a wrap holds him there; a brush, a stiff arm or a sidestep does not), and the carrier's speed at the end
                stay, held, cAfter = 0, True, None
                for k in range(1, HOLD_LOOK + 1):
                    if fr + k not in car.index:
                        break
                    ck = car.loc[fr + k]
                    dk = dfn[(dfn['frameId'] == fr + k) & (dfn['nflId'] == d['nflId'])]
                    if dk.empty:
                        break
                    if held and math.hypot(float(dk['x'].iloc[0]) - ck['x'], float(dk['y'].iloc[0]) - ck['y']) <= CONTACT_YARDS:
                        stay += 1
                    else:
                        held = False
                    cAfter = float(ck['s'])
                back = None
                if fr - 10 in car.index:
                    c0 = car.loc[fr - 10]
                    m0 = dfn[(dfn['frameId'] == fr - 10) & (dfn['nflId'] == d['nflId'])]
                    if not m0.empty:
                        back = (math.hypot(float(m0['x'].iloc[0]) - c0['x'], float(m0['y'].iloc[0]) - c0['y']),
                                float(c0['s']), float(m0['s'].iloc[0]))
                wc, wd = wt.get(int(cid)), wt.get(int(d['nflId']))
                hc, hd = ht.get(int(cid)), ht.get(int(d['nflId']))
                sq = None
                if d['o'] == d['o']:
                    orad = math.radians(d['o'])
                    sq = (math.sin(orad) * lx + math.cos(orad) * ly) / n      # his facing on the line to the carrier
                course = None
                if c['s'] > 0.5 and d['s'] > 0.5:
                    course = math.degrees(math.acos(max(-1.0, min(1.0, (cvx * dvx + cvy * dvy) / (c['s'] * d['s'])))))
                drive = (dvx * lx + dvy * ly) / n
                rows.append(dict(side=side(bearing), made=(il in named) if il else False, cs=float(c['s']),
                                 closing=closing, wc=wc, wd=wd, sq=sq, course=course, drive=drive, bearing=bearing,
                                 ds=float(d['s']), back=back, dur=(int(end) - fr) / 10.0, help=help_,
                                 stay=stay / 10.0, cAfter=cAfter,
                                 dh=(hc - hd) if hc and hd else None,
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
    table('height, carrier minus defender (inches)', 'dh', [-12, -4, -2, 0, 2, 4, 12])
    table('squared up: his facing on the line to the carrier (cosine)', 'sq', [-1.01, 0.0, 0.5, 0.8, 0.95, 1.01])
    table('APPROACH: his course against the carrier\'s (deg; 180 head-on, 0 alongside)', 'course',
          [0, 30, 60, 90, 120, 150, 181])
    table('APPROACH: his own speed into the carrier (yd/s)', 'drive', [-6, 0, 1, 2, 3, 4, 6, 12])
    print('\n== APPROACH, within each angle: share of that angle\'s contacts, and the first man\'s rate')
    for sd in ('front', 'side', 'behind'):
        g0 = [r for r in rows if r['side'] == sd and r['course'] is not None]
        for lo, hi in ((0, 45), (45, 90), (90, 135), (135, 181)):
            g = [r for r in g0 if lo <= r['course'] < hi]
            if len(g) >= 20:
                print('   %-6s course %3.0f-%-3.0f n %4d (%3.0f%% of %s)  first man makes it %4.0f%%' % (
                    sd, lo, hi, len(g), 100.0 * len(g) / len(g0), sd, 100.0 * sum(r['made'] for r in g) / len(g)))
    print('\n== the defender\'s own speed into the carrier, within each angle (p25 p50 p75)')
    import statistics as st
    for sd in ('front', 'side', 'behind'):
        g = [r['drive'] for r in rows if r['side'] == sd]
        if len(g) >= 4:
            print('   %-6s %5.1f %5.1f %5.1f' % ((sd,) + tuple(st.quantiles(g, n=4))))
    print('\n== ONE ON ONE AT THE MOMENT OF CONTACT (owner, 2026-10-09: *"its all 1 on 1, but the rates youre looking at '
          'are probably with a full defense"*): the first man\'s rate by how far the nearest OTHER defender is at contact')
    for lo, hi in ((0, 3), (3, 5), (5, 8), (8, 99.1)):
        g = [r for r in rows if lo <= r['help'] < hi]
        if len(g) >= 20:
            cells = []
            for sd in ('front', 'side', 'behind'):
                h = [r for r in g if r['side'] == sd]
                cells.append('%s %3.0f%% (n %4d)' % (sd, 100.0 * sum(r['made'] for r in h) / max(1, len(h)), len(h)))
            print('   help %2.0f-%-3.0f yd away: n %4d  made %3.0f%%   %s' % (
                lo, hi if hi < 99 else 99, len(g), 100.0 * sum(r['made'] for r in g) / len(g), '  '.join(cells)))
    for lo, hi in ((0, 30), (30, 60), (60, 90), (90, 120), (120, 150), (150, 181)):
        g = [r for r in rows if r['help'] >= 5.0 and r['course'] is not None and lo <= r['course'] < hi]
        if len(g) >= 15:
            print('   help 5+ yd, course %3d-%-3d: n %4d  made %3.0f%%' % (lo, hi, len(g), 100.0 * sum(r['made'] for r in g) / len(g)))
    print('\n== HOW A CONTACT GOES, ISOLATED (nobody else within 5 yd), by the defender\'s course: how long he stays within '
          '%.0f yd of the carrier in the next %.1f s (a wrap holds him there), and the carrier\'s speed at contact and after'
          % (CONTACT_YARDS, HOLD_LOOK / 10.0))
    for lo, hi in ((0, 30), (30, 90), (90, 181)):
        for madeIt in (True, False):
            g = [r for r in rows if r['help'] >= 5.0 and r['course'] is not None and lo <= r['course'] < hi
                 and r['made'] == madeIt]
            if len(g) < 15:
                continue
            brief = sum(1 for r in g if r['stay'] <= 0.1) / len(g)
            after = [r['cAfter'] for r in g if r['cAfter'] is not None]
            print('   course %3d-%-3d %-6s n %4d  stayed within a yard: %s s   only a brush (<=0.1 s) %3.0f%%   carrier '
                  '%.1f -> %.1f yd/s' % (lo, hi, 'made' if madeIt else 'broken', len(g), st2q([r['stay'] for r in g]),
                                         100.0 * brief, sorted(r['cs'] for r in g)[len(g) // 2],
                                         sorted(after)[len(after) // 2] if after else float('nan')))
    print('\n== FROM BEHIND, by the carrier\'s speed at contact (owner, 2026-10-09: *"they topple them over"*): the first '
          'man\'s rate, and how long the play lasted after contact when he made it (p25 p50 p75, s)')
    for lo, hi in ((0, 3), (3, 5), (5, 7), (7, 12)):
        g = [r for r in rows if r['side'] == 'behind' and lo <= r['cs'] < hi]
        if len(g) >= 20:
            dm = [r['dur'] for r in g if r['made']]
            q = st2q(dm)
            print('   carrier %2d-%-2d yd/s n %4d  made %3.0f%%  down after %s' % (
                lo, hi, len(g), 100.0 * sum(r['made'] for r in g) / len(g), q))
    for sd in ('front', 'side', 'behind'):
        dm = [r['dur'] for r in rows if r['side'] == sd and r['made']]
        print('   %-6s made: down after %s s' % (sd, st2q(dm)))
    print('\n== WHAT A CONTACT LOOKS LIKE, by angle (p25 p50 p75): for setting up a drill')
    import statistics as st2
    for sd in ('front', 'side', 'behind'):
        g = [r for r in rows if r['side'] == sd]
        b = [r['back'] for r in g if r['back'] is not None]
        if len(g) < 4 or len(b) < 4:
            continue
        print('   %-6s carrier %4.1f %4.1f %4.1f | defender %4.1f %4.1f %4.1f yd/s at contact' % (
            (sd,) + tuple(st2.quantiles([r['cs'] for r in g], n=4)) + tuple(st2.quantiles([r['ds'] for r in g], n=4))))
        print('          a second before: %4.1f %4.1f %4.1f yd apart, carrier %4.1f %4.1f %4.1f, defender %4.1f %4.1f %4.1f yd/s'
              % (tuple(st2.quantiles([x[0] for x in b], n=4)) + tuple(st2.quantiles([x[1] for x in b], n=4))
                 + tuple(st2.quantiles([x[2] for x in b], n=4))))
    print('\n== squared up, within each angle')
    for sd in ('front', 'side', 'behind'):
        for lo, hi in ((-1.01, 0.5), (0.5, 0.9), (0.9, 1.01)):
            g = [r for r in rows if r['side'] == sd and r['sq'] is not None and lo <= r['sq'] < hi]
            if len(g) >= 30:
                print('   %-6s facing %5.2f-%-5.2f n %4d  first man makes it %4.0f%%' % (
                    sd, lo, hi, len(g), 100.0 * sum(r['made'] for r in g) / len(g)))


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-4'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks)
