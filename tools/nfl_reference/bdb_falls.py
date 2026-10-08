"""Untouched falls: how often real players lose their footing, and what they were asking of their bodies just before --
NFL Big Data Bowl 2021 (2018 passing plays, licensed, local reference only; skill players and defenders, no linemen).

Tracking has no slip labels and no height (the chips are in the shoulder pads, read in two dimensions), and the
play-by-play almost never says so (one "tripped" in 33,000 plays across the 2019 and 2021 sets). So a fall is read
from motion: going at speed, he collapses to a near stop inside 0.6 s, STAYS near a stop for 0.8 s, and nobody --
either side -- comes within 1.5 yards of him through it. Four phases, each where a stop has no innocent reason:

  coverage  -- a defender, snap to the throw      (the corner backpedalling and turning)
  route     -- a receiver, snap to the throw      (a cut)
  carrier   -- the catcher, catch to the whistle  (a runner's cut)
  pursuit   -- a defender within 10 yd of the carrier, catch to the whistle   (changing course against a juke)

⚠️ NO LINEMEN ARE TRACKED IN THIS SET, so contact with one is invisible; near the line a "fall" may be a collision.
⚠️ A DETECTOR WITH NO LABELS IS A HYPOTHESIS. `--out` writes the candidates' traces for looking at.

For each candidate it records what he was doing in the half second before: speed, how fast his travel was turning (and
so the sideways acceleration his feet had to hold, speed x turn rate), how hard he was braking, and the angle between
his facing and his travel (a backpedal reads ~180). The same quantities over every frame of the phase give the
baseline, so the fall rate can be read against how hard he was working.

Usage: python tools/nfl_reference/bdb_falls.py [weeks, e.g. 1-3] [--out candidates.json]"""
import json, math, os, sys
import numpy as np
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
DT = 0.1
DEF_POS = {'CB', 'S', 'FS', 'SS', 'DB', 'ILB', 'OLB', 'MLB', 'LB'}
OFF_POS = {'WR', 'TE', 'RB', 'HB', 'FB'}
END_EVENTS = {'tackle', 'out_of_bounds', 'touchdown', 'pass_outcome_touchdown', 'fumble', 'fumble_defense_recovered',
              'fumble_offense_recovered', 'qb_sack', 'qb_strip_sack', 'safety', 'penalty_flag'}
THROW_EVENTS = {'pass_forward', 'pass_shovel'}
FAST, STOPPED, STAYS, COLLAPSE_FRAMES, STAY_FRAMES, CLEAR_YARDS = 4.0, 1.0, 1.5, 6, 8, 1.5
# ⚠️ A STOP IS USUALLY A CHOICE -- a receiver sitting in a hook, a rusher meeting a lineman this set does not track.
# So a candidate is STRICT only where nobody would choose to stop: a defender whose nearest receiver (within 5 yd)
# keeps running away from him, a pursuer whose carrier (within 10 yd) is still running, a receiver who is not left
# facing the quarterback (a hook), and nobody within 3 yd of the line in the first 2.5 s (the invisible linemen).
MAN_YARDS, MAN_KEEPS_RUNNING, LINE_YARDS, LINE_SECONDS = 5.0, 4.0, 3.0, 2.5


def wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def unitNgs(deg):
    r = np.radians(deg)
    return np.sin(r), np.cos(r)


def playWindows(ev, frames):
    """(snap, throw, catch, end) frame numbers for one play, None where absent."""
    def first(names, after=None):
        hits = [f for f, e in zip(frames, ev) if e in names and (after is None or f >= after)]
        return min(hits) if hits else None
    snap = first({'ball_snap'})
    throw = first(THROW_EVENTS, snap)
    catch = first({'pass_outcome_caught'}, throw)
    end = first(END_EVENTS | {'pass_outcome_incomplete', 'pass_outcome_interception'}, catch or throw or snap)
    return snap, throw, catch, end


