import enum
from os import stat
import math
import os as _os
_FREEZE_CONFIDENCE = _os.environ.get('FLOOS_FREEZE_CONFIDENCE') == '1'
try:
    from constants import CONFIDENCE_DECAY_PER_GAME as _CONF_DECAY_DEFAULT
except Exception:
    _CONF_DECAY_DEFAULT = 1.0
# env override so the decay can be swept without editing constants between arms
_CONF_DECAY = float(_os.environ.get('FLOOS_CONF_DECAY', _CONF_DECAY_DEFAULT))
from random import randint
from random_batch import batched_randint, batched_random
import copy
from stats_optimization import OptimizedPlayerStats, get_optimized_stats
import numpy as np
import floosball_methods as FloosMethods
from floosball_team import Team
from constants import POTENTIAL_HEADROOM, LONG_RANGE_FG_BONUS
from stat_tracker import StatTracker, StatCategory
from player_development import PlayerDevelopment, PEAK_ATTR_NAMES
import base_attributes as _BA

def mergeStatDefaults(statsDict):
    """Backfill stat keys a stored dict predates, in place, and return it.

    Stats round-trip as JSON blobs, so a row written before a new advanced metric
    existed comes back missing those keys. StatTracker.add_stat silently skips
    unknown keys, so without this an existing player would never accumulate a
    newly-added stat. Cheap, idempotent, safe to call on every load.
    """
    if not isinstance(statsDict, dict):
        return statsDict
    for group, defaults in playerStatsDict.items():
        if not isinstance(defaults, dict):
            continue
        target = statsDict.get(group)
        if isinstance(target, dict):
            for key, val in defaults.items():
                target.setdefault(key, val)
    return statsDict


class Position(enum.Enum):
    QB = 1
    RB = 2
    WR = 3
    TE = 4
    K = 5

class DefensivePosition(enum.Enum):
    S = 'S'     # Safety (QB)
    LB = 'LB'   # Linebacker (RB)
    CB = 'CB'   # Cornerback (WR)
    DE = 'DE'   # Defensive End (TE)

# Offensive → Defensive position mapping
DEFENSIVE_POSITION_MAP = {
    Position.QB: DefensivePosition.S,
    Position.RB: DefensivePosition.LB,
    Position.WR: DefensivePosition.CB,
    Position.TE: DefensivePosition.DE,
    Position.K: None,  # Kickers don't play defense
}

# The 8 physical skill attributes that develop, each paired with its
# trueSkill / potential attribute names. Single source of truth for the
# three-tier rating model (current <= trueSkill <= potential). See
# docs/PARITY_PROSPECT_PLAN.md.
_TRUESKILL_ATTR_TRIPLES = [
    ('speed', 'trueSkillSpeed', 'potentialSpeed'),
    ('power', 'trueSkillPower', 'potentialPower'),
    ('agility', 'trueSkillAgility', 'potentialAgility'),
    ('reach', 'trueSkillReach', 'potentialReach'),
    ('hands', 'trueSkillHands', 'potentialHands'),
    ('armStrength', 'trueSkillArmStrength', 'potentialArmStrength'),
    ('accuracy', 'trueSkillAccuracy', 'potentialAccuracy'),
    ('legStrength', 'trueSkillLegStrength', 'potentialLegStrength'),
]
_TRUESKILL_ATTR_PAIRS = [(a, t) for (a, t, _p) in _TRUESKILL_ATTR_TRIPLES]

class PlayerTier(enum.Enum):
    TierS = 5
    TierA = 4
    TierB = 3
    TierC = 2
    TierD = 1

class PlayerServiceTime(enum.Enum):
    Rookie = 'Rookie'
    Veteran1 = 'Established'
    Veteran2 = 'Veteran'
    Veteran3 = 'Grizzled Veteran'
    Veteran4 = 'Ancient Veteran'
    Retired = 'Retired'

playerStatsDict =   {   
                        'team': None,
                        'season': 0,
                        'gp': 0,
                        'fantasyPoints': 0,
                        'passing': {
                            'att': 0, 
                            'comp': 0, 
                            'compPerc': 0, 
                            'missedPass': 0,
                            'tds': 0, 
                            'ints': 0, 
                            'yards': 0, 
                            'ypc': 0, 
                            '20+': 0,
                            'longest': 0,
                            # --- Advanced. Raw counters; averages derived on read
                            # (see ADVANCED_STAT_DEFAULTS / deriveAdvancedStats).
                            'sacked': 0,          # sacks taken — was never recorded
                            'throws': 0,          # balls actually released (excludes sacks)
                            'throwQualitySum': 0, # / throws = avg throw quality
                            'badThrows': 0,       # releases below BAD_THROW_THRESHOLD
                            'goodThrows': 0,      # releases at or above GOOD_THROW_THRESHOLD
                            'airYardsSum': 0,     # / throws = average depth of target
                        },
                        'rushing': {
                            'carries': 0,
                            'yards': 0, 
                            'ypc': 0, 
                            'tds': 0, 
                            'fumblesLost': 0, 
                            '20+': 0,
                            'longest': 0,
                            # --- Advanced. The run game already computes all of
                            # this per play; none of it was being kept.
                            # Yards earned AFTER the tackler engaged (runner move +
                            # stretch). NOT the NFL stat -- the sim has no first-contact
                            # point inside base yardage, so this is the extra-effort
                            # portion only, ~4% of rush yards league-wide.
                            'yardsAfterContact': 0,
                            'brokenTackles': 0,      # successful stiff arm / spin / hurdle
                            'moveAttempts': 0,       # moves tried, made or missed
                            'stuffs': 0,             # carries for <= 0
                            'tackleAttempts': 0,     # contacts faced
                            'gapQualitySum': 0,      # / carries = avg blocking faced
                        },
                        'receiving': {
                            'receptions': 0,
                            'targets': 0,
                            'rcvPerc': 0,
                            'drops': 0,
                            'yards': 0,
                            'yac': 0,
                            'ypr': 0,
                            'tds': 0,
                            '20+': 0,
                            'longest': 0,
                            'fumbles': 0,
                            # --- Advanced. Separates the receiver's contribution
                            # from the throw they were given.
                            'contestedTargets': 0,  # targeted while covered
                            'contestedCatches': 0,  # ...and caught it anyway
                            'bailouts': 0,          # caught a ball below BAD_THROW_THRESHOLD
                            'greatCatches': 0,      # caught a ball he had little chance to hold
                        },
                        'kicking': {
                            'fgAtt': 0,
                            'fgs': 0,
                            'fgPerc': 0,
                            'fgYards': 0,
                            'fgAvg': 0,
                            'fg45+': 0,
                            'fgUnder20att': 0,
                            'fgUnder20': 0,
                            'fgUnder20perc': 0,
                            'fg20to40att': 0,
                            'fg20to40': 0,
                            'fg20to40perc': 0,
                            'fg40to50att': 0,
                            'fg40to50': 0,
                            'fg40to50perc': 0,
                            'fgOver50att': 0,
                            'fgOver50': 0,
                            'fgOver50perc': 0,
                            'longest': 0,
                            # --- Punting
                            'punts': 0,
                            'puntYards': 0,
                            'puntsInside20': 0,
                            'puntsInside10': 0,
                            'puntTouchbacks': 0,
                            'puntLongest': 0,
                            'puntReturnYards': 0,
                        },
                        'returning': {
                            'puntReturns': 0,
                            'puntReturnYards': 0,
                            'puntReturnTds': 0,
                            'fairCatches': 0,
                            'muffs': 0,
                            'muffsLost': 0,
                            'longest': 0
                        },
                        'defense': {
                            'sacks': 0,
                            'ints': 0,
                            'tackles': 0,
                            'tfl': 0,
                            'forcedFumbles': 0,
                            'passBreakups': 0,
                        }
                    }

qbStatsDict = {
                'passAtt': 0, 
                'passComp': 0, 
                'passCompPerc': 0, 
                'passMiss': 0,
                'tds': 0, 
                'ints': 0, 
                'passYards': 0, 
                'ypc': 0, 
                'totalYards': 0,
                'pass20+': 0,
                'longest': 0
            }
rbStatsDict = {
                'carries': 0, 
                'receptions': 0, 
                'passTargets': 0, 
                'rcvPerc': 0, 
                'rcvYards': 0, 
                'runYards': 0, 
                'ypc': 0, 
                'runTds': 0, 
                'rcvTds': 0, 
                'fumblesLost': 0, 
                'ypr': 0, 
                'totalYards': 0,
                'run20+': 0,
                'pass20+': 0,
                'longest': 0
            }
wrStatsDict = {
                'receptions': 0, 
                'passTargets': 0, 
                'drops': 0,
                'rcvPerc': 0, 
                'rcvYards': 0, 
                'ypr': 0, 
                'rcvTds': 0, 
                'totalYards': 0,
                'pass20+': 0,
                'longest': 0
            }
kStatsDict = {
                'fgAtt': 0, 
                'fgs': 0, 
                'fgPerc': 0,
                'fgUnder20att': 0,
                'fgUnder20': 0,
                'fgUnder20perc': 0,
                'fg20to40att': 0,
                'fg20to40': 0,
                'fg20to40perc': 0,
                'fg40to50att': 0,
                'fg40to50': 0,
                'fg40to50perc': 0,
                'fgOver50att': 0,
                'fgOver50': 0,
                'fgOver50perc': 0,
                'longest': 0
            }

