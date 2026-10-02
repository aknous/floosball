"""NFL Big Data Bowl 2022: field goals and extra points.

Reference only -- licensed competition data, outside version control. From the play table (all three seasons): make
rate by distance and how a kick misses (short, wide left / right, off an upright), and blocks. From tracking (one
season): the formation at the snap (each kicking-team man's depth and width, by depth rank), the operation (snap to
kick), the ball's speed along the ground just after the kick, the nearest defender to the ball at the kick, and where the
man who blocked one lined up. Usage: python tools/nfl_reference/bdb_fg.py [2018|2019|2020]"""
import csv, collections, math, os, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
KICK = {'field_goal_attempt', 'extra_point_attempt'}


def q(v, ps=(10, 50, 90)):
    v = sorted(v)
    if not v:
        return '-'
    return '  '.join('p%d %.2f' % (p, v[min(len(v) - 1, int(p / 100 * len(v)))]) for p in ps) + '  (n=%d)' % len(v)


def missKind(desc):
    d = desc or ''
    for k in ('Short', 'Wide Left', 'Wide Right', 'Hit Left Upright', 'Hit Right Upright', 'Hit Crossbar'):
        if k in d:
            return k
    return 'other'


def kickDistance(r):
    """The kick's distance: `kickLength`, or -- a blocked kick has none -- the line of scrimmage plus 17."""
    if r['kickLength'] not in ('', 'NA'):
        return int(r['kickLength'])
    try:
        n = int(r['yardlineNumber'])
    except ValueError:
        return None
    yte = 100 - n if r['yardlineSide'] == r['possessionTeam'] else n
    return yte + 17


