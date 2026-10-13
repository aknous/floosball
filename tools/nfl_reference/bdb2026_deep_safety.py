"""The deep safety in man coverage: where he lines up, what he does before the ball comes out, and what he does once it
is thrown (2026-10-13, owner: *"we can also leave this where it is and build out safety skills"* -- the corner's deep
routes are the safety's job in Cover 1: help over the top). NFL Big Data Bowl 2026 analytics (2023 season), licensed,
local reference only.

Man coverage plays (PFF `team_coverage_type`: COVER_1_MAN, COVER_2_MAN, COVER_0_MAN). The input frames track every
coverage defender from the snap to the release; the output frames carry on through the ball's flight, but ONLY for the
players flagged to predict -- so the after-the-throw half of this is the plays where the deep man was near enough the
ball to be flagged (`flagged` says how many), not every play.
  the deep men -- the coverage defenders deepest past the line on average from the snap to the release: one in Cover 1,
                  two in Cover 2 man; in Cover 0 the deepest man is reported but is usually somebody's man
  his man?     -- whether he is the targeted receiver's man (the coverage defender closest to him through the route,
                  as `bdb2026_man_separation.py` reads it): the safety who is the help is not
  at the snap  -- depth past the line, and across the field from the ball (+ toward the side it is thrown to)
  before       -- his depth and his speed giving ground at TIMES, and how far he has moved toward where the ball lands
                  by the release (reading the passer); when he first starts across (LATERAL_GO yd/s held LATERAL_HOLD)
  after        -- how long from the release until he is running at the landing spot at BREAK_SPEED (the break), how
                  far he is from the targeted receiver when the ball gets there, and whether he is the closest defender
Read in the frame of the play: DOWNFIELD past the line of scrimmage, ACROSS signed toward where the ball lands.
Usage: python tools/nfl_reference/bdb2026_deep_safety.py [weeks]"""
import math, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2026_man_separation as M

OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/deep_safety_2023.jsonl'
DT = 0.1
TIMES = (0.5, 1.0, 1.5, 2.0, 2.5)
COVERAGES = {'COVER_1_MAN': 1, 'COVER_2_MAN': 2, 'COVER_0_MAN': 1}
LATERAL_GO = 1.5          # yd/s toward the ball's side: he has started across
LATERAL_HOLD = 3          # ...for this many frames (0.3 s)
BREAK_SPEED = 3.0         # yd/s closing on the landing spot after the release: he has broken on it
DEEP_THROW = 15.0         # yd past the line where the ball lands: a deep throw
DEEP_ROUTES = ('GO', 'POST', 'CORNER', 'WHEEL')
FIELD_MIDDLE = 53.3 / 2.0  # yd across: the middle of the field


def main(weeks):
    sup = pd.read_csv(os.path.join(M.D, 'supplementary_data.csv'), low_memory=False)
    sup = sup[sup['team_coverage_type'].isin(COVERAGES)]
    meta = {(r.game_id, r.play_id): r for r in sup.itertuples()}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(M.D, 'train', 'input_2023_w%02d.csv' % w))
        after = {k: g for k, g in pd.read_csv(os.path.join(M.D, 'train', 'output_2023_w%02d.csv' % w)).groupby(
            ['game_id', 'play_id'])}
        for (gid, pid), p in df.groupby(['game_id', 'play_id'], sort=False):
            m = meta.get((gid, pid))
            if m is None:
                continue
            rows.extend(playRows(p, m, after.get((gid, pid))))
        print('week %d: %d deep men' % (w, len(rows)), flush=True)
    r = pd.DataFrame(rows)
    r.to_json(OUT, orient='records', lines=True)
    report(r)


def _first(cond, hold):
    """The first index from which `cond` holds for `hold` frames running, or None."""
    for j in range(len(cond) - hold + 1):
        if cond[j:j + hold].all():
            return j
    return None