class Player:
    @property
    def experience(self):
        """What he has learned of the game, 0 at his first game to 100, from his career games (base attributes 4b,
        `field_state.experienced`): derived, so nothing new is stored or kept in step."""
        return _BA.experienceOf((getattr(self, 'careerStatsDict', None) or {}).get('gp', 0))

    def _stretchRatings(self):
        """⚠️ A RATING OF LESS CORRELATED SKILLS IS NARROWER, AND IS STRETCHED BACK (owner, 2026-10-18: base attributes,
        *"stretch the rating"*). An average of skills that no longer move together spreads less -- regenerated from bases
        a QB's overall sd fell 9.4 -> 5.9 -- and tiers, cards and the front office read the rating's spread. The rating
        is stretched around its mean to today's spread per position (`base_attributes.RATING_STRETCH`); the attributes,
        which the engine plays on, are not. Profile ratings only, under `BASE_ATTRIBUTES`."""
        import base_attributes as _BA
        # ⚠️ ONLY A RATING OF BASE-DRAWN SKILLS (step 5): a player of the old generation loaded under the flag keeps his
        # rating as it was -- stretched, his card moved before he was even regenerated, and the regeneration aimed at it
        if not _BA.hasBases(self):
            return
        pos = self.position.name
        self.attributes.overallRating = _BA.stretchRating(pos, self.attributes.overallRating)
        self.offensiveRating = self.attributes.overallRating
        if pos == 'K':
            self.defensiveRating = self.offensiveRating
            self.playerRating = self.attributes.overallRating
        else:
            self.defensiveRating = _BA.stretchRating(pos, self.defensiveRating)
            self.playerRating = round((self.offensiveRating + self.defensiveRating) / 2)

    def __init__(self, seed = None):
        self.position = None
        self.name = ''
        self.id = 0
        self.currentNumber = 0
        self.preferredNumber = randint(0,99)
        self.team: Team = None
        self.previousTeam = None
        self.attributes = PlayerAttributes()
        self.gameAttributes: PlayerAttributes = None
        self.playerTier = PlayerTier.TierC  # Default tier, updated by sortPlayersByPosition
        self.seasonsPlayed = 0
        # ⚠️ ON THE PLAYER, NOT ON `attributes`. It first went next to the trueSkill fields,
        # which live on the Attributes object — so `player.lateBloomPending` read 0 forever
        # and the bloom could never fire, with nothing to report it. `applyLateBloom` and
        # the development hook both read it off the player.
        #
        # ⚠️ LATENT AND DELIBERATELY NOT IN `potentialX`. Points this player gains on every
        # trained attribute when the bloom fires. Held apart from `potentialX` because
        # `computeCeilingRating` reads that and scouting reads `computeCeilingRating` —
        # folding it in at generation would put the bloom in every team's scouted band and
        # make the player a top pick. 0 means none pending.
        self.lateBloomPending = 0
        # ⚠️ HIDDEN TALENT (docs/PROSPECT_UNCERTAINTY_PLAN.md 3.1). Attribute points drawn
        # at class generation and ALREADY ADDED to every trueSkill/potential, so the
        # player's real numbers include it. Nobody is shown it: the public consensus is
        # computed with the unrevealed part taken back out (`unrevealedShift`), and a team
        # sees `vision` of it. 0 for everyone not generated in a class under this rule.
        self.talentShift = 0
        # Free agency (docs/FREE_AGENCY_MARKET_PLAN.md): why he signs where he does, and the
        # team that drafted him. `faMarket.motiveOf` rolls the motive when first needed.
        self.faMotive = None
        self.homeTeamId = None
        self.gamesPlayed = 0
        self.term = 0
        self.termRemaining = 0
        self.capHit = 0
        self.salary = 0            # Floobits a season, locked at signing (managers/payroll.py)
        self.teamResignCount = 0   # times current team has re-signed (retention limit)
        # willRetire: set during the regular season when a retirement-eligible
        # player is determined to be calling it after this season. Surfaces
        # in the UI well before the offseason so users can plan replacements.
        # Players retire ONLY at the end of their contract — flag is set only
        # for those whose contract expires this offseason.
        self.willRetire = False
        # Owned skills (Part V) — a list of `skills.CATALOGUE` keys. Empty is a real state:
        # a third of the league owns nothing, which is the baseline that makes the rest
        # legible. Assigned by `assignSkills` and persisted; see `skills.py`.
        self.skills = []
        self.seasonPerformanceRating = 0
        self.playerRating = 0
        self.offensiveRating = 0
        self.defensiveRating = 0
        self.defensivePosition = None
        self.freeAgentYears = 0
        self.serviceTime = PlayerServiceTime.Rookie
        self.leagueChampionships = []
        self.mvpAwards = []
        self.allProSeasons = []

        # Use optimized stats instead of deep copying
        self.gameStats = get_optimized_stats()
        self.seasonStats = get_optimized_stats()
        self.careerStats = get_optimized_stats()
        
        # Keep legacy dict access for backwards compatibility
        self.gameStatsDict = self.gameStats.to_legacy_dict()
        self.seasonStatsDict = self.seasonStats.to_legacy_dict()
        self.careerStatsDict = self.careerStats.to_legacy_dict()
        self.seasonStatsArchive = []

        # Initialize StatTracker with the stats dictionaries
        self.stat_tracker = StatTracker(
            self.gameStatsDict, 
            self.seasonStatsDict, 
            self.careerStatsDict
        )
    
    def sync_stats_dicts(self):
        """Sync FROM updated legacy dictionaries TO optimized stats objects"""
        # Update optimized stats from the legacy dicts that have been updated by stat_tracker
        self.gameStats = OptimizedPlayerStats.from_legacy_dict(self.gameStatsDict)
        self.seasonStats = OptimizedPlayerStats.from_legacy_dict(self.seasonStatsDict)
        self.careerStats = OptimizedPlayerStats.from_legacy_dict(self.careerStatsDict)
    
    def reset_game_stats(self):
        """Reset game stats for a new game using optimized stats"""
        self.gameStats.reset_for_new_game()
        # Sync the reset stats TO the legacy dict (not FROM it)
        self.gameStatsDict = self.gameStats.to_legacy_dict()
        # Update stat_tracker reference to the new dict
        self.stat_tracker.game_stats_dict = self.gameStatsDict

    def postgameChanges(self, isRegularSeason: bool = True):
        if _FREEZE_CONFIDENCE:
            _preConf = self.attributes.confidenceModifier
            _preDet = self.attributes.determinationModifier
        self.attributes.confidenceModifier = round((self.attributes.confidenceModifier + self.gameAttributes.confidenceModifier)/2, 3)
        self.attributes.determinationModifier = round((self.attributes.determinationModifier + self.gameAttributes.determinationModifier)/2, 3)
        # Games played tracks REGULAR SEASON only. Playoff games are display- and
        # records-only for players (they don't build season/career stat lines via
        # stat_tracker), so gp must exclude them too — otherwise career gp outruns
        # career production. The mental/streak changes below still apply every game.
        if isRegularSeason:
            self.gamesPlayed += 1
        # Sync stat_tracker data to optimized objects, then update gp in both
        self.sync_stats_dicts()
        if isRegularSeason:
            self.seasonStats.gp = self.gamesPlayed
            self.seasonStatsDict['gp'] = self.gamesPlayed
            self.careerStats.gp += 1
            self.careerStatsDict['gp'] = self.careerStatsDict.get('gp', 0) + 1
        if isinstance(self.team,Team):
            # Per-game streak adjustments. Refactored from an attitude-only
            # cascade to use the same complacency / resolve composites the
            # weekly form-shift mechanic relies on, so streak reactions are
            # consistent with the season-arc trend they feed into.
            #
            # selfBelief governs the magnitude of CONFIDENCE swings only —
            # determination is the drive-to-win axis, not a belief axis, so
            # it's not gated. selfBelief 80 = neutral (no scaling); 100 =
            # half-magnitude swings (steady); 60 = 1.4x swings (volatile).
            sb = getattr(self.attributes, 'selfBelief', 80) or 80
            confStability = max(0.4, min(1.6, 1.0 - (sb - 80) / 50))

            if self.team.winningStreak:
                # Winning streak: confidence boost, but vulnerable players
                # get less of one (their hot-team coasting tendency caps
                # the upside). Bulletproof players get the full +0..25.
                vuln = self.attributes.complacencyVulnerability()
                boostMax = max(8, round(25 * (1 - 0.6 * vuln) * confStability))
                self.attributes.confidenceModifier = round(self.attributes.confidenceModifier + (batched_randint(0, boostMax)/100), 3)
            elif self.team.seasonTeamStats['streak'] < -2:
                # Losing streak: response shaped by adversityResolve.
                # High resolve (>=0.7): determination goes UP (counter-puncher).
                # Low resolve: confidence/determination drop, scaling with
                # how short of resolve they are (no resolve → biggest drop).
                # Confidence drop scaled by selfBelief; determination drop is not.
                resolve = self.attributes.adversityResolve()
                if resolve >= 0.7:
                    self.attributes.determinationModifier = round(self.attributes.determinationModifier + (batched_randint(0, 10)/100), 3)
                else:
                    shortfall = 1.0 - resolve  # 0=full resolve, 1=none
                    confPenaltyMax = max(0, round(20 * shortfall * confStability))
                    detPenaltyMax = max(0, round(20 * shortfall))
                    # The Locker Room absorbs part of the hit (LOCKER_ROOM_SETBACK_CUSHION).
                    keep = 1.0 - self._setbackCushion()
                    if confPenaltyMax > 0:
                        self.attributes.confidenceModifier = round(self.attributes.confidenceModifier + keep * (batched_randint(-confPenaltyMax, 0)/100), 3)
                    if detPenaltyMax > 0:
                        self.attributes.determinationModifier = round(self.attributes.determinationModifier + keep * (batched_randint(-detPenaltyMax, 0)/100), 3)

            if self.attributes.confidenceModifier > 5:
                self.attributes.confidenceModifier = 5
            if self.attributes.determinationModifier > 5:
                self.attributes.determinationModifier = 5

            if self.attributes.confidenceModifier < -5:
                self.attributes.confidenceModifier = -5
            if self.attributes.determinationModifier < -5:
                self.attributes.determinationModifier = -5

        self.updateRating()


        # A/B harness: freeze the CROSS-GAME mental loop. Confidence and
        # determination persist between games and are boosted by team win streaks,
        # so a good team compounds: win -> confidence up -> play better -> win.
        # Setting FLOOS_FREEZE_CONFIDENCE=1 zeroes the persistent state after every
        # game, leaving in-game confidence intact but breaking the season-long
        # feedback. Used to measure how much of the league's win spread this loop
        # is responsible for. No effect unless the env var is set.
        if _FREEZE_CONFIDENCE:
            # Restore the PRE-GAME values rather than zeroing. Forcing 0 also moved the
            # league's resting confidence (scoring fell 17%), which confounded the test:
            # it measured "everyone worse" as well as "no compounding". Putting the
            # snapshot back freezes the carryover at each player's own level, so the
            # only thing removed is the drift.
            self.attributes.confidenceModifier = _preConf
            self.attributes.determinationModifier = _preDet
        elif _CONF_DECAY < 1.0:
            # Pull the persistent state back toward neutral every game. Applied AFTER
            # the streak boost, so a run still lifts a club — it just stops ratcheting.
            self.attributes.confidenceModifier = round(self.attributes.confidenceModifier * _CONF_DECAY, 3)
            self.attributes.determinationModifier = round(self.attributes.determinationModifier * _CONF_DECAY, 3)
    def updateInGameRating(self):
        pass

    def _longRangeBonus(self) -> float:
        """`long_range` is an ABILITY: it lifts a limit rather than rescuing a contest.

        ⚠️ APPLIED WHERE `maxFgDistance` IS DERIVED, both places, or the two copies drift.
        Range is the ONE thing leg strength governs (it is deliberately not a success term
        — see `fgMakeProbability`), so this is the only lever that makes a kicker reach
        further, and it is what turns "he has a leg" into something a fan can name.
        """
        try:
            import skills as _sk
            return LONG_RANGE_FG_BONUS if _sk.has(getattr(self, 'skills', None), 'long_range') else 0.0
        except Exception:
            return 0.0

    def archetype(self) -> str:
        """What this player does when the play breaks down. DERIVED, and cached.

        ⚠️ DERIVED RATHER THAN ASSIGNED, unlike `personality` and `quirk`. Those are flavour
        and should NOT follow from ability; an archetype describes how a player PLAYS, so a
        scout reading the attributes ought to see it coming, and it should shift as he ages
        and his attributes shift. Deriving also means no column, no migration and no
        generation change.

        ⚠️ CACHED, NOT RECOMPUTED PER SNAP. `_scoutError` set this precedent — a belief
        re-rolled on every call produces incoherent behaviour — and an archetype that
        flickers between snaps of the same drive is that failure exactly. The cache lives on
        the in-memory Player, so it refreshes when he reloads, which is once a season.
        """
        cached = getattr(self, '_archetype', None)
        if cached:
            return cached
        try:
            import archetypes as _arch
            cached = _arch.archetypeOf(self.attributes)
        except Exception:
            cached = None
        self._archetype = cached
        return cached

    def assignSkills(self, force: bool = False):
        """Give this player the skills his build and quality earn him.

        ⚠️ Called only when he has NONE stored, unless forced. Skills are learned, so they
        must not be recomputed every boot: `assign` reads attributes, attributes DEVELOP,
        and a player would quietly lose a skill he had earned the season his agility
        slipped a point. Storage is what makes them history rather than a derivation.
        """
        if self.skills and not force:
            return self.skills
        try:
            import skills as _sk
            self.skills = _sk.assign(self.attributes, self.position,
                                     getattr(self.attributes, 'overallRating', 0) or 0,
                                     int(getattr(self, 'id', 0) or 0))
        except Exception:
            self.skills = []
        return self.skills

    def hasSkill(self, skill: str) -> bool:
        return bool(self.skills) and skill in self.skills

    def updateRating(self):
        pass

    def updateInGameDetermination(self, value, source=None):
        if value < 0 and source != 'momentum':
            value *= 1.0 - self._setbackCushion()
        self.gameAttributes.determinationModifier = round(self.gameAttributes.determinationModifier + value, 3)
        self.updateInGameRating()

    def _setbackCushion(self):
        """Share of a confidence / determination loss this player's Locker Room absorbs
        (Team.setbackCushion). Momentum is exempt (source='momentum') so its offset can be
        taken back out exactly."""
        team = getattr(self, 'team', None)
        try:
            return float(team.setbackCushion()) if hasattr(team, 'setbackCushion') else 0.0
        except Exception:
            return 0.0

    def updateInGameConfidence(self, value, source=None):
        """Adjust the in-game confidence state. The two shock absorbers gate
        confidence's DOWNWARD drift by source (docs/MENTAL_MODEL.md):
          - source='mistake'   -> resilience resists loss from the player's OWN error
          - source='scoreboard' -> determination (selfBelief) resists loss from losing
        Neutral attr (80) preserves today's drop; 100 shrugs it off, 60 spirals (2x)."""
        if value < 0 and source in ('mistake', 'scoreboard'):
            attr = (self.gameAttributes.resilience if source == 'mistake'
                    else self.gameAttributes.selfBelief)
            scale = 1.0 - max(-1.0, min(1.0, (attr - 80) / 20.0))
            value *= scale
        if value < 0 and source != 'momentum':
            value *= 1.0 - self._setbackCushion()
        self.gameAttributes.confidenceModifier = round(self.gameAttributes.confidenceModifier + value, 3)
        self.updateInGameRating()

    def offseasonTraining(self, coachDevRating: int = None, fundingDevBonus: int = 0):
        pass

    def applyEntryDiscount(self, discount: int):
        """Debut a rookie BELOW their true skill so they develop up into it.
        Lowers each generated physical skill attribute by `discount` (floored at
        the generation floor), leaving trueSkill/potential intact, then refreshes
        the rating. No-op for discount <= 0 or an unset true-skill snapshot.
        See docs/PARITY_PROSPECT_PLAN.md."""
        if discount <= 0:
            return
        import base_attributes as _BA
        if _BA.hasBases(self):
            _BA.applyEntryDiscount(self, discount)
            return
        for attr, trueName in _TRUESKILL_ATTR_PAIRS:
            trueVal = getattr(self.attributes, trueName, 0) or 0
            if trueVal <= 0:
                continue
            setattr(self.attributes, attr, int(np.clip(trueVal - discount, 60, 100)))
        self.updateRating()

    def applyLateBloom(self) -> int:
        """Raise trueSkill AND potential on every trained attribute by the pending amount.

        ⚠️ ONE SHARED AMOUNT, NOT A ROLL PER ATTRIBUTE. The reason a low pick cannot become
        a star today is that `potential` is drawn per attribute and the composite averages
        those draws, so the spread collapses (measured sd 3.0). Re-rolling per attribute
        here would reproduce exactly that. One number, applied across the board, moves the
        composite by that number.

        ⚠️ BOTH TIERS. Growth is capped at trueSkill and only a gated overshoot roll lets a
        player reach `potential`, so raising potential alone would hand him a ceiling he
        almost never touches.

        Returns the amount applied, or 0 if nothing was pending.
        """
        bloom = int(getattr(self, 'lateBloomPending', 0) or 0)
        if bloom <= 0:
            return 0
        import base_attributes as _BA
        if _BA.hasBases(self):
            _BA.applyLateBloom(self, bloom)
            self.lateBloomPending = 0
            return bloom
        for attr, trueName, potName in _TRUESKILL_ATTR_TRIPLES:
            if not hasattr(self.attributes, trueName):
                continue
            trueVal = getattr(self.attributes, trueName, 0) or 0
            potVal = getattr(self.attributes, potName, 0) or 0
            if trueVal > 0:
                setattr(self.attributes, trueName, int(min(100, trueVal + bloom)))
            if potVal > 0:
                setattr(self.attributes, potName, int(min(100, potVal + bloom)))
        self.lateBloomPending = 0
        return bloom

    def shiftTalent(self, points: int) -> None:
        """Move trueSkill AND potential on every trained attribute by one shared amount
        (either sign), clamped to the attribute range with potential never below
        trueSkill. Hidden talent at generation and each season's development luck both go
        through here. A shared amount is what moves the composite; per-attribute draws
        average away (see applyLateBloom)."""
        points = int(points or 0)
        if not points:
            return
        attrs = self.attributes
        for _attr, trueName, potName in _TRUESKILL_ATTR_TRIPLES:
            trueVal = getattr(attrs, trueName, 0) or 0
            potVal = getattr(attrs, potName, 0) or 0
            if trueVal > 0:
                trueVal = int(np.clip(trueVal + points, 60, 100))
                setattr(attrs, trueName, trueVal)
            if potVal > 0:
                setattr(attrs, potName, int(np.clip(potVal + points, max(60, trueVal), 100)))

    def talentRevealed(self) -> float:
        """Share of the hidden talent shift the public has seen, by career seasons (pro +
        pipeline): 0 on draft day, all of it after a few seasons of development."""
        from constants import PROSPECT_TALENT_REVEALED as _R
        from player_development import PlayerDevelopment as _PD
        seasons = _PD.careerSeasons(self)
        return float(_R[seasons]) if seasons < len(_R) else 1.0

    def unrevealedShift(self) -> float:
        """Attribute points of hidden talent nobody outside has seen yet."""
        h = float(getattr(self, 'talentShift', 0) or 0)
        return h * (1.0 - self.talentRevealed()) if h else 0.0

    def projectionFor(self, vision: float = 0.0):
        """(expected, ceiling) as a viewer with this scouting vision sees them: the
        consensus at vision 0 (what fans are shown), the truth at vision 1. The ONE place
        the hidden shift is taken back out, so fans, draft boards and GMs read the same
        model."""
        unseen = self.unrevealedShift() * (1.0 - max(0.0, min(1.0, float(vision or 0.0))))
        return self.computeExpectedRating(unseen), self.computeCeilingRating(unseen)

    def projectionRange(self, vision: float = 0.0):
        """(low, mid, high): where this player is projected to settle, as a viewer with this
        scouting vision sees it (owner, 2026-11-02). `mid` is the expected rating from
        `projectionFor`; the range around it is the hidden talent the viewer cannot see yet,
        PROSPECT_RANGE_SPREAD attribute points times the unrevealed share, so it is widest
        on draft day and one number once his talent is known (every veteran). Fans get
        vision 0, the public consensus."""
        from constants import PROSPECT_RANGE_SPREAD
        v = max(0.0, min(1.0, float(vision or 0.0)))
        unseen = self.unrevealedShift() * (1.0 - v)
        mid = self.computeExpectedRating(unseen)
        spread = float(PROSPECT_RANGE_SPREAD) * (1.0 - self.talentRevealed()) * (1.0 - v)
        if spread <= 0:
            return mid, mid, mid
        low = self.computeExpectedRating(unseen + spread)
        high = self.computeExpectedRating(unseen - spread)
        return min(low, mid), mid, max(high, mid)

    def _ratingTwin(self):
        """A private copy to project ratings on: the player with his own copy of the
        attributes, so recomputing a rating never touches the live player.

        ⚠️ THE PROJECTIONS USED TO WRITE PROJECTED VALUES ONTO THE LIVE PLAYER AND RESTORE
        THEM (fixed 2026-11-05). API endpoints read projections from request threads while
        the sim (draft, trades, saves, games) runs on the event loop, so a thread switch
        between the write and the restore let the sim read or save a projected value, or
        let two projections restore each other's temporary values and leave one behind."""
        twin = copy.copy(self)
        twin.attributes = copy.copy(self.attributes)
        return twin

    def _projectedState(self, unseen: float) -> dict:
        """Offense, defense and every attribute with the physical skills developed to their
        true skill less `unseen` points: the state `computeExpectedRating` reads the overall
        from. Leaves the player untouched."""
        attrs = getattr(self, 'attributes', None)
        twin = self._ratingTwin()
        raised = False
        for base, tru in _TRUESKILL_ATTR_PAIRS:
            cur = getattr(attrs, base, None)
            truVal = getattr(attrs, tru, None)
            if truVal and unseen:
                truVal = int(round(np.clip(truVal - unseen, 60, 100)))
            if cur is not None and truVal and truVal > cur:
                setattr(twin.attributes, base, truVal)
                raised = True
        if raised:
            twin.updateRating()
        ta = twin.attributes
        return {
            'offense': float(getattr(twin, 'offensiveRating', 0) or 0),
            'defense': float(getattr(twin, 'defensiveRating', 0) or 0),
            'attributes': {base: float(getattr(ta, base, 0) or 0)
                           for base, _t in _TRUESKILL_ATTR_PAIRS},
            'defensive': {k: float(v) for k, v in
                          (ta.getDefensiveAttributes(self.position) or {}).items()},
        }

    def projectionDetail(self, vision: float = 0.0):
        """The projected range of offense, defense and each attribute, the way
        `projectionRange` gives the overall's (owner, 2026-11-04: a prospect's offense,
        defense and attributes looked exact beside an approximate overall). Each value is
        `(low, mid, high)`, from the same three states as the overall's range: the hidden
        talent this viewer cannot see, taken at the middle and at either end of
        PROSPECT_RANGE_SPREAD. One number once a player's talent is known. None without
        attributes."""
        from constants import PROSPECT_RANGE_SPREAD
        if getattr(self, 'attributes', None) is None:
            return None
        v = max(0.0, min(1.0, float(vision or 0.0)))
        unseen = self.unrevealedShift() * (1.0 - v)
        spread = float(PROSPECT_RANGE_SPREAD) * (1.0 - self.talentRevealed()) * (1.0 - v)
        mid = self._projectedState(unseen)
        if spread <= 0:
            lo = hi = mid
        else:
            lo = self._projectedState(unseen + spread)
            hi = self._projectedState(unseen - spread)

        def trio(a, m, b):
            return (min(a, m), m, max(b, m))
        return {
            'offense': trio(lo['offense'], mid['offense'], hi['offense']),
            'defense': trio(lo['defense'], mid['defense'], hi['defense']),
            'attributes': {k: trio(lo['attributes'][k], mid['attributes'][k], hi['attributes'][k])
                           for k in mid['attributes']},
            'defensive': {k: trio(lo['defensive'].get(k, m), m, hi['defensive'].get(k, m))
                          for k, m in mid['defensive'].items()},
        }

    def computeCeilingRating(self, unseen: float = 0.0):
        """Projected ceiling rating: what this player's rating would be with every
        physical skill attribute developed to its potential. Only the physical
        skill attributes grow via training (PlayerDevelopment develops those);
        the mental attributes that feed playMaking/xFactor don't, so the ceiling
        is obtained by re-running the real rating formula with skill attrs raised
        to their potentials, then restoring live state. Returns an int playerRating
        (or the current rating if no potential data exists)."""
        attrs = getattr(self, 'attributes', None)
        if attrs is None:
            return int(round(getattr(self, 'playerRating', 0) or 0))
        import base_attributes as _BA
        if _BA.hasBases(self):
            with _BA.withBases(self, 'potentialBases'):
                return int(round(getattr(self, 'playerRating', 0) or 0))
        # (live attr, potential attr) pairs — the same set PlayerDevelopment grows.
        pairs = [
            ('speed', 'potentialSpeed'), ('power', 'potentialPower'),
            ('agility', 'potentialAgility'), ('reach', 'potentialReach'),
            ('hands', 'potentialHands'), ('armStrength', 'potentialArmStrength'),
            ('accuracy', 'potentialAccuracy'), ('legStrength', 'potentialLegStrength'),
        ]
        twin = self._ratingTwin()
        raised = False
        for base, pot in pairs:
            cur = getattr(attrs, base, None)
            potVal = getattr(attrs, pot, None)
            if potVal and unseen:
                potVal = int(round(np.clip(potVal - unseen, 60, 100)))
            if cur is not None and potVal and potVal > cur:
                setattr(twin.attributes, base, potVal)
                raised = True
        if not raised:
            return int(round(getattr(self, 'playerRating', 0) or 0))
        twin.updateRating()
        return int(round(getattr(twin, 'playerRating', 0) or 0))

    def computeExpectedRating(self, unseen: float = 0.0):
        """Projected 'expected' rating: what this player's overall rating would be
        with every physical skill attribute developed to its TRUE SKILL — the level
        a prospect naturally develops into over their early seasons (vs the ceiling,
        which is the potential reached only with good development). Same mechanics as
        computeCeilingRating but targeting the trueSkill snapshot instead of potential;
        `unseen` attribute points are taken off the targets (projectionFor);
        only the physical attrs are lifted (mental attrs don't train). Returns the
        current rating when already developed in (current >= trueSkill everywhere) or
        no trueSkill data exists. By construction this is <= computeCeilingRating()."""
        attrs = getattr(self, 'attributes', None)
        if attrs is None:
            return int(round(getattr(self, 'playerRating', 0) or 0))
        import base_attributes as _BA
        if _BA.hasBases(self):
            with _BA.withBases(self, 'trueBases'):
                return int(round(getattr(self, 'playerRating', 0) or 0))
        # (live attr, trueSkill attr) pairs — the same physical set that develops.
        pairs = [(a, t) for (a, t, _p) in _TRUESKILL_ATTR_TRIPLES]
        twin = self._ratingTwin()
        raised = False
        for base, tru in pairs:
            cur = getattr(attrs, base, None)
            truVal = getattr(attrs, tru, None)
            if truVal and unseen:
                truVal = int(round(np.clip(truVal - unseen, 60, 100)))
            if cur is not None and truVal and truVal > cur:
                setattr(twin.attributes, base, truVal)
                raised = True
        if not raised:
            return int(round(getattr(self, 'playerRating', 0) or 0))
        twin.updateRating()
        return int(round(getattr(twin, 'playerRating', 0) or 0))

    def projectedRatingPastPeak(self, devBias: int = 0):
        """The rating this player is expected to carry next season if he is at or past
        his peak season, else None (a rising player is valued on his developing read).
        What the front office projects aging with. See computeNextSeasonRating."""
        from player_development import CareerPhase
        if PlayerDevelopment.careerContext(self, 0).phase == CareerPhase.RISING:
            return None
        return self.computeNextSeasonRating(devBias)

    def projectedRatingAfterSeasons(self, seasons: int, devBias: int = 0) -> float:
        """Rating expected after `seasons` offseasons of development at its average: each
        season this offseason's rules (`PlayerDevelopment.expectedAttributes`) applied to
        a private copy, his career clock advanced one season between them, so a player
        peaks when the sim says and a decline steepens as it does in the sim. One season
        is `computeNextSeasonRating`. Leaves the player untouched.
        ⚠️ The expected development grows a player toward his TRUE skill, hidden talent
        included, so a front office reads only the DECLINE from this; growth is read off
        its own scouted ceiling (`FrontOfficeBrain.projectedRating`)."""
        if getattr(self, 'attributes', None) is None:
            return float(getattr(self, 'playerRating', 0) or 0)
        twin = self._ratingTwin()
        for _ in range(max(0, int(seasons))):
            expected = PlayerDevelopment.expectedAttributes(twin, devBias)
            if expected:
                for name, value in expected.items():
                    setattr(twin.attributes, name, value)
            twin.seasonsPlayed = int(getattr(twin, 'seasonsPlayed', 0) or 0) + 1
        twin.updateRating()
        return float(getattr(twin, 'playerRating', 0) or 0)

    def computeNextSeasonRating(self, devBias: int = 0) -> int:
        """Rating this player is expected to carry next season: this offseason's
        development applied at its average (`PlayerDevelopment.expectedAttributes`,
        the same rules, decline severity and floors the offseason uses), then the
        rating recomputed. Leaves the player untouched."""
        attrs = getattr(self, 'attributes', None)
        current = int(round(getattr(self, 'playerRating', 0) or 0))
        if attrs is None:
            return current
        expected = PlayerDevelopment.expectedAttributes(self, devBias)
        if not expected:
            return current
        twin = self._ratingTwin()
        for name, value in expected.items():
            setattr(twin.attributes, name, value)
        twin.updateRating()
        return int(round(getattr(twin, 'playerRating', 0) or 0))

    def addPassTd(self, yards, isRegularSeason):
        self.stat_tracker.add_pass_td(yards, isRegularSeason)

    def addCompletion(self, isRegularSeason):
        self.stat_tracker.add_completion(isRegularSeason)

    def addInterception(self, isRegularSeason):
        self.stat_tracker.add_interception(isRegularSeason)

    def addPassAttempt(self, isRegularSeason):
        self.stat_tracker.add_pass_attempt(isRegularSeason)

    def addPassYards(self, yards, isRegularSeason):
        self.stat_tracker.add_pass_yards(yards, isRegularSeason)

    def addMissedPass(self, isRegularSeason):
        self.stat_tracker.add_missed_pass(isRegularSeason)

    def addRcvPassTarget(self, isRegularSeason):
        self.stat_tracker.add_rcv_pass_target(isRegularSeason)

    def addReception(self, isRegularSeason):
        self.stat_tracker.add_reception(isRegularSeason)

    def addAdvanced(self, category, key, amount=1, isRegularSeason=True):
        """Record an advanced metric. Thin pass-through to the tracker's generic
        add_stat so new metrics don't each need a bespoke method on Player."""
        try:
            self.stat_tracker.add_stat(category, key, amount, isRegularSeason)
        except Exception:
            pass  # a metric must never break play resolution

    def addPassDrop(self, isRegularSeason):
        self.stat_tracker.add_pass_drop(isRegularSeason)

    def addReceiveYards(self, yards, isRegularSeason):
        self.stat_tracker.add_receive_yards(yards, isRegularSeason)

    def addYAC(self, yac, isRegularSeason):
        self.stat_tracker.add_yac(yac, isRegularSeason)

    def addReceiveTd(self, yards, isRegularSeason):
        self.stat_tracker.add_receive_td(yards, isRegularSeason)

    def addCarry(self, isRegularSeason):
        self.stat_tracker.add_carry(isRegularSeason)

    def addRushTd(self, yards, isRegularSeason):
        self.stat_tracker.add_rush_td(yards, isRegularSeason)

    def addRushYards(self, yards, isRegularSeason):
        self.stat_tracker.add_rush_yards(yards, isRegularSeason)

    def addFumble(self, isRegularSeason):
        self.stat_tracker.add_fumble(isRegularSeason)

    def addFgAttempt(self, isRegularSeason):
        self.stat_tracker.add_fg_attempt(isRegularSeason)

    def addFg(self, yards, isRegularSeason):
        self.stat_tracker.add_fg(yards, isRegularSeason)
        
        # Handle additional stats not covered by base StatTracker
        if yards >= 40:
            self.gameStatsDict['kicking']['fg40+'] = self.gameStatsDict['kicking'].get('fg40+', 0) + 1
        if yards >= 45:
            self.gameStatsDict['kicking']['fg45+'] += 1
            if isRegularSeason:
                # Use .get() with default for safety when loading old player data
                self.seasonStatsDict['kicking']['fg45+'] = self.seasonStatsDict['kicking'].get('fg45+', 0) + 1
                self.careerStatsDict['kicking']['fg45+'] = self.careerStatsDict['kicking'].get('fg45+', 0) + 1
                
        # Handle distance-specific attempt + make tracking. Both buckets get
        # incremented on a successful kick so we can compute per-range FG%
        # (under 20 / 20-40 / 40-50 / 50+) at save/read time.
        if isRegularSeason:
            if yards < 20:
                attKey, mkKey = 'fgUnder20att', 'fgUnder20'
            elif yards < 40:
                attKey, mkKey = 'fg20to40att', 'fg20to40'
            elif yards < 50:
                attKey, mkKey = 'fg40to50att', 'fg40to50'
            else:
                attKey, mkKey = 'fgOver50att', 'fgOver50'
            self.seasonStatsDict['kicking'][attKey] = self.seasonStatsDict['kicking'].get(attKey, 0) + 1
            self.careerStatsDict['kicking'][attKey] = self.careerStatsDict['kicking'].get(attKey, 0) + 1
            self.seasonStatsDict['kicking'][mkKey] = self.seasonStatsDict['kicking'].get(mkKey, 0) + 1
            self.careerStatsDict['kicking'][mkKey] = self.careerStatsDict['kicking'].get(mkKey, 0) + 1


    def addMissedFg(self, yards, isRegularSeason):
        if yards >= 40 and yards < 50:
            self.stat_tracker.add_fantasy_points(-1)
        elif yards < 40:
            self.stat_tracker.add_fantasy_points(-2)

        if isRegularSeason:
            if yards < 50 and yards > 39:
                self.seasonStatsDict['kicking']['fg40to50att'] = self.seasonStatsDict['kicking'].get('fg40to50att', 0) + 1
                self.careerStatsDict['kicking']['fg40to50att'] = self.careerStatsDict['kicking'].get('fg40to50att', 0) + 1
            elif yards < 40 and yards >= 20:
                self.seasonStatsDict['kicking']['fg20to40att'] = self.seasonStatsDict['kicking'].get('fg20to40att', 0) + 1
                self.careerStatsDict['kicking']['fg20to40att'] = self.careerStatsDict['kicking'].get('fg20to40att', 0) + 1
            elif yards < 20:
                self.seasonStatsDict['kicking']['fgUnder20att'] = self.seasonStatsDict['kicking'].get('fgUnder20att', 0) + 1
                self.careerStatsDict['kicking']['fgUnder20att'] = self.careerStatsDict['kicking'].get('fgUnder20att', 0) + 1
            else:
                self.seasonStatsDict['kicking']['fgOver50att'] = self.seasonStatsDict['kicking'].get('fgOver50att', 0) + 1
                self.careerStatsDict['kicking']['fgOver50att'] = self.careerStatsDict['kicking'].get('fgOver50att', 0) + 1


    # ⚠️ AN EXTRA POINT IS A KICK IN THE BOX SCORE, NOT ONLY FANTASY POINTS (found 2026-10-27, building the film's live box
    # score). These awarded the fantasy points and counted nothing, so `kicking.xpAtt` / `xps` stayed 0 for every kicker in
    # every game -- the game API's `extraPointsAttempted` / `extraPointsMade` and the season XP% included.
    def addExtraPoint(self, isRegularSeason=True):
        self.stat_tracker.add_stat(StatCategory.KICKING, 'xpAtt', 1, isRegularSeason)
        self.stat_tracker.add_stat(StatCategory.KICKING, 'xps', 1, isRegularSeason)
        self.stat_tracker.add_fantasy_points(1)

    def addMissedExtraPoint(self, isRegularSeason=True):
        self.stat_tracker.add_stat(StatCategory.KICKING, 'xpAtt', 1, isRegularSeason)
        self.stat_tracker.add_fantasy_points(-3)


