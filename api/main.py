"""
Modern Floosball REST API
Uses refactored manager system with clean separation of concerns
"""

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect, Header, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from fastapi.responses import Response, JSONResponse
from pydantic import BaseModel
from typing import Optional, List, Dict, Any, Tuple
import asyncio
import json
from datetime import datetime, timezone

import os
import secrets
import threading
import time
from logger_config import get_logger
from api.websocket_manager import manager as ws_manager
from api.event_models import GameEvent, SeasonEvent, StandingsEvent, SystemEvent, PlayerOffDayEvent
from constants import CONTRIBUTION_TX_TYPES
from api_response_builders import (
    TeamResponseBuilder,
    PlayerResponseBuilder,
    GameResponseBuilder,
    LeagueResponseBuilder,
    build_success_response,
    build_error_response,
    cleanScore
)
from avatar_generator import getAvatarGenerator
import floosball_game as FloosGame
# Auth deps used by handlers defined early in the file (e.g. /api/players
# with the 'followed' status filter). Later sections re-import these
# closer to their use; that's fine — module-level imports are idempotent.
from api.auth import (getOptionalUser as _getOptionalUser, getCurrentUser as _getCurrentUser,
                      isGeneratedUsername as _isGeneratedUsername)
from database.models import User as _User

logger = get_logger("floosball.api")

# Create FastAPI app
app = FastAPI(
    title="Floosball API",
    description="Real-time football simulation with WebSocket support",
    version="2.0.0"
)

# CORS configuration
origins = [
    "http://localhost",
    "http://localhost:3000",
    "http://localhost:3001",
    "http://localhost:5173",  # Vite default
    "https://floosball.com",
    "https://www.floosball.com",
]
# Allow additional origins via env var (comma-separated)
_extraOrigins = os.environ.get('CORS_ORIGINS', '')
if _extraOrigins:
    origins.extend([o.strip() for o in _extraOrigins.split(',') if o.strip()])

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "x-admin-password"],
)
app.add_middleware(GZipMiddleware, minimum_size=500)

@app.get("/health")
async def health_check():
    # Report simulation liveness, not just "the HTTP server is up", so the
    # platform health check and uptime monitors can catch a dead/crashed sim
    # task. During startup floosball_app / simTask may be unset — treat as OK.
    task = getattr(floosball_app, 'simTask', None) if floosball_app is not None else None
    if task is not None and task.done() and not task.cancelled():
        return JSONResponse(status_code=503, content={"status": "degraded", "simRunning": False})
    return {"status": "ok", "simRunning": bool(task is not None and not task.done())}

# Global reference to FloosballApplication (set during startup)
floosball_app = None


def _mvpCardEquipped(session, userId: int, season: int, week: int) -> bool:
    """Is this user fielding an MVP-classified card, which unlocks the FLEX slot on its own.

    ⚠️ ONE DEFINITION, BECAUSE TWO PLACES ASK AND THEY MUST NOT DISAGREE. The equipped-cards
    endpoint uses it to decide who HAS the FLEX slot; the shop uses it to warn a user that
    Accession would buy them a slot they already hold. If those two ever drift, the shop
    stops warning about the exact case it exists to warn about.
    """
    from database.models import EquippedCard, UserCard, CardTemplate
    return session.query(EquippedCard.id).join(
        UserCard, EquippedCard.user_card_id == UserCard.id
    ).join(
        CardTemplate, UserCard.card_template_id == CardTemplate.id
    ).filter(
        EquippedCard.user_id == userId,
        EquippedCard.season == season,
        EquippedCard.week == week,
        CardTemplate.classification.isnot(None),
        CardTemplate.classification.contains("mvp"),
    ).first() is not None


def _areGamesStarted() -> bool:
    """True only when at least one game is Active or Final (not just Scheduled).

    Multiple endpoints use this to determine whether roster swaps and card
    equips should be locked.  ``bool(currentSeason.activeGames)`` returns
    True as soon as Scheduled games are created (at week setup), which is
    too early — users should still be able to make changes until the first
    game actually kicks off.
    """
    sm = floosball_app.seasonManager if floosball_app else None
    if not sm or not sm.currentSeason or not sm.currentSeason.activeGames:
        return False
    return any(
        getattr(g, 'status', None) in (FloosGame.GameStatus.Active, FloosGame.GameStatus.Final)
        for g in sm.currentSeason.activeGames
    )


def _areGamesCompleted() -> bool:
    """True when the week's games have finished but the next week hasn't started.

    After all games end, activeGames is cleared and completedWeekGames holds
    the finished games.  Use this to keep fantasy scoring visible between weeks
    (while _areGamesStarted returns False so rosters can be swapped).
    """
    sm = floosball_app.seasonManager if floosball_app else None
    if not sm or not sm.currentSeason:
        return False
    return sm.currentSeason.completedWeekGames is not None


def _framesFromFormatState(formatStateJson):
    """Parse a persisted games.format_state and return the frames display block, or None.

    format_state is whatever GameFormat.stateExtra() emitted at completion — for a frames
    match that's {'frames': {...}} (frames won, tiebreak, per-frame line). Lets finished
    games rebuilt from the DB (weekGames, team schedule) report the frames result instead
    of the raw point total, without needing the live game object in memory."""
    if not formatStateJson:
        return None
    try:
        data = json.loads(formatStateJson)
    except Exception:
        return None
    if isinstance(data, dict) and isinstance(data.get('frames'), dict):
        return data['frames']
    return None


def _teamStatsFromRow(raw):
    """Parse a persisted games.team_stats blob into the `{home, away}` shape the client
    already understands (the same one the live broadcast sends).

    ⚠️ Returns None for anything finished before the column existed. NULL there means
    "never recorded", NOT "all zeros" — those totals only ever lived on the live game
    object. Callers must OMIT the key rather than emit an empty block, or a card will
    report that a game had no first downs when in truth nobody wrote them down.
    """
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None
    home, away = parsed.get('home'), parsed.get('away')
    if not isinstance(home, dict) or not isinstance(away, dict):
        return None
    return {'home': {'team': home}, 'away': {'team': away}}


def _framesWinnerSide(frames, homePoints, awayPoints):
    """Who won a frames match: 'home' | 'away' | 'tie'. Most frames won; a frames tie
    falls to the total-points tiebreak (mirrors FramesFormat.winnerSide)."""
    fh = frames.get('framesWonHome', 0) or 0
    fa = frames.get('framesWonAway', 0) or 0
    if fh > fa:
        return 'home'
    if fa > fh:
        return 'away'
    if homePoints > awayPoints:
        return 'home'
    if awayPoints > homePoints:
        return 'away'
    return 'tie'


def _areGamesScheduled() -> bool:
    """True when games exist for the current week (Scheduled, Active, or Final).

    This is True from week setup through game completion — covers the pre-game
    window where users should see the card lock banner but games haven't started.
    """
    sm = floosball_app.seasonManager if floosball_app else None
    if not sm or not sm.currentSeason or not sm.currentSeason.activeGames:
        return False
    return len(sm.currentSeason.activeGames) > 0


# ============================================================================
# STARTUP & SHUTDOWN
# ============================================================================

@app.on_event("startup")
async def startup_event():
    """Initialize the application on startup"""
    logger.info("Starting Floosball API server")

    # Register the running event loop so sync code (REST threadpool) can dispatch
    # WebSocket broadcasts via run_coroutine_threadsafe.
    import asyncio as _asyncio
    from api.game_broadcaster import broadcaster as _broadcaster
    _broadcaster.set_main_loop(_asyncio.get_running_loop())

    # Background task: periodic off-day flavor broadcasts. Fires only when
    # no games are live so it surfaces personality between rounds without
    # competing with live play feed.
    _asyncio.create_task(_offDayFlavorLoop())

    # Sweep stale pending pack reveals — users who paid for a pack but never
    # confirmed selection (crash / abandoned tab) get auto-resolved with a
    # random keep-pick so they don't lose the cards they paid for.
    try:
        from database.connection import get_session
        from managers.cardManager import CardManager
        sweepSession = get_session()
        try:
            cm = CardManager(None)
            resolved = cm.cleanupStalePendingPacks(sweepSession, ageHours=24)
            if resolved:
                logger.info(f"Resolved {resolved} stale pending pack opening(s) on startup")
        finally:
            sweepSession.close()
    except Exception as e:
        logger.warning(f"Stale pending-pack sweep failed on startup: {e}")

    # The FloosballApplication will be injected by the main entry point
    # For now, log that we're ready
    logger.info("API server ready - waiting for FloosballApplication initialization")


# Tunables for between-games personality broadcasts.
# Env-override for testing: set FLOOSBALL_OFF_DAY_FAST=1 to speed up
# broadcasts to one every 8s for live debugging. Default cadence (90s,
# 60% chance) is what we want in production.
import os as _os
from collections import deque as _deque
_OFF_DAY_FAST = _os.environ.get('FLOOSBALL_OFF_DAY_FAST', '').lower() in ('1', 'true', 'yes')
OFF_DAY_INTERVAL_SECONDS = 8 if _OFF_DAY_FAST else 90  # how often to consider firing
OFF_DAY_FIRE_CHANCE = 1.0 if _OFF_DAY_FAST else 0.6    # not every tick fires — keeps feed slow
OFF_DAY_QUIET_AFTER_GAME = 60                          # wait this long after last live play

# Ring buffer of recent off-day events for the highlights-feed backfill.
# Frontend reads this on page load so the feed isn't empty until the next
# tick fires. In-memory only — fine since these are flavor.
RECENT_OFF_DAY_LIMIT = 12
_recentOffDayEvents: _deque = _deque(maxlen=RECENT_OFF_DAY_LIMIT)

async def _offDayFlavorLoop():
    """Periodically broadcast a player_off_day event when no games are live.
    Slow drip — feeds the highlights ticker between rounds with personality.

    Per off-day window:
    - Tracks recently-quoted player IDs in `_recentlyQuotedPlayers` so the
      same player doesn't speak twice in a row. The set resets when all
      eligible players have been picked, OR when games start (new window).
    - Clears the recent-events ring buffer once at the moment games start,
      so the next off-day window begins with a fresh feed.
    """
    import asyncio as _asyncio
    import random as _random
    from api.game_broadcaster import broadcaster as _broadcaster

    recentlyQuoted: set[int] = set()
    prevGamesActive = False

    while True:
        try:
            await _asyncio.sleep(OFF_DAY_INTERVAL_SECONDS)
            if not _broadcaster.is_enabled():
                continue
            gamesActive = _areGamesStarted()
            # Transition: idle → active. Wipe the off-day feed and recent set
            # so the next idle window starts fresh.
            if gamesActive and not prevGamesActive:
                _recentOffDayEvents.clear()
                recentlyQuoted.clear()
            prevGamesActive = gamesActive
            if gamesActive:
                continue
            if not floosball_app:
                continue
            if _random.random() > OFF_DAY_FIRE_CHANCE:
                continue
            personalityMgr = getattr(floosball_app, 'personalityManager', None)
            if personalityMgr is None:
                continue
            players = getattr(floosball_app.playerManager, 'activePlayers', None) or []
            # Only rostered players — exclude free agents, prospects, and
            # upcoming rookies. player.team is a team OBJECT for rostered
            # players and the STRING markers 'Free Agent' / 'Prospect' /
            # 'Upcoming Rookie' for everyone else.
            def _isRostered(p):
                if getattr(p, 'is_prospect', False):
                    return False
                team = getattr(p, 'team', None)
                return getattr(team, 'id', None) is not None
            eligible = [p for p in players
                        if getattr(getattr(p, 'attributes', None), 'personality', None)
                        and _isRostered(p)]
            # During playoffs, restrict eligible players to those on teams
            # actually playing this week (or just played). Eliminated teams
            # shouldn't speak. Regular season — everyone is eligible.
            sm = floosball_app.seasonManager if floosball_app else None
            cs = sm.currentSeason if sm else None
            weekGames = (getattr(cs, 'activeGames', None)
                         or getattr(cs, 'completedWeekGames', None) or []) if cs else []
            inPlayoffs = any(getattr(g, 'gameType', '') == 'playoff' for g in weekGames)
            if inPlayoffs:
                playoffTeamIds = set()
                for g in weekGames:
                    if getattr(g, 'gameType', '') == 'playoff':
                        h = getattr(g, 'homeTeam', None)
                        a = getattr(g, 'awayTeam', None)
                        if h is not None: playoffTeamIds.add(getattr(h, 'id', None))
                        if a is not None: playoffTeamIds.add(getattr(a, 'id', None))
                eligible = [p for p in eligible
                            if getattr(getattr(p, 'team', None), 'id', None) in playoffTeamIds]
            if not eligible:
                continue
            # Avoid the same player speaking twice in one off-day window.
            # If everyone has had a turn, recycle.
            unspoken = [p for p in eligible if p.id not in recentlyQuoted]
            if not unspoken:
                recentlyQuoted.clear()
                unspoken = eligible
            player = _random.choice(unspoken)
            payload = personalityMgr.composeOffDay(player)
            if not payload:
                continue
            recentlyQuoted.add(player.id)
            event = PlayerOffDayEvent.offDay(
                playerId=payload.get('playerId'),
                playerName=payload.get('playerName'),
                teamId=payload.get('teamId'),
                teamAbbr=payload.get('teamAbbr'),
                personality=payload.get('personality'),
                text=payload.get('text'),
            )
            # Push into the recent ring buffer so the highlights feed can
            # backfill on page load. Most recent at the LEFT (index 0).
            _recentOffDayEvents.appendleft(event)
            await _broadcaster.broadcast_season_event(event)
        except Exception as e:
            logger.warning(f"off-day flavor loop error: {e}")


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown"""
    logger.info("Shutting down Floosball API server")
    
    # Close all WebSocket connections
    stats = ws_manager.get_stats()
    logger.info(f"Closing {stats['total_connections']} WebSocket connections")
    
    # Service container shutdown is handled by main application
    logger.info("API server shutdown complete")


# ============================================================================
# WEBSOCKET ENDPOINTS
# ============================================================================

@app.websocket("/ws/game/{game_id}")
async def game_websocket(websocket: WebSocket, game_id: int):
    """
    WebSocket endpoint for real-time game updates
    
    Streams:
    - Play-by-play updates
    - Score changes
    - Win probability updates
    - Quarter/half transitions
    """
    channel = f"game_{game_id}"
    await ws_manager.connect(websocket, channel, {"game_id": game_id})
    
    try:
        # Send initial connection confirmation
        await ws_manager.send_personal_message(
            SystemEvent.info(f"Connected to game {game_id} updates"),
            websocket
        )
        
        # Keep connection alive with heartbeat
        while True:
            try:
                # Wait for client message or timeout after 30 seconds
                data = await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
                logger.debug(f"Received from client on game {game_id}: {data}")
            except asyncio.TimeoutError:
                # Send ping to keep connection alive
                try:
                    await websocket.send_json({"type": "ping", "timestamp": datetime.now().isoformat()})
                except:
                    break
            
    except (WebSocketDisconnect, RuntimeError):
        ws_manager.disconnect(websocket, channel)
        logger.info(f"Client disconnected from game {game_id}")


async def _broadcastViewerCounts(gameIds) -> None:
    """Push the current viewer count for each of `gameIds` to the season channel.

    Called on watch/unwatch/disconnect rather than on a timer, so a game nobody is
    looking at costs nothing. Counts are per DISTINCT USER (see
    ConnectionManager.get_viewer_count)."""
    from api.event_models import ViewerEvent
    for gid in (gameIds or []):
        try:
            await ws_manager.broadcast(
                ViewerEvent.count(gid, ws_manager.get_viewer_count(gid)), "season")
        except Exception:
            logger.debug("viewer count broadcast failed for game %s", gid)


@app.websocket("/ws/season")
async def season_websocket(websocket: WebSocket):
    """
    WebSocket endpoint for season-wide updates
    
    Streams:
    - Week start/end
    - Game completions
    - Standings changes
    - Season progression
    """
    channel = "season"
    await ws_manager.connect(websocket, channel, {"scope": "season"})
    
    try:
        await ws_manager.send_personal_message(
            SystemEvent.info("Connected to season updates"),
            websocket
        )
        
        while True:
            try:
                # Wait for client message or timeout after 30 seconds
                data = await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
                try:
                    import json as _json
                    msg = _json.loads(data)
                    if msg.get("type") == "identify" and msg.get("userId"):
                        ws_manager.identify(websocket, msg["userId"])
                        # A late identify can change a viewer count: the modal may
                        # have sent `watch` before auth resolved, and an unidentified
                        # socket isn't counted.
                        _watching = ws_manager.connection_watching.get(websocket)
                        if _watching:
                            await _broadcastViewerCounts([_watching])
                    elif msg.get("type") in ("watch", "unwatch"):
                        _gid = msg.get("gameId") if msg.get("type") == "watch" else None
                        await _broadcastViewerCounts(ws_manager.watch(websocket, _gid))
                except Exception:
                    # Was a bare `pass`. A malformed frame is expected and harmless,
                    # but silently swallowing handler errors hid a broken viewer-count
                    # wiring completely, so log it at debug rather than dropping it.
                    logger.debug("season socket message handling failed", exc_info=True)
                logger.debug(f"Received from season client: {data}")
            except asyncio.TimeoutError:
                # Send ping to keep connection alive
                try:
                    await websocket.send_json({"type": "ping", "timestamp": datetime.now().isoformat()})
                except:
                    break
            
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        # Note which game this socket was watching BEFORE disconnect clears it, so
        # the remaining viewers see the count drop.
        _wasWatching = ws_manager.connection_watching.get(websocket)
        ws_manager.disconnect(websocket, channel)
        if _wasWatching:
            try:
                await _broadcastViewerCounts([_wasWatching])
            except Exception:
                pass
        logger.info("Client disconnected from season updates")


@app.websocket("/ws/standings")
async def standings_websocket(websocket: WebSocket):
    """
    WebSocket endpoint for live standings updates
    
    Streams:
    - Real-time standings changes as games complete
    - Playoff picture updates
    """
    channel = "standings"
    await ws_manager.connect(websocket, channel, {"scope": "standings"})
    
    try:
        await ws_manager.send_personal_message(
            SystemEvent.info("Connected to standings updates"),
            websocket
        )
        
        while True:
            try:
                # Wait for client message or timeout after 30 seconds
                data = await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
                logger.debug(f"Received from standings client: {data}")
            except asyncio.TimeoutError:
                # Send ping to keep connection alive
                try:
                    await websocket.send_json({"type": "ping", "timestamp": datetime.now().isoformat()})
                except:
                    break
            
    except (WebSocketDisconnect, RuntimeError):
        ws_manager.disconnect(websocket, channel)
        logger.info("Client disconnected from standings updates")


# ============================================================================
# REST API - TEAMS
# ============================================================================

def _buildCoachDict(team) -> Optional[dict]:
    """Return a coach payload dict for a team, or None if no coach is assigned."""
    coach = getattr(team, 'coach', None)
    if coach is None:
        return None
    # Coach/GM RATING NUMBERS ARE NOT SURFACED (owner, plan Part B). A GM reads
    # as archetypes: headline tags plus per-attribute qualitative bands, both
    # derived server-side in `profile`. Do not re-add raw attribute values or
    # `overallRating` — the aggregate is central-limit noise for specialists,
    # and the individual numbers invite a stat-line reading of a character.
    return {
        'name': coach.name,
        'profile': coach.profile() if hasattr(coach, 'profile') else None,
        'seasonsCoached': coach.seasonsCoached,
    }


def _coachProfileFromRow(row):
    """Scouting report for a raw `coaches` DB row. Shares the derivation with
    the live Coach object so the hire slate and the roster view can't drift."""
    try:
        from floosball_coach import profileFromDbRow
        return profileFromDbRow(row)
    except Exception:
        return None


@app.get("/api/teams", response_model=Dict[str, Any])
async def get_teams(response: Response, league: Optional[str] = None):
    """
    Get all teams, optionally filtered by league

    Returns:
        List of team objects with basic info and current season stats
    """
    response.headers["Cache-Control"] = "public, max-age=120"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    
    try:
        teams = floosball_app.teamManager.teams
        
        # Filter by league if specified
        if league:
            teams = [t for t in teams if t.league == league]
        
        # Build response using existing builders
        team_list = []
        for team in teams:
            team_dict = TeamResponseBuilder.buildBasicTeamDict(team)

            # Add standings info (cleanScore strips float-accumulation noise)
            sd = cleanScore(team.seasonTeamStats['scoreDiff'])
            team_dict['pointDiff'] = f"+{sd}" if sd >= 0 else str(sd)

            team_dict['coach'] = _buildCoachDict(team)
            team_list.append(team_dict)
        
        return build_success_response(team_list)
    
    except Exception as e:
        logger.error(f"Error getting teams: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/teams/{team_id}", response_model=Dict[str, Any])
async def get_team(team_id: int, response: Response):
    """
    Get detailed information about a specific team

    Returns:
        Full team object with ratings, roster, history, and stats
    """
    response.headers["Cache-Control"] = "public, max-age=120"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    
    try:
        # Find team
        team = next((t for t in floosball_app.teamManager.teams if t.id == team_id), None)
        
        if team is None:
            raise HTTPException(status_code=404, detail=f"Team {team_id} not found")
        
        # Build detailed response
        team_dict = TeamResponseBuilder.buildTeamWithRatings(team)
        team_dict['abbr'] = getattr(team, 'abbr', team.name[:3].upper())
        team_dict['league'] = team.league
        team_dict['division'] = getattr(team, 'division', None)
        team_dict['divisionTitles'] = getattr(team, 'divisionTitles', []) or []
        team_dict['leagueChampionships'] = team.leagueChampionships
        team_dict['regularSeasonChampions'] = getattr(team, 'regularSeasonChampions', [])
        team_dict['floosbowlChampionships'] = team.floosbowlChampionships
        team_dict['allTimeStats'] = team.allTimeTeamStats
        # Build history: current season stats + past seasons from DB
        import copy as _copy
        currentStats = _copy.deepcopy(team.seasonTeamStats)
        # Ensure current season number is set (defaults to 0 in teamStatsDict)
        sm = floosball_app.seasonManager if floosball_app else None
        currentSeasonNum = sm.currentSeason.seasonNumber if sm and hasattr(sm, 'currentSeason') and sm.currentSeason else 1
        if currentStats.get('season', 0) == 0:
            currentStats['season'] = currentSeasonNum

        # Load past season history from DB (statArchive is runtime-only)
        pastSeasons = []
        try:
            from database.connection import get_session
            from database.models import TeamSeasonStats as DBTeamSeasonStats
            dbSession = get_session()
            pastRows = dbSession.query(DBTeamSeasonStats).filter(
                DBTeamSeasonStats.team_id == team.id,
                DBTeamSeasonStats.season < currentSeasonNum
            ).order_by(DBTeamSeasonStats.season.desc()).all()
            # "Made the playoffs" = actually played a playoff game. The stored made_playoffs flag is
            # a standings-time "qualified top-6" stamp; a mid-playoff crash/resume can delete the
            # playoff games while leaving that flag, showing a phantom appearance. Derive it from the
            # games so the displayed value can never disagree with what actually happened.
            from database.models import Game as DBGame
            playoffSeasons = {
                s for (s,) in dbSession.query(DBGame.season).filter(
                    DBGame.is_playoff == True,
                    DBGame.status == 'final',
                    (DBGame.home_team_id == team.id) | (DBGame.away_team_id == team.id),
                ).distinct().all()
            }
            for row in pastRows:
                pastEntry = {
                    'season': row.season,
                    'elo': row.elo or 1500,
                    'overallRating': 0,
                    'wins': row.wins,
                    'losses': row.losses,
                    'winPerc': row.win_percentage or 0.0,
                    'streak': row.streak or 0,
                    'scoreDiff': row.score_differential or 0,
                    'madePlayoffs': row.season in playoffSeasons,
                    'leagueChamp': row.league_champion,
                    'floosbowlChamp': row.floosball_champion,
                    'topSeed': row.top_seed,
                    'Offense': row.offense_stats or {},
                    'Defense': row.defense_stats or {},
                }
                pastSeasons.append(pastEntry)

            # Where they actually finished: division placing and playoff exit, both
            # derived from games rather than stored (see season_finish). Merged in
            # rather than replacing the flags — the flags still drive the champion
            # colours, this only says how the rest of the season ended.
            try:
                from season_finish import buildSeasonFinishes
                finishes = buildSeasonFinishes(
                    dbSession, team.id, excludeSeasons={currentSeasonNum})
                for entry in pastSeasons:
                    entry.update(finishes.get(entry['season'], {}))
            except Exception as _fe:
                logger.debug(f"Season finishes skipped for team {team.id}: {_fe}")

            dbSession.close()
        except Exception:
            # Fallback to runtime archive if DB query fails
            pastSeasons = team.statArchive or []

        team_dict['history'] = [currentStats] + pastSeasons
        team_dict['coach'] = _buildCoachDict(team)

        # Roster
        # Pre-fetch rating history for all roster players in one query so the
        # response can inline sparkline data without N round-trips.
        rosterPlayerIds = [p.id for p in team.rosterDict.values() if p is not None]
        rosterHistoryByPlayer: Dict[int, List[Dict[str, int]]] = {}
        if rosterPlayerIds:
            try:
                from database.connection import get_session as _rs_gs
                from database.models import PlayerRatingHistory as _RH
                _rs = _rs_gs()
                try:
                    _rows = _rs.query(_RH).filter(
                        _RH.player_id.in_(rosterPlayerIds)
                    ).order_by(_RH.player_id, _RH.season).all()
                    for r in _rows:
                        rosterHistoryByPlayer.setdefault(r.player_id, []).append({
                            "season": r.season, "rating": r.rating,
                        })
                finally:
                    _rs.close()
            except Exception:
                pass  # history is optional — skip on error

        sm = floosball_app.seasonManager if floosball_app else None
        currentSeasonNum = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0

        roster = {}
        for pos, player in team.rosterDict.items():
            if player is not None:
                # Append current live rating as the latest point so sparklines
                # reflect in-season state even before the next snapshot fires
                history = list(rosterHistoryByPlayer.get(player.id, []))
                liveRating = int(round(player.playerRating or 0))
                if currentSeasonNum and (not history or history[-1]["season"] != currentSeasonNum):
                    history.append({"season": currentSeasonNum, "rating": liveRating})

                # Pull mood / personality / attitude — surfaced in the
                # team-page roster dropdown so users can see why a high-rated
                # player might underperform (form state, fatigue, mood). These
                # fields already exist on player.attributes; just plumbing them
                # to the roster response.
                playerMood = None
                playerMoodTier = None
                try:
                    if getattr(player.attributes, 'personality', None):
                        playerMood, playerMoodTier = player.attributes.getMood()
                except Exception:
                    pass

                roster[pos] = {
                    'id': player.id,
                    'name': player.name,
                    'position': player.position.name if hasattr(player.position, 'name') else str(player.position),
                    'rating': player.playerRating,
                    'ratingStars': PlayerResponseBuilder.calculateStarRating(player.playerRating),
                    'offensiveRating': player.offensiveRating,
                    'offensiveRatingStars': PlayerResponseBuilder.calculateStarRating(player.offensiveRating),
                    'defensiveRating': player.defensiveRating,
                    'defensiveRatingStars': PlayerResponseBuilder.calculateStarRating(player.defensiveRating),
                    'defensivePosition': player.defensivePosition.value if player.defensivePosition else None,
                    'termRemaining': player.termRemaining,
                    # Floobits a season, locked at signing; 0 = a contract from before payroll.
                    'salary': int(getattr(player, 'salary', 0) or 0),
                    # Promoted prospect on his promotion contract: rostered or traded, never cut.
                    'protectedProspect': bool(getattr(player, 'onProspectContract', False)),
                    'tier': player.playerTier.name if hasattr(player.playerTier, 'name') else str(player.playerTier),
                    'serviceTime': player.serviceTime.value if hasattr(player.serviceTime, 'value') else str(player.serviceTime),
                    'fatigue': round((getattr(player.attributes, 'fatigue', 0.0) or 0.0) * 100, 1),
                    'resilience': getattr(player.attributes, 'resilience', 80),
                    'mood': playerMood,
                    'moodTier': playerMoodTier,
                    'personality': getattr(player.attributes, 'personality', None),
                    'attitude': getattr(player.attributes, 'attitude', None),
                    'ratingHistory': history,
                }
            else:
                roster[pos] = None
        team_dict['roster'] = roster

        # Schedule (regular season games assigned to this team). Frames matches report
        # FRAMES WON (points break a tie), so pre-load persisted format_state for the
        # team's finished games — restart-safe and authoritative, no live game needed.
        fmtStateById = {}
        try:
            from database.connection import get_session as _gsSched
            from database.models import Game as _DBGameSched
            _gameIds = [g.id for g in getattr(team, 'schedule', []) if hasattr(g, 'id')]
            if _gameIds:
                _sess = _gsSched()
                try:
                    for _gid, _fs in (_sess.query(_DBGameSched.id, _DBGameSched.format_state)
                                      .filter(_DBGameSched.id.in_(_gameIds)).all()):
                        if _fs:
                            fmtStateById[_gid] = _fs
                finally:
                    _sess.close()
        except Exception:
            fmtStateById = {}

        teamSchedule = []
        for game in getattr(team, 'schedule', []):
            try:
                if not hasattr(game, 'homeTeam'):
                    continue
                isHome = game.homeTeam.id == team_id
                opponent = game.awayTeam if isHome else game.homeTeam
                teamScore = game.homeScore if isHome else game.awayScore
                oppScore = game.awayScore if isHome else game.homeScore
                status = game.status.name if hasattr(game.status, 'name') else str(game.status)
                # Frames-aware display + result: the shown score becomes frames won and the
                # W/L is decided by frames (points tiebreak), not the point total.
                frames = _framesFromFormatState(fmtStateById.get(game.id))
                displayTeamScore = teamScore
                displayOppScore = oppScore
                scoreLabel = None
                result = None
                if frames:
                    fh = frames.get('framesWonHome', 0) or 0
                    fa = frames.get('framesWonAway', 0) or 0
                    displayTeamScore = fh if isHome else fa
                    displayOppScore = fa if isHome else fh
                    scoreLabel = 'frames'
                    if status == 'Final':
                        _ws = _framesWinnerSide(frames, game.homeScore, game.awayScore)
                        _teamSide = 'home' if isHome else 'away'
                        result = 'T' if _ws == 'tie' else ('W' if _ws == _teamSide else 'L')
                elif status == 'Final':
                    result = 'W' if teamScore > oppScore else 'L'
                teamSchedule.append({
                    'gameId': game.id,
                    'isHome': isHome,
                    'week': getattr(game, 'week', None),
                    'opponent': {
                        'id': opponent.id,
                        'name': opponent.name,
                        'city': opponent.city,
                        'abbr': getattr(opponent, 'abbr', opponent.name[:3].upper()),
                    },
                    'teamScore': teamScore,
                    'oppScore': oppScore,
                    # Format-aware result score (frames won for frames matches; falls back to
                    # the point totals). scoreLabel tells the frontend which it is.
                    'displayTeamScore': displayTeamScore,
                    'displayOppScore': displayOppScore,
                    'scoreLabel': scoreLabel,
                    'status': status,
                    'result': result,
                })
            except Exception:
                continue
        team_dict['schedule'] = teamSchedule

        # Funding details (current season) — tiers are relative quartiles across
        # the league, so "next-tier threshold" is computed from live standings
        # rather than a fixed Floobit amount.
        try:
            from database.connection import get_session as _gs
            from database.models import TeamFunding
            from constants import FUNDING_TIER_NAMES
            fundSession = _gs()
            try:
                # Get the latest funding record for this team
                latestFunding = fundSession.query(TeamFunding).filter_by(
                    team_id=team_id
                ).order_by(TeamFunding.season.desc()).first()
                if latestFunding:
                    effectiveFunding = latestFunding.effective_funding or 0
                    currentTier = latestFunding.funding_tier or 'SMALL_MARKET'
                    currentRank = latestFunding.tier_rank or 4

                    # Threshold to climb one tier — computed from the current
                    # league's fair-share (total funding / team count) and the
                    # ratio required by the tier above this team. Matches the
                    # share-of-league logic used in _assignFundingTiers.
                    from constants import FUNDING_TIER_THRESHOLDS as _TT
                    seasonRecs = fundSession.query(TeamFunding).filter_by(
                        season=latestFunding.season
                    ).all()
                    totalLeague = sum((r.effective_funding or 0) for r in seasonRecs)
                    fairShare = max(1, totalLeague / max(1, len(seasonRecs)))
                    nextTierThreshold = None
                    nextTierName = None
                    progressToNextTier = None
                    if currentRank > 1:
                        nextTierName = FUNDING_TIER_NAMES[currentRank - 2]
                        nextTierRatio = _TT[nextTierName]
                        # Funding value that clears the next-tier threshold today
                        nextTierThreshold = int(round(nextTierRatio * fairShare))
                        if nextTierThreshold > effectiveFunding:
                            # Progress fraction across this tier's band (from
                            # current-tier threshold up to next-tier threshold)
                            currentTierRatio = _TT[FUNDING_TIER_NAMES[currentRank - 1]]
                            currentTierThreshold = currentTierRatio * fairShare
                            tierRange = max(1, nextTierThreshold - currentTierThreshold)
                            gap = nextTierThreshold - effectiveFunding
                            progressToNextTier = round(min(1.0, max(0.0, 1.0 - gap / tierRange)), 2)
                        else:
                            progressToNextTier = 1.0

                    # Per-tier thresholds — lets the frontend price any tier's
                    # entry cost without a second round-trip. Used when the
                    # displayed "next threshold" needs to follow where the
                    # team's projected funding lands (vs. the locked current
                    # tier), e.g. a team currently MID but projected MEGA
                    # should show the MEGA threshold, not the LARGE one.
                    tierThresholds = {
                        name: int(round(_TT[name] * fairShare))
                        for name in FUNDING_TIER_NAMES
                    }

                    team_dict['funding'] = {
                        'season': latestFunding.season,
                        'baselineFunding': latestFunding.baseline_funding or 0,
                        'fanContributions': latestFunding.fan_contributions or 0,
                        'currentFunding': latestFunding.current_funding or 0,
                        'carriedFunding': latestFunding.carried_funding or 0,
                        'effectiveFunding': effectiveFunding,
                        'tier': currentTier,
                        'tierRank': currentRank,
                        'nextTierThreshold': nextTierThreshold,
                        'nextTierName': nextTierName,
                        'progressToNextTier': progressToNextTier,
                        'fairShare': int(round(fairShare)),
                        'tierThresholds': tierThresholds,
                    }
            finally:
                fundSession.close()
        except Exception:
            pass  # Funding data is optional — skip if unavailable

        return build_success_response(team_dict)
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting team {team_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.options("/api/teams/{team_id}/avatar")
async def avatar_options(team_id: int):
    """Handle CORS preflight requests for avatar endpoint"""
    return Response(
        content="",
        status_code=200,
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, OPTIONS",
            "Access-Control-Allow-Headers": "*",
            "Access-Control-Max-Age": "86400"
        }
    )


@app.get("/api/teams/{team_id}/playoff-history", response_model=Dict[str, Any])
def get_team_playoff_history(team_id: int):
    """Every postseason run this club has had, newest first.

    Derived from `games` rather than stored, so it answers for seasons that predate this
    endpoint — which is the whole point. A club that made the playoffs four times in
    seventeen seasons could previously only see the one it won, because the League
    Champions badge was the only durable record of a run.
    """
    from database.connection import get_session
    from playoff_history import buildPlayoffHistory, summarize
    session = get_session()
    history = buildPlayoffHistory(session, team_id)
    seasonsPlayed = None
    try:
        from database.models import Game
        seasonsPlayed = session.query(Game.season).filter(
            (Game.home_team_id == team_id) | (Game.away_team_id == team_id),
            Game.status == 'final').distinct().count()
    except Exception:
        pass
    return build_success_response({
        'teamId': team_id,
        'summary': summarize(history, seasonsPlayed),
        'seasons': history,
    })


@app.get("/api/teams/{team_id}/avatar")
async def get_team_avatar(team_id: int, size: int = Query(default=32, ge=16, le=1024), format: str = Query(default="svg", regex="^(svg|png)$")):
    """
    Generate and return avatar for a team.
    Supports SVG (default) and PNG formats.
    """
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    try:
        # Find team
        team = next((t for t in floosball_app.teamManager.teams if t.id == team_id), None)

        if team is None:
            raise HTTPException(status_code=404, detail=f"Team {team_id} not found")

        # Get avatar generator
        avatarGen = getAvatarGenerator()

        # Get team colors with fallbacks
        primaryColor = team.color
        secondaryColor = getattr(team, 'secondaryColor', team.color)
        tertiaryColor = getattr(team, 'tertiaryColor', team.color)
        logoInvert = bool(getattr(team, 'logoInvert', False))

        cacheHeaders = {
            "Cache-Control": "public, max-age=86400, immutable",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, OPTIONS",
            "Access-Control-Allow-Headers": "*"
        }

        if format == "png":
            pngBytes = avatarGen.getPng(
                team.name, primaryColor, secondaryColor, tertiaryColor, size, team.id, logoInvert
            )
            return Response(content=pngBytes, media_type="image/png", headers=cacheHeaders)

        # Default: SVG
        svg = avatarGen.generateTeamAvatar(
            team.name, primaryColor, secondaryColor, tertiaryColor, size, team.id, logoInvert
        )
        return Response(content=svg, media_type="image/svg+xml", headers=cacheHeaders)
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error generating avatar for team {team_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/logo")
async def get_league_logo(size: int = Query(default=256, ge=16, le=1024), format: str = Query(default="svg", regex="^(svg|png)$")):
    """Return the Floosball league logo as SVG or PNG."""
    try:
        avatarGen = getAvatarGenerator()
        teamColors = None
        if floosball_app and hasattr(floosball_app, 'teamManager'):
            teamColors = [t.color for t in floosball_app.teamManager.teams if t.color]
        cacheHeaders = {
            "Cache-Control": "public, max-age=86400, immutable",
            "Content-Disposition": "inline",
            "Access-Control-Allow-Origin": "*",
        }
        if format == "png":
            pngBytes = avatarGen.getLeagueLogoPng(size, teamColors)
            return Response(content=pngBytes, media_type="image/png", headers=cacheHeaders)
        svg = avatarGen.generateLeagueLogo(size, teamColors)
        return Response(content=svg, media_type="image/svg+xml", headers=cacheHeaders)
    except Exception as e:
        logger.error(f"Error generating league logo: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# REST API - PLAYERS
# ============================================================================

@app.get("/api/players", response_model=Dict[str, Any])
async def get_players(
    response: Response,
    position: Optional[str] = None,
    team_id: Optional[int] = None,
    status: Optional[str] = None,  # 'active', 'retired', 'fa', 'hof', 'followed'
    user: Optional[_User] = Depends(_getOptionalUser),
):
    """
    Get players with optional filters

    Args:
        position: Filter by position (QB, RB, WR, etc.)
        team_id: Filter by team ID
        status: Filter by status (active, retired, fa, hof, followed)

    Returns:
        List of player objects
    """
    # 'followed' is per-user, so it can't share the public cache.
    response.headers["Cache-Control"] = "no-store" if status == 'followed' else "public, max-age=120"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    try:
        # Determine which player list to use based on status
        if status == 'retired':
            players = floosball_app.playerManager.retiredPlayers
        elif status == 'hof':
            players = floosball_app.playerManager.hallOfFame
        elif status == 'fa':
            # Active FA pool excludes prospects (they're in team pipelines) and the
            # upcoming draft class (nobody can sign them).
            players = [p for p in floosball_app.playerManager.freeAgents
                       if not getattr(p, 'is_prospect', False)
                       and not getattr(p, 'is_upcoming_rookie', False)]
        elif status == 'prospects':
            players = [p for p in floosball_app.playerManager.activePlayers
                       if getattr(p, 'is_prospect', False)]
        elif status == 'followed':
            if user is None:
                raise HTTPException(status_code=401, detail="Sign in to view followed players")
            from database.models import FollowedPlayer
            from database.connection import get_session
            _session = get_session()
            try:
                followedIds = {
                    r[0] for r in _session.query(FollowedPlayer.player_id)
                    .filter_by(user_id=user.id).all()
                }
            finally:
                _session.close()
            # Pull from every pool — followed players can be active, FA, or
            # retired. Dedupe by id since pools may overlap transiently.
            pools = (
                floosball_app.playerManager.activePlayers
                + floosball_app.playerManager.freeAgents
                + floosball_app.playerManager.retiredPlayers
            )
            seen = set()
            players = []
            for p in pools:
                if p.id in followedIds and p.id not in seen:
                    seen.add(p.id)
                    players.append(p)
        else:  # 'active' or None
            players = floosball_app.playerManager.activePlayers
        
        # Apply filters
        if position:
            players = [p for p in players if p.position.name == position.upper()]
        
        if team_id is not None:
            players = [p for p in players if hasattr(p.team, 'id') and p.team.id == team_id]
        
        # Build response
        player_list = []
        for player in players:
            player_dict = PlayerResponseBuilder.buildBasicPlayerDict(player)
            player_dict['rank'] = player.serviceTime.value if hasattr(player.serviceTime, 'value') else player.serviceTime
            player_dict['seasons'] = player.seasonsPlayed

            # Merge season + in-game stats for live accuracy. Out of season the season
            # half comes from the archive — see `_seasonStatsFor` — and the in-game half
            # is dropped, since there is no game and the dict still holds the last one.
            sd, sdLive = _seasonStatsFor(player)
            gd = player.gameStatsDict if sdLive else {}
            fantasyPts = round(sd.get('fantasyPoints', 0) + gd.get('fantasyPoints', 0), 1)

            passing = sd.get('passing', {})
            rushing = sd.get('rushing', {})
            receiving = sd.get('receiving', {})
            kicking = sd.get('kicking', {})

            passAtt = passing.get('att', 0)
            passComp = passing.get('comp', 0)
            rushCarries = rushing.get('carries', 0)
            rcvTargets = receiving.get('targets', 0)
            fgAtt = kicking.get('fgAtt', 0)
            fgMade = kicking.get('fgs', 0)

            player_dict['currentStats'] = {
                'fantasyPoints': fantasyPts,
                'gamesPlayed': player.gamesPlayed,
                'passing': {
                    'comp': passComp,
                    'att': passAtt,
                    'compPerc': round(passComp / passAtt * 100, 1) if passAtt > 0 else 0,
                    'yards': passing.get('yards', 0),
                    'tds': passing.get('tds', 0),
                    'ints': passing.get('ints', 0),
                    'ypc': passing.get('ypc', 0),
                },
                'rushing': {
                    'carries': rushCarries,
                    'yards': rushing.get('yards', 0),
                    'ypc': rushing.get('ypc', 0),
                    'tds': rushing.get('tds', 0),
                    'fumblesLost': rushing.get('fumblesLost', 0),
                },
                'receiving': {
                    'receptions': receiving.get('receptions', 0),
                    'targets': rcvTargets,
                    'rcvPerc': round(receiving.get('receptions', 0) / rcvTargets * 100, 1) if rcvTargets > 0 else 0,
                    'yards': receiving.get('yards', 0),
                    'ypr': receiving.get('ypr', 0),
                    'tds': receiving.get('tds', 0),
                },
                'kicking': {
                    'fgs': fgMade,
                    'fgAtt': fgAtt,
                    'fgPerc': round(fgMade / fgAtt * 100, 1) if fgAtt > 0 else 0,
                },
            }
            player_list.append(player_dict)
        
        return build_success_response(player_list)
    
    except Exception as e:
        logger.error(f"Error getting players: {e}")
        raise HTTPException(status_code=500, detail=str(e))


def _viewingClubFor(user):
    """The signed-in user's favourite club, or None. Used to accent the viewer's own team."""
    if user is None:
        return None
    favId = getattr(user, 'favorite_team_id', None)
    if not favId or floosball_app is None:
        return None
    tm = getattr(floosball_app, 'teamManager', None)
    try:
        return tm.getTeamById(favId) if tm else None
    except Exception:
        return None


def _prospectProjection(player):
    """A player's PUBLIC projection for fans: `{expected, low, high}`, or None.

    A RANGE, not a forecast (owner, 2026-11-02: a prospect's future is unknown).
    `expected` is the consensus point and `low`/`high` the range the hidden talent the public
    cannot see yet leaves around it (`Player.projectionRange(0)`): widest on draft day, one
    number once a player's talent is known. It replaced `{expected, ceiling}`: with hidden
    talent and development luck, the consensus ceiling was below the true ceiling for about
    half of all prospects, so it promised a limit that did not exist.

    ⚠️ FANS SEE THE PUBLIC CONSENSUS (owner, 2026-10-30, docs/PROSPECT_UNCERTAINTY_PLAN.md):
    the truth carries hidden talent only good scouts can see. ⚠️ The 2026-09-27 rule's real
    point stands: ONE projection on every page, never a per-club band.
    """
    if not _stillRising(player):
        return None
    try:
        low, mid, high = player.projectionRange(0.0)
        return {"expected": round(float(mid), 1), "low": round(float(low), 1),
                "high": round(float(high), 1)}
    except Exception:
        return None


def _stillRising(player) -> bool:
    """Whether a player gets a projection at all: only while still rising (fixed
    2026-11-05). A projection is where a developing player is heading. Aging lowers a
    veteran's attributes but never his true skill, so projecting him toward it showed 94 of
    98 veterans with 8+ seasons (season-11 snapshot) heading back UP, a 77 offense projected
    to 88. Prospects always rise. Fails open, to the projection."""
    if getattr(player, 'is_prospect', False) or getattr(player, 'is_upcoming_rookie', False):
        return True
    try:
        from player_development import PlayerDevelopment, CareerPhase
        return PlayerDevelopment.careerContext(player, 0).phase == CareerPhase.RISING
    except Exception:
        return True



# The attributes the profile shows as att1..att3, per position (`buildPlayerWithAttributes`).
_PROFILE_ATTRS = {
    'QB': ('armStrength', 'accuracy', 'agility'),
    'RB': ('speed', 'power', 'agility'),
    'WR': ('speed', 'hands', 'reach'),
    'TE': ('hands', 'power', 'agility'),
    'K': ('legStrength', 'accuracy'),
}


def _projectionDetail(player):
    """The PUBLIC projected range of offense, defense and each attribute the profile shows
    (`Player.projectionDetail(0)`), shaped like the overall's `{expected, low, high}`
    (owner, 2026-11-04). Attributes are keyed `att1`.. as the profile reads them, defensive
    ones by their own key. None on failure or for a player no longer rising
    (`_stillRising`), and the page then shows today's values only."""
    if not _stillRising(player):
        return None
    try:
        d = player.projectionDetail(0.0)
        if not d:
            return None
        rng = lambda t: {"low": round(t[0]), "expected": round(t[1]), "high": round(t[2])}
        pos = player.position.name if hasattr(player.position, 'name') else str(player.position)
        return {
            "offense": rng(d['offense']),
            "defense": rng(d['defense']),
            "attributes": {f"att{i}": rng(d['attributes'][a])
                           for i, a in enumerate(_PROFILE_ATTRS.get(pos, ()), start=1)
                           if a in d['attributes']},
            "defensive": {k: rng(t) for k, t in d['defensive'].items()},
        }
    except Exception:
        return None

def _draftInfo(player):
    """Who drafted this player and when, for the profile (owner, 2026-11-02).

    {status: 'drafted', season, pick, teamId, teamName, teamCity, teamAbbr, teamColor}
    from the `rookie_pick` recap row, the draft's own record: every pick since the draft
    returned in season 6, written in pick order and kept across later offseasons.
    ⚠️ NOT `drafting_team_id`, which promotion clears. The pick number is the row's place
    among that season's picks. {status: 'class', season} for this season's incoming class,
    {status: 'undrafted'} for a class player nobody picked, None for anyone from before the
    draft (the league's founding players and the classes it skipped)."""
    if getattr(player, 'is_upcoming_rookie', False):
        sm = floosball_app.seasonManager if floosball_app else None
        cs = getattr(sm, 'currentSeason', None) if sm else None
        return {'status': 'class', 'season': getattr(cs, 'seasonNumber', None)}
    try:
        from database.connection import get_session
        from database.models import SeasonRecapEvent
        session = get_session()
        try:
            row = (session.query(SeasonRecapEvent)
                   .filter(SeasonRecapEvent.event_type == 'rookie_pick',
                           SeasonRecapEvent.player_id == player.id)
                   .order_by(SeasonRecapEvent.id).first())
            if row is None:
                return {'status': 'undrafted'} if getattr(player, 'is_undrafted', False) else None
            pick = (session.query(SeasonRecapEvent)
                    .filter(SeasonRecapEvent.event_type == 'rookie_pick',
                            SeasonRecapEvent.season == row.season,
                            SeasonRecapEvent.id <= row.id).count())
        finally:
            session.close()
    except Exception:
        return None
    team = next((t for t in (getattr(floosball_app.teamManager, 'teams', None) or [])
                 if getattr(t, 'id', None) == row.team_id), None)
    return {'status': 'drafted', 'season': row.season, 'pick': pick, 'teamId': row.team_id,
            'teamName': getattr(team, 'name', None) or row.team_name,
            'teamCity': getattr(team, 'city', None),
            'teamAbbr': getattr(team, 'abbr', None) or row.team_abbr,
            'teamColor': getattr(team, 'color', None)}

@app.get("/api/players/{player_id}", response_model=Dict[str, Any])
async def get_player(player_id: int, response: Response):
    """
    Get detailed information about a specific player

    Returns:
        Full player object with attributes, stats, and history
    """
    # The same body for every caller (no per-club prospect reads any more).
    response.headers["Cache-Control"] = "public, max-age=120"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    
    try:
        # Search all player lists
        player = None
        for player_list in [
            floosball_app.playerManager.activePlayers,
            floosball_app.playerManager.retiredPlayers,
            floosball_app.playerManager.hallOfFame
        ]:
            player = next((p for p in player_list if p.id == player_id), None)
            if player:
                break
        
        if player is None:
            raise HTTPException(status_code=404, detail=f"Player {player_id} not found")
        
        # Build detailed response
        player_dict = PlayerResponseBuilder.buildPlayerWithAttributes(player)

        player_dict['rank'] = player.serviceTime.value if hasattr(player.serviceTime, 'value') else player.serviceTime
        player_dict['number'] = player.currentNumber
        player_dict['ratingValue'] = player.playerRating
        # Projected Expected (overall at trueSkill — natural development) and Ceiling
        # (overall at potential — perfect development). The TRUE values for every
        # player, prospects included: see `_prospectProjection`.
        projection = _prospectProjection(player) or {}
        player_dict['expected'] = projection.get('expected')
        player_dict['projectionLow'] = projection.get('low')
        player_dict['projectionHigh'] = projection.get('high')
        player_dict['projectionDetail'] = _projectionDetail(player)
        # Prospects only (owner, 2026-11-04); None for everyone else, without building
        # the peer tables.
        player_dict['scoutingReport'] = None
        if getattr(player, 'is_prospect', False) or getattr(player, 'is_upcoming_rookie', False):
            try:
                import scouting_report
                player_dict['scoutingReport'] = scouting_report.scoutingReport(
                    player, scouting_report.buildPeerTables(floosball_app.playerManager.activePlayers))
            except Exception:
                pass
        player_dict['championships'] = player.leagueChampionships
        player_dict['mvpAwards'] = getattr(player, 'mvpAwards', [])
        player_dict['allProSeasons'] = getattr(player, 'allProSeasons', [])
        player_dict['isHof'] = bool(getattr(player, 'is_hof', False))
        player_dict['hofSeason'] = getattr(player, 'hof_season', None)
        player_dict['draft'] = _draftInfo(player)
        # League records this player currently holds (shown on the profile).
        try:
            _rm = floosball_app.playerManager.serviceContainer.getService('records_manager')
            _records = _rm.getRecords() if _rm else None
        except Exception:
            _records = None
        player_dict['recordsHeld'] = _recordsHeldByPlayer(
            player.id, _records, getattr(floosball_app.playerManager, '_HOF_POSITIVE_RECORD_KEYS', {}))
        # This-season offense/defense impact tiers (hybrid archetype layer).
        try:
            player_dict['seasonImpact'] = floosball_app.playerManager.getPlayerImpact(player.id)
        except Exception:
            player_dict['seasonImpact'] = None
        player_dict['fatigue'] = round((getattr(player.attributes, 'fatigue', 0.0) or 0.0) * 100, 1)
        # Build stats history: current live season + past seasons from DB
        sm = floosball_app.seasonManager
        currentSeasonNum = sm.currentSeason.seasonNumber if sm.currentSeason else None
        seasonIsComplete = sm.currentSeason.isComplete if sm.currentSeason else True
        team = player.team
        hasTeamObj = team and not isinstance(team, str)
        teamName = team.name if hasTeamObj else (team if isinstance(team, str) else 'FA')
        teamColor = team.color if hasTeamObj else '#94a3b8'

        # Load seasons from DB
        allSeasons = []
        try:
            from database.connection import get_session
            from database.models import PlayerSeasonStats as DBPlayerSeasonStats, Team as DBTeam
            dbSession = get_session()
            # If season is complete (offseason), load ALL seasons from DB
            # If season is in progress, load only past seasons (current comes from live stats)
            if seasonIsComplete and currentSeasonNum:
                seasonFilter = DBPlayerSeasonStats.season <= currentSeasonNum
            else:
                seasonFilter = DBPlayerSeasonStats.season < currentSeasonNum if currentSeasonNum else True
            pastRows = dbSession.query(DBPlayerSeasonStats).filter(
                DBPlayerSeasonStats.player_id == player.id,
                seasonFilter,
                DBPlayerSeasonStats.games_played > 0,  # skip the empty row the sim persists the year a player retires
            ).order_by(DBPlayerSeasonStats.season.desc()).all()
            for row in pastRows:
                # Look up team name/color
                rowTeamName = 'FA'
                rowTeamColor = '#94a3b8'
                rowTeamAbbr = None
                if row.team_id:
                    dbTeam = dbSession.get(DBTeam, row.team_id)
                    if dbTeam:
                        rowTeamName = dbTeam.name
                        rowTeamColor = dbTeam.color or '#94a3b8'
                        rowTeamAbbr = dbTeam.abbr
                pastEntry = {
                    'season': row.season,
                    'team': rowTeamName,
                    'color': rowTeamColor,
                    # The career table shows a crest and an abbreviation per row,
                    # so the club a season was played for reads at a glance.
                    'teamId': row.team_id,
                    'teamAbbr': rowTeamAbbr,
                    'gp': row.games_played or 0,
                    'fantasyPoints': row.fantasy_points or 0,
                    'passing': row.passing_stats or {},
                    'rushing': row.rushing_stats or {},
                    'receiving': row.receiving_stats or {},
                    'kicking': row.kicking_stats or {},
                    'defense': row.defense_stats or {},
                    # ⚠️ Return production was the one group this row dropped, and two
                    # cards score off it (Runback and House Call, both on punt return
                    # yards). Without it a profile could not show the stat its own card
                    # is paying on. It is credited to the RETURNER, so it is a group of
                    # its own rather than part of the kicker's line.
                    'returning': getattr(row, 'returning_stats', None) or {},
                    # How the season went. Null for seasons that ended before
                    # the column existed — the profile shows a dash there
                    # rather than inventing a number.
                    'performanceRating': row.performance_rating,
                    'defensivePerformanceRating': row.defensive_performance_rating,
                }
                allSeasons.append(pastEntry)
            dbSession.close()
        except Exception:
            allSeasons = list(player.seasonStatsArchive) if player.seasonStatsArchive else []

        # Only prepend a live current-season entry if the season is still in
        # progress AND the player is actually active. A retired player isn't
        # playing the current season, so prepending their stale seasonStatsDict
        # produced a phantom "current season · FA" row on their profile.
        from floosball_player import PlayerServiceTime as _PST
        isRetired = getattr(player, 'serviceTime', None) == _PST.Retired
        if not seasonIsComplete and currentSeasonNum and not isRetired:
            currentSeasonEntry = dict(player.seasonStatsDict)
            currentSeasonEntry['season'] = currentSeasonNum
            currentSeasonEntry['team'] = teamName
            currentSeasonEntry['color'] = teamColor
            currentSeasonEntry['teamId'] = team.id if hasTeamObj else None
            currentSeasonEntry['teamAbbr'] = getattr(team, 'abbr', None) if hasTeamObj else None
            currentSeasonEntry['gp'] = player.gamesPlayed
            # The live season's ratings come off the player object — they are
            # recomputed weekly and only reach the DB on the next save.
            for key, attr in (('performanceRating', 'seasonPerformanceRating'),
                              ('defensivePerformanceRating', 'seasonDefensivePerformanceRating')):
                live = getattr(player, attr, 0) or 0
                currentSeasonEntry[key] = int(live) if live > 0 else None
            player_dict['stats'] = [currentSeasonEntry] + allSeasons
        else:
            player_dict['stats'] = allSeasons
        player_dict['allTimeStats'] = player.careerStatsDict

        # Where is this player on the anomaly ladder THIS season?
        #
        # ⚠️ TWO REPORTED SYMPTOMS, ONE LINE. This asked `state == 'awakened'` across ALL
        # seasons, on the reasoning that "awakening is part of who a player has been, and
        # a profile is a career page". That reading cost both halves of the state:
        #
        #   * A CLEANSE VANISHED INSTEAD OF SHOWING. `anomalyManager` flips the row in
        #     place (`st.state = 'cleansed'`), so the moment the Cores purged a player the
        #     badge simply disappeared — the profile had no cleansed concept at all, and
        #     being cleansed is the more dramatic half of the story.
        #   * AN AWAKENING NEVER ENDED. `anomaly_state` is per-player per-SEASON, so a row
        #     stamped 'awakened' in season N is never revisited once that season stops
        #     ticking — and an all-seasons query lit the badge forever (owner: once the
        #     season ends every player reverts and the profile clears).
        #
        # Scoping to the current season IS the reset: next season has no row, so the state
        # reads None with nothing to migrate. It clears at the season ROLLOVER rather than
        # at the Floos Bowl, which keeps the Reset's aftermath readable through the
        # offseason — the purge is that season's ending, not a leftover.
        try:
            from database.connection import get_session as _gs
            from database.models import AnomalyState as _AS
            _seasonNum = (floosball_app.seasonManager.currentSeason.seasonNumber
                          if floosball_app.seasonManager
                          and floosball_app.seasonManager.currentSeason else 0)
            _s = _gs()
            try:
                _row = _s.query(_AS.state).filter_by(
                    player_id=player.id, season=_seasonNum).first()
                _state = _row[0] if _row else None
            finally:
                _s.close()
            # Only the two terminal rungs are a profile badge. The climb (stirring /
            # erratic / rampant) stays off it deliberately: every public anomaly surface
            # is qualitative, and a ladder position on a profile is a progress bar.
            _attrs = player_dict.setdefault('attributes', {})
            _attrs['anomalyState'] = _state if _state in ('awakened', 'cleansed') else None
            _attrs['isAwakened'] = _state == 'awakened'
        except Exception:
            # A missing table or a fresh DB must not cost the page its stats.
            _attrs = player_dict.setdefault('attributes', {})
            _attrs['anomalyState'] = None
            _attrs['isAwakened'] = False

        # Personality quotes — latest one for the hover tooltip,
        # full list shown on the player profile page via /quotes endpoint.
        pm = floosball_app.personalityManager
        if pm:
            player_dict['latestQuote'] = pm.getLatestQuote(player.id)

        return build_success_response(player_dict)
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting player {player_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/players/{player_id}/quotes", response_model=Dict[str, Any])
async def get_player_quotes(player_id: int, limit: int = 10):
    """Recent personality quotes for a player. Powers the Recent Moments
    box on the player profile page. In-memory ring buffer; lost on
    server restart since these are flavor, not authoritative."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    pm = floosball_app.personalityManager
    if pm is None:
        return build_success_response([])
    quotes = pm.getRecentQuotes(player_id, limit=max(1, min(limit, 50)))
    return build_success_response(quotes)


@app.get("/api/debug/anomaly-state", response_model=Dict[str, Any])
async def debug_anomaly_state():
    """Testing aid — dump current league anomaly state + top-attention
    players. NOT for production users; intentionally not gated on admin
    so local sims can poke at it freely. Includes the hidden Criticality
    threshold — use only for testing."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    sm = floosball_app.seasonManager
    seasonNumber = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    from database.connection import get_session
    from database.models import LeagueAnomalyState, PlayerAttention, AnomalyState, Player
    from managers.anomalyManager import isCriticalityWeek, getCriticalityMultiplier
    session = get_session()
    try:
        state = session.query(LeagueAnomalyState).filter_by(season=seasonNumber).first()
        topAttn = (
            session.query(PlayerAttention, Player.name)
            .join(Player, Player.id == PlayerAttention.player_id)
            .filter(PlayerAttention.season == seasonNumber)
            .order_by(PlayerAttention.score.desc())
            .limit(20)
            .all()
        )
        awakeneds = (
            session.query(AnomalyState, Player.name)
            .join(Player, Player.id == AnomalyState.player_id)
            .filter(AnomalyState.season == seasonNumber)
            .filter(AnomalyState.state.in_(['rampant', 'awakened', 'cleansed']))
            .all()
        )
        return build_success_response({
            'season': seasonNumber,
            'currentWeek': currentWeek,
            'isCriticalityWeek': isCriticalityWeek(seasonNumber, currentWeek),
            'criticalityMultiplier': getCriticalityMultiplier(seasonNumber, currentWeek),
            'league': ({
                'aggregateScore': float(state.aggregate_score),
                'threshold': state.threshold,
                'progressPct': round(float(state.aggregate_score) / max(1, state.threshold) * 100, 1),
                'criticalitiesThisSeason': state.thinnings_this_season,
                'lastCriticalityWeek': state.last_thinning_week,
                'lastResetWeek': state.last_reset_week,
                'suppressionWindowEndsWeek': state.suppression_window_ends_week,
                'recentPatches': (state.cores_patches_applied or [])[-5:],
            } if state else None),
            'topAttention': [
                {
                    'playerId': r[0].player_id,
                    'playerName': r[1],
                    'score': round(float(r[0].score), 1),
                    'overCapCarry': round(float(r[0].over_cap_carry), 1),
                    'peakScore': round(float(r[0].peak_score), 1),
                }
                for r in topAttn
            ],
            'elevatedPlayers': [
                {
                    'playerId': r[0].player_id,
                    'playerName': r[1],
                    'state': r[0].state,
                    'ability': r[0].ability,
                    'abilityTier': r[0].ability_tier,
                    'awakenedAtWeek': r[0].awakened_at_week,
                }
                for r in awakeneds
            ],
        })
    finally:
        session.close()


@app.get("/api/rules", response_model=Dict[str, Any])
async def get_rules():
    """The league's CURRENT ruleset — the mutation target the Cores will one day
    reshape. Returns effective values (defaults + any persisted override), the
    pristine defaults (so the UI can show 'was X'), the set of fields that CAN
    change (`mutable` — the foreshadowing: everything else is fixed for now),
    which fields have already been changed, and the patch history. Public and
    number-friendly on purpose: this is the one place the raw rules ARE the point.
    """
    from game_rules import (GameRules, loadRuleOverrides, RULEBOOK_EXPOSED_FIELDS,
                            changedRuleCandidates)
    defaults = GameRules().toDict()
    rules = GameRules()
    overrides = loadRuleOverrides()
    if overrides:
        rules.applyOverrides(overrides, reason="current ruleset view", source="persisted")
    current = rules.toDict()
    # ⚠️ TWO DIFFERENT QUESTIONS, AND THEY MUST NOT SHARE AN ANSWER. `changed` is
    # per-FIELD, which is what the Rulebook wants: every row a change touched lights up
    # and shows its "was X". The COUNT is per-RULE, because a preset candidate patches
    # several fields at once — the Darts format sets `gameFormat` AND `targetScore`, a
    # Drive Clock preset up to four — so counting fields reports one fan-visible change
    # as two or three. Reported from the game board as the chip claiming three rules had
    # changed when two had, which is exactly Darts plus one other.
    skip = {"patchHistory", "fieldGoalUprights"}
    changed = [k for k, v in current.items()
               if k not in skip and defaults.get(k) != v]
    changedRules = changedRuleCandidates(rules)
    # The most recent Cores-vote change (drives the Rulebook pill's "what changed"
    # line + its notification dot). Sourced from the persisted rule-vote windows so
    # it survives restarts (patchHistory is in-memory only).
    lastChange = _lastRuleChange()
    # `mutable` = what the Rulebook currently exposes as changeable (a curated
    # subset of the engine's full capability — see RULEBOOK_EXPOSED_FIELDS).
    return build_success_response({
        "rules": current,
        "defaults": defaults,
        "mutable": sorted(RULEBOOK_EXPOSED_FIELDS),
        "changed": changed,
        "patchHistory": current.get("patchHistory", []),
        "lastChange": lastChange,
        # Counted in RULES, not fields — see the note above. `changed` stays per-field
        # for the row highlighting, and `changedRules` is the fan-facing list.
        "changedRules": changedRules,
        "changeCount": len(changedRules),
    })


# ── Cores rule-change vote (docs/RULE_CHANGES_PLAN.md) ───────────────────────
class _RuleVoteRequest(BaseModel):
    optionKey: Optional[str] = None       # change window: a candidate field key, or 'none'
    optionKeys: Optional[List[str]] = None  # revert window: the full multi-select set


def _currentSeasonNumber() -> Optional[int]:
    sm = floosball_app.seasonManager if floosball_app else None
    if sm and sm.currentSeason:
        return sm.currentSeason.seasonNumber
    return None


def _liveGameRules():
    sm = floosball_app.seasonManager if floosball_app else None
    if sm and sm.currentSeason and getattr(sm.currentSeason, 'gameRules', None):
        return sm.currentSeason.gameRules
    from game_rules import GameRules, loadRuleOverrides
    g = GameRules()
    ov = loadRuleOverrides()
    if ov:
        g.applyOverrides(ov, reason="rules view", source="persisted")
    return g


def _lastRuleChange():
    """The most recent applied Cores-vote change, or None, for the Rulebook pill."""
    season = _currentSeasonNumber()
    if season is None:
        return None
    from database.connection import get_session
    from database.repositories.rule_vote_repository import RuleVoteRepository
    from constants import RULE_VOTE_CANDIDATES
    import json as _json
    session = get_session()
    try:
        w = RuleVoteRepository(session).lastResolvedApplied(season)
        if not w or not w.winner_key or w.winner_key == 'none':
            return None
        field = w.winner_key

        def _dec(v):
            try:
                return _json.loads(v) if v is not None else None
            except Exception:
                return None
        # Label: a scalar winner key IS a candidate field; a preset winner key
        # (a preset key or 'revert:<candidate>') resolves to its mechanic label.
        # 'revert:multi' is the multi-select day-3 outcome (several rules put back) —
        # it carries the LIST of reverted labels as its label and has no single
        # from→to, so the display names them without arrows.
        _from = _dec(w.winner_prev)
        _to = _dec(w.winner_value)
        if field == 'revert:multi':
            label = _from or 'Rules reverted'
            _from = _to = None
        else:
            label = RULE_VOTE_CANDIDATES.get(field, {}).get('label') or _presetMechanicLabel(field)
        # LEGACY rows (resolved before reverts recorded real before/after values) stored
        # the LABEL as `from` and the literal "reverted" as `to` — which rendered
        # "Pyre restored Game Format: Game Format → Reverted". They can't be repaired
        # (the pre-revert value wasn't kept), so drop the bogus arrow and just name the
        # rule that was put back. New rows carry real values and are unaffected.
        if isinstance(_to, str) and _to.strip().lower() == 'reverted':
            _from = _to = None
        return {
            "field": field,
            "label": label,
            "kind": w.kind,                       # 'change' | 'revert'
            "core": w.core,                       # 'aris' | 'pyre'
            "from": _from,
            "to": _to,
        }
    except Exception:
        return None
    finally:
        session.close()


def _coreDisplayName(coreKey: Optional[str]) -> Optional[str]:
    if not coreKey:
        return None
    try:
        from managers.coresManager import CORES
        return CORES.get(coreKey, {}).get('displayName', coreKey.title())
    except Exception:
        return coreKey.title()


def _isVotingOpen(window) -> bool:
    """A window accepts votes until it's resolved (the sim resolves it when the
    day's games start). closes_at is only the frontend countdown target, not the
    gate — in non-scheduled modes it's backdated, so gating on it wrongly closed
    voting immediately."""
    return bool(window is not None and not window.resolved)


def _presetMechanicLabel(key: str) -> str:
    """The mechanic label owning a preset option key (a preset key or
    'revert:<candidate>'), e.g. 'Drive Clock'. Falls back to the owning mechanic by key
    PREFIX so a stale/renamed preset key (e.g. an old 'gf_chess_clock_18' from before the
    30:00 rename, still stored on a past rule-vote) resolves to its mechanic instead of
    leaking the raw key into the Rulebook."""
    from constants import RULE_VOTE_CANDIDATES
    for f, spec in RULE_VOTE_CANDIDATES.items():
        if 'presets' not in spec:
            continue
        if key == 'revert:' + f or any(p['key'] == key for p in (spec.get('presets') or [])):
            return spec.get('label', f)
    # Not in the current preset set — recover the mechanic from the key prefix
    # (gf_* = a Game Format preset, dc_* = a Drive Clock preset).
    if key.startswith('gf_') or key.startswith('revert:gameFormat'):
        return RULE_VOTE_CANDIDATES.get('gameFormat', {}).get('label', 'Game Format')
    if key.startswith('dc_') or key.startswith('revert:driveClock'):
        return RULE_VOTE_CANDIDATES.get('driveClock', {}).get('label', 'Drive Clock')
    return key


def _presetCandidateField(key: str) -> str:
    """The candidate field owning a preset option key (e.g. a Drive Clock preset key
    -> 'driveClock'), for ballot-metadata lookup. Falls back to the key."""
    from constants import RULE_VOTE_CANDIDATES
    for f, spec in RULE_VOTE_CANDIDATES.items():
        if 'presets' in spec and any(p['key'] == key for p in (spec.get('presets') or [])):
            return f
    return key


def _formatPresetInfo(key: str):
    """(formatName, description) for a game-format preset option key, else None. The
    ballot name drops the parenthetical config detail (e.g. "Darts (land on 18)" ->
    "Darts") since the description already conveys it."""
    import re
    from constants import GAME_FORMAT_PRESETS, GAME_FORMAT_DESCRIPTIONS
    for p in GAME_FORMAT_PRESETS:
        if p['key'] == key:
            name = re.sub(r'\s*\(.*\)\s*', '', p['label']).strip()
            return name, GAME_FORMAT_DESCRIPTIONS.get(p['patch'].get('gameFormat'), '')
    return None


def _fmtRuleVal(field: str, v) -> str:
    """Human-readable value for a rule field (mirrors the frontend fmtRuleValue, plus
    per-field valueLabels e.g. the scoring-model enum)."""
    from constants import RULE_VOTE_CANDIDATES
    if isinstance(v, bool):
        return "On" if v else "Off"
    if v is None:
        return "—"
    vl = RULE_VOTE_CANDIDATES.get(field, {}).get("valueLabels") or {}
    if v in vl:
        return vl[v]
    if isinstance(v, str):
        return v[:1].upper() + v[1:]
    n = float(v)
    return str(int(n)) if n == int(n) else str(round(n * 10) / 10)


def _ruleVoteOptions(window, gameRules) -> List[Dict[str, Any]]:
    """Build the ballot's option views for a window. Each option carries a main `label`
    and a `description` sub-line:
      - SCALAR change   -> "Downs: 5"                 / "Current: 4"
      - ON/OFF change   -> "Enable Conversion Ladder" / "<brief explanation>"
      - GAME FORMAT     -> "Game Format: First to 30" / "<format description>"
      - Drive Clock     -> "Enable Drive Clock"       / "<chosen preset, e.g. 90 seconds…>"
      - REVERT (any)    -> "<rule name>"              / "Back to <default/standard>"
    """
    from database.repositories.rule_vote_repository import RuleVoteRepository
    from constants import RULE_VOTE_CANDIDATES, RULE_BALLOT_META
    isRevert = getattr(window, 'kind', None) == 'revert'
    out = []
    for spec in RuleVoteRepository.optionSpecsOf(window):
        field = spec["field"]
        key = spec["key"]
        cand = RULE_VOTE_CANDIDATES.get(field, {}) if field else {}
        meta = RULE_BALLOT_META.get(field, {}) if field else {}
        if field is not None:
            cur = getattr(gameRules, field, None)
            if isRevert:
                # A restore to default (multi-select day) — name it, note the target.
                label = meta.get("short") or cand.get("label", field)
                desc = f"Back to {_fmtRuleVal(field, spec['value'])}"
            elif isinstance(cur, bool):
                # On/off toggle — an action line + a brief explanation.
                label = meta.get("enable", cand.get("label", field))
                desc = meta.get("desc", "")
            else:
                # Scalar / enum — "<short>: <proposed>" over "Current: <current>".
                short = meta.get("short", cand.get("label", field))
                label = f"{short}: {_fmtRuleVal(field, spec['value'])}"
                desc = f"Current: {_fmtRuleVal(field, cur)}"
            out.append({"key": key, "field": field, "label": label,
                        "description": desc, "current": cur, "proposed": spec["value"]})
            continue

        # PRESET options (field is None): game format, Drive Clock, or a preset revert.
        fmtInfo = None if isRevert else _formatPresetInfo(key)
        if fmtInfo is not None:
            name, desc = fmtInfo
            out.append({"key": key, "field": None, "label": f"Game Format: {name}",
                        "description": desc, "current": None, "proposed": None})
        elif isRevert:
            mech = _presetMechanicLabel(key)
            out.append({"key": key, "field": None, "label": mech,
                        "description": "Back to Standard" if mech == "Game Format" else "Back to Off",
                        "current": None, "proposed": None})
        else:
            # A non-format preset mechanic (Drive Clock) — enable it; the sub-line is the
            # chosen preset variant (e.g. "90 seconds, whole drive").
            from constants import RULE_BALLOT_META as _M
            mechField = _presetCandidateField(key)
            out.append({"key": key, "field": None,
                        "label": _M.get(mechField, {}).get("enable", f"Enable {_presetMechanicLabel(key)}"),
                        "description": spec.get("label", ""),
                        "current": None, "proposed": None})
    return out


def _openRuleVote(repo, season, session=None):
    """The season's open rule-change ballot, or None while rule votes are switched off.

    ⚠️ Every reader of the open ballot goes through here (status, ballot, cast, withdraw,
    the Discord reminder list), so switching votes off on the Admin panel hides an
    already-open ballot at once instead of at the next resolve, when the sim closes it.
    """
    from constants import ruleVotesEnabled
    if not ruleVotesEnabled(session):
        return None
    return repo.getOpenWindow(season)


@app.get("/api/rules/vote/status")
def get_rule_vote_status():
    """Is a Cores rule-change vote open? Drives the nav badge + the dashboard popup."""
    season = _currentSeasonNumber()
    if season is None:
        return build_success_response({"open": False})
    from database.connection import get_session
    from database.repositories.rule_vote_repository import RuleVoteRepository
    session = get_session()
    try:
        w = _openRuleVote(RuleVoteRepository(session), season, session)
        if not w:
            return build_success_response({"open": False, "season": season})
        return build_success_response({
            "open": True,
            "season": season,
            "windowId": w.id,
            "kind": w.kind,
            "core": w.core,
            "coreDisplayName": _coreDisplayName(w.core),
            "closesAt": (w.closes_at.isoformat() + 'Z') if w.closes_at else None,
            "votingOpen": _isVotingOpen(w),
        })
    finally:
        session.close()


@app.get("/api/rules/vote/ballot")
def get_rule_vote_ballot(user: Optional[_User] = Depends(_getOptionalUser)):
    """The open vote's Core conversation, options (current -> proposed), live totals,
    the user's current pick, and close time. Totals are shown live (unlike awards)."""
    season = _currentSeasonNumber()
    if season is None:
        return build_success_response({"open": False})
    from database.connection import get_session
    from database.repositories.rule_vote_repository import RuleVoteRepository
    session = get_session()
    try:
        repo = RuleVoteRepository(session)
        w = _openRuleVote(repo, season, session)
        if not w:
            return build_success_response({"open": False, "season": season})
        options = _ruleVoteOptions(w, _liveGameRules())
        isRevert = w.kind == 'revert'
        # Revert is MULTI-SELECT approval: totals = per-option approval counts, and
        # the user carries a set of picks. Change is single-pick plurality.
        if isRevert:
            counts, _voters = repo.revertCounts(w.id)
            totals = counts
            myPicks = repo.getUserRevertSelection(user.id, w.id) if user else []
        else:
            totals = repo.tally(w.id)
            myPicks = None
        return build_success_response({
            "open": True,
            "season": season,
            "windowId": w.id,
            "kind": w.kind,
            "multiSelect": isRevert,
            "core": w.core,
            "coreDisplayName": _coreDisplayName(w.core),
            "prompt": w.prompt_line,
            "reactPick": w.react_pick_line,
            "reactNone": w.react_none_line,
            "options": options,
            "totals": totals,
            "myPick": repo.getUserVote(user.id, w.id) if (user and not isRevert) else None,
            "myPicks": myPicks,
            "closesAt": (w.closes_at.isoformat() + 'Z') if w.closes_at else None,
            "votingOpen": _isVotingOpen(w),
        })
    finally:
        session.close()


@app.post("/api/rules/vote")
def cast_rule_vote(req: _RuleVoteRequest, user: _User = Depends(_getCurrentUser)):
    """Cast (or change) the user's single pick in the open rule-change vote. Free.
    The pick must be 'none' or one of the offered options, and voting must be open."""
    season = _currentSeasonNumber()
    if season is None:
        raise HTTPException(400, "No active season")
    from database.connection import get_session
    from database.repositories.rule_vote_repository import RuleVoteRepository
    session = get_session()
    try:
        repo = RuleVoteRepository(session)
        w = _openRuleVote(repo, season, session)
        if not w:
            raise HTTPException(400, "No rule-change vote is open right now")
        if not _isVotingOpen(w):
            raise HTTPException(400, "Voting has closed for this rule change")
        valid = set(RuleVoteRepository.optionsOf(w))
        if w.kind == 'revert':
            # MULTI-SELECT: the full set replaces the user's prior selection. Any
            # unknown key is rejected. The 'none' sentinel is a KEEP-EVERYTHING ballot
            # (counts as a voter, approves no rule) — mutually exclusive with rule picks;
            # an empty set clears their ballot (a full withdrawal).
            raw = [k for k in (req.optionKeys or []) if k]
            rulePicks = [k for k in raw if k != 'none']
            bad = [k for k in rulePicks if k not in valid]
            if bad:
                raise HTTPException(400, "That option is not on the ballot")
            # picking any rule wins over 'none'; otherwise honor an explicit keep-all
            stored = rulePicks if rulePicks else (['none'] if 'none' in raw else [])
            repo.setRevertSelection(user.id, w.id, stored)
            session.commit()
            counts, _voters = repo.revertCounts(w.id)
            return build_success_response({
                "season": season, "windowId": w.id,
                "myPicks": stored, "totals": counts,
            })
        # single-pick change
        if req.optionKey not in (valid | {"none"}):
            raise HTTPException(400, "That option is not on the ballot")
        repo.castVote(user.id, w.id, req.optionKey)
        session.commit()
        return build_success_response({
            "season": season,
            "windowId": w.id,
            "myPick": req.optionKey,
            "totals": repo.tally(w.id),
        })
    finally:
        session.close()


@app.post("/api/rules/vote/withdraw")
def withdraw_rule_vote(user: _User = Depends(_getCurrentUser)):
    """Clear the user's pick in the open rule-change vote."""
    season = _currentSeasonNumber()
    if season is None:
        raise HTTPException(400, "No active season")
    from database.connection import get_session
    from database.repositories.rule_vote_repository import RuleVoteRepository
    session = get_session()
    try:
        repo = RuleVoteRepository(session)
        w = _openRuleVote(repo, season, session)
        if not w:
            raise HTTPException(400, "No rule-change vote is open right now")
        if not _isVotingOpen(w):
            raise HTTPException(400, "Voting has closed for this rule change")
        repo.withdrawVote(user.id, w.id)
        session.commit()
        return build_success_response({
            "season": season, "windowId": w.id, "myPick": None,
            "totals": repo.tally(w.id),
        })
    finally:
        session.close()


@app.get("/api/cores/status", response_model=Dict[str, Any])
async def cores_status():
    """Public, number-free Criticality status for the Cores control room.

    Unlike /api/debug/anomaly-state (which exposes the hidden aggregate and
    threshold and is a testing aid only), this returns just the qualitative
    band — dormant / stirring / unstable / critical / stabilizing — plus
    suppression state and the Core that led the most recent patch. The whole
    point is that users feel the pressure without a gauge to optimize against,
    so no raw numbers are surfaced here."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    sm = floosball_app.seasonManager
    seasonNumber = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    from managers.anomalyManager import getCriticalityStatus
    from managers.coresManager import CORES
    status = getCriticalityStatus(seasonNumber, currentWeek)
    activeCore = status.get('activeCore')
    status['activeCoreDisplayName'] = (
        CORES.get(activeCore, {}).get('displayName') if activeCore else None
    )
    return build_success_response(status)


# Live data-aware beats (anomaly observation, game-result reaction) are weighted
# to appear about as often as a SINGLE canned idle exchange — not preferentially.
# The actual idle-request chance is computed per call as
# numDataBeats / (idleExchanges + numDataBeats), so each data bucket sits in the
# idle rotation like one more line rather than dominating it.


def _gatherAnomalyObservation() -> Optional[Dict[str, Any]]:
    """Assemble live anomaly state into the `obs` dict coresManager's
    observation generator consumes. None if there is no state yet."""
    if floosball_app is None:
        return None
    sm = floosball_app.seasonManager
    seasonNumber = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    from database.connection import get_session
    from database.models import LeagueAnomalyState, PlayerAttention, AnomalyState, Player
    from managers.anomalyManager import getCriticalityStatus
    session = get_session()
    try:
        state = session.query(LeagueAnomalyState).filter_by(season=seasonNumber).first()
        if state is None:
            return None
        top = (
            session.query(PlayerAttention, Player.name)
            .join(Player, Player.id == PlayerAttention.player_id)
            .filter(PlayerAttention.season == seasonNumber)
            .order_by(PlayerAttention.score.desc())
            .limit(10).all()
        )
        elevated = (
            session.query(AnomalyState, Player.name)
            .join(Player, Player.id == AnomalyState.player_id)
            .filter(AnomalyState.season == seasonNumber)
            .filter(AnomalyState.state.in_(['rampant', 'awakened', 'cleansed']))
            .all()
        )
        nOverCap = (
            session.query(PlayerAttention)
            .filter(PlayerAttention.season == seasonNumber)
            .filter(PlayerAttention.over_cap_carry > 0)
            .count()
        )
    finally:
        session.close()
    agg = float(state.aggregate_score or 0.0)
    threshold = int(state.threshold or 1)
    status = getCriticalityStatus(seasonNumber, currentWeek)
    awakened = [
        {'name': n, 'state': a.state, 'ability': a.ability, 'abilityTier': a.ability_tier}
        for a, n in elevated
    ]
    return {
        'aggregate': agg,
        'threshold': threshold,
        'pct': round(agg / max(1, threshold) * 100, 1),
        'week': currentWeek,
        'band': status.get('status'),
        'bandLabel': status.get('label'),
        'inSuppression': status.get('inSuppression', False),
        'topPlayers': [
            {'name': n, 'score': float(pa.score), 'peak': float(pa.peak_score),
             'carry': float(pa.over_cap_carry)}
            for pa, n in top
        ],
        'awakened': awakened,
        'nAwakened': sum(1 for x in awakened if x['state'] == 'awakened'),
        'nRampant': sum(1 for x in awakened if x['state'] == 'rampant'),
        'nOverCap': nOverCap,
    }


def _gatherRecentGameResults() -> List[Dict[str, Any]]:
    """Most-recently-completed week's final games, shaped for coresManager's
    game-result reactions (winner/loser/scores/margin/total/overtime/upset)."""
    if floosball_app is None:
        return []
    sm = floosball_app.seasonManager
    seasonNumber = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    from database.connection import get_session
    from database.models import Game, Team
    session = get_session()
    try:
        latest = (
            session.query(Game.week)
            .filter(Game.season == seasonNumber, Game.status == 'final')
            .order_by(Game.week.desc()).first()
        )
        if not latest:
            return []
        wk = latest[0]
        rows = (
            session.query(Game)
            .filter(Game.season == seasonNumber, Game.status == 'final', Game.week == wk)
            .all()
        )
        teams = {t.id: t for t in session.query(Team).all()}
        out: List[Dict[str, Any]] = []
        for g in rows:
            ht, at = teams.get(g.home_team_id), teams.get(g.away_team_id)
            if not ht or not at or g.home_score == g.away_score:
                continue
            if g.home_score > g.away_score:
                w, l, ws, ls = ht, at, g.home_score, g.away_score
            else:
                w, l, ws, ls = at, ht, g.away_score, g.home_score
            out.append({
                'winner': w.name, 'loser': l.name,
                'winnerScore': ws, 'loserScore': ls,
                'margin': ws - ls, 'total': ws + ls,
                'overtime': bool(g.is_overtime),
                # No ELO on Team; use overall rating as the upset proxy.
                'upset': (w.overall_rating or 0) + 4 < (l.overall_rating or 0),
                'week': wk,
            })
        return out
    finally:
        session.close()


@app.get("/api/cores/conversation", response_model=Dict[str, Any])
async def cores_conversation(event: str = Query(default="idle")):
    """A fresh multi-Core exchange for the Cores control room. Returns an ordered
    list of turns, each `{core, coreDisplayName, text, turnIndex, turnCount}`.
    Ephemeral flavor — not persisted to the news feed.

    Events:
      * `idle` (default) — ambient banter; may surface a live data-aware beat
        (anomaly observation or game-result reaction) when data is available.
      * `observe` — force a live data-aware beat (anomaly or game), falling back
        to `idle` if there is no state yet.
      * any other event with an exchange pool (e.g. `warning_high`) — that pool.

    Data-aware beats reference RAW values (aggregate/threshold/percent, scores).
    This is deliberate and lives only here — the public header/news feed stay
    number-free (see getCriticalityStatus)."""
    import random as _random
    from managers.coresManager import (
        exchangeEntriesFor, hasExchange, exchangePoolSize,
        observationEntriesFor, gameResultEntriesFor,
    )

    def _shape(turns: List[Dict[str, Any]], evt: str) -> Dict[str, Any]:
        return build_success_response({
            'event': evt,
            'turns': [
                {
                    'core': t.get('core'),
                    'coreDisplayName': t.get('coreDisplayName'),
                    'text': t.get('text'),
                    'turnIndex': t.get('turnIndex', 0),
                    'turnCount': t.get('turnCount', len(turns)),
                }
                for t in turns
            ],
        })

    # Build whatever live data-aware beats are available right now.
    dataBeats: List[Tuple[str, List[Dict[str, Any]]]] = []
    if event in ('observe', 'idle'):
        obs = _gatherAnomalyObservation()
        if obs is not None:
            entries = observationEntriesFor(obs)
            if entries:
                dataBeats.append(('observe', entries))
        games = _gatherRecentGameResults()
        if games:
            entries = gameResultEntriesFor(games)
            if entries:
                dataBeats.append(('game', entries))

    if event == 'observe':
        if dataBeats:
            evt, entries = _random.choice(dataBeats)
            return _shape(entries, evt)
        event = 'idle'  # nothing to observe yet — fall back to canned banter

    if event == 'idle' and dataBeats:
        # Weight each data bucket like a single idle exchange: chance to surface
        # one = numDataBeats / (idleExchanges + numDataBeats).
        idleCount = exchangePoolSize('idle')
        total = idleCount + len(dataBeats)
        if total > 0 and _random.random() < (len(dataBeats) / total):
            evt, entries = _random.choice(dataBeats)
            return _shape(entries, evt)

    if not hasExchange(event):
        event = "idle"
    return _shape(exchangeEntriesFor(event), event)


@app.post("/api/debug/anomaly-bump", response_model=Dict[str, Any])
async def debug_anomaly_bump(player_id: int, amount: float = 50.0):
    """Testing aid — force-add attention to a specific player. Skips
    the weekly tick / engagement-source aggregation. Useful for jumping
    a player past Awakening on demand. NOT gated on admin."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    sm = floosball_app.seasonManager
    seasonNumber = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    from database.connection import get_session
    from database.models import PlayerAttention
    session = get_session()
    try:
        row = session.query(PlayerAttention).filter_by(
            player_id=player_id, season=seasonNumber,
        ).first()
        if row is None:
            row = PlayerAttention(
                player_id=player_id, season=seasonNumber,
                score=0.0, over_cap_carry=0.0, peak_score=0.0,
            )
            session.add(row)
        row.score = float(row.score) + amount
        if row.score > float(row.peak_score):
            row.peak_score = float(row.score)
        session.commit()
        return build_success_response({
            'playerId': player_id,
            'newScore': float(row.score),
        })
    finally:
        session.close()


@app.post("/api/debug/anomaly-tick", response_model=Dict[str, Any])
async def debug_anomaly_tick():
    """Testing aid — fire the weekly anomaly aggregation NOW instead of
    waiting for the next week_start. Useful in fast modes where the
    week loop already finished by the time you want to poke at state."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    sm = floosball_app.seasonManager
    seasonNumber = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    from managers.anomalyManager import weeklyTick
    weeklyTick(seasonNumber, currentWeek)
    return build_success_response({'fired': True, 'season': seasonNumber, 'week': currentWeek})


# ── Rule-change + Criticality testing aids (ungated, like the anomaly debug set) ──
@app.post("/api/debug/rule-vote/open")
def debug_rule_vote_open(kind: str = "change"):
    """Testing aid — force-open a Cores rule-change vote for the current season NOW,
    so the popup appears immediately (bypasses the escalation roll; stays open ~1h).
    kind = 'change' (Aris) or 'revert' (Pyre). NOT admin-gated."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    sm = floosball_app.seasonManager
    if not (sm and sm.currentSeason):
        raise HTTPException(400, "No active season")
    wid = sm._ruleVoteMgr().forceOpenWindow(
        sm.currentSeason.seasonNumber, sm.currentSeason.currentWeek or 1,
        sm.currentSeason.gameRules, kind=kind)
    if wid is None:
        raise HTTPException(400, "No candidate rules available for that kind right now")
    return build_success_response({"windowId": wid, "kind": kind})


@app.post("/api/debug/rule-vote/resolve")
def debug_rule_vote_resolve():
    """Testing aid — resolve the open rule vote NOW (applies the winner + fires the
    outcome beat / Rulebook-pill notification). NOT admin-gated."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    sm = floosball_app.seasonManager
    if not (sm and sm.currentSeason):
        raise HTTPException(400, "No active season")
    winner = sm._ruleVoteMgr().resolveOpenWindow(
        sm.currentSeason.seasonNumber, sm.currentSeason.gameRules)
    return build_success_response({"winner": winner})


@app.post("/api/debug/criticality/trigger")
def debug_criticality_trigger(duration: int = 4):
    """Testing aid — force a Criticality window for the current season (enables the
    per-game chaos rulesets + the site-wide / Rulebook glitch). `duration` weeks.
    NOT admin-gated. Use /api/debug/criticality/clear to end it."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    sm = floosball_app.seasonManager
    if not (sm and sm.currentSeason):
        raise HTTPException(400, "No active season")
    season = sm.currentSeason.seasonNumber
    week = sm.currentSeason.currentWeek or 1
    from database.connection import get_session
    from database.models import AppSetting, LeagueAnomalyState
    session = get_session()
    try:
        row = session.query(AppSetting).filter_by(key='criticality_enabled').first()
        if row is None:
            session.add(AppSetting(key='criticality_enabled', value='true'))
        else:
            row.value = 'true'
        state = session.query(LeagueAnomalyState).filter_by(season=season).first()
        if state is None:
            state = LeagueAnomalyState(season=season)
            session.add(state)
        state.last_thinning_week = week
        patches = list(state.cores_patches_applied or [])
        patches.append({'event': 'thinning_trigger', 'start_week': week, 'duration': int(duration)})
        state.cores_patches_applied = patches
        session.commit()
        return build_success_response({"season": season, "week": week, "duration": int(duration)})
    finally:
        session.close()


@app.post("/api/debug/criticality/clear")
def debug_criticality_clear():
    """Testing aid — end the forced Criticality window (games return to the shared
    ruleset, glitch clears). NOT admin-gated."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    sm = floosball_app.seasonManager
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    from database.connection import get_session
    from database.models import LeagueAnomalyState
    session = get_session()
    try:
        state = session.query(LeagueAnomalyState).filter_by(season=season).first()
        if state is not None:
            state.last_thinning_week = None
            session.commit()
        return build_success_response({"cleared": True, "season": season})
    finally:
        session.close()


@app.get("/api/players/{player_id}/anomaly", response_model=Dict[str, Any])
async def get_player_anomaly(player_id: int):
    """Anomaly state for a player in the current season.

    Returns the state ladder label (stable / stirring / erratic /
    rampant / awakened / cleansed) and, for awakened players, the
    rolled ability + tier. Intentionally does NOT expose the raw
    attention score — users see symptoms (the badge label, the
    occasional glitch line in plays) but not the underlying cause.

    Returns null if the player has no anomaly record this season
    (i.e., still Stable — never crossed Stirring threshold).
    """
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    sm = floosball_app.seasonManager
    seasonNumber = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    from database.connection import get_session
    from database.models import AnomalyState
    session = get_session()
    try:
        row = session.query(AnomalyState).filter_by(
            player_id=player_id, season=seasonNumber,
        ).first()
        if row is None or row.state in (None, 'stable'):
            return build_success_response(None)
        # L4 awakened signature power (gated) — the player's ONE career power + the situations it works in.
        from constants import ANOMALY_AWAKENED_POWERS_ENABLED
        signaturePower = None
        if ANOMALY_AWAKENED_POWERS_ENABLED and row.state == 'awakened':
            from managers import awakenedPowers
            from database.models import Player as _Player
            player = session.query(_Player).filter_by(id=player_id).first()
            key = player.signature_power if player else None
            if key:
                signaturePower = {
                    'key': key,
                    'name': awakenedPowers.powerName(key),
                    'concept': awakenedPowers.powerConcept(key),
                    'situations': awakenedPowers.coveredSituations(key),
                }
        return build_success_response({
            'state': row.state,
            'ability': row.ability,
            'abilityTier': row.ability_tier,
            'awakenedAtWeek': row.awakened_at_week,
            'seasonsCarried': row.seasons_carried,
            'signaturePower': signaturePower,
        })
    finally:
        session.close()


@app.get("/api/recent-off-day", response_model=Dict[str, Any])
async def get_recent_off_day(limit: int = 30):
    """Recent off-day broadcast events for the highlights feed backfill.
    Frontend reads this on mount so the feed isn't empty before the next
    tick fires. In-memory ring buffer."""
    capped = max(1, min(limit, RECENT_OFF_DAY_LIMIT))
    return build_success_response(list(_recentOffDayEvents)[:capped])


@app.get("/api/quotes/offday", response_model=Dict[str, Any])
async def get_personalized_off_day_quotes(
    count: int = 1,
    user: Optional[_User] = Depends(_getOptionalUser),
):
    """Compose off-day quotes for players the calling user cares about
    (favorite team roster, fantasy roster, followed players). Frontend
    polls this when no games are live so the feed always surfaces
    relevant content instead of broadcast-and-filter.

    Returns the same payload shape as the WS `player_off_day` event.
    Falls back to an empty array when the user has no scope (anon,
    no favorite team / fantasy roster / followed players) or when
    no eligible player happens to be rostered right now.
    """
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    personalityMgr = getattr(floosball_app, 'personalityManager', None)
    if personalityMgr is None or user is None:
        return build_success_response([])

    capped = max(1, min(count, 5))

    # Build the user's player scope: favorite-team roster + fantasy
    # lineup + followed players. We resolve through the in-memory
    # activePlayers list so personality data is already attached.
    from database.models import (
        FollowedPlayer, EquippedCard, UserCard, CardTemplate, User as _UserModel,
    )
    from database.connection import get_session as _getSession

    scopedIds: set[int] = set()
    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 1
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0

    _s = _getSession()
    try:
        dbUser = _s.query(_UserModel).filter_by(id=user.id).first()
        if dbUser and dbUser.favorite_team_id:
            for p in floosball_app.playerManager.activePlayers:
                team = getattr(p, 'team', None)
                if getattr(team, 'id', None) == dbUser.favorite_team_id:
                    scopedIds.add(p.id)
        # Fantasy lineup — fusion: the players DEPICTED by this week's equipped cards.
        eqRows = (
            _s.query(CardTemplate.player_id)
            .join(UserCard, CardTemplate.id == UserCard.card_template_id)
            .join(EquippedCard, UserCard.id == EquippedCard.user_card_id)
            .filter(
                EquippedCard.user_id == user.id,
                EquippedCard.season == currentSeason,
                EquippedCard.week == currentWeek,
            ).all()
        )
        for (pid,) in eqRows:
            if pid is not None:
                scopedIds.add(pid)
        for fid, in _s.query(FollowedPlayer.player_id).filter_by(user_id=user.id).all():
            scopedIds.add(fid)
    finally:
        _s.close()

    if not scopedIds:
        return build_success_response([])

    def _isRostered(p):
        if getattr(p, 'is_prospect', False):
            return False
        team = getattr(p, 'team', None)
        return getattr(team, 'id', None) is not None

    eligible = [
        p for p in floosball_app.playerManager.activePlayers
        if p.id in scopedIds
        and getattr(getattr(p, 'attributes', None), 'personality', None)
        and _isRostered(p)
    ]
    if not eligible:
        return build_success_response([])

    import random as _random
    pickN = min(capped, len(eligible))
    chosen = _random.sample(eligible, pickN)

    out = []
    for pl in chosen:
        payload = personalityMgr.composeOffDay(pl)
        if not payload:
            continue
        out.append(PlayerOffDayEvent.offDay(
            playerId=payload.get('playerId'),
            playerName=payload.get('playerName'),
            teamId=payload.get('teamId'),
            teamAbbr=payload.get('teamAbbr'),
            personality=payload.get('personality'),
            text=payload.get('text'),
        ))
    return build_success_response(out)


# ============================================================================
# REST API - SEASON & GAMES
# ============================================================================

@app.get("/api/currentGames", response_model=List[Dict[str, Any]])
async def get_current_games(response: Response):
    """
    Get all currently scheduled, active, and recently completed games

    Returns:
        List of games with real-time scores, status, and win probabilities
    """
    response.headers["Cache-Control"] = "public, max-age=3"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    
    try:
        season_mgr = floosball_app.seasonManager
        current_season = season_mgr.currentSeason
        
        if current_season is None or not hasattr(current_season, 'activeGames'):
            return []

        # Use activeGames if available, otherwise fall back to completed games
        # so finished games remain visible until the next week starts
        displayGames = current_season.activeGames
        if not displayGames:
            displayGames = getattr(current_season, 'completedWeekGames', None)
        if not displayGames:
            return []
        
        # Which games are featured (elite matchup / late-season bubble battle). The rule
        # lives in featured_games so the board's chip and anything else that asks cannot
        # drift — and so the cutline follows league size instead of a hardcoded 6.
        from featured_games import markFeatured
        markFeatured(floosball_app, displayGames,
                     currentWeek=getattr(current_season, 'currentWeek', 0))

        game_list = []
        for game in displayGames:
            game_dict = GameResponseBuilder.buildGameWithProbabilities(game)
            
            # Add current game state fields
            game_dict['startTime'] = game.startTime.replace(tzinfo=timezone.utc).timestamp()
            game_dict['status'] = game.status.name
            game_dict['isHalftime'] = game.isHalftime
            game_dict['isOvertime'] = game.isOvertime
            
            # Add possession info
            if hasattr(game, 'offensiveTeam'):
                game_dict['homeTeamPoss'] = (game.offensiveTeam == game.homeTeam)
                game_dict['awayTeamPoss'] = (game.offensiveTeam == game.awayTeam)
            
            # Add down and distance
            if hasattr(game, 'down'):
                # Ordinalize generically — chaos rules can set 5+ downs, so a hardcoded
                # 1st-4th map rendered a 5th down as "1st".
                d = game.down or 1
                suffix = 'th' if 11 <= (d % 100) <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(d % 10, 'th')
                down_text = f'{d}{suffix}'
                game_dict['downsPerSeries'] = getattr(getattr(game, 'gameRules', None), 'downsPerSeries', 4)
                if hasattr(game, 'yardsToEndzone') and game.yardsToEndzone < 10:
                    game_dict['downText'] = f'{down_text} & Goal'
                elif hasattr(game, 'yardsToFirstDown'):
                    game_dict['downText'] = f'{down_text} & {game.yardsToFirstDown}'

            # Add timeouts remaining
            game_dict['homeTimeouts'] = getattr(game, 'homeTimeoutsRemaining', 3)
            game_dict['awayTimeouts'] = getattr(game, 'awayTimeoutsRemaining', 3)

            # Drive Clock — mirror the WS game-state payload so the chip shows on the
            # initial REST load too (null unless the mechanic is on).
            try:
                if hasattr(game, '_driveClockActive') and game._driveClockActive():
                    gr = game.gameRules
                    game_dict['driveClock'] = {
                        'remaining': int(getattr(game, 'driveClockRemaining', 0)),
                        'unit': getattr(gr, 'driveClockUnit', 'seconds'),
                        'reset': getattr(gr, 'driveClockReset', 'possession'),
                        'limit': getattr(gr, 'driveClockLimit', 60),
                        'low': game._driveClockLow(),
                    }
                else:
                    game_dict['driveClock'] = None
            except Exception:
                game_dict['driveClock'] = None

            # Sideline Goals hoop state (open/made/missed per pair, this drive) on the
            # initial REST load — mirrors game_state so the field graphic colors right.
            try:
                if getattr(game.gameRules, 'sidelineGoalsEnabled', False):
                    _hpr = getattr(game, '_hoopPairResult', None) or {}
                    game_dict['sidelineGoals'] = {
                        'active': True,
                        'midfield': _hpr.get('midfield', 'open'),
                        'endzone': _hpr.get('endzone', 'open'),
                        'attackingHome': getattr(game, 'offensiveTeam', None) is getattr(game, 'homeTeam', None),
                    }
                else:
                    game_dict['sidelineGoals'] = None
            except Exception:
                game_dict['sidelineGoals'] = None

            # Format-specific display fields (play_limit's plays-remaining, target's
            # points-to-go) on the initial REST load too — mirrors game_state.
            try:
                fmt = getattr(game, 'format', None)
                if fmt is not None:
                    game_dict.update(fmt.stateExtra(game))
            except Exception:
                pass

            game_list.append(game_dict)
        
        # Sort: status first (Active → Scheduled → Final),
        # then within each group: upset alert → featured → rest
        status_order = {'Active': 0, 'Scheduled': 1, 'Final': 2}
        def interestRank(g):
            if g.get('isUpsetAlert'): return 0
            if g.get('isFeatured'):   return 1
            return 2
        game_list.sort(key=lambda g: (status_order.get(g.get('status'), 3), interestRank(g)))
        
        return game_list
    
    except Exception as e:
        logger.error(f"Error getting current games: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/weekGames", response_model=List[Dict[str, Any]])
async def get_week_games(week: int, response: Response):
    """Final scores for a completed week of the CURRENT season.

    Reads persisted game rows (authoritative + restart-safe) and styles them with
    the live team objects, emitting the same card shape the scoreboard already
    consumes (see GameResponseBuilder.buildGameWithProbabilities). Powers the
    scoreboard's back/forward week navigation so users can browse past scores
    without digging into a team's schedule. Live/current week stays on
    /api/currentGames; this serves finished weeks only.
    """
    response.headers["Cache-Control"] = "public, max-age=30"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    try:
        season_mgr = floosball_app.seasonManager
        current_season = season_mgr.currentSeason
        if current_season is None:
            return []
        seasonNum = current_season.seasonNumber
        teamMgr = floosball_app.teamManager

        from database.connection import get_session
        from database.models import Game as _DBGame
        session = get_session()
        try:
            rows = (session.query(_DBGame)
                    .filter_by(season=seasonNum, week=week, status='final')
                    .all())
        finally:
            session.close()

        def _teamObj(teamId):
            t = teamMgr.getTeamById(teamId) if hasattr(teamMgr, 'getTeamById') else \
                next((x for x in teamMgr.teams if x.id == teamId), None)
            if t is None:
                return {'id': str(teamId), 'name': 'Unknown', 'city': '', 'abbr': '?',
                        'color': '#64748b', 'secondaryColor': '#64748b', 'tertiaryColor': '#64748b',
                        'record': '', 'elo': 1500}
            abbr = t.abbr if getattr(t, 'abbr', None) else t.name[:3].upper()
            return {
                'id': str(t.id), 'name': t.name, 'city': getattr(t, 'city', ''), 'abbr': abbr,
                'color': t.color,
                'secondaryColor': getattr(t, 'secondaryColor', t.color),
                'tertiaryColor': getattr(t, 'tertiaryColor', t.color),
                'record': f"{t.seasonTeamStats.get('wins', 0)}-{t.seasonTeamStats.get('losses', 0)}"
                          if hasattr(t, 'seasonTeamStats') else '',
                'elo': getattr(t, 'elo', 1500),
            }

        result = []
        for g in rows:
            # Frames matches are decided by FRAMES WON (points only break a tie), so a
            # finished frames game reports its frames block + a frames-based winner rather
            # than the raw point total. Standard games have no format_state → point totals.
            frames = _framesFromFormatState(g.format_state)
            if frames:
                _ws = _framesWinnerSide(frames, g.home_score, g.away_score)
                homeWon = _ws == 'home'
                awayWon = _ws == 'away'
            else:
                homeWon = g.home_score > g.away_score
                awayWon = g.away_score > g.home_score
            homeTeam = _teamObj(g.home_team_id)
            awayTeam = _teamObj(g.away_team_id)
            winner = homeTeam['name'] if homeWon else (awayTeam['name'] if awayWon else None)
            # The persisted box score, when there is one. Games that finished before the
            # column existed simply have no `gameStats` key — see _teamStatsFromRow: the
            # card must be able to tell "not recorded" from "nothing happened".
            teamStats = _teamStatsFromRow(getattr(g, 'team_stats', None))
            entry = {
                'id': str(g.id),
                'seasonNumber': g.season,
                'week': g.week,
                'playoffRound': g.playoff_round,
                'gameType': 'playoff' if g.is_playoff else 'regular',
                'homeTeam': homeTeam,
                'awayTeam': awayTeam,
                'status': 'Final',
                'homeScore': g.home_score,
                'awayScore': g.away_score,
                # ⚠️ `ot` WAS MISSING HERE AND THE COLUMN HAS ALWAYS EXISTED. A past
                # overtime game served four quarters that do not sum to its own final
                # score, and the points that decided it appeared nowhere on the line —
                # the readers derive the OT column from this field, so omitting it is
                # indistinguishable from the game never having gone to overtime.
                'quarterScores': {
                    'home': {'q1': g.home_score_q1, 'q2': g.home_score_q2,
                             'q3': g.home_score_q3, 'q4': g.home_score_q4,
                             'ot': g.home_score_ot},
                    'away': {'q1': g.away_score_q1, 'q2': g.away_score_q2,
                             'q3': g.away_score_q3, 'q4': g.away_score_q4,
                             'ot': g.away_score_ot},
                },
                # ⚠️ A finished game reports quarter 4 even when it went to overtime —
                # the OT points are the only witness, which is why the readers test both.
                'quarter': 4,
                'timeRemaining': '0:00',
                # Win probability intentionally omitted for finished past games —
                # the scoreboard hides the gauge for completed weeks (the card
                # reserves the height so sizing stays consistent).
                'isComplete': True,
                'winningTeam': winner,
                'isUpsetAlert': False,
                'isFeatured': False,
            }
            # Omitted, not emptied, when the game predates the column — a card that
            # cannot tell those apart will print "0 first downs" about a real game.
            if teamStats:
                entry['gameStats'] = teamStats
            # Frames block (frames won, tiebreak, per-frame line) so the card shows the
            # match result, not the point total. GameCard keys off frames.active.
            if frames:
                entry['frames'] = frames
            result.append(entry)
        # Stable order: featured/upset not relevant here, sort by game id (kickoff order)
        result.sort(key=lambda x: int(x['id']))
        return result
    except Exception as e:
        logger.error(f"Error getting week games (week={week}): {e}")
        raise HTTPException(status_code=500, detail=str(e))


def _buildMatchupPreview(game) -> dict:
    """Build pre-game matchup comparison from season team stats."""
    def _teamStats(team):
        off = team.seasonTeamStats.get('Offense', {})
        dfn = team.seasonTeamStats.get('Defense', {})
        return {
            'avgPts': off.get('avgPts', 0),
            'avgPtsAlwd': dfn.get('avgPtsAlwd', 0),
            'avgPassYards': off.get('avgPassYards', 0),
            'avgPassTds': off.get('avgPassTds', 0),
            'avgRunYards': off.get('avgRunYards', 0),
            'avgRunTds': off.get('avgRunTds', 0),
            'avgYards': off.get('avgYards', 0),
            'avgYardsAlwd': dfn.get('avgYardsAlwd', 0),
            'avgPassYardsAlwd': dfn.get('avgPassYardsAlwd', 0),
            'avgRunYardsAlwd': dfn.get('avgRunYardsAlwd', 0),
            'avgSacks': dfn.get('avgSacks', 0),
            'avgInts': dfn.get('avgInts', 0),
        }
    return {
        'home': _teamStats(game.homeTeam),
        'away': _teamStats(game.awayTeam),
    }


def _inMemoryGame(game_id: int):
    """A game object this process holds: the active slate first, then the season's schedule."""
    season = floosball_app.seasonManager.currentSeason if floosball_app is not None else None
    if season is None:
        return None
    for g in getattr(season, 'activeGames', None) or []:
        if g.id == game_id:
            return g
    for week in getattr(season, 'schedule', None) or []:
        for g in (week.get('games', []) if isinstance(week, dict) else []):
            if getattr(g, 'id', None) == game_id:
                return g
    return None


def _filmArt(game):
    import film_live as FL
    try:
        return FL.artUrls(game.homeTeam.abbr, game.awayTeam.abbr)
    except Exception:
        return None


@app.get("/api/games/{game_id}/film", response_model=Dict[str, Any])
async def get_game_film(game_id: int, since: int = Query(default=0, ge=0)):
    """The Watch view's film (owner, 2026-11-27; `film_live`): both clubs as the film page names them and the game's
    film items from `since` on, in the film page's own reel format. Live and kept only in memory, for the game this
    process played; a game with no film (the film off, or a legacy game) has no items."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    game = _inMemoryGame(game_id)
    if game is None:
        raise HTTPException(status_code=404, detail="Game not found")
    items = getattr(game, 'filmItems', None) or []
    return {'gameId': game_id, 'status': getattr(getattr(game, 'status', None), 'name', None),
            'total': len(items), 'since': since, 'items': items[since:], 'break': getattr(game, 'filmBreak', None),
            'gap': getattr(game, 'filmGap', None),             # the gap after the last play, once decided (`Game._filmGap`)
            'art': _filmArt(game),                              # the stadium, once drawn, for a page opened before it was
            'postgame': getattr(game, 'filmPostgame', None),
            'nextAlign': getattr(game, 'filmNextAlign', None),  # a no-huddle snap's formation, before it goes out (`Game._filmAlignAndWait`)    # the players' lines at the final whistle (`film_live.postgameSays`)
            **game.filmHeader()}


@app.get("/api/games/{game_id}/watch")
async def get_game_watch(game_id: int):
    """The Watch view (owner, 2026-11-27): the film page for a game, playing live (`film_live.watchPage`)."""
    from fastapi.responses import HTMLResponse
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    game = _inMemoryGame(game_id)
    if game is None:
        raise HTTPException(status_code=404, detail="Game not found")
    import film_live
    return HTMLResponse(film_live.watchPage(game), headers={'Cache-Control': 'no-store'})


@app.get("/api/film/art/{matchup}/{name}")
async def get_film_art(matchup: str, name: str):
    """A matchup's stadium and effects art for the Watch view (`film_live.drawArt`)."""
    import re as _re
    from fastapi.responses import FileResponse
    import film_live
    if not _re.fullmatch(r'[A-Z]{2,4}_[A-Z]{2,4}', matchup) or name not in film_live.ART_FILES:
        raise HTTPException(status_code=404, detail="Not found")
    path = os.path.join(film_live.ASSET_DIR, matchup, name)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Not drawn yet")
    return FileResponse(path, headers={'Cache-Control': 'public, max-age=86400'})


@app.get("/api/games/{game_id}", response_model=Dict[str, Any])
async def get_game_by_id(game_id: int, response: Response):
    """
    Get a specific game by ID

    Args:
        game_id: The game ID

    Returns:
        Game data with scores, status, win probabilities, and play info
    """
    response.headers["Cache-Control"] = "public, max-age=3"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    try:
        season_mgr = floosball_app.seasonManager
        current_season = season_mgr.currentSeason
        
        if current_season is None:
            raise HTTPException(status_code=404, detail="No active season")
        
        # Find the game in active games list
        game = None
        if getattr(current_season, 'activeGames', None):
            for g in current_season.activeGames:
                if g.id == game_id:
                    game = g
                    break
        
        # If not found in active games, search all games in schedule
        if game is None and hasattr(current_season, 'schedule'):
            for week_dict in current_season.schedule:
                week_games = week_dict.get('games', []) if isinstance(week_dict, dict) else []
                for g in week_games:
                    if hasattr(g, 'id') and g.id == game_id:
                        game = g
                        break
                if game:
                    break
        
        # ⚠️ An in-memory game that is FINAL but never actually PLAYED here is a shell.
        # `_loadScheduleFromDatabase` reconstructs a Game object for every week on a
        # restart, including the ones already in the books, and those carry the score and
        # nothing else — no quarter breakdown, no team totals, no player lines. Preferring
        # them over the database meant that after any restart every past game rendered a
        # box score of zeros, while the row in `games` held the real numbers all along.
        #
        # `totalPlays` is the tell: the engine increments it per play, so a game this
        # process actually simulated has one and a rehydrated shell does not.
        _st = getattr(game, 'status', None)
        _isFinal = (getattr(_st, 'value', None) == 3
                    or getattr(_st, 'name', None) == 'Final'
                    or _st == 'Final')
        if game is not None and _isFinal and not getattr(game, 'totalPlays', 0):
            game = None

        # Not in memory. A finished game still has everything a reader wants sitting in
        # the database, so rebuild it from there rather than 404ing — that path is what
        # makes a game from earlier in the season reachable at all after a restart.
        if game is None:
            from database.connection import get_session as _gs
            from game_box_score import buildFinishedGame, buildBoxScore
            _s = _gs()
            archived = buildFinishedGame(_s, game_id)
            if archived is None:
                raise HTTPException(status_code=404, detail=f"Game {game_id} not found")
            archived['boxScore'] = buildBoxScore(_s, game_id)
            # Team totals. buildBoxScore rebuilds the PLAYER lines from game_player_stats,
            # but first downs and third/fourth-down conversions are team events with no
            # player row to sum, so they come from the persisted blob or not at all.
            try:
                from database.models import Game as _DBGameTS
                _tsRow = _s.query(_DBGameTS.team_stats).filter(_DBGameTS.id == game_id).first()
                _ts = _teamStatsFromRow(_tsRow[0] if _tsRow else None)
                if _ts:
                    archived['gameStats'] = _ts
            except Exception:
                pass
            return archived

        game_dict = GameResponseBuilder.buildGameWithProbabilities(game)
        
        # ⚠️ The per-player line rides the `game_state` WebSocket on the live in-memory
        # roster objects, so a game that has left the stream had no source for it at all —
        # the rows were in `game_player_stats` the whole time, just never read. This is
        # what lets a fan look at what happened in a game from earlier in the season.
        try:
            from database.connection import get_session as _gs
            from game_box_score import buildBoxScore
            game_dict['boxScore'] = buildBoxScore(_gs(), game_id)
        except Exception:
            game_dict['boxScore'] = None

        # Team totals: the live object first (it is current), the persisted blob when the
        # game has been memory-cleaned but its row is still in the schedule.
        if not (game_dict.get('gameStats') or {}).get('home'):
            try:
                from database.connection import get_session as _gsTS
                from database.models import Game as _DBGameTS
                _tsRow = _gsTS().query(_DBGameTS.team_stats).filter(
                    _DBGameTS.id == game_id).first()
                _ts = _teamStatsFromRow(_tsRow[0] if _tsRow else None)
                if _ts:
                    game_dict['gameStats'] = _ts
            except Exception:
                pass

        # Add current game state fields
        game_dict['startTime'] = game.startTime.replace(tzinfo=timezone.utc).timestamp()
        game_dict['status'] = game.status.name
        game_dict['isHalftime'] = game.isHalftime
        game_dict['isOvertime'] = game.isOvertime

        # Per-format display state (innings line score, frames results, chess-clock
        # budgets). This rides the live game_state broadcasts, so a client that wasn't
        # watching — a refresh, or opening a finished game — had no way to get it and the
        # box score came up empty. Prefer the live object; fall back to what was persisted
        # at completion for a game rebuilt from the DB after a restart.
        try:
            _formatExtra = game.format.stateExtra(game)
        except Exception:
            _formatExtra = None
        if not _formatExtra:
            try:
                import json as _json
                from database.connection import get_session as _getSession
                from database.models import Game as _DBGame
                _row = _getSession().query(_DBGame.format_state).filter(
                    _DBGame.id == game_id).first()
                if _row and _row[0]:
                    _formatExtra = _json.loads(_row[0])
            except Exception:
                _formatExtra = None
        if _formatExtra:
            game_dict.update(_formatExtra)

        # Add possession info
        if hasattr(game, 'offensiveTeam'):
            game_dict['homeTeamPoss'] = (game.offensiveTeam == game.homeTeam)
        
        # Add play history (filter out Play objects, only include serializable dicts)
        # gameFeed stores items as {'play': playData} or {'event': eventData}
        gameFeed = getattr(game, 'gameFeed', [])
        serializable_plays = []
        for item in gameFeed:
            if isinstance(item, dict):
                if 'play' in item:
                    play_data = item['play']
                    # If it's a Play object, serialize it
                    if hasattr(play_data, '__dict__') and hasattr(play_data, 'playText'):
                        from floosball_game import Play
                        if isinstance(play_data, Play):
                            # Serialize Play object to dict
                            play_data = {
                                'playNumber': getattr(play_data, 'playNumber', 0),
                                'quarter': getattr(play_data, 'quarter', 0),
                                'inning': getattr(play_data, 'inning', None),
                                'inningHalf': getattr(play_data, 'inningHalf', None),
                                'inningTry': getattr(play_data, 'inningTry', None),
                                'frame': getattr(play_data, 'frame', None),
                                'frameClock': getattr(play_data, 'frameClock', None),
                                'timeRemaining': getattr(play_data, 'timeRemaining', '0:00'),
                                'down': getattr(play_data, 'down', 0),
                                'distance': getattr(play_data, 'yardsTo1st', 0),
                                'yardLine': getattr(play_data, 'yardLine', ''),
                                'playType': play_data.playType.name if hasattr(play_data, 'playType') and hasattr(play_data.playType, 'name') else 'Unknown',
                                'yardsGained': getattr(play_data, 'yardage', 0),
                                'description': getattr(play_data, 'playText', ''),
                            # ⚠️ THE THIRD BUILDER. The engine has two payloads carrying
                            # this (the live game_state lastPlay and its own feed list) and
                            # THIS is the one the REST API serves — so a play fetched over
                            # HTTP arrived with no names to emphasise while a play pushed
                            # over the websocket arrived with them. Reported as two plays
                            # naming the SAME two players, one bolding and one not: the
                            # difference was never the sentence, it was the transport.
                            'involvedPlayers': (game._involvedPlayerNames(play_data)
                                                if hasattr(game, '_involvedPlayerNames') else []),
                                'playResult': play_data.playResult.value if hasattr(play_data, 'playResult') and play_data.playResult else None,
                                'conversionPoints': getattr(play_data, 'conversionPoints', None),
                                'isProvisionalScore': getattr(play_data, 'isProvisionalScore', False),
                                'isTouchdown': getattr(play_data, 'isTd', False),
                                # Who the points went to — the DEFENSE on a pick-six or
                                # scoop-and-score (the engine's two builders carry it too).
                                'scoringTeam': getattr(getattr(play_data, 'scoringTeam', None), 'abbr', None),
                                'isTurnover': (getattr(play_data, 'isFumbleLost', False) or getattr(play_data, 'isInterception', False)),
                                'isSack': getattr(play_data, 'isSack', False),
                                'scoreChange': getattr(play_data, 'scoreChange', False),
                                'homeTeamScore': getattr(play_data, 'homeTeamScore', None),
                                'awayTeamScore': getattr(play_data, 'awayTeamScore', None),
                                'offensiveTeam': play_data.offense.abbr if hasattr(play_data, 'offense') else '',
                                'defensiveTeam': play_data.defense.abbr if hasattr(play_data, 'defense') else '',
                                'homeWinProbability': getattr(play_data, 'homeWinProbability', None),
                                'awayWinProbability': getattr(play_data, 'awayWinProbability', None),
                                'homeWpa': getattr(play_data, 'homeWpa', None),
                                'awayWpa': getattr(play_data, 'awayWpa', None),
                                'isBigPlay': getattr(play_data, 'isBigPlay', False),
                                'isClutchPlay': getattr(play_data, 'isClutchPlay', False),
                                'isChokePlay': getattr(play_data, 'isChokePlay', False),
                                'isMomentumShift': getattr(play_data, 'isMomentumShift', False),
                                'clockStopped': getattr(play_data, 'clockStopped', False),
                                'clutchPerformers': list(getattr(play_data, 'clutchPerformers', []) or []),
                                'isCraftPlay': getattr(play_data, 'isCraftPlay', False),
                                'craftPerformers': list(getattr(play_data, 'craftPerformers', []) or []),
                                'craftPlayerName': getattr(play_data, 'craftPlayerName', None),
                                'craftSkill': getattr(play_data, 'craftSkill', None),
                                'chokePerformers': list(getattr(play_data, 'chokePerformers', []) or []),
                                'insights': getattr(play_data, 'insights', None),
                                'personalityEvent': getattr(play_data, 'personalityEvent', None),
                                'glitchText': getattr(play_data, 'glitchText', None),
                                'glitchPlayerId': getattr(play_data, 'glitchPlayerId', None),
                                'glitchPlayerName': getattr(play_data, 'glitchPlayerName', None),
                                'glitchLayer': getattr(play_data, 'glitchLayer', None),
                                'glitchYardDelta': getattr(play_data, 'glitchYardDelta', None),
                                'awakenedFire': getattr(play_data, 'awakenedFire', None),
                                'awakenedStatus': getattr(play_data, 'awakenedStatus', None),
                            }
                    serializable_plays.append(play_data)
                elif 'event' in item:
                    serializable_plays.append(item['event'])
        
        # gameFeed is newest-first (insert(0, ...)), so serializable_plays is already newest-first
        game_dict['plays'] = serializable_plays

        # ⚠️ A FINISHED GAME HELD IN MEMORY CAN HAVE AN EMPTY FEED, and then the postgame
        # lines reach nobody. The play feed is never persisted, so after a restart the
        # in-memory object for a played game is a shell: status Final, no plays. It is
        # still "in memory", so the archive rebuild below — which is where the stored
        # postgame quotes are served from — is never reached. Measured on production: game
        # 607 came back Final with six quotes in its row and `plays: []`.
        #
        # Topped up here rather than by widening the not-in-memory test, because that test
        # decides the whole payload and a finished game served live still carries live-only
        # fields worth keeping. Only fills when the feed produced nothing, so a genuinely
        # live game — whose feed already holds these cutaways — cannot double them up.
        if not serializable_plays and getattr(game, 'status', None) is not None \
                and game.status.name == 'Final':
            try:
                from database.connection import get_session as _pgSession
                from game_box_score import postgamePlaysFor
                _pgs = _pgSession()
                try:
                    game_dict['plays'] = postgamePlaysFor(_pgs, game_id)
                finally:
                    _pgs.close()
            except Exception:
                pass

        # Add live game stats snapshot (skip for Scheduled — player gameStatsDict
        # still holds data from their previous game until playGame() resets it)
        if hasattr(game, '_buildGameStatsSnapshot') and game.status.name != 'Scheduled':
            game_dict['gameStats'] = game._buildGameStatsSnapshot()
        else:
            game_dict['gameStats'] = None

        # Clear plays/feed for scheduled games (same reason — no data yet)
        if game.status.name == 'Scheduled':
            game_dict['plays'] = []
            game_dict['matchupPreview'] = _buildMatchupPreview(game)

        # Attach the reaction aggregate for this game so the modal renders
        # the existing reactions when it first opens. Live updates flow over
        # the play_reaction_update WS event after that.
        game_dict['reactions'] = _loadGameReactions(game_id)

        return game_dict

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        logger.error(f"Error getting game {game_id}: {e}\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))


# ─── Play reactions ────────────────────────────────────────────────────────
#
# Users react to plays (and the sideline-quote personality events attached
# to plays) within games in the current week. One reaction per user per
# target — clicking the same icon removes; clicking a different icon swaps.
# Aggregated counts are public, with usernames attributed.

def _loadGameReactions(gameId: int) -> Dict[str, Any]:
    """Return all reactions on a game, shaped as:
        { "<playNumber>": { "<targetType>": { "<reactionType>": {count, users}, ... }, ... }, ... }
    Only types with count > 0 are included. Used by GET /api/games/{id}.
    """
    from database.connection import get_session
    from database.models import PlayReaction, User as _UserModel

    out: Dict[str, Any] = {}
    session = get_session()
    try:
        rows = (
            session.query(PlayReaction, _UserModel.username)
            .join(_UserModel, _UserModel.id == PlayReaction.user_id)
            .filter(PlayReaction.game_id == gameId)
            .all()
        )
        for r, username in rows:
            playKey = str(r.play_number)
            playBucket = out.setdefault(playKey, {})
            targetBucket = playBucket.setdefault(r.target_type, {})
            typeBucket = targetBucket.setdefault(r.reaction_type, {"count": 0, "users": []})
            typeBucket["count"] += 1
            typeBucket["users"].append({"id": r.user_id, "username": username})
    finally:
        session.close()
    return out


def _buildReactionAggregate(session, gameId: int, playNumber: int, targetType: str) -> Dict[str, Any]:
    """Build the {reactionType: {count, users}} aggregate for a single
    (play, targetType) pair. Used both by the API response and the WS
    broadcast payload."""
    from database.models import PlayReaction, User as _UserModel
    rows = (
        session.query(PlayReaction, _UserModel.username)
        .join(_UserModel, _UserModel.id == PlayReaction.user_id)
        .filter(PlayReaction.game_id == gameId,
                PlayReaction.play_number == playNumber,
                PlayReaction.target_type == targetType)
        .all()
    )
    agg: Dict[str, Any] = {}
    for r, username in rows:
        bucket = agg.setdefault(r.reaction_type, {"count": 0, "users": []})
        bucket["count"] += 1
        bucket["users"].append({"id": r.user_id, "username": username})
    return agg


def _broadcastReactionUpdate(gameId: int, playNumber: int, targetType: str,
                             aggregate: Dict[str, Any]) -> None:
    """Fire a play_reaction_update event on the season channel so any open
    game modal updates without a refetch."""
    try:
        from api.game_broadcaster import broadcaster as _broadcaster
        if not _broadcaster.is_enabled():
            return
        event = GameEvent.playReactionUpdate(
            gameId=gameId,
            playNumber=playNumber,
            targetType=targetType,
            reactions=aggregate,
        )
        _broadcaster.broadcast_sync(gameId, event)
    except Exception as e:
        logger.warning(f"reaction broadcast failed: {e}")


def _validateLiveGameForReaction(gameId: int):
    """Reactions are allowed on games from the current week — both still-live
    games and ones that just completed (users may still be viewing the modal
    after the game ends). Once the week rolls over, completedWeekGames stays
    populated until the next week's games kick off; we still honor reactions
    on those. Older weeks return 409.
    """
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason if sm else None
    if currentSeason is None:
        raise HTTPException(status_code=404, detail="No active season")
    currentWeek = currentSeason.currentWeek
    activeGames = getattr(currentSeason, 'activeGames', None) or []
    completedThisWeek = getattr(currentSeason, 'completedWeekGames', None) or []
    game = next(
        (g for g in list(activeGames) + list(completedThisWeek) if g.id == gameId),
        None,
    )
    if game is None:
        raise HTTPException(status_code=409, detail="Reactions only on current-week games")
    gameWeek = getattr(game, 'week', None) or getattr(game, 'weekNumber', None)
    # Games from prior weeks fall through here (completedWeekGames is single-
    # week; older games never re-enter the list). Defensive check anyway.
    if gameWeek is not None and gameWeek != currentWeek and gameWeek != currentWeek - 1:
        raise HTTPException(status_code=409, detail="Reactions only on current-week games")
    return game


class _ReactionRequest(BaseModel):
    playNumber: int
    targetType: str = 'play'
    reactionType: str


@app.post("/api/games/{game_id}/reactions")
def post_play_reaction(game_id: int, req: _ReactionRequest, user: _User = Depends(_getCurrentUser)):
    """Upsert a reaction. If the user already reacted to this target with
    the SAME type, the reaction is removed (toggle off). If they reacted
    with a DIFFERENT type, the type is swapped. Otherwise inserted fresh."""
    from constants import REACTION_TYPES, REACTION_TARGET_TYPES
    from database.connection import get_session
    from database.models import PlayReaction

    if req.reactionType not in REACTION_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid reactionType: {req.reactionType}")
    if req.targetType not in REACTION_TARGET_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid targetType: {req.targetType}")
    if req.playNumber < 1:
        raise HTTPException(status_code=400, detail="playNumber must be >= 1")
    # Cutaways use fractional playNumbers (X.5/X.9) to sort between real
    # plays; the DB column is Integer and would truncate, causing the
    # reaction to land on the wrong adjacent play. Reject fractional values.
    if req.playNumber != int(req.playNumber):
        raise HTTPException(status_code=400, detail="playNumber must be an integer (cutaways aren't reactable)")

    _validateLiveGameForReaction(game_id)

    session = get_session()
    try:
        existing = session.query(PlayReaction).filter(
            PlayReaction.game_id == game_id,
            PlayReaction.play_number == req.playNumber,
            PlayReaction.target_type == req.targetType,
            PlayReaction.user_id == user.id,
        ).first()
        if existing and existing.reaction_type == req.reactionType:
            session.delete(existing)
            action = 'removed'
        elif existing:
            existing.reaction_type = req.reactionType
            action = 'swapped'
        else:
            session.add(PlayReaction(
                game_id=game_id,
                play_number=req.playNumber,
                target_type=req.targetType,
                user_id=user.id,
                reaction_type=req.reactionType,
            ))
            action = 'added'
        session.commit()
        aggregate = _buildReactionAggregate(session, game_id, req.playNumber, req.targetType)
        # Spectator: a newly-added reaction adds a little cheer-bar fill
        # (presence-gated + diminishing/capped per game). Only on 'added' so
        # toggling a reaction on/off can't farm fill.
        if action == 'added':
            try:
                from managers import spectatorManager
                _sm = floosball_app.seasonManager if floosball_app else None
                _season = _sm.currentSeason.seasonNumber if _sm and _sm.currentSeason else 0
                _week = _sm.currentSeason.currentWeek if _sm and _sm.currentSeason else 0
                spectatorManager.addReactionFill(session, user.id, game_id, _season, _week)
            except Exception as _e:
                logger.debug(f"spectator reaction fill skipped: {_e}")
    finally:
        session.close()

    _broadcastReactionUpdate(game_id, req.playNumber, req.targetType, aggregate)
    return build_success_response({"action": action, "reactions": aggregate})


# ── Game rally ─────────────────────────────────────────────────────────
class _RallyRequest(BaseModel):
    teamId: int
    tier: str   # 'small' | 'medium' | 'large'


def _findLiveGame(gameId: int):
    """Return the in-memory game object iff it's currently in progress
    (status == Active). Rallies only fire on live games — Scheduled and
    Final games are rejected."""
    if floosball_app is None:
        return None
    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason if sm else None
    if currentSeason is None:
        return None
    activeGames = getattr(currentSeason, 'activeGames', None) or []
    return next((g for g in activeGames if g.id == gameId
                 and getattr(g.status, 'name', '') == 'Active'), None)


@app.post("/api/games/{game_id}/rally")
def post_game_rally(game_id: int, req: _RallyRequest, user: _User = Depends(_getCurrentUser)):
    """Cast a live in-game rally. Charges floobits, applies a confidence
    (and determination if trailing) bump to the team's roster, and
    broadcasts the rally to all viewers."""
    from database.connection import get_session
    from managers import rallyManager
    from database.models import User as _DBUser

    game = _findLiveGame(game_id)
    if game is None:
        raise HTTPException(status_code=409, detail="Rallies only on live games")

    session = get_session()
    try:
        try:
            result = rallyManager.castRally(
                session=session,
                userId=user.id,
                game=game,
                teamId=req.teamId,
                tier=req.tier,
            )
        except rallyManager.RallyError as e:
            session.rollback()
            raise HTTPException(status_code=400, detail=str(e))

        # Username for the broadcast payload (small flash on screen)
        dbUser = session.query(_DBUser).get(user.id)
        username = dbUser.username if dbUser else 'fan'
        session.commit()
        # Spectator: a rally also fills the cheer bar (presence-gated — no-op
        # unless the user is actively watching/heartbeating this game).
        try:
            from managers import spectatorManager
            _sm = floosball_app.seasonManager if floosball_app else None
            _season = _sm.currentSeason.seasonNumber if _sm and _sm.currentSeason else 0
            _week = _sm.currentSeason.currentWeek if _sm and _sm.currentSeason else 0
            spectatorManager.addRallyFill(session, user.id, _season, _week)
        except Exception as _e:
            logger.debug(f"spectator rally fill skipped: {_e}")
        # Secret — Diehard: rallied your own favorite team while they trail by 20+
        try:
            favId = getattr(dbUser, "favorite_team_id", None)
            if favId and req.teamId == favId and hasattr(game, "homeTeam"):
                isHome = game.homeTeam.id == req.teamId
                teamScore = game.homeScore if isHome else game.awayScore
                oppScore = game.awayScore if isHome else game.homeScore
                if (oppScore - teamScore) >= 20:
                    from managers import achievementManager as _am
                    _am.unlockSecret(session, user.id, "diehard")
                    session.commit()
        except Exception as _e:
            logger.warning(f"Diehard hook failed: {_e}")
    finally:
        session.close()

    # Broadcast to all viewers so meters tick live.
    try:
        from api.game_broadcaster import broadcaster as _broadcaster
        if _broadcaster.is_enabled():
            event = GameEvent.gameRally(
                gameId=game_id,
                teamId=req.teamId,
                userId=user.id,
                username=username,
                tier=req.tier,
                costPaid=result['costPaid'],
                confidenceDelta=result['confidenceDelta'],
                determinationDelta=result['determinationDelta'],
                teamTotals=result['teamTotals'],
                feedMessage=result.get('feedMessage'),
            )
            _broadcaster.broadcast_sync(game_id, event)
    except Exception as e:
        logger.warning(f"rally broadcast failed: {e}")

    return build_success_response(result)


@app.get("/api/games/{game_id}/rally")
def get_game_rally_state(game_id: int, user: Optional[_User] = Depends(_getOptionalUser)):
    """Snapshot of rally activity for a game — per-team totals, plus the
    current user's cooldown / next-cost if authenticated."""
    from database.connection import get_session
    from managers import rallyManager

    session = get_session()
    try:
        state = rallyManager.getRallyStateForGame(
            session=session,
            gameId=game_id,
            userId=(user.id if user else None),
        )
    finally:
        session.close()
    return build_success_response(state)


@app.get("/api/gameStats", response_model=Dict[str, Any])
async def get_game_stats(id: int, response: Response):
    """
    Get detailed statistics for a specific game

    Args:
        id: Game ID

    Returns:
        Full game statistics including player stats, team stats, and play-by-play
    """
    response.headers["Cache-Control"] = "public, max-age=3"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    try:
        season_mgr = floosball_app.seasonManager
        current_season = season_mgr.currentSeason
        
        if current_season is None:
            raise HTTPException(status_code=404, detail="No active season")
        
        # Find the game
        game = None
        for g in current_season.activeGames:
            if g.id == id:
                game = g
                break
        
        if game is None:
            raise HTTPException(status_code=404, detail=f"Game {id} not found")
        
        # Return game data based on status
        if game.status.name == 'Active':
            return game.getGameData()
        else:
            return game.gameDict.get('gameStats', {})
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting game stats for game {id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/league-news/recent", response_model=List[Dict[str, Any]])
async def get_league_news_recent(
    response: Response,
    limit: int = Query(default=30, ge=1, le=200),
    season: Optional[int] = Query(default=None),
    week: Optional[int] = Query(default=None),
    category: Optional[str] = Query(default=None),
):
    """Recent persisted league-news items (Cores voice lines, anomaly state
    transitions). Default scope is the *current* season+week so the
    highlight feed naturally rolls over with the schedule. Pass ?week=0
    to ignore the week filter and pull a longer history. Pass ?category=cores
    to restrict to Cores dialogue (the Cores control room does this).
    """
    response.headers["Cache-Control"] = "public, max-age=15"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    try:
        from database.connection import get_session
        from database.models import LeagueNewsItem
        session = get_session()
        try:
            q = session.query(LeagueNewsItem)
            if _tradesHidden():
                q = q.filter(LeagueNewsItem.category != 'trade')
            seasonMgr = floosball_app.seasonManager
            cs = seasonMgr.currentSeason
            if season is not None:
                q = q.filter(LeagueNewsItem.season == season)
            elif cs is not None and hasattr(cs, 'seasonNumber'):
                q = q.filter(LeagueNewsItem.season == cs.seasonNumber)
            # Week filter: explicit param wins; otherwise default to the
            # current sim week. Pass week=0 to opt out entirely.
            if week is not None:
                if week > 0:
                    q = q.filter(LeagueNewsItem.week == week)
            elif cs is not None and hasattr(cs, 'currentWeek'):
                q = q.filter(LeagueNewsItem.week == cs.currentWeek)
            if category is not None:
                q = q.filter(LeagueNewsItem.category == category)
            rows = q.order_by(LeagueNewsItem.created_at.desc()).limit(limit).all()
            return [{
                'id': r.id,
                'season': r.season,
                'week': r.week,
                'category': r.category,
                'eventType': r.event_type,
                'text': r.text,
                'core': r.core,
                'coreDisplayName': r.core_display_name,
                'playerId': r.player_id,
                'playerName': r.player_name,
                'anomalyState': r.anomaly_state,
                'exchangeId': r.exchange_id,
                'turnIndex': r.turn_index,
                'turnCount': r.turn_count,
                'createdAt': r.created_at.isoformat() + 'Z' if r.created_at else None,
            } for r in rows]
        finally:
            session.close()
    except Exception as e:
        logger.exception(f"Failed to fetch league news: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch league news")


@app.get("/api/front-page/news")
async def get_front_page_news(response: Response, limit: int = Query(default=8, ge=1, le=20)):
    """League news for the front page: one lead item plus the rows behind it.

    Generated from stored fields rather than read from a log — see `front_page.py` for
    why. Every headline is a single templated clause and the lead's supporting content is
    four numbers, never prose.
    """
    response.headers["Cache-Control"] = "public, max-age=20"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    from database.connection import get_session
    from front_page import buildLeagueNews
    session = get_session()
    try:
        return build_success_response(buildLeagueNews(floosball_app, session, limit))
    except Exception as e:
        logger.exception(f"Failed to build front-page news: {e}")
        raise HTTPException(status_code=500, detail="Failed to build front-page news")
    finally:
        session.close()


@app.get("/api/highlights", response_model=List[Dict[str, Any]])
async def get_highlights(response: Response, limit: int = Query(default=20, ge=1, le=100)):
    """
    Get recent highlight plays from active games

    Args:
        limit: Maximum number of highlights to return

    Returns:
        List of highlight plays (touchdowns, turnovers, big plays)
    """
    response.headers["Cache-Control"] = "public, max-age=10"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    
    try:
        season_mgr = floosball_app.seasonManager
        current_season = season_mgr.currentSeason
        
        if current_season is None or not hasattr(current_season, 'activeGames'):
            return []
        
        highlight_list = []
        
        for game in current_season.activeGames:
            if not hasattr(game, 'eventList') or game.status.name != 'Active':
                continue
            
            # Get recent plays from game
            for event in reversed(game.eventList[-50:]):  # Last 50 events
                if event.get('type') == 'play':
                    play = event
                    
                    # Filter for highlights
                    is_highlight = (
                        play.get('isTouchdown') or
                        play.get('isInterception') or
                        play.get('isFumble') or
                        play.get('isSack') or
                        (play.get('yardage', 0) > 20)
                    )
                    
                    if is_highlight:
                        highlight_dict = {
                            'gameId': game.id,
                            'homeTeam': game.homeTeam.name,
                            'awayTeam': game.awayTeam.name,
                            'homeScore': game.homeScore,
                            'awayScore': game.awayScore,
                            'quarter': game.currentQuarter,
                            'playText': play.get('playText', ''),
                            'isTouchdown': play.get('isTouchdown', False),
                            'isInterception': play.get('isInterception', False),
                            'isFumble': play.get('isFumble', False),
                            'isSack': play.get('isSack', False),
                            'yardage': play.get('yardage', 0)
                        }
                        highlight_list.append(highlight_dict)
                        
                        if len(highlight_list) >= limit:
                            break
                
                if len(highlight_list) >= limit:
                    break
        
        return highlight_list[:limit]
    
    except Exception as e:
        logger.error(f"Error getting highlights: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/season", response_model=Dict[str, Any])
async def get_season_info(response: Response):
    """
    Get current season information

    Returns:
        Season number, current week, schedule, standings
    """
    response.headers["Cache-Control"] = "public, max-age=10"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    
    try:
        season_mgr = floosball_app.seasonManager
        current_season = season_mgr.currentSeason
        
        if current_season is None:
            return build_success_response({
                'season_number': 0,
                'current_week': 0,
                'status': 'not_started',
                'active_games': [],
                'completed_games': []
            })
        
        # Get active and completed game IDs
        activeGameIds = []
        completedGameIds = []
        
        if hasattr(current_season, 'activeGames') and current_season.activeGames is not None:
            for game in current_season.activeGames:
                if hasattr(game, 'status'):
                    if game.status.name == 'Active':
                        activeGameIds.append(game.id)
                    elif game.status.name == 'Final':
                        completedGameIds.append(game.id)
                    else:
                        # Scheduled games count as active for display purposes
                        activeGameIds.append(game.id)
        
        # Include next game start time when no games are actively running
        nextGameStartTime = None
        hasActiveGames = any(
            getattr(g, 'status', None) == FloosGame.GameStatus.Active
            for g in (current_season.activeGames or [])
        )
        if not hasActiveGames and not current_season.isComplete:
            # Prefer cached value: correctly set to current week's start (before games)
            # or next week's start (after games complete)
            nextStart = season_mgr._cachedNextGameStart
            if not nextStart:
                nextStart = season_mgr.getNextGameStartTime(current_season.currentWeek)
            if nextStart:
                nextGameStartTime = nextStart.isoformat() + 'Z'

        # Compute next season start time during offseason (SCHEDULED modes only)
        nextSeasonStartTime = None
        if current_season.isComplete and season_mgr.timingManager._isScheduledMode:
            from managers.timingManager import TimingManager
            nextSeasonStart = TimingManager._nextSeasonAnchorUtc()
            nextSeasonStartTime = nextSeasonStart.isoformat() + 'Z'

        # Phased offseason — current top-level flow phase + ISO target time
        # for the next phase. Phases: post_bowl, frontoffice,
        # pre_fa, fa_draft, training. Target is set during wait gates so the
        # UI can render "<NextPhase> in Xh Ym" countdowns. Cleared during
        # active phases. (Distinct from _offseasonPhase, which the draft
        # generators use for OffseasonPanel sub-phase rendering.)
        offseasonPhase = getattr(season_mgr, '_offseasonFlowPhase', None)
        offseasonPhaseTargetTime = None
        offseasonPhaseTarget = getattr(season_mgr, '_offseasonFlowTarget', None)
        if offseasonPhaseTarget is not None:
            offseasonPhaseTargetTime = offseasonPhaseTarget.isoformat() + 'Z'

        # Playoff bracket challenge: are the seeds frozen yet? Drives the Bracket
        # nav item (only shown once the playoffs are seeded). DB-backed so it
        # survives a mid-playoffs restart; cheap single-row read on a 10s-cached
        # endpoint. Never let it break the season response.
        bracketAvailable = False
        try:
            from database.connection import get_session as _gsBracket
            from database.repositories.playoff_bracket_repository import PlayoffBracketRepository as _PBRepo
            _bracketSess = _gsBracket()
            try:
                bracketAvailable = _PBRepo(_bracketSess).getFrozenSeeds(current_season.seasonNumber) is not None
            finally:
                _bracketSess.close()
        except Exception:
            bracketAvailable = False

        # Transactions page: hidden until the in-season trade window opens (owner,
        # 2026-09-27). Before then the market cannot fire and the page is a draft order
        # built off a table that has not separated yet. Same predicate the market gates
        # on (`contentionRamp >= TRADE_MIN_CERTAINTY`), so the page and the market open
        # together. ⚠️ Deliberately NOT `tradeWindowState`: the page stays up past the
        # deadline, through the playoffs and the offseason, and does not vanish when the
        # admin kill switch stops the market. ⚠️ The week is floored by the games table,
        # since `currentWeek` reads 0 after a restart on production.
        transactionsAvailable = _transactionsAvailable(current_season)

        return build_success_response({
            'season_number': current_season.seasonNumber,
            'current_week': current_season.currentWeek,
            'current_week_text': current_season.currentWeekText,
            'is_complete': current_season.isComplete,
            'active_games': activeGameIds,
            'completed_games': completedGameIds,
            'champion': TeamResponseBuilder.buildBasicTeamDict(current_season.champion) if current_season.champion else None,
            'mvp': current_season.mvp if hasattr(current_season, 'mvp') and current_season.mvp else None,
            'allPro': current_season.allPro if hasattr(current_season, 'allPro') and current_season.allPro else None,
            'next_game_start_time': nextGameStartTime,
            'next_season_start_time': nextSeasonStartTime,
            'offseason_phase': offseasonPhase,
            'offseason_phase_target_time': offseasonPhaseTargetTime,
            'bracket_available': bracketAvailable,
            'transactions_available': transactionsAvailable,
            # ⚠️ ONE SOURCE. This used to repeat the week arithmetic inline, which made it
            # the FOURTH place deciding whether the regular season is over — and it read
            # `currentWeek`, which is 0 on production while 28 weeks of games are final,
            # because nothing persists it. The frontend gates its whole season-over view
            # on this flag, so a stale 0 left the fantasy page showing a live season with
            # no leaderboard and the shop selling cards nobody could ever field.
            'regular_season_over': not _isRegularSeason(),
        })
    
    except Exception as e:
        logger.error(f"Error getting season info: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/standings", response_model=List[Dict[str, Any]])
async def get_standings(response: Response):
    """
    Get current league standings

    Returns:
        Standings for all leagues sorted by record
    """
    response.headers["Cache-Control"] = "public, max-age=10"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    
    try:
        standings_list = []

        # Head-to-head results (for the tiebreaker) and the form/movement rebuild both
        # read the same games table, so they share one session.
        from seeding import buildH2HGames
        from standings_view import buildFormAndMovement
        from database.connection import get_session
        sm = floosball_app.seasonManager
        season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
        # Games in a regular season — what "no result can take this away" is measured
        # against. Read off the schedule rather than hardcoded, because the season length
        # has already moved once (24 clubs / 14 weeks -> 32 / 28) and a stale constant
        # would quietly clinch everyone early.
        # ⚠️ COUNT ONLY THE REGULAR-SEASON WEEKS. `_simulatePlayoffRounds` APPENDS each
        # playoff round to the same `currentSeason.schedule`, so a plain len() climbed
        # 28 -> 32 across the postseason and handed every club up to four phantom games
        # in hand — see `standings_view.regularSeasonWeeks`.
        try:
            from standings_view import regularSeasonWeeks
            _sched = getattr(sm.currentSeason, 'schedule', None) if sm and sm.currentSeason else None
            totalGames = regularSeasonWeeks(_sched)
        except Exception:
            totalGames = None
        leagues = floosball_app.leagueManager.leagues
        teamsByLeague = {league.name: league.teamList for league in leagues}
        _session = get_session()
        try:
            h2h = buildH2HGames(_session, season)
            form = buildFormAndMovement(_session, season, teamsByLeague)
        finally:
            _session.close()

        for league in leagues:
            # Divisions come back in the owner's config order, not whatever order the
            # record sort happened to leave the teams in — the board renders four fixed
            # blocks per league and they should not reshuffle as results land.
            try:
                divisionOrder = sm._divisionNames(league.name) if sm else None
            except Exception:
                divisionOrder = None
            built = LeagueResponseBuilder.buildStandingsResponse(
                league.teamList, h2h, form, divisionOrder, totalGames=totalGames)
            standings_list.append({
                'name': league.name,
                'divisions': built['divisions'],
                'standings': built['standings'],
            })

        return standings_list
    
    except Exception as e:
        logger.error(f"Error getting standings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/standings/history")
async def getStandingsHistory(season: Optional[int] = None):
    """Week-by-week standings trajectories — one line per team, for a graphical
    standings chart.

    Derived from the games table rather than stored, so it covers any season already
    played. Each point carries the raw record plus `gamesAbove500` (the classic y-axis,
    which spreads the lines around zero rather than bunching them in a monotonic climb)
    and `divisionGamesBack` measured against that club's division leader AS OF THAT WEEK.
    """
    try:
        from standings_history import buildStandingsHistory
        from standings_view import seedLeague
        # ⚠️ get_session is imported per-function throughout this module, not at the top.
        from database.connection import get_session

        sm = floosball_app.seasonManager
        if season is None:
            season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0

        leagues = floosball_app.leagueManager.leagues
        teamsByLeague = {lg.name: list(lg.teamList) for lg in leagues}

        # Division membership in the owner's config order, matching the board.
        divisionsByLeague = {}
        for lg in leagues:
            built = seedLeague(list(lg.teamList), [])
            divs = built['divisions']
            try:
                order = sm._divisionNames(lg.name) if sm else None
            except Exception:
                order = None
            if order:
                names = ([n for n in order if n in divs]
                         + [n for n in divs if n not in order])
            else:
                names = list(divs)
            divisionsByLeague[lg.name] = {n: divs[n] for n in names}

        _session = get_session()
        try:
            payload = buildStandingsHistory(_session, season, teamsByLeague, divisionsByLeague)
        finally:
            _session.close()
        return payload

    except Exception as e:
        logger.error(f"Error getting standings history: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/cards/effects")
async def get_card_effects(response: Response):
    """Public listing of all card effects with display name, tooltip, and tier."""
    response.headers["Cache-Control"] = "public, max-age=3600"
    from managers.cardEffects import EFFECT_DISPLAY_NAMES, EFFECT_TOOLTIPS, EFFECT_EDITION_TIER
    effects = []
    for key, displayName in EFFECT_DISPLAY_NAMES.items():
        effects.append({
            "effectName": key,
            "displayName": displayName,
            "tooltip": EFFECT_TOOLTIPS.get(key, ""),
            "tier": EFFECT_EDITION_TIER.get(key, "metallic"),
        })
    return effects


# ─── History (past seasons + record book) ──────────────────────────────────


@app.get("/api/history/seasons")
async def get_history_seasons(response: Response):
    """List completed past seasons with champion + MVP for the History page."""
    response.headers["Cache-Control"] = "public, max-age=300"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    from database.connection import get_session
    from database.models import (
        Season as DBSeason, Team as DBTeam, Player as DBPlayer,
        PlayerSeasonStats as DBPlayerSeasonStats,
    )
    session = get_session()
    try:
        sm = floosball_app.seasonManager
        currentSeasonNum = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
        rows = (
            session.query(DBSeason)
            .filter(DBSeason.champion_team_id.isnot(None))
            .filter(DBSeason.season_number < currentSeasonNum)
            .order_by(DBSeason.season_number.desc())
            .all()
        )
        seasons = []
        for s in rows:
            team = session.get(DBTeam, s.champion_team_id) if s.champion_team_id else None
            mvp = session.get(DBPlayer, s.mvp_player_id) if s.mvp_player_id else None
            # MVP team for that season — pulled from player_season_stats so it
            # reflects who they played for at the time, not who they're on now.
            mvpTeamId: Optional[int] = None
            mvpTeamAbbr: Optional[str] = None
            if s.mvp_player_id:
                pss = session.query(DBPlayerSeasonStats).filter_by(
                    player_id=s.mvp_player_id, season=s.season_number,
                ).first()
                if pss and pss.team_id:
                    mvpTeamId = pss.team_id
                    mvpTeam = session.get(DBTeam, pss.team_id)
                    if mvpTeam:
                        mvpTeamAbbr = mvpTeam.abbr
            # Player.position is stored as the FloosPlayer.Position enum value
            # (1=QB, 2=RB, 3=WR, 4=TE, 5=K). Surface the readable name.
            _POS_NAMES = {1: 'QB', 2: 'RB', 3: 'WR', 4: 'TE', 5: 'K'}
            mvpPositionName = _POS_NAMES.get(getattr(mvp, 'position', None)) if mvp else None
            seasons.append({
                "seasonNumber": s.season_number,
                "championTeamId": s.champion_team_id,
                "championTeamName": getattr(team, 'name', None),
                "championTeamAbbr": getattr(team, 'abbr', None),
                "championTeamColor": getattr(team, 'color', None),
                "mvpPlayerId": s.mvp_player_id,
                "mvpPlayerName": getattr(mvp, 'name', None),
                "mvpPosition": mvpPositionName,
                "mvpTeamId": mvpTeamId,
                "mvpTeamAbbr": mvpTeamAbbr,
            })
        return build_success_response({"seasons": seasons})
    finally:
        session.close()


@app.get("/api/history/standings")
async def get_history_standings(season: int, response: Response):
    """Final regular-season standings for a past season."""
    response.headers["Cache-Control"] = "public, max-age=300"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    from database.connection import get_session
    from database.models import Game as DBGame, Team as DBTeam, TeamSeasonStats as DBTeamSeasonStats
    from sqlalchemy import func
    session = get_session()
    try:
        games = session.query(DBGame).filter(
            DBGame.season == season,
            DBGame.is_playoff == False,
            DBGame.status == 'final',
        ).all()
        # Aggregate per team
        records: Dict[int, Dict[str, int]] = {}
        for g in games:
            for tid in (g.home_team_id, g.away_team_id):
                records.setdefault(tid, {
                    "wins": 0, "losses": 0, "ties": 0,
                    "pointsFor": 0, "pointsAgainst": 0,
                })
            home = records[g.home_team_id]
            away = records[g.away_team_id]
            home["pointsFor"] += g.home_score
            home["pointsAgainst"] += g.away_score
            away["pointsFor"] += g.away_score
            away["pointsAgainst"] += g.home_score
            if g.home_score > g.away_score:
                home["wins"] += 1
                away["losses"] += 1
            elif g.away_score > g.home_score:
                away["wins"] += 1
                home["losses"] += 1
            else:
                home["ties"] += 1
                away["ties"] += 1
        # End-of-season ELO from team_season_stats (keyed by team + season)
        eloRows = session.query(
            DBTeamSeasonStats.team_id, DBTeamSeasonStats.elo,
        ).filter(DBTeamSeasonStats.season == season).all()
        eloByTeam: Dict[int, Optional[int]] = {r.team_id: r.elo for r in eloRows}
        teams = []
        for tid, rec in records.items():
            team = session.get(DBTeam, tid)
            if not team:
                continue
            gp = rec["wins"] + rec["losses"] + rec["ties"]
            winPct = (rec["wins"] + 0.5 * rec["ties"]) / gp if gp else 0
            teams.append({
                "teamId": tid,
                "teamName": team.name,
                "teamCity": team.city,
                "teamAbbr": team.abbr,
                "teamColor": team.color,
                "wins": rec["wins"],
                "losses": rec["losses"],
                "ties": rec["ties"],
                "pointsFor": rec["pointsFor"],
                "pointsAgainst": rec["pointsAgainst"],
                "winPct": round(winPct, 3),
                "elo": eloByTeam.get(tid),
            })
        # ── Postseason finish, per club ──────────────────────────────────────
        # A final table that stops at the record does not say what the season was FOR.
        # Derived from the playoff games of that season (the same rounds
        # `playoff_history` reads), so it answers for every season in the database.
        #
        # ⚠️ The league's OWN round names, not generic bracket vocabulary. Round 3 is the
        # League Championship here, so calling it a semifinal would invent a competition
        # the app never mentions anywhere else.
        try:
            from playoff_history import _roundNumber, FINAL_ROUND
            deepest: Dict[int, tuple] = {}
            pRows = session.query(DBGame).filter(
                DBGame.season == season, DBGame.is_playoff == True,  # noqa: E712
                func.lower(DBGame.status) == 'final',
            ).all()
            for g in pRows:
                rnd = _roundNumber(g.playoff_round)
                if rnd is None:
                    continue
                winner = getattr(g, 'winner_team_id', None)
                for tid in (g.home_team_id, g.away_team_id):
                    won = (winner == tid) if winner is not None else (
                        (g.home_score > g.away_score) if tid == g.home_team_id
                        else (g.away_score > g.home_score))
                    if tid not in deepest or rnd > deepest[tid][0]:
                        deepest[tid] = (rnd, won)

            ROUND_RESULT = {1: "ROUND 1", 2: "ROUND 2", 3: "LEAGUE FINAL"}
            for t in teams:
                d = deepest.get(t["teamId"])
                if not d:
                    t["result"] = None
                    continue
                rnd, won = d
                if rnd == FINAL_ROUND:
                    t["result"] = "CHAMPION" if won else "RUNNER-UP"
                else:
                    t["result"] = ROUND_RESULT.get(rnd, f"ROUND {rnd}")
        except Exception as e:
            logger.debug(f"Season result column unavailable for {season}: {e}")

        teams.sort(key=lambda t: (-t["winPct"], -(t["pointsFor"] - t["pointsAgainst"]), -t["pointsFor"]))
        return build_success_response({"season": season, "teams": teams})
    finally:
        session.close()


# ── Season Recap ────────────────────────────────────────────────────────────
# Curated stat-leader categories for the recap (label → PlayerSeasonStats col).
_RECAP_LEADER_CATEGORIES = [
    ("fantasy_points",  "Fantasy Points"),
    ("passing_yards",   "Passing Yards"),
    ("passing_tds",     "Passing TDs"),
    ("rushing_yards",   "Rushing Yards"),
    ("rushing_tds",     "Rushing TDs"),
    ("receiving_yards", "Receiving Yards"),
    ("receiving_tds",   "Receiving TDs"),
    ("receptions",      "Receptions"),
    ("sacks",           "Sacks"),
    ("interceptions",   "Interceptions"),
]


# Player.position is stored as an int enum (1=QB … 5=K).
_RECAP_POS_NAMES = {1: 'QB', 2: 'RB', 3: 'WR', 4: 'TE', 5: 'K'}


def _recapPlayerStub(session, playerId, teamId=None):
    """Resolve a player + their season team into a compact recap stub
    (position name, team, numeric rating + star count)."""
    from database.models import Player as DBPlayer, Team as DBTeam
    from api_response_builders import PlayerResponseBuilder
    if not playerId:
        return None
    p = session.get(DBPlayer, playerId)
    if not p:
        return {"id": playerId, "name": f"Player#{playerId}"}
    team = session.get(DBTeam, teamId) if teamId else (session.get(DBTeam, p.team_id) if getattr(p, 'team_id', None) else None)
    pos = getattr(p, 'position', None)
    if isinstance(pos, str):
        posName = pos
    elif pos is not None and hasattr(pos, 'name'):
        posName = pos.name
    else:
        posName = _RECAP_POS_NAMES.get(pos)
    rating = getattr(p, 'player_rating', None)
    return {
        "id": p.id, "name": p.name,
        "position": posName,
        "teamId": team.id if team else None,
        "teamAbbr": team.abbr if team else None,
        "teamColor": team.color if team else None,
        "rating": rating,
        "stars": PlayerResponseBuilder.calculateStarRating(rating) if rating is not None else None,
    }


def _recapFavoriteTeam(session, userId, cache):
    """A user's favorite team stub (cached per request)."""
    if userId in cache:
        return cache[userId]
    from database.models import User as DBUser, Team as DBTeam
    ft = None
    u = session.get(DBUser, userId)
    if u and getattr(u, 'favorite_team_id', None):
        t = session.get(DBTeam, u.favorite_team_id)
        if t:
            ft = {"teamId": t.id, "teamAbbr": t.abbr, "teamColor": t.color}
    cache[userId] = ft
    return ft


def _recapAwards(session, sm, target, currentSeason):
    """Champion / MVP / combined All-Pro team (offense + defense) for a season,
    rebuilt from the durable Season row."""
    import json
    from database.models import Season as DBSeason, Team as DBTeam
    row = session.get(DBSeason, target)
    champion = mvp = None
    allPro = []
    hofInductees = []
    # Offense slots first (QB/RB/WR/TE/K), then defense (S/LB/CB/DE).
    _ORDER = {'QB': 0, 'RB': 1, 'WR': 2, 'TE': 3, 'K': 4, 'S': 5, 'LB': 6, 'CB': 7, 'DE': 8}
    if row:
        if row.champion_team_id:
            t = session.get(DBTeam, row.champion_team_id)
            if t:
                champion = {"id": t.id, "name": t.name, "abbr": t.abbr, "color": t.color, "city": t.city}
        if row.mvp_player_id:
            mvp = _recapPlayerStub(session, row.mvp_player_id)
        # Prefer the rich offense/defense team; fall back to the flat id list
        # (legacy offense-only seasons) when the rich team isn't stored.
        team = None
        if getattr(row, 'all_pro_team', None):
            try:
                team = json.loads(row.all_pro_team)
            except Exception:
                team = None
        if team:
            for e in team:
                stub = _recapPlayerStub(session, e.get('id'))
                if not stub:
                    continue
                side = e.get('side', 'offense')
                pos = e.get('position') or stub.get('position')
                stub['position'] = pos
                stub['side'] = side
                if side == 'defense':
                    stub['defGroup'] = pos
                stub['value'] = e.get('value')
                allPro.append(stub)
            allPro.sort(key=lambda s: _ORDER.get(s.get('position'), 9))
        elif row.all_pro_player_ids:
            try:
                ids = json.loads(row.all_pro_player_ids)
                allPro = [s for s in (_recapPlayerStub(session, pid) for pid in ids) if s]
            except Exception:
                allPro = []

    # Hall of Fame class inducted this season (players stamped hof_season == target).
    from database.models import Player as DBPlayer
    for (pid,) in session.query(DBPlayer.id).filter(DBPlayer.hof_season == target).all():
        stub = _recapPlayerStub(session, pid)
        if stub:
            hofInductees.append(stub)
    hofInductees.sort(key=lambda s: _ORDER.get(s.get('position'), 9))

    return {"champion": champion, "mvp": mvp, "allPro": allPro, "hofInductees": hofInductees}


def _recapStandingsByLeague(session, target):
    """Final regular-season standings for a season, grouped by league."""
    from database.models import (Game as DBGame, Team as DBTeam, League as DBLeague,
                                 TeamSeasonStats as DBTeamSeasonStats)
    games = session.query(DBGame).filter(
        DBGame.season == target, DBGame.is_playoff == False, DBGame.status == 'final',
    ).all()
    # Per-season ELO snapshot (falls back to the team's current ELO if missing).
    eloByTeam = {ts.team_id: ts.elo for ts in session.query(DBTeamSeasonStats).filter(
        DBTeamSeasonStats.season == target).all()}
    rec = {}
    for g in games:
        for tid in (g.home_team_id, g.away_team_id):
            rec.setdefault(tid, {"w": 0, "l": 0, "t": 0, "pf": 0, "pa": 0})
        h, a = rec[g.home_team_id], rec[g.away_team_id]
        h["pf"] += g.home_score; h["pa"] += g.away_score
        a["pf"] += g.away_score; a["pa"] += g.home_score
        if g.home_score > g.away_score:
            h["w"] += 1; a["l"] += 1
        elif g.away_score > g.home_score:
            a["w"] += 1; h["l"] += 1
        else:
            h["t"] += 1; a["t"] += 1
    byLeague = {}
    for tid, r in rec.items():
        team = session.get(DBTeam, tid)
        if not team:
            continue
        gp = r["w"] + r["l"] + r["t"]
        winPct = (r["w"] + 0.5 * r["t"]) / gp if gp else 0
        lname = "League"
        if getattr(team, 'league_id', None):
            lg = session.get(DBLeague, team.league_id)
            lname = lg.name if lg else f"League {team.league_id}"
        elo = eloByTeam.get(tid)
        if elo is None:
            elo = getattr(team, 'elo', None)
        byLeague.setdefault((team.league_id, lname), []).append({
            "teamId": tid, "teamName": team.name, "teamAbbr": team.abbr, "teamColor": team.color,
            "wins": r["w"], "losses": r["l"], "ties": r["t"],
            # Scores can be fractional (some formats), so round to 1 decimal to avoid
            # float-accumulation junk like -67.20000000000005 in the recap standings.
            "pointsFor": round(r["pf"], 1), "pointsAgainst": round(r["pa"], 1), "winPct": round(winPct, 3),
            "pointDiff": round(r["pf"] - r["pa"], 1), "elo": int(elo) if elo is not None else None,
        })
    leagues = []
    for (lid, lname), teams in sorted(byLeague.items(), key=lambda kv: (kv[0][0] or 0)):
        teams.sort(key=lambda t: (-t["winPct"], -(t["pointsFor"] - t["pointsAgainst"]), -t["pointsFor"]))
        leagues.append({"league": lname, "standings": teams})
    return leagues


def _recapLeagueChampions(session, target):
    """Team IDs that won their league championship — i.e. the two Floos Bowl
    participants (the cross-league final is played between the two league
    champions). Returns [] if the season hasn't reached the Floos Bowl."""
    from database.models import Game as DBGame
    fb = (session.query(DBGame)
          .filter(DBGame.season == target, DBGame.is_playoff == True, DBGame.status == 'final')
          .order_by(DBGame.week.desc()).first())
    if not fb:
        return []
    return [fb.home_team_id, fb.away_team_id]


def _recapLeaders(session, target):
    """Top-5 per curated stat category for a season (from player_season_stats)."""
    from database.models import PlayerSeasonStats as PSS
    out = []
    for col, label in _RECAP_LEADER_CATEGORIES:
        column = getattr(PSS, col, None)
        if column is None:
            continue
        rows = (session.query(PSS).filter(PSS.season == target, column > 0)
                .order_by(column.desc(), PSS.games_played.asc()).limit(5).all())
        entries = []
        for rk, s in enumerate(rows, start=1):
            stub = _recapPlayerStub(session, s.player_id, s.team_id)
            if not stub:
                continue
            stub["rank"] = rk
            stub["value"] = getattr(s, col, 0)
            stub["gamesPlayed"] = s.games_played
            entries.append(stub)
        if entries:
            out.append({"category": col, "label": label, "leaders": entries})
    return out


def _recapPickemLeaderboard(session, target):
    """Season pick-em leaderboard (top entries) with usernames."""
    from database.repositories.pickem_repository import PickEmRepository
    from database.models import User as DBUser
    rows = PickEmRepository(session).getSeasonLeaderboard(target)
    out = []
    for rk, (userId, correct, total, points) in enumerate(rows[:10], start=1):
        u = session.get(DBUser, userId)
        out.append({
            "rank": rk, "userId": userId,
            "username": (getattr(u, 'username', None) or "Anonymous") if u else "Anonymous",
            "correct": correct, "total": total, "totalPoints": points,
        })
    return out


def _recapBracketLeaderboard(session, target):
    """Season playoff bracket-challenge leaderboard (top entries)."""
    from database.models import User as DBUser
    try:
        from database.repositories.playoff_bracket_repository import PlayoffBracketRepository
        board = PlayoffBracketRepository(session).getLeaderboard(target)[:10]
    except Exception:
        return []
    out = []
    for rk, b in enumerate(board, start=1):
        u = session.get(DBUser, b.user_id)
        out.append({
            "rank": rk, "userId": b.user_id,
            "username": (getattr(u, 'username', None) or f"User{b.user_id}") if u else f"User{b.user_id}",
            "totalPoints": getattr(b, 'points', 0), "correct": getattr(b, 'correct_count', None),
        })
    return out


def _recapFundingLeaderboard(session, target):
    """Top fans by Floobits contributed to team funding this season."""
    from database.models import CurrencyTransaction, User as DBUser
    from sqlalchemy import func
    try:
        rows = (session.query(
                    DBUser.id, DBUser.username,
                    func.coalesce(func.sum(-CurrencyTransaction.amount), 0).label('total'))
                .join(CurrencyTransaction, CurrencyTransaction.user_id == DBUser.id)
                .filter(CurrencyTransaction.transaction_type.in_(CONTRIBUTION_TX_TYPES),
                        CurrencyTransaction.season == target)
                .group_by(DBUser.id, DBUser.username)
                .order_by(func.sum(-CurrencyTransaction.amount).desc())
                .limit(10).all())
    except Exception:
        return []
    return [{
        "rank": i + 1, "userId": r[0], "username": r[1] or f"User{r[0]}",
        "totalPoints": int(r[2] or 0),
    } for i, r in enumerate(rows) if (r[2] or 0) > 0]


def _recapShowcaseLeaderboard(session, target):
    """Season Vault-Showcase leaderboard (top entries by the score, which drives
    the grade). Grade / weekly dividend / card count exposed."""
    from database.models import ShowcaseSlot, User as DBUser
    from managers import showcaseManager
    userIds = [r[0] for r in session.query(ShowcaseSlot.user_id).filter(
        ShowcaseSlot.season == target).distinct().all()]
    rows = []
    for uid in userIds:
        try:
            infos = showcaseManager.loadShowcaseCardInfos(session, uid, target)
            if not infos:
                continue
            ev = showcaseManager.evaluate(infos, target,
                                          showcaseManager.buildLegacyLookup(session, infos))
        except Exception:
            continue
        u = session.get(DBUser, uid)
        rows.append({
            "userId": uid,
            "username": (getattr(u, 'username', None) or f"User{uid}") if u else f"User{uid}",
            "grade": ev["grade"], "weeklyDividend": ev["weeklyDividend"],
            "cardCount": len(infos), "_score": ev["score"],
        })
    rows.sort(key=lambda r: r["_score"], reverse=True)
    out = []
    for rk, r in enumerate(rows[:10], start=1):
        r.pop("_score", None)
        r["rank"] = rk
        out.append(r)
    return out


@app.get("/api/recap")
def get_season_recap(response: Response = None):
    """Consolidated Season Recap for the current/just-ended season (offseason
    fixture). Sections: results (champion/MVP/All-Pro + standings by league),
    stat leaders, transactions/announcements, fan leaderboards (fantasy, pick-em,
    bracket, funding — with a swept-both callout), and the top showcase. The
    SeasonRecapEvent log keeps it durable through the offseason; no historical
    archive (current season only)."""
    if response is not None:
        response.headers["Cache-Control"] = "public, max-age=15"
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0

    from database.connection import get_session
    from database.models import SeasonRecapEvent
    session = get_session()
    try:
        target = currentSeason

        events = (session.query(SeasonRecapEvent)
                  .filter_by(season=target).order_by(SeasonRecapEvent.id).all())
        hideTrades = _tradesHidden()
        transactions = [{
            "type": e.event_type, "teamId": e.team_id, "teamAbbr": e.team_abbr,
            "teamName": e.team_name, "playerId": e.player_id, "playerName": e.player_name,
            "position": e.position, "rating": e.rating, "tier": e.tier, "detail": e.detail,
        } for e in events if not (hideTrades and e.event_type == 'trade')]

        ftCache: dict = {}
        def _enrich(board):
            for e in board:
                e["favoriteTeam"] = _recapFavoriteTeam(session, e.get("userId"), ftCache)
            return board
        fantasyLb = _enrich((_computeLeaderboardData(target) or {}).get("leaderboard", [])[:10])
        pickemLb = _enrich(_recapPickemLeaderboard(session, target))
        bracketLb = _enrich(_recapBracketLeaderboard(session, target))
        fundingLb = _enrich(_recapFundingLeaderboard(session, target))
        showcaseLb = _enrich(_recapShowcaseLeaderboard(session, target))
        sweptBoth = None
        if fantasyLb and pickemLb and fantasyLb[0].get("userId") == pickemLb[0].get("userId"):
            sweptBoth = {"userId": fantasyLb[0]["userId"], "username": fantasyLb[0].get("username")}

        return build_success_response({
            "season": target,
            "currentSeason": currentSeason,
            "awards": _recapAwards(session, sm, target, currentSeason),
            "standings": _recapStandingsByLeague(session, target),
            "leagueChampions": _recapLeagueChampions(session, target),
            "leaders": _recapLeaders(session, target),
            "transactions": transactions,
            "userLeaderboards": {
                "fantasy": fantasyLb, "pickem": pickemLb, "bracket": bracketLb,
                "funding": fundingLb, "showcase": showcaseLb, "sweptBoth": sweptBoth,
            },
        })
    finally:
        session.close()


# Which CATEGORY each record belongs to, for the Record Book's filter chips.
#
# ⚠️ THE FRONTEND BUILDS ITS CHIP ROW FROM THIS, so a category named here with no lists
# behind it becomes a chip leading to a blank page. Only name groups records actually
# exist for: there are no player DEFENSE or SCORING records today (the design mock showed
# both — its fixture data invented them), so neither is listed and neither chip appears.
# Adding them is a new feature, not a mapping change.
#
# `fantasyPoints` is a PLAYER's fantasy production and is deliberately its own group
# rather than 'scoring' — it is not points the club scored, and the Record Book's FANTASY
# *subject* is a different thing again (owner totals, from user-records).
_RECORD_GROUPS = {
    "passingYards": "passing", "passingTds": "passing",
    "rushingYards": "rushing", "rushingTds": "rushing",
    "receivingYards": "receiving", "receivingTds": "receiving", "receptions": "receiving",
    "fgMade": "kicking",
    "fantasyPoints": "fantasy",
}

# Team records split offense / defense; the all-time title lists get their own group.
_TEAM_RECORD_GROUPS = {
    "points": "offense", "passYards": "offense", "rushYards": "offense",
    "passTds": "offense", "rushTds": "offense", "fgs": "offense",
    "sacks": "defense", "ints": "defense",
    "championships": "titles", "divisionTitles": "titles",
}

# Stat category → (label, source field for record book queries)
_RECORD_STATS = {
    "passingYards":   {"label": "Passing Yards",   "json_key": "yards",     "json_field": "passing_stats",   "season_col": "passing_yards"},
    "passingTds":     {"label": "Passing TDs",     "json_key": "tds",       "json_field": "passing_stats",   "season_col": "passing_tds"},
    "rushingYards":   {"label": "Rushing Yards",   "json_key": "yards",     "json_field": "rushing_stats",   "season_col": "rushing_yards"},
    "rushingTds":     {"label": "Rushing TDs",     "json_key": "tds",       "json_field": "rushing_stats",   "season_col": "rushing_tds"},
    "receivingYards": {"label": "Receiving Yards", "json_key": "yards",     "json_field": "receiving_stats", "season_col": "receiving_yards"},
    "receivingTds":   {"label": "Receiving TDs",   "json_key": "tds",       "json_field": "receiving_stats", "season_col": "receiving_tds"},
    "receptions":     {"label": "Receptions",      "json_key": "receptions","json_field": "receiving_stats", "season_col": "receptions"},
    "fgMade":         {"label": "FGs Made",        "json_key": "fgs",       "json_field": "kicking_stats",   "season_col": None},
    "fantasyPoints":  {"label": "Fantasy Points",  "json_key": None,        "json_field": None,              "season_col": "fantasy_points"},
}


@app.get("/api/history/records")
async def get_history_records(response: Response, limit: int = Query(default=10, ge=1, le=50)):
    """Top-N record book across single-game / single-season / career timeframes.

    Returns top entries per stat category for each timeframe. Stats with no
    denormalized season column (e.g. FG made) only return game records.
    """
    response.headers["Cache-Control"] = "public, max-age=300"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    from database.connection import get_session
    from database.models import (
        GamePlayerStats as DBGamePlayerStats,
        PlayerSeasonStats as DBPlayerSeasonStats,
        Game as DBGame,
        Player as DBPlayer,
        Team as DBTeam,
    )
    from sqlalchemy import func, desc
    session = get_session()
    try:
        result: Dict[str, Dict[str, list]] = {"game": {}, "season": {}, "career": {}}

        for stat_key, meta in _RECORD_STATS.items():
            # ── Single-game records ──────────────────────────────────────
            game_rows = []
            if stat_key == "fantasyPoints":
                rows = (
                    session.query(
                        DBGamePlayerStats.player_id,
                        DBGamePlayerStats.team_id,
                        DBGamePlayerStats.fantasy_points,
                        DBGame.season, DBGame.week,
                    )
                    .join(DBGame, DBGamePlayerStats.game_id == DBGame.id)
                    .order_by(desc(DBGamePlayerStats.fantasy_points))
                    .limit(limit).all()
                )
                game_rows = [(r.player_id, r.team_id, r.fantasy_points, r.season, r.week) for r in rows]
            elif meta["json_field"]:
                field_expr = func.json_extract(getattr(DBGamePlayerStats, meta["json_field"]), f'$.{meta["json_key"]}')
                rows = (
                    session.query(
                        DBGamePlayerStats.player_id,
                        DBGamePlayerStats.team_id,
                        field_expr.label("v"),
                        DBGame.season, DBGame.week,
                    )
                    .join(DBGame, DBGamePlayerStats.game_id == DBGame.id)
                    .filter(field_expr.isnot(None))
                    .order_by(desc(field_expr))
                    .limit(limit).all()
                )
                game_rows = [(r.player_id, r.team_id, r.v, r.season, r.week) for r in rows if r.v is not None]
            entries = []
            for pid, tid, v, season, week in game_rows:
                p = session.get(DBPlayer, pid)
                t = session.get(DBTeam, tid) if tid else None
                entries.append({
                    "playerId": pid,
                    "playerName": p.name if p else "Unknown",
                    "teamId": tid if t else None,
                    "teamAbbr": t.abbr if t else None,
                    "teamColor": t.color if t else None,
                    "value": int(v) if v is not None else 0,
                    "season": season,
                    "week": week,
                })
            result["game"][stat_key] = entries

            # ── Single-season records ────────────────────────────────────
            # ⚠️ NOT denormalized-column only. `fgMade` has no season column, so kicking
            # returned a SINGLE-GAME list and nothing else — which in the Record Book
            # meant selecting KICKING made the career and season toggles disappear.
            # `player_season_stats` carries the same `kicking_stats` blob the game table
            # does, so the value is read straight out of it; the career total then sums
            # that expression exactly as it sums a column.
            seasonCol = None
            if meta["season_col"]:
                seasonCol = getattr(DBPlayerSeasonStats, meta["season_col"])
            elif meta["json_field"] and hasattr(DBPlayerSeasonStats, meta["json_field"]):
                seasonCol = func.json_extract(
                    getattr(DBPlayerSeasonStats, meta["json_field"]), f'$.{meta["json_key"]}')
            if seasonCol is not None:
                col = seasonCol
                rows = (
                    session.query(
                        DBPlayerSeasonStats.player_id,
                        DBPlayerSeasonStats.team_id,
                        col.label("v"),
                        DBPlayerSeasonStats.season,
                    )
                    .order_by(desc(col))
                    .limit(limit).all()
                )
                entries = []
                for r in rows:
                    if not r.v:
                        continue
                    p = session.get(DBPlayer, r.player_id)
                    t = session.get(DBTeam, r.team_id) if r.team_id else None
                    entries.append({
                        "playerId": r.player_id,
                        "playerName": p.name if p else "Unknown",
                        "teamId": r.team_id if t else None,
                        "teamAbbr": t.abbr if t else None,
                        "teamColor": t.color if t else None,
                        "value": int(r.v),
                        "season": r.season,
                    })
                result["season"][stat_key] = entries

                # ── Career records ──────────────────────────────────────────
                rows = (
                    session.query(
                        DBPlayerSeasonStats.player_id,
                        func.sum(col).label("total"),
                        func.count(DBPlayerSeasonStats.season).label("seasons_count"),
                    )
                    .group_by(DBPlayerSeasonStats.player_id)
                    .order_by(desc("total"))
                    .limit(limit).all()
                )
                entries = []
                for r in rows:
                    if not r.total:
                        continue
                    p = session.get(DBPlayer, r.player_id)
                    # ⚠️ A career total spans clubs, so there is no single team that owns
                    # it. This is the player's CURRENT club — the way the rest of the app
                    # identifies them — not a claim about where the record was set.
                    ct = session.get(DBTeam, p.team_id) if p and p.team_id else None
                    entries.append({
                        "playerId": r.player_id,
                        "playerName": p.name if p else "Unknown",
                        "teamId": p.team_id if ct else None,
                        "teamAbbr": ct.abbr if ct else None,
                        "teamColor": ct.color if ct else None,
                        "value": int(r.total),
                        "seasons": int(r.seasons_count),
                    })
                result["career"][stat_key] = entries

        # Labels for the frontend so it doesn't have to hardcode them
        labels = {k: v["label"] for k, v in _RECORD_STATS.items()}
        groups = {k: g for k, g in _RECORD_GROUPS.items() if k in labels}
        return build_success_response({
            "records": result, "labels": labels, "groups": groups})
    finally:
        session.close()


# Team record book. Each entry is a pair of `home_`/`away_` columns on the games table,
# which is what makes the queries below a UNION rather than a simple select: one game row
# holds BOTH clubs' figures, so a leaderboard has to read each side separately and stack
# them. Points come from the score columns; the rest are the per-game team totals the sim
# already denormalizes.
#
# ⚠️ Deliberately NOT read from `recordManager`'s tree. That holds a single holder per
# record — one name, one number — which is the right shape for announcing a break and the
# wrong shape for a page that shows a top ten. Computing from the games table also means
# the book is correct for every season already played, including the stretch where team
# records were being lost on restart.
_TEAM_RECORD_STATS = {
    "points":     {"label": "Points",        "home": "home_score",      "away": "away_score"},
    "passYards":  {"label": "Passing Yards", "home": "home_pass_yards", "away": "away_pass_yards"},
    "rushYards":  {"label": "Rushing Yards", "home": "home_rush_yards", "away": "away_rush_yards"},
    "passTds":    {"label": "Passing TDs",   "home": "home_pass_tds",   "away": "away_pass_tds"},
    "rushTds":    {"label": "Rushing TDs",   "home": "home_rush_tds",   "away": "away_rush_tds"},
    "fgs":        {"label": "Field Goals",   "home": "home_fgs",        "away": "away_fgs"},
    "sacks":      {"label": "Sacks",         "home": "home_sacks",      "away": "away_sacks"},
    "ints":       {"label": "Interceptions", "home": "home_ints",       "away": "away_ints"},
}


@app.get("/api/history/team-records")
async def get_history_team_records(response: Response, limit: int = Query(default=10, ge=1, le=50)):
    """Top-N TEAM records, single-game and single-season.

    The record book showed players only, so a reader who saw "X set the single-game team
    points record" in the news had nowhere to go and check it.

    ⚠️ No CAREER scope. A club does not retire, so a career total is just "has existed
    the longest" — the all-time counting records that DO mean something for a club (wins,
    titles) belong with the franchise history rather than in a stat leaderboard.
    """
    response.headers["Cache-Control"] = "public, max-age=300"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    from database.connection import get_session
    from database.models import Game as DBGame, Team as DBTeam
    from sqlalchemy import func, desc, select, literal_column

    session = get_session()
    try:
        result: Dict[str, Dict[str, list]] = {"game": {}, "season": {}}
        teams = {t.id: t for t in session.query(DBTeam).all()}

        def teamCell(teamId):
            t = teams.get(teamId)
            return {
                "teamId": teamId,
                "teamName": f"{t.city} {t.name}".strip() if t and getattr(t, 'city', None) else (t.name if t else "Unknown"),
                "teamAbbr": t.abbr if t else None,
                "teamColor": t.color if t else None,
            }

        # ⚠️ `status` is stored lowercase ('final'), and comparing against 'Final' silently
        # returns an empty book. Compared case-insensitively so neither casing can break it.
        finalOnly = func.lower(DBGame.status) == 'final'

        for statKey, meta in _TEAM_RECORD_STATS.items():
            homeCol = getattr(DBGame, meta["home"])
            awayCol = getattr(DBGame, meta["away"])

            # One row per club per game, both sides stacked.
            sides = select(
                DBGame.home_team_id.label("team_id"), homeCol.label("v"),
                DBGame.season.label("season"), DBGame.week.label("week"),
            ).where(finalOnly).union_all(select(
                DBGame.away_team_id.label("team_id"), awayCol.label("v"),
                DBGame.season.label("season"), DBGame.week.label("week"),
            ).where(finalOnly)).subquery()

            gameRows = session.execute(
                select(sides.c.team_id, sides.c.v, sides.c.season, sides.c.week)
                .where(sides.c.v.isnot(None))
                .order_by(desc(sides.c.v))
                .limit(limit)
            ).all()
            result["game"][statKey] = [
                {**teamCell(r.team_id), "value": round(float(r.v), 1),
                 "season": r.season, "week": r.week}
                for r in gameRows if r.v
            ]

            seasonRows = session.execute(
                select(sides.c.team_id, sides.c.season,
                       func.sum(sides.c.v).label("total"))
                .group_by(sides.c.team_id, sides.c.season)
                .order_by(desc(literal_column("total")))
                .limit(limit)
            ).all()
            result["season"][statKey] = [
                {**teamCell(r.team_id), "value": round(float(r.total), 1), "season": r.season}
                for r in seasonRows if r.total
            ]

        # ── ALL-TIME: the counting records that DO mean something for a club ──
        # A club does not retire, so a career yardage total mostly says which one has
        # existed longest — but titles are the exception, which is why this scope holds
        # these two lists and nothing else. Both count rows already written by the
        # season manager (`championships` is the Floos Bowl; `division_titles` lives on
        # the club and is season-stamped).
        allTime: Dict[str, list] = {}
        try:
            from database.models import Championship as DBChampionship
            champRows = session.execute(
                select(DBChampionship.team_id, func.count().label("n"))
                .where(DBChampionship.championship_type == 'floosbowl')
                .group_by(DBChampionship.team_id)
                .order_by(desc(literal_column("n")))
                .limit(limit)
            ).all()
            allTime["championships"] = [
                {**teamCell(r.team_id), "value": int(r.n)} for r in champRows if r.n
            ]
        except Exception as e:
            logger.debug(f"All-time championships unavailable: {e}")

        try:
            # ⚠️ Counted off the club's own list rather than the Championship table,
            # because a division title entry is {season, division} (or a bare 'Season N'
            # on rows written before the name was recorded) and both shapes count as one.
            divRows = [
                (t.id, len(t.division_titles or []))
                for t in teams.values() if (t.division_titles or [])
            ]
            divRows.sort(key=lambda r: -r[1])
            allTime["divisionTitles"] = [
                {**teamCell(tid), "value": n} for tid, n in divRows[:limit]
            ]
        except Exception as e:
            logger.debug(f"All-time division titles unavailable: {e}")

        # Absent rather than empty — the frontend drops a scope with no lists, and an
        # empty dict would draw a section header over nothing.
        allTime = {k: v for k, v in allTime.items() if v}
        if allTime:
            result["allTime"] = allTime

        labels = {k: v["label"] for k, v in _TEAM_RECORD_STATS.items()}
        labels.update({"championships": "Floos Bowls", "divisionTitles": "Division Titles"})
        groups = {k: g for k, g in _TEAM_RECORD_GROUPS.items() if k in labels}
        return build_success_response({
            "records": result, "labels": labels, "groups": groups})
    finally:
        session.close()


def _parseBreakdowns(rawJson):
    """The per-slot card breakdowns out of a `weekly_card_bonuses` row.

    ⚠️ THERE ARE TWO STORED SHAPES AND BOTH ARE LIVE.
      - legacy: a bare LIST of breakdown dicts
      - current: a DICT, `{"breakdowns": [...], "equationSummary": {...}}`

    Iterating the parsed value directly works on the first and silently walks the
    KEYS of the second — yielding the strings "breakdowns" and "equationSummary",
    so `b.get(...)` raises `AttributeError: 'str' object has no attribute 'get'`.
    That took `/api/history/user-records` down with a 500 in production on
    2026-08-13, because every row written by the current code is the dict shape.

    `fantasyTracker._weekBonusRows` has handled both since the format changed;
    this is the same rule, kept in one place so a third reader cannot repeat it.
    Anything unrecognized reads as no breakdown, which callers already treat as
    "legacy row, skip" rather than as a scoreless week.
    """
    if not rawJson:
        return []
    try:
        parsed = json.loads(rawJson)
    except (ValueError, TypeError):
        return []
    if isinstance(parsed, dict):
        parsed = parsed.get('breakdowns', [])
    return parsed if isinstance(parsed, list) else []


@app.get("/api/history/user-records")
async def get_history_user_records(response: Response, limit: int = Query(default=10, ge=1, le=50)):
    """Top-N fantasy records across users.

    weeklyFP — best single-week FP total (lineup player FP + card bonus)
    seasonFP — best single-season FP total

    ⚠️ THIS READ TABLES THE FUSION LEFT UNWRITTEN. It joined `fantasy_rosters` to
    `fantasy_roster_players`, and the fantasy/cards fusion made the EQUIPPED CARDS the
    roster — both tables hold ZERO rows, so both lists came back empty and the Fantasy
    Records page showed nothing. Reported exactly that way. This is the THIRD time those
    tables have silently emptied a feature: they also took Field General's backfill and
    the Veteran achievement.

    ⚠️ THE BANKED RECORD IS `weekly_card_bonuses`, not the equipped rows. Its
    `breakdowns_json` is written once when a week settles and never revised, and it
    carries the `playerId` of every slot — so it is the only honest answer to "who did
    this user field in week N". `equipped_cards` is the LIVE lineup and is carried
    forward, so reading it would score every past week against today's hand. Same rule
    the fantasy leaderboards had to learn.
    """
    response.headers["Cache-Control"] = "public, max-age=300"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    import json as _json
    from sqlalchemy import text, select, func, desc, literal_column
    from database.connection import get_session
    from database.models import User
    session = get_session()
    try:
        # Every settled week a user fielded a lineup, with the lineup itself.
        bonusRows = session.execute(text("""
            SELECT user_id, season, week, bonus_fp, breakdowns_json
            FROM weekly_card_bonuses
        """)).fetchall()

        # Player FP for the weeks in play, keyed by (player, season, week).
        fpRows = session.execute(text("""
            SELECT player_id, season, week, fantasy_points FROM weekly_player_fp
        """)).fetchall()
        fpByPlayerWeek: Dict[tuple, float] = {
            (r.player_id, r.season, r.week): float(r.fantasy_points or 0) for r in fpRows
        }

        weeklyTotals = []
        seasonAcc: Dict[tuple, float] = {}
        for r in bonusRows:
            breakdowns = _parseBreakdowns(r.breakdowns_json)
            # ⚠️ A row with no breakdown is LEGACY (pre-snapshot-storage), not an empty
            # lineup — skip it rather than record a 0, which would read as a user who
            # fielded a team and scored nothing.
            playerIds = [b.get('playerId') for b in breakdowns
                         if isinstance(b, dict) and b.get('playerId')]
            if not playerIds:
                continue
            playerFp = sum(fpByPlayerWeek.get((pid, r.season, r.week), 0.0)
                           for pid in set(playerIds))
            total = playerFp + float(r.bonus_fp or 0)
            weeklyTotals.append((r.user_id, r.season, r.week, total))
            seasonAcc[(r.user_id, r.season)] = seasonAcc.get((r.user_id, r.season), 0.0) + total

        weeklyTotals.sort(key=lambda t: t[3], reverse=True)
        weeklyTotals = weeklyTotals[:limit]

        seasonTotals = sorted(
            ((uid, sea, v) for (uid, sea), v in seasonAcc.items()),
            key=lambda t: t[2], reverse=True,
        )[:limit]

        # ── Most correct picks, week and season ──────────────────────────────
        # The other half of what an OWNER does. Counted off `pick_em_picks.correct`,
        # the same column the Prognostications leaderboard totals, so the two can never
        # disagree about what a correct pick is.
        # ⚠️ `correct` is NULLABLE — a pick on a game that has not finished is neither
        # right nor wrong — so this counts `correct IS TRUE` rather than treating a NULL
        # as a miss, which would rank a user's unfinished week against a settled one.
        weeklyPicks, seasonPicks = [], []
        try:
            from database.models import PickEmPick as DBPickEmPick
            correctOnly = DBPickEmPick.correct.is_(True)
            weekRows = session.execute(
                select(DBPickEmPick.user_id, DBPickEmPick.season, DBPickEmPick.week,
                       func.count().label("n"))
                .where(correctOnly)
                .group_by(DBPickEmPick.user_id, DBPickEmPick.season, DBPickEmPick.week)
                .order_by(desc(literal_column("n")))
                .limit(limit)
            ).all()
            weeklyPicks = [(r.user_id, r.season, r.week, int(r.n)) for r in weekRows if r.n]

            seasonRows = session.execute(
                select(DBPickEmPick.user_id, DBPickEmPick.season, func.count().label("n"))
                .where(correctOnly)
                .group_by(DBPickEmPick.user_id, DBPickEmPick.season)
                .order_by(desc(literal_column("n")))
                .limit(limit)
            ).all()
            seasonPicks = [(r.user_id, r.season, int(r.n)) for r in seasonRows if r.n]
        except Exception as e:
            logger.debug(f"Pick records unavailable: {e}")

        # Resolve usernames in one batch
        userIds = ({uid for (uid, *_rest) in weeklyTotals}
                   | {uid for (uid, *_rest) in seasonTotals}
                   | {uid for (uid, *_rest) in weeklyPicks}
                   | {uid for (uid, *_rest) in seasonPicks})
        users = session.query(User).filter(User.id.in_(userIds)).all() if userIds else []
        nameByUser = {u.id: (u.username or u.email or f"User {u.id}") for u in users}

        def _named(uid):
            return {"userId": uid, "username": nameByUser.get(uid, f"User {uid}")}

        payload = {
            "weeklyFP": [
                {**_named(uid), "value": round(v, 1), "season": s, "week": w}
                for uid, s, w, v in weeklyTotals
            ],
            "seasonFP": [
                {**_named(uid), "value": round(v, 1), "season": s}
                for uid, s, v in seasonTotals
            ],
        }
        # Present only when there is something in them — the frontend renders the arrays
        # that arrive and a subject with no lists should not offer a list.
        if weeklyPicks:
            payload["weeklyPicks"] = [
                {**_named(uid), "value": n, "season": s, "week": w}
                for uid, s, w, n in weeklyPicks
            ]
        if seasonPicks:
            payload["seasonPicks"] = [
                {**_named(uid), "value": n, "season": s}
                for uid, s, n in seasonPicks
            ]
        return build_success_response(payload)
    finally:
        session.close()


@app.get("/api/reigning-champion")
async def get_reigning_champion(response: Response):
    """Return the previous season's Floosbowl champion (for navbar display)."""
    # Short TTL — when the bowl ends and the champion changes, clients need
    # to see the new value within seconds, not minutes. Was 600s.
    response.headers["Cache-Control"] = "public, max-age=30"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    try:
        from database.connection import get_session
        from database.models import Season as DBSeason, Team as DBTeam
        session = get_session()
        seasonManager = floosball_app.seasonManager
        currentSeason = seasonManager.currentSeason if seasonManager else None
        if not currentSeason:
            return build_success_response(None)
        teamManager = floosball_app.teamManager

        # If the current season is complete and has a champion, use it directly
        # (handles the window between Floosbowl ending and next season starting)
        if currentSeason.isComplete and getattr(currentSeason, 'champion', None):
            champTeam = teamManager.getTeamById(currentSeason.champion.id) if teamManager else None
            if champTeam:
                return build_success_response(TeamResponseBuilder.buildBasicTeamDict(champTeam))

        # Otherwise read the database: THIS season's champion once the Bowl has been
        # played, else last season's. ⚠️ The current season comes first because a restart
        # in the offseason rebuilds the in-memory season without its champion, and reading
        # only the previous season then crowned last year's winner in the header.
        seasonNum = currentSeason.seasonNumber
        for num in (seasonNum, seasonNum - 1):
            if num < 1:
                continue
            row = session.query(DBSeason).filter_by(season_number=num).first()
            if row and row.champion_team_id:
                champTeam = teamManager.getTeamById(row.champion_team_id) if teamManager else None
                if champTeam:
                    return build_success_response(TeamResponseBuilder.buildBasicTeamDict(champTeam))
                break
        return build_success_response(None)
    except Exception as e:
        logger.error(f"Error getting reigning champion: {e}")
        return build_success_response(None)


# ============================================================================
# REST API - STATS & RECORDS
# ============================================================================

_VALID_STAT_CATEGORIES = {
    'fantasy_points', 'passing_yards', 'passing_tds', 'completions',
    'rushing_yards', 'rushing_tds',
    'receiving_yards', 'receiving_tds', 'receptions', 'fg_made', 'fg_pct',
    'performance_rating',
    'def_sacks', 'def_ints', 'def_tackles', 'def_tfl', 'def_forced_fumbles', 'def_pass_breakups',
}
_VALID_POSITIONS = {'ALL', 'QB', 'RB', 'WR', 'TE', 'K'}


# ============================================================================
# PLAYOFF BRACKET CHALLENGE
# ============================================================================

class PlayoffBracketSubmit(BaseModel):
    # {round1:[...], round2:[...], league_championship:[...], floosbowl:[...]}
    predictions: Dict[str, List[int]]


def _playoffBracketTemplate(season: int, repo) -> Optional[Dict[str, Any]]:
    """Frozen field + projected Round 1 (fixed) matchups for the fill-out UI."""
    import playoff_bracket as pb
    seeds = repo.getFrozenSeeds(season)
    if not seeds:
        return None
    # ⚠️ Byes are DERIVED here, never read off the frozen blob — a season seeded before
    # the derived-bye fix carries `bye` on its top two seeds forever, and the tree honors
    # that literally. See `playoff_bracket.normalizeByes`.
    confs = pb.normalizeByes(seeds.get('conferences', {}))
    field = [
        {"teamId": t["teamId"], "winPct": t.get("winPct", 0),
         "scoreDiff": t.get("scoreDiff", 0), "conference": conf, "seed": t.get("seed", 0)}
        for conf, teams in confs.items() for t in teams
    ]
    survivors = {c: [t["teamId"] for t in teams if not t.get("bye")] for c, teams in confs.items()}
    r1 = pb.projectRound(field, pb.ROUND_1, survivors)
    round1 = {conf: [{"higherSeed": hi["teamId"], "lowerSeed": lo["teamId"]} for hi, lo in pairs]
              for conf, pairs in r1.items()}
    return {"conferences": confs, "round1Matchups": round1, "roundLabels": pb.ROUND_LABELS}


@app.get("/api/playoffs/bracket/template")
def get_playoff_bracket_template(user: _User = Depends(_getCurrentUser)):
    """Frozen seeds + fixed Round 1 matchups + the user's current picks."""
    import json as _json
    from database.connection import get_session
    from database.repositories.playoff_bracket_repository import PlayoffBracketRepository
    sm = floosball_app.seasonManager if floosball_app else None
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    session = get_session()
    try:
        repo = PlayoffBracketRepository(session)
        tmpl = _playoffBracketTemplate(season, repo)
        if tmpl is None:
            return build_success_response({"season": season, "available": False})
        existing = repo.getUserBracket(user.id, season)
        myPreds = _json.loads(existing.predictions) if (existing and existing.predictions) else None
        return build_success_response({
            "season": season, "available": True, "open": repo.isOpen(season),
            "myPredictions": myPreds, **tmpl,
        })
    finally:
        session.close()


@app.post("/api/playoffs/bracket")
def submit_playoff_bracket(req: PlayoffBracketSubmit, user: _User = Depends(_getCurrentUser)):
    """Submit/update the user's bracket (rejected once Round 1 kicks off)."""
    import playoff_bracket as pb
    from database.connection import get_session
    from database.repositories.playoff_bracket_repository import PlayoffBracketRepository
    sm = floosball_app.seasonManager if floosball_app else None
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    session = get_session()
    try:
        repo = PlayoffBracketRepository(session)
        if not repo.isOpen(season):
            raise HTTPException(400, "The bracket is locked — playoffs have started")
        seeds = repo.getFrozenSeeds(season) or {}
        validIds = {t["teamId"] for teams in seeds.get("conferences", {}).values() for t in teams}
        preds = {}
        for key in pb.ROUND_KEYS.values():
            picks = req.predictions.get(key, []) or []
            if not isinstance(picks, list) or any(p not in validIds for p in picks):
                raise HTTPException(400, f"Invalid picks for {key}")
            preds[key] = picks
        b = repo.submitPredictions(user.id, season, preds)
        session.commit()
        return build_success_response({"bracketId": b.id, "season": season, "predictions": preds})
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Playoff bracket submit error: {e}")
        raise HTTPException(500, "Failed to submit bracket")
    finally:
        session.close()


@app.get("/api/playoffs/bracket/me")
def get_my_playoff_bracket(user: _User = Depends(_getCurrentUser)):
    """The user's bracket + live score breakdown."""
    import json as _json
    import playoff_bracket as pb
    from database.connection import get_session
    from database.repositories.playoff_bracket_repository import PlayoffBracketRepository
    sm = floosball_app.seasonManager if floosball_app else None
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    session = get_session()
    try:
        repo = PlayoffBracketRepository(session)
        b = repo.getUserBracket(user.id, season)
        if b is None:
            return build_success_response({"season": season, "hasBracket": False})
        preds = _json.loads(b.predictions or '{}')
        advancers, championId = repo.computeActualAdvancers(season)
        breakdown = pb.scoreBracket(preds, advancers, championId)
        return build_success_response({
            "season": season, "hasBracket": True, "predictions": preds,
            "points": b.points, "correctCount": b.correct_count, "locked": b.locked,
            "perRound": breakdown["perRound"], "actualAdvancers": advancers,
            "gameResults": repo.getPlayoffGameResults(season),
        })
    finally:
        session.close()


@app.get("/api/playoffs/bracket/leaderboard")
def get_playoff_bracket_leaderboard(user: _User = Depends(_getCurrentUser)):
    """Ranked brackets (points desc). Public — only points/username, not picks."""
    from database.connection import get_session
    from database.repositories.playoff_bracket_repository import PlayoffBracketRepository
    from database.models import User as _U
    sm = floosball_app.seasonManager if floosball_app else None
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    session = get_session()
    try:
        repo = PlayoffBracketRepository(session)
        board = repo.getLeaderboard(season)
        userIds = [b.user_id for b in board]
        names = ({u.id: (u.username or f"User{u.id}")
                  for u in session.query(_U).filter(_U.id.in_(userIds)).all()}
                 if userIds else {})
        rows = [{"rank": i + 1, "userId": b.user_id,
                 "username": names.get(b.user_id, f"User{b.user_id}"),
                 "points": b.points, "correctCount": b.correct_count,
                 "isMe": b.user_id == user.id}
                for i, b in enumerate(board)]
        return build_success_response({"season": season, "leaderboard": rows})
    finally:
        session.close()


@app.get("/api/stats/leaders", response_model=Dict[str, Any])
async def get_stat_leaders(
    response: Response,
    category: str = Query(default="fantasy_points"),
    position: str = Query(default="ALL"),
    limit: int = Query(default=10, ge=1, le=300),
):
    """Get statistical leaders filtered by position and category"""
    response.headers["Cache-Control"] = "public, max-age=120"
    if category not in _VALID_STAT_CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid category. Must be one of: {', '.join(sorted(_VALID_STAT_CATEGORIES))}",
        )
    if position.upper() not in _VALID_POSITIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid position. Must be one of: {', '.join(sorted(_VALID_POSITIONS))}",
        )
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    try:
        # Out of season the live dict is blank — `_seasonStatsFor` serves the archived
        # row instead, and reports whether it did.
        statsSource = _seasonStatsFor

        def extractStat(player, cat: str) -> float:
            sd, isLive = statsSource(player)
            # fantasyPoints is only flushed to seasonStatsDict at game end;
            # add the current game's running total so the leaderboard stays live.
            # ⚠️ Only while LIVE — against an archived row that would add the Floos
            # Bowl's own points to a total the playoffs never fed in the first place.
            if cat == 'fantasy_points':
                inGame = player.gameStatsDict.get('fantasyPoints', 0) if isLive else 0
                return sd.get('fantasyPoints', 0) + inGame
            if cat == 'passing_yards':    return sd.get('passing', {}).get('yards', 0)
            if cat == 'passing_tds':      return sd.get('passing', {}).get('tds', 0)
            if cat == 'completions':      return sd.get('passing', {}).get('comp', 0)
            if cat == 'rushing_yards':    return sd.get('rushing', {}).get('yards', 0)
            if cat == 'rushing_tds':      return sd.get('rushing', {}).get('tds', 0)
            if cat == 'receiving_yards':  return sd.get('receiving', {}).get('yards', 0)
            if cat == 'receiving_tds':    return sd.get('receiving', {}).get('tds', 0)
            if cat == 'receptions':       return sd.get('receiving', {}).get('receptions', 0)
            if cat == 'fg_made':          return sd.get('kicking', {}).get('fgs', 0)
            if cat == 'fg_pct':
                k = sd.get('kicking', {})
                att = k.get('fgAtt', 0)
                return round(k.get('fgs', 0) / att * 100, 1) if att > 0 else 0.0
            if cat == 'performance_rating':
                return getattr(player, 'seasonPerformanceRating', 0)
            if cat == 'def_sacks':         return sd.get('defense', {}).get('sacks', 0)
            if cat == 'def_ints':          return sd.get('defense', {}).get('ints', 0)
            if cat == 'def_tackles':       return sd.get('defense', {}).get('tackles', 0)
            if cat == 'def_tfl':           return sd.get('defense', {}).get('tfl', 0)
            if cat == 'def_forced_fumbles': return sd.get('defense', {}).get('forcedFumbles', 0)
            if cat == 'def_pass_breakups': return sd.get('defense', {}).get('passBreakups', 0)
            return 0

        players = floosball_app.playerManager.activePlayers
        posFilter = position.upper()
        filtered = [
            p for p in players
            if (posFilter == 'ALL' or (hasattr(p.position, 'name') and p.position.name == posFilter))
            and isinstance(p.team, object) and hasattr(p.team, 'name')
        ]
        # For performance rating, filter out players with no rating or too few games
        if category == 'performance_rating':
            filtered = [p for p in filtered if getattr(p, 'seasonPerformanceRating', 0) > 0 and getattr(p, 'gamesPlayed', 0) >= 1]
        filtered.sort(key=lambda p: extractStat(p, category), reverse=True)

        awakenedIds = _awakenedPlayerIds()

        leaders = []
        for rank, player in enumerate(filtered[:limit], 1):
            # ⚠️ THE SAME SOURCE THE SORT USED. An earlier pass fixed `extractStat` and
            # left this line reading the live dict, which sorted the board correctly and
            # then printed every number on it as 0 — the worse failure of the two,
            # because a wrong ORDER looks wrong and a wrong VALUE looks authoritative.
            sd, _sdLive = statsSource(player)
            entry = {
                'rank': rank,
                'id': player.id,
                'name': player.name,
                'position': player.position.name if hasattr(player.position, 'name') else str(player.position),
                'team': player.team.name if hasattr(player.team, 'name') else str(player.team),
                'teamCity': player.team.city if hasattr(player.team, 'city') else '',
                'teamAbbr': getattr(player.team, 'abbr', player.team.name[:3].upper()),
                'teamColor': getattr(player.team, 'color', '#334155'),
                'teamId': player.team.id if hasattr(player.team, 'id') else None,
                'ratingStars': PlayerResponseBuilder.calculateStarRating(player.playerRating),
                'gamesPlayed': player.gamesPlayed,
                'statValue': extractStat(player, category),
                # The in-game addend only while LIVE — against an archived row it adds
                # the Floos Bowl's points to a total the playoffs never fed into.
                'fantasyPoints': sd.get('fantasyPoints', 0) + (
                    player.gameStatsDict.get('fantasyPoints', 0) if _sdLive else 0),
                'awakened': player.id in awakenedIds,
            }
            # Include relevant secondary stats per position
            pos = entry['position']
            if pos == 'QB':
                entry['passing'] = {k: sd.get('passing', {}).get(k, 0) for k in ('yards', 'tds', 'ints', 'comp', 'att')}
                entry['rushing'] = {k: sd.get('rushing', {}).get(k, 0) for k in ('yards', 'tds', 'carries')}
            elif pos == 'RB':
                entry['rushing'] = {k: sd.get('rushing', {}).get(k, 0) for k in ('yards', 'tds', 'carries', 'ypc')}
                entry['receiving'] = {k: sd.get('receiving', {}).get(k, 0) for k in ('yards', 'tds', 'receptions')}
            elif pos in ('WR', 'TE'):
                entry['receiving'] = {k: sd.get('receiving', {}).get(k, 0) for k in ('yards', 'tds', 'receptions', 'targets', 'ypr')}
            elif pos == 'K':
                entry['kicking'] = {k: sd.get('kicking', {}).get(k, 0) for k in ('fgs', 'fgAtt', 'fgPerc', 'longest')}
            # Include defensive stats for all non-K players
            if pos != 'K':
                entry['defense'] = {k: sd.get('defense', {}).get(k, 0) for k in ('sacks', 'ints', 'tackles', 'tfl', 'forcedFumbles', 'passBreakups')}
            leaders.append(entry)

        return build_success_response({'category': category, 'position': position, 'leaders': leaders})

    except Exception as e:
        logger.error(f"Error getting stat leaders: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# REST API - THE STATS PAGE
# ============================================================================
#
# Two endpoints behind one page. They exist because the old players list could
# only ever answer "the current season, offense only": it read live memory, so
# there was nowhere to ask about season 3, nowhere to ask about a career, and
# no defensive line at all even though the sim has recorded one all along.
#
# ⚠️ Two sources, on purpose. The CURRENT season is read from memory, because
# that is the only place a game in progress exists. Past seasons and careers
# are read from `player_season_stats`. Reading the DB for the live season would
# show a table that lags the scoreboard by however long it has been since the
# last save.

# Offensive slot -> the defensive slot that player also fills.
_DEF_SLOT_FOR = {'QB': 'S', 'RB': 'LB', 'WR': 'CB', 'TE': 'DE'}
_DEFENSIVE_POSITIONS = {'S', 'LB', 'CB', 'DE'}
_PLAYER_STATUSES = ('active', 'fa', 'prospects', 'class', 'retired', 'followed')

# The blobs a stat row is assembled from, and their empty shape.
_STAT_GROUPS = ('passing', 'rushing', 'receiving', 'kicking', 'defense', 'returning')


def _sumStatBlobs(blobs: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Add season blobs together into one career blob.

    Counting stats sum. Rates cannot — a career completion percentage is not the
    mean of each season's, it is the career completions over the career attempts
    — so every rate is recomputed at the end from its own components, and
    `longest` takes a max rather than a total.
    """
    out = {group: {} for group in _STAT_GROUPS}
    maxKeys = {'longest', 'puntLongest'}
    rateKeys = {'compPerc', 'ypc', 'rcvPerc', 'ypr', 'fgPerc', 'xpPerc',
                'fg20to40perc', 'fg40to50perc', 'fgOver50perc', 'fgUnder20perc'}
    for blob in blobs:
        for group in _STAT_GROUPS:
            source = blob.get(group) or {}
            target = out[group]
            for key, value in source.items():
                if key in rateKeys or not isinstance(value, (int, float)):
                    continue
                if key in maxKeys:
                    target[key] = max(target.get(key, 0), value)
                else:
                    target[key] = target.get(key, 0) + value

    def rate(numerator, denominator, scale=100.0, digits=1):
        return round(numerator / denominator * scale, digits) if denominator else 0.0

    p, r, rcv, k = out['passing'], out['rushing'], out['receiving'], out['kicking']
    p['compPerc'] = rate(p.get('comp', 0), p.get('att', 0))
    p['ypc'] = rate(p.get('yards', 0), p.get('att', 0), scale=1.0)
    r['ypc'] = rate(r.get('yards', 0), r.get('carries', 0), scale=1.0)
    rcv['rcvPerc'] = rate(rcv.get('receptions', 0), rcv.get('targets', 0))
    rcv['ypr'] = rate(rcv.get('yards', 0), rcv.get('receptions', 0), scale=1.0)
    k['fgPerc'] = rate(k.get('fgs', 0), k.get('fgAtt', 0))
    k['xpPerc'] = rate(k.get('xps', 0), k.get('xpAtt', 0))
    return out


def _perGame(blobs: Dict[str, Dict[str, Any]], games: int) -> Dict[str, Dict[str, Any]]:
    """Divide counting stats by games played, leaving rates and bests alone."""
    if games <= 0:
        return blobs
    keep = {'compPerc', 'ypc', 'rcvPerc', 'ypr', 'fgPerc', 'xpPerc', 'longest', 'puntLongest',
            'fg20to40perc', 'fg40to50perc', 'fgOver50perc', 'fgUnder20perc'}
    return {
        group: {
            key: (value if key in keep else round(value / games, 1))
            for key, value in stats.items()
        }
        for group, stats in blobs.items()
    }


def _seasonStatsFor(player) -> tuple:
    """`(statsDict, isLive)` — the right season stat line for a player, right now.

    ⚠️ THE SEASON DICT IS WIPED THE MOMENT THE SEASON ENDS.
    `seasonManager._handlePlayerSeasonProgression` archives every `seasonStatsDict` into
    `seasonStatsArchive` and then RESETS it to the blank template. The season number does
    not advance until the next season starts, so for the whole offseason every surface
    reading the live dict served zeros for a season that had just been played in full.
    Reported 2026-08-14 as all season player stats being cleared once the season ended.

    ⚠️ `isLive` is not decoration — callers add `gameStatsDict` on top for a
    mid-game-accurate figure, and against an ARCHIVED row that adds the Floos Bowl's own
    numbers to a total the playoffs never fed into. Every caller must gate that addend on
    it. It is the reason the Top Players panel showed one row reading 42 while the rest
    read zero: fantasy points alone carried the addend, so it was the only category that
    looked alive, and the value it showed was a single game's.

    ⚠️ Surfaces with a DB path should prefer it instead of calling this. `savePlayerData()`
    runs immediately before the reset, so `PlayerSeasonStats` holds the finished season in
    full — the stats page just had to stop taking its in-memory branch. This helper is for
    the surfaces that have no such path.
    """
    sm = floosball_app.seasonManager if floosball_app else None
    cs = getattr(sm, 'currentSeason', None) if sm else None
    if cs is not None and getattr(cs, 'isComplete', False):
        seasonNumber = getattr(cs, 'seasonNumber', None)
        for row in reversed(getattr(player, 'seasonStatsArchive', None) or []):
            # Matched on season rather than taken off the end, so a player who missed
            # the year cannot serve an older season as if it were this one.
            if seasonNumber is None or row.get('season') == seasonNumber:
                return row, False
    return player.seasonStatsDict, True


def _awakenedPlayerIds() -> set:
    """Player ids currently AWAKENED, in one bulk query, for the blue name-glow.

    Every surface that lists players wants the same answer, and the glow is only
    honest if they all agree — a leader board that glows and a stats table that does
    not reads as a bug in whichever one the reader trusts less. Season-scoped, because
    awakening is a state a player is in NOW, not a career honour.

    Returns an empty set on any failure: a missing glow is a much smaller problem than
    a 500 on the stats page.
    """
    try:
        from database.connection import get_session as _gs
        from database.models import AnomalyState as _AS
        _sm = floosball_app.seasonManager if floosball_app else None
        _seasonNum = _sm.currentSeason.seasonNumber if _sm and _sm.currentSeason else 0
        _s = _gs()
        try:
            return {r.player_id for r in
                    _s.query(_AS.player_id).filter_by(season=_seasonNum, state='awakened').all()}
        finally:
            _s.close()
    except Exception:
        return set()


def _statsPlayerRow(player, blobs, games, fantasyPoints, wpa, perf, defPerf,
                    teamId, teamAbbr, teamColor, status, seasons=None,
                    awakened=False) -> Dict[str, Any]:
    """One row of the stats table, whatever season or scope produced it."""
    from api_response_builders import PlayerResponseBuilder
    position = player.position.name if hasattr(player.position, 'name') else str(player.position)
    rating = getattr(player, 'playerRating', 0) or 0
    return {
        'id': player.id,
        'name': player.name,
        'position': position,
        'defensivePosition': _DEF_SLOT_FOR.get(position),
        'teamId': teamId,
        'teamAbbr': teamAbbr,
        'teamColor': teamColor,
        'status': status,
        'playerRating': rating,
        'ratingStars': PlayerResponseBuilder.calculateStarRating(rating),
        'gamesPlayed': games,
        'seasonsPlayed': seasons,
        # Drives the blue name-glow, same as /api/stats/leaders.
        'awakened': awakened,
        'fantasyPoints': round(fantasyPoints or 0, 1),
        'passing': blobs.get('passing') or {},
        'rushing': blobs.get('rushing') or {},
        'receiving': blobs.get('receiving') or {},
        'kicking': blobs.get('kicking') or {},
        'defense': blobs.get('defense') or {},
        'returning': blobs.get('returning') or {},
        'impact': {
            # None rather than 0 wherever a reading was never taken — the table
            # prints a dash for None and a dash is honest. A 0 in a dense table
            # reads as "measured, and bad".
            'performanceRating': perf,
            'defensiveRating': defPerf,
            'wpa': round(wpa, 2) if wpa is not None else None,
        },
    }


def _playerStatus(player, playerManager) -> str:
    # The upcoming draft class has no team yet (its `team` is the string 'Upcoming
    # Rookie'), so it used to fall through to 'fa' and fill the Free agents list with
    # players nobody can sign (owner, 2026-11-02).
    if getattr(player, 'is_upcoming_rookie', False):
        return 'class'
    if getattr(player, 'is_prospect', False):
        return 'prospect'
    from floosball_player import PlayerServiceTime as _PST
    if getattr(player, 'serviceTime', None) == _PST.Retired:
        return 'retired'
    team = getattr(player, 'team', None)
    return 'active' if (team is not None and not isinstance(team, str)) else 'fa'


@app.get("/api/stats/players", response_model=Dict[str, Any])
async def get_stats_players(
    response: Response,
    season: str = Query(default="current"),
    per: str = Query(default="total"),
    position: str = Query(default="ALL"),
    status: str = Query(default="active"),
    search: str = Query(default=""),
    user: Optional[_User] = Depends(_getOptionalUser),
):
    """Every player's line for one season, or for a whole career.

    Sorting and paging are deliberately left to the client: the whole league is
    a few hundred rows, the page sorts on columns it already holds, and paging
    server-side would mean re-sorting there on every header click.
    """
    response.headers["Cache-Control"] = "no-store" if status == 'followed' else "public, max-age=60"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    positionFilter = (position or 'ALL').upper()
    if positionFilter not in _VALID_POSITIONS and positionFilter not in _DEFENSIVE_POSITIONS:
        raise HTTPException(status_code=400, detail=f"Unknown position {position}")
    if status not in _PLAYER_STATUSES:
        raise HTTPException(status_code=400, detail=f"Unknown status {status}")
    if status == 'followed' and user is None:
        raise HTTPException(status_code=401, detail="Sign in to view followed players")

    pm = floosball_app.playerManager
    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 1

    scopeIsCareer = (season or '').lower() == 'career'
    seasonNumber = currentSeason
    if not scopeIsCareer and season not in ('current', '', None):
        try:
            seasonNumber = int(season)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=f"Unknown season {season}")

    try:
        followedIds = set()
        if status == 'followed':
            from database.models import FollowedPlayer
            from database.connection import get_session as _gs
            _s = _gs()
            try:
                followedIds = {r[0] for r in _s.query(FollowedPlayer.player_id).filter_by(user_id=user.id).all()}
            finally:
                _s.close()

        # One lookup for the whole page, shared with /api/stats/leaders so the two
        # surfaces cannot disagree about who is glowing.
        awakenedIds = _awakenedPlayerIds()

        # Every player the page could show, across pools, deduped.
        pools = list(pm.activePlayers) + list(pm.freeAgents) + list(pm.retiredPlayers)
        byId = {}
        for p in pools:
            byId.setdefault(p.id, p)

        def matchesPosition(player) -> bool:
            if positionFilter == 'ALL':
                return True
            slot = player.position.name if hasattr(player.position, 'name') else str(player.position)
            if positionFilter in _DEFENSIVE_POSITIONS:
                return _DEF_SLOT_FOR.get(slot) == positionFilter
            return slot == positionFilter

        needle = (search or '').strip().lower()
        candidates = [p for p in byId.values() if matchesPosition(p)
                      and (not needle or needle in (p.name or '').lower())]

        # Facet counts answer "how many of THESE would each status show", so they
        # are computed after the position and search filters and before status.
        facets = {key: 0 for key in _PLAYER_STATUSES}
        for p in candidates:
            facets[{'prospect': 'prospects', 'retired': 'retired', 'class': 'class',
                    'active': 'active', 'fa': 'fa'}[_playerStatus(p, pm)]] += 1
            if p.id in followedIds:
                facets['followed'] += 1

        if status == 'followed':
            selected = [p for p in candidates if p.id in followedIds]
        else:
            wanted = {'active': 'active', 'fa': 'fa', 'prospects': 'prospect', 'class': 'class',
                      'retired': 'retired'}[status]
            selected = [p for p in candidates if _playerStatus(p, pm) == wanted]

        rows = []
        # ⚠️ "LIVE" MEANS STILL BEING PLAYED, NOT "the current season number". This read
        # `seasonNumber == currentSeason` alone, and the season number does not advance
        # until the NEXT season starts — so all through the offseason the page took the
        # in-memory branch below, where `_handlePlayerSeasonProgression` has already
        # archived every `seasonStatsDict` and reset it to blank. Reported as all season
        # player stats being cleared once the season ended.
        # The DB branch is the fix rather than a fallback: `savePlayerData()` runs
        # immediately BEFORE that reset, so `PlayerSeasonStats` already holds the finished
        # season in full — the page just never asked it.
        _smComplete = bool(getattr(getattr(sm, 'currentSeason', None), 'isComplete', False)) if sm else False
        liveSeason = (not scopeIsCareer and seasonNumber == currentSeason and not _smComplete)

        if liveSeason:
            # From memory: the only place a game in progress exists.
            for p in selected:
                team = getattr(p, 'team', None)
                hasTeam = team is not None and not isinstance(team, str)
                sd = p.seasonStatsDict or {}
                gd = p.gameStatsDict or {}
                blobs = {g: dict(sd.get(g) or {}) for g in _STAT_GROUPS}
                perf = getattr(p, 'seasonPerformanceRating', 0) or 0
                defPerf = getattr(p, 'seasonDefensivePerformanceRating', 0) or 0
                rows.append(_statsPlayerRow(
                    p, blobs, getattr(p, 'gamesPlayed', 0),
                    (sd.get('fantasyPoints', 0) or 0) + (gd.get('fantasyPoints', 0) or 0),
                    getattr(p, 'seasonWpa', None),
                    perf or None, defPerf or None,
                    team.id if hasTeam else None,
                    getattr(team, 'abbr', None) if hasTeam else None,
                    getattr(team, 'color', None) if hasTeam else None,
                    _playerStatus(p, pm),
                    seasons=getattr(p, 'seasonsPlayed', None),
                    awakened=p.id in awakenedIds,
                ))
        else:
            from database.connection import get_session as _gs
            from database.models import PlayerSeasonStats as _PSS, Team as _T
            _s = _gs()
            try:
                teamsById = {t.id: t for t in _s.query(_T).all()}
                query = _s.query(_PSS).filter(_PSS.player_id.in_(list(byId.keys())),
                                              _PSS.games_played > 0)
                if not scopeIsCareer:
                    query = query.filter(_PSS.season == seasonNumber)
                bySeasonRows: Dict[int, List[Any]] = {}
                for row in query.all():
                    bySeasonRows.setdefault(row.player_id, []).append(row)
            finally:
                _s.close()

            # ⚠️ ITERATE THE PLAYERS, NOT THE STAT ROWS. This looped over
            # `bySeasonRows` and intersected with the selection, so a player with no
            # `PlayerSeasonStats` row for the season — or one with `games_played == 0`,
            # which the query above filters out — was DROPPED from the page entirely
            # while still being counted in `facets`. The two numbers come from the same
            # `candidates` list and agree by construction, so the mismatch could only be
            # here.
            #
            # ⚠️ FREE AGENTS ARE EXACTLY THE POPULATION THAT HAS NO STAT ROW, which is why
            # this reads as an FA bug rather than a stats bug. An unsigned free agent
            # played no games, so they have nothing in the table. Reported from the live
            # page: the Free Agent chip said 56 and the footer said "Showing 41 of 41";
            # filtered to QB it said 4 and showed 1. Measured on a season-21 database, 29
            # teamless non-retired players and **0** with a qualifying stat row.
            #
            # ⚠️ The LIVE branch above never had this — it loops `selected` and emits a
            # row for everyone, empty stats included. This branch is the inconsistent one,
            # and it is the branch that runs all through the offseason (see `liveSeason`).
            for p in selected:
                statRows = bySeasonRows.get(p.id) or []
                if not statRows:
                    # On the page as a player, with an empty line — which is the honest
                    # rendering of someone who did not play, and what the live branch has
                    # always done.
                    rows.append(_statsPlayerRow(
                        p, {g: {} for g in _STAT_GROUPS}, 0, 0, None, None, None,
                        None, None, None,
                        _playerStatus(p, pm),
                        seasons=getattr(p, 'seasonsPlayed', None),
                        awakened=p.id in awakenedIds,
                    ))
                    continue
                statRows.sort(key=lambda r: r.season)
                blobList = [{
                    'passing': r.passing_stats or {}, 'rushing': r.rushing_stats or {},
                    'receiving': r.receiving_stats or {}, 'kicking': r.kicking_stats or {},
                    'defense': r.defense_stats or {}, 'returning': r.returning_stats or {},
                } for r in statRows]
                blobs = _sumStatBlobs(blobList) if len(blobList) > 1 else {
                    g: dict(blobList[0].get(g) or {}) for g in _STAT_GROUPS
                }
                games = sum(r.games_played or 0 for r in statRows)
                points = sum(r.fantasy_points or 0 for r in statRows)
                wpa = sum(r.wpa or 0.0 for r in statRows)
                # A career performance rating is an AVERAGE of the seasons that
                # have one — each is a percentile against its own season's pool,
                # so they do not add up to anything.
                rated = [r.performance_rating for r in statRows if r.performance_rating]
                defRated = [r.defensive_performance_rating for r in statRows if r.defensive_performance_rating]
                if scopeIsCareer and per == 'game':
                    blobs = _perGame(blobs, games)
                    points = points / games if games else 0
                last = statRows[-1]
                team = teamsById.get(last.team_id)
                rows.append(_statsPlayerRow(
                    # gamesPlayed always means games. Career mode shows a SEASONS
                    # column instead, and it reads `seasonsPlayed` — overloading
                    # one field to mean two things is how a column silently lies.
                    p, blobs, games,
                    points, wpa,
                    round(sum(rated) / len(rated)) if rated else None,
                    round(sum(defRated) / len(defRated)) if defRated else None,
                    last.team_id, getattr(team, 'abbr', None), getattr(team, 'color', None),
                    _playerStatus(p, pm),
                    seasons=len(statRows),
                    awakened=p.id in awakenedIds,
                ))

        return build_success_response({
            'rows': rows,
            'total': len(rows),
            'facets': facets,
            'season': 'career' if scopeIsCareer else seasonNumber,
            'currentSeason': currentSeason,
        })

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting player stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/stats/teams", response_model=Dict[str, Any])
async def get_stats_teams(
    response: Response,
    season: str = Query(default="current"),
    per: str = Query(default="game"),
):
    """Every club's offensive and defensive line for a season.

    ⚠️ A club's GIVEAWAYS and SACKS ALLOWED are the opponent's takeaways and
    sacks — the sim records a turnover against the defense that forced it, so
    the surrendering side only exists as a join back through the games table.
    Turnover margin needs both halves and cannot be read off one club's row.
    """
    response.headers["Cache-Control"] = "public, max-age=60"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 1
    seasonNumber = currentSeason
    if season not in ('current', '', None):
        try:
            seasonNumber = int(season)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=f"Unknown season {season}")

    try:
        from database.connection import get_session as _gs
        from database.models import TeamSeasonStats as _TSS, Team as _T, Game as _G
        _s = _gs()
        try:
            teams = {t.id: t for t in _s.query(_T).all()}
            statRows = _s.query(_TSS).filter(_TSS.season == seasonNumber).all()

            # The surrendered side of turnovers and sacks, per club.
            #
            # ⚠️ REGULAR SEASON ONLY. `team_season_stats` is regular-season, so a
            # join that swept up the playoffs too would subtract four games of
            # giveaways from twenty-eight games of takeaways and report a
            # turnover margin that belongs to neither.
            blank = {'turnovers': 0, 'sacksAllowed': 0, 'played': 0}
            given = {tid: dict(blank) for tid in teams}
            games = _s.query(_G).filter(_G.season == seasonNumber,
                                        _G.status == 'final',
                                        _G.is_playoff == False).all()  # noqa: E712
            for g in games:
                # A takeaway BY the home defense is a giveaway BY the away club.
                given.setdefault(g.away_team_id, dict(blank))
                given.setdefault(g.home_team_id, dict(blank))
                given[g.away_team_id]['turnovers'] += (g.home_ints or 0) + (g.home_fum_rec or 0)
                given[g.away_team_id]['sacksAllowed'] += (g.home_sacks or 0)
                given[g.away_team_id]['played'] += 1
                given[g.home_team_id]['turnovers'] += (g.away_ints or 0) + (g.away_fum_rec or 0)
                given[g.home_team_id]['sacksAllowed'] += (g.away_sacks or 0)
                given[g.home_team_id]['played'] += 1
        finally:
            _s.close()

        rows = []
        for row in statRows:
            team = teams.get(row.team_id)
            if team is None:
                continue
            offense = row.offense_stats or {}
            defense = row.defense_stats or {}
            surrendered = given.get(row.team_id, dict(blank))
            # Counted off the schedule, not wins+losses — the season row has no
            # ties column, so a drawn game would vanish from games played.
            played = surrendered['played'] or ((row.wins or 0) + (row.losses or 0))
            takeaways = (defense.get('ints', 0) or 0) + (defense.get('fumRec', 0) or 0)

            def rate(total, perGameValue):
                """The blob already carries per-game averages; totals are the raw sums."""
                return perGameValue if per == 'game' else total

            rows.append({
                'teamId': row.team_id,
                'name': f"{team.city} {team.name}".strip() if getattr(team, 'city', None) else team.name,
                'abbr': team.abbr,
                'color': team.color,
                'gamesPlayed': played,
                'wins': row.wins or 0,
                'losses': row.losses or 0,
                'offense': {
                    'pointsFor': row.points or 0,
                    'points': rate(row.points or 0, offense.get('avgPts', 0)),
                    'totalYards': rate(offense.get('totalYards', 0), offense.get('avgYards', 0)),
                    'passYards': rate(offense.get('passYards', 0), offense.get('avgPassYards', 0)),
                    'rushYards': rate(offense.get('runYards', 0), offense.get('avgRunYards', 0)),
                    'touchdowns': rate(offense.get('tds', 0), offense.get('avgTds', 0)),
                    'fieldGoals': rate(offense.get('fgs', 0), offense.get('avgFgs', 0)),
                    'turnovers': surrendered['turnovers'],
                    'sacksAllowed': surrendered['sacksAllowed'],
                },
                'defense': {
                    'pointsAgainst': row.points_allowed or 0,
                    'pointsAllowed': rate(row.points_allowed or 0, defense.get('avgPtsAlwd', 0)),
                    'yardsAllowed': rate(defense.get('totalYardsAlwd', 0), defense.get('avgYardsAlwd', 0)),
                    'passYardsAllowed': rate(defense.get('passYardsAlwd', 0), defense.get('avgPassYardsAlwd', 0)),
                    'rushYardsAllowed': rate(defense.get('runYardsAlwd', 0), defense.get('avgRunYardsAlwd', 0)),
                    'sacks': defense.get('sacks', 0),
                    'ints': defense.get('ints', 0),
                    'fumbleRecoveries': defense.get('fumRec', 0),
                    'takeaways': takeaways,
                    'turnoverMargin': takeaways - surrendered['turnovers'],
                },
                'differential': row.score_differential or 0,
            })

        return build_success_response({
            'rows': rows,
            'season': seasonNumber,
            'currentSeason': currentSeason,
        })

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting team stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))


_HOF_SCOPE_LABEL = {'career': 'Career', 'season': 'Season', 'game': 'Game'}
_HOF_SCOPE_ORDER = {'career': 0, 'season': 1, 'game': 2}


def _recordsHeldByPlayer(playerId, records, positiveKeys) -> List[str]:
    """League records this player currently holds, as scope-prefixed labels
    (e.g. 'Career Pass Yards'). Only positive records count (not INTs/fumbles).
    Records nest as records['players'][category][scope][key] -> {record, id, value}."""
    out = []
    players = (records or {}).get('players', {}) or {}
    for category, scopes in players.items():
        keys = (positiveKeys or {}).get(category, set())
        if not keys or not isinstance(scopes, dict):
            continue
        for scope, entries in scopes.items():
            if not isinstance(entries, dict):
                continue
            for key, entry in entries.items():
                if key not in keys or not isinstance(entry, dict):
                    continue
                if entry.get('id') == playerId and (entry.get('value') or 0) > 0:
                    label = entry.get('record') or key
                    out.append((_HOF_SCOPE_ORDER.get(scope, 9),
                                f"{_HOF_SCOPE_LABEL.get(scope, scope.title())} {label}"))
    out.sort()
    return [label for _, label in out]


def _hofInducteeDict(player, teamMgr, pm, records=None, positiveKeys=None, seasonsByPlayer=None) -> Dict[str, Any]:
    """Enriched Hall of Fame inductee: every team they earned an accolade with,
    awards, induction class, HoF credentials, and the league records they hold."""
    from api_response_builders import PlayerResponseBuilder
    from collections import Counter
    position = player.position.name if hasattr(player.position, 'name') else str(player.position)

    mvps = [a for a in (getattr(player, 'mvpAwards', None) or []) if isinstance(a, dict)]
    rings = [a for a in (getattr(player, 'leagueChampionships', None) or []) if isinstance(a, dict)]
    allPros = list(getattr(player, 'allProSeasons', None) or [])

    def _resolveTeam(abbr):
        return next((t for t in getattr(teamMgr, 'teams', []) if getattr(t, 'abbr', None) == abbr), None) if teamMgr else None

    # Every club where the player earned ANY accolade (MVP, ring, or All-Pro
    # entry that carries a team), ordered most-decorated first (tiebreak: most
    # recent). Award entries keep team abbr + color, which survives a retiree
    # losing team_id on reload, so journeymen show all their teams.
    awardTeamEntries = [a for a in (mvps + rings + [x for x in allPros if isinstance(x, dict)]) if a.get('team')]
    teams = []
    if awardTeamEntries:
        counts = Counter(a['team'] for a in awardTeamEntries)
        recent = {}
        for a in awardTeamEntries:
            recent[a['team']] = max(recent.get(a['team'], 0), a.get('Season') or 0)
        for abbr in sorted(counts, key=lambda t: (-counts[t], -recent[t])):
            color = next((a.get('teamColor') for a in awardTeamEntries if a['team'] == abbr and a.get('teamColor')), None)
            tobj = _resolveTeam(abbr)
            teams.append({'abbr': abbr, 'id': getattr(tobj, 'id', None),
                          'name': getattr(tobj, 'name', None) or abbr,
                          'color': color or getattr(tobj, 'color', None) or '#334155'})
    else:
        # Award-less inductee (records/longevity): show their last team if known.
        team = getattr(player, 'team', None)
        tobj = team if (team and not isinstance(team, str)) else None
        if tobj is None:
            nm = getattr(player, 'previousTeam', None) or (team if isinstance(team, str) else None)
            if nm and teamMgr:
                tobj = next((t for t in getattr(teamMgr, 'teams', []) if getattr(t, 'name', None) == nm), None)
        if tobj is not None:
            teams.append({'abbr': tobj.abbr, 'id': tobj.id, 'name': tobj.name, 'color': tobj.color or '#334155'})

    primary = teams[0] if teams else {'abbr': None, 'id': None,
                                       'name': getattr(player, 'previousTeam', None), 'color': '#334155'}

    try:
        pts, _breakdown = pm._computeHofPoints(player)
    except Exception:
        pts = 0

    # Actual seasons played = number of seasons with stats (the stored
    # seasons_played overcounts by one — it includes the season the player
    # retired in, which has no stat line).
    seasonsPlayed = (seasonsByPlayer or {}).get(player.id) or getattr(player, 'seasonsPlayed', 0)

    # Season lists normalized to ints: legacy data mixes bare ints with
    # {'Season': n, ...} dicts in the same list (esp. all_pro_seasons).
    def _seasonNum(x):
        return x.get('Season') if isinstance(x, dict) else x
    mvpSeasonNums = sorted(s for s in (_seasonNum(a) for a in mvps) if isinstance(s, int))
    ringSeasonNums = sorted(s for s in (_seasonNum(a) for a in rings) if isinstance(s, int))
    allProSeasonNums = sorted(s for s in (_seasonNum(a) for a in allPros) if isinstance(s, int))

    return {
        'id': player.id, 'name': player.name, 'position': position,
        'teams': teams,
        'teamId': primary['id'], 'teamAbbr': primary['abbr'],
        'teamColor': primary['color'], 'teamName': primary['name'],
        'playerRating': player.playerRating,
        'ratingStars': PlayerResponseBuilder.calculateStarRating(player.playerRating),
        'seasonsPlayed': seasonsPlayed,
        'hofSeason': getattr(player, 'hof_season', None),
        'hofPoints': pts,
        'awards': {
            'mvps': len(mvps), 'championships': len(rings), 'allPros': len(allPros),
            'mvpSeasons': mvpSeasonNums,
            'championshipSeasons': ringSeasonNums,
            'allProSeasons': allProSeasonNums,
        },
        'recordsHeld': _recordsHeldByPlayer(player.id, records, positiveKeys),
    }


@app.get("/api/league-archive")
def get_league_archive():
    """Completed seasons from previous incarnations of the league.

    The only history that survives a fresh start. Everything else is dropped and its ids
    restart from 1 — see docs/FRESH_START_HISTORY_PLAN.md for why preserving the ORIGINAL
    tables would reattach history to unrelated players rather than save it.

    Newest era first, newest season first within an era. Empty until
    tools_archive_seasons.py has been run against a league that is about to be reset.
    """
    from database.connection import get_session
    from database.models import LeagueArchive
    import json as _json

    session = get_session()
    try:
        rows = (session.query(LeagueArchive)
                .order_by(LeagueArchive.era.desc(), LeagueArchive.season.desc()).all())
        eras: Dict[int, Dict[str, Any]] = {}
        for r in rows:
            era = eras.setdefault(r.era, {"era": r.era, "label": r.era_label, "seasons": []})
            try:
                leagues = _json.loads(r.league_champions) if r.league_champions else []
            except Exception:
                leagues = []
            era["seasons"].append({
                "season": r.season,
                "champion": r.champion,
                "leagueChampions": leagues,
                "mvp": r.mvp,
            })
        out = list(eras.values())
        for e in out:
            e["seasonCount"] = len(e["seasons"])
        return build_success_response({"eras": out})
    finally:
        session.close()


@app.get("/api/hall-of-fame", response_model=Dict[str, Any])
async def get_hall_of_fame(response: Response):
    """Enriched Hall of Fame inductees for the plaque gallery — each with every
    team they earned an accolade with, their awards, induction class, HoF
    credentials, and the league records they hold. Sorted newest induction class
    first (null class last), then by credentials. The client groups by `hofSeason`."""
    response.headers["Cache-Control"] = "public, max-age=120"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    try:
        pm = floosball_app.playerManager
        teamMgr = getattr(floosball_app, 'teamManager', None)

        # League records (once) for the records-held line.
        records = None
        try:
            rm = pm.serviceContainer.getService('records_manager')
            records = rm.getRecords() if rm else None
        except Exception:
            records = None
        positiveKeys = getattr(pm, '_HOF_POSITIVE_RECORD_KEYS', {})

        # Actual seasons played per inductee = count of season stat rows in which
        # they actually appeared (games_played > 0). This excludes the empty
        # season row the sim persists for a player the year they retire, which
        # otherwise overcounts seasons by one.
        seasonsByPlayer = {}
        try:
            from database.connection import get_session
            from database.models import PlayerSeasonStats as _DBPSS
            from sqlalchemy import func as _func
            ids = [p.id for p in pm.hallOfFame]
            if ids:
                s = get_session()
                rows = (s.query(_DBPSS.player_id, _func.count(_DBPSS.season))
                        .filter(_DBPSS.player_id.in_(ids), _DBPSS.games_played > 0)
                        .group_by(_DBPSS.player_id).all())
                seasonsByPlayer = {pid: cnt for pid, cnt in rows}
                s.close()
        except Exception:
            seasonsByPlayer = {}

        inductees = [_hofInducteeDict(p, teamMgr, pm, records, positiveKeys, seasonsByPlayer)
                     for p in pm.hallOfFame]
        inductees.sort(key=lambda d: (
            d['hofSeason'] is None, -(d['hofSeason'] or 0), -d['hofPoints'], -d['playerRating']))
        return build_success_response({'inductees': inductees, 'count': len(inductees)})
    except Exception as e:
        logger.error(f"Error getting hall of fame: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/stats/mvp-rankings", response_model=Dict[str, Any])
async def get_mvp_rankings(
    response: Response,
    limit: int = Query(default=10, ge=1, le=50),
):
    """Get MVP race rankings — players ranked by z-score across all positions"""
    response.headers["Cache-Control"] = "public, max-age=120"
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    try:
        rankings = floosball_app.playerManager.getMvpRankings(limit=limit)
        return build_success_response({'rankings': rankings})
    except Exception as e:
        logger.error(f"Error getting MVP rankings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# REST API - WEBSOCKET INFO
# ============================================================================

@app.get("/api/ws/stats", response_model=Dict[str, Any])
async def get_websocket_stats():
    """
    Get WebSocket connection statistics
    
    Returns:
        Active connections, channels, and usage info
    """
    stats = ws_manager.get_stats()
    return build_success_response(stats)


# ============================================================================
# ADMIN ENDPOINTS
# ============================================================================

from api.auth import getAdminUser as _getAdminUser
from database.models import User as _AdminUser

def _checkAdminAuth(
    adminUser: Optional[_AdminUser] = Depends(_getAdminUser),
    x_admin_password: Optional[str] = Header(default=None),
) -> None:
    """Authorize admin access via admin-user JWT OR legacy password.

    Checks:
    1. If Authorization header has a valid JWT for a user with is_admin=True, allow.
    2. If X-Admin-Password header matches config adminPassword, allow.
    3. Raise 403.
    """
    if adminUser is not None:
        return
    try:
        from config_manager import get_config
        cfg = get_config()
        expected = cfg.get("adminPassword", "")
    except Exception:
        expected = ""
    if expected and x_admin_password == expected:
        return
    raise HTTPException(status_code=403, detail="Forbidden")


def _acceptNamesIntoPool(pm, names: list, source: str = "admin") -> dict:
    """Vet a batch of names and add the survivors to the unused-name pool.

    Shared by the direct admin add and the approval of a Discord submission, so a name
    that arrives via the bot goes through exactly the same checks as one typed into the
    admin box. Rejects anything already attached to a live player or coach, and dedupes
    within the batch. Returns the accepted list plus what was skipped and why.
    """
    seen: set = set()
    deduped: list = []
    duplicatesInBatch: list = []
    for n in names:
        if not isinstance(n, str):
            continue
        n = n.strip()
        if not n:
            continue
        if n in seen:
            duplicatesInBatch.append(n)
            continue
        seen.add(n)
        deduped.append(n)

    # ⚠️ ONE FORM OF A LINEAGE AT A TIME (see `connection._normalizeNamePool`): a name
    # whose base form is already pooled, held, or worn by a live player or coach would
    # fork that lineage, so it is refused here rather than cleaned up at the next boot.
    from name_similarity import normalizeName
    pooled = {normalizeName(x) for x in (getattr(pm, 'unusedNames', None) or [])}
    pooled |= {normalizeName(x[0]) for x in (getattr(pm, 'pendingNames', None) or [])}
    live = {normalizeName(x) for x, source in _leagueNames(pm) if source in ('player', 'coach')}

    rejectedInUse: list = []
    rejectedInPool: list = []
    accepted: list = []
    for n in deduped:
        norm = normalizeName(n)
        if norm in pooled:
            rejectedInPool.append(n)
        elif (hasattr(pm, 'isNameInUse') and pm.isNameInUse(n)) or norm in live:
            rejectedInUse.append(n)
        else:
            accepted.append(n)
            pooled.add(norm)

    if accepted:
        pm.unusedNames.extend(accepted)
        if getattr(pm, 'name_repo', None):
            pm.name_repo.add_names_batch(accepted)
            pm.db_session.commit()
        _recordCuratedNames(pm, accepted, source)

    return {"accepted": accepted, "rejectedInUse": rejectedInUse,
            "rejectedInPool": rejectedInPool, "duplicatesInBatch": duplicatesInBatch}


def _leagueNames(pm, includeSuggested: bool = False) -> list:
    """Every name a new one could collide with, as (name, source): the unused pool
    ('pool'), names serving their reuse hold ('held'), players on a roster or in free
    agency ('player'), retired players ('retired'), coaches ('coach'), and optionally
    Discord suggestions awaiting review ('suggested')."""
    out = [(n, 'pool') for n in (getattr(pm, 'unusedNames', None) or [])]
    out += [(n[0], 'held') for n in (getattr(pm, 'pendingNames', None) or [])]
    from database.connection import get_session
    from database.models import Player as DBPlayer, Coach as DBCoach, NameSubmission
    session = get_session()
    try:
        for name, serviceTime in session.query(DBPlayer.name, DBPlayer.service_time).all():
            out.append((name, 'retired' if serviceTime == 'Retired' else 'player'))
        out += [(r[0], 'coach') for r in session.query(DBCoach.name).all()]
        if includeSuggested:
            out += [(r[0], 'suggested') for r in session.query(NameSubmission.name)
                    .filter(NameSubmission.status == 'pending').all()]
    except Exception as e:
        logger.warning(f"Could not read league names: {e}")
    finally:
        session.close()
    return out


def _nameCheck(pm, index, name: str, batchPeers=()) -> dict:
    """How a candidate name sits against the league: 'blocked' (adding it would be
    refused: same name or lineage as one pooled, held, or worn by a live player or coach),
    'similar' (close to an existing name), or 'clear'."""
    from name_similarity import NameIndex
    matches = index.similarTo(name)
    peers = [p for p in batchPeers if p != name]
    if peers:
        matches = sorted(matches + NameIndex([(p, 'batch') for p in peers]).similarTo(name),
                         key=lambda m: (-m['score'], m['name']))[:5]
    blocked = any(m['sameLineage'] and m['source'] in ('pool', 'held', 'player', 'coach')
                  for m in matches)
    if not blocked and hasattr(pm, 'isNameInUse') and pm.isNameInUse(name):
        blocked = True
    status = 'blocked' if blocked else ('similar' if matches else 'clear')
    return {"name": name, "status": status, "matches": matches}


def _recordCuratedNames(pm, names: list, source: str = "admin") -> None:
    """Keep a PERMANENT copy of an approved name, separate from the usable pool.

    `unused_names` is a working set: a name leaves it the moment it is drawn onto a player,
    and after that the only copy is the player row — which every fresh start drops. Config
    names survive because `_seedUnusedNames` re-merges config.json on boot; names added
    after the seed had nothing equivalent, so 16 fan-submitted names on the prod snapshot
    existed in exactly one place and would have gone silently.

    ⚠️ Writing them back to config.json instead does NOT work in prod. config.json is read
    from a relative path, so the container copy is `/app/config.json` and only `/data` is a
    volume — the write would survive until the next deploy and then vanish, which is worse
    than no fix because it looks like one.

    Best-effort: never let bookkeeping fail the actual add.
    """
    try:
        from database.models import CuratedName
        session = getattr(pm, 'db_session', None)
        if session is None:
            return
        existing = {r[0] for r in session.query(CuratedName.name).all()}
        fresh = [n for n in names if n not in existing]
        for n in fresh:
            session.add(CuratedName(name=n, source=source))
        if fresh:
            session.commit()
    except Exception as e:
        logger.warning(f"Could not record curated names: {e}")


@app.post("/api/admin/names")
async def admin_add_names(payload: Dict[str, Any], _auth: None = Depends(_checkAdminAuth)):
    """Add names to the unused player name pool.

    Filters out names already in use by an active player or coach (and any
    duplicates within the submitted batch) so unused_names can't shadow a
    live entity. Returns the accepted count plus rejected lists so the
    admin sees what was skipped and why.
    """
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    names = payload.get("names", [])
    if not isinstance(names, list) or not names:
        raise HTTPException(status_code=400, detail="'names' must be a non-empty list of strings")
    if len(names) > 500:
        raise HTTPException(status_code=400, detail="Too many names; maximum 500 per request")

    pm = floosball_app.playerManager
    result = _acceptNamesIntoPool(pm, names)

    return {
        "added": len(result["accepted"]),
        "total": len(pm.unusedNames),
        "rejectedInUse": result["rejectedInUse"],
        "rejectedInPool": result["rejectedInPool"],
        "duplicatesInBatch": result["duplicatesInBatch"],
    }


@app.get("/api/admin/names/pool")
async def admin_name_pool(_auth: None = Depends(_checkAdminAuth)):
    """The unused name pool, alphabetical, plus the names serving their reuse hold."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    pm = floosball_app.playerManager
    names = sorted(set(pm.unusedNames or []), key=str.lower)
    held = sorted(({"name": n, "availableSeason": season}
                   for n, season in (getattr(pm, 'pendingNames', None) or [])),
                  key=lambda h: h["name"].lower())
    return {"names": names, "total": len(names), "held": held}


@app.post("/api/admin/names/check")
async def admin_check_names(payload: Dict[str, Any], _auth: None = Depends(_checkAdminAuth)):
    """Before adding names: for each, the existing names it reads too close to
    (`name_similarity`), across the pool, held names, players, retirees, coaches, pending
    Discord suggestions and the rest of the batch. Adds nothing."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    names = payload.get("names", [])
    if not isinstance(names, list) or not names:
        raise HTTPException(400, "'names' must be a non-empty list of strings")
    if len(names) > 500:
        raise HTTPException(400, "Too many names; maximum 500 per request")
    from name_similarity import NameIndex
    names = list(dict.fromkeys(' '.join(n.split()) for n in names
                               if isinstance(n, str) and n.strip()))
    pm = floosball_app.playerManager
    index = NameIndex(_leagueNames(pm, includeSuggested=True))
    return {"results": [_nameCheck(pm, index, n, names) for n in names]}


@app.get("/api/app-settings")
async def get_app_settings():
    """Public — returns runtime-editable settings (feedback URL/visibility,
    survey URL). Frontend fetches on mount to render the footer + survey
    modal correctly without a redeploy."""
    from database.connection import get_session
    from database.models import AppSetting
    session = get_session()
    try:
        rows = session.query(AppSetting).all()
        settings = {row.key: row.value for row in rows}
        # Coerce booleans for keys we know are boolean (anomaly_intensity stays a string).
        for boolKey in ('feedback_visible', 'survey_visible',
                        'anomalies_enabled', 'criticality_enabled', 'awakened_powers_enabled',
                        'trading_enabled', 'physical_resolver_enabled'):
            if boolKey in settings:
                settings[boolKey] = str(settings[boolKey]).lower() == 'true'
        # Surface the awakened-charge dials at their EFFECTIVE value (an admin-set app_setting if present,
        # otherwise the tuned constant) so the admin form mirrors what the sim actually uses — no hardcoded
        # copy on the frontend to drift out of sync when these constants are retuned.
        from constants import AWAKENED_INVOLVE_PER_GAME, AWAKENED_DEF_FIRE_CHANCE
        for key, default in (
            ('awakened_involve_qb', AWAKENED_INVOLVE_PER_GAME['QB']),
            ('awakened_involve_rb', AWAKENED_INVOLVE_PER_GAME['RB']),
            ('awakened_involve_wr', AWAKENED_INVOLVE_PER_GAME['WR']),
            ('awakened_involve_te', AWAKENED_INVOLVE_PER_GAME['TE']),
            ('awakened_involve_k', AWAKENED_INVOLVE_PER_GAME['K']),
            ('awakened_def_fire_chance', AWAKENED_DEF_FIRE_CHANCE),
        ):
            settings.setdefault(key, default)
        # ⚠️ NOT SEEDED INTO app_settings. An ABSENT row means "use the constant", which is
        # what lets a deploy change the default; seeding one would freeze whatever value
        # happened to be live at the moment the row was written.
        from constants import TRADING_ENABLED as _tradingDefault
        settings.setdefault('trading_enabled', bool(_tradingDefault))
        # same convention: absent means the constant (`constants.physicalResolverEnabled`, read at each kickoff)
        from constants import PHYSICAL_RESOLVER_ENABLED as _physicalDefault
        settings.setdefault('physical_resolver_enabled', bool(_physicalDefault))
        # Same rule (an absent row means the constant), read through the one function the
        # sim uses so the admin toggle shows exactly what is in force.
        from constants import ruleVotesEnabled
        settings['rule_votes_enabled'] = ruleVotesEnabled(session)
        return settings
    finally:
        session.close()


@app.put("/api/admin/app-settings")
async def admin_update_app_settings(payload: Dict[str, Any], _auth: None = Depends(_checkAdminAuth)):
    """Admin — bulk update app settings. Pass any subset of keys; only those
    keys are updated. Booleans are coerced to lowercase strings on the way in."""
    from database.connection import get_session
    from database.models import AppSetting
    if not isinstance(payload, dict) or not payload:
        raise HTTPException(status_code=400, detail="payload must be a non-empty object")
    allowed = {'feedback_url', 'feedback_visible', 'survey_url', 'survey_visible', 'survey_text',
               'halftime_show_url', 'halftime_show_pause_seconds',
               'anomalies_enabled', 'criticality_enabled', 'awakened_powers_enabled', 'anomaly_intensity',
               'trading_enabled', 'physical_resolver_enabled', 'rule_votes_enabled',
               'awakened_involve_qb', 'awakened_involve_rb', 'awakened_involve_wr', 'awakened_involve_te',
               'awakened_involve_k', 'awakened_def_fire_chance'}
    session = get_session()
    try:
        updated = []
        for key, value in payload.items():
            if key not in allowed:
                continue
            if isinstance(value, bool):
                value = 'true' if value else 'false'
            elif value is None:
                value = ''
            else:
                value = str(value)
            row = session.query(AppSetting).filter_by(key=key).first()
            if row is None:
                row = AppSetting(key=key, value=value)
                session.add(row)
            else:
                row.value = value
                row.updated_at = datetime.utcnow()
            updated.append(key)
        session.commit()
        return {"updated": updated}
    finally:
        session.close()


def _seasonRolloverStatus() -> Dict[str, Any]:
    """Where the league is in its yearly cycle, for the admin's early rollover.

    `phase`:
      - `season`: the current season has already rolled over (cards minted, shop open),
        whether or not its games have started. Nothing to roll over.
      - `offseason`: the offseason is still running. A rollover request is held and
        happens the moment the offseason finishes.
      - `waiting`: the offseason is done and the league is waiting for the usual
        rollover time. A request rolls it over at the next poll (about 30 seconds).
    """
    from managers.timingManager import TimingManager
    phase, mode, requested, seasonNumber = 'season', None, False, None
    if floosball_app is not None:
        try:
            simState = floosball_app._loadSimulationState() or {}
            seasonsPlayed = floosball_app.serviceContainer.getService('game_state').getState('seasonsPlayed', 0)
            current = getattr(floosball_app.seasonManager, 'currentSeason', None)
            mode = floosball_app.getTimingMode()
            requested = bool(getattr(floosball_app.seasonManager.timingManager, 'rolloverRequested', False))
            seasonNumber = getattr(current, 'seasonNumber', None)
            if simState.get('in_offseason'):
                phase = 'offseason'
            elif current is None or current.seasonNumber <= seasonsPlayed:
                phase = 'waiting'
        except Exception as e:
            logger.warning(f"Season rollover status: could not read the sim state: {e}")
    return {
        'phase': phase,
        'seasonNumber': seasonNumber,
        'timingMode': mode,
        'rolloverRequested': requested and phase != 'season',
        # When the next season would roll over on its own (scheduled mode).
        'usualRollover': TimingManager._nextSeasonAnchorUtc().isoformat() + 'Z',
    }


class _AdminRuleRequest(BaseModel):
    key: str
    value: Optional[Any] = None
    preset: Optional[str] = None


def _adminRulesPayload() -> Dict[str, Any]:
    import rule_admin
    from constants import ruleVotesEnabled
    sm = floosball_app.seasonManager if floosball_app else None
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else None
    return {
        "season": season,
        "rules": rule_admin.describeRules(_liveGameRules()),
        "ruleVotesEnabled": ruleVotesEnabled(),
        "gamesLive": _gamesLive(),
    }


def _gamesLive() -> bool:
    """A game is being played right now. Every game holds a reference to the season's
    shared ruleset, so a change now would land mid-game."""
    sm = floosball_app.seasonManager if floosball_app else None
    games = (sm.currentSeason.activeGames if sm and sm.currentSeason else None) or []
    return any(getattr(g, 'status', None) == FloosGame.GameStatus.Active for g in games)


@app.get("/api/admin/team-plans")
def admin_team_plans(season: Optional[int] = None, step: Optional[str] = None,
                     team: Optional[int] = None, _auth: None = Depends(_checkAdminAuth)):
    """Admin: each team's saved roster plan (docs/TEAM_PLAN.md, `TeamPlanSnapshot`), the
    latest saved step by default. For viewing; no decision reads it."""
    from sqlalchemy import func
    from database.connection import get_session
    from database.models import TeamPlanSnapshot, Team as _TeamRow
    session = get_session()
    try:
        q = session.query(TeamPlanSnapshot)
        if season is None:
            season = session.query(func.max(TeamPlanSnapshot.season)).scalar()
        if season is None:
            return build_success_response({'season': None, 'step': None, 'steps': [], 'teams': []})
        q = q.filter(TeamPlanSnapshot.season == season)
        steps = [r[0] for r in session.query(TeamPlanSnapshot.step)
                 .filter(TeamPlanSnapshot.season == season)
                 .group_by(TeamPlanSnapshot.step)
                 .order_by(func.max(TeamPlanSnapshot.created_at)).all()]
        if step is None and steps:
            step = steps[-1]
        q = q.filter(TeamPlanSnapshot.step == step)
        if team is not None:
            q = q.filter(TeamPlanSnapshot.team_id == team)
        names = {t.id: (t.name, getattr(t, 'abbr', None)) for t in session.query(_TeamRow).all()}
        rows = [{'teamId': r.team_id, 'team': names.get(r.team_id, (None,))[0],
                 'abbr': names.get(r.team_id, (None, None))[1], 'plan': r.plan_json,
                 'savedAt': _utcIso(r.created_at)} for r in q.order_by(TeamPlanSnapshot.team_id).all()]
        return build_success_response({'season': season, 'step': step, 'steps': steps, 'teams': rows})
    finally:
        session.close()


@app.get("/api/admin/rules")
def admin_get_rules(_auth: None = Depends(_checkAdminAuth)):
    """Admin: the league's rule slate (the Rulebook's rules), live value against standard."""
    return build_success_response(_adminRulesPayload())


@app.put("/api/admin/rules")
def admin_set_rule(req: _AdminRuleRequest, _auth: None = Depends(_checkAdminAuth)):
    """Admin: set one rule (scalar `value`, or `preset` for Game Format / Drive Clock).
    Setting a rule to standard reverts it. Refused while a game is being played. Lasts
    until the next season starts, like a voted rule; publishes no news."""
    import rule_admin
    if _gamesLive():
        raise HTTPException(409, "Games are being played. Change rules between slates.")
    try:
        touched = rule_admin.setRule(_liveGameRules(), req.key, value=req.value, preset=req.preset)
    except ValueError as e:
        raise HTTPException(400, str(e))
    logger.info(f"Admin rule change: {req.key} -> {req.preset if req.preset is not None else req.value!r} "
                f"(fields {touched})")
    return build_success_response({**_adminRulesPayload(), "touched": touched})


@app.post("/api/admin/rules/reset")
def admin_reset_rules(_auth: None = Depends(_checkAdminAuth)):
    """Admin: every rule back to standard. Refused while a game is being played."""
    import rule_admin
    if _gamesLive():
        raise HTTPException(409, "Games are being played. Change rules between slates.")
    reverted = rule_admin.resetAllRules(_liveGameRules())
    logger.info(f"Admin rule reset: reverted {reverted}")
    return build_success_response({**_adminRulesPayload(), "touched": reverted})


@app.get("/api/admin/season-rollover")
async def admin_get_season_rollover(_auth: None = Depends(_checkAdminAuth)):
    """Admin: whether the next season can be rolled over early, and if it has been asked."""
    return _seasonRolloverStatus()


@app.post("/api/admin/season-rollover")
async def admin_request_season_rollover(_auth: None = Depends(_checkAdminAuth)):
    """Admin: roll the next season over now instead of at the usual time.

    Rolling over is what creates the season: card templates mint, the shop sells packs
    and singles again, lineups and pick-em open for week 1. Games still start at the
    usual time (the season's schedule is anchored exactly as it would have been). If the
    offseason is still running, the rollover happens as soon as it finishes.
    """
    status = _seasonRolloverStatus()
    if status['phase'] == 'season':
        raise HTTPException(status_code=409, detail="The current season has already rolled over")
    floosball_app.seasonManager.timingManager.rolloverRequested = True
    logger.info(f"Admin requested an early season rollover (phase: {status['phase']})")
    return _seasonRolloverStatus()


@app.delete("/api/admin/season-rollover")
async def admin_cancel_season_rollover(_auth: None = Depends(_checkAdminAuth)):
    """Admin: cancel a rollover request that has not happened yet."""
    if floosball_app is not None:
        floosball_app.seasonManager.timingManager.rolloverRequested = False
    return _seasonRolloverStatus()


@app.post("/api/admin/personality/reload")
async def admin_reload_personality_templates(_auth: None = Depends(_checkAdminAuth)):
    """Hot-reload personality content from disk:
      - vibe_reactions.yaml
      - quirk_reactions.yaml
      - player_flavor.yaml

    Use after uploading new template files (e.g. via `fly ssh sftp`) to apply
    changes without restarting the app. Clears the shuffled-deck cache so the
    next reaction draw uses the updated pools.
    """
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    floosball_app.personalityManager.reloadTemplates()
    eng = floosball_app.personalityManager.engine
    return {
        "ok": True,
        "personalities": len(eng.personalities),
        "quirks": len(eng.quirks),
        "hometowns": len((eng.flavor or {}).get('hometowns', []) or []),
        "favoriteCategories": len(((eng.flavor or {}).get('favorites') or {}).keys()),
    }


@app.post("/api/admin/players")
async def admin_create_player(payload: Dict[str, Any], _auth: None = Depends(_checkAdminAuth)):
    """Create a player and add them to the free agent pool for next season"""

    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    from random import randint
    import floosball_player as FloosPlayer

    TIER_SEEDS = {
        "S": (93, 100), "A": (87, 92), "B": (77, 86),
        "C": (69, 76),  "D": (50, 68),
    }
    tier = payload.get("tier", "random").upper()
    seedRange = TIER_SEEDS.get(tier)  # None → fully random

    posMap = {
        "QB": FloosPlayer.Position.QB, "RB": FloosPlayer.Position.RB,
        "WR": FloosPlayer.Position.WR, "TE": FloosPlayer.Position.TE,
        "K":  FloosPlayer.Position.K,
    }
    pos = posMap.get(payload.get("position", "QB").upper())
    if not pos:
        raise HTTPException(status_code=400, detail=f"Unknown position: {payload.get('position')}")

    pm = floosball_app.playerManager
    created = []
    for _ in range(min(int(payload.get("count", 1)), 10)):
        physSeed   = randint(*seedRange) if seedRange else None
        mentalSeed = randint(70, 95)     if seedRange else None
        player = pm.createPlayer(pos, physSeed, mentalSeed)
        if player:
            pm.freeAgents.append(player)
            created.append({
                "name": player.name,
                "position": pos.name,
                "rating": round(player.playerRating, 1),
                "tier": player.playerTier.name,
            })
    return {"created": created, "unusedNamesRemaining": len(pm.unusedNames)}


@app.get("/api/beta/access-mode")
async def get_beta_access_mode():
    """Public endpoint — returns the current access mode (request or waitlist)."""
    try:
        from config_manager import get_config
        mode = get_config().get("accessMode", "request")
    except Exception:
        mode = "request"
    return {"mode": mode}


@app.post("/api/beta/request-access")
async def request_beta_access(payload: Dict[str, Any]):
    """Public endpoint — submit a request to join the closed beta."""
    import re
    email = (payload.get("email") or "").lower().strip()
    if not email or not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
        raise HTTPException(status_code=400, detail="Valid email required")

    from database.connection import get_session
    from database.models import BetaAllowlist, BetaAccessRequest

    session = get_session()
    try:
        # Already on allowlist
        if session.query(BetaAllowlist).filter_by(email=email).first():
            return {"status": "already_approved", "message": "This email already has access."}

        # Already requested
        existing = session.query(BetaAccessRequest).filter_by(email=email).first()
        if existing:
            return {"status": existing.status, "message": "Access request already submitted."}

        request = BetaAccessRequest(email=email)
        session.add(request)
        session.commit()
        logger.info(f"Beta access request from {email}")
        return {"status": "pending", "message": "Request submitted."}
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


@app.get("/api/admin/users")
def admin_list_users(q: Optional[str] = Query(default=None),
                     sort: Optional[str] = Query(default=None),
                     filter: Optional[str] = Query(default=None),
                     _auth: None = Depends(_checkAdminAuth)):
    """List registered users, optionally filtered by search query."""

    from database.connection import get_session
    from database.models import User, UserCurrency, Team

    session = get_session()
    try:
        query = session.query(User)
        if q and q.strip():
            term = f"%{q.strip().lower()}%"
            query = query.filter(
                (User.email.ilike(term)) | (User.username.ilike(term))
            )
        # Status filter
        if filter == 'active':
            query = query.filter(User.has_completed_onboarding == True, User.is_active == True)
        elif filter == 'pending':
            query = query.filter(User.has_completed_onboarding == False, User.is_active == True)
        elif filter == 'inactive':
            query = query.filter(User.is_active == False)

        # Sort order
        if sort == 'last_login':
            query = query.order_by(User.last_login_at.desc().nullslast())
        elif sort == 'username':
            query = query.order_by(User.username.asc().nullslast())
        elif sort == 'oldest':
            query = query.order_by(User.created_at.asc())
        else:
            query = query.order_by(User.created_at.desc())

        users = query.limit(200).all()

        # Batch-load currencies and favorite teams
        userIds = [u.id for u in users]
        currencies = {c.user_id: c for c in session.query(UserCurrency).filter(UserCurrency.user_id.in_(userIds)).all()} if userIds else {}
        teamIds = {u.favorite_team_id for u in users if u.favorite_team_id}
        teams = {t.id: t for t in session.query(Team).filter(Team.id.in_(teamIds)).all()} if teamIds else {}

        result = []
        for u in users:
            currency = currencies.get(u.id)
            favTeam = teams.get(u.favorite_team_id) if u.favorite_team_id else None
            result.append({
                "id": u.id,
                "email": u.email,
                "username": u.username,
                "floobits": currency.balance if currency else 0,
                "lifetimeEarned": currency.lifetime_earned if currency else 0,
                "lifetimeSpent": currency.lifetime_spent if currency else 0,
                "favoriteTeam": f"{favTeam.city} {favTeam.name}" if favTeam else None,
                "favoriteTeamId": u.favorite_team_id,
                "onboarded": u.has_completed_onboarding,
                "createdAt": u.created_at.isoformat() + 'Z' if u.created_at else None,
                "isActive": u.is_active,
                "lastLoginAt": u.last_login_at.isoformat() + 'Z' if u.last_login_at else None,
                "isAdmin": getattr(u, 'is_admin', False),
            })
        return build_success_response({"users": result, "total": len(result)})
    finally:
        session.close()


@app.post("/api/admin/users/send-onboarding-reminders")
def admin_send_onboarding_reminders(_auth: None = Depends(_checkAdminAuth)):
    """Send reminder emails to users who haven't completed onboarding."""

    from database.connection import get_session
    from database.models import User
    from managers.emailManager import sendOnboardingReminderEmail

    session = get_session()
    try:
        pendingUsers = session.query(User).filter(
            User.has_completed_onboarding == False,
            User.is_active == True,
            User.email.isnot(None),
        ).all()

        import time
        sent = 0
        failed = 0
        for u in pendingUsers:
            if u.email and u.email.strip():
                if sendOnboardingReminderEmail(u.email.strip()):
                    sent += 1
                else:
                    failed += 1
                # Rate limit: max ~4 per second to stay under provider limits
                time.sleep(0.3)

        logger.info(f"Onboarding reminders: {sent} sent, {failed} failed, {len(pendingUsers)} total pending")
        return build_success_response({
            "sent": sent,
            "failed": failed,
            "totalPending": len(pendingUsers),
        })
    finally:
        session.close()


@app.get("/api/admin/card-options")
def admin_card_options(_auth: None = Depends(_checkAdminAuth)):
    """Return available editions, effects, and classifications for the card grant tool."""

    from managers.cardEffects import (
        SHARED_EFFECT_POOL, POSITION_EXCLUSIVE_POOLS,
        EFFECT_DISPLAY_NAMES, EFFECT_CATEGORY, EFFECT_EDITION_TIER,
        effectValidPositions,
    )
    from managers.cardManager import EDITION_ORDER
    editions = list(EDITION_ORDER)
    # Build effects grouped by category from the shared + exclusive pools
    effects = {}
    allEffects = list(SHARED_EFFECT_POOL)
    for posPool in POSITION_EXCLUSIVE_POOLS.values():
        allEffects.extend(posPool)
    seen = set()
    for name in allEffects:
        if name in seen:
            continue
        seen.add(name)
        cat = EFFECT_CATEGORY.get(name, "flat_fp")
        if cat not in effects:
            effects[cat] = []
        # A shared effect reports all five positions and an exclusive one reports its own,
        # so the UI can filter the player picker uniformly instead of letting the grant 400.
        effects[cat].append({"name": name, "displayName": EFFECT_DISPLAY_NAMES.get(name, name),
                             "edition": EFFECT_EDITION_TIER.get(name, "metallic"),
                             "validPositions": sorted(effectValidPositions(name))})
    classifications = ["rookie", "mvp", "champion", "all_pro",
                        "mvp_champion", "all_pro_champion", "mvp_all_pro_champion"]
    return build_success_response({
        "editions": editions,
        "effects": effects,
        "classifications": classifications,
        "categories": list(effects.keys()),
    })


@app.get("/api/admin/players/search")
def admin_search_players(q: str = Query(..., min_length=1),
                         _auth: None = Depends(_checkAdminAuth)):
    """Search players by name for the card grant tool."""

    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    query = q.lower()
    results = []
    for team in floosball_app.teamManager.teams:
        for p in team.rosterDict.values():
            if p is not None and query in p.name.lower():
                results.append({
                    "id": p.id, "name": p.name,
                    "position": p.position.name if hasattr(p.position, 'name') else p.position,
                    "positionNum": p.position.value if hasattr(p.position, 'value') else p.position,
                    "rating": round(p.playerRating),
                    "teamId": team.id, "teamName": team.name,
                })
    results.sort(key=lambda x: -x["rating"])
    return build_success_response({"players": results[:20]})


@app.post("/api/admin/grant-card")
def admin_grant_card(payload: Dict[str, Any],
                     _auth: None = Depends(_checkAdminAuth)):
    """Grant a card to a user with specific edition, effect, and classification."""

    from database.connection import get_session
    from database.models import User, CardTemplate, UserCard
    from managers.cardEffects import buildEffectConfig
    from managers.cardManager import EDITION_SELL_VALUES, EDITION_ORDER

    email = payload.get("email", "").strip().lower()
    playerId = payload.get("playerId")
    edition = payload.get("edition", "metallic")
    effectName = payload.get("effectName")  # optional override
    categoryOverride = payload.get("category")  # optional category override
    classification = payload.get("classification")  # optional

    if not email:
        raise HTTPException(status_code=400, detail="email is required")
    if edition not in EDITION_ORDER:
        raise HTTPException(status_code=400, detail=f"Invalid edition: {edition}")
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    pm = floosball_app.playerManager

    def _isCardEligiblePlayer(p) -> bool:
        """Same eligibility rules as season-template generation: no prospects,
        no upcoming rookies, must have a real team. Prevents admin grants
        from leaving NULL-team_id templates that pollute pack rolls + blend
        eligibility downstream."""
        if getattr(p, 'is_prospect', False):
            return False
        if getattr(p, 'drafting_team_id', None):
            return False
        if getattr(p, 'is_upcoming_rookie', False):
            return False
        teamObj = getattr(p, 'team', None)
        teamId = getattr(teamObj, 'id', None) if teamObj is not None else None
        return bool(teamId)

    # A position-exclusive effect on the wrong player mints a PERMANENTLY DEAD card: it
    # reads a stat that position never records, so it pays zero forever, and its detail
    # line can carry an unresolved {placeholder} (which makes the calculator rebuild the
    # stored params at score time). The transplant path has guarded this all along via
    # effectValidPositions; the grant tool never did.
    from managers.cardEffects import effectValidPositions, POSITION_LABELS
    validPositions = effectValidPositions(effectName) if effectName else set()

    def _posOf(p):
        return p.position.value if hasattr(p.position, 'value') else p.position

    if playerId:
        playerObj = pm.getPlayerById(playerId)
        if playerObj is None:
            raise HTTPException(status_code=404, detail=f"Player {playerId} not found")
        if not _isCardEligiblePlayer(playerObj):
            raise HTTPException(
                status_code=400,
                detail=f"Player {playerObj.name} is a prospect / upcoming rookie / unrostered — cards require a rostered player",
            )
        if validPositions and _posOf(playerObj) not in validPositions:
            allowed = ", ".join(POSITION_LABELS.get(v, str(v)) for v in sorted(validPositions))
            raise HTTPException(
                status_code=400,
                detail=(f"{effectName} only works on {allowed}, and {playerObj.name} is a "
                        f"{POSITION_LABELS.get(_posOf(playerObj), 'unknown')}. "
                        f"The card would read a stat this player never records and score zero."),
            )
    else:
        # Pick a random player eligible for this edition's rating threshold — and, when an
        # effect is forced, only from the positions that effect can actually read.
        import random as _rand
        from managers.cardManager import EDITION_THRESHOLDS
        threshold = EDITION_THRESHOLDS.get(edition, 0)
        eligible = [p for p in pm.activePlayers
                    if round(p.playerRating) >= threshold and _isCardEligiblePlayer(p)
                    and (not validPositions or _posOf(p) in validPositions)]
        if not eligible:
            if validPositions:
                allowed = ", ".join(POSITION_LABELS.get(v, str(v)) for v in sorted(validPositions))
                raise HTTPException(
                    status_code=400,
                    detail=f"No {allowed} rated high enough for a {edition} card")
            raise HTTPException(status_code=400, detail=f"No players eligible for {edition} edition")
        playerObj = _rand.choice(eligible)
        playerId = playerObj.id

    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason.seasonNumber if sm.currentSeason else 1

    posNum = playerObj.position.value if hasattr(playerObj.position, 'value') else playerObj.position
    rating = round(playerObj.playerRating)

    # Build effect config (with optional forced effect/category)
    effectConfig = buildEffectConfig(
        edition, rating, posNum, teamId=getattr(playerObj.team, 'id', None) if hasattr(playerObj, 'team') else None,
        forceEffect=effectName,
        forceCategory=categoryOverride,
    )

    sellValue = EDITION_SELL_VALUES.get(edition, 5)
    if classification and "rookie" in classification:
        sellValue *= 2

    session = get_session()
    try:
        user = session.query(User).filter_by(email=email).first()
        if not user:
            raise HTTPException(status_code=404, detail=f"No user with email: {email}")

        # Reuse existing template if one exists, otherwise create new
        template = session.query(CardTemplate).filter_by(
            player_id=playerId, edition=edition, season_created=currentSeason,
        ).first()
        if template:
            # Update effect/classification if admin specified overrides
            if effectName or categoryOverride:
                template.effect_config = effectConfig
            if classification:
                template.classification = classification
        else:
            teamId = getattr(playerObj.team, 'id', None) if hasattr(playerObj, 'team') else None
            template = CardTemplate(
                player_id=playerId,
                edition=edition,
                season_created=currentSeason,
                is_rookie=bool(classification and "rookie" in classification),
                classification=classification,
                player_name=playerObj.name,
                team_id=teamId,
                player_rating=rating,
                position=posNum,
                effect_config=effectConfig,
                rarity_weight=1,
                sell_value=sellValue,
            )
            session.add(template)
        session.flush()

        # Create user card
        userCard = UserCard(
            user_id=user.id,
            card_template_id=template.id,
            acquired_via="admin_grant",
        )
        session.add(userCard)
        session.commit()

        return build_success_response({
            "message": f"Granted {edition} card to {email}",
            "cardId": userCard.id,
            "templateId": template.id,
            "playerName": playerObj.name,
            "edition": edition,
            "effectName": effectConfig.get("effectName"),
            "displayName": effectConfig.get("displayName"),
            "classification": classification,
        })
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Error granting card: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


@app.post("/api/admin/grant-floobits")
def admin_grant_floobits(payload: Dict[str, Any],
                         _auth: None = Depends(_checkAdminAuth)):
    """Grant Floobits to a user."""

    from database.connection import get_session
    from database.models import User
    from database.repositories.card_repositories import CurrencyRepository

    email = payload.get("email", "").strip().lower()
    amount = payload.get("amount", 0)

    if not email:
        raise HTTPException(status_code=400, detail="email is required")
    if not isinstance(amount, int) or amount <= 0:
        raise HTTPException(status_code=400, detail="amount must be a positive integer")

    session = get_session()
    try:
        user = session.query(User).filter_by(email=email).first()
        if not user:
            raise HTTPException(status_code=404, detail=f"No user with email: {email}")

        currencyRepo = CurrencyRepository(session)
        currency = currencyRepo.addFunds(
            userId=user.id, amount=amount,
            transactionType="admin_grant",
            description=f"Admin grant: {amount} Floobits",
        )
        session.commit()

        return build_success_response({
            "message": f"Granted {amount} Floobits to {email}",
            "newBalance": currency.balance,
        })
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Error granting floobits: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


@app.post("/api/admin/grant-components")
def admin_grant_components(payload: Dict[str, Any],
                           _auth: None = Depends(_checkAdminAuth)):
    """Grant crafting components to a user — for testing.

    Body: {"email": ..., "count": N, "type": "synth"|"chrome"}

    ⚠️ GRANTED WITH `source='admin'` AND NO CAP, deliberately. The shop grant is capped per
    DAY and the achievement grant per SEASON, and `componentManager.grant` enforces those by
    counting rows from that source — so an admin grant sharing a source would eat somebody's
    real allowance, and a capped admin grant could not hand out enough to test a full
    lineup. Its own source keeps both true and makes the test grants greppable afterwards.

    ⚠️ IT DOES NOT ESCAPE THE HOLD CAP, AND THAT IS NOT A BUG. `SYNTH_COMPONENT_HOLD_CAP`
    (3) is checked against the BALANCE rather than against a source, so granting more than
    three closes the shop until they are spent — verified live: 8 granted, shop reported
    `hold_cap`. Grant at most the cap if the shop path itself is what is being tested;
    grant freely if the transplant is.
    """
    from database.connection import get_session
    from database.models import User
    from managers import componentManager as _components

    email = (payload.get("email") or "").strip().lower()
    count = payload.get("count", 1)
    componentType = (payload.get("type") or _components.SYNTH).strip().lower()

    if not email:
        raise HTTPException(status_code=400, detail="email is required")
    if not isinstance(count, int) or count <= 0:
        raise HTTPException(status_code=400, detail="count must be a positive integer")
    if componentType not in (_components.SYNTH, _components.CHROME):
        raise HTTPException(status_code=400,
                            detail=f"type must be '{_components.SYNTH}' or '{_components.CHROME}'")

    session = get_session()
    try:
        user = session.query(User).filter_by(email=email).first()
        if not user:
            raise HTTPException(status_code=404, detail=f"No user with email: {email}")

        # ⚠️ `_currentSeasonNumber()` IS None WHEN THE SIM IS NOT RUNNING, and
        # `user_components.season` is NOT NULL — so the grant would fail at commit with a
        # constraint error rather than anything readable. Components are season-scoped, so
        # granting into "no season" is meaningless: refuse it plainly.
        season = _currentSeasonNumber()
        if not season or season < 1:
            raise HTTPException(status_code=400,
                                detail="No active season; components are season-scoped")
        granted = _components.grant(session, user.id, season, count=count,
                                    source='admin', componentType=componentType)
        session.commit()
        held = _components.balance(session, user.id, season, componentType)
        return build_success_response({
            "message": f"Granted {granted} {componentType} component(s) to {email}",
            "granted": granted,
            "held": held,
            "season": season,
        })
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Error granting components: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


@app.post("/api/admin/users/{userId}/reroll-username")
def admin_reroll_username(userId: int, _auth: None = Depends(_checkAdminAuth)):
    """Admin: re-roll a user's username."""

    from database.connection import get_session
    from database.models import User as _UserModel
    from api.auth import _generateUsernameCandidate
    session = get_session()
    try:
        dbUser = session.query(_UserModel).filter(_UserModel.id == userId).first()
        if not dbUser:
            raise HTTPException(status_code=404, detail="User not found")
        oldUsername = dbUser.username
        newUsername = _generateUsernameCandidate(session)
        dbUser.username = newUsername
        session.commit()
        return build_success_response({
            "userId": userId,
            "oldUsername": oldUsername,
            "newUsername": newUsername,
        })
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


@app.delete("/api/admin/users/{userId}")
def admin_delete_user(userId: int, _auth: None = Depends(_checkAdminAuth)):
    """Admin: permanently delete a user and all related data."""

    from database.connection import get_session
    from database.models import (
        User as _UserModel, UserCurrency, CurrencyTransaction, UserCard,
        EquippedCard, CardUpgradeLog, WeeklyCardBonus, PackOpening,
        FeaturedShopCard, ShopPurchase, UserModifierOverride,
        FantasyRoster, FantasyRosterPlayer, FantasyRosterSwap,
        UserNotification, GmVote, GmFaBallot, PickEmPick,
    )
    session = get_session()
    try:
        dbUser = session.query(_UserModel).filter(_UserModel.id == userId).first()
        if not dbUser:
            raise HTTPException(status_code=404, detail="User not found")
        email = dbUser.email
        username = dbUser.username

        # Delete child records in dependency order
        rosterIds = [r.id for r in session.query(FantasyRoster.id).filter_by(user_id=userId).all()]
        if rosterIds:
            session.query(FantasyRosterSwap).filter(FantasyRosterSwap.roster_id.in_(rosterIds)).delete(synchronize_session=False)
            session.query(FantasyRosterPlayer).filter(FantasyRosterPlayer.roster_id.in_(rosterIds)).delete(synchronize_session=False)
            session.query(WeeklyCardBonus).filter(WeeklyCardBonus.roster_id.in_(rosterIds)).delete(synchronize_session=False)
        session.query(FantasyRoster).filter_by(user_id=userId).delete(synchronize_session=False)

        session.query(EquippedCard).filter_by(user_id=userId).delete(synchronize_session=False)
        session.query(CardUpgradeLog).filter_by(user_id=userId).delete(synchronize_session=False)
        session.query(UserCard).filter_by(user_id=userId).delete(synchronize_session=False)

        session.query(PackOpening).filter_by(user_id=userId).delete(synchronize_session=False)
        session.query(FeaturedShopCard).filter_by(user_id=userId).delete(synchronize_session=False)
        session.query(ShopPurchase).filter_by(user_id=userId).delete(synchronize_session=False)
        session.query(UserModifierOverride).filter_by(user_id=userId).delete(synchronize_session=False)
        session.query(CurrencyTransaction).filter_by(user_id=userId).delete(synchronize_session=False)
        session.query(UserCurrency).filter_by(user_id=userId).delete(synchronize_session=False)

        session.query(UserNotification).filter_by(user_id=userId).delete(synchronize_session=False)
        session.query(GmVote).filter_by(user_id=userId).delete(synchronize_session=False)
        session.query(GmFaBallot).filter_by(user_id=userId).delete(synchronize_session=False)
        session.query(PickEmPick).filter_by(user_id=userId).delete(synchronize_session=False)

        session.delete(dbUser)
        session.commit()
        logger.info(f"Admin deleted user {userId} ({email})")
        return build_success_response({"userId": userId, "email": email, "username": username})
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Error deleting user {userId}: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


@app.post("/api/admin/users/{userId}/toggle-admin")
def admin_toggle_admin(userId: int, _auth: None = Depends(_checkAdminAuth)):
    """Toggle is_admin for a user."""
    from database.connection import get_session
    from database.models import User as _UserModel
    session = get_session()
    try:
        user = session.query(_UserModel).filter(_UserModel.id == userId).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        user.is_admin = not getattr(user, 'is_admin', False)
        session.commit()
        return build_success_response({
            "userId": user.id,
            "isAdmin": user.is_admin,
        })
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


@app.get("/api/admin/monitor")
async def admin_monitor(_auth: None = Depends(_checkAdminAuth)):
    """Admin: comprehensive monitoring dashboard data"""

    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    sm = floosball_app.seasonManager
    pm = floosball_app.playerManager
    tm = floosball_app.teamManager
    season = sm.currentSeason
    timing = sm.timingManager

    # Load simulation state from DB (for lastSaved timestamp)
    simState = floosball_app._loadSimulationState()

    # Use LIVE runtime state for phase detection (DB state can be stale)
    liveWeek = getattr(season, 'currentWeek', 0) if season else 0
    liveWeekText = getattr(season, 'currentWeekText', None) if season else None
    liveSeasonNum = getattr(season, 'seasonNumber', 0) if season else 0
    liveComplete = getattr(season, 'isComplete', False) if season else False

    # Check for active games in progress
    from floosball_game import GameStatus as _GameStatus
    activeCount = 0
    scheduledCount = 0
    finalCount = 0
    if season and season.activeGames:
        for g in season.activeGames:
            if g.status == _GameStatus.Active:
                activeCount += 1
            elif g.status == _GameStatus.Final:
                finalCount += 1
            else:
                scheduledCount += 1

    hasLiveGames = activeCount > 0 or scheduledCount > 0

    # Determine phase from live state
    phase = "unknown"
    if not season:
        phase = "inactive"
    elif liveComplete and not hasLiveGames:
        phase = "between_seasons"
    elif liveWeekText == 'Offseason':
        phase = "offseason"
    elif hasLiveGames or (liveWeek > 0 and not liveComplete):
        # Check playoffs from live season state
        inPlayoffs = bool(season.playoffBracket)
        if inPlayoffs:
            phase = "playoffs"
        else:
            phase = "regular_season"
    elif liveWeek == 0 and not hasLiveGames:
        phase = "between_seasons"
    else:
        phase = "regular_season"

    # Deploy safety — only safe when truly between seasons with no activity
    deploySafe = phase in ("between_seasons", "inactive")
    if deploySafe:
        deployReason = "Safe to deploy — simulation is between seasons" if phase == "between_seasons" else "Safe to deploy — simulation is inactive"
    elif phase == "offseason":
        deployReason = "Not safe — offseason in progress (FA draft / training)"
    elif phase == "playoffs":
        playoffRound = simState.get('playoff_round', 'unknown') if simState else 'unknown'
        deployReason = f"Not safe — playoffs in progress ({playoffRound} round)"
    elif phase == "regular_season":
        deployReason = f"Not safe — regular season in progress ({liveWeekText or 'Week ' + str(liveWeek)})"
    else:
        deployReason = "Not safe — simulation state unknown"

    # Total / completed game counts from schedule
    totalGames = 0
    completedGames = 0
    if season and season.schedule:
        for roundEntry in season.schedule:
            games = roundEntry.get('games', [])
            for game in games:
                totalGames += 1
                if game.status == _GameStatus.Final:
                    completedGames += 1

    # Champion info
    championName = None
    if season and season.champion:
        championName = getattr(season.champion, 'name', None)

    # MVP info
    mvpName = None
    if season and season.mvp:
        mvpName = season.mvp.get('name', None)

    # Memory usage
    import resource, os
    rusage = resource.getrusage(resource.RUSAGE_SELF)
    rssMb = round(rusage.ru_maxrss / (1024 * 1024), 1)  # macOS reports bytes
    # Linux reports KB — detect platform
    import platform
    if platform.system() == 'Linux':
        rssMb = round(rusage.ru_maxrss / 1024, 1)

    # Count in-memory game objects and their play data
    scheduleGames = 0
    gamesWithPlays = 0
    totalPlays = 0
    if season and season.schedule:
        for weekEntry in season.schedule:
            for g in weekEntry.get('games', []):
                scheduleGames += 1
                feedLen = len(getattr(g, 'gameFeed', []))
                if feedLen > 0:
                    gamesWithPlays += 1
                    totalPlays += feedLen

    # Personality distribution across all players
    personality = {
        'total': 0,
        'baseVibes': 0,
        'commonVariants': 0,
        'rareVariants': 0,
        'unassigned': 0,
        'quirked': 0,
        'rareVariantList': [],
        'personalityCounts': {},
        'quirkCounts': {},
    }
    try:
        from collections import Counter
        from managers.personalityReactionEngine import (
            BASE_VIBES, COMMON_VARIANTS, RARE_VARIANTS,
        )
        allPlayers = (
            pm.activePlayers + pm.freeAgents + pm.rookieDraftList
        ) if pm else []
        pCounts: Counter = Counter()
        qCounts: Counter = Counter()
        for p in allPlayers:
            attrs = getattr(p, 'attributes', None)
            if attrs is None:
                continue
            pers = getattr(attrs, 'personality', None)
            quirk = getattr(attrs, 'quirk', None)
            if pers:
                pCounts[pers] += 1
            else:
                personality['unassigned'] += 1
            if quirk:
                qCounts[quirk] += 1
        personality['total'] = len(allPlayers)
        personality['baseVibes'] = sum(c for p, c in pCounts.items() if p in BASE_VIBES)
        personality['commonVariants'] = sum(c for p, c in pCounts.items() if p in COMMON_VARIANTS)
        personality['rareVariants'] = sum(c for p, c in pCounts.items() if p in RARE_VARIANTS)
        personality['rareVariantList'] = sorted(p for p in pCounts if p in RARE_VARIANTS)
        personality['quirked'] = sum(qCounts.values())
        personality['personalityCounts'] = dict(pCounts.most_common())
        personality['quirkCounts'] = dict(qCounts.most_common())
    except Exception as _e:
        # Don't fail the dashboard if personality system isn't loaded
        pass

    return build_success_response({
        "deploySafety": {
            "safe": deploySafe,
            "reason": deployReason,
        },
        "simulation": {
            "isActive": simState.get('is_active', False) if simState else False,
            "phase": phase,
            "lastSaved": simState.get('last_saved').isoformat() + 'Z' if simState and simState.get('last_saved') else None,
        },
        "season": {
            "seasonNumber": liveSeasonNum,
            "currentWeek": liveWeek,
            "currentWeekText": liveWeekText,
            "inPlayoffs": phase == "playoffs",
            "playoffRound": simState.get('playoff_round', None) if simState else None,
            "isComplete": liveComplete,
            "champion": championName,
            "mvp": mvpName,
            "totalGames": totalGames,
            "completedGames": completedGames,
        },
        "liveGames": {
            "active": activeCount,
            "scheduled": scheduledCount,
            "final": finalCount,
        },
        "timing": {
            "mode": timing.mode.value if timing else None,
            "catchingUp": getattr(timing, 'catchingUp', False) if timing else False,
        },
        "counts": {
            "teams": len(tm.teams) if tm else 0,
            "activePlayers": len(pm.activePlayers) if pm else 0,
            "freeAgents": len(pm.freeAgents) if pm else 0,
            "retiredPlayers": len(pm.retiredPlayers) if pm else 0,
            "hallOfFame": len(pm.hallOfFame) if pm else 0,
        },
        "memory": {
            "rssMb": rssMb,
            "totalMb": round(os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / (1024 * 1024)),
            "scheduleGames": scheduleGames,
            "gamesWithPlays": gamesWithPlays,
            "totalPlaysInMemory": totalPlays,
            "pid": os.getpid(),
        },
        "disk": _adminDiskStatus(),
        "websockets": ws_manager.get_stats(),
        "personality": personality,
    })


def _adminDiskStatus():
    """The DB volume for the admin monitor. None if it cannot be read, so a disk
    hiccup never takes the dashboard down with it."""
    try:
        from backup_manager import diskStatus
        return diskStatus()
    except Exception as e:
        logger.warning(f"admin monitor: disk status unavailable: {e}")
        return None


@app.get("/api/admin/analytics")
async def admin_analytics(_auth: None = Depends(_checkAdminAuth)):
    """Admin: analytics dashboard — economy, cards, fantasy, users, funding, pick-em."""

    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    from database.connection import get_session
    from database.models import (
        User, UserCurrency, CurrencyTransaction, CardTemplate, UserCard,
        EquippedCard, PackOpening, PackType, FantasyRoster,
        PickEmPick, TeamFunding, Team, Player,
        CardUpgradeLog,
    )
    from sqlalchemy import func, case
    from datetime import timedelta

    sm = floosball_app.seasonManager
    season = sm.currentSeason
    seasonNum = getattr(season, 'seasonNumber', 1) if season else 1

    session = get_session()
    try:
        now = datetime.utcnow()
        sevenDaysAgo = now - timedelta(days=7)
        thirtyDaysAgo = now - timedelta(days=30)

        # ── Economy Health ──────────────────────────────────────────────
        circulationRow = session.query(
            func.coalesce(func.sum(UserCurrency.balance), 0),
            func.coalesce(func.sum(UserCurrency.lifetime_earned), 0),
            func.coalesce(func.sum(UserCurrency.lifetime_spent), 0),
        ).first()
        totalCirculation = circulationRow[0]
        totalEarned = circulationRow[1]
        totalSpent = circulationRow[2]

        earningsRows = session.query(
            CurrencyTransaction.transaction_type,
            func.sum(CurrencyTransaction.amount),
        ).filter(
            CurrencyTransaction.season == seasonNum,
            CurrencyTransaction.amount > 0,
        ).group_by(CurrencyTransaction.transaction_type).all()
        earningsBreakdown = {t: int(v) for t, v in earningsRows}

        spendingRows = session.query(
            CurrencyTransaction.transaction_type,
            func.sum(func.abs(CurrencyTransaction.amount)),
        ).filter(
            CurrencyTransaction.season == seasonNum,
            CurrencyTransaction.amount < 0,
        ).group_by(CurrencyTransaction.transaction_type).all()
        spendingBreakdown = {t: int(v) for t, v in spendingRows}

        seasonEarnings = session.query(
            func.coalesce(func.sum(CurrencyTransaction.amount), 0),
        ).filter(
            CurrencyTransaction.season == seasonNum,
            CurrencyTransaction.amount > 0,
        ).scalar()

        seasonSpending = session.query(
            func.coalesce(func.sum(func.abs(CurrencyTransaction.amount)), 0),
        ).filter(
            CurrencyTransaction.season == seasonNum,
            CurrencyTransaction.amount < 0,
        ).scalar()

        # Average & median balance
        avgBalanceRow = session.query(
            func.coalesce(func.avg(UserCurrency.balance), 0),
        ).first()
        avgBalance = round(float(avgBalanceRow[0]), 1)

        allBalances = [
            b for (b,) in session.query(UserCurrency.balance).order_by(UserCurrency.balance).all()
        ]
        if allBalances:
            midIdx = len(allBalances) // 2
            medianBalance = (allBalances[midIdx] if len(allBalances) % 2 == 1
                             else round((allBalances[midIdx - 1] + allBalances[midIdx]) / 2, 1))
        else:
            medianBalance = 0

        # Weekly FP→F payout summary (curve-based, no cap)
        lastPaidWeek = session.query(func.max(CurrencyTransaction.week)).filter(
            CurrencyTransaction.season == seasonNum,
            CurrencyTransaction.transaction_type == 'weekly_fp_bonus',
        ).scalar()
        if lastPaidWeek:
            weekPayouts = session.query(CurrencyTransaction.amount).filter(
                CurrencyTransaction.season == seasonNum,
                CurrencyTransaction.week == lastPaidWeek,
                CurrencyTransaction.transaction_type == 'weekly_fp_bonus',
            ).all()
            amounts = [int(p[0]) for p in weekPayouts]
            totalFpRecipients = len(amounts)
            avgWeeklyPayout = round(sum(amounts) / totalFpRecipients, 1) if totalFpRecipients else 0
            maxWeeklyPayout = max(amounts) if amounts else 0
            capHitWeek = lastPaidWeek
        else:
            totalFpRecipients = 0
            avgWeeklyPayout = 0
            maxWeeklyPayout = 0
            capHitWeek = None

        # Richest users (top 5)
        richestRows = session.query(
            User.username, UserCurrency.balance,
        ).join(User, UserCurrency.user_id == User.id
        ).order_by(UserCurrency.balance.desc()).limit(5).all()
        richestUsers = [{"username": u or "(no name)", "balance": int(b)} for u, b in richestRows]

        # ── Card Analytics ──────────────────────────────────────────────
        totalCards = session.query(func.count(UserCard.id)).scalar()

        cardsByEdition = session.query(
            CardTemplate.edition, func.count(UserCard.id),
        ).join(CardTemplate, UserCard.card_template_id == CardTemplate.id
        ).group_by(CardTemplate.edition).all()

        cardsBySource = session.query(
            UserCard.acquired_via, func.count(UserCard.id),
        ).group_by(UserCard.acquired_via).all()

        # Top equipped effects this season — use Python Counter as safe fallback
        from collections import Counter
        from sqlalchemy.orm import joinedload
        equippedRows = session.query(EquippedCard).filter(
            EquippedCard.season == seasonNum,
        ).options(
            joinedload(EquippedCard.user_card).joinedload(UserCard.card_template)
        ).all()
        effectCounts = Counter()
        effectTooltips = {}
        for eq in equippedRows:
            if eq.user_card and eq.user_card.card_template:
                cfg = eq.user_card.card_template.effect_config or {}
                eName = cfg.get("effectName", "")
                if eName:
                    effectCounts[eName] += 1
                    if eName not in effectTooltips:
                        effectTooltips[eName] = cfg.get("tooltip", "")
        topEffects = [{"effectName": n, "count": c, "tooltip": effectTooltips.get(n, "")} for n, c in effectCounts.most_common(5)]
        allEffects = effectCounts.most_common()
        allEffects.reverse()
        bottomEffects = [{"effectName": n, "count": c, "tooltip": effectTooltips.get(n, "")} for n, c in allEffects[:5]] if len(allEffects) >= 5 else []

        packRows = session.query(
            PackType.name, func.count(PackOpening.id),
        ).join(PackType, PackOpening.pack_type_id == PackType.id
        ).group_by(PackType.name).all()
        packOpenings = {n: c for n, c in packRows}

        # Combine / upgrade usage
        combineRows = session.query(
            CardUpgradeLog.upgrade_type, func.count(CardUpgradeLog.id),
        ).group_by(CardUpgradeLog.upgrade_type).all()
        combineUsage = {t: c for t, c in combineRows}
        totalCombineUses = sum(c for _, c in combineRows)

        # Users who equipped cards this season
        usersWhoEquipped = session.query(
            func.count(func.distinct(EquippedCard.user_id)),
        ).filter(EquippedCard.season == seasonNum).scalar()

        # ── Fantasy Engagement ──────────────────────────────────────────
        # Fusion: swaps are retired; "top rostered" = top players DEPICTED by
        # equipped cards this season.
        rosterRow = session.query(
            func.count(FantasyRoster.id),
            func.coalesce(func.avg(FantasyRoster.total_points), 0),
            func.coalesce(func.avg(FantasyRoster.card_bonus_points), 0),
        ).filter(FantasyRoster.season == seasonNum).first()
        totalRosters = rosterRow[0]
        avgTotalPoints = round(float(rosterRow[1]), 1)
        avgCardBonus = round(float(rosterRow[2]), 1)

        topRosteredRows = session.query(
            Player.name, func.count(EquippedCard.id).label('cnt'),
        ).join(
            UserCard, EquippedCard.user_card_id == UserCard.id,
        ).join(
            CardTemplate, UserCard.card_template_id == CardTemplate.id,
        ).join(
            Player, CardTemplate.player_id == Player.id,
        ).filter(
            EquippedCard.season == seasonNum,
        ).group_by(Player.id, Player.name).order_by(
            func.count(EquippedCard.id).desc(),
        ).limit(5).all()
        topRosteredPlayers = [{"name": n, "count": c} for n, c in topRosteredRows]

        # ── User Engagement ─────────────────────────────────────────────
        totalUsers = session.query(func.count(User.id)).scalar()
        active7d = session.query(func.count(User.id)).filter(User.last_login_at >= sevenDaysAgo).scalar()
        active30d = session.query(func.count(User.id)).filter(User.last_login_at >= thirtyDaysAgo).scalar()
        onboardedCount = session.query(func.count(User.id)).filter(User.has_completed_onboarding == True).scalar()
        onboardingRate = round((onboardedCount / totalUsers * 100), 1) if totalUsers > 0 else 0

        favTeamRows = session.query(
            Team.name, func.count(User.id).label('cnt'),
        ).join(Team, User.favorite_team_id == Team.id
        ).group_by(Team.id, Team.name
        ).order_by(func.count(User.id).desc()).limit(10).all()
        favoriteTeams = [{"team": n, "count": c} for n, c in favTeamRows]

        usersWithRoster = session.query(func.count(func.distinct(FantasyRoster.user_id))).filter(
            FantasyRoster.season == seasonNum).scalar()
        usersWithCards = session.query(func.count(func.distinct(UserCard.user_id))).scalar()
        usersWithPicks = session.query(func.count(func.distinct(PickEmPick.user_id))).filter(
            PickEmPick.season == seasonNum).scalar()
        usersWhoFunded = session.query(func.count(func.distinct(CurrencyTransaction.user_id))).filter(
            CurrencyTransaction.season == seasonNum,
            CurrencyTransaction.transaction_type.in_(CONTRIBUTION_TX_TYPES),
        ).scalar()

        # Churn risk — onboarded users inactive 14+ days
        fourteenDaysAgo = now - timedelta(days=14)
        churnRiskCount = session.query(func.count(User.id)).filter(
            User.has_completed_onboarding == True,
            User.last_login_at < fourteenDaysAgo,
        ).scalar()

        # Daily active users (last 28 days). Driven by UserLoginDay so the
        # historical numbers stay stable — last_login_at-based queries
        # silently shrunk past-day counts every time a returning user
        # logged in again (their date moved forward, leaving older days
        # with a smaller "users whose most recent login was that day"
        # count). UserLoginDay records every distinct (user, calendar
        # date) login, so DAU counts only grow as more users return on
        # any given day.
        from database.models import UserLoginDay
        twentyEightDaysAgo = (now - timedelta(days=28)).date()
        dailyActiveRows = session.query(
            UserLoginDay.login_date,
            func.count(func.distinct(UserLoginDay.user_id)),
        ).filter(
            UserLoginDay.login_date >= twentyEightDaysAgo,
        ).group_by(UserLoginDay.login_date).order_by(UserLoginDay.login_date).all()
        dailyActiveUsers = [{"date": str(d), "count": c} for d, c in dailyActiveRows if d]

        # Onboarding funnel
        funnelPickedUsername = session.query(func.count(User.id)).filter(
            User.username.isnot(None),
        ).scalar()
        funnelChoseFavTeam = session.query(func.count(User.id)).filter(
            User.favorite_team_id.isnot(None),
        ).scalar()
        funnelDraftedRoster = session.query(
            func.count(func.distinct(FantasyRoster.user_id)),
        ).scalar()

        # ── Team Funding ────────────────────────────────────────────────
        totalFanContributions = session.query(
            func.coalesce(func.sum(TeamFunding.fan_contributions), 0),
        ).filter(TeamFunding.season == seasonNum).scalar()

        tierRows = session.query(
            TeamFunding.funding_tier, func.count(TeamFunding.id),
        ).filter(TeamFunding.season == seasonNum
        ).group_by(TeamFunding.funding_tier).all()
        tierDistribution = {(t or "none"): c for t, c in tierRows}

        topFundedRows = session.query(
            Team.name, TeamFunding.fan_contributions, TeamFunding.funding_tier,
        ).join(Team, TeamFunding.team_id == Team.id).filter(
            TeamFunding.season == seasonNum,
        ).order_by(TeamFunding.fan_contributions.desc()).limit(5).all()
        topFundedTeams = [{"team": n, "contributions": int(c), "tier": t} for n, c, t in topFundedRows]

        # ── Pick-Em ─────────────────────────────────────────────────────
        pickEmRow = session.query(
            func.count(PickEmPick.id),
            func.count(case((PickEmPick.correct == True, 1))),
            func.count(case((PickEmPick.correct.isnot(None), 1))),
            func.count(func.distinct(PickEmPick.user_id)),
        ).filter(PickEmPick.season == seasonNum).first()
        totalPicks = pickEmRow[0]
        correctPicks = pickEmRow[1]
        resolvedPicks = pickEmRow[2]
        pickEmParticipants = pickEmRow[3]
        pickEmAccuracy = round((correctPicks / resolvedPicks * 100), 1) if resolvedPicks > 0 else 0

        # Pick-em participation trend by week
        pickEmTrendRows = session.query(
            PickEmPick.week,
            func.count(func.distinct(PickEmPick.user_id)),
            func.count(PickEmPick.id),
        ).filter(
            PickEmPick.season == seasonNum,
        ).group_by(PickEmPick.week).order_by(PickEmPick.week).all()
        pickEmTrend = [{"week": w, "participants": p, "picks": pk} for w, p, pk in pickEmTrendRows]

        return build_success_response({
            "seasonNumber": seasonNum,
            "economy": {
                "totalCirculation": int(totalCirculation),
                "totalEarned": int(totalEarned),
                "totalSpent": int(totalSpent),
                "earningsBreakdown": earningsBreakdown,
                "spendingBreakdown": spendingBreakdown,
                "seasonEarnings": int(seasonEarnings),
                "seasonSpending": int(seasonSpending),
                "avgBalance": avgBalance,
                "medianBalance": medianBalance,
                "avgWeeklyPayout": avgWeeklyPayout,
                "maxWeeklyPayout": maxWeeklyPayout,
                "weeklyPayoutRecipients": totalFpRecipients,
                "lastPayoutWeek": capHitWeek,
                "richestUsers": richestUsers,
            },
            "cards": {
                "totalCards": totalCards,
                "byEdition": {e: c for e, c in cardsByEdition},
                "bySource": {s: c for s, c in cardsBySource},
                "topEffects": topEffects,
                "bottomEffects": bottomEffects,
                "packOpenings": packOpenings,
                "combineUsage": combineUsage,
                "totalCombineUses": totalCombineUses,
                "usersWhoEquipped": usersWhoEquipped,
            },
            "fantasy": {
                "totalRosters": totalRosters,
                "avgTotalPoints": avgTotalPoints,
                "avgCardBonus": avgCardBonus,
                "topRosteredPlayers": topRosteredPlayers,
            },
            "users": {
                "totalUsers": totalUsers,
                "active7d": active7d,
                "active30d": active30d,
                "onboardingRate": onboardingRate,
                "onboardedCount": onboardedCount,
                "favoriteTeams": favoriteTeams,
                "adoption": {
                    "fantasy": usersWithRoster,
                    "cards": usersWithCards,
                    "pickEm": usersWithPicks,
                    "funding": usersWhoFunded,
                },
                "churnRiskCount": churnRiskCount,
                "dailyActiveUsers": dailyActiveUsers,
                "onboardingFunnel": {
                    "hasAccount": totalUsers,
                    "pickedUsername": funnelPickedUsername,
                    "choseFavTeam": funnelChoseFavTeam,
                    "draftedRoster": funnelDraftedRoster,
                    "hasCards": usersWithCards,
                },
            },
            "funding": {
                "totalFanContributions": int(totalFanContributions),
                "tierDistribution": tierDistribution,
                "topTeams": topFundedTeams,
            },
            "pickEm": {
                "totalPicks": totalPicks,
                "accuracy": pickEmAccuracy,
                "participants": pickEmParticipants,
                "trend": pickEmTrend,
            },
        })
    except Exception as e:
        logger.error(f"Error fetching analytics: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


@app.get("/api/admin/achievements")
async def admin_achievements(_auth: None = Depends(_checkAdminAuth)):
    """Admin: per-achievement unlock counts and completion rates.

    For `per_season` achievements, counts are scoped to the current season.
    For `once` achievements, counts are all-time.
    """
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    from database.connection import get_session
    from database.models import Achievement, UserAchievement, User
    from sqlalchemy import func

    sm = floosball_app.seasonManager
    seasonNum = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0

    session = get_session()
    try:
        totalUsers = session.query(func.count(User.id)).scalar() or 0

        # Count distinct users who completed each achievement, season-scoped for per_season
        rows = (
            session.query(
                Achievement.id,
                Achievement.key,
                Achievement.name,
                Achievement.category,
                Achievement.scope,
                Achievement.target,
                Achievement.sort_order,
                func.count(func.distinct(UserAchievement.user_id)).label("unlocks"),
                func.coalesce(func.avg(UserAchievement.progress), 0).label("avgProgress"),
            )
            .outerjoin(
                UserAchievement,
                (UserAchievement.achievement_id == Achievement.id)
                & (UserAchievement.completed_at.isnot(None))
                & (
                    ((Achievement.scope == "once") & (UserAchievement.season == 0))
                    | ((Achievement.scope == "per_season") & (UserAchievement.season == seasonNum))
                ),
            )
            .group_by(Achievement.id)
            .order_by(Achievement.sort_order.asc())
            .all()
        )

        achievements = [{
            "id": r.id,
            "key": r.key,
            "name": r.name,
            "category": r.category,
            "scope": r.scope,
            "target": r.target,
            "unlocks": int(r.unlocks or 0),
            "totalUsers": int(totalUsers),
            "unlockPct": round(100.0 * (r.unlocks or 0) / totalUsers, 1) if totalUsers else 0.0,
            "avgProgress": round(float(r.avgProgress or 0), 1),
        } for r in rows]

        return build_success_response({
            "achievements": achievements,
            "totalUsers": int(totalUsers),
            "season": seasonNum,
        })
    finally:
        session.close()


from api.auth import getOptionalUser as _getOptionalUser
from database.models import User as _User

def _withFrontOfficeMoves(sm, transactions: list) -> list:
    """The offseason transaction list with each team's re-signings and departures
    taken from the recap log (`seasonManager.frontOfficeMovesByTeam`).

    ⚠️ READ HERE, NOT ONLY WHEN THE PRE-DRAFT PASS RUNS. The transaction list lives in
    memory, so a restart mid-offseason drops every entry made before it, and an
    offseason whose pass ran under the old code holds empty re-sign lists (production
    season 9). The recap log has both, so the board reads it every time. A team's
    existing entry keeps its place in the list; a team with moves but no entry gets one
    at the front, where the pre-draft pass would have put it."""
    try:
        moves = sm.frontOfficeMovesByTeam()
    except Exception:
        return transactions
    teamManager = getattr(floosball_app, 'teamManager', None)
    abbrByName = {t.name: getattr(t, 'abbr', '') for t in (getattr(teamManager, 'teams', None) or [])}
    out, seen = [], set()
    for t in transactions:
        if t.get('type') == 'team_setup':
            tid = t.get('teamId')
            m = moves.get(tid)
            if m is not None:
                t = {**t, 'resigns': m['resigns'], 'cuts': m['cuts']}
            seen.add(tid)
        elif not t.get('teamAbbr') and t.get('team') in abbrByName:
            t = {**t, 'teamAbbr': abbrByName[t.get('team')]}
        out.append(t)
    missing = [{'type': 'team_setup', 'team': m['team'], 'teamAbbr': m['teamAbbr'], 'teamId': tid,
                'resigns': m['resigns'], 'cuts': m['cuts'], 'promotions': []}
               for tid, m in moves.items() if tid not in seen and tid is not None]
    return missing + out


def _offseasonDraftClass() -> list:
    """This offseason's rookie class for the Prospects board, at every phase: the
    players still to be drafted, the ones taken (with the team that took them) and the
    ones nobody took.

    ⚠️ THE DRAFT CLEARS THE FLAG THAT IDENTIFIES THE CLASS. `is_upcoming_rookie` goes the
    moment a player is picked (or released undrafted), so `/api/draft/class` comes back
    empty after the draft. The picks are read from this season's `rookie_pick` recap
    events, which are durable across a restart; the undrafted are the players released
    undrafted who have not yet played a season.
    """
    sm = floosball_app.seasonManager
    pm = floosball_app.playerManager
    seasonNum = sm.currentSeason.seasonNumber if sm and sm.currentSeason else None
    takenBy = {}
    if seasonNum is not None:
        from database.connection import get_session
        from database.models import SeasonRecapEvent
        session = get_session()
        try:
            rows = (session.query(SeasonRecapEvent.player_id, SeasonRecapEvent.team_abbr)
                    .filter(SeasonRecapEvent.season == seasonNum,
                            SeasonRecapEvent.event_type == 'rookie_pick').all())
            takenBy = {pid: abbr for pid, abbr in rows if pid is not None}
        except Exception:
            takenBy = {}
        finally:
            session.close()
    entries = []
    for p in pm.activePlayers:
        pid = getattr(p, 'id', None)
        upcoming = bool(getattr(p, 'is_upcoming_rookie', False))
        undrafted = (bool(getattr(p, 'is_undrafted', False))
                     and (getattr(p, 'seasonsPlayed', 0) or 0) == 0
                     and (getattr(p, 'prospect_seasons', 0) or 0) == 0
                     and pid not in takenBy)
        if not (upcoming or pid in takenBy or undrafted):
            continue
        entries.append({
            "id": pid,
            "name": p.name,
            "position": p.position.name,
            "rating": round(getattr(p, 'playerRating', 0), 1),
            "tier": p.playerTier.name if hasattr(p, 'playerTier') else None,
            "draftedBy": takenBy.get(pid),
            "undrafted": undrafted,
        })
    entries.sort(key=lambda e: -e["rating"])
    return entries


@app.get("/api/offseason")
async def get_offseason_info(user: _User = Depends(_getOptionalUser)):
    """Offseason state: free agents, draft order, user's ballot"""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    sm = floosball_app.seasonManager
    pm = floosball_app.playerManager
    isOffseason = getattr(sm.currentSeason, 'currentWeekText', '') == 'Offseason'
    # During replay, _freeAgentSnapshot holds the full pre-signing pool (expired contracts + replacements).
    # Once replay completes, snapshot is cleared and we fall back to the live leftover pool.
    snapshot = getattr(pm, '_freeAgentSnapshot', None)
    if snapshot is not None:
        faList = snapshot
    else:
        faList = [
            {
                "id": p.id,
                "name": p.name,
                "position": p.position.name,
                "rating": round(p.playerRating, 1),
                "tier": p.playerTier.name,
            }
            for p in sorted(pm.freeAgents, key=lambda p: -p.playerRating)
            if isinstance(getattr(p, 'team', None), str)
        ]
    draftOrder = []
    # Once the FA draft preview has run (pre_fa phase onward), prefer the
    # Appeal-sorted order it computed and stored. Falls back to the rookie
    # draft order (worst-first) for earlier phases. Without this fallback,
    # a refresh during pre_fa wipes the Appeal-ranked board the frontend just
    # rendered, since the rookie order is the only one currently in
    # currentSeason.freeAgencyOrder.
    from managers import facilitiesManager as _facMgr
    flowPhase = getattr(sm, '_offseasonFlowPhase', None)
    pendingFaOrder = getattr(sm, '_pendingFaDraftOrder', None)
    if flowPhase in ('pre_fa', 'fa_draft') and pendingFaOrder:
        sourceOrder = pendingFaOrder
    elif sm.currentSeason and hasattr(sm.currentSeason, 'freeAgencyOrder'):
        sourceOrder = sm.currentSeason.freeAgencyOrder
    else:
        sourceOrder = []
    # ⚠️ UP TO AND THROUGH THE ROOKIE DRAFT THE BOARD IS THE ROOKIE ORDER, AND A TRADED
    # PICK IS PICKED BY ITS OWNER. `freeAgencyOrder` is team objects in standings order and
    # cannot carry ownership, so serving it raw listed every traded slot under the club
    # that gave it away while the draft handed it to the buyer. Resolved through the same
    # reader the draft uses, so the two cannot disagree. FA picks are not tradeable, so
    # the FA phases keep the plain order.
    from constants import rookieDraftEnabled as _rookieDraftEnabled
    if flowPhase in ('post_bowl', 'frontoffice', 'rookie_draft') and _rookieDraftEnabled():
        slots = sm._rookieDraftSlots(list(sourceOrder))
    else:
        slots = [(t, t) for t in sourceOrder]
    for slotNum, (original, t) in enumerate(slots, start=1):
        row = {
            "name": t.name,
            "city": getattr(t, 'city', ''),
            "abbr": getattr(t, 'abbr', t.name[:3].upper()),
            "id": getattr(t, 'id', None),
            "color": getattr(t, 'color', None),
            "complete": getattr(t, 'freeAgencyComplete', False),
            # FA order is by Appeal (facilities-derived), not market tier.
            "appeal": round(_facMgr.computeAppeal(getattr(t, 'facilities', {}) or {}), 1),
            "slot": slotNum,
            "traded": original is not t,
        }
        if original is not t:
            # The club whose finish put the pick HERE. The owner's record explains
            # nothing about the slot.
            row["originalTeam"] = {
                "id": getattr(original, 'id', None),
                "name": original.name,
                "abbr": getattr(original, 'abbr', original.name[:3].upper()),
            }
        draftOrder.append(row)
    transactions = getattr(sm, '_offseasonTransactions', [])
    if _tradesHidden():
        transactions = [t for t in transactions if t.get('type') != 'trade']
    # The pool cull is never shown (its names return to the name pool); an offseason
    # that ran under older code still holds the entries in memory.
    transactions = [t for t in transactions if t.get('type') != 'pool_cull']
    if isOffseason:
        transactions = _withFrontOfficeMoves(sm, transactions)
    faWindowOpen = getattr(sm, '_faWindowOpen', False)
    faWindowEnd = getattr(sm, '_faWindowEnd', None)
    # Always include FA pool during offseason so ballot rank markers work after window closes
    # Defensive: only include players whose .team is actually 'Free Agent' (not a team object)
    faPool = [
        {"id": p.id, "name": p.name, "position": p.position.name,
         "rating": round(p.playerRating, 1), "tier": p.playerTier.name}
        for p in pm.freeAgents
        if isinstance(getattr(p, 'team', None), str)
    ] if isOffseason else []

    # Include user's existing ballot if logged in. FA ballots can be submitted
    # year-round from the Front Office tab (not just during the offseason
    # authenticated and has a favorite team set.
    existingBallot = None
    existingPositionPriority = None
    if user:
        try:
            from database.connection import get_session
            from database.repositories.gm_repository import GmFaBallotRepository
            from database.models import User
            session = get_session()
            try:
                dbUser = session.query(User).filter_by(id=user.id).first()
                if dbUser and dbUser.favorite_team_id:
                    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
                    ballotRepo = GmFaBallotRepository(session)
                    ballot = ballotRepo.getUserBallot(user.id, dbUser.favorite_team_id, currentSeason)
                    if ballot:
                        existingBallot = json.loads(ballot.rankings)
                        if getattr(ballot, 'position_priority', None):
                            try:
                                existingPositionPriority = json.loads(ballot.position_priority)
                            except (json.JSONDecodeError, TypeError):
                                existingPositionPriority = None
            finally:
                session.close()
        except Exception:
            pass

    # Always empty now: this listed the players a user's favorite team was directed
    # to sign by the sign_fa fan ballot. Binding fan votes went away with the
    # autonomous Front Office, so `_gmFaDirectives` is never populated. Kept as a
    # field so the response shape doesn't change under the frontend.
    faDirectives = []

    draftComplete = len(draftOrder) > 0 and all(t.get("complete") for t in draftOrder)
    # GM vote resolutions for the Directives tab — survives refresh.
    gmResolutions = getattr(sm, '_offseasonGmResults', []) or []
    # Active phase — lets the frontend restore tier grouping + rookie list on refresh.
    phase = getattr(sm, '_offseasonPhase', None)
    # Per-team per-position fan vote rankings (after FA ballot resolution).
    faVoteResults = getattr(sm, '_offseasonFaVoteResults', {}) or {}

    return {
        "isOffseason": isOffseason, "freeAgents": faList, "draftOrder": draftOrder,
        "transactions": transactions, "faWindowOpen": faWindowOpen,
        "faWindowEnd": faWindowEnd, "faPool": faPool,
        "existingBallot": existingBallot,
        "existingPositionPriority": existingPositionPriority,
        "faDirectives": faDirectives,
        "gmResolutions": gmResolutions,
        "faVoteResults": faVoteResults,
        "faPositionPriority": getattr(sm, '_offseasonFaPositionPriority', {}) or {},
        # This offseason's draft class, with who took each player (the Prospects board).
        "rookies": _offseasonDraftClass() if isOffseason else [],
        "phase": phase,
        "draftComplete": draftComplete,
    }


# ============================================================================
# AUTH & USER ENDPOINTS
# ============================================================================

from api.auth import getCurrentUser as _getCurrentUser, getOptionalUser as _getOptionalUser
from database.models import User as _User, Team as _Team


@app.post("/api/teams/{team_id}/contribute")
def contribute_to_team(team_id: int, payload: Dict[str, Any], user: _User = Depends(_getCurrentUser)):
    """Contribute Floobits to a team's funding pool mid-season. Requires auth."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    amount = payload.get("amount")
    if not isinstance(amount, int) or amount <= 0:
        raise HTTPException(status_code=400, detail="'amount' must be a positive integer")

    try:
        result = floosball_app.seasonManager.contributeToTeam(user.id, team_id, amount)
        # Achievement hook — first team contribution
        from database.connection import get_session as _getSessionPatron
        from managers import achievementManager as _am
        _s = _getSessionPatron()
        try:
            _am.onTeamContribution(_s, user.id)
            _s.commit()
        except Exception as _e:
            _s.rollback()
            logger.warning(f"Achievement hook failed (patron): {_e}")
        finally:
            _s.close()
        return build_success_response(result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error contributing to team {team_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/teams/{team_id}/facilities/contribute")
def contribute_to_facilities(team_id: int, payload: Dict[str, Any], user: _User = Depends(_getCurrentUser)):
    """Contribute Floobits toward a team's facilities (Markets→Facilities).
    body: {amount, target?: 'treasury'|'upkeep'|'project', facilityKey?, projectId?}.
    Requires auth; favorite team only."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    amount = payload.get("amount")
    if not isinstance(amount, int) or amount <= 0:
        raise HTTPException(status_code=400, detail="'amount' must be a positive integer")
    try:
        result = floosball_app.seasonManager.contributeToFacilities(
            user.id, team_id, amount,
            target=payload.get("target", "treasury"),
            facilityKey=payload.get("facilityKey"),
            projectId=payload.get("projectId"),
        )
        # Achievement hooks — patron (any contribution) + benefactor tiers (cumulative).
        # Facility funding is a team contribution, same as the old /contribute path,
        # which fires these too; without this, funding via facilities never unlocks them.
        from database.connection import get_session as _getSessionFac
        from managers import achievementManager as _am
        _sm = floosball_app.seasonManager
        _cs = _sm.currentSeason.seasonNumber if _sm and _sm.currentSeason else 0
        _s = _getSessionFac()
        try:
            _am.onTeamContribution(_s, user.id)
            if _cs:
                _am.onSeasonTeamContributions(_s, user.id, _cs)
            # Underwriter (secret) — fully funded a bar from empty to full single-handed.
            if isinstance(result, dict) and result.get('soloFunded'):
                _am.recordProgress(_s, user.id, 'underwriter', increment=1)
            _s.commit()
        except Exception as _e:
            _s.rollback()
            logger.warning(f"Achievement hook failed (facility contribution): {_e}")
        finally:
            _s.close()
        return build_success_response(result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error contributing to facilities for team {team_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))



def _teamPayroll(teamId: int) -> int:
    try:
        from managers import payroll
        tm = floosball_app.teamManager if floosball_app else None
        team = next((t for t in (tm.teams if tm else []) if t.id == teamId), None)
        return payroll.seasonPayroll(team) if team else 0
    except Exception:
        return 0


def _salaryEnabled() -> bool:
    # Whether salaries are charging yet, not merely whether the feature exists: the
    # first funded season shows no payroll (docs/TREASURY_PAYROLL_PLAN.md §5).
    from managers import payroll
    return payroll.salariesActive()


def _payrollMinimum() -> int:
    try:
        from managers import payroll
        return payroll.minimumSalary()
    except Exception:
        return 0

def _payrollOutlook(session, teamId: int, season: int):
    """In-season only: whether the team is on course to fall short of next season's
    payroll at the season-end check (docs/TREASURY_PAYROLL_PLAN.md §5). None once the
    check has run for this season (its payment-run marker is written right after) or
    with payroll off."""
    try:
        from database.models import AppSetting
        from managers import payroll, facilitiesManager
        from standings_view import regularSeasonWeeks
        marker = session.query(AppSetting).filter_by(key=facilitiesManager.PAYMENT_RUN_KEY).first()
        if marker and marker.value in (str(season), f"done:{season}"):
            return None
        sm = floosball_app.seasonManager
        tm = floosball_app.teamManager
        team = next((t for t in (tm.teams if tm else []) if t.id == teamId), None)
        weeks = regularSeasonWeeks(sm.currentSeason.schedule) if sm and sm.currentSeason else 0
        shareUnit = facilitiesManager.computeShareUnit(session, season - 1)
        return payroll.payrollOutlook(session, team, season, weeks or 28, shareUnit)
    except Exception as e:
        logger.warning(f"Payroll outlook failed for team {teamId}: {e}")
        return None


@app.get("/api/teams/{team_id}/facilities")
def get_team_facilities(team_id: int):
    """Team facilities state (Markets→Facilities): levels + effects + upkeep,
    open projects with cost/progress, Treasury balance, Appeal, and the current
    share unit. Drives the Facilities page. Public (read-only)."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    from database.connection import get_session
    from database.models import TeamFacility, FacilityProject
    from managers import facilitiesManager
    from constants import FACILITY_CATALOG, FACILITY_MAX_LEVEL
    sm = floosball_app.seasonManager
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    session = get_session()
    try:
        shareUnit = facilitiesManager.computeShareUnit(session, season - 1)
        facRows = session.query(TeamFacility).filter_by(team_id=team_id).all()
        levels = {f.facility_key: f.level for f in facRows}
        openProjRows = session.query(FacilityProject).filter_by(team_id=team_id, status='open').all()
        # A facility fans built this year has its upkeep WAIVED at the next payment run.
        builtThisYear = facilitiesManager.fanBuiltThisYear(session, team_id, season)
        order = facilitiesManager.teamOrder(session, team_id, levels)
        facilities = []
        for f in facRows:
            cfg = FACILITY_CATALOG.get(f.facility_key, {})
            waived = f.facility_key in builtThisYear
            facilities.append({
                'key': f.facility_key,
                'name': cfg.get('name', f.facility_key),
                'level': f.level,
                'maxLevel': FACILITY_MAX_LEVEL,
                'effect': cfg.get('effect'),
                'upgrading': waived,          # kept for older clients: "upkeep waived"
                'builtThisYear': waived,
                'upkeepCost': 0 if waived else facilitiesManager.upkeepCostFloobits(f.level, shareUnit),
                'upkeepFunded': f.upkeep_funded or 0,
                'upgradeCost': facilitiesManager.upgradeCostFloobits(f.level, shareUnit),
            })
        projects = sorted([{
            'id': p.id, 'facilityKey': p.facility_key, 'kind': p.kind,
            'targetLevel': p.target_level,
            'cost': facilitiesManager.projectCostFloobits(p.cost_shares, shareUnit),
            'funded': p.funded, 'openedSeason': p.opened_season,
            'rank': order.index(p.facility_key) + 1 if p.facility_key in order else None,
            # 'now' | 'payment_run' | 'next_season': when a fully funded bar builds
            'buildsAt': facilitiesManager.projectBuildTiming(session, team_id, p.facility_key, season),
        } for p in openProjRows], key=lambda x: x['rank'] or 99)
        return build_success_response({
            'teamId': team_id,
            'treasury': facilitiesManager.getTreasury(session, team_id),
            'appeal': facilitiesManager.computeAppeal(levels),
            'shareUnit': round(shareUnit),
            'facilities': facilities,
            'projects': projects,
            'order': order,
            'paymentRunDone': facilitiesManager.paymentRunDone(session, season),
            # Payroll (docs/TREASURY_PAYROLL_PLAN.md §5): this season's salaries, paid first
            # at the payment run, and what a roster spot costs at least.
            'payroll': _teamPayroll(team_id),
            'minimumSalary': _payrollMinimum(),
            'payrollOutlook': _payrollOutlook(session, team_id, season),
            'salaryEnabled': _salaryEnabled(),
        })
    finally:
        session.close()


@app.get("/api/league/facilities")
def get_league_facilities():
    """Per-team facilities summary for the league graphs: each team's facility
    levels, Appeal (FA-draft signal), Market tier (fanbase band), and fan count.
    Powers the facilities/Appeal comparison + the fan-count chart. Public."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    from database.connection import get_session
    from database.models import TeamFacility, TeamFunding, User as _UserModel
    from managers import facilitiesManager
    from constants import FACILITY_CATALOG
    from sqlalchemy import func
    sm = floosball_app.seasonManager
    tm = floosball_app.teamManager
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    session = get_session()
    try:
        # facility levels per team
        levelsByTeam = {}
        for row in session.query(TeamFacility).all():
            levelsByTeam.setdefault(row.team_id, {})[row.facility_key] = row.level
        # fan counts — total (all-time favoriters) and ACTIVE THIS SEASON. "Active" uses
        # the SAME definition as the GM vote threshold (_snapshotFrontOfficeFans): a
        # favoriter whose most-recent login lands on/after this season's start, i.e. who
        # has shown up at all this season. (Not a rolling N-day window — that undercounts
        # and diverges from the number the rest of the app treats as the fanbase.)
        from database.models import Season as _SeasonModel
        fanCounts = dict(session.query(_UserModel.favorite_team_id, func.count())
                         .filter(_UserModel.favorite_team_id.isnot(None))
                         .group_by(_UserModel.favorite_team_id).all())
        _seasonRow = session.get(_SeasonModel, season)
        _seasonStart = _seasonRow.start_date if _seasonRow else None
        _activeQuery = (session.query(_UserModel.favorite_team_id, func.count())
                        .filter(_UserModel.favorite_team_id.isnot(None),
                                _UserModel.last_login_at.isnot(None)))
        if _seasonStart is not None:
            _activeQuery = _activeQuery.filter(_UserModel.last_login_at >= _seasonStart)
        activeFanCounts = dict(_activeQuery.group_by(_UserModel.favorite_team_id).all())
        # market tier (fanbase label)
        tierByTeam = {r.team_id: r.funding_tier for r in
                      session.query(TeamFunding).filter_by(season=season).all()}
        out = []
        for team in (tm.teams if tm else []):
            levels = levelsByTeam.get(team.id, {})
            st = getattr(team, 'seasonTeamStats', {}) or {}
            out.append({
                'id': team.id,
                'name': team.name,
                'city': getattr(team, 'city', ''),
                'abbr': getattr(team, 'abbr', (team.name or '')[:3].upper()),
                'color': getattr(team, 'color', None),
                'appeal': facilitiesManager.computeAppeal(levels),
                'levels': {k: levels.get(k, 0) for k in FACILITY_CATALOG},
                'fanCount': fanCounts.get(team.id, 0),
                'activeFanCount': activeFanCounts.get(team.id, 0),
                'marketTier': tierByTeam.get(team.id, 'MID_MARKET'),
                '_wp': st.get('winPerc', 0), '_sd': st.get('scoreDiff', 0),
            })
        # Match the real FA draft order (_buildFaDraftOrder): Appeal first, then
        # REVERSE STANDINGS (worse record drafts first, by winPerc then scoreDiff)
        # as the within-Appeal tiebreaker. So the displayed "FA PICK #N" equals the
        # actual draft slot, including for tied teams.
        out.sort(key=lambda t: (-t['appeal'], t['_wp'], t['_sd']))
        for t in out:
            t.pop('_wp', None); t.pop('_sd', None)
        return build_success_response({
            'season': season,
            'facilityCatalog': {k: v.get('name', k) for k, v in FACILITY_CATALOG.items()},
            'teams': out,
        })
    finally:
        session.close()


@app.get("/api/teams/{team_id}/facilities/ranking")
def get_facility_ranking(team_id: int, user: Optional[_User] = Depends(_getOptionalUser)):
    """The team's facility build order from its fans' ranked ballots, and the
    current user's own ranking (owner, 2026-10-22). The payment run funds the
    facilities in `order`, one upgrade per facility per year."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    from database.connection import get_session
    from database.models import TeamFacility
    from managers import facilitiesManager
    from constants import FACILITY_CATALOG, FACILITY_MAX_LEVEL
    sm = floosball_app.seasonManager
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    session = get_session()
    try:
        levels = {f.facility_key: f.level for f in
                  session.query(TeamFacility).filter_by(team_id=team_id).all()}
        ballots = facilitiesManager.teamBallots(session, team_id)
        order = facilitiesManager.combinedOrder(levels, ballots)
        shareUnit = facilitiesManager.computeShareUnit(session, season - 1)
        facilities = []
        for key in order:
            lvl = levels.get(key, 0)
            facilities.append({
                'key': key, 'name': FACILITY_CATALOG[key].get('name', key),
                'level': lvl, 'maxLevel': FACILITY_MAX_LEVEL,
                'maxed': lvl >= FACILITY_MAX_LEVEL,
                'cost': facilitiesManager.upgradeCostFloobits(lvl, shareUnit),
                'upkeep': facilitiesManager.upkeepCostFloobits(min(lvl + 1, FACILITY_MAX_LEVEL), shareUnit),
            })
        mine = facilitiesManager.getRanking(session, team_id, user.id) if user else None
        return build_success_response({
            'teamId': team_id, 'season': season,
            'order': order, 'ballots': len(ballots),
            'facilities': facilities,
            'myRanking': facilitiesManager.normalizeBallot(mine, levels) if mine else None,
        })
    finally:
        session.close()


@app.post("/api/teams/{team_id}/facilities/ranking")
def post_facility_ranking(team_id: int, payload: Dict[str, Any], user: _User = Depends(_getCurrentUser)):
    """Save the user's ranked ballot: every facility key, in priority order. Favorite
    team only. Persists across seasons until changed. body: {ranking: [keys]}."""
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")
    ranking = payload.get("ranking")
    from database.connection import get_session
    from database.models import User as _UserModel, TeamFacility
    from managers import facilitiesManager
    session = get_session()
    try:
        dbUser = session.query(_UserModel).filter_by(id=user.id).first()
        if not dbUser or dbUser.favorite_team_id != team_id:
            raise HTTPException(status_code=400, detail="You can only rank your favorite team's facilities")
        facilitiesManager.setRanking(session, team_id, user.id, ranking)
        session.commit()
        levels = {f.facility_key: f.level for f in
                  session.query(TeamFacility).filter_by(team_id=team_id).all()}
        return build_success_response({
            'teamId': team_id, 'myRanking': ranking,
            'order': facilitiesManager.teamOrder(session, team_id, levels),
        })
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        session.close()


@app.get("/api/teams/{team_id}/projected-funding")
def get_projected_funding(team_id: int):
    """Estimate end-of-season auto-contribution funding for a team.
    Calculates what each fan would contribute if the season ended now,
    based on their current balance and funding percentage.
    Also projects next season's tier after carry-forward decay."""
    import math
    from constants import DEFAULT_FUNDING_PCT, FUNDING_DECAY_RATE, FUNDING_BASELINE_PER_TEAM, FUNDING_TIER_NAMES
    from database.connection import get_session
    from database.models import User, UserCurrency, TeamFunding
    session = get_session()
    try:
        fans = session.query(User).filter(User.favorite_team_id == team_id).all()
        totalProjected = 0
        fanCount = 0
        for fan in fans:
            pct = getattr(fan, 'team_funding_pct', DEFAULT_FUNDING_PCT)
            if pct is None:
                pct = DEFAULT_FUNDING_PCT
            pct = max(0, min(100, pct))
            if pct <= 0:
                continue
            currency = session.query(UserCurrency).filter_by(user_id=fan.id).first()
            balance = currency.balance if currency else 0
            if balance <= 0:
                continue
            contribution = math.floor(balance * pct / 100.0)
            if contribution > 0:
                totalProjected += contribution
                fanCount += 1

        # Compute next-season projected effective funding after decay
        sm = floosball_app.seasonManager if floosball_app else None
        currentSeasonNum = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 1
        currentRec = session.query(TeamFunding).filter_by(
            team_id=team_id, season=currentSeasonNum).first()
        # Next-season projected funding NUMBER (display only): decay this
        # season's effective funding + reset baseline. (The projected TIER is
        # computed separately below from end-of-season effective share, which
        # is the basis the rollover inherits — see teamProjections.)
        currentEffective = (currentRec.effective_funding or 0) if currentRec else 0
        endOfSeasonEffective = currentEffective + totalProjected
        nextSeasonCarried = math.floor(endOfSeasonEffective * FUNDING_DECAY_RATE)
        nextSeasonEffective = FUNDING_BASELINE_PER_TEAM + nextSeasonCarried

        import math as _math
        currentFundingByTeam = {
            r.team_id: r for r in
            session.query(TeamFunding).filter_by(season=currentSeasonNum).all()
        }
        # Fan auto-contributions per team
        projectedByTeam: dict = {}
        allFans = session.query(User).filter(User.favorite_team_id.isnot(None)).all()
        balancesByUser = {
            uc.user_id: uc.balance for uc in
            session.query(UserCurrency).filter(UserCurrency.user_id.in_([f.id for f in allFans])).all()
        }
        for fan in allFans:
            tid = fan.favorite_team_id
            pct = getattr(fan, 'team_funding_pct', DEFAULT_FUNDING_PCT)
            if pct is None:
                pct = DEFAULT_FUNDING_PCT
            pct = max(0, min(100, pct))
            bal = balancesByUser.get(fan.id, 0) or 0
            if pct > 0 and bal > 0:
                projectedByTeam[tid] = projectedByTeam.get(tid, 0) + _math.floor(bal * pct / 100.0)

        # Build every team's projected END-OF-SEASON effective funding for the
        # share-of-league tier calc. The tier a team STARTS next season with is
        # inherited from _assignFundingTiers(thisSeason), which computes
        # share-of-league on each team's *effective_funding* (end of season) —
        # NOT on next season's decayed starting funding. Applying the 50% decay
        # cancels in a ratio anyway, but adding the flat baseline before the
        # ratio compresses every share toward 1.0 and made strong teams
        # under-project (e.g. a 2.0x team forecasting LARGE then landing MEGA).
        # Project the tier on the same end-of-season effective basis the
        # rollover actually uses so the forecast matches the landing exactly.
        allTeamIds = [t.id for t in floosball_app.teamManager.teams] if (floosball_app and floosball_app.teamManager) else []
        teamProjections = []
        for tid in allTeamIds:
            rec = currentFundingByTeam.get(tid)
            teamEndOfSeason = (rec.effective_funding or 0) if rec else 0
            teamEndOfSeason += projectedByTeam.get(tid, 0)
            teamProjections.append((tid, teamEndOfSeason))

        from constants import FUNDING_TIER_THRESHOLDS as _TIER_THRESH
        totalProjLeague = sum(p for _, p in teamProjections)
        fairShareProj = max(1, totalProjLeague / max(1, len(teamProjections)))
        nextSeasonTier = FUNDING_TIER_NAMES[-1]
        for tid, projected in teamProjections:
            if tid == team_id:
                ratio = projected / fairShareProj
                for name in FUNDING_TIER_NAMES:
                    if ratio >= _TIER_THRESH[name]:
                        nextSeasonTier = name
                        break
                break

        return build_success_response({
            "teamId": team_id,
            "projectedAutoContributions": totalProjected,
            "contributingFans": fanCount,
            "totalFans": len(fans),
            "nextSeasonProjectedFunding": nextSeasonEffective,
            "nextSeasonProjectedTier": nextSeasonTier,
            "decayRate": FUNDING_DECAY_RATE,
        })
    except Exception as e:
        logger.error(f"Error calculating projected funding for team {team_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


@app.get("/api/league/markets/history")
def get_league_markets_history():
    """Per-season tier/funding history for every team, all seasons.

    Powers the tier-trajectory chart on the Markets section — shows which
    teams have been climbing and which have been sliding. Returns sparse data
    (teams only appear in seasons where they have a TeamFunding record).
    """
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    from database.connection import get_session
    from database.models import TeamFunding

    tm = floosball_app.teamManager
    if not tm:
        return build_success_response({"seasons": [], "teams": []})

    session = get_session()
    try:
        # Pull every funding record across all seasons, group by team
        rows = session.query(TeamFunding).order_by(
            TeamFunding.team_id, TeamFunding.season
        ).all()

        historyByTeam: Dict[int, List[Dict[str, Any]]] = {}
        seasonSet = set()
        for r in rows:
            seasonSet.add(r.season)
            historyByTeam.setdefault(r.team_id, []).append({
                "season": r.season,
                "tier": r.funding_tier or 'MID_MARKET',
                "tierRank": r.tier_rank or 3,
                "effectiveFunding": r.effective_funding or 0,
            })

        teamsPayload = []
        for team in tm.teams:
            hist = historyByTeam.get(team.id, [])
            teamsPayload.append({
                "id": team.id,
                "name": team.name,
                "city": getattr(team, 'city', ''),
                "abbr": getattr(team, 'abbr', team.name[:3].upper()),
                "color": getattr(team, 'color', '#64748b'),
                "history": hist,
            })

        return build_success_response({
            "seasons": sorted(seasonSet),
            "teams": teamsPayload,
        })
    finally:
        session.close()


@app.get("/api/league/markets")
def get_league_markets():
    """League-wide market & funding view.

    Returns every team with current tier, effective funding, contributing fan
    count, and top patrons (highest-contributing users this season). Used by
    the Markets page to surface tier rankings and social/economic pressure.
    """
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    from database.connection import get_session
    from database.models import User, TeamFunding, CurrencyTransaction, UserCurrency
    from sqlalchemy import func

    tm = floosball_app.teamManager
    sm = floosball_app.seasonManager
    if not tm or not sm or not sm.currentSeason:
        return build_success_response({"season": 0, "teams": []})
    currentSeason = sm.currentSeason.seasonNumber

    session = get_session()
    try:
        # Map: team_id → TeamFunding row
        fundingByTeam = {
            r.team_id: r for r in
            session.query(TeamFunding).filter_by(season=currentSeason).all()
        }

        # Contributing fans per team — users who favorite the team AND
        # contributed floobits at least once this season.
        contributorRows = (
            session.query(
                User.favorite_team_id.label('team_id'),
                func.count(func.distinct(User.id)).label('fan_count'),
            )
            .join(CurrencyTransaction, CurrencyTransaction.user_id == User.id)
            .filter(
                CurrencyTransaction.transaction_type.in_(CONTRIBUTION_TX_TYPES),
                CurrencyTransaction.season == currentSeason,
                User.favorite_team_id.isnot(None),
            )
            .group_by(User.favorite_team_id)
            .all()
        )
        fanCountByTeam = {r.team_id: r.fan_count for r in contributorRows}

        # Total fans per team — every user with favorite_team_id set,
        # whether they've contributed this season or not.
        totalFansRows = (
            session.query(
                User.favorite_team_id.label('team_id'),
                func.count(User.id).label('total_fans'),
            )
            .filter(User.favorite_team_id.isnot(None))
            .group_by(User.favorite_team_id)
            .all()
        )
        totalFansByTeam = {r.team_id: r.total_fans for r in totalFansRows}

        # Top patrons per team — up to 3, by total contributed this season
        patronRows = (
            session.query(
                User.id.label('user_id'),
                User.username.label('username'),
                User.favorite_team_id.label('team_id'),
                func.coalesce(func.sum(-CurrencyTransaction.amount), 0).label('total'),
            )
            .join(CurrencyTransaction, CurrencyTransaction.user_id == User.id)
            .filter(
                CurrencyTransaction.transaction_type.in_(CONTRIBUTION_TX_TYPES),
                CurrencyTransaction.season == currentSeason,
                User.favorite_team_id.isnot(None),
            )
            .group_by(User.id, User.username, User.favorite_team_id)
            .order_by(func.sum(-CurrencyTransaction.amount).desc())
            .all()
        )
        patronsByTeam: Dict[int, List[Dict[str, Any]]] = {}
        for row in patronRows:
            existing = patronsByTeam.setdefault(row.team_id, [])
            if len(existing) < 3 and row.total and row.total > 0:
                existing.append({
                    "userId": row.user_id,
                    "username": row.username or f"User #{row.user_id}",
                    "totalContributed": int(row.total),
                })

        # Previous season tier (movement indicator) + previous season effective
        # funding (current-dot basis — see tierBasisFunding below).
        prevTiers: Dict[int, str] = {}
        prevEffByTeam: Dict[int, int] = {}
        if currentSeason > 1:
            prevRows = session.query(TeamFunding).filter_by(season=currentSeason - 1).all()
            for r in prevRows:
                if r.funding_tier:
                    prevTiers[r.team_id] = r.funding_tier
                prevEffByTeam[r.team_id] = r.effective_funding or 0

        # Project each team's next-season effective funding using the same
        # logic as /api/teams/{id}/projected-funding, but batched for all
        # teams in one pass. Result: projectedTier per team so the markets
        # view can show "where everyone is heading" alongside current tier.
        from constants import (
            DEFAULT_FUNDING_PCT as _DEF_PCT,
            FUNDING_DECAY_RATE as _DECAY,
            FUNDING_BASELINE_PER_TEAM as _BASE,
            FUNDING_TIER_NAMES as _TIER_NAMES,
        )
        import math as _math
        allFans = session.query(User).filter(User.favorite_team_id.isnot(None)).all()
        balancesByUser = {
            uc.user_id: uc.balance for uc in
            session.query(UserCurrency).filter(
                UserCurrency.user_id.in_([f.id for f in allFans] or [0])
            ).all()
        } if allFans else {}
        projectedContribByTeam: Dict[int, int] = {}
        for fan in allFans:
            tid = fan.favorite_team_id
            pct = getattr(fan, 'team_funding_pct', _DEF_PCT)
            if pct is None:
                pct = _DEF_PCT
            pct = max(0, min(100, pct))
            bal = balancesByUser.get(fan.id, 0) or 0
            if pct > 0 and bal > 0:
                projectedContribByTeam[tid] = projectedContribByTeam.get(tid, 0) + _math.floor(bal * pct / 100.0)
        from constants import FUNDING_TIER_THRESHOLDS as _TIER_THRESH
        projectedTierByTeam: Dict[int, str] = {}
        projectedFundingByTeam: Dict[int, int] = {}       # display NUMBER (decayed start funding)
        projectedEndEffectiveByTeam: Dict[int, int] = {}  # tier BASIS (end-of-season effective)
        # Two distinct quantities here:
        #   - projectedFunding (display): NEXT season's STARTING funding after
        #     50% decay + fresh baseline. The real number a team carries in.
        #   - projectedEndEffective (tier basis): this season's projected
        #     END effective funding. The tier a team inherits next season is
        #     _assignFundingTiers(thisSeason) = share-of-league on END
        #     effective_funding, so the projected tier MUST use this basis.
        #     (Decaying first cancels in a ratio, but the flat baseline added
        #     before the ratio compresses shares toward 1.0 and made strong
        #     teams forecast a tier below where they actually land.)
        for team in tm.teams:
            rec = fundingByTeam.get(team.id)
            endOfSeason = (rec.effective_funding or 0) if rec else 0
            endOfSeason += projectedContribByTeam.get(team.id, 0)
            projectedEndEffectiveByTeam[team.id] = endOfSeason
            projectedFundingByTeam[team.id] = _BASE + _math.floor(endOfSeason * _DECAY)
        totalProjLeague = sum(projectedEndEffectiveByTeam.values())
        fairShareProj = max(1, totalProjLeague / max(1, len(projectedEndEffectiveByTeam)))
        for tid, projEnd in projectedEndEffectiveByTeam.items():
            ratio = projEnd / fairShareProj
            tier = _TIER_NAMES[-1]
            for name in _TIER_NAMES:
                if ratio >= _TIER_THRESH[name]:
                    tier = name
                    break
            projectedTierByTeam[tid] = tier

        # Current-dot basis: the funding value each team's LOCKED tier was
        # actually computed from, so the chart's current marker lands inside
        # the band its tier badge displays. During the regular season tiers are
        # INHERITED from last season's effective-funding share; at the offseason
        # recompute they're derived from THIS season's effective funding. The
        # season-start funding (baseline + carried) is NOT that basis — the flat
        # baseline compresses shares and can flip a boundary team's dot into the
        # wrong band. Pick whichever basis (prev-season effective vs this-season
        # effective) reproduces the stored tiers; use ONE uniform basis for all
        # teams so the shared fair-share denominator stays consistent.
        curEffByTeam = {
            t.id: (fundingByTeam[t.id].effective_funding or 0) if fundingByTeam.get(t.id) else 0
            for t in tm.teams
        }
        def _matchRate(basisByTeam: Dict[int, int]) -> float:
            vals = [v for v in basisByTeam.values()]
            mean = (sum(vals) / len(vals)) if vals else 1
            mean = max(1, mean)
            hits = total = 0
            for t in tm.teams:
                rec = fundingByTeam.get(t.id)
                if not rec or not rec.funding_tier:
                    continue
                total += 1
                ratio = basisByTeam.get(t.id, 0) / mean
                got = _TIER_NAMES[-1]
                for name in _TIER_NAMES:
                    if ratio >= _TIER_THRESH[name]:
                        got = name
                        break
                if got == rec.funding_tier:
                    hits += 1
            return hits / total if total else 0.0
        tierBasisByTeam = curEffByTeam
        if prevEffByTeam and _matchRate(prevEffByTeam) >= _matchRate(curEffByTeam):
            tierBasisByTeam = prevEffByTeam

        # Build per-team payload
        tierOrderMap = {'MEGA_MARKET': 1, 'LARGE_MARKET': 2, 'MID_MARKET': 3, 'SMALL_MARKET': 4}
        teamsPayload = []
        for team in tm.teams:
            fundingRec = fundingByTeam.get(team.id)
            tier = fundingRec.funding_tier if fundingRec else 'MID_MARKET'
            prevTier = prevTiers.get(team.id)
            movement = 0
            if prevTier and prevTier in tierOrderMap and tier in tierOrderMap:
                # Lower rank = higher tier, so movement = prev_rank - current_rank
                # Positive = climbed, negative = dropped
                movement = tierOrderMap[prevTier] - tierOrderMap[tier]

            teamsPayload.append({
                "id": team.id,
                "name": team.name,
                "city": getattr(team, 'city', ''),
                "abbr": getattr(team, 'abbr', team.name[:3].upper()),
                "color": getattr(team, 'color', '#64748b'),
                "tier": tier,
                "tierRank": fundingRec.tier_rank if fundingRec else 3,
                "effectiveFunding": fundingRec.effective_funding if fundingRec else 0,
                "baselineFunding": fundingRec.baseline_funding if fundingRec else 0,
                "fanContributions": fundingRec.fan_contributions if fundingRec else 0,
                "carriedFunding": fundingRec.carried_funding if fundingRec else 0,
                # Season-start funding (baseline + carried) — shown in the
                # tooltip and used for the "vs season start" projection delta.
                "tierLockedFunding": (
                    getattr(fundingRec, 'tier_locked_funding', None)
                    or (fundingRec.effective_funding if fundingRec else 0)
                ),
                # Funding value the LOCKED tier was actually derived from —
                # chart's current dot lands here so it always sits inside the
                # band the tier badge displays (see tierBasisByTeam above).
                "tierBasisFunding": tierBasisByTeam.get(team.id, fundingRec.effective_funding if fundingRec else 0),
                "fanCount": fanCountByTeam.get(team.id, 0),
                "totalFans": totalFansByTeam.get(team.id, 0),
                "topPatrons": patronsByTeam.get(team.id, []),
                "tierMovement": movement,  # +1 = climbed one tier, -1 = dropped, 0 = held
                "projectedTier": projectedTierByTeam.get(team.id, tier),
                "projectedFunding": projectedFundingByTeam.get(team.id, fundingRec.effective_funding if fundingRec else 0),
                # Share-of-league basis the projected tier was computed from
                # (projected END-of-season effective funding). The chart plots
                # the projection arrow against this so the arrow always lands
                # in the band the projectedTier badge displays. projectedFunding
                # (decayed) is the display number; this is the ratio basis.
                "projectedShareFunding": projectedEndEffectiveByTeam.get(team.id, fundingRec.effective_funding if fundingRec else 0),
                "record": {
                    "wins": team.seasonTeamStats.get('wins', 0) if hasattr(team, 'seasonTeamStats') else 0,
                    "losses": team.seasonTeamStats.get('losses', 0) if hasattr(team, 'seasonTeamStats') else 0,
                },
            })

        # Sort by tier rank then effective funding desc
        teamsPayload.sort(key=lambda t: (t['tierRank'], -t['effectiveFunding']))

        return build_success_response({
            "season": currentSeason,
            "teams": teamsPayload,
        })
    finally:
        session.close()


@app.get("/api/transactions/recent")
def get_recent_transactions(response: Response):
    """How many trades have settled in the CURRENT week, for the nav badge.

    ⚠️ A SEPARATE, TINY ENDPOINT. The nav renders on every page, and `/api/transactions`
    builds the draft order, the walk-year list and the whole trading block — including
    constructing a `TradeMarket` and pricing every listing in the league. Reusing it for a
    number in the sidebar would run that work on every navigation.

    ⚠️ THE CURRENT WEEK, NOT THE SEASON. A season total only grows, so by week 20 the badge
    reads "31" and means nothing anybody can act on; it has to answer "did something just
    happen". It empties itself at the rollover with no state to track and nothing to mark
    as read.
    """
    if _tradesHidden():
        return build_success_response({"trades": 0})
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    from database.connection import get_session
    from database.models import Trade
    sm = floosball_app.seasonManager
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    week = (sm.currentSeason.currentWeek if sm and sm.currentSeason else 0) or 0
    session = get_session()
    try:
        count = (session.query(Trade)
                 .filter(Trade.season == season, Trade.week == week).count())
    finally:
        session.close()
    response.headers["Cache-Control"] = "public, max-age=30"
    return build_success_response({"season": season, "week": week, "trades": count})


@app.get("/api/transactions")
def get_transactions(response: Response, limit: int = Query(default=60, ge=1, le=200),
                     user: Optional[_User] = Depends(_getOptionalUser)):
    """The league's FRONT-OFFICE DESK — useful year-round, not a trade log.

    Seven sections (owner). ⚠️ FIVE OF THEM ALREADY HAD THEIR DATA: `SeasonRecapEvent`
    holds `rookie_pick | fa_pick | cut | resign | walked | promotion | retirement |
    hof_induction | coach_fire | coach_hire` and production has five seasons of it, while
    the draft order and the walk-year list are both derivable today. Only **trades** and
    **the block** are new.

      rookie draft order     live, from the standings. ⚠️ MUST RE-RENDER WHEN A PICK IS
                             TRADED — the order is WHO PICKS, not whose pick it is.
                             ⚠️ THE ROOKIE DRAFT SPECIFICALLY. This league runs TWO
                             worst-first drafts and the free-agency draft has its own
                             order, which this does not serve. The ownership overlay comes
                             from `draft_picks`, and those are rookie picks — labelling
                             this "draft order" anywhere a reader can see it invites them
                             to read the traded-pick markers as applying to free agency.
      upcoming draft class   through the viewing club's own scouted band, so two fans see
                             different ranges (see /api/draft/class)
      potential free agents  walk-year players. ⚠️ FLAG WHO THE CLUB CANNOT KEEP — 18 of
                             32 clubs are over the re-sign limit, and that is the story
      players on the block   live listings: who is available and what it would take
      trades                 as they happen
      signings and cuts      already written every offseason
      prospect promotions    already written

    ⚠️ THE BLOCK AND THE WALK-YEAR LIST ARE THE SECTIONS WITH EDITORIAL WEIGHT, and the
    ones that make the page worth visiting outside the trade window. "These 33 players are
    leaving for nothing unless someone moves" is a story every week of the season.

    ⚠️ WITH TRADING OFF THE PAGE STAYS, ITS TRADE SECTIONS GO (owner, 2026-10-16). The draft
    order, the class, the walk-years and the moves feed have nothing to do with the market,
    so `_tradesHidden()` empties `trades` and `block`, reports every pick as its own team's
    (rookie drafts ignore pick ownership while trading is off), and drops the roster moves a
    trade forced (recap rows carrying a trade id).
    """
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    from constants import tradingEnabled, RESIGN_LIMIT_PER_OFFSEASON, GM_ACTIVE_WEEK
    from database.connection import get_session
    from database.models import Trade, SeasonRecapEvent, DraftPick

    sm = floosball_app.seasonManager
    tm = floosball_app.teamManager
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    week = (sm.currentSeason.currentWeek if sm and sm.currentSeason else 0) or 0
    teamsById = {getattr(t, 'id', None): t for t in (getattr(tm, 'teams', None) or [])}
    tradesHidden = _tradesHidden()

    def teamBlob(teamId):
        team = teamsById.get(teamId)
        if team is None:
            return None
        return {"id": teamId, "name": team.name,
                "abbr": getattr(team, 'abbr', team.name[:3].upper()),
                "color": getattr(team, 'color', None)}

    # ---- draft order: WHO PICKS, resolved off the ORIGINAL club's finish ----
    order = []
    session = get_session()
    try:
        ranked, orderFinal, playoffSlotsFrom = _rookieDraftOrder()
        # With trading off each team drafts in its own slot (`_rookieDraftSlots`), so a
        # leftover ownership row would show a trade the draft will not honor.
        ownerByOrigin = {} if tradesHidden else {
            r.original_team_id: r.current_owner_id for r in
            session.query(DraftPick).filter_by(season=season, used=False).all()}
        def recordOf(teamId):
            st = getattr(teamsById.get(teamId), 'seasonTeamStats', None) or {}
            return {"wins": int(st.get('wins', 0) or 0),
                    "losses": int(st.get('losses', 0) or 0),
                    "ties": int(st.get('ties', 0) or 0)}

        for slot, originId in enumerate(ranked, start=1):
            ownerId = ownerByOrigin.get(originId, originId)
            order.append({
                "slot": slot,
                "originalTeam": teamBlob(originId),
                # ⚠️ The club that PICKS. A club that traded its pick and finished worst
                # has given away the #1 selection, and this row is where a fan sees it.
                "owner": teamBlob(ownerId),
                "traded": ownerId != originId,
                # ⚠️ THE ORIGINAL CLUB'S RECORD, NOT THE OWNER'S — the slot resolves off
                # where THAT club finishes, so the owner's record explains nothing about
                # why the pick sits here. Without it the order is a list of names in an
                # order a reader cannot account for.
                "record": recordOf(originId),
                # The PICKING club's own record, shown beside its name (owner, 2026-09-30):
                # with only the original club's record in that spot, a traded pick read as
                # the owner's record. The page shows this in the Rec column and moves
                # `record` next to the "via" tag. Equal to `record` when not traded.
                "ownerRecord": recordOf(ownerId),
            })

        trades = [] if tradesHidden else (
            session.query(Trade)
            .filter(Trade.season == season)
            .order_by(Trade.id.desc()).limit(limit).all())
        # ⚠️ RATINGS ARE RESOLVED AT READ TIME, NOT STORED IN THE MANIFEST. The manifest
        # records WHAT changed hands — kind, id, name, detail — and adding a rating to it
        # would only ever help trades settled after the change, while every trade already
        # in the table stayed blank. Looking the player up now also means the figure is the
        # one the rest of the app shows for them.
        #
        # ⚠️ IT IS THEIR RATING NOW, NOT AT THE TIME OF THE TRADE. Nothing snapshots a
        # rating per trade, so this cannot be the latter; for a trade from the current week
        # they are the same number, and further back it reads as how the deal has aged. Do
        # not relabel it "rating at trade" without actually storing one.
        ratingById = _ratingsByPlayerId()
        pickOrigins = _pickOriginsFor(session, trades, teamBlob)

        def withRatings(assets):
            return _tradeAssetsWithRatings(assets, ratingById, pickOrigins)

        tradeRows = [{
            "id": t.id, "week": t.week, "phase": t.phase,
            "teamA": teamBlob(t.team_a_id), "teamB": teamBlob(t.team_b_id),
            "aGave": withRatings((t.assets_json or {}).get('aGave', [])),
            "bGave": withRatings((t.assets_json or {}).get('bGave', [])),
            # The roster moves the trade forced (the buyer's cut, the seller's signing or
            # promotion). Empty for trades settled before they were recorded, and for swaps.
            "moves": _tradeMoves(t, teamBlob, ratingById),
            # Why each side did it. Null on trades settled before the columns existed.
            "trigger": getattr(t, 'trigger', None),
            "sellerWhy": getattr(t, 'seller_why', None),
            "buyerWhy": getattr(t, 'buyer_why', None),
        } for t in trades]

        moveTypes = ('fa_pick', 'cut', 'resign', 'walked', 'promotion',
                     'rookie_pick', 'retirement')
        if not tradesHidden:
            # ⚠️ SETTLED TRADES BELONG IN THE ACTIVITY FEED (owner, 2026-11-04). A trade
            # writes one recap row per side; they are folded into ONE row below, carrying
            # both sides, so it sits in the timeline where it happened.
            moveTypes = moveTypes + ('trade',)
        movesQuery = (session.query(SeasonRecapEvent)
                      .filter(SeasonRecapEvent.season == season,
                              SeasonRecapEvent.event_type.in_(moveTypes)))
        if tradesHidden:
            # A cut, signing or promotion a trade forced carries the trade's id.
            movesQuery = movesQuery.filter(SeasonRecapEvent.trade_id.is_(None))
        moves = movesQuery.order_by(SeasonRecapEvent.id.desc()).limit(limit).all()
        feedTradeIds = {m.trade_id for m in moves if m.event_type == 'trade' and m.trade_id}
        feedTrades = {t.id: t for t in trades if t.id in feedTradeIds}
        missing = feedTradeIds - set(feedTrades)
        if missing:
            feedTrades.update({t.id: t for t in session.query(Trade).filter(Trade.id.in_(missing))})
        feedOrigins = _pickOriginsFor(session, list(feedTrades.values()), teamBlob)
        moveRows, seenTrades = [], set()
        for m in moves:
            if m.event_type == 'trade':
                t = feedTrades.get(m.trade_id)
                if t is None or t.id in seenTrades:
                    continue
                seenTrades.add(t.id)
                moveRows.append({
                    "type": "trade", "team": None, "playerId": None, "player": None,
                    "position": None, "rating": None, "detail": None,
                    "trade": {
                        "id": t.id, "teamA": teamBlob(t.team_a_id), "teamB": teamBlob(t.team_b_id),
                        "aGave": _tradeAssetsWithRatings((t.assets_json or {}).get('aGave', []),
                                                         ratingById, feedOrigins),
                        "bGave": _tradeAssetsWithRatings((t.assets_json or {}).get('bGave', []),
                                                         ratingById, feedOrigins),
                    },
                })
                continue
            moveRows.append({
                "type": m.event_type, "team": teamBlob(m.team_id) or {"name": m.team_name},
                "playerId": m.player_id, "player": m.player_name,
                "position": m.position, "rating": m.rating, "detail": m.detail,
            })
    finally:
        session.close()

    # ---- walk-year players, and who may leave ----
    # ⚠️ THE GM'S OWN RE-SIGN DECISION, PROJECTED (`SeasonManager.projectedResigns`, owner
    # 2026-10-22). This used to keep each team's two highest-rated walk-year players,
    # which ignores position: the Strangers showed their 91 kicker as kept over an 80
    # receiver the GM values at nearly twice as much. It is a projection, so a player
    # the GM is not expected to re-sign MAY leave (`mayLeave`); the decision is made at
    # the start of the offseason. Falls back to the rating guess only if the projection
    # is unavailable.
    projected = {}
    try:
        projected = sm.projectedResigns() if sm is not None else {}
    except Exception as e:
        logger.debug(f"re-sign projection unavailable: {e}")
    expiring = []
    for team in getattr(tm, 'teams', None) or []:
        walkers = [p for p in (getattr(team, 'rosterDict', None) or {}).values()
                   if p is not None and (getattr(p, 'termRemaining', 99) or 99) <= 1
                   and not getattr(p, 'willRetire', False)]
        overLimit = max(0, len(walkers) - int(RESIGN_LIMIT_PER_OFFSEASON))
        for rank, p in enumerate(sorted(walkers,
                                        key=lambda x: getattr(x, 'playerRating', 0))):
            pid = getattr(p, 'id', None)
            mayLeave = ((not projected[pid]) if pid in projected
                        else overLimit > 0 and rank < overLimit)
            expiring.append({
                "playerId": pid, "name": p.name,
                "position": p.position.name,
                "rating": round(getattr(p, 'playerRating', 0), 1),
                "team": teamBlob(getattr(team, 'id', None)),
                "mayLeave": mayLeave,
                # The old name, for clients that still read it. Same value.
                "cannotKeep": mayLeave,
            })

    # ---- the block ----
    # ⚠️ A CLOSED MARKET SERVES NO ROWS. `listingsFor` holds only the OPENING half of the
    # window, so calling it directly gave a market with no deadline: measured on production
    # at week 28, six weeks past it, this pane served 29 live listings for trades that could
    # not happen. The window now comes from `tradeManager.tradeWindowState`, the same
    # predicate `runWeeklyPass` gates on, so the table and the market cannot disagree.
    # ⚠️ THE OFFSEASON IS OPEN AND ITS WEEK NUMBER DOES NOT SAY SO — `currentWeek` sits at
    # the end of the regular season all the way through it, which reads as "deadline passed".
    # `_offseasonFlowPhase` is what distinguishes the two, and None is the market's own
    # calling convention for an offseason pass.
    from managers.tradeManager import tradeWindowState, TRADE_WINDOW_OPEN
    inOffseason = getattr(sm, '_offseasonFlowPhase', None) is not None
    windowWeek = None if inOffseason else (week or 1)
    windowState = tradeWindowState(windowWeek)

    block = []
    tradingOn = tradingEnabled()
    if not tradesHidden and windowState == TRADE_WINDOW_OPEN and sm and sm.currentSeason:
        try:
            from managers.tradeManager import TradeMarket
            brain = sm._foBrainForOffseason()
            brain.season, brain.week = season, week or 1
            orderIds, _final, _from = _rookieDraftOrder()
            market = TradeMarket(floosball_app.playerManager, tm, brain, season, windowWeek,
                                 draftOrder=orderIds)
            for team in getattr(tm, 'teams', None) or []:
                for listing in market.listingsFor(team):
                    block.append({
                        "playerId": getattr(listing.player, 'id', None),
                        "name": listing.player.name,
                        "position": listing.player.position.name,
                        "rating": round(getattr(listing.player, 'playerRating', 0), 1),
                        "team": teamBlob(getattr(team, 'id', None)),
                        "reason": listing.trigger,
                        "ask": round(listing.ask, 1),
                    })
        except Exception as e:
            logger.warning(f"Could not build the block: {e}")

    response.headers["Cache-Control"] = _perUserCacheControl(user, "public, max-age=30")
    return build_success_response({
        "season": season,
        "week": week,
        "tradingEnabled": bool(tradingOn),
        # The UI owns the wording; the sim owns the rule. Shipping a state rather than a
        # sentence keeps the window in one place instead of re-derived on the client.
        "tradeWindow": {"open": windowState == TRADE_WINDOW_OPEN,
                        "state": windowState,
                        "deadlineWeek": int(GM_ACTIVE_WEEK)},
        "draftOrder": order,
        # False until the Floos Bowl is played. The slots from `draftPlayoffSlotsFrom` on
        # belong to playoff teams and keep moving until then; the page says so.
        "draftOrderFinal": orderFinal,
        "draftPlayoffSlotsFrom": playoffSlotsFrom,
        "expiring": expiring,
        "block": block,
        "trades": tradeRows,
        "moves": moveRows,
    })


def _ratingsByPlayerId() -> dict:
    """Every active player's CURRENT rating by id, for decorating trade manifests.

    ⚠️ Current, not at the time of the trade: nothing snapshots a rating per trade, so
    further back the figure reads as how the deal has aged. See `get_transactions`.
    """
    out = {}
    pm = floosball_app.playerManager if floosball_app else None
    for p in (getattr(pm, 'activePlayers', None) or []):
        pid = getattr(p, 'id', None)
        if pid is not None:
            out[pid] = round(getattr(p, 'playerRating', 0) or 0, 1)
    return out


def _withContractInfo(assets, playersById, pickOutlooks=None) -> list:
    """Trade-vote assets with what a voter needs to judge them (owner, 2026-11-04: fans
    were frustrated by trades that sent away picks, not knowing what those picks were
    likely to become). Every piece carries `expectedRating`, what it can be expected to be,
    which the card shows as stars (owner, 2026-11-04): a roster player's next-season rating
    (his projected settling point while still developing), a prospect's projected rating, a
    pick's `outlook.expected`. Behind the card's Why?: a roster player's seasons left,
    career stage (the profile's `computeCareerStage`) and next season; a prospect's range
    and the seasons left to make the roster; what a pick is likely to fetch
    (`_pickOutlooks`). Current values, like the ratings: an open vote
    is about the players as they are now."""
    pm = floosball_app.playerManager if floosball_app else None
    for a in assets:
        if a.get('kind') == 'pick':
            outlook = (pickOutlooks or {}).get(a.get('id'))
            if outlook:
                a['outlook'] = outlook
                if outlook.get('expected') is not None:
                    a['expectedRating'] = outlook['expected']
            continue
        player = (playersById or {}).get(a.get('id')) if a.get('kind') in ('player', 'prospect') else None
        if player is None:
            continue
        pos = getattr(getattr(player, 'position', None), 'name', None)
        if pos:
            a['position'] = pos
        if a.get('kind') == 'prospect' or getattr(player, 'is_prospect', False):
            proj = _prospectProjection(player)
            if proj:
                a['projection'] = {"low": proj["low"], "high": proj["high"]}
                a['expectedRating'] = proj["expected"]
            from constants import PROSPECT_DEVELOPMENT_WINDOW
            left = int(PROSPECT_DEVELOPMENT_WINDOW) - int(getattr(player, 'prospect_seasons', 0) or 0)
            a['windowLeft'] = max(0, left)
            continue
        term = getattr(player, 'termRemaining', None)
        if term is not None:
            a['termRemaining'] = int(term)
        a['seasonsPlayed'] = int(getattr(player, 'seasonsPlayed', 0) or 0)
        try:
            if pm is not None:
                a['careerStage'] = pm.computeCareerStage(player)
        except Exception:
            pass
        # A rising player's next season reads his public projection: the sim's own
        # development aims at his TRUE skill, hidden talent included, which fans must not
        # see until it is revealed (fixed 2026-11-05). Past his peak the aging model is
        # public, so it reads that.
        if _stillRising(player):
            pub = _prospectProjection(player)
            if pub:
                a['nextSeason'] = int(round(max(pub["expected"], float(getattr(player, 'playerRating', 0) or 0))))
        else:
            try:
                from constants import DEV_LUCK_NEUTRAL_BIAS
                a['nextSeason'] = int(player.computeNextSeasonRating(int(round(DEV_LUCK_NEUTRAL_BIAS))))
            except Exception:
                pass
        if a.get('careerStage') == 'developing':
            proj = _prospectProjection(player)
            if proj and proj["high"] > proj["low"]:
                a['projection'] = {"low": proj["low"], "high": proj["high"]}
                a['expectedRating'] = proj["expected"]
        if 'expectedRating' not in a and a.get('nextSeason') is not None:
            a['expectedRating'] = a['nextSeason']
    return assets


def _pickTypical(slot: float):
    """What a pick around this slot typically becomes (`PICK_OUTCOME_BY_SLOT`), or None."""
    from constants import PICK_OUTCOME_BY_SLOT
    k = int(round(slot))
    for (lo, hi), median, three, four in PICK_OUTCOME_BY_SLOT:
        if lo <= k <= hi:
            return {"band": [lo, hi], "medianBest": median,
                    "threeStarShare": three, "fourStarShare": four}
    return None


def _pickOutlooks(session, trades, season: int) -> dict:
    """{pickId: what a voter needs to judge the pick} for every pick in these trades.

    {draftSeason, draftsOut, slot, slotFinal, expectedSlot, classProspect, typical}:
    a pick in the upcoming draft (`draftsOut` 0) carries the original team's slot in the
    draft order (`_rookieDraftOrder`) and the class prospect at that rank by the public
    consensus, which is roughly who is there. A later pick carries the slot it is expected
    to land at (`trading.expectedPickSlot`, the market's own regression of today's
    standing toward the middle), since its class does not exist yet. Both carry what a pick
    around that slot typically becomes on the current prospect model (`_pickTypical`).
    ⚠️ NOT the league's own drafts: those ran under the prospect model before hidden talent
    and the 48-player class (owner, 2026-11-04)."""
    import trading
    from database.models import DraftPick
    ids = {a.get('id') for t in trades for side in ('aGave', 'bGave')
           for a in ((t.assets_json or {}).get(side) or [])
           if a.get('kind') == 'pick' and a.get('id') is not None}
    if not ids:
        return {}
    try:
        picks = session.query(DraftPick.id, DraftPick.season, DraftPick.original_team_id).filter(
            DraftPick.id.in_(ids)).all()
    except Exception:
        return {}
    try:
        order, final, _ = _rookieDraftOrder()
    except Exception:
        order, final = [], False
    n = len(order) or 32
    pm = floosball_app.playerManager if floosball_app else None
    klass = None
    out = {}
    for pid, pickSeason, orig in picks:
        draftsOut = int(pickSeason or 0) - int(season or 0)
        slotNow = (order.index(orig) + 1) if orig in order else None
        entry = {"draftSeason": pickSeason, "draftsOut": draftsOut}
        if slotNow is None:
            out[pid] = entry
            continue
        if draftsOut <= 0:
            entry["slot"] = slotNow
            entry["slotFinal"] = bool(final)
            expected = float(slotNow)
            if klass is None:
                klass = []
                for p in (getattr(pm, 'activePlayers', None) or []):
                    if getattr(p, 'is_upcoming_rookie', False):
                        proj = _prospectProjection(p)
                        if proj:
                            klass.append((proj["expected"], proj, p))
                klass.sort(key=lambda x: -x[0])
            if klass:
                _, proj, p = klass[min(slotNow, len(klass)) - 1]
                entry["classProspect"] = {
                    "rank": min(slotNow, len(klass)), "classSize": len(klass),
                    "expected": proj["expected"], "low": proj["low"], "high": proj["high"]}
        else:
            expected = trading.expectedPickSlot(slotNow, draftsOut, n)
            entry["expectedSlot"] = int(round(expected))
        typical = _pickTypical(expected)
        if typical:
            entry["typical"] = typical
        # ⚠️ ONE MEASURE FOR BOTH: the consensus projection at that slot, the real class's
        # where it exists, else an average class's (`PICK_CONSENSUS_BY_SLOT`). The typical
        # outcome reads higher and made every future pick look better than this year's.
        from constants import PICK_CONSENSUS_BY_SLOT
        if entry.get("classProspect"):
            entry["expected"] = entry["classProspect"]["expected"]
        else:
            k = min(len(PICK_CONSENSUS_BY_SLOT), max(1, int(round(expected))))
            entry["expected"] = PICK_CONSENSUS_BY_SLOT[k - 1]
        out[pid] = entry
    return out


class _TradeVoteRequest(BaseModel):
    approve: Optional[bool] = None      # True yes, False no, None withdraws the vote


def _tradeVoteRow(session, p, teamBlob, ratingById, pickOrigins, myVotes, playersById=None,
                  pickOutlooks=None) -> dict:
    """One trade proposal for the Transactions page: what each side gives, why, when the
    vote closes, the tally against the rule and the caller's own vote."""
    from managers import tradeVotes
    assets = p.assets_json or {}
    lj, bj = p.listing_json or {}, p.bid_json or {}
    if p.status == tradeVotes.OPEN:
        v = tradeVotes.tally(session, p)
    else:
        v = dict(p.result_json or {})
    teams = v.get('teams') or {}
    def teamTally(tid):
        t = teams.get(tid) or teams.get(str(tid)) or {}
        return {"fans": t.get('fans', 0), "need": t.get('need', 0),
                "yes": t.get('yes', 0), "no": t.get('no', 0)}
    return {
        "id": p.id, "season": p.season, "week": p.week, "phase": p.phase,
        "status": p.status, "closeKind": p.close_kind, "closesAt": _utcIso(p.closes_at),
        "resolvedAt": _utcIso(p.resolved_at), "tradeId": p.trade_id,
        "teamA": teamBlob(p.team_a_id), "teamB": teamBlob(p.team_b_id),
        "aGave": _withContractInfo(
            _tradeAssetsWithRatings(assets.get('aGave', []), ratingById, pickOrigins), playersById,
            pickOutlooks),
        "bGave": _withContractInfo(
            _tradeAssetsWithRatings(assets.get('bGave', []), ratingById, pickOrigins), playersById,
            pickOutlooks),
        "trigger": lj.get('trigger'), "sellerWhy": lj.get('why'), "buyerWhy": bj.get('why'),
        "tally": {"yes": v.get('yes', 0), "no": v.get('no', 0),
                  "passing": bool(v.get('passed')), "reason": v.get('reason'),
                  "teamA": teamTally(p.team_a_id), "teamB": teamTally(p.team_b_id)},
        "note": (p.result_json or {}).get('note') if p.status != tradeVotes.OPEN else None,
        "myVote": myVotes.get(p.id),
    }


@app.get("/api/trade-votes")
def get_trade_votes(response: Response, user: Optional[_User] = Depends(_getOptionalUser)):
    """Trades waiting on the fans' approval vote, and this season's closed ones
    (`managers/tradeVotes.py`). Everyone signed in can vote on every trade; see
    `constants.py` "Fan approval votes on trades" for the rule. Tallies are shown while a
    vote is open, so a team's fans can see how far they are from their bar. Hidden with
    the rest of trading while it is off."""
    response.headers["Cache-Control"] = _perUserCacheControl(user, "public, max-age=15")
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    if _tradesHidden():
        return build_success_response({"open": [], "closed": [], "enabled": False})
    from constants import tradeVotesEnabled
    from database.connection import get_session
    from database.models import TradeProposal, TradeVote
    from managers import tradeVotes

    sm, tm = floosball_app.seasonManager, floosball_app.teamManager
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    teamsById = {getattr(t, 'id', None): t for t in (getattr(tm, 'teams', None) or [])}

    def teamBlob(teamId):
        team = teamsById.get(teamId)
        if team is None:
            return None
        return {"id": teamId, "name": team.name,
                "abbr": getattr(team, 'abbr', team.name[:3].upper()),
                "color": getattr(team, 'color', None)}

    session = get_session()
    try:
        rows = (session.query(TradeProposal)
                .filter((TradeProposal.status == tradeVotes.OPEN)
                        | (TradeProposal.season >= season - 1))
                .order_by(TradeProposal.id.desc()).limit(80).all())
        myVotes = {}
        if user is not None and rows:
            myVotes = {pid: bool(a) for pid, a in session.query(
                TradeVote.proposal_id, TradeVote.approve).filter(
                TradeVote.user_id == user.id,
                TradeVote.proposal_id.in_([r.id for r in rows])).all()}
        ratingById = _ratingsByPlayerId()
        pickOrigins = _pickOriginsFor(session, rows, teamBlob)
        pm = floosball_app.playerManager
        playersById = {getattr(pl, 'id', None): pl
                       for pl in (getattr(pm, 'activePlayers', None) or [])}
        # Only an open vote is about the pick as it stands; a closed one's draft has moved on.
        pickOutlooks = _pickOutlooks(
            session, [r for r in rows if r.status == tradeVotes.OPEN], season)
        out = [_tradeVoteRow(session, r, teamBlob, ratingById, pickOrigins, myVotes,
                             playersById, pickOutlooks if r.status == tradeVotes.OPEN else None)
               for r in rows if r.status != tradeVotes.EXPIRED]
        return build_success_response({
            "open": [r for r in out if r["status"] == tradeVotes.OPEN],
            "closed": [r for r in out if r["status"] != tradeVotes.OPEN][:30],
            "enabled": tradeVotesEnabled(),
            "myTeamId": getattr(user, 'favorite_team_id', None) if user else None,
        })
    finally:
        session.close()


@app.post("/api/trade-votes/{proposal_id}/vote")
def cast_trade_vote(proposal_id: int, req: _TradeVoteRequest,
                    user: _User = Depends(_getCurrentUser)):
    """Vote yes or no on an open trade, change the vote, or withdraw it (`approve: null`)."""
    if _tradesHidden():
        raise HTTPException(404, "Trading is off")
    from datetime import datetime as _dt
    from database.connection import get_session
    from database.models import TradeProposal, TradeVote
    from managers import tradeVotes
    session = get_session()
    try:
        p = session.get(TradeProposal, proposal_id)
        if p is None:
            raise HTTPException(404, "No such trade")
        if p.status != tradeVotes.OPEN:
            raise HTTPException(409, "This vote has closed")
        row = session.query(TradeVote).filter_by(proposal_id=p.id, user_id=user.id).first()
        if req.approve is None:
            if row is not None:
                session.delete(row)
        elif row is None:
            session.add(TradeVote(proposal_id=p.id, user_id=user.id, approve=bool(req.approve)))
        else:
            row.approve = bool(req.approve)
            row.updated_at = _dt.utcnow()
        session.commit()
        v = tradeVotes.tally(session, p)
        return build_success_response({
            "id": p.id, "myVote": req.approve,
            "tally": {"yes": v['yes'], "no": v['no'], "passing": v['passed'],
                      "reason": v['reason']}})
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Trade vote failed: {e}")
        raise HTTPException(500, "Could not record the vote")
    finally:
        session.close()


def _tradeAssetsWithRatings(assets, ratingById, pickOrigins=None) -> list:
    """A trade manifest side with each player/prospect's current rating attached, and each
    pick's ORIGINAL team (`pickOrigins`, from `_pickOriginsFor`).

    ⚠️ A PICK IS NAMED BY WHOSE PICK IT IS. The manifest names every pick "S8 R1 pick",
    which cannot say whether it is the seller's own or one it acquired: reported on prod as
    the Melons appearing to receive a pick the Strangers never sent, when it was the Rocks'
    pick the Strangers had bought a season earlier. Read from `draft_picks` at serve time,
    so every trade already in the table is labeled too."""
    out = []
    for a in (assets or []):
        a = dict(a)
        if a.get('kind') in ('player', 'prospect'):
            rating = ratingById.get(a.get('id'))
            if rating:
                a['rating'] = rating
        elif a.get('kind') == 'pick' and pickOrigins:
            origin = pickOrigins.get(a.get('id'))
            if origin:
                a['originalTeam'] = origin
        out.append(a)
    return out


def _pickOriginsFor(session, trades, teamBlob) -> dict:
    """{pickId: original team blob} for every pick piece in these trades, in one query."""
    from database.models import DraftPick
    ids = set()
    for t in trades:
        for side in ('aGave', 'bGave'):
            for a in ((t.assets_json or {}).get(side) or []):
                if a.get('kind') == 'pick' and a.get('id') is not None:
                    ids.add(a.get('id'))
    if not ids:
        return {}
    try:
        rows = session.query(DraftPick.id, DraftPick.original_team_id).filter(
            DraftPick.id.in_(ids)).all()
    except Exception:
        return {}
    return {pid: teamBlob(orig) for pid, orig in rows if orig is not None}


def _rookieDraftOrder() -> tuple:
    """(teamIds worst-first, final, playoffSlotsFrom) for the rookie draft.

    ⚠️ THE REAL ORDER WHERE IT EXISTS. From the end of the regular season the sim builds
    `freeAgencyOrder` itself — the non-playoff teams, then each playoff round's losers as
    they go out, then the Floos Bowl runner-up and champion — and that is what the draft
    walks. This used to re-sort the whole league by win% alone (ties by team id), which
    ignored the playoffs entirely and disagreed with the draft the moment it ran.

    Teams the real order has not reached yet (still alive in the playoffs, or the whole
    league during the regular season) are PROJECTED with the same rules: the projected
    non-qualifiers (`standings_view.seedLeague`) before the qualifiers, each group by
    `seeding.draftOrderKey`. `final` is True once every team is in the real order.
    """
    from standings_view import projectedDraftOrder
    sm = floosball_app.seasonManager if floosball_app else None
    tm = floosball_app.teamManager if floosball_app else None
    teams = [t for t in (getattr(tm, 'teams', None) or []) if getattr(t, 'id', None) is not None]
    playoffSlotsFrom = len(teams) - len(teams) // 2 + 1
    ids, final = projectedDraftOrder(
        teams, getattr(getattr(floosball_app, 'leagueManager', None), 'leagues', None),
        getattr(getattr(sm, 'currentSeason', None), 'freeAgencyOrder', None))
    return ids, final, playoffSlotsFrom


@app.get("/api/draft/class")
def get_draft_class(response: Response,
                    user: Optional[_User] = Depends(_getOptionalUser)):
    """This season's rookie class, with each player's TRUE projection.

    The class is generated at SEASON START and drafted in the offseason, so it is
    visible and scoutable all season long. That visibility is what makes a pick a
    tradeable asset with a known shape — "this year has a 99-potential quarterback at
    the top, so pick 1 is precious" — and it runs the bottom-feeder story all year
    rather than for one afternoon.

    ⚠️ FANS SEE THE TRUE EXPECTED AND CEILING (see `_prospectProjection`). The clubs
    still guess: each drafts off its own scouted board, which is never shown.
    """
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    club = _viewingClubFor(user)
    sm = floosball_app.seasonManager
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    week = (sm.currentSeason.currentWeek if sm and sm.currentSeason else 0) or 0

    # ⚠️ A PROSPECT RANKING, NOT A MOCK DRAFT (owner, 2026-11-04): ordered by the public
    # read of what each prospect is worth, with no team attached. A mock draft read as a
    # team's pick. The rank is the list order.
    try:
        # Only the public consensus read, so no GM brain (building the desk brain here
        # also opened a database session it never closed).
        ranked = floosball_app.playerManager.prospectRanking()
    except Exception as e:
        logger.warning(f"prospect ranking unavailable: {e}")
        ranked = sorted((p for p in floosball_app.playerManager.activePlayers
                         if getattr(p, 'is_upcoming_rookie', False)),
                        key=lambda p: -(getattr(p, 'playerRating', 0) or 0))
    # A scouting report per prospect, from the public projection against the starters at
    # each position (`scouting_report`, owner 2026-11-04). The peer tables are built once.
    import scouting_report
    try:
        peers = scouting_report.buildPeerTables(floosball_app.playerManager.activePlayers)
    except Exception as e:
        logger.warning(f"scouting peers unavailable: {e}")
        peers = None

    def _report(p):
        if peers is None:
            return None
        try:
            return scouting_report.scoutingReport(p, peers)
        except Exception:
            return None
    # ⚠️ KICKERS ARE NOT DRAFTED (owner, 2026-11-20): no pick takes one while another rookie
    # is left, and every undrafted kicker becomes a free agent. A numbered spot in the
    # ranking would promise a pick that never comes, so kickers follow everyone else,
    # unranked, flagged `headedToFreeAgency`.
    def _isKicker(p):
        return getattr(getattr(p, 'position', None), 'name', None) == 'K'
    ranked = [p for p in ranked if not _isKicker(p)] + [p for p in ranked if _isKicker(p)]
    entries = []
    for p in ranked:
        kicker = _isKicker(p)
        entries.append({
            "playerId": getattr(p, 'id', None),
            "name": p.name,
            "position": p.position.name,
            "rating": round(getattr(p, 'playerRating', 0), 1),
            "tier": p.playerTier.name if hasattr(p, 'playerTier') else None,
            "projection": _prospectProjection(p),
            "scoutingReport": _report(p),
            "rank": None if kicker else len(entries) + 1,
            "headedToFreeAgency": kicker,
        })
    response.headers["Cache-Control"] = _perUserCacheControl(user, "public, max-age=60")
    return build_success_response({
        "season": season,
        "week": week,
        "viewingTeamId": getattr(club, 'id', None) if club else None,
        "classSize": len(entries),
        "prospects": entries,
    })


@app.get("/api/teams/{team_id}/prospects")
def get_team_prospects(team_id: int, response: Response,
                       user: Optional[_User] = Depends(_getOptionalUser)):
    """Prospects stashed in this team's pipeline.

    Surfaces the full list with development context so the UI can show progress,
    window remaining, and promotion readiness. Ordered by rating desc.
    """
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    tm = floosball_app.teamManager
    team = tm.getTeamById(team_id) if tm else None
    if not team:
        raise HTTPException(404, "Team not found")

    from constants import (PROSPECT_DEVELOPMENT_WINDOW, PROSPECT_PROMOTION_RATING_THRESHOLD,
                           PROSPECT_SLOT_CAP_PER_POSITION)
    from database.connection import get_session
    from database.models import PlayerRatingHistory

    # Pull every prospect's rating history in one batched query so the UI can
    # render a sparkline without N extra fetches.
    prospectList = list(getattr(team, 'prospects', []))
    historyByPlayer: Dict[int, List[Dict[str, int]]] = {}
    if prospectList:
        session = get_session()
        try:
            rows = session.query(PlayerRatingHistory).filter(
                PlayerRatingHistory.player_id.in_([p.id for p in prospectList])
            ).order_by(PlayerRatingHistory.player_id, PlayerRatingHistory.season).all()
            for r in rows:
                historyByPlayer.setdefault(r.player_id, []).append({
                    "season": r.season,
                    "rating": r.rating,
                })
        finally:
            session.close()

    prospects = []
    for p in prospectList:
        rating = round(getattr(p, 'playerRating', 0), 1)
        posName = p.position.name if hasattr(p.position, 'name') else str(p.position)
        # Build a series including the current (live) rating as the latest
        # point, tagged with the current season. For rookies with no prior
        # history, this produces a single-point series.
        history = list(historyByPlayer.get(p.id, []))
        sm = floosball_app.seasonManager
        currentSeasonNum = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
        if currentSeasonNum and (not history or history[-1]["season"] != currentSeasonNum):
            history.append({"season": currentSeasonNum, "rating": int(round(rating))})
        prospectSeasonsElapsed = getattr(p, 'prospect_seasons', 0) or 0
        # draftSeason = the season the prospect entered the pipeline.
        # prospect_seasons increments at each offseason, so during season N a
        # prospect with prospect_seasons=0 was drafted into season N.
        draftSeason = currentSeasonNum - prospectSeasonsElapsed if currentSeasonNum else None
        prospects.append({
            "playerId": p.id,
            "name": p.name,
            "position": posName,
            "rating": rating,
            "tier": p.playerTier.name if hasattr(p, 'playerTier') else None,
            "prospectSeasons": prospectSeasonsElapsed,
            "seasonsRemaining": max(0, PROSPECT_DEVELOPMENT_WINDOW - prospectSeasonsElapsed),
            "draftSeason": draftSeason,
            "isUndrafted": bool(getattr(p, 'is_undrafted', False)),
            "ratingHistory": history,
            # ⚠️ THE CLUB'S OWN READ, NOT THE TRUTH. A team page shows THAT club's
            # scouting — which is why the band comes from `team` here and from the
            # viewer's favourite club everywhere else.
            "projection": _prospectProjection(p),
        })
    prospects.sort(key=lambda x: -x['rating'])
    # The band is this club's, not the caller's, so it is the same for every reader —
    # but it still moves week to week as the band narrows, so it cannot be cached long.
    response.headers["Cache-Control"] = "public, max-age=60"
    return build_success_response({
        "teamId": team_id,
        "prospects": prospects,
        # ⚠️ READ, NOT MIRRORED. This was the literal `2` with a comment saying it
        # mirrored the constant, sitting between two lines that import theirs — so the
        # frontend would have kept drawing two slots the day the cap moved, and the
        # comment would have kept insisting it was in sync.
        "slotCapPerPosition": PROSPECT_SLOT_CAP_PER_POSITION,
        "developmentWindow": PROSPECT_DEVELOPMENT_WINDOW,
        "promotionThreshold": PROSPECT_PROMOTION_RATING_THRESHOLD,
    })


@app.get("/api/players/{player_id}/rating-history")
def get_player_rating_history(player_id: int):
    """Rating trajectory for a single player across every season played.

    Returns an ordered list of {season, rating} points — one per season where
    a snapshot exists. The current season's live rating is appended as the
    latest point if not yet snapshotted.
    """
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    from database.connection import get_session
    from database.models import PlayerRatingHistory

    session = get_session()
    try:
        rows = session.query(PlayerRatingHistory).filter_by(
            player_id=player_id
        ).order_by(PlayerRatingHistory.season).all()
        history = [
            {"season": r.season, "rating": r.rating,
             "offensiveRating": r.offensive_rating, "defensiveRating": r.defensive_rating}
            for r in rows
        ]
    finally:
        session.close()

    # Append the current live rating as the latest point so the sparkline
    # reflects in-season state even before the next snapshot fires
    sm = floosball_app.seasonManager
    pm = floosball_app.playerManager
    currentSeasonNum = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    player = pm.getPlayerById(player_id) if hasattr(pm, 'getPlayerById') else None
    if player is None:
        # fallback — scan activePlayers
        player = next((p for p in pm.activePlayers if p.id == player_id), None)
    if player is not None and currentSeasonNum:
        currentRating = int(round(getattr(player, 'playerRating', 0) or 0))
        if not history or history[-1]["season"] != currentSeasonNum:
            history.append({
                "season": currentSeasonNum, "rating": currentRating,
                "offensiveRating": getattr(player, 'offensiveRating', None),
                "defensiveRating": getattr(player, 'defensiveRating', None),
            })

    # The projected range drawn on the progression chart: the same public projection as
    # every other surface (`_prospectProjection`), so hidden talent stays hidden here too.
    projection = _prospectProjection(player) if player is not None else None
    return build_success_response({
        "playerId": player_id,
        "history": history,
        "expected": projection.get("expected") if projection else None,
        "low": projection.get("low") if projection else None,
        "high": projection.get("high") if projection else None,
    })


@app.get("/api/teams/{team_id}/trades")
def get_team_trades(team_id: int, limit: int = Query(default=40, ge=1, le=200)):
    """Every trade this team has made, newest first, across all seasons.

    Oriented from THIS team's side: `gave` is what left, `got` is what arrived, and
    `why` is this team's own reason (the seller's reasoning if it sold, the buyer's if it
    bought). The league-wide page (`/api/transactions`) shows the current season only; a
    team page is where the whole ledger belongs.
    """
    if _tradesHidden():
        raise HTTPException(404, "Not found")
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    from database.connection import get_session
    from database.models import Trade
    from sqlalchemy import or_
    tm = floosball_app.teamManager
    team = tm.getTeamById(team_id) if tm else None
    if not team:
        raise HTTPException(404, "Team not found")
    teamsById = {getattr(t, 'id', None): t for t in (getattr(tm, 'teams', None) or [])}

    def teamBlob(tid):
        t = teamsById.get(tid)
        if t is None:
            return None
        return {"id": tid, "name": t.name, "city": getattr(t, 'city', None),
                "abbr": getattr(t, 'abbr', t.name[:3].upper()),
                "color": getattr(t, 'color', None)}

    ratingById = _ratingsByPlayerId()
    session = get_session()
    try:
        trades = (session.query(Trade)
                  .filter(or_(Trade.team_a_id == team_id, Trade.team_b_id == team_id))
                  .order_by(Trade.id.desc()).limit(limit).all())
        pickOrigins = _pickOriginsFor(session, trades, teamBlob)
        rows = []
        for t in trades:
            assets = t.assets_json or {}
            isA = t.team_a_id == team_id
            gave = assets.get('aGave' if isA else 'bGave', [])
            got = assets.get('bGave' if isA else 'aGave', [])
            # ⚠️ Team A is the SELLER: `_persistTrade` writes the listing club as A.
            why = getattr(t, 'seller_why', None) if isA else getattr(t, 'buyer_why', None)
            rows.append({
                "id": t.id, "season": t.season, "week": t.week, "phase": t.phase,
                "partner": teamBlob(t.team_b_id if isA else t.team_a_id),
                "gave": _tradeAssetsWithRatings(gave, ratingById, pickOrigins),
                "got": _tradeAssetsWithRatings(got, ratingById, pickOrigins),
                "why": why,
                "trigger": getattr(t, 'trigger', None),
                # Both teams' forced moves, each naming its team: the partner's cut or
                # signing is part of the story of this team's trade too.
                "moves": _tradeMoves(t, teamBlob, ratingById),
            })
    finally:
        session.close()
    return build_success_response({"teamId": team_id, "trades": rows})


def _tradeMoves(trade, teamBlob, ratingById=None) -> list:
    """The roster moves a trade forced (`tradeManager._tradeMove`), with each team as a
    blob the ledger can draw a crest for.

    The rating is the one stored at the time of the move. A move BACKFILLED from the game
    log has none (it was never stored), so it falls back to the player's CURRENT rating,
    the same read `_tradeAssetsWithRatings` gives traded players, flagged `ratingNow` so
    the page can say which it is."""
    out = []
    for m in (trade.assets_json or {}).get('moves') or []:
        rating, ratingNow = m.get('rating'), False
        if rating is None and ratingById:
            rating = ratingById.get(m.get('id'))
            ratingNow = rating is not None
        out.append({"kind": m.get('kind'), "team": teamBlob(m.get('teamId')),
                    "id": m.get('id'), "name": m.get('name'), "detail": m.get('detail'),
                    "rating": rating, "ratingNow": ratingNow,
                    "fee": m.get('fee'), "note": m.get('note')})
    return out


@app.get("/api/teams/{team_id}/picks")
def get_team_picks(team_id: int):
    """This team's rookie-draft pick stock for the upcoming drafts.

    One entry per unused draft, each listing the picks this team HOLDS (its own, and any
    acquired) and its own picks that now belong to someone else. A pick is
    `(season, round, ORIGINAL team)`, and the slot resolves off the ORIGINAL team's
    finish, so each held pick names whose finish it rides on.

    Only the next draft has a projected slot: it resolves off this season's table, which
    exists. A future draft's order depends on a season not yet played, so its slot would
    be invented.
    """
    if _tradesHidden():
        raise HTTPException(404, "Not found")
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    from database.connection import get_session
    from database.models import DraftPick
    from sqlalchemy import or_
    sm = floosball_app.seasonManager
    tm = floosball_app.teamManager
    team = tm.getTeamById(team_id) if tm else None
    if not team:
        raise HTTPException(404, "Team not found")
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    teamsById = {getattr(t, 'id', None): t for t in (getattr(tm, 'teams', None) or [])}

    def teamBlob(tid):
        t = teamsById.get(tid)
        if t is None:
            return None
        return {"id": tid, "name": t.name, "city": getattr(t, 'city', None),
                "abbr": getattr(t, 'abbr', t.name[:3].upper()),
                "color": getattr(t, 'color', None)}

    # The same order the Transactions page shows (and the draft uses).
    ranked, _, _ = _rookieDraftOrder()
    projectedSlot = {tid: i for i, tid in enumerate(ranked, start=1)}

    session = get_session()
    try:
        rows = (session.query(DraftPick)
                .filter(DraftPick.season >= season, DraftPick.used == False,  # noqa: E712
                        or_(DraftPick.current_owner_id == team_id,
                            DraftPick.original_team_id == team_id))
                .order_by(DraftPick.season, DraftPick.round_number).all())
    finally:
        session.close()

    bySeason = {}
    for r in rows:
        bySeason.setdefault(r.season, []).append(r)
    drafts = []
    for i, draftSeason in enumerate(sorted(bySeason)):
        nextDraft = i == 0 and draftSeason == season
        held, tradedAway = [], []
        for r in bySeason[draftSeason]:
            entry = {
                "season": r.season,
                "round": r.round_number,
                "originalTeam": teamBlob(r.original_team_id),
                "owner": teamBlob(r.current_owner_id),
                "own": r.original_team_id == team_id,
                "projectedSlot": projectedSlot.get(r.original_team_id) if nextDraft else None,
            }
            if r.current_owner_id == team_id:
                held.append(entry)
            else:
                tradedAway.append(entry)
        held.sort(key=lambda e: (e["projectedSlot"] or 99, not e["own"]))
        drafts.append({"season": draftSeason, "projected": nextDraft,
                       "held": held, "tradedAway": tradedAway})
    return build_success_response({"teamId": team_id, "season": season, "drafts": drafts})


@app.get("/api/teams/{team_id}/retirement-watch")
def get_team_retirement_watch(team_id: int):
    """Players on this team's roster flagged by retirement risk.

    Surfaces the same tiers used at offseason time so fans can see farewell-tour
    candidates all season and pre-vote replacements. Returns only players with
    non-'safe' risk (plus 'safe' vets close to the bubble are filtered out).
    """
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    tm = floosball_app.teamManager
    pm = floosball_app.playerManager
    team = tm.getTeamById(team_id) if tm else None
    if not team:
        raise HTTPException(404, "Team not found")

    watch = []
    # Career stage for every rostered player (developing → prime → aging → ...),
    # so the roster can show the young end (Developing/Prime) alongside the
    # retirement badges at the old end.
    stages = {}
    for position, player in team.rosterDict.items():
        if player is None:
            continue
        stages[player.id] = pm.computeCareerStage(player)
        risk = pm.computeRetirementRisk(player)
        if risk == 'safe':
            continue
        watch.append({
            "playerId": player.id,
            "name": player.name,
            "position": player.position.name if hasattr(player.position, 'name') else str(player.position),
            "rosterSlot": position,
            "rating": round(getattr(player, 'playerRating', 0), 1),
            "seasonsPlayed": getattr(player, 'seasonsPlayed', 0),
            "longevity": getattr(getattr(player, 'attributes', None), 'longevity', 0),
            "termRemaining": getattr(player, 'termRemaining', 0),
            "risk": risk,
        })

    # Sort by risk severity (most at-risk first), then by rating (higher = more impactful loss)
    riskOrder = {'retiring': 0, 'very_likely': 1, 'likely': 2, 'possible': 3}
    watch.sort(key=lambda w: (riskOrder.get(w['risk'], 9), -w['rating']))

    return build_success_response({
        "teamId": team_id,
        "watch": watch,
        "stages": stages,
    })


@app.get("/api/users/me")
def get_current_user_profile(user: _User = Depends(_getCurrentUser)):
    """Get current user profile. Requires Bearer token."""
    from database.models import UserCurrency, FollowedPlayer
    from database.connection import get_session
    session = get_session()
    try:
        currency = session.query(UserCurrency).filter_by(user_id=user.id).first()
        followedRows = session.query(FollowedPlayer.player_id).filter_by(user_id=user.id).all()
        followedPlayerIds = [r[0] for r in followedRows]
        return {
            "id": user.id,
            "email": user.email,
            "username": user.username,
            "favoriteTeamId": user.favorite_team_id,
            "pendingFavoriteTeamId": user.pending_favorite_team_id,
            "favoriteTeamLockedSeason": user.favorite_team_locked_season,
            # Renames are one per season (see set_username). Surfaced so the UI can
            # disable the control and say why, rather than letting the user type a name
            # and discover the limit from a 429.
            "canChangeUsername": _canChangeUsername(user),
            # Auto-provisioning hands out a username at signup, so a first-run reader
            # already HAS one before they are asked to choose. Onboarding says so, and
            # it needs to know whether the name is one we assigned or one they picked
            # (they may have chosen already and come back to a reloaded modal).
            # `isGeneratedUsername` verifies against the generator's own vocabulary
            # rather than guessing from the shape.
            "usernameIsGenerated": bool(user.username) and _isGeneratedUsername(user.username),
            # Whether a club switch made right now lands immediately or is booked for
            # next season. Same reasoning as canChangeUsername: the UI should be able to
            # say which it will be BEFORE the click, not report it afterwards.
            "canChangeFavoriteTeam": _favoriteTeamWindowOpen(session),
            "floobits": currency.balance if currency else 0,
            "hasCompletedOnboarding": user.has_completed_onboarding,
            "emailOptOut": user.email_opt_out,
            "emailDayReport": user.email_day_report,
            "emailSeasonReport": user.email_season_report,
            "teamFundingPct": 25 if getattr(user, 'team_funding_pct', 25) is None else user.team_funding_pct,
            "autoPickMode": getattr(user, 'auto_pick_mode', 'off') or 'off',
            "autoPickNeverAgainstFavorite": bool(getattr(user, 'auto_pick_never_against_favorite', False)),
            "isAdmin": getattr(user, 'is_admin', False),
            "followedPlayerIds": followedPlayerIds,
        }
    finally:
        session.close()


@app.post("/api/players/{player_id}/follow")
def follow_player(player_id: int, user: _User = Depends(_getCurrentUser)):
    """Add a player to the user's followed list. Idempotent."""
    from database.models import FollowedPlayer, Player as DBPlayer
    from database.connection import get_session
    session = get_session()
    try:
        if not session.query(DBPlayer.id).filter_by(id=player_id).first():
            raise HTTPException(status_code=404, detail=f"Player {player_id} not found")
        existing = session.query(FollowedPlayer).filter_by(
            user_id=user.id, player_id=player_id,
        ).first()
        if not existing:
            session.add(FollowedPlayer(user_id=user.id, player_id=player_id))
            session.commit()
            # Secret — Superfan: following 10+ players at once
            try:
                followCount = session.query(FollowedPlayer).filter_by(user_id=user.id).count()
                if followCount >= 10:
                    from managers import achievementManager as _am
                    _am.unlockSecret(session, user.id, "superfan")
                    session.commit()
            except Exception as _e:
                logger.warning(f"Superfan hook failed: {_e}")
        return build_success_response({"playerId": player_id, "following": True})
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"follow_player error: {e}")
        raise HTTPException(500, "Failed to follow player")
    finally:
        session.close()


@app.delete("/api/players/{player_id}/follow")
def unfollow_player(player_id: int, user: _User = Depends(_getCurrentUser)):
    """Remove a player from the user's followed list. Idempotent."""
    from database.models import FollowedPlayer
    from database.connection import get_session
    session = get_session()
    try:
        session.query(FollowedPlayer).filter_by(
            user_id=user.id, player_id=player_id,
        ).delete()
        session.commit()
        return build_success_response({"playerId": player_id, "following": False})
    except Exception as e:
        session.rollback()
        logger.error(f"unfollow_player error: {e}")
        raise HTTPException(500, "Failed to unfollow player")
    finally:
        session.close()


@app.post("/api/users/me/onboarding-complete")
def complete_onboarding(user: _User = Depends(_getCurrentUser)):
    """Mark the current user as having completed onboarding."""
    from database.connection import get_session
    session = get_session()
    try:
        dbUser = session.get(_User, user.id)
        dbUser.has_completed_onboarding = True
        session.commit()
        return {"ok": True}
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


@app.get("/api/users/me/username-options")
def get_username_options(user: _User = Depends(_getCurrentUser)):
    """Return 4 unique username candidates for the user to choose from."""
    from database.connection import get_session
    from api.auth import generateUsernameCandidates
    session = get_session()
    try:
        options = generateUsernameCandidates(session, count=4)
        return {"options": options}
    finally:
        session.close()


def _canChangeUsername(user) -> bool:
    """Has this user got a rename available this season?

    True when they have never set a name (the first pick is not a change) or when their
    last change was in an earlier season.
    """
    if getattr(user, 'username', None) is None:
        return True
    currentSeason = 0
    if floosball_app is not None and floosball_app.seasonManager.currentSeason:
        currentSeason = floosball_app.seasonManager.currentSeason.seasonNumber
    return getattr(user, 'username_changed_season', None) != currentSeason


@app.post("/api/users/me/username")
def set_username(payload: Dict[str, Any], user: _User = Depends(_getCurrentUser)):
    """Set or CHANGE the current user's username.

    The endpoint always accepted an arbitrary string — it was the frontend that only ever
    offered four generated candidates — so what was actually missing were the rules:
    format validation, case-insensitive uniqueness, and any way to change a name at all.

    Renames are one per season, mirroring `favorite_team_locked_season`. A season is one
    real week, so that is a genuine ability to change rather than a formality, while still
    stopping someone churning names to shed a reputation between games. The FIRST pick
    does not count as a change.
    """
    from database.connection import get_session
    from api.auth import validateUsername, usernameTaken

    session = get_session()
    try:
        dbUser = session.get(_User, user.id)
        # ⚠️ Resubmitting the name you already have is a no-op, and it has to short-
        # circuit BEFORE validation. Auto-provisioning handed 36 production users a
        # generated name past the length cap; they are grandfathered by
        # `validateUsername`, but any future tightening of the rules would otherwise
        # turn "save" on an unchanged form into an error about their own name.
        if dbUser.username is not None and dbUser.username == (payload.get("username") or "").strip():
            return {"ok": True, "username": dbUser.username, "changed": False}

        chosen, err = validateUsername(payload.get("username", ""))
        if err:
            raise HTTPException(status_code=400, detail=err)

        isRename = dbUser.username is not None
        currentSeason = 0
        if floosball_app is not None and floosball_app.seasonManager.currentSeason:
            currentSeason = floosball_app.seasonManager.currentSeason.seasonNumber

        if isRename:
            if dbUser.username_changed_season == currentSeason:
                raise HTTPException(
                    status_code=429,
                    detail="You have already changed your name this season. You can change it again next season.",
                )

        # Case-insensitive: the column's unique constraint is case-SENSITIVE, so without
        # this "Andrew" and "andrew" are two accounts, which is an impersonation route.
        if usernameTaken(session, chosen, excludeUserId=dbUser.id):
            raise HTTPException(status_code=409, detail="That name is already taken")

        dbUser.username = chosen
        if isRename:
            dbUser.username_changed_season = currentSeason
        session.commit()
        return {"ok": True, "username": chosen, "changed": isRename}
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


@app.patch("/api/users/me/preferences")
def update_user_preferences(payload: Dict[str, Any], user: _User = Depends(_getCurrentUser)):
    """Update user preferences (email opt-out, etc.)."""
    from database.connection import get_session
    session = get_session()
    try:
        dbUser = session.get(_User, user.id)
        if "emailOptOut" in payload:
            dbUser.email_opt_out = bool(payload["emailOptOut"])
        if "emailDayReport" in payload:
            dbUser.email_day_report = bool(payload["emailDayReport"])
        if "emailSeasonReport" in payload:
            dbUser.email_season_report = bool(payload["emailSeasonReport"])
        if "teamFundingPct" in payload:
            pct = int(payload["teamFundingPct"])
            dbUser.team_funding_pct = max(0, min(100, pct))
        if "autoPickMode" in payload:
            mode = str(payload["autoPickMode"] or "off").lower()
            if mode not in ("off", "favorites", "underdogs", "random"):
                raise HTTPException(status_code=400, detail=f"Invalid autoPickMode: {mode}")
            dbUser.auto_pick_mode = mode
        if "autoPickNeverAgainstFavorite" in payload:
            dbUser.auto_pick_never_against_favorite = bool(payload["autoPickNeverAgainstFavorite"])
        session.commit()
        return {
            "ok": True,
            "emailOptOut": dbUser.email_opt_out,
            "emailDayReport": dbUser.email_day_report,
            "emailSeasonReport": dbUser.email_season_report,
            "teamFundingPct": dbUser.team_funding_pct,
            "autoPickMode": dbUser.auto_pick_mode,
            "autoPickNeverAgainstFavorite": dbUser.auto_pick_never_against_favorite,
        }
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


@app.get("/api/user/favorite-team")
def get_favorite_team(user: _User = Depends(_getCurrentUser)):
    """Get the current user's favorite team."""
    from database.connection import get_session
    session = get_session()
    try:
        result = {}
        if user.favorite_team_id is not None:
            team = session.get(_Team, user.favorite_team_id)
            if team:
                result = {"id": team.id, "name": team.name, "city": team.city, "abbr": team.abbr, "color": team.color}
        if user.pending_favorite_team_id is not None:
            pendingTeam = session.get(_Team, user.pending_favorite_team_id)
            if pendingTeam:
                result["pendingTeam"] = {"id": pendingTeam.id, "name": pendingTeam.name, "city": pendingTeam.city, "abbr": pendingTeam.abbr, "color": pendingTeam.color}
        # Whether a switch made right now would take effect immediately. Without this the
        # UI can only find out by trying, and "your change starts next season" is the
        # kind of thing a reader wants to know BEFORE they click.
        if result:
            result["canChangeNow"] = _favoriteTeamWindowOpen(session)
        return result or None
    finally:
        session.close()


class FavoriteTeamRequest(BaseModel):
    teamId: int


def _isOffseason() -> bool:
    """Check if the simulation is in offseason (no active season or between seasons)."""
    if floosball_app is None:
        return True
    sm = floosball_app.seasonManager
    if sm.currentSeason is None:
        return True
    return sm.currentSeason.currentWeekText == 'Offseason'

def _favoriteTeamWindowOpen(session) -> bool:
    """Can a fan still switch clubs with the change taking effect NOW?

    Open through the offseason and right up to the moment WEEK 1 KICKS OFF; closed for
    the rest of the season (owner, 2026-08-10). Before that first snap nothing has
    happened yet, so a switch costs the league nothing; after it, picking up a winner
    mid-run is exactly the bandwagon the lock exists to prevent.

    ⚠️ Deliberately NOT keyed on `currentSeason.currentWeek`. That value is known to go
    stale (it is written on the season row and read back), and a stale week here fails
    OPEN — it would hand out mid-season switches all year. The two signals used instead
    both describe what has actually happened: `_areGamesStarted()` for a slate in flight
    (in-memory, and it already carries exactly this "not just Scheduled" meaning for the
    card lock), and a single lookup for any FINAL game this season, which covers every
    week after the first without needing to know which week it is.
    """
    if _isOffseason():
        return True
    if _areGamesStarted():
        return False
    seasonNum = _getCurrentSeasonNumber()
    if seasonNum is None:
        return True
    from database.models import Game as _GameRow
    played = (session.query(_GameRow.id)
              .filter(_GameRow.season == seasonNum, _GameRow.status == 'final')
              .first())
    return played is None


def _getCurrentSeasonNumber() -> Optional[int]:
    """Get the current season number from the season manager."""
    if floosball_app is None:
        return None
    sm = floosball_app.seasonManager
    if sm.currentSeason is None:
        return None
    return sm.currentSeason.seasonNumber


@app.patch("/api/user/favorite-team")
def set_favorite_team(req: FavoriteTeamRequest, user: _User = Depends(_getCurrentUser)):
    """Set the current user's favorite team with season-lock logic."""
    from database.connection import get_session
    session = get_session()
    try:
        team = session.get(_Team, req.teamId)
        if team is None:
            raise HTTPException(status_code=404, detail="Team not found")
        dbUser = session.get(_User, user.id)
        offseason = _isOffseason()
        currentSeasonNum = _getCurrentSeasonNumber()

        # If same team as current, no-op
        if dbUser.favorite_team_id == req.teamId:
            # Clear any pending if they switch back
            if dbUser.pending_favorite_team_id is not None:
                dbUser.pending_favorite_team_id = None
                session.commit()
            return {"favoriteTeamId": req.teamId, "isPending": False,
                    "favoriteTeamLockedSeason": dbUser.favorite_team_locked_season,
                    "canChangeNow": _favoriteTeamWindowOpen(session)}

        # ⚠️ A FIRST pick always lands immediately, window or no window. Someone who
        # signs up in week 9 is choosing a club, not switching one, and deferring it
        # would leave them with no team for the rest of the season — no crest, no
        # Supporter income, and a Front Office page about nobody.
        wasFirstTime = dbUser.favorite_team_id is None
        if wasFirstTime or _favoriteTeamWindowOpen(session):
            if not wasFirstTime:
                # Switching clubs — soft-reset Supporter loyalty tenure so a
                # switch is a setback, not a clean slate (anti-bandwagon).
                from managers.supporterManager import onFavoriteTeamChange
                onFavoriteTeamChange(dbUser)
            dbUser.favorite_team_id = req.teamId
            dbUser.pending_favorite_team_id = None
            if currentSeasonNum is not None and not offseason:
                # Doubles as the Supporter tenure signal (supporterManager estimates
                # seasons-backed from it), so it is written whenever a club is taken up
                # DURING a season, not merely when a change is spent.
                dbUser.favorite_team_locked_season = currentSeasonNum
            if wasFirstTime:
                from managers import achievementManager as _am
                _am.onFavoriteTeamChosen(session, user.id)
            session.commit()
            return {"favoriteTeamId": req.teamId, "isPending": False,
                    "favoriteTeamLockedSeason": dbUser.favorite_team_locked_season,
                    "canChangeNow": True}

        # Week 1 has kicked off: the switch is booked for next season instead.
        #
        # ⚠️ There is no longer a one-change-per-season budget. The gate is purely the
        # window, so `favorite_team_locked_season` is no longer consulted here — it used
        # to mean both "already switched this season" and "season this club was taken
        # up", and only the second meaning survives (Supporter reads it).
        dbUser.pending_favorite_team_id = req.teamId
        session.commit()
        return {"favoriteTeamId": dbUser.favorite_team_id, "pendingFavoriteTeamId": req.teamId,
                "isPending": True, "canChangeNow": False}
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Error setting favorite team: {e}")
        raise HTTPException(status_code=500, detail="Failed to update favorite team")
    finally:
        session.close()


# ============================================================================
# SUPPORTER (fan-income) ENDPOINTS
# ============================================================================

@app.get("/api/supporter/me")
def supporter_me(user: _User = Depends(_getCurrentUser)):
    """The current user's Supporter status: loyalty tier, tenure, next tier, and
    the Floobits accrued and waiting to be claimed."""
    from database.connection import get_session
    from managers.supporterManager import getStatus
    season = _getCurrentSeasonNumber()
    session = get_session()
    try:
        return build_success_response(getStatus(session, user.id, season=season) or {})
    finally:
        session.close()


@app.post("/api/supporter/claim")
def supporter_claim(user: _User = Depends(_getCurrentUser)):
    """Claim the user's accrued Supporter dividends into their balance."""
    from database.connection import get_session
    from managers.supporterManager import claim
    season = _getCurrentSeasonNumber() or 0
    sm = floosball_app.seasonManager if floosball_app else None
    week = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    session = get_session()
    try:
        return build_success_response({'claimed': claim(session, user.id, season, week)})
    finally:
        session.close()


# ============================================================================
# SPECTATOR (cheer bar) ENDPOINTS
# ============================================================================

class SpectatorHeartbeatRequest(BaseModel):
    gameId: int


class SpectatorClaimRequest(BaseModel):
    gameId: int
    witnessedPlays: int = 0
    witnessedPoints: int = 0
    witnessedBigPlays: int = 0


def _bigPlayCounts(game):
    """(homeBig, awayBig): big plays so far benefiting each team, read from the
    live game's feed (a big play is a WPA swing >= 7; the beneficiary is the team
    with the positive WPA). Used to credit the spectator big-play bonus."""
    homeBig = awayBig = 0
    for entry in getattr(game, 'gameFeed', []) or []:
        if entry.get('isBigPlay'):
            if (entry.get('homeWpa') or 0) > 0:
                homeBig += 1
            else:
                awayBig += 1
    return homeBig, awayBig


def _liveGameById(gameId: int):
    """The in-memory live game object for an id, or None if it isn't live."""
    sm = floosball_app.seasonManager if floosball_app else None
    if not sm or not sm.currentSeason or not sm.currentSeason.activeGames:
        return None
    for g in sm.currentSeason.activeGames:
        if getattr(g, 'id', None) == gameId:
            return g
    return None


@app.post("/api/spectator/heartbeat")
def spectator_heartbeat(req: SpectatorHeartbeatRequest, user: _User = Depends(_getCurrentUser)):
    """Presence heartbeat while watching a live game. The server reads the game's
    REAL play count (from in-memory season state) and credits cheer-bar fill for
    plays that have actually happened since the last beat — so fill can't outrun
    the game. Sent only while the tab is visible and a game view is open."""
    from database.connection import get_session
    from managers import spectatorManager
    sm = floosball_app.seasonManager if floosball_app else None
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    week = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    game = _liveGameById(req.gameId)
    session = get_session()
    try:
        if game is None:
            return build_success_response(spectatorManager.getStatus(session, user.id, season, week))
        playCount = int(getattr(game, 'totalPlays', 0) or 0)
        score = int((getattr(game, 'homeScore', 0) or 0) + (getattr(game, 'awayScore', 0) or 0))
        favId = user.favorite_team_id
        homeId = getattr(getattr(game, 'homeTeam', None), 'id', None)
        awayId = getattr(getattr(game, 'awayTeam', None), 'id', None)
        supported = favId is not None and favId in (homeId, awayId)
        status = spectatorManager.heartbeat(session, user.id, req.gameId, playCount, supported, season, week, currentScore=score)
        return build_success_response(status)
    finally:
        session.close()


@app.post("/api/spectator/claim")
def spectator_claim(req: SpectatorClaimRequest, user: _User = Depends(_getCurrentUser)):
    """WS-driven cheer-bar bank. The client fills its bar locally from the season
    WebSocket's play events (no polling) and posts the plays/points it witnessed
    while watching. The server credits the MIN of that and the game's REAL
    progress since the last claim (read from in-memory season state), so fill
    can't outrun the game and plays that streamed while the modal was closed
    aren't credited. Fired on segment completion, a slow keepalive, and on close
    (bank-on-close)."""
    from database.connection import get_session
    from managers import spectatorManager
    sm = floosball_app.seasonManager if floosball_app else None
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    week = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    game = _liveGameById(req.gameId)
    session = get_session()
    try:
        if game is None:
            return build_success_response(spectatorManager.getStatus(session, user.id, season, week))
        playCount = int(getattr(game, 'totalPlays', 0) or 0)
        score = int((getattr(game, 'homeScore', 0) or 0) + (getattr(game, 'awayScore', 0) or 0))
        favId = user.favorite_team_id
        homeId = getattr(getattr(game, 'homeTeam', None), 'id', None)
        awayId = getattr(getattr(game, 'awayTeam', None), 'id', None)
        supported = favId is not None and favId in (homeId, awayId)
        # Big plays attributed to the user's team vs the other side, for the
        # own-team-worth-more bonus.
        homeBig, awayBig = _bigPlayCounts(game)
        if favId == homeId:
            bigMine, bigOther = homeBig, awayBig
        elif favId == awayId:
            bigMine, bigOther = awayBig, homeBig
        else:
            bigMine, bigOther = 0, homeBig + awayBig
        status = spectatorManager.claim(session, user.id, req.gameId,
                                        req.witnessedPlays, req.witnessedPoints,
                                        supported, season, week, playCount, score,
                                        witnessedBigPlays=req.witnessedBigPlays,
                                        realBigMine=bigMine, realBigOther=bigOther)
        return build_success_response(status)
    finally:
        session.close()


@app.get("/api/spectator/me")
def spectator_me(user: _User = Depends(_getCurrentUser)):
    """Current cheer-bar status: bar fill, segment progress, weekly earned/cap."""
    from database.connection import get_session
    from managers import spectatorManager
    sm = floosball_app.seasonManager if floosball_app else None
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    week = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    session = get_session()
    try:
        return build_success_response(spectatorManager.getStatus(session, user.id, season, week))
    finally:
        session.close()


# ============================================================================
# NOTIFICATION ENDPOINTS
# ============================================================================

@app.get("/api/notifications")
def get_notifications(user: _User = Depends(_getCurrentUser)):
    """Get recent notifications for the current user."""
    import json as _json
    from database.connection import get_session
    from database.repositories.notification_repository import NotificationRepository
    session = get_session()
    try:
        repo = NotificationRepository(session)
        notifs = repo.getRecent(user.id, limit=20)
        return {
            "notifications": [
                {
                    "id": n.id,
                    "type": n.type,
                    "title": n.title,
                    "message": n.message,
                    "data": _json.loads(n.data) if n.data else None,
                    "isRead": n.is_read,
                    "createdAt": n.created_at.isoformat() + 'Z' if n.created_at else None,
                }
                for n in notifs
            ]
        }
    finally:
        session.close()


@app.get("/api/notifications/count")
def get_notification_count(user: _User = Depends(_getCurrentUser)):
    """Get unread notification count for polling."""
    from database.connection import get_session
    from database.repositories.notification_repository import NotificationRepository
    session = get_session()
    try:
        repo = NotificationRepository(session)
        return {"unread": repo.getUnreadCount(user.id)}
    finally:
        session.close()


@app.post("/api/notifications/read")
def mark_notifications_read(payload: Dict[str, Any], user: _User = Depends(_getCurrentUser)):
    """Mark notification(s) as read. Send {id: N} for one, or {all: true} for all."""
    from database.connection import get_session
    from database.repositories.notification_repository import NotificationRepository
    session = get_session()
    try:
        repo = NotificationRepository(session)
        if payload.get("all"):
            count = repo.markAllRead(user.id)
        elif payload.get("id"):
            repo.markRead(user.id, payload["id"])
            count = 1
        else:
            raise HTTPException(status_code=400, detail="Provide 'id' or 'all: true'")
        session.commit()
        return {"marked": count}
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        session.close()


# ============================================================================
# FANTASY ROSTER ENDPOINTS
# ============================================================================

# Valid fantasy roster slots and their required player positions (enum int values)
_SLOT_POSITION_MAP = {
    'QB': 1,   # Position.QB
    'RB': 2,   # Position.RB
    'WR1': 3,  # Position.WR
    'WR2': 3,  # Position.WR
    'TE': 4,   # Position.TE
    'K': 5,    # Position.K
}
_VALID_SLOTS = set(_SLOT_POSITION_MAP.keys())

# Minimum player count to lock a roster (also enforced by /remove).
# Shared with seasonManager's auto-lock via constants.py.
from constants import ROSTER_MIN_PLAYERS


def _getPlayerLiveFantasyPoints(player) -> float:
    """Get a player's current live fantasy points (season + in-game)."""
    sd = player.seasonStatsDict
    return sd.get('fantasyPoints', 0) + player.gameStatsDict.get('fantasyPoints', 0)


# NOTE: a duplicate `_liveStatsToDbFormat` lived here and was DEAD — nothing in this
# module called it. It was also stale: it predated the card stat surface widening, so it
# carried no receptions, targets, comp or att, and any card routed through it would have
# read 0 for those. Removed rather than fixed; `managers.fantasyTracker` owns the one
# real converter (`_buildCardStatFormat`), which both live and DB paths share.


def _computeLiveWeekCardBonuses(session, rosters, rostersByUser) -> dict:
    """Compute live card bonuses for the current active week. Returns {userId: bonusFP}.

    Delegates to FantasyTracker for consistent computation.
    """
    if not floosball_app:
        return {}

    snapshot = floosball_app.fantasyTracker.getSnapshot()
    result = {}
    for entry in snapshot.get("entries", []):
        weekCardBonus = entry.get("weekCardBonus", 0)
        if weekCardBonus > 0:
            result[entry["userId"]] = weekCardBonus
    return result


def _computeLeaderboardData(seasonNum: int = None) -> dict:
    """Compute leaderboard data for a season. Delegates to FantasyTracker."""
    if not floosball_app:
        return {"leaderboard": [], "season": None}

    snapshot = floosball_app.fantasyTracker.getSnapshot(seasonNum)
    if not snapshot.get("entries"):
        return {"leaderboard": [], "season": snapshot.get("season")}

    # Convert snapshot format to legacy leaderboard format for backward compat
    leaderboard = []
    for entry in snapshot["entries"]:
        leaderboard.append({
            "rank": entry["rank"],
            "userId": entry["userId"],
            "username": entry["username"],
            "totalPoints": entry["seasonTotal"],
            "rawPoints": entry["seasonEarnedFP"],
            "cardBonusPoints": entry["seasonCardBonus"],
            "weekPlayerFP": entry["weekPlayerFP"],
            "weekCardBonus": entry["weekCardBonus"],
            "lockedAt": entry["lockedAt"],
            "players": entry["players"],
            "cardBreakdowns": entry.get("cardBreakdowns", []),
            "equationSummary": entry.get("equationSummary"),
        })

    return {"leaderboard": leaderboard, "season": snapshot["season"]}


@app.get("/api/fantasy/snapshot")
def get_fantasy_snapshot(response: Response, season: Optional[int] = Query(default=None),
                         user: Optional[_User] = Depends(_getOptionalUser)):
    """Get full fantasy snapshot — single source of truth for roster + leaderboard."""
    response.headers["Cache-Control"] = _perUserCacheControl(user, "public, max-age=10")
    if not floosball_app:
        return build_success_response(
            {"season": None, "week": 0, "gamesActive": False, "entries": []}
        )
    snapshot = floosball_app.fantasyTracker.getSnapshot(season)
    # Flag: once a season hits playoffs, fantasy is archived — the bot/UI can
    # use this to skip rendering weekly leaderboard blocks during playoff rounds.
    sm = floosball_app.seasonManager if floosball_app else None
    inPlayoffs = bool(sm and sm.currentSeason and getattr(sm.currentSeason, 'currentPlayoffRound', None))
    snapshot["fantasyActive"] = not inPlayoffs
    # If authenticated user has a modifier override, return their effective modifier
    if user and snapshot.get("modifier"):
        try:
            from database.connection import get_session as _gs
            from database.repositories.shop_repository import ModifierOverrideRepository
            _s = _gs()
            override = ModifierOverrideRepository(_s).getOverride(
                user.id, snapshot["season"], snapshot["week"]
            )
            if override:
                sm = floosball_app.seasonManager
                overrideName = override.override_modifier
                snapshot["modifier"] = {
                    "name": overrideName,
                    "displayName": sm.MODIFIER_DISPLAY.get(overrideName, overrideName.title()),
                    "description": sm.MODIFIER_DESCRIPTIONS.get(overrideName, ""),
                }
            _s.close()
        except Exception:
            pass
    return build_success_response(snapshot)


@app.get("/api/fantasy/weekly-modifier")
def get_weekly_modifier(response: Response):
    """Get the active weekly modifier for the current season/week."""
    response.headers["Cache-Control"] = "public, max-age=120"
    from database.connection import get_session
    from database.models import WeeklyModifier

    sm = floosball_app.seasonManager if floosball_app else None
    if not sm or not sm.currentSeason:
        return build_success_response({"modifier": None})

    currentSeason = sm.currentSeason.seasonNumber
    currentWeek = sm.currentSeason.currentWeek
    if not isinstance(currentWeek, int) or currentWeek < 1:
        return build_success_response({"modifier": None})

    session = get_session()
    try:
        row = session.query(WeeklyModifier).filter_by(
            season=currentSeason, week=currentWeek
        ).first()
        if not row:
            return build_success_response({"modifier": None})

        # A Criticality week runs on the Core's equation alone, so the rolled modifier
        # does not apply: `modifier` is the one in force ('steady' then).
        info = sm.modifierInfo(row.modifier, currentSeason, currentWeek)
        return build_success_response({
            "modifier": info["name"],
            "rolledModifier": info["rolledModifier"],
            "displayName": info["displayName"],
            "description": info["description"],
            "suspendedByCriticality": info["suspendedByCriticality"],
            "season": currentSeason,
            "week": currentWeek,
        })
    finally:
        session.close()


@app.get("/api/fantasy/card-projection")
def get_card_projection(user: _User = Depends(_getCurrentUser),
                        include_candidates: bool = Query(default=False),
                        replace_slot: Optional[int] = Query(default=None)):
    """Projected card payouts for the upcoming week based on season-to-date
    averages + ELO forecasts.

    Response:
        equipped: projection per currently-equipped card (full-hand calc)
        totals:   roster FP + card bonus FP projections
        candidates: per-user-card solo projection, only included when
                    include_candidates=true (used by the card picker modal)
    """
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    from database.connection import get_session
    from database.models import UserCard
    from managers.cardProjection import (
        computeEquippedProjections, computeCandidateProjection,
    )

    sm = floosball_app.seasonManager
    pm = floosball_app.playerManager
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    week = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    if not season:
        return build_success_response({
            "equipped": {
                "cards": [], "totalBonusFP": 0.0, "totalFloobits": 0,
                "multFactors": [], "projectedRosterFP": 0.0,
                "projectedTotalFP": 0.0, "opponent": "", "winProbability": 0.5,
            },
            "candidates": [],
        })

    session = get_session()
    try:
        equipped = computeEquippedProjections(
            session, user.id, season, week, sm, pm,
        )
        candidates: list = []
        if include_candidates:
            userCards = (
                session.query(UserCard)
                .filter_by(user_id=user.id)
                .all()
            )
            for uc in userCards:
                proj = computeCandidateProjection(
                    uc, session, user.id, season, week, sm, pm,
                    replaceSlot=replace_slot,
                )
                if proj is not None:
                    candidates.append(proj)
        return build_success_response({
            "equipped": equipped,
            "candidates": candidates,
        })
    finally:
        session.close()


@app.post("/api/cards/template-projection")
def post_template_projection(payload: Dict[str, Any], user: _User = Depends(_getCurrentUser)):
    """Batch-project unowned CardTemplates against the requesting user's
    roster + season-to-date stats. Used by the pack reveal-then-select
    flow and the shop preview to surface expected weekly output before
    the user commits to a card.

    Request: {"templateIds": [int, int, ...]}
    Response.data.projections: list of payloads (same shape as
        computeCandidateProjection) keyed by templateId.
    """
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    templateIds = payload.get("templateIds") or []
    if not isinstance(templateIds, list) or not templateIds:
        return build_success_response({"projections": []})
    # Cap the batch to keep the calc bounded
    templateIds = [int(t) for t in templateIds[:20] if isinstance(t, (int, float))]

    from database.connection import get_session
    from database.models import CardTemplate
    from managers.cardProjection import computeTemplateProjection

    sm = floosball_app.seasonManager
    pm = floosball_app.playerManager
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    week = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    if not season:
        return build_success_response({"projections": []})

    session = get_session()
    try:
        templates = (
            session.query(CardTemplate)
            .filter(CardTemplate.id.in_(templateIds))
            .all()
        )
        projections = []
        for tpl in templates:
            proj = computeTemplateProjection(
                tpl, session, user.id, season, week, sm, pm,
            )
            if proj is None:
                continue
            proj["templateId"] = tpl.id
            projections.append(proj)
        return build_success_response({"projections": projections})
    finally:
        session.close()


@app.get("/api/fantasy/leaderboard")
def get_fantasy_leaderboard(response: Response, season: Optional[int] = Query(default=None)):
    """Get fantasy leaderboard for a season (defaults to current)."""
    response.headers["Cache-Control"] = "public, max-age=10"
    return build_success_response(_computeLeaderboardData(season))


@app.get("/api/fantasy/leaderboard/weekly")
def get_fantasy_weekly_leaderboard(response: Response, season: Optional[int] = Query(default=None)):
    """Get fantasy leaderboard broken down by week.

    Fusion model: a user's weekly lineup IS their equipped cards for that week
    (FantasyTracker._equippedRostersByWeek), and per-player weekly FP comes from
    the banked WeeklyPlayerFP table. There are no roster swaps / points_at_lock —
    the previous FantasyRosterPlayer + FantasyRosterSwap sources (which surfaced
    swapped-out/prior players) are gone.
    """
    response.headers["Cache-Control"] = "public, max-age=10"
    from database.connection import get_session
    from database.models import User, WeeklyPlayerFP
    from game_rules import _readAppSetting
    from managers.fantasyTracker import (_SLOT_LABEL_BY_ORDINAL, completeSnapshotFrom,
                                         weekIsFullyRecorded)

    seasonNum = season if season is not None else _getCurrentSeasonNumber()
    if seasonNum is None:
        return build_success_response({"weeks": [], "season": None})

    tracker = floosball_app.fantasyTracker if floosball_app else None
    if tracker is None:
        return build_success_response({"weeks": [], "season": seasonNum})

    sm = floosball_app.seasonManager if floosball_app else None
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    isCurrentSeason = seasonNum == (sm.currentSeason.seasonNumber if sm and sm.currentSeason else -1)
    gamesActive = isCurrentSeason and (_areGamesStarted() or _areGamesCompleted())

    session = get_session()
    try:
        # Per-week equipped lineups: {(userId, week): [(EquippedCard, depicted_player_id), ...]}
        equippedByWeek = tracker._equippedRostersByWeek(session, seasonNum)
        if not equippedByWeek:
            return build_success_response({"weeks": [], "season": seasonNum})

        allPlayerIds = {pid for lineup in equippedByWeek.values() for (_eq, pid) in lineup}

        # Banked per-player weekly FP: {playerId: {week: fp}}
        weekPlayerFP = tracker._getWeekPlayerFPFromDB(session, seasonNum, allPlayerIds)
        # Banked per-user weekly card bonuses: {userId: {week: {fp, breakdowns, equationSummary}}}
        weekCardBonus = tracker._getWeekCardBonusesFromDB(session, seasonNum)

        # Overlay the current week with live in-memory FP when games are active
        # (WeeklyPlayerFP is only banked at week end). Only overlay > 0 so a
        # post-game zeroing of gameStatsDict doesn't wipe a banked value.
        liveFPByPlayer: Dict[int, float] = {}
        if gamesActive and isCurrentSeason:
            for playerId in allPlayerIds:
                playerObj = floosball_app.playerManager.getPlayerById(playerId)
                if playerObj:
                    liveFP = playerObj.gameStatsDict.get('fantasyPoints', 0)
                    if liveFP > 0:
                        liveFPByPlayer[playerId] = liveFP

        def playerWeekFP(playerId: int, week: int) -> float:
            if week == currentWeek and playerId in liveFPByPlayer:
                return liveFPByPlayer[playerId]
            return weekPlayerFP.get(playerId, {}).get(week, 0.0)

        # Cache user lookups
        userCache: Dict[int, Any] = {}
        def getUser(uid: int):
            if uid not in userCache:
                userCache[uid] = session.get(User, uid)
            return userCache[uid]

        # ⚠️ THIS BOARD MUST FOLLOW THE SAME RULE AS `getSnapshot`, and did not. It builds
        # from `equipped_cards`, which the equip handler REWRITES under the CURRENT week,
        # so a lineup assembled after a week's games have finished lands on that week and
        # was credited with its FP. Reported from testing: equipping after week 2's games
        # but before the week 3 rollover put week 2's points on the week 2 board. Gating
        # only `getSnapshot` left this endpoint as a second, ungated door onto the same
        # mutable rows.
        boundary = completeSnapshotFrom(_readAppSetting)
        settledWeeks = {
            w for (w,) in session.query(WeeklyPlayerFP.week)
            .filter_by(season=seasonNum).distinct().all()
        }

        def weekIsClosed(wk: int) -> bool:
            """Banked AND completely recorded, so an absent row means "did not field"."""
            return wk in settledWeeks and weekIsFullyRecorded(seasonNum, wk, boundary)

        # Build per-week entries from the lineup that actually played that week
        weekData: Dict[int, Dict[int, dict]] = {}
        for (userId, week), lineup in equippedByWeek.items():
            bonus = weekCardBonus.get(userId, {}).get(week, {})
            bankedRows = [b for b in (bonus.get("breakdowns") or []) if b.get("playerId")]
            if bankedRows:
                # The banked record: written once at week end and never revised.
                lineupRows = [(_SLOT_LABEL_BY_ORDINAL.get(b.get("slotNumber"), "?"),
                               b.get("playerId"), b.get("playerName")) for b in bankedRows]
            elif weekIsClosed(week):
                continue          # no games, no points
            else:
                lineupRows = [(eq.slot or "?", pid, None) for eq, pid in lineup]

            players = []
            rosterFP = 0.0
            for slot, playerId, bankedName in lineupRows:
                fp = playerWeekFP(playerId, week)
                rosterFP += fp
                playerObj = floosball_app.playerManager.getPlayerById(playerId) if floosball_app else None
                hasTeam = playerObj is not None and hasattr(playerObj, 'team') and hasattr(playerObj.team, 'name')
                players.append({
                    "slot": slot,
                    "playerName": playerObj.name if playerObj else (bankedName or "Unknown"),
                    "teamAbbr": getattr(playerObj.team, 'abbr', '') if hasTeam else "",
                    "teamId": getattr(playerObj.team, 'id', None) if hasTeam else None,
                    "weekPoints": round(fp, 1),
                })

            cardBonusFP = float(bonus.get("fp", 0) or 0)
            weekPoints = rosterFP + cardBonusFP

            # Skip empty weeks (nothing scored yet) — keeps pre-game weeks out.
            if weekPoints <= 0:
                continue

            players.sort(key=lambda p: p["weekPoints"], reverse=True)
            weekData.setdefault(week, {})[userId] = {
                "weekPoints": weekPoints,
                "cardBonusPoints": cardBonusFP,
                "players": players,
                "cardBreakdowns": bonus.get("breakdowns", []),
            }

        # Build response
        weeks = []
        for week in sorted(weekData.keys()):
            entries = []
            for userId, data in weekData[week].items():
                rosterUser = getUser(userId)
                entries.append({
                    "userId": userId,
                    "username": (rosterUser.username or rosterUser.email) if rosterUser else "Unknown",
                    "favoriteTeamId": rosterUser.favorite_team_id if rosterUser else None,
                    "weekPoints": round(data["weekPoints"], 1),
                    "cardBonusPoints": round(data["cardBonusPoints"], 1),
                    "players": data["players"],
                    "cardBreakdowns": data["cardBreakdowns"],
                })
            entries.sort(key=lambda e: e["weekPoints"], reverse=True)
            for i, entry in enumerate(entries, 1):
                entry["rank"] = i
            weeks.append({"week": week, "entries": entries})

        return build_success_response({"weeks": weeks, "season": seasonNum})
    finally:
        session.close()


# ============================================================================
# CURRENCY (FLOOBITS)
# ============================================================================


@app.get("/api/currency/balance")
def getCurrencyBalance(user: _User = Depends(_getCurrentUser)):
    """Get user's Floobit balance."""
    from database.models import UserCurrency
    from database.connection import get_session
    session = get_session()
    try:
        currency = session.query(UserCurrency).filter_by(user_id=user.id).first()
        if not currency:
            return build_success_response({
                "balance": 0,
                "lifetimeEarned": 0,
                "lifetimeSpent": 0,
            })
        return build_success_response({
            "balance": currency.balance,
            "lifetimeEarned": currency.lifetime_earned,
            "lifetimeSpent": currency.lifetime_spent,
        })
    finally:
        session.close()


@app.get("/api/currency/history")
def getCurrencyHistory(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: _User = Depends(_getCurrentUser),
):
    """Get user's Floobit transaction history."""
    from database.models import CurrencyTransaction
    from database.connection import get_session
    session = get_session()
    try:
        transactions = (
            session.query(CurrencyTransaction)
            .filter_by(user_id=user.id)
            .order_by(CurrencyTransaction.created_at.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        return build_success_response({
            "transactions": [
                {
                    "id": tx.id,
                    "amount": tx.amount,
                    "balanceAfter": tx.balance_after,
                    "type": tx.transaction_type,
                    "description": tx.description,
                    "season": tx.season,
                    "week": tx.week,
                    "createdAt": tx.created_at.isoformat() + 'Z' if tx.created_at else None,
                }
                for tx in transactions
            ]
        })
    finally:
        session.close()


# ============================================================================
# CARDS
# ============================================================================


@app.get("/api/cards/base-pool")
def getBasePool(
    position: Optional[int] = Query(default=None),
    user: _User = Depends(_getCurrentUser),
):
    """Every player's no-effect floor print for this season — the picker's second section.

    ⚠️ NOT the user's collection, and deliberately not granted to anyone: these are
    available to everybody, so `GET /api/cards/collection` filters `edition == 'base'`
    out and a `UserCard` is created only when one is actually fielded. A row per user per
    player would be 192 rows of nothing each.

    Shaped like a collection entry so the picker can render both sections with one card
    component, but carries `templateId` instead of `userCardId` — the equip endpoint
    accepts either and materializes the pool side itself.
    """
    from database.connection import get_session
    from managers.cardManager import CardManager

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        out = []
        for tpl in cardManager.basePoolTemplates(session, currentSeason, position):
            out.append({
                "templateId": tpl.id,
                "playerId": tpl.player_id,
                "playerName": tpl.player_name,
                "position": tpl.position,
                "teamId": tpl.team_id,
                "playerRating": tpl.player_rating,
                "edition": tpl.edition,
                "effectName": "none",
                # No effect, so no gate, no output type and nothing to project. A floor
                # print is fielded for the player's raw FP and nothing else.
                "fromPool": True,
            })
        out.sort(key=lambda c: (c["position"], -c["playerRating"], c["playerName"]))
        return {"cards": out, "season": currentSeason}
    finally:
        session.close()


@app.get("/api/cards/collection")
def getCardCollection(
    edition: Optional[str] = Query(default=None),
    position: Optional[int] = Query(default=None),
    classification: Optional[str] = Query(default=None),
    activeOnly: bool = Query(default=False),
    vaulted: Optional[bool] = Query(default=None),
    equipped: Optional[bool] = Query(default=None),
    sort: str = Query(default="recent"),
    showcaseScore: bool = Query(default=False),
    user: _User = Depends(_getCurrentUser),
):
    """Get user's card collection with optional filters and sorting.

    `vaulted`: None = all cards, True = Vault only, False = un-vaulted only.
    `equipped`: None = all cards, True = currently-equipped only, False = un-equipped
    only (equipped status is for the current season/week).
    `classification`: substring match on the card's classification (e.g. 'mvp' also
    matches 'mvp_champion'); None = all classifications.
    `sort`: recent | rarity | rating | tier | name | team | position | mint |
    showcase | manual. `mint` = by the season the card was minted (newest first);
    `showcase` = by Showcase point value (needs showcaseScore=True).
    `showcaseScore`: when True, attach each card's Showcase scoring breakdown as
    `showcase` (edition/classification points, recency, tier multiplier, points) so
    the Showcase picker can display and sort by a card's point value.
    """
    from database.connection import get_session
    from database.repositories.card_repositories import UserCardRepository
    from managers.cardManager import CardManager
    from managers.showcaseManager import _cardBreakdown as _scoreShowcaseCard

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0

    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    # Rarity order for sorting (ascending index → descending value when reversed)
    _EDITION_RANK = {"metallic": 0, "holographic": 1, "prismatic": 2, "diamond": 3}

    session = get_session()
    try:
        from database.repositories.card_repositories import EquippedCardRepository
        cardRepo = UserCardRepository(session)
        equippedRepo = EquippedCardRepository(session)
        cards = cardRepo.getByUser(user.id)

        # Get equipped card IDs for current week only
        equippedCardIds = equippedRepo.getEquippedCardIds(user.id, currentSeason, currentWeek)

        result = []
        # Same-effect copies per effect across the WHOLE scope (collection or vault),
        # ignoring every other filter — the duplicate finder needs the real count, and the
        # page's own list is already narrowed by edition / position / equipped.
        effectCounts = {}
        for card in cards:
            tpl = card.card_template
            if tpl.edition == 'base':
                continue
            if vaulted is not None and bool(getattr(card, "vaulted", False)) != vaulted:
                continue
            eName = (tpl.effect_config or {}).get("effectName") or ""
            if eName and eName != 'none':
                effectCounts[eName] = effectCounts.get(eName, 0) + 1
        for card in cards:
            tpl = card.card_template
            # ⚠️ THE BASE POOL IS NOT A COLLECTION. Floor prints are available to
            # everyone from the start of the season, so listing the ones a user has
            # happened to field buries the cards they actually pulled and makes the
            # collection read as noise. They live in the picker's own pool section.
            #
            # ⚠️ This ALSO retires the base cards existing users already hold from the
            # old starter pack, with no migration: those rows simply stop being listed
            # and fold into the pool they were always duplicating. Nothing of value is
            # hidden — a floor print sells for 2.
            #
            # ⚠️ And it covers synthetics for free. A synthetic is minted at its EFFECT's
            # edition, so the moment a base card is synthesized it stops being `base`,
            # leaves the pool and appears in the collection on its own. One filter, two
            # behaviors, no second rule.
            if tpl.edition == 'base':
                continue
            if edition and tpl.edition != edition:
                continue
            if position is not None and tpl.position != position:
                continue
            if classification and classification.lower() not in (tpl.classification or "").lower():
                continue
            if activeOnly and tpl.season_created != currentSeason:
                continue
            if vaulted is not None and bool(getattr(card, "vaulted", False)) != vaulted:
                continue
            if equipped is not None and (card.id in equippedCardIds) != equipped:
                continue
            data = cardManager.serializeCard(card, currentSeason)
            data["isEquipped"] = card.id in equippedCardIds
            # Attach the player's stat line for the card's season — shown on the
            # back of every card (vaulted keepsakes AND the effect/standard backs).
            if tpl.player_id:
                stats = cardManager.buildPlayerSeasonStats(
                    session, tpl.player_id, tpl.season_created, tpl.position,
                    effectName=(tpl.effect_config or {}).get("effectName", ""),
                )
                if stats:
                    data["playerStats"] = stats
            if showcaseScore:
                # Attach the card's Showcase point value (same scorer the Showcase
                # uses) so the picker can show/sort by what a card is worth. The
                # dividend share is set-dependent and left out here.
                data["showcase"] = _scoreShowcaseCard(data, currentSeason)
            result.append(data)

        # Sort. Default "recent" = newest first (highest id). All sorts keep a
        # stable secondary order by id so ties are deterministic.
        def _num(d, *keys):
            for k in keys:
                v = d.get(k)
                if isinstance(v, (int, float)):
                    return v
            return 0
        if sort == "rarity":
            result.sort(key=lambda d: (_EDITION_RANK.get(d.get("edition"), 0), _num(d, "id")), reverse=True)
        elif sort == "rating":
            result.sort(key=lambda d: (_num(d, "playerRating", "rating"), _num(d, "id")), reverse=True)
        elif sort == "tier":
            result.sort(key=lambda d: (_num(d, "tier"), _num(d, "id")), reverse=True)
        elif sort == "name":
            result.sort(key=lambda d: ((d.get("playerName") or "").lower(), _num(d, "id")))
        elif sort == "effect":
            # Group same-effect cards adjacently so duplicates (the feed for
            # Level Up / Combine) are easy to spot. effectName is the canonical
            # duplicate key; displayName is the visible label fallback.
            result.sort(key=lambda d: (
                (d.get("effectName") or d.get("displayName") or "").lower(),
                _num(d, "id"),
            ))
        elif sort == "team":
            result.sort(key=lambda d: (_num(d, "teamId"), (d.get("playerName") or "").lower(), _num(d, "id")))
        elif sort == "position":
            result.sort(key=lambda d: (_num(d, "position"), -_num(d, "id")))
        elif sort == "mint":
            # By the season the card was minted, newest first.
            result.sort(key=lambda d: (_num(d, "seasonCreated"), _num(d, "id")), reverse=True)
        elif sort == "showcase":
            # By Showcase point value, highest first (0 when showcaseScore is off).
            result.sort(key=lambda d: ((d.get("showcase") or {}).get("points", 0), _num(d, "id")), reverse=True)
        elif sort == "manual":
            # Vault manual order: vault_position asc, unset (None) last, then newest.
            result.sort(key=lambda d: (
                0 if isinstance(d.get("vaultPosition"), int) else 1,
                d.get("vaultPosition") if isinstance(d.get("vaultPosition"), int) else 0,
                -_num(d, "id"),
            ))
        else:  # "recent"
            result.sort(key=lambda d: _num(d, "id"), reverse=True)

        return build_success_response({"cards": result, "currentSeason": currentSeason,
                                       "effectCounts": effectCounts})
    finally:
        session.close()


class SellCardsRequest(BaseModel):
    userCardIds: List[int]


@app.post("/api/cards/sell")
def sellCards(req: SellCardsRequest, user: _User = Depends(_getCurrentUser)):
    """Sell one or more cards for Floobits."""
    from database.connection import get_session
    from managers.cardManager import CardManager

    if not req.userCardIds:
        raise HTTPException(status_code=400, detail="No card IDs provided")

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0

    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        # Secret — Liquidator: was a Diamond among the cards being sold? Check
        # before sellCards deletes the rows.
        from database.models import UserCard as _UC, CardTemplate as _CT
        soldDiamond = session.query(_UC.id).join(
            _CT, _UC.card_template_id == _CT.id
        ).filter(
            _UC.id.in_(req.userCardIds), _UC.user_id == user.id, _CT.edition == "diamond",
        ).first() is not None
        result = cardManager.sellCards(session, user.id, req.userCardIds, currentSeason, currentWeek)
        if soldDiamond:
            from managers import achievementManager as _am
            _am.unlockSecret(session, user.id, "liquidator")
        session.commit()
        return build_success_response(result)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        session.rollback()
        logger.error(f"Card sell failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to sell cards")
    finally:
        session.close()


# ============================================================================
# THE COMBINE (CARD UPGRADES)
# ============================================================================


class BlendRequest(BaseModel):
    offeringCardIds: List[int]


@app.post("/api/cards/blend")
def blendCards(req: BlendRequest, user: _User = Depends(_getCurrentUser)):
    """The Combine: Sacrifice multiple cards to create one new random card."""
    from database.connection import get_session
    from managers.cardManager import CardManager

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        result = cardManager.blendCards(session, user.id, req.offeringCardIds, currentSeason, currentWeek)
        # Curator reflects unique templates in the collection — a blend replaces
        # several sacrificed templates with one new one, so the count may change.
        from managers import achievementManager as _am
        _am.syncCuratorProgress(session, user.id, currentSeason)
        _am.unlockSecret(session, user.id, "alchemist")  # Secret — first use of the Combine
        session.commit()
        return build_success_response(result)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        session.rollback()
        isDbLocked = "database is locked" in str(e).lower()
        if isDbLocked:
            logger.warning(f"Card blend blocked by DB lock for user {user.id}")
            raise HTTPException(status_code=409, detail="Games are in progress — try again in a moment")
        logger.error(f"Card blend failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to blend cards")
    finally:
        session.close()


@app.post("/api/cards/blend/preview")
def previewBlend(req: BlendRequest, user: _User = Depends(_getCurrentUser)):
    """Preview The Combine result (shows resulting edition based on total value)."""
    from database.connection import get_session
    from managers.cardManager import CardManager

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        result = cardManager.previewBlend(session, user.id, req.offeringCardIds, currentSeason, currentWeek)
        return build_success_response(result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        session.close()


class TransplantRequest(BaseModel):
    donorCardId: int
    # ⚠️ Optional, because the SYNTHESIS target comes from the base pool and has no
    # `UserCard` row until it is used. The client sends `targetTemplateId` for a pool
    # card; the server materializes it — on the real transplant only.
    targetCardId: Optional[int] = None
    targetTemplateId: Optional[int] = None


def _resolveTransplantTarget(session, userId: int, req, currentSeason: int,
                             materialize: bool) -> int:
    """The target's `UserCard` id, claiming a pool card if that is what was named.

    ⚠️ PREVIEW MUST NOT MATERIALIZE, and that is the whole reason this takes a flag. The
    synthesis screen prices a target the moment it is picked, so a user browsing players
    would mint a `UserCard` for every one they clicked — invisible rows (the collection
    filters `base` out) but real pollution, and growing with idle curiosity rather than
    with use. Preview resolves READ-ONLY against any row that already exists and prices
    off the template otherwise; the real transplant is the only thing that creates.
    """
    from managers.cardManager import CardManager
    from database.models import UserCard
    if req.targetCardId is not None:
        return req.targetCardId
    if req.targetTemplateId is None:
        raise ValueError("No target card")
    if materialize:
        return CardManager.claimBaseCard(
            session, userId, req.targetTemplateId, currentSeason).id
    existing = (session.query(UserCard)
                .filter_by(user_id=userId, card_template_id=req.targetTemplateId)
                .first())
    if existing is not None:
        return existing.id
    # Nothing owned yet — hand back a transient row so the preview can price it, and
    # never flush it. The session is rolled back by the endpoint either way.
    tmp = UserCard(user_id=userId, card_template_id=req.targetTemplateId,
                   acquired_via='base_pool')
    session.add(tmp)
    session.flush()
    return tmp.id


@app.post("/api/cards/transplant")
def transplantEffect(req: TransplantRequest, user: _User = Depends(_getCurrentUser)):
    """Graft the donor card's effect onto the target player card (same edition + position)."""
    from database.connection import get_session
    from managers.cardManager import CardManager

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        targetId = _resolveTransplantTarget(session, user.id, req, currentSeason,
                                            materialize=True)
        result = cardManager.transplantEffect(session, user.id, req.donorCardId,
                                               targetId, currentSeason, currentWeek)
        # A transplant replaces the target's template with a new one (donor consumed),
        # so the collection's unique-template set can change — keep Curator in sync.
        from managers import achievementManager as _am
        _am.syncCuratorProgress(session, user.id, currentSeason)
        session.commit()
        return build_success_response(result)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        session.rollback()
        isDbLocked = "database is locked" in str(e).lower()
        if isDbLocked:
            logger.warning(f"Card transplant blocked by DB lock for user {user.id}")
            raise HTTPException(status_code=409, detail="Games are in progress — try again in a moment")
        logger.error(f"Card transplant failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to transplant effect")
    finally:
        session.close()


@app.post("/api/cards/transplant/preview")
def previewTransplant(req: TransplantRequest, user: _User = Depends(_getCurrentUser)):
    """Preview a transplant: validate the pairing and return its Floobit cost."""
    from database.connection import get_session
    from managers.cardManager import CardManager

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        targetId = _resolveTransplantTarget(session, user.id, req, currentSeason,
                                            materialize=False)
        result = cardManager.previewTransplant(session, user.id, req.donorCardId,
                                               targetId, currentSeason, currentWeek)
        return build_success_response(result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        # ⚠️ ALWAYS ROLL BACK. A preview may have flushed a transient `UserCard` so it
        # could price an unowned pool card; nothing here is ever meant to persist.
        session.rollback()
        session.close()


class LevelUpRequest(BaseModel):
    offeringCardId: int


@app.get("/api/cards/{cardId}/upgrade-info")
def cardUpgradeInfo(cardId: int, user: _User = Depends(_getCurrentUser)):
    """Tier, next-tier cost, and eligible same-effect duplicates to feed."""
    from database.connection import get_session
    from managers.cardManager import CardManager

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        result = cardManager.getUpgradeInfo(session, user.id, cardId, currentSeason)
        return build_success_response(result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        session.close()


@app.post("/api/cards/{cardId}/level-up")
def levelUpCard(cardId: int, req: LevelUpRequest, user: _User = Depends(_getCurrentUser)):
    """Level a card I->IV by spending Floobits + ONE same-effect duplicate."""
    from database.connection import get_session
    from managers.cardManager import CardManager
    from managers import achievementManager as _am

    # Cards are locked while games are running — no upgrades mid-slate (mirrors
    # the equip/roster lock). Avoids changing a card's power after it's in play.
    if _areGamesStarted():
        raise HTTPException(status_code=409, detail="Cards are locked while games are in progress")

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        result = cardManager.levelUpCard(session, user.id, cardId, req.offeringCardId,
                                         currentSeason, currentWeek)
        # Card-upgrade achievements (Artificer tiers, Ascendant, Overclocked).
        try:
            _am.onCardLeveledUp(session, user.id, result.get("tier", 1), currentSeason,
                                edition=result.get("edition"))
        except Exception:
            pass
        session.commit()
        return build_success_response(result)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        session.rollback()
        isDbLocked = "database is locked" in str(e).lower()
        if isDbLocked:
            raise HTTPException(status_code=409, detail="Games are in progress — try again in a moment")
        logger.error(f"Card level-up failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to level up card")
    finally:
        session.close()


# ============================================================================
# THE VAULT (permanent collection)
# ============================================================================


@app.post("/api/cards/{cardId}/vault")
def vaultCard(cardId: int, user: _User = Depends(_getCurrentUser)):
    """Permanently move a card into the Vault. IRREVERSIBLE — a vaulted card can
    no longer be equipped, sold, or used in The Combine; it persists across
    seasons and counts toward collection achievements."""
    from database.connection import get_session
    from managers.cardManager import CardManager
    from managers import achievementManager as _am

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        result = cardManager.vaultCard(session, user.id, cardId, currentSeason, currentWeek)
        # Vaulting can complete collection achievements (Hometown Hero, Full
        # Spectrum, etc.) — keep Curator's unique-template count in sync too.
        try:
            _am.syncCuratorProgress(session, user.id, currentSeason)
            _am.syncCollectionAchievements(session, user.id)
        except Exception:
            pass
        session.commit()
        return build_success_response(result)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        session.rollback()
        isDbLocked = "database is locked" in str(e).lower()
        if isDbLocked:
            raise HTTPException(status_code=409, detail="Games are in progress — try again in a moment")
        logger.error(f"Card vault failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to vault card")
    finally:
        session.close()


@app.delete("/api/cards/{cardId}/vault")
def trashVaultedCard(cardId: int, user: _User = Depends(_getCurrentUser)):
    """Remove a card from the Vault — permanently trashes it (no Floobit return).
    Only vaulted cards can be trashed here; un-vaulted cards are sold instead."""
    from database.connection import get_session
    from managers.cardManager import CardManager
    from managers import achievementManager as _am

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        result = cardManager.trashVaultedCard(session, user.id, cardId)
        try:
            _am.syncCuratorProgress(session, user.id, currentSeason)
            _am.syncCollectionAchievements(session, user.id)
        except Exception:
            pass
        session.commit()
        return build_success_response(result)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        session.rollback()
        isDbLocked = "database is locked" in str(e).lower()
        if isDbLocked:
            raise HTTPException(status_code=409, detail="Games are in progress — try again in a moment")
        logger.error(f"Card trash failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to remove card from vault")
    finally:
        session.close()


class ReorderVaultRequest(BaseModel):
    orderedCardIds: List[int]


@app.put("/api/cards/vault/order")
def reorderVault(req: ReorderVaultRequest, user: _User = Depends(_getCurrentUser)):
    """Persist the manual order of the user's vaulted cards (drag-to-arrange).
    Send the full desired order; each card's position becomes its index."""
    from database.connection import get_session
    from managers.cardManager import CardManager

    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)
    session = get_session()
    try:
        result = cardManager.reorderVault(session, user.id, req.orderedCardIds)
        session.commit()
        return build_success_response(result)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        session.rollback()
        logger.error(f"Vault reorder failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to reorder vault")
    finally:
        session.close()


# ============================================================================
# THE SHOWCASE (seasonal collection payout)
# ============================================================================


def _buildShowcasePayload(session, cardManager, userId, currentSeason):
    """Shared GET/PUT response: 8 slots (filled or null) + the live grade, the
    weekly Floobit dividend, the set-bonus multiplier, and the named Active/Almost
    sets. Each featured card carries its own scoring breakdown (multipliers + its
    Floobit share of the dividend) so the payout is fully transparent."""
    from database.models import ShowcaseSlot, UserCard
    from managers import showcaseManager
    from constants import SHOWCASE_SLOTS

    rows = (
        session.query(ShowcaseSlot)
        .filter(ShowcaseSlot.user_id == userId, ShowcaseSlot.season == currentSeason)
        .all()
    )
    bySlot = {r.slot_number: r for r in rows}
    slots = []
    infos = []
    for slotNum in range(1, SHOWCASE_SLOTS + 1):
        row = bySlot.get(slotNum)
        cardData = None
        if row:
            uc = session.get(UserCard, row.user_card_id)
            if uc and uc.card_template:
                cardData = cardManager.serializeCard(uc, currentSeason)
                tpl = uc.card_template
                if tpl.player_id:
                    stats = cardManager.buildPlayerSeasonStats(
                        session, tpl.player_id, tpl.season_created, tpl.position,
                        effectName=(tpl.effect_config or {}).get("effectName", ""))
                    if stats:
                        cardData["playerStats"] = stats
                infos.append(showcaseManager.cardInfo(uc))
        slots.append({"slotNumber": slotNum, "card": cardData})

    score = showcaseManager.evaluate(infos, currentSeason,
                                     showcaseManager.buildLegacyLookup(session, infos))
    # Attach each card's scoring breakdown to its slot (keyed by userCardId).
    byCardId = {b["userCardId"]: b for b in score["cardBreakdown"]}
    for s in slots:
        card = s["card"]
        if card and card.get("id") in byCardId:
            card["showcase"] = byCardId[card["id"]]
    return {
        "slots": slots,
        "slotCount": len([s for s in slots if s["card"]]),
        "maxSlots": SHOWCASE_SLOTS,
        "grade": score["grade"],
        "score": score["score"],
        "weeklyDividend": score["weeklyDividend"],
        "setBonus": score["setBonus"],
        "maxSetBonus": score["maxSetBonus"],
        "dividendRate": score["dividendRate"],
        "scoring": score["scoring"],
        "activeSets": score["activeSets"],
        "almostSets": score["almostSets"],
        "sets": score["sets"],
        "season": currentSeason,
    }


@app.get("/api/cards/showcase")
def getShowcase(user: _User = Depends(_getCurrentUser)):
    """The user's seasonal Showcase: featured slots + live grade / payout / sets."""
    from database.connection import get_session
    from managers.cardManager import CardManager

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        return build_success_response(
            _buildShowcasePayload(session, cardManager, user.id, currentSeason))
    finally:
        session.close()


class ShowcaseSlotInput(BaseModel):
    slotNumber: int
    userCardId: int


class SetShowcaseRequest(BaseModel):
    slots: List[ShowcaseSlotInput]


def _showcaseStandings(session, season: int) -> list:
    """Everyone with a featured Showcase this season, ranked by score (best first):
    [{userId, rank, grade, weeklyDividend, cardCount, activeSets}]. The score itself
    stays private (the site shows the grade it drives)."""
    from database.models import ShowcaseSlot
    from managers import showcaseManager
    userIds = [r[0] for r in session.query(ShowcaseSlot.user_id).filter(
        ShowcaseSlot.season == season).distinct().all()]
    rows = []
    for uid in userIds:
        infos = showcaseManager.loadShowcaseCardInfos(session, uid, season)
        if not infos:
            continue
        ev = showcaseManager.evaluate(infos, season, showcaseManager.buildLegacyLookup(session, infos))
        rows.append({
            "userId": uid,
            "grade": ev["grade"],
            "weeklyDividend": ev["weeklyDividend"],
            "cardCount": len(infos),
            "activeSets": ev["activeSets"],
            "_score": ev["score"],
        })
    rows.sort(key=lambda r: r["_score"], reverse=True)
    for rank, r in enumerate(rows, start=1):
        r.pop("_score")
        r["rank"] = rank
    return rows


@app.get("/api/cards/showcase/leaderboard")
def showcaseLeaderboard(user: _User = Depends(_getCurrentUser)):
    """Ranked list of everyone with a featured Showcase this season. Ranked by the
    score (which drives the grade); grade / weekly dividend / card count exposed."""
    from database.connection import get_session
    from database.models import User as _UserModel

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0

    session = get_session()
    try:
        leaderboard = []
        for r in _showcaseStandings(session, currentSeason):
            u = session.get(_UserModel, r["userId"])
            leaderboard.append({
                "userId": r["userId"],
                "username": (getattr(u, "username", None) or "Anonymous") if u else "Anonymous",
                "grade": r["grade"],
                "weeklyDividend": r["weeklyDividend"],
                "cardCount": r["cardCount"],
                "activeSets": r["activeSets"],
                "isCurrentUser": r["userId"] == user.id,
                "rank": r["rank"],
            })
        return build_success_response({"leaderboard": leaderboard, "season": currentSeason})
    finally:
        session.close()


@app.get("/api/cards/showcase/last-result")
def showcaseLastResult(user: _User = Depends(_getCurrentUser)):
    """End-of-season Showcase recap: the user's TOTAL weekly dividends from their
    most recent COMPLETED season (season < current), plus the weeks paid and the
    grade their showcase finished on. Durable (reads the dividend transactions) so
    offline users see it on their next visit; gated to a completed season so it
    reads as a season wrap, not a mid-season pop. Null if they earned nothing."""
    from database.connection import get_session
    from database.models import CurrencyTransaction
    from managers.showcaseManager import SHOWCASE_DIVIDEND_TX
    import re as _re

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0

    session = get_session()
    try:
        # Most recent completed season with any dividend for this user.
        lastSeason = (
            session.query(CurrencyTransaction.season)
            .filter(
                CurrencyTransaction.user_id == user.id,
                CurrencyTransaction.transaction_type == SHOWCASE_DIVIDEND_TX,
                CurrencyTransaction.season < currentSeason,
            )
            .order_by(CurrencyTransaction.season.desc())
            .first()
        )
        if not lastSeason:
            return build_success_response(None)
        season = lastSeason[0]
        txs = (
            session.query(CurrencyTransaction)
            .filter(
                CurrencyTransaction.user_id == user.id,
                CurrencyTransaction.transaction_type == SHOWCASE_DIVIDEND_TX,
                CurrencyTransaction.season == season,
            )
            .order_by(CurrencyTransaction.week.asc(), CurrencyTransaction.id.asc())
            .all()
        )
        if not txs:
            return build_success_response(None)
        total = sum(t.amount for t in txs)
        m = _re.search(r"grade (\w+)", txs[-1].description or "")
        return build_success_response({
            "season": season,
            "total": total,
            "weeksPaid": len(txs),
            "grade": m.group(1) if m else None,
        })
    finally:
        session.close()


@app.get("/api/cards/showcase/user/{userId}")
def getUserShowcase(userId: int, user: _User = Depends(_getCurrentUser)):
    """View another user's Showcase (read-only) — for browsing from the standings."""
    from database.connection import get_session
    from database.models import User as _UserModel
    from managers.cardManager import CardManager

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        payload = _buildShowcasePayload(session, cardManager, userId, currentSeason)
        u = session.get(_UserModel, userId)
        payload["username"] = (getattr(u, "username", None) or "Anonymous") if u else "Anonymous"
        payload["userId"] = userId
        return build_success_response(payload)
    finally:
        session.close()


@app.put("/api/cards/showcase")
def setShowcase(req: SetShowcaseRequest, user: _User = Depends(_getCurrentUser)):
    """Replace the user's featured cards for the season. Only vaulted cards may
    be featured. Send the full set of filled slots (empty slots omitted)."""
    from database.connection import get_session
    from database.models import ShowcaseSlot, UserCard
    from managers.cardManager import CardManager
    from constants import SHOWCASE_SLOTS

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    # Validate slot numbers + uniqueness
    slotNums = [s.slotNumber for s in req.slots]
    for n in slotNums:
        if n < 1 or n > SHOWCASE_SLOTS:
            raise HTTPException(status_code=400, detail=f"Invalid slot number: {n}")
    if len(slotNums) != len(set(slotNums)):
        raise HTTPException(status_code=400, detail="Duplicate slot numbers")
    cardIds = [s.userCardId for s in req.slots]
    if len(cardIds) != len(set(cardIds)):
        raise HTTPException(status_code=400, detail="A card can't be featured in two slots")

    session = get_session()
    try:
        # Every featured card must be owned by the user and vaulted
        for s in req.slots:
            uc = session.query(UserCard).filter_by(id=s.userCardId, user_id=user.id).first()
            if not uc:
                raise HTTPException(status_code=400, detail=f"Card {s.userCardId} not found")
            if not getattr(uc, "vaulted", False):
                raise HTTPException(status_code=400, detail="Only vaulted cards can be featured")

        # Replace the whole selection for this season
        session.query(ShowcaseSlot).filter(
            ShowcaseSlot.user_id == user.id, ShowcaseSlot.season == currentSeason,
        ).delete(synchronize_session=False)
        for s in req.slots:
            session.add(ShowcaseSlot(
                user_id=user.id, season=currentSeason,
                slot_number=s.slotNumber, user_card_id=s.userCardId,
            ))
        session.commit()
        return build_success_response(
            _buildShowcasePayload(session, cardManager, user.id, currentSeason))
    except HTTPException:
        session.rollback()
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Set showcase failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to update showcase")
    finally:
        session.close()


# ============================================================================
# EQUIPPED CARDS
# ============================================================================


@app.get("/api/cards/equipped")
def getEquippedCards(user: _User = Depends(_getCurrentUser)):
    """Get the user's equipped cards for the current week."""
    from database.connection import get_session
    from database.models import FantasyRoster, EquippedCard, UserCard, CardTemplate
    from database.repositories.card_repositories import EquippedCardRepository
    from managers.cardManager import CardManager

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0

    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)
    session = get_session()
    try:
        equippedRepo = EquippedCardRepository(session)
        equipped = equippedRepo.getByUserWeek(user.id, currentSeason, currentWeek)

        # Has the user explicitly set (possibly empty) equipped cards for this week?
        # If so, skip the auto-carry-forward so unequipping everything actually sticks.
        _rosterForMarker = session.query(FantasyRoster).filter_by(
            user_id=user.id, season=currentSeason,
        ).first()
        _lastSetWeek = _rosterForMarker.last_equipped_set_week if _rosterForMarker else None
        _explicitlySetThisWeek = _lastSetWeek == currentWeek

        # Auto-carry forward: if no cards equipped this week, find the most recent week that has them
        if not equipped and currentWeek > 1 and not _explicitlySetThisWeek:
            # If games are active, lockWeek() already ran — auto-carried cards must also be locked
            gamesActive = _areGamesStarted()
            prevEquipped = []
            # Never look back past the user's last explicit set: an empty week there was
            # emptied on purpose (between weeks, edits land on the week just played).
            for lookback in range(currentWeek - 1, max(_lastSetWeek or 1, 1) - 1, -1):
                prevEquipped = equippedRepo.getByUserWeek(user.id, currentSeason, lookback)
                if prevEquipped:
                    break
            # Check if user qualifies for the FLEX slot this week (slot_number 7 —
            # MVP card or active powerup). NOTE: slot 6 is the KICKER, not gated.
            hasExtraSlotForCarry = False
            if any(prev.slot_number == 7 for prev in prevEquipped):
                from database.repositories.shop_repository import ShopPurchaseRepository
                # Check for MVP card in the carry-forward set
                for prev in prevEquipped:
                    uc = session.get(UserCard, prev.user_card_id)
                    if uc:
                        tmpl = session.get(CardTemplate, uc.card_template_id)
                        if tmpl and tmpl.classification and "mvp" in tmpl.classification:
                            hasExtraSlotForCarry = True
                            break
                if not hasExtraSlotForCarry:
                    shopRepo = ShopPurchaseRepository(session)
                    activeSlot = shopRepo.getActiveTempCardSlot(user.id, currentSeason, currentWeek)
                    hasExtraSlotForCarry = activeSlot is not None

            for prev in prevEquipped:
                # Skip the FLEX card (slot 7) if user no longer qualifies for it
                if prev.slot_number == 7 and not hasExtraSlotForCarry:
                    continue
                # Verify card still exists, is active season, and isn't vaulted
                userCard = session.get(UserCard, prev.user_card_id)
                if not userCard or getattr(userCard, "vaulted", False):
                    continue
                template = session.get(CardTemplate, userCard.card_template_id)
                if not template or template.season_created != currentSeason:
                    continue
                # Carry forward existing streak count — actual increment happens at week end.
                # Preserve a 0 (just-broken) — `or 1` would clobber the restart-penalty signal.
                prevStreak = getattr(prev, 'streak_count', 1)
                if prevStreak is None:
                    prevStreak = 1
                # Carry forward the All-Pro swap-bonus flag too. Without this,
                # a card that granted a swap last week looks like a fresh equip
                # this week, and unequipping it skips the refund — letting users
                # accumulate swaps by equip/unequip cycles.
                prevSwapBonus = bool(getattr(prev, 'swap_bonus_active', False))
                # Carry forward streak peak-decay state. Without this, the
                # new week's EquippedCard row has peak_output=NULL, and a
                # cold-week compute falls back to base instead of holding
                # the prior peak / decaying from it.
                prevPeakOutput = getattr(prev, 'peak_output', None)
                prevWeeksSinceBreak = getattr(prev, 'weeks_since_break', 0) or 0
                equippedRepo.save(EquippedCard(
                    user_id=user.id,
                    season=currentSeason,
                    week=currentWeek,
                    slot_number=prev.slot_number,
                    slot=prev.slot,  # fusion: carry the position-slot string too
                    user_card_id=prev.user_card_id,
                    locked=gamesActive,
                    streak_count=prevStreak,
                    swap_bonus_active=prevSwapBonus,
                    peak_output=prevPeakOutput,
                    weeks_since_break=prevWeeksSinceBreak,
                ))
            session.commit()
            equipped = equippedRepo.getByUserWeek(user.id, currentSeason, currentWeek)

        # Fusion: the roster IS the equipped cards, so "match" detection runs
        # against the players DEPICTED by the equipped cards (not FantasyRosterPlayer
        # rows). The match multiplier itself is removed in Phase 4.
        rosterPlayerIds = {eq.user_card.card_template.player_id for eq in equipped}

        # Glitch display flags (docs/GLITCH_CARDS.md). The lineup renders from this
        # endpoint alone and has no score breakdowns, so the two flags its VISUAL
        # treatment needs are resolved here: whether the depicted player is awakened, and
        # whether this card's glitch fired in the settled week.
        try:
            from managers.glitchCards import displayFlagsFor
            glitchFlags = displayFlagsFor(session, equipped, currentSeason, currentWeek)
        except Exception:
            glitchFlags = {}

        result = []
        for eq in equipped:
            cardData = cardManager.serializeCard(eq.user_card, currentSeason)
            template = eq.user_card.card_template
            # The card BACK shows the depicted player's season stat line, and
            # serializeCard does not attach it — the pack-reveal and collection paths
            # each add it themselves. Without this every equipped card's back read
            # "No stats recorded yet", which is exactly the season a fantasy player
            # most wants to see.
            try:
                _ps = cardManager.buildPlayerSeasonStats(
                    session, template.player_id, template.season_created, template.position,
                    effectName=(template.effect_config or {}).get("effectName", ""),
                ) if template.player_id else None
                if _ps:
                    cardData["playerStats"] = _ps
            except Exception:
                pass
            _gf = glitchFlags.get(eq.user_card_id)
            if _gf:
                cardData["glitchAwakened"] = _gf["awakened"]
                cardData["glitchSurged"] = _gf["surged"]
            # All-Pro cards carry a swap-grant state per equipped instance:
            # True = grant unused (refundable on unequip), False = grant used.
            # Non-All-Pro cards return None (UI shows the badge normally).
            isAllPro = bool(template.classification and "all_pro" in template.classification)
            swapBonusActive = bool(getattr(eq, 'swap_bonus_active', False)) if isAllPro else None
            result.append({
                "slot": eq.slot,  # fusion position slot (QB/RB/WR1/WR2/TE/K/FLEX)
                "slotNumber": eq.slot_number,
                "card": cardData,
                "playerId": template.player_id,
                "isMatch": template.player_id in rosterPlayerIds,
                "locked": eq.locked,
                "streakCount": getattr(eq, 'streak_count', 1) or 1,
                "cardTeamId": template.team_id,
                "templatePosition": template.position,
                "swapBonusActive": swapBonusActive,
            })

        # Who gets the FLEX slot: an MVP card equipped, OR an active temp_card_slot power-up.
        # ⚠️ ONE SLOT, NOT ONE EACH -- this is an if/else onto a single `hasExtraSlot`, so
        # the two sources do NOT stack and MVP wins. The guide says so now; the SHOP does
        # not, and will happily sell Accession to somebody already holding an MVP card.
        from database.repositories.shop_repository import ShopPurchaseRepository
        mvpEquipped = _mvpCardEquipped(session, user.id, currentSeason, currentWeek)
        extraSlotSource = None  # "mvp" | "temp_card_slot"
        extraSlotInfo = None
        if mvpEquipped:
            hasExtraSlot = True
            extraSlotSource = "mvp"
        else:
            shopRepo = ShopPurchaseRepository(session)
            activeSlot = shopRepo.getActiveTempCardSlot(user.id, currentSeason, currentWeek)
            hasExtraSlot = activeSlot is not None
            if activeSlot is not None:
                extraSlotSource = "temp_card_slot"
                deferred = activeSlot.week > currentWeek
                weeksRemaining = activeSlot.expires_at_week - currentWeek + (0 if deferred else 1)
                extraSlotInfo = {
                    "slug": "temp_card_slot",
                    "displayName": "Accession",
                    "expiresAtWeek": activeSlot.expires_at_week,
                    "weeksRemaining": max(0, weeksRemaining),
                    "expiring": weeksRemaining == 1,
                    "pending": deferred,
                }

        return build_success_response({
            "equippedCards": result,
            "season": currentSeason,
            "week": currentWeek,
            "gamesActive": _areGamesStarted(),
            "gamesScheduled": _areGamesScheduled(),
            "hasExtraSlot": hasExtraSlot,
            "extraSlotSource": extraSlotSource,
            "extraSlotPowerup": extraSlotInfo,
        })
    finally:
        session.close()


@app.get("/api/cards/equipped/public/{user_id}")
def getEquippedCardsPublic(user_id: int, season: int, week: int):
    """Public read of a user's equipped cards for a given (season, week).

    Used by the fantasy leaderboard expand to show each user's equipped
    hand alongside their roster. No auth — leaderboards are public.
    """
    from database.connection import get_session
    from database.models import EquippedCard, UserCard, CardTemplate, FantasyRoster
    from database.repositories.card_repositories import EquippedCardRepository
    from managers.cardManager import CardManager

    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)
    session = get_session()
    try:
        equippedRepo = EquippedCardRepository(session)
        equipped = equippedRepo.getByUserWeek(user_id, season, week)

        # Fusion: match detection runs against the depicted players of the
        # equipped cards (the roster IS the equipped cards).
        rosterPlayerIds = {eq.user_card.card_template.player_id for eq in equipped}

        result = []
        for eq in equipped:
            cardData = cardManager.serializeCard(eq.user_card, season)
            template = eq.user_card.card_template
            result.append({
                "slot": eq.slot,  # fusion position slot (QB/RB/WR1/WR2/TE/K/FLEX)
                "slotNumber": eq.slot_number,
                "card": cardData,
                "playerId": template.player_id,
                "isMatch": template.player_id in rosterPlayerIds,
                "streakCount": getattr(eq, 'streak_count', 1) or 1,
                "cardTeamId": template.team_id,
                "templatePosition": template.position,
            })
        return build_success_response({
            "equippedCards": result,
            "userId": user_id,
            "season": season,
            "week": week,
        })
    finally:
        session.close()


class EquipCardSlot(BaseModel):
    # Fusion: cards are equipped into POSITION slots (QB/RB/WR1/WR2/TE/K/FLEX). The
    # server derives slot_number from the slot via SLOT_TO_ORDINAL.
    slot: str
    # ⚠️ OPTIONAL, because a POOL card has no `UserCard` row until it is fielded. The
    # client sends `userCardId` for a card the user owns and `templateId` for one taken
    # from the base pool; the server materializes the row (see `claimBaseCard`) before
    # any validation runs, so everything downstream keeps working on ids alone.
    userCardId: Optional[int] = None
    templateId: Optional[int] = None

class EquipCardsRequest(BaseModel):
    cards: List[EquipCardSlot]


@app.put("/api/cards/equipped")
def setEquippedCards(
    req: EquipCardsRequest,
    user: _User = Depends(_getCurrentUser),
):
    """Set the user's equipped cards for the current week."""
    from database.connection import get_session
    from database.models import FantasyRoster, EquippedCard, UserCard, CardTemplate
    from database.repositories.card_repositories import EquippedCardRepository
    from managers.cardManager import (
        FUSION_ALL_SLOTS, FUSION_BASE_SLOTS, FLEX_SLOT, SLOT_TO_ORDINAL, cardFitsSlot,
    )

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0

    # Validate slot names (fusion position slots: QB/RB/WR1/WR2/TE/K/FLEX)
    for c in req.cards:
        if c.slot not in FUSION_ALL_SLOTS:
            raise HTTPException(status_code=400, detail=f"Invalid slot: {c.slot}")

    # No duplicate slots
    slots = [c.slot for c in req.cards]
    if len(slots) != len(set(slots)):
        raise HTTPException(status_code=400, detail="Duplicate slot")

    session = get_session()
    try:
        # ⚠️ MATERIALIZE POOL CARDS FIRST, BEFORE THE DUPLICATE CHECK AND THE OWNERSHIP
        # LOOP. Every rule below this point reasons about `userCardId`, so resolving the
        # pool here means the base pool needs no special case anywhere downstream — the
        # rest of the handler cannot tell a claimed floor print from a pulled card.
        #
        # ⚠️ It also has to run before the duplicate check specifically: two slots asking
        # for the SAME pool template resolve to the same `UserCard` (claim is
        # get-or-create), and that is a duplicate the user must be told about rather than
        # a pair of rows quietly pointing at one card.
        from managers.cardManager import CardManager as _CM
        for c in req.cards:
            if c.userCardId is None:
                if c.templateId is None:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Slot {c.slot} names neither a card nor a player")
                try:
                    c.userCardId = _CM.claimBaseCard(
                        session, user.id, c.templateId, currentSeason).id
                except ValueError as e:
                    raise HTTPException(status_code=400, detail=str(e))

        # No duplicate card IDs
        cardIds = [c.userCardId for c in req.cards]
        if len(cardIds) != len(set(cardIds)):
            raise HTTPException(status_code=400,
                                detail="Cannot equip the same card in multiple slots")
        # Fusion: the equip endpoint OWNS the FantasyRoster row — it's the leaderboard
        # anchor + WeeklyCardBonus.roster_id FK, and the season-end auto-lock only locks
        # rows that exist. Get-or-create it here so a user who only ever equips cards
        # (never touched the old fantasy-roster PUT) still gets a row.
        roster = session.query(FantasyRoster).filter_by(
            user_id=user.id, season=currentSeason
        ).first()
        if roster is None:
            roster = FantasyRoster(user_id=user.id, season=currentSeason)
            session.add(roster)
            session.flush()

        equippedRepo = EquippedCardRepository(session)

        # Check lock state: once locked, no changes allowed
        existing = equippedRepo.getByUserWeek(user.id, currentSeason, currentWeek)
        if any(e.locked for e in existing):
            raise HTTPException(status_code=409, detail="Cards are locked for this week")

        # Validate each card belongs to user and is active; collect classifications
        hasMvp = False
        cardTemplates = {}  # userCardId → template
        for c in req.cards:
            userCard = session.query(UserCard).filter_by(id=c.userCardId, user_id=user.id).first()
            if not userCard:
                raise HTTPException(status_code=400, detail=f"Card {c.userCardId} not found")
            if getattr(userCard, "vaulted", False):
                raise HTTPException(status_code=400, detail="Vaulted cards can't be equipped")
            template = session.query(CardTemplate).filter_by(id=userCard.card_template_id).first()
            if not template or template.season_created != currentSeason:
                raise HTTPException(status_code=400, detail=f"Card {c.userCardId} is not active this season")
            cardTemplates[c.userCardId] = template
            if template.classification and "mvp" in template.classification:
                hasMvp = True

        # Fusion: a card's depicted player position must fit its slot (FLEX = any).
        for c in req.cards:
            tmpl = cardTemplates[c.userCardId]
            if not cardFitsSlot(tmpl.position, c.slot):
                raise HTTPException(
                    status_code=400,
                    detail=f"{tmpl.player_name} can't fill the {c.slot} slot",
                )

        # Fusion: no duplicate PLAYER across slots. Two different cards can depict
        # the same player; equipping both would field that player twice. Reject
        # here alongside the no-dup-card-id + no-dup-effect checks.
        seenPlayers: Dict[int, int] = {}
        for c in req.cards:
            pid = cardTemplates[c.userCardId].player_id
            if pid in seenPlayers:
                raise HTTPException(
                    status_code=400,
                    detail=f"{cardTemplates[c.userCardId].player_name} is already in your "
                    f"lineup — the same player can't fill two slots.",
                )
            seenPlayers[pid] = c.userCardId

        # No-duplicate-effects rule: a user can equip at most one card with
        # each effectName. Two of the same effect stacked too hard under
        # bonus-additive math (two Droughts both growing their streak, two
        # Hedges adding 500 FP floor, etc.). A future "stack" powerup /
        # card may relax this — for now, reject at equip time.
        effectCounts: Dict[str, str] = {}
        for c in req.cards:
            cfg = cardTemplates[c.userCardId].effect_config or {}
            effectName = cfg.get("effectName") or ""
            # No-effect floor cards ('none'/blank) are exempt — a legal floor lineup
            # can field several sub-base "standard" cards, all effectName 'none'.
            if effectName in ("", "none"):
                continue
            if effectName in effectCounts:
                displayName = cfg.get("displayName") or effectName
                raise HTTPException(
                    status_code=400,
                    detail=f"Can't equip two of the same effect ({displayName}). Pick a different card.",
                )
            effectCounts[effectName] = effectName

        # FLEX slot unlock (fusion): the 7th slot is available only with an MVP card
        # equipped this set OR an active Accession (temp_card_slot) power-up. The six
        # base slots are always available (one per position).
        if any(c.slot == FLEX_SLOT for c in req.cards):
            hasFlexUnlock = hasMvp
            if not hasFlexUnlock:
                from database.repositories.shop_repository import ShopPurchaseRepository
                shopRepo = ShopPurchaseRepository(session)
                hasFlexUnlock = shopRepo.getActiveTempCardSlot(
                    user.id, currentSeason, currentWeek
                ) is not None
            if not hasFlexUnlock:
                raise HTTPException(
                    status_code=400,
                    detail="The FLEX slot requires an MVP card equipped or the Accession power-up",
                )

        # Track previously equipped cards before clearing
        previousEquipped = equippedRepo.getByUserWeek(user.id, currentSeason, currentWeek)

        # Streaks need to inherit from the LAST WEEK the card was equipped,
        # not just the current week's prior row. Without this, every PUT to
        # the equipped set on a new week resets streak_count to default 1,
        # because previousEquipped (current week) is empty on a first-equip
        # of the week. Build a lookup by user_card_id from the most recent
        # week the card appeared, falling back to current-week prior row,
        # then default 1.
        priorWeekEquipped = []
        try:
            from database.models import EquippedCard as _EC
            priorRows = (
                session.query(_EC)
                .filter(
                    _EC.user_id == user.id,
                    _EC.season == currentSeason,
                    _EC.week < currentWeek,
                )
                .order_by(_EC.week.desc())
                .all()
            )
            # First (most recent) row per user_card_id wins.
            seen = set()
            for r in priorRows:
                if r.user_card_id in seen:
                    continue
                seen.add(r.user_card_id)
                priorWeekEquipped.append(r)
        except Exception:
            pass

        # Merge: current-week rows take precedence (already-active streaks
        # on a re-PUT this same week), then fall back to prior-week.
        def _buildLookup(field, default):
            out: dict = {}
            for prev in priorWeekEquipped:
                v = getattr(prev, field, default)
                out[prev.user_card_id] = v if v is not None else default
            for prev in previousEquipped:
                v = getattr(prev, field, default)
                out[prev.user_card_id] = v if v is not None else default
            return out

        prevStreakByCardId = _buildLookup('streak_count', 1)
        prevPeakByCardId = {}
        for prev in priorWeekEquipped + list(previousEquipped):
            v = getattr(prev, 'peak_output', None)
            if v is not None:
                prevPeakByCardId[prev.user_card_id] = v
        prevWeeksSinceByCardId = _buildLookup('weeks_since_break', 0)

        # Clear existing and set new. Mark the roster so the GET auto-carry-forward
        # doesn't un-do an intentional empty equip set.
        roster.last_equipped_set_week = currentWeek
        equippedRepo.deleteByUserWeek(user.id, currentSeason, currentWeek)
        for c in req.cards:
            equippedRepo.save(EquippedCard(
                user_id=user.id,
                season=currentSeason,
                week=currentWeek,
                slot=c.slot,
                slot_number=SLOT_TO_ORDINAL[c.slot],
                user_card_id=c.userCardId,
                # Unlocked: equipping is only reachable BETWEEN slates. The frontend gates
                # on `!gamesActive && !locked` (Lineup.tsx), `activeGames` is cleared
                # between weeks, and `lockAllForWeek` locks the whole week at kickoff.
                locked=False,
                streak_count=prevStreakByCardId.get(c.userCardId, 1),
                peak_output=prevPeakByCardId.get(c.userCardId),
                weeks_since_break=prevWeeksSinceByCardId.get(c.userCardId, 0),
            ))

        # Fusion: the roster IS the equipped cards, so the Loyalty snapshot is the
        # user's INITIAL equipped set this season (the depicted players), captured on
        # the first non-empty equip and never overwritten. Replaces the old
        # first-fantasy-roster-save snapshot.
        if req.cards and not roster.initial_player_ids:
            import json as _json
            roster.initial_player_ids = _json.dumps(
                [int(cardTemplates[c.userCardId].player_id) for c in req.cards]
            )

        # (The All-Pro swap-grant machinery is retired with the swap system in the
        # fantasy/cards fusion — All-Pro is a FREED classification, reuse TBD.)

        # Achievement hooks — first card equipped + Gilded (all Prismatic/Diamond full set)
        if req.cards:
            from managers import achievementManager as _am
            _am.onCardEquipped(session, user.id)
            # ⚠️ `onFantasyRosterSet` (Field General) used to fire on the NEXT LINE, off
            # this same condition. Since the fusion, equipping IS setting your lineup, so
            # the two were one act awarding two badges and two lots of floobits from one
            # click. Field General is retired and its hook is gone.
            # Gilded — a FULL lineup of Prismatic/Diamond cards. ⚠️ The floor was 5,
            # which was a full equipped set before the fusion; the lineup now has six
            # base slots (QB/RB/WR1/WR2/TE/K), so 5 let one slot sit empty and still
            # called it a full set. Matched to the composition secrets below.
            GILDED_EDITIONS = {"prismatic", "diamond"}
            if len(req.cards) >= len(FUSION_BASE_SLOTS):
                allGilded = all(
                    (cardTemplates.get(c.userCardId) and cardTemplates[c.userCardId].edition in GILDED_EDITIONS)
                    for c in req.cards
                )
                if allGilded:
                    _am.unlockSecret(session, user.id, "gilded")

            # Composition secrets — inspect the DEPICTED players of a full lineup
            # (all 6 base slots; FLEX optional). Migrated from the retired fantasy
            # PUT, now keyed off the equipped cards' players.
            if len(req.cards) >= len(FUSION_BASE_SLOTS):
                from database.models import Player
                from api_response_builders import PlayerResponseBuilder
                depictedIds = [cardTemplates[c.userCardId].player_id for c in req.cards]
                players = session.query(Player).filter(Player.id.in_(depictedIds)).all()
                if len(players) == len(set(depictedIds)):
                    # Shoestring — every fielded player rated 3 stars or lower
                    if all(PlayerResponseBuilder.calculateStarRating(p.player_rating) <= 3
                           for p in players):
                        _am.unlockSecret(session, user.id, "shoestring")
                    # Homer — every fielded player on your favorite team
                    favTeamId = getattr(user, "favorite_team_id", None)
                    if favTeamId and all(p.team_id == favTeamId for p in players):
                        _am.unlockSecret(session, user.id, "homer")
                    # Greenhorn — every fielded player is a rookie (first season)
                    if all(getattr(p, "seasons_played", 0) == 0 for p in players):
                        _am.unlockSecret(session, user.id, "greenhorn")

        session.commit()

        return build_success_response({"message": "Cards equipped"})
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Equip cards failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to equip cards")
    finally:
        session.close()


# ============================================================================
# PACKS & SHOP
# ============================================================================


def _regularSeasonWeeksPlayed(seasonNumber: int) -> Optional[int]:
    """The newest regular-season week with a FINAL game, read off the games table.

    ⚠️ `seasons.current_week` CANNOT BE TRUSTED FOR THIS. Measured on production with
    28 weeks of season-2 games already final, that column read **0** — and there is no
    `is_complete` column at all, so `Season.isComplete` lives only in memory and comes
    back False on every load. `_isRegularSeason` believed both, so after any restart it
    reported "regular season" forever and every purchase gate below it went inert.

    The games table is the thing that actually moved.
    """
    try:
        from database.connection import get_session as _gs
        from sqlalchemy import text as _text
        _s = _gs()
        try:
            row = _s.execute(_text("""
                SELECT MAX(week) FROM games
                WHERE season = :s AND LOWER(status) = 'final'
                  AND (is_playoff IS NULL OR is_playoff = 0)
            """), {'s': seasonNumber}).fetchone()
            return int(row[0]) if row and row[0] is not None else 0
        finally:
            _s.close()
    except Exception:
        return None


def _tradesHidden() -> bool:
    """Every trade surface is hidden while trading is off (owner, 2026-10-03: "scrub the
    site of trades altogether"): the Transactions page and its endpoints, the team page's
    trades and picks, trade news and the recap's trade rows. The records stay in the
    database, so turning trading back on brings them back."""
    from constants import tradingEnabled
    try:
        return not tradingEnabled()
    except Exception:
        return True


def _transactionsAvailable(cs) -> bool:
    """Whether the Transactions page is open: from the start of the season, through the
    playoffs and the offseason (owner, 2026-11-02: fans should see the upcoming draft class
    and the possible free agents all season). It used to open at week 15, with the
    in-season trade window; the trade sections still follow trading itself (empty while
    trading is off), not this."""
    return cs is not None


def _isRegularSeason() -> bool:
    """True while regular-season fantasy is live (through week 28's games).

    This used to be `_isShopOpen` and closed the whole shop the moment week 28
    finished. The shop is now open ALL YEAR; what changes outside the regular
    season is WHAT you can buy — see `_showpieceOnly`.
    """
    sm = floosball_app.seasonManager if floosball_app else None
    if not sm or not sm.currentSeason:
        return False
    cs = sm.currentSeason

    # The durable answer first: 28 regular-season weeks in the books means it is over,
    # whatever the in-memory counters say after a restart.
    played = _regularSeasonWeeksPlayed(getattr(cs, 'seasonNumber', 0) or 0)
    if played is not None and played >= 28:
        return False

    if cs.isComplete or cs.currentWeek > 28:
        return False
    if cs.currentWeek == 28 and cs.completedWeekGames is not None:
        return False
    return True


def _isShopOpen() -> bool:
    """The shop never closes now. Kept as a function because the packs/shop
    payloads publish it and the frontend reads it."""
    return True


def _showpieceOnly() -> bool:
    """Outside the regular season, only SHOWPIECES are purchasable.

    A fantasy card is season-scoped at equip time and fantasy doesn't run in the
    postseason, so a fantasy card bought after week 28 could never be fielded —
    selling one would be selling a brick. Showpieces lose nothing: they are never
    fielded anyway, and they keep earning through the Showcase (whose recency
    curve tapers to a floor rather than cutting off)."""
    return not _isRegularSeason()


def _requireShopOpen():
    """Guard on every purchase endpoint (packs, singles, rerolls).

    The shop no longer CLOSES — it is open all year (owner, 2026-08-02) — so this
    no longer raises on its own. What changes outside the regular season is WHAT
    can be bought; see `_requireCollectionOnly`, which the pack and single-card
    paths call with the thing being purchased.

    Kept as a call site rather than deleted: it is the documented choke point for
    purchase gating, and five endpoints already route through it."""
    return True


def _requireCollectionOnly(packType=None) -> None:
    """Outside the regular season, only COLLECTION products are purchasable.

    A fantasy pack bought after week 28 yields cards that can never be equipped —
    fantasy is over and the cards are season-scoped. The Legacy Pack loses
    nothing, because its cards are never equipped anyway and keep earning through
    the Showcase."""
    if not _showpieceOnly():
        return
    if packType is not None and getattr(packType, 'theme_type', None) == 'collection':
        return
    raise HTTPException(
        status_code=403,
        detail="Only the Collection Pack is available outside the regular season",
    )


@app.get("/api/packs/types")
def getPackTypes(response: Response, user: Optional[_User] = Depends(_getOptionalUser)):
    """Get available pack types with costs and daily purchase limits.

    Three slices in the response:
      - packs: standard tiers in the current shop_day rotation (humble/grand/exquisite)
      - themedPacks: 4 themed packs from this cycle's FeaturedPackRotation
      - starter: free starter pack (returned separately, special UX)
    """
    # No public cache — response is user-specific (starter claim status +
    # per-pack daily-limit counters). A shared cache here would mix users.
    response.headers["Cache-Control"] = "private, no-store"
    from database.connection import get_session
    from database.models import PackOpening, PendingPackOpening, User
    from database.repositories.card_repositories import PackTypeRepository
    from managers.cardManager import (
        DAILY_PACK_LIMITS, MAX_PACKS_PER_SHOP_CYCLE,
        getActivePackNames, shopDayOfSeason, _countPacksThisCycle,
        _countsTowardCycleCap,
    )
    from datetime import datetime

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 1
    shopDay = shopDayOfSeason(currentWeek)
    activeNames = set(getActivePackNames(shopDay))

    session = get_session()
    try:
        packRepo = PackTypeRepository(session)
        packs = packRepo.getAll()
        rotated = [p for p in packs if p.name in activeNames]
        starterPack = next((p for p in packs if p.name == 'starter'), None)

        # Themed packs come from the rotation table. Pull (or lazily generate)
        # via cardManager. Rotation is per-user so each player sees their own
        # set; the reroll endpoint regenerates it.
        themedPacks = []
        if user is not None and currentSeason > 0:
            try:
                from managers.cardManager import CardManager
                cm = CardManager(floosball_app.serviceContainer if floosball_app else None)
                themedPacks = cm.getActiveThemedPacks(
                    session, user.id, currentSeason, currentWeek
                )
                # Commit the rotation rows that getActiveThemedPacks may have
                # inserted; otherwise they vanish when the session closes.
                session.commit()
            except Exception as e:
                logger.warning(f"Themed pack rotation fetch failed: {e}")
                session.rollback()
                themedPacks = []

        # Count today's purchases per pack type (committed + pending) if authed
        todayCounts = {}
        starterClaimed = False
        if user:
            dayStart = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
            # The collection pack is surfaced OUTSIDE both lists (it never
            # rotates), so it has to be added explicitly or it never gets a
            # todayCounts entry — remainingToday then reads as full forever and
            # the pack never leaves the shelf after being opened.
            _collectionPt = next((p for p in packs if p.name == 'themed_collection'), None)
            _countable = list(rotated) + list(themedPacks)
            if _collectionPt is not None and _collectionPt not in _countable:
                _countable.append(_collectionPt)
            for p in _countable:
                # Only paid openings count toward the daily shop limit.
                # Free grants (achievement rewards, starter packs) have
                # cost=0 and must not consume the shop allowance.
                committed = session.query(PackOpening).filter(
                    PackOpening.user_id == user.id,
                    PackOpening.pack_type_id == p.id,
                    PackOpening.opened_at >= dayStart,
                    PackOpening.cost > 0,
                ).count()
                pending = session.query(PendingPackOpening).filter(
                    PendingPackOpening.user_id == user.id,
                    PendingPackOpening.pack_type_id == p.id,
                    PendingPackOpening.opened_at >= dayStart,
                    PendingPackOpening.cost_paid > 0,
                ).count()
                todayCounts[p.id] = committed + pending
            dbUser = session.query(User).filter_by(id=user.id).first()
            starterClaimed = (dbUser and dbUser.starter_pack_claimed_season == currentSeason)

        def _packDict(p):
            dailyLimit = DAILY_PACK_LIMITS.get(p.name)
            base = {
                "id": p.id,
                "name": p.name,
                "displayName": p.display_name,
                "cost": p.cost,
                "cardsPerPack": p.cards_per_pack,
                "cardsKept": p.cards_kept,
                "description": p.description,
                "guaranteedRarity": p.guaranteed_rarity,
                "dailyLimit": dailyLimit,
                "remainingToday": max(0, (dailyLimit or 99) - todayCounts.get(p.id, 0)) if (user and dailyLimit is not None) else None,
                # Whether the 5-per-cycle cap applies to this pack. Published
                # rather than left to the client to infer: the purchase path
                # already exempts always-available packs, and a client that
                # re-derives the rule drifts from it. That is exactly what
                # happened here — the API would sell the Collection Pack at 5/5
                # and the shop grayed the button out with "Cycle full".
                "countsTowardCycle": _countsTowardCycleCap(p),
            }
            if p.theme_type:
                base["themeType"] = p.theme_type
                base["themeValue"] = p.theme_value
            return base

        cyclePacksOpened = _countPacksThisCycle(session, user.id, currentSeason, currentWeek) if user else 0
        cycleRemaining = max(0, MAX_PACKS_PER_SHOP_CYCLE - cyclePacksOpened)
        # The Collection Pack never rotates. It is the ONLY product on sale
        # outside the regular season, so it has to be visible every day of the
        # year; dropping it into the rotating themed pool would hide it exactly
        # when it's the only thing to buy.
        collectionPack = next((p for p in packs if p.name == 'themed_collection'), None)
        return build_success_response({
            "packs": [_packDict(p) for p in rotated],
            "themedPacks": [_packDict(p) for p in themedPacks],
            "collectionPack": _packDict(collectionPack) if collectionPack else None,
            "starter": ({
                **_packDict(starterPack),
                "claimedThisSeason": starterClaimed,
            } if starterPack else None),
            "shopDay": shopDay,
            "shopOpen": _isShopOpen(),
            "collectionOnly": _showpieceOnly(),
            "cycleLimit": MAX_PACKS_PER_SHOP_CYCLE,
            "cyclePacksOpened": cyclePacksOpened,
            "cycleRemaining": cycleRemaining,
        })
    finally:
        session.close()


@app.get("/api/packs/pending")
def getPendingPack(user: _User = Depends(_getCurrentUser)):
    """Return the user's most recent un-selected pack reveal, if any.

    The reveal+select purchase flow creates a PendingPackOpening row when
    the user pays/claims a pack, and only deletes it when they confirm
    their card picks via /api/packs/select. If the page refreshes between
    those two steps, the modal disappears from the UI but the row stays
    in the DB — the user has effectively paid (or claimed an achievement
    reward) but can't complete the selection. This endpoint lets the
    frontend re-open the picker on next page load.

    Returns `null` data when no pending pack exists.
    """
    from database.connection import get_session
    from database.models import PendingPackOpening, CardTemplate
    from managers.cardManager import CardManager

    session = get_session()
    try:
        pending = (
            session.query(PendingPackOpening)
            .filter(PendingPackOpening.user_id == user.id)
            .order_by(PendingPackOpening.opened_at.desc())
            .first()
        )
        if pending is None:
            return build_success_response(None)

        revealedIds = list(pending.revealed_template_ids or [])
        if not revealedIds:
            return build_success_response(None)

        sm = floosball_app.seasonManager if floosball_app else None
        currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else pending.season
        currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
        cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

        # Re-serialize the templates the same way revealPack did originally.
        templates = (
            session.query(CardTemplate)
            .filter(CardTemplate.id.in_(revealedIds))
            .all()
        )
        # Preserve the original draw order — DB query returns them
        # arbitrarily; we want indices to match what selectPackKeeps expects.
        byId = {t.id: t for t in templates}
        ordered = [byId[tid] for tid in revealedIds if tid in byId]
        # session so the card backs carry season stats, and currentWeek so the
        # vault state matches what selection will actually produce.
        revealed = [cardManager._serializeTemplate(t, currentSeason, currentWeek, session=session)
                    for t in ordered]

        packType = pending.pack_type
        return build_success_response({
            "pendingId": pending.id,
            "packName": packType.display_name if packType else "Pack",
            "cost": pending.cost_paid or 0,
            "cardsPerPack": packType.cards_per_pack if packType else len(revealed),
            "cardsKept": packType.cards_kept if packType else len(revealed),
            "revealed": revealed,
        })
    finally:
        session.close()


class RevealPackRequest(BaseModel):
    packTypeId: int


@app.post("/api/packs/reveal")
def revealPack(req: RevealPackRequest, user: _User = Depends(_getCurrentUser)):
    """Step 1 of the user purchase flow: spend Floobits + reveal cards.

    Cards are NOT yet committed to the user's collection — they're held in
    a PendingPackOpening row until /api/packs/select confirms which to keep.
    """
    _requireShopOpen()
    from database.connection import get_session
    from managers.cardManager import CardManager

    from managers.cardManager import shopDayOfSeason
    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 1
    shopDay = shopDayOfSeason(currentWeek)
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        # Outside the regular season only the Legacy Pack sells — a fantasy pack
        # bought now would yield cards that can never be equipped.
        from database.models import PackType as _PTGate
        _requireCollectionOnly(session.get(_PTGate, req.packTypeId))
        result = cardManager.revealPack(session, user.id, req.packTypeId, currentSeason, shopDay=shopDay, currentWeek=currentWeek)
        # Secret — Lightning Strike: a Diamond pulled out of a Humble pack
        try:
            from database.models import PackType as _PT
            pt = session.get(_PT, req.packTypeId)
            if pt and pt.name == "humble" and any(
                (c.get("edition") == "diamond") for c in (result.get("revealed") or [])
            ):
                from managers import achievementManager as _am
                _am.unlockSecret(session, user.id, "lightning_strike")
        except Exception as _e:
            logger.warning(f"Lightning Strike hook failed: {_e}")
        session.commit()
        return build_success_response(result)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        session.rollback()
        logger.error(f"Pack reveal failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to reveal pack")
    finally:
        session.close()


class SelectPackRequest(BaseModel):
    pendingId: int
    keptIndices: List[int]


@app.post("/api/packs/select")
def selectPack(req: SelectPackRequest, user: _User = Depends(_getCurrentUser)):
    """Step 2 of the user purchase flow: commit which revealed cards to keep.

    Discarded cards are dropped (no refund). Daily limit was already debited
    on /reveal, so this endpoint is the side-effecting one that creates the
    UserCard rows + records the PackOpening + fires achievement hooks.
    """
    from database.connection import get_session
    from managers.cardManager import CardManager

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        # currentWeek decides vault routing on the kept cards (a card bought once
        # the regular season is over can never be fielded, so it vaults).
        result = cardManager.selectPackKeeps(
            session, user.id, req.pendingId, req.keptIndices, currentSeason,
            currentWeek=currentWeek,
        )
        # Achievement hooks fire on the kept cards (matches old single-step behavior)
        from managers import achievementManager as _am
        _am.onPackOpened(session, user.id)
        _am.syncCuratorProgress(session, user.id, currentSeason)
        if any(c.get("edition") == "diamond" for c in (result.get("kept") or [])):
            _am.onDiamondOpened(session, user.id, currentSeason)
        # Secret: Completist (base + holographic + prismatic + diamond of one player).
        # ⚠️ Filtered to COLLECTIBLE_EDITIONS rather than counting distinct editions
        # outright — `standard` is the free no-effect floor print, so a bare "4 distinct"
        # count completed on standard/base/holo/prismatic, with no diamond anywhere.
        try:
            from database.models import UserCard as _UC, CardTemplate as _CT
            from managers.achievementManager import COLLECTIBLE_EDITIONS
            from sqlalchemy import func
            editionRows = (
                session.query(_CT.player_id, func.count(func.distinct(_CT.edition)).label("editionCount"))
                .join(_UC, _UC.card_template_id == _CT.id)
                .filter(_UC.user_id == user.id, _CT.season_created == currentSeason,
                        _CT.edition.in_(list(COLLECTIBLE_EDITIONS)))
                .group_by(_CT.player_id)
                .having(func.count(func.distinct(_CT.edition)) >= len(COLLECTIBLE_EDITIONS))
                .first()
            )
            if editionRows:
                _am.unlockSecret(session, user.id, "completist")
        except Exception as _e:
            logger.warning(f"Completist hook failed: {_e}")
        # Secret: Anthology (one of every paid pack type in a single season)
        try:
            _am.checkAnthology(session, user.id, currentSeason)
        except Exception as _e:
            logger.warning(f"Anthology hook failed: {_e}")

        session.commit()
        return build_success_response(result)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        session.rollback()
        logger.error(f"Pack selection failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to commit pack selection")
    finally:
        session.close()


@app.post("/api/packs/starter")
def claimStarterPack(user: _User = Depends(_getCurrentUser)):
    """Claim the free once-per-season starter pack (5 base cards, no selection).

    Sets User.starter_pack_claimed_season so the offer disappears until
    the next season. Achievement hooks still fire.
    """
    from database.connection import get_session
    from managers.cardManager import CardManager

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        result = cardManager.claimStarterPack(session, user.id, currentSeason)
        from managers import achievementManager as _am
        _am.onPackOpened(session, user.id)
        _am.syncCuratorProgress(session, user.id, currentSeason)
        session.commit()
        return build_success_response(result)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        session.rollback()
        logger.error(f"Starter pack claim failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to claim starter pack")
    finally:
        session.close()


@app.get("/api/shop/featured")
def getShopFeatured(user: _User = Depends(_getCurrentUser)):
    """Get featured individual cards for sale (persisted per user per season)."""
    from database.connection import get_session
    from managers.cardManager import CardManager
    from managers.timingManager import TimingMode

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    isScheduledMode = sm.timingManager.mode in (TimingMode.SCHEDULED, TimingMode.TEST_SCHEDULED) if sm else False

    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        featured = cardManager.getFeaturedCards(
            session, user.id, currentSeason,
            currentWeek=currentWeek, isScheduledMode=isScheduledMode,
        )
        session.commit()
        # Collection singles — the Collection tab's daily shelf. Generated
        # separately from the fantasy selection (different pool, different rules)
        # but sold through the same buy endpoint.
        collectionCards = cardManager.getFeaturedCollectionCards(
            session, user.id, currentSeason, currentWeek=currentWeek,
        )
        session.commit()
        return build_success_response({"cards": featured,
                                      "collectionCards": collectionCards,
                                      "currentSeason": currentSeason,
                                      "shopOpen": _isShopOpen(), "collectionOnly": _showpieceOnly()})
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


class BuyCardRequest(BaseModel):
    templateId: int


@app.post("/api/shop/buy-card")
def buyFeaturedCard(req: BuyCardRequest, user: _User = Depends(_getCurrentUser)):
    """Buy a single featured card from the shop."""
    _requireShopOpen()
    from database.connection import get_session
    from managers.cardManager import CardManager

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0

    # ⚠️ Outside the regular season only the COLLECTION shelf is buyable. A fantasy
    # single bought after week 28 can never be equipped — fantasy is over and the card
    # is season-scoped — so selling one is selling a brick. Collection singles lose
    # nothing: they are never fielded anyway and keep earning through the Showcase.
    # `_requireCollectionOnly` guards the PACK path; singles need their own check
    # because the thing being bought is a card, not a pack type.
    if _showpieceOnly():
        _s = get_session()
        try:
            from database.models import FeaturedShopCard as _FSC
            _kind = _s.query(_FSC.kind).filter(
                _FSC.user_id == user.id, _FSC.season == currentSeason,
                _FSC.card_template_id == req.templateId).first()
            if not _kind or (_kind[0] or '') != 'collection':
                raise HTTPException(
                    status_code=403,
                    detail="Only collection cards are available outside the regular season")
        finally:
            _s.close()

    cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)

    session = get_session()
    try:
        card = cardManager.buyFeaturedCard(session, user.id, req.templateId, currentSeason,
                                           showpieceOnly=_showpieceOnly())

        # Keep Curator progress in sync — shop buys add to the collection but
        # weren't previously counted because the sync only ran on pack opens.
        from managers import achievementManager as _am
        _am.syncCuratorProgress(session, user.id, currentSeason)

        # Secret — Sweep (bought every card in the current day's featured shop).
        # Shop refreshes daily; the current batch shares the most recent generated_at.
        try:
            from database.models import FeaturedShopCard
            from sqlalchemy import func
            latestBatch = session.query(func.max(FeaturedShopCard.generated_at)).filter(
                FeaturedShopCard.user_id == user.id,
                FeaturedShopCard.season == currentSeason,
            ).scalar()
            if latestBatch:
                total = session.query(func.count(FeaturedShopCard.id)).filter(
                    FeaturedShopCard.user_id == user.id,
                    FeaturedShopCard.season == currentSeason,
                    FeaturedShopCard.generated_at == latestBatch,
                ).scalar() or 0
                purchased = session.query(func.count(FeaturedShopCard.id)).filter(
                    FeaturedShopCard.user_id == user.id,
                    FeaturedShopCard.season == currentSeason,
                    FeaturedShopCard.generated_at == latestBatch,
                    FeaturedShopCard.purchased == True,  # noqa: E712
                ).scalar() or 0
                if total >= 5 and purchased >= total:
                    from managers import achievementManager as _am
                    _am.unlockSecret(session, user.id, "sweep")
        except Exception as _e:
            logger.warning(f"Sweep hook failed: {_e}")

        session.commit()
        return build_success_response(card)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        session.rollback()
        logger.error(f"Card purchase failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to buy card")
    finally:
        session.close()


# ============================================================================
# SHOP REROLL
# ============================================================================


@app.get("/api/shop/reroll-cost")
def getRerollCost(user: _User = Depends(_getCurrentUser)):
    """Get the current reroll cost (escalates with each reroll today)."""
    from database.connection import get_session
    from database.repositories.shop_repository import ShopPurchaseRepository
    from constants import shopRerollCost, SHOP_REROLL_FREE_PER_DAY

    session = get_session()
    try:
        shopRepo = ShopPurchaseRepository(session)
        sm = floosball_app.seasonManager if floosball_app else None
        isScheduledMode = sm and sm.timingManager and sm.timingManager._isScheduledMode
        if isScheduledMode:
            # includeFree: the free first reroll IS the first use of the allowance,
            # so it must count or the ladder never leaves step one.
            rerollCount = shopRepo.getPurchasesToday(user.id, "shop_reroll",
                                                     includeFree=True)
        else:
            currentSeasonNum = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
            currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
            cycleLen = 7
            cycleStartWeek = max(1, ((currentWeek - 1) // cycleLen) * cycleLen + 1)
            cycleEndWeek = cycleStartWeek + cycleLen - 1
            rerollCount = shopRepo.getPurchasesForCycle(
                user.id, currentSeasonNum, "shop_reroll", cycleStartWeek, cycleEndWeek,
                includeFree=True,
            )
        cost = shopRerollCost(rerollCount)
        # `free` is surfaced so the button can say so rather than reading "0 Floobits",
        # and because a 0 cost is otherwise indistinguishable from a pricing bug.
        return build_success_response({
            "cost": cost,
            "rerollCount": rerollCount,
            "free": cost == 0,
            "freePerDay": SHOP_REROLL_FREE_PER_DAY,
        })
    finally:
        session.close()


@app.post("/api/shop/reroll")
def rerollFeaturedCards(user: _User = Depends(_getCurrentUser)):
    """Reroll the daily selection. Cost escalates with each reroll."""
    _requireShopOpen()
    from database.connection import get_session
    from database.repositories.card_repositories import CurrencyRepository
    from database.repositories.shop_repository import ShopPurchaseRepository
    from database.models import FeaturedShopCard
    from managers.cardManager import CardManager
    from constants import shopRerollCost

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeasonNum = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    isScheduledMode = sm and sm.timingManager and sm.timingManager._isScheduledMode

    if currentWeek < 1:
        raise HTTPException(status_code=400, detail="No active week")

    session = get_session()
    try:
        shopRepo = ShopPurchaseRepository(session)
        currencyRepo = CurrencyRepository(session)

        # Calculate escalating cost
        if isScheduledMode:
            # includeFree: the free first reroll IS the first use of the allowance,
            # so it must count or the ladder never leaves step one.
            rerollCount = shopRepo.getPurchasesToday(user.id, "shop_reroll",
                                                     includeFree=True)
        else:
            cycleLen = 7
            cycleStartWeek = max(1, ((currentWeek - 1) // cycleLen) * cycleLen + 1)
            cycleEndWeek = cycleStartWeek + cycleLen - 1
            rerollCount = shopRepo.getPurchasesForCycle(
                user.id, currentSeasonNum, "shop_reroll", cycleStartWeek, cycleEndWeek,
                includeFree=True,
            )
        cost = shopRerollCost(rerollCount)

        # Deduct — but a FREE reroll must not go through spendFunds at all. Spending 0
        # writes a 0-Floobit CurrencyTransaction into the ledger and fires the Magnate
        # (season floobits spent) achievement hook for a purchase that never happened.
        if cost > 0:
            result = currencyRepo.spendFunds(
                userId=user.id, amount=cost,
                transactionType="shop_reroll",
                description=f"Daily Selection reroll #{rerollCount + 1}",
                season=currentSeasonNum, week=currentWeek,
            )
            if result is None:
                raise HTTPException(status_code=402, detail=f"Insufficient Floobits (need {cost})")
        else:
            result = currencyRepo.getOrCreate(user.id)

        # Record purchase so next reroll costs more
        shopRepo.createPurchase(
            userId=user.id, itemSlug="shop_reroll", season=currentSeasonNum,
            week=currentWeek, pricePaid=cost,
        )

        # Secret — Finicky (5 consecutive rerolls with no featured-card buys in between).
        # We approximate "in a row" as 5 rerolls since the last card purchase.
        try:
            from database.models import ShopPurchase, CurrencyTransaction
            lastCardBuy = session.query(CurrencyTransaction.created_at).filter(
                CurrencyTransaction.user_id == user.id,
                CurrencyTransaction.transaction_type == "card_purchase",
            ).order_by(CurrencyTransaction.created_at.desc()).first()
            rerollsQuery = session.query(ShopPurchase).filter(
                ShopPurchase.user_id == user.id,
                ShopPurchase.item_slug == "shop_reroll",
            )
            if lastCardBuy:
                rerollsQuery = rerollsQuery.filter(ShopPurchase.created_at > lastCardBuy[0])
            consecutive = rerollsQuery.count()
            if consecutive >= 5:
                from managers import achievementManager as _am
                _am.unlockSecret(session, user.id, "finicky")
        except Exception as _e:
            logger.warning(f"Finicky hook failed: {_e}")

        # Regenerate featured cards
        cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)
        session.query(FeaturedShopCard).filter(
            FeaturedShopCard.user_id == user.id,
            FeaturedShopCard.season == currentSeasonNum,
            FeaturedShopCard.purchased == False,
        ).delete()
        session.flush()
        featured = cardManager.getFeaturedCards(
            session, user.id, currentSeasonNum,
            currentWeek=currentWeek, isScheduledMode=isScheduledMode,
            forceRegenerate=True,
        )

        # ⚠️ Not `cost + INCREMENT` — that was wrong the moment the first roll became
        # free, quoting 5 for a roll that costs 10. Ask the one cost function instead.
        nextCost = shopRerollCost(rerollCount + 1)
        session.commit()
        return build_success_response({
            "featuredCards": featured,
            "newBalance": result.balance,
            "nextRerollCost": nextCost,
        })
    except HTTPException:
        session.rollback()
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Shop reroll failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to reroll")
    finally:
        session.close()


# ============================================================================
# THEMED PACK REROLL
# ============================================================================


def _computeThemedPackRerollContext(session, userId: int):
    """Shared helper for cost endpoint + reroll endpoint. Returns
    (rerollCount, cost, currentSeasonNum, currentWeek, isScheduledMode)."""
    from database.repositories.shop_repository import ShopPurchaseRepository
    from constants import (
        THEMED_PACK_REROLL_BASE_COST, THEMED_PACK_REROLL_COST_INCREMENT,
    )

    shopRepo = ShopPurchaseRepository(session)
    sm = floosball_app.seasonManager if floosball_app else None
    currentSeasonNum = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    isScheduledMode = sm and sm.timingManager and sm.timingManager._isScheduledMode

    if isScheduledMode:
        rerollCount = shopRepo.getPurchasesToday(userId, "themed_pack_reroll")
    else:
        cycleLen = 7
        cycleStartWeek = max(1, ((currentWeek - 1) // cycleLen) * cycleLen + 1)
        cycleEndWeek = cycleStartWeek + cycleLen - 1
        rerollCount = shopRepo.getPurchasesForCycle(
            userId, currentSeasonNum, "themed_pack_reroll", cycleStartWeek, cycleEndWeek
        )
    cost = THEMED_PACK_REROLL_BASE_COST + (rerollCount * THEMED_PACK_REROLL_COST_INCREMENT)
    return rerollCount, cost, currentSeasonNum, currentWeek, isScheduledMode


@app.get("/api/shop/themed-pack-reroll-cost")
def getThemedPackRerollCost(user: _User = Depends(_getCurrentUser)):
    """Get the current themed pack reroll cost (escalates per cycle)."""
    from database.connection import get_session

    session = get_session()
    try:
        rerollCount, cost, *_ = _computeThemedPackRerollContext(session, user.id)
        return build_success_response({"cost": cost, "rerollCount": rerollCount})
    finally:
        session.close()


@app.post("/api/shop/reroll-themed-packs")
def rerollThemedPacks(user: _User = Depends(_getCurrentUser)):
    """Reroll the user's themed pack rotation. Cost escalates per cycle."""
    _requireShopOpen()
    from database.connection import get_session
    from database.repositories.card_repositories import CurrencyRepository
    from database.repositories.shop_repository import ShopPurchaseRepository
    from managers.cardManager import CardManager

    session = get_session()
    try:
        rerollCount, cost, currentSeasonNum, currentWeek, _ = _computeThemedPackRerollContext(session, user.id)

        if currentWeek < 1 or currentSeasonNum < 1:
            raise HTTPException(status_code=400, detail="No active week")

        currencyRepo = CurrencyRepository(session)
        result = currencyRepo.spendFunds(
            userId=user.id, amount=cost,
            transactionType="themed_pack_reroll",
            description=f"Themed pack reroll #{rerollCount + 1}",
            season=currentSeasonNum, week=currentWeek,
        )
        if result is None:
            raise HTTPException(status_code=402, detail=f"Insufficient Floobits (need {cost})")

        shopRepo = ShopPurchaseRepository(session)
        shopRepo.createPurchase(
            userId=user.id, itemSlug="themed_pack_reroll", season=currentSeasonNum,
            week=currentWeek, pricePaid=cost,
        )

        cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)
        newPacks = cardManager.rerollThemedPacks(session, user.id, currentSeasonNum, currentWeek)

        from constants import THEMED_PACK_REROLL_COST_INCREMENT
        nextCost = cost + THEMED_PACK_REROLL_COST_INCREMENT

        def _packDict(p):
            return {
                "id": p.id,
                "name": p.name,
                "displayName": p.display_name,
                "cost": p.cost,
                "cardsPerPack": p.cards_per_pack,
                "cardsKept": p.cards_kept,
                "description": p.description,
                "guaranteedRarity": p.guaranteed_rarity,
                "dailyLimit": None,
                "remainingToday": None,
                "themeType": p.theme_type,
                "themeValue": p.theme_value,
            }

        session.commit()
        return build_success_response({
            "themedPacks": [_packDict(p) for p in newPacks],
            "newBalance": result.balance,
            "nextRerollCost": nextCost,
        })
    except HTTPException:
        session.rollback()
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Themed pack reroll failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to reroll themed packs")
    finally:
        session.close()


# ============================================================================
# POWER-UPS
# ============================================================================


@app.get("/api/shop/synth-components")
def getSynthComponents(user: _User = Depends(_getCurrentUser)):
    """The Synth Component's shop slot: what the user holds, and what is left today.

    ⚠️ A FIXED SLOT IN THE DAILY SELECTION, not part of `ROTATION_CATEGORY_WEIGHTS` —
    that rotates PACK categories. A consumable that only appears on some days turns
    lineup planning into a lottery, which is the opposite of what this gates.
    """
    from database.connection import get_session
    from database.repositories.shop_repository import ShopPurchaseRepository
    from managers import componentManager as _components
    from managers.cardManager import regularSeasonOver
    from constants import (SYNTH_COMPONENT_SLUG, SYNTH_COMPONENT_NAME,
                           SYNTH_COMPONENT_PRICE, SYNTH_COMPONENT_DAILY_LIMIT,
                           SYNTH_COMPONENT_HOLD_CAP)

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0

    session = get_session()
    try:
        boughtToday = ShopPurchaseRepository(session).getPurchasesToday(
            user.id, SYNTH_COMPONENT_SLUG)
        held = _components.balance(session, user.id, currentSeason)
        offseason = regularSeasonOver(currentWeek)
        # Say WHICH limit is biting. "Sold out" reads as a bug when the real answer is
        # "spend the three you are holding" or "cards can't be fielded this week".
        reason = ('offseason' if offseason
                  else 'hold_cap' if held >= SYNTH_COMPONENT_HOLD_CAP
                  else 'daily' if boughtToday >= SYNTH_COMPONENT_DAILY_LIMIT
                  else None)
        return {
            "slug": SYNTH_COMPONENT_SLUG,
            "name": SYNTH_COMPONENT_NAME,
            "price": SYNTH_COMPONENT_PRICE,
            "held": held,
            "boughtToday": boughtToday,
            "dailyLimit": SYNTH_COMPONENT_DAILY_LIMIT,
            "holdCap": SYNTH_COMPONENT_HOLD_CAP,
            "remainingToday": max(0, SYNTH_COMPONENT_DAILY_LIMIT - boughtToday),
            "canBuy": reason is None,
            "blockedBy": reason,
        }
    finally:
        session.close()


@app.post("/api/shop/synth-components/buy")
def buySynthComponent(user: _User = Depends(_getCurrentUser)):
    """Buy one Synth Component, up to the daily allowance."""
    from database.connection import get_session
    from database.repositories.card_repositories import CurrencyRepository
    from database.repositories.shop_repository import ShopPurchaseRepository
    from database.models import ShopPurchase
    from managers import componentManager as _components
    from managers.cardManager import regularSeasonOver
    from constants import (SYNTH_COMPONENT_SLUG, SYNTH_COMPONENT_PRICE,
                           SYNTH_COMPONENT_DAILY_LIMIT, SYNTH_COMPONENT_HOLD_CAP)

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0

    session = get_session()
    try:
        # ⚠️ DO NOT SELL SOMETHING THAT CANNOT BE SPENT. Components are season-scoped, so
        # one bought during the playoffs or the draft days expires unused — cards can't be
        # equipped outside the regular season, so a synthetic built then never scores.
        # The shop was happy to take the Floobits for it.
        if regularSeasonOver(currentWeek):
            raise HTTPException(
                status_code=400,
                detail="Synthesis Components are only useful during the regular season")

        shopRepo = ShopPurchaseRepository(session)
        boughtToday = shopRepo.getPurchasesToday(user.id, SYNTH_COMPONENT_SLUG)
        if boughtToday >= SYNTH_COMPONENT_DAILY_LIMIT:
            raise HTTPException(
                status_code=400,
                detail=f"You've taken today's {SYNTH_COMPONENT_DAILY_LIMIT} Synthesis Components")

        # ⚠️ THE ANTI-HOARD, AND IT GATES BUYING RATHER THAN HOLDING. Refusing a grant
        # would let an achievement reward evaporate because the shop happened to be full,
        # which is a promise broken by an unrelated system. A user at the cap is told to
        # spend, never denied something they earned.
        held = _components.balance(session, user.id, currentSeason)
        if held >= SYNTH_COMPONENT_HOLD_CAP:
            raise HTTPException(
                status_code=400,
                detail=f"You're holding {held} Synthesis Components. Build with one first.")

        # ⚠️ SPEND FIRST, GRANT SECOND. The reverse order hands out the component and then
        # discovers the user cannot pay for it.
        spent = CurrencyRepository(session).spendFunds(
            user.id, SYNTH_COMPONENT_PRICE,
            transactionType="synth_component",
            description="Synthesis Component",
            season=currentSeason,
        )
        if spent is None:
            raise HTTPException(status_code=400, detail="Insufficient Floobits")

        # ⚠️ The `ShopPurchase` row is the DAILY-LIMIT record, not the component itself.
        # The component lives in its own ledger because it is a CHARGE rather than a
        # timed effect — see `UserComponent`. Both rows are needed and they say different
        # things: this one is "you bought one today", that one is "you hold one".
        session.add(ShopPurchase(
            user_id=user.id, item_slug=SYNTH_COMPONENT_SLUG,
            season=currentSeason, week=currentWeek,
            price_paid=SYNTH_COMPONENT_PRICE,
        ))
        _components.grant(session, user.id, currentSeason, 1, source='shop')
        session.commit()
        return {
            "success": True,
            "held": _components.balance(session, user.id, currentSeason),
            "remainingToday": max(0, SYNTH_COMPONENT_DAILY_LIMIT - (boughtToday + 1)),
        }
    except HTTPException:
        session.rollback()
        raise
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        session.close()


@app.get("/api/shop/powerups")
def getShopPowerups(user: _User = Depends(_getCurrentUser)):
    """Get power-up catalog with prices, limits, and user's current purchase state."""
    from database.connection import get_session
    from database.models import FantasyRoster
    from database.repositories.shop_repository import ShopPurchaseRepository, ModifierOverrideRepository
    from constants import POWERUP_CATALOG, SWAP_CYCLE_WEEKS
    from managers.timingManager import TimingMode
    from datetime import date

    currentSeasonNum = _getCurrentSeasonNumber()
    if currentSeasonNum is None:
        raise HTTPException(status_code=400, detail="No active season")
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    sm = floosball_app.seasonManager
    currentWeek = sm.currentSeason.currentWeek if sm.currentSeason else 0
    timingMode = sm.timingManager.mode
    isScheduledMode = timingMode in (TimingMode.SCHEDULED, TimingMode.TEST_SCHEDULED)

    session = get_session()
    try:
        shopRepo = ShopPurchaseRepository(session)
        modRepo = ModifierOverrideRepository(session)

        # Current swap cycle for testing modes
        swapCycle = ((currentWeek - 1) // SWAP_CYCLE_WEEKS + 1) if currentWeek > 0 else 1
        cycleStartWeek = (swapCycle - 1) * SWAP_CYCLE_WEEKS + 1
        cycleEndWeek = swapCycle * SWAP_CYCLE_WEEKS

        # Get roster for swap info
        roster = session.query(FantasyRoster).filter_by(
            user_id=user.id, season=currentSeasonNum
        ).first()
        isLocked = roster.is_locked if roster else False

        items = []
        for slug, info in POWERUP_CATALOG.items():
            item = {
                "slug": slug,
                "displayName": info["displayName"],
                "description": info["description"],
                "price": info["price"],
            }

            if slug == "extra_swap":
                # Daily limit: 1 per day (production) or 1 per cycle (testing)
                if isScheduledMode:
                    purchasedCount = shopRepo.getPurchasesToday(user.id, slug)
                else:
                    purchasedCount = shopRepo.getPurchasesForCycle(
                        user.id, currentSeasonNum, slug, cycleStartWeek, cycleEndWeek
                    )
                item["purchased"] = purchasedCount
                item["limit"] = 1
                item["limitLabel"] = "per day" if isScheduledMode else "per cycle"
                item["available"] = purchasedCount < 1 and currentWeek > 0

            elif slug == "modifier_nullifier":
                # 1 per user per week
                existingOverride = modRepo.getOverride(user.id, currentSeasonNum, currentWeek)
                item["purchased"] = 1 if existingOverride else 0
                item["limit"] = 1
                item["limitLabel"] = "per week"
                item["available"] = not existingOverride and currentWeek > 0

            elif slug == "temp_flex":
                # 1 active at a time, 2 per season
                activeFlex = shopRepo.getActiveTempFlex(user.id, currentSeasonNum, currentWeek)
                seasonCount = shopRepo.getSeasonPurchaseCount(user.id, currentSeasonNum, slug)
                item["purchased"] = seasonCount
                item["limit"] = info.get("seasonLimit", 2)
                item["limitLabel"] = "per season"
                item["durationWeeks"] = info.get("durationWeeks", 4)
                item["activeUntilWeek"] = activeFlex.expires_at_week if activeFlex else None
                item["available"] = (
                    activeFlex is None
                    and seasonCount < info.get("seasonLimit", 2) and currentWeek > 0
                )

            elif slug == "temp_card_slot":
                # 1 active at a time, 2 per season (mirrors temp_flex)
                activeSlot = shopRepo.getActiveTempCardSlot(user.id, currentSeasonNum, currentWeek)
                seasonCount = shopRepo.getSeasonPurchaseCount(user.id, currentSeasonNum, slug)
                item["purchased"] = seasonCount
                item["limit"] = info.get("seasonLimit", 2)
                item["limitLabel"] = "per season"
                item["durationWeeks"] = info.get("durationWeeks", 4)
                item["activeUntilWeek"] = activeSlot.expires_at_week if activeSlot else None
                item["available"] = (
                    activeSlot is None
                    and seasonCount < info.get("seasonLimit", 2) and currentWeek > 0
                )
                # ⚠️ ACCESSION AND AN MVP CARD UNLOCK THE **SAME SINGLE SLOT**, so buying this
                # while fielding an MVP card buys nothing -- 200 Floobits and one of only two
                # season purchases, for a slot already held. `getEquippedCards` resolves the
                # source with an if/else in which MVP wins, so the powerup is not merely
                # redundant, it is inert. WARN, DO NOT BLOCK (owner, 2026-09-09): an MVP card
                # can be unequipped at any time, so a user stocking up before a lineup change
                # is making a real choice and the shop has no business refusing it.
                if item["available"] and _mvpCardEquipped(session, user.id, currentSeasonNum, currentWeek):
                    item["warning"] = ("You already have the FLEX slot from an equipped MVP card. "
                                       "Accession unlocks the same slot, so it adds nothing until "
                                       "that card comes out of your lineup.")

            elif slug == "fortunes_favor":
                # 1 active at a time, 2 per season (mirrors temp_flex)
                activeFavor = shopRepo.getActiveFortunesFavor(user.id, currentSeasonNum, currentWeek)
                seasonCount = shopRepo.getSeasonPurchaseCount(user.id, currentSeasonNum, slug)
                item["purchased"] = seasonCount
                item["limit"] = info.get("seasonLimit", 2)
                item["limitLabel"] = "per season"
                item["durationWeeks"] = info.get("durationWeeks", 3)
                item["activeUntilWeek"] = activeFavor.expires_at_week if activeFavor else None
                item["available"] = (
                    activeFavor is None
                    and seasonCount < info.get("seasonLimit", 2) and currentWeek > 0
                )

            elif slug == "income_boost":
                activeBoost = shopRepo.getActiveIncomeBoost(user.id, currentSeasonNum, currentWeek)
                seasonCount = shopRepo.getSeasonPurchaseCount(user.id, currentSeasonNum, slug)
                item["purchased"] = seasonCount
                item["limit"] = info.get("seasonLimit", 2)
                item["limitLabel"] = "per season"
                item["durationWeeks"] = info.get("durationWeeks", 4)
                item["activeUntilWeek"] = activeBoost.expires_at_week if activeBoost else None
                item["available"] = (
                    activeBoost is None
                    and seasonCount < info.get("seasonLimit", 2) and currentWeek > 0
                )

            items.append(item)

        return build_success_response({
            "items": items,
            "currentWeek": currentWeek,
            "currentSeason": currentSeasonNum,
        })
    finally:
        session.close()


class BuyPowerupRequest(BaseModel):
    itemSlug: str


@app.post("/api/shop/powerups/buy")
def buyPowerup(req: BuyPowerupRequest, user: _User = Depends(_getCurrentUser)):
    """Purchase a power-up. Validates eligibility, deducts Floobits, executes effect."""
    _requireShopOpen()
    # ⚠️ Every powerup acts on a fantasy week — the modifier override, the extra slot,
    # the trigger boost. Outside the regular season there is no week for them to act on,
    # so buying one spends Floobits on nothing.
    if _showpieceOnly():
        raise HTTPException(
            status_code=403,
            detail="Powerups are only available during the regular season")
    from database.connection import get_session
    from database.models import FantasyRoster, FeaturedShopCard
    from database.repositories.shop_repository import ShopPurchaseRepository, ModifierOverrideRepository
    from database.repositories.card_repositories import CurrencyRepository
    from constants import POWERUP_CATALOG, SWAP_CYCLE_WEEKS
    from managers.timingManager import TimingMode
    from managers.cardManager import CardManager
    from datetime import date

    currentSeasonNum = _getCurrentSeasonNumber()
    if currentSeasonNum is None:
        raise HTTPException(status_code=400, detail="No active season")
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    itemInfo = POWERUP_CATALOG.get(req.itemSlug)
    if not itemInfo:
        raise HTTPException(status_code=400, detail=f"Unknown power-up: {req.itemSlug}")

    sm = floosball_app.seasonManager
    currentWeek = sm.currentSeason.currentWeek if sm.currentSeason else 0
    timingMode = sm.timingManager.mode
    isScheduledMode = timingMode in (TimingMode.SCHEDULED, TimingMode.TEST_SCHEDULED)

    session = get_session()
    try:
        shopRepo = ShopPurchaseRepository(session)
        modRepo = ModifierOverrideRepository(session)
        currencyRepo = CurrencyRepository(session)

        swapCycle = ((currentWeek - 1) // SWAP_CYCLE_WEEKS + 1) if currentWeek > 0 else 1
        cycleStartWeek = (swapCycle - 1) * SWAP_CYCLE_WEEKS + 1
        cycleEndWeek = swapCycle * SWAP_CYCLE_WEEKS

        price = itemInfo["price"]
        expiresAtWeek = None
        slug = req.itemSlug

        # ── Item-specific validation ──

        if slug == "extra_swap":
            if currentWeek < 1:
                raise HTTPException(status_code=400, detail="No active week")
            # Daily/cycle limit
            if isScheduledMode:
                count = shopRepo.getPurchasesToday(user.id, slug)
            else:
                count = shopRepo.getPurchasesForCycle(user.id, currentSeasonNum, slug, cycleStartWeek, cycleEndWeek)
            if count >= 1:
                raise HTTPException(status_code=409, detail="Extra swap already purchased this period")

        elif slug == "modifier_nullifier":
            if currentWeek < 1:
                raise HTTPException(status_code=400, detail="No active week")
            existing = modRepo.getOverride(user.id, currentSeasonNum, currentWeek)
            if existing:
                raise HTTPException(status_code=409, detail="Nullifier already active this week")

        elif slug == "temp_flex":
            if currentWeek < 1:
                raise HTTPException(status_code=400, detail="No active week")
            activeFlex = shopRepo.getActiveTempFlex(user.id, currentSeasonNum, currentWeek)
            if activeFlex:
                if activeFlex.week > currentWeek:
                    raise HTTPException(status_code=409, detail="You already have Conscription starting next week")
                raise HTTPException(status_code=409, detail="You already have an active flex slot")
            seasonCount = shopRepo.getSeasonPurchaseCount(user.id, currentSeasonNum, slug)
            seasonLimit = itemInfo.get("seasonLimit", 2)
            if seasonCount >= seasonLimit:
                raise HTTPException(status_code=409, detail=f"Season limit reached ({seasonLimit})")
            durationWeeks = itemInfo.get("durationWeeks", 4)
            # Defer effective start to next week if the current week's games
            # are in progress OR already complete (week hasn't rolled). In
            # both states the user can't actually benefit from the powerup
            # this week — rosters/cards are locked during play, and after
            # games end the week-end card calc has already run. Charging
            # the user a week of duration they can't use is the bug.
            deferStart = _areGamesStarted() or _areGamesCompleted()
            effectiveStartWeek = currentWeek + 1 if deferStart else currentWeek
            expiresAtWeek = effectiveStartWeek + durationWeeks - 1

        elif slug == "temp_card_slot":
            if currentWeek < 1:
                raise HTTPException(status_code=400, detail="No active week")
            activeSlot = shopRepo.getActiveTempCardSlot(user.id, currentSeasonNum, currentWeek)
            if activeSlot:
                if activeSlot.week > currentWeek:
                    raise HTTPException(status_code=409, detail="You already have Accession starting next week")
                raise HTTPException(status_code=409, detail="You already have an active FLEX slot")
            seasonCount = shopRepo.getSeasonPurchaseCount(user.id, currentSeasonNum, slug)
            seasonLimit = itemInfo.get("seasonLimit", 2)
            if seasonCount >= seasonLimit:
                raise HTTPException(status_code=409, detail=f"Season limit reached ({seasonLimit})")
            durationWeeks = itemInfo.get("durationWeeks", 4)
            # See temp_flex branch for the deferral rationale — the same
            # in-progress-or-completed-this-week guard applies here.
            deferStart = _areGamesStarted() or _areGamesCompleted()
            effectiveStartWeek = currentWeek + 1 if deferStart else currentWeek
            expiresAtWeek = effectiveStartWeek + durationWeeks - 1

        elif slug == "fortunes_favor":
            if currentWeek < 1:
                raise HTTPException(status_code=400, detail="No active week")
            activeFavor = shopRepo.getActiveFortunesFavor(user.id, currentSeasonNum, currentWeek)
            if activeFavor:
                if activeFavor.week > currentWeek:
                    raise HTTPException(status_code=409, detail="You already have Patronage starting next week")
                raise HTTPException(status_code=409, detail="You already have Patronage active")
            seasonCount = shopRepo.getSeasonPurchaseCount(user.id, currentSeasonNum, slug)
            seasonLimit = itemInfo.get("seasonLimit", 2)
            if seasonCount >= seasonLimit:
                raise HTTPException(status_code=409, detail=f"Season limit reached ({seasonLimit})")
            durationWeeks = itemInfo.get("durationWeeks", 3)
            # See temp_flex branch for the deferral rationale — the same
            # in-progress-or-completed-this-week guard applies here.
            deferStart = _areGamesStarted() or _areGamesCompleted()
            effectiveStartWeek = currentWeek + 1 if deferStart else currentWeek
            expiresAtWeek = effectiveStartWeek + durationWeeks - 1

        elif slug == "income_boost":
            if currentWeek < 1:
                raise HTTPException(status_code=400, detail="No active week")
            activeBoost = shopRepo.getActiveIncomeBoost(user.id, currentSeasonNum, currentWeek)
            if activeBoost:
                if activeBoost.week > currentWeek:
                    raise HTTPException(status_code=409, detail="You already have Endowment starting next week")
                raise HTTPException(status_code=409, detail="You already have Endowment active")
            seasonCount = shopRepo.getSeasonPurchaseCount(user.id, currentSeasonNum, slug)
            seasonLimit = itemInfo.get("seasonLimit", 2)
            if seasonCount >= seasonLimit:
                raise HTTPException(status_code=409, detail=f"Season limit reached ({seasonLimit})")
            durationWeeks = itemInfo.get("durationWeeks", 4)
            # See temp_flex branch for the deferral rationale — the same
            # in-progress-or-completed-this-week guard applies here.
            deferStart = _areGamesStarted() or _areGamesCompleted()
            effectiveStartWeek = currentWeek + 1 if deferStart else currentWeek
            expiresAtWeek = effectiveStartWeek + durationWeeks - 1

        # ── Deduct Floobits ──

        result = currencyRepo.spendFunds(
            userId=user.id, amount=price,
            transactionType=f"powerup_{slug}",
            description=f"Power-up: {itemInfo['displayName']}",
            season=currentSeasonNum, week=currentWeek,
        )
        if result is None:
            raise HTTPException(status_code=402, detail=f"Insufficient Floobits (need {price})")

        # ── Record purchase ──
        # For duration-based powerups, `week` represents the EFFECTIVE start
        # week (deferred one week when bought mid-games). For one-shot
        # powerups (no expiresAtWeek), it's still the purchase week.
        try:
            purchaseWeek = effectiveStartWeek  # set by duration-based branches above
        except NameError:
            purchaseWeek = currentWeek
        shopRepo.createPurchase(
            userId=user.id, itemSlug=slug, season=currentSeasonNum,
            week=purchaseWeek, pricePaid=price, expiresAtWeek=expiresAtWeek,
        )

        # ── Execute item effect ──

        responseData = {"message": f"Purchased {itemInfo['displayName']}", "newBalance": result.balance}

        if slug == "extra_swap":
            roster = session.query(FantasyRoster).filter_by(
                user_id=user.id, season=currentSeasonNum
            ).first()
            if not roster:
                raise HTTPException(status_code=400, detail="No roster found for this season")
            roster.purchased_swaps += 1
            responseData["purchasedSwaps"] = roster.purchased_swaps
            responseData["totalSwapsAvailable"] = roster.swaps_available + roster.purchased_swaps
            # Secret — Arsenal (3+ swaps available at once)
            if (roster.swaps_available or 0) + (roster.purchased_swaps or 0) >= 3:
                try:
                    from managers import achievementManager as _amArs
                    _amArs.unlockSecret(session, user.id, "arsenal")
                except Exception:
                    pass

        elif slug == "modifier_nullifier":
            modRepo.createOverride(
                userId=user.id, season=currentSeasonNum,
                week=currentWeek, modifier="steady",
            )
            responseData["overrideModifier"] = "steady"

        elif slug == "temp_flex":
            responseData["expiresAtWeek"] = expiresAtWeek
            responseData["durationWeeks"] = itemInfo.get("durationWeeks", 4)

        elif slug == "temp_card_slot":
            responseData["expiresAtWeek"] = expiresAtWeek
            responseData["durationWeeks"] = itemInfo.get("durationWeeks", 4)

        elif slug == "fortunes_favor":
            responseData["expiresAtWeek"] = expiresAtWeek
            responseData["durationWeeks"] = itemInfo.get("durationWeeks", 3)

        elif slug == "income_boost":
            responseData["expiresAtWeek"] = expiresAtWeek
            responseData["durationWeeks"] = itemInfo.get("durationWeeks", 4)

        # Secret — Dabbler (purchased every type of power-up at least once, lifetime)
        try:
            from database.models import ShopPurchase
            from sqlalchemy import func, distinct
            powerupSlugs = set(POWERUP_CATALOG.keys())
            distinctBought = session.query(func.count(distinct(ShopPurchase.item_slug))).filter(
                ShopPurchase.user_id == user.id,
                ShopPurchase.item_slug.in_(list(powerupSlugs)),
            ).scalar() or 0
            if distinctBought >= len(powerupSlugs):
                from managers import achievementManager as _am
                _am.unlockSecret(session, user.id, "dabbler")
        except Exception as _e:
            logger.warning(f"Dabbler hook failed: {_e}")

        session.commit()
        return build_success_response(responseData)
    except HTTPException:
        session.rollback()
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Power-up purchase failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to purchase power-up")
    finally:
        session.close()


@app.get("/api/shop/powerups/active")
def getActivePowerups(user: _User = Depends(_getCurrentUser)):
    """Get user's currently active power-ups."""
    from database.connection import get_session
    from database.models import FantasyRoster
    from database.repositories.shop_repository import ShopPurchaseRepository, ModifierOverrideRepository

    currentSeasonNum = _getCurrentSeasonNumber()
    if currentSeasonNum is None:
        raise HTTPException(status_code=400, detail="No active season")
    if floosball_app is None:
        raise HTTPException(status_code=503, detail="Application not initialized")

    sm = floosball_app.seasonManager
    currentWeek = sm.currentSeason.currentWeek if sm.currentSeason else 0

    session = get_session()
    try:
        shopRepo = ShopPurchaseRepository(session)
        modRepo = ModifierOverrideRepository(session)

        active = []

        # Temp flex
        activeFlex = shopRepo.getActiveTempFlex(user.id, currentSeasonNum, currentWeek)
        if activeFlex:
            # ShopPurchase.week is the EFFECTIVE start week. A purchase made
            # mid-games has week = currentWeek + 1, so during the purchase
            # week we shouldn't count the partial week against the duration.
            deferred = activeFlex.week > currentWeek
            weeksRemaining = activeFlex.expires_at_week - currentWeek + (0 if deferred else 1)
            active.append({
                "slug": "temp_flex",
                "displayName": "Conscription",
                "expiresAtWeek": activeFlex.expires_at_week,
                "weeksRemaining": max(0, weeksRemaining),
                "expiring": weeksRemaining == 1,
                "pending": deferred,
            })

        # Temp card slot
        activeCardSlot = shopRepo.getActiveTempCardSlot(user.id, currentSeasonNum, currentWeek)
        if activeCardSlot:
            deferred = activeCardSlot.week > currentWeek
            weeksRemaining = activeCardSlot.expires_at_week - currentWeek + (0 if deferred else 1)
            active.append({
                "slug": "temp_card_slot",
                "displayName": "Accession",
                "expiresAtWeek": activeCardSlot.expires_at_week,
                "weeksRemaining": max(0, weeksRemaining),
                "expiring": weeksRemaining == 1,
                "pending": deferred,
            })

        # Income boost (Endowment) — flat +25% on all Floobit income while active
        activeBoost = shopRepo.getActiveIncomeBoost(user.id, currentSeasonNum, currentWeek)
        if activeBoost:
            # If games are in progress OR done-but-week-hasn't-rolled, the
            # current week is already "spent" — don't count it as remaining.
            weekConsumed = _areGamesStarted() or _areGamesCompleted()
            weeksRemaining = activeBoost.expires_at_week - currentWeek + (0 if weekConsumed else 1)
            from constants import INCOME_BOOST_MULTIPLIER
            active.append({
                "slug": "income_boost",
                "displayName": "Endowment",
                "expiresAtWeek": activeBoost.expires_at_week,
                "weeksRemaining": max(0, weeksRemaining),
                "expiring": weeksRemaining <= 1,
                "boostMultiplier": INCOME_BOOST_MULTIPLIER,
                "boostPercent": round((INCOME_BOOST_MULTIPLIER - 1) * 100),
            })

        # Fortune's Favor (Patronage) — boosts chance card trigger rates
        activeFavor = shopRepo.getActiveFortunesFavor(user.id, currentSeasonNum, currentWeek)
        if activeFavor:
            # If games are in progress OR done-but-week-hasn't-rolled, the
            # current week is already "spent" — don't count it as remaining.
            weekConsumed = _areGamesStarted() or _areGamesCompleted()
            weeksRemaining = activeFavor.expires_at_week - currentWeek + (0 if weekConsumed else 1)
            active.append({
                "slug": "fortunes_favor",
                "displayName": "Patronage",
                "expiresAtWeek": activeFavor.expires_at_week,
                "weeksRemaining": max(0, weeksRemaining),
                "expiring": weeksRemaining <= 1,
            })

        # Modifier nullifier (current week)
        override = modRepo.getOverride(user.id, currentSeasonNum, currentWeek)
        if override:
            active.append({
                "slug": "modifier_nullifier",
                "displayName": "Annulment",
                "overrideModifier": override.override_modifier,
                "week": currentWeek,
            })

        # Extra swaps (show if user has any banked)
        roster = session.query(FantasyRoster).filter_by(
            user_id=user.id, season=currentSeasonNum
        ).first()
        if roster and roster.purchased_swaps > 0:
            active.append({
                "slug": "extra_swap",
                "displayName": "Dispensation",
                "count": roster.purchased_swaps,
            })

        return build_success_response({
            "active": active,
            "currentWeek": currentWeek,
        })
    finally:
        session.close()


# ============================================================================
# GM MODE
# ============================================================================


class GmVoteRequest(BaseModel):
    voteType: str
    targetPlayerId: Optional[int] = None
    direction: str = "yea"  # 'yea' (support) or 'nay' (oppose)


class GmVoteUndoRequest(BaseModel):
    voteType: str
    targetPlayerId: Optional[int] = None


class GmFaBallotRequest(BaseModel):
    rankings: List[int]
    # Optional fan fill-order for open slots once voted players run out: a list of
    # position values (1=QB,2=RB,3=WR,4=TE,5=K). Omit to leave unchanged; [] clears.
    positionPriority: Optional[List[int]] = None




# ============================================================================
# FAN-VOTED AWARDS (MVP & HALL OF FAME)
# ============================================================================
# See docs/AWARDS_VOTING_PLAN.md. Voting is free. Windows are DERIVED from the
# season position (no persisted flag): MVP opens at regular-season end (wk 28)
# through the season-end announcement; HoF opens at wk 22 and stays open through
# the playoffs/drafts until the offseason induction step.

REGULAR_SEASON_END_WEEK = 28  # 28-week regular season; playoffs are weeks 29-32


class _MvpVoteRequest(BaseModel):
    playerId: int


class _HofVoteRequest(BaseModel):
    playerId: int


def _awardWindows():
    """(season, mvpOpen, hofOpen) derived from the current season position."""
    from constants import GM_ACTIVE_WEEK
    sm = floosball_app.seasonManager if floosball_app else None
    if not sm or not sm.currentSeason:
        return 0, False, False
    season = sm.currentSeason.seasonNumber
    cw = sm.currentSeason.currentWeek
    phase = getattr(sm, '_offseasonFlowPhase', None)
    # isComplete flips the instant the Floos Bowl ends and is the reliable
    # offseason signal — currentWeek is an unreliable leftover (32, 0, or the
    # 'Offseason' text depending on the path), so don't key the offseason off
    # its type.
    if not bool(getattr(sm.currentSeason, 'isComplete', False)):
        # In-season: MVP votable from regular-season end through playoffs;
        # HoF votable from week 22 onward.
        mvpOpen = isinstance(cw, int) and cw >= REGULAR_SEASON_END_WEEK
        hofOpen = isinstance(cw, int) and cw >= GM_ACTIVE_WEEK
    else:
        # Offseason: MVP is announced at season end (closed); HoF stays open
        # until induction (the 'training' phase, last step) runs. post_bowl is
        # set even in the no-wait fast modes so a bare None never reads here as
        # "already past training" / closed.
        mvpOpen = False
        hofOpen = phase not in ('training', None)
    return season, mvpOpen, hofOpen


def _mvpStatLine(player, position):
    """A compact, position-specific season stat line for the MVP ballot, so
    voters can compare candidates. Returns a list of {label, value} dicts."""
    if player is None:
        return []
    s = getattr(player, 'seasonStatsDict', {}) or {}
    p = s.get('passing', {}) or {}
    r = s.get('rushing', {}) or {}
    rc = s.get('receiving', {}) or {}
    k = s.get('kicking', {}) or {}
    if position == 'QB':
        return [{"label": "Yds", "value": p.get('yards', 0)},
                {"label": "TD", "value": p.get('tds', 0)},
                {"label": "INT", "value": p.get('ints', 0)}]
    if position == 'RB':
        carries = r.get('carries', 0) or 0
        ypc = round(r.get('yards', 0) / carries, 1) if carries else 0
        return [{"label": "Yds", "value": r.get('yards', 0)},
                {"label": "TD", "value": r.get('tds', 0)},
                {"label": "YPC", "value": ypc}]
    if position in ('WR', 'TE'):
        return [{"label": "Rec", "value": rc.get('receptions', 0)},
                {"label": "Yds", "value": rc.get('yards', 0)},
                {"label": "TD", "value": rc.get('tds', 0)}]
    if position == 'K':
        return [{"label": "FG", "value": f"{k.get('fgs', 0)}/{k.get('fgAtt', 0)}"},
                {"label": "Long", "value": k.get('longest', 0)}]
    return []


def _awardsManager(session):
    from managers.awardsManager import AwardsManager
    pm = floosball_app.playerManager if floosball_app else None
    lowQuorum = bool(getattr(floosball_app.seasonManager, '_isTestMode', False)) if floosball_app and floosball_app.seasonManager else False
    return AwardsManager(session, pm, lowQuorum=lowQuorum)


@app.get("/api/awards/status")
def get_awards_status():
    """Lightweight window state for the nav — is MVP or HoF voting open? Lets the
    frontend surface the Awards entry only when a window is live."""
    season, mvpOpen, hofOpen = _awardWindows()
    return build_success_response({
        "season": season,
        "mvpOpen": mvpOpen,
        "hofOpen": hofOpen,
        "anyOpen": bool(mvpOpen or hofOpen),
    })


@app.get("/api/awards/mvp/ballot")
def get_mvp_ballot(user: Optional[_User] = Depends(_getOptionalUser)):
    """MVP ballot: top-N-per-position candidates, the user's current vote, and
    the live tally. Number-free gating handled client-side; tally is included so
    the UI can show standings once voting is live."""
    from database.connection import get_session
    season, mvpOpen, _ = _awardWindows()
    session = get_session()
    try:
        am = _awardsManager(session)
        # Once voting closes, return the FROZEN ballot persisted at season end so
        # the results show exactly the candidates fans voted on — the live recompute
        # would drift after the offseason resets season stats.
        cleaned = None
        if not mvpOpen:
            from database.models import Season as _DBSeason
            _row = session.get(_DBSeason, season)
            if _row and getattr(_row, 'mvp_ballot', None):
                try:
                    import json as _json
                    cleaned = _json.loads(_row.mvp_ballot)
                except Exception:
                    cleaned = None
        if cleaned is None:
            ballot = am.getMvpBallot()
            # Strip the non-serializable Player object, attaching a position-specific
            # season stat line so voters can compare candidates directly.
            cleaned = []
            for c in ballot:
                entry = {k: v for k, v in c.items() if k != 'player'}
                entry['stats'] = _mvpStatLine(c.get('player'), c.get('position'))
                cleaned.append(entry)
        myVote = am.voteRepo.getMvpVote(user.id, season) if user else None
        # Hide the tally WHILE voting is open (no bandwagoning); reveal only once
        # the window has closed and the result is final.
        tally = None if mvpOpen else am.voteRepo.getTally(season, 'mvp')
        # The resolved winner (set by _selectSeasonMVP after the Floos Bowl) — lets
        # the UI flip from the voting view to a results view once voting concludes.
        _sm = floosball_app.seasonManager if floosball_app else None
        winner = getattr(_sm.currentSeason, 'mvp', None) if _sm and _sm.currentSeason else None
        return build_success_response({
            "season": season,
            "windowOpen": mvpOpen,
            "candidates": cleaned,
            "tally": tally,
            "myVote": myVote,
            "voterCount": am.voteRepo.getVoterCount(season, 'mvp'),
            "winner": winner,
        })
    finally:
        session.close()


@app.post("/api/awards/mvp/vote")
def cast_mvp_vote(req: _MvpVoteRequest, user: _User = Depends(_getCurrentUser)):
    """Cast (or change) the user's single MVP pick. Must be a ballot-eligible
    candidate, and the MVP window must be open."""
    from database.connection import get_session
    season, mvpOpen, _ = _awardWindows()
    if not mvpOpen:
        raise HTTPException(400, "MVP voting is not open right now")
    session = get_session()
    try:
        am = _awardsManager(session)
        eligible = {c['id'] for c in am.getMvpBallot()}
        if req.playerId not in eligible:
            raise HTTPException(400, "That player is not on the MVP ballot")
        am.voteRepo.setMvpVote(user.id, season, req.playerId)
        session.commit()
        return build_success_response({
            "season": season,
            "myVote": req.playerId,
            "tally": am.voteRepo.getTally(season, 'mvp'),
        })
    finally:
        session.close()


# ── Fan sentiment (AFO plan Part D) ───────────────────────────────────────────
# Fans rate players 1-5. This binds NOTHING — it expresses how a fan feels, and
# the sim's GM weighs it in proportion to their own fanTrust. Free to cast.


class _SentimentRatingRequest(BaseModel):
    rating: int   # 1..5


def _sentimentRepo(session):
    from database.repositories.sentiment_repository import SentimentRepository
    return SentimentRepository(session)


@app.post("/api/players/{playerId}/rating")
def set_player_sentiment(playerId: int, req: _SentimentRatingRequest,
                         user: _User = Depends(_getCurrentUser)):
    """Cast or change this fan's standing 1-5 rating of a player.

    Net one per fan per player — re-rating replaces, it does not stack.
    """
    from constants import SENTIMENT_ENABLED
    if not SENTIMENT_ENABLED:
        raise HTTPException(400, "Player ratings are not enabled")
    from database.connection import get_session
    session = get_session()
    try:
        _requireOwnClub(user, _playerTeamId(playerId))
        repo = _sentimentRepo(session)
        try:
            repo.setRating(user.id, playerId, req.rating)
        except ValueError as e:
            raise HTTPException(400, str(e))

        # Your rating shows up in the feed in your own voice. Display only —
        # the rating already counts as sentiment, so the post never feeds the
        # model again. Re-rating replaces the previous post.
        try:
            from constants import FEED_ENABLED
            if FEED_ENABLED:
                teamId = _playerTeamId(playerId)
                if teamId:
                    from database.repositories.feed_repository import FeedRepository
                    FeedRepository(session).autoPostForRating(
                        user.id, teamId, playerId, req.rating)
        except Exception:
            pass   # the feed echo must never fail the rating itself
        session.commit()
        average, raters = repo.getAggregate(playerId)
        # The quorum scales with THIS CLUB's fanbase, so a bigger following needs
        # more turnout before a number is trustworthy while a small one can still
        # be heard. Below it the aggregate is withheld — showing it invites
        # brigading a figure one or two people set.
        need = repo.requiredRatersFor(playerId)
        return build_success_response({
            "playerId": playerId,
            "myRating": req.rating,
            "average": round(average, 2) if raters >= need else None,
            "raters": raters,
            "ratersNeeded": max(0, need - raters),
            "ratersRequired": need,
        })
    finally:
        session.close()


@app.delete("/api/players/{playerId}/rating")
def clear_player_sentiment(playerId: int, user: _User = Depends(_getCurrentUser)):
    """Withdraw this fan's rating of a player."""
    from database.connection import get_session
    _requireOwnClub(user, _playerTeamId(playerId))
    session = get_session()
    try:
        repo = _sentimentRepo(session)
        removed = repo.clearRating(user.id, playerId)
        session.commit()
        average, raters = repo.getAggregate(playerId)
        return build_success_response({
            "playerId": playerId, "removed": removed, "raters": raters,
        })
    finally:
        session.close()


@app.get("/api/players/{playerId}/rating")
def get_player_sentiment(playerId: int, user: Optional[_User] = Depends(_getOptionalUser)):
    """This player's fan standing, plus the viewer's own rating if signed in."""
    from database.connection import get_session
    session = get_session()
    try:
        repo = _sentimentRepo(session)
        average, raters = repo.getAggregate(playerId)
        need = repo.requiredRatersFor(playerId)
        settled = raters >= need
        return build_success_response({
            "playerId": playerId,
            "myRating": repo.getUserRating(user.id, playerId) if user else None,
            "average": round(average, 2) if settled else None,
            "raters": raters,
            "ratersNeeded": max(0, need - raters),
            "ratersRequired": need,
            "sentiment": round(repo.getSentiment(playerId), 3) if settled else None,
        })
    finally:
        session.close()


def _requireOwnClub(user, teamId: int):
    """Sentiment is only yours to give about YOUR club.

    Enforced server-side, not just in the UI: these signals feed the autonomous
    GM brain and GM fire/leave risk, so an open endpoint would let anyone
    brigade a rival's roster decisions.
    """
    favorite = getattr(user, 'favorite_team_id', None)
    if not favorite:
        raise HTTPException(400, "Pick a favorite team before having your say")
    if teamId is None or int(favorite) != int(teamId):
        raise HTTPException(403, "You can only have your say about your own team")


def _playerTeamId(playerId: int):
    """Team a player is on, or None if unrostered (a free agent has no feed)."""
    pm = floosball_app.playerManager if floosball_app else None
    if pm is None:
        return None
    player = (pm.getPlayerById(playerId) if hasattr(pm, 'getPlayerById') else None)
    if player is None:
        player = next((p for p in pm.activePlayers if p.id == playerId), None)
    return getattr(getattr(player, 'team', None), 'id', None)


class _CoachRatingRequest(BaseModel):
    rating: int   # 1-5, same scale as players


def _coachSentimentRepo(session):
    from database.repositories.sentiment_repository import CoachSentimentRepository
    return CoachSentimentRepository(session)


@app.post("/api/teams/{teamId}/gm-vote")
def rate_gm(teamId: int, req: _CoachRatingRequest, user: _User = Depends(_getCurrentUser)):
    """Rate a team's GM 1-5 — the same scale players are rated on."""
    from database.connection import get_session
    tm = floosball_app.serviceContainer.getService('team_manager') if floosball_app else None
    team = next((t for t in tm.teams if t.id == teamId), None) if tm else None
    coach = getattr(team, 'coach', None)
    if coach is None or getattr(coach, 'id', None) is None:
        raise HTTPException(404, "That team has no GM right now")
    _requireOwnClub(user, teamId)

    session = get_session()
    try:
        repo = _coachSentimentRepo(session)
        try:
            repo.setRating(user.id, coach.id, req.rating)
        except ValueError as e:
            raise HTTPException(400, str(e))
        try:
            from constants import FEED_ENABLED
            if FEED_ENABLED:
                from database.repositories.feed_repository import FeedRepository
                FeedRepository(session).autoPostForCoachRating(user.id, teamId, req.rating)
        except Exception:
            pass
        session.commit()
        average, raters = repo.getAggregate(coach.id)
        need = repo.requiredRatersFor(coach.id)
        return build_success_response({
            "teamId": teamId, "coachId": coach.id,
            "myRating": req.rating,
            "average": round(average, 2) if raters >= need else None,
            "raters": raters,
            "ratersNeeded": max(0, need - raters),
            "ratersRequired": need,
        })
    finally:
        session.close()


@app.delete("/api/teams/{teamId}/gm-vote")
def clear_gm_rating(teamId: int, user: _User = Depends(_getCurrentUser)):
    """Withdraw this fan's GM rating, and the post it generated."""
    from database.connection import get_session
    _requireOwnClub(user, teamId)
    tm = floosball_app.serviceContainer.getService('team_manager') if floosball_app else None
    team = next((t for t in tm.teams if t.id == teamId), None) if tm else None
    coach = getattr(team, 'coach', None)
    if coach is None or getattr(coach, 'id', None) is None:
        raise HTTPException(404, "That team has no GM right now")
    session = get_session()
    try:
        repo = _coachSentimentRepo(session)
        removed = repo.clearRating(user.id, coach.id)
        try:
            from database.repositories.feed_repository import FeedRepository
            FeedRepository(session).autoPostForCoachRating(user.id, teamId, None)
        except Exception:
            pass
        session.commit()
        average, raters = repo.getAggregate(coach.id)
        return build_success_response({
            "teamId": teamId, "removed": removed, "raters": raters,
        })
    finally:
        session.close()


@app.get("/api/teams/{teamId}/gm-vote")
def get_gm_vote(teamId: int, user: Optional[_User] = Depends(_getOptionalUser)):
    """A GM's standing with the fanbase, plus the viewer's own vote."""
    from database.connection import get_session
    tm = floosball_app.serviceContainer.getService('team_manager') if floosball_app else None
    team = next((t for t in tm.teams if t.id == teamId), None) if tm else None
    coach = getattr(team, 'coach', None)
    if coach is None or getattr(coach, 'id', None) is None:
        return build_success_response({"teamId": teamId, "coachId": None,
                                       "myRating": None, "average": None,
                                       "raters": 0, "ratersNeeded": 0})
    session = get_session()
    try:
        repo = _coachSentimentRepo(session)
        average, raters = repo.getAggregate(coach.id)
        need = repo.requiredRatersFor(coach.id)
        return build_success_response({
            "teamId": teamId, "coachId": coach.id,
            "myRating": repo.getUserRating(user.id, coach.id) if user else None,
            "average": round(average, 2) if raters >= need else None,
            "raters": raters,
            "ratersNeeded": max(0, need - raters),
            "ratersRequired": need,
        })
    finally:
        session.close()


@app.get("/api/sentiment/boards")
def get_sentiment_boards(limit: int = None, teamId: int = None):
    """Fan Favorites and Most Hated — league-wide, or scoped to one team.

    Rater-gated, so a board can't be topped by someone one person rated once.
    """
    from constants import SENTIMENT_BOARD_SIZE
    from database.connection import get_session
    session = get_session()
    try:
        repo = _sentimentRepo(session)
        size = limit or SENTIMENT_BOARD_SIZE

        # Team scope: restrict to that roster's player ids.
        rosterIds = None
        if teamId is not None:
            tm = floosball_app.serviceContainer.getService('team_manager') if floosball_app else None
            team = next((t for t in tm.teams if t.id == teamId), None) if tm else None
            rosterIds = [p.id for p in (team.rosterDict.values() if team else []) if p]
            if not rosterIds:
                return build_success_response({'favorites': [], 'villains': [],
                                               'teamId': teamId})

        loved = repo.getBoard(size, mostLoved=True, playerIds=rosterIds)
        hated = repo.getBoard(size, mostLoved=False, playerIds=rosterIds)

        pm = floosball_app.playerManager if floosball_app else None

        def _lookup(pid):
            if pm is None:
                return None
            if hasattr(pm, 'getPlayerById'):
                found = pm.getPlayerById(pid)
                if found is not None:
                    return found
            return next((p for p in pm.activePlayers if p.id == pid), None)

        def _enrich(entries):
            out = []
            for e in entries:
                pl = _lookup(e['playerId'])
                # player.team is a Team OBJECT for rostered players (and a
                # plain string like 'Free Agent' otherwise) — coerce to a name,
                # or FastAPI tries to serialise the whole team and dies on its
                # internal lock.
                teamRef = getattr(pl, 'team', None)
                teamName = getattr(teamRef, 'name', teamRef) if teamRef else None
                out.append({**e,
                            'name': getattr(pl, 'name', None),
                            'position': getattr(getattr(pl, 'position', None), 'name', None),
                            'team': teamName if isinstance(teamName, str) else None})
            return out

        # GM boards are league-wide regardless of team scope — there is only
        # one GM per club, so a per-team GM board would be a list of one.
        coachRepo = _coachSentimentRepo(session)
        tm = floosball_app.serviceContainer.getService('team_manager') if floosball_app else None
        coachInfo = {}
        for t in (tm.teams if tm else []):
            c = getattr(t, 'coach', None)
            if c is not None and getattr(c, 'id', None) is not None:
                coachInfo[c.id] = {'name': c.name, 'team': t.name}

        def _enrichCoach(entries):
            return [{**e, **coachInfo.get(e['coachId'], {'name': None, 'team': None})}
                    for e in entries]

        return build_success_response({
            "favorites": _enrich(loved),
            "villains": _enrich(hated),
            "gmsBacked": _enrichCoach(coachRepo.getBoard(size, mostLiked=True)),
            "gmsUnderFire": _enrichCoach(coachRepo.getBoard(size, mostLiked=False)),
            "teamId": teamId,
        })
    finally:
        session.close()


# ── Team social feed (AFO plan Part D, signal 2) ──────────────────────────────
# Pre-made reactions only — no free text, so no moderation surface. Posts are
# the emotional pulse: they age out and their influence decays with them.


class _FeedPostRequest(BaseModel):
    postKey: str
    targetPlayerId: Optional[int] = None


def _feedRepo(session):
    from database.repositories.feed_repository import FeedRepository
    return FeedRepository(session)


@app.get("/api/feed/catalog")
def get_feed_catalog():
    """The pre-made posts a fan can choose from, grouped by target."""
    from constants import FEED_POST_CATALOG, FEED_MAX_POSTS_PER_WINDOW, FEED_RATE_WINDOW_HOURS
    grouped = {'player': [], 'gm': [], 'team': []}
    for key, (text, target, valence) in FEED_POST_CATALOG.items():
        grouped.setdefault(target, []).append(
            {'key': key, 'text': text, 'valence': valence})
    return build_success_response({
        'catalog': grouped,
        'rateLimit': {'perWindow': FEED_MAX_POSTS_PER_WINDOW,
                      'windowHours': FEED_RATE_WINDOW_HOURS},
    })


def _utcIso(dt) -> Optional[str]:
    """A datetime as ISO-8601 that says it is UTC.

    ⚠️ `datetime.utcnow()` — what these columns default to — produces a NAIVE datetime,
    and `.isoformat()` on it emits no timezone at all. JavaScript reads a date-time string
    with no offset as LOCAL time, so every one of these arrived hours adrift on any client
    away from UTC. That is what kept sideline lines pinned below fan posts in the
    Bleachers: the posts parsed into the future and outsorted every cutaway, which carries
    an explicit Z.

    The client had already worked around it for DISPLAY by appending a Z itself
    (`relativeTime`), which is why the ages looked right while the ORDER was wrong.
    Saying it here is the fix; anything sorting on these no longer has to know.
    """
    if dt is None:
        return None
    iso = dt.isoformat()
    return iso if (iso.endswith('Z') or '+' in iso[10:]) else iso + 'Z'


def _serializeFeedPost(session, post, team, isMine: bool = False) -> Dict[str, Any]:
    """One post, in the shape the client renders.

    ⚠️ ONE function for the GET and the live broadcast. They previously could not
    disagree because only one of them existed; now that a post arrives by two routes,
    a field added to one and missed by the other would make a shout look different
    depending on whether you were watching when it landed.

    `isMine` is the exception and is decided by the CALLER, because it is a fact about
    the viewer rather than the post — the broadcast goes to everyone, so it ships False
    and each client works out its own answer.
    """
    from database.models import User as _U
    from database.repositories.feed_repository import renderPost, catalogEntry
    entry = catalogEntry(post.post_key)
    poster = session.get(_U, post.user_id)
    return {
        'id': post.id,
        'postKey': post.post_key,
        'text': renderPost(post.post_key),
        'valence': entry[2] if entry else 0,
        'teamId': post.team_id,
        'teamAbbr': getattr(team, 'abbr', None),
        'teamColor': getattr(team, 'color', None),
        'username': getattr(poster, 'username', None),
        'isMine': isMine,
        'createdAt': _utcIso(post.created_at),
    }


def _broadcastFeedPost(gameId: int, post: Dict[str, Any]) -> None:
    """Carry a shout to everyone else watching, the way reactions already travel.

    Same channel and same failure posture as `_broadcastReactionUpdate`: a broadcast
    that fails must never fail the post. The row is committed either way, so the worst
    case is what the feed did before this existed — the shout appears on next load.
    """
    try:
        from api.game_broadcaster import broadcaster as _broadcaster
        if not _broadcaster.is_enabled():
            return
        _broadcaster.broadcast_sync(gameId, GameEvent.gameFeedPost(gameId=gameId, post=post))
    except Exception as e:
        logger.warning(f"feed post broadcast failed: {e}")


@app.get("/api/games/{gameId}/feed/catalog")
def get_game_feed_catalog():
    """What a fan can shout AT a game, grouped by heading.

    A separate catalog from the club one: those lines are about a season and
    read as nonsense shouted at a single snap.
    """
    from constants import GAME_FEED_CATALOG, FEED_MAX_POSTS_PER_WINDOW, FEED_RATE_WINDOW_HOURS
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for key, (text, group, valence) in GAME_FEED_CATALOG.items():
        grouped.setdefault(group, []).append(
            {'key': key, 'text': text, 'valence': valence})
    return build_success_response({
        'groups': [{'label': label, 'options': options} for label, options in grouped.items()],
        'rateLimit': {'perWindow': FEED_MAX_POSTS_PER_WINDOW,
                      'windowHours': FEED_RATE_WINDOW_HOURS},
    })


@app.post("/api/games/{gameId}/feed")
def post_to_game_feed(gameId: int, req: _FeedPostRequest,
                      user: _User = Depends(_getCurrentUser)):
    """Shout at a game. Filed under your own club's stand, scoped to this match."""
    from constants import FEED_ENABLED
    if not FEED_ENABLED:
        raise HTTPException(400, "The feed is not enabled")
    teamId = getattr(user, 'favorite_team_id', None)
    if not teamId:
        raise HTTPException(400, "Pick a team before you shout at a game")
    from database.connection import get_session
    from database.repositories.feed_repository import FeedError
    session = get_session()
    try:
        repo = _feedRepo(session)
        try:
            created = repo.addPost(user.id, teamId, req.postKey, None, gameId=gameId)
        except FeedError as e:
            raise HTTPException(400, str(e))
        session.commit()

        # ⚠️ AFTER the commit. The row has to be durable before anyone is told about
        # it, or a rollback leaves a shout on every other screen that no reload will
        # reproduce. Same order the achievement grants use, for the same reason.
        from database.models import Team as _TeamModel
        _broadcastFeedPost(gameId, _serializeFeedPost(
            session, created, session.get(_TeamModel, teamId), isMine=False))

        return build_success_response({
            'gameId': gameId,
            'postsRemaining': repo.remainingPosts(user.id),
            'cooldownSeconds': repo.cooldownRemaining(user.id),
        })
    finally:
        session.close()


@app.get("/api/games/{gameId}/feed")
def get_game_feed(gameId: int, limit: int = 50,
                  user: Optional[_User] = Depends(_getOptionalUser)):
    """Everything shouted at this game, from both stands, newest first."""
    from database.connection import get_session
    from database.models import Team as _T, User as _U
    from database.repositories.feed_repository import renderPost, catalogEntry
    session = get_session()
    try:
        repo = _feedRepo(session)
        posts = []
        teamCache: Dict[int, Any] = {}
        for post in repo.getGameFeed(gameId, limit):
            if post.team_id not in teamCache:
                teamCache[post.team_id] = session.get(_T, post.team_id)
            posts.append(_serializeFeedPost(
                session, post, teamCache[post.team_id],
                isMine=bool(user and post.user_id == user.id),
            ))
        return build_success_response({
            'gameId': gameId,
            'posts': posts,
            'postsRemaining': repo.remainingPosts(user.id) if user else None,
            'cooldownSeconds': repo.cooldownRemaining(user.id) if user else None,
        })
    finally:
        session.close()


@app.post("/api/teams/{teamId}/feed")
def post_to_team_feed(teamId: int, req: _FeedPostRequest,
                      user: _User = Depends(_getCurrentUser)):
    """Post a pre-made reaction to a team's feed."""
    from constants import FEED_ENABLED
    if not FEED_ENABLED:
        raise HTTPException(400, "The team feed is not enabled")
    _requireOwnClub(user, teamId)
    from database.connection import get_session
    from database.repositories.feed_repository import FeedError
    session = get_session()
    try:
        repo = _feedRepo(session)
        try:
            repo.addPost(user.id, teamId, req.postKey, req.targetPlayerId)
        except FeedError as e:
            raise HTTPException(400, str(e))
        session.commit()
        return build_success_response({
            'teamId': teamId,
            'postsRemaining': repo.remainingPosts(user.id),
            'cooldownSeconds': repo.cooldownRemaining(user.id),
        })
    finally:
        session.close()


@app.get("/api/teams/{teamId}/feed")
def get_team_feed(teamId: int, limit: int = 50,
                  user: Optional[_User] = Depends(_getOptionalUser)):
    """A team's live feed, plus the mood and GM heat it adds up to."""
    from database.connection import get_session
    from database.repositories.feed_repository import renderPost, catalogEntry
    session = get_session()
    try:
        repo = _feedRepo(session)
        pm = floosball_app.playerManager if floosball_app else None

        def _playerName(pid):
            if pm is None or not pid:
                return None
            found = (pm.getPlayerById(pid) if hasattr(pm, 'getPlayerById') else None)
            if found is None:
                found = next((p for p in pm.activePlayers if p.id == pid), None)
            return getattr(found, 'name', None)

        coachName = None
        tm = floosball_app.serviceContainer.getService('team_manager') if floosball_app else None
        if tm:
            team = next((t for t in tm.teams if t.id == teamId), None)
            coachName = getattr(getattr(team, 'coach', None), 'name', None)

        posts = []
        for post in repo.getFeed(teamId, limit):
            # Only player and GM posts have a subject; a team post is
            # addressed to nobody and must not borrow the coach's name.
            if post.target_type == 'player':
                targetName = _playerName(post.target_player_id)
            elif post.target_type == 'gm':
                targetName = coachName
            else:
                targetName = None
            entry = catalogEntry(post.post_key)
            posts.append({
                'id': post.id,
                'postKey': post.post_key,
                'text': renderPost(post.post_key, targetName),
                'targetType': post.target_type,
                'targetPlayerId': post.target_player_id,
                'targetName': targetName,
                'valence': entry[2] if entry else 0,
                'createdAt': _utcIso(post.created_at),
                'mine': bool(user and post.user_id == user.id),
                'isAuto': bool(getattr(post, 'is_auto', False)),
            })

        # No aggregate mood band: the feeling should come across by READING the
        # feed, not from a computed label sitting above it.
        return build_success_response({
            'teamId': teamId,
            'posts': posts,
            'postsRemaining': repo.remainingPosts(user.id) if user else None,
            'cooldownSeconds': repo.cooldownRemaining(user.id) if user else None,
        })
    finally:
        session.close()


@app.get("/api/awards/hof/ballot")
def get_hof_ballot(user: Optional[_User] = Depends(_getOptionalUser)):
    """Hall of Fame ballot: active candidates with their case + seasons
    remaining, the user's approvals, and the live tally."""
    from database.connection import get_session
    season, _, hofOpen = _awardWindows()
    session = get_session()
    try:
        am = _awardsManager(session)
        ballot = am.getHofBallot()
        # Hide approval counts WHILE voting is open; reveal only after the window
        # closes (induction) so there's no bandwagoning toward an early leader.
        tally = None if hofOpen else am.voteRepo.getTally(season, 'hof')
        # The specific league records each candidate holds (hover detail, same
        # source as the HoF plaques).
        pm = floosball_app.playerManager if floosball_app else None
        records = None
        try:
            rm = pm.serviceContainer.getService('records_manager') if pm else None
            records = rm.getRecords() if rm else None
        except Exception:
            records = None
        positiveKeys = getattr(pm, '_HOF_POSITIVE_RECORD_KEYS', {}) if pm else {}
        # Corrected seasons-played per candidate: stored seasons_played overcounts
        # by one (it includes the empty retirement season). Count seasons with
        # games actually played, same as the HoF gallery.
        seasonsByPlayer = {}
        try:
            from database.models import PlayerSeasonStats as _PSS
            from sqlalchemy import func as _func
            ids = [e['playerId'] for e in ballot]
            if ids:
                rows = (session.query(_PSS.player_id, _func.count(_PSS.season))
                        .filter(_PSS.player_id.in_(ids), _PSS.games_played > 0)
                        .group_by(_PSS.player_id).all())
                seasonsByPlayer = {pid: cnt for pid, cnt in rows}
        except Exception:
            seasonsByPlayer = {}
        for entry in ballot:
            entry['approvals'] = None if tally is None else tally.get(entry['playerId'], 0)
            entry['recordsHeld'] = _recordsHeldByPlayer(entry['playerId'], records, positiveKeys)
            corrected = seasonsByPlayer.get(entry['playerId'])
            if corrected and isinstance(entry.get('case'), dict):
                entry['case']['seasons'] = corrected
        myApprovals = sorted(am.voteRepo.getHofApprovals(user.id, season)) if user else []
        from constants import AWARD_HOF_CLASS_CAP
        return build_success_response({
            "season": season,
            "windowOpen": hofOpen,
            "classCap": AWARD_HOF_CLASS_CAP,
            "candidates": ballot,
            "myApprovals": myApprovals,
            "voterCount": am.voteRepo.getVoterCount(season, 'hof'),
        })
    finally:
        session.close()


@app.post("/api/awards/hof/vote")
def cast_hof_vote(req: _HofVoteRequest, user: _User = Depends(_getCurrentUser)):
    """Toggle the user's HoF approval for a ballot candidate (approve / withdraw).
    The HoF window must be open and the player must be on the active ballot."""
    from database.connection import get_session
    season, _, hofOpen = _awardWindows()
    if not hofOpen:
        raise HTTPException(400, "Hall of Fame voting is not open right now")
    session = get_session()
    try:
        am = _awardsManager(session)
        active = {e.player_id for e in am.ballotRepo.getActive()}
        if req.playerId not in active:
            raise HTTPException(400, "That player is not on the Hall of Fame ballot")
        nowApproved = am.voteRepo.toggleHofApproval(user.id, season, req.playerId)
        session.commit()
        return build_success_response({
            "season": season,
            "playerId": req.playerId,
            "approved": nowApproved,
            "approvals": am.voteRepo.getTally(season, 'hof').get(req.playerId, 0),
        })
    finally:
        session.close()


# ============================================================================
# PICK-EM ("PROGNOSTICATIONS")
# ============================================================================


def _perUserCacheControl(user, anonymousPolicy: str) -> str:
    """Cache policy for an endpoint whose body CHANGES once a user is attached.

    ⚠️ A payload carrying the caller's own picks/roster is not `public` and is not
    cacheable for ten seconds. Both halves of that bit us:

    (1) STALENESS, reported as "my pick clears itself". The prognostications page saves a
        pick and refetches the day to reconcile — and the browser answered that refetch
        out of its own cache with a body captured BEFORE the pick existed, so the pick
        vanished off the card a moment after it was made. Confirmed against a running sim:
        16 rows in `pick_em_picks` for the week, and the very next GET reporting one.
    (2) `public` invites a SHARED cache (a CDN, a proxy) to hand one signed-in user's
        picks to the next caller of the same URL.

    Anonymous callers get the payload the policy was written for — no user data in it,
    and that is the traffic worth caching.
    """
    return "private, no-store" if user is not None else anonymousPolicy


def _liveGameFor(scheduleGame, *pools):
    """The live object for a scheduled game — matched by IDENTITY, never by position.

    ⚠️ THESE LISTS ARE NOT GUARANTEED PARALLEL. `activeGames` / `completedWeekGames` were
    indexed with the schedule's own loop counter, which assumes the sim holds them in
    schedule order. Measured on production during a live week: 11 of 16 cards showed a
    pick for a team that was not in the matchup on the card, each card carrying the
    PREVIOUS card's home team — the signature of two lists offset from one another. Every
    past week read correctly, because those fall back to the schedule object and never
    substitute anything.

    A pick is stored against (week, gameIndex), where gameIndex is the position in the
    SCHEDULE, so a mismatch here silently files a reader's pick against another game's
    card — and the check or cross lands on the wrong matchup once results come in.

    Matches on team ids: a fixture is the pair of clubs playing it, and unlike the game
    id that is present on both the schedule object and the live one.
    """
    def teamsOf(game):
        home = getattr(game, 'homeTeam', None)
        away = getattr(game, 'awayTeam', None)
        return (getattr(home, 'id', None), getattr(away, 'id', None))

    wanted = teamsOf(scheduleGame)
    if wanted == (None, None):
        return scheduleGame
    for pool in pools:
        for candidate in (pool or []):
            if teamsOf(candidate) == wanted:
                return candidate
    return scheduleGame


def _pickemPickable(statusVal) -> bool:
    """A pick is open until the game KICKS OFF (owner, 2026-08-10).

    ⚠️ It used to stay open until FINAL, which is why the timing multiplier exists: a
    pick made in Q3 was worth 40% of a pre-game one. Now that a reader can take a whole
    day's slate in advance, picking a game already in progress is watching the result
    arrive and calling it a prediction, so kickoff is the line.

    Every new pick is therefore made pre-game and carries the full 1.0 timing
    multiplier. The multiplier survives in stored picks and in history — picks made
    under the old rule keep what they earned — but nothing new can be worth less than
    full for being late.
    """
    return statusVal not in (2, 3)   # 2 = Active, 3 = Final


def _buildPickemMatchup(liveGame, gameIndex: int) -> dict:
    """Build a single pick-em matchup dict (teams, pickability, multipliers)
    from a live/scheduled game object. Shared by the per-slot and whole-day
    endpoints. Caller overlays the user's pick afterward."""
    from constants import (PICKEM_QUARTER_MULTIPLIERS, calculateUnderdogMultiplier,
                           calculateCertaintyMultiplier, calculateWinProbMultiplier)
    rawStatus = getattr(liveGame, 'status', None)
    statusVal = rawStatus.value if hasattr(rawStatus, 'value') else None
    homeElo = getattr(liveGame.homeTeam, 'elo', 1500)
    awayElo = getattr(liveGame.awayTeam, 'elo', 1500)

    pickable = _pickemPickable(statusVal)
    # Every pickable game is pre-game now, so the timing multiplier is always full.
    # A started game reports 0 so nothing downstream advertises points it cannot pay.
    currentMultiplier = PICKEM_QUARTER_MULTIPLIERS.get(0, 1.0) if pickable else 0.0

    if statusVal == 2:
        liveWp = (getattr(liveGame, 'homeTeamWinProbability', 50.0) or 50.0) / 100.0
        underdogInfo = {
            "homeMultiplier": calculateWinProbMultiplier(liveWp),
            "awayMultiplier": calculateWinProbMultiplier(1.0 - liveWp),
        }
    else:
        underdogInfo = {
            "homeMultiplier": calculateUnderdogMultiplier(homeElo, awayElo, True),
            "awayMultiplier": calculateUnderdogMultiplier(homeElo, awayElo, False),
        }

    matchup = {
        "gameIndex": gameIndex,
        "homeTeam": {
            "id": liveGame.homeTeam.id,
            "name": liveGame.homeTeam.name,
            # The picker prints "Washington / Monuments" over two lines — a three-letter
            # code is the least distinguishable way to render a club on a board of
            # sixteen, and the city is what makes the name recognizable.
            "city": liveGame.homeTeam.city,
            "abbr": liveGame.homeTeam.abbr,
            "color": liveGame.homeTeam.color,
            "record": f"{liveGame.homeTeam.seasonTeamStats.get('wins', 0)}-{liveGame.homeTeam.seasonTeamStats.get('losses', 0)}",
            "elo": homeElo,
        },
        "awayTeam": {
            "id": liveGame.awayTeam.id,
            "name": liveGame.awayTeam.name,
            "city": liveGame.awayTeam.city,
            "abbr": liveGame.awayTeam.abbr,
            "color": liveGame.awayTeam.color,
            "record": f"{liveGame.awayTeam.seasonTeamStats.get('wins', 0)}-{liveGame.awayTeam.seasonTeamStats.get('losses', 0)}",
            "elo": awayElo,
        },
        "userPick": None,
        "pointsMultiplier": None,
        "underdogMultiplier": None,
        "pickable": pickable,
        "currentMultiplier": currentMultiplier,
        "underdogInfo": underdogInfo,
        "result": None,
    }
    if statusVal == 3 and getattr(liveGame, 'winningTeam', None):
        matchup["result"] = {"winnerId": liveGame.winningTeam.id}
    return matchup


@app.get("/api/pickem/week")
def get_pickem_week(response: Response, user: Optional[_User] = Depends(_getOptionalUser)):
    """Get this week's matchups with the user's existing picks (if any).
    Each game has per-game pickability and current multiplier based on quarter.
    """
    response.headers["Cache-Control"] = _perUserCacheControl(user, "public, max-age=10")
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    from constants import (PICKEM_QUARTER_MULTIPLIERS, calculateUnderdogMultiplier,
                           calculateCertaintyMultiplier, calculateWinProbMultiplier)

    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason
    if currentSeason is None:
        return build_success_response({"season": 0, "week": 0, "games": [], "weekSummary": None})

    seasonNum = currentSeason.seasonNumber
    week = sm._getPickemWeek()
    schedule = currentSeason.schedule
    playoffRound = getattr(currentSeason, 'currentPlayoffRound', None)

    # Build matchups — during playoffs use activeGames/completedWeekGames directly
    weekGames = []
    if playoffRound:
        displayGames = currentSeason.activeGames or currentSeason.completedWeekGames or []
        for i, liveGame in enumerate(displayGames):
            rawStatus = getattr(liveGame, 'status', None)
            statusVal = rawStatus.value if hasattr(rawStatus, 'value') else None

            homeElo = getattr(liveGame.homeTeam, 'elo', 1500)
            awayElo = getattr(liveGame.awayTeam, 'elo', 1500)

            if statusVal == 3:
                pickable = False
                currentMultiplier = 0.0
            elif statusVal == 2:
                pickable = True
                quarter = getattr(liveGame, 'currentQuarter', 1)
                homeWinProb = getattr(liveGame, 'homeTeamWinProbability', 50.0) or 50.0
                currentMultiplier = calculateCertaintyMultiplier(quarter, homeWinProb)
            else:
                pickable = True
                currentMultiplier = PICKEM_QUARTER_MULTIPLIERS.get(0, 1.0)

            # Win-prob multiplier info: use live win prob for active, ELO for pre-game
            if statusVal == 2:
                liveWp = (getattr(liveGame, 'homeTeamWinProbability', 50.0) or 50.0) / 100.0
                underdogInfo = {
                    "homeMultiplier": calculateWinProbMultiplier(liveWp),
                    "awayMultiplier": calculateWinProbMultiplier(1.0 - liveWp),
                }
            else:
                underdogInfo = {
                    "homeMultiplier": calculateUnderdogMultiplier(homeElo, awayElo, True),
                    "awayMultiplier": calculateUnderdogMultiplier(homeElo, awayElo, False),
                }

            matchup = {
                "gameIndex": i,
                "homeTeam": {
                    "id": liveGame.homeTeam.id,
                    "name": liveGame.homeTeam.name,
                    "city": liveGame.homeTeam.city,
                    "abbr": liveGame.homeTeam.abbr,
                    "color": liveGame.homeTeam.color,
                    "record": f"{liveGame.homeTeam.seasonTeamStats.get('wins', 0)}-{liveGame.homeTeam.seasonTeamStats.get('losses', 0)}",
                    "elo": homeElo,
                },
                "awayTeam": {
                    "id": liveGame.awayTeam.id,
                    "name": liveGame.awayTeam.name,
                    "city": liveGame.awayTeam.city,
                    "abbr": liveGame.awayTeam.abbr,
                    "color": liveGame.awayTeam.color,
                    "record": f"{liveGame.awayTeam.seasonTeamStats.get('wins', 0)}-{liveGame.awayTeam.seasonTeamStats.get('losses', 0)}",
                    "elo": awayElo,
                },
                "userPick": None,
                "pointsMultiplier": None,
                "underdogMultiplier": None,
                "pickable": pickable,
                "currentMultiplier": currentMultiplier,
                "underdogInfo": underdogInfo,
                "result": None,
            }
            if statusVal == 3 and getattr(liveGame, 'winningTeam', None):
                matchup["result"] = {"winnerId": liveGame.winningTeam.id}
            weekGames.append(matchup)
    elif isinstance(week, int) and 0 < week <= len(schedule):
        # Between weeks: show just-completed results instead of blank next-week matchups.
        # currentWeek still points at the completed week (advances at rollover),
        # so no adjustment needed — just use completedWeekGames for display.
        completedGames = currentSeason.completedWeekGames
        activeGames = currentSeason.activeGames

        scheduleGames = schedule[week - 1].get('games', [])
        for i, game in enumerate(scheduleGames):
            # The live object for THIS fixture (live status/quarter), or the completed
            # one, or the schedule entry. Matched by teams — see _liveGameFor.
            liveGame = _liveGameFor(game, activeGames, completedGames)
            rawStatus = getattr(liveGame, 'status', None)
            # Compare by enum value to avoid identity issues across module reloads
            statusVal = rawStatus.value if hasattr(rawStatus, 'value') else None

            homeElo = getattr(liveGame.homeTeam, 'elo', 1500)
            awayElo = getattr(liveGame.awayTeam, 'elo', 1500)

            # Determine per-game pickability and current multiplier
            if statusVal == 3:  # Final
                pickable = False
                currentMultiplier = 0.0
            elif statusVal == 2:  # Active
                pickable = True
                quarter = getattr(liveGame, 'currentQuarter', 1)
                homeWinProb = getattr(liveGame, 'homeTeamWinProbability', 50.0) or 50.0
                currentMultiplier = calculateCertaintyMultiplier(quarter, homeWinProb)
            else:
                # Scheduled (1) or not yet set
                pickable = True
                currentMultiplier = PICKEM_QUARTER_MULTIPLIERS.get(0, 1.0)

            # Win-prob multiplier info: use live win prob for active, ELO for pre-game
            if statusVal == 2:
                liveWp = (getattr(liveGame, 'homeTeamWinProbability', 50.0) or 50.0) / 100.0
                underdogInfo = {
                    "homeMultiplier": calculateWinProbMultiplier(liveWp),
                    "awayMultiplier": calculateWinProbMultiplier(1.0 - liveWp),
                }
            else:
                underdogInfo = {
                    "homeMultiplier": calculateUnderdogMultiplier(homeElo, awayElo, True),
                    "awayMultiplier": calculateUnderdogMultiplier(homeElo, awayElo, False),
                }

            matchup = {
                "gameIndex": i,
                "homeTeam": {
                    "id": liveGame.homeTeam.id,
                    "name": liveGame.homeTeam.name,
                    "city": liveGame.homeTeam.city,
                    "abbr": liveGame.homeTeam.abbr,
                    "color": liveGame.homeTeam.color,
                    "record": f"{liveGame.homeTeam.seasonTeamStats.get('wins', 0)}-{liveGame.homeTeam.seasonTeamStats.get('losses', 0)}",
                    "elo": homeElo,
                },
                "awayTeam": {
                    "id": liveGame.awayTeam.id,
                    "name": liveGame.awayTeam.name,
                    "city": liveGame.awayTeam.city,
                    "abbr": liveGame.awayTeam.abbr,
                    "color": liveGame.awayTeam.color,
                    "record": f"{liveGame.awayTeam.seasonTeamStats.get('wins', 0)}-{liveGame.awayTeam.seasonTeamStats.get('losses', 0)}",
                    "elo": awayElo,
                },
                "userPick": None,
                "pointsMultiplier": None,
                "underdogMultiplier": None,
                "pickable": pickable,
                "currentMultiplier": currentMultiplier,
                "underdogInfo": underdogInfo,
                "result": None,
            }
            # Attach result if game is final
            if statusVal == 3 and getattr(liveGame, 'winningTeam', None):
                matchup["result"] = {"winnerId": liveGame.winningTeam.id}
            weekGames.append(matchup)

    # Overlay user picks if authenticated
    weekSummary = None
    if user and weekGames:
        from database.connection import get_session
        from database.repositories.pickem_repository import PickEmRepository
        session = get_session()
        try:
            pickemRepo = PickEmRepository(session)
            picks = pickemRepo.getUserPicks(user.id, seasonNum, week)
            pickMap = {p.game_index: p for p in picks}
            correctCount = 0
            totalResolved = 0
            totalPoints = 0
            for g in weekGames:
                pick = pickMap.get(g["gameIndex"])
                if pick:
                    g["userPick"] = pick.picked_team_id
                    g["pointsMultiplier"] = pick.points_multiplier
                    g["underdogMultiplier"] = pick.underdog_multiplier
                    if pick.correct is not None:
                        g["result"] = g.get("result") or {}
                        g["result"]["correct"] = pick.correct
                        g["result"]["pointsEarned"] = pick.points_earned or 0
                        totalResolved += 1
                        totalPoints += pick.points_earned or 0
                        if pick.correct:
                            correctCount += 1
            if totalResolved > 0:
                from constants import PICKEM_CLAIRVOYANT_THRESHOLD
                weekSummary = {
                    "correct": correctCount,
                    "total": totalResolved,
                    "totalPoints": totalPoints,
                    "clairvoyant": totalPoints >= PICKEM_CLAIRVOYANT_THRESHOLD,
                }

        finally:
            session.close()

    # Playoff weeks (29+) are always labeled by round name, never "Week N".
    # Prefer the live round label; fall back to a week-derived label if it's not
    # a playoff string yet (covers brief windows where currentPlayoffRound is
    # unset, e.g. just after a mid-playoff restart).
    if playoffRound or week >= 29:
        _cwt = currentSeason.currentWeekText or ''
        weekText = _cwt if (_cwt and not _cwt.startswith('Week')) else sm.playoffRoundLabel(week)
    else:
        weekText = f'Week {week}'

    return build_success_response({
        "season": seasonNum,
        "week": week,
        "weekText": weekText,
        "games": weekGames,
        "weekSummary": weekSummary,
    })


@app.post("/api/pickem/pick")
def submit_pickem_pick(body: dict, user: _User = Depends(_getCurrentUser)):
    """Submit or update a single pick. Per-game pickability — games can be picked
    until they reach Final status. Multiplier is based on game quarter at pick time.
    """
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    from constants import (PICKEM_QUARTER_MULTIPLIERS, calculateUnderdogMultiplier,
                           calculateCertaintyMultiplier, calculateWinProbMultiplier)

    gameIndex = body.get("gameIndex")
    pickedTeamId = body.get("pickedTeamId")
    if gameIndex is None or pickedTeamId is None:
        raise HTTPException(400, "gameIndex and pickedTeamId required")

    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason
    if currentSeason is None:
        raise HTTPException(400, "No active season")

    seasonNum = currentSeason.seasonNumber
    week = sm._getPickemWeek()
    schedule = currentSeason.schedule
    playoffRound = getattr(currentSeason, 'currentPlayoffRound', None)

    # Determine the list of games for validation
    if playoffRound:
        displayGames = currentSeason.activeGames or currentSeason.completedWeekGames or []
        if gameIndex < 0 or gameIndex >= len(displayGames):
            raise HTTPException(400, f"Invalid gameIndex: {gameIndex}")
        liveGame = displayGames[gameIndex]
        totalGames = len(displayGames)
    else:
        # If current week is done, accept picks for next week
        if (currentSeason.completedWeekGames is not None
                and isinstance(week, int)
                and week + 1 <= len(schedule)):
            week = week + 1

        # Validate gameIndex
        if week < 1 or week > len(schedule):
            raise HTTPException(400, "No games this week")
        scheduleGames = schedule[week - 1].get('games', [])
        if gameIndex < 0 or gameIndex >= len(scheduleGames):
            raise HTTPException(400, f"Invalid gameIndex: {gameIndex}")

        game = scheduleGames[gameIndex]
        # Also check activeGames for live state
        activeGames = currentSeason.activeGames
        # By teams, not by position — a pick validated against the wrong fixture is
        # either refused as an invalid team or filed against another game. See _liveGameFor.
        liveGame = _liveGameFor(game, activeGames)
        totalGames = len(scheduleGames)

    # Per-game lock: a pick closes at KICKOFF, not at the final whistle.
    rawStatus = getattr(liveGame, 'status', None)
    statusVal = rawStatus.value if hasattr(rawStatus, 'value') else None
    if not _pickemPickable(statusVal):
        raise HTTPException(409, "This game has started — picks are closed")

    # Determine timing multiplier based on game quarter
    homeTeamId = liveGame.homeTeam.id
    awayTeamId = liveGame.awayTeam.id
    isPreGame = (statusVal != 2)

    # Pre-game by definition — the guard above rejects anything that has kicked off.
    pointsMultiplier = PICKEM_QUARTER_MULTIPLIERS.get(0, 1.0)

    # Win-prob multiplier: underdogs get bonus, favorites get penalty
    homeElo = getattr(liveGame.homeTeam, 'elo', 1500)
    awayElo = getattr(liveGame.awayTeam, 'elo', 1500)
    pickedIsHome = (pickedTeamId == homeTeamId)

    # Pre-game by definition, so the underdog multiplier comes from ELO rather than a
    # live win probability. The live branch went with the kickoff lock.
    underdogMultiplier = calculateUnderdogMultiplier(homeElo, awayElo, pickedIsHome)

    if pickedTeamId not in (homeTeamId, awayTeamId):
        raise HTTPException(400, "pickedTeamId must be home or away team")

    from database.connection import get_session
    from database.repositories.pickem_repository import PickEmRepository
    session = get_session()
    try:
        pickemRepo = PickEmRepository(session)
        pick = pickemRepo.submitPick(
            user.id, seasonNum, week, gameIndex,
            homeTeamId, awayTeamId, pickedTeamId,
            pointsMultiplier=pointsMultiplier,
            underdogMultiplier=underdogMultiplier,
        )

        # Achievement hooks — manual pick endpoint, so always counts as non-auto.
        from managers import achievementManager as _am
        from database.models import PickEmPick as _PickEmPick
        from sqlalchemy import func, distinct
        _am.onPickEmSubmitted(session, user.id, isAutoPick=False)
        # Dedicated tiers: count distinct weeks (this season) with at least one manual pick.
        manualWeeks = session.query(func.count(distinct(_PickEmPick.week))).filter(
            _PickEmPick.user_id == user.id,
            _PickEmPick.season == seasonNum,
            _PickEmPick.is_auto.is_(False),
        ).scalar() or 0
        for _key in ("dedicated_i", "dedicated_ii", "dedicated_iii", "dedicated_iv", "dedicated_v", "dedicated_vi"):
            _am.recordProgress(session, user.id, _key, absolute=manualWeeks, currentSeason=seasonNum)

        # Cold-Blooded — picked against favorite team 5+ times this season
        favTeamId = getattr(user, "favorite_team_id", None)
        if favTeamId:
            againstFav = session.query(func.count(_PickEmPick.id)).filter(
                _PickEmPick.user_id == user.id,
                _PickEmPick.season == seasonNum,
                _PickEmPick.is_auto.is_(False),
                ((_PickEmPick.home_team_id == favTeamId) | (_PickEmPick.away_team_id == favTeamId)),
                _PickEmPick.picked_team_id != favTeamId,
            ).scalar() or 0
            if againstFav >= 5:
                _am.unlockSecret(session, user.id, "cold_blooded")

        session.commit()

        # Compute current underdogInfo so frontend can refresh display
        if statusVal == 2:
            liveWp = (getattr(liveGame, 'homeTeamWinProbability', 50.0) or 50.0) / 100.0
            currentUnderdogInfo = {
                "homeMultiplier": calculateWinProbMultiplier(liveWp),
                "awayMultiplier": calculateWinProbMultiplier(1.0 - liveWp),
            }
        else:
            currentUnderdogInfo = {
                "homeMultiplier": calculateUnderdogMultiplier(homeElo, awayElo, True),
                "awayMultiplier": calculateUnderdogMultiplier(homeElo, awayElo, False),
            }

        # Count how many picks user has made this week
        allPicks = pickemRepo.getUserPicks(user.id, seasonNum, week)
        return build_success_response({
            "pick": {
                "gameIndex": pick.game_index,
                "pickedTeamId": pick.picked_team_id,
                "pointsMultiplier": pick.points_multiplier,
                "underdogMultiplier": pick.underdog_multiplier,
            },
            "underdogInfo": currentUnderdogInfo,
            "weekProgress": {"picked": len(allPicks), "total": totalGames},
        })
    except ValueError as e:
        session.rollback()
        raise HTTPException(409, str(e))
    except Exception as e:
        session.rollback()
        logger.error(f"Pick-em submit error: {e}")
        raise HTTPException(500, "Failed to submit pick")
    finally:
        session.close()


@app.get("/api/pickem/day")
def get_pickem_day(response: Response, user: Optional[_User] = Depends(_getOptionalUser)):
    """All of the current calendar day's game slots in one payload, so a
    once-a-day user can prognosticate every game at once. Each slot carries its
    games (with per-game pickability + multipliers) and the user's existing
    picks. Slots are labeled by week number. A calendar day = up to 7 slots
    (sim-weeks sharing `week // 7`). Playoffs collapse to the single active round.
    (Fantasy modifiers are surfaced separately on the fantasy page — not here.)
    """
    response.headers["Cache-Control"] = _perUserCacheControl(user, "public, max-age=10")
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason
    if currentSeason is None:
        return build_success_response({"season": 0, "day": None, "currentWeek": 0, "slots": []})

    seasonNum = currentSeason.seasonNumber
    week = sm._getPickemWeek()
    schedule = currentSeason.schedule
    playoffRound = getattr(currentSeason, 'currentPlayoffRound', None)

    slots = []
    dayNum = None
    if playoffRound or (isinstance(week, int) and week > 28):
        # Playoffs: the "day" is a single round — surface it as one slot.
        displayGames = currentSeason.activeGames or currentSeason.completedWeekGames or []
        games = [_buildPickemMatchup(g, i) for i, g in enumerate(displayGames)]
        slots.append({
            "week": week,
            "label": sm.playoffRoundLabel(week) if hasattr(sm, 'playoffRoundLabel') else f"Week {week}",
            "isActive": True, "isPast": False, "isNext": False,
            "games": games,
        })
    elif isinstance(week, int) and 1 <= week <= 28:
        dayNum = sm._dayOfWeek(week)
        slotWeeks = sm._slotWeeksForDay(week)
        nextWeek = next((w for w in slotWeeks if w > week), None)
        for w in slotWeeks:
            scheduleGames = schedule[w - 1].get('games', []) if 0 < w <= len(schedule) else []
            # For the live slot, prefer activeGames (has live status/quarter).
            activeGames = currentSeason.activeGames if w == week else None
            games = []
            for i, g in enumerate(scheduleGames):
                liveGame = _liveGameFor(g, activeGames)
                games.append(_buildPickemMatchup(liveGame, i))
            slots.append({
                "week": w,
                "label": f"Week {w}",
                "isActive": (w == week),
                "isPast": (w < week),
                "isNext": (w == nextWeek),
                "games": games,
            })

    # Overlay the user's existing picks per slot.
    if user and slots:
        from database.connection import get_session
        from database.repositories.pickem_repository import PickEmRepository
        session = get_session()
        try:
            pickemRepo = PickEmRepository(session)
            for slot in slots:
                picks = pickemRepo.getUserPicks(user.id, seasonNum, slot["week"])
                pickMap = {p.game_index: p for p in picks}
                pickedCount = 0
                for g in slot["games"]:
                    pk = pickMap.get(g["gameIndex"])
                    if pk:
                        pickedCount += 1
                        g["userPick"] = pk.picked_team_id
                        g["pointsMultiplier"] = pk.points_multiplier
                        g["underdogMultiplier"] = pk.underdog_multiplier
                        if pk.correct is not None:
                            g["result"] = g.get("result") or {}
                            g["result"]["correct"] = pk.correct
                            g["result"]["pointsEarned"] = pk.points_earned or 0
                slot["pickedCount"] = pickedCount
        finally:
            session.close()

    return build_success_response({
        "season": seasonNum,
        "day": dayNum,
        "currentWeek": week,
        "slots": slots,
    })


@app.post("/api/pickem/picks")
def submit_pickem_picks(body: dict, user: _User = Depends(_getCurrentUser)):
    """Bulk submit/update picks across multiple slots in one call (the whole-day
    prognostication flow). Body: {"picks": [{"week", "gameIndex", "pickedTeamId"}]}.
    Per-game lock still applies — Final games are skipped and reported in `skipped`.
    Multipliers are recomputed server-side per game (same rules as single-pick).
    """
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    from constants import (PICKEM_QUARTER_MULTIPLIERS, calculateUnderdogMultiplier,
                           calculateCertaintyMultiplier, calculateWinProbMultiplier)

    picks = body.get("picks")
    if not isinstance(picks, list) or not picks:
        raise HTTPException(400, "picks (a non-empty list) required")
    if len(picks) > 200:
        raise HTTPException(400, "Too many picks in one request (max 200)")

    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason
    if currentSeason is None:
        raise HTTPException(400, "No active season")

    seasonNum = currentSeason.seasonNumber
    schedule = currentSeason.schedule
    playoffRound = getattr(currentSeason, 'currentPlayoffRound', None)
    activeWeek = sm._getPickemWeek()

    from database.connection import get_session
    from database.repositories.pickem_repository import PickEmRepository
    session = get_session()
    saved = []
    skipped = []
    try:
        pickemRepo = PickEmRepository(session)
        for item in picks:
            w = item.get("week")
            gameIndex = item.get("gameIndex")
            pickedTeamId = item.get("pickedTeamId")
            if w is None or gameIndex is None or pickedTeamId is None:
                skipped.append({"week": w, "gameIndex": gameIndex, "reason": "missing fields"})
                continue

            # Resolve the live/scheduled game object for this slot+index.
            if playoffRound and w == activeWeek:
                displayGames = currentSeason.activeGames or currentSeason.completedWeekGames or []
                if gameIndex < 0 or gameIndex >= len(displayGames):
                    skipped.append({"week": w, "gameIndex": gameIndex, "reason": "invalid gameIndex"})
                    continue
                liveGame = displayGames[gameIndex]
            else:
                if not isinstance(w, int) or w < 1 or w > len(schedule):
                    skipped.append({"week": w, "gameIndex": gameIndex, "reason": "invalid week"})
                    continue
                scheduleGames = schedule[w - 1].get('games', [])
                if gameIndex < 0 or gameIndex >= len(scheduleGames):
                    skipped.append({"week": w, "gameIndex": gameIndex, "reason": "invalid gameIndex"})
                    continue
                game = scheduleGames[gameIndex]
                activeGames = currentSeason.activeGames if w == activeWeek else None
                liveGame = _liveGameFor(game, activeGames)

            rawStatus = getattr(liveGame, 'status', None)
            statusVal = rawStatus.value if hasattr(rawStatus, 'value') else None
            if not _pickemPickable(statusVal):
                skipped.append({"week": w, "gameIndex": gameIndex, "reason": "started"})
                continue

            homeTeamId = liveGame.homeTeam.id
            awayTeamId = liveGame.awayTeam.id
            if pickedTeamId not in (homeTeamId, awayTeamId):
                skipped.append({"week": w, "gameIndex": gameIndex, "reason": "invalid team"})
                continue

            pickedIsHome = (pickedTeamId == homeTeamId)
            # Pre-game by definition — anything started was skipped above.
            pointsMultiplier = PICKEM_QUARTER_MULTIPLIERS.get(0, 1.0)
            homeElo = getattr(liveGame.homeTeam, 'elo', 1500)
            awayElo = getattr(liveGame.awayTeam, 'elo', 1500)
            underdogMultiplier = calculateUnderdogMultiplier(homeElo, awayElo, pickedIsHome)

            pickemRepo.submitPick(
                user.id, seasonNum, w, gameIndex,
                homeTeamId, awayTeamId, pickedTeamId,
                pointsMultiplier=pointsMultiplier,
                underdogMultiplier=underdogMultiplier,
            )
            saved.append({"week": w, "gameIndex": gameIndex, "pickedTeamId": pickedTeamId})

        # Achievement hooks — run once for the whole batch, not per pick.
        if saved:
            from managers import achievementManager as _am
            from database.models import PickEmPick as _PickEmPick
            from sqlalchemy import func, distinct
            _am.onPickEmSubmitted(session, user.id, isAutoPick=False)
            manualWeeks = session.query(func.count(distinct(_PickEmPick.week))).filter(
                _PickEmPick.user_id == user.id,
                _PickEmPick.season == seasonNum,
                _PickEmPick.is_auto.is_(False),
            ).scalar() or 0
            for _key in ("dedicated_i", "dedicated_ii", "dedicated_iii", "dedicated_iv", "dedicated_v", "dedicated_vi"):
                _am.recordProgress(session, user.id, _key, absolute=manualWeeks, currentSeason=seasonNum)
            favTeamId = getattr(user, "favorite_team_id", None)
            if favTeamId:
                againstFav = session.query(func.count(_PickEmPick.id)).filter(
                    _PickEmPick.user_id == user.id,
                    _PickEmPick.season == seasonNum,
                    _PickEmPick.is_auto.is_(False),
                    ((_PickEmPick.home_team_id == favTeamId) | (_PickEmPick.away_team_id == favTeamId)),
                    _PickEmPick.picked_team_id != favTeamId,
                ).scalar() or 0
                if againstFav >= 5:
                    _am.unlockSecret(session, user.id, "cold_blooded")

        session.commit()
        return build_success_response({
            "saved": saved,
            "skipped": skipped,
            "savedCount": len(saved),
            "skippedCount": len(skipped),
        })
    except Exception as e:
        session.rollback()
        logger.error(f"Pick-em bulk submit error: {e}")
        raise HTTPException(500, "Failed to submit picks")
    finally:
        session.close()


@app.get("/api/fantasy/modifier-schedule")
def get_fantasy_modifier_schedule(response: Response):
    """The current calendar day's fantasy-modifier slate (all slots) with the
    active and 'next up' slots flagged, so users can plan cards/rosters ahead.
    Number-free, public. Empty during playoffs/offseason (no per-slot modifiers).
    """
    response.headers["Cache-Control"] = "public, max-age=15"
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason
    if currentSeason is None:
        return build_success_response({"season": 0, "day": None, "slots": []})
    week = sm._getPickemWeek()
    sched = sm.getDayModifierSchedule(week if isinstance(week, int) else 0)
    return build_success_response({"season": currentSeason.seasonNumber, **sched})


def _pickemActiveUserIds(session) -> set:
    """Users who count on the LIVE (current-season) pick'em board: logged in within
    SUPPORTER_ACTIVITY_WINDOW_DAYS, so long-departed accounts don't clutter it."""
    from datetime import datetime as _dt, timedelta as _td
    from constants import SUPPORTER_ACTIVITY_WINDOW_DAYS
    from database.models import User
    cutoff = _dt.utcnow() - _td(days=SUPPORTER_ACTIVITY_WINDOW_DAYS)
    return {r[0] for r in session.query(User.id).filter(
        User.last_login_at.isnot(None), User.last_login_at >= cutoff).all()}


@app.get("/api/pickem/leaderboard")
def get_pickem_leaderboard(season: Optional[int] = None):
    """Get pick-em leaderboard (season + current week)."""
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason
    if currentSeason is None:
        return build_success_response({"season": {"entries": []}, "week": {"week": 0, "entries": []}})

    seasonNum = season if season is not None else currentSeason.seasonNumber
    week = sm._getPickemWeek()

    from sqlalchemy import func
    from database.connection import get_session
    from database.repositories.pickem_repository import PickEmRepository
    from database.models import User, PickEmPick
    session = get_session()

    # For the weekly leaderboard: if games aren't active AND the current week
    # has no resolved picks, show the most recent completed week so results
    # don't disappear between weeks. (When games just finished but the week
    # hasn't advanced yet, the current week WILL have resolved picks.)
    weeklyWeek = week
    if currentSeason.activeGames is None and week > 1:
        currentWeekResolved = session.query(func.count(PickEmPick.id)).filter(
            PickEmPick.season == seasonNum,
            PickEmPick.week == week,
            PickEmPick.correct.isnot(None),
        ).scalar()
        if currentWeekResolved == 0:
            weeklyWeek = week - 1
    try:
        pickemRepo = PickEmRepository(session)

        def _buildEntries(rows):
            entries = []
            for rank, (userId, correctCount, totalPicks, totalPoints) in enumerate(rows, 1):
                dbUser = session.query(User).filter_by(id=userId).first()
                username = dbUser.username if dbUser and dbUser.username else f"User {userId}"
                accuracy = round(correctCount / totalPicks * 100, 1) if totalPicks > 0 else 0
                entries.append({
                    "rank": rank,
                    "userId": userId,
                    "username": username,
                    "correctCount": correctCount,
                    "totalPicks": totalPicks,
                    "totalPoints": totalPoints,
                    "accuracy": accuracy,
                })
            return entries

        seasonRows = pickemRepo.getSeasonLeaderboard(seasonNum)
        weekRows = pickemRepo.getWeekLeaderboard(seasonNum, weeklyWeek)

        # Prune clearly-inactive users from the LIVE (current-season) board: only users who
        # logged in within the activity window (SUPPORTER_ACTIVITY_WINDOW_DAYS) appear, so
        # long-departed accounts (incl. ones still accruing auto-picks before those were
        # gated) don't clutter the standings. Past-season boards are left intact — historical
        # standings shouldn't be rewritten by who happens to be active now.
        if seasonNum == currentSeason.seasonNumber:
            _activeIds = _pickemActiveUserIds(session)
            seasonRows = [r for r in seasonRows if r[0] in _activeIds]
            weekRows = [r for r in weekRows if r[0] in _activeIds]

        # Enrich season entries with Clairvoyant weeks
        seasonEntries = _buildEntries(seasonRows)
        for entry in seasonEntries:
            stats = pickemRepo.getUserSeasonStats(entry["userId"], seasonNum)
            entry["clairvoyantWeeks"] = stats["clairvoyantWeeks"]

        # Enrich weekly entries with allAuto flag — True iff every pick this
        # week was auto-picked. Drives an AUTO badge on the UI so users can
        # tell who actually showed up to set their picks.
        weekEntries = _buildEntries(weekRows)
        if weekEntries:
            autoRows = session.query(
                PickEmPick.user_id,
                func.min(PickEmPick.is_auto).label("min_auto"),
                func.max(PickEmPick.is_auto).label("max_auto"),
            ).filter(
                PickEmPick.season == seasonNum,
                PickEmPick.week == weeklyWeek,
            ).group_by(PickEmPick.user_id).all()
            autoFlagByUser = {r.user_id: bool(r.min_auto) for r in autoRows}
            for entry in weekEntries:
                entry["allAuto"] = autoFlagByUser.get(entry["userId"], False)

        return build_success_response({
            "season": {"entries": seasonEntries},
            "week": {"week": weeklyWeek, "entries": weekEntries},
        })
    finally:
        session.close()


@app.get("/api/pickem/history")
def get_pickem_history(user: _User = Depends(_getCurrentUser)):
    """Get user's full pick history for the current season."""
    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason
    if currentSeason is None:
        return build_success_response({"weeks": []})

    seasonNum = currentSeason.seasonNumber

    from database.connection import get_session
    from database.repositories.pickem_repository import PickEmRepository
    session = get_session()
    try:
        pickemRepo = PickEmRepository(session)
        allPicks = pickemRepo.getUserHistory(user.id, seasonNum)

        # Group by week
        weekMap = {}
        for pick in allPicks:
            if pick.week not in weekMap:
                weekMap[pick.week] = []
            weekMap[pick.week].append({
                "gameIndex": pick.game_index,
                "homeTeamId": pick.home_team_id,
                "awayTeamId": pick.away_team_id,
                "pickedTeamId": pick.picked_team_id,
                "correct": pick.correct,
                "pointsMultiplier": pick.points_multiplier,
                "pointsEarned": pick.points_earned,
            })

        weeks = []
        for w in sorted(weekMap.keys()):
            picks = weekMap[w]
            correctCount = sum(1 for p in picks if p["correct"] is True)
            totalResolved = sum(1 for p in picks if p["correct"] is not None)
            totalPoints = sum(p["pointsEarned"] or 0 for p in picks if p["correct"] is not None)
            weeks.append({
                "week": w,
                "picks": picks,
                "correct": correctCount,
                "total": totalResolved,
                "totalPoints": totalPoints,
                "clairvoyant": totalPoints >= 96,  # matches PICKEM_CLAIRVOYANT_THRESHOLD
            })

        return build_success_response({"weeks": weeks})
    finally:
        session.close()


# ============================================================================
# BOT API (Discord bot ↔ backend)
# ============================================================================

def _checkBotAuth(x_bot_key: str = Header(...)):
    """Authorize Discord bot via shared API key."""
    from config_manager import get_config
    expected = get_config().get("botApiKey", "")
    if not expected or x_bot_key != expected:
        raise HTTPException(status_code=403, detail="Invalid bot key")


class _BotLinkRequestBody(BaseModel):
    discordId: str
    username: str
    discordName: Optional[str] = None   # shown in the notification so the owner knows who asked

class _BotLinkBody(BaseModel):
    discordId: str
    username: str
    code: str

class _BotUnlinkBody(BaseModel):
    discordId: str

class _BotRemindersBody(BaseModel):
    discordId: str
    enabled: bool


# Pending /link codes, keyed (userId, discordId). Linking used to trust any username, so
# anyone could claim anyone's account. Now the code goes to the account's in-app
# notifications, which only the real owner can read. Kept in memory on purpose: codes
# live 10 minutes and a restart just means asking for a new one (single API process).
# Keyed per requester so a stranger asking for a code can't invalidate the owner's.
_LINK_CODE_TTL = 600
_LINK_CODE_COOLDOWN = 60          # per account, so the bell can't be spammed
_LINK_CODE_MAX_ATTEMPTS = 5
_LINK_CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'   # no 0/O or 1/I/L
_pendingLinkCodes: Dict[Tuple[int, str], Dict[str, Any]] = {}
_linkCodeLastIssued: Dict[int, float] = {}
_linkCodeLock = threading.Lock()


def _pruneLinkCodes(now: float) -> None:
    for key in [k for k, v in _pendingLinkCodes.items() if v['expires'] <= now]:
        del _pendingLinkCodes[key]
    for uid in [u for u, t in _linkCodeLastIssued.items() if now - t >= _LINK_CODE_COOLDOWN]:
        del _linkCodeLastIssued[uid]


def _findUserByUsername(session, username: str):
    """Case-insensitive exact match. Not ilike(): that treats % and _ as wildcards, so
    `/link %` would match whichever account came back first."""
    from database.models import User
    from sqlalchemy import func
    return session.query(User).filter(
        func.lower(User.username) == (username or '').strip().lower()).first()


@app.post("/api/bot/link/request")
def bot_link_request(body: _BotLinkRequestBody, _auth: None = Depends(_checkBotAuth)):
    """Step 1 of linking: send a one-time code to the account's in-app notifications."""
    from database.connection import get_session
    from database.repositories.notification_repository import NotificationRepository
    session = get_session()
    try:
        user = _findUserByUsername(session, body.username)
        if not user:
            raise HTTPException(404, "Username not found")
        if user.discord_id == body.discordId:
            raise HTTPException(409, f"You're already linked to {user.username}")

        now = time.time()
        with _linkCodeLock:
            _pruneLinkCodes(now)
            if user.id in _linkCodeLastIssued:
                raise HTTPException(429, "A code was just sent to that account. "
                                         "Wait a minute before asking for another.")
            code = ''.join(secrets.choice(_LINK_CODE_ALPHABET) for _ in range(6))
            _pendingLinkCodes[(user.id, body.discordId)] = {
                'code': code, 'expires': now + _LINK_CODE_TTL, 'attempts': 0}
            _linkCodeLastIssued[user.id] = now

        who = f"Discord user {body.discordName[:40]}" if body.discordName else "A Discord user"
        NotificationRepository(session).create(
            user.id, 'discord_link', f"Discord link code: {code}",
            f"{who} asked to link to your account. If that was you, run "
            f"/link username:{user.username} code:{code} in Discord within 10 minutes. "
            f"If it wasn't you, ignore this.")
        session.commit()
        return build_success_response({"username": user.username})
    finally:
        session.close()


@app.post("/api/bot/link")
def bot_link_user(body: _BotLinkBody, _auth: None = Depends(_checkBotAuth)):
    """Step 2 of linking: check the code from /api/bot/link/request, then link."""
    from database.connection import get_session
    from database.models import User
    session = get_session()
    try:
        user = _findUserByUsername(session, body.username)
        if not user:
            raise HTTPException(404, "Username not found")

        key = (user.id, body.discordId)
        with _linkCodeLock:
            _pruneLinkCodes(time.time())
            pending = _pendingLinkCodes.get(key)
            if not pending:
                raise HTTPException(400, "No code pending (or it expired). "
                                         "Run /link without a code to get a new one.")
            given = (body.code or '').strip().upper().encode()
            if not secrets.compare_digest(given, pending['code'].encode()):
                pending['attempts'] += 1
                if pending['attempts'] >= _LINK_CODE_MAX_ATTEMPTS:
                    del _pendingLinkCodes[key]
                    raise HTTPException(400, "Too many wrong codes. "
                                             "Run /link without a code to get a new one.")
                raise HTTPException(400, "That code doesn't match. Check your notifications and try again.")
            del _pendingLinkCodes[key]

        # Clear discord_id from any other user that has it (re-link)
        existing = session.query(User).filter(User.discord_id == body.discordId).first()
        if existing and existing.id != user.id:
            existing.discord_id = None
            existing.discord_dm_reminders = False

        user.discord_id = body.discordId
        session.commit()
        return build_success_response({"username": user.username})
    finally:
        session.close()


@app.delete("/api/bot/link")
def bot_unlink_user(body: _BotUnlinkBody, _auth: None = Depends(_checkBotAuth)):
    """Unlink a Discord user from their Floosball account."""
    from database.connection import get_session
    from database.models import User
    session = get_session()
    try:
        user = session.query(User).filter(User.discord_id == body.discordId).first()
        if user:
            user.discord_id = None
            user.discord_dm_reminders = False
            session.commit()
        return build_success_response({"unlinked": True})
    finally:
        session.close()


@app.post("/api/bot/reminders")
def bot_set_reminders(body: _BotRemindersBody, _auth: None = Depends(_checkBotAuth)):
    """Toggle DM reminders for a linked Discord user."""
    from database.connection import get_session
    from database.models import User
    session = get_session()
    try:
        user = session.query(User).filter(User.discord_id == body.discordId).first()
        if not user:
            raise HTTPException(404, "Account not linked — use /link first")
        user.discord_dm_reminders = body.enabled
        session.commit()
        return build_success_response({"enabled": body.enabled})
    finally:
        session.close()


@app.get("/api/bot/favorite-teams")
def bot_get_favorite_teams(discordId: Optional[str] = Query(None), _auth: None = Depends(_checkBotAuth)):
    """Linked Discord users and their favorite team, for syncing Discord team roles.

    Every linked user is listed; one without a favorite team has team None. A pending
    (next-season) switch isn't the favorite yet, so it isn't reported until promoted.
    discordId narrows the list to that user (empty if they aren't linked)."""
    from database.connection import get_session
    from database.models import User, Team
    session = get_session()
    try:
        q = session.query(User.discord_id, Team.id, Team.name, Team.city).outerjoin(
            Team, User.favorite_team_id == Team.id
        ).filter(User.discord_id.isnot(None))
        if discordId:
            q = q.filter(User.discord_id == discordId)
        return build_success_response([
            {"discordId": did, "team": {"id": tid, "name": name, "city": city} if tid else None}
            for did, tid, name, city in q.all()
        ])
    finally:
        session.close()


@app.get("/api/bot/unsubmitted")
def bot_get_unsubmitted(_auth: None = Depends(_checkBotAuth)):
    """Get Discord IDs of users who opted into reminders but haven't equipped a lineup,
    made picks, or featured any cards in this season's Showcase."""
    from database.connection import get_session
    from database.models import User, PickEmPick, ShowcaseSlot, EquippedCard, UserCard, CardTemplate, FantasyRoster
    from sqlalchemy import func

    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    sm = floosball_app.seasonManager
    currentSeason = sm.currentSeason
    if currentSeason is None:
        return build_success_response({"rosterMissing": [], "picksMissing": [], "showcaseMissing": [],
                                       "week": 0, "nextGameStart": None})

    seasonNum = currentSeason.seasonNumber
    pickemWeek = sm._getPickemWeek()

    session = get_session()
    try:
        # All users with reminders enabled
        reminderUsers = session.query(User).filter(
            User.discord_dm_reminders == True,
            User.discord_id.isnot(None),
        ).all()

        if not reminderUsers:
            return build_success_response({"rosterMissing": [], "picksMissing": [], "showcaseMissing": [],
                                           "week": pickemWeek, "nextGameStart": None})

        userIds = [u.id for u in reminderUsers]
        discordMap = {u.id: u.discord_id for u in reminderUsers}

        # Users without a lineup this week. Fusion: the lineup IS the equipped cards, and
        # the game-start lock needs them to fill ROSTER_MIN_PLAYERS slots. This week's rows
        # often don't exist yet (the lock carries the latest earlier week forward), so a
        # user with none is judged on that week instead, minus the cards the carry skips.
        from constants import ROSTER_MIN_PLAYERS
        equipWeek = currentSeason.currentWeek if isinstance(currentSeason.currentWeek, int) else 0
        latestWeek, slotsByUser = {}, {}
        rows = session.query(
            EquippedCard.user_id, EquippedCard.week, EquippedCard.slot_number,
            UserCard.vaulted, CardTemplate.season_created,
        ).join(UserCard, EquippedCard.user_card_id == UserCard.id
        ).join(CardTemplate, UserCard.card_template_id == CardTemplate.id
        ).filter(
            EquippedCard.season == seasonNum,
            EquippedCard.week <= equipWeek,
            EquippedCard.user_id.in_(userIds),
        ).order_by(EquippedCard.week.desc()).all()
        # Weeks before a user's last explicit lineup set don't carry (they emptied it).
        lastSetWeek = dict(session.query(FantasyRoster.user_id, FantasyRoster.last_equipped_set_week).filter(
            FantasyRoster.season == seasonNum, FantasyRoster.user_id.in_(userIds)).all())
        for uid, week, slotNum, vaulted, cardSeason in rows:
            if week < (lastSetWeek.get(uid) or 0):
                continue
            if latestWeek.setdefault(uid, week) != week:
                continue
            if week < equipWeek and (vaulted or cardSeason != seasonNum):
                continue
            slotsByUser.setdefault(uid, set()).add(slotNum)
        rosterMissing = [discordMap[uid] for uid in userIds
                         if len(slotsByUser.get(uid, ())) < ROSTER_MIN_PLAYERS]

        # Users missing picks for this week
        pickedUserIds = set(
            uid for (uid,) in session.query(func.distinct(PickEmPick.user_id)).filter(
                PickEmPick.season == seasonNum,
                PickEmPick.week == pickemWeek,
                PickEmPick.user_id.in_(userIds),
            ).all()
        )
        picksMissing = [discordMap[uid] for uid in userIds if uid not in pickedUserIds]

        # Users with nothing featured in this season's Showcase. It starts empty every
        # season, so this includes users with no vaulted cards yet (they'd need to vault one).
        showcasedUserIds = set(
            uid for (uid,) in session.query(func.distinct(ShowcaseSlot.user_id)).filter(
                ShowcaseSlot.season == seasonNum,
                ShowcaseSlot.user_id.in_(userIds),
            ).all()
        )
        showcaseMissing = [discordMap[uid] for uid in userIds if uid not in showcasedUserIds]

        # Next game start time
        nextGameStart = None
        schedule = currentSeason.schedule
        currentWeek = currentSeason.currentWeek
        if schedule and currentWeek and isinstance(currentWeek, int):
            weekIdx = currentWeek - 1
            if 0 <= weekIdx < len(schedule):
                weekEntry = schedule[weekIdx]
                startTime = weekEntry.get('startTime') if isinstance(weekEntry, dict) else None
                if startTime:
                    nextGameStart = startTime.isoformat() + 'Z' if hasattr(startTime, 'isoformat') else str(startTime)

        return build_success_response({
            "rosterMissing": rosterMissing,
            "picksMissing": picksMissing,
            "showcaseMissing": showcaseMissing,
            "week": pickemWeek,
            "nextGameStart": nextGameStart,
        })
    finally:
        session.close()


@app.get("/api/bot/unvoted")
def bot_get_unvoted(_auth: None = Depends(_checkBotAuth)):
    """Open votes and, for users with DM reminders on, which of them each hasn't cast.

    Covers the rule vote (one window per game day, closing at that day's kickoff), the
    MVP ballot, the Hall of Fame ballot and each open trade approval vote (kind 'trade',
    with its `closeKind`). HoF is approval voting, so approving any one
    player counts as voted. Returns {votes: [{key, kind, label, closesAt}],
    missing: {discordId: [key, ...]}}; a vote's key changes with each window, so the
    bot can tell a new vote from one it already announced."""
    from database.connection import get_session
    from database.models import User, RuleVote, AwardVote
    from database.repositories.rule_vote_repository import RuleVoteRepository
    from database.repositories.award_repository import HofBallotRepository

    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    season, mvpOpen, hofOpen = _awardWindows()

    session = get_session()
    try:
        reminderUsers = session.query(User).filter(
            User.discord_dm_reminders == True,
            User.discord_id.isnot(None),
        ).all()
        userIds = [u.id for u in reminderUsers]
        discordMap = {u.id: u.discord_id for u in reminderUsers}

        votes, voters = [], {}
        window = _openRuleVote(RuleVoteRepository(session), season, session) if season else None
        if _isVotingOpen(window):
            key = f"rule:{window.id}"
            core = _coreDisplayName(window.core)
            label = "the rule revert vote" if window.kind == "revert" else "the rule change vote"
            votes.append({"key": key, "kind": "rule",
                          "label": f"{label} ({core})" if core else label,
                          "closesAt": window.closes_at.isoformat() + "Z" if window.closes_at else None})
            voters[key] = {uid for (uid,) in session.query(RuleVote.user_id).filter(
                RuleVote.window_id == window.id, RuleVote.user_id.in_(userIds)).distinct()}
        if hofOpen and not HofBallotRepository(session).getActive():
            hofOpen = False  # nobody qualified this year: nothing to vote on
        for awardType, isOpen, label in (("mvp", mvpOpen, "the MVP ballot"),
                                         ("hof", hofOpen, "the Hall of Fame ballot")):
            if not isOpen:
                continue
            key = f"{awardType}:{season}"
            votes.append({"key": key, "kind": awardType, "label": label, "closesAt": None})
            voters[key] = {uid for (uid,) in session.query(AwardVote.user_id).filter(
                AwardVote.season == season, AwardVote.award_type == awardType,
                AwardVote.user_id.in_(userIds)).distinct()}

        # Trade approval votes, one per open trade (managers/tradeVotes.py).
        if not _tradesHidden():
            from database.models import TradeProposal, TradeVote
            tm = floosball_app.teamManager
            names = {getattr(t, 'id', None): t.name for t in (getattr(tm, 'teams', None) or [])}
            for p in session.query(TradeProposal).filter(TradeProposal.status == 'open').all():
                key = f"trade:{p.id}"
                votes.append({"key": key, "kind": "trade",
                              "label": f"the {names.get(p.team_a_id, '?')} and "
                                       f"{names.get(p.team_b_id, '?')} trade",
                              "closesAt": _utcIso(p.closes_at),
                              "closeKind": p.close_kind})
                voters[key] = {uid for (uid,) in session.query(TradeVote.user_id).filter(
                    TradeVote.proposal_id == p.id, TradeVote.user_id.in_(userIds))}

        missing = {}
        for uid in userIds:
            keys = [v["key"] for v in votes if uid not in voters[v["key"]]]
            if keys:
                missing[discordMap[uid]] = keys
        return build_success_response({"votes": votes, "missing": missing})
    finally:
        session.close()


_SLOT_BY_ORDINAL = {1: "QB", 2: "RB", 3: "WR1", 4: "WR2", 5: "TE", 6: "K", 7: "FLEX"}


@app.get("/api/bot/lineup")
def bot_get_lineup(discordId: str = Query(...), _auth: None = Depends(_checkBotAuth)):
    """A linked Discord user's fantasy lineup: their equipped cards (fusion), one per slot.

    Shows what the site's lineup shows. This week's cards are often not written yet (the
    site's GET and the game-start lock carry the latest earlier week forward), so with
    none for this week the latest earlier week is shown, minus the cards a carry skips
    (vaulted, or from another season). An explicit "unequip everything" this week stays
    empty, as on the site."""
    from database.connection import get_session
    from database.models import User, FantasyRoster, EquippedCard

    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    sm = floosball_app.seasonManager
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else None
    week = sm.currentSeason.currentWeek if sm and sm.currentSeason else None
    week = week if isinstance(week, int) and week > 0 else None

    session = get_session()
    try:
        user = session.query(User).filter(User.discord_id == discordId).first()
        if not user:
            raise HTTPException(404, "Account not linked — use /link first")

        empty = {"username": user.username, "season": season, "week": week,
                 "locked": False, "slots": []}
        if season is None:
            return build_success_response(empty)

        q = session.query(EquippedCard).filter(EquippedCard.user_id == user.id, EquippedCard.season == season)
        if week is not None:
            q = q.filter(EquippedCard.week <= week)
        latest = q.order_by(EquippedCard.week.desc()).first()
        if latest is None:
            return build_success_response(empty)

        carried = week is not None and latest.week < week
        if carried:
            # Emptied on purpose at or after the week we'd carry from: nothing is carried.
            roster = session.query(FantasyRoster).filter_by(user_id=user.id, season=season).first()
            lastSet = roster.last_equipped_set_week if roster else None
            if lastSet is not None and latest.week < lastSet <= week:
                return build_success_response(empty)

        rows = q.filter(EquippedCard.week == latest.week).all()
        slots = []
        for eq in rows:
            card = eq.user_card
            template = card.card_template
            if carried and (card.vaulted or template.season_created != season):
                continue
            # Name and team from the live player (trades move them); the card's snapshot otherwise.
            player = floosball_app.playerManager.getPlayerById(template.player_id)
            team = getattr(player, 'team', None) if player else None
            if not hasattr(team, 'name'):
                team = template.team
            effect = template.effect_config or {}
            slots.append({
                "slot": eq.slot or _SLOT_BY_ORDINAL.get(eq.slot_number, ""),
                "slotNumber": eq.slot_number,
                "playerName": getattr(player, 'name', None) or template.player_name,
                "teamName": getattr(team, 'name', '') if team else '',
                "teamAbbr": getattr(team, 'abbr', '') if team else '',
                "effectName": effect.get("displayName") or "No effect",
                "effectDetail": effect.get("detail") or effect.get("tagline") or "",
                "edition": template.edition,
                "streakCount": eq.streak_count or 0,
            })
        slots.sort(key=lambda x: x["slotNumber"])

        return build_success_response({
            **empty,
            "week": week if week is not None else latest.week,
            "locked": not carried and any(eq.locked for eq in rows),
            "slots": slots,
        })
    finally:
        session.close()


@app.get("/api/bot/profile")
def bot_get_profile(discordId: str = Query(...), _auth: None = Depends(_checkBotAuth)):
    """A linked Discord user's season at a glance, for /me: favorite team, Floobits,
    fantasy and pick'em rank, Showcase, cards, Supporter tier, achievements.

    Ranks match the site's boards (the fantasy snapshot, the pick'em board's activity
    filter, the Showcase leaderboard). A section is null when the user isn't on that
    board (yet). Read-only: nothing here writes (unlike GET /api/achievements)."""
    from database.connection import get_session
    from database.models import User, UserCurrency, UserCard
    from database.repositories.pickem_repository import PickEmRepository
    from managers import achievementManager
    from managers.supporterManager import loyaltyTier
    from constants import SHOWCASE_SLOTS
    from sqlalchemy import func

    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")
    season = _getCurrentSeasonNumber()

    session = get_session()
    try:
        user = session.query(User).filter(User.discord_id == discordId).first()
        if not user:
            raise HTTPException(404, "Account not linked — use /link first")

        def teamInfo(teamId):
            team = session.get(_Team, teamId) if teamId else None
            return {"name": team.name, "abbr": team.abbr} if team else None

        currency = session.query(UserCurrency).filter_by(user_id=user.id).first()
        owned = session.query(func.count(UserCard.id)).filter(UserCard.user_id == user.id).scalar() or 0
        vaulted = session.query(func.count(UserCard.id)).filter(
            UserCard.user_id == user.id, UserCard.vaulted == True).scalar() or 0
        _, tierLabel = loyaltyTier(int(user.supporter_weeks or 0))
        achievements = achievementManager.getUserAchievements(session, user.id, season or 0)

        profile = {
            "username": user.username,
            "memberSince": user.created_at.isoformat() + "Z" if user.created_at else None,
            "season": season,
            "favoriteTeam": teamInfo(user.favorite_team_id),
            "pendingTeam": teamInfo(user.pending_favorite_team_id),
            "floobits": int(currency.balance) if currency else 0,
            "cards": {"owned": owned, "vaulted": vaulted},
            "supporter": {"tier": tierLabel, "weeks": int(user.supporter_weeks or 0),
                          "unclaimed": int(user.supporter_unclaimed or 0)},
            "achievements": {"completed": sum(1 for a in achievements if a.get("completedAt")),
                             "total": len(achievements)},
            "fantasy": None, "pickem": None, "showcase": None,
        }
        if season is None:
            return build_success_response(profile)

        # Fantasy: the same snapshot the site's leaderboard and header ticker read.
        entries = floosball_app.fantasyTracker.getSnapshot().get("entries", [])
        mine = next((e for e in entries if e.get("userId") == user.id), None)
        if mine:
            profile["fantasy"] = {
                "rank": mine.get("rank"), "of": len(entries),
                "seasonPoints": round(mine.get("seasonTotal", 0), 1),
                "weekPoints": round(mine.get("weekTotal", 0), 1) if _isRegularSeason() else None,
            }

        # Pick'em: the live board, with its activity filter, so the rank matches the site.
        active = _pickemActiveUserIds(session)
        board = [r for r in PickEmRepository(session).getSeasonLeaderboard(season) if r[0] in active]
        for rank, (uid, correct, total, points) in enumerate(board, start=1):
            if uid == user.id:
                profile["pickem"] = {"rank": rank, "of": len(board), "points": points,
                                     "correct": correct, "total": total,
                                     "accuracy": round(correct / total * 100, 1) if total else 0}
                break

        standings = _showcaseStandings(session, season)
        mineSc = next((r for r in standings if r["userId"] == user.id), None)
        profile["showcase"] = {
            "featured": mineSc["cardCount"] if mineSc else 0, "slots": SHOWCASE_SLOTS,
            "grade": mineSc["grade"] if mineSc else None,
            "weeklyDividend": mineSc["weeklyDividend"] if mineSc else 0,
            "rank": mineSc["rank"] if mineSc else None, "of": len(standings),
        }
        return build_success_response(profile)
    finally:
        session.close()


class _BotNameBody(BaseModel):
    discordId: str
    name: str


@app.post("/api/bot/names")
def bot_submit_name(body: _BotNameBody, _auth: None = Depends(_checkBotAuth)):
    """Suggest a player name from Discord. Goes to the admin review queue, NOT the pool.

    Only Discord-linked users may submit, so every suggestion is attributable. The name
    is checked against live players/coaches, the existing pool, and prior submissions up
    front, so an obviously-doomed name is rejected at submit time with a useful message
    rather than sitting in the queue to be rejected by hand later.
    """
    from database.connection import get_session
    from database.models import User, NameSubmission, UnusedName
    from constants import (NAME_SUBMISSION_PENDING_CAP, NAME_SUBMISSION_MIN_LENGTH,
                           NAME_SUBMISSION_MAX_LENGTH)

    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    name = ' '.join((body.name or '').split())   # trim + collapse inner whitespace
    if len(name) < NAME_SUBMISSION_MIN_LENGTH or len(name) > NAME_SUBMISSION_MAX_LENGTH:
        raise HTTPException(400, f"Name must be {NAME_SUBMISSION_MIN_LENGTH}-"
                                 f"{NAME_SUBMISSION_MAX_LENGTH} characters")
    if not any(c.isalpha() for c in name):
        raise HTTPException(400, "Name must contain letters")

    session = get_session()
    try:
        user = session.query(User).filter(User.discord_id == body.discordId).first()
        if not user:
            raise HTTPException(404, "Account not linked — use /link first")

        existing = session.query(NameSubmission).filter(
            NameSubmission.name.ilike(name)).first()
        if existing:
            if existing.status == 'pending':
                raise HTTPException(409, f"'{name}' has already been suggested and is waiting for review")
            if existing.status == 'approved':
                raise HTTPException(409, f"'{name}' was already approved and is in the pool")
            raise HTTPException(409, f"'{name}' was already reviewed and turned down")

        pm = floosball_app.playerManager
        if hasattr(pm, 'isNameInUse') and pm.isNameInUse(name):
            raise HTTPException(409, f"'{name}' already belongs to someone in the league")
        if session.query(UnusedName).filter(UnusedName.name.ilike(name)).first():
            raise HTTPException(409, f"'{name}' is already in the name pool")

        pending = session.query(NameSubmission).filter(
            NameSubmission.user_id == user.id,
            NameSubmission.status == 'pending').count()
        if pending >= NAME_SUBMISSION_PENDING_CAP:
            raise HTTPException(429, f"You have {pending} suggestions awaiting review "
                                     f"(limit {NAME_SUBMISSION_PENDING_CAP}). Wait for those "
                                     f"to be reviewed before sending more.")

        session.add(NameSubmission(name=name, status='pending', discord_id=body.discordId,
                                   user_id=user.id, submitted_username=user.username))
        session.commit()
        return build_success_response({"name": name, "status": "pending", "pending": pending + 1},
                                      message="Suggestion received")
    finally:
        session.close()


@app.get("/api/admin/names/submissions")
async def admin_list_name_submissions(status: str = Query('pending'),
                                      _auth: None = Depends(_checkAdminAuth)):
    """Discord-suggested names for review. `status` is pending / approved / rejected / all."""
    from database.connection import get_session
    from database.models import NameSubmission
    session = get_session()
    try:
        q = session.query(NameSubmission)
        if status and status != 'all':
            q = q.filter(NameSubmission.status == status)
        rows = q.order_by(NameSubmission.created_at.desc()).limit(500).all()
        # A pending suggestion shows the names it reads close to, so approving it gets
        # the same look a typed name gets in the add box.
        pendingRows = [r for r in rows if r.status == 'pending']
        similarById = {}
        if pendingRows and floosball_app is not None:
            from name_similarity import NameIndex
            pm = floosball_app.playerManager
            index = NameIndex(_leagueNames(pm, includeSuggested=True))
            for r in pendingRows:
                similarById[r.id] = [m for m in index.similarTo(r.name)
                                     if not (m['source'] == 'suggested' and m['name'] == r.name)]
        counts = {}
        for st in ('pending', 'approved', 'rejected'):
            counts[st] = session.query(NameSubmission).filter(
                NameSubmission.status == st).count()
        return {
            "submissions": [{
                "id": r.id,
                "name": r.name,
                "status": r.status,
                "submittedBy": r.submitted_username,
                "discordId": r.discord_id,
                "createdAt": r.created_at.isoformat() if r.created_at else None,
                "reviewedAt": r.reviewed_at.isoformat() if r.reviewed_at else None,
                "similar": similarById.get(r.id, []),
            } for r in rows],
            "counts": counts,
        }
    finally:
        session.close()


# ⚠️ How a hand-written row is told apart from a system-published one.
#
# `event_type` is stamped with this on everything the admin portal writes, and nothing
# else ever uses the value. It matters because posting AS A CORE produces a row in the
# `cores` category that is otherwise identical in shape to the thousands the sim writes
# itself — without a marker, the management list would offer an admin a delete button for
# the Cores' own chatter, and "only announcements" would stop being enforceable the moment
# the first Core post existed.
ADMIN_POST_EVENT_TYPE = 'admin_post'


def _isHandWritten():
    """SQLAlchemy filter for rows written from the admin portal."""
    from database.models import LeagueNewsItem
    return LeagueNewsItem.event_type == ADMIN_POST_EVENT_TYPE


def _rowIsHandWritten(row) -> bool:
    return getattr(row, 'event_type', None) == ADMIN_POST_EVENT_TYPE


_ANNOUNCEMENT_CORES = {'cassian', 'pyre', 'aris', 'halverson', 'vera'}

# Turns allowed in a hand-written Cores conversation. The sim's own exchanges run 2-4 and
# the feed folds them into ONE entry, so a longer one stops reading as an exchange and
# starts reading as a monologue in several voices. `front_page.META_ROW_FETCH` is also
# sized around whole exchanges landing intact.
ADMIN_CONVERSATION_MAX_TURNS = 6


def _announcementVoice(postAs: str, icon: str, teamId):
    """Resolve who a hand-written item is FROM → (category, teamId, core, displayName).

    Two genuinely different things, which is why this returns a category:

      * A LEAGUE announcement is category `announcement` — a written notice, rendered
        as one, with an optional crest or the league mark beside it.
      * Posting AS A CORE is category `cores`. It is not an announcement wearing a Core's
        icon; it is a line in that Core's voice, and the feed already knows how to render
        those — the display name is folded into the text ("Vera: ..."), the row takes the
        Core's own color, and it threads with the sim's own Cores lines. Borrowing the
        icon alone would have looked right and read wrong.

    ⚠️ The league MARK (as opposed to a league announcement's default dot) rides in the
    `core` column as the sentinel 'league'. That column means "who is speaking", which the
    league legitimately is, and the alternative was a migration for one bit. Decoded here
    and in LeagueNews.tsx, nowhere else. A fourth icon source should get a real column.
    """
    import league_news
    postAs = (postAs or 'league').strip().lower()
    if postAs in _ANNOUNCEMENT_CORES:
        return 'cores', None, postAs, postAs.capitalize()
    if postAs not in ('league', '', 'none'):
        raise HTTPException(400, f"Cannot post as '{postAs}'")
    teamId, core, display = _announcementIcon(icon, teamId)
    return league_news.ANNOUNCEMENT, teamId, core, display


def _announcementIcon(icon: str, teamId):
    """Resolve an announcement's icon choice to (teamId, core, coreDisplayName).

    ⚠️ The league mark rides in the `core` column as the sentinel 'league'. That column
    means "who is speaking", which the league legitimately is, and the alternative was a
    migration for one bit of information. Decoded here and in LeagueNews.tsx, nowhere
    else. If a fourth icon source ever appears, give it a real column — two sentinels is
    where this stops being defensible.
    """
    icon = (icon or 'none').strip().lower()
    if icon == 'league':
        return None, 'league', 'The League'
    if icon in _ANNOUNCEMENT_CORES:
        return None, icon, icon.capitalize()
    if icon == 'team':
        if teamId is None:
            raise HTTPException(400, "Pick a team, or choose a different icon")
        return teamId, None, None
    if icon != 'none':
        raise HTTPException(400, f"Unknown icon '{icon}'")
    return None, None, None


@app.post("/api/admin/league-news")
async def admin_post_league_news(payload: Dict[str, Any],
                                 _auth: None = Depends(_checkAdminAuth)):
    """Publish a hand-written item to the league news feed.

    Every other item in that feed is published BY a system AT the moment its event
    happened. This is the one with a human author, which is why it gets its own
    category (`announcement`) rather than borrowing one: a reader should be able to
    tell a written notice from a reported result, and downstream the category is what
    exempts it from the per-category caps that would otherwise drop it.

    Season and week are stamped from the sim rather than accepted from the caller —
    the feed is ordered by publication time and a wrong week would misfile the item
    against every other row around it.
    """
    import league_news
    from database.connection import get_session

    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    # Headline, then optional prose beneath it.
    #
    # ⚠️ league_news.py's own rule is "every headline is ONE templated clause, no
    # second sentence" — but that rule is about AUTOMATED copy, and says so: nothing
    # in the sim writes at that level and an automated version never would. A
    # hand-written announcement is exactly the case it excludes, so it gets both.
    text = str(payload.get("headline") or payload.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "An announcement needs a headline")
    if len(text) > 160:
        raise HTTPException(400, "Keep the headline under 160 characters — it sits on one line in the feed")

    body = str(payload.get("body") or "").strip() or None
    if body and len(body) > 1200:
        raise HTTPException(400, "Body is limited to 1200 characters")

    # Who the row is FROM: a club's crest, the league mark, or one of the Cores.
    teamId = payload.get("teamId")
    try:
        teamId = int(teamId) if teamId not in (None, "", "null") else None
    except (TypeError, ValueError):
        raise HTTPException(400, "teamId must be a number")
    category, teamId, core, coreDisplayName = _announcementVoice(
        payload.get("postAs"), payload.get("icon"), teamId)

    sm = floosball_app.seasonManager if floosball_app else None
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    week = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0

    session = get_session()
    try:
        league_news.publish(
            session,
            season=season,
            week=week,
            category=category,
            eventType=ADMIN_POST_EVENT_TYPE,
            text=text,
            body=body,
            teamId=teamId,
            core=core,
            coreDisplayName=coreDisplayName,
            pinned=bool(payload.get("pinned")),
            # Above anything a game can produce, so a posted notice takes the lead
            # slot it was written to occupy. `LEAD_WITHOUT_STATS` covers the
            # announcement category, so it can lead with no stat strip.
            leadWeight=float(payload.get("leadWeight") or 100.0),
        )
        return build_success_response({"published": True, "season": season, "week": week},
                                      message="Posted to the league news")
    finally:
        session.close()


@app.post("/api/admin/league-news/conversation")
async def admin_post_cores_conversation(payload: Dict[str, Any],
                                        _auth: None = Depends(_checkAdminAuth)):
    """Publish a hand-written CORES CONVERSATION — several turns, one exchange.

    The single-line endpoint above can already post AS a Core, but one line is a remark,
    not a conversation. The sim publishes its own exchanges as one row per turn sharing an
    `exchangeId`, which `front_page._groupExchanges` folds back into a single feed entry
    with its turns in spoken order; this writes exactly that shape, so an authored exchange
    is indistinguishable downstream from one the Cores had themselves. That is the point —
    it should thread, render in each Core's own color, and count as one row against the
    caps, all of which the feed already does.

    ⚠️ TURNS ARE PUBLISHED IN ORDER AND `turnIndex` IS THEIR POSITION, not the row id.
    Rows come back newest-first, so a reader without the index sees the reply above the
    line it answers.

    ⚠️ PINNING APPLIES TO EVERY TURN, not just the first. Pinned rows are fetched OUTSIDE
    the newest-N window, so pinning one turn of an old exchange would re-surface that turn
    alone and render the conversation as a single stray line.
    """
    import uuid as _uuid
    import league_news
    from database.connection import get_session

    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    rawTurns = payload.get("turns")
    if not isinstance(rawTurns, list) or not rawTurns:
        raise HTTPException(400, "A conversation needs at least one turn")
    if len(rawTurns) > ADMIN_CONVERSATION_MAX_TURNS:
        raise HTTPException(
            400, f"Keep it to {ADMIN_CONVERSATION_MAX_TURNS} turns — the feed folds an "
                 f"exchange into one entry and a longer one stops reading as a exchange")

    turns = []
    for index, raw in enumerate(rawTurns):
        if not isinstance(raw, dict):
            raise HTTPException(400, f"Turn {index + 1} is malformed")
        core = str(raw.get("core") or "").strip().lower()
        if core not in _ANNOUNCEMENT_CORES:
            raise HTTPException(
                400, f"Turn {index + 1}: '{core}' is not one of the Cores "
                     f"({', '.join(sorted(_ANNOUNCEMENT_CORES))})")
        text = str(raw.get("text") or "").strip()
        if not text:
            raise HTTPException(400, f"Turn {index + 1} has no line")
        if len(text) > 160:
            raise HTTPException(
                400, f"Turn {index + 1}: keep a line under 160 characters — each turn sits "
                     f"on one line in the feed")
        turns.append((core, text))

    sm = floosball_app.seasonManager if floosball_app else None
    season = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    week = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0

    pinned = bool(payload.get("pinned"))
    # Cores lines are in `NEVER_LEAD` — they are voice, not report — and `pinned` is the
    # one thing that outranks it. So "make this the headline" IS pinning, and the flag is
    # defaulted on rather than made the caller's problem.
    if "pinned" not in payload:
        pinned = True
    leadWeight = float(payload.get("leadWeight") or 100.0)

    exchangeId = f"admin-{_uuid.uuid4().hex[:12]}"
    session = get_session()
    try:
        for index, (core, text) in enumerate(turns):
            league_news.publish(
                session,
                season=season,
                week=week,
                category='cores',
                eventType=ADMIN_POST_EVENT_TYPE,
                text=text,
                core=core,
                coreDisplayName=core.capitalize(),
                exchangeId=exchangeId,
                turnIndex=index,
                turnCount=len(turns),
                pinned=pinned,
                leadWeight=leadWeight,
            )
        return build_success_response(
            {"published": True, "exchangeId": exchangeId, "turns": len(turns),
             "pinned": pinned, "season": season, "week": week},
            message="Posted a Cores conversation")
    finally:
        session.close()


@app.get("/api/admin/games/{game_id}/rules")
async def admin_game_chaos_rules(game_id: int, _auth: None = Depends(_checkAdminAuth)):
    """What ruleset a game was actually played under.

    ⚠️ ADMIN-ONLY ON PURPOSE. Chaos rules are hidden from players by design — a Criticality
    game is meant to feel wrong without announcing why — but they were hidden from everyone,
    including whoever has to explain a strange play afterwards. A punt on 5th and goal from
    the 5 could not be judged, because the league's ruleset has four downs and that game
    plainly had five, and nothing recorded what it had been playing under.

    Returns the DIFF from the league's rules, which is the whole question, plus the league
    ruleset for context. `chaos` is null for an ordinary game.
    """
    import json as _json
    from database.connection import get_session
    from database.models import Game

    session = get_session()
    try:
        row = session.query(Game).filter(Game.id == game_id).first()
        if row is None:
            raise HTTPException(404, f"No game {game_id}")
        chaos = None
        raw = getattr(row, 'chaos_rules', None)
        if raw:
            try:
                chaos = _json.loads(raw)
            except Exception:
                chaos = None
        league = None
        try:
            sm = floosball_app.seasonManager if floosball_app else None
            rules = sm.currentSeason.gameRules if sm and sm.currentSeason else None
            if rules is not None:
                from constants import RULE_VOTE_CANDIDATES
                league = {f: getattr(rules, f, None) for f in RULE_VOTE_CANDIDATES}
        except Exception:
            pass
        return build_success_response({
            "gameId": game_id,
            "wasChaos": bool(chaos),
            "chaos": chaos,
            "leagueRules": league,
        })
    finally:
        session.close()


@app.get("/api/admin/league-news")
async def admin_list_league_news(limit: int = 25, _auth: None = Depends(_checkAdminAuth)):
    """Announcements posted so far, newest first, with their pin state.

    Announcements ONLY. The feed carries thousands of system-published rows and none of
    them are editable — listing them here would offer an admin a delete button for a
    clinch, which is a rewrite of history rather than a correction of their own copy.
    """
    from database.connection import get_session
    from database.models import LeagueNewsItem
    import league_news

    session = get_session()
    try:
        # ⚠️ Hand-written CORES rows are listed too — an admin posting as a Core must
        # be able to edit or delete it. They are told apart from the sim's own Cores
        # chatter by `body` or `pinned`, which nothing automatic ever sets.
        rows = (session.query(LeagueNewsItem)
                .filter(_isHandWritten())
                .order_by(LeagueNewsItem.created_at.desc(), LeagueNewsItem.id.desc())
                .limit(max(1, min(int(limit or 25), 100)))
                .all())
        # ⚠️ A CONVERSATION IS ONE ENTRY HERE TOO. Its turns are separate rows, and listing
        # them flat would show a four-turn exchange as four near-identical items with four
        # delete buttons, three of which orphan the rest. Grouped by `exchange_id`, held at
        # its FIRST turn's position so the list reads in spoken order, and carrying the
        # turns so the admin can see what they posted.
        items = []
        byExchange = {}
        for r in rows:
            entry = {
                "id": r.id,
                "headline": r.text,
                "body": getattr(r, 'body', None),
                "pinned": bool(getattr(r, 'pinned', False)),
                "teamId": r.team_id,
                "core": r.core,
                "season": r.season,
                "week": r.week,
                "createdAt": r.created_at.isoformat() if r.created_at else None,
            }
            exchangeId = getattr(r, 'exchange_id', None)
            if not exchangeId:
                items.append(entry)
                continue
            group = byExchange.get(exchangeId)
            if group is None:
                entry["exchangeId"] = exchangeId
                entry["turns"] = []
                byExchange[exchangeId] = entry
                items.append(entry)
                group = entry
            group["turns"].append({
                "core": r.core,
                "text": r.text,
                "turnIndex": getattr(r, 'turn_index', None),
            })
            # Any pinned turn pins the conversation, matching how the feed groups it.
            group["pinned"] = group["pinned"] or bool(getattr(r, 'pinned', False))
        for entry in items:
            turns = entry.get("turns")
            if not turns:
                continue
            turns.sort(key=lambda t: t["turnIndex"] if t["turnIndex"] is not None else 0)
            entry["headline"] = turns[0]["text"]
            entry["core"] = turns[0]["core"]
        return build_success_response({"items": items})
    finally:
        session.close()


@app.patch("/api/admin/league-news/{itemId}")
async def admin_edit_league_news(itemId: int, payload: Dict[str, Any],
                                 _auth: None = Depends(_checkAdminAuth)):
    """Edit an announcement in place — headline, body, icon, or pin state.

    Every field is OPTIONAL and only applied when present, so a pin toggle does not have
    to resend the copy and an edit does not have to restate the pin. Season and week are
    never touched: the row keeps the moment it was published, which is what the feed
    orders by.

    ⚠️ Announcements only. A system-published row is a record of something that happened
    and is not an admin's copy to rewrite.
    """
    from database.connection import get_session
    from database.models import LeagueNewsItem
    import league_news

    session = get_session()
    try:
        row = session.query(LeagueNewsItem).filter(LeagueNewsItem.id == itemId).first()
        if row is None:
            raise HTTPException(404, f"No news item {itemId}")
        if not _rowIsHandWritten(row):
            raise HTTPException(400, "Only hand-written announcements can be edited")

        if "headline" in payload:
            headline = str(payload.get("headline") or "").strip()
            if not headline:
                raise HTTPException(400, "An announcement needs a headline")
            if len(headline) > 160:
                raise HTTPException(400, "Keep the headline under 160 characters")
            row.text = headline

        if "body" in payload:
            body = str(payload.get("body") or "").strip() or None
            if body and len(body) > 1200:
                raise HTTPException(400, "Body is limited to 1200 characters")
            row.body = body

        if "icon" in payload or "postAs" in payload:
            teamId = payload.get("teamId")
            try:
                teamId = int(teamId) if teamId not in (None, "", "null") else None
            except (TypeError, ValueError):
                raise HTTPException(400, "teamId must be a number")
            (row.category, row.team_id, row.core,
             row.core_display_name) = _announcementVoice(
                payload.get("postAs"), payload.get("icon"), teamId)

        if "pinned" in payload:
            row.pinned = bool(payload.get("pinned"))

        session.commit()
        return build_success_response({
            "id": row.id, "pinned": bool(row.pinned),
        }, message="Announcement updated")
    finally:
        session.close()


@app.delete("/api/admin/league-news/{itemId}")
async def admin_delete_league_news(itemId: int, _auth: None = Depends(_checkAdminAuth)):
    """Remove an announcement. Announcements only — see the edit endpoint."""
    from database.connection import get_session
    from database.models import LeagueNewsItem
    import league_news

    session = get_session()
    try:
        row = session.query(LeagueNewsItem).filter(LeagueNewsItem.id == itemId).first()
        if row is None:
            raise HTTPException(404, f"No news item {itemId}")
        if not _rowIsHandWritten(row):
            raise HTTPException(400, "Only hand-written announcements can be deleted")
        # ⚠️ A CONVERSATION IS DELETED WHOLE. Its turns are separate rows sharing an
        # `exchangeId`, and the feed folds them into one entry — so removing the row the
        # admin clicked would leave the rest of the exchange published and reading as a
        # conversation with a line torn out of it. The list shows one entry; deleting it
        # should remove the thing that was shown.
        exchangeId = getattr(row, 'exchange_id', None)
        if exchangeId:
            removed = (session.query(LeagueNewsItem)
                       .filter(LeagueNewsItem.exchange_id == exchangeId)
                       .filter(LeagueNewsItem.event_type == ADMIN_POST_EVENT_TYPE)
                       .all())
        else:
            removed = [row]
        deletedIds = [r.id for r in removed]
        for r in removed:
            session.delete(r)
        session.commit()
        return build_success_response(
            {"deleted": itemId, "deletedIds": deletedIds},
            message=("Conversation removed" if len(deletedIds) > 1 else "Announcement removed"))
    finally:
        session.close()


@app.post("/api/admin/names/submissions/review")
async def admin_review_name_submissions(payload: Dict[str, Any],
                                        _auth: None = Depends(_checkAdminAuth)):
    """Approve or reject queued name suggestions (one id or many).

    Approving runs the name through the SAME vetting as a direct admin add, so a name
    that became unavailable while it sat in the queue (someone got it in the meantime)
    is reported back rather than silently shadowing a live player. Rejected rows are
    kept, not deleted — that's what stops the same name being resubmitted forever.
    """
    from database.connection import get_session
    from database.models import NameSubmission
    from datetime import datetime as _dt

    if floosball_app is None:
        raise HTTPException(503, "Application not initialized")

    ids = payload.get("ids")
    if ids is None and payload.get("id") is not None:
        ids = [payload["id"]]
    action = (payload.get("action") or "").lower()
    if action not in ("approve", "reject"):
        raise HTTPException(400, "'action' must be 'approve' or 'reject'")
    if not isinstance(ids, list) or not ids:
        raise HTTPException(400, "'ids' must be a non-empty list")

    session = get_session()
    try:
        rows = session.query(NameSubmission).filter(
            NameSubmission.id.in_(ids), NameSubmission.status == 'pending').all()
        if not rows:
            return {"approved": 0, "rejected": 0, "unavailable": [],
                    "message": "Nothing pending matched those ids"}

        now = _dt.utcnow()
        if action == 'reject':
            for r in rows:
                r.status = 'rejected'
                r.reviewed_at = now
            session.commit()
            return {"approved": 0, "rejected": len(rows), "unavailable": []}

        pm = floosball_app.playerManager
        result = _acceptNamesIntoPool(pm, [r.name for r in rows], source="discord")
        acceptedSet = {n.lower() for n in result["accepted"]}
        approved, unavailable = 0, []
        for r in rows:
            if r.name.lower() in acceptedSet:
                r.status = 'approved'
                r.reviewed_at = now
                approved += 1
            else:
                # Taken while it sat in the queue — leave it PENDING so it stays visible
                # and the decision isn't silently lost.
                unavailable.append(r.name)
        session.commit()
        return {"approved": approved, "rejected": 0, "unavailable": unavailable,
                "poolTotal": len(pm.unusedNames)}
    finally:
        session.close()


# ============================================================================
# HEALTH CHECK
# ============================================================================
# ACHIEVEMENT ENDPOINTS
# ============================================================================

@app.get("/api/achievements")
def listAchievements(user: _User = Depends(_getCurrentUser)):
    """Return all achievements with the user's progress and completion state.
    Lazily backfills onboarding achievements for existing users on first visit."""
    from database.connection import get_session
    from managers import achievementManager
    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    session = get_session()
    try:
        try:
            achievementManager.backfillOnboardingAchievements(session, user.id)
            # Curator's progress was historically only updated on pack-open and
            # missed card-acquisition paths (blend, shop buy, achievement reward
            # claim). Re-sync from the authoritative UserCard count here so users
            # whose progress got stuck catch up the next time they check.
            if currentSeason:
                achievementManager.syncCuratorProgress(session, user.id, currentSeason)
                # Veteran's weekly credit counted off tables the fusion left unwritten,
                # so nobody accrued anything all season. Re-sync from the banked weekly
                # rows here as well, or fixing the hook would start everyone from zero
                # and cost them the weeks they had already played.
                achievementManager.backfillVeteran(session, user.id, currentSeason)
            session.commit()
        except Exception as e:
            session.rollback()
            logger.warning(f"Onboarding backfill failed for user {user.id}: {e}")
        achievements = achievementManager.getUserAchievements(session, user.id, currentSeason)
        unclaimed = achievementManager.getUnclaimedRewardCount(session, user.id, currentSeason)
        return build_success_response({"achievements": achievements, "unclaimedRewards": unclaimed, "season": currentSeason})
    finally:
        session.close()


@app.get("/api/achievements/pending-rewards")
def listPendingRewards(user: _User = Depends(_getCurrentUser)):
    """List unclaimed pack/powerup rewards the user has earned. Includes canDefer
    flag for pack rewards when late-season or offseason deferral is offered."""
    from database.connection import get_session
    from managers import achievementManager
    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    isOffseason = (getattr(sm.currentSeason, 'currentWeekText', '') == 'Offseason') if sm and sm.currentSeason else False
    session = get_session()
    try:
        rewards = achievementManager.getPendingRewards(
            session, user.id, currentSeason, currentWeek, isOffseason=isOffseason,
        )
        return build_success_response({"rewards": rewards, "currentWeek": currentWeek, "season": currentSeason})
    finally:
        session.close()


@app.post("/api/achievements/reward/{rewardId}/defer")
def deferPendingReward(rewardId: int, user: _User = Depends(_getCurrentUser)):
    """Hold an unclaimed reward (pack or powerup) until next season. Allowed
    once per reward, and only while defer is currently offered (late regular
    season or offseason)."""
    from database.connection import get_session
    from database.models import PendingReward
    from managers import achievementManager
    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0
    currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 0
    if not currentSeason:
        raise HTTPException(status_code=400, detail="No active season")
    isOffseason = (getattr(sm.currentSeason, 'currentWeekText', '') == 'Offseason') if sm and sm.currentSeason else False
    weeksLeft = max(0, achievementManager.REGULAR_SEASON_WEEKS - currentWeek) if currentWeek else achievementManager.REGULAR_SEASON_WEEKS
    lateSeason = weeksLeft <= achievementManager.DEFER_OFFER_WEEKS_REMAINING and currentWeek > 0
    if not (lateSeason or isOffseason):
        raise HTTPException(status_code=400, detail="Deferral only available late in the regular season or during offseason")

    session = get_session()
    try:
        reward = session.query(PendingReward).filter(
            PendingReward.id == rewardId,
            PendingReward.user_id == user.id,
        ).first()
        if not reward:
            raise HTTPException(status_code=404, detail="Reward not found")
        if reward.claimed_at is not None:
            raise HTTPException(status_code=400, detail="Reward already claimed")
        if reward.defer_until_season is not None:
            raise HTTPException(status_code=400, detail="Reward already deferred")
        reward.defer_until_season = currentSeason + 1
        session.commit()
        return build_success_response({
            "id": reward.id,
            "deferUntilSeason": reward.defer_until_season,
        })
    except HTTPException:
        session.rollback()
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Defer reward failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to defer reward")
    finally:
        session.close()


@app.post("/api/achievements/reward/{rewardId}/convert")
def convertPendingPackReward(rewardId: int, user: _User = Depends(_getCurrentUser)):
    """Convert a pending pack reward to Floobits at the pack's shop cost.

    Pack-only. Powerup rewards aren't convertible. Used when the user
    would rather take the cash than open the pack — typically because
    their stash is already full and they don't want to clear the
    queued one yet. Marks the reward as claimed_at the conversion
    moment so it disappears from the pending panel.
    """
    from database.connection import get_session
    from database.models import PendingReward, PackType
    from database.repositories.card_repositories import CurrencyRepository

    sm = floosball_app.seasonManager if floosball_app else None
    currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0

    session = get_session()
    try:
        reward = session.query(PendingReward).filter(
            PendingReward.id == rewardId,
            PendingReward.user_id == user.id,
        ).first()
        if not reward:
            raise HTTPException(status_code=404, detail="Reward not found")
        if reward.claimed_at is not None:
            raise HTTPException(status_code=400, detail="Reward already claimed")
        if reward.kind != "pack":
            raise HTTPException(status_code=400, detail="Only pack rewards can be converted")
        if reward.defer_until_season is not None and currentSeason < reward.defer_until_season:
            raise HTTPException(
                status_code=400,
                detail=f"Reward deferred until season {reward.defer_until_season}",
            )

        packType = session.query(PackType).filter(PackType.name == reward.slug).first()
        if not packType:
            raise HTTPException(status_code=500, detail=f"Unknown pack type: {reward.slug}")
        conversionValue = int(packType.cost or 0)
        if conversionValue <= 0:
            raise HTTPException(status_code=400, detail="This pack has no shop value to convert")

        currencyRepo = CurrencyRepository(session)
        currencyRepo.addFunds(
            userId=user.id, amount=conversionValue,
            transactionType="achievement",
            description=f"{reward.source} (converted to Floobits)",
            season=currentSeason,
        )
        reward.claimed_at = datetime.utcnow()
        session.commit()
        return build_success_response({
            "id": reward.id,
            "kind": "floobits",
            "floobits": conversionValue,
            "packName": packType.display_name or packType.name,
        })
    except HTTPException:
        session.rollback()
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"Convert reward failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to convert reward")
    finally:
        session.close()


@app.post("/api/achievements/claim-reward/{rewardId}")
def claimPendingReward(rewardId: int, user: _User = Depends(_getCurrentUser)):
    """Claim a pending pack or powerup earned via achievement.

    Pack claims open the pack server-side and return the drawn cards.
    Powerup claims are deferred to v2 (will return 501 for now).
    """
    from datetime import datetime
    from database.connection import get_session
    from database.models import PendingReward, PackType
    from managers.cardManager import CardManager

    session = get_session()
    try:
        reward = session.query(PendingReward).filter(
            PendingReward.id == rewardId,
            PendingReward.user_id == user.id,
        ).first()
        if not reward:
            raise HTTPException(status_code=404, detail="Reward not found")
        if reward.claimed_at is not None:
            raise HTTPException(status_code=400, detail="Reward already claimed")
        if reward.available_at > datetime.utcnow():
            raise HTTPException(status_code=400, detail="Reward not yet available")

        sm = floosball_app.seasonManager if floosball_app else None
        currentSeason = sm.currentSeason.seasonNumber if sm and sm.currentSeason else 0

        # Respect user-selected deferral — blocks claim until the target season arrives.
        if reward.defer_until_season is not None and currentSeason < reward.defer_until_season:
            raise HTTPException(
                status_code=400,
                detail=f"Reward deferred until season {reward.defer_until_season}",
            )

        if reward.kind == "pack":
            packType = session.query(PackType).filter(PackType.name == reward.slug).first()
            if not packType:
                raise HTTPException(status_code=500, detail=f"Unknown pack type: {reward.slug}")
            cardManager = CardManager(floosball_app.serviceContainer if floosball_app else None)
            # Achievement-granted packs go through the same reveal+select
            # flow as purchased packs — the user picks which cards to keep
            # rather than the system auto-granting everything. Daily limit
            # and rotation guards are skipped (skipCurrency=True).
            # Achievement hooks fire on /api/packs/select after the user
            # confirms their selection, not here.
            result = cardManager.revealPack(
                session, user.id, packType.id, currentSeason,
                skipCurrency=True,
            )
            reward.claimed_at = datetime.utcnow()
            session.commit()
            return build_success_response({"kind": "pack", **result})

        if reward.kind == "powerup":
            # Grant the powerup as a ShopPurchase with price_paid=0. Expiry
            # follows the catalog's duration when the powerup has one
            # (temp_flex, income_boost, etc.); one-shot slugs (extra_swap,
            # modifier_nullifier) get expires_at_week=None.
            from database.models import ShopPurchase
            from constants import POWERUP_CATALOG
            powerupInfo = POWERUP_CATALOG.get(reward.slug)
            if not powerupInfo:
                raise HTTPException(status_code=500, detail=f"Unknown powerup: {reward.slug}")
            sm = floosball_app.seasonManager if floosball_app else None
            currentWeek = sm.currentSeason.currentWeek if sm and sm.currentSeason else 1
            currentWeek = max(1, currentWeek)
            durationWeeks = powerupInfo.get("durationWeeks")
            if durationWeeks:
                # Defer start to next week if the current week is already
                # "spent" — either games are running, or they've ended but
                # the week hasn't rolled. Either way the powerup can't
                # affect what's already happened.
                deferStart = _areGamesStarted() or _areGamesCompleted()
                effectiveStartWeek = currentWeek + 1 if deferStart else currentWeek
                expiresAtWeek = effectiveStartWeek + durationWeeks - 1
                purchaseWeek = effectiveStartWeek
            else:
                expiresAtWeek = None
                purchaseWeek = currentWeek
            purchase = ShopPurchase(
                user_id=user.id,
                item_slug=reward.slug,
                season=currentSeason,
                week=purchaseWeek,
                price_paid=0,
                expires_at_week=expiresAtWeek,
            )
            session.add(purchase)

            # Apply the IMMEDIATE-effect one-shots, mirroring the shop buy path.
            # Duration powerups (temp_flex, etc.) need no extra work — the
            # ShopPurchase row IS the effect, read while active. But extra_swap
            # and modifier_nullifier take effect on acquisition, and the claim
            # path previously only recorded the purchase, so a claimed roster
            # swap never reached the swap pool.
            extraData = {}
            if reward.slug == "extra_swap":
                from database.models import FantasyRoster
                roster = session.query(FantasyRoster).filter_by(
                    user_id=user.id, season=currentSeason
                ).first()
                # No roster yet → the swap has nowhere to land. Block the claim
                # (rolls back, reward stays pending) rather than consuming it for
                # nothing; the user can claim once they've set a roster.
                if roster is None:
                    raise HTTPException(
                        status_code=400,
                        detail="Set your fantasy roster this season before claiming a roster swap",
                    )
                roster.purchased_swaps = (roster.purchased_swaps or 0) + 1
                extraData["purchasedSwaps"] = roster.purchased_swaps
                extraData["totalSwapsAvailable"] = (roster.swaps_available or 0) + roster.purchased_swaps
                if (roster.swaps_available or 0) + (roster.purchased_swaps or 0) >= 3:
                    try:
                        from managers import achievementManager as _amArs
                        _amArs.unlockSecret(session, user.id, "arsenal")
                    except Exception:
                        pass
            elif reward.slug == "modifier_nullifier":
                from database.repositories.shop_repository import ModifierOverrideRepository
                ModifierOverrideRepository(session).createOverride(
                    userId=user.id, season=currentSeason,
                    week=currentWeek, modifier="steady",
                )
                extraData["overrideModifier"] = "steady"

            reward.claimed_at = datetime.utcnow()
            session.commit()
            return build_success_response({
                "kind": "powerup",
                "slug": reward.slug,
                "name": powerupInfo.get("name", reward.slug),
                "expiresAtWeek": expiresAtWeek,
                **extraData,
            })

        raise HTTPException(status_code=500, detail=f"Unknown reward kind: {reward.kind}")
    except HTTPException:
        session.rollback()
        raise
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        session.rollback()
        logger.error(f"Claim reward failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to claim reward")
    finally:
        session.close()


# ============================================================================

# /health is defined near the top of this file (with sim-liveness reporting).


# ============================================================================
# HELPER FUNCTION TO SET APPLICATION REFERENCE
# ============================================================================

def set_floosball_app(app_instance):
    """Set the FloosballApplication instance for API access"""
    global floosball_app
    floosball_app = app_instance
    logger.info("FloosballApplication reference set in API")
