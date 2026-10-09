"""Does the first man to reach a ball carrier make the tackle -- by the angle he arrives from? NFL Big Data Bowl 2021
(2018 passing plays, licensed, local reference only).

`bdb_after_contact.py` measures yards after first contact on TACKLED catches, and finds them flat by angle (~2.0 front,
side or behind). That is conditional on the tackle holding: a contact the carrier breaks shows up only as a later
tackle by somebody else. This measures that other branch. For every caught pass with a named tackler: the first
defender to come within `CONTACT_YARDS` of the catcher after the catch, the angle he came from (bearing from the
carrier's heading: front < 60 deg, side, behind > 120 deg), and whether HE is among the tacklers the play-by-play names
("(J.Bostic)" / "(M.Te'o; A.Klein)"). Not among them = the carrier got past the first man.

Also measured: the carrier's yards from first contact to the tackle, split by whether the first man made it.
Usage: python tools/nfl_reference/bdb_contact_break.py [weeks, e.g. 1-4]"""
import collections, math, os, re, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
CONTACT_YARDS = 1.0


def initialLast(name):
    """'Jon Bostic' -> ('J', 'Bostic') to match the play-by-play's 'J.Bostic'."""
    parts = str(name).replace('.', ' ').split()
    if len(parts) < 2:
        return None
    return parts[0][0].upper(), parts[-1].lower()


def tacklersOf(desc):
    """The tacklers the play-by-play names, as (initial, last) pairs."""
    out = set()
    for grp in re.findall(r'\(([^()]*)\)', desc or ''):
        for tok in grp.split(';'):
            m = re.match(r'\s*([A-Z])[a-z]*\.\s*([A-Za-z\'\-]+)', tok.strip())
            if m:
                out.add((m.group(1), m.group(2).lower()))
    return out


def side(bearing):
    return 'front' if bearing < 60 else ('behind' if bearing > 120 else 'side')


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
            first = None
            for fr in range(int(catch), int(end) + 1):
                if fr not in car.index:
                    continue
                c = car.loc[fr]
                near = dfn[dfn['frameId'] == fr]
                if near.empty:
                    continue
                dd = ((near['x'] - c['x']) ** 2 + (near['y'] - c['y']) ** 2) ** 0.5
                j = dd.idxmin()
                if dd[j] <= CONTACT_YARDS:
                    dman = near.loc[j]
                    hr = math.radians(c['dir'])
                    hx, hy = math.sin(hr), math.cos(hr)
                    bx2, by2 = dman['x'] - c['x'], dman['y'] - c['y']
                    n = math.hypot(bx2, by2) or 1.0
                    bearing = math.degrees(math.acos(max(-1.0, min(1.0, (hx * bx2 + hy * by2) / n))))
                    first = (fr, dman['displayName'], bearing, c['x'])
                    break
            if first is None:
                continue
            fr, name, bearing, x0 = first
            il = initialLast(name)
            made = il in named if il else False
            endRow = car.loc[int(end)] if int(end) in car.index else None
            # yards along the offense's direction from first contact to the whistle
            sign = 1.0 if (endRow is not None and endRow['x'] >= car.loc[int(catch)]['x']) else -1.0
            yards = sign * (endRow['x'] - x0) if endRow is not None else float('nan')
            rows.append(dict(side=side(bearing), made=made, yards=yards))
        print('  week %d: %d contacts' % (w, len(rows)), flush=True)
    print('\n== the first man to reach the catcher: does he make the tackle? (named in the play-by-play)')
    for sd in ('front', 'side', 'behind'):
        g = [r for r in rows if r['side'] == sd]
        if not g:
            continue
        held = [r for r in g if r['made']]
        broke = [r for r in g if not r['made']]
        yh = [r['yards'] for r in held if r['yards'] == r['yards']]
        yb = [r['yards'] for r in broke if r['yards'] == r['yards']]
        print('   from %-6s n %4d  first man makes it %4.0f%%  | yards after first contact: he made it %.1f (p50), '
              'he did not %.1f (p50, mean %.1f)' % (sd, len(g), 100.0 * len(held) / len(g),
                                                    st.median(yh) if yh else float('nan'),
                                                    st.median(yb) if yb else float('nan'),
                                                    st.mean(yb) if yb else float('nan')))


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-4'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks)