# Mood tier names (1-5). Used by getMood() to return a coarse-grained tier
# label alongside the personality-flavored mood name.
MOOD_TIER_NAMES = {5: 'electric', 4: 'confident', 3: 'steady', 2: 'frustrated', 1: 'miserable'}


class PlayerAttributes:
    def __init__(self):
        self.overallRating = 0

        #physical attributes
        self.speed = 0
        self.hands = 0
        self.reach = 0
        self.agility = 0
        self.power = 0
        self.armStrength = 0
        self.accuracy = 0
        self.legStrength = 0
        self.skillRating = 0

        self.potentialSpeed = 0
        self.potentialHands = 0
        self.potentialReach = 0
        self.potentialAgility = 0
        self.potentialPower = 0
        self.potentialArmStrength = 0
        self.potentialAccuracy = 0
        self.potentialLegStrength = 0
        self.potentialSkillRating = 0

        # True skill: the mature level a player develops INTO (the generated
        # attribute value). current starts here for veterans, BELOW it for
        # rookies (entry discount); potential sits above it. See
        # docs/PARITY_PROSPECT_PLAN.md.
        self.trueSkillSpeed = 0
        self.trueSkillHands = 0
        self.trueSkillReach = 0
        self.trueSkillAgility = 0
        self.trueSkillPower = 0
        self.trueSkillArmStrength = 0
        self.trueSkillAccuracy = 0
        self.trueSkillLegStrength = 0

        # Peak: the highest value each developing attribute has reached (see
        # PEAK_ATTR_NAMES). 0 until development records it.
        for _peakName in PEAK_ATTR_NAMES.values():
            setattr(self, _peakName, 0)

        #physical skills
        self.routeRunning = 0
        self.vision = 0
        self.blocking = 0
        self.blockingModifier = 0
        
        #dynamic personality attributes
        self.discipline = 0
        self.attitude = 0
        self.attitudeBaseline = 0   # disposition anchor (set = attitude at generation)

        #static personality intangibles
        self.focus = 0
        self.instinct = 0
        self.creativity = 0
        self.resilience = 0
        # selfBelief (60-100): how stable this player's confidence is.
        # High = quiet, steady belief — small swings from results.
        # Low = volatile — confidence soars and crashes with recent results.
        self.selfBelief = 80
        # clutchFactor: deprecated. Was meant to amplify pressure-induced
        # variance but never got populated (always 0). Kept on the class so
        # DB sync code that reads/writes the existing clutch_factor column
        # doesn't crash; not used by any game-sim logic.
        self.clutchFactor = 0
        self.pressureHandling = randint(-10, 10)  # -10 (chokes) to +10 (thrives under pressure)

        self.longevity = randint(4,10)
        self.playMakingAbility = 0
        self.xFactor = 0

        #modifiers
        self.confidenceModifier = randint(-2, 2)
        self.determinationModifier = randint(-2, 2)
        self.luckModifier = randint(-5, 5)

        # Defensive talent: persistent modifier that shifts defensive rating
        # Creates real spread between offensive and defensive ability
        # Range: -15 to +10 (skewed negative — most players are better on offense)
        self.defensiveTalent = randint(-15, 10)

        # Fatigue (0.0 = fresh, accumulates over the season)
        self.fatigue = 0.0

        # Personality (single layer + mood, plus optional quirk)
        # Personality is one of 28 personalities (9 base vibes + 19 variants).
        # Quirk is optional sideline-flavor trait. Mood is 1-5, recomputed
        # from confidence + determination, surfaced on UI as a personality-
        # flavored label via PersonalityReactionEngine.getMoodName().
        self.personality = None
        self.quirk = None
        self.mood = 3  # neutral start

        # Flavor (hometown, favorite, motto) — rolled once at creation,
        # never changes. Pure character flavor for the player detail page.
        self.hometown = None
        self.favorite_category = None
        self.favorite_item = None
        self.motto = None

    # ── Mental composites for season-form trends ──
    # Two distinct composites: one captures how vulnerable a player is to
    # coasting / cracking under expectations when their team is winning;
    # the other captures how hard they fight back when the team is losing.
    # Both used by the weekly form-shift mechanic in seasonManager and by
    # the per-game streak adjustment in _updatePostGameModifiers.

    def complacencyVulnerability(self) -> float:
        """0 = bulletproof, 1 = fully vulnerable. Hot-team direction.
          discipline       40%   professional habits, doesn't slack
          pressureHandling 25%   season-level expectations weight (-10 to +10
                                 normalized to 60-100 scale)
          focus            20%   mental sharpness vs going through the motions
          attitude         15%   ego resistance / leader-vs-toxic axis
        Composite weighted to a 60–100 scale; 80+ → 0, ≤60 → 1.
        """
        ph = getattr(self, 'pressureHandling', 0) or 0
        ph_norm = 80 + ph * 2  # -10→60, 0→80, +10→100
        weighted = (
            (getattr(self, 'discipline', 80) or 80) * 0.40
            + ph_norm * 0.25
            + (getattr(self, 'focus', 80) or 80) * 0.20
            + (getattr(self, 'attitude', 80) or 80) * 0.15
        )
        return max(0.0, min(1.0, (80 - weighted) / 20))

    def adversityResolve(self) -> float:
        """0 = checked out, 1 = full Cinderella. Cold-team direction.
          resilience  40%   bouncing back from setbacks
          attitude    25%   morale floor — the leader-vs-toxic axis
          discipline  20%   keeps doing the right things
          creativity  15%   finds new ways to win
        Composite weighted to a 60–100 scale; ≤70 → 0, 100 → 1.
        """
        weighted = (
            (getattr(self, 'resilience', 80) or 80) * 0.40
            + (getattr(self, 'attitude', 80) or 80) * 0.25
            + (getattr(self, 'discipline', 80) or 80) * 0.20
            + (getattr(self, 'creativity', 80) or 80) * 0.15
        )
        return max(0.0, min(1.0, (weighted - 70) / 30))

    def computeMoodTier(self):
        """Compute the 1-5 mood tier as a catchall mental-state signal.

        Blends three inputs:
          - confidenceModifier (volatile, -5..+5) — current week-to-week vibe
          - determinationModifier (volatile, -5..+5) — drive level
          - attitude (slow, 30-100) — locker-room identity (toxic ↔ leader)

        Attitude shifts the floor/ceiling so a toxic player can never feel
        electric for long and a leader has a higher resting state. This is
        what lets one pill represent the player's full mental state instead
        of needing separate Mood + Attitude readouts.
        """
        attitude = getattr(self, 'attitude', 80) or 80
        # 30 → −10 (deep toxic drag), 80 → 0 (neutral), 100 → +4 (leader lift).
        # Asymmetric: toxic players pull mood down harder than leaders push it up,
        # which matches how locker-room dysfunction tends to swamp performance.
        attBias = (attitude - 80) / 5
        combined = self.confidenceModifier + self.determinationModifier + attBias
        if combined >= 6:
            return 5
        elif combined >= 3:
            return 4
        elif combined >= -2:
            return 3
        elif combined >= -5:
            return 2
        else:
            return 1

    def getMood(self):
        """Return (mood label, tier name) using personality + computed tier."""
        tier = self.computeMoodTier()
        tierName = MOOD_TIER_NAMES[tier]
        # Mood label is personality-flavored; engine looks it up.
        try:
            from managers.personalityReactionEngine import getEngine
            label = getEngine().getMoodName(self.personality, tier) if self.personality else None
        except Exception:
            label = None
        return (label or 'Measured', tierName)

    def calculateIntangibles(self):
        self.playMakingAbility = round((self.instinct+self.creativity)/2)
        self.xFactor = round((((self.focus*1.8) + (self.discipline*1.2))/3) + ((self.confidenceModifier*2.2)+(self.determinationModifier*1.2)/3) + (self.luckModifier))
        if self.xFactor > 100:
            self.xFactor = 100

    def calculateSkills(self):
        self.routeRunning = round(((self.speed*1.2) + (self.agility*1) + (self.xFactor*.8) + (self.playMakingAbility))/4)
        self.vision = round((self.discipline + self.instinct + self.focus)/3)
        # touch: how well a passer matches the ball's pace to the throw (owner, 2026-12-08: from instinct and focus;
        # `field_state.touchOf` reads the same thing off his body on the field)
        self.touch = round((self.instinct + self.focus)/2)
        self.blocking = round(((self.power*1.2) + (self.xFactor*.8))/2)
        self.blockingModifier = math.floor((self.blocking - 60)/6)
    
    def getPressureModifier(self, gamePressure: int) -> float:
        """Calculate performance modifier based on game pressure and player's pressure handling.
        
        Three possible outcomes: overperform, no effect, or underperform.
        Higher pressureHandling = more likely to overperform AND more likely to have no effect than underperform.
        Lower pressureHandling = more likely to underperform AND more likely to have no effect than overperform.
        
        Args:
            gamePressure: Current game pressure (0-100)
            
        Returns:
            Modifier that affects player performance (positive, zero, or negative)
        """
        # Normalize game pressure to 0-1 scale
        normalizedPressure = min(100, max(0, gamePressure)) / 100.0
        
        # In low pressure situations, minimal impact
        if normalizedPressure < 0.3:
            return 0
        
        # Calculate the magnitude of potential variance based on pressure and pressureHandling
        maxVariance = abs(self.pressureHandling) * normalizedPressure

        # Roll for outcome (1-100)
        roll = batched_randint(1, 100)

        # Map pressureHandling to probability zones
        # pressureHandling +10: overperform 60%, no effect 30%, underperform 10%
        # pressureHandling 0: overperform 15%, no effect 70%, underperform 15%
        # pressureHandling -10: overperform 10%, no effect 30%, underperform 60%

        # Calculate probability zones based on pressureHandling
        if self.pressureHandling >= 0:
            # Positive pressure handling: more overperform, less underperform
            overPerformChance = 15 + (self.pressureHandling * 4.5)  # 15 to 60
            noEffectChance = 70 - (self.pressureHandling * 4)       # 70 to 30
            # underperform is the remainder (15 to 10)
        else:
            # Negative pressure handling: less overperform, more underperform
            overPerformChance = 15 + (self.pressureHandling * 0.5)  # 15 to 10
            noEffectChance = 70 + (self.pressureHandling * 4)       # 70 to 30
            # underperform is the remainder (15 to 60)

        # High pressure compresses the no-effect zone — players are more
        # likely to either rise or crumble in big moments
        if normalizedPressure >= 0.7:
            compressionFactor = (normalizedPressure - 0.7) / 0.3  # 0→1 as pressure goes 70→100
            noEffectReduction = noEffectChance * 0.5 * compressionFactor
            noEffectChance -= noEffectReduction
            overPerformChance += noEffectReduction * 0.5
            # underperform (remainder) gets the other half
        
        if roll <= overPerformChance:
            # Overperform
            return batched_random() * maxVariance
        elif roll <= overPerformChance + noEffectChance:
            # No effect
            return 0
        else:
            # Underperform — use a variance floor so even neutral players can
            # produce choke-level modifiers under high pressure.  The floor only
            # kicks in when pressure is significant (≥0.5 normalized).
            chokeVariance = maxVariance
            if normalizedPressure >= 0.5:
                chokeVariance = max(2.0, maxVariance)
            return -(batched_random() * chokeVariance)


    def getPlayerAttributes(self, position, physicalSeed = None, mentalSeed = None):
        # Generate seeds if not provided. Switched from uniform randint
        # to a Gaussian centered at 78 so the seed distribution itself
        # is bell-shaped — players with no seed passed in (legacy paths,
        # one-off creations) now match the league-balanced curve.
        from constants import GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD
        if physicalSeed is None:
            physicalSeed = int(np.clip(np.random.normal(GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD), 60, 100))
        if mentalSeed is None:
            mentalSeed = int(np.clip(np.random.normal(GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD), 60, 100))

        # Physical skills: tight variance around the seed. stdDev was 5
        # → 3, narrowing the spread of attribute values around the
        # player's overall talent level. Reduces the per-player gap
        # between, say, a player's best and worst attribute.
        stdDev = 3
        numSkills = 3
        skillValList = np.random.normal(physicalSeed, stdDev, numSkills)
        skillValList = np.clip(skillValList, 60, 100)
        skillValList: list = skillValList.tolist()


        if position is Position.QB:
            self.armStrength = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.accuracy = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.agility = int(skillValList.pop(randint(0, len(skillValList)) - 1))
        elif position is Position.RB:
            self.power = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.speed = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.agility = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.hands = np.random.normal(physicalSeed, stdDev)
            self.hands = int(np.clip(self.hands, 60, 100))
            self.reach = np.random.normal(physicalSeed, stdDev)
            self.reach = int(np.clip(self.reach, 60, 100))
        elif position is Position.WR:
            self.hands = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.speed = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.agility = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.reach = np.random.normal(physicalSeed, stdDev)
            self.reach = int(np.clip(self.reach, 60, 100))
        elif position is Position.TE:
            self.hands = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.power = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.agility = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.reach = np.random.normal(physicalSeed, stdDev)
            self.reach = int(np.clip(self.reach, 60, 100))
        elif position is Position.K:
            self.legStrength = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.accuracy = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.agility = int(skillValList.pop(randint(0, len(skillValList)) - 1))
        else:
            self.power = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.speed = int(skillValList.pop(randint(0, len(skillValList)) - 1))
            self.agility = int(skillValList.pop(randint(0, len(skillValList)) - 1))

        # Intangibles: split into two pools.
        #
        # Pool A — game-formula attrs (60-100, stdDev 7): focus, instinct,
        # creativity, discipline. These are baked into linear weights across
        # ~14 game-sim formulas (xFactor, vision, fumble resist, route
        # variance, drop chance, defensive coverage, etc). Keeping them in
        # the original "pro minimum" range avoids cascading balance issues —
        # a 30-discipline player would fumble dramatically more often, etc.
        #
        # Pool B — locker-room/state attrs (30-100, mentalSeed offset down
        # to 50, stdDev 12): attitude, resilience, selfBelief. These feed
        # composites and modulators (contagion, fatigue, confidence
        # volatility) — wider range produces real toxic teammates, fragile
        # players, and confidence-volatile players without breaking the
        # game-formula balance.
        # gameStdDev tightened from 7 → 5 to match the narrower physical
        # spread above. Keeps game-formula attrs (focus, instinct,
        # creativity, discipline) closer to the player's seed.
        gameStdDev = 5
        gamePool = np.random.normal(mentalSeed, gameStdDev, 4)
        gamePool = np.clip(gamePool, 60, 100).tolist()

        # Locker-room pool centers slightly lower with bigger variance so the
        # tails actually get used. mentalSeed-7 keeps most players near-pro
        # (median ~73) while letting a meaningful minority fall into real
        # trouble (10-15% below 60, 3-5% below 50). Clipped to 30 for the
        # extreme tail — actual head cases exist but stay rare.
        lrCenter = max(55, mentalSeed - 7)
        lrStdDev = 10
        lrPool = np.random.normal(lrCenter, lrStdDev, 3)
        lrPool = np.clip(lrPool, 30, 100).tolist()

        self.instinct    = int(gamePool.pop(randint(0, len(gamePool)) - 1))
        self.focus       = int(gamePool.pop(randint(0, len(gamePool)) - 1))
        self.creativity  = int(gamePool.pop(randint(0, len(gamePool)) - 1))
        self.discipline  = int(gamePool.pop(randint(0, len(gamePool)) - 1))
        self.attitude    = int(lrPool.pop(randint(0, len(lrPool)) - 1))
        self.attitudeBaseline = self.attitude   # disposition anchor — drift reverts toward this
        self.resilience  = int(lrPool.pop(randint(0, len(lrPool)) - 1))
        # selfBelief: governs how volatile this player's confidence is in
        # response to performance and team form. High = stable; low = volatile.
        self.selfBelief  = int(lrPool.pop(randint(0, len(lrPool)) - 1))

        # Generate any missing core physical attributes (needed for defensive ratings)
        # Core 5: speed, power, agility, hands, reach — every player needs these
        coreAttrs = {'speed': self.speed, 'power': self.power, 'agility': self.agility,
                     'hands': self.hands, 'reach': self.reach}
        for attr, val in coreAttrs.items():
            if val == 0:
                generated = int(np.clip(np.random.normal(physicalSeed, stdDev), 60, 100))
                setattr(self, attr, generated)

        # ⚠️ BASE ATTRIBUTES (owner, 2026-10-18; `base_attributes`, `docs/BASE_ATTRIBUTES_DESIGN.md`): behind the flag, his
        # skills come from bases drawn off the same two seeds -- Speed, Quickness, Strength, Coordination, Size; Reading,
        # Composure, Daring -- instead of each one a few points off one seed. The locker-room pool and the independent
        # rolls above are personality, not ability, and stay as drawn.
        import base_attributes as _BA
        if _BA.BASE_ATTRIBUTES:
            state, skills = _BA.drawPlayer(physicalSeed, mentalSeed, np.random.default_rng(randint(0, 2 ** 31)))
            self.bases, self.trueBases, self.potentialBases = state['bases'], state['trueBases'], state['potentialBases']
            self.skillNoise = state['noise']
            self.size = self.bases['Size']
            for attr in ('speed', 'agility', 'power', 'hands', 'reach', 'instinct', 'focus', 'creativity', 'discipline'):
                setattr(self, attr, int(round(skills[attr])))
            if position in (Position.QB, Position.K):
                self.accuracy = int(round(skills['accuracy']))
            if position is Position.QB:
                self.armStrength = int(round(skills['armStrength']))
            if position is Position.K:
                self.legStrength = int(round(skills['legStrength']))

        # Snapshot TRUE SKILL from the generated physical attrs — the mature
        # target. current == trueSkill at generation; a rookie entry discount
        # (applyEntryDiscount) later lowers current below it. Only the physical
        # skill attrs develop, so only they carry a true-skill target.
        for attr, trueName in _TRUESKILL_ATTR_PAIRS:
            setattr(self, trueName, getattr(self, attr, 0))

        # Personality (personality + quirk + mood) is assigned by personalityManager
        # via playerManager after this method returns, since OVR-tiered variant
        # gating depends on the final overall rating.

    # ── Defensive attribute calculations ─────────────────────────────────
    # Derived from the same base athletics using different formulas per
    # defensive position, shifted by the player's defensiveTalent modifier
    # to create real spread between offensive and defensive ability.

    def calculateDefensiveRating(self, position):
        """Calculate defensive skill rating based on offensive position → defensive position."""
        defPos = DEFENSIVE_POSITION_MAP.get(position)
        if defPos is None:
            return 0  # Kickers don't play defense

        if defPos == DefensivePosition.CB:
            base = self._calculateCBRating()
        elif defPos == DefensivePosition.S:
            base = self._calculateSafetyRating()
        elif defPos == DefensivePosition.LB:
            base = self._calculateLBRating()
        elif defPos == DefensivePosition.DE:
            base = self._calculateDERating()
        else:
            return 0

        talent = getattr(self, 'defensiveTalent', 0)
        return max(60, min(100, base + talent))

    def _calculateCBRating(self):
        """Cornerback: coverage + tackling."""
        coverage = round(0.4 * self.speed + 0.3 * self.agility + 0.2 * self.instinct + 0.1 * self.discipline)
        tackling = round(0.5 * self.power + 0.3 * self.speed + 0.2 * self.discipline)
        return round((coverage * 1.5 + tackling * 0.5) / 2)

    def _calculateSafetyRating(self):
        """Safety: coverage + play reading + tackling."""
        coverage = round(0.3 * self.vision + 0.3 * self.instinct + 0.2 * self.agility + 0.2 * self.focus)
        playReading = round(0.4 * self.vision + 0.3 * self.instinct + 0.3 * self.focus)
        tackling = round(0.4 * self.power + 0.3 * self.discipline + 0.3 * self.agility)
        return round((coverage + playReading + tackling) / 3)

    def _calculateLBRating(self):
        """Linebacker: tackling + run defense + blitzing."""
        tackling = round(0.4 * self.power + 0.3 * self.speed + 0.2 * self.agility + 0.1 * self.discipline)
        runDefense = round(0.4 * self.power + 0.3 * self.instinct + 0.2 * self.discipline + 0.1 * self.speed)
        blitzing = round(0.4 * self.speed + 0.3 * self.power + 0.2 * self.agility + 0.1 * self.instinct)
        return round((tackling + runDefense + blitzing) / 3)

    def _calculateDERating(self):
        """Defensive End: pass rush + run defense."""
        passRush = round(0.4 * self.power + 0.3 * self.speed + 0.2 * self.agility + 0.1 * self.instinct)
        runDefense = round(0.5 * self.power + 0.3 * self.discipline + 0.2 * self.instinct)
        return round((passRush * 1.3 + runDefense * 0.7) / 2)

    def getDefensiveAttributes(self, position):
        """Return individual defensive attributes for the player's defensive position.
        Each attribute is shifted by the player's defensiveTalent modifier."""
        defPos = DEFENSIVE_POSITION_MAP.get(position)
        if defPos is None:
            return {}

        talent = getattr(self, 'defensiveTalent', 0)
        clamp = lambda v: max(60, min(100, v + talent))

        if defPos == DefensivePosition.CB:
            return {
                'coverage': clamp(round(0.4 * self.speed + 0.3 * self.agility + 0.2 * self.instinct + 0.1 * self.discipline)),
                'tackling': clamp(round(0.5 * self.power + 0.3 * self.speed + 0.2 * self.discipline)),
            }
        elif defPos == DefensivePosition.S:
            return {
                'coverage': clamp(round(0.3 * self.vision + 0.3 * self.instinct + 0.2 * self.agility + 0.2 * self.focus)),
                'playReading': clamp(round(0.4 * self.vision + 0.3 * self.instinct + 0.3 * self.focus)),
                'tackling': clamp(round(0.4 * self.power + 0.3 * self.discipline + 0.3 * self.agility)),
            }
        elif defPos == DefensivePosition.LB:
            return {
                'tackling': clamp(round(0.4 * self.power + 0.3 * self.speed + 0.2 * self.agility + 0.1 * self.discipline)),
                'runDefense': clamp(round(0.4 * self.power + 0.3 * self.instinct + 0.2 * self.discipline + 0.1 * self.speed)),
                'blitzing': clamp(round(0.4 * self.speed + 0.3 * self.power + 0.2 * self.agility + 0.1 * self.instinct)),
            }
        elif defPos == DefensivePosition.DE:
            return {
                'passRush': clamp(round(0.4 * self.power + 0.3 * self.speed + 0.2 * self.agility + 0.1 * self.instinct)),
                'runDefense': clamp(round(0.5 * self.power + 0.3 * self.discipline + 0.2 * self.instinct)),
            }
        return {}

    def changeStat(self, value):
        if value >= 95:
            value += randint(-10, 0)
        elif value <= 75:
            value += randint(0, 10)
        else:
            value += randint(5, 5)


