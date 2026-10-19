"""Player development service for offseason training.

Career-arc model: each player has a PEAK season (a jittered fraction of their
longevity). They RISE toward peak, PLATEAU, then DECLINE — and the decline is
decoupled from the retirement clock so it actually manifests while the player is
still rostered. The phase sign (up vs down) is INTRINSIC to where the player is
in their arc; coach playerDevelopment + market tier (devBias) only modulate how
fast/much a RISING player climbs (their realized peak height), never reversing
the aging decline. This replaces the old prime/decline binary that let ratings
ratchet upward forever (the league inflated to all-5-star by ~season 9).
"""

import random
from random import randint
from typing import Dict, Any
from dataclasses import dataclass
from enum import Enum
from constants import (
    MIN_ATTRIBUTE_VALUE, MAX_ATTRIBUTE_VALUE,
    DEV_PEAK_FRACTION_LOW, DEV_PEAK_FRACTION_HIGH, DEV_PEAK_SEASON_MIN,
    DEV_RISE_RANGE, DEV_PEAK_RANGE, DEV_DECLINE_RANGE,
    DEV_DECLINE_STEEPEN_PER_SEASON, DEV_DECLINE_PAST_LONGEVITY_KICK,
    DEV_DECLINE_MAX_STEEPEN, DEV_PROSPECT_SPREAD, DEV_PROSPECT_SEASONS,
    DEV_ATTRIBUTE_FLOOR, DEV_DECLINE_FACTOR_LOW, DEV_DECLINE_FACTOR_HIGH,
    DEV_DECLINE_FACTOR_MODE,
    DEV_OVERSHOOT_BASE_CHANCE, DEV_OVERSHOOT_BIAS_PER_POINT,
)
from logger_config import get_logger

logger = get_logger("floosball.development")


class CareerPhase(Enum):
    RISING = "rising"
    PEAK = "peak"
    DECLINING = "declining"


@dataclass
class DevContext:
    """Everything the per-attribute change needs for one player this offseason."""
    phase: CareerPhase
    intensity: int        # decline steepening (0 while rising/at peak)
    isProspect: bool      # boom/bust volatility
    devBias: int          # coach + market-tier push (applied to the climb only)
    declineFactor: float = 1.0  # per-player decline severity (gentle..cliff)


