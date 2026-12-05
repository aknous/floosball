"""
PlayerManager - Manages player lifecycle, lists, and organization
Replaces the scattered player-related global variables and functions in floosball.py
"""

from typing import List, Optional, Dict, Any, Tuple
from managers import payroll
import os
import floosball_player as FloosPlayer
import floosball_team as FloosTeam
from logger_config import get_logger

# Database imports
try:
    from database import get_session, clear_database
    from database.config import USE_DATABASE
    from database.repositories import PlayerRepository, UnusedNameRepository
    from database.models import Player as DBPlayer, PlayerAttributes as DBPlayerAttributes
    DATABASE_AVAILABLE = True
except ImportError:
    DATABASE_AVAILABLE = False
    USE_DATABASE = False

logger = get_logger("floosball.playerManager")


def _perfRating(player, attr: str) -> Optional[int]:
    """A season performance rating worth writing down, or None.

    The ratings are percentile-of-production and start every season at 0, so a
    0 means "not calculated yet", not "was terrible". Storing that would erase
    the reading a moment before it was taken.
    """
    value = getattr(player, attr, 0) or 0
    try:
        value = int(round(float(value)))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _payrollBudget(team):
    """The team's payroll budget for an FA-draft signing, or None with payroll off.
    Contracts are post-decrement here (the draft runs after step 3), each carried
    with its player so an upgrade cut can free his salary."""
    tid = getattr(team, 'id', None)
    if not payroll.salariesActive() or not payroll.hasFinances(tid):
        return None
    income, upkeep = payroll.financesOf(tid)
    contracts = []
    for p in payroll.rosterPlayers(team):
        sal, runs = payroll.salaryOf(p), payroll.contractRuns(p)
        if sal > 0 and runs > 0:
            contracts.append((sal, runs, p))
    roster = getattr(team, 'rosterDict', None) or {}
    return {'contracts': contracts, 'balance': payroll.balanceOf(tid),
            'income': income, 'upkeep': upkeep, 'minimum': payroll.minimumSalary(),
            'open': sum(1 for s in payroll.ROSTER_SLOTS if roster.get(s) is None)}


def _stampSigningSalary(player) -> None:
    """Lock a salary onto a free agent's new contract: his asking salary, or the minimum
    for a last-resort generated stopgap."""
    if getattr(player, '_minimumSalary', False):
        player.salary = payroll.minimumSalary() if payroll.salariesActive() else 0
        player._minimumSalary = False
    else:
        payroll.stampSalary(player)


def isHeldWashout(player) -> bool:
    """A prospect past his window kept in the pipeline through the FA draft as the fallback
    for an open slot at his position (`HOLD_WASHOUT_FOR_OPEN_SLOT`, owner 2026-12-04).

    Derived, not stored: `_advanceProspectWindow` releases every prospect who reaches the
    window EXCEPT these, so a prospect still in a pipeline at the window is one. That makes
    it survive a restart between step 3.78 and the FA draft with nothing extra persisted
    (`is_prospect`, `prospect_seasons` and `drafting_team_id` are all saved).

    He is only a floor for that slot: never traded, never cut for, never counted against
    the pipeline cap, and released the moment his position has no open slot left
    (`PlayerManager.releaseHeldWashouts`)."""
    from constants import PROSPECT_DEVELOPMENT_WINDOW
    return (bool(getattr(player, 'is_prospect', False))
            and int(getattr(player, 'prospect_seasons', 0) or 0) >= int(PROSPECT_DEVELOPMENT_WINDOW))


_POS_TO_SLOTS = {1: ('qb',), 2: ('rb',), 3: ('wr1', 'wr2'), 4: ('te',), 5: ('k',)}


def openSlotsAt(team, posValue) -> int:
    """How many of the team's roster slots at this position are empty."""
    roster = getattr(team, 'rosterDict', None) or {}
    return sum(1 for s in _POS_TO_SLOTS.get(posValue, ()) if roster.get(s) is None)


def stampPromotion(player, season) -> None:
    """Mark that this prospect was promoted onto a roster in THIS offseason.

    ⚠️ A PROMOTION IS A COMMITMENT, AND NOTHING RECORDED IT. Reported live: a team
    drafted a prospect, promoted him, and cut him again — all inside one offseason. The
    FA draft already carries the right rule for its own signings (`_draftFilledSlots`,
    "a slot filled during this draft is off limits"), but that set is stamped only when
    a FREE AGENT is signed, so a promoted prospect walked straight past it. The cut then
    cost the club the pick, the prospect and a fee to end up back where it started.

    ⚠️ THE SEASON IS ENOUGH HERE, unlike the trade stamp next door, which needs the
    phase as well because trades happen in-season AND in the offseason and the offseason
    runs under the number of the season it follows. Every promotion path is offseason-only
    (`_promoteProspectsAutonomously` from `_handleOffseason`, and the prospect branch of
    `_attemptRosterFill` from the FA draft), so a matching season number can only mean
    this offseason. Once play starts the number has moved on and the man is cuttable,
    which is exactly the rule: promoted in the offseason, he starts the season there.

    ⚠️ IN-MEMORY, and a restart clears it — the same trade-off `stampTradeAcquisition`
    documents. It fails permissive: the worst case is one legal-looking cut, not a lost
    player.
    """
    try:
        player._promotedInSeason = int(season or 0)
    except Exception:
        pass


def wasPromotedThisOffseason(player, season) -> bool:
    """Was this player promoted off the prospect list in the offseason now running?

    The single predicate behind every cut path, so "promoted, therefore not cuttable"
    cannot be enforced in one place and forgotten in the next — the FA-draft upgrade cut,
    the GM's cut-for-upgrade sweep, the cut that makes room for ANOTHER prospect, and the
    cut that makes room for a trade are four separate deciders that all reach a roster.
    """
    if player is None:
        return False
    stamped = getattr(player, '_promotedInSeason', None)
    if stamped is None:
        return False
    try:
        return int(stamped) == int(season or 0)
    except (TypeError, ValueError):
        return False


# The fan sentiment the GM brain read this offseason ({playerId: -1..+1}, quorum-gated),
# published by `seasonManager._foBrainForOffseason` so every cut path sees the same
# verdicts through `isCutProtected`.
_fanSentiment: dict = {}


def setFanSentiment(sentimentMap) -> None:
    global _fanSentiment
    _fanSentiment = dict(sentimentMap or {})


def fanVerdict(player, sentimentMap=None):
    """'keep', 'walk' or None: what this player's own team's fans have clearly said.

    ⚠️ NO RATINGS IS NO VERDICT (owner, 2026-10-03: "if a player has no ratings, that
    cant be interpreted as a 0 rating"). The map holds only players whose fans met their
    team's rater quorum; anyone absent gets None and the normal logic decides."""
    from constants import FAN_VERDICT_KEEP_SENTIMENT, FAN_VERDICT_WALK_SENTIMENT
    pid = getattr(player, 'id', None)
    source = _fanSentiment if sentimentMap is None else sentimentMap
    if pid is None or pid not in source:
        return None
    sentiment = float(source[pid] or 0.0)
    if sentiment >= FAN_VERDICT_KEEP_SENTIMENT:
        return 'keep'
    if sentiment <= FAN_VERDICT_WALK_SENTIMENT:
        return 'walk'
    return None


def signedThisOffseason(player) -> bool:
    """Was this player signed or re-signed in the CURRENT offseason? His contract has not
    started counting down (`termRemaining == term`; the decrement runs at the top of the
    offseason, before any signing). OFFSEASON ONLY: in-season every contract signed last
    offseason reads the same way.

    ⚠️ No signing then cutting in the same offseason (owner, 2026-10-03: "I generally dont
    want teams signing players and then cutting them in the offseason"). It was enforced
    only on the prospect cut, so the FA draft's upgrade cut re-signed a player at step 3
    and released him in the draft: measured on a prod copy, Boston re-signed Rusty Mateo
    and cut him a few picks later to sign Winslow Jormp."""
    term = getattr(player, 'term', None) or 0
    remaining = getattr(player, 'termRemaining', None) or 0
    return bool(term) and remaining >= term


def isCutProtected(player, season, ignoreProspectContract: bool = False) -> bool:
    """May this rostered player NOT be cut? The one predicate every cut path reads.

    `ignoreProspectContract` is for ONE caller, the team choosing between two of its own
    prospects (`seasonManager._prospectContractYields`, owner 2026-10-17): the promotion
    contract yields there, the other two rules still hold.

    Three rules:
      - his own fans clearly want him (`fanVerdict` 'keep', average 4+);
      - promoted in this same offseason (`wasPromotedThisOffseason`);
      - ⚠️ STILL ON HIS PROMOTION CONTRACT (`onProspectContract`, owner 2026-09-27): a
        promoted prospect can only stay rostered or be traded, never cut, until that
        contract expires. The contract runs at least his seasons left in the pipeline
        (`promotionTerm`), so this is the same control the club had over him as a
        prospect, where he could only be promoted or traded. Cutting him to make room
        for a trade or an upgrade would hand another club the development it waited for.
    """
    if player is None:
        return False
    if getattr(player, 'onProspectContract', False) and not ignoreProspectContract:
        return True
    # A player his own fans clearly want (average 4+) cannot be cut (owner, 2026-10-03).
    if fanVerdict(player) == 'keep':
        return True
    return wasPromotedThisOffseason(player, season)



class _ConsensusBrain:
    """A GM brain whose read of every prospect is the public consensus ceiling (vision 0,
    no scouting error), for the public prospect ranking. Everything else is the real
    brain's."""

    def __init__(self, brain):
        self._brain = brain

    def __getattr__(self, name):
        return getattr(self._brain, name)

    def _ceilingRating(self, player, team=None) -> int:
        try:
            return int(round(player.projectionFor(0.0)[1]))
        except Exception:
            return int(getattr(player, 'playerRating', 0) or 0)

class PlayerManager:
    """Manages player lifecycle, lists, and organization"""
    
    def __init__(self, serviceContainer):
        self.serviceContainer = serviceContainer
        
        # Database session and repositories (if database enabled)
        self.db_session = None
        self.player_repo = None
        self.name_repo = None
        
        if DATABASE_AVAILABLE and USE_DATABASE:
            self.db_session = get_session()
            self.player_repo = PlayerRepository(self.db_session)
            self.name_repo = UnusedNameRepository(self.db_session)
            logger.info("PlayerManager using DATABASE storage")
        else:
            logger.info("PlayerManager using JSON file storage")
        
        # Main player lists (replaces global variables)
        self.activePlayers: List[FloosPlayer.Player] = []
        self.freeAgents: List[FloosPlayer.Player] = []
        self.retiredPlayers: List[FloosPlayer.Player] = []
        self.newlyRetiredPlayers: List[FloosPlayer.Player] = []
        self.hallOfFame: List[FloosPlayer.Player] = []
        self.rookieDraftList: List[FloosPlayer.Player] = []
        self.unusedNames: List[str] = []
        # Recycled retiree names held out of the usable pool until their season.
        # In-memory list of (name, availableSeason); persisted alongside unusedNames.
        self.pendingNames: List[tuple] = []
        
        # Position-specific lists (replaces activeQbList, etc.)
        self.activeQbs: List[FloosPlayer.Player] = []
        self.activeRbs: List[FloosPlayer.Player] = []
        self.activeWrs: List[FloosPlayer.Player] = []
        self.activeTes: List[FloosPlayer.Player] = []
        self.activeKs: List[FloosPlayer.Player] = []
        
        logger.info("PlayerManager initialized")
    
    def __del__(self):
        """Cleanup database session when manager is destroyed"""
        if self.db_session:
            try:
                self.db_session.close()
            except Exception:
                pass
    
    def generatePlayers(self, config: Dict[str, Any], force_fresh: bool = False) -> None:
        """Generate or load initial player pool (replaces getPlayers function)"""
        logger.info("Generating initial player pool")
        
        # First try to load existing players (unless force fresh is requested)
        if not force_fresh and self._loadExistingPlayers():
            logger.info(f"Loaded {len(self.activePlayers)} existing players from data files")
            # Still need to load unused names for replacement player generation
            self.loadNameLists(config)
            return
        
        # If no existing players found, generate new ones
        logger.info("No existing players found, generating new player pool")
        leagueConfig = config.get('leagueConfig', {})
        # Size the starting pool off the ACTUAL club count. This was a flat 144 —
        # 24 clubs x 6 slots — so expanding the league silently under-generated and
        # the opening draft left whole rosters empty (the supply floor only runs
        # later, by which point the draft has already happened). An explicit
        # initialPlayerCount in config still wins if one is set.
        slotsPerTeam = 6
        teamCount = len(config.get('teams') or []) or 24
        totalPlayers = leagueConfig.get('initialPlayerCount') or (teamCount * slotsPerTeam)
        logger.info(f"Initial pool: {totalPlayers} players for {teamCount} clubs "
                    f"({slotsPerTeam} slots each)")
        
        # Load name lists from main config
        self.loadNameLists(config)
        
        # Generate players by position
        self.generatePlayersByPosition(totalPlayers)
        
        # Save remaining unused names
        self.saveUnusedNames()
        
        logger.info(f"Generated {len(self.activePlayers)} total players")
    
    def _loadExistingPlayers(self) -> bool:
        """
        Load existing players from data files or database
        Returns True if players were loaded, False if no existing players found
        """
        # Try database first if enabled
        if DATABASE_AVAILABLE and USE_DATABASE and self.player_repo:
            logger.debug("Attempting to load players from database")
            return self._loadPlayersFromDatabase()
        
        # Fall back to JSON files
        logger.debug("Attempting to load players from JSON files")
        return self._loadPlayersFromJSON()
    
    def _loadPlayersFromJSON(self) -> bool:
        """
        Load existing players from JSON data files
        Returns True if players were loaded, False if no existing players found
        """
        import os
        import glob
        import json
        
        player_data_path = "data/playerData"
        
        # Check if player data directory exists and has files
        if not os.path.exists(player_data_path):
            logger.debug("Player data directory does not exist")
            return False
        
        player_files = glob.glob(os.path.join(player_data_path, "player*.json"))
        if not player_files:
            logger.debug("No player data files found")
            return False
        
        logger.info(f"Found {len(player_files)} existing player files, loading...")
        
        # Load players from JSON files
        loaded_players = []
        for file_path in sorted(player_files):
            try:
                with open(file_path, 'r') as f:
                    player_data = json.load(f)
                
                # Create player object from data
                player = self._createPlayerFromData(player_data)
                if player:
                    loaded_players.append(player)
                    
            except Exception as e:
                logger.warning(f"Failed to load player from {file_path}: {e}")
                continue
        
        if not loaded_players:
            logger.warning("No valid players could be loaded from data files")
            return False
        
        # Set loaded players as active players
        self.activePlayers = loaded_players
        
        # Rebuild position lists from loaded players
        self.rebuildPositionLists()
        
        # Organize players by position and assign tiers
        self.sortPlayersByPosition()
        
        logger.info(f"Successfully loaded {len(loaded_players)} players from data files")
        return True
    
    def _createPlayerFromData(self, player_data: Dict[str, Any]) -> FloosPlayer.Player:
        """Create a Player object from saved JSON data using position-specific classes"""
        import floosball_player as FloosPlayer
        
        try:
            # Get position value to determine which class to instantiate
            position_value = player_data.get('position', 1)
            player_rating = player_data.get('playerRating', 74)
            player_name = player_data['name']
            
            # Create position-specific player instance with rating as seed
            player = None
            if position_value == 1:  # QB
                player = FloosPlayer.PlayerQB(player_rating)
            elif position_value == 2:  # RB
                player = FloosPlayer.PlayerRB(player_rating)
            elif position_value == 3:  # WR
                player = FloosPlayer.PlayerWR(player_rating)
            elif position_value == 4:  # TE
                player = FloosPlayer.PlayerTE(player_rating)
            elif position_value == 5:  # K
                player = FloosPlayer.PlayerK(player_rating)
            else:
                logger.warning(f"Invalid position {position_value} for player {player_name}, defaulting to QB")
                player = FloosPlayer.PlayerQB(player_rating)
            
            # Set name
            player.name = player_name
            
            # Set basic properties
            player.id = player_data.get('id', 1)
            player.currentNumber = player_data.get('currentNumber', 0)
            player.preferredNumber = player_data.get('preferredNumber', 0)
            player.seasonsPlayed = player_data.get('seasonsPlayed', 0)
            player.term = player_data.get('term', 2)
            player.termRemaining = player_data.get('termRemaining', 2)
            player.capHit = player_data.get('capHit', 2)
            player.seasonPerformanceRating = player_data.get('seasonPerformanceRating', 0)
            player.playerRating = player_rating
            player.freeAgentYears = player_data.get('freeAgentYears', 0)
            
            # Set player tier
            tier_name = player_data.get('tier', 'TierC')
            try:
                player.playerTier = getattr(FloosPlayer.PlayerTier, tier_name)
            except AttributeError:
                logger.warning(f"Unknown tier {tier_name} for player {player.name}, defaulting to TierC")
                player.playerTier = FloosPlayer.PlayerTier.TierC
            
            # Set service time
            service_time_name = player_data.get('serviceTime', 'Rookie')
            try:
                player.serviceTime = getattr(FloosPlayer.PlayerServiceTime, service_time_name)
            except AttributeError:
                logger.warning(f"Unknown service time {service_time_name} for player {player.name}, defaulting to Rookie")
                player.serviceTime = FloosPlayer.PlayerServiceTime.Rookie
            
            # Set team (may be string or None)
            team_name = player_data.get('team')
            if team_name and team_name != 'Free Agent' and team_name != 'Retired':
                player.team = team_name  # Will be resolved to team object later
            else:
                player.team = team_name  # Keep as string for Free Agent/Retired
            
            # Load attributes - overwrite the auto-generated attributes with saved values
            if 'attributes' in player_data:
                attr_data = player_data['attributes']
                for attr_name, attr_value in attr_data.items():
                    if hasattr(player.attributes, attr_name):
                        setattr(player.attributes, attr_name, attr_value)
            
            # Load career stats
            if 'careerStats' in player_data:
                player.careerStatsDict = player_data['careerStats']
            
            # Load season stats archive
            if 'seasonStatsArchive' in player_data:
                archive_data = player_data['seasonStatsArchive']
                # Convert from dict with numeric keys back to list
                if isinstance(archive_data, dict):
                    player.seasonStatsArchive = [archive_data[str(i)] for i in sorted([int(k) for k in archive_data.keys()])]
                else:
                    player.seasonStatsArchive = archive_data
            
            # Load awards/accolades
            player.mvpAwards = player_data.get('mvpAwards', [])
            player.allProSeasons = player_data.get('allProSeasons', [])
            player.leagueChampionships = player_data.get('leagueChampionships', [])

            # Set up season stats dict if not present
            if not hasattr(player, 'seasonStatsDict') or player.seasonStatsDict is None:
                player.seasonStatsDict = player.careerStatsDict.copy() if hasattr(player, 'careerStatsDict') else {}

            # Recalculate dual ratings (offensive/defensive) from loaded attributes
            player.updateRating()

            return player
            
        except Exception as e:
            logger.error(f"Failed to create player from data: {e}")
            return None
    
    def _loadPlayersFromDatabase(self) -> bool:
        """
        Load existing players from database if they exist
        Returns True if players were loaded, False if no existing players found
        """
        if not self.player_repo:
            logger.debug("Database not available")
            return False
        
        try:
            # Load all players from database
            db_players = self.player_repo.get_all()
            
            if not db_players:
                logger.debug("No players found in database")
                return False
            
            logger.info(f"Found {len(db_players)} players in database, loading...")
            
            # Convert database players to game Player objects
            loaded_players = []
            for db_player in db_players:
                game_player = self._createPlayerFromDatabase(db_player)
                if game_player:
                    loaded_players.append(game_player)
            
            if not loaded_players:
                logger.warning("No valid players could be loaded from database")
                return False

            # Split by service_time. Retired players belong on retiredPlayers,
            # not activePlayers — without this, the Retired tab is empty after
            # a server restart until a runtime retirement re-populates it.
            # Hall of Fame members are a subset of retired and also belong on
            # the hallOfFame list (which the /api/players?status=hof endpoint
            # reads). Without this routing the HoF tab is empty after restart.
            from floosball_player import PlayerServiceTime as _PST
            self.activePlayers = []
            self.retiredPlayers = []
            self.hallOfFame = []
            for p in loaded_players:
                if getattr(p, 'serviceTime', None) == _PST.Retired:
                    self.retiredPlayers.append(p)
                    if getattr(p, 'is_hof', False):
                        self.hallOfFame.append(p)
                else:
                    self.activePlayers.append(p)

            # Persist any backfilled seasonsPlayed/serviceTime values
            try:
                self.db_session.commit()
            except Exception:
                self.db_session.rollback()

            # Rebuild position lists from loaded players
            self.rebuildPositionLists()

            # Organize players by position and assign tiers
            self.sortPlayersByPosition()

            # Note: Players will be assigned to teams later after teams are loaded

            logger.info(f"Successfully loaded {len(loaded_players)} players from database")
            return True
            
        except Exception as e:
            logger.error(f"Failed to load players from database: {e}")
            return False
    
    def _createPlayerFromDatabase(self, db_player) -> FloosPlayer.Player:
        """Create a game Player object from database Player model"""
        try:
            # Determine position and create appropriate player class
            position_value = db_player.position
            player_rating = db_player.player_rating or 74
            
            # Create position-specific player instance
            if position_value == 1:  # QB
                player = FloosPlayer.PlayerQB(player_rating)
            elif position_value == 2:  # RB
                player = FloosPlayer.PlayerRB(player_rating)
            elif position_value == 3:  # WR
                player = FloosPlayer.PlayerWR(player_rating)
            elif position_value == 4:  # TE
                player = FloosPlayer.PlayerTE(player_rating)
            elif position_value == 5:  # K
                player = FloosPlayer.PlayerK(player_rating)
            else:
                logger.warning(f"Invalid position {position_value}, defaulting to QB")
                player = FloosPlayer.PlayerQB(player_rating)
            
            # Set basic properties from database
            player.name = db_player.name
            player.id = db_player.id
            player.currentNumber = db_player.current_number
            player.preferredNumber = db_player.preferred_number
            player.team = db_player.team_id
            player.seasonsPlayed = db_player.seasons_played
            # Backfill seasonsPlayed if never incremented (pre-fix data)
            if player.seasonsPlayed == 0:
                from database.models import PlayerSeasonStats as DBPlayerSeasonStats
                actualSeasons = self.db_session.query(DBPlayerSeasonStats).filter(
                    DBPlayerSeasonStats.player_id == player.id,
                    DBPlayerSeasonStats.games_played > 0
                ).count()
                if actualSeasons > 0:
                    player.seasonsPlayed = actualSeasons
                    db_player.seasons_played = actualSeasons
                    self._updatePlayerServiceTime(player)
                    db_player.service_time = player.serviceTime.name
                    logger.debug(f"Backfilled {player.name} seasonsPlayed={actualSeasons}, serviceTime={player.serviceTime.name}")
            player.term = db_player.term
            player.termRemaining = db_player.term_remaining
            player.capHit = db_player.cap_hit
            player.teamResignCount = int(getattr(db_player, 'team_resign_count', 0) or 0)
            player.playerRating = db_player.player_rating
            player.freeAgentYears = db_player.free_agent_years
            # Prospect pipeline state
            player.is_prospect = bool(getattr(db_player, 'is_prospect', False))
            player.lateBloomPending = int(getattr(db_player, 'late_bloom_pending', 0) or 0)
            player.talentShift = int(getattr(db_player, 'talent_shift', 0) or 0)
            player.faMotive = getattr(db_player, 'fa_motive', None)
            player.homeTeamId = getattr(db_player, 'home_team_id', None)
            player.is_undrafted = bool(getattr(db_player, 'is_undrafted', False))
            player.prospect_seasons = int(getattr(db_player, 'prospect_seasons', 0) or 0)
            player.onProspectContract = bool(getattr(db_player, 'on_prospect_contract', False))
            player.salary = int(getattr(db_player, 'salary', 0) or 0)
            player.drafting_team_id = getattr(db_player, 'drafting_team_id', None)
            player.is_upcoming_rookie = bool(getattr(db_player, 'is_upcoming_rookie', False))
            player.willRetire = bool(getattr(db_player, 'will_retire', False))
            player.is_hof = bool(getattr(db_player, 'is_hof', False))
            player.hof_season = getattr(db_player, 'hof_season', None)
            player.mvpAwards = list(getattr(db_player, 'mvp_awards', None) or [])
            player.allProSeasons = list(getattr(db_player, 'all_pro_seasons', None) or [])
            player.leagueChampionships = list(getattr(db_player, 'league_championships', None) or [])
            
            # Load tier if present
            if db_player.tier:
                from floosball_player import PlayerTier
                player.playerTier = PlayerTier[db_player.tier] if hasattr(PlayerTier, db_player.tier) else PlayerTier.TierC
            
            # Load service time if present
            if db_player.service_time:
                from floosball_player import PlayerServiceTime
                player.serviceTime = PlayerServiceTime[db_player.service_time] if hasattr(PlayerServiceTime, db_player.service_time) else PlayerServiceTime.Rookie
            
            # Load attributes from related table
            if db_player.attributes:
                import numpy as np
                attrs = db_player.attributes
                player.attributes.overallRating = attrs.overall_rating
                player.attributes.speed = attrs.speed
                player.attributes.hands = attrs.hands
                if attrs.reach and attrs.reach > 0:
                    player.attributes.reach = attrs.reach
                else:
                    # Backfill reach for pre-existing players using physical seed
                    physicalSeed = (attrs.overall_rating + 60) / 2
                    player.attributes.reach = int(np.clip(np.random.normal(physicalSeed, 8), 60, 100))
                player.attributes.agility = attrs.agility
                player.attributes.power = attrs.power
                player.attributes.armStrength = attrs.arm_strength
                player.attributes.accuracy = attrs.accuracy
                player.attributes.legStrength = attrs.leg_strength
                player.attributes.skillRating = attrs.skill_rating
                player.attributes.potentialSpeed = attrs.potential_speed
                player.attributes.potentialHands = attrs.potential_hands
                if attrs.potential_reach and attrs.potential_reach > 0:
                    player.attributes.potentialReach = attrs.potential_reach
                else:
                    player.attributes.potentialReach = int(np.clip(player.attributes.reach + np.random.randint(-5, 11), 60, 100))
                player.attributes.potentialAgility = attrs.potential_agility
                player.attributes.potentialPower = attrs.potential_power
                player.attributes.potentialArmStrength = attrs.potential_arm_strength
                player.attributes.potentialAccuracy = attrs.potential_accuracy
                player.attributes.potentialLegStrength = attrs.potential_leg_strength
                player.attributes.potentialSkillRating = attrs.potential_skill_rating
                # True skill: fall back to the current attr when unset (0/null) —
                # pre-migration players and any not yet percentile-remapped start
                # with trueSkill == current so the dev arc has a valid target.
                player.attributes.trueSkillSpeed = getattr(attrs, 'true_skill_speed', 0) or player.attributes.speed
                player.attributes.trueSkillHands = getattr(attrs, 'true_skill_hands', 0) or player.attributes.hands
                player.attributes.trueSkillReach = getattr(attrs, 'true_skill_reach', 0) or player.attributes.reach
                player.attributes.trueSkillAgility = getattr(attrs, 'true_skill_agility', 0) or player.attributes.agility
                player.attributes.trueSkillPower = getattr(attrs, 'true_skill_power', 0) or player.attributes.power
                player.attributes.trueSkillArmStrength = getattr(attrs, 'true_skill_arm_strength', 0) or player.attributes.armStrength
                player.attributes.trueSkillAccuracy = getattr(attrs, 'true_skill_accuracy', 0) or player.attributes.accuracy
                player.attributes.trueSkillLegStrength = getattr(attrs, 'true_skill_leg_strength', 0) or player.attributes.legStrength
                player.attributes.peakSpeed = getattr(attrs, 'peak_speed', 0) or 0
                player.attributes.peakHands = getattr(attrs, 'peak_hands', 0) or 0
                player.attributes.peakReach = getattr(attrs, 'peak_reach', 0) or 0
                player.attributes.peakAgility = getattr(attrs, 'peak_agility', 0) or 0
                player.attributes.peakPower = getattr(attrs, 'peak_power', 0) or 0
                player.attributes.peakArmStrength = getattr(attrs, 'peak_arm_strength', 0) or 0
                player.attributes.peakAccuracy = getattr(attrs, 'peak_accuracy', 0) or 0
                player.attributes.peakLegStrength = getattr(attrs, 'peak_leg_strength', 0) or 0
                player.attributes.routeRunning = attrs.route_running
                player.attributes.vision = attrs.vision
                player.attributes.blocking = attrs.blocking
                player.attributes.discipline = attrs.discipline
                player.attributes.attitude = attrs.attitude
                player.attributes.attitudeBaseline = getattr(attrs, 'attitude_baseline', None) or attrs.attitude
                player.attributes.focus = attrs.focus
                player.attributes.instinct = attrs.instinct
                player.attributes.creativity = attrs.creativity
                player.attributes.resilience = attrs.resilience
                player.attributes.clutchFactor = attrs.clutch_factor
                player.attributes.selfBelief = getattr(attrs, 'self_belief', 80) or 80
                player.attributes.pressureHandling = attrs.pressure_handling
                player.attributes.longevity = attrs.longevity
                player.attributes.playMakingAbility = attrs.play_making_ability
                player.attributes.xFactor = attrs.x_factor
                player.attributes.confidenceModifier = attrs.confidence_modifier
                player.attributes.determinationModifier = attrs.determination_modifier
                player.attributes.luckModifier = attrs.luck_modifier
                player.attributes.defensiveTalent = getattr(attrs, 'defensive_talent', 0) or 0
                player.attributes.fatigue = getattr(attrs, 'fatigue', 0.0) or 0.0
                player.attributes.personality = getattr(attrs, 'personality', None)
                player.attributes.quirk = getattr(attrs, 'quirk', None)
                player.attributes.mood = getattr(attrs, 'mood', 3) or 3
                player.attributes.hometown = getattr(attrs, 'hometown', None)
                player.attributes.favorite_category = getattr(attrs, 'favorite_category', None)
                player.attributes.favorite_item = getattr(attrs, 'favorite_item', None)
                player.attributes.motto = getattr(attrs, 'motto', None)

            # Load career stats from related table
            if db_player.career_stats:
                for stat_record in db_player.career_stats:
                    if stat_record.season == 0:  # Career totals
                        player.careerStatsDict = {
                            'passing': stat_record.passing_stats or {},
                            'rushing': stat_record.rushing_stats or {},
                            'receiving': stat_record.receiving_stats or {},
                            'kicking': stat_record.kicking_stats or {},
                            'defense': stat_record.defense_stats or {},
                            'returning': stat_record.returning_stats or {},
                            'gamesPlayed': stat_record.games_played,
                            'fantasyPoints': stat_record.fantasy_points,
                        }
                        # Backfill any stat keys this stored blob predates. Stats
                        # round-trip as JSON, and add_stat silently skips unknown
                        # keys, so without this an existing player would never
                        # accumulate a newly-added advanced metric.
                        from floosball_player import mergeStatDefaults
                        mergeStatDefaults(player.careerStatsDict)
                        # Re-point stat_tracker at the restored dict — without
                        # this, in-game stat increments go to the original
                        # empty dict from Player.__init__ and never reach
                        # career totals (only fantasy points slipped through
                        # via separate end-of-season rollup paths).
                        if hasattr(player, 'stat_tracker'):
                            player.stat_tracker.career_stats_dict = player.careerStatsDict

            # Recalculate dual ratings (offensive/defensive) from loaded attributes
            player.updateRating()

            return player
            
        except Exception as e:
            logger.error(f"Failed to create player from database: {e}")
            return None
    
    def assignPlayersToTeams(self) -> None:
        """
        Assign loaded players to their teams' rosters.
        This should be called after both teams and players have been loaded from the database.
        """
        # Get team manager from service container
        teamManager = self.serviceContainer.getService('team_manager')
        if not teamManager:
            logger.warning("Team manager not available, cannot assign players to teams")
            return
        
        teams = teamManager.teams
        if not teams:
            logger.warning("No teams available, cannot assign players")
            return
        
        # Create a lookup dictionary for teams by ID
        team_lookup = {team.id: team for team in teams}
        
        # Assign each player to their team's roster
        assigned_count = 0
        contract_fixes = 0
        for player in self.activePlayers:
            # Fix any players with invalid contract state (defensive initialization)
            if hasattr(player, 'term') and hasattr(player, 'termRemaining'):
                if player.termRemaining is None or player.termRemaining <= 0:
                    # If player has a valid term, use it; otherwise set default
                    if player.term and player.term > 0:
                        player.termRemaining = player.term
                    else:
                        # Set default contract based on tier
                        player.term = self._getPlayerTerm(player)
                        player.termRemaining = player.term
                    contract_fixes += 1
                    logger.info(f"Fixed contract for {player.name}: term={player.term}, termRemaining={player.termRemaining}")
            else:
                # Player missing contract attributes - initialize them
                player.term = self._getPlayerTerm(player)
                player.termRemaining = player.term
                contract_fixes += 1
                logger.info(f"Initialized contract for {player.name}: term={player.term}, termRemaining={player.termRemaining}")
        
        if contract_fixes > 0:
            logger.info(f"Fixed contract state for {contract_fixes} players during team assignment")
        
        # Pass 1 — prospects: route to their drafting team's pipeline, not the roster.
        # Prospects have is_prospect=True + drafting_team_id set (team_id is NULL in DB).
        prospectCount = 0
        for player in self.activePlayers:
            if getattr(player, 'is_prospect', False) and getattr(player, 'drafting_team_id', None):
                team = team_lookup.get(player.drafting_team_id)
                if team is not None:
                    if not hasattr(team, 'prospects'):
                        team.prospects = []
                    if player not in team.prospects:
                        team.prospects.append(player)
                    player.team = 'Prospect'  # canonical runtime marker
                    prospectCount += 1

        if prospectCount > 0:
            logger.info(f"Restored {prospectCount} prospects to team pipelines")

        # ⚠️ UPCOMING ROOKIES MUST NOT BE ROSTERED OR POOLED. They are the season's
        # draft class: visible and scoutable all season, on no roster, and deliberately
        # kept OUT of the FA pool, because the rookie draft is the one thing that clears
        # the flag (drafted -> prospect, undrafted -> free agent).
        #
        # ⚠️ THIS BLOCK RELEASED THEM INTO FREE AGENCY ON EVERY LOAD while the draft was
        # gone. That was correct then and is a CLASS-DESTROYING BUG now: the class is
        # generated at season start and drafted in the offseason, so a release-on-load
        # would empty it on the very next restart and the draft would find nothing to
        # pick. The release survives, gated, for the one case that still needs it — a
        # database carrying a class with the draft switched OFF, where those players
        # would otherwise be stranded forever: never rostered, never signable, invisible
        # to the sim but still taking up space. Self-healing and idempotent.
        from constants import rookieDraftEnabled
        upcomingCount = 0
        if not rookieDraftEnabled():
            for player in self.activePlayers:
                if getattr(player, 'is_upcoming_rookie', False):
                    player.is_upcoming_rookie = False
                    player.is_undrafted = True
                    player.freeAgentYears = 0
                    player.team = None      # picked up as a free agent just below
                    upcomingCount += 1
            if upcomingCount > 0:
                logger.info(f"Released {upcomingCount} upcoming rookie(s) into the FA "
                            f"pool — the rookie draft is off, so nothing would ever "
                            f"have placed them")
        else:
            held = sum(1 for p in self.activePlayers
                       if getattr(p, 'is_upcoming_rookie', False))
            if held:
                logger.info(f"Holding {held} upcoming rookie(s) out of rosters and the "
                            f"FA pool for the draft")

        faCount = 0
        for player in self.activePlayers:
            # Prospects are handled above; don't try to roster them
            if getattr(player, 'is_prospect', False):
                continue
            # ⚠️ And neither are upcoming rookies, who are pre-draft. Without this the
            # loop below would see `team = 'Upcoming Rookie'`, fail to resolve it to a
            # club, and fall through into the free-agent branch — which is the same
            # class destruction by a quieter route.
            if getattr(player, 'is_upcoming_rookie', False):
                continue
            if not hasattr(player, 'team') or player.team is None:
                # Player has no team — mark as free agent
                player.team = 'Free Agent'
                if player not in self.freeAgents:
                    self.freeAgents.append(player)
                    faCount += 1
                continue

            # player.team may be an integer (freshly loaded from DB) or a Team
            # object (already resolved in a previous assignPlayersToTeams call).
            if isinstance(player.team, int):
                team_id = player.team
            else:
                team_id = getattr(player.team, 'id', None)
            team = team_lookup.get(team_id)

            if not team:
                logger.warning(f"Player {player.name} has team_id {team_id} but team not found")
                continue

            # ⚠️ ALREADY PLACED: `teamManager._rebuildTeamRosters` fills the rosters first at
            # boot (via `generateTeams`) and this runs over them again. For a single-slot
            # position that is harmless, but a team with ONE receiver had him in `wr1`, so
            # this saw `wr1` taken and put him in `wr2` as well. Found on prod in the season-8
            # offseason: ten teams with the same WR in both slots, which also hides the hole
            # from the FA draft (it only fills empty slots).
            if any(slotPlayer is player for slotPlayer in team.rosterDict.values()):
                player.team = team
                continue

            # Determine which roster position to fill based on player's position
            position = player.position.value

            if position == 1:  # QB
                team.rosterDict['qb'] = player
                player.team = team  # Update player's team reference
                assigned_count += 1
            elif position == 2:  # RB
                team.rosterDict['rb'] = player
                player.team = team  # Update player's team reference
                assigned_count += 1
            elif position == 3:  # WR
                if team.rosterDict.get('wr1') is None:
                    team.rosterDict['wr1'] = player
                    player.team = team  # Update player's team reference
                    assigned_count += 1
                elif team.rosterDict.get('wr2') is None:
                    team.rosterDict['wr2'] = player
                    player.team = team  # Update player's team reference
                    assigned_count += 1
                else:
                    logger.warning(f"Team {team.name} already has 2 WRs, cannot assign {player.name}")
            elif position == 4:  # TE
                team.rosterDict['te'] = player
                player.team = team  # Update player's team reference
                assigned_count += 1
            elif position == 5:  # K
                team.rosterDict['k'] = player
                player.team = team  # Update player's team reference
                assigned_count += 1

        logger.info(f"Assigned {assigned_count} players to team rosters, {faCount} free agents identified")
    
    def loadNameLists(self, config: Dict[str, Any]) -> None:
        """Load player name lists from database, initializing from config if needed"""
        if DATABASE_AVAILABLE and USE_DATABASE and self.name_repo:
            # Try to load from database
            if self._loadNamesFromDatabase():
                return
            
            # Database is empty, initialize from config
            logger.info("Initializing unused names database from config")
            if 'players' in config:
                self.unusedNames = config['players'].copy()
                # Save to database for future use
                self.name_repo.add_names_batch(self.unusedNames)
                self.db_session.commit()
                logger.info(f"Initialized database with {len(self.unusedNames)} names from config")
            else:
                logger.error("No player names found in config!")
                self.unusedNames = []
        else:
            # Fallback to JSON file storage (legacy mode)
            self._loadNamesFromJSON(config)
    
    def _loadNamesFromDatabase(self) -> bool:
        """Load unused names from database"""
        try:
            from database.models import UnusedName
            
            # Get all unused names from database
            db_names = self.db_session.query(UnusedName).all()

            # Also load held (pending) retiree names with their release season.
            try:
                from database.models import PendingName
                self.pendingNames = [(p.name, p.available_season)
                                     for p in self.db_session.query(PendingName).all()]
                if self.pendingNames:
                    logger.info(f"Loaded {len(self.pendingNames)} held (pending) names from database")
            except Exception as e:
                logger.error(f"Failed to load pending names: {e}")

            if db_names:
                self.unusedNames = [name.name for name in db_names]
                logger.info(f"Loaded {len(self.unusedNames)} unused names from database")
                return True
            else:
                logger.debug("No unused names found in database")
                return False
                
        except Exception as e:
            logger.error(f"Failed to load names from database: {e}")
            return False
    
    def _loadNamesFromJSON(self, config: Dict[str, Any]) -> None:
        """Load player name lists from unusedNames.json or config (legacy JSON mode only)"""
        import os
        import json
        
        # First try to load from existing unusedNames.json
        if os.path.exists("data/unusedNames.json"):
            try:
                with open("data/unusedNames.json", "r") as jsonFile:
                    unusedNamesDict = json.load(jsonFile)
                    self.unusedNames = list(unusedNamesDict.values())
                    logger.info(f"Loaded {len(self.unusedNames)} unused names from data/unusedNames.json")
                    return
            except Exception as e:
                logger.warning(f"Failed to load unusedNames.json: {e}, falling back to config")
        
        # If unusedNames.json doesn't exist or is empty, load from config
        if not self.unusedNames and 'players' in config:
            self.unusedNames = config['players'].copy()
            logger.info(f"Loaded {len(self.unusedNames)} names from config")
            self.saveUnusedNames()  # Create initial unusedNames.json
        elif not self.unusedNames:
            logger.error("No player names found in config!")
            self.unusedNames = []
    
    def generatePlayersByPosition(self, totalPlayers: int) -> None:
        """Generate players distributed across positions"""
        import numpy as np
        from random import randint

        # Generate dual seeds (physical + mental) from normal distribution.
        # Parity distribution (docs/PARITY_PROSPECT_PLAN.md); founding players
        # are established, so they enter at their true skill (no entry discount).
        from constants import GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD
        meanPlayerSkill = GEN_TRUESKILL_MEAN
        stdDevPlayerSkill = GEN_TRUESKILL_STD
        physicalSeeds = np.random.normal(meanPlayerSkill, stdDevPlayerSkill, totalPlayers)
        physicalSeeds = np.clip(physicalSeeds, 60, 100).tolist()
        mentalSeeds = np.random.normal(meanPlayerSkill, stdDevPlayerSkill, totalPlayers)
        mentalSeeds = np.clip(mentalSeeds, 60, 100).tolist()

        # Position distribution (matches original pattern: y = x%6)
        playerId = 1
        for x in range(totalPlayers):
            y = x % 6
            position = None
            if y == 0:
                position = FloosPlayer.Position.QB
            elif y == 1:
                position = FloosPlayer.Position.RB
            elif y == 2 or y == 3:  # Two slots for WR
                position = FloosPlayer.Position.WR
            elif y == 4:
                position = FloosPlayer.Position.TE
            elif y == 5:
                position = FloosPlayer.Position.K

            if position and physicalSeeds:
                physSeed = int(physicalSeeds.pop(randint(0, len(physicalSeeds) - 1)))
                mentIdx = randint(0, len(mentalSeeds) - 1)
                mentSeed = int(mentalSeeds.pop(mentIdx))
                player = self.createPlayer(position, physSeed, mentSeed)
                if player:
                    player.id = playerId
                    playerId += 1
                    self.activePlayers.append(player)
                    self.addToPositionList(player)
    
    def isNameInUse(self, name: str) -> bool:
        """True if `name` is already attached to ANY player ever created
        (active, free agent, RETIRED, or Hall-of-Fame) or any Coach row
        (assigned or pool). Used by name-pool readers to skip polluted entries.

        A retired/inducted player's name must NEVER be reused as a bare name —
        generational reuse happens only via the suffix progression in
        seasonManager._recyclePlayerName (Jr./III/IV...), which yields a DISTINCT
        name. So the check spans every player row, not just the live roster.
        """
        # In-memory check — active roster, free agents, AND retirees (the
        # retired list isn't in activePlayers but its names are still taken;
        # this also catches an in-offseason retiree before its DB row is saved).
        for lst in (self.activePlayers, getattr(self, 'freeAgents', []) or [],
                    getattr(self, 'retiredPlayers', []) or []):
            for p in lst:
                if getattr(p, 'name', None) == name:
                    return True
        # Coach check: scan rostered coaches (in-memory on Team objects)
        # AND the unassigned pool (DB) so we catch both cases.
        teamMgr = None
        try:
            teamMgr = self.serviceContainer.getService('team_manager')
        except Exception:
            pass
        if teamMgr:
            for team in getattr(teamMgr, 'teams', []):
                coach = getattr(team, 'coach', None)
                if coach and getattr(coach, 'name', None) == name:
                    return True
        if DATABASE_AVAILABLE and USE_DATABASE and self.db_session is not None:
            try:
                from database.models import Coach as DBCoach, Player as DBPlayer
                if self.db_session.query(DBCoach).filter(DBCoach.name == name).first():
                    return True
                # ANY player row — covers retired & HOF players that aren't in
                # the in-memory active list. This is the guard against reusing a
                # former player's name on a freshly generated backfill/rookie.
                if self.db_session.query(DBPlayer).filter(DBPlayer.name == name).first():
                    return True
            except Exception:
                pass
        return False

    def popUniqueName(self) -> Optional[str]:
        """Pop a name from unusedNames, skipping any already attached to a
        live player or coach. Polluted names are dropped from the pool
        rather than put back — they're not actually 'unused', and leaving
        them in would just defer the same collision to a later draw.
        Returns None when the pool is empty.
        """
        from random import randint
        skipped: List[str] = []
        try:
            while self.unusedNames:
                idx = randint(0, len(self.unusedNames) - 1)
                candidate = self.unusedNames.pop(idx)
                if not self.isNameInUse(candidate):
                    return candidate
                skipped.append(candidate)
            return None
        finally:
            if skipped:
                logger.warning(
                    f"Name pool had {len(skipped)} polluted entr"
                    f"{'y' if len(skipped) == 1 else 'ies'} dropped during draw: "
                    f"{', '.join(repr(n) for n in skipped[:5])}"
                    f"{'...' if len(skipped) > 5 else ''}"
                )

    def createPlayer(self, position: FloosPlayer.Position, physicalSeed: int = None, mentalSeed: int = None) -> Optional[FloosPlayer.Player]:
        """Create a single player of specified position"""
        from random import randint
        import numpy as np
        from constants import GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD

        name = self.popUniqueName()
        if name is None:
            logger.warning("No usable unused names available")
            return None
        
        # Generate default seeds if not provided. Uses the same Gaussian
        # distribution as the league-balanced rookie class so one-off
        # player creations match the compressed talent curve.
        if physicalSeed is None:
            physicalSeed = int(np.clip(np.random.normal(GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD), 60, 100))
        if mentalSeed is None:
            mentalSeed = int(np.clip(np.random.normal(GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD), 60, 100))
        
        # Create player based on position with dual seeds
        player = None
        if position == FloosPlayer.Position.QB:
            player = FloosPlayer.PlayerQB(physicalSeed, mentalSeed)
        elif position == FloosPlayer.Position.RB:
            player = FloosPlayer.PlayerRB(physicalSeed, mentalSeed)
        elif position == FloosPlayer.Position.WR:
            player = FloosPlayer.PlayerWR(physicalSeed, mentalSeed)
        elif position == FloosPlayer.Position.TE:
            player = FloosPlayer.PlayerTE(physicalSeed, mentalSeed)
        elif position == FloosPlayer.Position.K:
            player = FloosPlayer.PlayerK(physicalSeed, mentalSeed)
        
        # Assign the name to the player
        if player:
            player.name = name
            # Assign personality immediately so newly-generated rookies/replacements
            # never enter the pool with NULL personality.
            try:
                personalityManager = self.serviceContainer.getService('personality_manager')
                if personalityManager:
                    personalityManager.assignPersonality(player)
            except Exception as e:
                logger.warning(f"Failed to assign personality to new {position.name}: {e}")

            # Quality-weighted career length: a random base + a bonus that scales
            # with the player's talent seed, so better players (the ones who keep
            # a roster spot) last longer. Overrides the flat random longevity set
            # in PlayerAttributes.__init__. See the LONGEVITY_* constants; the
            # longevity migration script mirrors this formula.
            attrs = getattr(player, 'attributes', None)
            if attrs is not None:
                from constants import (LONGEVITY_BASE_MIN, LONGEVITY_BASE_MAX,
                                       LONGEVITY_QUALITY_PIVOT, LONGEVITY_QUALITY_DIVISOR,
                                       LONGEVITY_QUALITY_MAX_BONUS, LONGEVITY_CEILING)
                quality = (physicalSeed + mentalSeed) / 2.0
                bonus = min(LONGEVITY_QUALITY_MAX_BONUS,
                            max(0.0, (quality - LONGEVITY_QUALITY_PIVOT) / LONGEVITY_QUALITY_DIVISOR))
                attrs.longevity = int(min(LONGEVITY_CEILING,
                    randint(LONGEVITY_BASE_MIN, LONGEVITY_BASE_MAX) + bonus))

        return player

    def addToPositionList(self, player: FloosPlayer.Player) -> None:
        """Add player to appropriate position list"""
        if player.position == FloosPlayer.Position.QB:
            self.activeQbs.append(player)
        elif player.position == FloosPlayer.Position.RB:
            self.activeRbs.append(player)
        elif player.position == FloosPlayer.Position.WR:
            self.activeWrs.append(player)
        elif player.position == FloosPlayer.Position.TE:
            self.activeTes.append(player)
        elif player.position == FloosPlayer.Position.K:
            self.activeKs.append(player)
    
    def removeFromPositionList(self, player: FloosPlayer.Player) -> None:
        """Remove player from position list"""
        if player.position == FloosPlayer.Position.QB:
            self.safeRemove(self.activeQbs, player)
        elif player.position == FloosPlayer.Position.RB:
            self.safeRemove(self.activeRbs, player)
        elif player.position == FloosPlayer.Position.WR:
            self.safeRemove(self.activeWrs, player)
        elif player.position == FloosPlayer.Position.TE:
            self.safeRemove(self.activeTes, player)
        elif player.position == FloosPlayer.Position.K:
            self.safeRemove(self.activeKs, player)
    
    def safeRemove(self, playerList: List[FloosPlayer.Player], player: FloosPlayer.Player) -> None:
        """Safely remove player from list"""
        if player in playerList:
            playerList.remove(player)
    
    def hasReachedResignLimit(self, player) -> bool:
        """True if this team can no longer re-sign the player (re-sign-once limit
        reached). Single source of truth for re-sign eligibility, shared by the
        offseason retention pass, the eligible-targets API, and vote validation.
        An expiring player who hits the limit is forced to walk to free agency."""
        from constants import RESIGN_ONCE_ENABLED, RESIGN_ONCE_LIMIT
        if not RESIGN_ONCE_ENABLED:
            return False
        return (getattr(player, 'teamResignCount', 0) or 0) >= RESIGN_ONCE_LIMIT

    def expectedPlayerTerm(self, player) -> float:
        """The MEAN term `_getPlayerTerm` would hand this player, without rolling.

        ⚠️ A VALUATION CANNOT CALL `_getPlayerTerm` — it rolls a `randint`, so pricing the
        same player twice would give two answers and a club could talk itself into or out
        of a trade on a dice throw. This is the expectation of that same distribution, and
        it lives next to it so the two cannot drift apart.

        Used to price a walk-year player the club INTENDS TO RE-SIGN. He is not a rental:
        the club holds the right to keep him, so what a buyer is really acquiring is the
        contract that would follow, not the few weeks left on this one.
        """
        tier = player.playerTier
        seasonsPlayed = getattr(player, 'seasonsPlayed', 0) or 0
        if seasonsPlayed == 0:
            if tier in (FloosPlayer.PlayerTier.TierS, FloosPlayer.PlayerTier.TierA):
                return 3.0
            return 1.0 if tier == FloosPlayer.PlayerTier.TierD else 2.0
        if tier == FloosPlayer.PlayerTier.TierS:
            base, floor = 5.0, 3           # randint(4, 6)
        elif tier == FloosPlayer.PlayerTier.TierA:
            base, floor = 3.5, 2           # randint(3, 4)
        elif tier == FloosPlayer.PlayerTier.TierD:
            base, floor = 1.0, 1
        else:
            base, floor = 2.0, 1           # randint(1, 3)
        longevity = getattr(getattr(player, 'attributes', None), 'longevity', 6) or 6
        remaining = max(1, longevity - seasonsPlayed + 1)
        return float(max(floor, min(base, remaining)))

    def promotionTerm(self, player) -> int:
        """Contract term for a prospect being PROMOTED onto a roster.

        ⚠️ AT LEAST THE SEASONS HE HAD LEFT IN THE PIPELINE. The first-contract branch of
        `_getPlayerTerm` keys on today's tier, so a 2-star prospect promoted early signed
        for ONE season — and the club could then decline to re-sign him and watch the
        development it had waited for happen somewhere else (owner report: a 2-star
        promoted on a 1-year deal). Left in the pipeline he was the club's for the rest of
        his window; promoting him must not hand that control back early. So the deal runs
        at least `PROSPECT_DEVELOPMENT_WINDOW - prospect_seasons`, the same seasons-left
        figure his team page shows.

        Read while he is still a prospect: `prospect_seasons` is kept through promotion as
        his pipeline seasons served, so read after promotion it still gives the same figure.
        """
        from constants import PROSPECT_DEVELOPMENT_WINDOW
        base = self._getPlayerTerm(player)
        left = int(PROSPECT_DEVELOPMENT_WINDOW) - int(getattr(player, 'prospect_seasons', 0) or 0)
        return max(1, int(base), left)

    @staticmethod
    def tierForRating(rating):
        """The star tier a rating reads as (the thresholds `sortPlayersByPosition` uses)."""
        r = float(rating or 0)
        if r >= 92:
            return FloosPlayer.PlayerTier.TierS
        if r >= 84:
            return FloosPlayer.PlayerTier.TierA
        if r >= 76:
            return FloosPlayer.PlayerTier.TierB
        if r >= 68:
            return FloosPlayer.PlayerTier.TierC
        return FloosPlayer.PlayerTier.TierD

    def _getPlayerTerm(self, player, rng=None, tierRating=None) -> int:
        """Decide contract term for a signing / promotion / re-sign.

        Rookies (seasonsPlayed == 0) get a standard prove-it contract keyed to
        tier. Otherwise the term is a tier-random range, capped by how much
        useful career the player likely has left — we never offer a deal that
        runs well past their expected retirement (longevity - seasonsPlayed).

        `tierRating`: read the tier off this rating instead of his own (a re-sign sizes
        the deal on the GM's read of him, rating plus results credit; `payroll.contractTerm`).
        """
        from random import randint
        if rng is not None:
            randint = rng.randint   # a seeded roll (`payroll.contractTerm`)
        tier = player.playerTier if tierRating is None else self.tierForRating(tierRating)
        seasonsPlayed = getattr(player, 'seasonsPlayed', 0) or 0

        # First contract: fixed rookie deal so diamond prospects/rookies don't
        # get six-year commitments before playing a snap.
        if seasonsPlayed == 0:
            if tier in (FloosPlayer.PlayerTier.TierS, FloosPlayer.PlayerTier.TierA):
                return 3
            if tier == FloosPlayer.PlayerTier.TierD:
                return 1
            return 2  # B / C

        # Veteran: roll by tier, then clamp to expected career runway.
        # ⚠️ STAR DEALS ARE LONG AGAIN (S 4-6 / A 3-4), restored 2026-09-15.
        # They were cut to 2-3 to feed a retention ratchet — first the salary cap
        # (built, then SCRATCHED, code removed in c8e1ec7), then the re-sign-once
        # limit the comment here blamed. `RESIGN_ONCE_ENABLED` has been False since
        # 2026-08-13, because at a limit of 1 a career-long one-club player was
        # impossible. So BOTH mechanisms these short deals existed to feed are gone,
        # and the deals were never revisited: measured on prod, NO player in the
        # league held a contract longer than 3 seasons, and a 96-rated star sat on a
        # 2-year deal. Same class as ROOKIE_DRAFT_ENABLED — a rule outliving the
        # system it served. See docs/TRADING_PLAN.md §8.
        # ⚠️ The first-contract branch above is deliberately NOT restored: a rookie
        # deal is a prove-it deal whatever the tier, which is why it was 3 before
        # this rule ever existed.
        if tier == FloosPlayer.PlayerTier.TierS:
            base = randint(4, 6)
        elif tier == FloosPlayer.PlayerTier.TierA:
            base = randint(3, 4)
        elif tier == FloosPlayer.PlayerTier.TierD:
            base = 1
        else:
            base = randint(1, 3)

        # Longevity is how many pro seasons the player is expected to last.
        # Remaining career = longevity - seasonsPlayed; add 1 so a contract
        # that slightly outruns retirement is still OK (players sometimes
        # stick around a year longer than projected).
        longevity = getattr(getattr(player, 'attributes', None), 'longevity', 6) or 6
        remaining = max(1, longevity - seasonsPlayed + 1)

        # Tier-based contract floor — top players get longer deals at the
        # end of their career than the bare runway clamp would suggest.
        # An aged TierS still commands at least a 3-year offer (teams take
        # the dead-cap risk for hall-of-fame trajectory players); TierA
        # holds at 2 years; lower tiers fall to the runway floor of 1.
        if tier == FloosPlayer.PlayerTier.TierS:
            floor = 3
        elif tier == FloosPlayer.PlayerTier.TierA:
            floor = 2
        else:
            floor = 1
        return max(floor, min(base, remaining))
    
    def conductInitialDraft(self) -> None:
        """Conduct the initial draft (replaces playerDraft function)"""
        from random import randint, choice
        import floosball_methods as FloosMethods
        
        logger.info("Starting initial player draft")
        
        # Get teams from service container
        # Get teams from team manager service
        teamManager = self.serviceContainer.getService('team_manager')
        teams = teamManager.teams if teamManager else []
        
        if not teams:
            logger.error("No teams available for draft!")
            return
        
        if not self.activePlayers:
            logger.error("No players available for draft!")
            return
        
        # Create position-specific draft lists (matches original)
        draftQbList = [p for p in self.activePlayers if p.position.value == 1]
        draftRbList = [p for p in self.activePlayers if p.position.value == 2] 
        draftWrList = [p for p in self.activePlayers if p.position.value == 3]
        draftTeList = [p for p in self.activePlayers if p.position.value == 4]
        draftKList = [p for p in self.activePlayers if p.position.value == 5]
        
        # Sort by skillRating (matches original)
        draftQbList.sort(key=lambda p: p.attributes.skillRating, reverse=True)
        draftRbList.sort(key=lambda p: p.attributes.skillRating, reverse=True)
        draftWrList.sort(key=lambda p: p.attributes.skillRating, reverse=True)
        draftTeList.sort(key=lambda p: p.attributes.skillRating, reverse=True)
        draftKList.sort(key=lambda p: p.attributes.skillRating, reverse=True)
        
        playerDraftList = self.activePlayers.copy()
        playerDraftList.sort(key=lambda p: p.attributes.skillRating, reverse=True)
        
        # Create random draft order (matches original)
        draftOrderList = []
        draftQueueList = teams.copy()
        
        for x in range(len(teams)):
            rand = randint(0, len(draftQueueList) - 1)
            draftOrderList.insert(x, draftQueueList[rand])
            draftQueueList.pop(rand)
        
        # Conduct 6 rounds of draft (matches original)
        rounds = 6
        
        for x in range(1, rounds + 1):
            for team in draftOrderList:
                openPosList = []
                selectedPlayer = None
                bestAvailablePlayer = playerDraftList[0] if playerDraftList else None
                
                if x == 1 and bestAvailablePlayer:  # First round - best available
                    if bestAvailablePlayer.position.value == 1:
                        selectedPlayer = draftQbList.pop(0)
                        team.rosterDict['qb'] = selectedPlayer
                        playerDraftList.remove(selectedPlayer)
                    elif bestAvailablePlayer.position.value == 2:
                        selectedPlayer = draftRbList.pop(0)
                        team.rosterDict['rb'] = selectedPlayer
                        playerDraftList.remove(selectedPlayer)
                    elif bestAvailablePlayer.position.value == 3:
                        selectedPlayer = draftWrList.pop(0)
                        if team.rosterDict['wr1'] is None:
                            team.rosterDict['wr1'] = selectedPlayer
                        elif team.rosterDict['wr2'] is None:
                            team.rosterDict['wr2'] = selectedPlayer
                        playerDraftList.remove(selectedPlayer)
                    elif bestAvailablePlayer.position.value == 4:
                        selectedPlayer = draftTeList.pop(0)
                        team.rosterDict['te'] = selectedPlayer
                        playerDraftList.remove(selectedPlayer)
                    elif bestAvailablePlayer.position.value == 5:
                        selectedPlayer = draftKList.pop(0)
                        team.rosterDict['k'] = selectedPlayer
                        playerDraftList.remove(selectedPlayer)
                else:  # Later rounds - fill needs
                    if team.rosterDict['qb'] is None:
                        openPosList.append(FloosPlayer.Position.QB.value)
                    if team.rosterDict['rb'] is None:
                        openPosList.append(FloosPlayer.Position.RB.value)
                    if team.rosterDict['wr1'] is None or team.rosterDict['wr2'] is None:
                        openPosList.append(FloosPlayer.Position.WR.value)
                    if team.rosterDict['te'] is None:
                        openPosList.append(FloosPlayer.Position.TE.value)
                    if team.rosterDict['k'] is None:
                        openPosList.append(FloosPlayer.Position.K.value)
                    
                    if openPosList:
                        z = choice(openPosList)
                        
                        if z == FloosPlayer.Position.QB.value and draftQbList:
                            i = min(team.gmScore, len(draftQbList) - 1)
                            selectedPlayer = draftQbList.pop(randint(0, i))
                            team.rosterDict['qb'] = selectedPlayer
                            playerDraftList.remove(selectedPlayer)
                        elif z == FloosPlayer.Position.RB.value and draftRbList:
                            i = min(team.gmScore, len(draftRbList) - 1)
                            selectedPlayer = draftRbList.pop(randint(0, i))
                            team.rosterDict['rb'] = selectedPlayer
                            playerDraftList.remove(selectedPlayer)
                        elif z == FloosPlayer.Position.WR.value and draftWrList:
                            i = min(team.gmScore, len(draftWrList) - 1)
                            selectedPlayer = draftWrList.pop(randint(0, i))
                            if team.rosterDict['wr1'] is None:
                                team.rosterDict['wr1'] = selectedPlayer
                            elif team.rosterDict['wr2'] is None:
                                team.rosterDict['wr2'] = selectedPlayer
                            playerDraftList.remove(selectedPlayer)
                        elif z == FloosPlayer.Position.TE.value and draftTeList:
                            i = min(team.gmScore, len(draftTeList) - 1)
                            selectedPlayer = draftTeList.pop(randint(0, i))
                            team.rosterDict['te'] = selectedPlayer
                            playerDraftList.remove(selectedPlayer)
                        elif z == FloosPlayer.Position.K.value and draftKList:
                            i = min(team.gmScore, len(draftKList) - 1)
                            selectedPlayer = draftKList.pop(randint(0, i))
                            team.rosterDict['k'] = selectedPlayer
                            playerDraftList.remove(selectedPlayer)
                
                if selectedPlayer:
                    selectedPlayer.team = team
                    # Set player term based on tier (avoiding circular import)
                    selectedPlayer.term = self._getPlayerTerm(selectedPlayer)
                    selectedPlayer.termRemaining = selectedPlayer.term
                    
                    # Ensure seasonStatsDict exists and has team info
                    if not hasattr(selectedPlayer, 'seasonStatsDict') or selectedPlayer.seasonStatsDict is None:
                        selectedPlayer.seasonStatsDict = {}
                    selectedPlayer.seasonStatsDict['team'] = selectedPlayer.team.name
                    
                    # Ensure seasonStatsArchive exists
                    if not hasattr(selectedPlayer, 'seasonStatsArchive'):
                        selectedPlayer.seasonStatsArchive = []
                    
                    # Assign player number
                    team.assignPlayerNumber(selectedPlayer)
            
            # Reverse draft order for next round (snake draft)
            draftOrderList.reverse()
        
        # Move remaining players to free agency
        undrafted_count = 0
        for playerList in [draftQbList, draftRbList, draftWrList, draftTeList, draftKList]:
            for player in playerList:
                # Check if player is actually on a roster before marking as free agent
                is_on_roster = False
                for team in teams:
                    if player in team.rosterDict.values():
                        is_on_roster = True
                        logger.error(f"ERROR: {player.name} is in {team.name}'s roster but still in draft list!")
                        break
                
                if not is_on_roster:
                    player.team = 'Free Agent'
                    self.freeAgents.append(player)
                    undrafted_count += 1
                else:
                    # Player is on a roster, ensure they have correct team reference
                    for team in teams:
                        if player in team.rosterDict.values():
                            player.team = team
                            break
        
        logger.info(f"Draft complete: {undrafted_count} undrafted players moved to free agency")
        
        # Rebuild position lists
        self.rebuildPositionLists()
        
        logger.info(f"Draft complete. {len(self.activePlayers)} players drafted, "
                   f"{len(self.freeAgents)} free agents")
    
    def draftPlayerToTeam(self, player: FloosPlayer.Player, team: FloosTeam.Team) -> None:
        """Draft a player to a specific team"""
        player.team = team
        player.serviceTime = FloosPlayer.PlayerServiceTime.Rookie
        
        # Add to team roster (assuming team has a roster management method)
        if hasattr(team, 'addPlayer'):
            team.addPlayer(player)
        
        # Add to active players
        self.activePlayers.append(player)
    
    def retirePlayer(self, player: FloosPlayer.Player) -> None:
        """Move player to retirement"""
        logger.info(f"Retiring player: {player.name}")
        
        # Remove from active lists
        self.safeRemove(self.activePlayers, player)
        self.safeRemove(self.freeAgents, player)
        self.removeFromPositionList(player)
        
        # Update player status
        player.serviceTime = FloosPlayer.PlayerServiceTime.Retired
        player.team = 'Retired'
        
        # Add to retirement lists
        self.retiredPlayers.append(player)
        self.newlyRetiredPlayers.append(player)

    def computeRetirementOdds(self, player):
        """Single source of truth for whether a rostered player is eligible to
        retire THIS offseason and at what probability. Used by both the actual
        roll (seasonManager._evaluateRetirementCandidates) and the displayed
        risk tier (computeRetirementRisk), so the two never drift.

        Bands key off `yearsPast = seasonsPlayed - longevity` (longevity is the
        intended retirement clock; absolute seasonsPlayed can't grow past league
        age). Phased contract gate: a player only enters retirement territory on
        their walk season (termRemaining == 1), but once they're
        RETIREMENT_MIDCONTRACT_YEARS_PAST seasons past longevity they retire even
        mid-contract.

        Returns (chancePct: int, eligible: bool, yearsPast: int). When not
        eligible this offseason, chancePct is 0.
        """
        from constants import (
            RETIREMENT_YEARS_PAST_HIGH, RETIREMENT_YEARS_PAST_MID,
            RETIREMENT_YEARS_PAST_EARLY, RETIREMENT_CHANCE_HIGH,
            RETIREMENT_CHANCE_MID, RETIREMENT_CHANCE_EARLY,
            RETIREMENT_MIDCONTRACT_YEARS_PAST,
        )
        seasons = getattr(player, 'seasonsPlayed', 0) or 0
        attrs = getattr(player, 'attributes', None)
        longevity = getattr(attrs, 'longevity', 99) if attrs else 99
        termRemaining = getattr(player, 'termRemaining', 1) or 0
        yearsPast = seasons - longevity

        # Not yet at end of longevity → not a candidate.
        if yearsPast < RETIREMENT_YEARS_PAST_EARLY:
            return 0, False, yearsPast

        # Phased contract gate: walk-season only until deep past longevity.
        isWalkSeason = (termRemaining == 1)
        midContractOk = yearsPast >= RETIREMENT_MIDCONTRACT_YEARS_PAST
        if not isWalkSeason and not midContractOk:
            return 0, False, yearsPast

        if yearsPast >= RETIREMENT_YEARS_PAST_HIGH:
            return RETIREMENT_CHANCE_HIGH, True, yearsPast
        if yearsPast >= RETIREMENT_YEARS_PAST_MID:
            return RETIREMENT_CHANCE_MID, True, yearsPast
        return RETIREMENT_CHANCE_EARLY, True, yearsPast

    def computeRetirementRisk(self, player) -> str:
        """Classify a player's end-of-season retirement risk (display tier).

        Two distinct ideas are surfaced here. The lowest tier ('possible') is an
        intrinsic AGE signal — the player is past their personal longevity clock
        — and is NOT contract-gated, so it survives a re-sign (re-signing a vet
        doesn't make them younger). The louder tiers ('likely' / 'very_likely' /
        'retiring') are RETIREMENT-IMMINENCE signals: they only fire when the
        player is actually eligible to retire this offseason (walk season, or
        deep past longevity — see computeRetirementOdds), so re-signing a
        walk-year vet correctly steps them back down to the plain AGE signal.

        Returns:
          - 'retiring'    — decision is locked, player WILL retire this offseason
          - 'very_likely' — 3+ past longevity & retirement-eligible (90%)
          - 'likely'      — 1-2 past & retirement-eligible (65%)
          - 'possible'    — past longevity (aging); not retirement-eligible yet,
                            OR eligible but only just reached longevity
          - 'safe'        — still before their longevity clock
        """
        from constants import (
            RETIREMENT_YEARS_PAST_HIGH, RETIREMENT_YEARS_PAST_MID,
            RETIREMENT_YEARS_PAST_EARLY,
        )
        # Locked-in retirement (set during _evaluateRetirementCandidates when
        # the GM window opens) overrides any predictive tier.
        if getattr(player, 'willRetire', False):
            return 'retiring'

        _chance, eligible, yearsPast = self.computeRetirementOdds(player)
        # Still in their prime — before the longevity clock — no age signal.
        if yearsPast < RETIREMENT_YEARS_PAST_EARLY:
            return 'safe'
        # Past longevity but locked into a contract this offseason (mid-deal /
        # just re-signed): intrinsically aging, but not up for retirement yet.
        if not eligible:
            return 'possible'
        # Retirement-eligible this offseason → escalate by how far past longevity.
        if yearsPast >= RETIREMENT_YEARS_PAST_HIGH:
            return 'very_likely'
        if yearsPast >= RETIREMENT_YEARS_PAST_MID:
            return 'likely'
        return 'possible'

    def computeCareerStage(self, player) -> str:
        """Where a player sits on their career arc — the FA-ballot / draft view.

        Anchored to the SAME model that drives a player's actual rating arc
        (player_development.peakSeason: a jittered ~0.55-0.65 x longevity), so
        the displayed stage tracks reality rather than a parallel guess:

          - 'developing'      — still climbing toward their peak (upside ahead)
          - 'prime'           — at/around their peak season (DEV_PRIME_WINDOW
                                either side); should hold or improve
          - 'aging'           — past their prime plateau and declining (covers
                                from just-past-peak through the early seasons
                                past longevity, where retire odds are modest)
          - 'near_retirement' — deep past longevity (RETIREMENT_YEARS_PAST_HIGH+,
                                the ~90% retire-odds zone); runway nearly gone
          - 'retiring'        — decision locked, will retire this offseason

        The near_retirement boundary reuses RETIREMENT_YEARS_PAST_HIGH so it
        lines up with computeRetirementOdds' loudest tier; this isn't contract-
        gated because a signed FA gets a fresh term, so what matters is age, not
        this-offseason eligibility.
        """
        from constants import RETIREMENT_YEARS_PAST_HIGH, DEV_PRIME_WINDOW
        from player_development import PlayerDevelopment

        if getattr(player, 'willRetire', False):
            return 'retiring'
        seasons = getattr(player, 'seasonsPlayed', 0) or 0
        attrs = getattr(player, 'attributes', None)
        longevity = getattr(attrs, 'longevity', 99) if attrs else 99

        # Deep past the longevity clock → runway nearly gone, regardless of peak.
        if seasons - longevity >= RETIREMENT_YEARS_PAST_HIGH:
            return 'near_retirement'

        # 'developing' means upside ahead — but a player who has already reached
        # their skill ceiling (current == potential on every attribute, e.g. a
        # frozen legacy player) has no room to grow, so age alone shouldn't call
        # them developing. Require actual potential headroom; otherwise they've
        # arrived and read as 'prime' (at their level).
        hasUpside = False
        if attrs is not None:
            from floosball_player import _TRUESKILL_ATTR_TRIPLES
            for base, _trueName, potName in _TRUESKILL_ATTR_TRIPLES:
                cur = getattr(attrs, base, 0) or 0
                pot = getattr(attrs, potName, 0) or 0
                if cur and pot > cur:
                    hasUpside = True
                    break

        peak = PlayerDevelopment.peakSeason(player)
        # The arc is measured on the development clock (pro + pipeline seasons), the same
        # one `careerContext` develops him on; the retirement bound above stays on pro seasons.
        arcSeasons = PlayerDevelopment.careerSeasons(player)
        if arcSeasons < peak - DEV_PRIME_WINDOW and hasUpside:
            return 'developing'
        if arcSeasons <= peak + DEV_PRIME_WINDOW:
            return 'prime'
        return 'aging'

    def promoteToHallOfFame(self, player: FloosPlayer.Player) -> None:
        """Promote retired player to Hall of Fame. HoFers stay on the
        retiredPlayers list too — load-from-DB routes them into both lists
        so this in-game path must mirror that to stay consistent."""
        if player not in self.retiredPlayers:
            logger.warning(f"Cannot promote {player.name} - not in retired players")
            return
        if player in self.hallOfFame:
            return

        logger.info(f"Promoting {player.name} to Hall of Fame")
        self.hallOfFame.append(player)
        player.is_hof = True
    
    def sortPlayersByPosition(self) -> None:
        """Sort players and assign tiers (replaces sortPlayers function)"""
        logger.debug("Sorting players and assigning tiers")
        
        # Tier thresholds aligned 1:1 with the UI star bands in
        # frontend Components/Stars.tsx::calcStars so a "4-star player" in the
        # UI is always TierA for contract / scouting / classification purposes.
        # The old thresholds (S≥93, A≥87, B≥77, C≥69) created a gap where
        # rating 84-86 showed as 4 stars but contracted as TierB — leading to
        # 1-year deals for visually high-rated players.
        # Star bands: 1★ 60-67 / 2★ 68-75 / 3★ 76-83 / 4★ 84-91 / 5★ 92-100
        tierS = 92  # 5★
        tierA = 84  # 4★
        tierB = 76  # 3★
        tierC = 68  # 2★
        # Below 68 → TierD (1★)
        
        for player in self.activePlayers:
            if player.playerRating >= tierS:
                player.playerTier = FloosPlayer.PlayerTier.TierS
            elif player.playerRating >= tierA:
                player.playerTier = FloosPlayer.PlayerTier.TierA
            elif player.playerRating >= tierB:
                player.playerTier = FloosPlayer.PlayerTier.TierB
            elif player.playerRating >= tierC:
                player.playerTier = FloosPlayer.PlayerTier.TierC
            else:
                player.playerTier = FloosPlayer.PlayerTier.TierD
            
            # Set cap hit for free agents (matches original logic)
            if player.team is None or player.team == 'Free Agent':
                player.capHit = player.playerTier.value
        
        # Also sort position lists by rating  
        self.activeQbs.sort(key=lambda p: p.playerRating, reverse=True)
        self.activeRbs.sort(key=lambda p: p.playerRating, reverse=True)
        self.activeWrs.sort(key=lambda p: p.playerRating, reverse=True)
        self.activeTes.sort(key=lambda p: p.playerRating, reverse=True)
        self.activeKs.sort(key=lambda p: p.playerRating, reverse=True)
    
    def rebuildPositionLists(self) -> None:
        """Rebuild position lists from active players"""
        # Clear existing lists
        self.activeQbs.clear()
        self.activeRbs.clear()
        self.activeWrs.clear()
        self.activeTes.clear()
        self.activeKs.clear()
        
        # Rebuild from active players
        for player in self.activePlayers:
            self.addToPositionList(player)
    
    def getPlayersByPosition(self, position: FloosPlayer.Position) -> List[FloosPlayer.Player]:
        """Get all active players by position"""
        if position == FloosPlayer.Position.QB:
            return self.activeQbs
        elif position == FloosPlayer.Position.RB:
            return self.activeRbs
        elif position == FloosPlayer.Position.WR:
            return self.activeWrs
        elif position == FloosPlayer.Position.TE:
            return self.activeTes
        elif position == FloosPlayer.Position.K:
            return self.activeKs
        return []
    
    def getFreeAgentsByPosition(self, position: FloosPlayer.Position) -> List[FloosPlayer.Player]:
        """Get available free agents by position"""
        return [p for p in self.freeAgents if p.position == position]
    
    def getPlayerById(self, playerId: int) -> Optional[FloosPlayer.Player]:
        """Find a player by ID via an O(1) id→player index.

        Previously this linear-scanned four lists on every call; the fantasy
        snapshot calls it per-user × per-roster-player, which made building the
        leaderboard O(users × roster × allPlayers). The index is rebuilt only
        when the total player population changes (stable within a snapshot, and
        only shifts on draft/retirement/FA churn between weeks)."""
        return self._ensurePlayerIndex().get(playerId)

    def _ensurePlayerIndex(self) -> Dict[int, "FloosPlayer.Player"]:
        """Return the id→player map, rebuilding it if the population changed.

        Last-list-wins ordering matches the old linear-scan precedence
        (active → retired → HoF → free agents)."""
        total = (len(self.activePlayers) + len(self.retiredPlayers)
                 + len(self.hallOfFame) + len(self.freeAgents))
        if getattr(self, '_playerByIdCount', None) != total or not hasattr(self, '_playerById'):
            idx: Dict[int, "FloosPlayer.Player"] = {}
            for player in self.freeAgents:
                idx[player.id] = player
            for player in self.hallOfFame:
                idx[player.id] = player
            for player in self.retiredPlayers:
                idx[player.id] = player
            for player in self.activePlayers:  # active wins on id collision
                idx[player.id] = player
            self._playerById = idx
            self._playerByIdCount = total
        return self._playerById
    
    def getStatistics(self) -> Dict[str, int]:
        """Get player statistics for monitoring"""
        return {
            'activePlayers': len(self.activePlayers),
            'freeAgents': len(self.freeAgents),
            'retiredPlayers': len(self.retiredPlayers),
            'hallOfFame': len(self.hallOfFame),
            'activeQbs': len(self.activeQbs),
            'activeRbs': len(self.activeRbs),
            'activeWrs': len(self.activeWrs),
            'activeTes': len(self.activeTes),
            'activeKs': len(self.activeKs)
        }
    
    def loadCurrentSeasonStats(self, seasonNumber: int, currentWeek: int = 28) -> None:
        """Restore player.seasonStatsDict from PlayerSeasonStats DB rows for an in-progress season.

        Called on mid-season resume so the simulation picks up with correct per-player
        stats (fantasy points, yards, TDs) accumulated in weeks already completed.
        """
        if not (DATABASE_AVAILABLE and USE_DATABASE and self.db_session):
            return
        try:
            from database.models import PlayerSeasonStats
            rows = self.db_session.query(PlayerSeasonStats).filter_by(
                season=seasonNumber
            ).all()
            statsByPlayerId = {row.player_id: row for row in rows}
            restored = 0
            for player in self.activePlayers:
                row = statsByPlayerId.get(player.id)
                if row is None:
                    continue
                player.seasonStatsDict = {
                    'gamesPlayed': row.games_played or 0,
                    'fantasyPoints': row.fantasy_points or 0,
                    'passing': row.passing_stats or {},
                    'rushing': row.rushing_stats or {},
                    'receiving': row.receiving_stats or {},
                    'kicking': row.kicking_stats or {},
                    'defense': row.defense_stats or {},
                    'returning': row.returning_stats or {},
                }
                # Backfill stat keys this stored blob predates (see the career
                # restore above) so newly-added advanced metrics accumulate.
                from floosball_player import mergeStatDefaults
                mergeStatDefaults(player.seasonStatsDict)
                # Restore the direct gamesPlayed attribute used by MVP/All-Pro eligibility
                player.gamesPlayed = row.games_played or 0
                # Restore the season WPA value totals (plain attributes, not in the
                # stats dict) so mid-season resume continues accumulating from the
                # persisted total instead of restarting at 0.
                player.seasonWpa = float(getattr(row, 'wpa', 0.0) or 0.0)
                player.seasonDefWpa = float(getattr(row, 'def_wpa', 0.0) or 0.0)
                player.seasonWpaSnaps = int(getattr(row, 'wpa_snaps', 0) or 0)
                player.seasonDefWpaSnaps = int(getattr(row, 'def_snaps', 0) or 0)
                # Keep StatTracker pointing at the restored dict so stats accumulated
                # during subsequent games go to the right place.
                player.stat_tracker.season_stats_dict = player.seasonStatsDict
                restored += 1
            logger.info(f"Restored season {seasonNumber} stats for {restored} players")
            # Recompute seasonPerformanceRating from restored stats so MVP/All-Pro
            # selection works correctly on resume.
            if restored > 0:
                self.calculatePerformanceRatings(currentWeek=currentWeek)
        except Exception as e:
            logger.error(f"Failed to restore player season stats: {e}")

    def restorePreviousTeams(self, seasonNumber: int) -> None:
        """Re-stamp `previousTeam` on this offseason's departures after a restart.

        ⚠️ `previousTeam` IS NOT PERSISTED, and it is what `_leftThisTeamThisOffseason`
        reads to stop a team signing a player it just cut or let walk straight back in the
        FA draft. Every offseason restart therefore lifted the block for everyone who had
        left (prod season 8: several deploys between the front-office step and the draft).
        The recap log has each departure, so it is read back from there. Only free agents
        with `freeAgentYears == 0` qualify, the same condition the block checks.
        """
        if not (DATABASE_AVAILABLE and USE_DATABASE and self.db_session):
            return
        try:
            from database.models import SeasonRecapEvent
            rows = (self.db_session.query(SeasonRecapEvent)
                    .filter(SeasonRecapEvent.season == seasonNumber,
                            SeasonRecapEvent.event_type.in_(('walked', 'cut')))
                    .order_by(SeasonRecapEvent.id).all())
            leftFrom = {r.player_id: r.team_name for r in rows if r.player_id and r.team_name}
            restored = 0
            for player in self.freeAgents:
                team = leftFrom.get(getattr(player, 'id', None))
                if team and (getattr(player, 'freeAgentYears', 1) or 0) == 0 \
                        and not getattr(player, 'previousTeam', None):
                    player.previousTeam = team
                    restored += 1
            logger.info(f"Restored previous team for {restored} free agents who left this offseason")
        except Exception as e:
            logger.error(f"Failed to restore previous teams: {e}")

    def restoreArchivedSeasonStats(self, seasonNumber: int) -> None:
        """Rebuild this season's `seasonStatsArchive` entry from `PlayerSeasonStats` after an
        offseason restart. Add-only: a player already holding an entry for the season is
        left alone, and `seasonStatsDict` (blank since the season-end reset) is untouched.

        ⚠️ The season-end step archives each player's season and resets the live dict, and
        that archive lived in memory only. A restart in the offseason emptied it, so every
        surface reading a finished season through `api.main._seasonStatsFor` (the stats
        leaders, the player list) fell back to the blank dict and showed zeros (prod,
        season 8). The rows are saved immediately before the reset, so they are complete.
        """
        if not (DATABASE_AVAILABLE and USE_DATABASE and self.db_session):
            return
        try:
            from database.models import PlayerSeasonStats
            from floosball_player import mergeStatDefaults
            rows = {r.player_id: r for r in self.db_session.query(PlayerSeasonStats)
                    .filter_by(season=seasonNumber).all()}
            restored = 0
            for player in self.activePlayers:
                row = rows.get(player.id)
                if row is None:
                    continue
                archive = getattr(player, 'seasonStatsArchive', None)
                if archive is None:
                    archive = player.seasonStatsArchive = []
                if any(isinstance(a, dict) and a.get('season') == seasonNumber for a in archive):
                    continue
                entry = {
                    'gamesPlayed': row.games_played or 0,
                    'fantasyPoints': row.fantasy_points or 0,
                    'passing': row.passing_stats or {},
                    'rushing': row.rushing_stats or {},
                    'receiving': row.receiving_stats or {},
                    'kicking': row.kicking_stats or {},
                    'defense': row.defense_stats or {},
                    'returning': row.returning_stats or {},
                }
                mergeStatDefaults(entry)
                team = getattr(player, 'team', None)
                entry['season'] = seasonNumber
                entry['gp'] = row.games_played or 0
                entry['team'] = team.name if hasattr(team, 'name') else (team if isinstance(team, str) else 'FA')
                entry['color'] = getattr(team, 'color', '#94a3b8') if hasattr(team, 'name') else '#94a3b8'
                archive.append(entry)
                restored += 1
            logger.info(f"Restored season {seasonNumber} archived stats for {restored} players")
        except Exception as e:
            logger.error(f"Failed to restore archived season stats: {e}")

    def savePlayerData(self) -> None:
        """Save player data to database or JSON files"""
        # Use database if enabled
        if DATABASE_AVAILABLE and USE_DATABASE and self.player_repo:
            logger.debug("Saving players to database")
            self._savePlayersToDatabase()
        else:
            logger.debug("Saving players to JSON files")
            self._savePlayersToJSON()
    
    def _savePlayersToDatabase(self) -> None:
        """Save player data to database"""
        logger.info("Saving player data to database")
        
        try:
            from database.models import Player as DBPlayer, PlayerAttributes as DBPlayerAttributes, PlayerCareerStats, PlayerSeasonStats
            
            # Track statistics for debugging
            team_id_stats = {'with_team': 0, 'free_agent': 0, 'retired': 0, 'prospect': 0, 'upcoming_rookie': 0, 'null': 0, 'errors': 0}
            
            # Save all active players (includes free agents)
            all_players_to_save = list(self.activePlayers)
            
            # Also save retired players so their career stats are preserved
            # Use a set to deduplicate by player ID to avoid saving the same player twice
            seen_player_ids = {p.id for p in all_players_to_save}
            for retired_player in self.retiredPlayers:
                if retired_player.id not in seen_player_ids:
                    all_players_to_save.append(retired_player)
                    seen_player_ids.add(retired_player.id)
            
            for player in all_players_to_save:
                # Get team_id from player's team object
                team_id = None
                if hasattr(player, 'team') and player.team:
                    if isinstance(player.team, int):
                        team_id = player.team
                        team_id_stats['with_team'] += 1
                    elif isinstance(player.team, str):
                        # player.team is 'Free Agent' / 'Retired' / 'Prospect' — save as None.
                        # Prospect pipeline ownership is tracked via drafting_team_id.
                        team_id = None
                        if player.team == 'Retired':
                            team_id_stats['retired'] += 1
                        elif player.team == 'Prospect':
                            team_id_stats['prospect'] += 1
                        elif player.team == 'Upcoming Rookie':
                            team_id_stats['upcoming_rookie'] += 1
                        else:
                            team_id_stats['free_agent'] += 1
                    elif hasattr(player.team, 'id'):
                        team_id = player.team.id
                        team_id_stats['with_team'] += 1
                    else:
                        # Unexpected type - log warning and save as None
                        logger.warning(f"Player {player.name} has unexpected team type: {type(player.team)}")
                        team_id = None
                        team_id_stats['errors'] += 1
                else:
                    team_id_stats['null'] += 1
                
                # Create or update player record
                db_player = self.db_session.query(DBPlayer).filter_by(id=player.id).first()
                
                defPosValue = player.defensivePosition.value if hasattr(player, 'defensivePosition') and player.defensivePosition else None

                if db_player is None:
                    # Create new player
                    db_player = DBPlayer(
                        id=player.id,
                        name=player.name,
                        current_number=player.currentNumber,
                        preferred_number=player.preferredNumber,
                        tier=player.playerTier.name if hasattr(player, 'playerTier') else None,
                        team_id=team_id,
                        position=player.position.value if hasattr(player.position, 'value') else player.position,
                        seasons_played=player.seasonsPlayed,
                        term=player.term,
                        term_remaining=player.termRemaining,
                        cap_hit=player.capHit,
                        team_resign_count=int(getattr(player, 'teamResignCount', 0) or 0),
                        player_rating=player.playerRating,
                        offensive_rating=getattr(player, 'offensiveRating', None),
                        defensive_rating=getattr(player, 'defensiveRating', None),
                        defensive_position=defPosValue,
                        free_agent_years=player.freeAgentYears,
                        service_time=player.serviceTime.name if hasattr(player, 'serviceTime') else None,
                        is_prospect=bool(getattr(player, 'is_prospect', False)),
                        is_undrafted=bool(getattr(player, 'is_undrafted', False)),
                        late_bloom_pending=int(getattr(player, 'lateBloomPending', 0) or 0),
                        talent_shift=int(getattr(player, 'talentShift', 0) or 0),
                        fa_motive=getattr(player, 'faMotive', None),
                        home_team_id=getattr(player, 'homeTeamId', None),
                        prospect_seasons=int(getattr(player, 'prospect_seasons', 0) or 0),
                        on_prospect_contract=bool(getattr(player, 'onProspectContract', False)),
                        salary=int(getattr(player, 'salary', 0) or 0),
                        drafting_team_id=getattr(player, 'drafting_team_id', None),
                        is_upcoming_rookie=bool(getattr(player, 'is_upcoming_rookie', False)),
                        will_retire=bool(getattr(player, 'willRetire', False)),
                        is_hof=bool(getattr(player, 'is_hof', False)),
                        hof_season=getattr(player, 'hof_season', None),
                        mvp_awards=list(getattr(player, 'mvpAwards', None) or []),
                        all_pro_seasons=list(getattr(player, 'allProSeasons', None) or []),
                        league_championships=list(getattr(player, 'leagueChampionships', None) or []),
                    )
                    self.db_session.add(db_player)
                else:
                    # Update existing player
                    db_player.name = player.name
                    db_player.current_number = player.currentNumber
                    db_player.preferred_number = player.preferredNumber
                    db_player.tier = player.playerTier.name if hasattr(player, 'playerTier') else None
                    db_player.team_id = team_id
                    db_player.position = player.position.value if hasattr(player.position, 'value') else player.position
                    db_player.seasons_played = player.seasonsPlayed
                    db_player.term = player.term
                    db_player.term_remaining = player.termRemaining
                    db_player.cap_hit = player.capHit
                    db_player.team_resign_count = int(getattr(player, 'teamResignCount', 0) or 0)
                    db_player.player_rating = player.playerRating
                    db_player.offensive_rating = getattr(player, 'offensiveRating', None)
                    db_player.defensive_rating = getattr(player, 'defensiveRating', None)
                    db_player.defensive_position = defPosValue
                    db_player.free_agent_years = player.freeAgentYears
                    db_player.service_time = player.serviceTime.name if hasattr(player, 'serviceTime') else None
                    db_player.is_prospect = bool(getattr(player, 'is_prospect', False))
                    db_player.late_bloom_pending = int(getattr(player, 'lateBloomPending', 0) or 0)
                    db_player.talent_shift = int(getattr(player, 'talentShift', 0) or 0)
                    db_player.fa_motive = getattr(player, 'faMotive', None)
                    db_player.home_team_id = getattr(player, 'homeTeamId', None)
                    db_player.is_undrafted = bool(getattr(player, 'is_undrafted', False))
                    db_player.prospect_seasons = int(getattr(player, 'prospect_seasons', 0) or 0)
                    db_player.on_prospect_contract = bool(getattr(player, 'onProspectContract', False))
                    db_player.salary = int(getattr(player, 'salary', 0) or 0)
                    db_player.drafting_team_id = getattr(player, 'drafting_team_id', None)
                    db_player.is_upcoming_rookie = bool(getattr(player, 'is_upcoming_rookie', False))
                    db_player.will_retire = bool(getattr(player, 'willRetire', False))
                    db_player.is_hof = bool(getattr(player, 'is_hof', False))
                    db_player.hof_season = getattr(player, 'hof_season', None)
                    db_player.mvp_awards = list(getattr(player, 'mvpAwards', None) or [])
                    db_player.all_pro_seasons = list(getattr(player, 'allProSeasons', None) or [])
                    db_player.league_championships = list(getattr(player, 'leagueChampionships', None) or [])

                # Save or update attributes
                db_attrs = self.db_session.query(DBPlayerAttributes).filter_by(player_id=player.id).first()
                
                if hasattr(player, 'attributes') and player.attributes:
                    attrs = player.attributes
                    if db_attrs is None:
                        db_attrs = DBPlayerAttributes(
                            player_id=player.id,
                            overall_rating=attrs.overallRating,
                            speed=attrs.speed,
                            hands=attrs.hands,
                            reach=attrs.reach,
                            agility=attrs.agility,
                            power=attrs.power,
                            arm_strength=attrs.armStrength,
                            accuracy=attrs.accuracy,
                            leg_strength=attrs.legStrength,
                            skill_rating=attrs.skillRating,
                            potential_speed=attrs.potentialSpeed,
                            potential_hands=attrs.potentialHands,
                            potential_reach=attrs.potentialReach,
                            potential_agility=attrs.potentialAgility,
                            potential_power=attrs.potentialPower,
                            potential_arm_strength=attrs.potentialArmStrength,
                            potential_accuracy=attrs.potentialAccuracy,
                            potential_leg_strength=attrs.potentialLegStrength,
                            potential_skill_rating=attrs.potentialSkillRating,
                            true_skill_speed=getattr(attrs, 'trueSkillSpeed', 0),
                            true_skill_hands=getattr(attrs, 'trueSkillHands', 0),
                            true_skill_reach=getattr(attrs, 'trueSkillReach', 0),
                            true_skill_agility=getattr(attrs, 'trueSkillAgility', 0),
                            true_skill_power=getattr(attrs, 'trueSkillPower', 0),
                            true_skill_arm_strength=getattr(attrs, 'trueSkillArmStrength', 0),
                            true_skill_accuracy=getattr(attrs, 'trueSkillAccuracy', 0),
                            true_skill_leg_strength=getattr(attrs, 'trueSkillLegStrength', 0),
                            peak_speed=getattr(attrs, 'peakSpeed', 0),
                            peak_hands=getattr(attrs, 'peakHands', 0),
                            peak_reach=getattr(attrs, 'peakReach', 0),
                            peak_agility=getattr(attrs, 'peakAgility', 0),
                            peak_power=getattr(attrs, 'peakPower', 0),
                            peak_arm_strength=getattr(attrs, 'peakArmStrength', 0),
                            peak_accuracy=getattr(attrs, 'peakAccuracy', 0),
                            peak_leg_strength=getattr(attrs, 'peakLegStrength', 0),
                            route_running=attrs.routeRunning,
                            vision=attrs.vision,
                            blocking=attrs.blocking,
                            discipline=attrs.discipline,
                            attitude=attrs.attitude,
                            attitude_baseline=getattr(attrs, 'attitudeBaseline', 0) or attrs.attitude,
                            focus=attrs.focus,
                            instinct=attrs.instinct,
                            creativity=attrs.creativity,
                            resilience=attrs.resilience,
                            clutch_factor=attrs.clutchFactor,
                            self_belief=getattr(attrs, 'selfBelief', 80),
                            pressure_handling=attrs.pressureHandling,
                            longevity=attrs.longevity,
                            play_making_ability=attrs.playMakingAbility,
                            x_factor=attrs.xFactor,
                            confidence_modifier=attrs.confidenceModifier,
                            determination_modifier=attrs.determinationModifier,
                            luck_modifier=attrs.luckModifier,
                            defensive_talent=getattr(attrs, 'defensiveTalent', 0),
                            fatigue=attrs.fatigue,
                            personality=getattr(attrs, 'personality', None),
                            quirk=getattr(attrs, 'quirk', None),
                            mood=getattr(attrs, 'mood', 3) or 3,
                            hometown=getattr(attrs, 'hometown', None),
                            favorite_category=getattr(attrs, 'favorite_category', None),
                            favorite_item=getattr(attrs, 'favorite_item', None),
                            motto=getattr(attrs, 'motto', None),
                        )
                        self.db_session.add(db_attrs)
                    else:
                        # Update existing attributes
                        db_attrs.overall_rating = attrs.overallRating
                        db_attrs.speed = attrs.speed
                        db_attrs.hands = attrs.hands
                        db_attrs.reach = attrs.reach
                        db_attrs.agility = attrs.agility
                        db_attrs.power = attrs.power
                        db_attrs.arm_strength = attrs.armStrength
                        db_attrs.accuracy = attrs.accuracy
                        db_attrs.leg_strength = attrs.legStrength
                        db_attrs.skill_rating = attrs.skillRating
                        db_attrs.potential_speed = attrs.potentialSpeed
                        db_attrs.potential_hands = attrs.potentialHands
                        db_attrs.potential_reach = attrs.potentialReach
                        db_attrs.potential_agility = attrs.potentialAgility
                        db_attrs.potential_power = attrs.potentialPower
                        db_attrs.potential_arm_strength = attrs.potentialArmStrength
                        db_attrs.potential_accuracy = attrs.potentialAccuracy
                        db_attrs.potential_leg_strength = attrs.potentialLegStrength
                        db_attrs.potential_skill_rating = attrs.potentialSkillRating
                        db_attrs.true_skill_speed = getattr(attrs, 'trueSkillSpeed', 0)
                        db_attrs.true_skill_hands = getattr(attrs, 'trueSkillHands', 0)
                        db_attrs.true_skill_reach = getattr(attrs, 'trueSkillReach', 0)
                        db_attrs.true_skill_agility = getattr(attrs, 'trueSkillAgility', 0)
                        db_attrs.true_skill_power = getattr(attrs, 'trueSkillPower', 0)
                        db_attrs.true_skill_arm_strength = getattr(attrs, 'trueSkillArmStrength', 0)
                        db_attrs.true_skill_accuracy = getattr(attrs, 'trueSkillAccuracy', 0)
                        db_attrs.true_skill_leg_strength = getattr(attrs, 'trueSkillLegStrength', 0)
                        db_attrs.peak_speed = getattr(attrs, 'peakSpeed', 0)
                        db_attrs.peak_hands = getattr(attrs, 'peakHands', 0)
                        db_attrs.peak_reach = getattr(attrs, 'peakReach', 0)
                        db_attrs.peak_agility = getattr(attrs, 'peakAgility', 0)
                        db_attrs.peak_power = getattr(attrs, 'peakPower', 0)
                        db_attrs.peak_arm_strength = getattr(attrs, 'peakArmStrength', 0)
                        db_attrs.peak_accuracy = getattr(attrs, 'peakAccuracy', 0)
                        db_attrs.peak_leg_strength = getattr(attrs, 'peakLegStrength', 0)
                        db_attrs.route_running = attrs.routeRunning
                        db_attrs.vision = attrs.vision
                        db_attrs.blocking = attrs.blocking
                        db_attrs.discipline = attrs.discipline
                        db_attrs.attitude = attrs.attitude
                        db_attrs.attitude_baseline = getattr(attrs, 'attitudeBaseline', 0) or attrs.attitude
                        db_attrs.focus = attrs.focus
                        db_attrs.instinct = attrs.instinct
                        db_attrs.creativity = attrs.creativity
                        db_attrs.resilience = attrs.resilience
                        db_attrs.clutch_factor = attrs.clutchFactor
                        db_attrs.self_belief = getattr(attrs, 'selfBelief', 80)
                        db_attrs.pressure_handling = attrs.pressureHandling
                        db_attrs.longevity = attrs.longevity
                        db_attrs.play_making_ability = attrs.playMakingAbility
                        db_attrs.x_factor = attrs.xFactor
                        db_attrs.confidence_modifier = attrs.confidenceModifier
                        db_attrs.determination_modifier = attrs.determinationModifier
                        db_attrs.luck_modifier = attrs.luckModifier
                        db_attrs.defensive_talent = getattr(attrs, 'defensiveTalent', 0)
                        db_attrs.fatigue = attrs.fatigue
                        db_attrs.personality = getattr(attrs, 'personality', None)
                        db_attrs.quirk = getattr(attrs, 'quirk', None)
                        db_attrs.mood = getattr(attrs, 'mood', 3) or 3
                        db_attrs.hometown = getattr(attrs, 'hometown', None)
                        db_attrs.favorite_category = getattr(attrs, 'favorite_category', None)
                        db_attrs.favorite_item = getattr(attrs, 'favorite_item', None)
                        db_attrs.motto = getattr(attrs, 'motto', None)

                # Save career stats (season 0 = career totals)
                if hasattr(player, 'careerStatsDict') and player.careerStatsDict:
                    db_career_stats = self.db_session.query(PlayerCareerStats).filter_by(
                        player_id=player.id, season=0
                    ).first()
                    
                    stats_dict = player.careerStatsDict
                    
                    # Extract denormalized stats from JSON
                    passing = stats_dict.get('passing') or {}
                    rushing = stats_dict.get('rushing') or {}
                    receiving = stats_dict.get('receiving') or {}
                    
                    if db_career_stats is None:
                        db_career_stats = PlayerCareerStats(
                            player_id=player.id,
                            season=0,
                            games_played=stats_dict.get('gamesPlayed', 0),
                            fantasy_points=stats_dict.get('fantasyPoints', 0),
                            # Denormalized columns for leaderboards
                            passing_yards=passing.get('yards', 0),
                            passing_tds=passing.get('tds', 0),
                            passing_ints=passing.get('ints', 0),
                            rushing_yards=rushing.get('yards', 0),
                            rushing_tds=rushing.get('tds', 0),
                            receiving_yards=receiving.get('yards', 0),
                            receiving_tds=receiving.get('tds', 0),
                            # JSON for detailed stats
                            passing_stats=stats_dict.get('passing'),
                            rushing_stats=stats_dict.get('rushing'),
                            receiving_stats=stats_dict.get('receiving'),
                            kicking_stats=stats_dict.get('kicking'),
                            defense_stats=stats_dict.get('defense'),
                            returning_stats=stats_dict.get('returning'),
                        )
                        self.db_session.add(db_career_stats)
                    else:
                        db_career_stats.games_played = stats_dict.get('gamesPlayed', 0)
                        db_career_stats.fantasy_points = stats_dict.get('fantasyPoints', 0)
                        # Update denormalized columns
                        db_career_stats.passing_yards = passing.get('yards', 0)
                        db_career_stats.passing_tds = passing.get('tds', 0)
                        db_career_stats.passing_ints = passing.get('ints', 0)
                        db_career_stats.rushing_yards = rushing.get('yards', 0)
                        db_career_stats.rushing_tds = rushing.get('tds', 0)
                        db_career_stats.receiving_yards = receiving.get('yards', 0)
                        db_career_stats.receiving_tds = receiving.get('tds', 0)
                        # Update JSON — wrap with dict() AND flag_modified()
                        # because the in-memory dict IS the same SQLAlchemy
                        # loaded; without explicit dirty-marking the update
                        # is silently dropped on value-equality.
                        from sqlalchemy.orm.attributes import flag_modified
                        db_career_stats.passing_stats = dict(stats_dict.get('passing') or {})
                        db_career_stats.rushing_stats = dict(stats_dict.get('rushing') or {})
                        db_career_stats.receiving_stats = dict(stats_dict.get('receiving') or {})
                        db_career_stats.kicking_stats = dict(stats_dict.get('kicking') or {})
                        db_career_stats.defense_stats = dict(stats_dict.get('defense') or {})
                        db_career_stats.returning_stats = dict(stats_dict.get('returning') or {})
                        for _f in ('passing_stats', 'rushing_stats', 'receiving_stats',
                                   'kicking_stats', 'defense_stats', 'returning_stats'):
                            flag_modified(db_career_stats, _f)
                
                # Save season stats (if we have a current season)
                season_manager = self.serviceContainer.getService('season_manager')
                if season_manager and hasattr(season_manager, 'currentSeason') and season_manager.currentSeason:
                    current_season = season_manager.currentSeason.seasonNumber

                    if hasattr(player, 'seasonStatsDict') and player.seasonStatsDict:
                        db_season_stats = self.db_session.query(PlayerSeasonStats).filter_by(
                            player_id=player.id, season=current_season
                        ).first()

                        season_dict = player.seasonStatsDict

                        # Detect if stats have been reset (post-season progression).
                        # If the DB already has real data for this season, don't overwrite with zeros.
                        gamesInMemory = getattr(player, 'gamesPlayed', 0) or season_dict.get('gp', 0)
                        if db_season_stats is not None and (db_season_stats.games_played or 0) > 0 and gamesInMemory == 0:
                            # Stats were already saved; in-memory dict is reset — skip update
                            pass
                        else:
                            # Extract denormalized stats from JSON
                            s_passing = season_dict.get('passing') or {}
                            s_rushing = season_dict.get('rushing') or {}
                            s_receiving = season_dict.get('receiving') or {}
                            s_defense = season_dict.get('defense') or {}

                            # Get team ID from player's team object
                            playerTeamId = player.team.id if hasattr(player, 'team') and hasattr(player.team, 'id') else None

                            if db_season_stats is None:
                                db_season_stats = PlayerSeasonStats(
                                    player_id=player.id,
                                    season=current_season,
                                    team_id=playerTeamId,
                                    games_played=gamesInMemory,
                                    fantasy_points=season_dict.get('fantasyPoints', 0),
                                    # Denormalized passing stats
                                    passing_yards=s_passing.get('yards', 0),
                                    passing_tds=s_passing.get('tds', 0),
                                    passing_ints=s_passing.get('ints', 0),
                                    passing_completions=s_passing.get('comps', 0),
                                    passing_attempts=s_passing.get('atts', 0),
                                    # Denormalized rushing stats
                                    rushing_yards=s_rushing.get('yards', 0),
                                    rushing_tds=s_rushing.get('tds', 0),
                                    rushing_attempts=s_rushing.get('atts', 0),
                                    # Denormalized receiving stats
                                    receiving_yards=s_receiving.get('yards', 0),
                                    receiving_tds=s_receiving.get('tds', 0),
                                    receptions=s_receiving.get('receptions', 0),
                                    # Denormalized defensive stats
                                    sacks=s_defense.get('sacks', 0),
                                    interceptions=s_defense.get('ints', 0),
                                    tackles=s_defense.get('tackles', 0),
                                    # Season WPA value totals (on the player object, not season_dict)
                                    wpa=float(getattr(player, 'seasonWpa', 0.0)),
                                    def_wpa=float(getattr(player, 'seasonDefWpa', 0.0)),
                                    wpa_snaps=int(getattr(player, 'seasonWpaSnaps', 0)),
                                    def_snaps=int(getattr(player, 'seasonDefWpaSnaps', 0)),
                                    # How the season went, kept so a past season can still say so.
                                    performance_rating=_perfRating(player, 'seasonPerformanceRating'),
                                    defensive_performance_rating=_perfRating(player, 'seasonDefensivePerformanceRating'),
                                    # JSON for detailed stats
                                    passing_stats=season_dict.get('passing'),
                                    rushing_stats=season_dict.get('rushing'),
                                    receiving_stats=season_dict.get('receiving'),
                                    kicking_stats=season_dict.get('kicking'),
                                    defense_stats=season_dict.get('defense'),
                                    returning_stats=season_dict.get('returning'),
                                )
                                self.db_session.add(db_season_stats)
                            else:
                                db_season_stats.team_id = playerTeamId
                                db_season_stats.games_played = gamesInMemory
                                db_season_stats.fantasy_points = season_dict.get('fantasyPoints', 0)
                                # Update denormalized passing stats
                                db_season_stats.passing_yards = s_passing.get('yards', 0)
                                db_season_stats.passing_tds = s_passing.get('tds', 0)
                                db_season_stats.passing_ints = s_passing.get('ints', 0)
                                db_season_stats.passing_completions = s_passing.get('comps', 0)
                                db_season_stats.passing_attempts = s_passing.get('atts', 0)
                                # Update denormalized rushing stats
                                db_season_stats.rushing_yards = s_rushing.get('yards', 0)
                                db_season_stats.rushing_tds = s_rushing.get('tds', 0)
                                db_season_stats.rushing_attempts = s_rushing.get('atts', 0)
                                # Update denormalized receiving stats
                                db_season_stats.receiving_yards = s_receiving.get('yards', 0)
                                db_season_stats.receiving_tds = s_receiving.get('tds', 0)
                                db_season_stats.receptions = s_receiving.get('receptions', 0)
                                # Update denormalized defensive stats
                                db_season_stats.sacks = s_defense.get('sacks', 0)
                                db_season_stats.interceptions = s_defense.get('ints', 0)
                                db_season_stats.tackles = s_defense.get('tackles', 0)
                                db_season_stats.wpa = float(getattr(player, 'seasonWpa', 0.0))
                                db_season_stats.def_wpa = float(getattr(player, 'seasonDefWpa', 0.0))
                                db_season_stats.wpa_snaps = int(getattr(player, 'seasonWpaSnaps', 0))
                                db_season_stats.def_snaps = int(getattr(player, 'seasonDefWpaSnaps', 0))
                                # Only ever move these forward off a real reading — the ratings
                                # are recomputed weekly and are 0 until the first calc of a new
                                # season, which would otherwise wipe the season just finished.
                                _perf = _perfRating(player, 'seasonPerformanceRating')
                                if _perf is not None:
                                    db_season_stats.performance_rating = _perf
                                _defPerf = _perfRating(player, 'seasonDefensivePerformanceRating')
                                if _defPerf is not None:
                                    db_season_stats.defensive_performance_rating = _defPerf
                                # Update JSON — wrap with dict() AND use
                                # flag_modified() because the in-memory dict
                                # we mutate IS the same object SQLAlchemy
                                # loaded from DB. Without flag_modified,
                                # SQLAlchemy compares new == loaded (both
                                # reflect the mutations) and silently skips
                                # the column update.
                                from sqlalchemy.orm.attributes import flag_modified
                                db_season_stats.passing_stats = dict(season_dict.get('passing') or {})
                                db_season_stats.rushing_stats = dict(season_dict.get('rushing') or {})
                                db_season_stats.receiving_stats = dict(season_dict.get('receiving') or {})
                                db_season_stats.kicking_stats = dict(season_dict.get('kicking') or {})
                                db_season_stats.defense_stats = dict(season_dict.get('defense') or {})
                                db_season_stats.returning_stats = dict(season_dict.get('returning') or {})
                                for _f in ('passing_stats', 'rushing_stats', 'receiving_stats',
                                           'kicking_stats', 'defense_stats', 'returning_stats'):
                                    flag_modified(db_season_stats, _f)
            
            # Commit all changes
            try:
                self.db_session.commit()
            except Exception as e:
                logger.error(f"Error committing player data to database: {e}")
                self.db_session.rollback()
                raise
            
            # Log statistics about team assignments
            logger.info(f"Saved {len(all_players_to_save)} players to database ({len(self.activePlayers)} active, {len(self.retiredPlayers)} retired)")
            logger.info(f"Team assignment stats: {team_id_stats['with_team']} with teams, "
                       f"{team_id_stats['free_agent']} free agents, "
                       f"{team_id_stats['retired']} retired, "
                       f"{team_id_stats['null']} null teams, "
                       f"{team_id_stats['errors']} errors")
            
            # Verify roster consistency - check if players on rosters have correct team references
            teamManager = self.serviceContainer.getService('team_manager')
            if teamManager:
                roster_mismatches = 0
                for team in teamManager.teams:
                    for pos, player in team.rosterDict.items():
                        if player and hasattr(player, 'team'):
                            if isinstance(player.team, str) and player.team in ['Free Agent', 'Retired']:
                                logger.warning(f"ROSTER MISMATCH: {player.name} is in {team.name}'s roster at {pos} but team='{player.team}'")
                                roster_mismatches += 1
                if roster_mismatches > 0:
                    logger.warning(f"Found {roster_mismatches} players on rosters with incorrect team references")
            
        except Exception as e:
            logger.error(f"Failed to save players to database: {e}")
            self.db_session.rollback()
            raise
    
    def _savePlayersToJSON(self) -> None:
        """Save player data to JSON files (replaces savePlayerData function)"""
        import os
        import json
        from serializers import ModernSerializer
        
        logger.info("Saving player data")
        
        # Create playerData directory (matches original)
        if not os.path.exists('data/playerData'):
            os.makedirs('data/playerData')
        
        # Save individual files per player (matches original format)
        for player in self.activePlayers:
            playerDict = {}
            playerDict['name'] = player.name
            playerDict['id'] = player.id
            playerDict['currentNumber'] = player.currentNumber
            playerDict['preferredNumber'] = player.preferredNumber
            playerDict['tier'] = player.playerTier.name
            playerDict['team'] = player.team.name if hasattr(player.team, 'name') else str(player.team)
            playerDict['position'] = player.position.value if hasattr(player.position, 'value') else str(player.position)
            playerDict['seasonsPlayed'] = player.seasonsPlayed
            playerDict['term'] = player.term
            playerDict['termRemaining'] = player.termRemaining
            playerDict['capHit'] = player.capHit
            playerDict['seasonPerformanceRating'] = player.seasonPerformanceRating
            playerDict['playerRating'] = player.playerRating
            playerDict['freeAgentYears'] = player.freeAgentYears
            playerDict['serviceTime'] = player.serviceTime.name
            # Handle attributes safely to avoid circular references
            if hasattr(player, 'attributes') and player.attributes:
                try:
                    playerDict['attributes'] = vars(player.attributes) if hasattr(player.attributes, '__dict__') else player.attributes
                except:
                    playerDict['attributes'] = {}
            playerDict['mvpAwards'] = getattr(player, 'mvpAwards', [])
            playerDict['allProSeasons'] = getattr(player, 'allProSeasons', [])
            playerDict['leagueChampionships'] = getattr(player, 'leagueChampionships', [])
            playerDict['careerStats'] = player.careerStatsDict
            
            # Handle seasonStatsArchive as numbered dictionary (matches original)
            archiveDict = {}
            if hasattr(player, 'seasonStatsArchive') and player.seasonStatsArchive:
                y = 0
                for item in player.seasonStatsArchive:
                    y += 1
                    archiveDict[y] = item
            playerDict['seasonStatsArchive'] = archiveDict
            
            # Serialize and save individual file (matches original)
            serializedDict = ModernSerializer.serialize(playerDict)
            with open(f"data/playerData/player{player.id}.json", "w") as jsonFile:
                json.dump(serializedDict, jsonFile, indent=4)
        
        logger.info(f"Saved data for {len(self.activePlayers)} active players")
    
    def saveUnusedNames(self) -> None:
        """Save unused names to database or JSON file"""
        # Use database if enabled
        if DATABASE_AVAILABLE and USE_DATABASE and self.name_repo:
            logger.debug("Saving unused names to database")
            self._saveUnusedNamesToDatabase()
        else:
            logger.debug("Saving unused names to JSON file")
            self._saveUnusedNamesToJSON()
    
    def _saveUnusedNamesToDatabase(self) -> None:
        """Save unused names to database"""
        try:
            from database.models import UnusedName, PendingName

            # Clear existing unused names
            self.db_session.query(UnusedName).delete()
            # Full-replace held (pending) names too, so they persist on the same
            # reliable path (and don't accumulate stale rows).
            self.db_session.query(PendingName).delete()
            self.db_session.flush()  # Ensure delete is committed before insert

            # Add current unused names
            self.name_repo.add_names_batch(self.unusedNames)
            for pendName, pendSeason in self.pendingNames:
                self.db_session.add(PendingName(name=pendName, available_season=pendSeason))
            self.db_session.commit()

            logger.debug(f"Saved {len(self.unusedNames)} unused names + {len(self.pendingNames)} held to database")
        except Exception as e:
            logger.error(f"Failed to save unused names to database: {e}")
            self.db_session.rollback()
    
    def _saveUnusedNamesToJSON(self) -> None:
        """Save unused names to JSON file (matches original saveUnusedNames function)"""
        import json
        import os
        
        # Ensure data directory exists
        os.makedirs("data", exist_ok=True)
        
        # Create dictionary with numeric keys like original
        unusedNamesDict = {}
        for i, name in enumerate(self.unusedNames, 1):
            unusedNamesDict[str(i)] = name
        
        try:
            with open("data/unusedNames.json", "w") as jsonFile:
                json.dump(unusedNamesDict, jsonFile, indent=4)
            logger.info(f"Saved {len(self.unusedNames)} unused names to data/unusedNames.json")
        except Exception as e:
            logger.error(f"Failed to save unused names: {e}")

    # The generational ladder. Base -> Jr. -> III -> IV -> V -> ... -> XI.
    def recycleRetiredName(self, name: str, currentSeason: int) -> str:
        """Advance a retiree's name one rung and hold it for reuse.

        ⚠️ THE SINGLE DEFINITION OF THE LADDER. It lived in `seasonManager` and was
        called from the two ROSTERED retirement paths only, so a free agent who retired
        took his name out of the league permanently — `retirePlayer` never recycled.
        Measured over 49 simulated seasons: **1,014 free-agent retirements burned a name
        against 676 released back** from rostered ones, a net loss of ~7 names a season
        that drains the pool on a long-running league and then fails SILENTLY —
        `createPlayer` returns None, `ensurePositionSupply` swallows it, and teams end up
        without a tight end. Observed exactly that on a 49-season database: 26 TEs
        rostered against 32 needed and an empty pool.

        Returns the recycled variant so a caller can log it.
        """
        if name.endswith('Jr.'):
            name = name.replace('Jr.', 'III')
        elif name.endswith('IV'):
            name = name.replace('IV', 'V')
        elif name.endswith('VIII'):
            name = name.replace('VIII', 'IX')
        elif name.endswith('IX'):
            name = name.replace('IX', 'X')
        elif name.endswith('III'):
            name = name.replace('III', 'IV')
        elif name.endswith('V') or name.endswith('X'):
            name += 'I'
        else:
            name += ' Jr.'
        from constants import NAME_REUSE_DELAY_SEASONS
        self.addPendingName(name, int(currentSeason or 0) + NAME_REUSE_DELAY_SEASONS)
        return name

    def addPendingName(self, name: str, availableSeason: int) -> None:
        """Hold a recycled retiree name out of the usable pool until availableSeason.
        Appends to the in-memory pendingNames list (persisted alongside unusedNames
        via the full-replace save) — kept off the shared session's mid-offseason
        transaction, which is lock-prone and may roll back."""
        if not (DATABASE_AVAILABLE and USE_DATABASE):
            # JSON/legacy mode: no delay support — fall back to immediate reuse.
            self.unusedNames.append(name)
            return
        self.pendingNames.append((name, availableSeason))

    def releaseDueNames(self, seasonNumber: int) -> int:
        """Move recycled names whose hold has elapsed (availableSeason <= season)
        back into the usable pool. Called at season start. Returns the count released."""
        if not self.pendingNames:
            return 0
        due = [(n, s) for (n, s) in self.pendingNames if s <= seasonNumber]
        if not due:
            return 0
        for name, _ in due:
            if name not in self.unusedNames:
                self.unusedNames.append(name)
        self.pendingNames = [(n, s) for (n, s) in self.pendingNames if s > seasonNumber]
        # Persist both lists together (full-replace, same reliable path as unused names).
        self.saveUnusedNames()
        logger.info(f"Released {len(due)} retired name(s) back to the pool (season {seasonNumber})")
        return len(due)

    def processHofPromotions(self) -> None:
        """Process Hall of Fame promotions"""
        hofCandidates = []
        
        for player in self.retiredPlayers:
            # Hall of Fame criteria (adjust as needed)
            if (len(player.leagueChampionships) >= 2 or
                player.seasonsPlayed >= 15 and player.playerRating >= 90):
                hofCandidates.append(player)
        
        for player in hofCandidates:
            self.promoteToHallOfFame(player)
    
    # Hall of Fame scoring weights. Tuned so a single MVP alone falls short
    # (player needs supporting accolades), and current record holders are
    # the marquee criterion.
    HOF_POINTS_MVP = 12
    HOF_POINTS_CHAMPIONSHIP = 10
    HOF_POINTS_ALL_PRO = 4
    HOF_POINTS_CAREER_RECORD = 18
    HOF_POINTS_SEASON_RECORD = 6
    HOF_POINTS_GAME_RECORD = 2
    HOF_POINTS_LONG_CAREER = 4       # 10+ seasons
    HOF_POINTS_IRON_MAN = 4          # 14+ seasons (cumulative on top of LONG_CAREER)
    # Safety-net induction bar. Raised 22 -> 40 (owner, 2026-08-02): 22 let in
    # players who were merely durable. Tennis O'Diaz scored 30 on 14 seasons (+8),
    # one All-Pro (+4) and a single career record (+18) with zero MVPs and zero
    # rings, and was inducted in S16 having never appeared on a ballot or received
    # a vote. 40 is the same bar the below-quorum path already calls a slam dunk,
    # so the two paths now share one definition of undeniable. Across every
    # retiree in the prod database only 6 clear it, all of them already inducted.
    HOF_INDUCT_THRESHOLD = 40

    # Positive record keys per category — negative-stat records like
    # 'ints' / 'fumbles' shouldn't earn HoF credit.
    _HOF_POSITIVE_RECORD_KEYS = {
        'passing':   {'yards', 'tds', 'comps'},
        'rushing':   {'yards', 'tds'},
        'receiving': {'yards', 'tds', 'receptions'},
        'kicking':   {'fgs', 'fgYards'},
        'fantasy':   {'qb', 'rb', 'wr', 'te', 'k'},
    }

    def _countCurrentRecordsHeld(self, playerId: int) -> Dict[str, int]:
        """Return how many positive records this player currently holds at
        each scope. Returns {'game': n, 'season': n, 'career': n}. Silently
        zero'd if the records manager isn't available."""
        out = {'game': 0, 'season': 0, 'career': 0}
        try:
            recordsManager = self.serviceContainer.getService('records_manager')
            if recordsManager is None:
                return out
            records = recordsManager.getRecords() or {}
            players = records.get('players', {}) or {}
            for category, scopes in players.items():
                positiveKeys = self._HOF_POSITIVE_RECORD_KEYS.get(category, set())
                if not positiveKeys or not isinstance(scopes, dict):
                    continue
                for scope, entries in scopes.items():
                    if scope not in out or not isinstance(entries, dict):
                        continue
                    for key, entry in entries.items():
                        if key not in positiveKeys or not isinstance(entry, dict):
                            continue
                        if entry.get('id') == playerId and (entry.get('value') or 0) > 0:
                            out[scope] += 1
        except Exception as e:
            logger.debug(f"HoF record-holder check failed for player {playerId}: {e}")
        return out

    def _computeHofPoints(self, player) -> Tuple[int, Dict[str, Any]]:
        """Score a player against the HoF criteria. Returns (points, breakdown).
        Breakdown is surfaced in the induction highlight so users see *why*."""
        mvps = len(getattr(player, 'mvpAwards', None) or [])
        rings = len(getattr(player, 'leagueChampionships', None) or [])
        allPros = len(getattr(player, 'allProSeasons', None) or [])
        seasons = getattr(player, 'seasonsPlayed', 0) or 0
        records = self._countCurrentRecordsHeld(getattr(player, 'id', 0))

        pts = 0
        pts += mvps * self.HOF_POINTS_MVP
        pts += rings * self.HOF_POINTS_CHAMPIONSHIP
        pts += allPros * self.HOF_POINTS_ALL_PRO
        pts += records['career'] * self.HOF_POINTS_CAREER_RECORD
        pts += records['season'] * self.HOF_POINTS_SEASON_RECORD
        pts += records['game']   * self.HOF_POINTS_GAME_RECORD
        if seasons >= 10:
            pts += self.HOF_POINTS_LONG_CAREER
        if seasons >= 14:
            pts += self.HOF_POINTS_IRON_MAN

        return pts, {
            'mvps': mvps, 'championships': rings, 'allPros': allPros,
            'seasons': seasons,
            'careerRecords': records['career'],
            'seasonRecords': records['season'],
            'gameRecords':   records['game'],
        }

    def inductHallOfFame(self, excludePlayerIds: set = None) -> None:
        """Score retired players against the HoF criteria and induct anyone
        clearing HOF_INDUCT_THRESHOLD.

        Scans the union of this session's newly-retired players AND all
        persisted retirees, skipping anyone already inducted (`is_hof`). Career
        awards and `is_hof` both persist, so this is self-healing: a worthy
        retiree is never permanently missed just because the sim restarted
        between their retirement and this end-of-offseason step (which would
        wipe the in-memory `newlyRetiredPlayers` list). The signature legacy
        criteria (TierS auto / TierA with a ring) are subsumed by the points
        system.

        `excludePlayerIds`: when fan-voted awards are active, the AwardsManager
        owns everyone who reached the HoF ballot (vote + class cap). This call
        then runs as a points-only SAFETY NET for NOT-on-ballot retirees only
        (first-deploy backlog / stragglers), so a balloted player who missed the
        cap or was dropped is never back-doored in.
        """
        exclude = excludePlayerIds or set()
        seen: set = set()
        candidates = []
        for player in [*self.newlyRetiredPlayers, *self.retiredPlayers]:
            pid = getattr(player, 'id', None)
            if pid in seen or pid in exclude or getattr(player, 'is_hof', False):
                continue
            seen.add(pid)
            candidates.append(player)

        inducted = []
        for player in candidates:
            pts, breakdown = self._computeHofPoints(player)
            if pts < self.HOF_INDUCT_THRESHOLD:
                logger.debug(
                    f"HoF: {player.name} retires with {pts}pts — below threshold ({breakdown})"
                )
                continue

            self.hallOfFame.append(player)
            player.is_hof = True
            # Stamp the induction class (the just-ended season). Guarded so a
            # missing season manager never blocks the induction itself.
            try:
                sm = self.serviceContainer.getService('season_manager')
                if sm and getattr(sm, 'currentSeason', None) is not None:
                    player.hof_season = sm.currentSeason.seasonNumber
            except Exception:
                pass
            inducted.append(player)
            logger.info(
                f"HoF induction: {player.name} ({pts}pts) — {breakdown}"
            )

            seasonManager = self.serviceContainer.getService('season_manager')
            if seasonManager and seasonManager.currentSeason and hasattr(seasonManager.currentSeason, 'leagueHighlights'):
                highlight = {
                    'event': {
                        'text': f'{player.name} has been inducted into the Floosball Hall of Fame'
                    }
                }
                seasonManager.currentSeason.leagueHighlights.insert(0, highlight)
                if hasattr(seasonManager, '_recordOffseasonEvent'):
                    seasonManager._recordOffseasonEvent(
                        'hof_induction', player=player,
                        teamName=getattr(player, 'previousTeam', None), detail=f"{pts} pts")

        self.newlyRetiredPlayers.clear()

        # Persist immediately so the is_hof flag (and career awards) reach the
        # DB this offseason. The HoF UI reads is_hof, and there's otherwise no
        # guaranteed player save between here and the next season's games, so
        # without this a restart could drop the inductions from storage.
        if inducted:
            try:
                self.savePlayerData()
            except Exception as e:
                logger.error(f"Failed to persist Hall of Fame inductions: {e}")
    
    def calculatePerformanceRatings(self, currentWeek: int) -> None:
        """
        Complete Performance Rating System that dynamically adjusts player ratings based on weekly performance.
        Uses percentile-based comparisons and weighted scoring across all positions.
        Replaces the original getPerformanceRating(week) function.
        """
        import numpy as np
        from scipy import stats
        import floosball_methods as FloosMethods
        
        logger.info(f"Calculating performance ratings for week {currentWeek}")
        
        # Offensive ratings: one rate-based formula per position, shared with the
        # single-game rating (performance_rating.py, which says why it is rates).
        from performance_rating import PerfInput, ratePosition, receiverShares

        def _perfInput(p):
            games = int(getattr(p, 'gamesPlayed', 0) or 0) or int(
                (p.seasonStatsDict or {}).get('gp', 0) or 0)
            team = getattr(p, 'team', None)
            teamKey = getattr(team, 'id', None) if hasattr(team, 'id') else None
            return PerfInput(p.id, p.seasonStatsDict or {}, games, teamKey)

        byPosition = {'QB': self.activeQbs, 'RB': self.activeRbs, 'WR': self.activeWrs,
                      'TE': self.activeTes, 'K': self.activeKs}
        inputs = {}
        for position, players in byPosition.items():
            seen = set()
            inputs[position] = []
            for p in players:
                if p.id in seen:
                    continue
                seen.add(p.id)
                inputs[position].append(_perfInput(p))
        shares = receiverShares(inputs['RB'] + inputs['WR'] + inputs['TE'])
        for position, players in byPosition.items():
            ratings = ratePosition(position, inputs[position], shares=shares)
            for p in players:
                if p.id in ratings:
                    p.seasonPerformanceRating = ratings[p.id]

        # ── Defensive + overall (two-way) performance ratings ──
        # Parallel to the offensive ratings above: a player's defensive production
        # (DEF_BOX_WEIGHTS composite) percentile WITHIN their defensive group →
        # 60-100, then an offense-dominant OVERALL composite. The overall rating is
        # what MVP/All-Pro rank on (perfZ) and what the UI shows as the player's
        # season performance; the offensive rating stays separate for the offensive
        # over/under metric.
        from constants import DEF_BOX_WEIGHTS, PERF_OFFENSE_WEIGHT, PERF_DEFENSE_WEIGHT
        defByGroup: Dict[str, list] = {}
        seenDef = set()
        for players in (self.activeQbs, self.activeRbs, self.activeWrs, self.activeTes):
            for p in players:
                if p.id in seenDef:
                    continue
                dpos = getattr(p, 'defensivePosition', None)
                if dpos is None:
                    continue
                seenDef.add(p.id)
                grp = dpos.name if hasattr(dpos, 'name') else str(dpos)
                box = (p.seasonStatsDict.get('defense', {}) or {}) if hasattr(p, 'seasonStatsDict') else {}
                w = DEF_BOX_WEIGHTS.get(grp, {})
                boxScore = sum(wt * float(box.get(k, 0) or 0) for k, wt in w.items())
                defByGroup.setdefault(grp, []).append((p, boxScore))
        for grp, members in defByGroup.items():
            grpScores = [b for _, b in members]
            for p, b in members:
                pctRank = stats.percentileofscore(grpScores, b, 'rank')
                p.seasonDefensivePerformanceRating = round(FloosMethods.scaleValue(pctRank, 60, 100, 0, 100))
        # Overall composite (offense-dominant); offense-only for kickers / no defense.
        for players in (self.activeQbs, self.activeRbs, self.activeWrs, self.activeTes, self.activeKs):
            for p in players:
                offR = getattr(p, 'seasonPerformanceRating', 0) or 0
                defR = getattr(p, 'seasonDefensivePerformanceRating', 0) or 0
                p.seasonOverallPerformanceRating = (
                    round(PERF_OFFENSE_WEIGHT * offR + PERF_DEFENSE_WEIGHT * defR)
                    if (offR and defR) else (offR or defR)
                )

        # Sort players by performance ratings
        self.activeQbs.sort(key=lambda player: getattr(player, 'seasonPerformanceRating', 0), reverse=True)
        self.activeRbs.sort(key=lambda player: getattr(player, 'seasonPerformanceRating', 0), reverse=True)
        self.activeWrs.sort(key=lambda player: getattr(player, 'seasonPerformanceRating', 0), reverse=True)
        self.activeTes.sort(key=lambda player: getattr(player, 'seasonPerformanceRating', 0), reverse=True)
        self.activeKs.sort(key=lambda player: getattr(player, 'seasonPerformanceRating', 0), reverse=True)
        
        logger.info(f"Performance ratings calculated for week {currentWeek}")

    def calculateGamePerformanceRatings(self, gamePlayerStatsList) -> Dict[int, float]:
        """Calculate per-game performance ratings using the same weighted formulas
        as calculatePerformanceRatings, but from single-game stats (GamePlayerStats rows).

        Args:
            gamePlayerStatsList: list of GamePlayerStats ORM rows for the current week

        Returns:
            Dict mapping playerId → gamePerformanceRating (0–100 scale)
        """
        from performance_rating import PerfInput, ratePosition, receiverShares

        positionMap = {}
        for p in self.activePlayers:
            pos = getattr(p, 'position', None)
            positionMap[p.id] = pos.name if pos else None

        byPosition: Dict[str, list] = {'QB': [], 'RB': [], 'WR': [], 'TE': [], 'K': []}
        for gps in gamePlayerStatsList:
            position = positionMap.get(gps.player_id)
            if position not in byPosition:
                continue
            byPosition[position].append(PerfInput(gps.player_id, {
                'passing': gps.passing_stats or {},
                'rushing': gps.rushing_stats or {},
                'receiving': gps.receiving_stats or {},
                'kicking': gps.kicking_stats or {},
            }, games=1, teamKey=gps.team_id))

        shares = receiverShares(byPosition['RB'] + byPosition['WR'] + byPosition['TE'])
        ratings = {}
        for position, players in byPosition.items():
            ratings.update(ratePosition(position, players, shares=shares))
        return ratings

    def _computeMvpCandidates(self) -> List[Dict[str, Any]]:
        """Compute the MVP value metric (two-way), a flat z-score blend:
          mvpScore = MVP_PERF_WEIGHT*perfZ + MVP_WPA_WEIGHT*offenseWpaRateZ
                     + MVP_DEF_WPA_WEIGHT*defWpaZ
        where perfZ is the z (pooled-std, vs position mean) of the player's OVERALL
        performance rating — a composite of their offensive AND defensive PRODUCTION
        (seasonOverallPerformanceRating). So defensive production is already in perfZ;
        the only standalone defensive term is the individual defensive clutch WPA
        (defWpaZ, from _computeDefValues). offenseWpaRate is per-snap so game volume
        doesn't inflate it. Both WPA terms are per-player (offense→ball-handler,
        defense→playmaker), so neither clusters the way the old team-shared defensive
        WPA did. Defense is secondary (30% of the perf composite + a small WPA term)
        so offense leads but a two-way / standout defender climbs. Sorted by mvpScore.
        """
        import numpy as np
        from api_response_builders import PlayerResponseBuilder
        from constants import MVP_PERF_WEIGHT, MVP_WPA_WEIGHT, MVP_DEF_WPA_WEIGHT

        def wpaRate(p):
            """Offensive WPA PER GAME.

            ⚠️ THIS WAS PER SNAP, AND IT COST QUARTERBACKS THE AWARD. A snap is logged
            only when a player is involved, so the denominators are wildly different:
            measured on production, a QB logs ~1,233 WPA snaps a season against a
            kicker's ~105 and a receiver's ~290. The QB carries the second-highest RAW
            WPA in the league and the LOWEST per-snap rate (0.119 against the kicker's
            2.67), purely because he is involved in everything.

            Measured over 20 simulated seasons, per-snap gave quarterbacks **1 MVP in
            20** while receivers took 11 — which is exactly how it was reported. Per
            game at this weight splits it QB 8 / WR 8 / RB 3 / TE 1.

            ⚠️ Per game rewards volume, which is the opposite failure, so it is paired
            with a REDUCED `MVP_WPA_WEIGHT` (0.30 -> 0.20). At the old 0.30 per game
            hands QBs 14 of 20 and all but erases receivers; the two changes only make
            sense together.

            ⚠️ It is NOT per-snap-with-a-fudge and it is not a fairness correction to a
            denominator: four other explanations were tested against real data and ruled
            out — QBs logging snaps on run plays (they do not: snaps ≈ attempts + sacks
            + carries), a lower rating ceiling (one season's noise), interception count
            versus rate (moves the ceiling by one point), and star receivers inflating
            their QB (correlation with best-receiver RATING is −0.08).
            """
            # ⚠️ `Player.gamesPlayed` is the live counter (floosball_player:281, bumped
            # per game); `seasonStatsDict['gp']` mirrors it and is what survives a load.
            # Take whichever is populated — a player whose counter has not been stamped
            # yet must not silently score zero.
            games = int(getattr(p, 'gamesPlayed', 0) or 0)
            if games <= 0:
                games = int((getattr(p, 'seasonStatsDict', {}) or {}).get('gp', 0) or 0)
            if games <= 0:
                return 0.0
            return float(getattr(p, 'seasonWpa', 0.0)) / games

        positionGroups = {
            'QB': self.activeQbs,
            'RB': self.activeRbs,
            'WR': self.activeWrs,
            'TE': self.activeTes,
            'K': self.activeKs,
        }
        defValues = self._computeDefValues()

        # First pass: eligible players + per-position rating & offensive-WPA means
        positionData = {}  # position -> (eligible, ratingMean, wpaMean)
        allRatings = []
        allWpas = []
        for position, players in positionGroups.items():
            eligible = [p for p in players
                        if getattr(p, 'seasonOverallPerformanceRating', 0) > 0
                        and hasattr(p, 'team') and p.team != 'Free Agent']
            if len(eligible) < 2:
                continue
            ratings = [p.seasonOverallPerformanceRating for p in eligible]
            wpas = [wpaRate(p) for p in eligible]
            positionData[position] = (eligible, float(np.mean(ratings)), float(np.mean(wpas)))
            allRatings.extend(ratings)
            allWpas.extend(wpas)

        if not allRatings:
            return []

        # Pooled stds across all positions — same yardstick for everyone
        pooledStd = float(np.std(allRatings))
        if pooledStd == 0:
            return []
        pooledWpaStd = float(np.std(allWpas)) or 1.0

        candidates = []
        for position, (eligible, posMean, posWpaMean) in positionData.items():
            for player in eligible:
                # perfZ is the two-way production composite (offense + defense box,
                # via seasonOverallPerformanceRating). offenseScore = that + the
                # offensive clutch WPA. defWpaZ adds the defensive clutch WPA (the
                # only defensive term not already inside perfZ). No box defValue —
                # defensive production lives in perfZ now.
                perfZ = (player.seasonOverallPerformanceRating - posMean) / pooledStd
                wpaZ = (wpaRate(player) - posWpaMean) / pooledWpaStd
                offenseScore = MVP_PERF_WEIGHT * perfZ + MVP_WPA_WEIGHT * wpaZ
                defWpaZ = defValues.get(player.id, {}).get('defWpaZ', 0.0)
                mvpScore = offenseScore + MVP_DEF_WPA_WEIGHT * defWpaZ
                hasTeamObj = hasattr(player.team, 'name')
                candidates.append({
                    'player': player,
                    'name': player.name,
                    'id': player.id,
                    'position': position,
                    'team': player.team.name if hasTeamObj else (player.team if isinstance(player.team, str) else 'FA'),
                    'teamAbbr': getattr(player.team, 'abbr', '') if hasTeamObj else '',
                    'teamColor': getattr(player.team, 'color', '#334155') if hasTeamObj else '#334155',
                    'teamId': player.team.id if hasTeamObj else None,
                    'seasonPerformanceRating': getattr(player, 'seasonOverallPerformanceRating', player.seasonPerformanceRating),
                    'offensivePerformanceRating': player.seasonPerformanceRating,
                    'defensivePerformanceRating': getattr(player, 'seasonDefensivePerformanceRating', 0),
                    'zScore': round(perfZ, 3),            # overall production z (logged by _selectSeasonMVP + frontend)
                    'wpaScore': round(wpaZ, 3),
                    'offenseScore': round(offenseScore, 3),
                    'defValue': round(defWpaZ, 3),        # defensive clutch WPA z (defensive production is in zScore now)
                    'mvpScore': round(mvpScore, 3),
                    'seasonWpa': round(float(getattr(player, 'seasonWpa', 0.0)), 2),
                    'gamesPlayed': getattr(player, 'gamesPlayed', 0),
                    'fantasyPoints': player.seasonStatsDict.get('fantasyPoints', 0),
                    'ratingStars': PlayerResponseBuilder.calculateStarRating(player.playerRating),
                })

        candidates.sort(key=lambda x: x['mvpScore'], reverse=True)
        # Dedup by player id — the active position lists can transiently hold a
        # player twice; keep the (already top-sorted) first occurrence.
        seen, deduped = set(), []
        for c in candidates:
            if c['id'] in seen:
                continue
            seen.add(c['id'])
            deduped.append(c)
        return deduped

    def _computeDefValues(self) -> Dict[int, Dict[str, Any]]:
        """Per-player INDIVIDUAL defensive z-scores, pooled within defensive position
        group (S/LB/CB/DE) using that group's own mean and std. Returns defBoxZ
        (position-weighted box-stat production), defWpaZ (defensive WPA, attributed
        to the playmaker — see floosball_game _attributeWpa, so it doesn't cluster),
        and defValue = defBoxZ + defWpaZ (a standalone total used for the
        defensive-candidate ranking + display). NOTE: the unified MVP no longer
        reads defValue — defensive PRODUCTION lives in seasonOverallPerformanceRating
        (perfZ) and MVP adds only defWpaZ (defensive clutch). Returns {playerId:
        {defValue, defWpaZ, defBoxZ, defGroup, seasonDefWpa, boxScore}}."""
        import numpy as np
        from constants import DEF_BOX_WEIGHTS

        # The roster's offensive players double as the defense (K excluded).
        defenders = []  # (player, group, defWpa, boxScore)
        seenDef = set()
        for players in (self.activeQbs, self.activeRbs, self.activeWrs, self.activeTes):
            for p in players:
                if p.id in seenDef:   # active lists can transiently hold a player twice
                    continue
                dpos = getattr(p, 'defensivePosition', None)
                if dpos is None:
                    continue
                if not (hasattr(p, 'team') and p.team != 'Free Agent'):
                    continue
                if int(getattr(p, 'seasonDefWpaSnaps', 0)) <= 0:
                    continue
                seenDef.add(p.id)
                grp = dpos.name if hasattr(dpos, 'name') else str(dpos)
                defWpa = float(getattr(p, 'seasonDefWpa', 0.0))
                box = (p.seasonStatsDict.get('defense', {}) or {}) if hasattr(p, 'seasonStatsDict') else {}
                w = DEF_BOX_WEIGHTS.get(grp, {})
                boxScore = sum(wt * float(box.get(k, 0) or 0) for k, wt in w.items())
                defenders.append((p, grp, defWpa, boxScore))

        if len(defenders) < 2:
            return {}

        # Z-score WITHIN each defensive group (own mean AND own std). The box-stat
        # scale differs wildly between groups (a DE's sack-weighted score dwarfs a
        # CB's INT-weighted one), so using a cross-group pooled std would collapse
        # every within-group z toward zero and make defense inert. Per-group std
        # gives each group's standout a true ~+2, comparable across groups.
        groupWpaStats, groupBoxStats = {}, {}   # grp -> (mean, std)
        for grp in set(g for _, g, _, _ in defenders):
            ds = [d for _, g, d, _ in defenders if g == grp]
            bs = [b for _, g, _, b in defenders if g == grp]
            groupWpaStats[grp] = (float(np.mean(ds)), float(np.std(ds)) or 1.0)
            groupBoxStats[grp] = (float(np.mean(bs)), float(np.std(bs)) or 1.0)

        out: Dict[int, Dict[str, Any]] = {}
        for p, grp, defWpa, boxScore in defenders:
            wMean, wStd = groupWpaStats[grp]
            bMean, bStd = groupBoxStats[grp]
            defWpaZ = (defWpa - wMean) / wStd
            defBoxZ = (boxScore - bMean) / bStd
            defValue = defBoxZ + defWpaZ   # standalone total (ranking/display); MVP uses defWpaZ + perfZ
            out[p.id] = {
                'defValue': round(defValue, 3),
                'defWpaZ': round(defWpaZ, 3),
                'defBoxZ': round(defBoxZ, 3),
                'defGroup': grp,
                'seasonDefWpa': round(defWpa, 2),
                'boxScore': round(boxScore, 1),
            }
        return out

    def _computeDefensiveCandidates(self) -> List[Dict[str, Any]]:
        """Defensive-value rankings (feed the All-Pro defense slots), sorted by defValue desc."""
        from api_response_builders import PlayerResponseBuilder
        defValues = self._computeDefValues()
        if not defValues:
            return []
        byId = {}
        for players in (self.activeQbs, self.activeRbs, self.activeWrs, self.activeTes):
            for p in players:
                byId[p.id] = p
        out = []
        for pid, dv in defValues.items():
            p = byId.get(pid)
            if p is None:
                continue
            hasTeamObj = hasattr(p.team, 'name')
            out.append({
                'player': p,
                'name': p.name,
                'id': p.id,
                'defGroup': dv['defGroup'],
                'position': p.position.name if hasattr(getattr(p, 'position', None), 'name') else None,
                'team': p.team.name if hasTeamObj else 'FA',
                'teamAbbr': getattr(p.team, 'abbr', '') if hasTeamObj else '',
                'teamColor': getattr(p.team, 'color', '#334155') if hasTeamObj else '#334155',
                'teamId': p.team.id if hasTeamObj else None,
                'defValue': dv['defValue'],
                'defWpaScore': dv['defWpaZ'],
                'defBoxScore': dv['defBoxZ'],
                'seasonDefWpa': dv['seasonDefWpa'],
                'gamesPlayed': getattr(p, 'gamesPlayed', 0),
                'ratingStars': PlayerResponseBuilder.calculateStarRating(p.playerRating),
            })
        out.sort(key=lambda x: x['defValue'], reverse=True)
        seen, deduped = set(), []
        for c in out:
            if c['id'] in seen:
                continue
            seen.add(c['id'])
            deduped.append(c)
        return deduped

    def selectAllDefense(self) -> List[Dict[str, Any]]:
        """Defensive half of the All-Pro team — top defValue per defensive group: S, LB, CB, CB, DE."""
        cands = self._computeDefensiveCandidates()
        chosen, used = [], set()
        for grp, n in [('S', 1), ('LB', 1), ('CB', 2), ('DE', 1)]:
            picks = [c for c in cands if c['defGroup'] == grp and c['id'] not in used][:n]
            for c in picks:
                used.add(c['id'])
                d = dict(c)
                d.pop('player', None)
                chosen.append(d)
        return chosen

    def selectMVP(self) -> Optional[Dict[str, Any]]:
        """Select the MVP — the candidate with the highest z-score."""
        candidates = self._computeMvpCandidates()
        if not candidates:
            return None
        mvp = dict(candidates[0])
        mvp.pop('player', None)
        return mvp

    def getMvpRankings(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get top MVP candidates ranked by z-score for the dashboard."""
        candidates = self._computeMvpCandidates()
        results = []
        for rank, c in enumerate(candidates[:limit], 1):
            entry = dict(c)
            entry.pop('player', None)
            entry['rank'] = rank
            results.append(entry)
        return results

    def getPlayerImpact(self, playerId: int) -> Optional[Dict[str, Any]]:
        """This-season impact tiers for a player's offense and defense, from the
        same pooled-z value metrics that drive MVP / All-Pro (offenseScore vs
        defValue). Returns None if the player isn't an eligible active
        contributor this season (e.g. retired / insufficient snaps)."""
        def _tier(z):
            if z is None:
                return None
            if z >= 1.0:
                return 'Elite'
            if z >= 0.3:
                return 'Strong'
            if z >= -0.3:
                return 'Average'
            return 'Quiet'
        offScore = next((c.get('offenseScore') for c in self._computeMvpCandidates()
                         if c['id'] == playerId), None)
        defVal = (self._computeDefValues().get(playerId) or {}).get('defValue')
        if offScore is None and defVal is None:
            return None
        return {
            'offenseTier': _tier(offScore), 'defenseTier': _tier(defVal),
            'offenseScore': round(offScore, 2) if offScore is not None else None,
            'defenseValue': round(defVal, 2) if defVal is not None else None,
        }

    def conductFreeAgencySimulation(self, freeAgencyOrder: List, currentSeason: int, leagueHighlights: List = None, eventLog: List = None, skipRetirements: bool = False) -> Dict[str, Any]:
        """
        Complete Free Agency Simulation System - replaces original free agency logic from offseason() function
        Multi-round system with GM skill-based evaluation, tier upgrades, and salary cap management
        """
        from random import randint, choice
        import copy
        import datetime
        
        logger.info(f"Starting free agency simulation for season {currentSeason}")
        
        # Create detailed free agency log file
        fa_log_path = f"logs/free_agency_season_{currentSeason}.log"
        try:
            import os
            os.makedirs("logs", exist_ok=True)
            fa_log = open(fa_log_path, 'w')
            fa_log.write(f"=== FREE AGENCY LOG - SEASON {currentSeason} ===\n")
            fa_log.write(f"Start Time: {datetime.datetime.now()}\n\n")
        except Exception as e:
            logger.warning(f"Could not create free agency log file: {e}")
            fa_log = None
        
        def log_fa(message):
            """Helper to log to both logger and file"""
            if fa_log:
                fa_log.write(message + "\n")
                fa_log.flush()
        
        freeAgencyDict = {}
        freeAgencyHistory = {}
        teamsComplete = 0
        
        if leagueHighlights is None:
            leagueHighlights = []
        
        # Log pre-free agency roster state
        log_fa("\n=== PRE-FREE AGENCY ROSTER STATE ===")
        teamManager = self.serviceContainer.getService('team_manager')
        teams = teamManager.teams if teamManager else []
        for team in teams:
            roster_players = [f"{pos}:{p.name if p else 'EMPTY'}" for pos, p in team.rosterDict.items()]
            log_fa(f"{team.name}: {', '.join(roster_players)}")
        
        # NOTE: Contract expirations are already handled in seasonManager._processRosteredPlayerContracts()
        # during offseason Step 2, so we don't need to call _processContractExpirations() here
        
        # Process free agent retirements and generate replacements
        # (skipped when GM Mode handles these in earlier offseason steps)
        if not skipRetirements:
            log_fa("\n=== FREE AGENT RETIREMENTS ===")
            self._processFreeAgentRetirements(currentSeason, leagueHighlights)
            log_fa("\n=== REPLACEMENT PLAYERS GENERATED ===")
            self._generateReplacementPlayers(currentSeason)
        else:
            log_fa("\n=== FA RETIREMENTS/ROOKIES: handled in earlier offseason step ===")
        
        log_fa(f"\n=== FREE AGENT POOL (Total: {len(self.freeAgents)}) ===")
        for player in sorted(self.freeAgents, key=lambda p: (p.position.value, -p.attributes.skillRating)):
            log_fa(f"  {player.position.name:3} - {player.name:30} (Skill: {player.attributes.skillRating:3}, Tier: {player.playerTier.name})")

        # Snapshot full pre-signing pool so REST endpoint can serve it during broadcast replay
        self._freeAgentSnapshot = sorted(
            [{"name": p.name, "position": p.position.name,
              "rating": round(p.playerRating, 1), "tier": p.playerTier.name}
             for p in self.freeAgents],
            key=lambda p: -p["rating"]
        )

        # Prepare free agent lists by position, sorted by skill rating
        freeAgentQbList = [p for p in self.freeAgents if p.position.value == 1]
        freeAgentRbList = [p for p in self.freeAgents if p.position.value == 2]
        freeAgentWrList = [p for p in self.freeAgents if p.position.value == 3]
        freeAgentTeList = [p for p in self.freeAgents if p.position.value == 4]
        freeAgentKList = [p for p in self.freeAgents if p.position.value == 5]
        
        # Sort by skill rating (best first)
        freeAgentQbList.sort(key=lambda p: p.attributes.skillRating, reverse=True)
        freeAgentRbList.sort(key=lambda p: p.attributes.skillRating, reverse=True)
        freeAgentWrList.sort(key=lambda p: p.attributes.skillRating, reverse=True)
        freeAgentTeList.sort(key=lambda p: p.attributes.skillRating, reverse=True)
        freeAgentKList.sort(key=lambda p: p.attributes.skillRating, reverse=True)
        
        # Get teams from service container
        teamManager = self.serviceContainer.getService('team_manager')
        teams = teamManager.teams if teamManager else []

        # Append any team missing from the draft order (short persisted faOrder on
        # resume — see freeAgencyPickGenerator) so every roster gets drafted and
        # the completion loop can actually finish.
        if teams:
            orderIds = {getattr(t, 'id', None) for t in freeAgencyOrder}
            missing = [t for t in teams if getattr(t, 'id', None) not in orderIds]
            if missing:
                logger.warning(
                    f"FA draft order was missing {len(missing)} team(s); appending: "
                    f"{[t.name for t in missing]}"
                )
                freeAgencyOrder = list(freeAgencyOrder) + missing

        if not teams:
            logger.error("No teams available for free agency!")
            return freeAgencyDict
        
        # Initialize team completion status
        for team in teams:
            team.freeAgencyComplete = False
            team._draftFilledSlots = set()

        heldLists = {1: freeAgentQbList, 2: freeAgentRbList, 3: freeAgentWrList,
                     4: freeAgentTeList, 5: freeAgentKList}
        self.releaseHeldWashouts(teams, faLists=heldLists)

        logger.info(f"Free agency starting with {len(self.freeAgents)} free agents and {len(teams)} teams")

        # The DIRECTIVE PHASE that used to run here is gone. It signed the players a
        # team's fans had ranked on the sign_fa ballot before the fill rounds began.
        # Binding fan votes were removed with the autonomous Front Office (gmManager.py
        # is deleted), so `_gmFaDirectives` is now only ever assigned an empty dict and
        # the phase was a no-op loop over nothing.
        freeAgentLists = {
            'qb': freeAgentQbList, 'rb': freeAgentRbList,
            'wr1': freeAgentWrList, 'wr2': freeAgentWrList,
            'te': freeAgentTeList, 'k': freeAgentKList,
        }

        # FILL PHASE: Multi-round fill for remaining open roster spots
        teamsComplete = 0
        roundNum = 0
        maxRounds = 100  # Safety valve to prevent infinite loops

        while teamsComplete < len(freeAgencyOrder):
            teamsComplete = 0  # Reset counter each round - original recounts each iteration!
            roundNum += 1

            if roundNum > maxRounds:
                logger.warning(f"Free agency exceeded {maxRounds} rounds, ending simulation")
                # Mark all remaining teams as complete
                for team in teams:
                    if not team.freeAgencyComplete:
                        openPos = [k for k, v in team.rosterDict.items() if v is None]
                        logger.warning(f"{team.name} forced complete with open positions: {openPos}")
                        team.freeAgencyComplete = True
                break

            for team in freeAgencyOrder:
                # Count teams that are already complete
                if team.freeAgencyComplete:
                    teamsComplete += 1
                    continue

                # Attempt to fill ONE open roster spot
                # Returns True if roster complete, False if not complete (has open positions)
                turnEvents = []
                rosterComplete = self._attemptRosterFill(
                    team, teams, freeAgentQbList, freeAgentRbList, freeAgentWrList,
                    freeAgentTeList, freeAgentKList, freeAgencyDict, leagueHighlights,
                    eventLog=turnEvents
                )
                if eventLog is not None:
                    eventLog.extend(turnEvents)

                if self._draftTeamIsDone(rosterComplete, turnEvents):
                    # Full, and this turn found no move worth making - team is complete
                    teamsComplete += 1
                    team.freeAgencyComplete = True
                    if eventLog is not None:
                        teamAbbr = getattr(team, 'abbr', team.name[:3].upper())
                        eventLog.append({'type': 'team_complete', 'team': team.name, 'teamAbbr': teamAbbr})
        
        self.releaseHeldWashouts(teams, faLists=heldLists, everyone=True)

        # Reset all teams' free agency complete status for next season
        for team in teams:
            team.freeAgencyComplete = False
        
        # Ensure all remaining free agents have team set to 'Free Agent'
        for player in self.freeAgents:
            player.team = 'Free Agent'
        
        # Log post-free agency roster state
        log_fa(f"\n=== POST-FREE AGENCY ROSTER STATE ===")
        log_fa(f"Total rounds: {roundNum}")
        log_fa(f"Total transactions: {len(freeAgencyDict)}\n")
        
        for team in teams:
            roster_players = [f"{pos}:{p.name if p else 'EMPTY'}" for pos, p in team.rosterDict.items()]
            log_fa(f"{team.name}: {', '.join(roster_players)}")
        
        log_fa(f"\n=== REMAINING FREE AGENTS ({len(self.freeAgents)}) ===")
        for player in sorted(self.freeAgents, key=lambda p: (p.position.value, -p.attributes.skillRating)):
            log_fa(f"  {player.position.name:3} - {player.name:30} (Skill: {player.attributes.skillRating:3})")
        
        log_fa(f"\n=== ALL PLAYER TEAM ASSIGNMENTS ===")
        for player in sorted(self.activePlayers, key=lambda p: (p.name)):
            team_name = "FREE AGENT"
            if hasattr(player, 'team'):
                if isinstance(player.team, str):
                    team_name = player.team
                elif hasattr(player.team, 'name'):
                    team_name = player.team.name
                elif isinstance(player.team, int):
                    team_name = f"Team ID {player.team}"
                else:
                    team_name = f"UNKNOWN TYPE: {type(player.team)}"
            log_fa(f"  {player.name:30} -> {team_name}")
        
        # Save free agency history
        freeAgencyHistory[f'offseason {currentSeason}'] = freeAgencyDict
        
        # Close log file
        if fa_log:
            fa_log.write(f"\nEnd Time: {datetime.datetime.now()}\n")
            fa_log.close()
            logger.info(f"Free agency log saved to {fa_log_path}")
        
        logger.info(f"Free agency complete. {len(freeAgencyDict)} transactions made.")
        return freeAgencyHistory

    def freeAgencyPickGenerator(self, freeAgencyOrder: List, currentSeason: int,
                                leagueHighlights: List = None, skipRetirements: bool = False,
                                allowUpgrades: bool = True):
        """Generator that yields one FA event at a time for live broadcasting.

        Yields dicts with 'type' key: 'on_clock', 'pick', 'team_complete'.
        Rosters are mutated in-place as each pick is yielded, so the backend
        state is always current and REST endpoints return accurate data.
        """
        import datetime as _dt

        logger.info(f"Starting live free agency for season {currentSeason}")

        freeAgencyDict = {}
        if leagueHighlights is None:
            leagueHighlights = []

        # Log pre-FA rosters
        fa_log_path = f"logs/free_agency_season_{currentSeason}.log"
        try:
            import os
            os.makedirs("logs", exist_ok=True)
            faLog = open(fa_log_path, 'w')
            faLog.write(f"=== FREE AGENCY LOG - SEASON {currentSeason} ===\n")
            faLog.write(f"Start Time: {_dt.datetime.now()}\n\n")
        except Exception:
            faLog = None

        def logFa(msg):
            if faLog:
                faLog.write(msg + "\n")
                faLog.flush()

        teamManager = self.serviceContainer.getService('team_manager')
        teams = teamManager.teams if teamManager else []

        # The persisted playoff faOrder snapshot is taken at the League
        # Championship round, BEFORE the two Floos Bowl finalists are appended,
        # so on a resume the draft order can be short a couple teams. A team
        # missing from the order would never pick AND would stall the completion
        # loop (teamsComplete could never reach the team count) — append any
        # missing teams so every roster is drafted.
        if teams:
            orderIds = {getattr(t, 'id', None) for t in freeAgencyOrder}
            missing = [t for t in teams if getattr(t, 'id', None) not in orderIds]
            if missing:
                logger.warning(
                    f"FA draft order was missing {len(missing)} team(s); appending: "
                    f"{[t.name for t in missing]}"
                )
                freeAgencyOrder = list(freeAgencyOrder) + missing

        logFa("=== PRE-FREE AGENCY ROSTER STATE ===")
        for team in teams:
            rosterPlayers = [f"{pos}:{p.name if p else 'EMPTY'}" for pos, p in team.rosterDict.items()]
            logFa(f"{team.name}: {', '.join(rosterPlayers)}")

        if not skipRetirements:
            self._processFreeAgentRetirements(currentSeason, leagueHighlights)
            self._generateReplacementPlayers(currentSeason)

        logFa(f"\n=== FREE AGENT POOL (Total: {len(self.freeAgents)}) ===")
        for player in sorted(self.freeAgents, key=lambda p: (p.position.value, -p.attributes.skillRating)):
            logFa(f"  {player.position.name:3} - {player.name:30} (Skill: {player.attributes.skillRating:3})")

        # Prepare position-sorted FA lists. Sort by overall playerRating (the
        # rating users see in the FA pool stars) — sorting by skillRating
        # alone would pick offensively-strong players over higher-overall
        # two-way ones, mismatching the "best player available" expectation.
        def _faSort(plist):
            return sorted(plist, key=lambda p: getattr(p, 'playerRating', p.attributes.skillRating), reverse=True)
        freeAgentQbList = _faSort([p for p in self.freeAgents if p.position.value == 1])
        freeAgentRbList = _faSort([p for p in self.freeAgents if p.position.value == 2])
        freeAgentWrList = _faSort([p for p in self.freeAgents if p.position.value == 3])
        freeAgentTeList = _faSort([p for p in self.freeAgents if p.position.value == 4])
        freeAgentKList = _faSort([p for p in self.freeAgents if p.position.value == 5])

        if not teams:
            logger.error("No teams available for free agency!")
            return

        for team in teams:
            # ⚠️ A FULL ROSTER STILL GETS TURNS (owner, 2026-11-01: "a team should be able
            # to cut a roster player (that wasnt just signed that offseason) to sign a
            # better player"). A team that started the draft full used to be marked done
            # here and never reached `_upgradeCandidates`, so the only teams that could
            # upgrade were ones still filling a hole, and a rich team with a full roster
            # sat on its Treasury while a 90-rated free agent went unsigned. A team is done
            # once its roster is full and a turn makes no move (`_draftTeamIsDone`).
            # After the free agency market (`allowUpgrades=False`) the draft only fills the
            # holes the market left, so a full roster is done before it starts.
            team.freeAgencyComplete = (not allowUpgrades) and self._rosterIsFull(team)
            # ⚠️ CLEARED PER DRAFT. It lives on the Team, which outlives the offseason, so
            # leaving it would make every slot filled in season N permanently un-upgradable.
            team._draftFilledSlots = set()

        # A held washout whose slot was filled before the draft (the free agency market, a
        # trade) has nothing left to be the fallback for: release him into the pool now.
        heldLists = {1: freeAgentQbList, 2: freeAgentRbList, 3: freeAgentWrList,
                     4: freeAgentTeList, 5: freeAgentKList}

        def _releaseEvents(rels):
            byName = {t.name: t for t in teams}
            for rel in rels:
                t = byName.get(rel['fromTeam'])
                yield {'type': 'prospect_release', 'team': rel['fromTeam'],
                       'teamAbbr': getattr(t, 'abbr', rel['fromTeam'][:3].upper()),
                       'playerId': rel['playerId'], 'player': rel['name'],
                       'position': rel['position'], 'rating': rel['rating']}

        yield from _releaseEvents(self.releaseHeldWashouts(teams, faLists=heldLists))

        # Build directive queues per team (ordered list of target player IDs)
        freeAgentLists = {
            'qb': freeAgentQbList, 'rb': freeAgentRbList,
            'wr1': freeAgentWrList, 'wr2': freeAgentWrList,
            'te': freeAgentTeList, 'k': freeAgentKList,
        }
        # Per-team directive queues (fan sign_fa ballot targets) are gone with the
        # binding-vote system — see the note in conductFreeAgencySimulation.
        teamDirectiveQueues = {}

        # --- DRAFT ROUNDS: one pick per team per round ---
        teamsComplete = 0
        roundNum = 0
        maxRounds = 100

        # Completion keys off freeAgencyOrder (the collection actually iterated),
        # NOT len(teams) — otherwise an order short any teams can never satisfy
        # the exit condition and spins straight to the safety valve.
        while teamsComplete < len(freeAgencyOrder):
            teamsComplete = 0
            roundNum += 1
            if roundNum > maxRounds:
                logger.warning(f"Free agency exceeded {maxRounds} rounds, ending")
                for team in teams:
                    if not team.freeAgencyComplete:
                        openPos = [k for k, v in team.rosterDict.items()
                                   if v is None and k in ('qb', 'rb', 'wr1', 'wr2', 'te', 'k')]
                        if openPos:
                            logger.error(
                                f"FA draft force-ended with {team.name} still missing {openPos} "
                                f"— a roster slot was left empty"
                            )
                        team.freeAgencyComplete = True
                break

            for team in freeAgencyOrder:
                if team.freeAgencyComplete:
                    teamsComplete += 1
                    continue

                teamAbbr = getattr(team, 'abbr', team.name[:3].upper())

                # A team with an open slot is on the clock before it picks. A full team only
                # goes on the clock if it makes an upgrade: every on_clock waits out the live
                # pick delay, and a full roster passing is not a pick worth showing.
                startsFull = self._rosterIsFull(team)
                if not startsFull:
                    yield {'type': 'on_clock', 'team': team.name, 'teamAbbr': teamAbbr}

                # Priority order: walk fan directives (which may interleave FA
                # and prospect IDs). Fan-ranked #1 prospects were already
                # promoted in the pre-draft pass; any remaining prospect in
                # the queue is a fall-through pick (Rule 2 — their higher-
                # ranked FAs ahead of them are gone or no longer eligible).
                directivePick = False
                # The fan-directive pass (sign_fa ballot targets, incl. the
                # prospect fall-through promotion) used to run here. Binding fan
                # votes are gone with the autonomous Front Office, so the queue was
                # always empty and the whole pass unreachable. directivePick stays
                # False, so every team now goes straight to best-available below.
                if not directivePick:
                    # Rule 3 — no fan directive matched. Sign or promote the
                    # best player available across FAs and prospects (handled
                    # inside _attemptRosterFill). Auto-promote no longer
                    # fires preemptively at a fixed rating floor — a prospect
                    # only gets the slot if they're literally the highest-
                    # rated option on the board.
                    pickEvents = []
                    rosterComplete = self._attemptRosterFill(
                        team, teams, freeAgentQbList, freeAgentRbList, freeAgentWrList,
                        freeAgentTeList, freeAgentKList, freeAgencyDict, leagueHighlights,
                        eventLog=pickEvents, allowUpgrades=allowUpgrades,
                    )
                    if startsFull and self._turnMadeAMove(pickEvents):
                        yield {'type': 'on_clock', 'team': team.name, 'teamAbbr': teamAbbr}

                    for ev in pickEvents:
                        # Log path mirrors the directive walk so the FA log
                        # remains a complete record of every roster move.
                        if ev.get('isPromotion'):
                            logFa(f"  PROSPECT PROMOTED (best available): {team.name} promotes {ev['player']} at {ev.get('slot', '?')}")
                        else:
                            logFa(f"  BEST AVAILABLE: {team.name} signs {ev['player']} at {ev.get('slot', '?')}")
                        yield ev

                    # Last resort: the team has open slots but _attemptRosterFill
                    # signed NOTHING (no pick events) — the pool is genuinely empty
                    # at every open position. Generate a replacement FA into the
                    # working lists and retry so the draft can never leave a hole.
                    # (rosterComplete=False alone is the normal mid-draft state —
                    # only a turn that signed nobody means nothing was signable.
                    # Promotions don't count: they no longer use the pick, so a
                    # turn can promote a prospect and still find no free agent.)
                    signedAny = any(not ev.get('isPromotion') for ev in pickEvents)
                    if not rosterComplete and not signedAny:
                        slotToPos = {'qb': 1, 'rb': 2, 'wr1': 3, 'wr2': 3, 'te': 4, 'k': 5}
                        posToList = {1: freeAgentQbList, 2: freeAgentRbList, 3: freeAgentWrList,
                                     4: freeAgentTeList, 5: freeAgentKList}
                        openSlots = [k for k, v in team.rosterDict.items()
                                     if v is None and k in slotToPos]
                        generatedAny = False
                        for slot in openSlots:
                            pv = slotToPos[slot]
                            newP = self.generateLastResortFreeAgent(pv)
                            if newP:
                                posToList[pv].insert(0, newP)  # into the draft's working list
                                generatedAny = True
                        if generatedAny:
                            retryEvents = []
                            rosterComplete = self._attemptRosterFill(
                                team, teams, freeAgentQbList, freeAgentRbList, freeAgentWrList,
                                freeAgentTeList, freeAgentKList, freeAgencyDict, leagueHighlights,
                                eventLog=retryEvents, allowUpgrades=allowUpgrades,
                            )
                            for ev in retryEvents:
                                logFa(f"  LAST-RESORT SIGN: {team.name} signs {ev['player']} at {ev.get('slot', '?')}")
                                yield ev

                    if self._draftTeamIsDone(rosterComplete, pickEvents) or (
                            not allowUpgrades and rosterComplete):
                        teamsComplete += 1
                        team.freeAgencyComplete = True
                        yield {'type': 'team_complete', 'team': team.name, 'teamAbbr': teamAbbr}

        # The draft is over: a held washout still in a pipeline (his team never reached a
        # turn that needed him) washes out now, before training and the next trade pass.
        yield from _releaseEvents(self.releaseHeldWashouts(teams, faLists=heldLists, everyone=True))

        # Cleanup — keep freeAgencyComplete=True so REST endpoint reports draftComplete correctly
        for player in self.freeAgents:
            player.team = 'Free Agent'

        logFa(f"\n=== POST-FREE AGENCY ROSTER STATE ===")
        logFa(f"Total rounds: {roundNum}")
        for team in teams:
            rosterPlayers = [f"{pos}:{p.name if p else 'EMPTY'}" for pos, p in team.rosterDict.items()]
            logFa(f"{team.name}: {', '.join(rosterPlayers)}")
        if faLog:
            faLog.write(f"\nEnd Time: {_dt.datetime.now()}\n")
            faLog.close()
            logger.info(f"Free agency log saved to {fa_log_path}")

        logger.info(f"Live free agency complete. {len(freeAgencyDict)} transactions made.")

    def _processContractExpirations(self) -> None:
        """Move players with expired contracts to free agency"""
        expiredPlayers = []
        
        # Get all teams to check rosters
        teamManager = self.serviceContainer.getService('team_manager')
        teams = teamManager.teams if teamManager else []
        
        # Build set of all players currently on rosters
        rostered_player_ids = set()
        for team in teams:
            for pos, player in team.rosterDict.items():
                if player is not None:
                    rostered_player_ids.add(player.id)
        
        for player in self.activePlayers:
            if hasattr(player, 'termRemaining') and player.termRemaining <= 0:
                # Only add to free agency if NOT currently on a roster
                if player.id not in rostered_player_ids:
                    expiredPlayers.append(player)
                else:
                    logger.warning(f"Player {player.name} has expired contract but is on a roster - skipping FA add")
        
        for player in expiredPlayers:
            # Free agents stay in activePlayers and position lists
            player.team = 'Free Agent'
            player.freeAgentYears = 0  # Start at 0 when first becoming a free agent
            if player not in self.freeAgents:
                self.freeAgents.append(player)
            
        logger.info(f"Moved {len(expiredPlayers)} players with expired contracts to free agency")
    
    def _processFreeAgentRetirements(self, currentSeason: int, leagueHighlights: List,
                                     preIncrement: bool = False) -> None:
        """Process retirements of long-term free agents.

        preIncrement=True: caller runs BEFORE the offseason free-agent-years
        increment (i.e. at week GM_ACTIVE_WEEK), so tenure is evaluated as
        freeAgentYears + 1 to match the post-increment eligibility the offseason
        path used. This lets the FA pool be finalized by week 22 (retirees removed
        up front) so the supply check + FA ballots see the real pool.
        """
        retirements = []
        bump = 1 if preIncrement else 0

        for player in self.freeAgents[:]:  # Use slice copy for safe iteration
            freeAgentYears = getattr(player, 'freeAgentYears', 0) + bump

            if freeAgentYears >= 3:
                # Base retirement chance by tier
                baseTierChance = 0
                if player.playerTier.value == 1:  # TierD
                    baseTierChance = 0.65
                elif player.playerTier.value == 2:  # TierC  
                    baseTierChance = 0.40
                elif player.playerTier.value == 3:  # TierB
                    baseTierChance = 0.25
                elif player.playerTier.value == 4:  # TierA
                    baseTierChance = 0.15
                elif player.playerTier.value == 5:  # TierS
                    baseTierChance = 0.05
                
                # Increase chance based on years as free agent (after year 3)
                # Add 15% per year after year 3, making long-term free agents retire faster
                yearsMultiplier = (freeAgentYears - 2) * 0.15  # Year 3: +0.15, Year 4: +0.30, Year 5: +0.45, etc.
                retirementChance = min(0.95, baseTierChance + yearsMultiplier)  # Cap at 95%
                
                from random import random
                if random() < retirementChance:
                    retirements.append(player)
                    self.retirePlayer(player)
                    leagueHighlights.insert(0, {
                        'event': {'text': f'{player.name} has retired from football'}
                    })
        
        # ⚠️ THE NAME COMES BACK, AND *HOW* DEPENDS ON WHETHER HE EVER PLAYED. This path
        # is the one retirement route that never recycled at all — free agents are the bulk
        # of retirements on a mature league, and measured over 49 simulated seasons **1,014
        # free-agent retirements burned a name against 676 released back** from rostered
        # ones, ~7 lost a season until the pool hits zero and roster slots start going
        # unfilled.
        #
        # ⚠️ BUT A MAN WHO NEVER PLAYED MUST NOT MINT A JUNIOR. The ladder says a footballer
        # came before; a free agent who sat in the pool until he retired had no career for a
        # son to follow, so inventing "X Jr." invents a father nobody saw. His BASE name
        # goes straight back, immediately available — the same rule, and the same reasoning,
        # as `_removeFromPool` uses for a culled player.
        #
        # ⚠️ `seasonsPlayed` CANNOT ANSWER THIS. `_handlePlayerSeasonProgression` increments
        # it for every active non-prospect INCLUDING an unsigned free agent, so a washout
        # accrues a "season" for every year he sits there — the exact trap that made the
        # cull's first predicate remove nobody. `_playersWithARecord` asks for a real mark
        # (a game line, a season with games played, or a card somebody owns) and is the ONE
        # definition of that question; it is batched here rather than queried per player,
        # and it fails CLOSED, which errs toward the ladder.
        if retirements:
            played = self._playersWithARecord([p.id for p in retirements
                                               if getattr(p, 'id', None) is not None])
            laddered = based = 0
            for player in retirements:
                name = getattr(player, 'name', None)
                if not name:
                    continue
                if getattr(player, 'id', None) in played:
                    self.recycleRetiredName(name, currentSeason)
                    laddered += 1
                else:
                    if name not in self.unusedNames:
                        self.unusedNames.append(name)
                    based += 1
            logger.info(f"Free-agent names returned: {laddered} advanced the ladder "
                        f"(they played), {based} went straight back as the base name "
                        f"(never rostered)")

        logger.info(f"Free agent retirements: {len(retirements)} players retired")
    
    def _generateReplacementPlayers(self, currentSeason: int) -> None:
        """Generate replacement players for those who retired
        
        Ensures minimum of 3 new players per offseason, with balanced position distribution.
        Uses dual-seed system to create variety in physical and mental abilities.
        """
        import numpy as np
        from random import randint, choice
        
        # Get number of teams to calculate minimum players needed
        teamManager = self.serviceContainer.getService('team_manager')
        numTeams = len(teamManager.teams) if teamManager else 8
        
        numRetired = len(self.newlyRetiredPlayers)
        minNewPlayers = 3  # Reduced to prevent player pool bloat
        
        # Determine how many players to generate
        numOfPlayers = max(numRetired, minNewPlayers)
        
        # Generate physical and mental seeds separately for variety
        # Using mean 78 and higher stdDev for more realistic distribution
        # Tighter distribution so the league has fewer extreme stars
        # and fewer scrubs — compresses the rating gap that drives the
        # "dominant team" problem. stdDev was 10 → 7. Most seeds now
        # fall in 71-85 (one stdDev band) instead of 68-88, so the
        # league talent ceiling drops without erasing top players.
        meanPlayerSkill = 78
        stdDevPlayerSkill = 7
        physicalSeeds = np.random.normal(meanPlayerSkill, stdDevPlayerSkill, numOfPlayers)
        physicalSeeds = np.clip(physicalSeeds, 60, 100).tolist()
        mentalSeeds = np.random.normal(meanPlayerSkill, stdDevPlayerSkill, numOfPlayers)
        mentalSeeds = np.clip(mentalSeeds, 60, 100).tolist()
        
        # Find the next available player ID
        nextPlayerId = max([p.id for p in self.activePlayers], default=0) + 1
        
        # First: Create replacement players for retired players (matching positions)
        positionCounts = {'QB': 0, 'RB': 0, 'WR': 0, 'TE': 0, 'K': 0}
        for i, retiredPlayer in enumerate(self.newlyRetiredPlayers):
            if physicalSeeds and mentalSeeds:
                # Pop random seeds from both lists
                physIdx = randint(0, len(physicalSeeds) - 1)
                physicalSeed = int(physicalSeeds.pop(physIdx))
                # Pop from same index if possible, otherwise random
                mentIdx = min(physIdx, len(mentalSeeds) - 1) if physIdx < len(mentalSeeds) else randint(0, len(mentalSeeds) - 1)
                mentalSeed = int(mentalSeeds.pop(mentIdx))
                
                newPlayer = self.createPlayer(retiredPlayer.position, physicalSeed, mentalSeed)
                if newPlayer:
                    newPlayer.id = nextPlayerId
                    nextPlayerId += 1
                    newPlayer.team = 'Free Agent'
                    newPlayer.freeAgentYears = 0
                    # Note: Contract terms set after tier assignment
                    # Add to free agents list
                    self.freeAgents.append(newPlayer)
                    # Add to active players and position lists (free agents are active)
                    if newPlayer not in self.activePlayers:
                        self.activePlayers.append(newPlayer)
                    self.addToPositionList(newPlayer)
                    # Track position counts
                    if retiredPlayer.position.value == 1:
                        positionCounts['QB'] += 1
                    elif retiredPlayer.position.value == 2:
                        positionCounts['RB'] += 1
                    elif retiredPlayer.position.value == 3:
                        positionCounts['WR'] += 1
                    elif retiredPlayer.position.value == 4:
                        positionCounts['TE'] += 1
                    elif retiredPlayer.position.value == 5:
                        positionCounts['K'] += 1
        
        # Second: Create additional players if needed to meet minimum
        # Use balanced distribution to ensure enough at each position
        if minNewPlayers > numRetired:
            additionalPlayers = minNewPlayers - numRetired
            
            # Calculate how many we need at each position to maintain balance
            # Each team needs: 1 QB, 1 RB, 2 WR, 1 TE, 1 K
            # We use a weighted distribution: QB=1, RB=1, WR=2, TE=1, K=1 (total weight=6)
            positionWeights = {
                FloosPlayer.Position.QB: 1,
                FloosPlayer.Position.RB: 1, 
                FloosPlayer.Position.WR: 2,  # WR has 2x weight since teams need 2
                FloosPlayer.Position.TE: 1,
                FloosPlayer.Position.K: 1
            }
            
            # Create weighted position list for selection
            weightedPosList = []
            for pos, weight in positionWeights.items():
                weightedPosList.extend([pos] * weight)
            
            for x in range(additionalPlayers):
                if physicalSeeds and mentalSeeds:
                    # Pop random seeds from both lists
                    physIdx = randint(0, len(physicalSeeds) - 1)
                    physicalSeed = int(physicalSeeds.pop(physIdx))
                    mentIdx = min(physIdx, len(mentalSeeds) - 1) if physIdx < len(mentalSeeds) else randint(0, len(mentalSeeds) - 1)
                    mentalSeed = int(mentalSeeds.pop(mentIdx))
                    
                    randomPos = weightedPosList[randint(0, len(weightedPosList) - 1)]
                    newPlayer = self.createPlayer(randomPos, physicalSeed, mentalSeed)
                    if newPlayer:
                        newPlayer.id = nextPlayerId
                        nextPlayerId += 1
                        newPlayer.team = 'Free Agent'
                        newPlayer.freeAgentYears = 0
                        # Note: Contract terms set after tier assignment
                        # Add to free agents list
                        self.freeAgents.append(newPlayer)
                        # Add to active players and position lists
                        if newPlayer not in self.activePlayers:
                            self.activePlayers.append(newPlayer)
                        self.addToPositionList(newPlayer)
        
        # Assign correct tiers to all newly created players based on their ratings
        self.sortPlayersByPosition()
        
        # Count high-tier players for logging (after tiers are assigned)
        highTierCount = sum(1 for p in self.freeAgents[-numOfPlayers:] if p.playerTier.name in ['TierA', 'TierS'])
        logger.info(f"Generated {numOfPlayers} replacement players ({numRetired} retired, {max(0, minNewPlayers - numRetired)} additional, {highTierCount} tier A/S)")

    def generateLastResortFreeAgent(self, posValue: int):
        """Create a single signable free agent at a position, fully initialized
        (tier + added to the FA/active/position pools). Last-resort safety used
        by the live FA draft when a team is on the clock with an open slot and
        the pool at that position is genuinely empty — guarantees the draft can
        never leave a roster hole. Returns the new player (or None on failure)."""
        import numpy as np
        try:
            pos = FloosPlayer.Position(posValue)
        except Exception:
            return None
        phys = int(np.clip(np.random.normal(78, 7), 60, 100))
        ment = int(np.clip(np.random.normal(78, 7), 60, 100))
        newPlayer = self.createPlayer(pos, phys, ment)
        if not newPlayer:
            return None
        newPlayer.id = max([p.id for p in self.activePlayers], default=0) + 1
        newPlayer.team = 'Free Agent'
        newPlayer.freeAgentYears = 0
        # Signs for the minimum salary (docs/TREASURY_PAYROLL_PLAN.md §5, G6): the league
        # baseline always covers it, so a generated stopgap can never be unaffordable.
        newPlayer._minimumSalary = True
        self.freeAgents.append(newPlayer)
        if newPlayer not in self.activePlayers:
            self.activePlayers.append(newPlayer)
        self.addToPositionList(newPlayer)
        # Assigns playerTier (needed by the pick event) + a default contract.
        self.sortPlayersByPosition()
        logger.warning(
            f"FA draft last-resort: generated {newPlayer.name} ({pos.name}) — "
            f"the {pos.name} pool was empty for a team on the clock"
        )
        return newPlayer

    def washOutUndrafted(self, undrafted: List, numTeams: int) -> dict:
        """The draft's leftovers (docs/PROSPECT_UNCERTAINTY_PLAN.md 3.5, owner 2026-10-30).

        ⚠️ ONLY THE SURPLUS WASHES OUT. Before anyone is removed, each position keeps as
        many undrafted players as it needs to stay at the supply floor (the post-draft
        `positionSupplyDeficits`, the drafted class counted), best by public consensus
        first, as free agents. Kickers are why: the lowest position value on every board
        means most of the undrafted would be kickers, and washing them all out would leave
        the floor generating fresh ones, each with a new name.

        The rest are removed like the pool cull removes a never-rostered player
        (`_removeUnsignedPlayer`: name back to the pool, dependent rows cleared). They
        never played and never had a card, so there is nothing of theirs to orphan, and
        `_playersWithARecord` still guards it (fail closed: anyone it cannot clear is kept).

        Returns {'kept': [ids], 'washedOut': [names]}.
        """
        deficits = self.positionSupplyDeficits(numTeams, countProspects=True)
        for rookie in undrafted:
            rookie.is_upcoming_rookie = False
            rookie.is_undrafted = True
            rookie.team = 'Free Agent'
            rookie.freeAgentYears = 0

        def _consensus(p):
            try:
                return float(p.projectionFor(0.0)[0])
            except Exception:
                return float(getattr(p, 'playerRating', 0) or 0)

        keep, drop = [], []
        byPos = {}
        for r in undrafted:
            byPos.setdefault(getattr(r, 'position', None), []).append(r)
        for pos, group in byPos.items():
            group.sort(key=lambda p: -_consensus(p))
            # ⚠️ EVERY UNDRAFTED KICKER IS A FREE AGENT (owner, 2026-11-20). No pick takes a
            # kicker while any other rookie is left (`chooseRookiePick`), so the whole
            # kicker class goes undrafted; washing it out would leave no young kickers
            # entering the league. They go straight into the FA draft instead, and the
            # pool cull handles any nobody signs.
            if pos == FloosPlayer.Position.K:
                keep += group
                continue
            need = max(0, int(deficits.get(pos, 0)))
            keep += group[:need]
            drop += group[need:]
        marked = self._playersWithARecord([p.id for p in drop if getattr(p, 'id', None)]) if drop else set()
        washedOut = []
        for r in drop:
            if getattr(r, 'id', None) in marked:
                keep.append(r)
                continue
            washedOut.append(r.name)
            self._removeUnsignedPlayer(r)
        for r in keep:
            if r not in self.freeAgents:
                self.freeAgents.append(r)
            if r not in self.activePlayers:
                self.activePlayers.append(r)
            self.addToPositionList(r)
        return {'kept': [r.id for r in keep], 'washedOut': washedOut}

    def positionSupplyDeficits(self, numTeams: int, buffer: int = None,
                               countProspects: bool = False, withSupply: bool = False):
        """{Position: how many short} of the supply floor. The counting rule
        `ensurePositionSupply` generates against; see it for what counts as supply.
        `withSupply` also returns the counted supply, as (deficits, supply)."""
        from constants import ROSTER_SUPPLY_BUFFER_PER_POSITION
        if buffer is None:
            buffer = ROSTER_SUPPLY_BUFFER_PER_POSITION
        slotsPerPosition = {
            FloosPlayer.Position.QB: 1,
            FloosPlayer.Position.RB: 1,
            FloosPlayer.Position.WR: 2,
            FloosPlayer.Position.TE: 1,
            FloosPlayer.Position.K: 1,
        }
        supply = {pos: 0 for pos in slotsPerPosition}
        for p in self.activePlayers:
            if getattr(p, 'willRetire', False):
                continue
            if getattr(p, 'is_upcoming_rookie', False):
                continue
            if getattr(p, 'is_prospect', False) and not countProspects:
                continue
            pos = getattr(p, 'position', None)
            if pos in supply:
                supply[pos] += 1
        deficits = {}
        for pos, perTeam in slotsPerPosition.items():
            short = numTeams * perTeam + buffer - supply[pos]
            if short > 0:
                deficits[pos] = short
        return (deficits, supply) if withSupply else deficits

    def ensurePositionSupply(self, numTeams: int, buffer: int = None,
                             countProspects: bool = False) -> dict:
        """Guarantee enough living players AT EACH POSITION to fill every roster
        slot, generating only the per-position deficit into the free-agent pool.

        Supply = genuinely DRAFTABLE players by position: rostered + free agents.
        Excludes retiring players (`willRetire`), already-retired players, AND
        prospects / the upcoming rookie class (`is_prospect`) — prospects are
        locked to their drafting team and can't fill another team's vacancy, so
        counting them overstated availability. Demand = numTeams × slots-at-
        position (WR is ×2) plus a cushion (ROSTER_SUPPLY_BUFFER_PER_POSITION).

        No-op in the normal case (the pool is far deeper than demand); only a
        genuinely thinned position triggers generation. Idempotent: already-
        generated FAs count toward supply, so re-running only fills what's still
        short. Returns {positionName: countGenerated} for the positions topped up.
        """
        import numpy as np
        from random import randint
        from constants import ROSTER_SUPPLY_BUFFER_PER_POSITION
        if buffer is None:
            buffer = ROSTER_SUPPLY_BUFFER_PER_POSITION

        slotsPerPosition = {
            FloosPlayer.Position.QB: 1,
            FloosPlayer.Position.RB: 1,
            FloosPlayer.Position.WR: 2,
            FloosPlayer.Position.TE: 1,
            FloosPlayer.Position.K: 1,
        }

        # Draftable supply by position (positionSupplyDeficits, the one counting rule,
        # shared with the draft's wash-out). Excludes:
        #  - retiring players (`willRetire`) — gone in the offseason;
        #  - prospects / the upcoming rookie class (`is_prospect`) — each is
        #    LOCKED to its drafting team (only that team can promote it), so a
        #    prospect does nothing for another team's vacancy. Counting them
        #    overstated availability and let the FA pool come up short, forcing
        #    the draft's last-resort generation.
        # ⚠️ `countProspects` IS FOR THE CHECK AFTER THE ROOKIE DRAFT (owner, 2026-10-02):
        # generation only covers what the drafted class still leaves short. A prospect
        # fills only his own club's hole, so a hole elsewhere at that position can still
        # come up empty; the FA draft's last-resort generation covers exactly that case,
        # which keeps generation to a genuine shortage either way.
        deficits, supply = self.positionSupplyDeficits(numTeams, buffer, countProspects,
                                                       withSupply=True)

        # SUPPLY_DEBUG: show what the floor actually sees. Set the env var to
        # diagnose over-generation (the counted pool vs the real one).
        if os.environ.get('SUPPLY_DEBUG'):
            rostered = sum(1 for p in self.activePlayers if getattr(p, 'team', None)
                           not in (None, '', 'Free Agent'))
            retiring = sum(1 for p in self.activePlayers if getattr(p, 'willRetire', False))
            logger.info(
                f"  SUPPLY_DEBUG activePlayers={len(self.activePlayers)} "
                f"freeAgentsList={len(getattr(self, 'freeAgents', []))} "
                f"rosteredInActive={rostered} retiringFlagged={retiring}")
            logger.info(
                "  SUPPLY_DEBUG counted supply: "
                + ", ".join(f"{p.name}={supply[p]}/{numTeams*slotsPerPosition[p]+buffer}"
                            for p in slotsPerPosition))

        if not deficits:
            return {}

        # Generate the shortfall as free agents (same seed/createPlayer idiom as
        # _generateReplacementPlayers so the new players are valid, signable FAs).
        total = sum(deficits.values())
        meanPlayerSkill, stdDevPlayerSkill = 78, 7
        physicalSeeds = np.clip(np.random.normal(meanPlayerSkill, stdDevPlayerSkill, total), 60, 100).tolist()
        mentalSeeds = np.clip(np.random.normal(meanPlayerSkill, stdDevPlayerSkill, total), 60, 100).tolist()
        nextPlayerId = max([p.id for p in self.activePlayers], default=0) + 1

        generated = {}
        failed = {}
        newPlayers = []
        for pos, count in deficits.items():
            for _ in range(count):
                physicalSeed = int(physicalSeeds.pop()) if physicalSeeds else meanPlayerSkill
                mentalSeed = int(mentalSeeds.pop()) if mentalSeeds else meanPlayerSkill
                newPlayer = self.createPlayer(pos, physicalSeed, mentalSeed)
                if not newPlayer:
                    # ⚠️ DO NOT SWALLOW THIS. `createPlayer` returns None when the name
                    # pool is dry, and a bare `continue` meant the floor reported what it
                    # MANAGED to make and never what it FAILED to — measured on a
                    # 49-season database, `generated {'TE': 1}` against a deficit of 11 TE
                    # and 5 K, logged as a success. The FA draft then had nobody to sign,
                    # six teams finished without a tight end, and their games could not be
                    # played at all. A supply floor that cannot meet its floor is the one
                    # thing this method must never be quiet about.
                    failed[pos.name] = failed.get(pos.name, 0) + 1
                    continue
                newPlayer.id = nextPlayerId
                nextPlayerId += 1
                newPlayer.team = 'Free Agent'
                newPlayer.freeAgentYears = 0
                newPlayers.append(newPlayer)
                self.freeAgents.append(newPlayer)
                if newPlayer not in self.activePlayers:
                    self.activePlayers.append(newPlayer)
                self.addToPositionList(newPlayer)
                generated[pos.name] = generated.get(pos.name, 0) + 1

        # ⚠️ GUARANTEE THE CLASS HAS A TOP END. The class size is the retirement count
        # (8.6 a season measured), and at the generator's 8.6% rate for an 85+ that is
        # one every 1.4 seasons and one 90+ every five — which is why the league's 85+
        # population fell 47 -> 22 over five simulated seasons while every replacement
        # arrived on schedule. Raising the class size is not available: rosters are
        # fixed and this method fills a deficit.
        #
        # ⚠️ THE BLUE CHIP REPLACES, IT NEVER ADDS. Adding a player would push the pool
        # past its target depth, and a player above target is one nobody signs — they
        # sit until they retire. Swapping keeps intake exactly equal to attrition.
        self._promoteBlueChip(newPlayers)

        # Assign tiers/contracts to the new free agents.
        self.sortPlayersByPosition()
        if generated:
            logger.info(
                f"Roster supply top-up: generated {generated} "
                f"(supply was {{ {', '.join(f'{k.name}:{v}' for k, v in supply.items())} }}, "
                f"{numTeams} teams, buffer {buffer})"
            )
        if failed:
            # ⚠️ ERROR, not warning. Every roster slot the league cannot fill becomes a
            # team that cannot field a side, and every game it is scheduled for is lost.
            logger.error(
                f"ROSTER SUPPLY FLOOR COULD NOT BE MET: short by {failed} "
                f"(deficit was {{ {', '.join(f'{k.name}:{v}' for k, v in deficits.items())} }}). "
                f"createPlayer returned nothing — the name pool is almost certainly "
                f"exhausted. Teams at these positions will have empty roster slots and "
                f"their games will fail to simulate."
            )
        return generated

    def injectFreeAgentClass(self, count: int = None, targetPosition=None) -> dict:
        """Add a class of new players to the free-agent pool, on a schedule.

        Independent of `ensurePositionSupply`, which is a FLOOR: it generates only the
        shortfall against fixed demand and therefore produces nothing at all until
        somebody retires. In a young league that is zero new players a season, forever —
        prod has run four seasons and created none beyond its initial buffer.

        ⚠️ THE TWO COEXIST AND MUST NOT BE MERGED. This is the faucet and the supply
        floor is the safety net: with a class arriving each season the floor sees a pool
        already above target and correctly generates nothing, but it still catches a
        position genuinely stripped by a bad run of retirements.

        ⚠️ Positions are drawn WEIGHTED BY ROSTER SLOTS, not uniformly. WR is two slots
        of every six, so a uniform draw starves it by half against demand and a league
        would drift toward carrying spare kickers and no receivers.

        The class runs through the blue-chip guarantee, which is the point: a scheduled
        class is what lets that guarantee actually fire every season.
        """
        import numpy as np
        from constants import FA_INJECTION_ENABLED, FA_INJECTION_PER_SEASON
        if count is None:
            count = FA_INJECTION_PER_SEASON
        if not FA_INJECTION_ENABLED or count <= 0:
            return {}

        slotsPerPosition = {
            FloosPlayer.Position.QB: 1,
            FloosPlayer.Position.RB: 1,
            FloosPlayer.Position.WR: 2,
            FloosPlayer.Position.TE: 1,
            FloosPlayer.Position.K: 1,
        }
        positions = list(slotsPerPosition)
        weights = np.array([slotsPerPosition[p] for p in positions], dtype=float)
        weights /= weights.sum()

        meanPlayerSkill, stdDevPlayerSkill = 78, 7
        physicalSeeds = np.clip(np.random.normal(meanPlayerSkill, stdDevPlayerSkill, count), 60, 100)
        mentalSeeds = np.clip(np.random.normal(meanPlayerSkill, stdDevPlayerSkill, count), 60, 100)
        nextPlayerId = max([p.id for p in self.activePlayers], default=0) + 1

        newPlayers, generated = [], {}
        for i in range(int(count)):
            # ⚠️ The FIRST player is forced to the target position so the blue-chip
            # promotion has something at that position to promote. Without this the
            # target is only a preference and silently does nothing whenever the random
            # draw misses it, which for a 5-position league is most of the time.
            if i == 0 and targetPosition is not None:
                pos = targetPosition
            else:
                pos = positions[int(np.random.choice(len(positions), p=weights))]
            newPlayer = self.createPlayer(pos, int(physicalSeeds[i]), int(mentalSeeds[i]))
            if not newPlayer:
                continue
            newPlayer.id = nextPlayerId
            nextPlayerId += 1
            newPlayer.team = 'Free Agent'
            newPlayer.freeAgentYears = 0
            newPlayers.append(newPlayer)
            self.freeAgents.append(newPlayer)
            if newPlayer not in self.activePlayers:
                self.activePlayers.append(newPlayer)
            self.addToPositionList(newPlayer)
            generated[pos.name] = generated.get(pos.name, 0) + 1

        self._promoteBlueChip(newPlayers, preferPosition=targetPosition)
        self.sortPlayersByPosition()
        if generated:
            best = max((p.playerRating for p in newPlayers), default=0)
            logger.info(f"Free agent intake: {generated} (best {best})")
        return generated

    def _promoteBlueChip(self, newPlayers: list, preferPosition=None) -> dict:
        """Make sure an intake class has at least one top-end arrival.

        If nothing in `newPlayers` reaches BLUE_CHIP_RATING_FLOOR, the best of them is
        re-rolled from a high seed until it does, IN PLACE. Returns a small dict for
        logging, or an empty dict when nothing was done.

        ⚠️ IT SWAPS THE PLAYER'S ATTRIBUTES, IT DOES NOT ADD A PLAYER. Class size is
        what keeps free-agent supply equal to attrition; one extra body a season is a
        body nobody signs, and the pool becomes a holding pen that only drains through
        retirement.

        ⚠️ IT PROMOTES THE BEST ONE, NOT A RANDOM ONE. Re-rolling the worst would leave
        the class bimodal — a star and a hole — and the promoted player keeps their
        position, so promoting the best also keeps the class's positional shape closest
        to what the deficit actually asked for.

        ⚠️ Bounded, and a miss is not an error. If the re-roll budget runs out the class
        ships as generated: a season without a blue chip is a worse league, not a broken
        one, and raising the floor high enough to be unreachable should degrade to the
        old behaviour rather than hang.
        """
        from constants import (BLUE_CHIP_ENABLED, BLUE_CHIP_RATING_FLOOR,
                               BLUE_CHIP_MAX_ATTEMPTS, BLUE_CHIP_SEED_MEAN,
                               BLUE_CHIP_SEED_SD, BLUE_CHIP_CANDIDATE_POOL)
        if not BLUE_CHIP_ENABLED or not newPlayers:
            return {}

        # ⚠️ Promote within the TARGET position when one is given, not the best player
        # overall. Promoting the best overall is what made delivery a coin flip: the
        # star's position was whatever the class happened to produce, and the worst club
        # only cuts for an upgrade at a position it is actually weak in.
        pool = newPlayers
        if preferPosition is not None:
            atTarget = [p for p in newPlayers if getattr(p, 'position', None) == preferPosition]
            if atTarget:
                pool = atTarget
        best = max(pool, key=lambda p: getattr(p, 'playerRating', 0) or 0)
        if (getattr(best, 'playerRating', 0) or 0) >= BLUE_CHIP_RATING_FLOOR:
            # The class produced one on its own, which is the point of a floor rather
            # than a quota: in a good year this does nothing at all.
            return {}

        import numpy as np
        before = best.playerRating
        position = best.position

        # ⚠️ TAKE THE LOWEST CANDIDATE THAT CLEARS, NOT THE FIRST. Accepting the first
        # success draws from the seed distribution truncated at the floor, which lands
        # well above it — measured, an 88 floor produced a 95. The guarantee is that the
        # class HAS a top end, not that it gets a generational player every single year;
        # a 95 arriving on schedule every season is a different and worse league than
        # one where 95s are rare and 88s are reliable.
        clearing = []
        for _ in range(int(BLUE_CHIP_MAX_ATTEMPTS)):
            seedPhys = int(np.clip(np.random.normal(BLUE_CHIP_SEED_MEAN, BLUE_CHIP_SEED_SD), 60, 100))
            seedMent = int(np.clip(np.random.normal(BLUE_CHIP_SEED_MEAN, BLUE_CHIP_SEED_SD), 60, 100))
            candidate = self.createPlayer(position, seedPhys, seedMent)
            if candidate is None:
                continue
            if (getattr(candidate, 'playerRating', 0) or 0) >= BLUE_CHIP_RATING_FLOOR:
                clearing.append(candidate)
                if len(clearing) >= BLUE_CHIP_CANDIDATE_POOL:
                    break
        if clearing:
            pick = min(clearing, key=lambda c: c.playerRating)
            # Move the attributes onto the player already wired into freeAgents,
            # activePlayers and the position lists. Re-registering a new object
            # means unpicking three collections, and the name is already drawn
            # from the pool — discarding it here would leak a name every season.
            best.attributes = pick.attributes
            best.updateRating()
            logger.info(
                f"Blue chip: promoted {best.name} ({position.name}) "
                f"{before} -> {best.playerRating} (floor {BLUE_CHIP_RATING_FLOOR})")
            return {'name': best.name, 'position': position.name,
                    'from': before, 'to': best.playerRating}
        logger.warning(
            f"Blue chip: no candidate reached {BLUE_CHIP_RATING_FLOOR} in "
            f"{BLUE_CHIP_MAX_ATTEMPTS} attempts; class ships as generated")
        return {}

    # ── Prospect Pipeline: rookie class generation + draft ──────────────

    @staticmethod
    def drawTalentShift(rng=None) -> int:
        """A prospect's hidden talent shift (constants PROSPECT_TALENT_*): a narrow core
        most of the time, a wide tail sometimes, either sign, mean zero."""
        import random as _r
        from constants import (PROSPECT_TALENT_SHIFT_ENABLED, PROSPECT_TALENT_CORE_SD,
                               PROSPECT_TALENT_TAIL_SHARE, PROSPECT_TALENT_TAIL_SD,
                               PROSPECT_TALENT_SHIFT_MAX)
        if not PROSPECT_TALENT_SHIFT_ENABLED:
            return 0
        rng = rng or _r
        sd = PROSPECT_TALENT_TAIL_SD if rng.random() < PROSPECT_TALENT_TAIL_SHARE else PROSPECT_TALENT_CORE_SD
        h = rng.gauss(0.0, sd)
        return int(round(max(-PROSPECT_TALENT_SHIFT_MAX, min(PROSPECT_TALENT_SHIFT_MAX, h))))

    def rookieClassSize(self) -> int:
        """How many prospects this season's class holds: ROOKIE_CLASS_PER_TEAM per club, counted.

        ⚠️ NOT `ROOKIE_DRAFT_CLASS_SIZE`, WHICH IS A 24-TEAM-ERA CONSTANT. The league
        grew to 32 and that number did not, so a restored draft reading it would have
        left eight clubs with nothing to pick. `computeShareUnit` already paid for
        exactly this lesson — its `numTeams` defaulted to 24 and made every facility
        33% too expensive after the league grew — so the count comes from the live team
        list and the constant survives only as a floor for a league with no teams
        loaded yet.
        """
        from constants import ROOKIE_DRAFT_CLASS_SIZE, ROOKIE_CLASS_PER_TEAM
        numTeams = int(ROOKIE_DRAFT_CLASS_SIZE)
        try:
            teamManager = self.serviceContainer.getService('team_manager')
            teams = list(getattr(teamManager, 'teams', None) or [])
            if teams:
                numTeams = len(teams)
        except Exception:
            pass
        # ⚠️ MORE PROSPECTS THAN PICKS (owner, 2026-10-30): the last teams choose rather
        # than take what is left, and a diamond the consensus ranks below the pick count
        # is there for a good scout to find. The undrafted wash out (washOutUndrafted).
        return int(round(numTeams * ROOKIE_CLASS_PER_TEAM))

    def _generateRookieClass(self, currentSeason: int, count: int = None) -> List:
        """Generate this season's rookie class — one prospect per club.

        Returns the new rookies (not yet added to freeAgents or activePlayers).
        Position distribution matches roster shape: QB/RB/TE/K weighted 1x, WR 2x,
        because teams start two of them.

        ⚠️ THE GENERATED SEED IS TRUE SKILL, NOT THE DEBUT RATING. A prospect enters
        `PROSPECT_ENTRY_DISCOUNT` (11) points BELOW his true skill and develops up into
        it — `constants.py` states the intent verbatim: "a future 5-star looks like a
        solid 3-4-star as a rookie". That gap IS the feature. Skipping the discount
        would mint a class of finished players and there would be nothing to scout,
        nothing to develop, and no reason for two clubs to disagree about a pick.

        Sized at one round on purpose. Over 2,000 simulated classes at the live
        generation constants, a class of 32 yields a headliner who debuts at 83 with
        true skill 94 and potential 99, and 2.6 genuine future 5-stars. Doubling the
        class moves the best POTENTIAL not at all (it is capped at 99) and buys only
        also-rans — and those also-rans are the whole inflation cost the cull exists
        to hold back.
        """
        import numpy as np
        from random import randint
        import random
        from constants import (GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD,
                               PROSPECT_ENTRY_DISCOUNT, LATE_BLOOM_ENABLED,
                               LATE_BLOOM_CHANCE, LATE_BLOOM_MIN, LATE_BLOOM_MAX)

        # `count` tops up a class short of `rookieClassSize` (seasonManager._growLegacyClass).
        numRookies = int(count) if count else self.rookieClassSize()
        physicalSeeds = np.clip(np.random.normal(GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD,
                                                 numRookies), 60, 100).tolist()
        mentalSeeds = np.clip(np.random.normal(GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD,
                                               numRookies), 60, 100).tolist()

        weightedPosList = []
        for pos, weight in ((FloosPlayer.Position.QB, 1),
                            (FloosPlayer.Position.RB, 1),
                            (FloosPlayer.Position.WR, 2),
                            (FloosPlayer.Position.TE, 1),
                            (FloosPlayer.Position.K, 1)):
            weightedPosList.extend([pos] * weight)
        # ⚠️ THE MIX IS DEALT, NOT ROLLED: each full set of six is one of every slot (WR
        # twice) and only the remainder is drawn. Rolled independently, a 48-player class
        # could hold 3 kickers or 13, and a thin position is exactly what the wash-out's
        # supply rule then has to patch.
        positions = []
        while len(positions) + len(weightedPosList) <= numRookies:
            positions.extend(weightedPosList)
        positions.extend(random.sample(weightedPosList, numRookies - len(positions)))
        random.shuffle(positions)

        nextPlayerId = max([p.id for p in self.activePlayers], default=0) + 1
        rookies = []
        for i in range(numRookies):
            pos = positions[i]
            player = self.createPlayer(pos, int(physicalSeeds[i]), int(mentalSeeds[i]))
            if not player:
                continue
            player.id = nextPlayerId
            nextPlayerId += 1
            player.seasonsPlayed = 0
            player.team = 'Upcoming Rookie'
            player.applyEntryDiscount(PROSPECT_ENTRY_DISCOUNT)
            # ⚠️ AFTER THE DISCOUNT: the debut rating is set off the consensus numbers, so
            # a diamond debuts like the prospect everyone thinks he is.
            shift = self.drawTalentShift()
            if shift:
                player.shiftTalent(shift)
                player.talentShift = shift
            # ⚠️ ROLLED HERE, APPLIED LATER. The amount is stored on the player and does
            # NOT touch `potentialX`, so `computeCeilingRating` — and therefore every
            # team's scouted band — sees an ordinary prospect. It is applied during a
            # development season, after the draft. See `constants.LATE_BLOOM_*`.
            if LATE_BLOOM_ENABLED and random.random() < LATE_BLOOM_CHANCE:
                player.lateBloomPending = randint(LATE_BLOOM_MIN, LATE_BLOOM_MAX)
            rookies.append(player)
        logger.info(f"Generated rookie class of {len(rookies)} for season {currentSeason}")
        return rookies



    def parityStarFraction(self) -> float:
        """Fraction of the non-retired pool at 4-5-star (rating >= 84). Used to
        detect an OLD inflated pool (needs the one-time parity re-map) vs a
        fresh/already-re-mapped one already on the true-skill curve."""
        pool = [p for p in self.activePlayers
                if getattr(p, 'serviceTime', None) != FloosPlayer.PlayerServiceTime.Retired
                and getattr(p, 'playerRating', 0)]
        if not pool:
            return 0.0
        return sum(1 for p in pool if p.playerRating >= 84) / len(pool)

    def remapPoolToTrueSkill(self) -> int:
        """One-time between-season re-map of the existing (inflated) pool onto
        the new true-skill distribution, rank-preserving PER POSITION (QB/RB/WR/
        TE/K sit on different rating scales, so a pooled map would distort them).

        Deflates every non-retired player (rostered / FA / prospect / upcoming
        rookie) onto the parity curve and FREEZES them: trueSkill = potential =
        current. Freezing is essential — leaving any overshoot headroom (or an
        old inflated potential on the excluded prospect cohort) lets the pool
        climb straight back up over a few seasons (measured: 19% -> 25%). With
        the freeze, only NEW post-cutover rookies develop under the full
        three-tier model; the existing pool holds its deflated ratings and ages
        out. Migration for the parity package — the caller guards it to run once.
        Validated on a prod-copy boot (held ~20%, no creep). See
        docs/PARITY_PROSPECT_PLAN.md Phase 3.
        """
        import numpy as np
        from random import randint
        from constants import (GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD,
                               PROSPECT_ENTRY_DISCOUNT, POTENTIAL_HEADROOM)
        from floosball_player import _TRUESKILL_ATTR_TRIPLES
        from player_development import PlayerDevelopment

        PHYS = ['speed', 'power', 'agility', 'reach', 'hands', 'armStrength', 'accuracy', 'legStrength']
        posClass = {
            FloosPlayer.Position.QB: FloosPlayer.PlayerQB,
            FloosPlayer.Position.RB: FloosPlayer.PlayerRB,
            FloosPlayer.Position.WR: FloosPlayer.PlayerWR,
            FloosPlayer.Position.TE: FloosPlayer.PlayerTE,
            FloosPlayer.Position.K:  FloosPlayer.PlayerK,
        }
        pool = [p for p in self.activePlayers
                if getattr(p, 'serviceTime', None) != FloosPlayer.PlayerServiceTime.Retired
                and getattr(p, 'playerRating', 0) and getattr(p, 'position', None) in posClass]
        if not pool:
            return 0

        def refCurve(posEnum, M=3000):
            ctor = posClass[posEnum]
            vals = []
            for _ in range(M):
                s = int(np.clip(np.random.normal(GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD), 60, 100))
                m = int(np.clip(np.random.normal(GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD), 60, 100))
                vals.append(ctor(s, m).playerRating)
            vals.sort()
            return vals

        def setToRating(p, target):
            # Shift physical athletic attrs to move playerRating toward target
            # (rating moves ~0.8x per unit shift; iterate on the residual).
            # Preserves each player's relative attribute shape.
            for _ in range(12):
                d = target - p.playerRating
                if d == 0:
                    break
                for attr in PHYS:
                    v = getattr(p.attributes, attr, 0)
                    if v > 0:
                        setattr(p.attributes, attr, int(np.clip(v + d, 45, 100)))
                p.updateRating()

        byPos = {}
        for p in pool:
            byPos.setdefault(p.position, []).append(p)

        total = 0
        for posEnum, players in byPos.items():
            ref = refCurve(posEnum)
            M = len(ref); N = len(players)
            order = sorted(range(N), key=lambda i: players[i].playerRating)  # low -> high
            for rank, i in enumerate(order):
                p = players[i]
                pct = (rank + 0.5) / N
                setToRating(p, ref[min(M - 1, int(pct * M))])  # rank places them on the mature curve
                # FREEZE every player the re-map processes at their mature rank
                # (trueSkill = potential = current, no runway). The re-map runs once,
                # at the first post-deploy cutover, so its entire pool is the EXISTING
                # (pre-deploy) league — rostered vets, FAs, AND pipeline prospects
                # drafted under the old scheme. None of them are new-scheme developers,
                # so none get a develop-up arc: they hold their deflated ratings and
                # age out (the freeze is also what stops the pool climbing back up).
                # The three-tier debut-below-and-develop arc belongs EXCLUSIVELY to the
                # rookie classes generated AFTER the re-map, via the normal generation
                # path (applyEntryDiscount) — those are the only players that should
                # ever surface an "Expected" growth line.
                for attr, trueName, potName in _TRUESKILL_ATTR_TRIPLES:
                    cur = getattr(p.attributes, attr, 0)
                    if cur <= 0:
                        setattr(p.attributes, trueName, 0)
                        setattr(p.attributes, potName, 0)
                        continue
                    setattr(p.attributes, trueName, cur)   # frozen: trueSkill = current
                    setattr(p.attributes, potName, cur)    # frozen: potential = current
                p.updateRating()
                p.attributes.potentialSkillRating = p.attributes.skillRating
                total += 1

        logger.info(f"Parity re-map: deflated {total} players onto the true-skill curve (rising debut below & grow in, peak/declining frozen)")
        return total

    def rookieCeiling(self, brain, team, rookie) -> float:
        """This club's read of a rookie's ceiling (its scouted belief), falling back to
        his current rating."""
        try:
            return float(brain._ceilingRating(rookie, team))
        except Exception:
            return float(getattr(rookie, 'playerRating', 0) or 0)

    def rookieBoardValue(self, brain, team, rookie) -> float:
        """What a rookie is worth to THIS club on draft day: `trading.prospectValue` on its
        own read of his ceiling, a rookie-length contract and his position's weight.

        ⚠️ THE CEILING ABOVE REPLACEMENT, NOT TODAY'S RATING. The board used to be
        `decisionValue` — today's rating plus at most 45% of the gap to the ceiling,
        times position value — so current rating dominated and the QB multiplier did the
        rest: on production a 72-rated QB with a 75 ceiling went #2 and a 70-ceiling one #3
        while a 99-ceiling QB lasted to #4 and the class's only 100 (a TE) to #24. A
        prospect is worth what he becomes, and one barely above replacement is worth
        almost nothing however good he looks today. Also what `findPickBuyer` prices a
        slot with, so the market and the board agree.
        """
        import trading
        from managers.frontOfficeBrain import positionValue
        ceiling = self.rookieCeiling(brain, team, rookie)
        try:
            posW = positionValue(rookie)
        except Exception:
            posW = trading.averagePositionWeight()
        return trading.prospectValue(ceiling, 0, rookieTerm=trading.rookieTermForSkill(ceiling),
                                     positionWeight=posW)

    def _rookieNeedBar(self, brain, team, rookie, leaving=None, intent: dict = None) -> float:
        """What a rookie must beat to fill a need at his position: the higher of the
        team's weaker starter there and the best ceiling already in its pipeline there,
        never below replacement. A retiring starter counts as nobody, and so does
        `leaving` (a player a trade is taking away).

        ⚠️ A WALK-YEAR STARTER COUNTS AS NOBODY ONLY IF THE GM WILL LET HIM GO (fixed
        2026-11-06). `intent` (`{playerId: re-sign?}`, else the draft's
        `_walkYearResignIntent`) is next offseason's re-sign decision; one the GM
        intends to keep is counted at his rating. Counting every walk-year starter as
        gone put about three picks a draft behind a starter the team was keeping who
        was already as good as the rookie could become (prod snapshot, season 13: the
        Exoticos took a 79-ceiling QB while planning to re-sign their 82). With no
        intent read (the trade market), a walk-year starter still counts as leaving."""
        from constants import REPLACEMENT_RATING
        known = intent if intent is not None else (getattr(self, '_walkYearResignIntent', None) or {})
        posValue = getattr(getattr(rookie, 'position', None), 'value', None)
        slots = {1: ['qb'], 2: ['rb'], 3: ['wr1', 'wr2'], 4: ['te'], 5: ['k']}.get(posValue, [])
        starters = []
        for slot in slots:
            p = (getattr(team, 'rosterDict', None) or {}).get(slot)
            walkYear = p is not None and (getattr(p, 'termRemaining', 99) or 99) <= 1
            gone = p is None or p is leaving or getattr(p, 'willRetire', False) or \
                (walkYear and not known.get(getattr(p, 'id', None), False))
            starters.append(float(REPLACEMENT_RATING) if gone
                            else float(getattr(p, 'playerRating', 0) or 0))
        bar = min(starters) if starters else float(REPLACEMENT_RATING)
        for prospect in getattr(team, 'prospects', None) or []:
            if getattr(getattr(prospect, 'position', None), 'value', None) == posValue:
                bar = max(bar, self.rookieCeiling(brain, team, prospect))
        return max(bar, float(REPLACEMENT_RATING))

    def _planRating(self, brain, team, player, seasonsAhead, tilt, isProspect):
        """One option's rating in the team plan: this team's projection for that season
        (`brain.projectedRating`) read through its side tilt. A brain without a projection
        (a test stub) reads a prospect at its ceiling and anyone else at today's rating."""
        proj = getattr(brain, 'projectedRating', None)
        if callable(proj):
            try:
                rating = float(proj(player, seasonsAhead, getattr(team, 'coach', None), team))
            except Exception:
                rating = float(getattr(player, 'playerRating', 0) or 0)
        elif isProspect:
            rating = self.rookieCeiling(brain, team, player)
        else:
            rating = float(getattr(player, 'playerRating', 0) or 0)
        side = getattr(brain, 'sideRating', None)
        return float(side(player, rating, tilt)) if callable(side) and tilt else rating

    def _planMarket(self, brain, team, position, faOrder, seasonsAhead: int = 1,
                    contractShift: int = 0, intent: dict = None, count: int = 1) -> list:
        """The `count` free agents this team can expect at `position` when its pick comes
        in the FA draft before season `seasonsAhead`, best first, from its own board
        (`decisionValue`), only players who would sign here (owner, 2026-11-06: teams
        "should understand about where they will pick in the FA draft and know what
        quality players will be available then").

        - This offseason (season 1): today's pool, after the teams picking ahead of this
          one (`faOrder`) have each filled their open slots at the position, best first.
        - A later offseason: what this FA draft leaves (the league fills every open slot
          at the position first), plus other teams' players whose contracts run out by
          then and who are not likely re-signed (`_likelyResigned`), after the teams
          ahead have filled the slots they will have open then. Next offseason's draft
          order is not known, so this one stands in for it.
        Missing entries (nobody left) are None."""
        cache = self.__dict__.setdefault('_planMarketCache', {})
        k = max(1, int(seasonsAhead))
        key = (getattr(team, 'id', id(team)), getattr(position, 'value', position), k,
               contractShift, id(faOrder), count)
        if key in cache:
            return cache[key]
        result = [None] * count
        try:
            result = self._planMarketUncached(brain, team, position, faOrder, k,
                                              contractShift, intent, count)
        except Exception as e:
            logger.debug(f"plan market unavailable for {getattr(team, 'name', team)}: {e}")
        cache[key] = result
        return result

    def _planMarketUncached(self, brain, team, position, faOrder, k, contractShift, intent, count):
        posValue = getattr(position, 'value', position)
        teams = []
        try:
            teams = list(brain._leagueTeams() or [])
        except Exception:
            teams = []
        order = list(faOrder or teams)
        try:
            ahead = order[:order.index(team)]
        except ValueError:
            ahead = []
        teamName = getattr(team, 'name', None)

        def signsHere(fa):
            if getattr(fa, 'willRetire', False):
                return False
            if (teamName is not None and getattr(fa, 'previousTeam', None) == teamName
                    and getattr(fa, 'freeAgentYears', 1) == 0):
                return False          # he just left this team
            fn = getattr(brain, 'willSignWith', None)
            return fn(fa, team) if callable(fn) else True

        pool = [fa for fa in (getattr(self, 'freeAgents', None) or [])
                if fa is not None and getattr(getattr(fa, 'position', None), 'value', None) == posValue
                and getattr(fa, 'team', 'Free Agent') in ('Free Agent', None)]
        if k == 1:
            taken = sum(self._planOpenSlots(brain, t, posValue, 1, contractShift, intent)
                        for t in ahead)
            pending = []
            if int(contractShift) > 0:
                # Before the contract countdown (step 3), other teams' expiring players
                # who are likely to walk join this offseason's market later in the sweep.
                for t in teams:
                    if t is team:
                        continue
                    for p in self._planSlotHolders(t, posValue):
                        if (int(getattr(p, 'termRemaining', 0) or 0) - int(contractShift) <= 0
                                and not getattr(p, 'willRetire', False)
                                and not self._likelyResigned(brain, p, 1, intent)):
                            pending.append(p)
            candidates = [fa for fa in pool + pending if signsHere(fa)]
        else:
            leftover = sorted(pool, key=lambda fa: -float(getattr(fa, 'playerRating', 0) or 0))
            leftover = leftover[sum(self._planOpenSlots(brain, t, posValue, 1, contractShift, intent)
                                    for t in teams):]
            walkers = []
            for t in teams:
                if t is team:
                    continue
                for p in self._planSlotHolders(t, posValue):
                    left = int(getattr(p, 'termRemaining', 0) or 0) - int(contractShift)
                    lo = 0 if int(contractShift) > 0 else 1   # pending decisions count now
                    if lo <= left < k and not getattr(p, 'willRetire', False) \
                            and not self._likelyResigned(brain, p, max(1, left), intent):
                        walkers.append(p)
            taken = sum(self._planOpenSlots(brain, t, posValue, k, contractShift, intent)
                        for t in ahead)
            candidates = [fa for fa in leftover + walkers if signsHere(fa)]
        # ⚠️ THE FA BOARD'S OWN VALUE (`freeAgentValue`: decisionValue plus aging), not
        # plain decisionValue (fixed 2026-11-13). With decisionValue the plan counted on a
        # declining free agent the board ranks below a younger one: at pick 1 of the
        # season-14 draft the Exoticos planned on TeeTee Moonshine (86, declining), passed
        # on Bleeb Refurb for it, and then took the MVP Ocean Emerson (77) with the first
        # FA pick, as their board ranks them.
        valueFn = getattr(brain, 'freeAgentValue', None) or brain.decisionValue
        candidates.sort(key=lambda fa: -valueFn(fa, getattr(team, 'coach', None), team=team))
        picked = candidates[taken:taken + count]
        return picked + [None] * (count - len(picked))

    def projectedMarketPool(self, brain, teams, contractShift: int = 0, intent: dict = None) -> list:
        """Next offseason's free agent market as this offseason sees it: today's pool after
        this FA draft (the league fills its open slots at each position first, best
        players first), plus every team's players whose deals run out after next season
        and whom their GM does not plan to re-sign (`intent`; without a read for a player,
        the rating and age rule in `_likelyResigned`). Used by the draft-time re-sign read
        (`SeasonManager.walkYearResignIntent`)."""
        pool = []
        byPos = {}
        for fa in getattr(self, 'freeAgents', None) or []:
            if fa is None or getattr(fa, 'team', 'Free Agent') not in ('Free Agent', None):
                continue
            byPos.setdefault(getattr(getattr(fa, 'position', None), 'value', None), []).append(fa)
        for posValue, fas in byPos.items():
            fas.sort(key=lambda fa: -float(getattr(fa, 'playerRating', 0) or 0))
            filled = sum(self._planOpenSlots(brain, t, posValue, 1, contractShift, {})
                         for t in teams or [])
            pool += fas[filled:]
        for t in teams or []:
            for posValue in (1, 2, 3, 4, 5):
                for p in self._planSlotHolders(t, posValue):
                    left = int(getattr(p, 'termRemaining', 0) or 0) - int(contractShift)
                    if left == 1 and not getattr(p, 'willRetire', False) \
                            and not self._likelyResigned(brain, p, 1, intent or {}):
                        pool.append(p)
        return pool

    @staticmethod
    def _planSlotHolders(team, posValue) -> list:
        slots = {1: ['qb'], 2: ['rb'], 3: ['wr1', 'wr2'], 4: ['te'], 5: ['k']}.get(posValue, [])
        roster = getattr(team, 'rosterDict', None) or {}
        return [roster.get(s) for s in slots if roster.get(s) is not None]

    def _planOpenSlots(self, brain, team, posValue, k, contractShift, intent) -> int:
        """How many slots at the position this team will be filling from the market in
        the FA draft before season k: empty now, a retiring holder, or one whose deal
        has run out by then and who is not likely re-signed."""
        slots = {1: ['qb'], 2: ['rb'], 3: ['wr1', 'wr2'], 4: ['te'], 5: ['k']}.get(posValue, [])
        roster = getattr(team, 'rosterDict', None) or {}
        n = 0
        for slot in slots:
            p = roster.get(slot)
            if p is None or getattr(p, 'willRetire', False):
                n += 1
                continue
            left = int(getattr(p, 'termRemaining', 0) or 0) - int(contractShift)
            if left <= 0 and int(contractShift) > 0:
                # Expiring now with the decision still pending (step 3, the in-season
                # desk): open only if his team is not likely to keep him.
                if not self._likelyResigned(brain, p, 1, intent):
                    n += 1
            elif left <= 0 or (left < k and not self._likelyResigned(brain, p, left, intent)):
                n += 1
        if n and int(k) <= 1:
            n -= self._prospectsTakingOpenSlots(brain, team, posValue, n)
        return n

    def _prospectsTakingOpenSlots(self, brain, team, posValue, nOpen) -> int:
        """How many of this team's `nOpen` open slots at the position its own prospects
        will take in this offseason's FA draft, by the draft's own rule: a committed
        prospect takes his slot, any other takes one unless a free agent he would face
        is better today and this season (`brain.prospectTakesSlot`).

        ⚠️ A PROSPECT FILLS A SLOT THE MARKET WOULD OTHERWISE (owner, 2026-11-13: teams
        must revise their plan after the rookie draft to take into account the prospect
        they just drafted). Counting every empty slot as a free-agent signing had a team
        picking ahead take the best free agent at a position it had just drafted for, so
        the teams behind it planned on a weaker market than the FA draft gave them: at
        pick 5 of the season-14 draft the Strangers expected a 74 TE because the Curd,
        a pick ahead in the FA draft, were counted as signing Trixie Tectonic (80) right
        after drafting Velvet Blowtorch (88). The Curd promoted Blowtorch, the Strangers
        signed Trixie and the TE they drafted for the hole sat behind her."""
        prospects = [pr for pr in (getattr(team, 'prospects', None) or [])
                     if getattr(getattr(pr, 'position', None), 'value', None) == posValue
                     and getattr(pr, 'is_prospect', False)]
        if not prospects or nOpen <= 0:
            return 0
        coach = getattr(team, 'coach', None)
        committed = self.committedProspect(team, prospects)

        def seasonOf(pr):
            fn = getattr(brain, 'seasonRating', None)
            try:
                return float(fn(pr, coach, team)) if callable(fn) else float(pr.playerRating)
            except Exception:
                return float(getattr(pr, 'playerRating', 0) or 0)
        prospects.sort(key=lambda pr: (pr is not committed, -seasonOf(pr)))
        signFn = getattr(brain, 'willSignWith', None)
        fas = sorted((fa for fa in (getattr(self, 'freeAgents', None) or [])
                      if fa is not None and getattr(getattr(fa, 'position', None), 'value', None) == posValue
                      and getattr(fa, 'team', 'Free Agent') in ('Free Agent', None)
                      and not getattr(fa, 'willRetire', False)
                      and (not callable(signFn) or signFn(fa, team))),
                     key=lambda fa: -float(getattr(fa, 'playerRating', 0) or 0))
        takes = getattr(brain, 'prospectTakesSlot', None)
        filled = 0
        for i, pr in enumerate(prospects[:nOpen]):
            if pr is committed:
                filled += 1
                continue
            fa = fas[i] if i < len(fas) else None
            try:
                if not callable(takes) or takes(pr, fa, coach, team):
                    filled += 1
            except Exception:
                pass
        return filled

    def _likelyResigned(self, brain, player, seasonsLeft: int, intent: dict = None) -> bool:
        """Will this player's team keep him when his deal runs out? For a deal ending
        after next season the GM's own re-sign read answers (`intent`, else the draft's
        `_walkYearResignIntent`). Further out, nobody has decided yet, so a team cannot
        count on him reaching the market if he is rated FO_MARKET_KEEP_RATING or better
        and not past his longevity (owner, 2026-11-06: teams "cant assume players above
        a certain rating and age to still actually be available because their team is
        likely to resign them")."""
        from constants import FO_MARKET_KEEP_RATING
        known = intent if intent is not None else (getattr(self, '_walkYearResignIntent', None) or {})
        pid = getattr(player, 'id', None)
        if seasonsLeft <= 1 and pid in known:
            return bool(known[pid])
        if float(getattr(player, 'playerRating', 0) or 0) < float(FO_MARKET_KEEP_RATING):
            return False
        classify = getattr(brain, 'classifyArc', None)
        if callable(classify):
            try:
                from managers.frontOfficeBrain import ARC_REGRESSING
                return classify(player) != ARC_REGRESSING
            except Exception:
                return True
        return True

    def positionOutlook(self, brain, team, position, intent: dict = None, contractShift: int = 0,
                        extra=None, faOrder=None, horizon: int = None) -> list:
        """[level, ...] season 1 first: the sum of the holders' ratings in each season of
        `positionPlan`."""
        return [sum(h['rating'] for h in season)
                for season in self.positionPlan(brain, team, position, intent, contractShift,
                                                extra, faOrder, horizon=horizon)]

    def positionPlan(self, brain, team, position, intent: dict = None, contractShift: int = 0,
                     extra=None, faOrder=None, settled: bool = False, horizon: int = None) -> list:
        """This team's level at `position` for each of the next FO_STANDING_HORIZON_SEASONS
        seasons (docs/TEAM_PLAN.md): the sum of its slot holders' projected ratings (WR has
        two slots), from
          - starters under contract that season (termRemaining - `contractShift`; the
            draft runs after the offseason's contract countdown, the re-sign step before
            it, shift 1), or for the whole horizon if the GM intends to re-sign him
            (`intent`, else the draft's `_walkYearResignIntent`); a retiring one is gone;
          - its prospects at the position while their window lasts: one who makes the top
            of the position inside his window is promoted and stays, one who never does
            washes out;
          - `extra` (a rookie being weighed), a prospect with a full window;
          - `settled`: season 1 is already decided (a plan read after the FA draft), so
            nobody is promoted or signed into it;
          - the free agent market (`_planMarket`: who will be left at this team's pick,
            today's pool for this offseason, the pool this FA draft leaves plus other
            teams' expiring players not likely re-signed for a later one), only for slots
            no starter holds that season. A free agent the plan signs this offseason who
            wins a slot stays for the later seasons.
        All read through the team's side tilt. Returns, season 1 first, the slot holders
        that season: [{'player', 'source', 'rating'}], source one of 'starter',
        'prospect', 'rookie' (`extra`), 'market' (player None when nobody is expected) or
        'typical' (a free agent of this offseason's quality at its pick, no one named)."""
        from constants import (FO_STANDING_HORIZON_SEASONS, PROSPECT_DEVELOPMENT_WINDOW,
                               REPLACEMENT_RATING)
        standard = max(1, int(FO_STANDING_HORIZON_SEASONS))
        horizon = max(1, int(horizon)) if horizon else standard
        known = intent if intent is not None else (getattr(self, '_walkYearResignIntent', None) or {})
        posValue = getattr(position, 'value', position)
        slots = {1: ['qb'], 2: ['rb'], 3: ['wr1', 'wr2'], 4: ['te'], 5: ['k']}.get(posValue, [])
        nSlots = max(1, len(slots))
        tiltFn = getattr(brain, 'sideTilt', None)
        tilt = float(tiltFn(team)) if callable(tiltFn) else 0.0
        roster = getattr(team, 'rosterDict', None) or {}

        starters = []   # (player, seasons covered)
        for slot in slots:
            p = roster.get(slot)
            if p is None or getattr(p, 'willRetire', False):
                continue
            covered = int(getattr(p, 'termRemaining', 0) or 0) - int(contractShift)
            if covered <= 1 and known.get(getattr(p, 'id', None), False):
                covered = horizon
            elif 2 <= covered < horizon and horizon > standard \
                    and self._likelyResigned(brain, p, covered, known):
                # Past the standard horizon nobody has decided yet: a starter whose deal
                # ends there is kept by the rule the plan's market applies to every other
                # team's players (rated FO_MARKET_KEEP_RATING or better, not past his
                # longevity), or a rookie behind a star reads as filling a hole.
                covered = horizon
            if covered > 0:
                starters.append((p, covered))
        prospects = []  # [player, seasons of window left, promoted]
        for pr in getattr(team, 'prospects', None) or []:
            if getattr(getattr(pr, 'position', None), 'value', None) != posValue:
                continue
            left = int(PROSPECT_DEVELOPMENT_WINDOW) - int(getattr(pr, 'prospect_seasons', 0) or 0) \
                - int(contractShift)
            prospects.append([pr, max(1, left), False])
        if extra is not None:
            window = int(PROSPECT_DEVELOPMENT_WINDOW)
            if getattr(extra, 'is_prospect', False) and not getattr(extra, 'is_upcoming_rookie', False):
                # a prospect another team is selling brings his clock with him
                window = max(1, window - int(getattr(extra, 'prospect_seasons', 0) or 0)
                             - int(contractShift))
            prospects.append([extra, window, False])

        plan = []
        signed = []     # free agents this plan signs this offseason who win a slot: they stay
        gone = set()    # starters a prospect has displaced: cut, out for the rest
        for k in range(1, horizon + 1):
            promotionsOpen = k > 1 or not settled
            # (rating, player, source, prospect entry). Contracted players and promoted
            # prospects HOLD their slots; nothing outranks them by rating alone.
            holders = [(self._planRating(brain, team, p, k, tilt, False), p, 'starter', None)
                       for p, covered in starters if covered >= k and id(p) not in gone]
            holders += [(self._planRating(brain, team, fa, k, tilt, False), fa, 'market', None)
                        for fa in signed]
            holders += [(self._planRating(brain, team, e[0], k, tilt, True), e[0],
                         'rookie' if e[0] is extra else 'prospect', e)
                        for e in prospects if e[2]]
            openSlots = max(0, nSlots - len(holders))
            waiting = [e for e in prospects if not e[2] and k <= e[1] and promotionsOpen]
            # Open slots: the team's prospects and the free agents it can expect, best first.
            cands = [(self._planRating(brain, team, e[0], k, tilt, True), e[0],
                      'rookie' if e[0] is extra else 'prospect', e) for e in waiting]
            # A different free agent for each open slot (the next ones on this team's
            # board at its pick). In a later season the plan takes the better of the next
            # one in the projected pool and the free agent of the quality this offseason
            # offers at its pick ("typical"): that pool cannot see players whose deals end
            # beyond the horizon, cuts, washed-out prospects or new players, so a thin or
            # empty pool overstates the hole. Replacement level only when this offseason
            # has nobody either.
            # ⚠️ A LATER SEASON NEVER PLANS ON LESS THAN THE TYPICAL FREE AGENT (fixed
            # 2026-11-20). The typical one stood in only when the projected pool was EMPTY,
            # and that pool is thin, so a plan keeping a starter (one more leftover in it)
            # signed a 64 where the plan letting him go (pool empty) got a 70-75: keeping
            # the better player read as worse. Prod, season-15 offseason: the Slippers let
            # Trackstar Ducat (WR 87) go on that gap. A visible leftover is not all the
            # market will hold (it cannot see cuts, washouts or new players), so the plan
            # takes the better of the two.
            for i, fa in enumerate(self._planMarket(brain, team, position, faOrder, k,
                                                    contractShift, known, openSlots)
                                   if openSlots else []):
                typical = None
                if k > 1:
                    now = self._planMarket(brain, team, position, faOrder, 1, contractShift,
                                           known, openSlots)
                    typical = now[i] if i < len(now) else None
                if fa is not None:
                    faRating = self._planRating(brain, team, fa, k, tilt, False)
                    if typical is not None:
                        typicalRating = self._planRating(brain, team, typical, 1, tilt, False)
                        if typicalRating > faRating:
                            cands.append((typicalRating, None, 'typical', None))
                            continue
                    cands.append((faRating, fa, 'market', None))
                    continue
                if typical is not None:
                    cands.append((self._planRating(brain, team, typical, 1, tilt, False),
                                  None, 'typical', None))
                else:
                    cands.append((float(REPLACEMENT_RATING), None, 'market', None))
            cands.sort(key=lambda o: -o[0])
            filled = cands[:openSlots]
            for _r, p, src, entry in filled:
                if entry is not None:
                    entry[2] = True          # promoted into an open slot: holds it from here on
                elif src == 'market' and k == 1 and p is not None:
                    signed.append(p)         # signed this offseason: on the roster from here on
            season = holders + filled
            # ⚠️ A PROSPECT DISPLACES A STARTER ONLY BY THE PROMOTION RULES. The plan used to
            # take the highest-rated options for each slot, so a prospect (or a free agent)
            # pushed out a starter under contract that no step of the offseason would
            # actually cut: a plan saved after the FA draft had the Melons starting Alanis
            # Ratking, still a prospect, over their contracted receiver.
            if promotionsOpen:
                for entry in sorted((e for e in waiting if not e[2]),
                                    key=lambda e: -self._planRating(brain, team, e[0], k, tilt, True)):
                    contracted = [h for h in season if h[2] in ('starter', 'market') and h[1] is not None]
                    if not contracted:
                        break
                    weakest = min(contracted, key=lambda h: h[0])
                    pr = entry[0]
                    mine = self._planRating(brain, team, pr, k, tilt, True)
                    if not self._planPromotes(brain, team, pr, weakest[1], k, mine, weakest[0],
                                              finalWindow=(k == entry[1])):
                        continue
                    entry[2] = True
                    season.remove(weakest)
                    if weakest[2] == 'starter':
                        gone.add(id(weakest[1]))
                    else:
                        signed.remove(weakest[1])
                    season.append((mine, pr, 'rookie' if pr is extra else 'prospect', entry))
            plan.append([{'player': p, 'source': src, 'rating': r} for r, p, src, _e in season])
        return plan

    def _planPromotes(self, brain, team, prospect, starter, k, mine, theirs,
                      finalWindow: bool) -> bool:
        """Would the team promote this prospect over this contracted starter in season k?
        Never over a protected player (`isCutProtected`, `signedThisOffseason`). This
        offseason the brain's own promotion rules decide (`prospectReplacesStarter` on his
        last window, a clear edge and rated above him today before it); a later season
        applies the same thresholds to projected ratings, since nobody can evaluate that
        offseason's rules today."""
        from constants import FO_CUT_UPGRADE_MARGIN
        for check in ('isCutProtected', 'signedThisOffseason'):
            fn = getattr(self, check, None)
            if callable(fn):
                try:
                    if fn(starter):
                        return False
                except Exception:
                    pass
        coach = getattr(team, 'coach', None)
        if k == 1 and callable(getattr(brain, 'prospectReplacesStarter', None)):
            try:
                if finalWindow:
                    return bool(brain.prospectReplacesStarter(prospect, starter, team, coach,
                                                              finalWindow=True))
                return (brain.prospectEdgeOver(prospect, starter, team, coach)
                        >= brain.moveOnBar(coach, FO_CUT_UPGRADE_MARGIN)
                        and brain.ratedAtLeast(prospect, starter, coach, strictly=True))
            except Exception:
                return False
        if finalWindow:
            return mine >= theirs
        try:
            from managers.frontOfficeBrain import positionValue
            posW = max(0.3, float(positionValue(prospect)))
        except Exception:
            posW = 1.0
        return mine - theirs >= float(FO_CUT_UPGRADE_MARGIN) / posW

    def teamPlanSummary(self, brain, team, intent: dict = None, faOrder=None,
                        contractShift: int = 0, settled: bool = False) -> dict:
        """One team's plan as plain data, for viewing (`TeamPlanSnapshot`, the admin
        endpoint, `tools_team_plans.py`): per position, each season's slot holders and the
        re-sign reads for its walk-year starters, plus the side tilt and the team's
        commitments."""
        from floosball_player import Position
        known = intent if intent is not None else (getattr(self, '_walkYearResignIntent', None) or {})
        tiltFn = getattr(brain, 'sideTilt', None)
        out = {'tilt': round(float(tiltFn(team)), 3) if callable(tiltFn) else 0.0,
               'faDepth': None, 'positions': {},
               'commitments': {str(k): v for k, v in ((getattr(self, '_prospectCommitments', None) or {})
                                                     .get(getattr(team, 'id', None)) or {}).items()}}
        try:
            out['faDepth'] = int(brain.faPickDepth(team, faOrder)) if faOrder else None
        except Exception:
            pass
        self._planMarketCache = {}
        for pos in (Position.QB, Position.RB, Position.WR, Position.TE, Position.K):
            plan = self.positionPlan(brain, team, pos, known, contractShift, faOrder=faOrder,
                                     settled=settled)
            keep = {}
            for p in self._planSlotHolders(team, pos.value):
                if int(getattr(p, 'termRemaining', 0) or 0) - int(contractShift) <= 1 \
                        and getattr(p, 'id', None) in known:
                    keep[str(p.id)] = {'name': getattr(p, 'name', None), 'kept': bool(known[p.id])}
            out['positions'][pos.name] = {
                'keep': keep,
                'seasons': [[{'source': h['source'],
                              'id': getattr(h['player'], 'id', None),
                              'name': getattr(h['player'], 'name', None),
                              'rating': round(float(h['rating']), 1)} for h in season]
                            for season in plan]}
        return out

    def rookiePlanValue(self, brain, team, rookie, intent: dict = None, contractShift: int = 0,
                        faOrder=None) -> float:
        """What a rookie adds to this team's plan at his position: the sum over
        ROOKIE_PLAN_HORIZON_SEASONS of its outlook with him minus without him
        (`positionOutlook`), seasons past FO_STANDING_HORIZON_SEASONS at
        ROOKIE_PLAN_LATE_SEASON_WEIGHT, times his position's weight. The longer view is
        what lets a rookie the team expects to grow beat a starter who is aging or
        holding steady (owner, 2026-11-13). A position the team has covered (a kept starter, a prospect
        due to take over, a deep market for an open slot) shows little; an opening hole
        a lot (owner, 2026-11-06: teams need to know their whole situation)."""
        from managers.frontOfficeBrain import positionValue
        import trading
        from constants import (FO_STANDING_HORIZON_SEASONS, ROOKIE_PLAN_HORIZON_SEASONS,
                               ROOKIE_PLAN_LATE_SEASON_WEIGHT)
        horizon = max(int(FO_STANDING_HORIZON_SEASONS), int(ROOKIE_PLAN_HORIZON_SEASONS))
        cache = self.__dict__.setdefault('_planCache', {})
        key = (id(team), getattr(rookie.position, 'value', None), id(intent), contractShift, horizon)
        if key not in cache:
            cache[key] = self.positionOutlook(brain, team, rookie.position, intent,
                                              contractShift, faOrder=faOrder, horizon=horizon)
        base = cache[key]
        withRookie = self.positionOutlook(brain, team, rookie.position, intent, contractShift,
                                          extra=rookie, faOrder=faOrder, horizon=horizon)
        weights = [1.0 if k <= int(FO_STANDING_HORIZON_SEASONS) else float(ROOKIE_PLAN_LATE_SEASON_WEIGHT)
                   for k in range(1, horizon + 1)]
        gain = sum(wt * max(0.0, w - b) for wt, w, b in zip(weights, withRookie, base))
        try:
            posW = positionValue(rookie)
        except Exception:
            posW = trading.averagePositionWeight()
        return gain * posW

    def rookiePlanMargin(self, brain, team, rookie, intent: dict = None, contractShift: int = 0,
                         faOrder=None) -> float:
        """The tie-break once no rookie left adds anything to the plan: how close he comes,
        in his last window season, to the weakest slot holder at his position without him.
        Negative when he is blocked; the least blocked is the best bet."""
        from constants import FO_STANDING_HORIZON_SEASONS
        horizon = max(1, int(FO_STANDING_HORIZON_SEASONS))
        posValue = getattr(rookie.position, 'value', None)
        nSlots = 2 if posValue == 3 else 1
        base = self.positionOutlook(brain, team, rookie.position, intent, contractShift,
                                    faOrder=faOrder)
        tiltFn = getattr(brain, 'sideTilt', None)
        tilt = float(tiltFn(team)) if callable(tiltFn) else 0.0
        mine = self._planRating(brain, team, rookie, horizon, tilt, True)
        return mine - base[-1] / nSlots

    def blockedByOwnProspect(self, brain, team, rookie) -> bool:
        """Does this team already hold a prospect at the rookie's position projected
        (its own read of the ceiling) to be as good or better? Such a rookie is not
        drafted while anyone else is available (owner, 2026-11-06)."""
        posValue = getattr(getattr(rookie, 'position', None), 'value', None)
        ceiling = self.rookieCeiling(brain, team, rookie)
        return any(getattr(getattr(pr, 'position', None), 'value', None) == posValue
                   and self.rookieCeiling(brain, team, pr) >= ceiling
                   for pr in (getattr(team, 'prospects', None) or []))

    def superstarLockedPositions(self, brain, team, intent: dict = None) -> set:
        """See `keptStarPositions`: positions held by kept 5-star starters."""
        from constants import ROOKIE_DRAFT_SUPERSTAR_RATING
        return self.keptStarPositions(brain, team, ROOKIE_DRAFT_SUPERSTAR_RATING, intent)

    def keptStarPositions(self, brain, team, minRating, intent: dict = None) -> set:
        """Positions (Position enums) the draft skips for this team: every starting slot
        there holds a superstar the team has no reason to replace (owner, 2026-11-04).
        A superstar is rated at least `ROOKIE_DRAFT_SUPERSTAR_RATING` (the 5-star line),
        not past his longevity (`classifyArc` regressing), not retiring, and either with
        more than one season left or one the GM intends to re-sign next offseason
        (`_walkYearResignIntent`, from `SeasonManager.walkYearResignIntent`: the
        re-sign limit decides it until salaries start, the team's budget after). WR has
        two slots, so it locks only when both hold one. `minRating` is the star line:
        the 5-star lock (`superstarLockedPositions`) or the 4-star line the clear-need
        preference reads (`preferClearNeed`)."""
        from managers.frontOfficeBrain import ARC_REGRESSING
        Position = FloosPlayer.Position
        slotsByPos = {Position.QB: ['qb'], Position.RB: ['rb'], Position.WR: ['wr1', 'wr2'],
                      Position.TE: ['te'], Position.K: ['k']}
        roster = getattr(team, 'rosterDict', None) or {}
        locked = set()
        for pos, slots in slotsByPos.items():
            def isSuperstar(p):
                if p is None or getattr(p, 'willRetire', False):
                    return False
                if (getattr(p, 'termRemaining', 0) or 0) <= 1:
                    # One season left: the position stays locked only if the GM intends
                    # to re-sign him next offseason (`walkYearResignIntent`, set for
                    # the draft). With no intent read, he counts as leaving.
                    known = intent if intent is not None else (
                        getattr(self, '_walkYearResignIntent', None) or {})
                    if not known.get(getattr(p, 'id', None), False):
                        return False
                if float(getattr(p, 'playerRating', 0) or 0) < float(minRating):
                    return False
                classify = getattr(brain, 'classifyArc', None)
                if callable(classify):
                    try:
                        if classify(p) == ARC_REGRESSING:
                            return False
                    except Exception:
                        pass
                return True
            if all(isSuperstar(roster.get(s)) for s in slots):
                locked.add(pos)
        return locked

    def preferClearNeed(self, brain, team, pool, pick, intent: dict = None):
        """The pick, or a rookie of comparable upside at a position of clear need when
        the pick would sit behind a star the team is keeping (owner, 2026-11-04; see
        `ROOKIE_DRAFT_STAR_RATING`). Applied after the normal choice at every slot, so a
        top pick and a need pick obey the same rule."""
        if pick is None:
            return pick
        from constants import (ROOKIE_DRAFT_STAR_RATING, ROOKIE_DRAFT_CLEAR_NEED_RATING,
                               ROOKIE_DRAFT_NEED_CEILING_GAP)
        if pick.position not in self.keptStarPositions(brain, team, ROOKIE_DRAFT_STAR_RATING, intent):
            return pick
        floor = self.rookieCeiling(brain, team, pick) - float(ROOKIE_DRAFT_NEED_CEILING_GAP)
        options = [r for r in pool
                   if r is not pick and r.position != FloosPlayer.Position.K
                   and r.position != pick.position
                   and self.rookieCeiling(brain, team, r) >= floor
                   and self._rookieNeedBar(brain, team, r, intent=intent)
                   < float(ROOKIE_DRAFT_CLEAR_NEED_RATING)]
        if not options:
            return pick
        return max(options, key=lambda r: (
            self.rookieCeiling(brain, team, r), float(getattr(r, 'playerRating', 0) or 0),
            -self.countTeamProspectsAtPosition(team, r.position)))

    def chooseRookiePick(self, brain, team, eligible, slotNumber: int,
                         preferNeed: bool = True, intent: dict = None,
                         contractShift: int = 0, faOrder=None):
        """The pick a team makes at this slot from `eligible`. The draft calls it for each
        pick, and for the pick it would have made without the star rules (the log line
        that says when they moved one); `expectedDraftees` calls it to predict the top
        picks, so the prediction and the pick are one rule.

        ⚠️ NEED AT EVERY PICK (owner, 2026-11-06: "teams just need to be picking by need
        at all picks"). Each rookie is worth what he adds to the team's plan at his
        position over the next seasons (`rookiePlanValue`, docs/TEAM_PLAN.md): its kept
        starters, its prospects and when they take over, the free agent it can expect,
        all read through its offense/defense tilt. The top picks used to take
        the best prospect available whatever the need (`ROOKIE_DRAFT_BPA_SLOTS`, then a
        ramp into need by pick 8); the board value (`rookieBoardValue`) now prices slots
        and ranks the class publicly but no longer makes a pick.
        ⚠️ NEVER BEHIND THE TEAM'S OWN PROSPECT (`blockedByOwnProspect`): a rookie its
        pipeline already matches or beats at his position is skipped while anyone else
        is available. The need value alone mostly does this (that prospect sets the
        bar, so the rookie scores 0), but when no rookie left fills a need the
        tie-break could still land on one.
        Kickers are passed over at every slot unless a kicker is all that is left
        (owner, 2026-11-20; it was the top `ROOKIE_DRAFT_TOP_SLOTS` from 2026-10-01).
        Ties go to the rookie least blocked at his
        position, then the higher ceiling, then a position the team is thin at. Then the
        clear-need preference (`preferClearNeed`)."""
        if not eligible:
            return None
        self._planCache = {}
        self._planMarketCache = {}
        faOrder = faOrder if faOrder is not None else getattr(self, '_draftFaOrder', None)
        pool = [r for r in eligible if not self.blockedByOwnProspect(brain, team, r)] or list(eligible)
        # ⚠️ NO KICKER WHILE ANY OTHER ROOKIE IS LEFT, AT EVERY SLOT (owner, 2026-11-20).
        # A good kicker is rarely kept past his first deal (prod seasons 1-15, rated 84+ at
        # contract end: QB 95% kept, RB 85%, WR 88%, TE 60%, K 32%), so a kicker pick mostly
        # buys one contract. When no other rookie adds to the plan, the best non-kicker is
        # still the pick: a prospect the plan never promotes is sold in season (usually
        # for a first-round pick). It used to apply to the top ROOKIE_DRAFT_TOP_SLOTS only;
        # in the season-15 mock the Oysters took Jimmy Mars 3rd (their plan had no other
        # need) and two kickers went in the top 8.
        pool = [r for r in pool if r.position != FloosPlayer.Position.K] or pool
        keys = {id(r): (
            round(self.rookiePlanValue(brain, team, r, intent, contractShift, faOrder), 6),
            self.rookiePlanMargin(brain, team, r, intent, contractShift, faOrder),
            self.rookieCeiling(brain, team, r),
            -self.countTeamProspectsAtPosition(team, r.position)) for r in pool}
        choice = max(pool, key=lambda r: keys[id(r)])
        # Kept for the draft's per-pick log line (`rookieDraftPickGenerator`), best first.
        self._lastRookiePickScores = sorted(((r, keys[id(r)]) for r in pool),
                                            key=lambda x: x[1], reverse=True)
        return self.preferClearNeed(brain, team, pool, choice, intent) if preferNeed else choice

    def prospectRanking(self, brain=None, teams=None) -> list:
        """The upcoming class ranked like a published prospect list: best first by the
        PUBLIC read of what each prospect is worth (the consensus ceiling, vision 0, no
        scouting error), with no team or need attached (owner, 2026-11-04: a ranking, not
        a mock draft, which read as a team's pick). Position weighs in, so kickers fall.
        Read-only. Only the consensus read is used, so no team's brain is needed.

        ⚠️ TWO TIERS, MEASURED AGAINST THE STARTERS TEAMS HAVE (owner, 2026-11-13). A
        prospect whose public ceiling beats the league's average starter at his position
        (`averageStarterByPosition`, never below REPLACEMENT_RATING) ranks first, by how
        far he beats him times position weight and a rookie-length term; the rest rank
        below by `rookieBoardValue` (ceiling over replacement), as the whole list used to.
        Against a flat 67 the top six of the season-14 class were all QBs, while league
        QB starters average 81 and TEs 78: QBs went 4-8 picks below their rank and TEs as
        many above it. Measured against the starters, the ranking's correlation with
        where the class was drafted rose 0.82 -> 0.88 (14 replayed drafts).
        ⚠️ DISPLAY ONLY: `rookieBoardValue` is unchanged, because it prices upcoming-draft
        picks in trades and each team's own board, and the draft picks by need."""
        import trading
        from constants import REPLACEMENT_RATING
        from managers.frontOfficeBrain import positionValue
        consensus = _ConsensusBrain(brain)
        rookies = [r for r in self.activePlayers if getattr(r, 'is_upcoming_rookie', False)]
        bars = self.averageStarterByPosition(teams)

        def key(r):
            ceiling = self.rookieCeiling(consensus, None, r)
            bar = max(float(REPLACEMENT_RATING), bars.get(getattr(r.position, 'value', None),
                                                          float(REPLACEMENT_RATING)))
            try:
                posW = positionValue(r)
            except Exception:
                posW = trading.averagePositionWeight()
            over = (ceiling - bar) * posW * trading.rookieTermForSkill(ceiling)
            return (0 if over > 0 else 1, -max(0.0, over),
                    -self.rookieBoardValue(consensus, None, r), -ceiling,
                    -float(getattr(r, 'playerRating', 0) or 0))
        return sorted(rookies, key=key)

    def averageStarterByPosition(self, teams=None) -> dict:
        """{position value: the league's average starter rating there}, every team's
        rostered starters (both WR slots), for the public prospect ranking. Empty when the
        league cannot be read, which leaves the ranking on replacement level."""
        if teams is None:
            try:
                teams = getattr(self.serviceContainer.getService('team_manager'), 'teams', None)
            except Exception:
                teams = None
        slots = {1: ['qb'], 2: ['rb'], 3: ['wr1', 'wr2'], 4: ['te'], 5: ['k']}
        out = {}
        for posValue, names in slots.items():
            ratings = [float(getattr(p, 'playerRating', 0) or 0)
                       for t in (teams or []) for p in ((getattr(t, 'rosterDict', None) or {}).get(s) for s in names)
                       if p is not None]
            if ratings:
                out[posValue] = sum(ratings) / len(ratings)
        return out

    def expectedDraftees(self, brain, team, slotOwners) -> list:
        """The rookies this club will take with its top picks in the upcoming draft.

        `slotOwners` is the draft order as owning teams (slot 1 first). The top
        `ROOKIE_DRAFT_TOP_SLOTS` slots are SIMULATED: each owner in turn makes the pick
        the draft will make (`chooseRookiePick`) off its own board, so this club sees who
        the clubs ahead take rather than assuming they take its own favorites. Their
        reads are deterministic (`prospect_scouting`), so the prediction matches the
        draft unless a trade moves a pick in between. Used by re-sign decisions, which
        run before the draft.

        ⚠️ TOP SLOTS ONLY (owner, 2026-10-02: "when you have a top 3-5 pick, you should
        have a good idea of which players will be available to you"). Later slots depend
        on every club ahead, so a team there does not plan its roster around a rookie it
        may not get. A first version read slot k as the k-th best on the club's own
        board and was wrong at #3: the clubs ahead pick off their own boards, so the Bees
        let a 74 QB walk for a QB who was already gone.

        ⚠️ EVERY WALK-YEAR STARTER IS ASSUMED TO STAY. The picks are made by need, and
        the re-sign decision asking this is what decides whether those starters leave;
        counting them as gone would have a team plan to let a starter walk for a rookie
        it only drafts because the starter is walking. So a rookie is expected only
        where he is the pick with the incumbents in place, and the re-sign check then
        asks whether he replaces one.
        """
        from constants import ROOKIE_DRAFT_TOP_SLOTS
        available = [r for r in self.activePlayers if getattr(r, 'is_upcoming_rookie', False)]
        teamId = getattr(team, 'id', None)
        owners = list(slotOwners or [])[:int(ROOKIE_DRAFT_TOP_SLOTS)]
        # ⚠️ THE PREDICTED PICKS DO NOT DEPEND ON WHICH TEAM ASKS, so they are simulated once
        # per state and shared: every team's re-sign read used to re-simulate them (an
        # in-season trade pass spent 12s here, via the desk's re-sign projection). Keyed on
        # what the simulation reads: the brain, the owners, the class, and each owner's
        # roster contracts and prospects.
        def _state(o):
            roster = tuple(sorted((getattr(p, 'id', None), getattr(p, 'termRemaining', None))
                                  for p in (getattr(o, 'rosterDict', None) or {}).values() if p is not None))
            pros = tuple(sorted(getattr(p, 'id', None) for p in (getattr(o, 'prospects', None) or [])))
            return (getattr(o, 'id', None), roster, pros)
        try:
            key = (id(brain), tuple(_state(o) for o in owners),
                   tuple(sorted(getattr(r, 'id', None) for r in available)))
        except Exception:
            key = None
        cache = self.__dict__.setdefault('_expectedDrafteesCache', {})
        if key is not None and key in cache:
            return [r for owner, r in cache[key] if getattr(owner, 'id', None) == teamId]
        if len(cache) > 64:
            cache.clear()
        picks = []
        out = []
        try:
            for slot, owner in enumerate(owners, start=1):
                if not available:
                    break
                stays = {getattr(p, 'id', None): True
                         for p in (getattr(owner, 'rosterDict', None) or {}).values()
                         if p is not None and (getattr(p, 'termRemaining', 99) or 99) <= 1}
                locked = self.superstarLockedPositions(brain, owner, stays)
                eligible = [r for r in available if self.hasOpenProspectSlot(owner, r.position)
                            and r.position not in locked]
                pick = self.chooseRookiePick(brain, owner, eligible, slot, intent=stays,
                                             contractShift=1, faOrder=slotOwners)
                if pick is None:
                    continue
                available.remove(pick)
                picks.append((owner, pick))
                if getattr(owner, 'id', None) == teamId:
                    out.append(pick)
        except Exception:
            return []
        if key is not None:
            cache[key] = picks
        return out

    def countTeamProspectsAtPosition(self, team, position) -> int:
        """How many prospects this team already holds at a given Position enum. A held
        washout (`isHeldWashout`) does not count: he is leaving once the FA draft fills
        his slot, so he must not block the rookie draft from taking a prospect there."""
        return sum(1 for p in getattr(team, 'prospects', [])
                   if p.position == position and not isHeldWashout(p))

    def hasOpenProspectSlot(self, team, position) -> bool:
        """True if the team can hold another prospect at this position."""
        from constants import PROSPECT_SLOT_CAP_PER_POSITION
        return self.countTeamProspectsAtPosition(team, position) < PROSPECT_SLOT_CAP_PER_POSITION

    def findPickBuyer(self, skipper, available, candidateTeams, season,
                      slotByTeamId=None):
        """Somebody who CAN use this selection, and will pay next year's pick for it.

        ⚠️ A SKIPPED PICK IS A DESTROYED ASSET, AND THE CLUB COULD NOT HAVE SEEN IT COMING
        (owner, 2026-09-15: "the issue probably comes up when teams only have prospect
        spots for 1 or two positions but there's no prospects left at those positions,
        which teams won't be able to predict ahead of time. ideally, teams should be able
        to trade their pick in the moment if they cant pick anyone, or get some kind of
        compensation"). ⚠️ **MEASURED, AND IT IS EXACTLY THAT CASE**: over six seasons the
        skip fired twice, **both `no_eligible_rookies` and ZERO `pipeline_full`** — the
        `PROSPECT_SLOT_CAP_PER_POSITION` ceiling never binds, so nobody is skipping through
        a choice they made. They are skipping because the board emptied at the one or two
        positions they had room for, which is knowable only when they are on the clock.

        ⚠️ ONLY `current_owner_id` MOVES, ON A ROW THAT ALREADY EXISTS. The right to select
        HERE is the order position rather than a row, and this season's rows are already
        stamped used by `_applyPickOwnership` — so the trade is "you pick in my slot, I take
        your pick next year", which needs no new row and cannot collide with
        `_ensureDraftPicks` (one row per club per season, and next season's already exists).

        ⚠️ THE BUYER MUST STILL OWN ITS OWN NEXT-SEASON PICK. A club that already traded it
        has nothing to pay with, and taking a pick it merely holds would let a club launder
        a third party's pick through a slot nobody could use.

        ⚠️ `candidateTeams` IS THE LEAGUE, NOT THE DRAFT ORDER. The order is a list of
        OWNERS — a club that sold its own pick does not appear in it at all, and that is
        precisely a club that might want back into this draft. Passing the order would
        exclude the most motivated buyers and silently shrink the market to whoever already
        had a selection.

        ⚠️ AND THE BUYER HAS TO COME OUT AHEAD, WHICH MOSTLY IT DOES NOT (owner,
        2026-09-15: *"the buying club may be buying a worse pick than what theyd get with
        the pick they gave up. I imagine most of the time when this happens its towards the
        end of the draft"*). Exactly so, and it is structural rather than incidental: a
        board only empties at a club's open positions once most of the class is gone, so
        these slots are late by construction — and a late slot is worth **less than any
        future pick** (slot 24 prices at 5.6 against 9.8 for a mid pick a year out; slot 28
        at 0.2). Unpriced, this would have swapped a real asset for a dead one and called
        it compensation.

        ⚠️ VALUED ON THE PLAYER ACTUALLY THERE, NOT ON THE SLOT'S EXPECTATION. `pickValue`
        prices a slot by what the class USUALLY yields there, which is near zero at the
        back — but this board emptied unevenly, and the specific man still sitting on it at
        a position this club has room for may be worth a good deal more than slot 30
        implies. What the buyer is being offered is that player, so that is what it prices.
        """
        from database.connection import get_session
        from database.models import DraftPick
        from floosball_player import Position

        skipperId = getattr(skipper, 'id', None)
        candidates = []
        for team in candidateTeams:
            tid = getattr(team, 'id', None)
            if tid is None or tid == skipperId:
                continue
            openPositions = [pos for pos in (Position.QB, Position.RB, Position.WR,
                                             Position.TE, Position.K)
                             if self.hasOpenProspectSlot(team, pos)]
            locked = self.superstarLockedPositions(getattr(self, '_draftBrain', None), team)
            eligible = [r for r in available
                        if r.position in openPositions and r.position not in locked]
            if eligible:
                candidates.append((team, eligible))
        if not candidates:
            self.lastPickShopOutcome = 'no_buyer'
            return None, None

        session = get_session()
        try:
            owns = {r.original_team_id for r in session.query(DraftPick).filter_by(
                season=int(season) + 1, round_number=1).all()
                if r.current_owner_id == r.original_team_id and not r.used}
            # ⚠️ NEVER A TEAM'S LAST PICK IN ITS NEXT TWO DRAFTS (owner, 2026-11-04): it
            # pays with next season's pick, so it must hold another in the window.
            from collections import Counter
            from constants import TRADE_PICK_SHORT_DRAFTS
            window = range(int(season) + 1, int(season) + 1 + int(TRADE_PICK_SHORT_DRAFTS))
            held = Counter(r.current_owner_id for r in session.query(DraftPick).filter(
                DraftPick.season.in_(list(window)), DraftPick.used == False).all())  # noqa: E712
            owns = {tid for tid in owns if held.get(tid, 0) >= 2}
        except Exception as e:
            logger.warning(f"Could not read next season's picks: {e}")
            owns = set()
        finally:
            session.close()

        candidates = [(t, e) for t, e in candidates if getattr(t, 'id', None) in owns]
        if not candidates:
            self.lastPickShopOutcome = 'nobody_could_pay'
            return None, None

        import trading
        from managers.frontOfficeBrain import FrontOfficeBrain, positionValue
        brain = getattr(self, '_draftBrain', None) or FrontOfficeBrain(self)
        slotByTeamId = slotByTeamId or {}

        def bestFor(team, eligible):
            # The same board the draft itself picks from.
            return max(eligible, key=lambda r: self.rookieBoardValue(brain, team, r))

        def worthIt(team, eligible):
            """(does this beat their own next-season pick, by how much)."""
            best = bestFor(team, eligible)
            gain = self.rookieBoardValue(brain, team, best)
            # What they give up: their own pick a year out, which regresses toward the
            # middle of the draft because nobody knows where they finish.
            cost = trading.pickValue(
                slotByTeamId.get(getattr(team, 'id', None), 16), 1)
            return gain - cost, gain, cost

        priced, refused = [], []
        for team, eligible in candidates:
            try:
                margin, gain, cost = worthIt(team, eligible)
            except Exception:
                continue
            if margin > 0:
                priced.append((margin, team, eligible))
            else:
                refused.append((team, gain, cost, bestFor(team, eligible)))
        if not priced:
            # ⚠️ "Nobody wanted it" and "nobody could use it" are DIFFERENT outcomes and a
            # single skip line cannot tell them apart — one says the board is empty, the
            # other says the slot is genuinely worth less than a future pick. Recorded so
            # the split is measurable rather than inferred.
            self.lastPickShopOutcome = ('refused_on_price' if refused else 'no_buyer')
            # ⚠️ WHAT THE MARKET SAID IT WAS WORTH, kept for the forfeit payout. The slot
            # is worth the best offer anybody would have made on it, and that offer LOST to
            # a future pick — which is what makes paying it out provably less than selling.
            self.lastPickShopBestPlayer = None
            self.lastPickShopBestCost = 0.0
            if refused:
                best = max(refused, key=lambda r: r[1])
                self.lastPickShopBestPlayer = best[3]
                self.lastPickShopBestCost = best[2]
                logger.info(f"Rookie draft: {len(refused)} club(s) could use the slot but "
                            f"none would pay — best offer was worth {best[1]:.1f} "
                            f"against a future pick's {best[2]:.1f}")
            return None, None
        self.lastPickShopOutcome = 'traded'
        # ⚠️ WHOEVER GAINS MOST, not whoever merely clears — the same rule the trade market
        # settles an auction by. Ranking on the rookie's raw rating instead would make
        # every club value the class identically and the choice arbitrary.
        margin, team, eligible = max(priced, key=lambda x: x[0])
        return team, eligible

    def forfeitPayoutFor(self, skipper, available) -> int:
        """Floobits owed to a club whose draft slot nobody would buy.

        ⚠️ NO NEW EXCHANGE RATE. `cutFeeFor` already converts "seasons of control x surplus
        over replacement" into Floobits at `CUT_FEE_RATE`, and that is the same quantity
        `playerValue` is built from — so the slot is paid at the rate the league already
        uses for control destroyed, with nothing invented.

        ⚠️ PRICED ON THE PLAYER THE BEST INTERESTED CLUB WOULD HAVE TAKEN — not on the slot
        number, and NOT on the best man left on the board. Two different traps:

          * the SLOT expects a replacement-level player this late and pays **0F at slot
            30**, i.e. cosmetic exactly where it is owed;
          * the BEST ON THE BOARD may be someone nobody can use. Measured, an 88 sitting
            unusable paid **3,150F against a sale worth ~705F** — so passing outpaid
            selling **4.5x** and a club would want to be unable to pick. That inversion is
            the whole exploit, and it is why the payout follows the MARKET's read: the best
            offer anyone would have made, which by construction LOST to a future pick.

        ⚠️ AND IT IS CAPPED BELOW THE SALE ANYWAY (`FORFEIT_PAYOUT_RATE`). The market read
        is an offer in value units and the cap is in Floobits, so the two are not the same
        arithmetic — belt and braces on the one property that must hold.

        ⚠️ FLOORED AT ZERO, like the cut fee. A board holding nothing above replacement is
        worth nothing, and this must never become a way to EARN by passing.
        """
        from constants import (REPLACEMENT_RATING, CUT_FEE_RATE, FORFEIT_PAYOUT_RATE,
                               FORFEIT_PAYOUT_ENABLED)
        import trading
        if not FORFEIT_PAYOUT_ENABLED:
            return 0
        best = getattr(self, 'lastPickShopBestPlayer', None)
        if best is None:
            # Nobody in the league could have used any of it — there is no market read,
            # and a slot nobody can use is worth nothing.
            return 0
        skill = float(getattr(best, 'playerRating', 0) or 0)
        surplus = max(0.0, skill - REPLACEMENT_RATING)
        if surplus <= 0:
            return 0
        term = trading.rookieTermForSkill(skill)
        payout = term * surplus * CUT_FEE_RATE
        # The consolation must be worth less than the sale that did not happen.
        cost = float(getattr(self, 'lastPickShopBestCost', 0.0) or 0.0)
        if cost > 0:
            saleInF = cost / max(0.01, trading.averagePositionWeight()) * CUT_FEE_RATE
            payout = min(payout, saleInF * FORFEIT_PAYOUT_RATE)
        return int(round(max(0.0, payout)))

    def payForfeitedSlot(self, skipper, amount: int) -> bool:
        """Credit the club's Treasury. Best-effort: the draft must not die on the economy."""
        if amount <= 0:
            return False
        try:
            from database.connection import get_session
            from managers.facilitiesManager import addTreasury
        except Exception:
            return False            # facilities economy unavailable — do not block the draft
        teamId = getattr(skipper, 'id', None)
        if teamId is None:
            return False
        session = get_session()
        try:
            addTreasury(session, teamId, int(amount))
            session.commit()
            return True
        except Exception as e:
            logger.warning(f"Could not pay forfeited slot: {e}")
            try:
                session.rollback()
            except Exception:
                pass
            return False
        finally:
            session.close()

    def handOverNextSeasonPick(self, buyer, skipper, season) -> bool:
        """Move the buyer's next-season pick to the club that could not use this one."""
        from database.connection import get_session
        from database.models import DraftPick
        session = get_session()
        try:
            row = session.query(DraftPick).filter_by(
                season=int(season) + 1, round_number=1,
                original_team_id=getattr(buyer, 'id', None)).first()
            if row is None or row.current_owner_id != row.original_team_id:
                return False
            row.current_owner_id = getattr(skipper, 'id', None)
            session.commit()
            return True
        except Exception as e:
            logger.warning(f"Could not hand over next season's pick: {e}")
            try:
                session.rollback()
            except Exception:
                pass
            return False
        finally:
            session.close()

    def rookieDraftPickGenerator(self, rookies: List, draftOrder: List,
                                 leagueHighlights: list = None, brain=None,
                                 season: int = None, leagueTeams: List = None,
                                 resignIntent: dict = None):
        """The rookie draft — yields one event at a time for live broadcasting,
        mirroring `freeAgencyPickGenerator`.

        Yields dicts keyed on 'type': 'on_clock', 'pick', 'skip', 'complete'. Roster
        mutations happen in place as each pick is yielded, so backend state is always
        current and a mid-draft crash leaves a consistent league. `seasonManager` drives
        it with per-pick broadcasts and timing delays.

        ⚠️ NO FAN BALLOT. The old version took a per-team ranked ballot and picked the
        fan's man when he was available. The autonomous front office is the decider
        everywhere else and `_promoteProspectsAutonomously` is the pattern for replacing
        a ballot-driven decision with a brain-driven one.

        ⚠️ EACH CLUB DRAFTS OFF ITS OWN BOARD, WHICH IS THE POINT OF THE WHOLE FEATURE.
        The old scorer was `(playerRating, -prospectsHere)` — raw current rating, so
        every club ranked the class identically and the draft was a queue. A prospect's
        value is his PROJECTION, and three multiplicative terms sit on the ceiling gap:
        the credit, the GM's `playerDevelopment` lean, and its scouting vision. A weak
        front office sees a headline prospect as exactly what he is today; an elite one
        sees seven points of upside on the same player — and it is right to, because it
        will actually realise more of the ceiling.

        ⚠️ AND THE ENTRY DISCOUNT IS WHY RAW RATING IS ESPECIALLY WRONG HERE. A prospect
        debuts `PROSPECT_ENTRY_DISCOUNT` (11) points below his true skill, so pricing
        him at today's number undervalues every prospect in the class by about that
        much and ranks them by how little they were discounted.
        """
        from floosball_player import Position
        picks = []
        available = list(rookies)
        if brain is None:
            from managers.frontOfficeBrain import FrontOfficeBrain
            brain = FrontOfficeBrain(self)
        self._draftBrain = brain
        # The team plan reads the free agent each team can expect at its FA pick, and the
        # FA draft runs in this same order; and the league's teams for the side tilt.
        self._draftFaOrder = list(draftOrder)
        if leagueTeams and not getattr(brain, 'leagueTeams', None):
            brain.leagueTeams = list(leagueTeams)
        # Who each team intends to re-sign next offseason, read by
        # `superstarLockedPositions`; the caller clears it once the draft is over.
        self._walkYearResignIntent = resignIntent or {}
        # A club's own draft position, used to price the future pick it would give up.
        slotByTeamId = {}
        for i, t in enumerate(draftOrder):
            slotByTeamId.setdefault(getattr(t, 'id', None), i + 1)

        for slotNumber, onTheClock in enumerate(draftOrder, start=1):
            if not available:
                break
            team = onTheClock
            teamAbbr = getattr(team, 'abbr', team.name[:3].upper())

            openPositions = [pos for pos in (Position.QB, Position.RB, Position.WR,
                                             Position.TE, Position.K)
                             if self.hasOpenProspectSlot(team, pos)]
            # A position a superstar holds is not drafted at all, even by a top pick
            # (owner, 2026-11-04). If nothing else is left the slot goes through the
            # same trade-or-compensate path as a slot nobody can use.
            locked = self.superstarLockedPositions(brain, team)
            # The pool before the superstar lock, kept so a pick the two star rules
            # changed can say what it would have been (logged below).
            unlocked = [r for r in available if r.position in openPositions]
            eligible = [r for r in unlocked if r.position not in locked]
            if not eligible:
                reason = 'pipeline_full' if not openPositions else 'no_eligible_rookies'
                # ⚠️ TRADE THE SLOT RATHER THAN BURN IT. A skipped pick is an asset
                # destroyed, and the club could not have foreseen it — measured, every
                # skip is `no_eligible_rookies`, i.e. the board emptied at the one or two
                # positions it had room for, which is knowable only on the clock. See
                # `findPickBuyer`.
                buyer, buyerEligible = (None, None)
                # With trading off the slot is not sold for a future pick: it is skipped
                # and the team is compensated (below).
                from constants import tradingEnabled
                if season is not None and tradingEnabled():
                    try:
                        buyer, buyerEligible = self.findPickBuyer(
                            team, available, leagueTeams or draftOrder, season,
                            slotByTeamId=slotByTeamId)
                    except Exception as e:
                        logger.warning(f"Rookie draft: could not shop the pick: {e}")
                if buyer is not None and self.handOverNextSeasonPick(buyer, team, season):
                    logger.info(f"Rookie draft: {team.name} could not use its pick — "
                                f"traded the slot to {buyer.name} for their S{int(season)+1} pick")
                    if leagueHighlights is not None:
                        leagueHighlights.insert(0, {'event': {'text':
                            f"{team.name} traded their draft slot to {buyer.name} "
                            f"for a Season {int(season) + 1} pick"}})
                    yield {'type': 'pick_traded', 'team': team.name, 'teamAbbr': teamAbbr,
                           'to': buyer.name,
                           'toAbbr': getattr(buyer, 'abbr', buyer.name[:3].upper()),
                           'forSeason': int(season) + 1, 'reason': reason}
                    team = buyer
                    teamAbbr = getattr(team, 'abbr', team.name[:3].upper())
                    eligible = buyerEligible
                else:
                    why = getattr(self, 'lastPickShopOutcome', 'no_buyer')
                    # ⚠️ PAID, NOT SIMPLY LOST. Nobody would give a future pick for this
                    # slot — correctly, it is worth less than one — but that does not make
                    # it worth NOTHING, and the club did nothing to deserve losing it.
                    payout = self.forfeitPayoutFor(team, available)
                    paid = self.payForfeitedSlot(team, payout) if payout > 0 else False
                    logger.info(f"Rookie draft: {team.name} "
                                + ("skipped (all prospect slots full)"
                                   if reason == 'pipeline_full'
                                   else "passed (nobody at an open position)")
                                + f" [shop: {why}]"
                                + (f" compensated {payout}F" if paid else ""))
                    if paid and leagueHighlights is not None:
                        leagueHighlights.insert(0, {'event': {'text':
                            f"{team.name} could not use their draft slot and received "
                            f"{payout:,}F in compensation"}})
                    yield {'type': 'skip', 'team': team.name, 'teamAbbr': teamAbbr,
                           'reason': reason, 'payout': payout if paid else 0}
                    continue

            yield {'type': 'on_clock', 'team': team.name, 'teamAbbr': teamAbbr}

            # ⚠️ A ROOKIE THE PLAN COUNTED ON IS DRAFTED IF HE IS STILL THERE (team plan
            # stage 3, docs/TEAM_PLAN.md). The re-sign step let a starter go because this
            # team expected to take him; the draft used to re-decide, by then seeing the
            # full free-agent pool, and take someone else (season-13 snapshot: the Trains
            # let a 76 WR go for Griffin Star, took Ivy Linguine #2, and the Jetskis took
            # Griffin Star #3).
            committed = PlayerManager.committedRookie(self, team, eligible)
            self._lastRookiePickScores = None
            pick = committed or self.chooseRookiePick(brain, team, eligible, slotNumber)
            if committed is not None:
                logger.info(f"Team plan: {team.name} drafts {committed.name} #{slotNumber} as planned")
            else:
                # WHY THIS PICK (owner, 2026-11-22): a pick prod made could not be explained
                # afterwards, because a replay draws the GMs' scouting misreads afresh. Each
                # candidate's plan value, how blocked he is at his position (margin) and the
                # team's read of his ceiling, best first, so the reasoning is in the log.
                try:
                    scores = self._lastRookiePickScores or []
                    def _fmt(r, k):
                        return (f"{r.name} ({r.position.name}, value {k[0]:.1f}, "
                                f"margin {k[1]:.1f}, ceiling {k[2]:.0f})")
                    chosen = next((k for r, k in scores if r is pick), None)
                    others = [_fmt(r, k) for r, k in scores if r is not pick][:4]
                    logger.info(
                        f"Rookie draft pick: {team.name} #{slotNumber} took "
                        + (_fmt(pick, chosen) if chosen else f"{pick.name} ({pick.position.name})")
                        + ("; next: " + "; ".join(others) if others else ""))
                except Exception as e:
                    logger.debug(f"pick reasoning unavailable: {e}")
            # Say when the star rules moved the pick (the superstar lock, or comparable
            # upside at a clear need), and what it would have been without them.
            try:
                plain = self.chooseRookiePick(brain, team, unlocked, slotNumber,
                                              preferNeed=False)
                if plain is not None and plain is not pick:
                    why = ('superstar lock' if plain.position in locked
                           else 'clear need')
                    logger.info(
                        f"Rookie draft star rule: {team.name} #{slotNumber} took "
                        f"{pick.name} ({pick.position.name}, ceiling "
                        f"{self.rookieCeiling(brain, team, pick):.0f}) over {plain.name} "
                        f"({plain.position.name}, ceiling "
                        f"{self.rookieCeiling(brain, team, plain):.0f}) [{why}]")
            except Exception as e:
                logger.debug(f"star-rule comparison unavailable: {e}")
            available.remove(pick)

            pick.is_prospect = True
            pick.is_upcoming_rookie = False
            pick.drafting_team_id = team.id
            pick.homeTeamId = team.id          # a 'hometown' free agent's discount goes here
            pick.prospect_seasons = 0
            pick.team = 'Prospect'
            if not hasattr(team, 'prospects') or team.prospects is None:
                team.prospects = []
            team.prospects.append(pick)
            if pick not in self.activePlayers:
                self.activePlayers.append(pick)
            self.addToPositionList(pick)
            # Assign the number now so a promoted prospect never shows #0.
            team.assignPlayerNumber(pick)

            pickRecord = {
                "teamId": team.id, "teamName": team.name, "teamAbbr": teamAbbr,
                "playerId": pick.id, "playerName": pick.name,
                "position": pick.position.name,
                "rating": round(pick.playerRating, 1),
                "tier": pick.playerTier.name,
            }
            picks.append(pickRecord)

            if leagueHighlights is not None:
                leagueHighlights.insert(0, {'event': {'text':
                    f"{team.name} drafted {pick.name} "
                    f"({pick.position.name}, {pick.playerTier.name})"}})

            yield {'type': 'pick', **pickRecord}

        # ⚠️ NOBODY IS LEFT IN LIMBO. The draft is the ONE thing that clears
        # `is_upcoming_rookie`; a rookie left holding the flag is stranded forever. Since
        # the class is bigger than the draft (ROOKIE_CLASS_PER_TEAM), the undrafted wash
        # out, except those a position needs to stay at the supply floor, who become free
        # agents (washOutUndrafted).
        numTeams = len(leagueTeams or [])
        if not numTeams:
            try:
                numTeams = len(getattr(self.serviceContainer.getService('team_manager'), 'teams', None) or [])
            except Exception:
                numTeams = 0
        numTeams = numTeams or len(draftOrder)
        outcome = self.washOutUndrafted(list(available), numTeams)
        undrafted = outcome['kept']

        self.sortPlayersByPosition()
        logger.info(f"Rookie draft complete: {len(picks)} drafted, {len(undrafted)} undrafted "
                    f"kept as free agents (every kicker, plus position supply), {len(outcome['washedOut'])} "
                    f"washed out")
        yield {'type': 'complete', 'picks': picks, 'undrafted': undrafted}




    def snapshotRatingsForSeason(self, season: int) -> int:
        """Record every player's current rating into player_rating_history.

        Called at season start (after the prior offseason's training has
        applied) so each row captures the rating the player carries into
        that season. Idempotent via UNIQUE(player_id, season) — reruns
        update the existing row rather than creating duplicates.
        """
        try:
            from database.models import PlayerRatingHistory as DBHistory
        except ImportError:
            return 0
        if not (DATABASE_AVAILABLE and USE_DATABASE and self.db_session):
            return 0

        # Everyone with a rating — rostered, FA, prospects, upcoming rookies, retired
        allPlayers = list(self.activePlayers) + [
            p for p in self.retiredPlayers if p not in self.activePlayers
        ]
        snapshots = 0
        for player in allPlayers:
            rating = getattr(player, 'playerRating', None)
            if rating is None:
                continue
            existing = self.db_session.query(DBHistory).filter_by(
                player_id=player.id, season=season
            ).first()
            if existing is None:
                self.db_session.add(DBHistory(
                    player_id=player.id,
                    season=season,
                    rating=int(round(rating)),
                    offensive_rating=getattr(player, 'offensiveRating', None),
                    defensive_rating=getattr(player, 'defensiveRating', None),
                ))
                snapshots += 1
            else:
                existing.rating = int(round(rating))
                existing.offensive_rating = getattr(player, 'offensiveRating', None)
                existing.defensive_rating = getattr(player, 'defensiveRating', None)
        try:
            self.db_session.commit()
        except Exception as e:
            self.db_session.rollback()
            logger.warning(f"Rating history snapshot failed for season {season}: {e}")
            return 0
        logger.info(f"Rating history: snapshotted {snapshots} new entries for season {season}")
        return snapshots

    def rebaseRatingHistoryForRemap(self, remapSeason: int, dryRun: bool = False) -> dict:
        """The one-time parity re-map (remapPoolToTrueSkill) deflated every player's
        CURRENT rating at `remapSeason`, but the stored progression history for the
        seasons BEFORE it is still on the old inflated scale — so the profile chart
        shows a cliff at the (remapSeason-1 -> remapSeason) boundary.

        Rebase each player's pre-remap rows by the SAME factor their own rating
        dropped at the boundary (r_remap / r_latestPreRemap), applied to `rating`
        (and offensive/defensive_rating for consistency). This preserves the SHAPE
        of the old trajectory while landing it smoothly on the new scale. Approximate
        by design (the ask is 'drop each point by the same % the current rating drops
        by', not exact re-derivation).

        Idempotent: a player whose latest pre-remap row no longer sits meaningfully
        above their remap-season row (already rebased, or never deflated) is skipped.
        Only DEFLATIONS are smoothed (a boundary that rose is left alone). Returns a
        summary dict; pass dryRun=True to preview without writing."""
        from database.models import PlayerRatingHistory as DBHistory
        if not (DATABASE_AVAILABLE and USE_DATABASE and self.db_session):
            return {"eligible": 0, "rebased": 0, "rowsChanged": 0, "sample": []}
        EPS = 0.02        # ignore boundaries within ~2% (no real cliff / already done)
        FLOOR = 40        # never scale a rating below this
        rows = self.db_session.query(DBHistory).order_by(
            DBHistory.player_id, DBHistory.season
        ).all()
        byPlayer: dict = {}
        for r in rows:
            byPlayer.setdefault(r.player_id, []).append(r)

        eligible = rebased = rowsChanged = 0
        sample = []
        for pid, prows in byPlayer.items():
            remapRow = next((r for r in prows if r.season == remapSeason), None)
            preRows = [r for r in prows if r.season < remapSeason]
            if remapRow is None or not preRows or not remapRow.rating:
                continue
            latestPre = max(preRows, key=lambda r: r.season)
            if not latestPre.rating:
                continue
            eligible += 1
            # Only smooth a genuine downward cliff (idempotent on a re-run).
            if latestPre.rating <= remapRow.rating * (1 + EPS):
                continue
            ratio = remapRow.rating / latestPre.rating
            changedHere = False
            for r in preRows:
                for attr in ('rating', 'offensive_rating', 'defensive_rating'):
                    v = getattr(r, attr, None)
                    if v:
                        nv = int(max(FLOOR, min(100, round(v * ratio))))
                        if nv != v:
                            if not dryRun:
                                setattr(r, attr, nv)
                            changedHere = True
                            rowsChanged += 1
            if changedHere:
                rebased += 1
                if len(sample) < 8:
                    sample.append({
                        "playerId": pid, "ratio": round(ratio, 3),
                        "boundary": f"s{latestPre.season}:{latestPre.rating}->s{remapSeason}:{remapRow.rating}",
                    })
        if not dryRun and rowsChanged:
            try:
                self.db_session.commit()
            except Exception as e:
                self.db_session.rollback()
                logger.warning(f"Rating-history rebase failed for remapSeason {remapSeason}: {e}")
                return {"eligible": eligible, "rebased": 0, "rowsChanged": 0, "sample": [], "error": str(e)}
        logger.info(f"Rating-history rebase (remapSeason={remapSeason}, dryRun={dryRun}): "
                    f"{rebased}/{eligible} players, {rowsChanged} rows")
        return {"eligible": eligible, "rebased": rebased, "rowsChanged": rowsChanged, "sample": sample}

    def freezeLegacyDevelopmentArc(self, dryRun: bool = False) -> dict:
        """One-time fix for a pool re-mapped by the OLD remap, which handed existing
        players (rostered vets, FAs, AND pipeline prospects) a development runway —
        debut below trueSkill, potential above — so they wrongly surface 'Expected'/
        'Ceiling' growth lines despite being old-scheme players that don't develop.

        Freeze every RE-MAPPED player AT their current level (trueSkill = potential =
        current). A re-mapped player is fingerprinted by `potentialSkillRating <=
        skillRating` — the re-map stamps the composite potential down to current
        (playerManager.remapPoolToTrueSkill). Freshly-generated rookies keep
        `potentialSkillRating > skillRating` (real composite headroom) and their
        genuine arc, so they're preserved regardless of is_prospect/is_upcoming_rookie
        flags or how far into the season this runs. Freezes DOWN, so playerRating
        (derived from current attrs only) is unchanged — no rating/history/snapshot
        impact. Idempotent; a no-op on a pool re-mapped with the corrected remap
        (everyone already frozen). See docs/PARITY_PROSPECT_PLAN.md Phase 3."""
        from floosball_player import _TRUESKILL_ATTR_TRIPLES
        frozen = 0
        attrsChanged = 0
        for p in self.activePlayers:
            if getattr(p, 'serviceTime', None) == FloosPlayer.PlayerServiceTime.Retired:
                continue
            attrs = getattr(p, 'attributes', None)
            if attrs is None:
                continue
            # New-scheme rookies keep their arc — fingerprint: composite potential
            # above current. The re-map stamps this DOWN to current on everyone it
            # processed, so `<=` marks an old-scheme (re-mapped) player.
            if (getattr(attrs, 'potentialSkillRating', 0) or 0) > (getattr(attrs, 'skillRating', 0) or 0):
                continue
            changedHere = False
            for base, trueName, potName in _TRUESKILL_ATTR_TRIPLES:
                cur = getattr(attrs, base, 0) or 0
                if cur <= 0:
                    continue
                for name in (trueName, potName):
                    if (getattr(attrs, name, 0) or 0) > cur:
                        if not dryRun:
                            setattr(attrs, name, cur)
                        changedHere = True
                        attrsChanged += 1
            if changedHere:
                frozen += 1
        if not dryRun and frozen:
            self.savePlayerData()
        logger.info(f"Freeze legacy dev-arc (dryRun={dryRun}): {frozen} players, {attrsChanged} attrs")
        return {"frozen": frozen, "attrsChanged": attrsChanged}

    def cullUnsignedPool(self, seasonNumber: int) -> dict:
        """Remove players who NEVER REACHED A ROSTER and have sat unsigned past a grace
        window. Returns a summary dict.

        The draft adds one intake class a season against a fixed 192 roster spots and a
        replacement need near 19, leaving roughly 13 a season with nowhere to go. That
        surplus is not harmless: growing the candidate population raises the bar through
        pure selection pressure, with no change to how players are generated —
        resampling the live rating distribution, a pool of 400 puts 63% of rosters at
        four stars against today's 35%. Every team ending up with four-star players is
        the one outcome this feature must not produce.

        ⚠️ IT MUST EXCLUDE `is_prospect`, `drafting_team_id` AND `is_upcoming_rookie`.
        Every one of them carries `seasonsPlayed == 0` BY DEFINITION, so the naive
        predicate deletes the class it has just drafted — and the class it is about to.

        ⚠️ REMOVAL, NOT RETIREMENT, AND ONLY FOR THIS POPULATION. A never-rostered
        player has no game rows, no season rows and no cards (`generateSeasonTemplates`
        requires a real teamId), so there is nothing of his to orphan. Anyone who has
        PLAYED keeps his record — today's free agents hold 2,782 game-stat rows and 253
        user-owned cards between them, and hard-removing one of those would tear a card
        out of somebody's collection. Never played -> remove. Played -> retire.

        ⚠️ AND "NEVER PLAYED" IS ASKED OF THE RECORD ITSELF, NOT OF `seasonsPlayed`.
        The plan specified `seasonsPlayed == 0`, and that field cannot answer this
        question: `_handlePlayerSeasonProgression` increments it for EVERY active player
        who is not a prospect — INCLUDING AN UNSIGNED FREE AGENT WHO NEVER TOOK A SNAP.
        So a washout released into the pool reads `seasonsPlayed == 1` after sitting
        there for one season, and the predicate excludes him forever. Measured over nine
        simulated seasons, the never-played set was never anything but that year's fresh
        washouts, NOTHING ever cleared the two-season grace window, and the cull removed
        exactly ZERO players while the four-star share climbed 23% -> 39%. The cull was
        inert and looked identical to a healthy pool.

        ⚠️ THE RECORD TEST IS ALSO THE SAFETY TEST, which is why it is worth the query.
        "He is eligible" and "removing him destroys nothing" are then the SAME condition
        and cannot drift apart — a proxy field can go stale against the rows it stands
        for, and this one did.

        ⚠️ AND THE NAME COMES BACK AS THE BASE, WITH NO Jr. `_recyclePlayerName` always
        advances the ladder, and a rung is earned precisely BECAUSE the holder is gone —
        minting a Junior for a man who never played invents a father nobody ever saw,
        which is the exact fault that left 39 orphaned variants on the season-1
        production database. It also skips the `NAME_REUSE_DELAY_SEASONS` hold: that
        hold exists so a FAMILIAR name does not reappear, and nobody is familiar with a
        player who never played a down.
        """
        from constants import (CULL_ENABLED, CULL_MIN_POOL_SEASONS,
                               CULL_RATING_FRACTION_OF_MEAN)
        if not CULL_ENABLED:
            return {"removed": [], "bar": None}

        # The bar is relative to the league's OWN mean, so it cannot go stale when the
        # rating curve moves. Measured over ROSTERED players — the standard the pool is
        # failing to meet is the standard of a player who actually has a job.
        teamManager = self.serviceContainer.getService('team_manager')
        rostered = []
        for team in getattr(teamManager, 'teams', None) or []:
            for p in (getattr(team, 'rosterDict', None) or {}).values():
                if p is not None:
                    rostered.append(float(getattr(p, 'playerRating', 0) or 0))
        if len(rostered) < 10:
            logger.info("Cull skipped — not enough rostered players to set a bar")
            return {"removed": [], "bar": None}
        bar = (sum(rostered) / len(rostered)) * CULL_RATING_FRACTION_OF_MEAN

        removed = []
        candidates = []
        # ⚠️ COUNTED, NOT JUST FILTERED. "0 removed" is indistinguishable between "the
        # pool is healthy" and "the predicate matches nothing", and those need opposite
        # responses — the cull sat inert for four seasons looking exactly like the first.
        seen = {'pooled': 0, 'pastGrace': 0, 'underBar': 0, 'neverPlayed': 0}
        for player in list(self.freeAgents):
            if getattr(player, 'is_prospect', False) or getattr(player, 'drafting_team_id', None):
                continue                                    # in somebody's pipeline
            if getattr(player, 'is_upcoming_rookie', False):
                continue                                    # this season's draft class
            seen['pooled'] += 1
            if (getattr(player, 'freeAgentYears', 0) or 0) < CULL_MIN_POOL_SEASONS:
                continue                                    # still inside the grace window
            seen['pastGrace'] += 1
            if float(getattr(player, 'playerRating', 0) or 0) >= bar:
                continue                                    # good enough to keep waiting
            seen['underBar'] += 1
            candidates.append(player)

        # ⚠️ ONE BATCHED QUESTION, NOT N+1. The record test runs over the whole shortlist
        # in three queries rather than three per player; the pool reaches ~150 in a
        # mature league and this runs inside the offseason's hot path.
        hasRecord = self._playersWithARecord([p.id for p in candidates if getattr(p, 'id', None)])
        for player in candidates:
            if getattr(player, 'id', None) in hasRecord:
                continue                                    # he has a record; he retires
            seen['neverPlayed'] += 1
            removed.append({
                "playerId": getattr(player, 'id', None),
                "name": player.name,
                "position": player.position.name,
                "rating": round(getattr(player, 'playerRating', 0), 1),
            })
            self._removeUnsignedPlayer(player)

        logger.info(f"Cull: bar {bar:.1f}; pool {seen['pooled']}, past the "
                    f"{CULL_MIN_POOL_SEASONS}-season grace window {seen['pastGrace']}, "
                    f"under the bar {seen['underBar']}, no record {seen['neverPlayed']} "
                    f"-> removed {len(removed)}")
        return {"removed": removed, "bar": round(bar, 1), "considered": seen}

    @staticmethod
    def _playersWithARecord(playerIds: list) -> set:
        """Of these players, which ones have left a MARK anybody could miss?

        A game line, a season line, or a card somebody owns. Those are exactly the three
        things the plan names as making hard removal unsafe, so asking for them directly
        means the eligibility test and the safety test are one test — a player is
        removable precisely BECAUSE there is nothing of his to orphan.

        ⚠️ FAIL CLOSED. If the database cannot be reached, every candidate is reported as
        having a record and nothing is culled. An inflated pool is a balance problem; a
        card torn out of somebody's collection is not recoverable.
        """
        if not playerIds:
            return set()
        try:
            from database.connection import get_session
            from database.models import (GamePlayerStats, PlayerSeasonStats,
                                         CardTemplate, UserCard)
        except Exception:
            return set(playerIds)
        session = get_session()
        try:
            marked = set()
            byGame = {row[0] for row in session.query(GamePlayerStats.player_id).filter(
                GamePlayerStats.player_id.in_(playerIds)).distinct()}
            marked |= byGame
            # ⚠️ A SEASON ROW IS NOT EVIDENCE OF PLAYING. `_handlePlayerSeasonProgression`
            # archives a stat line for EVERY active non-prospect at season end, including
            # an unsigned free agent who never took a snap — so a washout collects a
            # zero-filled row for every year he sits in the pool. Measured: with a bare
            # "has a season row" test, 100% of cull candidates read as having a record
            # and the cull removed nobody, which looks exactly like a healthy pool.
            # `games_played > 0` is the part of the row that means anything.
            bySeason = {row[0] for row in session.query(PlayerSeasonStats.player_id).filter(
                PlayerSeasonStats.player_id.in_(playerIds),
                PlayerSeasonStats.games_played > 0).distinct()}
            marked |= bySeason
            # A TEMPLATE alone is not a mark — it is mintable without anyone owning it.
            # What must never be destroyed is a card in somebody's collection.
            byCard = {row[0] for row in (session.query(CardTemplate.player_id)
                      .join(UserCard, UserCard.card_template_id == CardTemplate.id)
                      .filter(CardTemplate.player_id.in_(playerIds)).distinct())}
            marked |= byCard
            if marked:
                logger.info(f"Cull: of {len(playerIds)} candidate(s), {len(marked)} hold "
                            f"a record — {len(byGame)} game rows, {len(bySeason)} played "
                            f"seasons, {len(byCard)} owned cards")
            return marked
        except Exception as e:
            logger.warning(f"Cull: could not check records, culling nothing: {e}")
            return set(playerIds)
        finally:
            session.close()

    def _removeUnsignedPlayer(self, player) -> None:
        """Hard-remove a never-rostered player and return his name to the pool AS THE
        BASE. Safe ONLY for `seasonsPlayed == 0` — see `cullUnsignedPool`."""
        if player in self.freeAgents:
            self.freeAgents.remove(player)
        if player in self.activePlayers:
            self.activePlayers.remove(player)
        self.removeFromPositionList(player)
        name = getattr(player, 'name', None)
        if name:
            # ⚠️ STRAIGHT TO `unusedNames`, NOT through `_recyclePlayerName` and NOT
            # through the pending hold. Base form, immediately available.
            if name not in self.unusedNames:
                self.unusedNames.append(name)
        pid = getattr(player, 'id', None)
        if pid is not None:
            try:
                from database.connection import get_session
                from database.models import Player as _DBPlayer
                from database import models as _M
                session = get_session()
                try:
                    # ⚠️ AND WHAT HANGS OFF HIM: a follow, attention or a fan rating on a
                    # player who no longer exists would show a dead name. He has no game,
                    # played season or owned card (that is what made him removable), so
                    # these are display rows only.
                    for model in ('FollowedPlayer', 'PlayerAttention', 'AnomalyState',
                                  'PlayerSentimentRating', 'PlayerRatingHistory',
                                  'PlayerPersonalityHistory', 'PlayerSeasonStats',
                                  'PlayerCareerStats', 'PlayerAttributes'):
                        cls = getattr(_M, model, None)
                        if cls is not None and hasattr(cls, 'player_id'):
                            session.query(cls).filter(cls.player_id == pid).delete(
                                synchronize_session=False)
                    session.query(_DBPlayer).filter(_DBPlayer.id == pid).delete()
                    session.commit()
                except Exception:
                    session.rollback()
                    raise
                finally:
                    session.close()
            except Exception as e:
                logger.warning(f"Could not delete removed player {pid}: {e}")

    def _advanceProspectWindow(self) -> dict:
        """Increment prospect_seasons on every prospect; release washouts to the FA pool.

        Called once per offseason after training. Prospects past
        PROSPECT_DEVELOPMENT_WINDOW are released as free agents (with is_undrafted
        unchanged — 'washout' is implied by the prospect_seasons counter, not a
        separate flag). Returns a summary dict for logging/broadcasting.
        """
        from constants import PROSPECT_DEVELOPMENT_WINDOW, HOLD_WASHOUT_FOR_OPEN_SLOT
        teamManager = self.serviceContainer.getService('team_manager')
        released = []
        held = []
        retained = 0
        if not teamManager:
            return {"released": [], "held": [], "retained": 0}
        for team in teamManager.teams:
            keep = []
            for prospect in list(getattr(team, 'prospects', [])):
                prospect.prospect_seasons = (getattr(prospect, 'prospect_seasons', 0) or 0) + 1
            # ⚠️ A WASHOUT WITH A VACANCY AT HIS POSITION IS HELD, NOT RELEASED (owner,
            # 2026-12-04). Prod season 17: the Midnights released Bodie The Dog (WR, 77) here
            # with a WR slot open, because the free agent they expected at their pick read
            # better. Held, he stays the team's until the FA draft fills that slot with
            # someone it wanted more, and takes the slot himself whenever the best free
            # agent left on its board is no better (`_attemptRosterFill`). A slot the plan
            # has committed to another prospect is not a vacancy. Best washout first when
            # there are more of them than open slots.
            vacancies = {}
            if HOLD_WASHOUT_FOR_OPEN_SLOT:
                for posValue in _POS_TO_SLOTS:
                    others = [p for p in getattr(team, 'prospects', [])
                              if p.position.value == posValue
                              and int(getattr(p, 'prospect_seasons', 0) or 0) < PROSPECT_DEVELOPMENT_WINDOW]
                    committed = 1 if self.committedProspect(team, others) is not None else 0
                    vacancies[posValue] = max(0, openSlotsAt(team, posValue) - committed)
            ordered = sorted(getattr(team, 'prospects', []),
                             key=lambda p: -float(getattr(p, 'playerRating', 0) or 0))
            holdIds = set()
            for prospect in ordered:
                if prospect.prospect_seasons >= PROSPECT_DEVELOPMENT_WINDOW \
                        and vacancies.get(prospect.position.value, 0) > 0:
                    vacancies[prospect.position.value] -= 1
                    holdIds.add(id(prospect))
            for prospect in list(getattr(team, 'prospects', [])):
                if id(prospect) in holdIds:
                    keep.append(prospect)
                    held.append({
                        "playerId": prospect.id, "name": prospect.name,
                        "position": prospect.position.name,
                        "rating": round(getattr(prospect, 'playerRating', 0), 1),
                        "team": team.name,
                    })
                    logger.info(f"Prospect window: {team.name} holds {prospect.name} "
                                f"({prospect.position.name}, {getattr(prospect, 'playerRating', 0)}) "
                                f"through the FA draft as the fallback for its open slot")
                    continue
                if prospect.prospect_seasons >= PROSPECT_DEVELOPMENT_WINDOW:
                    # Release: flip flags, move to FA pool. Prospects who wash
                    # out never played a pro game — keep them at Rookie service
                    # time / 0 seasonsPlayed so they land in the FA pool as a
                    # rookie, not a veteran.
                    prospect.is_prospect = False
                    prospect.drafting_team_id = None
                    prospect.team = 'Free Agent'
                    prospect.freeAgentYears = 0
                    prospect.seasonsPlayed = 0
                    prospect.serviceTime = FloosPlayer.PlayerServiceTime.Rookie
                    if prospect not in self.freeAgents:
                        self.freeAgents.append(prospect)
                    released.append({
                        "playerId": prospect.id,
                        "name": prospect.name,
                        "position": prospect.position.name,
                        "rating": round(getattr(prospect, 'playerRating', 0), 1),
                        "fromTeam": team.name,
                    })
                else:
                    keep.append(prospect)
                    retained += 1
            team.prospects = keep
        if released or held:
            logger.info(f"Prospect window: released {len(released)} washouts, held {len(held)} "
                        f"for an open slot, {retained} prospects retained")
        return {"released": released, "held": held, "retained": retained}

    def _washOut(self, prospect, team, faLists=None) -> dict:
        """Release a prospect at the end of his window into the free agent pool (and into
        the FA draft's working list for his position, `faLists` {posValue: list}), priced
        onto every other team's draft board so the draft can sign him."""
        prospect.is_prospect = False
        prospect.drafting_team_id = None
        prospect.team = 'Free Agent'
        prospect.freeAgentYears = 0
        prospect.seasonsPlayed = 0
        prospect.serviceTime = FloosPlayer.PlayerServiceTime.Rookie
        if prospect in (getattr(team, 'prospects', None) or []):
            team.prospects.remove(prospect)
        if prospect not in self.freeAgents:
            self.freeAgents.append(prospect)
        posList = (faLists or {}).get(prospect.position.value)
        if posList is not None and prospect not in posList:
            posList.append(prospect)
            posList.sort(key=lambda p: getattr(p, 'playerRating', 0), reverse=True)
        boards = getattr(self, '_faDraftBoards', None) or {}
        brain = getattr(self, '_faBrain', None)
        if boards and brain is not None:
            teamManager = self.serviceContainer.getService('team_manager')
            for other in (getattr(teamManager, 'teams', None) or []):
                board = boards.get(getattr(other, 'id', None))
                if board is None:
                    continue
                board.pop(prospect.id, None)       # was priced there as a prospect
                if other is team:
                    continue                       # his team just let him go
                try:
                    if brain.willSignWith(prospect, other):
                        board[prospect.id] = brain.freeAgentValue(
                            prospect, getattr(other, 'coach', None), team=other)
                except Exception:
                    pass
        return {
            "playerId": prospect.id,
            "name": prospect.name,
            "position": prospect.position.name,
            "rating": round(getattr(prospect, 'playerRating', 0), 1),
            "fromTeam": team.name,
        }

    def releaseHeldWashouts(self, teams=None, faLists=None, everyone: bool = False) -> list:
        """Release held washouts (`isHeldWashout`) whose position has no open slot left, or
        all of them (`everyone`, at the end of the FA draft). Returns the release dicts and
        appends them to `self._heldWashoutReleases` for the offseason feed."""
        if teams is None:
            teamManager = self.serviceContainer.getService('team_manager')
            teams = getattr(teamManager, 'teams', None) or []
        out = []
        for team in teams:
            for prospect in list(getattr(team, 'prospects', None) or []):
                if not isHeldWashout(prospect):
                    continue
                if not everyone and openSlotsAt(team, prospect.position.value) > 0:
                    continue
                rel = PlayerManager._washOut(self, prospect, team, faLists)
                logger.info(f"Prospect window: {team.name} releases held washout "
                            f"{prospect.name} ({prospect.position.name}, {rel['rating']})"
                            + ("" if everyone else ", its slot is filled"))
                out.append(rel)
        if out:
            if getattr(self, '_heldWashoutReleases', None) is None:
                self._heldWashoutReleases = []
            self._heldWashoutReleases.extend(out)
        return out

    def _leftThisTeamThisOffseason(self, player, team) -> bool:
        """True if this player was just released by THIS team this offseason —
        cut by fan vote, or expired and not re-signed.

        Both exits stamp the player identically: previousTeam = the team's name
        and freeAgentYears = 0. So a year-0 free agent whose previous team is
        this one walked out the door this offseason, and the team shouldn't
        auto-re-sign them right back in the same FA draft (the fans either voted
        them out or chose not to keep them). Other teams may still sign them;
        only the team that let them go is blocked, and only for this draft — next
        offseason their freeAgentYears is >= 1, so the block lifts on its own.
        """
        return (
            getattr(player, 'previousTeam', None) == team.name
            and getattr(player, 'freeAgentYears', 1) == 0
        )

    @staticmethod
    def _rosterIsFull(team) -> bool:
        return all(team.rosterDict.get(k) is not None for k in ('qb', 'rb', 'wr1', 'wr2', 'te', 'k'))

    @staticmethod
    def _turnMadeAMove(events) -> bool:
        """A signing or a promotion: something that changed the roster this turn."""
        return any(ev.get('type') == 'pick' for ev in (events or []))

    @classmethod
    def _draftTeamIsDone(cls, rosterComplete: bool, events) -> bool:
        """A team leaves the FA draft once its roster is full and a turn makes no move.
        A team that just made one (filled a hole, or cut for an upgrade) gets another turn,
        since the next free agent down the board may be worth another upgrade. Bounded: a
        slot filled during the draft cannot be cut again (`_draftFilledSlots`)."""
        return bool(rosterComplete) and not cls._turnMadeAMove(events)

    def committedRookie(self, team, rookies):
        """The upcoming rookie among `rookies` this team's plan counted on drafting (the
        re-sign step let a starter go because it expected to take him), or None."""
        committed = (getattr(self, '_prospectCommitments', None) or {}).get(getattr(team, 'id', None)) or {}
        for r in rookies or []:
            if getattr(r, 'id', None) in committed and getattr(r, 'is_upcoming_rookie', False):
                return r
        return None

    def committedProspect(self, team, prospects):
        """The prospect among `prospects` this team's plan has taking over (the re-sign
        step let a starter go for him; docs/TEAM_PLAN.md, stage 3), or None."""
        committed = (getattr(self, '_prospectCommitments', None) or {}).get(getattr(team, 'id', None)) or {}
        for p in prospects or []:
            if getattr(p, 'id', None) in committed and getattr(p, 'is_prospect', False):
                return p
        return None

    def _attemptRosterFill(self, team, teams, freeAgentQbList, freeAgentRbList, freeAgentWrList,
                          freeAgentTeList, freeAgentKList, freeAgencyDict, leagueHighlights,
                          eventLog=None, allowUpgrades: bool = True) -> bool:
        """One FA draft turn for this team (`_attemptRosterFillTurn`), then release any held
        washout whose position this turn left with no open slot (owner, 2026-12-04: the team
        keeps him until it has the player it wanted). Released here, mid-draft, he goes into
        the working lists, so the teams still picking can sign him."""
        complete = PlayerManager._attemptRosterFillTurn(
            self, team, teams, freeAgentQbList, freeAgentRbList, freeAgentWrList,
            freeAgentTeList, freeAgentKList, freeAgencyDict, leagueHighlights,
            eventLog=eventLog, allowUpgrades=allowUpgrades)
        for rel in PlayerManager.releaseHeldWashouts(self, [team], faLists={
                1: freeAgentQbList, 2: freeAgentRbList, 3: freeAgentWrList,
                4: freeAgentTeList, 5: freeAgentKList}):
            if eventLog is not None:
                eventLog.append({'type': 'prospect_release', 'team': team.name,
                                 'teamAbbr': getattr(team, 'abbr', team.name[:3].upper()),
                                 'playerId': rel['playerId'], 'player': rel['name'],
                                 'position': rel['position'], 'rating': rel['rating']})
        return complete

    def _attemptRosterFillTurn(self, team, teams, freeAgentQbList, freeAgentRbList, freeAgentWrList,
                               freeAgentTeList, freeAgentKList, freeAgencyDict, leagueHighlights,
                               eventLog=None, allowUpgrades: bool = True) -> bool:
        """Sign or promote the best player available — comparing FAs *and*
        the team's prospects across all open roster slots.

        Old behavior was: pick a random open slot, then sign the best FA at
        that position. New behavior:
          1. For each position with an open slot, gather the best FA and
             the best prospect at that position.
          2. Pick the highest-rated overall (by playerRating).
          3. If it's an FA, sign them. If it's a prospect, promote them.

        Prospects who win their slot are promoted BEFORE the pick and do not use
        it (owner, 2026-10-24), so one turn can promote and still sign.

        This makes prospect auto-promotion conditional on actually being the
        top player on the board rather than firing eagerly above a fixed
        rating floor — the user's "best player available" intent.

        Returns True if roster is complete after this turn, False otherwise.
        """
        # Position value → list of slots, and position value → FA list.
        POS_TO_SLOTS = {1: ['qb'], 2: ['rb'], 3: ['wr1', 'wr2'], 4: ['te'], 5: ['k']}
        POS_TO_FALIST = {
            1: freeAgentQbList, 2: freeAgentRbList, 3: freeAgentWrList,
            4: freeAgentTeList, 5: freeAgentKList,
        }

        # First open slot per position (None if all slots at that position filled).
        firstOpenSlotByPos = {}
        for posVal, slots in POS_TO_SLOTS.items():
            for s in slots:
                if team.rosterDict.get(s) is None:
                    firstOpenSlotByPos[posVal] = s
                    break

        # ⚠️ THE "ROSTER COMPLETE" RETURN MOVED BELOW THE UPGRADE CHECK. A full roster used
        # to return True here, which is exactly the club that a draft-time upgrade is FOR --
        # so the feature was unreachable for its main case and the regression caught it.
        # Completeness is now answered after asking whether there is an obvious upgrade left.

        # Build candidates: for each open position, best FA + best prospect.
        # A team may not re-sign a player it just released this offseason (cut by
        # fan vote, or expired and not kept), so the best *signable* FA skips
        # those. Fall back to allowing them only if there's nothing else on the
        # board — a roster hole the sim can't run with is worse than overriding
        # the fans for a single slot.
        prospects = getattr(team, 'prospects', []) or []

        # This team's own board, built pre-draft (see _buildFaDraftBoards):
        # {playerId: perceivedValue}, containing only free agents who would sign
        # here. Absent (no autonomous FO, or the build failed) = fall back to
        # true-rating order, which is the pre-existing behavior.
        board = getattr(self, '_faDraftBoards', {}).get(getattr(team, 'id', None))

        # ⚠️ PAYROLL (docs/TREASURY_PAYROLL_PLAN.md §5): a team takes only free agents it
        # can pay, and its GM weighs value against price. `affordMode` widens like the
        # board tiers below: 'upkeep' (salaries and facility upkeep fit the budget), then
        # 'payroll' (facilities give way first: the salary fits if upkeep goes unpaid),
        # then None (nobody fits: take the cheapest so no slot is left empty, G6).
        budget = _payrollBudget(team)
        affordMode = ['upkeep']
        seasonForTerm = self._currentSeasonNumber()

        def _price(p, exclude=None):
            """(salary, room) for signing p now: his asking salary and the most this
            team can pay a contract of his term, keeping a minimum salary in reserve
            for every other open slot. room is None when payroll is off."""
            if budget is None:
                return 0, None
            salary = (payroll.minimumSalary() if getattr(p, '_minimumSalary', False)
                      else payroll.askingSalary(p))
            term = payroll.contractTerm(self, p, seasonForTerm)
            openAfter = budget['open'] - (0 if exclude is not None else 1)
            contracts = [c for c in budget['contracts']
                         if exclude is None or c[2] is not exclude]
            contracts = [(c[0], c[1]) for c in contracts]
            contracts += [(budget['minimum'], 1)] * max(0, openAfter)
            room = payroll.maxAffordable(contracts, term, budget['balance'], budget['income'],
                                         budget['upkeep'],
                                         includeUpkeep=(affordMode[0] == 'upkeep'))
            return salary, room

        def _affordable(p, exclude=None):
            if budget is None or affordMode[0] is None:
                return True
            salary, room = _price(p, exclude)
            return salary <= room

        def _priceFactor(p, exclude=None):
            """Value per Floobit: a player taking most of what the team can pay is
            discounted, so a tight budget prefers a cheap 84 to an expensive 88 while a
            rich team, for whom no salary is a large share, simply takes the best."""
            if budget is None:
                return 1.0
            from constants import FO_SALARY_PRICE_WEIGHT
            salary, room = _price(p, exclude)
            share = min(1.0, salary / max(1.0, float(room))) if room and room > 0 else 1.0
            return max(0.0, 1.0 - float(FO_SALARY_PRICE_WEIGHT) * share)

        def _bestFaFor(faList, applyReleaseBlock, applyBoard, exclude=None):
            """The free agent this team most wants at a position.

            With a board, "most wants" is that GM's own valuation over the
            players willing to come, so two teams reach for different men. The
            board is a filter as well as an order: a player who isn't on it
            won't sign here and is skipped."""
            eligible = faList
            if applyReleaseBlock:
                eligible = [p for p in eligible
                            if not self._leftThisTeamThisOffseason(p, team)]
            if budget is not None and affordMode[0] is None:
                # Nobody fits the budget: the cheapest player keeps the slot filled.
                return min(eligible, key=lambda p: payroll.askingSalary(p)) if eligible else None
            eligible = [p for p in eligible if _affordable(p, exclude)]
            if applyBoard and board:
                onBoard = [p for p in eligible if getattr(p, 'id', None) in board]
                if onBoard:
                    return max(onBoard, key=lambda p: board.get(p.id, 0.0) * _priceFactor(p, exclude))
                return None
            if budget is not None and eligible:
                return max(eligible, key=lambda p: getattr(p, 'playerRating', 0) * _priceFactor(p, exclude))
            return eligible[0] if eligible else None

        # ⚠️ A CLUB MAY ALSO CUT FOR AN OBVIOUS UPGRADE AT A FILLED POSITION (owner,
        # 2026-09-13). Until now candidates were built ONLY for positions with an empty
        # slot, so a team with a filled slot could not take a far better player at it no
        # matter how far better he was -- the one upgrade path over a filled slot was the
        # pre-draft cut decider, which fires rarely and measures near-neutral.
        #
        # ⚠️ A SLOT FILLED DURING THIS DRAFT IS OFF LIMITS (owner). Without that a club
        # signs a man in round 2 and cuts him in round 4 when a better one surfaces, which
        # is churn that reads as incompetence and takes away the player a fan just watched
        # arrive. `_draftFilledSlots` is stamped whenever this function fills a slot.
        from constants import FO_DRAFT_CUT_UPGRADE_MARGIN
        filledThisDraft = getattr(team, '_draftFilledSlots', None) or set()
        seasonNumber = self._currentSeasonNumber()

        def _upgradeCandidates():
            """(slot, freeAgent, 'upgrade') where the board says he clearly beats the man
            in the slot. Board currency on both sides -- incumbents are priced onto the
            same board (see `_buildFaDraftBoards`), so this is never rating-vs-value."""
            if not board:
                return []          # no board, no comparable numbers; do nothing
            out = []
            for posVal, slots in POS_TO_SLOTS.items():
                if posVal in firstOpenSlotByPos:
                    continue       # there is a hole here; filling it is not a cut
                faList = POS_TO_FALIST.get(posVal, [])
                # replace the WEAKEST man at the position (WR has two slots)
                # ⚠️ `filledThisDraft` COVERS FA SIGNINGS ONLY, so a prospect promoted
                # into a slot — by this very function two rounds earlier, or by
                # `_promoteProspectsAutonomously` a step before the draft — was never in
                # it and could be cut on the spot. That is the reported draft → promote →
                # cut, and it is the same rule as the comment above, not a new one.
                held = [(sl, team.rosterDict.get(sl)) for sl in slots
                        if sl not in filledThisDraft and team.rosterDict.get(sl) is not None
                        and not isCutProtected(team.rosterDict.get(sl), seasonNumber)
                        and not signedThisOffseason(team.rosterDict.get(sl))]
                held = [(sl, p, board.get(getattr(p, 'id', None))) for sl, p in held]
                held = [h for h in held if h[2] is not None]
                if not held:
                    continue
                sl, incumbent, incVal = min(held, key=lambda h: h[2])
                # The cut ends his contract, so his salary is freed for the upgrade.
                best = _bestFaFor(faList, True, True, exclude=incumbent)
                if best is None:
                    continue
                bestVal = board.get(getattr(best, 'id', None))
                if bestVal is None:
                    continue
                # The incumbent's board value carries his standing (`buildDraftBoard`
                # incumbents); the bar is this GM's, moved by its aggressiveness.
                cutBar = (getattr(self, '_faCutBars', None) or {}).get(
                    getattr(team, 'id', None), FO_DRAFT_CUT_UPGRADE_MARGIN)
                if bestVal - incVal >= cutBar:
                    out.append((sl, best, 'upgrade'))
            return out

        # ⚠️ PROSPECT OR FREE AGENT, ONE DECISION PER OPEN SLOT (owner, 2026-10-17). The
        # prospect takes the slot unless a free agent this team can sign is better today
        # AND this season (`brain.prospectTakesSlot`); when the free agent wins he signs
        # for the seasons left on the prospect's window (`windowTerms`), so his contract
        # ends in the offseason the prospect gets his last look and the team chooses then.
        # Both used to go in as candidates and the higher BOARD value won, which credits a
        # prospect's ceiling: a 64 rookie WR took a slot an 83 had just left.
        from constants import PROSPECT_DEVELOPMENT_WINDOW
        faBrain = getattr(self, '_faBrain', None)
        coach = getattr(team, 'coach', None)
        windowTerms = {}

        def _seasonRating(p):
            if faBrain is not None:
                try:
                    return faBrain.seasonRating(p, coach, team)
                except Exception:
                    pass
            return float(getattr(p, 'playerRating', 0) or 0)

        def _prospectTakes(prospect, fa):
            if faBrain is not None:
                try:
                    return faBrain.prospectTakesSlot(prospect, fa, coach, team)
                except Exception:
                    pass
            return (fa is None or float(getattr(prospect, 'playerRating', 0) or 0)
                    >= float(getattr(fa, 'playerRating', 0) or 0))

        def _slotProspect(posProspects, bestFa):
            """(prospect, takes): who this position's open slot goes to among the team's
            prospects against `bestFa`. The plan's committed prospect, else the better
            player this season; if he loses to the free agent, a HELD WASHOUT who does not
            still takes it (owner, 2026-12-04: he is the floor). Replay of prod season 17:
            the Midnights drafted Babel Nutley (WR, 73 today, the better projection), he
            lost to a 76 free agent, and the 76 signed over Bodie The Dog (77)."""
            committed = PlayerManager.committedProspect(self, team, posProspects)
            if committed is not None:
                return committed, True
            best = max(posProspects, key=_seasonRating)
            if _prospectTakes(best, bestFa):
                return best, True
            held = [p for p in posProspects if isHeldWashout(p) and p is not best]
            if held:
                floor = max(held, key=_seasonRating)
                if _prospectTakes(floor, bestFa):
                    return floor, True
            return best, False

        def _gather(applyReleaseBlock, applyBoard=True):
            cands = []  # (slot, player, kind) where kind ∈ {'fa', 'prospect', 'upgrade'}
            windowTerms.clear()
            for posVal, slot in firstOpenSlotByPos.items():
                faList = POS_TO_FALIST.get(posVal, [])
                bestFa = _bestFaFor(faList, applyReleaseBlock, applyBoard)
                posProspects = [p for p in prospects if p.position.value == posVal]
                if not posProspects:
                    if bestFa is not None:
                        cands.append((slot, bestFa, 'fa'))
                    continue
                # The better player this season among the team's own prospects, or the
                # one the plan has taking over, or a held washout as the floor.
                best, takes = _slotProspect(posProspects, bestFa)
                if takes:
                    cands.append((slot, best, 'prospect'))
                else:
                    cands.append((slot, bestFa, 'fa'))
                    # A held washout has no window left: he is released once this slot is
                    # filled, so the free agent signs an ordinary deal.
                    if not isHeldWashout(best):
                        left = int(PROSPECT_DEVELOPMENT_WINDOW) - int(
                            getattr(best, 'prospect_seasons', 0) or 0)
                        windowTerms[(slot, getattr(bestFa, 'id', None))] = (max(1, left), best)
            return cands

        # ⚠️ A PROMOTION DOES NOT COST THE PICK (owner, 2026-10-24: "it does feel a bit
        # counterintuitive that a team will just promote a prospect instead of signing a FA
        # on their turn"). The prospect is already the team's and nobody else can take him,
        # so the turn is not what decides it. Each open slot where the team has a prospect
        # is settled first, against the best free agent on its board right now (the same
        # comparison `_gather` makes), and the team then makes its ordinary pick from what
        # is left. Before, the promotion WAS the pick: a second open slot waited a round
        # while the free agents it wanted went to other teams.
        while True:
            promotedAny = False
            for posVal, slot in list(firstOpenSlotByPos.items()):
                posProspects = [p for p in prospects if p.position.value == posVal]
                if not posProspects:
                    continue
                bestFa = _bestFaFor(POS_TO_FALIST.get(posVal, []), True, True)
                best, takes = _slotProspect(posProspects, bestFa)
                if not takes:
                    continue
                committed = PlayerManager.committedProspect(self, team, posProspects)
                if committed is not None:
                    logger.info(f"Team plan: {team.name} promotes {best.name} "
                                f"({getattr(best, 'playerRating', 0)}) as planned"
                                + (f", over {bestFa.name} ({getattr(bestFa, 'playerRating', 0)})"
                                   if bestFa is not None and not _prospectTakes(best, bestFa) else ""))
                self._promoteProspectIntoSlot(team, best, slot, freeAgencyDict,
                                              leagueHighlights, eventLog)
                promotedAny = True
            if not promotedAny:
                break
            # WR has two slots: the next open one may take a second prospect. Updated in
            # place because `_gather` and `_upgradeCandidates` close over this dict.
            firstOpenSlotByPos.clear()
            for posVal, slots in POS_TO_SLOTS.items():
                for s in slots:
                    if team.rosterDict.get(s) is None:
                        firstOpenSlotByPos[posVal] = s
                        break

        # Widen the search one rule at a time rather than leaving a slot empty:
        # this team's board, then the board without the release block, then the
        # raw pool. The last tier is what stops destination preference from ever
        # costing a roster its player — if nobody who'd sign here is left, the
        # club signs whoever remains.
        def _gatherAll():
            return (_gather(applyReleaseBlock=True)
                    or _gather(applyReleaseBlock=False)
                    or _gather(applyReleaseBlock=True, applyBoard=False)
                    or _gather(applyReleaseBlock=False, applyBoard=False))
        candidates = _gatherAll()
        if budget is not None:
            for mode in ('payroll', None):
                if candidates:
                    break
                affordMode[0] = mode
                candidates = _gatherAll()
                if candidates:
                    logger.info(f"Payroll: {team.name} could not afford a free agent with "
                                f"its facility upkeep counted; widened to "
                                f"{mode or 'the cheapest available'}")
            # Upgrades are optional: only ever on a budget that keeps facilities paid.
            affordMode[0] = 'upkeep'
        # ⚠️ APPENDED, NOT PART OF THE WIDENING CHAIN. The chain widens only when the tier
        # above it found NOTHING, and an upgrade is not a fallback for an unfillable hole --
        # it is an extra option that competes on value. Folding it into the `or` chain would
        # make it fire only when the club could fill nothing at all, which is backwards.
        candidates = list(candidates) + (_upgradeCandidates() if allowUpgrades else [])
        if not candidates:
            # Nothing left to do: either the roster is full and no upgrade clears the bar
            # (complete), or slots are open and nothing can fill them (not complete).
            return not firstOpenSlotByPos

        def _rating(c):
            """Ranking score across positions. With a board that's this GM's own
            valuation, for free agents AND prospects alike, so the comparison
            stays in one currency. Off-board fallbacks use the true rating."""
            player = c[1]
            factor = 1.0
            if c[2] in ('fa', 'upgrade'):
                factor = _priceFactor(player, team.rosterDict.get(c[0]) if c[2] == 'upgrade' else None)
            if board:
                pid = getattr(player, 'id', None)
                if pid in board:
                    return board[pid] * factor
            return getattr(player, 'playerRating', getattr(player.attributes, 'skillRating', 0)) * factor

        # Best player available, in this GM's own currency. The fan "fill order"
        # override that used to sit here (FA ballot position priority) is gone with
        # the binding-vote system — `_gmFaPositionPriority` was only ever assigned an
        # empty dict, so the override never fired.
        # ⚠️ AN UPGRADE THE TEAM CANNOT PAY FOR DROPS OUT OF THE CHOICE, it does not end the
        # turn (2026-11-03). Fills and upgrades compete for one pick, so when the best was an
        # upgrade whose cut fee the Treasury could not cover the turn returned with nothing
        # signed, the same upgrade won every later turn too, and the draft hit its 100-round
        # safety valve with the team's open slots still empty: a season of games crashing on
        # a missing player (measured in the trade-market harness, old code and new).
        from managers.frontOfficeBrain import cutFeeFor as _cutFeeFor
        from managers.facilitiesManager import canPayCutFee as _canPayCutFee
        while True:
            slot, candidate, kind = max(candidates, key=_rating)
            if kind != 'upgrade':
                break
            incumbent = team.rosterDict.get(slot)
            if incumbent is None or _canPayCutFee(getattr(team, 'id', None),
                                                  int(_cutFeeFor(incumbent))):
                break
            logger.info(f"FA draft upgrade: {team.name} cannot pay the cut fee for "
                        f"{incumbent.name}; keeps him")
            candidates = [c for c in candidates if not (c[2] == 'upgrade' and c[0] == slot)]
            if not candidates:
                return not firstOpenSlotByPos
        windowTerm = windowTerms.get((slot, getattr(candidate, 'id', None))) \
            if kind == 'fa' else None

        teamAbbr = getattr(team, 'abbr', team.name[:3].upper())

        # ⚠️ SAY SO WHEN A BETTER PLAYER WAS AVAILABLE BUT NOT TO THIS CLUB (owner,
        # 2026-09-13). Destination preference removes a player from a club's board
        # silently, so the pick that follows looks like the club ignoring him. This names
        # the best such player whenever he out-rates the man actually taken, which is
        # exactly the case a reader would otherwise call a blunder.
        try:
            notes = (getattr(self, '_faPreferenceNotes', None) or {}).get(
                getattr(team, 'id', None)) or {}
            away = (notes.get('refused') or set()) | (notes.get('poorFit') or set())
            if away and kind != 'prospect':
                openPos = set(firstOpenSlotByPos)
                passedOver = [p for posVal in openPos
                              for p in POS_TO_FALIST.get(posVal, [])
                              if getattr(p, 'id', None) in away
                              and getattr(p, 'playerRating', 0) > getattr(candidate, 'playerRating', 0)]
                if passedOver:
                    snub = max(passedOver, key=lambda p: getattr(p, 'playerRating', 0))
                    declined = getattr(snub, 'id', None) in (notes.get('refused') or set())
                    why = ('would not sign with' if declined else 'had better offers than')
                    leagueHighlights.insert(0, {'event': {'text':
                        f'{snub.name} ({snub.position.name}) {why} {team.name}'}})
                    if eventLog is not None:
                        eventLog.append({
                            'type': 'declined',
                            'team': team.name,
                            'teamAbbr': teamAbbr,
                            'playerId': getattr(snub, 'id', None),
                            'player': snub.name,
                            'position': snub.position.name,
                            'rating': round(getattr(snub, 'playerRating', 0), 1),
                            'reason': 'refused' if declined else 'poor_fit',
                        })
        except Exception as e:
            # ⚠️ NEVER BREAK A PICK TO EXPLAIN ONE. This is commentary; a draft that stops
            # because its narration raised is strictly worse than a draft with none.
            logger.debug(f"preference note skipped for {getattr(team, 'name', '?')}: {e}")

        if kind == 'upgrade':
            # ⚠️ THE CUT HAPPENS ONLY NOW, once this upgrade has actually WON the pick.
            # Building the candidate must not move anybody: a club that ends up taking a
            # different position would otherwise have released a starter for nothing.
            incumbent = team.rosterDict.get(slot)
            if incumbent is not None:
                # It costs the cut fee like every other cut (owner, 2026-11-01); a team that
                # cannot pay it keeps its starter.
                from managers.frontOfficeBrain import cutFeeFor
                from managers.facilitiesManager import chargeCutFee
                fee = int(cutFeeFor(incumbent))
                if not chargeCutFee(getattr(team, 'id', None), fee):
                    logger.info(f"FA draft upgrade: {team.name} cannot pay the {fee}F cut fee "
                                f"for {incumbent.name}; keeps him")
                    return not firstOpenSlotByPos
                # ⚠️ ONE RELEASE IMPLEMENTATION. This inlined its own copy first, which is how
                # the two drifted apart on the sort key alone; `releasePlayerToFreeAgency`
                # already clears the slot, frees the shirt number, stamps `previousTeam` and
                # files the player into the right position list.
                self.releasePlayerToFreeAgency(incumbent, team, {
                    'qb': freeAgentQbList, 'rb': freeAgentRbList, 'wr': freeAgentWrList,
                    'te': freeAgentTeList, 'k': freeAgentKList})
                incumbent.termRemaining = 0
                leagueHighlights.insert(0, {'event': {'text':
                    f'{team.name} released {incumbent.name} ({incumbent.position.name}) '
                    f'to sign {candidate.name}'}})
                # ⚠️ A CUT IS A TRANSACTION AND HAS TO BE REPORTED AS ONE (owner, 2026-09-13).
                # It was announced only in the highlight feed, which is not persisted, so a
                # player would vanish off a roster mid-draft with nothing in the transactions
                # list to say why. The generator yields every `eventLog` entry and
                # `OffseasonEvent.cut` already exists, so this reaches the live draft feed,
                # the offseason transactions list and the Season Recap.
                if eventLog is not None:
                    eventLog.append({
                        'type': 'cut',
                        'team': team.name,
                        'teamAbbr': teamAbbr,
                        'playerId': getattr(incumbent, 'id', None),
                        'player': incumbent.name,
                        'position': incumbent.position.name,
                        'rating': round(getattr(incumbent, 'playerRating', 0), 1),
                        'tier': getattr(getattr(incumbent, 'playerTier', None), 'name', ''),
                        'slot': slot,
                        'forPlayer': candidate.name,
                    })
                freeAgencyDict[f"{team.name}_cut_{incumbent.name}"] = {
                    'name': incumbent.name,
                    'pos': incumbent.position.name,
                    'rating': incumbent.attributes.skillRating,
                    'tier': getattr(getattr(incumbent, 'playerTier', None), 'value', ''),
                    'term': 0,
                    'previousTeam': team.name,
                    'roster': 'Released',
                }
                logger.info(f"FA draft upgrade: {team.name} cuts {incumbent.name} "
                            f"({incumbent.playerRating}) for {candidate.name} "
                            f"({candidate.playerRating}) at {slot}")
            kind = 'fa'          # the signing itself is an ordinary signing from here

        if kind == 'fa':
            # Stale-list defense: if the chosen player is already on a
            # roster (race conditions / promoted prospect leakage), purge.
            for other_team in [t for t in teams if t != team]:
                for pos_key, roster_player in other_team.rosterDict.items():
                    if roster_player is not None and roster_player.id == candidate.id:
                        logger.error(f"BUG: {candidate.name} in free agent list but already on {other_team.name} at {pos_key}! Removing from FA lists.")
                        faList = POS_TO_FALIST[candidate.position.value]
                        if candidate in faList:
                            faList.remove(candidate)
                        if candidate in self.freeAgents:
                            self.freeAgents.remove(candidate)
                        return False

            selectedPlayer = candidate
            POS_TO_FALIST[selectedPlayer.position.value].remove(selectedPlayer)
            if selectedPlayer in self.freeAgents:
                self.freeAgents.remove(selectedPlayer)
            else:
                logger.warning(f"Player {selectedPlayer.name} not found in self.freeAgents when signing to {team.name}")

            selectedPlayer.team = team
            selectedPlayer.freeAgentYears = 0
            team.rosterDict[slot] = selectedPlayer
            # ⚠️ STAMPED SO THIS SLOT CANNOT BE UPGRADED AGAIN THIS DRAFT. Without it a club
            # signs a man in one round and cuts him in a later one as a better name surfaces.
            if getattr(team, '_draftFilledSlots', None) is None:
                team._draftFilledSlots = set()
            team._draftFilledSlots.add(slot)
            team.assignPlayerNumber(selectedPlayer)
            if windowTerm:
                # Signed over the team's own prospect: the deal covers the seasons left on
                # his window and no more, so the prospect is not blocked behind it.
                selectedPlayer.term = windowTerm[0]
                logger.info(f"FA draft: {team.name} signs {selectedPlayer.name} "
                            f"({selectedPlayer.playerRating}) over prospect "
                            f"{windowTerm[1].name} ({windowTerm[1].playerRating}) for "
                            f"{windowTerm[0]} season(s), his window")
            else:
                # The term the budget check priced (a seeded roll, `payroll.contractTerm`).
                selectedPlayer.term = payroll.contractTerm(
                    self, selectedPlayer, self._currentSeasonNumber())
            selectedPlayer.termRemaining = selectedPlayer.term
            _stampSigningSalary(selectedPlayer)

            transactionId = f"{team.name}_{selectedPlayer.name}"
            freeAgencyDict[transactionId] = {
                'name': selectedPlayer.name,
                'pos': selectedPlayer.position.name,
                'rating': selectedPlayer.attributes.skillRating,
                'tier': selectedPlayer.playerTier.value,
                'term': selectedPlayer.term,
                'previousTeam': getattr(selectedPlayer, 'previousTeam', 'Rookie'),
                'roster': 'Starting'
            }

            leagueHighlights.insert(0, {
                'event': {'text': f'{team.name} signed {selectedPlayer.name} ({selectedPlayer.position.name}) for {selectedPlayer.term} season(s)'}
            })

            if eventLog is not None:
                eventLog.append({
                    'type': 'pick',
                    'team': team.name,
                    'teamAbbr': teamAbbr,
                    'playerId': getattr(selectedPlayer, 'id', None),
                    'player': selectedPlayer.name,
                    'position': selectedPlayer.position.name,
                    'rating': round(selectedPlayer.playerRating, 1),
                    'tier': selectedPlayer.playerTier.name,
                    'slot': slot,
                })

            logger.debug(f"{team.name} filled {slot} with FA {selectedPlayer.name}")
        else:
            # kind == 'prospect'. The pass above promotes every prospect who wins his
            # slot before the pick is made, so this is only a fallback.
            self._promoteProspectIntoSlot(team, candidate, slot, freeAgencyDict,
                                          leagueHighlights, eventLog)
        # Check if roster is now complete
        remaining = [k for k in ('qb', 'rb', 'wr1', 'wr2', 'te', 'k') if team.rosterDict.get(k) is None]
        return len(remaining) == 0

    def _promoteProspectIntoSlot(self, team, promoted, slot, freeAgencyDict,
                                 leagueHighlights, eventLog=None) -> None:
        """Promote one of this team's prospects into an open slot during the FA draft."""
        teamAbbr = getattr(team, 'abbr', team.name[:3].upper())
        promotedTerm = self.promotionTerm(promoted)
        promoted.is_prospect = False
        promoted.onProspectContract = True
        # prospect_seasons is KEPT: it is his pipeline seasons served, which the
        # development clock counts (`PlayerDevelopment.careerSeasons`).
        promoted.drafting_team_id = None
        promoted.seasonsPlayed = 0
        promoted.serviceTime = FloosPlayer.PlayerServiceTime.Rookie
        promoted.team = team
        team.rosterDict[slot] = promoted
        if promoted in team.prospects:
            team.prospects.remove(promoted)
        promoted.term = promotedTerm
        promoted.termRemaining = promotedTerm
        payroll.stampSalary(promoted, prospect=True)
        # ⚠️ Promoting is a commitment for the season, so he cannot be cut again
        # later in this same offseason — including two rounds further into this very
        # draft, which `_draftFilledSlots` does not prevent because that set is
        # stamped by FA SIGNINGS only.
        stampPromotion(promoted, self._currentSeasonNumber())

        freeAgencyDict.setdefault(team.name, []).append({
            'action': 'promote', 'player': promoted.name,
            'position': promoted.position.name, 'slot': slot,
        })
        leagueHighlights.insert(0, {
            'event': {'text': f"{team.name} promoted prospect {promoted.name} ({promoted.position.name}) to starter"}
        })

        if eventLog is not None:
            eventLog.append({
                'type': 'pick',
                'team': team.name,
                'teamAbbr': teamAbbr,
                'playerId': getattr(promoted, 'id', None),
                'player': promoted.name,
                'position': promoted.position.name,
                'rating': round(promoted.playerRating, 1),
                'tier': promoted.playerTier.name,
                'isPromotion': True,
                'slot': slot,
            })

        logger.debug(f"{team.name} filled {slot} with promoted prospect {promoted.name}")

    def _currentSeasonNumber(self) -> int:
        """The season the sim is on, or 0 if it cannot be read.

        0 is the safe answer: `wasPromotedThisOffseason` compares against the live
        season, so an unreadable number simply leaves the player cuttable rather than
        freezing every roster in the league.
        """
        try:
            sm = self.serviceContainer.getService('season_manager')
            season = getattr(sm, 'currentSeason', None) if sm else None
            return int(getattr(season, 'seasonNumber', 0) or 0)
        except Exception:
            return 0

    def releasePlayerToFreeAgency(self, player, team, freeAgentLists: dict) -> None:
        """Release a rostered player to the free agent pool (GM Mode cut)."""
        # Find and clear roster slot
        for pos, rostered in list(team.rosterDict.items()):
            if rostered is not None and rostered.id == player.id:
                team.rosterDict[pos] = None
                break
        # Remove number
        if hasattr(player, 'currentNumber') and player.currentNumber in team.playerNumbersList:
            team.playerNumbersList.remove(player.currentNumber)
        player.previousTeam = team.name
        player.team = 'Free Agent'
        player.freeAgentYears = 0
        if player not in self.freeAgents:
            self.freeAgents.append(player)
        # Add to position-specific list
        posVal = player.position.value
        posListMap = {1: 'qb', 2: 'rb', 3: 'wr', 4: 'te', 5: 'k'}
        listKey = posListMap.get(posVal)
        if listKey and listKey in freeAgentLists:
            freeAgentLists[listKey].append(player)
            freeAgentLists[listKey].sort(key=lambda p: p.attributes.skillRating, reverse=True)
        logger.info(f"GM cut: {player.name} released from {team.name} to FA pool")

    def _findOpenSlotForPosition(self, team, positionValue: int) -> str:
        """Find an open roster slot matching a position value. Returns slot key or None."""
        posSlots = {1: ['qb'], 2: ['rb'], 3: ['wr1', 'wr2'], 4: ['te'], 5: ['k']}
        candidates = posSlots.get(positionValue, [])
        for slot in candidates:
            if team.rosterDict.get(slot) is None:
                return slot
        return None

    def _signPlayer(self, team, player, slot: str, faList: list,
                    freeAgencyDict: dict, leagueHighlights: list,
                    eventLog: list = None, allFaLists: dict = None) -> None:
        """Sign a player from the FA pool to a specific roster slot."""
        # Remove from the specific position list
        if player in faList:
            faList.remove(player)
        # Also remove from any other position lists (defensive cleanup)
        if allFaLists:
            seen = set()
            for faL in allFaLists.values():
                listId = id(faL)
                if listId in seen or faL is faList:
                    continue
                seen.add(listId)
                if player in faL:
                    faL.remove(player)
        if player in self.freeAgents:
            self.freeAgents.remove(player)
        player.team = team
        player.freeAgentYears = 0
        team.rosterDict[slot] = player
        team.assignPlayerNumber(player)
        player.term = self._getPlayerTerm(player)
        player.termRemaining = player.term
        _stampSigningSalary(player)
        txId = f"{team.name}_{player.name}"
        freeAgencyDict[txId] = {
            'name': player.name, 'pos': player.position.name,
            'rating': player.attributes.skillRating,
            'tier': player.playerTier.value, 'term': player.term,
            'previousTeam': getattr(player, 'previousTeam', 'Rookie'),
            'roster': 'Starting',
        }
        leagueHighlights.insert(0, {
            'event': {'text': f'{team.name} signed {player.name} ({player.position.name}) for {player.term} season(s)'}
        })
        if eventLog is not None:
            teamAbbr = getattr(team, 'abbr', team.name[:3].upper())
            eventLog.append({
                'type': 'pick', 'team': team.name, 'teamAbbr': teamAbbr,
                'player': player.name, 'position': player.position.name,
                'rating': round(player.playerRating, 1), 'tier': player.playerTier.name,
            })

    def _executeRosterSigning(self, team, position, newPlayer, freeAgencyDict, leagueHighlights, freeAgentLists=None):
        """Execute signing a player to fill an open roster spot"""
        # TODO: capHit feature not fully developed - disabled for now
        # if hasattr(team, 'playerCap'):
        #     team.playerCap += getattr(newPlayer, 'capHit', newPlayer.playerTier.value)
        
        # Sign new player (remove from free agents, already in activePlayers and position lists)
        if newPlayer in self.freeAgents:
            self.freeAgents.remove(newPlayer)
        
        # Also remove from position-specific free agent lists to prevent double-signing
        if freeAgentLists:
            for fa_list in freeAgentLists.values():
                if newPlayer in fa_list:
                    fa_list.remove(newPlayer)
        
        newPlayer.team = team
        newPlayer.freeAgentYears = 0
        
        # Set contract terms
        newPlayer.term = self._getPlayerTerm(newPlayer)
        newPlayer.termRemaining = newPlayer.term
        _stampSigningSalary(newPlayer)
        
        # Assign to roster
        team.rosterDict[position] = newPlayer
        team.assignPlayerNumber(newPlayer)
        
        # Record transaction
        transactionId = f"{team.name}_signed_{newPlayer.name}"
        freeAgencyDict[transactionId] = {
            'team': team.name,
            'signed': newPlayer.name,
            'position': position,
            'tier': newPlayer.playerTier.name,
            'term': newPlayer.term
        }
        
        # Add highlight
        leagueHighlights.insert(0, {
            'event': {'text': f'{team.city} {team.name} signed {newPlayer.name} ({newPlayer.playerTier.name}) for {newPlayer.term} season(s)'}
        })
        
        logger.debug(f"{team.name} signed {newPlayer.name} to fill {position}")
    
    def _updatePlayerServiceTime(self, player) -> None:
        """Update player service time based on seasons played"""
        import floosball_player as FloosPlayer
        
        if player.seasonsPlayed >= 10:
            player.serviceTime = FloosPlayer.PlayerServiceTime.Veteran4
        elif player.seasonsPlayed >= 7:
            player.serviceTime = FloosPlayer.PlayerServiceTime.Veteran3
        elif player.seasonsPlayed >= 4:
            player.serviceTime = FloosPlayer.PlayerServiceTime.Veteran2
        elif player.seasonsPlayed >= 2:
            player.serviceTime = FloosPlayer.PlayerServiceTime.Veteran1
        else:
            player.serviceTime = FloosPlayer.PlayerServiceTime.Rookie
    
    def calculateSalaryCaps(self) -> Dict[str, Any]:
        """
        Calculate and return salary cap information for all teams
        """
        teamManager = self.serviceContainer.getService('team_manager')
        teams = teamManager.teams if teamManager else []
        
        salaryCapInfo = {
            'teams': [],
            'totalSalaryCap': 0,
            'averageSalaryCap': 0,
            'salaryCapRange': {'min': float('inf'), 'max': 0}
        }
        
        for team in teams:
            teamCap = getattr(team, 'playerCap', 0)
            salaryCapInfo['teams'].append({
                'teamName': team.name,
                'salaryCap': teamCap,
                'rosterCount': len([p for p in team.rosterDict.values() if p is not None])
            })
            
            salaryCapInfo['totalSalaryCap'] += teamCap
            salaryCapInfo['salaryCapRange']['min'] = min(salaryCapInfo['salaryCapRange']['min'], teamCap)
            salaryCapInfo['salaryCapRange']['max'] = max(salaryCapInfo['salaryCapRange']['max'], teamCap)
        
        if teams:
            salaryCapInfo['averageSalaryCap'] = round(salaryCapInfo['totalSalaryCap'] / len(teams), 2)
        
        # Handle case where no teams exist
        if salaryCapInfo['salaryCapRange']['min'] == float('inf'):
            salaryCapInfo['salaryCapRange']['min'] = 0
        
        return salaryCapInfo
    
    def assignPlayerCapHits(self) -> None:
        """
        Assign cap hit values to players based on their tier
        Should be called during player initialization
        """
        logger.info("Assigning cap hit values to players")
        
        # Process active players
        for player in self.activePlayers:
            if not hasattr(player, 'capHit') or player.capHit == 0:
                player.capHit = self._calculateCapHit(player)
        
        # Process free agents
        for player in self.freeAgents:
            if not hasattr(player, 'capHit') or player.capHit == 0:
                player.capHit = self._calculateCapHit(player)
        
        logger.info("Cap hit assignment complete")
    
    def _calculateCapHit(self, player) -> int:
        """Calculate cap hit based on player tier"""
        import floosball_player as FloosPlayer
        
        tier_cap_hits = {
            FloosPlayer.PlayerTier.TierS: 5,
            FloosPlayer.PlayerTier.TierA: 4,
            FloosPlayer.PlayerTier.TierB: 3,
            FloosPlayer.PlayerTier.TierC: 2,
            FloosPlayer.PlayerTier.TierD: 1
        }
        
        return tier_cap_hits.get(player.playerTier, 2)

    def validateSalaryCaps(self) -> Dict[str, Any]:
        """
        Validate salary caps for all teams and identify any issues
        """
        teamManager = self.serviceContainer.getService('team_manager')
        teams = teamManager.teams if teamManager else []
        
        validation_results = {
            'valid_teams': [],
            'invalid_teams': [],
            'warnings': [],
            'total_issues': 0
        }
        
        for team in teams:
            calculated_cap = 0
            roster_issues = []
            
            # Calculate expected cap from roster
            for position, player in team.rosterDict.items():
                if player is not None:
                    player_cap = getattr(player, 'capHit', 0)
                    calculated_cap += player_cap
                    
                    # Check for missing cap hit
                    if player_cap == 0:
                        roster_issues.append(f"{position}: {player.name} has no cap hit")
            
            stored_cap = getattr(team, 'playerCap', 0)
            
            team_result = {
                'team': team.name,
                'stored_cap': stored_cap,
                'calculated_cap': calculated_cap,
                'difference': stored_cap - calculated_cap,
                'issues': roster_issues
            }
            
            if abs(stored_cap - calculated_cap) > 0.01 or roster_issues:
                validation_results['invalid_teams'].append(team_result)
                validation_results['total_issues'] += 1
            else:
                validation_results['valid_teams'].append(team_result)
        
        logger.info(f"Salary cap validation: {len(validation_results['valid_teams'])} valid, "
                   f"{len(validation_results['invalid_teams'])} invalid")
        
        return validation_results