def playRows(p, m, after=None):
    tg = M.track(p, 'Targeted Receiver')
    qb = M.track(p, 'Passer')
    if tg.empty or qb.empty or tg['frame_id'].iloc[0] != 1:
        return []
    sign = 1.0 if str(tg['play_direction'].iloc[0]) == 'right' else -1.0
    los = float(tg['absolute_yardline_number'].iloc[0])
    down = lambda x: (x - los) * sign
    frames = tg['frame_id'].to_numpy()
    n = len(frames)
    tx, ty = tg['x'].to_numpy(), tg['y'].to_numpy()
    ballY0 = float(qb['y'].iloc[0])
    landX, landY = float(tg['ball_land_x'].iloc[0]), float(tg['ball_land_y'].iloc[0])
    landDown = down(landX)
    defs = {}
    for nid, d in p[p['player_role'] == 'Defensive Coverage'].groupby('nfl_id'):
        d = d.set_index('frame_id').reindex(frames)
        if d['x'].isna().any():
            continue
        defs[nid] = d
    if not defs:
        return []
    # the targeted receiver's man, as the man-separation reference reads him
    hisMan = min(defs, key=lambda k: np.hypot(defs[k]['x'].to_numpy() - tx, defs[k]['y'].to_numpy() - ty)[M.MAN_FROM:].mean()
                 if n > M.MAN_FROM else 1e9)
    deep = sorted(defs, key=lambda k: -down(defs[k]['x'].to_numpy()).mean())[:COVERAGES[str(m.team_coverage_type)]]
    out = []
    ot = after[after['nfl_id'] == tg['nfl_id'].iloc[0]].sort_values('frame_id') if after is not None else None
    for nid in deep:
        d = defs[nid]
        dx, dy = d['x'].to_numpy(), d['y'].to_numpy()
        toward = 1.0 if landY >= dy[0] else -1.0          # across the field, toward where the ball lands
        give = np.gradient(down(dx), DT)
        across = np.gradient(dy, DT) * toward
        row = dict(route=str(m.route_of_targeted_receiver), res=str(m.pass_result), coverage=str(m.team_coverage_type),
                   pos=str(d['player_position'].iloc[0]), hisMan=bool(nid == hisMan), thrownAt=(n - 1) * DT,
                   landDown=float(landDown), deepThrow=bool(landDown >= DEEP_THROW),
                   depth0=float(down(dx[0])), depthThrow=float(down(dx[-1])),
                   acrossBall0=float((dy[0] - ballY0) * toward),     # + lined up on the ball's side of it
                   acrossMiddle0=float((dy[0] - FIELD_MIDDLE) * toward),   # ...and of the middle of the field
                   toLand0=float(abs(landY - dy[0])),
                   movedAcross=float((dy[-1] - dy[0]) * toward),      # by the release, toward the ball's side
                   toLandThrow=float(math.hypot(landX - dx[-1], landY - dy[-1])),
                   tgDepthThrow=float(down(tx[-1])), aboveTgThrow=float(down(dx[-1]) - down(tx[-1])))
        for at in TIMES:
            k = int(round(at / DT))
            if k < n:
                row['depth%.1f' % at] = float(down(dx[k]))
                row['give%.1f' % at] = float(give[k])
                row['across%.1f' % at] = float((dy[k] - dy[0]) * toward)
        go = _first(across > LATERAL_GO, LATERAL_HOLD)
        row['acrossAt'] = (go * DT - row['thrownAt']) if go is not None else None   # - before the release
        od = after[after['nfl_id'] == nid].sort_values('frame_id') if after is not None else None
        row['flagged'] = bool(od is not None and len(od) > 0)
        if row['flagged'] and ot is not None and len(ot) == len(od):
            bx = np.concatenate([dx[-2:], od['x'].to_numpy()])
            by = np.concatenate([dy[-2:], od['y'].to_numpy()])
            vx, vy = np.gradient(bx, DT), np.gradient(by, DT)
            lx, ly = landX - bx, landY - by
            ld = np.hypot(lx, ly)
            closing = (vx * lx + vy * ly) / np.maximum(ld, 1e-6)
            row['closingAtRelease'] = float(closing[1])          # already running at the landing spot as it leaves?
            row['closingPeak'] = float(closing[2:].max()) if len(closing) > 2 else None
            brk = _first(closing[2:] >= BREAK_SPEED, 2)
            row['breakAfter'] = (brk + 1) * DT if brk is not None else None   # output frame 1 is 0.1 s after release
            row['flight'] = len(od) * DT
            ex, ey = ot['x'].to_numpy()[-1], ot['y'].to_numpy()[-1]
            row['toTgCatch'] = float(math.hypot(ex - bx[-1], ey - by[-1]))
            row['toLandCatch'] = float(ld[-1])
            near = []
            for k2, g in after.groupby('nfl_id'):
                if k2 in defs and len(g) == len(ot):
                    g = g.sort_values('frame_id')
                    near.append((math.hypot(ex - g['x'].to_numpy()[-1], ey - g['y'].to_numpy()[-1]), k2))
            row['closestAtCatch'] = bool(near and min(near)[1] == nid)
        out.append(row)
    return out


