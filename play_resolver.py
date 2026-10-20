"""The seam between play CALLING and play RESOLUTION.

    resolution: given the state, the call, and the personnel, what happened?

⚠️ THIS SHIPS NO BEHAVIOUR CHANGE, AND THAT IS THE POINT. `docs/PLAY_RESOLVER_CONTRACT.md`
step 2: put an interface in front of the existing resolver, with the existing resolver
behind it, and prove the seam while the old model is still the one running. Everything
after it — initiative passing, then runs, then kicks — becomes an A/B against a control
arm rather than a rewrite with nothing to compare against.

⚠️ THE DISPATCH CONSUMES NO RANDOMNESS. That is what makes "no behaviour change" provable
rather than asserted: with `legacy` selected, the RNG stream is byte-identical, so any
divergence in a paired run is a real difference and not the seam.

⚠️ A RESOLVER MUTATES THE `Play`, IT DOES NOT RETURN A RESULT. Sixty fields on that object
are read by scoring, stats, attribution, play-by-play and the broadcast, and the failure
mode when one is missing is a wrong number in league history rather than a crash. See the
contract for the field-by-field list; do not invent a return value that only some consumers
know about.
"""

from typing import Optional


# ── the contract, declared ───────────────────────────────────────────────────
# ⚠️ IT WAS NEVER WRITTEN DOWN IN CODE, only in `docs/PLAY_RESOLVER_CONTRACT.md`, and that
# is the whole reason a missing field is silent: `Play.__init__` sets 86 defaults, so a
# resolver that never touches `isPassCompletion` leaves it False — which does not read as
# "nobody answered", it reads as an incompletion, forever, in league history.
#
# Declaring it lets the seam CHECK, and turns "quietly wrong" into "loudly incomplete".
CONTRACT = {
    # Group 1 — the play cannot be scored without these.
    # ⚠️ `isSack` was not in the contract doc's Group 1 list and belongs there: the team
    # sack column, the play text and the per-tier passing aggregates all key off it, so a
    # resolver that omits it books a sack as an ordinary incompletion — measured at 0.00
    # sacks a game in the first live A/B.
    'outcome': ('yardage', 'playType', 'playResult', 'isPassCompletion',
                'isInterception', 'passIsDropped', 'isFumble', 'isFumbleLost', 'isSack'),
    # Group 2 — who gets the credit and the blame. Feeds WPA, MVP, All-Pro.
    'attribution': ('receiver', 'tackledBy', 'interceptedBy', 'passBlockers',
                    'selectedTarget'),
    # Group 4 — what a viewer sees. Only the fields a passing resolver can answer
    # exactly are listed; the craft, run and anomaly fields belong to layers that decide
    # them elsewhere, and auditing for them would report a permanent false gap.
    'narrative': ('passType', 'intendedPassTier'),
}

# ⚠️ GROUP 3 IS NOT IN `CONTRACT` AND THAT IS DELIBERATE. Those 25 are STAT KEYS written
# onto Player objects through `addAdvanced`, not fields on the `Play` — the audit above
# compares Play attributes and would report every one of them as missing forever. They
# need their own check, against the player's stat dict, which is the natural next step now
# that the Play side is covered.
# ⚠️ AND THE TEAM AGGREGATES ARE NOT IN THE CONTRACT AT ALL. Every one of the 25 below is
# a PLAYER stat. `gameDefenseStats` is what the games table sums into `home_sacks` and
# `home_pass_yards`, so a resolver can write all 25 correctly and still leave the box score
# empty — measured in the first live A/B at 0.00 sacks and 0.0 pass yards a game.
TEAM_STAT_KEYS = ('sacks', 'ints', 'passYardsAlwd', 'totalYardsAlwd', 'fumRec')

GROUP_THREE_STAT_KEYS = (
    'throws', 'throwQualitySum', 'badThrows', 'goodThrows', 'airYardsSum', 'sacked',
    'yardsAfterContact', 'brokenTackles', 'moveAttempts', 'tackleAttempts', 'stuffs',
    'gapQualitySum', 'contestedTargets', 'contestedCatches', 'bailouts', 'punts',
    'puntYards', 'puntsInside20', 'puntsInside10', 'puntTouchbacks', 'puntReturns',
    'puntReturnYards', 'puntReturnTds', 'fairCatches', 'muffs',
)

# Fields that belong to plays a given resolver legitimately declines — a kick's result is
# not a passing resolver's to write, and calling it "missing" would train people to ignore
# the audit, which is worse than not having one.
NOT_MINE = {
    'pass': ('isFgGood', 'isFgBlocked', 'sneakConverted', 'runner', 'kicker',
             'forcedFumbleBy'),
}

# ⚠️ OFF IN PRODUCTION. The audit snapshots and compares ~13 attributes per play, which is
# cheap but not free, and a league does not need to check a resolver that has been running
# for a season. Tests and A/B runs turn it on.
AUDIT = False
_report = []


def auditReport():
    """What each audited play left unwritten, newest last."""
    return list(_report)


def clearAudit():
    _report.clear()


