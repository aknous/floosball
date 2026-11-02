"""Run the composed initiative play over REAL rosters instead of synthetic draws.

    .venv/bin/python realroster_check.py

⚠️ EVERY CONSTANT IN THE INITIATIVE BUILD WAS FIRST TUNED AGAINST SYNTHETIC ATTRIBUTES
drawn as INDEPENDENT gaussians spanning 55-99. Real players are neither. Two things the
synthetic draw got structurally wrong:

  1. THE SPREAD. After league compression the real band of mean rusher quality is 72.9 to
     86.9 -- roughly THREE TIMES narrower than the synthetic draw. `CLAUDE.md` records the
     identical failure for the sack curve: a synthetic harness "reproduced neither the real
     mean nor the real tail and ranked candidates differently". Re-deriving here moved the
     rusher arc 14.0 -> 12.5 and the escape chance 0.72 -> 0.64.

  2. CORRELATION. Real generation makes good players good at everything -- measured, the
     mean |correlation| across 91 attribute pairs is 0.258, with speed x agility at +0.774.
     Independent draws assume 0.000 and therefore overstate how far apart a good matchup
     and a bad one really are.

⚠️ AND TWO COLUMNS ARE NOT ON THE ATTRIBUTE SCALE AT ALL. `pressure_handling` (mean -0.3,
range -10..+10) and `defensive_talent` (mean -2.8, range -15..+10) are SIGNED MODIFIERS,
not 55-99 attributes -- the model was being fed both as if they were. `accuracy` and
`arm_strength` are QB-only and read 0 for everyone else; `leg_strength` is kicker-only.
Defensive attributes are DERIVED (floosball_player.py:1167+), not stored.
"""
import sqlite3, statistics as st, random, collections, sys
import os
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import initiative, coverage as cov, field_state as FS
from constants import LEAGUE_COMPRESSION_MEAN, LEAGUE_COMPRESSION_FACTOR

POS={1:'QB',2:'RB',3:'WR',4:'TE',5:'K'}
def compress(v):
    """The attribute as the field plays it, not the profile one (`constants.physicalAttribute`)."""
    from constants import physicalAttribute
    return physicalAttribute(v)


def deriveDefense(d):
    """A player row's defensive ratings, from his attributes (the real derivations, floosball_player.py:1167+)."""
    d['cbCoverage']=0.4*d['speed']+0.3*d['agility']+0.2*d['instinct']+0.1*d['discipline']
    d['cbTackling']=0.5*d['power']+0.3*d['speed']+0.2*d['discipline']
    d['sCoverage'] =0.3*d['vision']+0.3*d['instinct']+0.2*d['agility']+0.2*d['focus']
    d['passRush']  =0.4*d['power']+0.3*d['speed']+0.2*d['agility']+0.1*d['instinct']
    return d


# ⚠️ WHO PLAYS EACH ROLE ON A SNAP (2026-10-20, the physical resolver in the live game). The harnesses draw every man from
# the league (`P`); the live game names its own -- the two teams' players (`live_field.picker`). Every draw goes through
# here, and with no picker it is exactly the draw it always was, so the harnesses keep their streams. Roles:
# ('off', slot) the offense's man at qb / rb / wr1 / wr2 / te, ('off', 'line') / ('off', 'hb') the unnamed blockers,
# ('def', slot) the defense at de / lb / cb1 / cb2 / s / s2 / dl1-5, ('rush', j) the j-th rusher, ('blitz',) the extra
# rusher, ('cover', slot) the man covering that receiver.
PICK = None
# ...and the defense's call, when the live game makes it (`live_call`): whether the fifth man rushes, and whether the
# defense expects run or pass. None: the harness's own coin and guess.
BLITZ_CALL = None
EXPECTS_CALL = None


def draw(rng, pool, role):
    if PICK is not None:
        d = PICK(pool, role)
        if d is not None:
            return d
    return rng.choice(P[pool])

# ⚠️ THIS CHECKOUT'S OWN DATABASE, NOT THE MAIN ONE (2026-09-28). The engine work lives in its own
# worktree (floosball-engine) so the main checkout is free for bug fixes and weekly updates, and an
# absolute path here meant running the league there silently changed the players every harness here
# measures.
import os as _os
c=sqlite3.connect(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 'data', 'floosball.db'))
c.row_factory=sqlite3.Row
raw=[dict(r) for r in c.execute("""select p.position, p.team_id, a.* from players p
  join player_attributes a on a.player_id=p.id where p.service_time!='Retired'""")]
