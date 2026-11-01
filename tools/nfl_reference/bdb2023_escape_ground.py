"""The ground an NFL passer had when he left the pocket, read with the sim's own read (`field_state.Passer._escapeLane`) --
Big Data Bowl 2023 (licensed, local reference only).

Every player is placed on a sim field at his tracked spot, speed and facing, all at the league-average rating, so what
is measured is the picture rather than anybody's legs. A rusher within `ENGAGED_YARDS` of a pass blocker counts as
engaged (a body in the way, not a man closing). The man he feels is the nearest free rusher (the nearest rusher, when all are held). Three moments, no play
action, no penalties:
  escaped  -- `dropBackType` SCRAMBLE*, at the escape `bdb_escape.py` finds (speed over 3 yd/s for 0.3 s, behind the
              line, after the drop), and `LEAD` frames before it, when he decided;
  threw    -- TRADITIONAL dropbacks that ended in a pass, `LEAD` frames before it was thrown;
  sacked   -- TRADITIONAL dropbacks that ended in a sack, 0.5 s before it.
Usage: [ESC_LEAD=frames] python tools/nfl_reference/bdb2023_escape_ground.py [weeks]   (run from the repo root)"""
import collections, csv, glob, math, os, re, statistics as st, sys
sys.path.insert(0, os.getcwd())
import logging
logging.disable(logging.CRITICAL)
import field_state as FS

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'
ENGAGED_YARDS = 1.3
LEAD = int(os.environ.get('ESC_LEAD', '3'))   # frames (0.1 s) before the moment: when he decided
LOS_SIM = 40.0


def _vec(s, deg):
    return s * math.sin(math.radians(deg)), s * math.cos(math.radians(deg))


def ground(frame, qbId, rl, los, by, right):
    """The sim's escape read on one tracked frame: (yards, the felt rusher's distance), or None."""
    s = 1.0 if right else -1.0
    f = FS.FieldState(lineOfScrimmage=LOS_SIM, hashY=s * (by - FS.FIELD_HALF_WIDTH)).align()
    offs = [a for a in f.side(FS.OFFENSE) if a.slot != 'qb']
    defs = list(f.side(FS.DEFENSE))
    q = frame.get(qbId)
    if q is None:
        return None
    placed = {}
    for n, r in frame.items():
        if n == qbId or r.get('team') == 'football':
            continue
        role = rl.get(n)
        if role is None:
            continue
        pool = defs if role.startswith('Pass Rush') or role == 'Coverage' else offs
        if not pool:
            continue
        a = pool.pop()
        placed[n] = (a, role)
    qa = f.get('qb')
    for n, r in list(frame.items()):
        if n == qbId:
            a = qa
        elif n in placed:
            a = placed[n][0]
        else:
            continue
        x, y = float(r['x']), float(r['y'])
        a.x, a.y = LOS_SIM + (x - los) * s, (y - by) * s
        vx, vy = _vec(float(r['s']), float(r['dir']) if r['dir'] not in ('', 'NA') else 0.0)
        a.vxs, a.vys = vx * s, vy * s
        a.currentSpeed = float(r['s'])
        if r.get('o') not in (None, '', 'NA'):
            fx, fy = _vec(1.0, float(r['o']))
            a.fx, a.fy = fx * s, fy * s
        a.engagedWith = None
    for a in [a for a in defs] + [a for a in offs]:      # the unused stand-ins leave the field
        f.actors.pop(a.slot, None)
    blockers = [a for n, (a, role) in placed.items() if role == 'Pass Block']
    free, rush = [], []
    for n, (a, role) in placed.items():
        if role != 'Pass Rush':
            continue
        rush.append(a)
        b = min(blockers, key=lambda b: math.hypot(b.x - a.x, b.y - a.y), default=None)
        if b is not None and math.hypot(b.x - a.x, b.y - a.y) <= ENGAGED_YARDS:
            a.engagedWith, b.engagedWith = b.slot, a.slot
        else:
            free.append(a)
    if not rush:
        return None
    # the man he feels only says which side the read looks at first (it looks both ways): the nearest free rusher, or
    # with every rusher held, the nearest of them -- a pocket closing on him through its blocks
    d = min(free or rush, key=lambda m: math.hypot(m.x - qa.x, m.y - qa.y))
    yards = FS.Passer()._escapeLane(qa, f, d)[0]
    return yards, math.hypot(d.x - qa.x, d.y - qa.y)


