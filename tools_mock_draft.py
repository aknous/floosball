"""Mock rookie draft from a prod snapshot, as one league "analyst" with average scouting.

Boots a copy of the database in `fast` timing, lets the offseason run up to the rookie
draft, and runs THE REAL DRAFT CODE (order, traded picks, need, team plans, the star
locks, the no-kicker rule) with one change: every team reads every player through the
same analyst. The analyst's scouting vision is the league average of every front
office's own vision (`FrontOfficeBrain.scoutingVision`), with no per-club scouting
error and no per-club belief about prospects. So the mock is the analyst's guess at
how the teams will pick, not any team's internal board. The process is stopped as
soon as the draft is done, before the FA draft.

    .venv/bin/python tools_mock_draft.py --db /tmp/floo_mock/prod.db

Prints a Discord-ready post (see `discordPost`) and, with --json, the raw picks.

⚠️ THE SNAPSHOT MUST BE TAKEN BEFORE THE ROOKIE DRAFT, in the offseason (after the
re-sign step is best, since walk-year decisions feed the team plans). A snapshot from
after the draft has nothing to mock: the tool refuses it.

⚠️ PICKS AS THEY STAND: trade votes still open are NOT settled (they close as the real
draft begins), so a pick still under a vote stays with the team that holds it today.

⚠️ A MOCK IS ONE DRAW, NOT A FORECAST. Re-sign decisions that have not happened yet
(an earlier snapshot) and trade votes that pass can move picks.
"""

import argparse
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.abspath(__file__))
PORT = 8130


def stars(rating) -> str:
    r = float(rating or 0)
    n = 5 if r >= 92 else 4 if r >= 84 else 3 if r >= 76 else 2 if r >= 68 else 1
    return '★' * n


# The server's team emoji is the team name lowercased with spaces removed, except where
# that name was already taken by a stock Discord emoji.
EMOJI_OVERRIDES = {'beans': 'beans~1'}


def emoji(teamName: str) -> str:
    key = ''.join(ch for ch in teamName.lower() if ch.isalnum())
    return ':' + EMOJI_OVERRIDES.get(key, key) + ':'


# ── worker: runs inside the booted app ─────────────────────────────────────────