P=collections.defaultdict(list)
# ⚠️ THE REGENERATED LEAGUE (owner, 2026-10-18, base attributes step 1): every real player's skills redrawn from base
# attributes by the migration's own method -- his talents fitted from his skills, a seed fixed by his id -- so every
# harness reading `P` measures the league as base generation would make it (`base_attributes`, `FLOOS_REGEN_BASES`)
if _os.environ.get('FLOOS_REGEN_BASES', '0') not in ('0', 'False'):
    import base_attributes as _BA
    raw = [_BA.regenerateRow(r, POS[r['position']], r['player_id']) for r in raw]
# ⚠️ HIS EXPERIENCE IS HIS CAREER GAMES (base attributes 4b; the career line's column is empty in older databases, so the
# season rows are summed), and the league's average man is this league's (`field_state.setLeagueExperience`)
_games = dict(c.execute("""select player_id, coalesce(sum(games_played), 0) from player_season_stats
  group by player_id""").fetchall())
import base_attributes as _BAx
import field_state as _FSx
for r in raw:
    r['experience'] = _BAx.experienceOf(_games.get(r['player_id'], 0))
if raw:
    _FSx.setLeagueExperience(sum(r['experience'] for r in raw) / len(raw))
for r in raw:
    d={k:(compress(r[k]) if isinstance(r[k],(int,float)) and k in
        ('speed','agility','power','accuracy','hands','instinct','focus','discipline',
         'creativity','x_factor','blocking','route_running','vision','arm_strength')
        else r[k]) for k in r.keys()}
    P[POS[r['position']]].append(deriveDefense(d))

def _playbookConcepts():
    """The concepts the GAME runs, built the way `initiative_resolver` builds them.

    ⚠️ THIS HARNESS USED TO RUN FIVE CONCEPTS OF ITS OWN (flood, mesh, smash, slants, deepshot)
    with no read order, so the quarterback surveyed the field while the live seam walked an
    authored progression -- the harness and the game were measuring two different passers. The
    playbook is the source of truth for routes, read order and drop; `patience` and the drop
    depth come off it exactly as `InitiativeResolver` derives them.
    """
    import floosball_game as _G
    depthBySteps = {0: 3.0, 2: 5.0, 4: 7.0, 6: 9.0}     # `InitiativeResolver._dropbackDepth`
    out = {}
    for name, book in _G.passPlayBook.items():
        if name.startswith('HailMary'):
            continue
        routes = {s: r for s, r in (book.get('routes') or {}).items() if r and s in SLOTPOS}
        # ⚠️ A BACK WITH A ROUTE OF HIS OWN RUNS IT (the back screen, 2026-09-28) instead of the
        # check-release every other play gives him.
        back = (book.get('routes') or {}).get('rb')
        prog = tuple(s for s in (book.get('progression') or ()) if s in routes or (s == 'rb' and back))
        out[name] = {'r': routes, 'order': prog, 'pat': len(book.get('progression') or ()) or 3,
                     'depth': depthBySteps.get(getattr(book.get('dropback'), 'value', 2), 5.0),
                     'rb': back, 'screen': book.get('screen'),
                     'rollout': book.get('rollout', 0.0), 'playAction': bool(book.get('playAction')),
                     'formation': book.get('formation')}
    return out
SLOTPOS={'wr1':'WR','wr2':'WR','te':'TE'}
CONCEPTS=_playbookConcepts()

VERBOSE=False
CHECK_RELEASE=True     # the back blocks first and runs a flat if nobody comes
BOOT_CALLED=True       # the harness calls the bootleg at its base rate (`callPass`, `BOOT_BASE_SHARE`)
DEFENSE_READS=True     # the defense guesses from the situation and reads the play (2026-09-26)

