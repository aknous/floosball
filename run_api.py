"""
Floosball API Server Entry Point

This script initializes the FloosballApplication and runs the API server
using the modern api/main.py implementation.

Usage:
    python run_api.py [--timing=MODE] [--fresh]
    python run_api.py [--fast|--slow|--turbo|--scheduled|--demo] [--fresh]

Timing Modes:
    --fast, --timing=fast           Fast mode - no delays (default)
    --turbo, --timing=turbo         Turbo mode - no in-game delays, pauses between games/weeks
    --slow, --timing=slow           Slow mode - fixed delays between all events
    --sequential, --timing=sequential   Same as slow mode
    --scheduled, --timing=scheduled     Real-time scheduling
    --demo, --timing=demo           Demo mode - fast games, visible offseason pick delays (UI testing)
    --test-scheduled                Compressed scheduled mode - real polling, minutes apart (no WS broadcast)
    --playoff-test                  Fast regular season + compressed scheduled playoffs (with broadcasting)
    --offseason-test                Fast regular season (no broadcast), interactive offseason (3 min FA window, live draft)
    --catchup, --timing=catchup     Backdate season to last Monday, catch up missed games, then switch to scheduled
    --turbo-silent                   Turbo delays between weeks, no in-game delays, no broadcasting
    --fast-weekly                    FAST games (no delays, no broadcast), 30s pause between weeks

Options:
    --fresh                         Clear database and start fresh
    --schedule-gap=N                Seconds between rounds in test-scheduled/playoff-test mode (default 60)

Production (Fly.io):
    TIMING_MODE env var             Set in fly.toml [env] (default: catchup)
    /data/.fresh flag file          Touch before deploy for one-shot fresh start:
                                      fly ssh console -C "touch /data/.fresh"
                                      fly deploy
                                    File is auto-deleted on boot — next restart is normal.

Examples:
    python run_api.py --fast
    python run_api.py --turbo --fresh
    python run_api.py --slow
    python run_api.py --fresh --fast
    python run_api.py --demo --fresh
    python run_api.py --fresh --test-scheduled
    python run_api.py --fresh --test-scheduled --schedule-gap=10
    python run_api.py --fresh --playoff-test --schedule-gap=45
"""

import os
import sys
import asyncio

# ⚠️ A/B SUPPORT. `FLOOS_RESOLVER=initiative` picks the new play resolver at boot; with the
# variable unset the league runs the resolver it has always run. Importing the module is
# what REGISTERS it, so the import and the selection belong together — and an unknown name
# raises rather than falling back, because an A/B whose test arm quietly ran the control
# measures nothing and looks like a null result.
def _selectPlayResolver():
    import play_resolver as _pr
    import os as _os
    if _os.environ.get('FLOOS_RESOLVER'):
        import initiative_resolver  # noqa: F401  (registration happens on import)
    name = _pr.useFromEnv()
    print(f'Play resolver: {name}')
    return name
import uvicorn
from dotenv import load_dotenv
from logger_config import get_logger

load_dotenv()  # Load .env file if present
from service_container import ServiceContainer
from managers.floosballApplication import FloosballApplication
from managers.timingManager import TimingMode
from api.main import app, set_floosball_app
from api.game_broadcaster import broadcaster
from api.websocket_manager import manager as ws_manager
from database.connection import init_db, clear_db

logger = get_logger("floosball.api_server")


def _initSentry() -> None:
    """Initialise Sentry error tracking when SENTRY_DSN is set. No-op when the
    var is unset OR sentry-sdk isn't installed, so it's safe in every env."""
    dsn = os.environ.get('SENTRY_DSN', '').strip()
    if not dsn:
        return
    try:
        import sentry_sdk
    except ImportError:
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed — skipping.")
        return
    sentry_sdk.init(
        dsn=dsn,
        environment=os.environ.get('SENTRY_ENVIRONMENT')
        or os.environ.get('TIMING_MODE', 'production'),
        traces_sample_rate=float(os.environ.get('SENTRY_TRACES_SAMPLE_RATE', '0.0')),
        send_default_pii=False,
    )
    logger.info("Sentry error tracking enabled.")


