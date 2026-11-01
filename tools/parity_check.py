"""The real league under each resolver, the same matchups (2026-10-20, the physical resolver in the live game).

Light games play synthetic teams; this plays the league's own teams, loaded from a COPY of a league database the way the
app loads them (`TeamManager` -> `PlayerManager` -> `assignPlayersToTeams`), so the two resolvers can be compared on what
the live sim would actually field: who wins, the scoring, the box score, fantasy points by position, and the kicks.
One resolver per process (`physical` installs `physical_resolver` for every game, `legacy` keeps the game's own), the same seed and
the same list of matchups, each written to JSON; `--compare` reads two and prints them side by side.
With `--rows ROWS.json` (physical only) it also writes every snap the way light games do (`light_game.recordRows`), so
`light_game.py --report ROWS.json ...` reads the real league's play-by-play: scrambles, sacks, screens, the incompletion mix.
Usage: python tools/parity_check.py physical|legacy GAMES SEED OUT.json [source.db] [--rows ROWS.json]
       python tools/parity_check.py --compare A.json B.json"""
import asyncio
import json
import os
import random
import shutil
import statistics as st
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(src):
    dst = tempfile.mkdtemp(prefix='parity_')
    shutil.copy(src, os.path.join(dst, 'floosball.db'))
    os.environ['DATABASE_DIR'] = dst
    sys.path.insert(0, ROOT)
    import logging
    logging.disable(logging.WARNING)
    from database.connection import init_db
    init_db()
    from managers.teamManager import TeamManager
    from managers.playerManager import PlayerManager

    class Services:
        def __init__(self):
            self.s = {}

        def getService(self, name):
            return self.s.get(name)
    sv = Services()
    tm = TeamManager(sv)
    sv.s['team_manager'] = tm
    pm = PlayerManager(sv)
    sv.s['player_manager'] = pm
    assert tm._loadTeamsFromDatabase()
    assert pm._loadPlayersFromDatabase()
    pm.assignPlayersToTeams()
    teams = [t for t in tm.teams if all(t.rosterDict.get(s) is not None for s in ('qb', 'rb', 'wr1', 'wr2', 'te', 'k'))]
    for t in teams:
        try:
            t.updateRating()
        except Exception:
            pass
    return teams


SLOTS = ('qb', 'rb', 'wr1', 'wr2', 'te', 'k')


def play(arm, games, seed, out, src, rowsOut=None):
    teams = _load(src)
    import floosball_game as FG
    import light_game as LG
    import play_resolver as PR
    from playcall_nfl_check import GameRules, TimingManager, TimingMode
    if arm == 'physical':
        LG._install(seed)
    else:
        PR.use('legacy')
    rng = random.Random(seed)
    rows = []
    snaps, current = [], {'game': None}
    original = LG.recordRows(snaps, current) if rowsOut else None
    if rowsOut:
        LG._KICK_ROWS.clear()
    for gi in range(games):
        current['game'] = gi
        home, away = rng.sample(teams, 2)
        random.seed(seed * 1000 + gi)
        import numpy as np
        np.random.seed(seed * 1000 + gi)
        g = FG.Game(home, away, gameRules=GameRules(), timingManager=TimingManager(TimingMode.FAST))
        g.id = gi
        asyncio.run(asyncio.wait_for(g.playGame(), timeout=900))
        sides = []
        for team, opp in ((home, away), (away, home)):
            fp = {s: float((team.rosterDict[s].gameStatsDict or {}).get('fantasyPoints', 0) or 0) for s in SLOTS}
            d = opp.gameDefenseStats
            k = team.rosterDict['k'].gameStatsDict.get('kicking', {})
            qbs = team.rosterDict['qb'].gameStatsDict.get('passing', {})
            carries = sum((team.rosterDict[s].gameStatsDict.get('rushing', {}) or {}).get('carries', 0) for s in SLOTS)
            sides.append({'att': qbs.get('att', 0), 'comp': qbs.get('comp', 0), 'carries': carries,
                          'team': team.name, 'rating': getattr(team, 'overallRating', 0), 'elo': getattr(team, 'elo', 1500),
                          'fp': fp, 'passYds': d.get('passYardsAlwd', 0), 'runYds': d.get('runYardsAlwd', 0),
                          'sacked': d.get('sacks', 0), 'ints': d.get('ints', 0),
                          'fgAtt': k.get('fgAtt', 0), 'fgs': k.get('fgs', 0)})
        rows.append({'home': sides[0], 'away': sides[1], 'hs': g.homeScore, 'as': g.awayScore, 'plays': g.totalPlays})
        print('  game %d/%d: %s %d - %d %s' % (gi + 1, games, home.abbr, g.homeScore, g.awayScore, away.abbr), file=sys.stderr)
    json.dump(rows, open(out, 'w'))
    if rowsOut:
        FG.Game.playCaller = original
        json.dump(snaps + list(LG._KICK_ROWS), open(rowsOut, 'w'))


