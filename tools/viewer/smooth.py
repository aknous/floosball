"""The presentation pass: a play's film smoothed for the eye, never for the record (2026-10-15; owner: *"a second pass
through the play after its all computed to smooth over things ... I'm thinking more for the end product when this makes
it to the UI and not just the visualizer"*).

The engine's result is the record -- who caught it, where he went down, in or out -- and the frames are where the
engine had everyone. This pass only changes how a track is DRAWN: wherever a player moved further between two frames than
his recorded speed allows (`snap_report.py` measures exactly that), the jump is spread over the frames around it -- a
forward pass that never steps further than the allowance and a backward pass that does the same from the other end,
averaged -- and no drawn point strays more than `MAX_OFF` from where the engine had him, so a catch, a tackle and a step
out of bounds still look like what they were. The engine's snaps should still be fixed where they are made; this is the
net under what is left. Playback interpolates between frames on curves (`page.html`'s `at`).
"""
import math

STRIDE = 9                       # values a player takes in a frame (`export.Tape.capture`)
TOL_YPS = 3.0                    # past his recorded speed before a move is a jump (as `snap_report.TOL_YPS`)
MAX_OFF = 0.6                    # yards a drawn point may stray from the engine's


def _clampStep(fromX, fromY, toX, toY, lim):
    dx, dy = toX - fromX, toY - fromY
    d = math.hypot(dx, dy)
    if d <= lim or d < 1e-9:
        return toX, toY
    return fromX + dx / d * lim, fromY + dy / d * lim


def smoothFrames(frames, clock, nSlots):
    """A copy of `frames` with each player's track eased where it jumps. Positions are in tenths of a yard, speeds too."""
    T = len(frames)
    if T < 3:
        return frames
    out = [list(f) for f in frames]
    for k in range(nSlots):
        o = k * STRIDE
        P = [(f[o] / 10.0, f[o + 1] / 10.0) for f in frames]
        V = [f[o + 3] / 10.0 for f in frames]
        lim = [0.0] + [(max(V[t - 1], V[t]) + TOL_YPS) * max(1e-3, clock[t] - clock[t - 1]) for t in range(1, T)]
        if all(math.hypot(P[t][0] - P[t - 1][0], P[t][1] - P[t - 1][1]) <= lim[t] for t in range(1, T)):
            continue                                       # nothing to ease
        F = [P[0]]
        for t in range(1, T):
            F.append(_clampStep(F[-1][0], F[-1][1], P[t][0], P[t][1], lim[t]))
        B = [P[-1]]
        for t in range(T - 2, -1, -1):
            B.append(_clampStep(B[-1][0], B[-1][1], P[t][0], P[t][1], lim[t + 1]))
        B.reverse()
        for t in range(T):
            x, y = 0.5 * (F[t][0] + B[t][0]), 0.5 * (F[t][1] + B[t][1])
            dx, dy = x - P[t][0], y - P[t][1]
            d = math.hypot(dx, dy)
            if d > MAX_OFF:
                x, y = P[t][0] + dx / d * MAX_OFF, P[t][1] + dy / d * MAX_OFF
            out[t][o], out[t][o + 1] = round(x * 10), round(y * 10)
    return out