# ⚠️ A PLAY HAPPENS SOMEWHERE (owner, 2026-09-24: *"we're testing all plays from one spot on the
# field when the NFL data is from all spots on the field"*). Every harness play snapped from one
# yard line at the middle of the field, so any rate that depends on space -- out of bounds, the
# red zone, being backed up -- was not comparable to football's. The field position is drawn from
# the NFL's own: nflverse 2024, 35,050 runs and passes (kneels and spikes removed), share of snaps
# by yards to the end zone in 5-yard bins. ⚠️ The hash is NOT in play-by-play data, so it is an
# assumption, stated: a ball spotted where the last play ended if that was between the hashes,
# otherwise on the nearer hash -- and most plays end outside them -- taken as 35% / 35% / 30%.
SITUATIONS = True
NFL_TO_ENDZONE_BINS = (          # (from, share) -- each bin covers [from, from + 5)
    (1, 3.65), (5, 3.52), (10, 3.83), (15, 3.87), (20, 4.24), (25, 4.52), (30, 5.09),
    (35, 5.37), (40, 6.09), (45, 6.09), (50, 6.48), (55, 7.29), (60, 7.57), (65, 7.69),
    (70, 11.10), (75, 4.74), (80, 3.86), (85, 2.32), (90, 1.81), (95, 0.87))
HASH_SHARES = (('left', 0.35), ('right', 0.35), ('between', 0.30))


def situation(rng):
    """Where this snap is: yards to the end zone (NFL-distributed) and the ball's hash."""
    total = sum(w for _f, w in NFL_TO_ENDZONE_BINS)
    pick = rng.random() * total
    for lo, w in NFL_TO_ENDZONE_BINS:
        if pick < w:
            break
        pick -= w
    top = 99.0 if lo >= 95 else lo + 5.0
    toEndzone = lo + (top - lo) * rng.random()
    r = rng.random()
    if r < HASH_SHARES[0][1]:
        hashY = -FS.HASH_Y
    elif r < HASH_SHARES[0][1] + HASH_SHARES[1][1]:
        hashY = FS.HASH_Y
    else:
        hashY = (2.0 * rng.random() - 1.0) * FS.HASH_Y
    return {'toEndzone': round(toEndzone, 2), 'hashY': round(hashY, 2)}


# ⚠️ A PASS IS CALLED FOR A SITUATION (owner, 2026-09-26: *"they need to be attempting to play real
# football situations that call for different passing plays. not every play has someone going
# deep"*). The harness drew one of the book's concepts uniformly at random, with no down or
# distance at all -- a four-verticals shot as likely on 3rd and 1 as on 1st and 10 -- so every
# rate it measured was the pass game averaged over situations no offense ever puts it in. A pass
# snap now draws a real NFL dropback situation (down, distance and field position together,
# nflverse 2023-24) and the game's OWN play caller calls it: the down-and-distance depth mix
# (`Game._getBasePlayWeights`, fitted to NFL play-by-play) through the field-depth gate, then a
# concept from that depth's pool. What it leaves out needs a game to exist -- score, clock, the
# coach and the gameplan -- and a neutral coach picks uniformly within the depth, as the game does.
_PASS_SITUATIONS = None


def _passSituations():
    global _PASS_SITUATIONS
    if _PASS_SITUATIONS is None:
        import json as _json, os as _os
        path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 'data',
                             'nfl_dropback_situations.json')
        rows = _json.load(open(path))['rows']
        total, cum = 0, []
        for down, ytg, yl, k in rows:
            total += k
            cum.append((total, down, ytg, yl))
        _PASS_SITUATIONS = (total, cum)
    return _PASS_SITUATIONS


def passSituation(rng):
    """A real NFL dropback situation: down, distance and yards to the end zone, plus the hash."""
    import bisect
    total, cum = _passSituations()
    i = bisect.bisect_right([c[0] for c in cum], rng.random() * total)
    _, down, ytg, yl = cum[min(i, len(cum) - 1)]
    r = rng.random()
    if r < HASH_SHARES[0][1]:
        hashY = -FS.HASH_Y
    elif r < HASH_SHARES[0][1] + HASH_SHARES[1][1]:
        hashY = FS.HASH_Y
    else:
        hashY = (2.0 * rng.random() - 1.0) * FS.HASH_Y
    return {'down': down, 'ytg': min(ytg, yl), 'toEndzone': float(yl) - 0.5 + rng.random(),
            'hashY': round(hashY, 2)}


# ⚠️ THE DEFENSE CALLS ITS OWN PLAY (owner, 2026-09-26: *"I think the cheat was coming in as a
# defensive play call, anticipating what they think the offense would do"*). It was not -- the run
# call handed the defense the answer -- and this is what it should have been: the defense guesses
# from the situation, with the real NFL run rate for that down, distance and field zone (the two
# nflverse tables together), and is wrong exactly as often as that rate says it will be.
_RUN_RATE = None


