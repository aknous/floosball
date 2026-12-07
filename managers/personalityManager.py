"""PersonalityManager — assignment, mood, and reaction wrapper.

Thin wrapper around PersonalityReactionEngine. Provides:
- Player-aware personality/quirk assignment (OVR-tiered)
- Mood updates from confidence + determination
- Reaction composition for game events (event-key mapping)
- Sideline cutaway picks for downtime moments
- Mood-name lookup for UI display

The engine owns the templates and core logic; this manager handles the
integration with player attributes and game-event keys.
"""

from collections import deque
from datetime import datetime
from threading import Lock
from typing import List, Optional, Dict, Any

from logger_config import get_logger

from managers.personalityReactionEngine import PersonalityReactionEngine

logger = get_logger("floosball.personalityManager")

# How many recent personality quotes to retain per player. These power the
# Recent Quotes box on the player profile page and the latest-quote line
# on the player hover tooltip. In-memory only; lost on server restart,
# which is fine since these are flavor, not authoritative data.
MAX_QUOTES_PER_PLAYER = 10


# Maps in-game event keys to (yaml_event_key, polarity). The engine pulls
# from event_key + polarity_generic both, so reactions feel context-flavored
# but don't repeat across many similar plays in a season.
# Used when game.py fires a personality reaction so the manager knows
# which YAML pool to draw from.
EVENT_MAP: Dict[str, tuple] = {
    'td_scored':              ('scored_td', 'positive'),
    'td_thrown':              ('threw_td', 'positive'),
    'fg_made':                ('made_fg', 'positive'),
    'fg_missed':              ('missed_fg', 'negative'),
    'sack_taken':             ('got_sacked', 'negative'),
    'sack_made':              ('made_sack', 'positive'),
    'int_thrown':             ('threw_int', 'negative'),
    'int_made':               ('made_int', 'positive'),
    'fumble_lost':            ('fumbled', 'negative'),
    'fumble_recovered':       ('recovered_fumble', 'positive'),
    # Generic events fall back to positive_generic / negative_generic
    'big_gain':               ('', 'positive'),
    'third_down_conversion':  ('', 'positive'),
    'turnover_on_downs':      ('', 'negative'),
    'safety_taken':           ('', 'negative'),
    'safety_made':            ('', 'positive'),
    'choke_play':             ('', 'negative'),
    'clutch_play':            ('', 'positive'),
}