def features(s, vx, vy, ox, oy, i, j):
    """What he was asking of his body over the half second before the collapse (frames i-5 .. j)."""
    lo = max(0, i - 5)
    hd = np.degrees(np.arctan2(vx[lo:j + 1], vy[lo:j + 1]))
    turn = np.abs(wrap(np.diff(hd))) / DT                       # deg/s his travel turns
    spd = s[lo:j + 1]
    lat = (spd[1:] * np.radians(turn))                          # yd/s^2 his feet hold sideways
    brake = np.maximum(0.0, -np.diff(spd) / DT)
    cosF = (vx[i] * ox[i] + vy[i] * oy[i]) / max(1e-6, math.hypot(vx[i], vy[i]))
    return dict(speed=float(s[i]), turnMax=float(turn.max()) if len(turn) else 0.0,
                latMax=float(lat.max()) if len(lat) else 0.0, brakeMax=float(brake.max()) if len(brake) else 0.0,
                faceTravel=float(math.degrees(math.acos(max(-1.0, min(1.0, cosF))))))


def main(weeks, out=None):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'), usecols=['gameId', 'playId', 'playDescription'])
    desc = {(r.gameId, r.playId): r.playDescription for r in plays.itertuples()}
    cands, base = [], {k: [] for k in ('coverage', 'route', 'carrier', 'pursuit')}
    phaseFrames = {k: 0 for k in base}
    phaseCount = {k: 0 for k in base}
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'o', 'dir', 'event', 'nflId', 'displayName', 'position', 'frameId',
                                  'gameId', 'playId', 'team'])
        nPlays = 0
        for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
            nPlays += 1
            ballRows = p[p['team'] == 'football'].sort_values('frameId')
            if ballRows.empty:
                continue
            ev = ballRows['event'].to_numpy()
            fr = ballRows['frameId'].to_numpy()
            snap, throw, catch, end = playWindows(ev, fr)
            if snap is None:
                continue
            ppl = p[p['nflId'].notna()]
            qb = ppl[ppl['position'] == 'QB']
            if qb.empty:
                continue
            offTeam = qb['team'].iloc[0]
            # positions of everyone by frame, for the "nobody near him" test
            byFrame = {f: g[['x', 'y']].to_numpy() for f, g in ppl.groupby('frameId')}
            offFrame = {f: g[['x', 'y', 's']].to_numpy() for f, g in ppl[(ppl['team'] == offTeam) & ppl['position'].isin(OFF_POS)].groupby('frameId')}
            qbPos = dict(zip(qb['frameId'], qb[['x', 'y']].to_numpy()))
            ballXY = dict(zip(fr, ballRows[['x', 'y']].to_numpy()))
            losX = ballXY[snap][0] if snap in ballXY else None
            carrierId = None
            if catch is not None:
                at = ppl[ppl['frameId'] == catch]
                at = at[at['team'] == offTeam]
                if not at.empty and catch in ballXY:
                    bx, by = ballXY[catch]
                    carrierId = at.iloc[int(np.argmin(np.hypot(at['x'] - bx, at['y'] - by)))]['nflId']
            lastFrame = int(ppl['frameId'].max())
            carrierPos = None
            if carrierId is not None:
                cr = ppl[ppl['nflId'] == carrierId]
                carrierPos = dict(zip(cr['frameId'], cr[['x', 'y']].to_numpy()))
            for nid, g in ppl.groupby('nflId'):
                g = g.sort_values('frameId')
                pos, team = g['position'].iloc[0], g['team'].iloc[0]
                f = g['frameId'].to_numpy()
                phases = []
                if throw is not None:
                    if team != offTeam and pos in DEF_POS:
                        phases.append(('coverage', snap, throw))
                    if team == offTeam and pos in OFF_POS:
                        phases.append(('route', snap, throw))
                if catch is not None and end is not None:
                    if nid == carrierId:
                        phases.append(('carrier', catch, end))
                    elif team != offTeam and pos in DEF_POS:
                        phases.append(('pursuit', catch, end))
                if not phases:
                    continue
                s = g['s'].to_numpy()
                vx, vy = unitNgs(g['dir'].to_numpy())
                vx, vy = vx * s, vy * s
                ox, oy = unitNgs(g['o'].to_numpy())
                xs, ys = g['x'].to_numpy(), g['y'].to_numpy()
                for ph, a, b in phases:
                    idx = np.where((f >= a) & (f <= b))[0]
                    if len(idx) < 3:
                        continue
                    if ph == 'pursuit' and carrierPos is not None:
                        idx = np.array([k for k in idx if f[k] in carrierPos and
                                        math.hypot(xs[k] - carrierPos[f[k]][0], ys[k] - carrierPos[f[k]][1]) <= 10.0])
                        if len(idx) < 3:
                            continue
                    phaseCount[ph] += 1
                    phaseFrames[ph] += len(idx)
                    for k in idx:
                        if s[k] >= FAST and k >= 1:
                            base[ph].append(features(s, vx, vy, ox, oy, k, min(len(s) - 1, k + 1)))
                    k0, kEnd = idx[0], idx[-1]
                    k = k0
                    while k <= kEnd:
                        if s[k] < FAST:
                            k += 1
                            continue
                        hit = None
                        for j in range(k + 1, min(len(s), k + COLLAPSE_FRAMES + 1)):
                            if s[j] <= STOPPED:
                                hit = j
                                break
                        if hit is None:
                            k += 1
                            continue
                        j = hit
                        if j + STAY_FRAMES >= len(s) or f[j + STAY_FRAMES] > lastFrame or j > kEnd + 2:
                            k += 1
                            continue
                        if np.max(s[j:j + STAY_FRAMES + 1]) > STAYS:
                            k += 1
                            continue
                        clear = True
                        for m in range(max(0, k - 2), min(len(s), j + 3)):
                            others = byFrame.get(f[m])
                            if others is None:
                                continue
                            dd = np.hypot(others[:, 0] - xs[m], others[:, 1] - ys[m])
                            if np.sum(dd < CLEAR_YARDS) > 1:              # himself is in the list at 0
                                clear = False
                                break
                        if clear:
                            ft = features(s, vx, vy, ox, oy, k, j)
                            # the stopped half: does his facing churn, and does the chip drift, while he is "still"
                            stop = slice(j, j + STAY_FRAMES + 1)
                            oc = g['o'].to_numpy()[stop]
                            ft['faceChurn'] = float(np.sum(np.abs(wrap(np.diff(oc)))))
                            ft['drift'] = float(math.hypot(xs[j + STAY_FRAMES] - xs[j], ys[j + STAY_FRAMES] - ys[j]))
                            why = []
                            mid = f[j]
                            if losX is not None and abs(xs[k] - losX) < LINE_YARDS and (f[k] - snap) * DT < LINE_SECONDS:
                                why.append('near the line early')
                            if ph == 'coverage':
                                rec = offFrame.get(f[k])
                                later = offFrame.get(f[min(len(f) - 1, j + 4)])
                                ok = False
                                if rec is not None and later is not None and len(rec) == len(later):
                                    dd = np.hypot(rec[:, 0] - xs[k], rec[:, 1] - ys[k])
                                    m = int(np.argmin(dd))
                                    if dd[m] <= MAN_YARDS and later[m, 2] >= MAN_KEEPS_RUNNING:
                                        ok = True
                                if not ok:
                                    why.append('his man stopped too, or none near')
                            if ph == 'pursuit':
                                cp = carrierPos.get(f[min(len(f) - 1, j + 4)]) if carrierPos else None
                                cp0 = carrierPos.get(f[j]) if carrierPos else None
                                if cp is None or cp0 is None or math.hypot(cp[0] - cp0[0], cp[1] - cp0[1]) / 0.4 < MAN_KEEPS_RUNNING:
                                    why.append('the carrier stopped too')
                            if ph == 'route':
                                q = qbPos.get(f[j + STAY_FRAMES])
                                if q is not None:
                                    tx, ty = q[0] - xs[j + STAY_FRAMES], q[1] - ys[j + STAY_FRAMES]
                                    n = math.hypot(tx, ty) or 1.0
                                    if (ox[j + STAY_FRAMES] * tx + oy[j + STAY_FRAMES] * ty) / n > 0.5:
                                        why.append('sat down facing the quarterback')
                            ft['strict'] = not why
                            ft['why'] = '; '.join(why)
                            ft.update(phase=ph, gameId=int(gid), playId=int(pid), nflId=int(nid),
                                      name=g['displayName'].iloc[0], position=pos, frame=int(f[k]),
                                      collapse=round((j - k) * DT, 2), desc=desc.get((gid, pid), ''))
                            cands.append(ft)
                        k = j + STAY_FRAMES
        print('  week %d: %d plays, %d candidates so far' % (w, nPlays, len(cands)), flush=True)

    print('\n== candidates by phase: all / STRICT (nobody would choose to stop there); rate per 1,000 player-phases')
    for ph in base:
        n = sum(1 for c in cands if c['phase'] == ph)
        ns = sum(1 for c in cands if c['phase'] == ph and c['strict'])
        hours = phaseFrames[ph] * DT / 3600.0
        print('   %-9s %4d / %3d of %6d phases  = %5.2f / %5.2f per 1,000   (strict %.1f per hour in the phase)' % (
            ph, n, ns, phaseCount[ph], 1000.0 * n / max(1, phaseCount[ph]), 1000.0 * ns / max(1, phaseCount[ph]),
            ns / max(1e-9, hours)))

    def qq(v, ps=(0.5, 0.9)):
        v = np.asarray(v, float)
        return '  '.join('p%d %6.1f' % (round(p * 100), np.quantile(v, p)) for p in ps) if len(v) else '-'

    print('\n== the stopped half -- facing churn (deg over 0.8 s) and chip drift (yd): strict / loose-only')
    for ph in base:
        st_ = [c for c in cands if c['phase'] == ph and c['strict']]
        lo_ = [c for c in cands if c['phase'] == ph and not c['strict']]
        if st_ or lo_:
            print('   %-9s churn %s / %s   drift %s / %s' % (ph, qq([c['faceChurn'] for c in st_], (0.5,)),
                  qq([c['faceChurn'] for c in lo_], (0.5,)), qq([c['drift'] for c in st_], (0.5,)), qq([c['drift'] for c in lo_], (0.5,))))
    cands_all = cands
    cands = [c for c in cands if c['strict']]
    print('\n== what he was doing (STRICT candidates) against every fast frame of the same phase (baseline)')
    for key, lbl in (('speed', 'speed yd/s'), ('turnMax', 'travel turning deg/s'), ('latMax', 'sideways accel yd/s2'),
                     ('brakeMax', 'braking yd/s2'), ('faceTravel', 'facing vs travel deg')):
        print('   %-22s' % lbl)
        for ph in base:
            c = [x[key] for x in cands if x['phase'] == ph]
            if not c:
                continue
            print('      %-9s falls %s   | baseline %s' % (ph, qq(c), qq([x[key] for x in base[ph]])))

    print('\n== the strict candidates')
    for c in sorted(cands, key=lambda c: (c['phase'], -c['speed']))[:40]:
        print('   %-8s %-22s %-4s %s/%s f%d  %.1f yd/s, turning %.0f deg/s, facing %.0f deg  | %s' % (
            c['phase'], c['name'][:22], c['position'], c['gameId'], c['playId'], c['frame'], c['speed'], c['turnMax'],
            c['faceTravel'], c['desc'][:90]))
    if out:
        json.dump(cands_all, open(out, 'w'))
        print('\nwrote', out)


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    out = sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else None
    if out in args:
        args.remove(out)
    arg = args[0] if args else '1-3'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks, out)