def _zone(yl):
    return 'goal' if yl <= 5 else 'red' if yl <= 20 else 'field'


def _ytgBucket(ytg):
    return 1 if ytg <= 1 else 2 if ytg <= 2 else 3 if ytg <= 3 else 6 if ytg <= 6 else 10 if ytg <= 10 else 99


def runRate(down, ytg, yl):
    """P(run) in the NFL for this down, distance bucket and field zone."""
    global _RUN_RATE
    if _RUN_RATE is None:
        import json as _json, os as _os, collections as _col
        here = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 'data')
        runs, passes = _col.Counter(), _col.Counter()
        for name, into in (('nfl_run_situations.json', runs), ('nfl_dropback_situations.json', passes)):
            for d, t, y, k in _json.load(open(_os.path.join(here, name)))['rows']:
                into[(d, _ytgBucket(t), _zone(y))] += k
        _RUN_RATE = {key: runs[key] / (runs[key] + passes[key])
                     for key in set(runs) | set(passes) if runs[key] + passes[key] >= 20}
    return _RUN_RATE.get((down, _ytgBucket(ytg), _zone(yl)), 0.42)


DEFENSE_FRONTS = True     # the defense picks its front from the situation (`defenseFront`)
# ⚠️ THE STACKED FRONTS ARE BUILT AND OFF (2026-09-26). Walking backers up onto the line makes them
# down linemen -- fire into a gap, take on a blocker, get moved -- and in this engine that is the
# weakest job on the field, while the same man reading and filling from off the ball is its most
# effective. So stacking converts free hitters into blocked men: measured on the same 194 short-
# yardage carries, 4.28 ypc in the base front against 7.30 stacked (8.81 with the backer playing
# the ball from the middle), stuffs 21% -> 14%, runs of 20+ 8 -> 18, the safeties becoming the
# leading tacklers. They wait for line play that can win at the point of attack; until then those
# situations get eight in the box.
# ⚠️ ON AGAIN (owner, 2026-10-05: *"turn them on"*). Re-measured on the same 300 carries now that line play can win at the
# point of attack (blocks forming at contact, the front flowing, edge layers): goal line, inside the 3, eight in the box
# against the goal-line front -- touchdowns 50.0% -> 39.1%, converted 54.5% -> 40.0%, stuffed 37.3% -> 50.9%; 3rd/4th and
# 1-2 against the short-yardage front -- converted 52.6% -> 38.9%, stuffed 35.3% -> 51.6%, but ypc 2.31 -> 4.21 and
# touchdowns 2.1% -> 7.4%: it stops the short gain and gives up more when the stack is beaten, with one man deep
# (`stacked_check.py`).
STACKED_FRONTS = True


def schemeFront(front, scheme):
    """The front a team's base scheme plays for `front` (`FS.SCHEME_FRONTS`): a 3-4 team's base and pass-rush downs are
    its 3-4; every other front is the situation's, whoever is calling it."""
    return FS.SCHEME_FRONTS.get(str(scheme or ''), {}).get(front, front)


def defenseFront(sit, expects):
    """The defense's front, from the situation and its own guess -- never the offense's call.

    ⚠️ A DECISION, NOT A DRAW: the guess (`defenseExpects`) is already the random part, and a front
    follows from it the way a coordinator's does. Inside the 3 there is no room to defend a pass
    deep, so it is goal line whatever the guess; 3rd or 4th and 1 or 2 is short yardage; a run
    guess on a down short of long puts eight in the box; a pass guess on 2nd, 3rd or 4th and long
    spreads out. ⚠️ NOT 1ST AND 10: it is long by distance and is not a passing down -- the first
    build spread out against 39% of runs because every pass guess on a fresh set qualified.
    """
    if not DEFENSE_FRONTS or not sit:
        return None
    if sit['toEndzone'] <= 3.0:
        return 'goalLine' if STACKED_FRONTS else 'box'
    if sit['down'] >= 3 and sit['ytg'] <= 2:
        return 'shortYardage' if STACKED_FRONTS else 'box'
    if expects == 'run' and sit['ytg'] <= 6:
        return 'box'
    if expects == 'pass' and sit['down'] >= 2 and sit['ytg'] >= 7:
        return 'spread'
    if expects == 'pass' and getattr(FS, 'WIDE_PASS_RUSH', False):
        return 'passRush'            # the ends go wide for a pass (`FRONTS['passRush']`)
    return 'base'


