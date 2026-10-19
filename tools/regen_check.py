"""Base attributes step 5 on a COPY of a league database: migrate, load (which regenerates every active player of the old
generation from bases, `playerManager._regenerateFromBases`), save, reload, and report.
Owner, 2026-10-18: *"regenerate skills"*, rating moves <= ~2, run on a copy of production first.

Never touches the source: copies it into a scratch directory and points `DATABASE_DIR` there.
Reports: how far each player's rating moved; the tier counts before and after; that the bases came back from the database
exactly; that a second load regenerates nobody (idempotent by its own data); career games and experience.
Usage: python tools/regen_check.py [source.db] [scratch_dir]"""
import os
import sys
import shutil
import collections
import statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'data', 'floosball.db')
DST = sys.argv[2] if len(sys.argv) > 2 else os.path.join('/tmp', 'floosball_regen_check')
os.makedirs(DST, exist_ok=True)
for ext in ('', '-wal', '-shm'):
    if os.path.exists(os.path.join(DST, 'floosball.db' + ext)):
        os.remove(os.path.join(DST, 'floosball.db' + ext))
shutil.copy(SRC, os.path.join(DST, 'floosball.db'))
os.environ['DATABASE_DIR'] = DST
os.environ['FLOOS_BASE_ATTRIBUTES'] = '1'
sys.path.insert(0, ROOT)
import logging                                          # noqa: E402
logging.disable(logging.WARNING)

import sqlite3                                          # noqa: E402
before = {r[0]: (r[1], r[2]) for r in sqlite3.connect(os.path.join(DST, 'floosball.db')).execute(
    "select id, player_rating, service_time from players")}

from database.connection import init_db                 # noqa: E402
init_db()
import base_attributes as BA                            # noqa: E402
from managers.playerManager import PlayerManager        # noqa: E402
from floosball_player import PlayerServiceTime          # noqa: E402

TIERS = ((92, 'S'), (84, 'A'), (76, 'B'), (68, 'C'), (0, 'D'))
tier = lambda r: next(t for lo, t in TIERS if r >= lo)


class _Services:
    def getService(self, name):
        return None


RECORD = []
_regen = BA.regeneratePlayer


def _spy(p, *a, **kw):
    out = _regen(p, *a, **kw)
    RECORD.append((p.id, p.position.name) + out)
    return out


BA.regeneratePlayer = _spy


def load():
    pm = PlayerManager(_Services())
    assert pm._loadPlayersFromDatabase()
    return pm


pm = load()
active = [p for p in pm.activePlayers if p.serviceTime != PlayerServiceTime.Retired]
moves = [int(round(p.playerRating)) - before[p.id][0] for p in active if p.id in before]
print('active players %d, all with bases: %s' % (len(active), all(BA.hasBases(p) for p in active)))
print('rating move: mean %+.2f  sd %.2f  |move|<=2 %d of %d  worst %+d / %+d'
      % (st.mean(moves), st.pstdev(moves), sum(abs(m) <= 2 for m in moves), len(moves), min(moves), max(moves)))
atLoad = {i: a for i, _pos, a, _b in RECORD}
old = collections.Counter(tier(atLoad.get(p.id, before[p.id][0])) for p in active)
new = collections.Counter(tier(p.playerRating) for p in active)
print('tiers before (recomputed at load) ' + ' '.join('%s %d' % (t, old[t]) for _lo, t in TIERS))
print('tiers after                      ' + ' '.join('%s %d' % (t, new[t]) for _lo, t in TIERS))
byPos = collections.defaultdict(list)
for p in active:
    byPos[p.position.name].append(int(round(p.playerRating)) - before[p.id][0])
print('by position: ' + ', '.join('%s %+.2f' % (k, st.mean(v)) for k, v in sorted(byPos.items())))
inMem = [b - a for _i, _pos, a, b in RECORD]
print('against his rating recomputed at load: |move|<=2 %d of %d, worst %+d / %+d; stored vs recomputed at load: mean %+.2f'
      % (sum(abs(m) <= 2 for m in inMem), len(inMem), min(inMem), max(inMem),
         st.mean(a - before[i][0] for i, _pos, a, _b in RECORD)))
exp = [p.experience for p in active]
print('experience: mean %.1f, rookies (< 10) %d, career games max %d'
      % (st.mean(exp), sum(e < 10 for e in exp), max(p.careerStatsDict.get('gp', 0) for p in active)))
snap = {p.id: (BA.stateOf(p), p.attributes.speed, p.attributes.instinct, p.playerRating) for p in active}

pm.savePlayerData()
pm.db_session.commit()
n = len(RECORD)
pm2 = load()
print('second load regenerated %d players (0: idempotent by its own data)' % (len(RECORD) - n))
again = [p for p in pm2.activePlayers if p.serviceTime != PlayerServiceTime.Retired]
same = sum(1 for p in again if p.id in snap and BA.stateOf(p) == snap[p.id][0]
           and p.attributes.speed == snap[p.id][1] and p.attributes.instinct == snap[p.id][2])
print('reloaded: %d of %d players came back with the same bases and skills' % (same, len(again)))
print('reloaded ratings equal: %d of %d' % (sum(1 for p in again if p.id in snap and p.playerRating == snap[p.id][3]),
                                           len(again)))