class PlayerQB(Player):
    def __init__(self, physicalSeed = None, mentalSeed = None):
        super().__init__()
        self.position = Position.QB
        self.defensivePosition = DefensivePosition.S
        self.attributes.getPlayerAttributes(self.position, physicalSeed, mentalSeed)
        self.updateRating()

        self.attributes.potentialArmStrength = self.attributes.armStrength + randint(0, POTENTIAL_HEADROOM)
        self.attributes.potentialAccuracy = self.attributes.accuracy + randint(0, POTENTIAL_HEADROOM)
        self.attributes.potentialAgility = self.attributes.agility + randint(0, POTENTIAL_HEADROOM)
        if self.attributes.potentialArmStrength > 100:
            self.attributes.potentialArmStrength = 100
        if self.attributes.potentialAccuracy > 100:
            self.attributes.potentialAccuracy = 100
        if self.attributes.potentialAgility > 100:
            self.attributes.potentialAgility = 100
        self.attributes.potentialSkillRating = round(((self.attributes.potentialArmStrength*1.2) + (self.attributes.potentialAccuracy*1.3) + (self.attributes.potentialAgility*.5))/3)
        if _BA.hasBases(self):          # his skill tiers from his bases (`base_attributes.syncSkills`)
            _BA.syncSkills(self)

    def updateInGameRating(self):
        self.gameAttributes.calculateIntangibles()
        self.gameAttributes.calculateSkills()
        self.gameAttributes.skillRating = round(((self.gameAttributes.armStrength*1.2) + (self.gameAttributes.accuracy*1.3) + (self.gameAttributes.agility*.5))/3)
        self.gameAttributes.overallRating = round(((self.gameAttributes.skillRating*3) + (self.gameAttributes.playMakingAbility) + (self.gameAttributes.xFactor))/5)
        if self.gameAttributes.overallRating > 100:
            self.gameAttributes.overallRating = 100

    def updateRating(self):
        self.attributes.calculateIntangibles()
        self.attributes.calculateSkills()
        self.attributes.skillRating = round(((self.attributes.armStrength*1.2) + (self.attributes.accuracy*1.3) + (self.attributes.agility*.5))/3)
        self.attributes.overallRating = round(((self.attributes.skillRating*3) + (self.attributes.playMakingAbility) + (self.attributes.xFactor))/5)
        self.offensiveRating = self.attributes.overallRating
        self.defensiveRating = self.attributes.calculateDefensiveRating(self.position)
        self.playerRating = round((self.offensiveRating + self.defensiveRating) / 2)
        self._stretchRatings()

    def offseasonTraining(self, coachDevRating: int = None, fundingDevBonus: int = 0):
        PlayerDevelopment.apply_offseason_training(self, "QB", coachDevRating=coachDevRating, fundingDevBonus=fundingDevBonus)
        self.updateRating()