def defenseExpects(sit, rng) -> str:
    """The defense's call: 'run' or 'pass', guessed from the situation alone."""
    p = runRate(sit['down'], sit['ytg'], sit['toEndzone']) if sit else 0.42
    return 'run' if rng.random() < p else 'pass'


def callPass(sit, rng):
    """The game's play caller on this situation, pass calls only: (concept name, depth called)."""
    import types
    import floosball_game as _G
    stub = types.SimpleNamespace(down=sit['down'], yardsToFirstDown=sit['ytg'],
                                 gameRules=types.SimpleNamespace(downsPerSeries=4),
                                 yardsToEndzone=sit['toEndzone'])
    stub._decisionYardsToGo = lambda: sit['ytg']        # no drive clock: the marker (`Game._decisionYardsToGo`)
    stub._driveClockFinalSnap = lambda: False
    w = _G.Game._applyFieldDepthGate(stub, _G.Game._getBasePlayWeights(stub))
    tiers = ('short', 'medium', 'long', 'deep')
    pick = rng.random() * sum(w[t] for t in tiers)
    for tier in tiers:
        pick -= w[tier]
        if pick <= 0:
            break
    pool = [n for n in _G.PASS_POOLS_BY_TIER[tier] if n in CONCEPTS] or list(CONCEPTS)
    # a screen is a change-up here: the harness has no game plan to lean on it (`Game._selectPassPlay`)
    from constants import SCREEN_BASE_SHARE
    w = [SCREEN_BASE_SHARE if _G.passPlayBook[n].get('screen') else 1.0 for n in pool]
    name = rng.choices(pool, weights=w, k=1)[0]
    # the bootleg at its base rate (`BOOT_BASE_SHARE`; no game here to have blitzed anybody), off a private stream so every
    # draw above lands where it always did
    from constants import BOOT_BASE_SHARE
    if BOOT_CALLED and 'Boot' in CONCEPTS:
        import random as _rnd
        if _rnd.Random(hash(tuple(rng.getstate()[1][:6]))).random() < BOOT_BASE_SHARE:
            return 'Boot', tier
    return name, tier


# ⚠️ EVERY DEFENDER IS A REAL PLAYER (owner, 2026-09-24: *"give every defender real attributes in
# the harness"*). The pass harness handed real attributes to the three men in coverage only -- and
# only their coverage fields, so a corner tackled with a default 80 -- while the linebacker, both
# safeties and the whole front played at 80 in everything except the rush rating. A safety at 80
# speed chasing real receivers is a matchup no roster produces. ONE builder, used by both harnesses,
# so the run and pass fields cannot describe the same defender two ways.
DEFENDER_POOLS = (('de', 'TE'), ('lb', 'RB'), ('cb1', 'WR'), ('cb2', 'WR'), ('s', 'QB'),
                  ('dl1', 'TE'), ('dl2', 'TE'), ('dl3', 'TE'), ('dl4', 'TE'), ('dl5', 'TE'),
                  ('s2', 'QB'))   # the league's own mapping: DE<-TE, LB<-RB, CB<-WR, S<-QB


def defenderAttrs(d):
    """A real player's attributes as the field reads them, for a man playing defense."""
    g = lambda n, dflt=80.0: float(d.get(n, dflt) or dflt)
    return {'agility': g('agility'), 'power': g('power'),
            'tackling': 0.5 * g('power') + 0.3 * g('speed') + 0.2 * g('discipline'),
            'discipline': g('discipline'), 'instinct': g('instinct'),
            'creativity': g('creativity'), 'xFactor': g('x_factor'),
            'vision': g('vision', g('instinct')), 'hands': g('hands'),
            'focus': g('focus'), 'pressureHandling': float(d.get('pressure_handling') or 0.0),
            'pid': str(d.get('player_id')),           # who he is, for the spread between rushers (a string: no tier sets it)
            **_sizeOf(d, 'defense')}


# which side carries his experience -- a diagnostic dial ('both', 'offense', 'defense', 'none')
EXPERIENCE_SIDES = _os.environ.get('FLOOS_EXPERIENCE_SIDES', 'both')