def _onSimTaskDone(task: asyncio.Task) -> None:
    """Supervise the background simulation task.

    The season loop is an infinite `while True`, so this task should never
    finish on its own. If it does, something went wrong: log it loudly, report
    to Sentry if configured, and force the process to exit so the platform (Fly)
    restarts it — a clean restart resumes via the checkpoint / offseason-resume
    logic rather than leaving the API quietly serving a frozen season. A
    cancelled task is a normal shutdown, so ignore it.
    """
    if task.cancelled():
        logger.info("Simulation task cancelled (shutdown).")
        return
    exc = task.exception()
    if exc is None:
        logger.critical("Simulation task exited unexpectedly with no error — forcing restart.")
    else:
        logger.critical(
            "Simulation task died with an unhandled exception — forcing restart.",
            exc_info=exc,
        )
        try:
            import sentry_sdk
            sentry_sdk.capture_exception(exc)
            sentry_sdk.flush(timeout=2.0)
        except Exception:
            pass
    # Hard-exit so the process supervisor restarts us; os._exit skips atexit /
    # async teardown that could hang on a half-dead event loop.
    os._exit(1)


def _resolveTimingMode(modeStr: str) -> TimingMode:
    """Resolve a timing mode string to a TimingMode enum value."""
    modeStr = modeStr.lower().strip()
    modeMap = {
        'fast': TimingMode.FAST,
        'turbo': TimingMode.TURBO,
        'sequential': TimingMode.SEQUENTIAL,
        'slow': TimingMode.SEQUENTIAL,
        'scheduled': TimingMode.SCHEDULED,
        'demo': TimingMode.DEMO,
        'test-scheduled': TimingMode.TEST_SCHEDULED,
        'playoff-test': TimingMode.PLAYOFF_TEST,
        'offseason-test': TimingMode.OFFSEASON_TEST,
        'catchup': TimingMode.CATCHUP,
        'catch-up': TimingMode.CATCHUP,
        'fast-catchup': TimingMode.FAST_CATCHUP,
        'fast_catchup': TimingMode.FAST_CATCHUP,
        'turbo-silent': TimingMode.TURBO_SILENT,
        'turbo_silent': TimingMode.TURBO_SILENT,
        'fast-weekly': TimingMode.FAST_WEEKLY,
        'fast_weekly': TimingMode.FAST_WEEKLY,
    }
    return modeMap.get(modeStr, TimingMode.FAST)