def main(season='2018'):
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] in ('Field Goal', 'Extra Point')}
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    # ── the play table: makes and misses by distance ──
    band = collections.defaultdict(collections.Counter)
    for k, r in plays.items():
        res = r['specialTeamsResult']
        if res not in ('Kick Attempt Good', 'Kick Attempt No Good', 'Blocked Kick Attempt'):
            continue
        L = kickDistance(r)
        if r['specialTeamsPlayType'] == 'Extra Point':
            b = 'XP'
        elif L is None:
            continue
        else:
            b = '%d-%d' % (L // 5 * 5, L // 5 * 5 + 4) if L < 60 else '60+'
        c = band[b]
        c['n'] += 1
        if res == 'Kick Attempt Good':
            c['good'] += 1
        elif res == 'Blocked Kick Attempt':
            c['blocked'] += 1
        else:
            c[missKind(r['playDescription'])] += 1
    print('make rate and misses by distance (kickLength, from the line of scrimmage plus 17):')
    order = ['XP'] + sorted((b for b in band if b != 'XP'), key=lambda s: int(s.split('-')[0].rstrip('+')))
    for b in order:
        c = band[b]
        n = c['n']
        print('  %-6s n=%4d  good %5.1f%%  blocked %4.1f%%  short %4.1f%%  wideL %4.1f%%  wideR %4.1f%%  upright %4.1f%%' % (
            b, n, 100 * c['good'] / n, 100 * c['blocked'] / n, 100 * c['Short'] / n, 100 * c['Wide Left'] / n,
            100 * c['Wide Right'] / n, 100 * (c['Hit Left Upright'] + c['Hit Right Upright'] + c['Hit Crossbar']) / n))
    # ── tracking ──
    frames = collections.defaultdict(list)
    with open(os.path.join(D, 'tracking%s.csv' % season)) as fh:
        for r in csv.DictReader(fh):
            k = (r['gameId'], r['playId'])
            if k in plays:
                frames[k].append(r)
    op, ballSpeed, nearest = collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list)
    form = collections.defaultdict(lambda: collections.defaultdict(list))
    blockerAt = []
    toPosts = collections.defaultdict(list)
    deep = collections.defaultdict(list)
    push = collections.defaultdict(lambda: collections.defaultdict(list))
    dform = collections.defaultdict(lambda: collections.defaultdict(list))
    for k, rows in frames.items():
        g = games.get(k[0])
        if g is None:
            continue
        kind = 'XP' if plays[k]['specialTeamsPlayType'] == 'Extra Point' else 'FG'
        snapF = next((int(r['frameId']) for r in rows if r['event'] == 'ball_snap'), None)
        kickF = next((int(r['frameId']) for r in rows if r['event'] in KICK), None)
        if snapF is None or kickF is None or kickF <= snapF:
            continue
        op[kind].append((kickF - snapF) / 10.0)
        kicking = 'home' if g['homeTeamAbbr'] == plays[k]['possessionTeam'] else 'away'
        sign = 1.0 if rows[0]['playDirection'] == 'right' else -1.0
        byF = collections.defaultdict(list)
        for r in rows:
            byF[int(r['frameId'])].append(r)
        ball0 = next((r for r in byF[snapF] if r['team'] == 'football'), None)
        if ball0 is None:
            continue
        bx, by = float(ball0['x']), float(ball0['y'])
        men = sorted(((bx - float(r['x'])) * sign, abs(float(r['y']) - by)) for r in byF[snapF] if r['team'] == kicking)
        if len(men) == 11:
            for i, (d, w) in enumerate(men):
                form[kind][i].append((d, w))
        # the push: at the kick, how far behind the line the kicking team's five nearest the ball are, and how far past
        # it the defense's six nearest the ball are (positive = into the kicking team's backfield, both)
        snapMen = sorted((r for r in byF[snapF] if r['team'] not in ('football',)),
                         key=lambda r: math.hypot(float(r['x']) - bx, float(r['y']) - by))
        kIds = [r['nflId'] for r in snapMen if r['team'] == kicking][:5]
        dIds = [r['nflId'] for r in snapMen if r['team'] != kicking][:6]
        atKick = {r['nflId']: r for r in byF[kickF]}
        for nid in kIds:
            if nid in atKick:
                push[kind]['line'].append((bx - float(atKick[nid]['x'])) * sign)
        # the edge: a defender lined up four yards or more outside the ball, and how near the ball he is at the kick
        ballK = next((r for r in byF[kickF] if r['team'] == 'football'), None)
        if ballK is not None:
            for r in byF[snapF]:
                if r['team'] in (kicking, 'football') or abs(float(r['y']) - by) < 4.0:
                    continue
                if (float(r['x']) - bx) * sign > 3.0 or r['nflId'] not in atKick:
                    continue                              # off the line: not a rusher
                e = atKick[r['nflId']]
                push[kind]['edge'].append(math.hypot(float(e['x']) - float(ballK['x']), float(e['y']) - float(ballK['y'])))
        # wedged or face to face: each interior rusher against the nearest of the kicking team's interior at the kick --
        # how far past him (positive = deeper into the backfield than he is) and how far to the side
        kAt = [atKick[nid] for nid in kIds if nid in atKick]
        for nid in dIds:
            if nid not in atKick or not kAt:
                continue
            r = atKick[nid]
            m = min(kAt, key=lambda o: math.hypot(float(o['x']) - float(r['x']), float(o['y']) - float(r['y'])))
            push[kind]['vsDepth'].append((float(m['x']) - float(r['x'])) * sign)
            push[kind]['vsSide'].append(abs(float(m['y']) - float(r['y'])))
            push[kind]['vsGap'].append(math.hypot(float(m['x']) - float(r['x']), float(m['y']) - float(r['y'])))
        pens = [(bx - float(atKick[nid]['x'])) * sign for nid in dIds if nid in atKick]
        if pens:
            push[kind]['rush'].extend(pens)
            push[kind]['deepest'].append(max(pens))
        # the defense at the snap: depth off the ball (positive = their side) and width, sorted by width
        dmen = sorted(((float(r['x']) - bx) * sign, abs(float(r['y']) - by)) for r in byF[snapF]
                      if r['team'] not in (kicking, 'football'))
        if len(dmen) == 11:
            deep[kind].append(sum(1 for d, w in dmen if d > 5.0))
            for i, (d, w) in enumerate(sorted((m for m in dmen if m[0] <= 5.0), key=lambda m: m[1])):
                dform[kind][i].append((d, w))
        # the ball along the ground from the kick to 0.5 s after it
        bk = next((r for r in byF[kickF] if r['team'] == 'football'), None)
        b5 = next((r for r in byF.get(kickF + 5, []) if r['team'] == 'football'), None)
        if bk is not None and b5 is not None:
            ballSpeed[kind].append(math.hypot(float(b5['x']) - float(bk['x']), float(b5['y']) - float(bk['y'])) / 0.5)
            kx, ky = float(bk['x']), float(bk['y'])
            ds = [math.hypot(float(r['x']) - kx, float(r['y']) - ky) for r in byF[kickF]
                  if r['team'] not in (kicking, 'football')]
            if ds:
                nearest[kind].append(min(ds))
        # how long it takes to reach the posts (the end line): the average speed over the flight, against the speed
        # off the foot, is what says how much the air takes out of it
        L = kickDistance(plays[k])
        endX = bx + sign * (L - 7.0) if L else None          # the hold is 7 yards back: the posts are L - 7 past the ball
        if L and plays[k]['specialTeamsResult'] == 'Kick Attempt Good' and bk is not None:
            for f in range(kickF + 1, kickF + 60):
                bf = next((r for r in byF.get(f, []) if r['team'] == 'football'), None)
                if bf is None:
                    break
                if (float(bf['x']) - endX) * sign >= 0.0:
                    toPosts[(L // 10 * 10)].append(((f - kickF) / 10.0, L, ballSpeed[kind][-1] if ballSpeed[kind] else None))
                    break
        blk = plays[k]['kickBlockerId']
        if blk not in ('', 'NA'):
            at = next((r for r in byF[snapF] if r['nflId'] == blk), None)
            atK = next((r for r in byF[kickF] if r['nflId'] == blk), None)
            if at is not None and atK is not None and bk is not None:
                # at the kick: how far past the line he is (positive = into the kicking team's backfield), and how far
                # from the ball as it is struck
                pen = (bx - float(atK['x'])) * sign
                gap = math.hypot(float(atK['x']) - float(bk['x']), float(atK['y']) - float(bk['y']))
                blockerAt.append(((float(at['x']) - bx) * sign, abs(float(at['y']) - by), kind, pen, gap))
    for kind in ('FG', 'XP'):
        print('%s operation, snap to kick: %s' % (kind, q(op[kind])))
        print('%s ball speed along the ground, first 0.5 s (yd/s): %s' % (kind, q(ballSpeed[kind])))
        print('%s nearest defender to the ball at the kick: %s' % (kind, q(nearest[kind])))
        print('%s formation at the snap, by depth rank:' % kind)
        for i in sorted(form[kind]):
            v = form[kind][i]
            print('    #%2d depth p50 %5.1f  width p50 %5.1f  (width p10 %4.1f p90 %4.1f)' % (
                i, st.median(d for d, w in v), st.median(w for d, w in v),
                sorted(w for d, w in v)[len(v) // 10], sorted(w for d, w in v)[9 * len(v) // 10]))
    for kind in ('FG', 'XP'):
        print('%s at the kick: kicking line behind the LOS %s' % (kind, q(push[kind]['line'], (10, 25, 50, 75, 90))))
        print('%s at the kick: interior rushers past the LOS %s' % (kind, q(push[kind]['rush'], (10, 25, 50, 75, 90))))
        print('%s at the kick: deepest interior rusher past the LOS %s' % (kind, q(push[kind]['deepest'], (10, 25, 50, 75, 90))))
        print('%s at the kick: edge men (4+ wide at the snap) from the ball %s' % (kind, q(push[kind]['edge'], (10, 25, 50, 75, 90))))
        print('%s at the kick: interior rusher vs nearest protector, depth past him %s' % (kind, q(push[kind]['vsDepth'], (10, 25, 50, 75, 90))))
        print('%s at the kick: interior rusher vs nearest protector, to the side %s' % (kind, q(push[kind]['vsSide'], (10, 25, 50, 75, 90))))
        print('%s at the kick: interior rusher vs nearest protector, apart %s' % (kind, q(push[kind]['vsGap'], (10, 25, 50, 75, 90))))
    for kind in ('FG', 'XP'):
        c = collections.Counter(deep[kind])
        print('%s defense: men deeper than 5 yards %s' % (kind, dict(sorted(c.items()))))
        print('%s defense near the line, by width (depth / width):' % kind)
        for i in sorted(dform[kind]):
            v = dform[kind][i]
            if len(v) >= len(deep[kind]) // 3:
                print('    #%2d depth p50 %4.1f  width p50 %4.1f  (n=%d)' % (
                    i, st.median(d for d, w in v), st.median(w for d, w in v), len(v)))
    print('made kicks, kick to the posts (flight from the hold, 7 yards behind the line):')
    for b in sorted(toPosts):
        v = toPosts[b]
        T = [t for t, L, s in v]
        avg = [(L - 7.0 + 7.0) / t for t, L, s in v if t > 0]      # from the hold spot to the posts is L yards
        foot = [s for t, L, s in v if s]
        print('    %2d-%2d yd: time p50 %.2f s   average speed p50 %.1f yd/s   speed off the foot p50 %.1f   (n=%d)' % (
            b, b + 9, st.median(T), st.median(avg), st.median(foot) if foot else 0.0, len(v)))
    print('blockers: at the snap (depth off the ball, width) -> at the kick (past the line, from the ball):')
    for d, w, kind, pen, gap in sorted(blockerAt, key=lambda t: t[1]):
        print('    %s  snap depth %4.1f width %4.1f  ->  kick: %4.1f past the line, %4.1f from the ball' % (
            kind, d, w, pen, gap))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '2018')
