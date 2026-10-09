"""Build the Reach Map: a page that colors every spot around one man by how soon he can be there.

The page recomputes `forecast.reachTime` and `forecast.simulate(mode='best')` in the browser (a straight port, so the
sliders are live), and this script embeds the Python answer for one default man so the page can show the port agrees.
Body constants are read from the engine, not copied, so the page follows them.

Usage: python tools/forecast_map.py OUT.html   (run from the repo root)"""
import json, math, os, sys

sys.path.insert(0, os.getcwd())
import logging; logging.disable(logging.CRITICAL)
import field as _field
import field_state as FS
import forecast as F

HERE = os.path.dirname(os.path.abspath(__file__))

DEFAULT = dict(speedRating=85.0, agility=80.0, power=80.0, speedNow=7.0, reaction=0.22, within=1.0, face=0.0, hips='open',
               push=1.0)
CAREFUL = dict(DEFAULT, push=0.85)
# a backpedalling corner: hips square to his own goal line, held there by his job
HELD = dict(DEFAULT, speedNow=3.0, face=180.0, hips='held')
CHECK_GRID = dict(x0=-10.0, x1=22.0, y0=-14.0, y1=14.0, step=1.0)


def pythonGrids(d):
    top = _field.yardsPerSecond(d['speedRating'])
    fa = math.radians(d['face'])
    m = F.Mover(0.0, 0.0, d['speedNow'], 0.0, top=top, launch=FS.launchOf(d['agility'], d['power']),
                grip=FS.gripOf(d['agility']), reaction=d['reaction'], fx=math.cos(fa), fy=math.sin(fa),
                held=d['hips'] == 'held', turnRate=FS.turnRateOf(d['agility']), facingBack=FS.FACING_BACKWARD,
                facingLateral=FS.FACING_LATERAL, backLaunch=FS.BACKWARD_LAUNCH_SHARE,
                gripFade=FS.GRIP_SPEED_FADE if FS.GRIP_FADES_WITH_SPEED else 0.0, gripFadeFrom=FS.GRIP_FADE_FROM_YPS,
                gripFadeTo=FS.GRIP_FADE_TO_YPS, push=d['push'])
    g = CHECK_GRID
    fc, ref = [], []
    y = g['y0']
    while y <= g['y1'] + 1e-9:
        x = g['x0']
        while x <= g['x1'] + 1e-9:
            fc.append(round(F.reachTime(m, x, y, d['within'], hips=d['hips']), 4))
            r = F.simulate(m, x, y, d['within'], horizon=6.0, hips=d['hips'])
            ref.append(None if r is None else round(r, 4))
            x += g['step']
        y += g['step']
    return fc, ref


def main(out):
    checks = []
    for st in (DEFAULT, HELD, CAREFUL):
        fc, ref = pythonGrids(st)
        checks.append(dict(state=st, grid=CHECK_GRID, forecast=fc, reference=ref))
    data = dict(
        body=dict(speedFloor=_field.SPEED_FLOOR_YPS, speedCeil=_field.SPEED_CEIL_YPS,
                  gripFloor=FS.GRIP_FLOOR_YPSS, gripCeil=FS.GRIP_CEIL_YPSS,
                  launchFloor=FS.LAUNCH_FLOOR_YPSS, launchCeil=FS.LAUNCH_CEIL_YPSS,
                  burstAgility=FS.BURST_AGILITY_WEIGHT, burstPower=FS.BURST_POWER_WEIGHT,
                  reactionNeutral=FS.REACTION_SECONDS, step=F.STEP,
                  facingBack=FS.FACING_BACKWARD, facingLateral=FS.FACING_LATERAL,
                  backLaunch=FS.BACKWARD_LAUNCH_SHARE, turnDeg=FS.FACING_TURN_DEG, turnSwing=FS.FACING_TURN_SWING,
                  gripFade=FS.GRIP_SPEED_FADE if FS.GRIP_FADES_WITH_SPEED else 0.0, gripFadeFrom=FS.GRIP_FADE_FROM_YPS,
                  gripFadeTo=FS.GRIP_FADE_TO_YPS, safePush=FS.BALANCE_SAFE_SHARE),
        forecast=dict(brakeShares=list(F.BRAKE_SHARES), driveShares=list(F.DRIVE_SHARES),
                      laws=list(F.REFERENCE_LAWS)),
        checks=checks,
    )
    page = open(os.path.join(HERE, 'reach_map.html')).read().replace('__REACH_DATA__', json.dumps(data))
    open(out, 'w').write(page)
    print('wrote', out, '(%d check spots x %d players)' % (len(checks[0]['forecast']), len(checks)))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'reach_map_built.html')
