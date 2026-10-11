"""How much of a hit reaches the runner (2026-10-11, the side hit's yards after contact). NFL Big Data Bowl 2021,
licensed, local reference only.

The sim's tackle collision (`field_state.collide`) is perfectly inelastic along the line between the two men with the
tackler's whole mass: their closing speed along that line goes to zero at once, the runner taking the tackler's share
of it, `closing x m_tackler / (m_tackler + m_runner)`. This measures what a real first contact does, the same way
`hit_transfer_sim.py` measures the sim, so the two read alike:

For each replay-scorecard moment (`bdb_approach_states.py`), the first frame any defender is within CONTACT_YARDS of the
carrier; the line between them there (tackler -> carrier); both men's velocity BEFORE (0.2 s earlier) and AFTER
(0.3 s later), each projected on that line. Reported per moment:
- `closing`: the tackler's speed along the line minus the carrier's, before;
- `shareC`: the carrier's gain along the line over what a full-mass sticking collision would give him;
- `shareD`: the same for the tackler's loss;
- `left`: their closing speed after, over before (a sticking collision leaves 0);
- `bearing`: where the tackler was off the carrier's heading at contact (0 in front, 90 beside, 180 behind);
- `lone`: no second defender within LONE_YARDS of the carrier over the window;
- `ended`: the play was over (tackle, out of bounds) before the 0.3 s were up -- the after state is a man on the ground.
Weights from `players.csv`. ⚠️ The window holds the runner's own legs, his cut and anyone else's grip as well, so a
share is an upper bound on the hit alone in the direction it slows him; that is why the sim is measured on the same
window rather than against the formula.
Writes one JSON line per moment and prints the summary.
Usage: python tools/nfl_reference/bdb_hit_transfer.py STATES OUT [weeks]"""
import json, math, os, statistics as st, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from bdb_contact_break import D, CONTACT_YARDS

BEFORE, AFTER = 2, 3                     # frames (0.1 s) either side of first contact
LONE_YARDS = 1.5


def vel(r):
    th = math.radians(float(r['dir']))
    return float(r['s']) * math.sin(th), float(r['s']) * math.cos(th)


def transfer(cBefore, cAfter, dBefore, dAfter, cAt, dAt, mc, md):
    """The hit along the line between them, from each man's velocity before and after and where they were at contact."""
    lx, ly = cAt[0] - dAt[0], cAt[1] - dAt[1]
    ln = math.hypot(lx, ly)
    if ln < 1e-6:
        return None
    nx, ny = lx / ln, ly / ln
    along = lambda v: v[0] * nx + v[1] * ny
    closing = along(dBefore) - along(cBefore)
    if closing <= 0.5:
        return None                      # not closing on him: no hit to measure
    full = closing * md / (md + mc)      # what a full-mass sticking collision gives the carrier along the line
    return dict(closing=closing, shareC=(along(cAfter) - along(cBefore)) / full,
                shareD=(along(dBefore) - along(dAfter)) / (closing * mc / (md + mc)),
                left=(along(dAfter) - along(cAfter)) / closing)


def bearingOf(cv, cAt, dAt):
    lx, ly = dAt[0] - cAt[0], dAt[1] - cAt[1]
    ln, hn = math.hypot(lx, ly), math.hypot(*cv)
    if ln < 1e-6 or hn < 0.5:
        return None
    return math.degrees(math.acos(max(-1.0, min(1.0, (lx * cv[0] + ly * cv[1]) / (ln * hn)))))


