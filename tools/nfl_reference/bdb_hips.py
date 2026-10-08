"""Moving against the hips: how fast real players go, turn and push off relative to the way they FACE -- NFL Big Data
Bowl 2021 (2018 passing plays, licensed, local reference only; skill players and defenders, no linemen).

The engine's facing layer (`field_state.facingFactor`, `turnRateOf`) caps a held-hips player's top speed by the angle
between his facing and his travel (60% square, 45% backward) and turns his hips at 360 deg/s at agility 80; his grip and
launch are the same in every direction. This measures, from the snap on:

  1. SPEED AGAINST THE ANGLE: speed as a share of the player's own top speed (his 99.9th-percentile frame), by the angle
     between facing and travel. The upper percentiles are the capacity; the median is mostly choice.
  2. HIP TURN RATE: how fast facing rotates (deg/s, over 0.2 s), and the peak 0.3 s rate inside every big turn (120+ deg
     within a second) -- the flip.
  3. PUSH-OFF BY DIRECTION: acceleration split relative to his FACING (forward / back / sideways) and relative to his
     TRAVEL (speeding up / braking / turning), by speed band. The engine's legs are isotropic in the first and not in
     the second; this says whether real ones are.
  4. REVERSING SIDEWAYS: from 2+ yd/s one way to 2+ yd/s the other -- square (facing holds within 45 deg, the
     shuffle) against everything else.

⚠️ `o` IS THE SHOULDER PADS, NOT THE HIPS (two chips in the pads). Square shoulders over open hips do happen; read
"facing" as shoulders. ⚠️ Convention checked, not assumed: the script first compares `dir` and `o` with the heading
from positions, and prints the offsets it finds.

Usage: python tools/nfl_reference/bdb_hips.py [weeks, e.g. 1-3]"""
import math, os, sys
import numpy as np
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
GROUPS = {'DB': ('CB', 'S', 'FS', 'SS', 'DB'), 'LB': ('ILB', 'OLB', 'MLB', 'LB'), 'WR/TE/RB': ('WR', 'TE', 'RB', 'HB', 'FB')}
DT = 0.1


def load(weeks):
    cols = ['x', 'y', 's', 'o', 'dir', 'event', 'nflId', 'position', 'frameId', 'gameId', 'playId']
    frames = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w), usecols=cols)
        df = df[df['nflId'].notna()]
        snap = df[df['event'] == 'ball_snap'].groupby(['gameId', 'playId'])['frameId'].min().rename('snapFrame')
        df = df.join(snap, on=['gameId', 'playId'])
        df = df[df['frameId'] >= df['snapFrame']]
        frames.append(df)
        print('  week %d: %d frames' % (w, len(df)), flush=True)
    df = pd.concat(frames).sort_values(['gameId', 'playId', 'nflId', 'frameId']).reset_index(drop=True)
    return df


def unitFromNgs(deg):
    r = np.radians(deg)
    return np.sin(r), np.cos(r)          # NGS: 0 deg = +y, clockwise


def wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def prep(df):
    key = (df['gameId'].astype(np.int64) * 10000 + df['playId'].astype(np.int64)) * 100000 + df['nflId'].astype(np.int64)
    same = (key.shift(-1) == key) & (key.shift(1) == key) & (df['frameId'].shift(-1) - df['frameId'].shift(1) == 2)
    # velocity from positions (centred, 0.2 s) and from the tracking's own s/dir
    pvx = (df['x'].shift(-1) - df['x'].shift(1)) / (2 * DT)
    pvy = (df['y'].shift(-1) - df['y'].shift(1)) / (2 * DT)
    dx, dy = unitFromNgs(df['dir'])
    vx, vy = df['s'] * dx, df['s'] * dy
    ox, oy = unitFromNgs(df['o'])
    ax = (vx.shift(-1) - vx.shift(1)) / (2 * DT)
    ay = (vy.shift(-1) - vy.shift(1)) / (2 * DT)
    dO = wrap(df['o'].shift(-1) - df['o'].shift(1)) / (2 * DT)
    out = pd.DataFrame(dict(key=key, ok=same, s=df['s'], position=df['position'], nflId=df['nflId'],
                            pvx=pvx, pvy=pvy, vx=vx, vy=vy, ox=ox, oy=oy, ax=ax, ay=ay, dO=dO, o=df['o'], frame=df['frameId']))
    return out


def q(v, ps=(0.5, 0.9, 0.99)):
    v = np.asarray(v)
    v = v[np.isfinite(v)]
    if len(v) == 0:
        return '-'
    return '  '.join('p%d %5.2f' % (round(p * 100), np.quantile(v, p)) for p in ps) + '  (n %d)' % len(v)


