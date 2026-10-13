"""The off corner's plant: out of a square backpedal into driving forward -- the MOVEMENT alone, with the read taken out
(2026-10-13, the backpedal-and-drive drill; `docs/PLAYER_SKILLS_DESIGN.md`, "A movement a position needs is trained as
a movement first"). `bdb2026_man_separation.breakReport` times the drive from the receiver's stop, which is his read and
his plant together; this times it from the moment he starts to brake, which is the plant alone. NFL Big Data Bowl 2026
analytics (2023 season), licensed, local reference only.

Man coverage, targeted wide receivers, his man as in `bdb2026_man_separation`, off coverage (more than PRESS_YARDS at the
snap). His speed toward the line of scrimmage is read off his positions (smoothed over SMOOTH frames), through the
release and on through the flight (output frames: positions only); his facing is tracked only to the release, so SQUARE
is checked there -- a plant that begins in flight is kept and marked square unknown (most off corners drive on a ball
already in the air).
A plant is: he DRIVES (coming toward the line at DRIVE_SPEED for DRIVE_HOLD frames, as `bdb2026_man_separation`), and in
the WINDOW before it he was backpedalling (giving ground at BACKPEDAL_MIN or more) and SQUARE (facing the line, his
facing's component toward it at least SQUARE_COS) at the fastest of it. From that moment (`peak`, where he starts to
brake):
  back      -- his backpedal speed there (yd/s)
  toStop    -- seconds until he has stopped giving ground
  toDrive   -- seconds until he drives
  maxBrake  -- his hardest braking on the way (yd/s^2, toward the line): what his body did, whatever he read
  square    -- facing the line where he starts to brake (None: in flight, untracked)
Usage: python tools/nfl_reference/bdb2026_backpedal_drive.py [weeks]"""
import math, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2026_man_separation as M

OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/backpedal_drive_2023.jsonl'
DT = 0.1
WINDOW = 10                # frames before the drive in which he must have been backpedalling (1.0 s)
BACKPEDAL_MIN = 1.0        # yd/s giving ground, at the fastest of it
SQUARE_COS = 0.5           # his facing toward the line of scrimmage (cos of the angle off it)
BRAKE_FROM = 0.9           # of his fastest backpedal: below it he has started to brake
SMOOTH = 3                 # frames his speed is averaged over (0.1 s positions are noisy)


def playRow(p, m, after=None):
    tg = M.track(p, 'Targeted Receiver')
    if tg.empty or tg['frame_id'].iloc[0] != 1:
        return None
    sign = 1.0 if str(tg['play_direction'].iloc[0]) == 'right' else -1.0
    frames = tg['frame_id'].to_numpy()
    tx, ty = tg['x'].to_numpy(), tg['y'].to_numpy()
    best = None
    for nid, d in p[p['player_role'] == 'Defensive Coverage'].groupby('nfl_id'):
        d = d.set_index('frame_id').reindex(frames)
        if d['x'].isna().any() or len(d) <= M.MAN_FROM:
            continue
        dist = np.hypot(d['x'].to_numpy() - tx, d['y'].to_numpy() - ty)
        score = dist[M.MAN_FROM:].mean()
        if best is None or score < best[0]:
            best = (score, d, dist)
    if best is None or best[2][0] <= M.PRESS_YARDS:
        return None
    _s, d, _dist = best
    los = float(tg['absolute_yardline_number'].iloc[0])
    xs = d['x'].to_numpy()
    if after is not None:
        od = after[after['nfl_id'] == d['nfl_id'].dropna().iloc[0]].sort_values('frame_id')
        if len(od):
            xs = np.concatenate([xs, od['x'].to_numpy()])
    face = np.sin(np.radians(d['o'].to_numpy())) * sign           # + facing away from the line; to the release only
    row = plant((xs - los) * sign, face)
    if row:
        row['route'] = str(m.route_of_targeted_receiver)
    return row


