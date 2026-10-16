"""The initiative model behind the play-resolution seam. GROUP 1 ONLY, and OFF by default.

`docs/PLAY_RESOLVER_CONTRACT.md` step 3. The contract is ~35 fields across four groups
plus 25 stat keys, and this populates the first group — the ones without which a play
cannot be scored at all. Groups 2 to 4 are NOT done and are listed at the bottom.

⚠️ REGISTERED BUT NEVER SELECTED. `play_resolver.use('initiative')` is an explicit act.
Nothing here runs until somebody asks for it, and the seam raises on an unknown name so a
typo cannot quietly leave the control arm running.

⚠️ THE FAILURE MODE IS A WRONG NUMBER, NOT A CRASH. Every field below is read by scoring,
the drive, the stat tables or the client. A resolver that returns "8 yards" and forgets
`isPassCompletion` does not raise — the completion percentage in league history is simply
wrong from then on. That is why this ships one group at a time, verified against the
legacy resolver field by field, rather than all at once.
"""

import random as _random

import initiative as _init
import play_resolver as _seam


# What the initiative model calls an outcome, and what the engine calls it.
_OUTCOME = {
    'complete': 'complete',
    'incomplete': 'incomplete',
    'interception': 'interception',
    'sack': 'sack',
    'throwaway': 'incomplete',      # a ball thrown away IS an incompletion to the engine
}



def _live(player):
    """The attributes the player is actually PLAYING at, not the ones on his card.

    ⚠️ `.attributes` IS THE PROFILE AND `gameAttributes` IS THE GAME. The engine deep-copies
    the profile at kickoff and applies league compression, funding morale, fatigue, team
    disposition, the form offset and the mental soft cap to the copy -- so reading the
    profile silently opts a resolver out of every pre-game system in the sim. CLAUDE.md
    records the identical fault on the defensive side, where it meant
    `LEAGUE_COMPRESSION_FACTOR` never touched half the game.

    ⚠️ IT IS NOT A WASH, IT IS DIRECTIONAL. Compression pulls toward
    `LEAGUE_COMPRESSION_MEAN` (84) and quarterback accuracy sits below it: measured over the
    live pool, profile accuracy means 76.7 against a compressed 80.7, so the resolver was
    handing the model a worse passer than the engine plays at -- on-target 0.702 against
    0.738 -- and narrowing nothing, since the profile band 60-94 is nearly three times the
    compressed 73.2-88.5. It is why the harness predicted 66.3% completions and the engine
    produced 59.2%.
    """
    return getattr(player, 'gameAttributes', None) or getattr(player, 'attributes', None)