def summary(rows):
    fav, favElo, pts, team = [], [], [], []
    fp = {s: [] for s in SLOTS}
    for r in rows:
        h, a = r['home'], r['away']
        pts.append(r['hs'] + r['as'])
        for gap, keep in ((h['rating'] - a['rating'], fav), (h['elo'] - a['elo'], favElo)):
            if gap:
                keep.append((abs(gap), (r['hs'] > r['as']) == (gap > 0) and r['hs'] != r['as']))
        for s in (h, a):
            team.append(s)
            for slot in SLOTS:
                fp[slot].append(s['fp'][slot])
    big = [f for f in fav if f[0] >= 4]
    out = {'games': len(rows), 'points': st.mean(pts), 'one score (<=8)': 100 * sum(abs(r['hs'] - r['as']) <= 8 for r in rows) / len(rows),
           'higher-rated team won %': 100 * sum(f[1] for f in fav) / max(1, len(fav)),
           '...rating gap 4+ %': 100 * sum(f[1] for f in big) / max(1, len(big)),
           'higher-ELO team won %': 100 * sum(f[1] for f in favElo) / max(1, len(favElo)),
           'pass yds / team-game': st.mean(t['passYds'] for t in team), 'rush yds / team-game': st.mean(t['runYds'] for t in team),
           'sacks / team-game': st.mean(t['sacked'] for t in team), 'ints / team-game': st.mean(t['ints'] for t in team),
           'FG made %': 100 * sum(t['fgs'] for t in team) / max(1, sum(t['fgAtt'] for t in team))}
    if team and 'att' in team[0]:
        out['plays / game'] = st.mean(r.get('plays', 0) for r in rows)
        out['pass att / team-game'] = st.mean(t['att'] for t in team)
        out['completion %'] = 100 * sum(t['comp'] for t in team) / max(1, sum(t['att'] for t in team))
        out['yds / attempt'] = sum(t['passYds'] for t in team) / max(1, sum(t['att'] for t in team))
        out['carries / team-game'] = st.mean(t['carries'] for t in team)
        out['yds / carry'] = sum(t['runYds'] for t in team) / max(1, sum(t['carries'] for t in team))
    for slot in SLOTS:
        out['FP %s' % slot] = st.mean(fp[slot])
    return out


if __name__ == '__main__':
    if sys.argv[1] == '--compare':
        a, b = (summary(json.load(open(f))) for f in sys.argv[2:4])
        print('%-26s %10s %10s' % ('', os.path.basename(sys.argv[2])[:10], os.path.basename(sys.argv[3])[:10]))
        for k in a:
            print('%-26s %10.2f %10.2f' % (k, a[k], b[k]))
    else:
        args = list(sys.argv[1:])
        rowsOut = None
        if '--rows' in args:
            k = args.index('--rows')
            rowsOut = args[k + 1]
            del args[k:k + 2]
        src = args[4] if len(args) > 4 else os.path.join(ROOT, 'data', 'floosball.db')
        play(args[0], int(args[1]), int(args[2]), args[3], src, rowsOut)