class PersonalityManager:
    """Owns player personality assignment, mood updates, and reaction firing."""

    def __init__(self, serviceContainer):
        self.serviceContainer = serviceContainer
        self.engine = PersonalityReactionEngine()
        # Recent quotes per player. Map: playerId -> deque of {text, event,
        # personality, timestamp}. Most recent is at the LEFT (index 0).
        self._recentQuotes: Dict[int, deque] = {}
        self._quotesLock = Lock()
        logger.info("PersonalityManager initialized")

    # ------------------------------------------------------------------
    # Recent quotes (in-memory ring buffer per player)
    # ------------------------------------------------------------------

    def _recordQuote(self, player, payload: Optional[Dict]) -> None:
        """Record a composed quote for the given player. Stores up to
        MAX_QUOTES_PER_PLAYER, most recent first."""
        if not payload or not payload.get('text'):
            return
        playerId = getattr(player, 'id', None)
        if playerId is None:
            return
        entry = {
            'text': payload.get('text'),
            'event': payload.get('event'),
            'personality': payload.get('personality'),
            'timestamp': datetime.now().isoformat(),
        }
        with self._quotesLock:
            buf = self._recentQuotes.get(playerId)
            if buf is None:
                buf = deque(maxlen=MAX_QUOTES_PER_PLAYER)
                self._recentQuotes[playerId] = buf
            buf.appendleft(entry)

    def getRecentQuotes(self, playerId: int, limit: int = MAX_QUOTES_PER_PLAYER) -> List[Dict]:
        """Return the player's most recent quotes (newest first)."""
        with self._quotesLock:
            buf = self._recentQuotes.get(playerId)
            if not buf:
                return []
            return list(buf)[:limit]

    def getLatestQuote(self, playerId: int) -> Optional[Dict]:
        """Return the player's most recent single quote, or None."""
        quotes = self.getRecentQuotes(playerId, limit=1)
        return quotes[0] if quotes else None

    # ------------------------------------------------------------------
    # Assignment
    # ------------------------------------------------------------------

    def assignPersonality(self, player, forceRefresh: bool = False) -> None:
        """Assign personality + mood + flavor to a player.

        Idempotent unless forceRefresh=True. OVR-tiered: low-rated players
        get base vibes only, high-rated players have a chance at variants.
        Flavor (hometown, favorite, motto) is rolled once and never changes.

        Note: quirks were rolled into personality sideline pools and the
        separate quirk system is no longer assigned. attrs.quirk stays None.
        """
        attrs = getattr(player, 'attributes', None)
        if attrs is None:
            return

        if not forceRefresh and getattr(attrs, 'personality', None):
            # Personality already set — still backfill flavor if missing,
            # since flavor was added later and existing players need it.
            self.assignFlavor(player, forceRefresh=False)
            return

        ovr = getattr(attrs, 'overallRating', 0) or 70
        attrs.personality = self.engine.assignPersonality(ovr)
        attrs.quirk = None
        if getattr(attrs, 'mood', None) is None:
            attrs.mood = 3
        # Roll flavor alongside personality. Idempotent — only fills if NULL.
        self.assignFlavor(player, forceRefresh=forceRefresh)

    def assignFlavor(self, player, forceRefresh: bool = False) -> None:
        """Assign hometown, favorite, and motto. Idempotent: skips if any
        flavor field is already set unless forceRefresh=True."""
        attrs = getattr(player, 'attributes', None)
        if attrs is None:
            return
        # Skip if any flavor field is already set (treat as a unit)
        if not forceRefresh and getattr(attrs, 'hometown', None):
            return
        personality = getattr(attrs, 'personality', None) or 'chill'
        flavor = self.engine.assignFlavor(personality)
        attrs.hometown = flavor.get('hometown')
        attrs.favorite_category = flavor.get('favorite_category')
        attrs.favorite_item = flavor.get('favorite_item')
        attrs.motto = flavor.get('motto')

    def assignToPlayerPool(self, players: List, forceRefresh: bool = False) -> dict:
        """Bulk assignment with summary stats."""
        from collections import Counter
        personalityCounts: Counter = Counter()
        quirkCounts: Counter = Counter()
        for player in players:
            self.assignPersonality(player, forceRefresh=forceRefresh)
            attrs = getattr(player, 'attributes', None)
            if attrs is None:
                continue
            if attrs.personality:
                personalityCounts[attrs.personality] += 1
            if attrs.quirk:
                quirkCounts[attrs.quirk] += 1
        return {
            'total': len(players),
            'personalities': dict(personalityCounts),
            'quirks': dict(quirkCounts),
        }

    # ------------------------------------------------------------------
    # Mood
    # ------------------------------------------------------------------

    def updateMood(self, player) -> Optional[int]:
        """Recompute mood (1-5) from confidence + determination modifiers."""
        attrs = getattr(player, 'attributes', None)
        if attrs is None:
            return None
        combined = (getattr(attrs, 'confidenceModifier', 0) +
                    getattr(attrs, 'determinationModifier', 0))
        if combined >= 6:
            mood = 5
        elif combined >= 3:
            mood = 4
        elif combined >= -2:
            mood = 3
        elif combined >= -5:
            mood = 2
        else:
            mood = 1
        attrs.mood = mood
        return mood

    def getMoodName(self, player) -> Optional[str]:
        attrs = getattr(player, 'attributes', None)
        if attrs is None:
            return None
        personality = getattr(attrs, 'personality', None)
        mood = getattr(attrs, 'mood', 3) or 3
        return self.engine.getMoodName(personality, mood) if personality else None

    # ------------------------------------------------------------------
    # Reaction firing
    # ------------------------------------------------------------------

    def composeReaction(self, player, gameEventKey: str,
                         ctx: Optional[Dict] = None) -> Optional[Dict]:
        """Compose a play reaction for a player.

        Returns a dict shaped for the WebSocket game feed, or None if no
        line fires (missing personality, missing template, etc).
        """
        attrs = getattr(player, 'attributes', None)
        if attrs is None:
            return None
        personality = getattr(attrs, 'personality', None)
        if not personality:
            return None
        quirk = getattr(attrs, 'quirk', None)

        eventKey, polarity = EVENT_MAP.get(gameEventKey, ('', 'positive'))

        renderCtx = dict(ctx or {})
        renderCtx.setdefault('name', getattr(player, 'name', ''))

        # ⚠️ SPOKEN LINES ONLY (owner, 2026-12-04: *"pare down the reactions to just quotes and not descriptions"*): the
        # broadcast says a play's reaction in a speech bubble over the player (`quote`, without the "Name: " the game
        # page's text carries), so a description ("{name} shrugs so hard it looks rehearsed") has no place in it.
        text = self.engine.composeReaction(personality, quirk, eventKey, polarity, renderCtx, quotesOnly=True)
        if not text:
            return None
        name = renderCtx.get('name') or ''
        quote = text[len(name) + 2:] if name and text.startswith(name + ': ') else text

        payload = {
            'text': text,
            'quote': quote,
            'playerId': getattr(player, 'id', None),
            'playerName': getattr(player, 'name', ''),
            'personality': personality,
            'quirk': quirk,
            'event': gameEventKey,
            'polarity': polarity,                   # a good or bad moment: the face the broadcast shows (`film_live.sayFor`)
        }
        self._recordQuote(player, payload)
        return payload

    def composePolarityReaction(self, player, polarity: str,
                                ctx: Optional[Dict] = None) -> Optional[Dict]:
        """Compose a reaction tied to a polarity rather than a specific game
        event — used for postgame win/loss reactions where the player just
        won/lost the game and we want a generic positive/negative line."""
        attrs = getattr(player, 'attributes', None)
        if attrs is None:
            return None
        personality = getattr(attrs, 'personality', None)
        if not personality:
            return None
        quirk = getattr(attrs, 'quirk', None)

        renderCtx = dict(ctx or {})
        renderCtx.setdefault('name', getattr(player, 'name', ''))

        # ⚠️ ASK FOR THE POSTGAME POOL BY NAME. This used to pass an empty event key, which
        # falls through to positive_generic / negative_generic — pools of reactions to a
        # PLAY. That is why the postgame beat read as more in-game chatter: a player who
        # had just lost a game was "jogging back to the huddle". `won_game` / `lost_game`
        # are the real thing, and they are strict, so a personality that somehow lacks them
        # still degrades to the old generic behaviour rather than falling silent.
        eventKey = 'won_game' if polarity == 'positive' else 'lost_game'
        # ⚠️ SPOKEN LINES ONLY, as a play's reaction (owner, 2026-12-04: *"for player quotes, make sure we're getting the end
        # of game quotes too"*): the broadcast puts them in speech bubbles at the final whistle (`film_live.postgameSays`)
        text = self.engine.composeReaction(personality, quirk, eventKey, polarity, renderCtx, quotesOnly=True)
        if not text:
            return None
        name = renderCtx.get('name') or ''
        quote = text[len(name) + 2:] if name and text.startswith(name + ': ') else text

        team = getattr(player, 'team', None)
        payload = {
            'text': text,
            'playerId': getattr(player, 'id', None),
            'playerName': getattr(player, 'name', ''),
            'teamId': getattr(team, 'id', None) if team else None,
            'teamAbbr': getattr(team, 'abbr', None) if team else None,
            'personality': personality,
            'quirk': quirk,
            'event': 'postgame',
            'quote': quote,
        }
        self._recordQuote(player, payload)
        return payload

    def composeOffDay(self, player, ctx: Optional[Dict] = None) -> Optional[Dict]:
        """Pick a between-games off-day line for a player. These populate the
        highlights feed when no games are live, surfacing personality outside
        the game modal. Returns the same shape as personality reactions.

        Off-day cards in the highlights feed render the player's full name +
        team in a header above the quote. Templates use `{name}` for grammar
        in third-person lines (e.g. "{name} took the long way home"). To
        avoid the full name appearing twice (header + line opening), render
        `{name}` as the first name only — "Joe took the long way home" reads
        natural alongside the "Joe Smith · ABC" header.
        """
        attrs = getattr(player, 'attributes', None)
        if attrs is None:
            return None
        personality = getattr(attrs, 'personality', None)
        if not personality:
            return None
        quirk = getattr(attrs, 'quirk', None)

        fullName = getattr(player, 'name', '') or ''
        firstName = fullName.split(' ', 1)[0] if fullName else ''

        renderCtx = dict(ctx or {})
        renderCtx.setdefault('name', firstName or fullName)

        text = self.engine.pickOffDayLine(personality, renderCtx)
        if not text:
            return None

        team = getattr(player, 'team', None)
        teamId = getattr(team, 'id', None) if team else None
        teamAbbr = getattr(team, 'abbr', None) if team else None

        payload = {
            'text': text,
            'playerId': getattr(player, 'id', None),
            'playerName': getattr(player, 'name', ''),
            'teamId': teamId,
            'teamAbbr': teamAbbr,
            'personality': personality,
            'quirk': quirk,
            'event': 'off_day',
        }
        self._recordQuote(player, payload)
        return payload

    def pickSidelineCutaway(self, player, ctx: Optional[Dict] = None) -> Optional[Dict]:
        """Pick a downtime sideline cutaway for a player."""
        attrs = getattr(player, 'attributes', None)
        if attrs is None:
            return None
        personality = getattr(attrs, 'personality', None)
        if not personality:
            return None
        quirk = getattr(attrs, 'quirk', None)

        renderCtx = dict(ctx or {})
        renderCtx.setdefault('name', getattr(player, 'name', ''))

        text = self.engine.pickSidelineCutaway(personality, quirk, renderCtx)
        if not text:
            return None

        team = getattr(player, 'team', None)
        teamId = getattr(team, 'id', None) if team else None
        teamAbbr = getattr(team, 'abbr', None) if team else None

        payload = {
            'text': text,
            'playerId': getattr(player, 'id', None),
            'playerName': getattr(player, 'name', ''),
            'teamId': teamId,
            'teamAbbr': teamAbbr,
            'personality': personality,
            'quirk': quirk,
            'event': 'sideline',
        }
        self._recordQuote(player, payload)
        return payload

    # ------------------------------------------------------------------
    # Hot-reload (development helper)
    # ------------------------------------------------------------------

    def reloadTemplates(self) -> None:
        self.engine.reload()