def parse_args():
    """Parse command line arguments, with env var fallbacks for production."""
    # Start with env var defaults (for containerized deployment)
    envTiming = os.environ.get('TIMING_MODE', 'fast')
    envFresh = os.environ.get('FRESH_START', '').lower() in ('1', 'true', 'yes')
    envGap = int(os.environ.get('SCHEDULE_GAP', '60'))

    # Flag file on persistent volume — one-shot fresh start that self-clears
    freshFlagPath = os.path.join(os.environ.get('DATABASE_DIR', 'data'), '.fresh')
    if os.path.exists(freshFlagPath):
        logger.info(f"Fresh start flag file found at {freshFlagPath} — enabling fresh start")
        envFresh = True
        os.remove(freshFlagPath)
        logger.info("Flag file removed — next restart will boot normally")

    # Card reset flag — clears ALL card data (every season), preserves everything else
    cardResetPath = os.path.join(os.environ.get('DATABASE_DIR', 'data'), '.card_reset')
    envCardReset = False
    if os.path.exists(cardResetPath):
        logger.info(f"Card reset flag file found at {cardResetPath} — will clear ALL card data (all seasons)")
        envCardReset = True
        os.remove(cardResetPath)
        logger.info("Card reset flag removed — next restart will boot normally")

    # Scoped card reset flag — clears only the current (latest) season's card data
    cardResetCurrentPath = os.path.join(os.environ.get('DATABASE_DIR', 'data'), '.card_reset_current_season')
    envCardResetCurrent = False
    if os.path.exists(cardResetCurrentPath):
        logger.info(f"Card reset (current season) flag found at {cardResetCurrentPath} — will clear current season card data only")
        envCardResetCurrent = True
        os.remove(cardResetCurrentPath)
        logger.info("Scoped card reset flag removed — next restart will boot normally")

    args = {
        'timing_mode': _resolveTimingMode(envTiming),
        'fresh_start': envFresh,
        'card_reset': envCardReset,
        'card_reset_current_season': envCardResetCurrent,
        'schedule_gap': envGap,
    }

    # CLI args override env vars
    for arg in sys.argv[1:]:
        if arg.startswith('--timing='):
            args['timing_mode'] = _resolveTimingMode(arg.split('=')[1])
        elif arg in ['--timing-fast', '--fast']:
            args['timing_mode'] = TimingMode.FAST
        elif arg in ['--timing-turbo', '--turbo']:
            args['timing_mode'] = TimingMode.TURBO
        elif arg in ['--timing-sequential', '--slow', '--sequential']:
            args['timing_mode'] = TimingMode.SEQUENTIAL
        elif arg in ['--timing-scheduled', '--scheduled']:
            args['timing_mode'] = TimingMode.SCHEDULED
        elif arg in ['--timing-demo', '--demo']:
            args['timing_mode'] = TimingMode.DEMO
        elif arg in ['--test-scheduled']:
            args['timing_mode'] = TimingMode.TEST_SCHEDULED
        elif arg in ['--playoff-test']:
            args['timing_mode'] = TimingMode.PLAYOFF_TEST
        elif arg in ['--offseason-test']:
            args['timing_mode'] = TimingMode.OFFSEASON_TEST
        elif arg in ['--catchup', '--catch-up']:
            args['timing_mode'] = TimingMode.CATCHUP
        elif arg == '--fast-catchup':
            args['timing_mode'] = TimingMode.FAST_CATCHUP
        elif arg == '--turbo-silent':
            args['timing_mode'] = TimingMode.TURBO_SILENT
        elif arg == '--fast-weekly':
            args['timing_mode'] = TimingMode.FAST_WEEKLY
        elif arg == '--fresh':
            args['fresh_start'] = True
        elif arg == '--card-reset':
            args['card_reset'] = True
        elif arg == '--card-reset-current-season':
            args['card_reset_current_season'] = True
        elif arg.startswith('--schedule-gap='):
            args['schedule_gap'] = int(arg.split('=')[1])
        elif arg == '--spread-tiers':
            # Dev-only: spread teams across all 4 funding tiers each season
            # so single-user testing produces a realistic tier distribution
            # for pressure diagnostic. Deterministic by team.id — same team
            # gets the same tier every season.
            os.environ['DEV_SPREAD_TIERS'] = '1'
            logger.info("--spread-tiers active: teams will be assigned to all 4 tiers each season (deterministic by team.id)")
        elif arg == '--shuffle-tiers':
            # Dev-only: like --spread-tiers but randomizes the tier assignment
            # each season (seeded by season number). Use when the deterministic
            # bucket keeps your favorite team in the same tier and you want to
            # see how the team performs across different tier conditions.
            os.environ['DEV_SHUFFLE_TIERS'] = '1'
            logger.info("--shuffle-tiers active: teams will be reshuffled across all 4 tiers each season")

    return args


