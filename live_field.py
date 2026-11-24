"""The live game's players on the physical field (2026-10-20, the physical resolver in the live game).

The physics engine builds a snap from player rows -- the league's database attributes, compressed the way the game
compresses them (`realroster_check.P`) -- and the harnesses draw every man at random from the league. A live snap is
played by the two teams on the field: `picker` names them for each role the builders ask for
(`realroster_check.draw`), from each player's IN-GAME attributes (`Player.gameAttributes`: compression, fatigue, form,
funding, disposition and rallies already in them), so the live game's state reaches the physics.

⚠️ A TEAM IS SIX MEN. The offense's five skill players are the offense's; the defense is the same five's other side, the
league's own mapping (QB->S, RB->LB, WR->CB, TE->DE). Everyone else -- the linemen, the blocking back, the extra rushers,
the blitzer, the second safety -- has no name in this league and plays as its average man (`neutralRow`).
"""
import statistics as _st
import zlib as _zlib

import realroster_check as _RC

# the defense's men, by the slot the field puts them in: who on the roster plays it
DEFENSE_FROM_ROSTER = {'s': 'qb', 'lb': 'rb', 'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te'}
# the man covering a receiver: the defender across from him
COVER_FROM_ROSTER = {'wr1': 'wr1', 'wr2': 'wr2', 'te': 'qb', 'rb': 'rb'}
# the rushers by turn: the end is named, the rest are the league's average man
RUSH_FROM_ROSTER = {0: 'te'}

_ATTRS = (('speed', 'speed'), ('agility', 'agility'), ('power', 'power'), ('accuracy', 'accuracy'),
          ('hands', 'hands'), ('instinct', 'instinct'), ('focus', 'focus'), ('discipline', 'discipline'),
          ('creativity', 'creativity'), ('x_factor', 'xFactor'), ('blocking', 'blocking'),
          ('route_running', 'routeRunning'), ('vision', 'vision'), ('arm_strength', 'armStrength'),
          ('leg_strength', 'legStrength'), ('reach', 'reach'))


EXECUTION_SKILLS = ('agility', 'power', 'accuracy', 'hands', 'instinct', 'focus', 'vision', 'route_running', 'blocking')


def execution(a) -> float:
    """`Game._confExecution` on his in-game attributes: rating points of execution from his confidence."""
    try:
        from constants import MENTAL_EXEC_GAIN, MENTAL_FROZEN_K
    except Exception:                              # pragma: no cover
        MENTAL_EXEC_GAIN, MENTAL_FROZEN_K = 3.0, 2.0
    c = max(-1.0, min(1.0, float(getattr(a, 'confidenceModifier', 0.0) or 0.0) / 5.0))
    val = c * MENTAL_EXEC_GAIN
    if c < 0.0:
        loose = max(0.0, min(1.0, (80.0 - float(getattr(a, 'discipline', 80.0) or 80.0)) / 20.0))
        val -= -c * loose * MENTAL_FROZEN_K
    return val


def playerRow(player):
    """This player as the physics builders read a man: his in-game attributes under the database's names."""
    a = getattr(player, 'gameAttributes', None) or getattr(player, 'attributes', None)
    row = {}
    for key, attr in _ATTRS:
        v = getattr(a, attr, None)
        row[key] = float(v) if isinstance(v, (int, float)) else 80.0
    # ⚠️ HIS FORM ON THE DAY (audit G): the legacy resolver turned in-game confidence into rating points of execution on
    # every gate (`Game._confExecution`: confidence x `MENTAL_EXEC_GAIN`, less a frozen penalty for a low, undisciplined
    # man). His skills play at that shift here; his body (speed, size) does not. Game pressure is the field's own nerve
    # (`field_state.nerveOf`), and determination already moves his xFactor.
    shift = execution(a)
    if shift:
        for key in EXECUTION_SKILLS:
            row[key] = max(1.0, min(100.0, row[key] + shift))
    row['pressure_handling'] = float(getattr(a, 'pressureHandling', 0.0) or 0.0)
    size = getattr(a, 'size', None)
    if size is not None:
        row['size'] = float(size)
    exp = getattr(player, 'experience', None)
    if exp is not None:
        row['experience'] = float(exp)
    # who he is, as a number the engine can read (`initiative.PlayState` floats every attribute): his id, or for a player
    # with none (a test league's) one fixed by his name
    pid = getattr(player, 'id', None)
    row['player_id'] = pid if isinstance(pid, int) else _zlib.crc32(str(getattr(player, 'name', '')).encode()) % 1000000
    return _RC.deriveDefense(row)