def facingFactor(cosA):
    t = min(1.0, max(0.0, (cosA + 1.0) * 0.5))
    return 0.45 + (1.0 - 0.45) * t ** 1.9


def main(weeks):
    print('loading weeks %s' % weeks, flush=True)
    df = prep(load(weeks))
    df = df[df['ok']]
    # ── convention check ──
    fast = df[df['s'] > 4.0]
    posHead = np.degrees(np.arctan2(fast['pvx'], fast['pvy']))          # NGS-style heading from positions
    dirHead = np.degrees(np.arctan2(fast['vx'], fast['vy']))
    print('\n== convention check (frames over 4 yd/s)')
    print('  dir vs heading from positions, deg: ' + q(np.abs(wrap(dirHead - posHead))))
    sprint = df[df['s'] > 7.0]
    oHead = np.degrees(np.arctan2(sprint['ox'], sprint['oy']))
    vHead = np.degrees(np.arctan2(sprint['vx'], sprint['vy']))
    off = wrap(oHead - vHead)
    hist, edges = np.histogram(off, bins=36, range=(-180, 180))
    print('  o minus travel when sprinting (7+ yd/s): mode bin %+.0f deg, median |gap| %.1f deg'
          % (0.5 * (edges[hist.argmax()] + edges[hist.argmax() + 1]), np.median(np.abs(off))))

    top = df.groupby('nflId')['s'].quantile(0.999).rename('top')
    df = df.join(top, on='nflId')
    df = df[df['top'] > 5.0]
    sp = np.hypot(df['vx'], df['vy'])
    cosRel = (df['vx'] * df['ox'] + df['vy'] * df['oy']) / sp.replace(0, np.nan)
    rel = np.degrees(np.arccos(cosRel.clip(-1, 1)))
    df = df.assign(rel=rel, share=df['s'] / df['top'])

    for gname, poss in GROUPS.items():
        g = df[df['position'].isin(poss)]
        print('\n######## %s  (%d players, %d frames)' % (gname, g['nflId'].nunique(), len(g)))

        print('\n== 1. speed as a share of his own top, by angle between facing and travel (frames over 1 yd/s)')
        print('   angle     engine cap   share of top: ' )
        m = g[g['s'] > 1.0]
        for lo in range(0, 180, 15):
            b = m[(m['rel'] >= lo) & (m['rel'] < lo + 15)]
            c = facingFactor(math.cos(math.radians(lo + 7.5)))
            print('   %3d-%3d    %4.2f        %s' % (lo, lo + 15, c, q(b['share'], (0.5, 0.9, 0.99))))

        print('\n== 1b. the same, SUSTAINED: the slowest of 5 frames (0.5 s) through which the angle stays in the bin and')
        print('       facing turns under 90 deg/s -- a glitch in the facing chip cannot hold for half a second')
        sus = {lo: [] for lo in range(0, 180, 15)}
        for _, p in g.groupby('key', sort=False):
            if len(p) < 6:
                continue
            r, sh, dO = p['rel'].to_numpy(), p['share'].to_numpy(), np.abs(p['dO'].to_numpy())
            for i in range(0, len(p) - 4):
                rr = r[i:i + 5]
                if not np.all(np.isfinite(rr)) or np.max(dO[i:i + 5]) > 90.0:
                    continue
                lo = int(rr[0] // 15) * 15
                if lo >= 180 or np.any(rr < lo) or np.any(rr >= lo + 15):
                    continue
                sus[lo].append(np.min(sh[i:i + 5]))
        for lo in range(0, 180, 15):
            v = np.asarray(sus[lo])
            top99 = np.quantile(v, 0.99) if len(v) else float('nan')
            print('   %3d-%3d    %4.2f        %s' % (lo, lo + 15, facingFactor(math.cos(math.radians(lo + 7.5))),
                                                  q(v, (0.9, 0.99, 0.999))))

        print('\n== 2b. the flip: every turn of facing by 120+ deg within 1.0 s -- its peak 0.3 s rate (deg/s), the time')
        print('       from 10% to 90% of it, and speed before / at the middle / after (yd/s)')
        peaks, durs, sBefore, sMid, sAfter = [], [], [], [], []
        for _, p in g.groupby('key', sort=False):
            o, sv = p['o'].to_numpy(), p['s'].to_numpy()
            n, i = len(p), 0
            while i < n - 10:
                net = np.cumsum(np.concatenate([[0.0], wrap(np.diff(o[i:i + 11]))]))
                j = int(np.argmax(np.abs(net)))
                if abs(net[j]) >= 120.0:
                    tot = net[j]
                    a10 = int(np.argmax(np.abs(net) >= 0.1 * abs(tot)))
                    a90 = int(np.argmax(np.abs(net) >= 0.9 * abs(tot)))
                    durs.append((a90 - a10) * DT)
                    best = max(abs(net[k + 3] - net[k]) for k in range(0, 8)) / 0.3
                    peaks.append(best)
                    sBefore.append(sv[max(0, i + a10 - 3)])
                    sMid.append(sv[i + (a10 + a90) // 2])
                    sAfter.append(sv[min(n - 1, i + a90 + 3)])
                    i += 11
                else:
                    i += 1
        print('   peak rate ' + q(peaks, (0.1, 0.5, 0.9)))
        print('   10-90%%   ' + q(durs, (0.1, 0.5, 0.9)) + ' s')
        print('   speed before %s | mid %s | after %s' % (q(sBefore, (0.5,)), q(sMid, (0.5,)), q(sAfter, (0.5,))))

        print('\n== 2. how fast facing turns (deg/s over 0.2 s)')
        for lbl, lo, hi in (('standing <1', 0, 1), ('1-3 yd/s', 1, 3), ('3-5', 3, 5), ('5-7', 5, 7), ('7+', 7, 99)):
            b = g[(g['s'] >= lo) & (g['s'] < hi)]
            print('   %-12s |turn| %s' % (lbl, q(np.abs(b['dO']), (0.5, 0.9, 0.99))))

        print('\n== 3. push-off: acceleration (yd/s^2) by direction, p95 / p99 of the positive part')
        rows = []
        for lbl, lo, hi in (('0-2 yd/s', 0, 2), ('2-4', 2, 4), ('4-6', 4, 6), ('6+', 6, 99)):
            b = g[(g['s'] >= lo) & (g['s'] < hi)]
            fwd = b['ax'] * b['ox'] + b['ay'] * b['oy']
            side = np.abs(-b['ax'] * b['oy'] + b['ay'] * b['ox'])
            spb = np.hypot(b['vx'], b['vy']).replace(0, np.nan)
            along = (b['ax'] * b['vx'] + b['ay'] * b['vy']) / spb
            turn = np.abs(-b['ax'] * b['vy'] + b['ay'] * b['vx']) / spb
            pp = lambda v: '%4.1f/%4.1f' % (np.nanquantile(v, 0.95), np.nanquantile(v, 0.99)) if len(v.dropna()) else '  -  '
            rows.append((lbl, pp(fwd[fwd > 0]), pp(-fwd[fwd < 0]), pp(side), pp(along[along > 0]), pp(-along[along < 0]), pp(turn), len(b)))
        print('   speed      | vs FACING: forward  backward  sideways | vs TRAVEL: speed up  brake     turn     |  n')
        for r in rows:
            print('   %-10s |            %s  %s  %s | %s  %s  %s | %d' % r)

        print('\n== 4. reversing sideways: 2+ yd/s one way across his facing to 2+ the other (within 2 s)')
        sq, other = [], []
        for _, p in g.groupby('key', sort=False):
            if len(p) < 10:
                continue
            ox, oy = p['ox'].to_numpy(), p['oy'].to_numpy()
            vx, vy = p['vx'].to_numpy(), p['vy'].to_numpy()
            o = p['o'].to_numpy()
            lat = -vx * oy + vy * ox                     # velocity across his facing (+ = to his left)
            i, n = 0, len(p)
            while i < n:
                if abs(lat[i]) >= 2.0:
                    sgn = np.sign(lat[i])
                    for j in range(i + 1, min(n, i + 21)):
                        if lat[j] * -sgn >= 2.0:
                            t = (j - i) * DT
                            if abs(wrap(o[j] - o[i])) <= 45.0 and np.max(np.abs(wrap(o[i:j + 1] - o[i]))) <= 45.0:
                                sq.append(t)
                            else:
                                other.append(t)
                            i = j
                            break
                i += 1
        print('   square (facing held within 45 deg): seconds ' + q(sq, (0.1, 0.5, 0.9)))
        print('   facing turned on the way:           seconds ' + q(other, (0.1, 0.5, 0.9)))


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-3'
    if '-' in arg:
        a, b = arg.split('-')
        weeks = list(range(int(a), int(b) + 1))
    else:
        weeks = [int(arg)]
    main(weeks)