def _q(s, f='%5.1f'):
    s = s.dropna()
    if len(s) < 5:
        return '    -            '
    q = np.percentile(s, [25, 50, 75])
    return (f + ' ' + f + ' ' + f) % tuple(q)


def report(r):
    print('\nNFL 2023, the deep man in man coverage (p25 p50 p75)')
    for cov in COVERAGES:
        g = r[r['coverage'] == cov]
        if g.empty:
            continue
        help_ = g[~g['hisMan']]
        print('\n%s: %d deep men on %d plays; the targeted receiver\'s own man %.0f%% of the time; positions %s' % (
            cov, len(g), g.drop_duplicates(['thrownAt', 'landDown']).shape[0], 100 * g['hisMan'].mean(),
            ', '.join('%s %.0f%%' % (k, 100 * v) for k, v in g['pos'].value_counts(normalize=True).head(4).items())))
        h = help_
        print('  not his man (%d):' % len(h))
        print('    at the snap   depth past the line %s | across from the ball (+ ball side) %s | from the middle %s | '
              'to the landing across %s' % (_q(h['depth0']), _q(h['acrossBall0']), _q(h['acrossMiddle0']), _q(h['toLand0'])))
        for at in TIMES:
            c = 'depth%.1f' % at
            if c in h:
                print('    %.1f s        depth %s | giving ground %s yd/s | moved toward the ball side %s'
                      % (at, _q(h[c]), _q(h['give%.1f' % at]), _q(h['across%.1f' % at])))
        print('    the release   at %s s | depth %s | above the target %s | moved toward the ball side %s | to the landing %s'
              % (_q(h['thrownAt'], '%4.2f'), _q(h['depthThrow']), _q(h['aboveTgThrow']), _q(h['movedAcross']),
                 _q(h['toLandThrow'])))
        st = h['acrossAt'].dropna()
        print('    starts across (%.1f yd/s) on %.0f%% of plays: from the release %s s (- before it)'
              % (LATERAL_GO, 100 * len(st) / max(1, len(h)), _q(st, '%5.2f')))
        for lab, sub in (('deep throws (lands %g+ yd past the line)' % DEEP_THROW, h[h['deepThrow']]),
                         ('deep routes (%s)' % '/'.join(DEEP_ROUTES), h[h['route'].isin(DEEP_ROUTES)]),
                         ('everything else', h[~h['deepThrow']])):
            f = sub[sub['flagged'] & sub['toTgCatch'].notna()]
            if len(sub) < 5:
                continue
            print('    %s: %d, flagged after the throw %d (%.0f%%)' % (lab, len(sub), len(f), 100 * len(f) / len(sub)))
            if len(f) >= 5:
                going = f['closingAtRelease'] >= BREAK_SPEED
                late = f[~going]
                print('      already running at the landing spot (%g+ yd/s) at the release %.0f%% | the rest break %s s '
                      'after it (%.0f%% do) | top closing speed %s yd/s'
                      % (BREAK_SPEED, 100 * going.mean(), _q(late['breakAfter'], '%4.2f'),
                         100 * late['breakAfter'].notna().mean(), _q(f['closingPeak'])))
                print('      to the target when it gets there %s | to the landing %s | closest defender %.0f%% | '
                      'flight %s s' % (_q(f['toTgCatch']), _q(f['toLandCatch']), 100 * f['closestAtCatch'].mean(),
                                       _q(f['flight'], '%4.2f')))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 19)))
