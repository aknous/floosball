"""One real-league physical game with every field simulation taped, joined to the game's own play-by-play.

    .venv/bin/python tools/viewer/film/capture.py SEED out.json        (from the repo root; inline physics, ~1 minute)

Each run and pass play's inputs are kept beside it in out.json.inputs/, so `refilm.py` can film that play again after an
engine fix without replaying the game."""
import sys, os, asyncio, random, json, time
ROOT = os.getcwd(); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, 'tools')); sys.path.insert(0, os.path.join(ROOT, 'tools', 'viewer'))
if __name__ == '__main__':
    os.environ['FLOOS_PHYSICS_WORKERS'] = '0'
    os.environ['FLOOS_PHYSICAL_RESOLVER'] = '1'
    import parity_check as PCK
    teams = PCK._load(os.path.join(ROOT, 'data', 'floosball.db'))
    import floosball_game as FG, physics_worker as PW, initiative as I
    import export as EX
    from managers.timingManager import TimingManager, TimingMode
    from game_rules import GameRules
    I.FILM_AFTER_WHISTLE = EX.AFTER_WHISTLE_SECONDS
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    rng = random.Random(seed)
    home, away = rng.sample(teams, 2)
    g = FG.Game(home, away, gameRules=GameRules(), timingManager=TimingManager(TimingMode.FAST)); g.id = 9100 + seed
    tapes = []
    # ⚠️ THE BOX SCORE AS THE GAME GOES (owner, 2026-10-27: *"in the viewer, it would be nice to see player stats as the game
    # is played"*): every player's game line, from the engine's own stat tracker, the moment each play goes into the feed
    # -- after it is resolved and credited -- so the page shows what the box score said after that play.
    STATS = {}
    def statLine(pl):
        s_ = getattr(pl, 'gameStatsDict', None) or {}
        pa, ru, rc = s_.get('passing') or {}, s_.get('rushing') or {}, s_.get('receiving') or {}
        df, kk = s_.get('defense') or {}, s_.get('kicking') or {}
        v = [pa.get('comp', 0), pa.get('att', 0), pa.get('yards', 0), pa.get('tds', 0), pa.get('ints', 0),
             ru.get('carries', 0), ru.get('yards', 0), ru.get('tds', 0),
             rc.get('receptions', 0), rc.get('targets', 0), rc.get('yards', 0), rc.get('tds', 0),
             df.get('tackles', 0), df.get('sacks', 0), df.get('ints', 0),
             kk.get('fgs', 0), kk.get('fgAtt', 0), kk.get('xps', 0), kk.get('xpAtt', 0),
             # his fantasy points so far, the engine's own (`stat_tracker.add_fantasy_points`), for the film's +FP toasts
             s_.get('fantasyPoints', 0)]
        return [int(round(float(x or 0))) for x in v]
    def snapshot():
        return {t.abbr: {pl.name: statLine(pl) for pl in t.rosterDict.values() if pl is not None} for t in (home, away)}
    class FeedList(list):
        def insert(self, i, item):
            super().insert(i, item)
            pl = item.get('play') if isinstance(item, dict) else None
            if pl is not None:
                STATS[id(pl)] = snapshot()
    g.gameFeed = FeedList()
    orig = PW._run
    def run(module, name, s, args, kw):
        tape = EX.Tape(); EX._TAPE[0] = tape
        import pickle, copy as _cp
        try:
            _inputs = pickle.dumps((module, name, s, args, kw))
        except Exception as _e:
            _inputs = None
        t0 = time.perf_counter()
        try:
            r = orig(module, name, s, args, kw)
        finally:
            EX._TAPE[0] = None
        dt = time.perf_counter() - t0
        if tape.field is not None:
            p = g.play
            d = tape.payload({'kind': name})
            d['sides'] = {s: v.get('side') for s, v in (d.get('info') or {}).items()}
            d.pop('perception', None); d.pop('info', None)
            d['playNumber'] = getattr(p, 'playNumber', None)
            d['_pid'] = id(p)
            off = getattr(getattr(p, 'offense', None), 'rosterDict', None) or {}
            dfn = getattr(getattr(p, 'defense', None), 'rosterDict', None) or {}
            names = {}
            if name in ('resolve', 'resolveRun'):
                for sl in ('qb', 'rb', 'wr1', 'wr2', 'te'):
                    if off.get(sl) is not None: names[sl] = off[sl].name
                for fs, rs in {'s': 'qb', 'lb': 'rb', 'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te'}.items():
                    if dfn.get(rs) is not None: names[fs] = dfn[rs].name
            else:
                # ⚠️ A KICK NAMES BOTH UNITS (owner, 2026-11-23: *"on kickoffs, the only named player is the kicker. the
                # receiver is not a named player"*). Each unit's six men are on the field (`roles`: field slot -> roster
                # slot, the returner `pr` among them); which team each unit is comes from the units themselves
                # (`live_field.teamUnit` 'abbr') -- the opening kickoff has no play to ask
                byAbbr = {t.abbr: t for t in (home, away)}
                units = [a for a in args if isinstance(a, dict) and a.get('abbr') in byAbbr][:2]
                roles = (r or {}).get('roles') if isinstance(r, dict) else None
                sides = d.get('sides') or {}
                if len(units) == 2 and roles:
                    kicker = 'k' if 'k' in roles else 'p'
                    kickSide = sides.get(kicker)
                    for sl, rs in roles.items():
                        if not rs:
                            continue
                        unit = units[0] if sides.get(sl) == kickSide else units[1]
                        pl = byAbbr[unit['abbr']].rosterDict.get(rs)
                        if pl is not None:
                            names[sl] = pl.name
                elif off.get('k') is not None:
                    for sl in ('k', 'p'):
                        names[sl] = off['k'].name
            d['names'] = names
            d['offense'] = getattr(getattr(p, 'offense', None), 'abbr', None)
            d['secs'] = round(dt, 3)
            if _inputs is not None and name in ('resolveRun', 'resolve'):
                os.makedirs(sys.argv[2] + '.inputs', exist_ok=True)
                open(os.path.join(sys.argv[2] + '.inputs', '%d.pkl' % len(tapes)), 'wb').write(_inputs)
            d['_idx'] = len(tapes)
            tapes.append(d)
        return r
    PW._run = run
    asyncio.run(g.playGame())
    feed = []
    for e in reversed(g.gameFeed):
        pl = e.get('play') if isinstance(e, dict) else None
        if pl is None or not hasattr(pl, 'playText'):
            continue
        feed.append({'_pid': id(pl), 'playNumber': getattr(pl, 'playNumber', 0), 'quarter': getattr(pl, 'quarter', 0),
                     'timeRemaining': getattr(pl, 'timeRemaining', ''), 'down': getattr(pl, 'down', 0),
                     'distance': getattr(pl, 'yardsTo1st', 0), 'toGo': getattr(pl, 'trueToGo', None),
                     'yardLine': getattr(pl, 'yardLine', ''),
                     'yardsToEndzone': getattr(pl, 'yardsToEndzone', None),
                     'playType': getattr(getattr(pl, 'playType', None), 'name', ''), 'yardsGained': getattr(pl, 'yardage', 0),
                     'text': getattr(pl, 'playText', ''),
                     'playResult': pl.playResult.value if getattr(pl, 'playResult', None) else None,
                     'isTouchdown': bool(getattr(pl, 'isTd', False)),
                     'isTurnover': bool(getattr(pl, 'isFumbleLost', False) or getattr(pl, 'isInterception', False)),
                     'home': getattr(pl, 'homeTeamScore', None), 'away': getattr(pl, 'awayTeamScore', None),
                     'offense': getattr(getattr(pl, 'offense', None), 'abbr', ''),
                     'names': (g._involvedPlayerNames(pl) if hasattr(g, '_involvedPlayerNames') else []),
                     'stats': STATS.get(id(pl))})
    import roster as RO
    out = {'home': {'abbr': home.abbr, 'name': home.name, 'city': getattr(home, 'city', ''), 'color': home.color,
                     'secondaryColor': getattr(home, 'secondaryColor', None), 'tertiaryColor': getattr(home, 'tertiaryColor', None)},
           'away': {'abbr': away.abbr, 'name': away.name, 'city': getattr(away, 'city', ''), 'color': away.color,
                     'secondaryColor': getattr(away, 'secondaryColor', None), 'tertiaryColor': getattr(away, 'tertiaryColor', None)},
           'final': [g.homeScore, g.awayScore], 'tapes': tapes, 'feed': feed}
    out['home']['roster'], out['away']['roster'] = RO.rosterOf(home), RO.rosterOf(away)   # the players panel and name tags
    json.dump(out, open(os.path.join(sys.argv[2]), 'w'))
    print('%s %d - %d %s | %d tapes, %d feed plays, %.0f KB' % (home.abbr, g.homeScore, g.awayScore, away.abbr, len(tapes), len(feed),
                                                              os.path.getsize(sys.argv[2]) / 1024))