def worker(outPath: str) -> None:
    """Patch the rookie draft to run as the analyst, write the picks, exit."""
    import asyncio
    from managers.seasonManager import SeasonManager
    from managers.frontOfficeBrain import FrontOfficeBrain

    original = SeasonManager._runRookieDraftPhase

    async def mockDraft(self):
        if self._isOffseasonStepComplete('rookie_draft'):
            json.dump({'error': 'the rookie draft has already run in this snapshot'},
                      open(outPath, 'w'))
            os._exit(3)
        tm = self.serviceContainer.getService('team_manager')
        teams = list(getattr(tm, 'teams', None) or [])
        pm = self.playerManager
        brain0 = self._foBrainForOffseason()
        visions = [brain0.scoutingVision(getattr(t, 'coach', None), t) for t in teams]
        vision = sum(visions) / len(visions) if visions else 0.5

        # The analyst: one vision for every team, no club scouting error, no club
        # belief about a prospect (the read is the public consensus plus the share
        # of hidden talent an average scout sees).
        FrontOfficeBrain.scoutingVision = lambda self_, coach, team=None: vision
        FrontOfficeBrain._scoutError = lambda self_, player, coach, sigma, rng=None: 0.0

        def ceiling(self_, player, team=None):
            try:
                return int(round(self_.projectionFor(player, team)[1]))
            except Exception:
                return int(getattr(player, 'playerRating', 0) or 0)
        FrontOfficeBrain._ceilingRating = ceiling
        self._foBrainCache = None              # rebuild under the analyst's read

        rookies = [p for p in pm.activePlayers if getattr(p, 'is_upcoming_rookie', False)]
        ranking = pm.prospectRanking(brain0, teams)
        # The TRUE ranking: the same formula as the public list, read with full vision
        # (hidden talent included), which nobody in the league actually sees.
        import managers.playerManager as pmod
        consensusCeiling = pmod._ConsensusBrain._ceilingRating
        pmod._ConsensusBrain._ceilingRating = \
            lambda self_, player, team=None: int(round(player.projectionFor(1.0)[1]))
        try:
            trueRanking = pm.prospectRanking(brain0, teams)
        finally:
            pmod._ConsensusBrain._ceilingRating = consensusCeiling
        trueRank = {p.id: i + 1 for i, p in enumerate(
            [r for r in trueRanking if r.position.name != 'K'])}
        # Kickers are listed unranked, as on /api/draft/class.
        publicRank = {p.id: i + 1 for i, p in enumerate(
            [r for r in ranking if r.position.name != 'K'])}
        info = {}
        for r in rookies:
            try:
                _exp, ceil_ = r.projectionFor(vision)
            except Exception:
                ceil_ = r.playerRating
            try:
                trueCeil = r.projectionFor(1.0)[1]
            except Exception:
                trueCeil = ceil_
            info[r.id] = {'now': float(r.playerRating), 'ceiling': float(ceil_),
                          'trueCeiling': float(trueCeil),
                          'rank': publicRank.get(r.id), 'trueRank': trueRank.get(r.id)}

        order = list(getattr(self.currentSeason, 'freeAgencyOrder', []) or [])
        slots = self._rookieDraftSlots(order)

        picks = []
        realGen = pm.rookieDraftPickGenerator

        def recording(*a, **kw):
            slot = 0
            for ev in realGen(*a, **kw):
                kind = ev.get('type')
                if kind in ('pick', 'skip'):
                    slot += 1
                    orig, owner = slots[slot - 1] if slot <= len(slots) else (None, None)
                    rec = {'slot': slot, 'type': kind,
                           'original': getattr(orig, 'name', None)}
                    if kind == 'pick':
                        rec.update(team=ev['teamName'], player=ev['playerName'],
                                   position=ev['position'], **info.get(ev['playerId'], {}))
                    else:
                        rec.update(team=ev.get('team'))
                    picks.append(rec)
                yield ev
        pm.rookieDraftPickGenerator = recording
        await original(self)
        json.dump({'season': self.currentSeason.seasonNumber, 'vision': vision,
                   'picks': picks}, open(outPath, 'w'), indent=2)
        os._exit(0)

    SeasonManager._runRookieDraftPhase = mockDraft
    # ⚠️ PICKS AS THEY STAND (owner, 2026-12-05). The trade votes still open close as the
    # draft begins, and settling them on the snapshot's tallies moved five picks in the
    # season-17 mock that had not been traded. Left open, the mock drafts with today's
    # pick ownership.
    SeasonManager._resolveOffseasonTradeVotes = lambda self: []
    sys.argv = ['run_api.py', '--timing=fast']
    import run_api
    asyncio.run(run_api.run_server())


# ── parent ─────────────────────────────────────────────────────────────────────

def checkSnapshot(path):
    c = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    row = c.execute("SELECT current_season, in_offseason, offseason_completed_steps "
                    "FROM simulation_state LIMIT 1").fetchone()
    rookies = c.execute("SELECT COUNT(*) FROM players WHERE is_upcoming_rookie=1").fetchone()[0]
    c.close()
    season, inOff, steps = row
    steps = set(json.loads(steps or '[]'))
    problems = []
    if not inOff:
        problems.append("the league is not in the offseason")
    if inOff and 'rookie_draft' in steps:
        problems.append("the rookie draft has already run")
    if not rookies:
        problems.append("there is no upcoming rookie class")
    return season, problems


def discordPost(data, analyst='Cassian', limit=None) -> str:
    season = data['season']
    lines = [f"**{analyst}'s Season {season} Mock Draft**",
             f"{analyst} predicts how it thinks the draft will play out. These predictions "
             f"are based on its own perception of each prospect, and don't reflect each "
             f"team's internal prospect rankings.",
             "",
             "Format: Pick. Team: Player, POS (stars now → stars potential) [public rank]",
             ""]
    for p in data['picks'][:limit] if limit else data['picks']:
        if p['type'] != 'pick':
            lines.append(f"**{p['slot']}.** {emoji(p['team'])} **{p['team']}:** passes")
            continue
        # A traded pick names the original team by its crest emoji (owner, 2026-12-05).
        via = (f" (from {emoji(p['original'])})"
               if p.get('original') and p['original'] != p['team'] else '')
        rank = f"[#{p['rank']}]" if p.get('rank') else '[unranked]'
        lines.append(f"**{p['slot']}.** {emoji(p['team'])} **{p['team']}{via}:** "
                     f"{p['player']}, {p['position']} "
                     f"({stars(p.get('now'))} → {stars(p.get('ceiling'))}) {rank}")
    return '\n'.join(lines)