def summarize(rows, label):
    print(label)
    for kind in ('headon', 'side', 'behind', 'all'):
        g = [r for r in rows if kind == 'all' or r['kind'] == kind]
        for lone in (False, True):
            h = [r for r in g if r['lone']] if lone else g
            if len(h) < 10:
                continue
            q = lambda key: st.quantiles([r[key] for r in h], n=4)
            print('  %-6s %-4s n %4d | closing p50 %.1f | carrier share p25/50/75 %.2f %.2f %.2f | tackler share p50 %.2f'
                  ' | closing left after p50 %.2f'
                  % (kind, 'lone' if lone else 'all', len(h), st.median(r['closing'] for r in h), *q('shareC'),
                     st.median(r['shareD'] for r in h), st.median(r['left'] for r in h)))
    h = [r for r in rows if r['lone'] and not r['ended']]
    if len(h) >= 10:
        print('  lone, still up after: n %4d | carrier share %.2f | tackler share %.2f | left %.2f'
              % (len(h), st.median(r['shareC'] for r in h), st.median(r['shareD'] for r in h),
                 st.median(r['left'] for r in h)))
    g = [r for r in rows if r['lone'] and r['bearing'] is not None]
    for lo, hi in ((0, 45), (45, 90), (90, 135), (135, 181)):
        h = [r for r in g if lo <= r['bearing'] < hi]
        if len(h) >= 10:
            print('  lone, hit from %3d-%3d deg off his heading: n %4d closing %.1f | carrier share %.2f | tackler share'
                  ' %.2f | left %.2f' % (lo, hi, len(h), st.median(r['closing'] for r in h),
                                         st.median(r['shareC'] for r in h), st.median(r['shareD'] for r in h),
                                         st.median(r['left'] for r in h)))
    for lo, hi in ((0.5, 3.0), (3.0, 5.0), (5.0, 7.0), (7.0, 20.0)):
        h = [r for r in g if lo <= r['closing'] < hi]
        if len(h) >= 10:
            print('  lone, closing %.1f-%.1f yd/s: n %4d | carrier share %.2f | tackler share %.2f | left %.2f'
                  % (lo, min(hi, 9.9), len(h), st.median(r['shareC'] for r in h), st.median(r['shareD'] for r in h),
                     st.median(r['left'] for r in h)))


def main(states, out, weeks):
    want = {}
    for line in open(states):
        s = json.loads(line)
        if s.get('kind') in ('headon', 'side', 'behind') and s['week'] in weeks:
            want.setdefault((s['gameId'], s['playId']), []).append(s)
    pounds = pd.read_csv(os.path.join(D, 'players.csv'), usecols=['nflId', 'weight'])
    weight = {int(r.nflId): float(r.weight) for r in pounds.itertuples() if str(r.weight).replace('.', '').isdigit()}
    rows = []
    with open(out, 'w') as fh:
        for w in weeks:
            df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                             usecols=['x', 'y', 's', 'dir', 'event', 'nflId', 'frameId', 'gameId', 'playId', 'team'])
            for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
                if (gid, pid) not in want:
                    continue
                ev = p[p['event'].notna()]
                endEv = ev[ev['event'].isin(['tackle', 'out_of_bounds', 'touchdown'])]
                if endEv.empty:
                    continue
                end = int(endEv['frameId'].min())
                ppl = p[p['nflId'].notna()]
                for s in want[(gid, pid)]:
                    car = ppl[ppl['nflId'] == s['carrier']].set_index('frameId')
                    dfn = ppl[ppl['team'] != car['team'].iloc[0]]
                    byFrame = {fr: g.set_index('nflId') for fr, g in dfn.groupby('frameId')}
                    start = end - int(round(s['seconds'] * 10))
                    for f in range(start, end + 1):
                        if f not in car.index or f not in byFrame:
                            continue
                        c, m = car.loc[f], byFrame[f]
                        dd = ((m['x'] - c['x']) ** 2 + (m['y'] - c['y']) ** 2) ** 0.5
                        if float(dd.min()) > CONTACT_YARDS:
                            continue
                        did = dd.idxmin()
                        fb, fa = f - BEFORE, f + AFTER
                        if not all(k in car.index and k in byFrame and did in byFrame[k].index for k in (fb, fa)):
                            break
                        if int(did) not in weight or int(s['carrier']) not in weight:
                            break
                        t = transfer(vel(car.loc[fb]), vel(car.loc[fa]), vel(byFrame[fb].loc[did]),
                                     vel(byFrame[fa].loc[did]), (c['x'], c['y']), (m.loc[did]['x'], m.loc[did]['y']),
                                     weight[int(s['carrier'])], weight[int(did)])
                        if t is None:
                            break
                        lone = True
                        for k in range(f, fa + 1):
                            if k in car.index and k in byFrame:
                                o = byFrame[k].drop(index=did, errors='ignore')
                                if len(o) and float((((o['x'] - car.loc[k]['x']) ** 2
                                                      + (o['y'] - car.loc[k]['y']) ** 2) ** 0.5).min()) <= LONE_YARDS:
                                    lone = False
                        t.update(kind=s['kind'], gameId=int(gid), playId=int(pid), lone=lone, ended=fa > end,
                                 bearing=bearingOf(vel(car.loc[fb]), (c['x'], c['y']),
                                                   (m.loc[did]['x'], m.loc[did]['y'])))
                        rows.append(t)
                        fh.write(json.dumps(t) + '\n')
                        break
    summarize(rows, 'NFL first contacts (0.2 s before -> 0.3 s after):')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], [int(a) for a in sys.argv[3:]] or list(range(1, 9)))