def plant(down, face=None, fromFrame=M.MAN_FROM):
    """The shared measure (the engine's drill reads the same way): `down` is how far past the line he is every DT
    seconds, `face` his facing away from the line (+1 his back to it) where it is known. None if he never comes out of a
    square backpedal into a drive."""
    give = np.convolve(np.gradient(np.asarray(down, float), DT), np.ones(SMOOTH) / SMOOTH, mode='same')   # + giving ground
    face = np.asarray(face if face is not None else [], float)
    # the first drive that comes out of a backpedal: a step forward at the snap with nothing before it is not a plant
    drive = peak = None
    for j in range(max(1, fromFrame), len(give) - M.DRIVE_HOLD + 1):
        if not all(give[j + h] <= -M.DRIVE_SPEED for h in range(M.DRIVE_HOLD)) or give[j - 1] <= -M.DRIVE_SPEED:
            continue
        lo = max(0, j - WINDOW)
        top = float(give[lo:j + 1].max())
        if top >= BACKPEDAL_MIN:
            # he starts to brake at the last moment he is still near his fastest backpedal
            drive, peak = j, max(k for k in range(lo, j + 1) if give[k] >= BRAKE_FROM * top)
            break
    if drive is None:
        return None
    square = None if peak >= len(face) else bool(-face[peak] >= SQUARE_COS)
    if square is False:
        return None
    stop = next((j for j in range(peak, drive + 1) if give[j] <= 0.0), drive)
    return dict(back=float(give[peak]), peakT=peak * DT, toStop=(stop - peak) * DT, toDrive=(drive - peak) * DT,
                maxBrake=float(-np.gradient(give, DT)[peak:drive + 1].min()), square=square,
                inFlight=bool(peak >= len(face)), driveSpeed=float(-give[min(drive + M.DRIVE_HOLD, len(give) - 1)]))

def main(weeks):
    sup = pd.read_csv(os.path.join(M.D, 'supplementary_data.csv'), low_memory=False)
    sup = sup[sup['team_coverage_man_zone'] == 'MAN_COVERAGE']
    meta = {(r.game_id, r.play_id): r for r in sup.itertuples()}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(M.D, 'train', 'input_2023_w%02d.csv' % w))
        after = {k: g for k, g in pd.read_csv(os.path.join(M.D, 'train', 'output_2023_w%02d.csv' % w)).groupby(
            ['game_id', 'play_id'])}
        for (gid, pid), p in df.groupby(['game_id', 'play_id'], sort=False):
            m = meta.get((gid, pid))
            if m is None or str(p['player_position'][p['player_role'] == 'Targeted Receiver'].head(1).squeeze()) != 'WR':
                continue
            row = playRow(p, m, after.get((gid, pid)))
            if row:
                rows.append(row)
        print('week %d: %d plants' % (w, len(rows)), flush=True)
    r = pd.DataFrame(rows)
    r.to_json(OUT, orient='records', lines=True)
    report(r)


def report(r, label='NFL 2023, off man, the corner on a targeted WR'):
    q = lambda v: '%5.2f %5.2f %5.2f' % tuple(np.percentile(v, [25, 50, 75])) if len(v) else '    -     -     -'
    print('\n%s: out of a square backpedal into driving forward (p25 p50 p75)' % label)
    print('  %-10s %4s | %-17s | %-17s | %-17s | %-17s | in flight' % ('backpedal', 'n', 'back yd/s', 'to stop s',
                                                                        'to drive s', 'max brake yd/s2'))
    bands = ((1.0, 2.0), (2.0, 3.0), (3.0, 4.0), (4.0, 99.0), (1.0, 99.0))
    for lo, hi in bands:
        g = r[(r['back'] >= lo) & (r['back'] < hi)]
        if len(g) < 5:
            continue
        lab = ('%.0f-%.0f' % (lo, hi)) if hi < 90 else ('%.0f+' % lo if lo > 1.0 else 'all')
        print('  %-10s %4d | %s | %s | %s | %s |  %3.0f%%' % (lab, len(g), q(g['back']), q(g['toStop']), q(g['toDrive']),
                                                              q(g['maxBrake']),
                                                         100.0 * g['inFlight'].mean()))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 19)))