class PlayerDevelopment:
    """Service class for handling player development during offseason."""

    @staticmethod
    def peakSeason(player: Any) -> int:
        """The season a player peaks — a jittered fraction of longevity, stable
        per player (seeded off id) so it doesn't wander between offseasons. No
        DB storage needed."""
        attrs = getattr(player, 'attributes', None)
        longevity = getattr(attrs, 'longevity', 6) if attrs else 6
        pid = getattr(player, 'id', None)
        seed = int(pid) if pid else (abs(hash(getattr(player, 'name', ''))) % (2 ** 31))
        rng = random.Random((seed * 2654435761) & 0xFFFFFFFF)
        frac = rng.uniform(DEV_PEAK_FRACTION_LOW, DEV_PEAK_FRACTION_HIGH)
        return max(DEV_PEAK_SEASON_MIN, round(longevity * frac))

    @staticmethod
    def declineProfile(player: Any) -> float:
        """Per-player decline severity, stable per player (seeded off id, and mixed
        independently of peak timing). Low = ages gracefully / good for a long career;
        ~1.0 = a normal gradual slide; high = falls off a cliff. So not every player
        follows the same arc. No DB storage needed."""
        pid = getattr(player, 'id', None)
        seed = int(pid) if pid else (abs(hash(getattr(player, 'name', ''))) % (2 ** 31))
        rng = random.Random((seed * 1099087573 + 12345) & 0xFFFFFFFF)
        # Triangular around MODE so most players are gradual decliners, with the
        # ageless (low) and cliff (high) ends as rarer tails.
        return rng.triangular(DEV_DECLINE_FACTOR_LOW, DEV_DECLINE_FACTOR_HIGH,
                              DEV_DECLINE_FACTOR_MODE)

    @staticmethod
    def careerContext(player: Any, devBias: int, peak: int = None) -> DevContext:
        """Resolve the player's current arc phase + decline steepening. `peak` overrides his peak season (a base's own,
        `base_attributes.developBases`)."""
        seasons = getattr(player, 'seasonsPlayed', 0) or 0
        attrs = getattr(player, 'attributes', None)
        longevity = getattr(attrs, 'longevity', 6) if attrs else 6
        peak = PlayerDevelopment.peakSeason(player) if peak is None else peak
        isProspect = (
            bool(getattr(player, 'is_prospect', False))
            or seasons <= DEV_PROSPECT_SEASONS
        )

        if seasons < peak:
            phase = CareerPhase.RISING
            intensity = 0
        elif seasons == peak:
            phase = CareerPhase.PEAK
            intensity = 0
        else:
            phase = CareerPhase.DECLINING
            steepen = (seasons - peak) * DEV_DECLINE_STEEPEN_PER_SEASON
            if seasons > longevity:
                steepen += DEV_DECLINE_PAST_LONGEVITY_KICK
            intensity = min(DEV_DECLINE_MAX_STEEPEN, steepen)

        return DevContext(phase=phase, intensity=intensity,
                          isProspect=isProspect, devBias=devBias,
                          declineFactor=PlayerDevelopment.declineProfile(player))

    @staticmethod
    def developAttribute(current: int, trueSkill: int, potential: int, ctx: DevContext) -> int:
        """Apply one offseason's change to a single trained attribute.

        Phase sets the base direction; devBias accelerates the climb (rising
        only); prospects get a boom/bust spread.

        Growth is capped at the player's TRUE SKILL (the mature target they
        reliably develop into) — NOT their potential. Each non-declining season
        there's a gated chance (raised by devBias) that the player OVERSHOOTS,
        lifting the cap to their potential ceiling for that season — the rare
        overachiever who exceeds projection. Decline is uncapped on the downside
        down to DEV_ATTRIBUTE_FLOOR. (trueSkill <= 0 → no true-skill data; fall
        back to the potential ceiling so unmapped/legacy attrs still behave.)
        """
        change = PlayerDevelopment.developmentChange(current, trueSkill, potential, ctx)
        return max(DEV_ATTRIBUTE_FLOOR, min(MAX_ATTRIBUTE_VALUE, current + round(change)))

    @staticmethod
    def developmentChange(current, trueSkill, potential, ctx: DevContext, rise: float = 1.0,
                          decline: float = 1.0) -> float:
        """One offseason's change to one attribute (`developAttribute`), unclamped. `rise` scales a gain and `decline` a
        post-peak loss -- a base's own pace (`base_attributes.AGING`); 1.0 / 1.0 is the old single arc."""
        if ctx.phase == CareerPhase.RISING:
            lo, hi = DEV_RISE_RANGE
            lo += ctx.devBias
            hi += ctx.devBias
        elif ctx.phase == CareerPhase.PEAK:
            lo, hi = DEV_PEAK_RANGE
        else:  # DECLINING — intrinsic aging, devBias deliberately NOT applied
            lo, hi = DEV_DECLINE_RANGE
            lo -= ctx.intensity
            hi -= ctx.intensity

        if ctx.isProspect:
            # Boom/bust: widen both tails; good dev skews the top tail up.
            lo -= DEV_PROSPECT_SPREAD
            hi += DEV_PROSPECT_SPREAD + max(0, ctx.devBias)

        change = randint(lo, hi)
        # Per-player decline severity: scale the drop so some players age gracefully
        # and others fall off a cliff, instead of every vet following the same arc.
        # Downside only — the rare early-decline uptick isn't amplified.
        if ctx.phase == CareerPhase.DECLINING and change < 0:
            change = change * ctx.declineFactor * decline
            if decline == 1.0:
                change = round(change)
        elif change > 0:
            change = change * rise
        # Positive growth is capped at TRUE SKILL (the reliable target). A gated
        # per-season overshoot roll — likelier with good coaching/facilities —
        # lifts the cap to the potential ceiling, letting a few players exceed
        # their projection. Declining players never overshoot. Decline is
        # uncapped on the downside (to the floor).
        if change > 0:
            ceiling = trueSkill if trueSkill and trueSkill > 0 else potential
            if ctx.phase != CareerPhase.DECLINING and potential > ceiling:
                overshootChance = DEV_OVERSHOOT_BASE_CHANCE + max(0, ctx.devBias) * DEV_OVERSHOOT_BIAS_PER_POINT
                if random.random() < overshootChance:
                    ceiling = potential
            change = min(change, max(0, ceiling - current))
        return change

    @staticmethod
    def update_intangible_attributes(attributes: Any) -> None:
        """Update attitude and discipline with small random changes."""
        attributes.attitude = max(0, min(100, attributes.attitude + randint(-5, 5)))
        attributes.discipline = max(0, min(100, attributes.discipline + randint(-5, 5)))
        if hasattr(attributes, 'calculateIntangibles'):
            attributes.calculateIntangibles()

    @staticmethod
    def _dev(attributes: Any, attrName: str, trueSkillName: str, potentialName: str, ctx: DevContext) -> None:
        """Develop one named attribute in place — climbs toward true skill,
        overshoots toward potential on a gated roll."""
        current = getattr(attributes, attrName, 0)
        trueSkill = getattr(attributes, trueSkillName, 0)
        potential = getattr(attributes, potentialName, MAX_ATTRIBUTE_VALUE)
        setattr(attributes, attrName,
                PlayerDevelopment.developAttribute(current, trueSkill, potential, ctx))

    @staticmethod
    def develop_quarterback_attributes(attributes: Any, ctx: DevContext) -> None:
        PlayerDevelopment._dev(attributes, 'armStrength', 'trueSkillArmStrength', 'potentialArmStrength', ctx)
        PlayerDevelopment._dev(attributes, 'accuracy', 'trueSkillAccuracy', 'potentialAccuracy', ctx)
        PlayerDevelopment._dev(attributes, 'agility', 'trueSkillAgility', 'potentialAgility', ctx)

    @staticmethod
    def develop_skill_position_attributes(attributes: Any, position_type: str, ctx: DevContext) -> None:
        PlayerDevelopment._dev(attributes, 'speed', 'trueSkillSpeed', 'potentialSpeed', ctx)
        if position_type == "RB":
            PlayerDevelopment._dev(attributes, 'power', 'trueSkillPower', 'potentialPower', ctx)
        else:  # WR / TE
            PlayerDevelopment._dev(attributes, 'hands', 'trueSkillHands', 'potentialHands', ctx)
        PlayerDevelopment._dev(attributes, 'agility', 'trueSkillAgility', 'potentialAgility', ctx)
        PlayerDevelopment._dev(attributes, 'reach', 'trueSkillReach', 'potentialReach', ctx)

    @staticmethod
    def develop_kicker_attributes(attributes: Any, ctx: DevContext) -> None:
        PlayerDevelopment._dev(attributes, 'legStrength', 'trueSkillLegStrength', 'potentialLegStrength', ctx)
        PlayerDevelopment._dev(attributes, 'accuracy', 'trueSkillAccuracy', 'potentialAccuracy', ctx)

    @staticmethod
    def selfDevelopmentBias(player: Any) -> int:
        """Development bias for an UNROSTERED player, from their own mental
        makeup rather than a coach's `playerDevelopment`.

        A free agent has no staff, so what improvement they make comes down to
        whether they keep themselves sharp — discipline, focus, resilience and
        self-belief. Mapped onto the same scale coaches use so the two are
        directly comparable, then damped (FA_SELF_DEV_SCALE) because training
        alone is genuinely less effective than being coached, and floored at
        FA_SELF_DEV_MIN so sitting in the pool is stagnation, never decay.
        """
        from constants import (FA_SELF_DEV_ATTRS, FA_SELF_DEV_SCALE, FA_SELF_DEV_MIN,
                               FA_SELF_DEV_YEARS_BONUS, FA_SELF_DEV_YEARS_CAP,
                               FA_SELF_DEV_TOTAL_CAP)
        attrs = getattr(player, 'attributes', None)
        if attrs is None:
            return FA_SELF_DEV_MIN

        # ⚠️ THE UNSIGNED YEARS TERM IS WHAT STOPS THE POOL BEING A HOLDING PEN. The
        # floor above means an unsigned player stagnates rather than declines, but a GM
        # signs by comparing against an incumbent, so a player who stagnates below that
        # bar misses again next season and every season after — the pool then only ever
        # drains through retirement. Each season unsigned adds to their own bias, on the
        # reading that a player with nothing else to do works at it.
        #
        # ⚠️ Self-limiting rather than tuned: it accrues ONLY while unsigned, and
        # signing resets `freeAgentYears` to 0. Capped so nobody trains their way into a
        # superstar from the pool — the road back is meant to be real, not a shortcut
        # that beats being coached.
        years = int(getattr(player, 'freeAgentYears', 0) or 0)
        yearsBonus = min(years * FA_SELF_DEV_YEARS_BONUS, FA_SELF_DEV_YEARS_CAP)

        vals = [float(getattr(attrs, a, 0) or 0) for a in FA_SELF_DEV_ATTRS]
        vals = [v for v in vals if v > 0]
        if not vals:
            return max(FA_SELF_DEV_MIN, min(int(yearsBonus), FA_SELF_DEV_TOTAL_CAP))
        selfDrive = sum(vals) / len(vals)
        bias = round((selfDrive - 60) / 10 * FA_SELF_DEV_SCALE) + yearsBonus
        # Clamped to the best coach in the league. Without this the years term stacks on
        # top of self-drive and going unsigned outperforms being coached.
        bias = min(bias, FA_SELF_DEV_TOTAL_CAP)
        return max(FA_SELF_DEV_MIN, int(bias))

    @staticmethod
    def apply_offseason_training(player: Any, position_type: str = None,
                                 coachDevRating: int = None, fundingDevBonus: int = 0) -> Dict[str, Any]:
        """Apply one offseason's training to a player.

        coachDevRating (0-100): coach's playerDevelopment attribute.
        fundingDevBonus: Training Facility bonus (0..2.0, fractional per level).
        Together they form devBias, which accelerates a RISING player's climb (and
        skews prospect booms) but does NOT slow the aging decline.
        Returns a dict of development details for logging.
        """
        try:
            # devBias: coach (60→0, 80→+2, 100→+4) + Training Facility bonus.
            # The facility bonus is fractional per level (every level a real step);
            # resolve it to an integer probabilistically so devBias stays
            # randint-safe while each level still scales the EXPECTED bias
            # (e.g. 0.4 → +1 forty percent of the time).
            fb = float(fundingDevBonus or 0)
            fundingInt = int(fb // 1)
            frac = fb - fundingInt
            if frac > 0 and random.random() < frac:
                fundingInt += 1
            if coachDevRating is None:
                # UNROSTERED: no staff, so the player trains off their own
                # makeup. Floored at zero — being unsigned must never be worse
                # than having a bad coach, which is what the old default-50
                # fallback produced (devBias -1). No facility bonus either:
                # they have no facility.
                devBias = PlayerDevelopment.selfDevelopmentBias(player)
            else:
                devBias = round((coachDevRating - 60) / 10) + fundingInt

            PlayerDevelopment.update_intangible_attributes(player.attributes)

            # ⚠️ THE LATE BLOOM FIRES BEFORE THE SEASON'S GROWTH, so the new trueSkill is
            # the target this very offseason rather than one wasted year later.
            #
            # ⚠️ IT FIRES ON A ROLL, NOT ON THE FIRST DEVELOPMENT SEASON. Always-year-one
            # would make every bloomer identical and, worse, make the scouted band jump at
            # a predictable moment — a reader would learn that the season-one jump IS the
            # tell. A roll spreads it across the window.
            bloomed = 0
            if int(getattr(player, 'lateBloomPending', 0) or 0) > 0:
                from constants import LATE_BLOOM_FIRE_BASE, LATE_BLOOM_FIRE_PER_BIAS
                # ⚠️ THE ENVIRONMENT DECIDES THE ODDS (owner). `devBias` is the coach's
                # playerDevelopment plus the Training Facility bonus, already computed
                # above — so a well-run team develops the talent it drafted and a poorly-run
                # one can lose a player it never knew it had, since the bloom has to fire
                # inside the window or he walks.
                fire = LATE_BLOOM_FIRE_BASE + max(0, devBias) * LATE_BLOOM_FIRE_PER_BIAS
                if random.random() < fire:
                    bloomed = player.applyLateBloom()
                    if bloomed:
                        logger.info(
                            f"LATE BLOOM: {getattr(player, 'name', '?')} gains +{bloomed} "
                            f"on every trained attribute (dev bias {devBias}); "
                            f"nobody scouted this")

            ctx = PlayerDevelopment.careerContext(player, devBias)

            # Snapshot the trained attributes for change-logging.
            tracked = {
                "QB": ['armStrength', 'accuracy', 'agility'],
                "RB": ['speed', 'power', 'agility', 'reach'],
                "WR": ['speed', 'hands', 'agility', 'reach'],
                "TE": ['speed', 'hands', 'agility', 'reach'],
                "K":  ['legStrength', 'accuracy'],
            }.get(position_type, [])
            original_values = {a: getattr(player.attributes, a, 0) for a in tracked}

            import base_attributes as _BA
            if _BA.hasBases(player):
                # ⚠️ HIS BASES DEVELOP, EACH ON ITS OWN CLOCK, AND HIS SKILLS FOLLOW (`base_attributes.developBases`):
                # the mind too, which the old arc never moved.
                _BA.developBases(player, devBias)
            elif position_type == "QB":
                PlayerDevelopment.develop_quarterback_attributes(player.attributes, ctx)
            elif position_type in ("RB", "WR", "TE"):
                PlayerDevelopment.develop_skill_position_attributes(player.attributes, position_type, ctx)
            elif position_type == "K":
                PlayerDevelopment.develop_kicker_attributes(player.attributes, ctx)

            changes = {}
            for attr, original in original_values.items():
                new_value = getattr(player.attributes, attr, original)
                if new_value != original:
                    changes[attr] = {'from': original, 'to': new_value, 'change': new_value - original}

            logger.info(
                f"Player {getattr(player, 'name', '?')} dev "
                f"[{ctx.phase.value}{'/prospect' if ctx.isProspect else ''}"
                f"{f'/int{ctx.intensity}' if ctx.intensity else ''}, bias {devBias}]: {changes}"
            )

            return {
                'lateBloom': bloomed,
                'player_name': getattr(player, 'name', 'Unknown'),
                'position': position_type,
                'phase': ctx.phase.value,
                'is_prospect': ctx.isProspect,
                'dev_bias': devBias,
                'changes': changes,
            }

        except Exception as e:
            logger.error(f"Error in offseason training for player {getattr(player, 'name', 'Unknown')}: {e}")
            return {'player_name': getattr(player, 'name', 'Unknown'), 'error': str(e)}