def _restorePartialPhaseSnapshotIfNeeded() -> None:
    """If the previous run died inside a non-idempotent offseason phase
    (rookie_draft, fa_draft, or training), roll the offseason-mutable tables
    back to the phase-entry snapshot so the resume re-runs the phase from a
    clean state instead of compounding partial picks. The snapshot holds only
    those tables (see seasonManager._snapshotDbForPhase); the large in-season
    history tables are left untouched since the phase never wrote them.

    Reads simulation_state via a raw sqlite3 connection so this runs BEFORE
    init_db() opens SQLAlchemy connections. Detection: in_offseason=True AND
    offseason_phase ∈ {rookie_draft, fa_draft, training} AND that phase is
    NOT present in offseason_completed_steps.
    """
    import os
    import json
    import shutil
    import sqlite3

    # Resolve DB path the same way as the rest of the app.
    dbDir = os.environ.get('DATABASE_DIR', 'data')
    if os.path.exists('/data') and os.path.isdir('/data'):
        dbDir = '/data'
    dbPath = os.path.join(dbDir, 'floosball.db')
    if not os.path.exists(dbPath):
        return  # No DB yet — nothing to restore.

    from constants import OFFSEASON_PARTIAL_PHASES as PARTIAL_PHASES

    try:
        conn = sqlite3.connect(dbPath)
        cur = conn.cursor()
        cur.execute(
            "SELECT current_season, in_offseason, offseason_phase, "
            "offseason_completed_steps FROM simulation_state WHERE id = 1"
        )
        row = cur.fetchone()
        conn.close()
    except sqlite3.Error as e:
        logger.warning(f"snapshot-restore probe: simulation_state read failed: {e}")
        return

    if not row:
        return
    seasonNum, inOffseason, phase, stepsEncoded = row
    if not inOffseason or phase not in PARTIAL_PHASES:
        return
    completedSteps = set()
    if stepsEncoded:
        try:
            completedSteps = set(json.loads(stepsEncoded))
        except Exception:
            pass
    if phase in completedSteps:
        # Phase already finished — nothing to roll back.
        return

    snapshotPath = os.path.join(dbDir, f"offseason_s{seasonNum}_{phase}.db")
    if not os.path.exists(snapshotPath):
        logger.warning(
            f"snapshot-restore: partial-phase resume detected "
            f"(season={seasonNum}, phase={phase}) but snapshot not found at "
            f"{snapshotPath} — proceeding without rollback. Drafts may "
            f"contain partial picks from the interrupted run."
        )
        return

    backupPath = dbPath + '.preresume'
    try:
        shutil.copy2(dbPath, backupPath)
    except OSError as e:
        logger.error(f"snapshot-restore: could not preserve pre-rollback DB: {e}")
        return

    # Replace only the snapshotted (offseason-mutable) tables from the snapshot;
    # the excluded in-season history tables in the live DB are left as-is, since
    # the interrupted phase never wrote them. Going through sqlite3 (rather than a
    # raw file swap) also recovers any post-crash WAL correctly.
    try:
        conn = sqlite3.connect(dbPath)
        try:
            conn.execute("ATTACH DATABASE ? AS snap", (snapshotPath,))
            snapTables = [r[0] for r in conn.execute(
                "SELECT name FROM snap.sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%'"
            ).fetchall()]
            try:
                conn.execute("BEGIN")
                for t in snapTables:
                    conn.execute(f'DELETE FROM main."{t}"')
                    conn.execute(f'INSERT INTO main."{t}" SELECT * FROM snap."{t}"')
                conn.execute("COMMIT")
            except sqlite3.Error:
                conn.rollback()
                raise
            conn.execute("DETACH DATABASE snap")
            logger.warning(
                f"snapshot-restore: rolled back {len(snapTables)} tables "
                f"(phase={phase}, season={seasonNum}) from {snapshotPath}. "
                f"Pre-rollback DB preserved at {backupPath}."
            )
        finally:
            conn.close()
    except sqlite3.Error as e:
        logger.error(f"snapshot-restore: table rollback failed: {e}")