class PlayerRB(Player):
    def __init__(self, physicalSeed = None, mentalSeed = None):
        super().__init__()
        self.position = Position.RB
        self.defensivePosition = DefensivePosition.LB
        self.isOpen = False
        self.attributes.getPlayerAttributes(self.position, physicalSeed, mentalSeed)
        self.updateRating()

        self.attributes.potentialSpeed = self.attributes.speed + randint(0, POTENTIAL_HEADROOM)
        self.attributes.potentialPower = self.attributes.power + randint(0, POTENTIAL_HEADROOM)
        self.attributes.potentialReach = self.attributes.reach + randint(0, POTENTIAL_HEADROOM)
        self.attributes.potentialAgility = self.attributes.agility + randint(0, POTENTIAL_HEADROOM)
        if self.attributes.potentialSpeed > 100:
            self.attributes.potentialSpeed = 100
        if self.attributes.potentialPower > 100:
            self.attributes.potentialPower = 100
        if self.attributes.potentialReach > 100:
            self.attributes.potentialReach = 100
        if self.attributes.potentialAgility > 100:
            self.attributes.potentialAgility = 100
        self.attributes.potentialSkillRating = round(((self.attributes.potentialPower*1.2) + (self.attributes.potentialSpeed*1.3) + (self.attributes.potentialAgility*.5))/3)
        if _BA.hasBases(self):          # his skill tiers from his bases (`base_attributes.syncSkills`)
            _BA.syncSkills(self)

    def updateInGameRating(self):
        self.gameAttributes.calculateIntangibles()
        self.gameAttributes.calculateSkills()
        self.gameAttributes.skillRating = round(((self.gameAttributes.speed*.7) + (self.gameAttributes.power*1.3) + (self.gameAttributes.agility*1))/3)
        self.gameAttributes.overallRating = round(((self.gameAttributes.skillRating*3) + (self.gameAttributes.playMakingAbility) + (self.gameAttributes.xFactor))/5)
        if self.gameAttributes.overallRating > 100:
            self.gameAttributes.overallRating = 100

    def updateRating(self):
        self.attributes.calculateIntangibles()
        self.attributes.calculateSkills()
        self.attributes.skillRating = round(((self.attributes.speed*.7) + (self.attributes.power*1.3) + (self.attributes.agility*1))/3)
        self.attributes.overallRating = round(((self.attributes.skillRating*3) + (self.attributes.playMakingAbility) + (self.attributes.xFactor))/5)
        self.offensiveRating = self.attributes.overallRating
        self.defensiveRating = self.attributes.calculateDefensiveRating(self.position)
        self.playerRating = round((self.offensiveRating + self.defensiveRating) / 2)
        self._stretchRatings()


    def offseasonTraining(self, coachDevRating: int = None, fundingDevBonus: int = 0):
        PlayerDevelopment.apply_offseason_training(self, "RB", coachDevRating=coachDevRating, fundingDevBonus=fundingDevBonus)
        self.updateRating()

