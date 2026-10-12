"""NFL dropbacks for the QB decision replay (owner, 2026-10-11: *"build the QB decision replay"*). NFL Big Data Bowl 2023
(2021 season, weeks 1-8: all 22 players, through the throw), licensed, local reference only.

One JSON line per dropback: the play (down, distance, the line, PFF coverage, play action, dropback type), how it
ended (the throw, a sack, a scramble) and when, the TARGET (parsed from the play-by-play's "pass ... to J.Name" and
matched to the offense on the field), and every player's path from the snap to END_PAD frames past that moment -- in
the sim's frame (`bdb_headon_cut.toSim`: x yards from the offense's own goal line, y across from the middle; then the
whole play is shifted so the ball sits at y = 0 at the snap, the engine's convention, with `hashY` the shift), as
[x, y, vx, vy, fx, fy] every 0.1 s, plus each player's PFF role, where he lined up and whom he blocked.
⚠️ NFL DATA: the output goes under `data/datasets/derived/` and is never committed.
Usage: python tools/nfl_reference/bdb_pass_states.py OUT [weeks]"""
import json, math, os, re, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from bdb_headon_cut import toSim

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'
END_PAD = 5                     # frames past the throw / sack / tuck: the ball out, the hit, the first stride
THROW_EVENTS = ('pass_forward', 'autoevent_passforward')
OTHER_ENDS = ('qb_sack', 'qb_strip_sack', 'run')
TARGET_RE = re.compile(r'pass (?:incomplete )?(?:short|deep) (?:left|right|middle) (?:to|intended for) ([A-Z][A-Za-z]*\.\s?[A-Za-z\'\-\. ]+?)(?=[ ,.(]|$)')


def _last(name):
    """'J.Reynolds' / 'A.St. Brown' -> ('j', 'st. brown')."""
    m = re.match(r'([A-Z])[A-Za-z]*\.\s?(.+)', name.strip())
    return (m.group(1).lower(), m.group(2).strip().lower()) if m else (None, None)


def main(out, weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'))
    plays = plays[plays['passResult'].isin(['C', 'I', 'IN', 'S', 'R'])]
    meta = {(r.gameId, r.playId): r for r in plays.itertuples()}
    players = pd.read_csv(os.path.join(D, 'players.csv'))
    info = {int(r.nflId): r for r in players.itertuples()}
    pff = pd.read_csv(os.path.join(D, 'pffScoutingData.csv'),
                      usecols=['gameId', 'playId', 'nflId', 'pff_role', 'pff_positionLinedUp', 'pff_nflIdBlockedPlayer'])
    pffBy = {k: g for k, g in pff.groupby(['gameId', 'playId'])}
    n = 0
    with open(out, 'w') as fh:
        for w in weeks:
            df = pd.read_csv(os.path.join(D, 'week%d.csv' % w))
            for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
                m = meta.get((gid, pid))
                if m is None or (gid, pid) not in pffBy:
                    continue
                ev = p[p['event'].notna()]
                snap = ev[ev['event'].isin(['ball_snap', 'autoevent_ballsnap'])]['frameId'].min()
                thr = ev[ev['event'].isin(THROW_EVENTS)]['frameId'].min()
                oth = ev[ev['event'].isin(OTHER_ENDS)]
                if pd.isna(snap):
                    continue
                if not pd.isna(thr):
                    endF, endEv = int(thr), 'throw'
                elif len(oth):
                    r0 = oth.sort_values('frameId').iloc[0]
                    endF, endEv = int(r0['frameId']), ('scramble' if r0['event'] == 'run' else 'sack')
                else:
                    continue
                snap = int(snap)
                left = str(p['playDirection'].iloc[0]) == 'left'
                # the ball where it was spotted, before the snap moves it toward the passer
                fb = p[(p['team'] == 'football') & (p['frameId'] <= snap)].sort_values('frameId')
                ball = fb.iloc[:1]
                if ball.empty:
                    continue
                b = toSim(float(ball['x'].iloc[0]), float(ball['y'].iloc[0]), 0.0, 0.0, float('nan'), left)
                los, hashY = b['x'], b['y']
                roles = {int(r.nflId): r for r in pffBy[(gid, pid)].itertuples()}
                ppl = p[p['nflId'].notna()]
                tgt = None
                mt = TARGET_RE.search(str(m.playDescription))
                if mt:
                    ini, last = _last(mt.group(1))
                    for nid in ppl['nflId'].unique():
                        r = roles.get(int(nid))
                        pi = info.get(int(nid))
                        if r is None or pi is None or r.pff_role not in ('Pass Route', 'Pass Block'):
                            continue
                        pi_ini, pi_last = str(pi.displayName).split(' ')[0][:1].lower(), ' '.join(str(pi.displayName).split(' ')[1:]).lower()
                        if pi_last == last and (ini is None or pi_ini == ini):
                            tgt = int(nid)
                            break
                tracks = []
                for nid, g in ppl.groupby('nflId'):
                    r = roles.get(int(nid))
                    if r is None:
                        continue
                    g = g.set_index('frameId')
                    rows, lastRow = [], None
                    for f in range(snap, endF + END_PAD + 1):
                        if f in g.index:
                            q = g.loc[f]
                            dr = float(q['dir']) if q['dir'] == q['dir'] else 0.0
                            s = toSim(float(q['x']), float(q['y']), dr, float(q['s']), float(q['o']), left)
                            lastRow = [round(s['x'], 2), round(s['y'] - hashY, 2), round(s['vx'], 2), round(s['vy'], 2),
                                       round(s['fx'], 3) if s['fx'] is not None else None,
                                       round(s['fy'], 3) if s['fy'] is not None else None]
                        if lastRow is None:
                            break
                        rows.append(lastRow)
                    if not rows:
                        continue
                    pi = info.get(int(nid))
                    blocked = r.pff_nflIdBlockedPlayer
                    tracks.append(dict(id=int(nid), role=str(r.pff_role), lined=str(r.pff_positionLinedUp),
                                       blocked=int(blocked) if blocked == blocked else None,
                                       pos=str(pi.officialPosition) if pi is not None else '',
                                       weight=int(pi.weight) if pi is not None and pi.weight == pi.weight else 0,
                                       name=str(pi.displayName) if pi is not None else '', path=rows))
                fh.write(json.dumps(dict(gameId=int(gid), playId=int(pid), week=w, down=int(m.down),
                                         ytg=int(m.yardsToGo), los=round(los, 2), hashY=round(hashY, 2),
                                         passResult=str(m.passResult), dropBack=str(m.dropBackType),
                                         playAction=bool(m.pff_playAction), coverage=str(m.pff_passCoverage),
                                         end=endEv, endAt=round((endF - snap) / 10.0, 1), target=tgt,
                                         tracks=tracks)) + '\n')
                n += 1
            print('week %d: %d plays so far' % (w, n), flush=True)


if __name__ == '__main__':
    main(sys.argv[1], [int(a) for a in sys.argv[2:]] or [1, 2])