def _sizeOf(d, side='offense'):
    """His build, for a player drawn from bases (`base_attributes`; `field_state.Actor.mass`) -- nothing otherwise -- and
    his experience (`field_state.experienced`, from his career games)."""
    out = {'size': float(d['size'])} if d.get('size') is not None else {}
    if d.get('experience') is not None and EXPERIENCE_SIDES in ('both', side):
        out['experience'] = float(d['experience'])
    return out


def defenseProfiles(rng):
    """Every defender drawn from the real pool his position maps to: ({slot: attrs}, {slot: speed})."""
    attrs, speeds = {}, {}
    for slot, pool in DEFENDER_POOLS:
        d = draw(rng, pool, ('def', slot))
        attrs[slot] = defenderAttrs(d)
        speeds[slot] = float(d.get('speed', 80.0) or 80.0)
    return attrs, speeds


def buildPass(rng):
    """One real-roster pass play's inputs, drawn from `rng`: (offense, defense, concept, depth,
    rushers, qb). ⚠️ THE ONE DEFINITION: `run` and `tools/viewer/export.py` both build plays here,
    with the draws in the same order, so the viewer shows the plays the harness measures."""
    # ⚠️ THE SITUATION COMES FIRST NOW, because the call depends on it (2026-09-26); this moved
    # every later draw, so viewer seeds from before today show different plays.
    sit = passSituation(rng) if SITUATIONS else None
    if sit is not None:
        nm, calledTier = callPass(sit, rng)
    else:
        nm, calledTier = rng.choice(list(CONCEPTS)), None
    spec=CONCEPTS[nm]
    qb=draw(rng, 'QB', ('off', 'qb'))
    recs={}
    for slot,route in spec['r'].items():
        pl=draw(rng, SLOTPOS[slot], ('off', slot))
        recs[slot]={'route':route,'quickness':pl['agility'],'physicality':pl['power'], **_sizeOf(pl),
                    'pid': str(pl.get('player_id')),         # who he is, for the spread between receivers (a string, so no tier sets it)
                    'pressureHandling':float(pl.get('pressure_handling') or 0.0),
                    'instinct':pl['instinct'],'focus':pl['focus'],'hands':pl['hands'],
                    'speed':pl['speed'],
                    # the rest of him: his makeup and his reach reach the field too
                    'discipline':pl['discipline'],'creativity':pl['creativity'],'xFactor':pl['x_factor'],
                    'vision':pl['vision'],'reach':float(pl.get('reach') or 80.0)}
    rushers=[]
    for j in range(4):
        d=draw(rng, 'TE' if j<2 else 'RB', ('rush', j))   # DE<-TE, LB<-RB
        b=draw(rng, 'RB', ('off', 'line'))
        # ⚠️ THE RUSHER IS THIS PLAYER, ALL OF HIM (the audit of 2026-10-05): his attributes go with his rating, or
        # the field builds him from a different man's profile (`initiative`, `pa`).
        rushers.append({'name':f'r{j}','rating':d['passRush'],'speed':d['speed'],
                        'blocker':b['blocking'],'attrs':defenderAttrs(d)})
    blitz=None
    if (BLITZ_CALL if BLITZ_CALL is not None else rng.random()<0.25):
        # ⚠️ THE PACKAGE THE DEFENSE CALLED IS WHO COMES (`initiative.BLITZ_PACKAGES`): a linebacker, the named safety,
        # or both. The safety is drawn as himself (('def', 's'), the defense's own man live), since the field writes a
        # rusher's attributes onto whoever rushes.
        blitz=BLITZ_CALL if (isinstance(BLITZ_CALL, str) and initiative.BLITZ_PACKAGES) else 'lb'
        for pool, role in ((('RB', ('blitz',)),) if blitz=='lb' else (('QB', ('def', 's')),) if blitz=='safety'
                           else (('RB', ('blitz',)), ('QB', ('def', 's')))):
            d=draw(rng, pool, role)
            rushers.append({'name':'b','rating':d['passRush'],'speed':d['speed'],'blocker':None,
                            'attrs':defenderAttrs(d)})
    covd={}
    for slot in recs:
        d=draw(rng, 'WR' if slot!='te' else 'QB', ('cover', slot))   # CB<-WR, S<-QB
        covd[slot]={'coverage':d['cbCoverage'] if slot!='te' else d['sCoverage'],
                    'physicality':d['power'],'instinct':d['instinct'],'focus':d['focus'],
                    'speed':d['speed'],'ballSkills':d['hands'],
                    'technique':rng.choice([cov.PRESS,cov.OFF]),'readChance':0.35,'closing':1.0,
                    # ⚠️ A CORNER'S TEMPERAMENT NEVER REACHED THE FIELD. `covd` is handed
                    # straight to `align(defAttrs=...)`, which reads `creativity`,
                    # `xFactor` and `discipline` off it -- and none of the three were here,
                    # so every corner in the measured league defaulted to 80 and
                    # `CoverMan.desire` returned the same want for all of them. Same
                    # silence that hid the tight end's blocking and the run harnesses'
                    # defensive flair; third time in this file's family.
                    'creativity':d['creativity'],'xFactor':d['x_factor'],
                    'discipline':d['discipline'],'vision':d.get('vision', d['instinct']),
                    'hands':d['hands']}
    form = rng.choice(FS.DROPBACK_FORMATIONS if FS.PASS_FROM_THE_GUN else FS.PASS_FORMATIONS)
    form = spec.get('formation') or form     # a play that names its set (the rollouts, under centre) -- after the draw
    # drawn after everything above, so every earlier draw lands on the same player it always did
    profAttrs, profSpeeds = defenseProfiles(rng)
    # ⚠️ THE BACK CHECK-RELEASES (2026-09-25). The playbook never sent him out, so the passer had
    # no outlet; he blocks first and runs a flat as the checkdown if nobody comes. Drawn after
    # everything above, so every earlier draw lands on the same player it always did.
    checkRelease = ()
    if CHECK_RELEASE or spec.get('rb'):
        pl = draw(rng, 'RB', ('off', 'rb'))
        recs['rb'] = {'route': spec.get('rb') or 'checkdown', 'quickness': pl['agility'], **_sizeOf(pl),
                      'physicality': pl['power'], 'instinct': pl['instinct'], 'focus': pl['focus'],
                      'hands': pl['hands'], 'speed': pl['speed'],
                      'discipline': pl['discipline'], 'creativity': pl['creativity'], 'xFactor': pl['x_factor'],
                      'vision': pl['vision'], 'reach': float(pl.get('reach') or 80.0)}
        checkRelease = () if spec.get('rb') else ('rb',)
    # the defense's own call, drawn last so every earlier draw lands where it always did
    expects = (EXPECTS_CALL if EXPECTS_CALL is not None else defenseExpects(sit, rng)) if (sit is not None and DEFENSE_READS) else None
    return (
        {'qb':{'instinct':qb['instinct'],'focus':qb['focus'],
               'poise':qb['focus']*0.5+qb['discipline']*0.5,   # real poise proxy
               'agility':qb['agility'],'accuracy':qb['accuracy'],
               # ⚠️ THE REST OF HIM. The passer's body on the field got none of these, so every
               # quarterback in the league scrambled, ran and threw with an 80 in each.
               'speed':qb['speed'],'armStrength':qb['arm_strength'],'power':qb['power'],
               'discipline':qb['discipline'],'creativity':qb['creativity'],
               'xFactor':qb['x_factor'],'vision':qb['vision'],
               'pressureHandling':float(qb.get('pressure_handling') or 0.0), **_sizeOf(qb)}},
        {'rushers':rushers,'coverage':covd,'attrs':profAttrs,'speeds':profSpeeds,
         'expects': expects, 'front': defenseFront(sit, expects) if expects else None, 'blitz': blitz},
        {'receivers':recs,'order':spec['order'],'patience':spec['pat'],'name':nm,
         # ⚠️ THE HARNESS IS THE PLAY CALLER, so it picks the set. Uniform on purpose: there is
         # no play caller in this engine to have a tendency, and a flat draw shows every set.
         'formation':form,
         # drawn LAST, so every draw above lands on the same player it always did
         'situation': sit, 'checkRelease': checkRelease, 'calledTier': calledTier,
         'screen': spec.get('screen'), 'rollout': spec.get('rollout', 0.0),
         'playAction': spec.get('playAction', False)}, spec['depth'], rushers, qb)