_NEUTRAL = {}


def neutralRow(pool):
    """The league's average man at this position: every attribute its mean over the league (`realroster_check.P`)."""
    if pool not in _NEUTRAL:
        rows = _RC.P.get(pool) or []
        out = {}
        for key, _attr in _ATTRS + (('pressure_handling', None), ('size', None), ('experience', None)):
            vals = [float(r[key]) for r in rows if isinstance(r.get(key), (int, float))]
            if vals:
                out[key] = _st.mean(vals)
        out['player_id'] = 0                     # nobody in particular
        _NEUTRAL[pool] = _RC.deriveDefense(out)
    return _NEUTRAL[pool]


def picker(offense, defense):
    """The builders' `draw` for one snap: the offense's and the defense's own men, the average man where nobody is named."""
    offRows, defRows = {}, {}

    def man(team, slot, cache):
        if slot not in cache:
            p = (getattr(team, 'rosterDict', None) or {}).get(slot)
            cache[slot] = playerRow(p) if p is not None else None
        return cache[slot]

    def pick(pool, role):
        kind = role[0]
        row = None
        if kind == 'off':
            row = man(offense, role[1], offRows) if role[1] in ('qb', 'rb', 'wr1', 'wr2', 'te') else None
        elif kind == 'def':
            slot = DEFENSE_FROM_ROSTER.get(role[1])
            row = man(defense, slot, defRows) if slot else None
        elif kind == 'cover':
            slot = COVER_FROM_ROSTER.get(role[1])
            row = man(defense, slot, defRows) if slot else None
        elif kind == 'rush':
            slot = RUSH_FROM_ROSTER.get(role[1])
            row = man(defense, slot, defRows) if slot else None
        return row if row is not None else neutralRow(pool)
    return pick


def teamUnit(team):
    """A team's kicking or return unit as the kicking game reads one (`punt.harnessTeam`): its six men from their in-game
    attributes, five unnamed bodies at the league's average, and its own kicker's skills (audit K)."""
    import punt as _PU
    import skills as _SK
    pos = {'qb': 'QB', 'rb': 'RB', 'wr1': 'WR', 'wr2': 'WR', 'te': 'TE', 'k': 'K'}
    roster = getattr(team, 'rosterDict', None) or {}
    attrs, speeds = {}, {}
    krow = None
    for slot, pool in pos.items():
        p = roster.get(slot)
        row = playerRow(p) if p is not None else neutralRow(pool)
        a = _PU._rosterAttrs(row)
        a['armStrength'] = float(row.get('arm_strength') or 60.0)
        attrs[slot], speeds[slot] = a, a['speed']
        if slot == 'k':
            krow = row
    nameless = [_PU._rosterAttrs(neutralRow('TE')) for _ in range(5)]
    k = roster.get('k')
    sk = set(getattr(k, 'skills', None) or ())
    if not sk and krow is not None:
        import types
        ns = types.SimpleNamespace(accuracy=krow.get('accuracy', 80), legStrength=krow.get('leg_strength', 75),
                                   agility=krow.get('agility', 80), power=krow.get('power', 80))
        rating = float(getattr(getattr(k, 'attributes', None), 'overallRating', 70) or 70)
        sk = set(_SK.assign(ns, 'K', rating, int(krow.get('player_id') or 0)))
    # whose unit it is, for the film (`tools/viewer/film/capture.py` names the men on a kick from it); the field never reads it
    return {'attrs': attrs, 'speeds': speeds, 'nameless': nameless, 'skills': sk, 'abbr': getattr(team, 'abbr', None)}