def picksTable(data) -> str:
    """For the owner, not Discord: each pick beside its public and true rank (the same
    ranking read with full vision, hidden talent included) and the ceilings behind them."""
    rows = [('Pick', 'Team', 'Player', 'Pos', 'Now', 'Ceil (analyst)', 'Ceil (true)',
             'Public #', 'True #')]
    for p in data['picks']:
        if p['type'] != 'pick':
            rows.append((str(p['slot']), p.get('team') or '', '(pass)', '', '', '', '', '', ''))
            continue
        rk = lambda v: f"#{v}" if v else '-'
        rows.append((str(p['slot']), p['team'], p['player'], p['position'],
                     f"{p.get('now', 0):.0f}", f"{p.get('ceiling', 0):.0f}",
                     f"{p.get('trueCeiling', 0):.0f}", rk(p.get('rank')), rk(p.get('trueRank'))))
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    line = lambda r: '| ' + ' | '.join(c.ljust(w) for c, w in zip(r, widths)) + ' |'
    out = [line(rows[0]), '|' + '|'.join('-' * (w + 2) for w in widths) + '|']
    out += [line(r) for r in rows[1:]]
    return '\n'.join(out)


DISCORD_LIMIT = 2000
# ⚠️ A CUSTOM EMOJI IS SENT AS `<:name:18-digit id>`, not as the `:name:` typed, and the
# sent form is what counts toward the limit: about 22 characters more per emoji. A post
# measured on the typed form (1,989 characters) was rejected as too long.
EMOJI_SENT_EXTRA = 22
PICKS_PER_MESSAGE = 12


def sentLength(text: str) -> int:
    import re
    return len(text) + EMOJI_SENT_EXTRA * len(re.findall(r':[a-z0-9_~-]+:', text))


def discordMessages(post: str, limit: int = DISCORD_LIMIT,
                    picksPerMessage: int = PICKS_PER_MESSAGE) -> list:
    """The post split on line boundaries into messages Discord will accept: at most
    `picksPerMessage` picks each, and under the limit with emoji at their sent length."""
    out, cur, picks = [], '', 0
    for line in post.split('\n'):
        isPick = line.startswith('**') and '.**' in line[:8]
        add = line if not cur else '\n' + line
        if cur and (sentLength(cur + add) > limit or (isPick and picks >= picksPerMessage)):
            out.append(cur)
            cur, picks = line, 0
        else:
            cur += add
        picks += 1 if isPick else 0
    if cur:
        out.append(cur)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--db', help='snapshot of the prod database (taken before the rookie draft)')
    ap.add_argument('--analyst', default='Cassian')
    ap.add_argument('--picks', type=int, default=None, help='only post the first N picks')
    ap.add_argument('--json', help='also write the raw picks here')
    ap.add_argument('--work', default='/tmp/floo_mock_run')
    ap.add_argument('--timeout', type=int, default=900)
    ap.add_argument('--worker', help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args.worker:
        worker(args.worker)
        return 0
    if not args.db:
        ap.error('--db is required')

    season, problems = checkSnapshot(args.db)
    if problems:
        for p in problems:
            print(f"REFUSING: {p}")
        return 2

    shutil.rmtree(args.work, ignore_errors=True)
    os.makedirs(args.work)
    shutil.copy(args.db, os.path.join(args.work, 'floosball.db'))
    out = os.path.join(args.work, 'picks.json')
    env = dict(os.environ, DATABASE_DIR=args.work, PORT=str(PORT))
    log = open(os.path.join(args.work, 'log.txt'), 'w')
    proc = subprocess.Popen([sys.executable, os.path.abspath(__file__), '--worker', out],
                            cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT,
                            start_new_session=True)
    deadline = time.time() + args.timeout
    try:
        while time.time() < deadline and proc.poll() is None:
            time.sleep(2)
    finally:
        # ⚠️ The sim's season loop can outlive the parent; kill the whole group.
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        log.close()
    if not os.path.exists(out):
        print(f"no picks written; see {os.path.join(args.work, 'log.txt')}")
        return 1
    data = json.load(open(out))
    if data.get('error'):
        print(f"REFUSING: {data['error']}")
        return 2
    if args.json:
        shutil.copy(out, args.json)
    print(f"(analyst vision {data['vision']:.2f}, the league average)\n", file=sys.stderr)
    messages = discordMessages(discordPost(data, args.analyst, args.picks))
    for i, msg in enumerate(messages, 1):
        if len(messages) > 1:
            print(f"----- message {i} of {len(messages)} -----", file=sys.stderr)
        print(msg)
        print()
    print("----- picks table (not for Discord) -----", file=sys.stderr)
    print(picksTable(data))
    return 0


if __name__ == '__main__':
    sys.exit(main())