class InitiativeResolver(_seam.PlayResolver):

    name = 'initiative'

    def passPlay(self, play, playKey):
        import floosball_game as _fg
        book = _fg.passPlayBook[playKey]
        play.play = book
        play.playType = _fg.PlayType.Pass
        play.passer = play.offense.rosterDict['qb']
        if play.passer is None:
            # ⚠️ Mirrors the legacy resolver's own guard exactly, including the result it
            # leaves behind. A team with no quarterback is a data fault, not a play.
            play.yardage = 0
            play.isPassCompletion = False
            play.playResult = _fg.PlayResult.SecondDown
            return

        result = _init.resolve(
            self._offense(play),
            self._defense(play),
            self._concept(play, book),
            self._dropbackDepth(book),
            rng=_random,
            # ⚠️ WHERE ON THE FIELD THIS IS. Without it every snap resolves from the same
            # imaginary yard line and the red zone stops being small.
            yardsToEndzone=float(getattr(getattr(play, 'game', None),
                                         'yardsToEndzone', None) or 75.0))
        self._applyGroupOne(play, result, _fg)
        self._applyGroupTwo(play, result)
        self._applyGroupThree(play, result)
        self._applyGroupFour(play, result, book, _fg)
        return result

    def runPlay(self, play):
        # ⚠️ RUNS ARE NOT BUILT. The contract is explicit that a run is its own model and
        # not a port of the passing one, so this hands the play back to the resolver that
        # can actually finish it rather than half-resolving it. Deliberately a delegation
        # and not a NotImplementedError: a league cannot stop for a missing feature, and a
        # partial resolver that mutates half the contract is worse than one that declines.
        return play._legacyRunPlay()

    # ── inputs ───────────────────────────────────────────────────────────────
    def _offense(self, play):
        qb = play.passer
        a = _live(qb)
        return {'qb': {'instinct': getattr(a, 'instinct', 78),
                       'focus': getattr(a, 'focus', 78),
                       'poise': (getattr(a, 'focus', 78) * 0.5
                                 + getattr(a, 'discipline', 78) * 0.5),
                       'agility': getattr(a, 'agility', 78),
                       'accuracy': getattr(a, 'accuracy', 78)}}

    def _defense(self, play):
        """The rush and the coverage, from the defence actually on the field.

        ⚠️ FLOOSBALL DERIVES DEFENSIVE POSITIONS FROM OFFENSIVE ONES — QB->S, RB->LB,
        WR->CB, TE->DE — so the men covering are the same six players, read through their
        defensive attributes. Inventing a separate defensive roster here would be a
        different league from the one the standings describe.
        """
        import coverage as _cov
        d = play.defense.rosterDict
        te, rb = d.get('te'), d.get('rb')

        def _rush(p):
            a = _live(p)
            return {'name': getattr(p, 'name', 'rusher'),
                    'rating': self._passRush(a),
                    'speed': getattr(a, 'speed', 80.0) if a else 80.0,
                    'blocker': self._protection(play)}

        # The front: the tight end and the back are the end and the linebacker.
        rushers = [_rush(p) for p in (te, te, rb, rb) if p is not None]
        if not rushers:
            rushers = [{'name': 'r', 'rating': 80.0, 'speed': 80.0,
                        'blocker': self._protection(play)}]

        # ⚠️ THE DEFENSE ALREADY DECIDED WHETHER TO BLITZ AND THE RESOLVER WAS NOT ASKING.
        # `getDefensiveScheme` returns a `blitzPackage` every play, off the defensive
        # gameplan's `blitzFrequency` and the situation, and the legacy pass play reads it.
        # Ignoring it did not merely cost a little pressure -- it removed nearly every sack
        # in the model. Bisected against the rate authority, dropping the extra rusher takes
        # sacks 7.66% -> 1.13% and pressure 36.8% -> 16.6%, because A BLOCKED FOUR-MAN RUSH
        # ESSENTIALLY NEVER GETS HOME: the free rusher is where the sacks come from, and the
        # resolver was fielding a defense that never sent one. Every other input difference
        # measured under a point.
        blitzers = self._blitzers(play, rushers)
        rushers = rushers + blitzers

        # ⚠️ PRESS/OFF AND MAN/ZONE ARE ORTHOGONAL, AND FLATTENING THEM COST THE CATCH ITS
        # SPACE. `coverage.py` speaks alignment -- press concedes nothing at the release
        # (1.0 yard of cushion) and off keeps everything in front (6.0) -- while the engine
        # speaks assignment, MAN / ZONE / MATCH. The resolver hardcoded `PRESS`, so every
        # corner in the league jammed on every snap, which is not a coverage any defense
        # plays: a zone corner BAILS, which is exactly what `OFF` describes.
        #
        # ⚠️ AND PRESS IS A CHOICE WITHIN MAN, NOT A SYNONYM FOR IT. Mapping MAN straight to
        # press would put the league near 50% press against a real ~15-20% of snaps, so the
        # roll goes through the defense's own `aggressiveness` -- a gambling secondary jams,
        # a conservative one plays off, and neither is a constant.
        technique = self._technique(play)
        coverage = {}
        for slot, coverer in (('wr1', d.get('wr1')), ('wr2', d.get('wr2')),
                              ('te', d.get('qb')), ('rb', d.get('rb'))):
            if coverer is None:
                continue
            a = _live(coverer)
            kind = {'wr1': 'cb', 'wr2': 'cb', 'te': 's', 'rb': 'lb'}.get(slot, 'cb')
            coverage[slot] = {
                'coverage': self._coverage(a, kind),
                'physicality': getattr(a, 'power', 78.0),
                'instinct': getattr(a, 'instinct', 78.0),
                'focus': getattr(a, 'focus', 78.0),
                'speed': getattr(a, 'speed', 78.0),
                'ballSkills': getattr(a, 'hands', 78.0),
                'technique': technique, 'readChance': 0.35, 'closing': 1.0}
        cov = self._scheme(play)
        cov = getattr(cov.get('coverageType'), 'value', 'man') if cov else 'man'
        return {'rushers': rushers, 'coverage': coverage, 'coverageType': cov,
                'attrs': self._fieldAttrs(play, play.defense)}

    @staticmethod
    def _passRush(attrs) -> float:
        """A defender's pass rush, derived the same way `realroster_check.py` derives it.

        ⚠️ THERE IS NO `passRush` ATTRIBUTE, and reading one silently handed every rusher
        the same league-average default. `getattr(a, 'passRush', 80.0)` never found a
        value, so a great front and a poor one were identical — the sack rate in the live
        A/B came out around 2% against the 7.04% the same model measures offline, and the
        matchup response built into the pocket could not reach the engine at all.
        ⚠️ The formula is COPIED from the rate authority rather than invented, so the two
        harnesses cannot disagree about what a pass rush is.
        """
        if attrs is None:
            return 80.0
        g = lambda n: float(getattr(attrs, n, 80.0) or 80.0)
        return 0.4 * g('power') + 0.3 * g('speed') + 0.2 * g('agility') + 0.1 * g('instinct')

    @staticmethod
    def _coverage(attrs, kind: str) -> float:
        """Coverage, from the engine's OWN defensive rating calculators — the same ones
        the rest of the sim uses to say how good a corner is. There is no `coverage`
        attribute either, so this had the identical silent-default fault."""
        if attrs is None:
            return 78.0
        fn = {'cb': '_calculateCBRating', 's': '_calculateSafetyRating',
              'de': '_calculateDERating', 'lb': '_calculateLBRating'}.get(kind)
        try:
            return float(getattr(attrs, fn)())
        except Exception:
            return 78.0



    def _technique(self, play):
        """Press or off, from what the defense actually called."""
        import coverage as _cov
        import gameplan as _gp
        scheme = self._scheme(play)
        cov = scheme.get('coverageType') if scheme else None
        if cov is _gp.CoverageType.ZONE:
            return _cov.OFF                     # a zone corner bails, by definition
        g = getattr(play, 'game', None)
        gp = None
        if g is not None:
            isHome = (g.offensiveTeam == g.homeTeam)
            gp = g.awayDefGameplan if isHome else g.homeDefGameplan
        aggr = float(getattr(gp, 'aggressiveness', 0.5) or 0.5)
        # MATCH starts as zone and only converts, so it presses at half the rate man does.
        rate = aggr * (0.5 if cov is _gp.CoverageType.MATCH else 1.0)
        return _cov.PRESS if _random.random() < rate else _cov.OFF

    def _blitzers(self, play, front):
        """The extra rusher the defensive call sent, unblocked.

        ⚠️ HE COMES IN WITH NO BLOCKER, WHICH IS THE POINT. `blocker: None` is what makes
        him a free runner; giving him the line's protection makes him a fifth body the
        pocket absorbs and reproduces the no-sack league exactly.

        ⚠️ AND IT STAMPS `blitzedBy` THE WAY THE ENGINE DOES. The legacy path calls
        `_captureBlitzer` so the play text can name who came, and a resolver that rushes an
        anonymous extra man silently drops a narrative field the engine promises.
        """
        scheme = self._scheme(play)
        pkg = scheme.get('blitzPackage') if scheme else None
        if pkg is None:
            return []
        g = play.game
        isHome = (g.offensiveTeam == g.homeTeam)
        play._captureBlitzer(scheme, g.awayDefGameplan if isHome else g.homeDefGameplan)
        d = play.defense.rosterDict
        # An all-out blitz sends more than one man; the named packages send exactly one.
        picks = [d.get('rb'), d.get('qb')] if getattr(pkg, 'name', '') == 'ALL_OUT' \
            else [d.get('rb')]
        out = []
        for i, p in enumerate(picks):
            a = _live(p)
            out.append({'name': getattr(p, 'name', 'blitzer') if p is not None
                        else 'the blitz',
                        'rating': self._passRush(a),
                        'speed': getattr(a, 'speed', 80.0) if a is not None else 80.0,
                        'blocker': None})
        return out

    def _scheme(self, play):
        """What the defense called, read exactly as `_legacyPassPlay` reads it.

        ⚠️ THE SITUATION LIVES ON THE GAME, NOT ON THE PLAY, and the field names differ on
        purpose: a `Play` carries `quarter`, `yardsTo1st` and `timeRemaining` while the
        `Game` it belongs to carries `currentQuarter`, `yardsToFirstDown` and
        `gameClockSeconds`. Reading the Play's own names got an AttributeError that a bare
        `except` swallowed, so the blitz simply never fired and the sack rate did not move
        -- a silent no-op that looks exactly like a fix that did not help.
        """
        import floosball_game as _g
        g = getattr(play, 'game', None)
        if g is None or not getattr(_g, 'GAMEPLAN_AVAILABLE', False) \
                or _g.getDefensiveScheme is None:
            return None
        isHome = (g.offensiveTeam == g.homeTeam)
        gp = g.awayDefGameplan if isHome else g.homeDefGameplan
        if gp is None:
            return None
        sd = (g.homeScore - g.awayScore) if isHome else (g.awayScore - g.homeScore)
        return _g.getDefensiveScheme(gp, g.down, g.yardsToFirstDown,
                                     100 - g.yardsToEndzone, sd,
                                     g.currentQuarter, g.gameClockSeconds)

    @staticmethod
    def _fieldAttrs(play, team):
        """Per-slot attributes for the field, so a contact knows who is in it."""
        out = {}
        for slot, p in (getattr(team, 'rosterDict', None) or {}).items():
            a = _live(p)
            if a is None:
                continue
            g = lambda n, d=80.0: float(getattr(a, n, d) or d)
            out[slot] = {'agility': g('agility'), 'power': g('power'),
                         'creativity': g('creativity'), 'xFactor': g('xFactor'),
                         'tackling': g('tackling', g('power')),
                         'discipline': g('discipline'), 'instinct': g('instinct'),
                         # ⚠️ THE TIGHT END IS THE RUNNER'S LEAD BLOCKER IN THE LIVE ENGINE
                         # (`Play.runPlay` takes him unconditionally and weights his blocking
                         # at 26% of the line contest), and without this his rating stopped
                         # at the resolver boundary -- every tight end in the league would
                         # have blocked at the default 80. Same silent-default family as
                         # `passRush` and `coverage`, one layer up from where it was fixed.
                         'blocking': g('blocking')}
        return out

    def _protection(self, play):
        """⚠️ THE ENGINE'S PROTECTION IS ONLY THE TE AND RB WHO STAYED IN, and that is a
        real difference from the initiative model, which has a five-man line. Passing the
        engine's `blockingModifier` straight through would describe a line that is not
        there. The line rating is league-average, and whichever of the back and the end
        stayed in blocks ON TOP of it, which is what the field already models."""
        return 80.0

    def _concept(self, play, book):
        """The routes the play call actually asks for."""
        recs = {}
        for slot, route in (book.get('routes') or {}).items():
            if not route:
                continue                     # this man is blocking, not running
            p = play.offense.rosterDict.get(slot)
            if p is None:
                continue
            a = _live(p)
            recs[slot] = {'route': route,
                          'quickness': getattr(a, 'agility', 78.0),
                          'physicality': getattr(a, 'power', 78.0),
                          'instinct': getattr(a, 'instinct', 78.0),
                          'focus': getattr(a, 'focus', 78.0),
                          'hands': getattr(a, 'hands', 78.0),
                          'speed': getattr(a, 'speed', 78.0),
                          # the two attributes that have no other job in resolution
                          'creativity': getattr(a, 'creativity', 78.0),
                          'xFactor': getattr(a, 'xFactor', 78.0),
                          'discipline': getattr(a, 'discipline', 78.0),
                          'vision': getattr(a, 'vision', 78.0),
                          'reach': getattr(a, 'reach', 78.0),
                          'routeRunning': getattr(a, 'routeRunning', None)}
        # ⚠️ THE AUTHORED READ ORDER, not just its length. `PASS_PROGRESSIONS` names who
        # the quarterback looks at and in what order; passing only `patience` threw that
        # away and left the model surveying the whole field, which selects for depth.
        # Filtered to men actually running a route, since a slot that stayed in to block
        # is not a read.
        order = tuple(s for s in (book.get('progression') or ()) if s in recs)
        # ⚠️ THE BACK CHECK-RELEASES (2026-09-25, `field_state.CheckRelease`). Every play in the
        # book sets `rb: None`, which left the passer no outlet at all; a back the play keeps in
        # now blocks first and runs a checkdown if nobody comes. He is the last read, after the
        # authored progression, which is what a checkdown is.
        checkRelease = ()
        back = play.offense.rosterDict.get('rb')
        if 'rb' not in recs and back is not None and 'rb' in (book.get('routes') or {}):
            a = _live(back)
            recs['rb'] = {'route': 'checkdown',
                          'quickness': getattr(a, 'agility', 78.0),
                          'physicality': getattr(a, 'power', 78.0),
                          'instinct': getattr(a, 'instinct', 78.0),
                          'focus': getattr(a, 'focus', 78.0),
                          'hands': getattr(a, 'hands', 78.0),
                          'speed': getattr(a, 'speed', 78.0),
                          'creativity': getattr(a, 'creativity', 78.0),
                          'xFactor': getattr(a, 'xFactor', 78.0),
                          'discipline': getattr(a, 'discipline', 78.0),
                          'vision': getattr(a, 'vision', 78.0),
                          'reach': getattr(a, 'reach', 78.0),
                          'routeRunning': getattr(a, 'routeRunning', None)}
            checkRelease = ('rb',)
        return {'receivers': recs,
                'order': order,
                'patience': len(book.get('progression') or ()) or 3,
                'checkRelease': checkRelease,
                'screen': book.get('screen'),
                'rollout': book.get('rollout', 0.0), 'playAction': bool(book.get('playAction')),
                'formation': book.get('formation')}

    def _dropbackDepth(self, book):
        """⚠️ `QbDropback` IS AN ENUM OF STEPS, NOT YARDS. Its value is 0/2/4/6 and the
        initiative model wants a depth in yards, so a raw `.value` would put a deep
        dropback at six yards and a quick one on the line of scrimmage."""
        steps = getattr(book.get('dropback'), 'value', 2)
        return {0: 3.0, 2: 5.0, 4: 7.0, 6: 9.0}.get(steps, 5.0)

    # ── Group 1: the play cannot be scored without these ─────────────────────
    def _applyGroupOne(self, play, result, _fg):
        """`yardage`, `playType`, `playResult`, `isPassCompletion`, `isInterception`,
        `passIsDropped`, `isFumble`, `isFumbleLost`.

        ⚠️ `isFgGood` / `isFgBlocked` / `sneakConverted` belong to kicks and the sneak,
        which this resolver does not handle, and are left untouched rather than set False —
        writing a field you do not own is how a resolver silently overrides one that does.
        """
        outcome = _OUTCOME.get(result['outcome'], 'incomplete')
        play.isPassCompletion = (outcome == 'complete')
        play.isInterception = (outcome == 'interception')
        # ⚠️ A DROP IS NOT AN INCOMPLETION IN THE STAT TABLES — `targets == receptions +
        # drops` is an exact identity the receiver-target fix established, so guessing here
        # would break it. The initiative model does not yet distinguish a drop from a miss,
        # so this stays False until it does rather than being approximated.
        play.passIsDropped = False
        play.isFumble = False
        play.isFumbleLost = False

        if outcome == 'complete':
            gained = int(round((result.get('airYards') or 0.0)
                               + (result.get('yac') or 0.0)))
            # ⚠️ CAPPED AT THE GOAL LINE, WHICH THE LEGACY RESOLVER DOES AND THIS DID NOT.
            # A carrier in the clear runs until somebody catches him, and the model does
            # not know where the end zone is — so a 90-yard gain was being booked with 20
            # yards of field left. Measured in the first live A/B: 53.01 combined points a
            # game against the legacy arm's 39.56, on a model that measures 65.5%
            # completions offline. The physics were never the problem.
            play.yardage = min(gained, play.game.yardsToEndzone)
        elif outcome == 'sack':
            # ⚠️ `isSack` IS THE FLAG THE ENGINE KEYS OFF, and nothing here set it: the
            # team sack column, the play text and the per-tier passing aggregates all test
            # it, so a sacked play read as an ordinary incompletion. Measured: 0.00 sacks
            # a game in the A/B against the legacy arm's 4.36, while the passer's own
            # `sacked` stat was being written correctly the whole time.
            play.isSack = True
            play.yardage = -int(round(abs(result.get('sackYards') or 6)))
            try:
                play.defense.gameDefenseStats['sacks'] += 1
            except Exception:
                pass
        else:
            play.yardage = 0

        play.playResult = self._downResult(play, _fg)

    # ── Group 2: who gets the credit, and the blame ──────────────────────────
    # ⚠️ THIS FEEDS WPA, WHICH FEEDS MVP AND ALL-PRO. A resolver that returns yards and
    # names nobody empties the DEFENSIVE half of the value metric in silence — and
    # CLAUDE.md records that defensive WPA is attributed to the individual playmaker
    # rather than split across the unit, precisely so the ballot does not cluster. A
    # missing tackler is not a missing detail, it is a missing ballot.
    #
    # ⚠️ THE ENGINE WANTS PLAYER OBJECTS AND THE MODEL RETURNS SLOTS. Everything here is a
    # lookup, and a slot with nobody in it stays None rather than becoming a placeholder.
    _DEFENSIVE_SLOT = {'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te', 'lb': 'rb', 's': 'qb'}

    def _defender(self, play, slot):
        """The player who lines up at this DEFENSIVE slot — which is an OFFENSIVE player on
        the other team, because floosball derives the positions."""
        if not slot:
            return None
        return play.defense.rosterDict.get(self._DEFENSIVE_SLOT.get(slot, slot))

    def _applyGroupTwo(self, play, result):
        target = result.get('target')
        play.receiver = play.offense.rosterDict.get(target) if target else None
        play.selectedTarget = play.receiver

        # ⚠️ A THROWAWAY HAS NO TARGET, AND THE PLAY TEXT ASSUMES ONE. `formatPlayText`
        # reaches straight for `self.play.receiver.name` on an incompletion, because the
        # legacy resolver ALWAYS threw at somebody — it has no concept of a ball thrown
        # away. The initiative model does, so the first live A/B crashed 580 times on one
        # AttributeError. Found in minutes by running it; not by any unit test, because
        # every one of them stopped at the resolver's own boundary.
        #
        # ⚠️ NAMED FOR THE TEXT, NOT BOOKED AS A TARGET. He is who the quarterback was
        # looking at, which is what the feed needs to say; crediting him with a target
        # would break `targets == receptions + drops`, so `selectedTarget` stays None.
        if play.receiver is None:
            for slot in (play.play.get('progression') or ()):
                p = play.offense.rosterDict.get(slot)
                if p is not None:
                    play.receiver = p
                    break

        play.tackledBy = self._defender(play, result.get('tackledBy'))
        play.interceptedBy = self._defender(play, result.get('interceptedBy'))

        # ⚠️ NOT MODELLED, AND LEFT ALONE RATHER THAN ZEROED. There are no fumbles in the
        # initiative model yet, so `forcedFumbleBy` has no honest value — and `runner` and
        # `kicker` belong to plays this resolver declines. Setting them None would look
        # like an answer.
        play.passBlockers = [p for p in (play.offense.rosterDict.get('te'),
                                         play.offense.rosterDict.get('rb'))
                             if p is not None and not self._isRunningARoute(play, p)]

    def _isRunningARoute(self, play, player):
        routes = (play.play or {}).get('routes') or {}
        for slot, route in routes.items():
            if route and play.offense.rosterDict.get(slot) is player:
                return True
        return False

    # ── Group 3: the stat keys, which are league history ─────────────────────
    # ⚠️ THE PRODUCTION LEAGUE HAS 15+ SEASONS AND THE DESIGN PILLARS FORBID WIPING
    # RECORDS, so every key here has to keep its MEANING, not merely get a value. A key
    # written with the wrong meaning is worse than one left alone: it looks answered.
    #
    # ⚠️ AND THEY ARE BANKED AT RELEASE, NOT BY OUTCOME. CLAUDE.md records what the other
    # reading costs — booking a TARGET by outcome put league catch rate at 94.3% against a
    # real ~65%, because an incompletion never reached the receiver's line at all.
    #
    # Only 9 of the contract's 25 belong to a passing resolver. Six are carrier stats that
    # the run model owns and ten are punting, which this resolver declines.
    def _applyGroupThree(self, play, result):
        from stat_tracker import StatCategory as _SC
        passer = play.passer
        if passer is None:
            return
        rs = getattr(play.game, 'isRegularSeasonGame', True)

        if result['outcome'] == 'sack':
            passer.addAdvanced(_SC.PASSING, 'sacked', 1, rs)
            return

        if result.get('throwQuality') is None:
            return                       # nothing left the hand

        # ⚠️ THE BOX SCORE IS NOT IN THE CONTRACT AT ALL. Its 25 keys are ADVANCED
        # metrics; attempts, completions, yards and touchdowns are basic stats written
        # through their own `Player` methods, and team pass yards are summed straight out
        # of `gameStatsDict['passing']['yards']`. Measured in the A/B: 0.0 pass yards a
        # game for a resolver that was booking every advanced key correctly. Same class of
        # hole as the team aggregates — the contract describes what is INTERESTING, not
        # what the box score needs.
        # ⚠️ A TARGET IS BOOKED AT RELEASE, not by outcome (CLAUDE.md): `targets ==
        # receptions + drops` is an exact identity, and booking by outcome put league catch
        # rate at 94.3% against a real ~65%.
        passer.addPassAttempt(rs)
        if play.receiver is not None and result.get('target'):
            play.receiver.addRcvPassTarget(rs)

        if result['outcome'] == 'complete':
            passer.addCompletion(rs)
            # ⚠️ THE TOUCHDOWN IS NOT THIS RESOLVER'S TO BOOK, AND CREDITING IT HERE COST
            # THREE THINGS AT ONCE. Reaching the end zone is not scoring: under Contested
            # Scoring the score is PROVISIONAL until the scorer wins a contest, and the
            # engine books the touchdown afterwards -- at `floosball_game.py:14312` on the
            # contested path and `:10370` on the plain one -- so booking it here was a
            # DOUBLE COUNT on every banked score and a phantom on every stuffed one.
            # Measured over 463 games, the box score claimed 3.76 offensive touchdowns a
            # team against a scoreline that can only account for about 2.8: it implied 28.3
            # points a team where 22.7 were actually scored. The legacy arm's gap runs the
            # other way (-2.7, from defensive scores and safeties the offensive counters
            # never see), which is what makes the sign of the error the tell.
            #
            # ⚠️ AND THE YARDS WERE BEING DROPPED WITH IT. `add_pass_td` credits the
            # touchdown and fantasy points and NO YARDAGE -- legacy's own comment at the
            # scoring block says "the yards were already credited during the play" -- so an
            # `if scored: td else: yards` split silently threw away the yardage of every
            # scoring play.
            #
            # ⚠️ AND IT PAID THE FANTASY POINTS TWICE. `add_pass_td` calls
            # `add_fantasy_points(4)`, so a double-booked touchdown double-paid the
            # metagame that the whole app is built on.
            #
            # Yards always; the score belongs to whoever decides it actually counted.
            passer.addPassYards(play.yardage, rs)
            if play.receiver is not None:
                play.receiver.addReceiveYards(play.yardage, rs)
                play.receiver.addReception(rs)
                play.receiver.addYAC(int(round(result.get('yac') or 0.0)), rs)
        elif result['outcome'] == 'interception':
            passer.addInterception(rs)
        else:
            passer.addMissedPass(rs)

        passer.addAdvanced(_SC.PASSING, 'throws', 1, rs)
        passer.addAdvanced(_SC.PASSING, 'airYardsSum', float(result.get('airYards') or 0.0), rs)

        # ⚠️ THE CONTRACT'S 25 KEYS ARE ALL PLAYER STATS, AND THE TEAM AGGREGATES ARE NOT
        # IN IT AT ALL. `gameDefenseStats` is what the games table sums into `home_sacks`
        # and `home_pass_yards`, so a resolver can write every player stat correctly and
        # still leave the box score empty — measured in the A/B as 0.00 sacks and 0.0 pass
        # yards a game while the passer's own `sacked` was being booked the whole time.
        # The legacy resolver makes four of these writes and the contract mentions none.
        try:
            if result['outcome'] == 'complete':
                play.defense.gameDefenseStats['passYardsAlwd'] += play.yardage
                play.defense.gameDefenseStats['totalYardsAlwd'] += play.yardage
            elif result['outcome'] == 'interception':
                play.defense.gameDefenseStats['ints'] += 1
        except Exception:
            pass

        receiver = play.receiver
        if receiver is not None and result.get('contested'):
            receiver.addAdvanced(_SC.RECEIVING, 'contestedTargets', 1, rs)
            if result['outcome'] == 'complete':
                receiver.addAdvanced(_SC.RECEIVING, 'contestedCatches', 1, rs)

    # ⚠️ NOT WRITTEN, AND THIS IS THE POINT OF THE GROUP.
    #   throwQualitySum / badThrows / goodThrows / bailouts all key off a 0-100 THROW
    #   QUALITY with `BAD_THROW_THRESHOLD` at 45. The initiative model has no such number —
    #   `coverage.onTargetChance` is a PROBABILITY, and scaling it to 0-100 is a different
    #   distribution wearing the same units. Measured over 1,203 throws it gives a mean of
    #   51.6 against the engine's documented 66.6 and a bad-throw rate of 40.6% against
    #   7.6%: the same key, five times the value, written permanently into league history.
    #   They wait until the model produces a comparable quality, because a wrong meaning is
    #   worse than a missing one.
    #   yardsAfterContact / brokenTackles / moveAttempts / tackleAttempts / stuffs /
    #   gapQualitySum belong to the RUN model, which this resolver declines.
    #   The ten punt keys belong to the kicking model, which does not exist.

    # ── Group 4: what a viewer sees ──────────────────────────────────────────
    # ⚠️ THIS GROUP IS WHY A RESOLVER RETURNING ONLY NUMBERS PRODUCES A GAME NOBODY CAN
    # WATCH. It feeds `formatPlayText` — 620 lines — and the live feed, and three of its
    # fields cross into `api/main.py` and reach the client.
    def _applyGroupFour(self, play, result, book, _fg):
        # ⚠️ A MOVE THE READER NEVER SEES IS NOT A FEATURE. The engine's whole claim is a
        # legible sequence of events, and a broken tackle that cannot say HOW is exactly
        # the anonymous roll this replaced. `runnerMove` is a Group 4 field the legacy play
        # text already knows how to render.
        _moves = result.get('carrierMoves') or []
        if _moves:
            play.runnerMove = _moves[0]
        # ⚠️ COPIED FROM THE LEGACY RESOLVER'S OWN DERIVATION, not re-invented. Both of
        # these are read off the PLAY CALL rather than the outcome, so there is an exact
        # answer and no reason to approximate one.
        play._isHailMaryPlay = any(t == _fg.PassType.hailMary
                                   for t in book['targets'].values())
        if play._isHailMaryPlay:
            play.intendedPassTier = 'hailMary'
        else:
            play.intendedPassTier = {0: 'short', 2: 'medium', 4: 'long', 6: 'deep'}.get(
                getattr(book['dropback'], 'value', 2), 'medium')

        target = result.get('target')
        play.passType = book['targets'].get(target) if target else None
        if target and play.passType is None:
            # a checkdown to a back the book kept in: his route is the checkdown's
            import floosball_game as _fgm
            import routes as _rts
            play.passType = _fgm._TIER_TO_PASSTYPE[_rts.ROUTE_TREE['checkdown']['tier']]

    # ⚠️ NOT WRITTEN, WITH REASONS.
    #   `isCraftPlay` / `craftSkill` / `craftPlayerName` / `craftPerformers` come from the
    #   SKILLS layer, which the engine runs inside `passPlay` off its pocket decision. The
    #   handoff doc records that skills were built as REACTIONS and so layer onto the turn
    #   economy unchanged — but "compatible" is not "wired", and inventing a craft flag
    #   would put a highlight in the feed that nothing actually did.
    #   `runnerMove`, `_stretchNote`, `runConcept` belong to the RUN model.
    #   `playAction` / `paWorked` are not modelled at all.
    #   `awakenedFire` belongs to the anomaly layer, which decides it elsewhere.
    #   `targetSideline` LOOKS derivable — the field knows the catch coordinates — but the
    #   engine's meaning is whether the throw was AIMED at the boundary as clock
    #   management, which is a decision the initiative model does not make. Deriving it
    #   from where the ball landed would answer a different question in the same field.

    def _downResult(self, play, _fg):
        """⚠️ `playResult` IS DOWN STATE, NOT AN OUTCOME. The enum is FirstDown /
        SecondDown / Touchdown, and the legacy resolver computes it from the yardage it
        just produced — so it has to be derived here too, not copied from the initiative
        model, which has no idea what down it is."""
        if play.yardage >= play.game.yardsToEndzone:
            return _fg.PlayResult.Touchdown
        if play.yardage >= play.game.yardsToFirstDown:
            return _fg.PlayResult.FirstDown
        return _fg.downPlayResult(play.game.down + 1)


_seam.register(InitiativeResolver())

# ── NOT DONE, in the contract's own order ────────────────────────────────────
# Group 2: DONE for what the model knows — receiver, selectedTarget, tackledBy,
#   interceptedBy, passBlockers. Still open: `forcedFumbleBy` (no fumbles modelled),
#   `runner` and `kicker` (plays this resolver declines), `clutchPlayerName`.
# Group 3: the 25 stat keys written during resolution.
# Group 4: passType, intendedPassTier, _isHailMaryPlay done; craft/run/anomaly fields open.
# Runs, and kicks. Each is its own model, not a port of this one.