def main(weeks=8):
    kind = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if r['pff_playAction'] != '0' or r['foulName1'] not in ('', 'NA'):
            continue
        if r['dropBackType'].startswith('SCRAMBLE'):
            kind[(r['gameId'], r['playId'])] = 'escaped'
        elif r['dropBackType'] == 'TRADITIONAL' and r['passResult'] in ('C', 'I', 'IN'):
            kind[(r['gameId'], r['playId'])] = 'threw'
        elif r['dropBackType'] == 'TRADITIONAL' and r['passResult'] == 'S':
            kind[(r['gameId'], r['playId'])] = 'sacked'
    role = collections.defaultdict(dict)
    for r in csv.DictReader(open(os.path.join(D, 'pffScoutingData.csv'))):
        k = (r['gameId'], r['playId'])
        if k in kind:
            role[k][r['nflId']] = r['pff_role']
    out = collections.defaultdict(list)
    files = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in files[:weeks]:
        cur, rows = None, []

        def flush(k, rows):
            if k is None or k not in kind:
                return
            ev = {}
            fr = collections.defaultdict(dict)
            for r in rows:
                fr[int(r['frameId'])][r['nflId']] = r
                if r['event'] not in ('', 'None', 'NA'):
                    ev.setdefault(r['event'], int(r['frameId']))
            snap = ev.get('ball_snap', ev.get('autoevent_ballsnap'))
            ball = next((r for r in rows if snap is not None and int(r['frameId']) == snap and r['team'] == 'football'), None)
            rl = role.get(k, {})
            qb = next((n for n, x in rl.items() if x == 'Pass'), None)
            if snap is None or ball is None or qb is None:
                return
            right = rows[0]['playDirection'] == 'right'
            los, by = float(ball['x']), float(ball['y'])
            depth = lambda x: (los - x) if right else (x - los)
            at = None
            if kind[k] == 'escaped':
                q0 = fr[snap].get(qb)
                if q0 is None:
                    return
                d0 = depth(float(q0['x']))
                for f in sorted(g for g in fr if g >= snap):
                    qq = fr[f].get(qb)
                    if qq is None or depth(float(qq['x'])) < d0 + 1.5 and (f - snap) < 10:
                        continue
                    if depth(float(qq['x'])) <= 0.0:
                        break
                    if all(fr[g].get(qb) is not None and float(fr[g][qb]['s']) > 3.0 for g in range(f, f + 4)):
                        at = f - LEAD
                        break
            elif kind[k] == 'threw':
                pf = ev.get('pass_forward', ev.get('autoevent_passforward'))
                at = pf - LEAD if pf is not None else None
            else:
                sk = ev.get('qb_sack', ev.get('qb_strip_sack'))
                at = sk - 5 if sk is not None else None
            if at is None or at not in fr or at <= snap:
                return
            g = ground(fr[at], qb, rl, los, by, right)
            if g is not None:
                out[kind[k]].append((g[0], g[1], (at - snap) / 10.0))

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, rows)
                cur, rows = k, []
            rows.append(r)
        flush(cur, rows)
    bar = FS.Passer()._escapeBar(type('A', (), {'speed': 80.0, 'agility': 80.0, 'flair': 80.0})())
    print('the sim\'s escape bar for an average passer (80s): %.1f yd' % bar)
    for k in ('escaped', 'threw', 'sacked'):
        v = out[k]
        if not v:
            continue
        g = sorted(x[0] for x in v)
        p = lambda q: g[min(len(g) - 1, int(q * len(g)))]
        print('%-8s n %4d | ground p10 %.1f p25 %.1f p50 %.1f p75 %.1f p90 %.1f yd | >= bar %d%% | nearest rusher p50 %.1f yd | at %.1f s' % (
            k, len(v), p(0.1), p(0.25), p(0.5), p(0.75), p(0.9), 100 * sum(x >= bar for x in g) // len(g),
            st.median(x[1] for x in v), st.median(x[2] for x in v)))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8)