def run(n=16000, seed=90210):
    # ⚠️ EACH PLAY ITS OWN STREAM (2026-10-06). One stream ran through every play, so a change that took even one extra
    # draw -- a second roll at a contested catch -- shifted every play after it, and a before/after compared two
    # different samples: sacks read 4.6% against 6.0% for a change made after the ball was thrown.
    o=collections.Counter(); pr=0; rows=[]
    rq=collections.defaultdict(lambda:[0,0]); qbb=collections.defaultdict(lambda:[0,0]); samples=[]
    for i in range(n):
        rng=random.Random(seed*1000003+i)
        offense, defense, concept, depth, rushers, qb = buildPass(rng)
        r=initiative.resolve(offense, defense, concept, depth, rng)
        o[r['outcome']]+=1
        if r['pressured']: pr+=1
        if r['outcome']=='complete': rows.append((r['sepAtCatch'],r['yac'],r['airYards']))
        rr=st.mean([x['rating'] for x in rushers])
        samples.append((rr,r['outcome']=='sack'))
        pres=qb['instinct']*.4+(qb['focus']*.5+qb['discipline']*.5)*.35+qb['agility']*.25
        k='elite' if pres>84 else 'poor' if pres<78 else 'mid'
        qbb[k][0]+=1; qbb[k][1]+=(r['outcome']=='sack')
    # ⚠️ BAND ON THE ACTUAL SAMPLED SPREAD, not on a pool mean. Rushers are drawn from two
    # different pools here, so a pivot taken from one of them mislabels the other.
    vals=sorted(x[0] for x in samples)
    lo,hi=vals[len(vals)//3],vals[2*len(vals)//3]
    for rr,sk in samples:
        b='poor' if rr<lo else 'elite' if rr>hi else 'mid'
        rq[b][0]+=1; rq[b][1]+=sk
    if VERBOSE: print(f"  rusher rating terciles: <{lo:.1f} | {lo:.1f}-{hi:.1f} | >{hi:.1f}"
          f"   (spread {vals[0]:.1f} to {vals[-1]:.1f})")
    return o,pr,rows,rq,qbb,n


# ⚠️ THE MEASUREMENT IS BEHIND A `__main__` GUARD, AND IT DID NOT USED TO BE. The whole pass
# harness sat at module level, so `realrun_check.py` -- which imports this one purely for its
# ROSTER POOL -- silently ran 18,000 pass plays first, about fifteen minutes, before printing a
# single run number. A three-seed run baseline paid it three times, and any probe that wanted
# the pool paid it to ask one question.
#
# ⚠️ IT COSTS ONE CONVENIENCE, DELIBERATELY: `realrun_check.py` no longer prints BOTH phases from
# one invocation. Run this file directly for the pass numbers. That convenience is what made the
# capture-by-grep rule necessary in the first place, and a harness that cannot be imported
# without running is not a pool, it is a side effect.
def main():
    import coverage as _c
    global VERBOSE
    VERBOSE=True
    o,pr,rows,rq,qbb,n=run(n=18000,seed=777)
    att=o['complete']+o['incomplete']+o['interception']
    yac=[y for _s,y,_a in rows]
    print(f"\n=== REAL ROSTERS, re-tuned, n={n}, fresh seed ===\n")
    print(f"  {'':<17}{'REAL':>8}{'synth':>8}{'target':>8}{'sim':>8}")
    for lbl,v,syn,real,sim in (
      ('sack %',100*o['sack']/n,6.04,7.0,4.36),
      ('pressure %',100*pr/n,32.27,35.0,None),
      ('press->sack',100*o['sack']/pr,18.73,20.0,None),
      ('completion %',100*o['complete']/att,64.50,65.0,73.5),
      ('INT % of att',100*o['interception']/att,2.25,2.3,0.45),
      ('YAC mean',st.mean(yac),3.62,4.7,None),
      ('yds/completion',st.mean([a+y for _s,y,a in rows]),12.79,11.2,None)):
        sm=f"{sim:>8.2f}" if sim else f"{'-':>8}"
        print(f"  {lbl:<17}{v:>8.2f}{syn:>8.2f}{real:>8.1f}{sm}")
    print("\n  sack% by PASS RUSH:  ", "  ".join(f"{b} {100*rq[b][1]/rq[b][0]:.2f}%" for b in ('poor','mid','elite') if rq[b][0]))
    print("  sack% by QB PRESENCE:", "  ".join(f"{b} {100*qbb[b][1]/qbb[b][0]:.2f}%" for b in ('poor','mid','elite') if qbb[b][0]))
    print("  synthetic claimed:    rush 3.25/6.78/9.97   presence 8.78/6.91/3.41")


if __name__ == "__main__":
    main()