class PlayerWR(Player):
    def __init__(self, physicalSeed = None, mentalSeed = None):
        super().__init__()
        self.position = Position.WR
        self.defensivePosition = DefensivePosition.CB
        self.isOpen = False
        self.attributes.getPlayerAttributes(self.position, physicalSeed, mentalSeed)
        self.updateRating()

        self.attributes.potentialSpeed = self.attributes.speed + randint(0, POTENTIAL_HEADROOM)
        self.attributes.potentialHands = self.attributes.hands + randint(0, POTENTIAL_HEADROOM)
        self.attributes.potentialReach = self.attributes.reach + randint(0, POTENTIAL_HEADROOM)
        self.attributes.potentialAgility = self.attributes.agility + randint(0, POTENTIAL_HEADROOM)
        if self.attributes.potentialSpeed > 100:
            self.attributes.potentialSpeed = 100
        if self.attributes.potentialHands > 100:
            self.attributes.potentialHands = 100
        if self.attributes.potentialReach > 100:
            self.attributes.potentialReach = 100
        if self.attributes.potentialAgility > 100:
            self.attributes.potentialAgility = 100
        self.attributes.potentialSkillRating = round(((self.attributes.potentialHands*1.2) + (self.attributes.potentialSpeed*1.3) + (self.attributes.potentialAgility*.5))/3)
        if _BA.hasBases(self):          # his skill tiers from his bases (`base_attributes.syncSkills`)
            _BA.syncSkills(self)

    def updateInGameRating(self):
        self.gameAttributes.calculateIntangibles()
        self.gameAttributes.calculateSkills()
        self.gameAttributes.skillRating = round(((self.gameAttributes.speed*.7) + (self.gameAttributes.hands*1.5) + (self.gameAttributes.agility*.8))/3)
        self.gameAttributes.overallRating = round(((self.gameAttributes.skillRating*3) + (self.gameAttributes.playMakingAbility) + (self.gameAttributes.xFactor))/5)
        if self.gameAttributes.overallRating > 100:
            self.gameAttributes.overallRating = 100

    def updateRating(self):
        self.attributes.calculateIntangibles()
        self.attributes.calculateSkills()
        self.attributes.skillRating = round(((self.attributes.speed*.7) + (self.attributes.hands*1.5) + (self.attributes.agility*.8))/3)
        self.attributes.overallRating = round(((self.attributes.skillRating*3) + (self.attributes.playMakingAbility) + (self.attributes.xFactor))/5)
        self.offensiveRating = self.attributes.overallRating
        self.defensiveRating = self.attributes.calculateDefensiveRating(self.position)
        self.playerRating = round((self.offensiveRating + self.defensiveRating) / 2)
        self._stretchRatings()


    def offseasonTraining(self, coachDevRating: int = None, fundingDevBonus: int = 0):
        PlayerDevelopment.apply_offseason_training(self, "WR", coachDevRating=coachDevRating, fundingDevBonus=fundingDevBonus)
        self.updateRating()