async def initialize_application(timing_mode: TimingMode, fresh_start: bool, schedule_gap: int = 60, card_reset: bool = False, card_reset_current_season: bool = False):
    """Initialize the Floosball application"""
    logger.info("Initializing Floosball Application...")

    # Initialize or clear database based on fresh flag
    if fresh_start:
        logger.info("Fresh start requested - clearing database")
        clear_db()
    else:
        # If a previous run died mid-draft / mid-training, restore the
        # snapshot taken at phase entry so the resume re-runs the phase
        # from a clean state. Must happen BEFORE init_db() opens connections.
        _restorePartialPhaseSnapshotIfNeeded()
        init_db()
        # Card reset: wipe card data so templates regenerate with new rules
        if card_reset:
            from database.connection import clear_card_data
            logger.info("Card reset requested — clearing all card data (all seasons)")
            clear_card_data()
        elif card_reset_current_season:
            from database.connection import clear_card_data
            logger.info("Scoped card reset requested — clearing current season card data only")
            clear_card_data(currentSeasonOnly=True)
    
    # Use global service container (has game_state and config_manager registered)
    from service_container import container as service_container
    from config_manager import get_config
    
    # Get configuration
    config = get_config()
    
    # Add timing configuration to config
    config['timingMode'] = timing_mode.value
    config['scheduleGap'] = schedule_gap

    # Create application (timing will be set via TimingManager in container)
    floosball_app = FloosballApplication(service_container)

    # Initialize league system (this handles fresh start via force_fresh)
    await floosball_app.initializeLeague(config, force_fresh=fresh_start)

    # Set reference in API
    set_floosball_app(floosball_app)

    # Enable broadcasting (skip in silent test modes).
    #
    # FAST_WEEKLY is a special case: we want season-structure events
    # (week transitions, standings, leaderboards, offseason flow) but not
    # the thousands of per-play game events that would flood the UI when
    # games are resolving instantly. So we enable the broadcaster and set
    # game-event suppression on.
    if timing_mode == TimingMode.FAST_WEEKLY:
        broadcaster.enable(ws_manager)
        broadcaster.set_suppress_game_events(True)
        logger.info("fast-weekly: broadcasting enabled, game-event broadcasts suppressed")
    elif timing_mode in (TimingMode.TEST_SCHEDULED, TimingMode.OFFSEASON_TEST, TimingMode.TURBO_SILENT):
        logger.info(f"{timing_mode.value} mode: broadcasting disabled at startup")
    else:
        broadcaster.enable(ws_manager)
        logger.info("Game broadcasting enabled")
    
    # Start the simulation in the background, supervised: an unhandled exception
    # in the season loop must surface (log + Sentry) and restart the process
    # rather than silently freeze the season (see _onSimTaskDone). The task is
    # stashed on the app so /health can report sim liveness.
    simTask = asyncio.create_task(floosball_app.runSimulation())
    simTask.add_done_callback(_onSimTaskDone)
    floosball_app.simTask = simTask

    # Periodic consistent DB backup (VACUUM INTO + rotation). Self-supervising;
    # off-volume when BACKUP_DIR points off the primary volume.
    from backup_manager import runBackupLoop
    asyncio.create_task(runBackupLoop())

    logger.info("FloosballApplication initialized successfully")
    return floosball_app


async def run_server():
    """Run the API server"""
    _initSentry()
    args = parse_args()

    logger.info("="*60)
    logger.info("Floosball API Server")
    logger.info("="*60)
    logger.info(f"Timing Mode: {args['timing_mode'].name}")
    logger.info(f"Fresh Start: {args['fresh_start']}")
    logger.info(f"Card Reset: {args['card_reset']}")
    logger.info(f"Card Reset (current season only): {args['card_reset_current_season']}")
    logger.info("="*60)

    # Initialize application
    floosball_app = await initialize_application(
        args['timing_mode'],
        args['fresh_start'],
        args['schedule_gap'],
        card_reset=args['card_reset'],
        card_reset_current_season=args['card_reset_current_season'],
    )
    
    # Configure uvicorn
    port = int(os.environ.get('PORT', '8000'))
    config = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=port,
        log_level="info",
        access_log=True
    )

    server = uvicorn.Server(config)

    logger.info(f"Starting API server on http://0.0.0.0:{port}")
    logger.info(f"API documentation: http://localhost:{port}/docs")
    logger.info("WebSocket endpoints:")
    logger.info("  - ws://localhost:8000/ws/game/{game_id}")
    logger.info("  - ws://localhost:8000/ws/season")
    logger.info("  - ws://localhost:8000/ws/standings")
    logger.info("="*60)
    
    await server.serve()


if __name__ == "__main__":
    _selectPlayResolver()
    try:
        asyncio.run(run_server())
    except KeyboardInterrupt:
        logger.info("\nShutting down API server...")
        sys.exit(0)