def knownStatKeys():
    """Every (category, key) the stat tracker will actually accept.

    ⚠️ AN UNKNOWN KEY IS SILENTLY DROPPED, TWICE OVER. `StatTracker.add_stat` tests
    `subcategory in self.game_stats_dict[category]` and simply does nothing when it is
    not there, and `Player.addAdvanced` wraps the whole call in a bare except because "a
    metric must never break play resolution". Both are defensible on their own and
    together they mean a resolver can write `throwz` for a whole season and nothing —
    not a log line, not a test — will ever say so.
    """
    from stats_optimization import get_optimized_stats
    legacy = get_optimized_stats().to_legacy_dict()
    out = set()
    for category, block in legacy.items():
        if isinstance(block, dict):
            for key in block:
                out.add((category, key))
    return out


def unknownStatKeys(pairs):
    """Which of these (category, key) pairs the tracker would silently drop."""
    known = knownStatKeys()
    return [p for p in pairs if p not in known]


def _snapshot(play):
    out = {}
    for group in CONTRACT.values():
        for f in group:
            out[f] = getattr(play, f, _MISSING)
    return out


class _Missing:
    def __repr__(self):
        return '<never declared>'


_MISSING = _Missing()


def _record(play, before, resolverName, kind):
    unwritten = []
    for group, fields in CONTRACT.items():
        for f in fields:
            if getattr(play, f, _MISSING) is before.get(f):
                unwritten.append(f'{group}.{f}')
    skip = set(NOT_MINE.get(kind, ()))
    unwritten = [u for u in unwritten if u.split('.', 1)[1] not in skip]
    if unwritten:
        _report.append({'resolver': resolverName, 'kind': kind,
                        'unwritten': unwritten})


class PlayResolver:
    """What any resolver must be able to do.

    Each method takes the live `Play` and mutates it. Returning anything is optional and
    ignored — the contract is the object's fields.
    """

    name = 'abstract'

    def passPlay(self, play, playKey):
        raise NotImplementedError

    def runPlay(self, play):
        raise NotImplementedError

    # ⚠️ THE CLOCK PLAYS ARE OPTIONAL AND THE DEFAULT DOES NOTHING. A kneel and a spike were never
    # behind the seam: `Play.kneel` / `Play.spike` set their own fields (-1 / 0 yards, the clock),
    # and those stay the game's. A resolver that puts them on a field (`physical_resolver`) overrides
    # these to replace the yards; one that does not leaves the legacy play exactly as it was, and
    # consumes no randomness doing it.
    def kneelPlay(self, play):
        return None

    def spikePlay(self, play):
        return None


class LegacyResolver(PlayResolver):
    """The resolver that has always been running, reached through the seam.

    It delegates straight back into `Play`'s own methods, which are unchanged and merely
    renamed. Keeping the code where it is — rather than moving two thousand lines into
    this file — is deliberate: a move that large cannot be reviewed for behaviour change,
    and the whole value of this step is that there is nothing to review.
    """

    name = 'legacy'

    def passPlay(self, play, playKey):
        return play._legacyPassPlay(playKey)

    def runPlay(self, play):
        return play._legacyRunPlay()


_RESOLVERS = {'legacy': LegacyResolver()}
_active = 'legacy'


def useFromEnv():
    """Select a resolver from `FLOOS_RESOLVER`, for A/B runs.

    ⚠️ RAISES on an unknown name rather than falling back. An A/B whose test arm quietly
    ran the control measures nothing and looks like a null result, which is the most
    expensive kind of wrong answer available here.
    """
    import os
    name = os.environ.get('FLOOS_RESOLVER')
    if name:
        use(name)
    return _active


def register(resolver: PlayResolver) -> None:
    _RESOLVERS[resolver.name] = resolver


def use(name: str) -> None:
    """Select a resolver by name. Unknown names raise rather than silently falling back —
    a typo that quietly runs the old model would make an A/B measure nothing."""
    if name not in _RESOLVERS:
        raise ValueError(f"no such play resolver: {name!r} "
                         f"(have {sorted(_RESOLVERS)})")
    global _active
    _active = name


def active() -> PlayResolver:
    return _RESOLVERS[_active]


def dispatch(play, kind, *args):
    """Run the active resolver, auditing the contract when asked.

    ⚠️ THE FAST PATH IS UNCHANGED AND CONSUMES NO RANDOMNESS. With `AUDIT` off this is one
    attribute lookup and a call, which is what makes the seam provably free — see
    `test_resolver_seam`. The audit is a development instrument, not part of the model.
    """
    # ⚠️ A GAME MAY CARRY ITS OWN (`Game._choosePhysical`): sixteen games run at once and each keeps the engine it
    # kicked off with, so a switch flipped mid-day never changes a game in progress
    name = getattr(getattr(play, 'game', None), '_resolverName', None) or _active
    resolver = _RESOLVERS[name]
    fn = getattr(resolver, kind)
    if not AUDIT:
        return fn(play, *args)
    before = _snapshot(play)
    result = fn(play, *args)
    _record(play, before, resolver.name, kind.replace('Play', ''))
    return result


def activeName() -> str:
    return _active