class PlayerTE(Player):
    def __init__(self, physicalSeed = None, mentalSeed = None):
        super().__init__()
        self.position = Position.TE
        self.defensivePosition = DefensivePosition.DE
        self.isOpen = False
        self.attributes.getPlayerAttributes(self.position, physicalSeed, mentalSeed)
        self.updateRating()

        self.attributes.potentialHands = self.attributes.hands + randint(0, POTENTIAL_HEADROOM)
        self.attributes.potentialReach = self.attributes.reach + randint(0, POTENTIAL_HEADROOM)
        self.attributes.potentialPower = self.attributes.power + randint(0, POTENTIAL_HEADROOM)
        self.attributes.potentialAgility = self.attributes.agility + randint(0, POTENTIAL_HEADROOM)
        if self.attributes.potentialHands > 100:
            self.attributes.potentialHands = 100
        if self.attributes.potentialReach > 100:
            self.attributes.potentialReach = 100
        if self.attributes.potentialPower > 100:
            self.attributes.potentialPower = 100
        if self.attributes.potentialAgility > 100:
            self.attributes.potentialAgility = 100
        self.attributes.potentialSkillRating = round(((self.attributes.potentialPower*1.2) + (self.attributes.potentialHands*1.3) + (self.attributes.potentialAgility*.5))/3)
        if _BA.hasBases(self):          # his skill tiers from his bases (`base_attributes.syncSkills`)
            _BA.syncSkills(self)
    
    def updateInGameRating(self):
        self.gameAttributes.calculateIntangibles()
        self.gameAttributes.calculateSkills()
        self.gameAttributes.skillRating = round(((self.gameAttributes.power*1.3) + (self.gameAttributes.hands*1) + (self.gameAttributes.agility*.7))/3)
        self.gameAttributes.overallRating = round(((self.gameAttributes.skillRating*3) + (self.gameAttributes.playMakingAbility) + (self.gameAttributes.xFactor))/5)
        if self.gameAttributes.overallRating > 100:
            self.gameAttributes.overallRating = 100

    def updateRating(self):
        self.attributes.calculateIntangibles()
        self.attributes.calculateSkills()
        self.attributes.skillRating = round(((self.attributes.power*1.3) + (self.attributes.hands*1) + (self.attributes.agility*.7))/3)
        self.attributes.overallRating = round(((self.attributes.skillRating*3) + (self.attributes.playMakingAbility) + (self.attributes.xFactor))/5)
        self.offensiveRating = self.attributes.overallRating
        self.defensiveRating = self.attributes.calculateDefensiveRating(self.position)
        self.playerRating = round((self.offensiveRating + self.defensiveRating) / 2)
        self._stretchRatings()


    def offseasonTraining(self, coachDevRating: int = None, fundingDevBonus: int = 0):
        PlayerDevelopment.apply_offseason_training(self, "TE", coachDevRating=coachDevRating, fundingDevBonus=fundingDevBonus)
        self.updateRating()

class PlayerK(Player):
    def __init__(self, physicalSeed = None, mentalSeed = None):
        super().__init__()
        self.position = Position.K
        self.defensivePosition = None
        self.maxFgDistance = 0
        self.attributes.getPlayerAttributes(self.position, physicalSeed, mentalSeed)
        self.updateRating()

        self.attributes.potentialLegStrength = self.attributes.legStrength + randint(0, POTENTIAL_HEADROOM)
        self.attributes.potentialAccuracy = self.attributes.accuracy + randint(0, POTENTIAL_HEADROOM)
        if self.attributes.potentialLegStrength > 100:
            self.attributes.potentialLegStrength = 100
        if self.attributes.potentialAccuracy > 100:
            self.attributes.potentialAccuracy = 100
        self.attributes.potentialSkillRating = round((self.attributes.potentialLegStrength + self.attributes.potentialAccuracy)/2)
        if _BA.hasBases(self):          # his skill tiers from his bases (`base_attributes.syncSkills`)
            _BA.syncSkills(self)
    
    def updateInGameRating(self):
        self.gameAttributes.calculateIntangibles()
        self.gameAttributes.calculateSkills()
        self.gameAttributes.skillRating = round((self.gameAttributes.legStrength + self.gameAttributes.accuracy)/2)
        self.gameAttributes.overallRating = round(((self.gameAttributes.skillRating*3) + (self.gameAttributes.playMakingAbility) + (self.gameAttributes.xFactor))/5)
        if self.gameAttributes.overallRating > 100:
            self.gameAttributes.overallRating = 100
        # FG range must track the IN-GAME leg. Funding/morale, team disposition,
        # form, and rally-driven boosts all lift gameAttributes.legStrength, and
        # fieldGoalTry() resolves the attempt off the boosted rating — so recompute
        # maxFgDistance here (same formula as updateRating) to keep the 4th-down /
        # OT / end-of-half FG-range gates consistent with what actually kicks.
        # (Only read in-game; never serialized, so overwriting the base is safe.)
        self.maxFgDistance = round(50 + (self.gameAttributes.legStrength - 60) * 0.4
                                   + self._longRangeBonus())

    def updateRating(self):
        self.attributes.calculateIntangibles()
        self.attributes.calculateSkills()
        self.attributes.skillRating = round((self.attributes.legStrength + self.attributes.accuracy)/2)
        self.attributes.overallRating = round(((self.attributes.skillRating*3) + (self.attributes.playMakingAbility) + (self.attributes.xFactor))/5)
        self.offensiveRating = self.attributes.overallRating
        self.defensiveRating = self.offensiveRating  # Kickers: no defensive role, rating = offensive
        self.playerRating = self.attributes.overallRating
        self._stretchRatings()
        # Max attemptable FG distance, scaled across the legStrength domain
        # (60-100). Weakest leg can still attempt ~50-yarders; elite legs reach
        # the mid-60s. leg 60 -> 50, 80 -> 58, 100 -> 66. The make-probability
        # model (not this cap) gates whether a long attempt is worth taking.
        self.maxFgDistance = round(50 + (self.attributes.legStrength - 60) * 0.4
                                   + self._longRangeBonus())


    def offseasonTraining(self, coachDevRating: int = None, fundingDevBonus: int = 0):
        PlayerDevelopment.apply_offseason_training(self, "K", coachDevRating=coachDevRating, fundingDevBonus=fundingDevBonus)
        self.updateRating()