# Env-override helper — several balance levers below can be A/B'd from the
# environment without editing this file. Imported here so every such lever,
# wherever it sits in the file, can read it.
import os as _os

# Game Constants
GAME_MAX_PLAYS = 132
PLAYS_TO_FOURTH_QUARTER = 100
PLAYS_TO_THIRD_QUARTER = 66
FOURTH_QUARTER_START = 100

# Rating System Constants
RATING_SCALE_MIN = 60
RATING_SCALE_MAX = 100
RATING_RANGE = 40  # (RATING_SCALE_MAX - RATING_SCALE_MIN)
STARS_MAX = 4
STARS_MIN = 1

# Pressure Calculations
PRESSURE_BASE = 20
PRESSURE_MAX_ADDITIONAL = 20
PRESSURE_CALCULATION_DIVISOR = 33

# Probability Calculations
ELO_DIVISOR = 400
FIELD_LENGTH = 100

# Player Development
MIN_ATTRIBUTE_VALUE = 60
MAX_ATTRIBUTE_VALUE = 100

# ---- Rating generation: parity + prospect true-skill model (docs/PARITY_PROSPECT_PLAN.md) ----
# The generated attribute distribution now defines a player's TRUE SKILL — the
# mature level they reliably develop INTO, not their entry level. Three tiers:
#   current (plays now) <= trueSkill (mature target) <= potential (rare ceiling).
# Calibrated to a 14-season fresh sim (whole active pool): (76,8) settled ~8%
# 4-5-star / mean 74 with ZERO creep; (78,10) lands the steady-state ~16-17% (in
# the 15-20% target) with a wider spread (healthy scrub tail for differentiation).
# The mean only shifts the FIXED distribution up — it does not affect the no-creep
# mechanism (the dev arc caps growth at true skill regardless).
GEN_TRUESKILL_MEAN = 78
GEN_TRUESKILL_STD = 10
# potential = trueSkill + randint(0, POTENTIAL_HEADROOM). Narrowed from the old
# 30: true skill is the reliable target; potential is the occasional overshoot.
POTENTIAL_HEADROOM = 15

# ---- The late bloomer ----
# ⚠️ WITHOUT THIS THE STORY IS IMPOSSIBLE, NOT MERELY RARE. Measured over 4,000 generated
# prospects: `corr(draft rating, ceiling) = 0.918`, and ceiling minus draft rating is a
# band of median +9 with a standard deviation of **3.0**. Of 1,275 prospects drafted at 66
# or below, **not one** could ever reach 90; of 2,199 at 70 or below, none. The cause is
# structural rather than a tuning miss: `potential = trueSkill + randint(0, HEADROOM)` is
# drawn PER ATTRIBUTE, and the composite rating averages three or four of those independent
# draws, so the central limit crushes the spread. A low pick is capped by arithmetic.
#
# ⚠️ THE BLOOM IS ONE DRAW SHARED BY EVERY ATTRIBUTE, which is the whole fix. Another
# per-attribute roll would be averaged away exactly like the first one.
#
# ⚠️ AND IT IS LATENT: it does NOT touch `potentialX` at generation. `prospect_scouting`
# derives its band from `computeCeilingRating()`, which reads `potentialX` — so a bloom
# applied up front would show up in every team's scouted range and the player would go
# first overall, which is the opposite of the story. It is held as a hidden number and
# applied during a development season, after the draft, after teams have committed.
LATE_BLOOM_ENABLED = False   # retired 2026-10-30: folded into PROSPECT_TALENT_* (the upper tail), see below. Pending blooms already rolled still fire.
# Per prospect, at class generation. At a 32-player class this is ~0.6 a season.
LATE_BLOOM_CHANCE = 0.02
# Points added to trueSkill AND potential on every trained attribute when it fires.
# ⚠️ TRUE SKILL AS WELL AS POTENTIAL. Raising potential alone would leave the player
# reaching it only through the gated overshoot roll, which mostly does not happen — he
# would carry a ceiling nobody ever sees.
# ⚠️ SIZED AGAINST THE COMPOSITE, NOT THE ATTRIBUTES. A bloom of +14 on every trained
# attribute moves the displayed rating only +8, because `playerRating` is
# `(skillRating*3 + playMaking + xFactor)/5` and playMaking/xFactor are NOT trained — so
# the bloom reaches three fifths of the number. At +14 the gain was indistinguishable from
# the ordinary development band (median +9), which is to say invisible. Measured per
# attribute -> composite: +20 -> ~12, +32 -> ~19.
LATE_BLOOM_MIN, LATE_BLOOM_MAX = 20, 32
# Chance per development season that a pending bloom fires, so it lands at an unpredictable
# point in the window rather than always in year one.
#
# ⚠️ IT SCALES WITH THE DEVELOPMENT ENVIRONMENT (owner): a good coach and good facilities
# make the bloom far likelier, a poor pair make it a long shot. `devBias` already carries
# exactly that quantity — coach `playerDevelopment` (60 -> 0, 80 -> +2, 100 -> +4) plus the
# Training Facility bonus — so the chance rides it rather than inventing a second reading of
# the same thing.
#
# ⚠️ LESS PROBABLE, NEVER IMPOSSIBLE. A floor keeps a badly-run team from being a hard wall,
# so the talent is squandered by the odds rather than by a rule. And because the bloom must
# fire inside the development window or the prospect walks, a poorly-run team genuinely does
# lose players it never knew it had: at devBias 0 the chance across a 3-season window is
# about 27%, against about 87% at devBias 4.
LATE_BLOOM_FIRE_BASE = 0.10
LATE_BLOOM_FIRE_PER_BIAS = 0.10
# Rookies/prospects DEBUT this many attribute points below their true skill and
# develop up into it over their early seasons (~6-9 rating pts; calibrate). A
# future 5-star looks like a solid 3-4-star as a rookie. Founding/FA-generated
# (non-rookie) players skip the discount — they enter already at their level.
PROSPECT_ENTRY_DISCOUNT = 11

# ── Prospect uncertainty (docs/PROSPECT_UNCERTAINTY_PLAN.md, owner 2026-10-30) ──────────
# A prospect's projection was his destiny: every trained attribute climbed to a fixed
# trueSkill cap that fans and (within a few points) every GM could read, so redrafting a
# class five seasons later kept the #1 pick 85% of the time and nobody from the last five
# picks ever rose into the 5-15 range (NFL 2000-15, same test: 26% and 67%). Two sources
# of uncertainty now, split three quarters / one quarter (owner):
#
# HIDDEN TALENT (what good scouts can see). At class generation every prospect draws a
# shift `talentShift`, in attribute points, added to every trained attribute's trueSkill
# AND potential (one shared draw, like the old late bloom: per-attribute draws average
# away). The public consensus is computed as if it were 0; a team sees `vision` of it.
# A two-part mixture: most prospects near 0 (CORE), a few far out (TAIL), either sign,
# so most picks are roughly right and a few are badly wrong. Mean zero, so the league's
# talent does not drift.
PROSPECT_TALENT_SHIFT_ENABLED = True
PROSPECT_TALENT_CORE_SD = float(_os.environ.get('FLOOS_TALENT_CORE_SD', '7.0'))
PROSPECT_TALENT_TAIL_SHARE = float(_os.environ.get('FLOOS_TALENT_TAIL_SHARE', '0.3'))
PROSPECT_TALENT_TAIL_SD = float(_os.environ.get('FLOOS_TALENT_TAIL_SD', '20.0'))
PROSPECT_TALENT_SHIFT_MAX = 30          # clamp, attribute points
# ⚠️ SIZED BY THE REDRAFT TEST (prospect_redraft_check.py, 2 seeds x 40 classes, average
# environment), against the NFL reference: the consensus board keeps its #1 30-33% of the
# time (NFL 26%), has a last-5 pick rise into 5-15 in 45-47% of classes (67%), drops 12-14%
# of top-5 picks below 16th (8%), and ranks the redraft at 0.56-0.57 (0.56). An elite scout
# ranks it at 0.86-0.88. About two thirds of the reshuffle is visible to an elite scout, not
# the three quarters asked for: the development noise the engine already had (old model
# 0.94) caps what any read can see, and shrinking DEV_LUCK_SD further barely moved it.
# How much of the shift the public has seen, by career seasons (pro + pipeline). Revealed
# gradually as he develops (owner: gradual, no reveal moment). Index past the end = 1.0.
PROSPECT_TALENT_REVEALED = [0.0, 0.35, 0.65, 0.85, 1.0]
# What fans are shown is a RANGE, not a forecast (owner, 2026-11-02: "the prospect's future is
# unknown"). It is the consensus projection widened by the hidden talent the public cannot see
# yet: +/- PROSPECT_RANGE_SPREAD attribute points (the interval holding 80% of the hidden-talent
# mixture above) times the share still unrevealed, so it is widest on draft day and closes to one
# number as a player develops (`Player.projectionRange`). Development luck is left out: at
# DEV_LUCK_SD 0.8 a season it is about a rating point over a career.
PROSPECT_RANGE_SPREAD = 13.0
#
# DEVELOPMENT LUCK (what nobody can see). Each offseason a RISING player's trueSkill and
# potential take one shared step: N(drift, DEV_LUCK_SD), drift = (devBias - the league's
# average devBias) x DEV_LUCK_DRIFT_PER_BIAS. A good coach + Training Facility pushes a
# player toward his upside, a poor one wastes it (owner: the environment changes the
# outcome). Zero on average at an average environment.
DEV_LUCK_ENABLED = True
# ⚠️ TALENT HAS TO SHOW UP INSIDE THE REVEAL WINDOW. A diamond with +20 hidden sits ~31
# points under his true level at debut against everyone else's PROSPECT_ENTRY_DISCOUNT
# (11), and the ordinary rising range (DEV_RISE_RANGE + devBias, ~+5 a season) cannot close
# that in five seasons, so he was still climbing when the redraft judged him and an elite
# scout read the class no better than an average one (0.83 rank correlation each). A
# rising attribute further below its trueSkill than the debut gap grows faster by
# DEV_CATCHUP_RATE of the excess a season (PlayerDevelopment._settle). An ordinary
# prospect sits inside the gap and is untouched.
DEV_CATCHUP_GAP = 11
DEV_CATCHUP_RATE = float(_os.environ.get('FLOOS_DEV_CATCHUP', '0.35'))
DEV_LUCK_SD = float(_os.environ.get('FLOOS_DEV_LUCK_SD', '0.8'))
DEV_LUCK_DRIFT_PER_BIAS = float(_os.environ.get('FLOOS_DEV_LUCK_DRIFT', '0.6'))
DEV_LUCK_NEUTRAL_BIAS = 3.4             # fallback only: the offseason sets PlayerDevelopment.leagueNeutralBias to the league's live mean (prod ~3.4, 2026-10-30)
#
# THE DEVELOPMENT ENVIRONMENT: coach 40%, Training Facility 60% (owner, 2026-10-30: fans
# control the facilities and not the coach, so the facilities must carry more). devBias =
# coach part (DEV_BIAS_COACH_MAX x (playerDevelopment - 60) / 40) + the Training level's
# FACILITY_CATALOG value (0..3.6). Same maximum (6) and, at 2026-10-30 levels, the same
# league average (~3.4) as the old coach 0-4 + facility 0-2, so players do not grow faster
# or slower on average. See player_development.developmentBias.
DEV_BIAS_COACH_MAX = 2.4
# THE SCOUTING READ: coach 40%, Scouting Department 60%, the same reasoning. vision =
# SCOUT_VISION_COACH_SHARE x coach lean + (1 - share) x the department's FACILITY_CATALOG
# value (0..1). Best coach + level 5 sees everything; worst coach + level 5 sees 60%.
SCOUT_VISION_COACH_SHARE = 0.4
# ⚠️ AND A FLOOR (owner, 2026-10-31: soften the drop). Vision feeds EVERY GM read, free
# agents and re-signs included, and with no floor the league average fell from ~0.78 to
# ~0.49 at season-11 levels (eight teams with no department read at the coach's 40%
# alone). Every GM now reads at least SCOUT_VISION_FLOOR; the 40/60 coach/department split
# applies to the rest: worst coach + no department 0.25, best coach + none 0.55, worst
# coach + level 5 0.70, best + level 5 1.0. League average ~0.62.
SCOUT_VISION_FLOOR = 0.25
#
# THE CLASS IS BIGGER THAN THE DRAFT (owner, 2026-10-30): ROOKIE_CLASS_PER_TEAM prospects
# per team, so the last picks are real choices and a diamond has somewhere to hide. The
# undrafted wash out (removed, name back to the pool), except as many at each position as
# that position needs to stay at the supply floor, who become free agents
# (playerManager.washOutUndrafted). Without that a low-value position (kickers) would be
# washed out every year and the floor would generate replacements with fresh names.
ROOKIE_CLASS_PER_TEAM = 1.5

# ---- Career-arc development (player_development.py) ----
# Players rise toward a per-player PEAK season (a jittered fraction of their
# longevity), plateau, then decline — decline is decoupled from the retirement
# clock so it actually shows. The phase SIGN is intrinsic (seasonsPlayed vs
# peakSeason); coach playerDevelopment + market tier (devBias) only modulate how
# fast/much a RISING player climbs (= realized peak height), never reversing the
# decline. This replaces the old prime/decline binary that let ratings ratchet
# upward forever (league inflated to all-5-star by ~season 9).
DEV_PEAK_FRACTION_LOW = 0.55     # peak season ≈ this..HIGH × longevity, jittered per player
DEV_PEAK_FRACTION_HIGH = 0.65
DEV_PEAK_SEASON_MIN = 2          # even short-longevity players get a brief rise
DEV_PRIME_WINDOW = 1             # seasons either side of peak still counted as "prime" (career-stage display)
# Per-attribute change ranges (min, max) BEFORE devBias / ceiling cap / prospect spread.
DEV_RISE_RANGE = (-1, 5)         # pre-peak: skews up (devBias added here)
DEV_PEAK_RANGE = (-2, 2)         # at peak: roughly flat
DEV_DECLINE_RANGE = (-5, 1)      # post-peak base: skews down (steepens over time)
# Decline steepens with seasons past peak; each season shifts the range down by
# this, plus an extra kick once past longevity, capped so it can't run away.
DEV_DECLINE_STEEPEN_PER_SEASON = 1
DEV_DECLINE_PAST_LONGEVITY_KICK = 2
DEV_DECLINE_MAX_STEEPEN = 6
# Per-player decline SEVERITY multiplier (stable per player, seeded off id) so not
# everyone follows the same arc. Low end = ages gracefully, good for a long career;
# ~MODE = a normal gradual decline; high end = falls off a cliff. The whole decline
# (base + steepening) scales by this on the downside only. Drawn triangular around
# MODE so a GRADUAL falloff is the common case and the ageless/cliff tails are rarer.
DEV_DECLINE_FACTOR_LOW = 0.3
DEV_DECLINE_FACTOR_HIGH = 1.5
DEV_DECLINE_FACTOR_MODE = 0.85
# Prospects / early-career players are boom-or-bust: widen both ends; good dev
# (positive devBias) skews the spread toward boom.
DEV_PROSPECT_SPREAD = 4
DEV_PROSPECT_SEASONS = 1         # career seasons (pro + pipeline) <= this → volatile
# A rising player climbs reliably toward their TRUE SKILL (the growth cap). Each
# non-declining season there's a gated chance they OVERSHOOT past true skill
# toward their potential ceiling — the overachiever who exceeds projection. Good
# coaching/facilities (devBias) raise the odds. Most players settle at true skill.
# See docs/PARITY_PROSPECT_PLAN.md. NOTE: DEV_RISE_RANGE is intentionally NOT
# flattened — the true-skill cap is the parity lever; the rise rate just sets how
# fast a rookie closes the entry discount (~2-3 seasons).
DEV_OVERSHOOT_BASE_CHANCE = 0.12     # per rising/peak season, per attribute
DEV_OVERSHOOT_BIAS_PER_POINT = 0.05  # each devBias point added to that chance
# Two floors on a declining skill attribute; the higher one holds (owner, 2026-10-09).
# Without them decline ran until retirement, ending only at an absolute floor of 55.
#   - Absolute: no skill attribute is pushed below this, matching the lowest
#     generated value (MIN_ATTRIBUTE_VALUE).
#   - Relative: a declining attribute keeps at least this share of the highest value
#     it ever reached (`peak*` on PlayerAttributes), so a star ages into a solid
#     veteran rather than a replacement-level one.
# Neither LIFTS an attribute already below it (a prospect who debuts under 60, or a
# veteran who aged past the line before the floor existed); they only stop it falling.
DEV_ATTRIBUTE_FLOOR = 60
DEV_PEAK_FLOOR_FRACTION = 0.80

# Random Generation Ranges
TIER_S_MIN = 95
TIER_S_MAX = 100
TIER_D_MIN = 60
TIER_D_MAX = 74

# Performance Calculations
PERCENTAGE_MULTIPLIER = 100

# Skill Rating Calculations
OFFENSE_CONTRIBUTION_WEIGHT = 0.6
DEFENSE_CONTRIBUTION_WEIGHT = 0.4
STAGE1_OFFENSE_WEIGHT = 0.9
STAGE2_SPEED_AGILITY_WEIGHT = 1.2

# Normalization factors for different calculations
NORMALIZATION_FACTOR = 100

# Game clock
QUARTER_SECONDS = 900           # 15 minutes per quarter
KNEEL_DRAIN_SECONDS = 40        # Clock seconds consumed by a kneel play
SPIKE_CLOCK_THRESHOLD = 120     # Seconds remaining that triggers a spike consideration
TIMEOUT_CLOCK_THRESHOLD = 120   # Seconds remaining that triggers timeout / end-of-half FG logic

# Field & scoring rules
FG_SNAP_DISTANCE = 17           # Yards added to line-of-scrimmage for snap + hold on FG attempts
FG_MIN_ATTEMPT_PROB = 0.20      # Coaches attempt FG if estimated make probability >= 20% (replaces hard ratio cutoff)
YARDS_TO_FIRST_DOWN = 10        # Standard yards needed for a first down
CLOSE_GAME_SCORE_THRESHOLD = 8  # Point differential considered a close game for late-game strategy

# Interception model (calculateCatchProbability).
# ⚠️ AN INTERCEPTION IS A DEFENDER IN REACH OF THE BALL, AND THERE ARE TWO WAYS TO GET THERE
# (Play.calculateCatchProbability, 2026-10-12, NFL Big Data Bowl 2021, 16,608 targeted
# throws outside the 10). The old model read openness less a per-air-yard closing through
# three tuned paths, and against the tracking data it had the wrong SHAPE: a blanketed
# receiver picked 3-4x too often (short 10.6% at under half a yard against 4.8%) and an
# open one almost never (medium 0.0% at 3+ yards against 1.8%). Downfield the NFL pick
# rate barely depends on the covered receiver's separation at all: long throws pick
# ~4-6% anywhere from 0.5 to 5 yards of separation and 0 of 181 beyond it. So:
#   P(pick) = 1 - (1 - cover)(1 - help), each x the throw and coverage modifiers
#   cover = INT_COVER_MAX x contest(sep): the covering defender is in reach. Its reach is
#           the SAME logistic as a breakup (`PASS_CONTEST_MID_YARDS` / `_WIDTH_YARDS`),
#           since a pick and a breakup are two endings of one event; freeing the midpoint
#           and width improved the fit by 8 log-likelihood for 2 parameters (0.99 / 1.17).
#   help  = INT_HELP_MAX x (1 - exp(-air / INT_HELP_AIR_SCALE)) x clear(sep): a help
#           defender gets under a ball that hangs, so it grows with flight time and is
#           independent of the covering defender, until the receiver is clear of everyone.
# Fit by maximum likelihood (bootstrap 5-95%): cover 0.047 (0.036-0.060); the help terms
# are individually loose (max 0.046-0.163, air scale 15-66) but their product over the
# thrown range is tight. Fit by depth: short 1.12% (NFL 0.94), medium 2.53 (2.66), long
# 3.91 (4.33), deep 5.55 (5.26).
INT_COVER_MAX = 0.047
INT_HELP_MAX = 0.0695
INT_HELP_AIR_SCALE = 26.2
INT_HELP_CLEAR_YARDS = 6.65
INT_HELP_CLEAR_WIDTH = 1.59

# Throw placement shifts the measured rate between passers; it cannot be measured in the
# tracking data (which has no placement) so its WIDTH is the sim's own, unchanged from the
# old errant-ball path (42). It reads placement FOR A THROW OF THIS KIND (`throwQuality /
# PASS_TYPE_DIFFICULTY`, as the YAC multiplier does), whose mean is 71-75 at every depth.
# ⚠️ CENTRED, NOT TUNED: each reference is the log-mean-exp of the sim's placement at that
# depth (60,000 throws, decay 42), so the league's average throw multiplies the NFL rate by
# exactly 1 and the modifier only moves picks between quarterbacks. PER DEPTH because the
# spread differs (deep placement sd 21.6 against short 11.4): one pooled reference let the
# convexity of exp() lift the deep rate 15% above the measurement and cut short 4% below.
# Re-measure if throw quality or `PASS_TYPE_DIFFICULTY` moves. The coverage modifier is
# centred the same way, at 1.0 for `LEAGUE_COVERAGE_BASELINE` (`INT_COVERAGE_SPAN`
# coverage points per +100%, the half-slope the old pick paths used).
INT_THROW_DECAY = float(_os.environ.get('FLOOS_INT_THROW_DECAY', '42.0'))
INT_PLACEMENT_REF = {'short': 73.0, 'medium': 69.8, 'long': 68.7, 'deep': 65.6}
INT_PLACEMENT_REF_DEFAULT = 70.8
INT_COVERAGE_SPAN = 160.0

# League coverage baseline — the value in-game pass coverage centers on (the
# LEAGUE_COMPRESSION_MEAN target). Absolute coverage terms anchor here so they
# don't creep as the league ages: an evolved league's compressed coverage drifts
# up from this baseline, and a fixed sub-baseline anchor (the old 60 / 72) made
# every defender's contribution grow season over season, compounding the pick
# rate. Anchoring on the baseline keeps a league-average defender's contribution
# stable across seasons while still rewarding above-average coverage. Matches the
# 80 covFactor already centers on (see calculateCatchProbability).
LEAGUE_COVERAGE_BASELINE = 80

# Pass-completion coverage suppression (calculateCatchProbability, Phase 1/contact).
# Both knobs feed contactProb, i.e. COMPLETION probability ONLY — they do NOT touch
# the INT paths, so raising them adds coverage breakups / incompletions WITHOUT more
# interceptions. Tuned on a developed-league (prod S12) resume sim: the old 18 / 0.10
# ran ~74% completion (INT ~2.0%); raised to 40 / 0.45 to land ~66-67% (INT held
# ~2.1%). DISRUPTION_K is openness- and tier-scaled (short passes barely affected, so
# the short game stays reliable for catch-up drives); BASELINE_SLOPE is a flat
# per-point pressure that does most of the aggregate work.
# ANCHORING (done): coverageBaseline is now SYMMETRIC around LEAGUE_COVERAGE_BASELINE
# (see calculateCatchProbability) instead of a fixed 70 anchor. Below the league mean
# it REFUNDS completion (raises young/expansion leagues), above it SUPPRESSES (holds
# mature leagues) — so completion stays flat as coverage climbs rather than creeping.
# This is the same pattern the INT model uses (covFactor centered on the baseline).
# The offense side (baseContact from throwQuality) is still absolute; the symmetric
# coverage term is what keeps the offense-vs-defense balance league-relative here.
# Tuned on paired young-league (fresh) + mature (prod S12 resume) sims to hold
# completion ~66-67% at BOTH ends.
# ---- The catch-point contest (Play.calculateCatchProbability) ----
# A defender within reach of the catch point breaks it up. Logistic in YARDS of separation
# at arrival, one shape for every depth, fitted to BDB 2021 targets (yards 21-80, air
# 0-5 / 5-10 / 15-19 / 24-30, 7.3k throws): completion = plateau(depth) x (1 - breakup),
# breakup = strength x 1 / (1 + exp((sep - MID) / WIDTH)) at league-average coverage.
# STRENGTH RISES WITH FLIGHT TIME: a defender in reach has longer to find and play a ball
# that hangs, which is a different thing from the separation shrinking (it barely does in
# the air: 0.3-0.8 yd at every depth). Fitted linear in air yards; it fits as well as a free per-depth value
# and does not need four numbers where the mechanism gives one.
PASS_CONTEST_MID_YARDS = 0.96
PASS_CONTEST_WIDTH_YARDS = 0.60
# ⚠️ INSIDE THE 5 A DEFENDER IN REACH REACHES FURTHER. At the same separation, goal-line
# completion runs 13-22 points under midfield with exactly one defender within 3 yards,
# while an uncontested receiver loses only 4: in the end zone the catch IS the score, so
# the defender plays the ball rather than the tackle, and the receiver has no room past
# the end line to work back to it. Crowding does not explain it (BDB 2021, yte 1-5, 383
# throws: midpoint 1.55 yards, 95% CI 1.20-1.95; yte 6-10 fits midfield's 0.93).
GOAL_LINE_CONTEST_MID_YARDS = 1.55
GOAL_LINE_CONTEST_MAX_YTE = 5
# ⚠️ AND INSIDE THE 10 EVEN AN OPEN RECEIVER COMPLETES LESS. Most throws there go into
# the end zone, where the ball has to be put where only he can reach it and he has to get
# his feet down inside a confined space. Fitted under the same contest model, the
# uncontested completion ceiling is 0.762 inside the 10 against 0.836 at midfield, a
# ratio of 0.911 (95% CI 0.864-0.959; BDB 2021, 704 vs 8.9k throws of air <= 10). The
# 11-20 band (0.844) is back at midfield, so the step sits at 10.
GOAL_LINE_CATCH_CEILING_RATIO = 0.911
GOAL_LINE_CATCH_CEILING_MAX_YTE = 10
PASS_BREAKUP_BASE = 0.70          # strength at the line of scrimmage
PASS_BREAKUP_PER_AIR_YARD = 0.0112
PASS_BREAKUP_CAP = 0.95     # an elite defender on top of the receiver still misses some
# An uncontested secure is the drop rate: a few percent at league-average hands, spanning
# receivers by single digits (PFF/SIS drop rates run ~2% to ~10% among regulars).
PASS_SECURE_AT_MEAN = 96.0  # % secured at LEAGUE_COMPRESSION_MEAN hands
PASS_SECURE_HANDS_SLOPE = 0.25
PASS_COVERAGE_BASELINE_SLOPE = 1.9   # symmetric contact loss/gain per coverage point off the mean

# Desperation-deep INT dampener — a trailing team forced to chuck it deep in garbage
# time was minting 9-INT games (the Floos Bowl, a 44-0 sim game). A genuine desperation
# heave is a low-percentage prayer, but it shouldn't get PICKED at the full contested-
# deep rate either (the defense is sitting back, the throw is just air-mailed). When a
# pass is a deep/long throw AND the offense is in desperation mode (trailing late /
# mustThrow), scale the computed INT probability by this factor. 1.0 = no dampening.
INT_DESPERATION_DAMPEN = 0.55

# Clutch turnover amplification — high-pressure games (gamePressure >= CLUTCH_PRESSURE_THRESHOLD)
# spike both fumbles and INTs for a CHOKING player. The base rates are NFL-realistic; only this
# clutch SPIKE was too hot (turnover-fest Floos Bowls), so it's DAMPENED here (not the base).
FUMBLE_BASE_THRESHOLD = 98        # run-fumble roll threshold; > this = fumble (~2% base, was 97/~3%).
FUMBLE_CHOKE_FLOOR = 95           # clutch choke can't drop the fumble threshold below this (was 92)
FUMBLE_CHOKE_SWING_K = 1.0        # per-unit-of-choke drop on the threshold (was 2.0)
INT_CHOKE_BOOST_K = 0.0           # clutch-choke INT-prob boost OFF (was 1.5) — the QB's throw-quality
                                  # drop under pressure already raises clutch INTs; this extra boost double-counted.

# Hail mary: a desperation end-zone heave into a crowd should connect only as a
# rare miracle. The normal two-phase catch model lands a contested deep ball
# well above that, so the hail-mary catch probability is scaled down to target
# ~5% completion (a completion = TD, since the ball is thrown to the end zone).
# Tune up for more forgiving, down for rarer. Calibrated via a multi-season sim.
HAIL_MARY_COMPLETION_SCALE = 0.18

# Clutch/Choke thresholds
CLUTCH_PRESSURE_THRESHOLD = 50    # Min gamePressure (0-100) for clutch/choke consideration
CLUTCH_MODIFIER_THRESHOLD = 2.0   # Min keyPressureMod for clutch
CHOKE_MODIFIER_THRESHOLD = 1.5    # Min abs(keyPressureMod) for choke
CLUTCH_WPA_THRESHOLD = 6.0        # Min WPA% impact for clutch plays
CHOKE_WPA_THRESHOLD = 5.0         # Min WPA% impact for choke plays

# Mental model — Confidence × Discipline (docs/MENTAL_MODEL.md). Starting values;
# tune via /simcheck + the scenario harness.
MENTAL_EXEC_GAIN = 3.0       # rating pts of execution per full confidence unit (C=±1)
MENTAL_FROZEN_K = 2.0        # extra underperformance for low-confidence × undisciplined ("frozen")
MENTAL_GUNSLINGER_K = 6.0    # pp added to turnover odds for high-confidence × undisciplined
# Aggression (play-style): confidence drives a QB's willingness to force a throw
# into a tight window vs check down / throw it away.
MENTAL_AGGR_ROLL_K = 25      # +/- to the "force the throw" roll per full confidence unit
MENTAL_AGGR_BAIL_K = 15      # shifts the throw-away bail threshold per full confidence unit
MENTAL_DIVE_K = 10          # catch-prob (pp) a confident receiver gains laying out for a contested ball

# WPA -> player value attribution (see docs/WPA_MVP_PLAN.md). Per-play win
# probability swing is credited to the players involved and accumulated into a
# season total that feeds the MVP + All-Pro defense value metrics.
WPA_PASS_QB_SHARE = 0.6      # targeted pass (complete, incomplete or picked): QB share of the WPA, receiver the rest; drops and untargeted plays have their own rules
DEF_PLAYMAKER_BONUS = 2.0    # defensive-WPA share weight multiplier for the tagged defender on a play

# MVP + All-Pro value metric (flat z-score blend, pooled within position group):
#   mvpScore = MVP_PERF_WEIGHT*perfZ + MVP_WPA_WEIGHT*offenseWpaZ + MVP_DEF_WPA_WEIGHT*defWpaZ
# perfZ = z of the OVERALL (two-way) performance rating, which already composites
# offensive + defensive PRODUCTION (see below), so defensive production is in perfZ
# and there's no separate box term. The only standalone defensive term is the
# defensive clutch WPA (defWpaZ). Both WPA terms are INDIVIDUAL — offense to the
# ball-handler, defense to the playmaker (floosball_game _attributeWpa) — so neither
# clusters the ballot the way the old team-shared defensive WPA did. Defense is
# secondary (it's 30% of the perf composite + a small WPA term), so offense leads
# but a two-way standout climbs, and All-Pro (top mvpScore per slot) reflects defense.
# Players are two-way, so the OVERALL performance rating composites offensive and
# defensive production (offense-dominant); MVP/All-Pro run off it.
PERF_OFFENSE_WEIGHT = 0.7    # offensive-production share of the overall performance rating
PERF_DEFENSE_WEIGHT = 0.3    # defensive-production share of the overall performance rating
# Offensive performance ratings are RATES (performance_rating.py). A rate over few plays is
# shrunk toward the position's rate by this many games of the position's median volume, so
# a two-game sample cannot outrank a full season; over a 28-game season it barely moves.
PERF_RATE_PRIOR_GAMES = 1.0
# Unified MVP (flat): production composite (two-way, via perfZ of the OVERALL rating)
# + clutch WPA on each side. Defensive production lives inside perfZ now (via the
# overall composite), so there's no separate box defValue term — only the clutch
# defensive WPA remains, as a secondary term.
MVP_PERF_WEIGHT = 0.7        # overall (two-way) production-composite z share
MVP_WPA_WEIGHT = 0.2         # per-GAME OFFENSIVE WPA share (offensive clutch)
# ⚠️ 0.3 -> 0.2, PAIRED with wpaRate moving from per-snap to per-GAME. Measured over
# 20 simulated seasons: per-snap at 0.30 gave quarterbacks 1 MVP in 20 (receivers took
# 11), because a QB logs ~1,233 WPA snaps a season against a receiver's ~290 and so
# carries the league's lowest per-snap rate despite its second-highest raw WPA. Per
# game at 0.30 over-corrects to QB 14 of 20; at 0.20 it splits QB 8 / WR 8 / RB 3 /
# TE 1. Changing either half alone reproduces one of the two failures.
MVP_DEF_WPA_WEIGHT = 0.2     # individual DEFENSIVE WPA share (defensive clutch; secondary)
# Per-defensive-group box weights (DEF_BOX_WEIGHTS, below) now feed the DEFENSIVE
# performance rating; defValue's box term and the old MVP_DEF_WEIGHT/MVP_DEF_BOX_WEIGHT
# are retired by the unify.

# Per-defensive-position weights for the box-stat composite (z-scored within
# group) — the box (production) term of defValue, blended with individual
# defensive WPA. Coverage value is invisible to the box, so CB/S lean hard on
# ints/PBUs to capture it (and the WPA term picks up clutch coverage swings).
# ⚠️ NO TACKLES FOR LB / CB / S (2026-10-22). The sim credits those tackles by what the
# defense GAVE UP: the safety gets one on every run of 5+ yards and every completion of
# 15+ (on top of the real tackler), the covering corner one on every completion against
# him, and the linebacker is the primary tackler on most runs. Measured on prod seasons
# 9-11, safety tackles correlated +0.81 to +0.89 with team yards allowed and made 72-83%
# of the safety score, so the safety and linebacker DEFENSIVE RATINGS ROSE as the defense
# got worse (+0.41 to +0.60 with yards allowed). Season 11's Straycat Doughty read a 100
# off 568 tackles and was 3rd on the MVP ballot; without them he is 12th. Tackles for
# loss stay (a stop at or behind the line). DE tackles measured near-neutral and stay.
DEF_BOX_WEIGHTS = {
    'DE': {'sacks': 3.0, 'tfl': 2.0, 'forcedFumbles': 2.0, 'tackles': 0.5, 'ints': 1.0, 'passBreakups': 0.5},
    'LB': {'tfl': 1.5, 'sacks': 2.0, 'forcedFumbles': 2.0, 'ints': 1.5, 'passBreakups': 1.0},
    'CB': {'passBreakups': 2.0, 'ints': 3.0, 'sacks': 1.0, 'tfl': 0.5, 'forcedFumbles': 1.0},
    'S':  {'ints': 2.5, 'passBreakups': 2.0, 'sacks': 1.0, 'tfl': 0.5, 'forcedFumbles': 1.5},
}

# Momentum system
MOMENTUM_DECAY_RATE = 0.03              # Per-play decay toward neutral
MOMENTUM_BLOWOUT_DECAY_RATE = 0.08     # Accelerated decay in blowouts (22+ diff)
MOMENTUM_MIDGAP_DECAY_RATE = 0.05      # Moderate decay (15-21 diff)
# Per-game decay pulling persistent confidence/determination back toward neutral.
# The streak boost in Player.postgameChanges accumulates with nothing pulling it
# back, so a club on a run reaches the +-5 ceiling in ~20 games and stays pinned,
# while a bad start digs a hole the roster can't climb out of. Decay gives a streak
# a real but FADING lift: steady state is roughly meanBoost / (1 - decay), so 0.90
# settles a sustained run near +1.25 instead of pinning at +5. 1.0 disables.
# Measured on fresh 32-club leagues, 24 seasons per arm, against a no-loop control:
#   0.95 -> 23% of the available drop in win std dev (too weak to bother with)
#   0.90 -> 86% of it, and 101% of the drop in 3+ season contender runs
# 0.90 therefore captures nearly all the dispersion benefit while a streak still
# means something. Title concentration only improves part-way at either value,
# which points at roster quality rather than morale for the rest.
CONFIDENCE_DECAY_PER_GAME = 0.90

MOMENTUM_CASCADE_STEP = 0.15           # Multiplier increase per consecutive streak event
MOMENTUM_MAX_CASCADE = 1.6             # Max cascade multiplier (streak of 5)
MOMENTUM_MAX_STREAK = 5                # Max consecutive streak count
# Momentum's gameplay effect is a LEVEL: each player of the team with momentum holds
# +AT_50 x momentum/50 confidence/determination, the other team the same negative, re-targeted
# every play and removed before postgame (`Game._applyMomentumEffect`). Sized to keep the
# average in-force effect of the old per-play nudge (0.039 / 0.023 per player per play,
# mean |momentum| outside the neutral zone 15.6). At momentum 100 that is 0.24 on the ±5
# confidence scale, a ~5% state move.
MOMENTUM_CONFIDENCE_AT_50 = 0.12
MOMENTUM_DETERMINATION_AT_50 = 0.07
MOMENTUM_NEUTRAL_ZONE = 5              # Abs momentum below this = no gameplay effect
MOMENTUM_SHIFT_THRESHOLD = 14          # Min abs delta for momentum shift highlight (against-the-grain only)
MOMENTUM_CROSS_ZERO_THRESHOLD = 8      # Min abs delta when crossing zero for highlight
MOMENTUM_DISPLAY_THRESHOLD = 5         # Min abs momentum to broadcast a team as having it (matches NEUTRAL_ZONE so UI never lies about mechanical impact)
# A team whose game is settled gets little momentum (`Game._settledGameDampener`): its
# momentum events are scaled by its pre-play win probability / ALIVE_WP, floored at
# SETTLED_FLOOR. At the floor a touchdown moves the meter ~3, under the display and
# cross-zero thresholds, so a garbage-time score takes neither the flame nor a shift tag.
MOMENTUM_ALIVE_WP = 5.0                # Win probability (%) at which a team gets full momentum
MOMENTUM_SETTLED_FLOOR = 0.15          # Momentum scale for a team with ~no chance left

# Momentum event deltas (raw, before dampening)
MOMENTUM_TD = 20
MOMENTUM_TURNOVER = 18
MOMENTUM_SAFETY = 18
MOMENTUM_TURNOVER_ON_DOWNS = 12
MOMENTUM_FG_MISSED = 10
MOMENTUM_FG_MADE = 8
MOMENTUM_SACK = 6
MOMENTUM_BIG_PLAY_BONUS = 5
MOMENTUM_PUNT = 4

# Play selection
RECEIVER_MATCHUP_SCALE = 50.0   # Divisor when computing receiver-vs-coverage matchup weight delta

# Coach attribute scaling
COACH_ATTR_NEUTRAL = 80         # Attribute value with zero effect (midpoint of 60-100 range)
COACH_ATTR_RANGE = 20           # Half-range used to normalize coach attributes to [-1, 1]
COACH_OFFENSIVE_MIND_FLOOR = 60 # offensiveMind below this value gives zero matchup weighting
# Flavor: chance a newly-generated coach reuses a RETIRED player's name (a former
# player returning as a coach), instead of drawing a fresh name from the pool.
COACH_RETIRED_NAME_CHANCE = 0.30

# Mid-game re-plan (see floosball_game._maybeReadjustGameplans). The mid-game
# adjustment reads the running (cumulative) box score, which is a THIN sample
# early in the game — re-planning off one noisy quarter chased variance and cost
# wins. These make the correction sample-aware: skip it below a floor of plays,
# and scale its magnitude by how much data backs the read.
REPLAN_MIN_PLAYS = 10             # a side needs >= this many plays before its plan is re-adjusted
REPLAN_FULL_CONFIDENCE_PLAYS = 30 # plays at which the adjustment runs at full magnitude (confidence=1.0)

# Quick-game (short-pass) suppression. The struggling-offense adjustment sets a
# pass-depth bias toward quick, high-percentage throws to build rhythm — but that
# is a rhythm/ball-control tool, WRONG in catch-up mode where the offense needs
# chunk plays. _applyGameplanMods suppresses the bias when the offense is in
# catch-up mode (let the deep/desperation play-calling ride instead).
QUICKGAME_SUPPRESS_DEFICIT = 9    # 2nd half: behind by 2+ scores -> need chunks, drop the quick game
QUICKGAME_LATE_DEFICIT = 3       # Q4/OT: behind by a FG or more -> need to hurry, drop the quick game

# runPassRatio wiring (see Game._applyGameplanMods). The offensive gameplan's
# runPassRatio (0.25-0.75, 0.5 neutral, higher = more run) was never consumed by
# play selection; these map its deviation from neutral into multiplicative nudges
# on the run weight (up) and the four pass-tier weights (down), so the mid-game
# adjustment toward "what's working" actually shifts the run/pass mix.
RUNPASS_RUN_SWING = 1.2          # run-weight multiplier = 1 + (ratio-0.5)*this  (r=0.75 -> run x1.30)
RUNPASS_PASS_SWING = 1.0         # pass-tier multiplier = 1 - (ratio-0.5)*this   (r=0.75 -> pass x0.75)

# Live RB feed (Game._applyMatchupMods): the play-caller leans on a talented
# back every down, not just via the pre-game gameplan. run weight is scaled by
# the RB's offensive rating vs a neutral baseline, so a stud gets meaningfully
# more carries and a weak back fewer. Independent of the defense read.
RB_FEED_NEUTRAL = 80             # RB offensive rating at which the feed is neutral (x1.0)
RB_FEED_RANGE = 20               # rating spread mapped to +/- one unit of the swing
RB_FEED_STRENGTH = 0.5           # run *= 1 + STRENGTH*(rating-NEUTRAL)/RANGE  (rating 90 -> run x1.25)
RB_FEED_MIN_MULT = 0.7           # floor so a weak back still runs sometimes

# ---------------------------------------------------------------------------
# Run-play CONCEPTS (playbook diversification Phase 1 — see docs/PLAYBOOK_PLAN.md)
# ---------------------------------------------------------------------------
# Every run is now a CONCEPT that exploits (or is punished by) the defense's
# commitment. The coach calls the concept (fit to personnel + expected defense);
# a per-play EXECUTION roll on player attributes decides whether the deception
# lands (full edge) or telegraphs (edge reversed). `conceptEdge` > 0 => weaker
# effective run defense => more yards.
RUN_CONCEPT_ENABLED = True        # master toggle (A/B the whole concept layer)
RUN_CONCEPT_EDGE_STRENGTH = 0.30  # scales realized edge into the effectiveRunDef multiplier.
                                  # Kept modest so concepts REDISTRIBUTE yards (gain vs the wrong
                                  # defense, lose vs the right one) rather than inflate the run game.
RUN_VS_BLITZ_BONUS = 0.06         # realism fix: ANY run vs an active blitz gashes the vacated front
                                  # (was missing — runDefMult ignored the blitz). Concepts stack on top.

# Per concept: `deception` (0=execution-flat like power, ~0.8=swings hard on execution),
# `exec` (player-attribute weights for the execution roll, summing ~1),
# `edge` (matchup vs the live defensive scheme: blitz on/off, runStopFocus dev from 0.5,
#         aggressiveness dev from 0.5), `gaps` (which run gap the concept attacks, so the
#         narrated direction matches the concept — dives go inside, sweeps go to the edge).
# base = baseline call propensity before coach/personnel/read.
RUN_CONCEPTS = {
    'power':   {'base': 0.46, 'deception': 0.10, 'exec': {'power': 0.6, 'discipline': 0.4},
                'edge': {'blitz': 0.00, 'runFocus': -0.35, 'aggr': 0.00},
                'gaps': {'A-gap': 0.60, 'B-gap': 0.30, 'C-gap': 0.10}},
    'draw':    {'base': 0.16, 'deception': 0.80, 'exec': {'creativity': 0.4, 'focus': 0.3, 'vision': 0.3},
                'edge': {'blitz': 0.45, 'runFocus': -0.45, 'aggr': 0.10},
                'gaps': {'A-gap': 0.45, 'B-gap': 0.40, 'C-gap': 0.15}},
    'counter': {'base': 0.16, 'deception': 0.70, 'exec': {'agility': 0.5, 'creativity': 0.5},
                # `flat` = inherent misdirection value (harder to defend than a straight run);
                # runFocus POSITIVE = the counter beats a run-committed D that over-flows to the
                # fake; aggr POSITIVE = beats over-pursuit. Defenses average ~0.4 aggr, so the
                # flat + runFocus terms keep counter viable when the aggr term is negative.
                'edge': {'flat': 0.05, 'blitz': 0.10, 'runFocus': 0.10, 'aggr': 0.30},
                'gaps': {'A-gap': 0.15, 'B-gap': 0.45, 'C-gap': 0.40}},
    'sweep':   {'base': 0.22, 'deception': 0.40, 'exec': {'speed': 0.4, 'agility': 0.3, 'blocking': 0.3},
                'edge': {'blitz': 0.05, 'runFocus': 0.35, 'aggr': -0.45},
                'gaps': {'A-gap': 0.05, 'B-gap': 0.25, 'C-gap': 0.70}},
    # QB SNEAK — situational only. `base` 0 because it is never part of the normal
    # weighting: _selectRunConcept skips it and injects its weight explicitly when
    # the down/distance qualifies. Nothing deceptive (deception 0) — everyone in
    # the stadium knows it's coming; it wins on leverage, not surprise. Punished
    # hard by a run-committed box (runFocus -0.55, steeper than power) because
    # stacking the A-gap is exactly the answer to it, and helped slightly by a
    # blitz (rushers moving upfield vacate the interior surge).
    'sneak':   {'base': 0.00, 'deception': 0.00, 'exec': {'power': 0.7, 'discipline': 0.3},
                'edge': {'blitz': 0.15, 'runFocus': -0.55, 'aggr': 0.00},
                'gaps': {'A-gap': 1.00}},
}

# ---------------------------------------------------------------------------
# Ball-carrier moves — stiff arm / spin / hurdle
# ---------------------------------------------------------------------------
# A carrier about to be brought down tries to beat the tackler for extra yards.
# Slots into the same place `_stretchForFirst` does (the shared run tail, used by
# both runs and receptions) and returns the same shape.
#
# The three-part model these all follow, and which the stretch and the diving
# catch now follow too:
#   WILLINGNESS to try it   <- flair (creativity + xFactor) and mental state
#                              (confidence + determination)
#   ABILITY to pull it off  <- the physical attribute the move actually uses
#   RISK taken on           <- discipline (exposure -> fumble bump)
# That split is what gives `creativity` and `xFactor` real work: before this they
# were almost inert in play resolution (xFactor appeared in one QB-mobility
# calculation, creativity in two concept exec weights and otherwise nothing).
RUNNER_MOVE_ENABLED = True
RUNNER_MOVE_BASE_CHANCE = 0.05    # attempt rate for a neutral-flair, neutral-state carrier
RUNNER_MOVE_FLAIR_K = 0.18        # how much full flair raises the attempt rate
RUNNER_MOVE_STATE_K = 0.06        # how much confidence+determination raise it
# Per move: the attribute(s) that decide success, the yardage band on a make, and
# `risk` scaling the fumble bump on the attempt. Bigger swings cost more.
RUNNER_MOVES = {
    'stiff arm': {'attrs': {'power': 1.0},                  'gain': (1, 3), 'risk': 0.6},
    'spin':      {'attrs': {'agility': 1.0},                'gain': (1, 4), 'risk': 0.9},
    'hurdle':    {'attrs': {'agility': 0.6, 'speed': 0.4},  'gain': (2, 5), 'risk': 1.5},
}
RUNNER_MOVE_BASE_SUCCESS = 42.0   # % before the attribute-vs-tackler term
RUNNER_MOVE_SWING = 1.15          # % per point of (carrier attribute - tackler defense)
RUNNER_MOVE_SUCCESS_MIN = 12.0
RUNNER_MOVE_SUCCESS_MAX = 88.0
# The defender's resistance blends SKILL and DISCIPLINE. Tackling is whether they
# can bring the carrier down; discipline is whether they stay square and refuse to
# bite on the move in the first place — which is what actually beats flair. A
# disciplined defender resists the high-risk moves hardest (`disciplineRiskK`
# scales by the move's own risk), so a hurdle against a squared-up veteran is a
# bad idea and a hurdle against a lunger is not.
RUNNER_MOVE_DEF_TACKLING_W = 0.6
RUNNER_MOVE_DEF_DISCIPLINE_W = 0.4
RUNNER_MOVE_DISCIPLINE_RISK_K = 6.0   # extra % resistance per unit risk from a disciplined defender
# Contact gate — a move only happens at the point of contact. Beyond this many
# yards the carrier is into open field with nobody to beat, and a stiff-arm on a
# 40-yard housecall reads as nonsense.
RUNNER_MOVE_MAX_CONTACT_YARDS = 12
# Beating a man is a confidence event for both players. Small, and it uses the
# same in-game confidence channel everything else does.
RUNNER_MOVE_CONF_CARRIER = 0.04
RUNNER_MOVE_CONF_DEFENSE = -0.02

# Flair — the shared "does this player try audacious things" term, 0..1, built
# from creativity + xFactor around the 80 house-neutral pivot.
FLAIR_PIVOT = 80.0
FLAIR_RANGE = 20.0
FLAIR_CREATIVITY_W = 0.5
FLAIR_XFACTOR_W = 0.5
# How much flair and determination feed the EXISTING audacious plays, so the same
# attributes matter there too rather than only on the new moves.
STRETCH_FLAIR_K = 12.0            # success-chance points at full flair on a stretch
STRETCH_DETERMINATION_K = 8.0     # success-chance points at full determination
DIVE_FLAIR_K = 4.0                # catch-prob points at full flair on a lay-out
DIVE_DETERMINATION_K = 3.0        # catch-prob points at full determination

# ---------------------------------------------------------------------------
# Pre-snap recognition (the defense's read)
# ---------------------------------------------------------------------------
# Everything else in the playbook resolves deception as an OFFENSIVE execution
# roll against the defense's standing gameplan numbers — `conceptTelegraphed` is
# the runner executing badly, play-action bites according to a pre-set
# runStopFocus, tricks pay off against a tendency. The defense never made a
# per-play decision it could be right or wrong about, which is also why
# `defensiveMind` did no per-play work at all.
#
# This is the mirror of the RPO read: before the play resolves, the defense
# commits to run or pass.
PRESNAP_READ_ENABLED = True
# Base accuracy for a league-average defense. 0.50 is deliberate: at the average
# the layer nets ZERO (right and wrong are equally likely, and the payoffs are
# equal and opposite), so it REDISTRIBUTES between sharp and poor defenses
# rather than taxing offense league-wide. League scoring should not move.
PRESNAP_READ_BASE = 0.50
PRESNAP_READ_SKILL = 0.26         # swing from coach defensiveMind + the reader's instinct/focus
PRESNAP_READ_EDGE = 0.09          # defensive multiplier swing on a correct vs wrong read
# Disguise — how much each fake degrades recognition. This is the whole point of
# a fake, and until now they had nothing to beat but a static tendency.
PRESNAP_DISGUISE = {
    'playAction': 0.22,
    'rpo':        0.30,           # genuinely both plays until the QB decides
    'sneakLook':  0.28,
    'trick':      0.32,
}
# Run concepts that disguise against a RUN/PASS read specifically.
#
# Deliberately not "every concept, scaled by its `deception` value". What a
# concept deceives ABOUT decides whether it belongs here:
#   * draw    — a RUN that looks like a PASS. The exact mirror of play-action,
#               and it attacks precisely the question this layer asks. Belongs.
#   * counter — deceives about DIRECTION (misdirection vs over-pursuit).
#   * sweep   — deceives about direction/edge speed.
# The read only commits to run-or-pass, so counter and sweep have nothing here
# to fool; paying them would be rewarding them for beating a read that never
# happened. They already get their payoff in the concept-edge channel. If the
# layer ever grows a directional commit, this is where they'd earn one.
PRESNAP_CONCEPT_DISGUISE = {'draw': 0.24}
# ⚠️ THE NO-HUDDLE TELEGRAPH — a NEGATIVE disguise, and the thing that pays for the tempo.
# An offense standing at the line can only throw short or medium at the sideline (see
# `_applyNoHuddleMenu`), and a defense that knows this reads it. Without this, no-huddle
# is a free win: measured, it buys 12.0s -> 6.0s of pre-snap drain and 6.0 -> 9.5 snaps in
# a 110-second drill, and nothing charged for the predictability.
#
# Sized alongside the fakes it mirrors (playAction .22, sneakLook .28, rpo .30, trick .32)
# because it is the same quantity pointed the other way: a fake subtracts from the
# defense's accuracy, a telegraph adds to it. At this value a league-average defense reads
# a no-huddle snap right about 78% of the time instead of 50%.
#
# ⚠️ This is the ONE place the pre-snap read is deliberately NOT zero-sum. Everywhere else
# `PRESNAP_READ_BASE` 0.50 means an average defense nets nothing and the layer only
# redistributes between sharp and poor staffs. Here the offense has chosen a state that
# tells the defense what is coming, so the defense SHOULD net a gain — that gain is the
# price of the extra snaps.
NO_HUDDLE_TELEGRAPH = 0.28

# ── Audibles ──────────────────────────────────────────────────────────────
# ⚠️ THE OFFENSIVE MIRROR OF `_applyPreSnapRead`. The defense has committed run-or-pass
# before the snap since the pre-snap recognition layer shipped; the offense had no
# equivalent. Every deception in this sim is an offensive EXECUTION roll against the
# defense's standing numbers, and nothing let the quarterback look at what he sees and
# change it.
#
# What he reads is the box: `runStopFocus`, the defense's own run-vs-pass tilt, which
# measures 0.26-0.73 across generated defenses with a median near 0.46.
AUDIBLE_ENABLED = True
AUDIBLE_BOX_STACKED = 0.55        # above this the box is sold on the run; below, it is light
# Accuracy of the read. 0.5 would be a coin flip; a league-average QB should be better than
# that at simply seeing a stacked box, so the base sits above it and skill moves it.
AUDIBLE_READ_BASE = 0.62
AUDIBLE_READ_SKILL = 0.30         # swing across the attribute range
# ⚠️ THE QB DOMINATES, and that asymmetry is the point. The defense's read is coach 60 /
# players 40 (he installed the checks and the LB/S execute); the audible is the one place
# in the sim where the PLAYER, not the coach, makes the call.
AUDIBLE_QB_WEIGHT = 0.70
AUDIBLE_COACH_WEIGHT = 0.30
# ⚠️ WILLINGNESS IS `_undiscipline`, NOT `flairOf` (settled 2026-08-16 against 34 QBs).
# Every QB mental attribute correlates 0.65-0.77 with every other, and `flairOf` sits at
# +0.77 with `instinct` — so using it collapses the 2x2 onto its diagonal and the mind
# game degenerates into a rating check. Discipline correlates only +0.42 AND in the
# helpful direction: willingness is LOW discipline, so it runs NEGATIVELY against reading
# ability. Sharp QBs are disciplined and stand pat; blind QBs are gunslingers and check
# anyway. Measured, that takes the trap cell (bold + blind) from 6% of QBs to 26%.
AUDIBLE_WILLINGNESS_BASE = 0.30   # a fully disciplined QB still checks sometimes
AUDIBLE_WILLINGNESS_SWING = 0.55  # a gunslinger checks far more often
# ⚠️ A CHECK HAS TO FIT THE SITUATION, NOT JUST THE BOX (2026-09-14). Willingness is scaled
# down when the check lands on a call the caller's own weights argue against: a check into
# a run on a down where the caller wanted 12% runs is taken at (0.12 / 0.5) ** exponent of
# the usual rate. A check toward the situation's lean is never scaled. Measured against
# NFL 2021-25: without it, audibles fired at a flat ~15% everywhere and ran 3rd & long a
# quarter of the time.
AUDIBLE_SITUATION_AWARE = True
AUDIBLE_LEAN_EXPONENT = 1.0

# ---- Protecting a Q4 lead (Game._protectLeadShift) ----
# Log-odds of passing drop by SHIFT_MAX * exp(-secondsLeft / TAU) * leadScale * the
# coach's clock-IQ scale (0.7-1.0, 0.85 for a neutral coach). Fitted to NFL 2021-25:
# ~0.5 with 10-15 min left, ~1.3 at 5-10, ~2.5 at 2-5, 3.5-4.4 inside 2:00, on EVERY down.
LEAD_PROTECT_SHIFT_MAX = 5.65
LEAD_PROTECT_TAU_SECS = 330.0
LEAD_PROTECT_LEAD_POINTS = [1, 3, 8, 16]
LEAD_PROTECT_LEAD_SCALE = [0.8, 0.8, 0.95, 1.15]
# ---- Chasing two scores in Q4 (the mirror) ----
# Log-odds of passing RISE by TRAIL_SHIFT_MAX * ramp * clock-IQ band (0.7-1.0) when down
# more than one score in Q4 outside the final 2:00; ramp runs from Q4_START at 15:00 to 1
# at 0:00. Fitted so the league lands near the NFL's 80% pass rate there (was 63-67%).
TRAIL_SHIFT_MAX = 1.75
TRAIL_SHIFT_Q4_START = 0.4

# ---- Normal-game 4th down (Game._fourthDownGoProbability / _fourthDownKickShare) ----
# Go-for-it base rates from NFL 2021-25 (standard game, outside the last 5:00 of each half,
# within two scores), smoothed: FOURTH_GO_TABLE[i][j] is the go rate at FOURTH_GO_YTG[i]
# yards to go and FOURTH_GO_YTE[j] yards to the end zone, interpolated in both directions.
# ⚠️ The peak for 4th & 2+ sits at the opponent's 30-45 (too far for an easy kick, too
# close to punt) and it FALLS in the red zone, where the short field goal is the play.
# The sim converts 4th & 1 more often than the NFL (76% vs 70%), so matching the NFL's
# aggressiveness is, if anything, conservative for sim teams.
FOURTH_GO_YTE = [5, 15, 25, 35, 42.5, 47.5, 53.5, 61, 68.5, 76, 85, 95]
FOURTH_GO_YTG = [1, 2, 3, 4, 5.5, 8, 12, 18]
FOURTH_GO_TABLE = [
    # One fitting pass against the REALIZED go rate (the score and aggressiveness shifts
    # inflate small base rates, since the NFL numbers already average over the score);
    # three sparse own-end cells smoothed back in line with their neighbours.
    [0.868, 0.851, 0.835, 0.937, 0.961, 0.926, 0.710, 0.478, 0.280, 0.170, 0.040, 0.030],  # 4th & 1
    [0.480, 0.515, 0.441, 0.560, 0.787, 0.430, 0.195, 0.088, 0.026, 0.020, 0.005, 0.005],  # 4th & 2
    [0.287, 0.188, 0.213, 0.483, 0.661, 0.247, 0.053, 0.033, 0.007, 0.003, 0.002, 0.000],  # 4th & 3
    [0.139, 0.101, 0.137, 0.439, 0.506, 0.133, 0.052, 0.031, 0.014, 0.010, 0.002, 0.000],  # 4th & 4
    [0.034, 0.006, 0.020, 0.202, 0.263, 0.063, 0.021, 0.004, 0.008, 0.006, 0.004, 0.000],  # 4th & 5-6
    [0.012, 0.004, 0.020, 0.044, 0.092, 0.026, 0.020, 0.005, 0.005, 0.005, 0.003, 0.000],  # 4th & 7-9
    [0.005, 0.004, 0.009, 0.030, 0.023, 0.009, 0.006, 0.005, 0.003, 0.003, 0.001, 0.002],  # 10-15
    [0.005, 0.010, 0.010, 0.010, 0.005, 0.003, 0.002, 0.002, 0.002, 0.002, 0.002, 0.002],  # 16+
]
FOURTH_GO_SCORE_POINTS = [-16, -9, -4, 0, 4, 9, 16]
FOURTH_GO_SCORE_SHIFT = [1.5, 1.2, 0.5, 0.0, -0.2, -0.6, -0.9]
FOURTH_GO_AGGR_K = 0.8            # log-odds swing from a timid (-1) to a bold (+1) coach
# ── Onside kicks (`Game._shouldOnsideKick`) ──
# NFL 2019-23 onside rate on Q4 kickoffs by the kicking team's deficit, time left and
# timeouts held (smoothed; thin cells pulled toward their neighbours). A one-score team
# onside-kicks almost always under 2:00, rarely at 2:00-3:00 with timeouts to get a deep
# kick back, and essentially never earlier; a two-score team goes inside 4:00. The sim
# used to onside-kick 75% of the time for any deficit inside 4:00, timeouts ignored.
# ⚠️ DEEP IN HIS OWN END AT THE END OF THE HALF, HE MAY JUST LET IT RUN OUT (owner, 2026-12-07: *"just saw a team starting
# deep in their endzone with 30 seconds left in the 2nd quarter, and they ran a hurry up offense and called timeouts to try to
# get into scoring position. I think at a certain point they just need to kneel out and let the half end"*). The chance a
# coach plays the half out -- kneels, no hurry-up, no timeouts -- read once a drive at its first snap inside 0:45 of Q2, by
# yards to the end zone (65-74, 75-84, 85+) and the clock (<=25, 26-35, 36-45 s). NFL 2016-23 regular season, Q2
# possessions whose first snap is in that window: the share that threw no pass (`Game._halfKneelOut`). Nearer than 65 yards
# they always push. (Inside his own 15 with 0:30, real teams still threw half the time and used a timeout 44%.)
HALF_KNEEL_TIME_EDGES = [25, 35, 45]
DEF_TIMEOUT_HALF_MIN_SECS = 10   # before the half a defense stops the clock only with this much left (`_checkDefensiveTimeout`)
HALF_KNEEL_RATE = [[0.68, 0.33, 0.05],      # 65-74 yards to go
                   [0.68, 0.28, 0.06],      # 75-84
                   [0.93, 0.50, 0.45]]      # 85+
ONSIDE_TIME_EDGES = [60, 120, 180, 240, 300, 480, 900]   # upper edge of each time bin (seconds)
ONSIDE_RATE_TABLE = {
    # deficit band: one row per time bin, columns = kicking team's timeouts 0/1/2/3
    'one':   [[1.00, 1.00, 0.95, 0.95],
              [1.00, 1.00, 0.90, 0.85],
              [1.00, 0.30, 0.35, 0.02],
              [0.15, 0.12, 0.02, 0.01],
              [0.05, 0.02, 0.01, 0.00],
              [0.00, 0.00, 0.00, 0.00],
              [0.00, 0.00, 0.00, 0.00]],
    'two':   [[0.95, 0.95, 0.95, 0.95],
              [0.95, 0.95, 0.95, 0.95],
              [0.95, 0.90, 0.90, 0.90],
              [0.90, 0.88, 0.88, 0.88],
              [0.45, 0.45, 0.45, 0.45],
              [0.25, 0.25, 0.25, 0.25],
              [0.01, 0.01, 0.01, 0.01]],
    'three': [[0.35, 0.35, 0.35, 0.35],
              [0.35, 0.35, 0.35, 0.35],
              [0.35, 0.35, 0.35, 0.35],
              [0.35, 0.35, 0.35, 0.35],
              [0.35, 0.35, 0.35, 0.35],
              [0.35, 0.35, 0.35, 0.35],
              [0.10, 0.10, 0.10, 0.10]],
}
ONSIDE_AGGR_K = 0.8               # log-odds swing from a timid (-1) to a bold (+1) coach
# Kick-vs-punt when not going: logistic in the kicker's make probability, centred on
# FOURTH_KICK_MID (offset by the coach's FG threshold). Fitted through the sim's median
# kicker to the NFL's 52-58 yard cliff.
FOURTH_KICK_MID = 0.61
FOURTH_KICK_SCALE = 0.043
# A kick the coach's curve takes at least FOURTH_KICK_NO_PUNT_AT of the time is never a
# punt (the go-rate remainder goes to the kick); at FOURTH_KICK_NO_PUNT_FROM or less the
# go / kick / punt mix is unchanged; linear between. At the default midpoint that is a
# ~76% make and a ~70% make. Owner 2026-11-12: no punting in range unless the kick is poor.
FOURTH_KICK_NO_PUNT_FROM = 0.90
FOURTH_KICK_NO_PUNT_AT = 0.97
# The sim's median kicker's make curve (measured over the harness league), and the range
# beyond which he cannot kick at all. Used to recover the kick share the NFL go table
# implicitly assumes, so the go rate can be conditioned on THIS team's kicker.
FOURTH_TYPICAL_FG_DIST = [20, 45, 50, 52, 54, 56, 58, 60]
FOURTH_TYPICAL_FG_PROB = [0.99, 0.90, 0.79, 0.73, 0.66, 0.59, 0.50, 0.41]

# ── Defensive disguise ────────────────────────────────────────────────────
# ⚠️ THE PIECE THAT MAKES THE OTHERS A SYSTEM. Without it the QB reads an honest defense
# and an audible is just a skill check the good QB always passes. With it, what the
# defense SHOWS and what it DOES come apart: a fooled quarterback checks into a trap and a
# sharp one sniffs it out.
#
# It also gives `defensiveMind` a genuine two-sided role — reading the offense's intent
# (shipped with the pre-snap read) and hiding its own (here). A staff strong in one and
# weak in the other should feel different to play against.
DEFENSIVE_DISGUISE_ENABLED = True
# How often a defense lies, before coaching. A sharp staff installs and calls disguises; a
# poor one plays what it lines up in.
DISGUISE_BASE_RATE = 0.18
DISGUISE_COACH_SWING = 0.30       # defensiveMind takes it roughly 0.03 -> 0.48
# ⚠️ HOLDING THE LOOK IS A SEPARATE CHECK, and a blown one is WORSE than never lying: the
# QB gets a free read AND the defense has committed late. Discipline and focus hold it.
DISGUISE_HOLD_BASE = 0.72
DISGUISE_HOLD_SWING = 0.24        # ~0.60 for a sloppy unit, ~0.84 for a disciplined one
# ⚠️ A DISGUISE MUST COST SOMETHING, OR EVERY DEFENSE DISGUISES EVERY PLAY. A defense
# showing blitz and dropping is, for that snap, slightly out of position against what it
# did not prepare for. Small on purpose — it is a tax on lying, not a reason never to.
DISGUISE_ALIGNMENT_COST = 0.06
# A tipped disguise pays the cost anyway AND hands over the read, which is what makes
# `discipline` worth having on a defense.
DISGUISE_TIPPED_EXTRA_COST = 0.04
# Scaled by how well this back sells it (_runConceptExecQ, deterministic from
# attributes): a shifty, cerebral back disguises a draw; a plodder telegraphs it.
# Range is this floor to 1.0 of the nominal value above.
PRESNAP_CONCEPT_DISGUISE_FLOOR = 0.5
# Leverage — the read only pays where the situation is genuinely ambiguous. On
# 3rd-and-15 both sides know it's a pass, so guessing right isn't skill; those
# spots are already handled by the situational branch in getDefensiveScheme.
# Scaling by leverage is also what stops this layer double-counting with it.
PRESNAP_LEVERAGE_FLOOR = 0.20     # obvious situations still leave a sliver
PRESNAP_OBVIOUS_SHORT = 2         # ytg at or under this reads run to everyone
PRESNAP_OBVIOUS_LONG = 12         # ytg at or over this reads pass to everyone

# ---------------------------------------------------------------------------
# QB sneak (short-yardage concept — see RUN_CONCEPTS['sneak'])
# ---------------------------------------------------------------------------
# The QB follows the interior surge for the yard. Mechanically unlike a tailback
# run: it is a leverage play with a HIGH floor and almost no ceiling, so it does
# NOT run the three-gate model (no second level, no breakaway — a sneak never
# goes 40 yards). It resolves on one push and rejoins the shared run tail, so
# stats/WPA/fumbles/PBP all flow through the existing paths.
QB_SNEAK_ENABLED = True           # flip off to remove sneaks entirely
QB_SNEAK_MAX_YTG = 2              # only with this many yards or fewer to go
QB_SNEAK_GOAL_LINE_YTE = 2        # ...or this close to the goal line (any down)
QB_SNEAK_MIN_DOWN = 3             # 3rd/4th down, unless it's goal-line
# ⚠️ CALLED AS OFTEN AS THE NFL CALLS IT (owner, 2026-11-01: "what's driving scoring up?", then the sneak call rate first).
# At 1.30 the sneak was 55% of goal-to-go runs from the 1-2 and 43% of 3rd/4th-and-1-2 runs in the real league
# (`tools/parity_check.py physical --rows`, 4 seeds x 30), against the NFL's 16% and 21% (FTN charting 2023 `is_qb_sneak`
# joined to nflverse play-by-play) -- and the field converts it 94-99%, so half the league's short yardage was a near-sure
# play. Fitted to the NFL's share pooled over both sneak spots, 253 of 1,295 runs (19.5%): x0.29, through each spot's own
# odds against the rest of its mix.
QB_SNEAK_WEIGHT = 0.38            # call propensity against power in sneak range
# Conversion odds. The pivot compares the QB's push (power/discipline, the same
# attributes as the concept's exec roll) against the defense's effective run
# defense. Real short-yardage sneaks convert at a very high rate, which is the
# point of the play — hence a high base and a generous ceiling.
QB_SNEAK_BASE_SUCCESS = 76.0      # % before the matchup term
QB_SNEAK_SUCCESS_SWING = 0.85     # % per point of (QB push - effective run D)
QB_SNEAK_SUCCESS_MIN = 42.0
QB_SNEAK_SUCCESS_MAX = 93.0
QB_SNEAK_GAIN_MEAN = 1.6          # yards when the push gets there
QB_SNEAK_GAIN_MAX = 4             # a sneak that "breaks" still only falls forward
QB_SNEAK_STUFF_MEAN = 0.2         # yards when stuffed (rarely a loss — it's a pile)

# ---------------------------------------------------------------------------
# Sneak-look trick (the fake off the sneak)
# ---------------------------------------------------------------------------
# Show the sneak, then don't run it. Only worth calling when the defense has
# actually committed to stopping the sneak — a stacked box vacates the edge and
# the flat, which is what the fake attacks. Same design rule as the other trick
# plays: match the gadget to the tendency, never gadget for its own sake.
SNEAK_LOOK_ENABLED = True
SNEAK_LOOK_BASE = 0.16            # chance in a qualifying spot, before gating
SNEAK_LOOK_MIN_RUNFOCUS = 0.52    # D must be leaning run for the fake to pay
SNEAK_LOOK_AGGR_PIVOT = 78        # coach aggressiveness where the call unlocks
SNEAK_LOOK_PITCH_SHARE = 0.55     # split between pitch-to-the-RB and quick pass
SNEAK_LOOK_PITCH_EDGE = 0.55      # run-def relief on the pitch (interior crashed down)
SNEAK_LOOK_PASS_OPENNESS = 26     # receiver openness on the quick throw off the fake

# Defensive counter-adaptation (Phase 1b): the D-coach reads the offense's run-
# concept tendencies during the game and adjusts to take them away — lean on
# draws and the D stops blitzing; lean on counters and it plays disciplined;
# power/inside and it stacks the box; sweeps and it seals the edge. Applied inside
# adjustDefensiveGameplan, gated by the D-coach's adaptability. Counter and sweep
# pull aggressiveness in OPPOSITE directions, so a balanced ground game can't be
# fully countered (the cat-and-mouse).
DEF_COUNTER_STRENGTH = 0.6        # scales the whole counter adjustment
DEF_COUNTER_MIN_RUNS = 5          # need this many run-concept samples before countering

# ---------------------------------------------------------------------------
# Play-action (pass concept — Phase 2, see docs/PLAYBOOK_PLAN.md)
# ---------------------------------------------------------------------------
# A pass off a run fake. The pass-side of "exploit the defense's commitment":
# when the fake is SOLD (QB execution) against a run-committed / blitzing defense,
# the linebackers and safeties bite -> receivers come open and the rush is slower.
# Vs a pass-committed defense nobody bites (no benefit) and the wasted fake time
# lets the rush get home (the downside that makes it a real decision).
PLAY_ACTION_ENABLED = True
PLAY_ACTION_OPENNESS = 22         # receiver openness points at a fully-sold PA vs a run-committed D
                                  # (added to REAL openness -> completion; scaled by paEffect 0-1)
PLAY_ACTION_RUSH_RELIEF = 0.18    # how much a sold fake slows the pass rush (LBs frozen)
PLAY_ACTION_BACKFIRE = 0.10       # extra pass rush when PA is called vs a pass-committed D (wasted fake)
PLAY_ACTION_EXEC = {'creativity': 0.5, 'focus': 0.3, 'agility': 0.2}  # QB sells the fake

# ---------------------------------------------------------------------------
# Route concepts (pass concepts vs COVERAGE — Phase 2, see docs/PLAYBOOK_PLAN.md)
# ---------------------------------------------------------------------------
# A route concept that beats the coverage it faces springs receivers open —
# mesh (crossers/rubs) beats MAN, flood (overload) beats ZONE, screen beats the
# BLITZ (rushers upfield). Vs the wrong look it's neutral; MATCH coverage (the
# hybrid) blunts concepts. The coach calls the concept that beats the defense's
# coverage tendency (scouting read); a smart QB executes it (reads/times it).
PASS_CONCEPT_ENABLED = True
PASS_CONCEPT_OPENNESS = 20        # receiver openness points on a matched, well-run concept (× execution)
PASS_CONCEPT_MATCH_DAMP = 0.4     # concept effect vs MATCH coverage (it's built to handle concepts)
PASS_CONCEPT_EXEC = {'instinct': 0.4, 'creativity': 0.35, 'focus': 0.25}  # QB reads/times the concept
# base = call propensity before the coach's scouting read; `beats` = the look it defeats.
PASS_CONCEPTS = {
    'standard': {'base': 0.55, 'beats': None},
    'mesh':     {'base': 0.15, 'beats': 'man'},
    'flood':    {'base': 0.15, 'beats': 'zone'},
    'screen':   {'base': 0.15, 'beats': 'blitz'},
}

# ---------------------------------------------------------------------------
# RPO — run-pass option (Phase 2, see docs/PLAYBOOK_PLAN.md)
# ---------------------------------------------------------------------------
# A run look where the QB reads the box AT THE SNAP and either hands it off (into
# a light box) or pulls it and throws a quick pass (into the box a loaded front
# vacated). The offense always has the numbers IF the QB reads it right — so the
# value is the READ (gated by QB instinct/vision), not a big per-play bonus. The
# defensive scheme is rolled pre-snap (in _executeRpo) and reused by the resolver.
RPO_ENABLED = True
RPO_LOADED_RUNFOCUS = 0.63        # runStopFocus above this (or a blitz) = a genuinely loaded box -> throw;
                                  # otherwise the give is the default (keeps RPOs run-first, not pass-heavy)
RPO_READ_BASE = 0.55             # base chance the QB reads the box correctly
RPO_READ_SKILL = 0.40            # + up to this from QB read skill (instinct/vision) -> ~0.95 for an elite QB
RPO_BONUS = 0.14                 # relief for the CORRECT option (run vs light box / pass vs vacated coverage)
RPO_OPENNESS = 16                # receiver openness points on a correctly-read RPO throw
RPO_EXEC = {'instinct': 0.5, 'vision': 0.5}   # QB reads the box
RPO_QB_FIT = {'instinct': 0.35, 'vision': 0.3, 'agility': 0.35}  # which QBs run RPOs well

# ---------------------------------------------------------------------------
# Trick plays (Phase 3, see docs/PLAYBOOK_PLAN.md) — high-variance CALLED SHOTS
# ---------------------------------------------------------------------------
# Rare gadgets a BOLD coach calls when the matchup is right and the game lets him
# afford the risk. Each beats a specific defensive commitment; if that commitment
# ISN'T there (or the players don't execute), it blows up (sack / stuff / big loss).
# "When" rules (in _selectTrickPlay): only aggressive coaches, keyed to the D's
# tendency, in a manageable field-position band, NOT in hurry-up / short-yardage /
# red zone / backed up, and NOT as a desperation heave (called shots only).
TRICK_PLAY_ENABLED = True
TRICK_PLAY_BASE = 0.02            # base rate for a max-aggressive coach in an ideal spot (per-eligible-play; rolls compound over a game, so kept low — gadgets are a rare called shot, a few per team per SEASON)
# Chance a BOLD coach dials up a gadget (a flea-flicker deep shot) instead of a
# straight heave on the final snap of a possession when the Drive Clock is about
# to expire out of FG range. Scaled by the same aggressiveness lean as the normal
# trigger (0 below aggr 78, up to this at aggr 100), so only bold coaches gamble it.
HAIL_MARY_TRICK_CHANCE = 0.15
TRICK_FIELD_MIN_YTE = 21         # not in the red zone (yardsToEndzone must exceed this)
TRICK_FIELD_MAX_YTE = 85         # not backed up in own territory (must be at/under this)
# resolves: 'run'|'pass'; trigger: which D commitment it beats; exec: the key
# player's attributes (the deceiver / ball-carrier); payoff/backfire magnitudes.
TRICK_PLAYS = {
    'flea_flicker': {'resolves': 'pass', 'trigger': 'run_commit', 'carrier': 'qb',
                     'exec': {'creativity': 0.4, 'instinct': 0.3, 'armStrength': 0.3},
                     'openness': 42, 'sack_backfire': 0.35},
    'statue':       {'resolves': 'run', 'trigger': 'rush', 'carrier': 'rb',
                     'exec': {'creativity': 0.5, 'focus': 0.5},
                     'relief': 0.38, 'backfire': 0.28},
    'reverse':      {'resolves': 'run', 'trigger': 'pursuit', 'carrier': 'wr',
                     'exec': {'speed': 0.4, 'agility': 0.4, 'creativity': 0.2},
                     'relief': 0.42, 'backfire': 0.40},
}

# Floobits Economy — earning amounts
CLINCH_PLAYOFF_REWARD = 25
CLINCH_TOPSEED_REWARD = 50
FLOOSBOWL_WIN_REWARD = 150

# ⚠️ SIZED SO AN FP BUILD IS NOT A NET FLOOBIT LOSS (owner, 2026-09-27). Measured on the
# season-7 production snapshot, a lineup chasing FP spends ~1,200-1,300 Floobits a season
# more on cards, packs, rerolls and level-ups than a Floobit-card lineup, and the old
# table (30/20/15 +5; season 200/125/75 +25) paid ~2,200 across the WHOLE league, so an
# FP-only user finished the season about 1,160 down while a Floobit build broke even.
# At 5x the FP-only user nets about +120 and a Floobit build about -100: the rank prize is
# what pays for competing on FP, and a Floobit build does not compete for it. Adds ~9,000 a
# season league-wide, far less than the Floobit-card resize removes (Trust Fund, Gold Rush,
# Highlight Reel). Re-measure if the FP->Floobit curve or those cards move.
# ⚠️ ODOMETER'S YARD GATES ARE PER POSITION (owner, 2026-09-27). One set of gates cannot fit
# every position when passing yards count: at 40/80/120/160 a QB cleared all four 91% of the
# time (a flat 56 FP), a TE 1%, and a K never paid. Each position's gates sit near its own
# 25th/50th/75th/90th-percentile week (season 7, prod), so any position clears the first
# about three weeks in four and all four about one week in ten. Payouts sized to the
# prismatic tier: ~46-48 FP a week on average at every position (prismatic FP cards run ~52),
# 145 at the ceiling. Re-measure the gates if yardage shifts. Kickers gain no yards and are
# excluded from minting it.
ODOMETER_GATES_BY_POSITION = {
    1: (200, 275, 350, 440),   # QB (passing + rushing)
    2: (75, 105, 155, 220),    # RB
    3: (60, 100, 150, 215),    # WR
    4: (30, 45, 70, 100),      # TE
}
ODOMETER_GATE_FP = (20, 30, 40, 55)
# ⚠️ TRIMMED TO THE TOP OF THE PRISMATIC BAND, PER POSITION (owner, 2026-10-07). At the flat
# payouts above Odometer measured 2.5x the prismatic median (57/55/61/90 FP a week at
# QB/RB/WR/TE in a contender lineup against a band top of 32; simcheck_effect_marginal.py on
# a fresh standard season). The gates were re-measured and still sit on each position's
# p25/50/75/90, so the excess is the payout, and TE most because prismatic only mints on
# 80+ players, who sit far up a TE distribution. Read at SCORING time, like the gates.
_ODOMETER_TRIM = {1: 0.56, 2: 0.59, 3: 0.52, 4: 0.36}
ODOMETER_GATE_FP_BY_POSITION = {
    pos: tuple(int(round(fp * f)) for fp in ODOMETER_GATE_FP) for pos, f in _ODOMETER_TRIM.items()
}

# ⚠️ HONOR ROLL'S RAMP TOPS OUT ON A BIG GAME FOR THE POSITION (2026-10-07). It pays a base
# at its power bar and grows to the max as the player scores more. The top used to be
# DOUBLE the bar, which was right while the bar was 15 FP (max at 30) and became a
# giveaway once the bar was synced to the metallic gate (QB 7, RB 5, WR 6, TE 2, K 4):
# the max sat at 4-14 FP, below a median game at every position, so any starter maxed it
# every week. Reported by a player as "CRAZY busted"; measured as the third-best card in
# the game by FP-equivalent (seasons 7-8), above every diamond, and the most-equipped card
# among top-3 finishers. Each value is the position's 90th-percentile single-game FP
# (prod seasons 6-8), the same "big week" rung Odometer's top gate sits on. Stored on the
# card at mint as `fpCeiling`; cards minted before this keep double their bar.
HONOR_ROLL_CEILING_FP_BY_POSITION = {1: 29, 2: 33, 3: 28, 4: 16, 5: 15}

# Trust Fund's "weeks your roster stays unchanged" growth stops counting after this many
# weeks. Uncapped, it grew all season: a card left alone 20 weeks paid ~395 Floobits a week
# at tier 4, and Trust Fund alone was 39% of all card Floobits in season 7 (168 a card-week
# against 18-45 for every other Floobit card). Capped at 4 it pays ~44 a card-week, inside
# that band: patience is still rewarded, for a stretch rather than a season.
TRUST_FUND_GROWTH_WEEKS_CAP = 4

WEEKLY_LEADERBOARD_PRIZES = {1: 150, 2: 100, 3: 75}
WEEKLY_LEADERBOARD_TOP_PCT_PRIZE = 30
WEEKLY_LEADERBOARD_TOP_PCT = 0.25

# ── Supporter income (fan loyalty dividends) — feature/fan-income ──────────────
# A non-fantasy, IDLE Floobit path: back a team, earn passively, claim on login.
# Tenure (weeks backing the current favorite team) drives a loyalty multiplier;
# team performance nudges the weekly dividend. The guaranteed base stays small —
# real profit is concentrated in the contingent milestone payouts (the CLINCH_* /
# FLOOSBOWL_WIN rewards above, scaled by loyalty in a later phase), so only
# long-tenure fans of great teams come out ahead of what they fund. All tunable;
# validate against fantasy income with a sim-check.
# Activity gate: "idle" means doesn't watch games, NOT abandoned the account.
# A fan who hasn't logged in within this many REAL days is frozen — no tenure
# tick, no dividend — until they return (so dormant accounts don't rack up
# Floobits). A sim-season plays out in ~1 real week, so 14 days ≈ "sign in about
# once every season or two" is enough to keep earning. Tunable.
SUPPORTER_ACTIVITY_WINDOW_DAYS = 14
SUPPORTER_BASE_DIVIDEND = 10          # flat Floobits/week while your team is active
SUPPORTER_WIN_BONUS = 5               # base bonus the weeks your team wins
# Win-quality add-ons, stacked onto the win bonus (the whole dividend is then
# multiplied by Tenure × Funding, so great weeks for long-haul patrons pay big).
# Most are read straight off the game (scores, quarter scores, playoff flag).
SUPPORTER_SHUTOUT_BONUS = 3           # opponent held to 0
SUPPORTER_BLOWOUT_MARGIN = 21        # win by >= this (3 scores) is a blowout
SUPPORTER_BLOWOUT_BONUS = 2           # added on a blowout win
SUPPORTER_COMEBACK_BONUS = 3          # won after trailing at the end of Q3
SUPPORTER_STREAK_BONUS_PER_WIN = 1    # +1 per win in the streak beyond the first (a lone win adds 0)...
SUPPORTER_STREAK_BONUS_CAP = 6        # ...capped here (a 7+ win streak maxes it)
SUPPORTER_UNDERDOG_WIN_BONUS = 3      # added on an upset win (beat a higher-ELO opponent — same rule as the UPSET badge / house_money card)
# Playoff wins pay more, scaled by round (1=Rd1, 2=Rd2, 3=League Championship,
# 4=Floos Bowl). Keyed by round number = week - 28.
SUPPORTER_PLAYOFF_WIN_BONUS = {1: 5, 2: 10, 3: 15, 4: 25}
SUPPORTER_TEAM_CHANGE_TENURE_KEEP = 0.5  # fraction of tenure kept on a team change (soft reset)
# Patron rank — your share of your team's funding, applied ON TOP of loyalty.
# Percentile thresholds (top X% of a team's contributors this season); the single
# biggest backer is always the Patron. Frames as recognition/status, and the
# combined ceiling (top loyalty × top patron = 2.0 × 1.5 = 3.0) keeps even the
# best corner only mildly profitable. (maxPercentile, multiplier, label) ascending.
SUPPORTER_PATRON_TIERS = [
    (0.10, 1.5,  'Patron'),      # top 10% (or the biggest backer)
    (0.25, 1.3,  'Benefactor'),  # top 25%
    (0.50, 1.15, 'Backer'),      # top half
]
# Loyalty tiers by supporter_weeks (persists across seasons; ~28 wks = 1 season).
# (minWeeks, multiplier, label), descending — first match from the top wins.
# Gaps WIDEN as you climb (28 → 56 → 84 wks between tiers) so each tier is a
# bigger commitment than the last and the top tier is a genuine long-hauler.
SUPPORTER_LOYALTY_TIERS = [
    (168, 2.0,  'Lifer'),     # ~6 seasons
    (84,  1.5,  'Faithful'),  # ~3 seasons
    (28,  1.25, 'Regular'),   # ~1 season
    (0,   1.0,  'New Fan'),
]
# Weeks of tenure one season represents (matches the tier spacing above). Used by
# the one-time tenure backfill to convert seasons-as-a-fan into supporter_weeks.
SUPPORTER_WEEKS_PER_SEASON = 28

# ── Spectator income (the cheer bar) — feature/fan-income ──────────────────────
# The ACTIVE non-fantasy path: watch live games, fill a segmented bar, get paid
# per segment. Server-validated (fill is credited only for plays that actually
# happened in a game you're heartbeating, so you can't earn faster than the game
# plays) and hard-capped per game + per week, so idling/botting nets little.
SPECTATOR_FILL_PER_PLAY = 1.0          # bar fill per witnessed play
SPECTATOR_FILL_PER_POINT = 0.6         # bonus fill per point scored while watching (TDs/FGs fill faster)
SPECTATOR_SEGMENT_SIZE = 18.0          # fill needed to complete a segment (~18 plays)
SPECTATOR_SEGMENT_PAYOUT = 3           # Floobits per completed segment
SPECTATOR_RALLY_FILL = 5.0             # a (free) rally adds this much
SPECTATOR_REACTION_FILL = 1.0          # a reaction adds this (diminishing, capped/game)
SPECTATOR_REACTION_CAP_PER_GAME = 8    # max reaction-fill events credited per game
SPECTATOR_SUPPORTED_TEAM_MULT = 1.5    # watching your favorite team fills faster
SPECTATOR_HEARTBEAT_WINDOW_SEC = 60    # must claim/heartbeat within this to count as "present" (rally/reaction gate)
SPECTATOR_MAX_PLAYS_PER_HEARTBEAT = 12 # legacy heartbeat: cap plays credited per beat (claim model caps to real progress instead)
SPECTATOR_WEEKLY_PAYOUT_CAP = 60       # max Floobits/week from spectating
# Big plays — any play that flashes the field / posts a big-play WPA highlight
# (WPA swing >= 7). Bonus fill on TOP of the per-play fill; worth more when your
# own supported team is the one making it.
SPECTATOR_BIG_PLAY_FILL = 4.0          # bonus fill per witnessed big play
SPECTATOR_OWN_BIG_PLAY_MULT = 2.0      # multiplier when YOUR team makes the big play

# 5x alongside the weekly table; see WEEKLY_LEADERBOARD_PRIZES.
SEASON_LEADERBOARD_PRIZES = {1: 1000, 2: 650, 3: 400}
SEASON_LEADERBOARD_TOP_PCT_PRIZE = 150
SEASON_LEADERBOARD_TOP_PCT = 0.25

ROSTER_SWAP_COST = 15          # Base cost per swap (escalates per slot)
ROSTER_SWAP_COST_INCREMENT = 15  # Additional cost per previous swap in the same slot

# Minimum player count required to lock a roster. /remove also enforces
# this floor — caps the "gut your roster to ride Drought/Hedge/Home Alone
# unbounded" exploit without taking partial-roster flexibility off the
# table. Auto-lock at game start picks up anyone meeting the floor.
# Next-season raises this to 3 — combined with the no-duplicate-effects
# rule it forces real roster construction instead of letting players
# coast on a kicker plus one scorer.
ROSTER_MIN_PLAYERS = 3

# Weekly FP → Floobits conversion (participation reward).
# Tapering power curve: F = round(SCALE * FP^EXPONENT), no hard cap. Big
# weeks always pay more than small weeks, but with diminishing returns so
# the system can't run away. Tunable knobs:
#   SCALE     — overall payout scale (raises floor + ceiling together)
#   EXPONENT  — taper aggressiveness (closer to 1.0 = less taper)
# Curve tightened after card rebalance pushed typical hands to 1k-3k FP,
# bumped ~33% in v0.16.1, then ~2.3x next-season: actually playing fantasy was
# earning ~830 F/season vs ~5k from parking Floobit-output cards, so FP play
# wasn't a viable income path. Shape (exponent) unchanged so the high-end taper
# still prevents runaway whales while floors and middle play benefit too.
# Floobit-output cards stay as-is (a deliberate earn-over-FP strategy); this
# just makes FP play a real alternative. Sample profile (default):
#   100 FP →  40 F
#   500 FP → 140 F
#  1000 FP → 241 F
#  3000 FP → 565 F
WEEKLY_FP_FLOOBIT_SCALE = 1.10
WEEKLY_FP_FLOOBIT_EXPONENT = 0.78
# ---- Tail knee ----
# ⚠️ THE TAPER WAS WORKING AND THE TAIL WAS STILL RUNNING AWAY. Measured over 2,221 real
# user-weeks (production, seasons 12+, which is post-card-rebalance): the power curve
# compresses an FP spread of 30.7x (p50 261 FP, p99 8,006 FP) down to 14.5x in Floobits —
# so the taper does its job — but the ABSOLUTE tail is still p99 1,219 F and a maximum of
# 5,165 F for a single week, against a median week of 84 F. A pack costs 40-100 F, so one
# outlier week bought 12-50 of them.
#
# ⚠️ SHARPENING THE EXPONENT IS THE WRONG LEVER, and it is the obvious one. The exponent
# applies from the very first point, so it cannot touch the tail without dragging typical
# play down with it: 0.78 -> 0.70 takes the MEDIAN week 84 F -> 54 F and total payout to
# 56%; 0.65 takes it to 41 F and 40%. That would undo the deliberate ~2.3x lift above,
# which exists because actually playing fantasy earned ~830 F/season against ~5k from
# parking Floobit-output cards. The median is the number that lift was bought for.
#
# ⚠️ A HARD CAP IS ALSO WRONG, AND WAS ALREADY TRIED — `2bf171b` ("replace cap with log
# curve") removed one. A cap makes every week past it pay identically, so a great week and
# an absurd week are indistinguishable and the incentive to keep playing dies at the cap.
# Modelled at 400 F it holds the median but flattens everything above p93 onto one value.
#
# So the taper gets a SECOND, harsher taper above a knee. Below the knee nothing changes
# at all (p25/p50/p75 are identical by construction); above it each doubling of FP pays
# 2^0.45 instead of 2^0.78. It is continuous at the knee and strictly monotonic, so a
# bigger week always pays more — the property the cap gave up.
#
# Measured effect, same 2,221 user-weeks:
#   p25/p50/p75   50 / 84 / 183 F   unchanged
#   p90          363 -> 349 F       (-4%)
#   p99        1,219 -> 702 F       (-42%)
#   max        5,165 -> 1,614 F     (-69%)
#   spread p99/p50  14.5x -> 8.4x ·  total payout 86% of current
#
# The knee sits just below p90 (1,696 FP), so it bites roughly the top decile of weeks and
# leaves everything a normal player experiences alone. Lower it toward 1,000 to bite the
# top fifth (p90 -16%, total 81%); raise it to leave more of the tail intact.
#
# ⚠️ THIS IS DOWNSTREAM OF CARD BALANCE. The FP tail is manufactured by FPx multipliers
# compounding, so an overtuned card shows up here as an economy problem. Prefer fixing the
# card (see Diversified) over steepening this; the knee is a backstop, not the cure.
WEEKLY_FP_FLOOBIT_KNEE = 1500.0      # FP at which the second taper starts
WEEKLY_FP_FLOOBIT_TAIL_EXPONENT = 0.45   # exponent applied to FP past the knee

# ⚠️ A BUMP BELOW THE KNEE, FADING TO NOTHING AT IT (owner, 2026-09-27). An FP-focused
# lineup was a net Floobit loss over a season: it spends more assembling a competitive
# hand, and the leaderboard prizes (5x on the same day) only reach the week's top few.
# Weeks up to WEEKLY_FP_FLOOBIT_BUMP_FULL_UNTIL pay (1 + BUMP) x the curve; between there
# and the knee the bump fades linearly to 0, so at and above the knee every week pays
# exactly what it did. No very high week pays more (owner: "avoid increasing payouts for
# very high FP scores"). Stays strictly monotonic: the fade is slow enough that the
# curve's own slope always wins.
# Replayed against seasons 3-7 of the prod snapshot (with the Floobit-card resize and the
# 5x prizes): FP-only net per season -193/-463/-659/-2938/+124 -> +218/+139/-23/-2262/+856.
# Season 6 stays negative at any modest size: those users outspent their income by ~2,700
# and rarely topped a week.
WEEKLY_FP_FLOOBIT_BUMP = 0.20
WEEKLY_FP_FLOOBIT_BUMP_FULL_UNTIL = 1000.0


def weeklyFpFloobits(weekFp: float) -> int:
    """Floobits for a week's fantasy points. THE single definition of the curve.

    Power curve up to `WEEKLY_FP_FLOOBIT_KNEE`, then a harsher one past it. Continuous at
    the knee (both branches agree there) and monotonic everywhere, so a bigger week is
    always worth more.
    """
    if weekFp <= 0:
        return 0
    if weekFp <= WEEKLY_FP_FLOOBIT_KNEE:
        # Full bump up to BUMP_FULL_UNTIL, fading linearly to 0 at the knee.
        if weekFp <= WEEKLY_FP_FLOOBIT_BUMP_FULL_UNTIL:
            fade = 1.0
        else:
            fade = (WEEKLY_FP_FLOOBIT_KNEE - weekFp) / (WEEKLY_FP_FLOOBIT_KNEE - WEEKLY_FP_FLOOBIT_BUMP_FULL_UNTIL)
        bump = 1.0 + WEEKLY_FP_FLOOBIT_BUMP * fade
        return round(WEEKLY_FP_FLOOBIT_SCALE * (weekFp ** WEEKLY_FP_FLOOBIT_EXPONENT) * bump)
    atKnee = WEEKLY_FP_FLOOBIT_SCALE * (WEEKLY_FP_FLOOBIT_KNEE ** WEEKLY_FP_FLOOBIT_EXPONENT)
    return round(atKnee * ((weekFp / WEEKLY_FP_FLOOBIT_KNEE) ** WEEKLY_FP_FLOOBIT_TAIL_EXPONENT))
# Endowment (income_boost powerup): a flat +25% on ANYTHING credited to the bank
# while it's active — fantasy, pick-em, showcase + supporter dividends, etc. Applied
# once at the choke point (CurrencyRepository.addFunds), so every income stream is
# boosted uniformly (not just fantasy). 1.25 = +25%.
INCOME_BOOST_MULTIPLIER = 1.25

DEFAULT_FUNDING_PCT = 25  # Default % of unspent floobits contributed at season end
# Currency-transaction types that count as a fan funding their team. Markets→Facilities
# added 'facility_contribution' (active funding goes to the Treasury now); 'team_contribution'
# is still written by the passive season-end tax. Patron rank, funding leaderboards, and the
# Patron achievement all key off this set so facility contributions count like the old ones.
CONTRIBUTION_TX_TYPES = ('team_contribution', 'facility_contribution')

# ---- Team Funding (Patronage) ----
FUNDING_DECAY_RATE = 0.5                # 50% carry-forward of previous effective funding
FUNDING_BASELINE_PER_TEAM = 200             # League baseline revenue every team receives at season start
# With payroll on the baseline is share-denominated (`payroll.leagueBaseline`), never under
# the flat 200 above. Was 0.15 (owner, 2026-10-30: six minimum salaries plus upkeep on a
# level-2 set). Raised to 0.25 (~1,460F at a 5,850F share unit) for retention (2026-11-01:
# target ~60% of walk-year players rated 76+ staying): at 0.15 most teams lived on the
# baseline and could not afford to keep anyone good once grandfathered contracts expired,
# and retention among 76+ slid to 36-57%; at 0.25 it settles at 55-60% with no forced cuts,
# and the money gap between the most- and least-fanned teams narrows slightly.
FUNDING_BASELINE_SHARES = float(_os.environ.get('FLOOS_BASELINE_SHARES', '0.25'))
# Tiers are assigned by a team's share of total league funding. A team's
# ratio = effective_funding / (total_league_funding / num_teams). That is,
# "how many fair-shares of the league's floobits does this team hold?"
# Self-scaling: as the economy inflates, fair-share inflates with it, so
# MEGA/LARGE always mean "meaningfully ahead of the rest of the league today"
# rather than a fixed floobit target that decays in value.
FUNDING_TIER_NAMES = ['MEGA_MARKET', 'LARGE_MARKET', 'MID_MARKET', 'SMALL_MARKET']
# Multipliers of league fair-share (total funding / team count).
FUNDING_TIER_THRESHOLDS = {
    'MEGA_MARKET':  2.0,   # ≥ 2× the average team's funding
    'LARGE_MARKET': 1.15,  # ≥ 15% above average
    'MID_MARKET':   0.85,  # within ±15% of average
    'SMALL_MARKET': 0.0,   # below 85% of average — genuinely fallen behind the pack
}
# Market-tier compression: keep the flavor (MEGA still feels prestigious,
# SMALL still feels scrappy), but shrink the mechanical advantages so
# tier doesn't compound into a runaway gap year over year. Dev / morale
# / fatigue benefits roughly halved from the original spread.
FUNDING_DEV_BONUS = {'MEGA_MARKET': 1, 'LARGE_MARKET': 1, 'MID_MARKET': 0, 'SMALL_MARKET': -1}
FUNDING_MORALE_MODIFIER = {'MEGA_MARKET': 0.0075, 'LARGE_MARKET': 0.0025, 'MID_MARKET': -0.0025, 'SMALL_MARKET': -0.0075}
FUNDING_FATIGUE_REDUCTION = {'MEGA_MARKET': 0.30, 'LARGE_MARKET': 0.15, 'MID_MARKET': 0.0, 'SMALL_MARKET': -0.10}

# ---- Market Expectation Scaling ----
# Bigger markets carry heavier "expectations to win" pressure on top of
# whatever the team's prior performance has earned. Smaller markets are more
# forgiving when the team underperforms (less media spotlight, less fan
# rage). Applied at game time as an asymmetric scalar on the delta of
# team.pressureModifier from baseline (1.0):
#   - positive delta (high expectations from prior playoff success, etc.)
#     is scaled up for big markets — MEGA's win-it-all expectations weigh
#     more than a SMALL team's same on-paper expectation.
#   - negative delta (low expectations from a bad prior season) is scaled
#     up for SMALL markets — small markets disengage and stop watching, big
#     markets keep the spotlight on even during a rebuild.
# Effect at game time:
#   delta = team.pressureModifier - 1.0
#   if delta > 0:  scaled = delta * EXPECTATION_SCALE[tier]
#   else:          scaled = delta * (2.0 - EXPECTATION_SCALE[tier])
#   effectivePressureMod = 1.0 + scaled
EXPECTATION_SCALE_BY_TIER = {
    'MEGA_MARKET':  1.5,
    'LARGE_MARKET': 1.2,
    'MID_MARKET':   1.0,
    'SMALL_MARKET': 0.7,
}

# Relief side: when the team's prior baseline is below 1.0 (bad season last
# year, eliminated mid-season, etc.), how much that relief gets amplified by
# market tier. Big markets keep the spotlight on even during a rebuild
# (less relief); small markets disengage entirely (much more relief).
# Replaces the prior `(2 - tierScale)` inverse, which gave too narrow a
# spread (LARGE 0.8, SMALL 1.3) — diagnostic showed LARGE/SMALL barely
# differed from MID in the relief direction.
EXPECTATION_RELIEF_BY_TIER = {
    'MEGA_MARKET':  0.4,
    'LARGE_MARKET': 0.65,
    'MID_MARKET':   1.0,
    'SMALL_MARKET': 1.6,
}

# Championship-band softening: delta above this threshold (i.e. baselines
# above 2.0 — Floos Bowl 2.5, brink-of-elimination 2.0, deep playoff round
# 1.9+) gets a much weaker market scale. Without softening, MEGA Floos Bowl
# hits 3.25 which caps in-game pressure at 100 on every play. Overflow
# portion of the delta uses CHAMPIONSHIP_OVERFLOW_FACTOR instead of the
# full tier scale.
EXPECTATION_DELTA_CAP = 1.0
CHAMPIONSHIP_OVERFLOW_FACTOR = 1.0  # overflow unscaled — preserves nominal
                                     # baseline so MEGA/MID/SMALL keep the
                                     # right ordering at the top end.

# ---- Streak Pressure ----
# Pressure that builds as a team's consecutive-win streak grows. Active in
# both regular season and playoffs — an undefeated team chasing a perfect
# season feels the spotlight, and that spotlight follows them through the
# postseason. Resets to 0 on any loss.
#   streakPressure = min(CAP, max(0, streak - FLOOR) * PER_WIN)
# Added to team.pressureModifier at game-time scaling, so market-tier
# amplification applies (MEGA on a 10-win streak gets a heavier scaled
# bump than SMALL on the same streak).
STREAK_PRESSURE_FLOOR   = 3      # streaks 1-3 add nothing (normal hot start)
STREAK_PRESSURE_PER_WIN = 0.10   # each win past the floor adds +0.10
STREAK_PRESSURE_CAP     = 0.80   # caps at streak 11+ to avoid runaway

# ---- Form-state Per-game Rating Multiplier ----
# Applied to in-game player attributes at kickoff based on the team's current
# form state. Multiplier acts on physical + skill-related mental attrs, then
# derived ratings (skillRating, xFactor, overallRating) are recalculated. The
# form-state label users see now has actual mechanical bite — COMPLACENT teams
# really do drop a few games they should win, RESOLUTE teams really do play
# above their record, etc.
#
# Magnitudes:
#   1.03 ≈ +3% on attrs ≈ +2-3 rating points (RESOLUTE Cinderella boost)
#   0.96 ≈ -4% on attrs ≈ -3-4 rating points (COMPLACENT trap-game risk)
#   0.95 ≈ -5% on attrs ≈ -4-5 rating points (SPIRALING broken / can't get out
#         of own way)
# Rubber-band tilt: COMPLACENT bites the dominant teams harder,
# RESOLUTE lifts the gritty losers a bit more, and SPIRALING is
# softened so a struggling team isn't trapped in a doom-loop. Nudges
# are 1-2 points each — subtle on any single game, additive over a
# season. Surfaces through the existing form-state badge; no new UI.
FORM_STATE_RATING_MULT = {
    'HOT_STREAK':  1.00,   # Already winning — no extra boost
    'GETTING_HOT': 1.00,   # Was 1.02 — selection effect already gives these
                           # teams +14pp lift over expected, so no extra mult
    'STEADY':      1.00,
    'SHAKY':       0.985,  # Mild slip
    'COOLING_OFF': 0.96,   # Was 0.97 — slightly stronger fade
    'COMPLACENT':  0.96,   # Was 0.92 (owner, 2026-10-07): the harshest drag in the
                           # table on the mildest trigger; with the losing-streak path
                           # closed (computeFormState) it now matches COOLING_OFF.
    'SPIRALING':   0.99,   # Was 0.97 — disposition-analyzer data showed 28x
                           # higher SPIRALING incidence on underdogs vs
                           # favorites (39% vs 1.4%), so the multiplier was
                           # double-counting the ELO signal. Cut to -1% so
                           # the form badge still surfaces a real condition
                           # without compounding the pre-game skill gap.
    'RESOLUTE':    1.04,   # Was 1.03 — slightly stronger Cinderella lift
    'UNKNOWN':     1.00,
}

# ---- Team Form Oscillation ----
# A continuous per-team form multiplier so clubs run hot and cold ACROSS a season
# instead of playing at one fixed level all year. Before it existed, the sd of a
# club's wins across the four game days was 1.06 against a coin-flip line of 1.32
# — team form varied LESS than chance, and a season was legible from game one
# (corr(day-1 wins, final wins) = +0.750).
#
# THE KEY MEASUREMENT (FLOOS_FORM_FORCE, 16,128 team-games): a ±10% roster-wide
# rating multiplier is worth ±4.5 wins over a 28-game season — 1.619 win
# probability per 1.0 of multiplier. The transfer is STEEP. Measure this before
# tuning any rating-multiplier layer; it is easy to assume a lever is weak when
# what is actually happening is that its value never sits near its clamp.
#
# WHY MOMENTUM AND NOT MEAN REVERSION. The layer was first built mean-reverting
# (deviation from your own level pulls you back). It moved form variance 1.06 ->
# 1.11 and no amount of amplitude helped, because the failure is structural: an
# arc IS a sustained multi-week deviation, and negative feedback exists precisely
# to cancel sustained deviation. Momentum — a run feeds itself, bounded by an
# unconditional weekly FORM_DECAY rather than by a restoring force — is what
# actually produces arcs, and the decay keeps it from running away (measured
# win-sd is unchanged vs the reverting design).
#
# MEASURED (8 fresh 32-club leagues x 5 seasons per arm, ~1,275 team-seasons):
#
#   arm                        form var   flat (<1.0)   win spread   corr(day1,final)
#   control (no form)             1.06       45%           22.3          +0.750
#   mean-reverting (as specced)   1.11       39%           22.0          +0.752
#   momentum                      1.36       25%           21.5          +0.593
#   momentum + parity package     1.46       18%           19.4          +0.502
#
# Momentum clears the 1.32 coin-flip line, which was the plan's own bar for real
# oscillation. The plan's 1.6-1.9 target is retired as unreachable: at 7 games a
# block, binomial noise alone has sd 1.32 and dominates, so 1.75 would need a club
# to genuinely become a different-quality team for seven straight weeks.
#
# It does NOT replace FORM_STATE_RATING_MULT above, which stays the discrete
# badge/flavour layer with every positive state pinned at 1.00.
#
# Env switches for A/B sweeps (unset = shipped): FLOOS_FORM=off, FLOOS_FORM_FEEDBACK,
# FLOOS_FORM_PULL / _REVERSION / _NOISE / _MAX / _DECAY, FLOOS_FORM_PLAYOFFS=off,
# FLOOS_FORM_PLAYOFF_SCALE, and FLOOS_FORM_FORCE for the transfer calibration.
FORM_OSCILLATION_ENABLED = _os.environ.get('FLOOS_FORM') != 'off'
# Calibration only: pin even-id teams at +this and odd-id at -this all season, so
# the win-rate gap between the halves measures the rating-multiplier -> win-
# probability transfer directly. 0 = off (normal play). See Game._applyFormOffset.
FORM_FORCE = float(_os.environ.get('FLOOS_FORM_FORCE', '0'))

# Calibration only: multiply ONE roster slot's in-game attributes up on even-id
# teams and down on odd-id teams, to measure that position's CAUSAL impact on
# winning. Correlation between a position's rating and team wins cannot separate
# "this position barely matters" from "this rating poorly summarizes the position";
# forcing the attributes directly can. 0 = off. See Game._applyPositionForce.
POSITION_FORCE = float(_os.environ.get('FLOOS_POS_FORCE', '0'))
POSITION_FORCE_SLOT = _os.environ.get('FLOOS_POS_SLOT', 'qb')

# ─── Pocket checkpoints (feature/pocket-checkpoints) ─────────────────────────
# The pass rush as a SEQUENCE rather than one roll — see pocket.py / routes.py /
# qb_decision.py / broken_play.py and docs/QB_PRESSURE_AND_PLAYMAKING_PLAN.md.
#
# ⚠️ TWO FLAGS, DELIBERATELY. `OBSERVE` computes the sequence and publishes it to play
# insights while changing NOTHING about the outcome, so the model can be measured against
# real games before it decides anything. `ENABLED` is what actually hands the decision
# over. Calibrating a pre-game-adjacent layer against synthetic fixtures is exactly how
# the sack curve was mis-tuned once already; this is the cheap way not to repeat it.
POCKET_CHECKPOINTS_OBSERVE = True
POCKET_CHECKPOINTS_ENABLED = True

# ---- Kicking: field goals ----
# FG success used to key off the kicker's OVERALL rating, which is
# (legStrength+accuracy)/2 * 3/5 + playMaking/5 + xFactor/5 -- so leg strength was
# ~30% of success and playmaking/xFactor together were 40%, neither of which
# should decide whether a kick goes through the uprights.
#
# The model now matches how kicking actually works: LEG STRENGTH sets RANGE (it
# already drives maxFgDistance), ACCURACY decides whether it is on line, and the
# existing pressure layer handles nerve. The margin term is the important part --
# what matters is not raw leg but how much leg you have TO SPARE at this distance.
# A kick at the edge of a kicker's range is a very different proposition from the
# same distance for someone with 10 yards in hand, which is why most kickers can
# hit 50-55 and only the elite-elite convert from 60+.
FG_CURVE_CENTER = 58.0      # distance at which the raw curve sits at 50%
FG_CURVE_SLOPE = 0.14       # how sharply make% falls with distance
FG_SKILL_BASE = 0.90        # multiplier at a neutral (80 accuracy, comfortable range) kick
FG_ACCURACY_WEIGHT = 0.30   # primary driver: (accuracy-80)/20 scaled by this
FG_MARGIN_WEIGHT = 0.26     # how much spare leg matters
FG_MARGIN_SCALE = 12.0      # yards of spare leg for a full +1 margin term
FG_MARGIN_FLOOR = -1.4      # at/over the range limit, the penalty bottoms out here
FG_MARGIN_CEILING = 0.35    # plenty of leg helps, but only so much -- accuracy still rules

# ---- Kicking: punts ----
# Punts were `randint(70*legStrength/100 - 20, 70*legStrength/100)` and nothing
# else: no accuracy, no placement, no touchback risk, no reason to punt any
# differently from your own 5 than from midfield. Leg strength is the RIGHT lever
# for a punt (unlike a field goal) -- but distance alone is not the whole job.
#
# Four types, chosen by field position and situation:
#   boomer  deep in your own end -- flip the field, low and long. Pure leg.
#   standard
#   pin     from around midfield -- shorter, higher, aim to down it inside the 20.
#   coffin  the audacious one -- aim at the sideline inside the 10. Big reward,
#           and a miss is a touchback that gives back ~20 yards of it.
#
# Ability is ACCURACY; willingness to try the coffin corner comes from _flair
# (creativity + xFactor), the same three-part model the sim uses for runner moves
# and diving catches.
PUNT_TYPES_ENABLED = _os.environ.get('FLOOS_PUNT_TYPES') != 'off'
# legStrength * this = a punter's ceiling. Raised from 0.70 when the shank and the
# missed-pin outcomes landed: those are correct behavior, but they cost ~2.5 yards
# of league gross average, so the base kick has to absorb them.
PUNT_MAX_YARDS_PER_LEG = 0.755
PUNT_BOOMER_YTE = 65            # own end: at/beyond this yards-to-endzone, boom it
PUNT_PIN_YTE = 58               # inside this, placement starts to matter
PUNT_COFFIN_MAX_YTE = 52        # coffin corner only makes sense this close in
PUNT_COFFIN_MIN_YTE = 38
PUNT_COFFIN_ELECT_BASE = 0.10   # baseline willingness to try it...
PUNT_COFFIN_ELECT_FLAIR = 0.45  # ...scaled by flair
PUNT_ACCURACY_PIVOT = 80.0
# Placement success: chance of downing it inside the 20 on a pin, or inside the 10
# on a coffin corner. Accuracy-driven, and a coffin miss is a touchback.
# The inside-20 rate is GEOMETRIC, not placement-driven: halving these barely moved
# it (52% -> 53%), because a 46-yard punt from your own 35 lands inside the 20 no
# matter how it was struck. What was actually missing was the RETURN -- see below.
PUNT_PIN_BASE = 0.48
PUNT_PIN_ACC_K = 0.32
PUNT_COFFIN_BASE = 0.34
PUNT_COFFIN_ACC_K = 0.40
PUNT_COFFIN_TOUCHBACK = 0.30    # a missed coffin corner sails through
# A missed PIN has degrees too -- it either sails too deep (touchback) or comes up
# short and hands the opponent a returnable ball around their own 25-30. Before
# this a failed pin silently landed at its distance draw, i.e. it was still a good
# punt: only the coffin corner had any downside, which is backwards.
PUNT_PIN_TOODEEP = 0.22         # share of missed pins that sail through
PUNT_PIN_SHORT_MIN = 17         # a pin that comes up short lands out this far
PUNT_PIN_SHORT_MAX = 25
# THE SHANK. Nothing modeled a punt simply coming off the foot badly, on ANY punt
# type -- so a routine punt could never cost you field position. Accuracy prevents
# it; it cancels whatever placement was intended.
PUNT_SHANK_BASE = 0.038         # ~4% of punts, in line with real sub-30-yard punts
PUNT_SHANK_ACC_K = 0.050        # accuracy swing
PUNT_SHANK_MIN = 14
PUNT_SHANK_MAX = 30
PUNT_TOUCHBACK_TO = 20          # touchback spots the ball here
# Punt clock. A punt burned only 4-6s (snap to kick) -- but the ball hangs and the
# return takes time, so the live-ball portion is far longer than that. The clock
# still STOPS after a punt regardless of whether the returner was tackled in
# bounds, because a punt is a change of possession.
PUNT_HANG_SECONDS = (3, 5)      # snap-to-catch hang on top of the kick itself
PUNT_RETURN_SECS_PER_YARD = 0.32
# Punt returns. Without these, gross average IS net average and the ball is downed
# inside the 20 on ~52% of punts against a real ~35%. Real football nets ~41 off a
# ~46 gross, and that missing ~5 yards is most of the difference. The returner is
# the receiving team's WR1 (the sim's WR->CB mapping makes them the coverage-unit
# athlete); speed and agility drive it.
PUNT_RETURN_ENABLED = _os.environ.get('FLOOS_PUNT_RETURNS') != 'off'
PUNT_RETURN_BASE = 7.0          # mean return yards at a neutral (80/80) returner
PUNT_RETURN_SPREAD = 4.5
PUNT_RETURN_ATTR_K = 6.0        # speed/agility swing on the mean
PUNT_RETURN_BREAK_CHANCE = 0.045    # a return that genuinely breaks open
PUNT_RETURN_BREAK_MEAN = 22.0
# The returner is whichever of WR1/WR2/RB is the most explosive (speed+agility) --
# a real team puts its best athlete back there, not a fixed slot.
# FAIR CATCH is a DECISION, not a distance rule: the returner weighs how deep he
# is and how fast the coverage is on him, with instinct deciding how well he reads
# it. A short, high (pin/coffin) punt hangs longer, so coverage arrives sooner.
PUNT_FAIRCATCH_BASE = 0.20          # baseline waving it off on a returnable ball
PUNT_FAIRCATCH_DEEP_INSIDE = 10     # this close to his own goal, almost always fair
PUNT_FAIRCATCH_HANG_BONUS = 0.34    # pin/coffin punts hang -> far likelier fair catch
PUNT_FAIRCATCH_INSTINCT_K = 0.22    # instinct shifts the read either way
# A MUFF is the swing play punting has and the sim did not model at all. Hands and
# focus prevent it; a hanging punt with coverage bearing down causes it.
PUNT_MUFF_BASE = 0.018
PUNT_MUFF_HANG_K = 0.020            # extra risk on a high, short punt
PUNT_MUFF_ATTR_K = 0.022            # hands/focus swing
PUNT_MUFF_RECOVER_KICKING = 0.50    # who comes up with a muffed ball

# ---- Passing: pressure and depth ----
# Sack rate was ~0.33 per team per game against a real-world ~2.4. Two
# multiplicative suppressors: the base rate at an even matchup was half of
# reality, and 45% of would-be sacks were dumped to the RB before a sack could
# register. A pass rush that never gets home also inflates completion % and
# attempts, so this distorts the whole passing picture, not just the sack column.
# NOTE this is a CURVE parameter, not the realized rate. Protection systematically
# outweighs the rush here (qbProtection = mobility + blocking*4), so the typical
# rushDifferential is negative and the logistic lands well below this number. 14.0
# yields ~6.0% of dropbacks, i.e. a real-world 2.48 sacks per team per game.
SACK_BASE_RATE = float(_os.environ.get('FLOOS_SACK_BASE', '14.0'))  # curve param, not the rate
# ⚠️ THE CAP AND THE STEEPNESS ARE WHAT SET THE SPREAD, and both were wrong while the
# base rate above was right. Reported as an explosion of sacks (19 by one team in a
# Floos Bowl) — but measured over 1,511 logged games the league AVERAGE was already on
# target at 2.85/team/game, 6.1% per dropback. The TAIL was the fault: p99 game rate
# 16.3%, top games 19%. At cap 30 with steepness 0.15 a 90 pass rush against a
# 70-mobility QB sat at 22.9% per dropback FOR THE WHOLE GAME (24.9% on a long
# dropback), so a 20-point attribute gap was worth a 4x sack rate against real
# football's ~2x, and ~42 dropbacks made the high teens an ordinary outcome rather
# than a freak one. Retuned by modelling the curve over the REAL 32-team roster (every
# team's derived pass rush against every other team's QB mobility and blocking) across
# the REAL 24-play pass playbook, so the blocker mix and the dropback depths are the
# ones the sim actually calls: expected team-game sacks p99 **10.6 -> 7.6**, max
# 11.3 -> 7.7, with the mean HELD at 3.47 -> 3.43 and the base rate UNCHANGED — nothing
# was ever wrong with it, and the league average was the one number already on target.
# ⚠️ THE PASS RUSH MUST STILL MATTER, so tune against the SPREAD, never the mean. The
# p90/p10 team-game ratio lands at 10.1x, halved from 19.4x and a long way from flat.
# Pushing the cap lower forces the base rate up to hold the mean, which parks most
# plays AT the ceiling and flattens the curve into "pass rush quality is irrelevant" —
# measured at cap 10 the spread collapses while the mean still reads fine.
# ⚠️ Do NOT tune this against a synthetic harness of uniformly-seeded teams. One was
# tried first and its matchup spread does not resemble a real league's (differentials
# spanning -72..+65 against the real -41..+31), so it reproduced neither the real mean
# nor the real tail and ranked candidates differently. Read real rosters out of a
# database — `player_attributes` plus the derivations in `floosball_player` is enough,
# no app boot required.
SACK_PROB_CAP = float(_os.environ.get('FLOOS_SACK_CAP', '16'))      # ceiling on a normal dropback
# Logistic steepness over the raw rush-vs-protection differential. Was hardcoded in
# `Game.calculateSackProbability`, which is why it was never a tuning candidate.
SACK_CURVE_STEEPNESS = float(_os.environ.get('FLOOS_SACK_STEEPNESS', '0.12'))
# Air-yard means per pass tier. The old bands were compressed -- "medium" at 6.5
# air yards is really a short throw -- which held league aDOT at 6.29 against a
# real-world ~7.8 and made every completion tiny.
# ⚠️ HOW HARD A COACH LEANS ON THE COVERAGE TENDENCY when picking a concept. A concept's
# edge runs roughly 0.9 to 1.15 against a coverage it is well or badly suited to, so at 6.0
# a well-matched concept carries about a 30-50% weighting advantage in the pool for a sharp
# staff and almost none for a neutral one — a tendency, not a script. Larger and every
# offence in the league calls the same three plays against a zone team.
CONCEPT_COVERAGE_WEIGHT = 6.0

# ── Route development, converted to the engine's openness scale ──────────────
# ⚠️ THE DEVELOPMENT CURVE CAN ONLY EVER SUBTRACT, AND THE ENGINE WAS CALIBRATED WITHOUT
# IT. `routes.developmentFactor` peaks at exactly 1.0 — a receiver is at most as open as
# the static number the engine computes for him, and less open at every other checkpoint —
# so handing it straight to `calculateCatchProbability` taxes EVERY throw that is not at
# its own peak and helps none. Measured over 4,143 throws the mean factor is 0.855, i.e. a
# flat ~15% levy on the whole passing game, and it showed up exactly where a levy would:
#
#                    baseline    layer
#   completion %        69.04    68.34
#   yards per catch      8.38     7.97
#   passing TD           1.20     0.93   (-22%)
#   rushing              untouched
#
# This is a UNITS CONVERSION, not a balance dial. The engine's openness is calibrated to a
# league where every throw is implicitly at its peak; the curve says when a receiver is
# above and below his own average, and the two scales have to be reconciled or the feature
# arrives as a global suppression of offense rather than a redistribution of it.
#
# ⚠️ APPLIED AT THE ENGINE BOUNDARY, NOT INSIDE THE CURVE. The decision layer compares
# routes against each other and against THROW_BAR, all calibrated at the curve's own scale
# — scaling the curve itself would silently move the throwaway, sack and interception rates
# that were tuned against it. Same reasoning as the two win-probability models: one curve,
# two consumers, converted where they meet.
DEVELOPED_OPENNESS_ENGINE_GAIN = 1.17    # 1 / 0.855, the measured mean factor

# ── Throw distance and the arm that has to cover it ──────────────────────────
# ⚠️ THE RELEASE POINT IS BEHIND THE LINE, and the sim did not know it. A quarterback
# releasing from a 6-yard drop throwing 27 air yards downfield is making a 33-YARD THROW,
# and `dropbackDepth` reached exactly one thing in the whole engine — the sack probability.
# It never touched throw quality, throw distance, or arm strength.
#
# ⚠️ AND THERE WAS NO RANGE MODEL AT ALL. Arm strength gated DISTANCE in exactly one place
# in the engine, the hail-mary heave cap; everywhere else air yards are drawn from
# `PASS_DEPTH_MEANS` by tier regardless of who is throwing, so a weak arm drove the ball
# as far as a cannon and was merely less accurate about it. `calculateThrowQuality`'s own
# docstring claims "a weak-armed QB can be surgical underneath but struggles to drive the
# ball downfield" — this is what makes that true rather than aspirational.
#
# Measured, 13.5% of throws are OFF-TIER (the drop does not match the depth thrown), and
# those are where the geometry bites hardest: a short throw off a 6-yard drop travels 9.3
# yards against a typical 3.4. The pocket layer makes those read-downs more common, so this
# matters more now than it would have before.
ARM_COMFORT_YARDS = 30.0          # what a neutral arm covers without strain
ARM_COMFORT_PIVOT = 78.0
ARM_COMFORT_PER_POINT = 0.35      # arm 62 -> 24.4 yds, arm 94 -> 35.6
ARM_STRAIN_K = 0.020              # quality lost per yard beyond comfortable range
ARM_STRAIN_FLOOR = 0.70

# ⚠️ THE TIER DIFFICULTY MULTIPLIER IS ALREADY A CRUDE STAND-IN FOR DISTANCE, so adding a
# real distance model without softening it charges twice for the same thing and taxes the
# passing game league-wide — the exact mistake the route-development curve made, where a
# term that could only ever subtract cost 15% of the passing game. `deep` is softened by
# precisely the strain a NEUTRAL arm now takes on it (3.0 yards at k=0.020, i.e. 0.94), so
# an average quarterback throws exactly as well as before and only the spread is new.
# ⚠️ COMPENSATED AGAINST THE REAL LEAGUE'S MEDIAN QB, NOT AGAINST ARM_COMFORT_PIVOT. The
# pivot is a curve parameter; what has to come out unchanged is the throw the typical
# quarterback actually makes. Two corrections between those: the league's median QB arm is
# 76 RAW, and league compression (mean 84, factor 0.45) pulls that to 80.4 IN GAME, which
# is the number the strain term sees. Compensating on the pivot instead made deep balls 3%
# EASIER than before rather than neutral.
#   median QB: raw 76 -> in-game 80.4 -> comfort 30.8 -> deep travel 33.0 -> strain 2.2
#   -> strainMod 0.956, so 0.65 / 0.956 = 0.680
PASS_DIFFICULTY_DEEP_COMPENSATED = 0.680      # was 0.65

# ⚠️ A PUMP FAKE IS AN EVENT, NOT A PASSIVE BUFF, and building it as ownership alone made
# it the latter: every quarterback who owned it got an extra checkpoint on EVERY dropback,
# measured at 27.4 a game, which is not a fake — it is a permanently longer pocket.
# It fires when he needs it and sells it, a few times a game.
PUMP_FAKE_CHANCE = 0.12

# ── Kicker abilities ─────────────────────────────────────────────────────────
# ⚠️ A KICKER HAS NO CONTEST TO LOSE (owner, 2026-08-29), so his skills are all abilities:
# things he can attempt or limits he is not bound by, never rescues. `long_range` lifts the
# field-goal range ceiling — range is the ONE thing leg strength governs, since
# `fgMakeProbability` deliberately keeps it out of the success term.
#
# Sized at 4 yards: enough to move real decisions (the 4th-down chart reads `maxFgDistance`
# directly, so it changes when a coach will try one at all) without making a strong-legged
# kicker with the skill outrange the whole league.
# ⚠️ DELIBERATELY SMALL. `second_effort` turns a stop into a modest gain, never into a
# highlight run — a carrier who drives a pile forward gets the down moving again, and
# sizing it larger would make being stopped BETTER than winning the rep cleanly for
# anyone who owns it.
SECOND_EFFORT_YARDS = (1, 3)

LONG_RANGE_FG_BONUS = 4.0
# ⚠️ A MULTIPLIER ON A RATE THAT IS ALREADY ~2%, so this is a couple of extra muffs a
# season and not a swing play generator. `knuckleball` buys muffs WITHOUT the fair-catch
# benefit that `hang_time` brings, which is the whole difference between the two.
PUNT_KNUCKLEBALL_MUFF_MULT = 1.7

# ── Receiver saves ───────────────────────────────────────────────────────────
# ⚠️ SAME RE-ATTRIBUTION RULE AS THE RUN GAME. A rescued ball is an EXTRA completion on top
# of an outcome already rolled, so the catch probability gives up what the save takes back
# or the league's completion rate climbs. Applied to everyone: a receiver who has learned
# nothing is now genuinely worse at rescuing a bad ball rather than merely no better.
CATCH_SAVE_OFFSET = 2.0        # points of catch probability made available to the save

# ── Forced throws ─────────────────────────────────────────────────────────────
# ⚠️ A FORCED THROW IS A WORSE THROW, AND HOW MUCH WORSE IS THE QUARTERBACK. Throwing into
# a window that is not there, with a defender arriving, is the throw a poor passer sails
# and a great one still fits — so the penalty is scaled by accuracy rather than flat.
#
# This is the honest way to reach the interception rate: `throwQuality` already feeds all
# three interception paths, so degrading it lets the existing outcome model decide what
# happens rather than tuning a pick rate directly. Raising the FORCED-THROW RATE alone
# does not work and was measured not working — forced throws went 3.7% -> 8.2% of
# dropbacks with the interception rate flat at ~0.25%, because the ball was still being
# priced as a throw to an open receiver.
#
# At accuracy 60 the penalty is ~34% of throw quality; at 100, ~10%.
# ⚠️ MEASURED FREE, WHICH IS WHY IT IS SET THIS HIGH. Removing the penalty entirely did
# not recover any scoring (15.91 against 16.63 points a team-game, i.e. slightly worse and
# inside noise) while it does carry the pick rate — 0.22 gives 0.34% of dropbacks and 0.34
# gives 0.43%, against a 0.55% baseline, with points and completion BOTH better at the
# higher value. A penalty that costs nothing and buys interceptions is not a trade.
FORCED_THROW_QUALITY_PENALTY = 0.34      # at the neutral 80
FORCED_THROW_QUALITY_SKILL_K = 0.006     # per point of accuracy either side of 80
FORCED_THROW_QUALITY_PIVOT = 80.0
FORCED_THROW_QUALITY_MIN = 0.05
FORCED_THROW_QUALITY_MAX = 0.45
# ---- Pass difficulty by depth (Play.calculateThrowQuality / calculateCatchProbability) ----
# THROW: multiplier on the QB's throw quality for each tier (a deep ball is harder to
# place). CATCH: how much tight coverage disrupts the catch for each tier (a deep ball
# gives defenders longer to converge). Keyed by PassType name.
# ⚠️ THE DEEP BALL WAS TOO GOOD, NOT JUST TOO RARE (2026-09-14). Against NFL 2021-25 by
# air yards, sim deep throws completed 58% (NFL 33%) for 15.9 yards an attempt (NFL 11.9)
# and long throws 66% (NFL 52%) for 12.4 (NFL 10.7), while coaches rarely called them —
# two errors that cancelled for scoring. Calling deeper alone added 3-4 points a game, so
# long 0.80 -> 0.65 and deep 0.65 -> 0.43 were fitted so each tier's yards per attempt
# lands on the NFL's. PASS_TIER_DISRUPTION barely moves completion (coverage rarely binds
# in that formula) and is left as it was.
# ⚠️ THE LADDER IS NOT EVEN PER AIR YARD, AND MY ARGUMENT THAT IT SHOULD BE WAS WRONG.
# `medium` was set to 0.875 on the reasoning that difficulty should fall at a constant rate
# per air yard (the short->medium rung was running at half the slope of the two above it).
# That is tidy and the DATA refuses it: real completion falls FASTEST in the first rung —
# 73.9% to 59.3% over 4.9 air yards is 2.98 points a yard, against 0.77 for medium->long
# and 1.80 for long->deep. Going from a flick to a throw the underneath defender can drive
# on is the biggest single step in difficulty on the field; 17 to 27 yards is mostly arm.
# So an even ladder UNDER-separates exactly where reality separates most, and medium sat at
# 64.1% complete against 59.3 through three other levers. 0.82.
# ⚠️ IT IS OVER-DETERMINED, WHICH IS WHY IT IS NOT JUST A FIT: the same move takes medium's
# completion down, its yards per attempt from 7.45 to 7.14 against a 7.1 target, and its
# interception rate UP toward 2.5 — three independent measurements, one constant.
# ⚠️ IT COSTS ~2 POINTS OF SCORING (45.0 -> 43.5 against real football's 45.2), accepted as
# a deliberate trade for per-tier fidelity (owner, 2026-09-20). The per-tier completion
# error falls 1.75 -> 1.28. Medium still runs ~2.5 points high and is the one residual that
# has resisted every lever tried.
# ⚠️ RE-DERIVED 2026-10-12 AGAINST THE UNCONTESTED CEILING, NOT YARDS PER ATTEMPT. The
# values above (medium 0.82, long 0.65, deep 0.43) were fitted under a coverage model
# that charged every throw ~10 points whatever the separation, so they absorbed that
# model's errors. With the catch-point contest the ceiling is separable: fitted under it,
# an uncontested receiver completes 0.874 / 0.768 / 0.682 / 0.454 short to deep (BDB 2021,
# yards 21-80), and these are the values at which the sim's contact x secure lands there
# (medium 0.74, long 0.61, deep 0.32; short stays the 1.00 anchor). Yards per attempt is
# NOT a target here: long reads 11.8 and deep 9.9 against the NFL's ~11.1 and ~11.1-11.4 at
# the same air yards (2021-23 play-by-play; BDB 2021 completion at 23-30 yards is 0.297, the
# play-by-play 0.346, so the two sources disagree on deep).
PASS_TYPE_DIFFICULTY = {'short': 1.00,
                        'medium': float(_os.environ.get('FLOOS_MED_DIFF', '0.74')),
                        'long': float(_os.environ.get('FLOOS_LONG_DIFF', '0.61')),
                        'deep': float(_os.environ.get('FLOOS_DEEP_DIFF', '0.32')), 'hailMary': 0.42}
# PASS_TIER_DISRUPTION (short 0.40 / medium 0.75 / long 1.00 / deep 1.15) is RETIRED: the
# catch-point contest is one shape for every depth, because the arrival gap already
# carries the closing on a longer throw. See PASS_CONTEST_MID_YARDS.

# ---- Separation by route depth ----
# PASS_DEPTH_SEPARATION_K (a closing linear in air yards, subtracted from openness at the
# catch) is RETIRED (2026-10-12). Tracking data says a defender takes back only 0.3-0.8
# yards while the ball is in the air, at EVERY depth; what falls with depth is separation
# at release (4.4 / 3.1 / 2.6 / 1.7 yd median, BDB 2021). Both the catch and the pick read
# separation through the per-depth tables (`_opennessToSeparation`) instead.

# ---- Dead-ball administration (Game.playGame pre-snap block) ----
# ⚠️ THE CLOCK THIS SIM HAS NO SYSTEM FOR. A real game spends time between snaps that no
# play accounts for, and overwhelmingly that is PENALTIES: measured over 1,424 NFL games,
# 11.9 flags a game at 24.8s each = 295s, 8% of the game clock. Floosball has no penalties,
# so that time went into extra SNAPS instead — 74.5 a team-game against the NFL's 68.5,
# and the surplus (6.0 snaps) matched what the penalty clock buys (6.1) to within 2%.
# ⚠️ THIS IS A STAND-IN, NOT A MODEL — no flag, no yardage, no replayed down. It exists so
# that completion, yards per attempt, interception rate and scoring are all measured
# against a realistic number of snaps rather than 13% too many. DELETE IT the day penalties
# are built, and re-measure everything downstream.
# ⚠️ Charged only when the game clock is RUNNING (~56% of snaps), because time cannot come
# off a stopped clock — which is also what real football does, since a stoppage holds until
# the snap. Hence ~3.7s per charge to average the 2.1s per snap the measurement calls for.
# ⚠️ Do NOT reach for the huddle (`_classifyTempoIntent`'s DEFAULT_BASE) instead. Snap-to-
# snap on a running clock already matches the NFL at ~38s; inflating it would break a
# correct number to compensate for a missing system.
# ⚠️ WHOLE SECONDS — `gameClockSeconds` is an integer formatted with `:02d`, so a
# fractional charge turns the game clock into a float and breaks every clock display.
#
# ⚠️ 2 IS DELIBERATELY SHORT OF THE MEASURED 4, AND THAT IS A JUDGEMENT, NOT AN
# OVERSIGHT (owner call, 2026-09-20). The penalty clock asks for ~3.7s per
# running-clock snap, i.e. 4 on the nearest tick. At 4 the snap count lands (63.8
# scrimmage plays a team-game against the NFL's 61.7) and SCORING GETS WORSE, falling
# to 42.7 against real football's 45.2 — further off than the 46.3 it started at.
# TWO ERRORS HAD BEEN CANCELLING: this charge removes snaps and DRIVES together
# (plays per drive holds at ~6.7 across the whole sweep), so at correct volume the sim
# gets 10.5 drives against the NFL's 11.0 and scores less for want of possessions, not
# for want of efficiency — points per drive measures 2.03 against 2.05.
#   runoff  scrim plays   drives   points        (500 games an arm)
#      0        69.4       11.3     46.3
#      2        66.7       11.0     45.3     <- here: drives and points both land
#      4        63.8       10.5     42.7     <- volume lands, scoring does not
#    NFL        61.7       11.0     45.2
# ⚠️ SO THE REAL RESIDUAL IS DRIVE LENGTH: 6.7 plays a drive against 6.2. Shorten
# those (drives ending sooner — three-and-outs, turnovers) and drives return to 11.0,
# which puts BOTH volume and scoring right and lets this go to its measured 4. Until
# then 2 keeps the scoring honest at the cost of leaving volume ~8% high; do not read
# it as the penalty clock, it is 57% of it.
DEAD_BALL_ADMIN_SECONDS = int(_os.environ.get('FLOOS_DEAD_BALL_SECS', '2'))

# ---- Contact: can the receiver get his hands on it? (Play.calculateCatchProbability) ----
# A logistic in throw quality, replacing a piecewise form whose slope fell from 1.6 to 0.45
# at exactly tq 70 — where 76% of throws land, since short averages 79 and medium 70.6. The
# corner flattened the model precisely where it was used most and left those two tiers 3.8
# contact points apart against a real 14.6-point completion gap.
# ⚠️ TUNE THE CENTRE AND STEEPNESS AGAINST THE TIER SPREAD, NOT THE LEAGUE MEAN — the same
# trap `SACK_PROB_CAP` documents. Raising the ceiling or dropping the centre lifts every
# tier together and says nothing about whether a medium throw is harder than a short one,
# which is the thing that was wrong.
PASS_CONTACT_CEILING = float(_os.environ.get('FLOOS_CONTACT_CEIL', '99.0'))
# ⚠️ CALIBRATED ON THE LIVE LEAGUE, NOT THE SYNTHETIC POOL (36.0 -> 32.0, 2026-09-20).
# Fitted first against `scenario._makeTeam`'s pool, where QB accuracy has a standard
# deviation of 5.6 against the real league's 11.2 — half the spread at nearly the same
# mean. `baseContact` is a LOGISTIC, so a wider input spread changes the AVERAGE output
# and not merely its variance: measured, the same constants gave 65.7% completion on
# the synthetic pool and 61.5% on the season-7 roster, overshooting the 64.2% target
# instead of landing on it. Re-measure with `playcall_nfl_check.py --db <copy>`.
PASS_CONTACT_CENTER = float(_os.environ.get('FLOOS_CONTACT_MID', '32.0'))
PASS_CONTACT_STEEPNESS = float(_os.environ.get('FLOOS_CONTACT_K', '0.050'))
# Reach helps most on a ball that is badly placed; these are the ends of the old 0.05 /
# 0.4 / 0.7 band ladder, now ramped continuously by how errant the throw is.
PASS_REACH_WEIGHT_SHARP = 0.05
PASS_REACH_WEIGHT_ERRANT = 0.70

# Share of a depth tier's weight that survives with NO field left at all
# (Game._applyFieldDepthGate). Not zero, because a tier mean is the centre of a band and
# the shallow end of `deep` still fits from the 20 — the NFL throws deep 3.3% of the time
# inside 27 yards against 10.7% beyond it, and 0.0% inside the 20.
FIELD_DEPTH_GATE_FLOOR = 0.15
# Perception bonus the QB gives the route at the CALLED depth on a long or deep call (the
# progression starts with the concept that was called). Perception only.
PASS_CALLED_DEPTH_READ_BONUS = 15.0

PASS_DEPTH_MEANS = {
    'short': float(_os.environ.get('FLOOS_DEPTH_SHORT', '3.35')),
    'medium': float(_os.environ.get('FLOOS_DEPTH_MEDIUM', '8.25')),
    'long': float(_os.environ.get('FLOOS_DEPTH_LONG', '17.0')),
    'deep': float(_os.environ.get('FLOOS_DEPTH_DEEP', '27.0')),
}

# YAC shape. The sim is dink-and-dunk: it throws MORE than real football and
# completes MORE, but each completion is tiny (Y/C 8.3 vs ~11.2, YAC 33% vs ~50%).
# Two suppressors -- a receiver slips the first tackler only ~25-35% of the time
# (YAC_GATE_A_BASE / _CAP), and YAC_THROW_MULT then cuts everything again by 0.75
# for an average 66.6 throw. Fixing this ALONE would overshoot yards and scoring,
# so it is paired with fewer attempts (see FIRST_DOWN_RUN_WEIGHT) to keep total
# yardage flat: the same yards from fewer, longer completions.
# Per-tier YAC ceilings. These were nearly FLAT across tiers -- a short pass had
# almost the same explosive ceiling as a deep one (housecall mean 12 vs 14) -- so
# most big pass plays were short throws with a long run after, and a called "long"
# play could travel 10 yards through the air and still be the shorter gain. Big
# plays should come from genuine downfield throws. Tightening the short tiers and
# lengthening the deep air bands REDISTRIBUTES yardage rather than adding it.
# ⚠️ `fallForward` IS ONLY RAISED FOR **DEEP**, AND A RISING LADDER WAS WRONG. It was first
# set 1.0/1.5/2.2/4.2 on the reasoning that forward progress scales with how fast the
# receiver is already moving. That reasoning is sound and the DATA is not monotonic: real
# YAC runs 4.04 / 3.26 / 4.13 / 5.69, DIPPING at medium, because a short throw is caught in
# space with blockers (screens, slants) while a 6-10 yard throw is caught in coverage. A
# rising ladder therefore pushed medium and long OVER (3.97 and 4.84 against 3.26 and 4.13)
# while only deep had ever been short. Narrowed to deep alone: per-tier error 0.59 -> 0.26,
# and scoring recovered 43.0 -> 45.0.
# ⚠️ `fallForward` IS THE STAGE THAT WAS NOT PER TIER, AND IT IS THE ONE THAT DOMINATES A
# DEEP CATCH. Every other stage here has always been tier-scaled; gate A's FAIL branch — the
# receiver tackled by the man covering him — drew `normal(1.0, 1.0)` against a flat cap for
# every tier alike. But that branch is forward progress at contact, and progress scales with
# how fast the receiver is already moving: a man catching a screen is nearly stationary,
# while one catching a 27-yard go route is at full speed with the defender trailing him.
# Measured on live rosters, 37% of deep completions gained NOTHING after the catch and deep
# YAC came to 2.71 against real football's 5.69 — the largest single gap in the passing
# model, and not a field-position artifact: those completions average 32.9 yards of room
# against the NFL's 28.3, and only 10% are capped by the end zone.
YAC_TIER_CAPS = {
    'short':  {'pass': int(_os.environ.get('FLOOS_YACC_S_P', '4')),
               'bFail': int(_os.environ.get('FLOOS_YACC_S_B', '5')),
               'house': int(_os.environ.get('FLOOS_YACC_S_H', '7')),
               'fallForward': float(_os.environ.get('FLOOS_YACF_S', '1.0')), 'failCap': 3},
    'medium': {'pass': int(_os.environ.get('FLOOS_YACC_M_P', '6')),
               'bFail': int(_os.environ.get('FLOOS_YACC_M_B', '8')),
               'house': int(_os.environ.get('FLOOS_YACC_M_H', '10')),
               'fallForward': float(_os.environ.get('FLOOS_YACF_M', '1.0')), 'failCap': 4},
    'long':   {'pass': 6, 'bFail': 12, 'house': 14,
               'fallForward': float(_os.environ.get('FLOOS_YACF_L', '1.4')), 'failCap': 5},
    # ⚠️ DEEP'S CEILINGS SHOULD EXCEED LONG'S, and they did not — `pass` and `house` were
    # identical to the tier below. A receiver who catches at 17 yards and slips the tackler
    # still has a safety in front of him; one who catches at 27 has broken through the
    # coverage, which is why real YAC is HIGHEST on deep balls (5.69) rather than tapering.
    'deep':   {'pass': int(_os.environ.get('FLOOS_YACC_D_P', '8')),
               'bFail': int(_os.environ.get('FLOOS_YACC_D_B', '15')),
               'house': int(_os.environ.get('FLOOS_YACC_D_H', '16')),
               'fallForward': float(_os.environ.get('FLOOS_YACF_D', '3.8')), 'failCap': 7},
}
# ⚠️ RAISED, AND PAIRED WITH TIGHTER DOWNFIELD COVERAGE rather than with fewer attempts.
# The note above is right that fixing YAC alone overshoots yards and scoring — measured
# once at 262-282 passing yards and 43-47 points — and it proposed paying for it by cutting
# attempts via FIRST_DOWN_RUN_WEIGHT. There is a second way to buy the same room that does
# NOT touch the pass/run balance: complete FEWER of them. Deep passes were completing 61.7%
# against a real-world ~38%, so tightening `routes.SEPARATION_BY_TIER` removes completions
# instead of attempts and lands in the same place — "the same yards from fewer, longer
# completions", which is what that note asked for.
YAC_GATE_A_BASE = float(_os.environ.get('FLOOS_YAC_BASE', '30'))
YAC_GATE_A_CAP = float(_os.environ.get('FLOOS_YAC_CAP', '56'))
YAC_GATE_A_FAIL_CAP = int(_os.environ.get('FLOOS_YAC_FAILCAP', '3'))
# throwQuality -> YAC multiplier. Average league throw quality is ~66.6, so the
# 60-79 band is the one that matters most for league-wide YAC.
YAC_THROW_MULT = {
    'elite': float(_os.environ.get('FLOOS_YACM_ELITE', '1.0')),   # >= 80
    'good': float(_os.environ.get('FLOOS_YACM_GOOD', '0.85')),    # 60-79
    'poor': float(_os.environ.get('FLOOS_YACM_POOR', '0.45')),    # 40-59
    'bad': float(_os.environ.get('FLOOS_YACM_BAD', '0.20')),      # < 40
}
# 1st-down run weight -- the single biggest lever on the league pass/run split
# (most plays happen on 1st down). 55 is fitted to the NFL's 46% 1st & 10 pass rate
# (2026-09-14; was 50); raising it cuts pass
# attempts, which is what makes room for longer completions without inflating
# total yardage.
FIRST_DOWN_RUN_WEIGHT = float(_os.environ.get('FLOOS_FD_RUN', '55'))

# ---- Base play-call table (read by Game._getBasePlayWeights) ----
# {row: [(maxYardsToGo, runWeight, (short, medium, long, deep)), ...]}, first matching
# row wins. Row 1 is 1st down, row 3 is the LAST down before the final one (3rd of 4,
# 2nd of 3, 4th of 5), row 2 is every down in between.
#
# ⚠️ TWO DIALS PER ROW, KEPT APART ON PURPOSE. `runWeight` (out of 100) sets run vs pass;
# the tuple is only the SHAPE of the passing game and is rescaled to fill whatever the
# run weight leaves. So retuning the run/pass split cannot move the depth mix and
# vice versa — the depth rows are separately being reworked.
#
# ⚠️ THESE ARE WEIGHTS BEFORE EVERY MODIFIER LAYER, NOT TARGET RATES. The situational,
# matchup, coach, gameplan and audible layers all act after this, so a row's realized
# pass rate is not 100 - runWeight. Fit them against the REALIZED rate (see the harness
# notes in the 2026-09-14 play-calling audit) or they will drift off the target.
PLAY_CALL_BASE_ROWS = {
    # ⚠️ DEPTH SHAPES ARE SOLVED, NOT FITTED (2026-09-20). Each row's tuple is the NFL's
    # OPEN-FIELD throw mix for that same down and distance, run backwards through the
    # measured call -> throw matrix: a called tier does not always get thrown, because
    # `_selectPassPlay` draws a play and the QB then reads THAT PLAY'S routes, so a deep
    # call comes out deep 73% of the time and the rest checks down. That transfer is a
    # deliberate model, it is measurable, and it inverts (condition number 1.6), so the
    # rows are `NFL_shape @ inv(M)` rather than a multiplier turned until the output
    # matched. Re-measure M and re-solve if anything touches the read or the play pools.
    #
    # ⚠️ EVERY ROW'S PASS TOTAL IS PRESERVED TO THE DECIMAL, which is what makes this safe:
    # pass rate is `sum(tuple) / (runWeight + sum(tuple))`, so redistributing INSIDE the
    # tuple cannot move the down-and-distance fit those run weights were fitted for.
    #
    # ⚠️ WHAT THE OLD SHAPES GOT WRONG WAS THE CONCEPT, NOT THE CALIBRATION. They treated
    # DEEP as the distance-chasing tier — 0.0 on 2nd & 1-3 and 3rd & 1-6, scaling up with
    # yards needed. Real football is the opposite: deep is FLAT at 7-11% of throws in every
    # bucket measured (2nd & 1 is 9.1%, 3rd & 1 is 8.5%), because a shot is a coverage
    # question and a defense squatting on the sticks is when it is most available. LONG is
    # the tier that chases distance (13.2% at 3rd & 1 to 21.1% at 3rd & 10) and SHORT is
    # its mirror (61.5% down to 35.8%). Measured, the sim threw deep on 0.0% of 1-3 to go
    # against the NFL's 7.6%, and 2.1% on 3rd down against 10.6%.
    #
    # ⚠️ AND A HARD ZERO IS WHY THE PREVIOUS PASS MISSED IT ENTIRELY: that correction was
    # multiplicative (deep x2.8), and 2.8 x 0 is 0, so it was a no-op in exactly the five
    # rows with the worst deficit. Long, never zero, landed on its target; deep stalled at
    # 4.0% against 9.3%. Prefer absolute shapes here over multipliers for that reason.
    #
    # ⚠️ FIELD POSITION IS NOT IN THIS TABLE AND MUST NOT BE PUT BACK IN. These rows
    # describe an OPEN FIELD; `Game._applyFieldDepthGate` applies the one geometric limit
    # (a 27-yard route needs 27 yards) once, so the goal-to-go rows below carry the same
    # shape as any other and are gated by where the ball is, not by what down it is.
    # Fitted 2026-09-14: two passes of run-the-harness / move-each-row-by-the-log-odds-gap,
    # after audibles learned the situation. Realized pass rate by down & distance now sits
    # within ~1 point of NFL 2021-25 on average (was 15.5). Trailing comment = NFL target
    # pass rate for that bucket (one-score games, not the last 2:00 of a half).
    1: [
        (1, 68.0, (24.5, 6.6, 13.1, 9.7)),    # 1st & goal from the 1       21%
        (3, 66.0, (24.5, 6.6, 13.1, 9.7)),    # 1st & goal, 2-3             28%
        (6, 64.5, (24.5, 6.6, 13.1, 9.7)),    # 1st & goal, 4-6             28%
        (9, 64.0, (24.5, 6.6, 13.1, 9.7)),    # 1st & goal, 7-9             30%
        (99, FIRST_DOWN_RUN_WEIGHT, (24.7, 6.7, 13.0, 9.5)),   #            46%
    ],
    2: [
        (1, 78.0, (18.1, 5.0, 10.3, 8.5)),    # 2nd & 1                     22%
        (2, 67.0, (19.6, 5.4, 10.2, 6.7)),    # 2nd & 2                     30%
        (3, 64.0, (19.3, 6.2, 8.8, 7.6)),    # 2nd & 3                     36%
        (6, 50.0, (26.8, 8.3, 12.6, 8.3)),    # 2nd & 4-6                   50%
        (9, 27.0, (26.9, 9.1, 12.0, 8.0)),    # 2nd & 7-9                   70%
        # ⚠️ 2nd & 10 runs MORE than 2nd & 7-9 in the NFL (63% vs 70% pass), and that is
        # not a fitting artifact: it usually follows an incompletion on 1st down, and
        # offenses balance back. Don't "smooth" it.
        (10, 35.0, (43.1, 16.2, 20.3, 14.2)),  # 2nd & 10                    63%
        (99, 15.0, (43.3, 15.5, 21.2, 13.8)),  # 2nd & 11+                   82%
    ],
    3: [
        # ⚠️ 3rd & 1, 2 and 3 are THREE DIFFERENT PLAYS in the NFL (22% / 61% / 79% pass).
        # The old table lumped them into one 60-run row, which made 3rd & 1 too pass-heavy
        # and 3rd & 3 badly too run-heavy at the same time.
        (1, 77.0, (18.5, 5.9, 9.0, 8.0)),     # 3rd & 1                     23%
        (2, 35.0, (19.7, 7.4, 8.1, 6.2)),     # 3rd & 2                     61%
        (3, 16.0, (18.8, 7.5, 7.6, 7.5)),     # 3rd & 3                     79%
        (6, 6.0, (25.8, 16.2, 18.7, 14.5)),     # 3rd & 4-6                   93%
        (9, 2.0, (25.2, 21.0, 26.2, 21.0)),    # 3rd & 7-9                   97%
        (15, 3.0, (30.0, 11.7, 28.7, 23.0)),   # 3rd & 10-15                 96%
        (99, 6.0, (70.8, 14.3, 29.0, 27.1)),   # 3rd & 16+ (too rare to fit) 86%
    ],
}

# ---- Run Gate Model (three stages with carrier momentum) ----
# A carry is three contests: the line, the second level, the open field. What
# makes them mean something is that the runner's STATE carries between them --
# how you cleared one gate sets your odds at the next.
#   clean     : untouched, at full speed  -> edge to the runner
#   contacted : broke a tackle, slowed    -> roughly even, slight edge defender
#   fought    : forced through a plugged gap -> at a disadvantage
# At each contact the runner either powers through or elects a move; flair
# (creativity + xFactor) decides whether he tries something, the move's own
# physical attribute decides whether it works. See Game._resolveRunGates.
RUN_GATE_MODEL_V2 = _os.environ.get('FLOOS_RUN_GATES') != 'off'
# ── The goal line squeezes the field (Play._fieldCompression, 2026-10-12) ─────
# ⚠️ NEAR THE END ZONE THE DEFENSE HAS NO DEPTH TO DEFEND, and the engine had no
# field-position term, so a run from the 2 resolved like a 2-to-go run at midfield.
# Measured over 600 games on the live rosters against 2024 NFL play-by-play, TD rate by
# distance (run / pass): 1 yd 82/70 vs 58/47, 2 yd 62/64 vs 39/49, 3 yd 55/58 vs 37/34,
# 5 yd 38/46 vs 24/40 — and the two-point try converted 64% against the NFL's 41%,
# which is what made the Q4 conversion model go for two on most close-game touchdowns.
# Both tables below are MEASURED from NFL tracking, not fitted to a TD rate.
GOAL_LINE_COMPRESSION_ENABLED = _os.environ.get('FLOOS_GOAL_LINE') != 'off'
# Runs: how deep each defensive level stands at this many yards from the end zone,
# as a fraction of its midfield depth (BDB 2020: 31k handoffs 2017-19, defenders
# ranked by depth off the line at the handoff; midfield = yards 21-80). The yards a
# carrier gains before the next level meets him scale by that level's ratio; a run
# stopped at the line is stopped by the FIRST level, so its gain scales by that one.
#   second : mean of the 8th/9th-deepest defenders (midfield 3.4 / 4.9 yds)
#   third  : 10th-deepest (midfield 7.8)
#   deep   : the deepest man (midfield 15.3)
# Index = yards to the end zone (index 0 unused); past the end of a tuple the level
# stands at its full midfield depth.
GOAL_LINE_DEPTH_RATIO = {
    # first : the 5th-7th deepest (the front's second row, midfield 0.9 / 1.9 / 2.6)
    'first':  (1.0, 0.34, 0.44, 0.63, 0.71, 0.89, 0.90),
    'second': (1.0, 0.40, 0.47, 0.59, 0.66, 0.79, 0.87, 0.90, 0.91, 0.92, 0.96),
    'third':  (1.0, 0.32, 0.35, 0.41, 0.49, 0.59, 0.68, 0.71, 0.79, 0.85, 0.87,
               0.90, 0.90, 0.90, 0.90, 0.90, 0.93, 0.93, 0.93, 0.93),
    'deep':   (1.0, 0.22, 0.28, 0.30, 0.37, 0.44, 0.48, 0.49, 0.56, 0.62, 0.64,
               0.69, 0.73, 0.76, 0.81, 0.80, 0.85, 0.85, 0.86, 0.87, 0.89,
               0.94, 0.94, 0.94, 0.94, 0.94, 0.94, 0.94, 0.94, 0.94),
}
# Passes: the target's separation from the nearest defender when the ball arrives, as
# a fraction of midfield (BDB 2021: 16.6k targeted 2018 throws of 1-10 air yards,
# normalized within air-depth band; medians, buckets pooled for sample size: yte 1-8
# 0.64, 9-10 0.75, 11-13 0.86, 14-17 0.92, 18+ 1.0). Index = yards to the end zone.
GOAL_LINE_SEPARATION_RATIO = (1.0, 0.64, 0.64, 0.64, 0.64, 0.64, 0.64, 0.64, 0.64,
                              0.75, 0.75, 0.86, 0.86, 0.86, 0.92, 0.92, 0.92, 0.92)
# The bridge between the sim's openness scale and separation in yards: the same 21
# quantiles (0th..100th by 5) of the TARGETED receiver on a short throw at midfield,
# sim openness (600-game harness, 2026-10-12) against NFL separation at arrival
# (BDB 2021, air 1-5, yards 21-80). A goal-line receiver's openness is mapped to yards,
# shrunk by the ratio above, and mapped back. ⚠️ Re-measure the sim side if the
# openness model moves.
OPENNESS_QUANTILES_SIM = (0.0, 31.0, 38.0, 43.0, 47.0, 50.0, 53.0, 56.0, 59.0, 62.0, 64.0,
                          67.0, 69.0, 72.0, 75.0, 78.0, 82.0, 86.0, 91.0, 98.0, 100.0)
SEPARATION_QUANTILES_NFL = (0.10, 0.72, 1.01, 1.29, 1.61, 1.88, 2.14, 2.44, 2.73, 3.01, 3.31,
                            3.63, 4.02, 4.39, 4.85, 5.39, 6.02, 6.78, 7.77, 9.47, 23.21)
# ⚠️ PER DEPTH, BECAUSE AN NFL ROUTE IS TIGHTER THE DEEPER IT RUNS, AT RELEASE. Tracking
# (BDB 2021, targeted receiver, yards 21-80) puts the median separation when the ball is
# THROWN at 4.4 / 3.1 / 2.6 / 1.7 yards short to deep, while the defender closes only
# ~0.3-0.8 yards in the air at every depth. The sim generates openness with no depth term
# (it is what the QB reads, and the depth mix was solved through that read), so openness
# is read as "how open for his route" and mapped to arrival separation through each
# depth's own matched quantiles: sim openness of the targeted receiver (800-game harness,
# 2026-10-12) against NFL separation at arrival (air 0-5 / 5-10 / 14-19 / 23-30).
# The catch contest and the pick both read separation through these tables.
# ⚠️ Re-measure the sim side if the openness model or the read moves.
OPENNESS_QUANTILES_SIM_BY_DEPTH = {
    'short':  OPENNESS_QUANTILES_SIM,
    'medium': (0.0, 33.0, 40.0, 46.0, 50.0, 53.0, 57.0, 60.0, 62.0, 65.0, 67.0,
               70.0, 72.0, 75.0, 78.0, 81.0, 84.0, 88.0, 93.0, 99.5, 100.0),
    'long':   (0.0, 32.0, 39.0, 44.0, 47.0, 51.0, 54.0, 56.0, 59.0, 61.0, 64.0,
               66.0, 69.0, 71.0, 74.0, 77.0, 80.0, 84.0, 89.0, 96.0, 100.0),
    'deep':   (0.0, 34.0, 41.0, 45.0, 48.0, 51.0, 54.0, 57.0, 59.0, 62.0, 64.0,
               66.0, 69.0, 71.0, 74.0, 77.0, 81.0, 84.0, 89.0, 95.0, 100.0),
}
ARRIVAL_SEPARATION_NFL_BY_DEPTH = {
    'short':  SEPARATION_QUANTILES_NFL,
    'medium': (0.23, 0.56, 0.71, 0.85, 1.01, 1.19, 1.35, 1.54, 1.72, 1.91, 2.09,
               2.30, 2.56, 2.83, 3.16, 3.50, 3.91, 4.40, 5.03, 6.40, 18.95),
    'long':   (0.06, 0.59, 0.72, 0.86, 1.00, 1.12, 1.26, 1.42, 1.63, 1.86, 2.08,
               2.31, 2.58, 2.88, 3.31, 3.80, 4.37, 4.91, 5.55, 7.07, 15.03),
    'deep':   (0.14, 0.54, 0.64, 0.69, 0.75, 0.79, 0.89, 0.97, 1.05, 1.12, 1.27,
               1.36, 1.54, 1.68, 1.96, 2.31, 2.71, 3.16, 3.90, 5.52, 17.21),
}
RUN_GAP_OPEN = 74          # gap quality at/above this: clean release, no tackle attempt
RUN_GAP_PLUGGED = 38       # below this the gap is closed and the defender has the edge
# Winning the contact AT THE LINE is common -- it is "did I get past the front",
# not "did I break a tackle". Breaking one DOWNFIELD is genuinely rare, so it gets
# its own much lower base; without that split every run promoted to the open field
# and league ypc ran to 9.6.
RUN_CONTACT_BASE = 46      # line, partially open gap: roughly even, slight runner edge
RUN_CONTACT_PLUGGED = 16   # line, closed gap: only a genuinely elite back busts through
RUN_BREAK_BASE = 18       # second level / open field: an actual broken tackle
RUN_BLITZ_EDGE = 14        # blitzing LB is out of the run fit: easier clean second level
RUN_CONTACT_SWING = 0.30   # rating points -> percentage points in a contact contest
# ⚠️ RETUNED FOR A POST-LOSS SAVE, AND THE OLD VALUES DO NOT TRANSFER. These were sized
# when electing a move REPLACED the base carrier rating — it was the same roll, so
# electing cost nothing and a high rate was free. A save is now a SECOND chance on top of
# a contest already resolved, so every landed one is an extra broken tackle: at the old
# rate, moves landed on 6.4% of contests and took yards per carry from 3.84 to 4.45.
# Reaching for something audacious is meant to be rare and worth watching.
RUN_MOVE_ELECT_BASE = 0.06 # baseline chance of reaching for a move on a rep he just lost
RUN_MOVE_ELECT_FLAIR = 0.22  # ...scaled by flair, so flashy backs try things plodders don't
RUN_MOVE_BONUS = 5         # (legacy) pre-emptive bonus, no longer used by _contactContest
# ⚠️ THE SPLIT IS A RE-ATTRIBUTION, NOT A NEW SOURCE OF BROKEN TACKLES. Moving the runner
# move from a pre-emptive bonus to a post-loss save turns every landed save into an EXTRA
# break on top of a contest already resolved, where before it was folded into the same
# roll. Left uncompensated, saves landing on just 2.3% of contests took yards per carry
# from 3.84 to 4.13 (+7.6%) — a broken tackle is worth a great deal downstream in the gate
# model, so even a rare save moves the run game.
#
# So the base contest gives up what the save takes back. ⚠️ Applied to EVERYONE rather
# than only to players who own a move, and that asymmetry is the feature: a third of the
# league owns nothing, and those carriers are now genuinely worse at breaking a tackle
# than the ones who have learned something.
RUN_CONTACT_SAVE_OFFSET = 2.3   # points of base break chance made available to the save

# Gap selection (`Play.selectRunGap`, 2026-11-23). Vision is how accurately the back
# reads each gap; every back runs the CALLED gap unless another one looks clearly
# better; leaving it costs quality because the defense is flowing while he cuts, and
# agility is what makes the cut sharp; discipline is resisting the home-run bounce.
# ⚠️ It replaced discipline TIERS that locked any back at 70+ into the called gap even
# when it was stuffed, while a back under 70 read freely: crossing 70 cost 1.35 yards
# a carry, more than any physical attribute, and vision did nothing for a disciplined
# back. On prod's season-16 rosters that left xFactor (computed from focus and
# discipline) at -0.42 against yards per carry and the overall rating at +0.27.
RUN_GAP_READ_V2 = _os.environ.get('FLOOS_GAP_READ') != 'off'   # FLOOS_GAP_READ=off: the old discipline tiers
# The run model's ingredients (gap quality, gap choice, the three gates, the TE's
# blocking) read the GAME-DAY attribute copy, like the passing game. They read the
# profile, so league compression never reached a back or his blocker.
RUN_READS_GAME_ATTRIBUTES = _os.environ.get('FLOOS_RUN_GAME_ATTRS') != 'off'

# QB passing skill (`Play.calculateThrowQuality`, `Play.selectPassTarget`, 2026-11-23).
# Throw quality averaged the accuracy/arm blend 50/50 with X-Factor, so composure counted
# as much as both throwing attributes; on the season-16 rosters completion rate tracked
# accuracy at +0.24. The QB's read used vision tiers (jumps at 70 and 90).
# The TE's blocking makes the hole (`Play.calculateGapQuality`, 2026-11-23). Each gap's
# quality blended the back's own power/agility with the blocker's rating at 0.7 / 0.5 /
# 0.4 / 0.2 blocking, so the back helped make his own hole and was counted twice (his
# skill also decides the gap choice, the cut and every gate). A 100-power TE was worth
# only +0.4 yards a carry over a 60.
RUN_BLOCKING_V2 = _os.environ.get('FLOOS_RUN_BLOCKING') != 'off'
RUN_GAP_BLOCKING_IMPACT = {'A-gap': 0.9, 'B-gap': 0.8, 'C-gap': 0.6, 'bounce': 0.2}
# At the first contact (gate 1, not the bounce) the tackler's rating drops by this much
# per point the blocker is above the PIVOT, the league's average TE blocking (78.2 on the
# season-16 rosters, 77.5-80.8 across snapshots), so an average block changes nothing.
RUN_BLOCK_CONTACT_K = 0.75
RUN_BLOCK_CONTACT_PIVOT = 78
QB_SKILL_V2 = _os.environ.get('FLOOS_QB_SKILL') != 'off'
QB_THROW_XFACTOR_WEIGHT = 0.2      # X-Factor's share of a throw's base quality (was 0.5)
# Arm strength's share of the throwing blend by depth (accuracy takes the rest). Was
# 0.05 / 0.20 / 0.40 / 0.60 / 0.80, so arm only mattered on the quarter of throws that go long.
QB_ARM_TIER_WEIGHTS = {'short': 0.10, 'medium': 0.35, 'long': 0.55, 'deep': 0.70, 'hailMary': 0.80}
QB_READ_ERR_REF = 95               # vision where the read error is QB_READ_ERR_AT_REF
QB_READ_ERR_AT_REF = 5.0           # ± openness points (old tiers: ±5 at 90+, ±15 at 70-89, ±25 below)
QB_READ_ERR_PER_PT = 10 / 15
RUN_GAP_VISION_ERR_REF = 92         # vision where the read error is RUN_GAP_VISION_ERR_AT_REF
RUN_GAP_VISION_ERR_AT_REF = 5.0     # ± quality points; the old tiers' scale (±5/15/25 at 92/77/62)
RUN_GAP_VISION_ERR_PER_PT = 10 / 15  # extra error per vision point below the reference
RUN_GAP_VISION_ERR_MIN = 3.0
RUN_GAP_VISION_ERR_MAX = 30.0
RUN_GAP_SWITCH_MARGIN = 10.0        # how much better another gap must LOOK to leave the called one
RUN_GAP_CUT_COST = 25.0             # quality lost cutting to another gap, at agility 60
RUN_GAP_CUT_AGILITY_RELIEF = 0.6    # share of that cost an agility-100 back avoids
RUN_GAP_BOUNCE_CUT_MULT = 2.0       # bouncing outside is a longer cut than a cutback
RUN_GAP_BOUNCE_LURE_PER_PT = 0.6    # bounce overrated per discipline point under 80
# Entry-state modifier on the gate-2 / gate-3 roll. The negatives are deliberately
# steep: breaking a tackle should keep a run ALIVE, not routinely convert it into a
# housecall. Without that, every broken tackle cascaded to the open field.
RUN_STATE_EDGE = {
    'clean': 9,            # full speed, hard to square up
    'contacted': -6,       # broke one but lost his legs
    'fought': -10,         # squeezed through a pile, no momentum at all
}
RUN_MAX_BREAKS = 2         # tackles a carrier may break on one carry
RUN_SECOND_BREAK_PENALTY = 18  # ...and the second is this much harder

# ---- Advanced Metrics ----
# Thresholds for the derived per-play metrics. These describe how a play is
# CLASSIFIED for the box score; they do not feed resolution.
BAD_THROW_THRESHOLD = 45        # throwQuality below this counts as a bad throw
# throwQuality at or above this counts as a GOOD throw — a genuinely well-placed ball,
# the stat the throw-quality card family keys off. The bad-throw bar cannot serve: only
# 4.1% of throws fall under 45, so "not bad" is 96% of throws and triggers nothing.
# Calibrated to land near a third of throws (~12-14 a game) so it has card-trigger volume
# comparable to receptions. Measured over 1,502 QB games on a fresh sim: at 78 the rate was
# 29.3% (11.1/game, slightly tight); at 76 it is 35.0% (13.4/game, p90 28, max 50), which
# is the target band. Do not reuse BAD_THROW_THRESHOLD's mirror for this — only 3-4% of
# throws fall below 45, so "not bad" is ~96% of throws and triggers nothing.
GOOD_THROW_THRESHOLD = 76
CONTESTED_OPENNESS_THRESHOLD = 40  # receiver openness below this counts as contested
# A dropped pass is mostly on the receiver, but drop probability scales with how
# poorly the ball was placed (dropProb derives from un-secured contact, which is
# throw-driven), so the QB keeps a share of the negative swing.
WPA_DROP_RECEIVER_SHARE = 0.7

# ---- Leading-Team Ease-Off ----
# The sim modeled the trailing team giving up (_isGarbageTime) but never the
# LEADING team easing off, so a club building a blowout pressed at full intensity
# for four quarters and the trailing side often finished with nothing. Real teams
# rush three and keep everything in front once the result is settled — that soft
# coverage is why a blowout still usually has the loser scoring at least once.
# Applied to the leading team's effective run D, pass D and pass rush in the
# second half when they are up more than two scores (Game.leadEaseOffFactor).
# NOTE this is DEFENSE-only. The leading offense is affected separately, and only
# through play-CALLING (the Q3 drain + Q4 lead-protection floor in
# _applySituationalMods lean run and suppress deep/long) — its execution quality is
# untouched, i.e. a leading team still runs the ball just as well, it runs it more.
# WHO eases off is coach-scaled: 0.5*(1-aggressiveness) + 0.5*clockManagement maps
# to a 0.4x (killer, keeps his foot down) .. 1.6x (professional, calls off the dogs)
# multiplier on the ease-off, centered at 1.0 for a neutral coach so league-average
# behavior stays the measured one and the spread is character.
LEAD_EASE_OFF_ENABLED = _os.environ.get('FLOOS_LEAD_EASE') != 'off'
LEAD_EASE_OFF_MAX = float(_os.environ.get('FLOOS_LEAD_EASE_MAX', '0.15'))

# ---- Defensive Modifiers ----
# Whether the pre-game modifier chain reaches the DEFENSE. Team defense ratings
# are derived from PROFILE attributes at roster setup and never recomputed, and
# the per-defender lookups in runPlay/passPlay read `.attributes` as well — so
# without this, league compression, fatigue, funding morale, team disposition and
# form oscillation were all offense-only. A cold team still defended at full
# strength, and a stacked roster's defensive edge was never compressed at all.
# FLOOS_DEF_MODS=off reverts to the old offense-only behavior.
# MEASURED (8 leagues x 5 seasons/arm): switching this ON made parity WORSE, not
# better. Win spread barely moved (22.3 -> 21.9) but the playoffs got far more
# deterministic — champions with the league's best record went 28% -> 45%, and the
# Cinderella rate (champion from outside the top 8 by record) collapsed 12% -> 5%.
# Compression does shrink defensive talent gaps, but the same change also hands the
# confidence / disposition / funding-morale boosts to defenders, and those all
# correlate with already being good, which more than cancels it. So this ships OFF:
# the offense-only behavior is now a documented deliberate choice rather than an
# accident. FLOOS_DEF_MODS=on to re-enable (and re-measure before trusting it).
DEFENSE_MODIFIERS_ENABLED = _os.environ.get('FLOOS_DEF_MODS') != 'off'
# 'momentum'  — a run feeds itself and a slump deepens, bounded by FORM_DECAY.
#               The only shape measured to actually sustain a season arc.
# 'reverting' — the originally specced negative feedback. Stable, and measured to
#               CANCEL arcs: it exists to erase sustained deviation, which is
#               exactly what an arc is. Kept for A/B, not recommended.
FORM_FEEDBACK = _os.environ.get('FLOOS_FORM_FEEDBACK', 'momentum')
# Unconditional weekly decay on the offset. This is what bounds momentum — a club
# cannot stay lifted without continuing to over-perform, so positive feedback
# cannot run away. Measured: win-sd is unchanged vs the reverting design.
FORM_DECAY = float(_os.environ.get('FLOOS_FORM_DECAY', '0.80'))
# Whether form carries into the playoffs. The offset stops UPDATING at the end of
# the regular season either way, so ON means a club takes whatever arc it ended on
# into the bracket — peaking at the right time is the canonical Cinderella story,
# and the alternative is that a late surge evaporates exactly when it matters.
FORM_PLAYOFFS_ENABLED = _os.environ.get('FLOOS_FORM_PLAYOFFS') != 'off'
# How much of the offset carries into the bracket. Full weight measured out at 40%
# of champions coming from outside the top 8 by record (and the best record winning
# only 8% of the time), which reads as the regular season not mattering; zero
# weight goes the other way at 8% / 35%. This scales between those two endpoints.
FORM_PLAYOFF_SCALE = float(_os.environ.get('FLOOS_FORM_PLAYOFF_SCALE', '0.5'))
# Asymmetry on the DOWN side only. Measured: the form layer causes essentially the
# whole shutout increase (7.0% -> 10.2% of team-games) while leaving mean scoring
# untouched (30.4 -> 30.2) — it is pure tail-widening, and the bottom tail is a
# slumping club getting blanked. Damping the negative half keeps the arcs (which
# are driven by the swing, not by the depth of the trough) while pulling the bad
# tail back in. 1.0 = symmetric.
FORM_DOWNSIDE_SCALE = float(_os.environ.get('FLOOS_FORM_DOWNSIDE', '0.6'))
FORM_WINDOW = 4        # games in the "recent form" window
FORM_PULL = float(_os.environ.get('FLOOS_FORM_PULL', '0.50'))   # how hard a deviation from your own baseline pulls back
# How fast formOffset chases its target each week (0-1). Doubles as the layer's
# MEMORY: a high value makes the offset flicker week to week and average out
# inside a game day, contributing nothing at the block scale form is measured on.
# Keep it slow enough that a hot spell lasts a few weeks.
FORM_REVERSION = float(_os.environ.get('FLOOS_FORM_REVERSION', '0.45'))
# Weekly gaussian wobble — the un-earned part of a slump. ⚠️ SCALES WITH FORM_MAX: it was
# 0.050 against a 0.14 cap, and at a 0.05 cap that same sd alone holds a club's offset at
# ~0.045, i.e. near the cap, so form would be noise wearing a mental label. 0.018 keeps the
# original share of the range (0.05 x 0.05/0.14).
FORM_NOISE = float(_os.environ.get('FLOOS_FORM_NOISE', '0.018'))
# ⚠️ ±5%, DOWN FROM ±14% (owner, 2026-09-28): FORM MUST COLOR A ROSTER, NOT OVERRIDE IT.
# Compression leaves the talent gap between rosters at roughly ±6% around the league mean
# (a 95 plays ~90, a 70 ~78), so a ±14% form swing outweighed the roster itself. Measured
# on the season-8 prod snapshot (25 runs/arm): team strength spread DOUBLED across the
# season (6.3 -> 13.3 pts/game; the NFL holds 7.3 -> 8.7), 29.7% of games were decided by
# 21+ (NFL 16.1%) and underdogs won by 21+ in 9.2% (NFL 3.2%) — the "heavy underdog
# blowouts" and back-to-back rematches that looked nothing alike (margin corr 0.04).
FORM_MAX = float(_os.environ.get('FLOOS_FORM_MAX', '0.05'))     # clamp on the multiplier

# How the roster's mental state sets the size of a form move:
#   target *= FORM_TRAIT_BASE + FORM_TRAIT_SCALE * trait
# where trait is collectiveResolve (climbing) or collectiveVulnerability (falling), both
# 0 (bulletproof / checked out) .. 1. ⚠️ WAS 0.5 + 1.0 x trait, WHICH MADE THE MENTAL STATE
# NEARLY IRRELEVANT: prod rosters span trait 0.04-0.44, so the gain ran 0.54-0.94 and a
# disciplined club swung more than half as hard as a volatile one. The layer's arcs were
# then driven by results chasing results, not by the minds on the roster — measured, the
# early-to-late swing correlated with mental state at +0.25 with the layer ON and +0.25
# with it OFF, i.e. it contributed no mental signal at all. 0 + 2 x trait means a
# bulletproof roster does not move and a trait of 0.5 moves exactly as before.
FORM_TRAIT_BASE = float(_os.environ.get('FLOOS_FORM_TRAIT_BASE', '0.0'))
FORM_TRAIT_SCALE = float(_os.environ.get('FLOOS_FORM_TRAIT_SCALE', '2.0'))

# ---- Prospect Pipeline ----
# Prospects are drafted rookies stashed on the team's pipeline (not roster-eligible).
# They develop each offseason via offseasonTraining(), same as active players, and
# are eligible for promotion when a starter slot opens up.
PROSPECT_SLOT_CAP_PER_POSITION = 2  # Each team may hold at most N prospects per position
PROSPECT_DEVELOPMENT_WINDOW = 3     # Max offseasons a prospect can remain in the pipeline before forced release
PROSPECT_PROMOTION_RATING_THRESHOLD = 70  # Fallback auto-promote if best prospect meets this rating
ROOKIE_DRAFT_CLASS_SIZE = 24        # Rookies generated per season (one per team max)

# ---- Rookie Scouting ----
# Rookie class is generated at season start; fans can scout + vote on prospects
# all season. Scouting accuracy = coach.scouting + funding tier bonus, and
# determines how wide the potential-attribute range is in the scouted view.
# Scouting band → potential attribute ± range (wider = less certain):
SCOUTING_BANDS = [
    (95, 0),    # ≥95: exact value
    (80, 5),    # 80-94: ±5
    (65, 10),   # 65-79: ±10
    (0, 15),    # <65: ±15
]
# ⚠️ ACCURACY COMES FROM `frontOfficeBrain.scoutingVision`, NOT FROM THE LINE ABOVE.
# The comment above this table says accuracy is "coach.scouting + funding tier bonus",
# and FUNDING_SCOUTING_BONUS is the OLD MARKET-TIER SYSTEM, superseded by
# facilityEffect('scouting_bonus'). `scoutingVision` already blends the GM's own
# `scouting` with the Scouting Department behind FO_SCOUT_FACILITY_ENABLED, and is what
# every other front-office judgement uses — so the band rides it and there is one
# definition of how well a club sees. ✅ This is also what finally makes the Scouting
# Department honest: its UI copy promises "clearer read on draft prospects" and until
# now it only sharpened free-agent valuations.
FUNDING_SCOUTING_BONUS = {'MEGA_MARKET': 5, 'LARGE_MARKET': 3, 'MID_MARKET': 0, 'SMALL_MARKET': -3}

# ---- The band narrows as the season runs ----
# Band width scales with BOTH scouting accuracy and how long the club has been
# watching. A club on the ±10 tier, true potential 88, one fixed opinion:
#
#   week 1  band ±14  believes 96  shows  82-100
#   week 8  band ±10  believes 94  shows  84-100
#   week 15 band ±7   believes 92  shows  85-99
#   week 22 band ±4   believes 90  shows  86-94
#
# ✅ THE BELIEF CONVERGES ON THE TRUTH AS WELL AS THE RANGE, because the error scales
# with the band and the club's own draw is FIXED. Early it is confidently wrong-ish and
# openly unsure; late it is close and knows it. Nothing ever jumps — the same opinion
# simply sharpens, which is exactly what a fan should see after a facility upgrade too.
#
# ✅ A PERFECT SCOUT IS UNAFFECTED: SCOUTING_BANDS gives ±0 at accuracy ≥95, and zero
# times any scale is still zero. An elite scouting operation sees the exact number in
# week 1 and has nothing to gain from waiting — the Department's ceiling being worth
# something.
#
# This is what gives the trade deadline a shape. Without it a pick is exactly as
# knowable in week 3 as in week 22, and there is no reason to trade at one moment
# rather than another.
SCOUT_BAND_EARLY = 1.4
SCOUT_BAND_LATE = 0.4

# ⚠️ THE ERROR IS NARROWER THAN THE RANGE THAT IS SHOWN, and conflating them makes the
# UI lie. If a club's misjudgement were drawn at the full band width, then `belief ± band`
# contains the truth exactly when |draw| <= 1 — i.e. ONE CLUB IN THREE is shown a range
# the real number falls outside. A page that says "82-100" about an 78 is not uncertainty,
# it is a wrong answer with error bars on it.
#
# Drawing the error at half the band makes the stated range a ~2-sigma interval, so it
# contains the truth ~95% of the time while the belief spread — which is what actually
# makes two clubs disagree and trade — stays wide.
SCOUT_ERROR_SIGMA_FRACTION = 0.5

# ---- The cull ----
# ⚠️ IT SHIPS WITH THE DRAFT, NOT AFTER IT. 192 roster spots are FIXED. Growing the
# candidate population raises the bar with no change to how players are generated —
# pure selection pressure. Resampling the current empirical rating distribution:
#
#     population   rostered mean   4-star-plus share
#        224 (today)     80.5            35%
#        300             83.0            48%
#        400             85.0            63%
#
# Intake of one class a season against ~19 replacement need (192 spots / median
# longevity 10) leaves a ~13/season surplus. Unchecked that reaches ~63% four-star by
# season 20 — EVERY TEAM ENDS UP WITH FOUR-STAR PLAYERS, which is the one thing this
# feature must not do. A cull at the surplus rate holds it flat at 34% indefinitely.
# "After" means the pool grows 13 a season until it arrives.
CULL_ENABLED = True

# Seasons a never-rostered player sits in the pool before he is eligible. A grace
# window, not a probation: one offseason of going unpicked says more about the draft
# order than about the player.
CULL_MIN_POOL_SEASONS = 2

# ⚠️ THE BAR IS RELATIVE TO THE LEAGUE'S OWN MEAN, NOT AN ABSOLUTE NUMBER — the same
# self-normalising argument as the anomaly threshold. An absolute bar written against
# today's curve silently stops culling the moment the curve moves, which is precisely
# what this exists to prevent it from doing.
#
# ⚠️ IT CANNOT BE CALIBRATED AGAINST CURRENT DATA: none of today's free agents have
# seasonsPlayed == 0, so there is no population to fit against. The fraction is chosen
# on judgement and MEASURED once a class has actually cycled through.
CULL_RATING_FRACTION_OF_MEAN = 0.92

# ============================================================================
# FACILITIES  (Markets→Facilities system — see docs/MARKETS_FACILITIES_PLAN.md)
# ============================================================================
# Fan-funded, fan-voted team facilities replace the passive market-tier perks.
# Each facility drives an effect the sim ALREADY applies (the FUNDING_* dicts
# above); the per-level effect curves are calibrated so the one-time
# tier→facilities MIGRATION reproduces today's perks with no nerf:
#   MEGA_MARKET→Lv4, LARGE_MARKET→Lv3, MID_MARKET→Lv2, SMALL_MARKET→Lv1.
# Read the level→effect tables below at those indices to confirm parity.
# The lone deliberate change: SMALL-market PENALTIES become neutral — a built
# facility can't be a penalty, so the floor rises from "penalized" to "neutral,
# just hasn't built much yet" (Lv0/Lv1 = 0). Lv5 is a new above-MEGA ceiling.
# ⚠️ THE LOW LEVELS ARE NO LONGER DEAD (2026-08-31). The curves were back-loaded so
# the one-time tier migration reproduced the old perks exactly, and the smoothing was
# left as a pending tuning task — which it stayed, long past the migration that needed
# it. Measured on the live league: 25 of 32 clubs held a Scouting Department at level 1
# or 2, where the ladder read 0, so they had paid Floobits and upkeep for literally no
# effect. Recovery was 30 of 32 and the Locker Room 29 of 32. Reported by fans as
# pouring money into scouting and watching the team get worse anyway — they were right,
# and it was worse than they thought: it was doing nothing at all.
# Levels 3-5 are UNCHANGED, so anything the migration pinned is still pinned; only the
# two levels that paid nothing now interpolate toward level 3.
FACILITY_MAX_LEVEL = 5

# ⚠️ RESIZED SO A FULLY BUILT SET IS WORTH ABOUT +3 WINS A SEASON (owner, 2026-10-03:
# facilities must make "a noticeable impact"; target chosen by the owner). Measured
# before, with every facility at level 5 against level 0 (`FLOOS_FACILITY_FORCE`, 3
# leagues x 4 seasons): +1.2 wins, nearly all Recovery, with the Locker Room and
# Scouting indistinguishable from noise and the Stadium read by nothing. Sized from the
# rating-multiplier price (~0.45 wins a season per 1%), then measured and nudged: a first
# pass at Locker Room 1.5% / Stadium 3% measured +2.3 wins (3 leagues x 4 seasons), so they
# are 2% in every game and 4% at home. Recovery and Training as they were. Scouting moves a GM's judgment up to +20 points (was 7), so a
# poor evaluator with a full department sees like a good one.

# facility_key -> {name, effect (which sim effect it drives), levels[0..5]}
FACILITY_CATALOG = {
    'training':    {'name': 'Training Facility',    'effect': 'dev_bonus',
                    'levels': [0, 0.72, 1.44, 2.16, 2.88, 3.6]},          # player-dev bias (player_development.developmentBias); facilities carry 60% of it (owner, 2026-10-30)
    'locker_room': {'name': 'Locker Room',          'effect': 'morale',
                    'levels': [0.0, 0.007, 0.014, 0.021, 0.028, 0.035]},     # rating edge in every game (Game._applyFacilityEdge); its second job is LOCKER_ROOM_SETBACK_CUSHION
    'recovery':    {'name': 'Recovery Center',       'effect': 'fatigue_reduction',
                    'levels': [0.0, 0.15, 0.35, 0.55, 0.75, 0.90]},        # share of weekly fatigue gain removed (seasonManager._accumulateFatigue); L5 = nearly fresh all season
    'scouting':    {'name': 'Scouting Department',    'effect': 'scouting_bonus',
                    'levels': [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]},           # department share of the GM's vision (frontOfficeBrain.scoutingVision); facilities carry 60% (owner, 2026-10-30)
    'stadium':     {'name': 'Stadium',               'effect': 'home_morale',
                    'levels': [0.0, 0.008, 0.016, 0.024, 0.032, 0.040]}, # rating edge in home games (Game._applyFacilityEdge)
}

# ⚠️ THE LOCKER ROOM'S SECOND JOB: IT ABSORBS SETBACKS (owner, 2026-10-30: the flat edge
# alone "doesn't move the needle", and fans could not see it working). The share of every
# confidence / determination LOSS a team's players take that the Locker Room absorbs, by
# level: a losing streak's post-game hit (Player.postgameChanges), a hot team's complacency
# drift (SeasonManager._applyMidseasonFormShift), a toxic room's pull
# (_propagateAttitudeContagion), a cold stretch of the form layer (_updateTeamFormOffsets)
# and an in-game mistake (Player.updateInGameConfidence). Gains are never touched, and
# momentum is exempt so its offset can be removed exactly. Read through
# Team.setbackCushion(), which honors FLOOS_FACILITY_FORCE like facilityEffect.
LOCKER_ROOM_SETBACK_CUSHION = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5]

# Migration: starting level for the four legacy-perk facilities by current tier.
MIGRATION_TIER_START_LEVEL = {'MEGA_MARKET': 4, 'LARGE_MARKET': 3, 'MID_MARKET': 2, 'SMALL_MARKET': 1}
MIGRATION_STADIUM_START_LEVEL = 0  # new facility nobody has built yet

# Appeal (FA-draft attractiveness) = weighted sum of facility levels. Flat
# weights to start; higher Appeal drafts free agents first. Tune later.
APPEAL_LEVEL_WEIGHTS = {k: 1.0 for k in FACILITY_CATALOG}

# ---- Facility economy (share-denominated costs; plan doc §5) ----
# Costs/upkeep are denominated in SHARES, not absolute Floobits, so they
# self-scale with the economy: 1 share = (total Floobits distributed to users
# last season) / num_teams. Indexed by level (0..5): the cost to REACH a level
# and the per-season cost to MAINTAIN it. Lv0 = free (unbuilt). At S10's ~6,000F
# share these read as Lv5 upgrade ≈ 5,100F, Lv5 upkeep ≈ 1,800F/season; full-max
# (5 facilities × Lv5) ≈ 9,000F/season upkeep. Tune via the economy harness.
FACILITY_UPGRADE_COST_SHARES = [0.0, 0.05, 0.10, 0.20, 0.42, 0.85]  # cost to reach level i
# Upkeep is steep at the top so the soft cap bites: an average-income team
# (≈1 share of income) sustains only a partial/specialized build; a whale
# (≈2.5×) can just hold a full max (engage-or-decay). Tuned via the harness.
FACILITY_UPKEEP_SHARES       = [0.0, 0.005, 0.015, 0.045, 0.115, 0.400]  # upkeep to hold level i
# A facility that ends the season with upkeep unmet slips this many levels.
FACILITY_DECAY_LEVELS = 1
# ⚠️ FLOOR UNDER THE SHARE UNIT. A share is a team's cut of LAST season's Floobit
# faucet, so a league with no last season priced everything at zero: season 1 showed
# 0F upkeep and 0F to build anything, and every facility could be maxed for nothing.
# The old code called that "inert", which it is not — free is not the same as disabled.
#
# 300 is chosen against real numbers rather than invented: production's season 1 was
# already yielding ~359 per share PART-WAY through, so this sits just under a genuine
# season and reads as a modest one rather than a fake one. It gives a level-1 upgrade
# 15F, a max-level build 255F, and a max-level hold 120F a season — small enough that a
# new league can get moving, big enough that building means spending.
FACILITY_SHARE_UNIT_FLOOR = 300.0

# ⚠️ CLIP EACH USER'S CONTRIBUTION BEFORE AVERAGING THE FAUCET. A share unit is a mean,
# and a mean is exactly what one outlier breaks. Measured on the season-1 production
# database: one user earned 79,237F of a 212,614F faucet (37% of the league's season),
# 89% of it from a SINGLE week -- 1,453,601 FP in week 27, a Criticality week where Pyre's
# Equation and Amplify stacked. That one week raised every facility price for all 32 teams
# by 50% (a full L5 build 7,195F -> 10,764F) while giving the other 31 teams nothing to
# spend. Capping at the 95th percentile takes one user's influence on the unit from
# +59.4% to +10.2% and still SUMS everyone's real contribution, so the unit keeps tracking
# genuine league-wide growth -- unlike a median, which throws away the whole upper half.
FACILITY_SHARE_CAP_PERCENTILE = 95.0
# Below this many earning users a percentile is computed from too few points to mean
# anything, and clipping would just lower the unit rather than de-skew it.
FACILITY_SHARE_CAP_MIN_USERS = 8

# ── Gate revenue and the league donation match (docs/TREASURY_PAYROLL_PLAN.md §4) ──────
# The league pays each team's Treasury every regular-season week for its ACTIVE fans
# (the Supporter rule: logged in within SUPPORTER_ACTIVITY_WINDOW_DAYS). No user Floobits
# are spent. Gate revenue is meant to be a team's MAIN income and donations the top-up,
# so a few active fans who never play fantasy can fund a competitive team (G3).
#   gate = GATE_SHARES_PER_WEEK x shareUnit x (sum of fan weights) ** GATE_FAN_EXPONENT
#          x GATE_STADIUM_MULT[stadium level]
# ⚠️ PROVISIONAL SIZES (2026-10-22): the harness sets the base, the exponent and the
# Stadium curve against G2/G3. At a 5,453F share unit, 0.02 is ~109F a week, ~3,050F a
# season, for one fan at weight 1.0 and a level-0 Stadium.
GATE_REVENUE_ENABLED = True
# Halved from 0.02 (owner, 2026-11-01): at 0.02 the best-fanned teams out-earned everything money
# could buy and the most-fanned quarter won ~8.5 more games a season than the least; at 0.01 the top
# team's gate is ~13,000F a season and the gap ~6 wins, the owner's target for now.
GATE_SHARES_PER_WEEK = float(_os.environ.get('FLOOS_GATE_SHARES', '0.01'))
# 0.85 (owner, 2026-10-23): a second fan adds ~80% of the first. At 0.6 it added only 51%,
# so one fantasy donor out-funded a second fan joining, against G3. Still concave, so the
# first fan is worth the most and 17 fans do not earn 17x one.
GATE_FAN_EXPONENT = 0.85
# A fan's weight: 1.0 for being active, plus a boost for taking part in the site's games
# that week, indexed by how many of the activities they did (owner, 2026-10-22): manual
# pick-em picks (auto-picks don't count), a fielded fantasy lineup, cards in the Showcase,
# watching games (a completed cheer-bar segment that week; owner, 2026-10-23).
# Tops out at two, so no single game is required and nobody has to do everything.
GATE_PARTICIPATION_BOOST = [0.0, 0.35, 0.5]
GATE_STADIUM_MULT = [1.0, 1.08, 1.16, 1.26, 1.38, 1.5]   # by Stadium level 0-5
# The league matches each fan's donations to their team (direct facility contributions
# and the season-end deposit) at DONATION_MATCH_RATE, on the first
# DONATION_MATCH_CAP_SHARES of a share unit each season (owner, 2026-10-22). Small donors
# get the biggest boost; nobody's money is turned away. Proposal 2:1 on ~1,000F.
DONATION_MATCH_ENABLED = True
DONATION_MATCH_RATE = 2.0
DONATION_MATCH_CAP_SHARES = 0.18
# ── Payroll (docs/TREASURY_PAYROLL_PLAN.md §5) ──────────────────────────────────────────
# A contract carries a salary, locked at signing and paid from the Treasury at every
# offseason payment run (before facility upkeep). Share-denominated at signing:
#   salary = shareUnit x (SALARY_MIN_SHARES
#                         + SALARY_TOP_SHARES x POSITION_VALUE[pos] x x ** SALARY_EXPONENT)
#   x = (rating - SALARY_FLOOR_RATING) / (100 - SALARY_FLOOR_RATING), clamped to 0..1
# SIZED TO WHAT TEAMS HAVE (owner, 2026-11-01: "we really need to fix the problem of high skill
# players not getting signed"): top 0.6 / exponent 3.5. The steeper 2.26 / 4.0 (and even the
# original 0.95 / 2.75) priced a star at 3-4x a typical team's whole salary budget (the
# 0.25-share baseline less facility upkeep, ~1,000-1,500F a season at a 5,850F share unit), so
# only the few fan-rich teams could sign one and 15-16 players rated 84+ went unsigned. Now a
# QB asks ~120F at 78, ~370F at 84, ~1,000F at 90, ~1,340F at 92 and ~2,000F at 95: an average
# team can carry one star and a solid cast (a 92 WR + five 80s ~1,670F), six 92s still cost
# ~5,700F. Convex: a 92 costs ~11x a 78. A WR or RB about three quarters of the QB price, a
# kicker about a third. The asking price is then scaled by comparable contracts (`marketRate`).
# The minimum, ~55F, is what every roster spot costs at least.
SALARY_ENABLED = True
# Whether contracts ever CHARGE salaries (owner, 2026-11-02: the treasury, facilities and
# prospects ship now; salaries and the free agency market are not ready). Off, salaries never
# start: `payroll.salariesActive()` is False, nothing is stamped toward a start, and the market
# stays dormant, while SALARY_ENABLED keeps the share-denominated league baseline the facilities
# are priced against. Turned on later, the next season to start is the first funded one and
# salaries charge from its end, so teams get a full season's warning.
SALARIES_CHARGE_ENABLED = False
SALARY_MIN_SHARES = 0.01
SALARY_FLOOR_RATING = 68
SALARY_TOP_SHARES = float(_os.environ.get('FLOOS_SALARY_TOP', '0.6'))
SALARY_EXPONENT = float(_os.environ.get('FLOOS_SALARY_EXP', '3.5'))
# A prospect promoted onto the roster signs for this share of his asking salary (never
# under the minimum), so the draft stays the poor team's route to talent.
SALARY_PROSPECT_FRACTION = 0.25
# A team budgets future seasons on this share of what it brought in last season (league
# baseline, gate revenue, the donation match and fan donations), so a signing is made
# against income it can count on rather than its best season.
PAYROLL_INCOME_CAUTION = 0.75
# Value per Floobit in the FA draft: a free agent's board value is cut by this share of
# the fraction of the team's room his salary takes, so a tight budget prefers a cheap 84
# to an expensive 88 and a rich team simply takes the best. Provisional.
FO_SALARY_PRICE_WEIGHT = 0.5

# ---- Free agency market (docs/FREE_AGENCY_MARKET_PLAN.md) ----
# A signing period where players choose replaces the FA draft once salaries charge
# (`faMarket.marketActive`: this switch AND `payroll.salariesActive()`). Teams offer
# contracts, each player holds his best offer (salary + his motive's pull), an outbid team
# can match or beat, and nothing is final until no team has a move left. Leftover players
# lower their asking salary and the market reopens; holes still open after that are filled
# by the FA draft's machinery with upgrades off. PROVISIONAL SIZES: the synthetic-fan
# harness sets them.
FA_MARKET_ENABLED = True
FA_MARKET_ROUNDS = 4            # market passes; each later one only for leftovers
FA_ASK_DECAY = 0.15             # an unsigned player's asking salary falls this share a pass
FA_MIN_RAISE = 0.05             # a raise beats the leading offer by this share of his ask
FA_MAX_BID_EDGE = 0.5           # walk-away price = ask x (1 + this x edge over the next option)
# ...never above this multiple of the ask (owner, 2026-11-01: "ideally prices in bidding wars
# dont go to 2x"; at an edge weight of 1.0 and no cap, top salaries ran to ~2x the ask).
FA_MAX_BID_CAP = 1.4
FA_LIST_LENGTH = 8              # free agents a team will try for one slot
FA_PLAN_TOP = 5                 # candidates per slot the roster plan weighs (owner, 2026-11-01)
# Motives: the pull, as a share of the player's asking salary, toward the teams he likes.
FA_HOMETOWN_DISCOUNT = 0.20     # for his home team (the team that drafted him)
FA_WINNER_PULL = 0.20           # x the team's recent success, 0-1 relative to the league
FA_COMFORT_PULL = 0.20          # x the team's Appeal, 0-1 relative to the league
FA_OPPORTUNITY_ASK = 0.85       # an 'opportunity' player signs the first offer at this share
FA_HISTORY_SEASONS = 5          # seasons of titles and playoff runs a 'winner' looks at
# Comparable contracts (owner, 2026-11-01: "contracts are based on what a comparable player
# recently received ... an incentive to not overspend"). A player's asking salary is the curve
# price times a market rate: 1 plus the premium recent market contracts at his position and a
# similar rating paid over the ask they were offered against, shrunk toward 1.0 and capped. An
# overpay raises comparable players' prices (in later market passes, next offseason's re-sign
# offers and asks); prices return to the curve as those contracts age out.
FA_COMP_SEASONS = 2             # offseasons of contracts that count
FA_COMP_RECENCY = 0.5           # weight of last offseason's contracts against this one's
FA_COMP_RATING_WINDOW = 5       # a contract counts fully at the same rating, not at all 5 away
FA_COMP_PRIOR = 3.0             # as if this many contracts at exactly the curve price
FA_COMP_MIN = 0.6
FA_COMP_MAX = 1.6
# The last call (owner, 2026-11-01): after the market's passes, every unsigned player rated
# FA_LAST_CALL_MIN_RATING or more gets one-season offers from each team with a hole at his
# position or that he would upgrade, at what its budget can spend, down to FA_LAST_CALL_FLOOR of
# his curve price; he takes the best. A good player never sits out a season.
FA_LAST_CALL_ENABLED = True
FA_LAST_CALL_MIN_RATING = 76
FA_LAST_CALL_FLOOR = 0.4
# The re-sign head start (owner, 2026-11-01): a team offers its walk-year players first, at
# their asking salary less their pull toward it. A player accepts if offer + pull reaches
# what he thinks he is worth this offseason, a share of his ask drawn in this range (seeded
# per player and season); otherwise he tests free agency, where his old team can still bid.
# Retention (owner, 2026-11-01: players jumping teams makes it hard to have favorite players;
# target ~60% of walk-year players staying). Three levers:
#   - LOYALTY: every player is pulled toward the team he has played for, FA_LOYALTY_PER_SEASON
#     of his ask per consecutive season there, up to FA_LOYALTY_MAX, on top of his motive (in the
#     re-sign offer and in the market);
#   - a team re-signing a player it wants offers enough to cover FA_RESIGN_OFFER_REACH of the
#     way up his range of self-worth, never past FA_MAX_BID_CAP times his ask, rather than the
#     bare minimum he might accept;
#   - a re-sign must fit the budget over its first FA_RESIGN_BUDGET_SEASONS seasons, not its
#     whole term (later seasons are the season-end payroll check's to catch).
FA_LOYALTY_PER_SEASON = 0.05
FA_LOYALTY_MAX = 0.20
FA_RESIGN_OFFER_REACH = 0.5
FA_RESIGN_BUDGET_SEASONS = 2
FA_RESIGN_RESERVATION = {
    'hometown': (0.85, 1.00),
    'opportunity': (0.85, 0.85),
    'winner': (0.95, 1.15),
    'comfort': (0.95, 1.15),
}
# Every motive starts at weight 1; a personality adds to the motives it leans toward.
FA_MOTIVE_PERSONALITY = {
    'hometown':    {'wholesome': 3, 'knight': 3, 'stoic': 2, 'melancholy': 2, 'poetic': 1},
    'winner':      {'fiery': 3, 'perfectionist': 3, 'trash_talker': 3, 'dramatic': 2, 'lively': 1},
    'comfort':     {'vain': 3, 'cool': 3, 'prankster': 2, 'fossil': 2, 'android': 1},
    'opportunity': {'chill': 3, 'goofy': 3, 'oblivious': 3, 'cursed': 2, 'unhinged': 1},
}

# Rookie draft vote — reuses existing GM_VOTE_COST/GM_VOTES_PER_SEASON infra
GM_ROOKIE_DRAFT_MAX_RANKINGS = 12  # Fans may rank up to this many rookies

# ---- Player career length (longevity = the retirement clock) ----
# Longevity is a quality-weighted base: a random floor..ceiling plus a bonus that
# scales with the player's talent, so better players (the ones who keep a roster
# spot) last longer. Set in playerManager.createPlayer from the talent seed; the
# flat randint in PlayerAttributes.__init__ is just a fallback. Career length is
# roughly longevity + 1 (see the retirement bands below).
LONGEVITY_BASE_MIN = 6              # floor of the random base (was a flat 4-10)
LONGEVITY_BASE_MAX = 12             # ceiling of the random base
LONGEVITY_QUALITY_PIVOT = 82       # talent (seed/rating) above which the bonus starts
LONGEVITY_QUALITY_DIVISOR = 4      # +1 longevity per this many points above the pivot
LONGEVITY_QUALITY_MAX_BONUS = 4    # cap on the quality bonus
LONGEVITY_CEILING = 16             # hard cap on total longevity

# ---- Retirement (keyed to yearsPast = seasonsPlayed - longevity) ----
# `longevity` (quality-weighted, see above) is the intended retirement clock, so we
# band on how many seasons a player is PAST it — not absolute seasonsPlayed,
# which can't grow past league age (a young league would otherwise never retire
# its vets). These bands are the SINGLE SOURCE OF TRUTH for both the actual roll
# (seasonManager._evaluateRetirementCandidates) and the displayed risk tier
# (playerManager.computeRetirementRisk / computeRetirementOdds), so the label a
# user sees always matches the real odds.
# Tiers: 'safe' | 'possible' | 'likely' | 'very_likely' | 'retiring' (locked)
RETIREMENT_YEARS_PAST_HIGH  = 3     # 3+ seasons past longevity → very_likely
RETIREMENT_YEARS_PAST_MID   = 1     # 1-2 past → likely
RETIREMENT_YEARS_PAST_EARLY = 0     # just reached longevity → possible
RETIREMENT_CHANCE_HIGH  = 90        # % chance once eligible (yearsPast >= HIGH)
RETIREMENT_CHANCE_MID   = 65        # % chance (yearsPast >= MID)
RETIREMENT_CHANCE_EARLY = 25        # % chance (yearsPast >= EARLY)
# Phased contract gate: a player only newly enters retirement territory on their
# walk season (termRemaining == 1). But once they're this many seasons past
# longevity and still playing, they retire even mid-contract.
RETIREMENT_MIDCONTRACT_YEARS_PAST = 3

# ---- Name reuse ----
# When a player retires their name is recycled to its next generational variant
# (Base -> Jr. -> III -> IV ...). Instead of returning to the usable pool right
# away, the variant is held for this many seasons before it can be assigned to a
# new player, so a familiar name doesn't reappear the very next season.
NAME_REUSE_DELAY_SEASONS = 5

# ---- Locker-room attitude drift (the toxic <-> leader axis) ----
# Attitude drifts with team record (seasonManager._driftAttitudes): winning trends
# a roster toward Leader, losing toward Toxic. To stop the league from polarizing
# to the poles over many seasons (which empties the middle and turns the FA pool
# into a toxicity sink), a weak MEAN-REVERSION pulls every player back toward
# neutral each week, proportional to their distance from it. The reversion is
# weaker than the active win/loss push, so a genuinely losing team still sours --
# just slower -- while a soured player on a mid-tier team or in the FA pool recovers
# (~+0.4/week at attitude 40 -> Sour in a season, Steady in two).
ATTITUDE_NEUTRAL = 80              # global fallback anchor (used only if a player has no baseline)
# Reversion now pulls toward each player's attitude_baseline (their DISPOSITION), not a
# global neutral — so attitude is a stable trait, and a bad season is a recoverable dip
# rather than a slide into permanent toxicity. Rate raised 0.01 -> 0.05 so reversion
# actually dominates the drift (the old 0.01 was glacial — veterans soured monotonically
# with tenure because the drift accumulated faster than reversion could recover).
ATTITUDE_REVERT_RATE = 0.05       # weekly reversion = this fraction of distance-to-BASELINE
ATTITUDE_DRIFT_MAGNITUDE = 1.5    # win/loss drift multiplier on |winPct-0.5| (dampened 3 -> 1.5)

# ---- Roster Supply Floor ----
# After retirements are known, guarantee the league has enough living players at
# EACH position to fill every roster slot (numTeams × {QB1,RB1,WR2,TE1,K1}; 32 clubs today),
# else a position run (many retirements at one spot + a thin rookie class) could
# leave slots permanently empty. The supply check (playerManager.ensurePositionSupply)
# tops up only the per-position deficit into the FA pool — a no-op in the normal
# case where the pool is already deep. This buffer is the small cushion kept
# ABOVE exact slot demand so the FA draft has some choice and late FA retirements
# don't re-open a gap. Only matters when a position is genuinely short.
ROSTER_SUPPLY_BUFFER_PER_POSITION = 3

# ---- League realignment: REMOVED (owner, 2026-08-23) ----
# `realignByRecentPerformance` serpentine-split the two leagues by recent win% so
# neither stayed perpetually stronger. It predates divisions, and once league AND
# division membership are curated in config.json it works against them: it moves
# clubs between leagues, which invalidates `divisionDistribution` and forces
# `_assignDivisions` to fall back. Measured on a fresh league it moved 16 teams at
# season 2 and re-formed every division. Function, caller and window constant are
# gone. ⚠️ `_applyPersistedAlignment` and the `league_alignment` app_setting STAY —
# a database where the realignment already ran keeps the leagues it has, because
# reverting them would move half the league. `league_realigned` is now vestigial.

# ---- Retention limits (parity — docs/PARITY_PROSPECT_PLAN.md Phase 5) ----
# Force stacked teams to break up by limiting RETENTION, not salary. Two levers,
# each independently switchable, applied in the offseason re-sign pass:
#  - Re-sign-once: a team may re-sign a given player only RESIGN_ONCE_LIMIT times;
#    after that the player is FORCED to walk to FA (a homegrown core can't be kept
#    forever — guaranteed circulation). Tracked per player via team_resign_count,
#    which increments on each re-sign and resets to 0 when the player walks.
#  - Re-sign count limit: a team may re-sign at most RESIGN_LIMIT_PER_OFFSEASON
#    players in a single offseason; the rest of its expiring players walk. Forces
#    an annual "who do we protect?" decision.
# Env overrides so the retention levers can be A/B'd without editing this file.
# FLOOS_RETENTION=off disables both. Default (unset) = the shipped behavior.
_RETENTION_OFF = _os.environ.get('FLOOS_RETENTION') == 'off'
# ⚠️ RE-SIGN-ONCE IS OFF (owner, 2026-08-13). At limit 1 a player was forced to
# walk after a single re-sign, capping any career at roughly two contracts with
# one club — so a career-long one-club player was IMPOSSIBLE, which cuts against
# "players are characters" (design pillar 2). It was built as a dynasty-breaker,
# but the parity package's other levers (star scarcity, the per-offseason re-sign
# cap, compression) already do that work.
# The machinery is intact — `playerManager.hasReachedResignLimit` still reads
# both of these and `players.team_resign_count` is still tracked and persisted —
# so re-enabling is flipping this one flag, not a rebuild.
# ⚠️ RE-ENABLED AT A LIMIT OF 2 (owner, 2026-08-31). The objection that switched it
# off was the LIMIT, not the rule: at 1 a player was forced out after a single
# re-sign, capping a club career at roughly two contracts. Measured on the season-4
# league, a limit of 1 would force 99 of 192 rostered players to walk in one
# offseason; a limit of 2 forces 14. Contract terms run 1-3 seasons (mean ~2.3), so
# three contracts is a ~7-season club career and a career-long one-club player is
# possible again.
# ⚠️ THIS IS A CIRCULATION LEVER, NOT A PARITY ONE, and it is worth being clear about
# because it looks like a dynasty-breaker. Measured: the 14 players it forces out sit
# on 14 DIFFERENT teams, one each, and include the two worst clubs in the league. A 76
# is a starter for a weak team and bench quality for a strong one, so the rule costs
# the bottom at least as much as the top. What it buys is ~14 known-quality players
# (avg rating 78) entering free agency each year against the 8.6 the generator makes.
# ⚠️ TRIED AT 2 AND REVERTED ON MEASUREMENT (2026-08-31). The sizing fix was right —
# at a limit of 1 it would have forced 99 of 192 rostered players to walk in one
# offseason against 14 at a limit of 2, and `team_resign_count` confirmed the cap
# binding in the sim (treatment topped out at 2, control ran to 5). But over three
# 5-season arms it made the BOTTOM of the league worse, not the top: worst record fell
# 6.3 -> 3.7 with non-overlapping run ranges ([7,6,6] against [2,4,5]) and the win
# spread widened 4.2 -> 4.7.
# That matches what the pre-build measurement said and I under-weighted: the 14 players
# it forces out sit on 14 DIFFERENT teams, one each, including the two worst clubs. A 76
# is a starter for a weak team and bench depth for a strong one, so a rule that circulates
# players uniformly costs the bottom more than the top. It is not a parity lever.
# The circulation it was meant to provide now comes from the free-agent injection below,
# which adds players instead of moving them.
RESIGN_ONCE_ENABLED = False
RESIGN_ONCE_LIMIT = 2             # re-signs allowed with the SAME team before a forced walk
                                  # (only consulted while RESIGN_ONCE_ENABLED)
# ⚠️ OFF WHILE PAYROLL IS ON (owner, 2026-10-22, docs/TREASURY_PAYROLL_PLAN.md §5): the
# treasury limits retention instead, so a rich team keeps its stars and pays for them and a
# poor team keeps who it can afford. Removed in the same release as salaries, not before.
# ⚠️ The trade market's `_cannotKeep` still reads RESIGN_LIMIT_PER_OFFSEASON directly;
# trading is off, and it needs to read payroll before trading returns.
# Whether the re-sign limit exists at all; once salaries start charging
# (`payroll.salariesActive`) the Treasury limits retention instead and it is lifted
# (`SeasonManager._resignLimitOn`).
RESIGN_LIMIT_ENABLED = not _RETENTION_OFF
RESIGN_LIMIT_PER_OFFSEASON = 2    # max players a team may re-sign per offseason

# ---- Fan sentiment (AFO plan Part D) ----
# Fans rate players 1-5. This is the quiet, PERSISTENT signal the GM brain
# reads — the valence axis, distinct from anomaly attention (magnitude).
# Free to cast, net one per fan per player.
SENTIMENT_ENABLED = True
SENTIMENT_RATING_MIN = 1
SENTIMENT_RATING_MAX = 5
SENTIMENT_NEUTRAL = 3.0           # midpoint; maps to 0.0 sentiment

# How many distinct raters a subject needs before their sentiment counts at all.
# Below it the subject reads neutral and the average is withheld, so one voice
# can't move a roster decision or manufacture a public number.
#
# ⚠️ SCALES WITH THAT CLUB'S OWN FANBASE, not with the league (owner,
# 2026-08-13). Only a club's own fans may rate its players (`_requireOwnClub`),
# so a league-wide bar is a bar some clubs CANNOT CLEAR: measured on production,
# 163 favoriters spread over 32 clubs left 5 teams with no fans at all and
# several with one or two, against a flat floor of 3 — those rosters could never
# register sentiment no matter how their fans felt.
#     required = max(SENTIMENT_MIN_RATERS, ceil(teamFans x FAN_FRACTION))
# Because the fraction is below 1, the bar is ALWAYS reachable by a club's own
# fanbase, which is the property the old formula lacked. A one-fan club needs
# that one fan; a 14-fan club needs 5, so a single voice never speaks for a
# crowd. At 0.34: 1 -> 1, 3 -> 2, 6 -> 2, 9 -> 4, 14 -> 5.
#
# ⚠️ Keyed on FAVORITERS, not "active" ones. `_countActiveUsers` reads
# `users.last_login_at`, which NOTHING IN THE APP EVER WRITES (only tests), so
# it returns 0 in production and every quorum scaling off it silently pins to
# its floor. Tighten this to active fans only once that column is populated.
SENTIMENT_MIN_RATERS = 1
SENTIMENT_QUORUM_FAN_FRACTION = 0.34
# Retained for the awards quorum, which IS a single league-wide vote and so is
# correctly scaled against the league rather than one club.
SENTIMENT_QUORUM_ACTIVE_FRACTION = 0.05

# How far sentiment can move a valuation, in perceivedValue points, at FULL
# fan trust and maximum love/hate. Deliberately small: the plan says sentiment
# TIPS CLOSE CALLS and must never force a clearly-bad move. A 5-star darling on
# a maximally populist GM is worth this much extra; a hated player this much less.
SENTIMENT_MAX_VALUE_SWING = 5.0

# Boards: how many to surface per leaderboard.
SENTIMENT_BOARD_SIZE = 10

# ---- Social feed: fan posts (AFO plan Part D, signal 2) ----
# The team page becomes a feed of PRE-MADE reactions. Pre-made is the whole
# point: no free text means no moderation problem, and it keeps the register
# consistent. Posts are the EMOTIONAL PULSE — fast, decaying, spammy-fun —
# as opposed to the 1-5 ratings, which are the slow standing stance.
FEED_ENABLED = True

# Rate limit: posts should feel cheap and loud, but bounded.
#
# ⚠️ Two limiters, and the COOLDOWN is the one that normally bites (owner, 2026-08-09).
# A flat 10-an-hour cap was the wrong shape for a live game: a fan watching a whole
# match is exactly the fan who wants to shout at it, and they ran out partway through
# and then sat silent through the finish. What the cap was really protecting against is
# a burst — twenty posts in ten seconds — which a few seconds between posts stops just
# as well while leaving someone who reacts to every drive completely unblocked.
#
# The hourly cap stays as a runaway backstop, raised to a level a real fan will not
# reach in one sitting. At a 10s cooldown the theoretical hour is 360 posts, so 90 is
# still a genuine ceiling without being the thing anyone runs into.
FEED_MAX_POSTS_PER_WINDOW = 90
FEED_RATE_WINDOW_HOURS = 1
FEED_POST_COOLDOWN_SECONDS = 10

# How long a post stays in the feed / counts toward the pulse. Ephemeral by
# design — the pulse is "how the fanbase feels RIGHT NOW", not a permanent record.
FEED_POST_TTL_HOURS = 72

# Pulse saturation: how many net decayed posts it takes to reach full intensity.
# Above this the pulse saturates rather than growing without bound, so a
# brigade of one target can't dominate the whole model.
FEED_PULSE_SATURATION = 12.0

# How much the (fast, noisy) post pulse can move a player's sentiment relative
# to their (slow, deliberate) star rating. Ratings lead; posts nudge.
FEED_PULSE_SENTIMENT_WEIGHT = 0.35

# Post catalog. Each entry: key -> (text, target, valence).
#   target : 'player' | 'gm' | 'team'
#   valence: +1 supportive, -1 angry, 0 neutral hype
#
# TWO kinds of entry, split by how they reach the feed:
#   - target 'team'  -> what a fan can POST manually. General support and
#     frustration only. Opinions about a specific player or the GM are not
#     posted directly; they come from rating that player / voting on that GM.
#   - target 'player' | 'gm' -> the AUTO-POST vocabulary. When you rate a player
#     or vote on the GM, one of these is generated on your behalf so your
#     opinion shows up in the feed. Never manually selectable.
#
# Naming: durable idiom, nothing that will read as dated. `{name}` is filled
# with the target's name at render time.
FEED_POST_CATALOG = {
    # -- manually postable: general support
    'our_season':    ('This is our season',           'team',    1),
    'believe':       ('Believe!',                     'team',    1),
    'all_the_way':   ('We\'re going all the way!',    'team',    1),
    'floosbowl':     ('The Floosbowl is ours',        'team',    1),
    # -- manually postable: general frustration
    'not_good':      ('Not good enough',              'team',   -1),
    'same_old':      ('Same story every season',      'team',   -1),
    'disappointing': ('Disappointing!',               'team',  -1),
    'terrible':      ('Absolutely terrible',          'team',   -1),

        # Vocabulary is limited to moves that EXIST in Floosball: cut, re-sign,
    # sign a free agent, fire the GM. Nothing may imply a trade — there are
    # none — so "Trade them" and "Untouchable" (i.e. trade-protected) are out.
    # -- AUTO from a 4-5 star rating
    'cornerstone':   ('Franchise cornerstone',        'player',  1),
    'indispensable': ('Indispensable',                'player',  1),
    'favorite':      ('Fan favorite',                 'player',  1),
    'carried_us':    ('Carried this team all season', 'player',  1),
    # -- AUTO from a 1-2 star rating
    'cut_them':      ('Cut them',                     'player', -1),
    'liability':     ('A liability out there',        'player', -1),
    'move_on':       ('Time to move on',              'player', -1),
    'get_out':       ("Get them out of here",         'player', -1),
    # -- AUTO from a GM like
    'in_trust':      ('In {name} we trust',           'gm',      1),
    'plan':          ('Trust the plan',               'gm',      1),
    'best_hire':     ('Best GM in the league',        'gm',      1),
    # -- AUTO from a GM dislike
    'fire_the_gm':   ('Fire the GM',                  'gm',     -1),
    'lost_the_room': ('{name} has lost the room',     'gm',     -1),
    'enough':        ('Enough excuses',               'gm',     -1),
}

# ---- The Bleachers: what a fan can shout AT A GAME ----
#
# Separate from FEED_POST_CATALOG on purpose. Those lines are about a CLUB over a
# season ("This is our season", "Same story every season") and read as nonsense
# shouted at a single snap. These are about a night: the run of play, the call
# that just happened, the scoreboard.
#
# Same contract as the club catalog — key -> (text, group, valence) — so text is
# never user-supplied and there is no moderation surface. Group is the heading
# the composer files it under.
#
# Naming follows the house rule: durable idiom, nothing that will read as dated.
# No slang, no chants that belong to a real club.
GAME_FEED_CATALOG = {
    # -- willing them on
    'thats_the_play': ("What a play!",                 'Positive',   1),
    'about_time':     ('About time!',                  'Positive',   1),
    'yes':            ('Yes!',                         'Positive',   1),
    'lets_go':        ("Let's go!",                    'Positive',   1),
    'believe':        ("Believe!",                    'Positive',   1),
    # -- displeasure
    'wake_up':        ('Wake up',                      'Negative',   -1),
    'welp':           ('Welp',                         'Negative',   -1),
    'bums':           ('Dangit!',                      'Negative',   -1),
    'not_like_this':  ('Not like this',                'Negative',   -1),
    'so_close':       ('So close!',                    'Negative',   -1),
    'we_must_be_cursed': ('We must be cursed',         'Negative',   -1),
    # -- the defense
    'get_a_stop':     ('Make a stop',                  'Defense',     1),
    'hold_them':      ('Hold them here',               'Defense',     1),
    'defense':        ('DEFENSE',                      'Defense',     1),
    'not_another_yard': ('Not another yard',           'Defense',     1),
}

# Which star ratings generate a post, and of which flavour. A 3 says nothing —
# a shrug isn't worth a post, and the feed stays signal.
FEED_AUTOPOST_BY_RATING = {5: 1, 4: 1, 3: None, 2: -1, 1: -1}

# GMs use the same fanbase-scaled quorum as players — one rating model, one
# floor. A GM is rated by the club's fans, so the same "a small club must still
# be able to speak" argument applies verbatim; see SENTIMENT_MIN_RATERS.
# (Kept as its own name so a GM-specific floor stays possible later.)
# ⚠️ A RATING GOES STALE. A fan casts one standing opinion per subject and can change it
# whenever they like, but nothing ever expired it — a 1-star cast in season 1 counted at
# full weight in season 5, against a GM who had since won two titles. Each season of age
# shrinks a rating's pull TOWARD NEUTRAL; re-rating restores it to full.
#
# ⚠️ IT SHRINKS THE DEVIATION, NOT THE WEIGHT IN AN AVERAGE. A weighted mean over voters
# who are all equally stale is identical to the plain mean — the weights cancel and decay
# does nothing. So each vote's normalized sentiment is scaled individually and the mean is
# taken over the RATER COUNT, which is what actually pulls an aged verdict back to 0.
SENTIMENT_DECAY_PER_SEASON = 0.6
# Never all the way to nothing: a fan who felt strongly and never came back still counts
# for something, and a hard 0 would make old clubs read as unanimously indifferent.
SENTIMENT_DECAY_FLOOR = 0.15

GM_SENTIMENT_MIN_VOTERS = 1

# ---- GM turnover: fired / retire / leave (AFO plan Part C) ----
# All three exits are sim decisions, each rolling the replacement gamble. Since
# coaches are specialists, a replacement is better-or-worse PER DIMENSION, so
# turnover is a real trade rather than a reroll on a quality number.
# Target: a few GM changes league-wide per season, NOT a carousel.
GM_TURNOVER_ENABLED = True

# Fire pressure comes only from falling BELOW this win rate — at or above it a
# GM is never rolled on, so competence is genuine job security.
GM_FIRE_BASELINE_WINPCT = 0.45
GM_FIRE_SENSITIVITY = 2.60    # fire chance per point of win-rate deficit.
                              # Tuned over 2.5k simulated seasons against a
                              # realistic 24-team record spread: yields ~2.9
                              # fire+leave exits/season, landing 3-4 once
                              # retirements are added (target 3-5).
GM_FIRE_GRACE_SEASONS = 1     # a GM isn't fired on their first season's record —
                              # they inherited the roster and haven't had an
                              # offseason to shape it
GM_FIRE_GOODWILL_MAX = 0.14   # max fire-chance reduction for a beloved leader.
                              # Kept BELOW a typical fire chance on purpose: at
                              # 0.18 goodwill could zero out the roll entirely,
                              # making a well-liked GM unfireable rather than
                              # merely harder to fire.
                              # (coach `attitude` 100). This is the plan's
                              # "threshold varies by GM", sourced from a visible
                              # attribute rather than a hidden per-coach roll.
GM_FIRE_MAX_CHANCE = 0.75     # even a catastrophe isn't a certainty

# Voluntary departure — independent of record, so a hostile fanbase can drive out
# a GM who is WINNING. Sentiment weights are dormant until plan Part D.
# ⚠️ TENURE PRESSURE — one bad season is not the only way to lose a job, and until this
# existed it was the ONLY way. `fireChance`'s deficit term reads the LATEST season alone,
# so a GM parked just above the 0.45 baseline generated exactly 0.0% risk forever: a club
# going 13-15 every year had an 86% chance of keeping the same GM across five seasons, and
# a reliably-slightly-below-average GM was the most secure in the league.
#
# These accumulate over a GM's tenure AT THIS CLUB and are added to the single-season
# deficit, then the whole thing is capped by GM_FIRE_MAX_CHANCE as before.
#
# ⚠️ A PLAYOFF WIN RESETS THE STALL CLOCK, nothing else does. That is what separates the
# two failure modes the owner named: missing the postseason entirely is worse per season
# than reaching it and going out immediately, but neither counts as getting anywhere.
GM_FIRE_STALL_GRACE = 2        # seasons without a playoff win before pressure starts
GM_FIRE_DROUGHT_STEP = 0.07    # per season MISSING the playoffs, past the grace
GM_FIRE_STAGNATION_STEP = 0.04 # per season reaching them and not winning a round
# Treading water on RECORD, a separate axis from the postseason. The band is deliberately
# centred on .500 and stops below the fire baseline (0.45), so a season bad enough to
# trigger the deficit term is not also counted here.
# ⚠️ The upper bound is a WINNING season's floor, not a nice round number. At 0.575 a
# 16-12 club sat inside the band, so a GM winning playoff rounds every year still accrued
# "treading water" pressure — caught by test_gm_tenure. 0.54 is 15-13 over 28 games: the
# top of the plateau, below which nobody would call the season a success.
GM_FIRE_MEDIOCRITY_BAND = (0.45, 0.54)
GM_FIRE_MEDIOCRITY_GRACE = 3   # three .500-ish seasons is a plateau, not yet a verdict
GM_FIRE_MEDIOCRITY_STEP = 0.03
# ⚠️ Ceiling on the whole tenure contribution. Accumulated mediocrity must never rival a
# catastrophic season -- 4-24 is a firing offence on its own, and a long grey tenure is a
# reason to be at risk, not a certainty.
GM_FIRE_TENURE_MAX = 0.30

GM_LEAVE_BASE_CHANCE = 0.03
GM_LEAVE_SENTIMENT_WEIGHT = 0.35
GM_FIRE_SENTIMENT_WEIGHT = 0.25

# ---- Unrostered (free-agent) self-development ----
# Development is coach-driven: devBias = round((coachDevRating - 60) / 10).
# Free agents used to fall to a default coachDevRating of 50, i.e. devBias -1 —
# WORSE than the worst possible coach (60 -> 0), so an unsigned player actively
# DECAYED. That was a latent oddity while most players were rostered; it becomes
# a real problem under AFO Part F, where every new player enters the FA pool and
# would take the penalty until signed.
#
# Unrostered players now train off their OWN mental makeup instead — the player
# who keeps themselves sharp without a staff. Never negative: sitting in the pool is
# stagnation at worst, never punishment.
FA_SELF_DEV_ATTRS = ('discipline', 'focus', 'resilience', 'selfBelief')
FA_SELF_DEV_SCALE = 0.7       # damping vs a coached player — self-training is
                              # real but less effective than actual coaching.
                              # League mean self-drive ~74 => devBias ~+1, vs a
                              # neutral coach's +2 and the worst coach's 0.
FA_SELF_DEV_MIN = 0           # floor: unsigned never decays

# ---- Blue chip: guarantee the intake class has a top end ----
# ⚠️ THE PROBLEM IS THE TAIL, NOT THE COUNT. Rosters are fixed at 32x6, and
# `ensurePositionSupply` generates only the DEFICIT, so the size of an intake class
# is the retirement count and nothing else — measured at 8.6 players a season.
# Raising ROSTER_SUPPLY_BUFFER_PER_POSITION does not make a bigger class, it makes a
# deeper pool of players nobody signs.
#
# Measured on the generator's own seed (N(78,7) clipped to 60..100) over 2,000 draws:
# rating mean 76.0, p90 84, p99 92, with 8.6% at 85+ and 2.4% at 90+. At 8.6 players a
# season that is one 85+ every 1.4 seasons and one 90+ every FIVE. The founding class
# held 47 players at 85+; five simulated seasons later that was 22, and only 4 of the
# 42 generated replacements cleared it. To hold 47 the generator would need a 24% rate.
#
# So: guarantee the class HAS a top end rather than hoping for one. If nothing
# generated this season clears the bar, the best of them is re-rolled until it does.
# ⚠️ IT REPLACES, IT DOES NOT ADD. The class size is unchanged, which is what keeps
# the free-agent pool at its target depth — an extra body would be a player nobody
# signs, sitting in the pool until they retire.
BLUE_CHIP_ENABLED = True
BLUE_CHIP_RATING_FLOOR = 88   # what counts as a top-end arrival
BLUE_CHIP_MAX_ATTEMPTS = 40   # re-roll budget; a miss leaves the class as generated
# The seed the re-roll draws from. Deliberately high and NARROW: the point is to land
# just over the bar, not to manufacture a 99. A 92 seed lands around a 88-91 rating.
BLUE_CHIP_SEED_MEAN = 90
BLUE_CHIP_SEED_SD = 4
# ⚠️ Roll a few and keep the LOWEST that clears. Taking the first success samples the
# seed distribution truncated at the floor, which lands well above it: measured, an 88
# floor produced a 95. A guaranteed 95 every season is a different league from a
# guaranteed 88 — the point is that the class has a top end, not that a generational
# player arrives on a schedule.
BLUE_CHIP_CANDIDATE_POOL = 6

# ---- Aim the blue chip at where the bottom of the league is weakest ----
# ⚠️ THE GATE WAS NEVER THE BLOCKER — POSITION MATCH WAS. `upgradeConfidence` returns
# 1.00 for the team picking first, so the worst club is already certain nothing gets
# sniped. What stops it acting is that the guaranteed star plays whatever position the
# class's best player happened to play, and the worst club only cuts if that is a
# position where ITS incumbent is worse by the margin. With five positions and one blue
# chip a season those rarely line up, so the star goes to whichever club happens to have
# a matching hole — measured at 44%, 40% and 46% landing in the bottom half across three
# configurations, i.e. a coin flip every time.
#
# So the position is chosen rather than left to chance. Nothing else changes: the player
# is still an ordinary free agent anyone may sign, and the existing worst-first draft and
# cut-for-upgrade path do the delivering.
BLUE_CHIP_TARGET_NEED = True
BLUE_CHIP_NEED_TEAMS = 5      # how many clubs from the bottom to read need from
# ⚠️ KICKER IS EXCLUDED OUTRIGHT (owner). `POSITION_VALUE` prices K at 0.35, so a
# guaranteed 88 kicker is the least useful star the league could manufacture, and
# targeting raw need would hand one over regularly — the bottom clubs are weak at K as
# often as anywhere. TE is included but discounted for the same reason at 0.60.
BLUE_CHIP_NEED_WEIGHTS = {'QB': 1.0, 'RB': 0.9, 'WR': 0.9, 'TE': 0.5, 'K': 0.0}

# ---- New players arrive on a schedule, not only when someone retires ----
# ⚠️ INTAKE USED TO BE PURELY A REPLACEMENT VALVE, and in a young league that means no
# intake at all. `ensurePositionSupply` generates only the DEFICIT against fixed demand
# (32 x slots + buffer = 207), and prod holds exactly 207 players: 192 rostered plus the
# 15-player buffer, generated once when the floor first ran. Four seasons in, ZERO
# players have been added since and zero have retired. The valve cannot open until
# somebody ages out, which is season 6-7 at the earliest.
#
# ⚠️ THAT IS ALSO WHY THE BLUE CHIP MEASURED INERT. It fires when a class is generated,
# and no deficit means no class, so the guarantee never ran in the seasons that mattered.
# A scheduled injection is what makes "every draft has someone worth taking" true.
#
# Sized against the drain rather than guessed. `_processFreeAgentRetirements` is
# tier-graded (D 65% / C 40% / B 25% / A 15% / S 5% at three unsigned years, +15% a year
# after), so the pool self-cleans from the bottom and an injection cannot run away.
# Modelled at 8 a season: pool settles ~31 in a league with no retirements yet, ~18
# through the ramp, and is fully absorbed once retirements reach ~8.6 a season. Above
# ~20 it bloats into the holding pen this is meant to avoid.
# ⚠️ OFF SINCE THE ROOKIE DRAFT CAME BACK (owner, 2026-10-02: new free agents "should only
# be generated if there is still a lack of supply at a position after the rookie draft").
# The scheduled class was built on 2026-08-31 as the ONLY way new players could enter,
# while the draft was excised; the draft returned on 2026-09-15 and this kept running
# beside it, adding 8 players a season (7-8 of each batch ending up rostered) on top of a
# 32-player draft class. The blue-chip guarantee rides on this class and is dormant with
# it. New players now come from the draft, and the supply floor runs once, AFTER the
# draft, counting the drafted class (`ensurePositionSupply(countProspects=True)`).
FA_INJECTION_ENABLED = False
# ⚠️ 12 WAS TRIED AND IS WORSE. The theory was that a deeper pool would put a SECOND
# qualifying free agent at a position, which is what `upgradeConfidence` needs before
# anyone past pick 2 can act. It did raise cutting (5.2 -> 7.8 a season) but bought
# nothing that mattered: delivery stayed uniform (median club rank 13 -> 16 of 32,
# against 16 for a coin flip), the 85+ population did not improve (28.0 -> 27.3), the
# worst record fell back 5.7 -> 4.3, and the FREE-AGENT POOL BLOATED TO 37.7 against a
# target of 15 — the holding pen this whole design is meant to avoid. My own model had
# predicted ~23 and was wrong, because signings absorb less than it assumed and the
# tier-graded drain does not start until three unsigned seasons.
# ⚠️ AND THE REAL LESSON IS THAT DELIVERY IS NOT A SUPPLY PROBLEM. Across three
# configurations the share of new stars landing in the bottom half of the table ran
# 44%, 40%, 46% — a coin flip every time. Roster holes come overwhelmingly from
# RETIREMENT, which is blind to the standings, and no pool depth makes it otherwise.
# Getting a star to the worst team specifically needs a reservation rule, not a constant.
FA_INJECTION_PER_SEASON = 8

# ---- Free agency is not purgatory ----
# ⚠️ A player who goes unsigned must have a road back, or the pool becomes a holding
# pen that only empties through retirement. `selfDevelopmentBias` already floors an
# unrostered player at stagnation rather than decay, but stagnation alone never
# clears the bar a GM is comparing them against, so a player who misses once tends to
# miss forever.
# Each season unsigned adds to their own development bias, capped, on the reading that
# a player with nothing else to do works at it. Self-limiting by construction: it only
# accrues while unsigned, and signing resets `freeAgentYears` to 0.
FA_SELF_DEV_YEARS_BONUS = 1   # extra devBias per season spent unsigned
FA_SELF_DEV_YEARS_CAP = 2     # ... up to this much, so nobody trains into a superstar
# ⚠️ AND A CAP ON THE TOTAL, not just on the years term. Caught by the regression: the
# years bonus is added on top of the self-drive term, so a maximally self-driven player
# left unsigned reached devBias 6 against an elite coach's 4 — going unsigned became the
# better career move, which inverts the whole point of a development staff. This is the
# coached formula's own ceiling, (100 - 60) / 10, so the two cannot drift apart: an
# unsigned player can at best match the best coach in the league and never beat one who
# also has a funded training facility.
FA_SELF_DEV_TOTAL_CAP = 2   # the coach's share alone tops out at DEV_BIAS_COACH_MAX (2.4); see below

# ---- Coach generation: specialists, not uniformly good/bad (AFO plan Part B) ----
# Coaches used to draw every attribute from normal(center, 10) around ONE
# per-coach center, so a coach was uniformly strong or weak and the aggregate
# actually meant something. GMs should instead be SPECIALISTS — great offensive
# mind / weak defense / sharp scout / poor developer — so each attribute is drawn
# largely independently, with only a SMALL shared component so a rare all-around
# elite or bust still exists.
#   attr = clip(center + shared + N(0, INDEP_SIGMA), 60, 100),  shared ~ N(0, SHARED_SIGMA)
# SHARED_SIGMA << INDEP_SIGMA is the whole point: most coaches land near-average
# overall while differing sharply attribute to attribute.
COACH_ATTR_CENTER = 80
COACH_ATTR_SHARED_SIGMA = 4.5     # all-around quality component (rare tails).
                                  # Tuned over 4k draws: gives ~3.7% all-around
                                  # elites / ~4.8% busts (target 3-5% each) while
                                  # leaving the within-coach attribute spread at
                                  # ~24 pts. Raising it past ~5.5 starts making
                                  # coaches uniformly good/bad again.
COACH_ATTR_INDEP_SIGMA = 9.0      # per-attribute spread (the specialist signal)

# Scouting-report profile thresholds. A coach only earns a specialty/flaw tag
# when the attribute is genuinely notable — otherwise they read as a generalist,
# which is honest rather than forcing a label onto a flat spread.
COACH_PROFILE_SPECIALTY_MIN = 88  # top attribute must clear this to be a specialty
COACH_PROFILE_FLAW_MAX = 70       # bottom attribute must fall below this to be a flaw
COACH_FANTRUST_POPULIST_MIN = 90  # listens to the fans to a fault
COACH_FANTRUST_INDEPENDENT_MAX = 70   # ignores them entirely

# ---- Player intake: rookie draft vs FA trickle (AFO plan Part F) ----
# When False, no rookie class is generated and the rookie draft has nothing to
# draft: new players enter ONLY via playerManager.ensurePositionSupply, which
# generates the per-position DEFICIT into the free-agent pool. That deficit fill
# is the whole intake model — it produces nothing while the pool is above target
# (so an inflated pool drains), then replaces retirees one-for-one once at
# target. ROSTER_SUPPLY_BUFFER_PER_POSITION sets the steady-state pool depth.
# ⚠️ THIS FLAG HAD ZERO READERS FOR SIX WEEKS. `68e5608` excised the draft itself
# and left the switch behind describing it in the present tense, so flipping it did
# nothing at all — the same trap class as AUTONOMOUS_FO_ENABLED documented directly
# beneath, polarity reversed. It is WIRED again as of the prospect-draft restoration
# and is the real switch: `playerManager.assignPlayersToTeams` (whether a class is
# held out of the FA pool or released into it), `seasonManager.startNewSeason`
# (whether a class is generated) and the offseason draft phase all read it through
# `rookieDraftEnabled()` below.
#
# ON: a class of one prospect per club is generated at SEASON START, visible and
# scoutable all season, and drafted worst-first in the offseason. New players still
# also arrive through `ensurePositionSupply`, which stays the per-position EMERGENCY
# it already is (it generates only a deficit, so it produces nothing while a position
# is above target and cannot double the faucet).
#
# OFF: no class is generated and the draft has nothing to draft. New players enter
# ONLY as the position-supply deficit fill, and any class left in the database is
# released into free agency on load rather than being stranded there forever.
ROOKIE_DRAFT_ENABLED = True
# EVERY PICK IS MADE BY NEED (owner, 2026-11-06: "teams just need to be picking by need
# at all picks"; `playerManager.chooseRookiePick`). The top slots used to take the best
# prospect available whatever the need (5 slots from 2026-10-01, 2 from 2026-10-17, then
# a ramp to pure need at pick 8). The top N slots keep two jobs: they never take a
# kicker unless a kicker is all that is left (owner, 2026-10-01), and they are the picks
# the re-sign check predicts a team will make (`playerManager.expectedDraftees`; owner,
# 2026-10-02: a team with a top pick "should have a good idea of which players will be
# available").
ROOKIE_DRAFT_TOP_SLOTS = 2
# ⚠️ NO PICK GOES TO A POSITION A SUPERSTAR HOLDS, NOT EVEN A TOP PICK (owner,
# 2026-11-04: a top-3 team with a 5-star starter in his prime "and no plans to replace
# them" should not draft there). A rookie behind him washes out unless he is traded, and
# a trade may never come. A position is locked when every starting slot there holds a
# player rated at least this (the 5-star line) who is not past his longevity, not
# retiring and has more than one season left (`playerManager.superstarLockedPositions`).
ROOKIE_DRAFT_SUPERSTAR_RATING = 92
# ⚠️ A CLEAR NEED BEATS THE BEST PLAYER AVAILABLE WHEN THE UPSIDE IS COMPARABLE (owner,
# 2026-11-04). When the pick a team would make plays behind a STAR it is keeping (rated
# at least the first line, the 4-star line, same rules as the superstar lock) and a
# rookie within `ROOKIE_DRAFT_NEED_CEILING_GAP` ceiling points of him plays a position of
# CLEAR NEED (what he must beat there, `_rookieNeedBar`, is under the second line, the
# 3-star line, i.e. a starter of 2 stars or below, an open or departing slot, and no
# better prospect in the pipeline), the team takes the best of those instead. The gap
# is half a star tier, the "roughly matches" gap the promotion rules use
# (`FO_PROSPECT_LAST_WINDOW_TODAY_GAP`). Kickers never take a pick this way.
ROOKIE_DRAFT_STAR_RATING = 84
ROOKIE_DRAFT_CLEAR_NEED_RATING = 76
ROOKIE_DRAFT_NEED_CEILING_GAP = 4.0


def rookieDraftEnabled() -> bool:
    """THE single reading of whether the draft runs. Two call sites computed this
    expression independently before, which is how a flag and an env override drift
    apart. `NO_ROOKIE_DRAFT` is the sim/harness escape hatch."""
    return bool(ROOKIE_DRAFT_ENABLED) and not _os.environ.get('NO_ROOKIE_DRAFT')

# ---- Autonomous Front Office (docs/AUTONOMOUS_FRONT_OFFICE_PLAN.md) ----
# The sim's GM brain makes roster decisions; fans express sentiment that tips
# close calls.
# ⚠️ REMOVED 2026-08-13 — this was `AUTONOMOUS_FO_ENABLED`, and its comment said
# it was "kept as a flag so a bad offseason can be rolled back to fan votes".
# THAT ROLLBACK DID NOT EXIST. The binding-vote system was deleted and nothing
# has set `_gmResigned` since, so the fallback path kept nobody: measured on a
# played season, 22 expiring players and 0 re-signed — flipping the flag would
# have walked every walk-year player in the league in one offseason, in the name
# of safety. (CLAUDE.md separately called the flag "vestigial — read nowhere";
# it was read in two places and was live.) The brain is the only decider now.
# Deliberately not replaced with a working switch: there is nothing to switch TO.

# Positional value multiplier. Every fill/upgrade/re-sign decision ranks by
# perceivedValue = projectedRating x POSITION_VALUE, which is what stops
# "best available" handing a team a great kicker while the QB slot rots.
# Universal table for now; small per-GM biases are a later flavour option.
# ⚠️ RB SITS ABOVE WR, AND IT USED TO BE THE OTHER WAY ROUND (owner, 2026-09-13: *"if a team
# needs a RB, WR, and TE ... the priority should be RB-WR-TE"*). This table IS the league's
# position priority -- with two players of equal rating the higher multiplier gets taken first
# -- and at RB 0.72 / WR 0.78 it ordered them QB-WR-RB-TE-K, which is not what anyone reading
# the league would expect.
#
# ⚠️ AND THE ENGINE'S OWN MEASUREMENT AGREED WITH THE OWNER, NOT WITH THE TABLE. `FLOOS_POS_FORCE`
# prices a position's CAUSAL impact on winning by boosting one roster slot league-wide and
# reading the win-rate gap: **QB +2.52, RB +1.25, WR +0.91, TE +0.54, K -0.93 wins a season**.
# That is QB > RB > WR > TE > K, exactly the asked-for order, and the table had two of them
# inverted against it.
#
# ⚠️ A STRAIGHT RESCALE ONTO THOSE NUMBERS WAS REJECTED. Normalised to QB = 1.00 they give
# RB 0.50 / WR 0.36 / TE 0.21 and a NEGATIVE kicker, which would make quarterbacks
# overwhelming, break the kicker's valuation outright, and move every contract in the league.
# Swapping the two that are in the wrong order fixes the ordering, matches the measurement,
# and leaves the spread -- and therefore the economy -- where it was.
# How long the Front Office desk's re-sign projection (`SeasonManager.projectedResigns`)
# is reused before the GM brain is asked again. Its inputs (fan ratings, the draft order,
# the free-agent pool) move slowly within a day.
FO_DESK_PROJECTION_TTL_SECS = 600

# ⚠️ RE-PRICED 2026-11-24 FROM WHAT WINS IN THIS ENGINE (owner: "change how teams value each
# position"). The table above was set off an older `FLOOS_POS_FORCE` measurement that scaled
# only the game-day copy (so it undercounted backs, whose run model then read the profile) and
# ran under league compression. Re-measured on the attribute-pass engine (compression off, run
# game on the game-day copy): every attribute of one slot's WHOLE player (both ways) scaled
# +12% on half the league and -12% on the other, 4,000 games on the season-16 week-0 rosters,
# divided by the rating gap that produced (~17.5 points at every slot): wins per rating point
# RB 0.59 / WR 0.56 / QB 0.44 / TE 0.43 / K 0.18, i.e. relative to the best RB 1.00 / WR 0.95 /
# QB 0.75 / TE 0.74 / K 0.30 (each about ±0.06 of noise). Was QB 1.00 / RB 0.78 / WR 0.72 /
# TE 0.60 / K 0.35. ⚠️ A receiver's value is mostly his CORNERBACK role and a QB's defensive
# role (safety) is the smallest; on offense alone the order is RB > QB > TE > WR. ⚠️ Owner
# chose to price what wins HERE rather than make QBs matter more (as in the NFL); the engine's
# backs swing ~1.8x the NFL's true spread in yards per carry, to be revisited with the physical
# engine. The order RB > WR > QB keeps the owner's 2026-09-13 RB-WR-TE priority.
POSITION_VALUE = {
    'QB': 0.75,
    'RB': 1.00,
    'WR': 0.95,
    'TE': 0.74,
    'K':  0.30,
}

# Scouting -> career-arc vision. A GM's read of a player is a blend of the
# CURRENT rating and the true FORWARD projection, mixed by how good a scout
# they are: at FO_SCOUT_VISION_FLOOR scouting they see only today's number, at
# FO_SCOUT_VISION_CEILING they see the arc almost perfectly. What's left of the
# gap becomes random error, so a poor scout is genuinely WRONG (buys the fading
# vet, passes on the ascender), not merely noisy.
FO_SCOUT_VISION_FLOOR = 60        # scouting at/below this = current-number-only
FO_SCOUT_VISION_CEILING = 100     # scouting at this = near-perfect arc vision
# Rating points of error at zero vision (1 sigma). Raised from 6.0 once boards
# became per-team: at 6.0 the error was so small next to the gaps between free
# agents that all 21 clubs named the SAME top target, which defeats the point of
# each GM having their own board. Measured over the live pool, by noise level —
# "own #1" is where a club's top target sits on the true-rating board:
#
#     noise   distinct #1s   avg own #1   top-3 shared with consensus
#       6.0            16        1.48                        2.25/3
#       9.0            24        1.93                        2.02/3
#      12.0            29        2.50                        1.86/3
#      16.0            35        3.02                        1.74/3
#
# 12.0 puts a club's own top target around the consensus #2-3, so one team's
# man really is another's fifth choice, without making the whole league blind.
FO_SCOUT_NOISE_MAX = 12.0
# ⚠️ AND THE ERROR IS ON THE PROJECTION, NOT ON THE SHEET (owner, 2026-09-13: *"why would
# any GM do that? even an incompetent GM should take the obvious pick of a 5 star RB"*).
# `FO_SCOUT_NOISE_MAX` was applied as a flat blanket over a player's WHOLE rating, so a GM
# was as likely to misread a 92 everyone can see as he was to misjudge a project's ceiling --
# which is not scouting, it is blindness. Measured, a scouting-60 GM ranked a 2-star WR (70)
# above a 5-star RB (92) **28.5%** of the time and an average scout did it **11.4%** of the
# time, because RB's 0.72 position weight compresses a 22-point talent gap to 11.6 board
# points and a +-12 blanket swamps it.
#
# ⚠️ THE COMMENT ABOVE ALREADY DESCRIBED THE RIGHT MODEL and the code did something else:
# "a poor scout is genuinely WRONG (buys the fading vet, passes on the ascender)". Both of
# those are errors about the ARC. So the spread is now bounded by how much arc there is to be
# wrong about -- `abs(forward - current)` -- plus a small floor for the sheet itself. A prime
# player has no arc to misjudge and is read nearly exactly; a developing player with a
# 20-point ceiling gap is where boards genuinely diverge, which is what the per-team board
# exists for in the first place.
FO_SCOUT_NOISE_FLOOR = 2.0        # ...even a fool can read today's number to within this
# ⚠️ A GM KNOWS ITS OWN PLAYERS. The noise above is deliberately large — it was raised
# from 6.0 so that per-team boards actually differ, since at 6.0 every club named the
# same top free agent — but it was applied to a club's OWN walk-year starter as heavily
# as to a stranger it has never coached. A league-average GM (scouting 81) therefore
# misjudged a player on its own roster by ±5.7 rating points, and a poor one by ±12.
#
# Measured on three 5-season runs: in 65% of team-seasons where somebody was kept and
# somebody walked, a WALKED player out-rated a KEPT one. Position weighting justifies
# three quarters of those — a 74 QB really is worth more than an 84 kicker — but a
# quarter were not explicable that way, e.g. keeping a 74 TE while an 85 RB walked.
# Reported by fans as teams letting their best player go and re-signing lesser ones.
#
# So evaluation error is scaled DOWN for a player already on the roster. This is
# deliberately partial rather than perfect: GM skill should still show in retention,
# and the owner's framing was that it needs tightening, not removing. Free-agent
# evaluation is untouched, so boards stay diverse and that fix stays intact.
FO_SCOUT_INCUMBENT_NOISE_SCALE = 0.30

# ---- Production, when it clearly disagrees with the attribute sheet ----
# ⚠️ THE GM USED TO IGNORE WHAT PLAYERS ACTUALLY DID. `perceivedValue` read attributes
# and career arc and nothing else — `performance_rating` and `wpa` are computed, stored
# and never consulted. Measured on the live league, attribute rating and season
# performance correlate at only +0.50, and 13 of 184 rostered players sit 15+ points
# apart on the two, so a monster season on modest attributes was invisible to the man
# who employs him.
#
# ⚠️ BUT MOST OF THE GAP IS NOISE, WHICH IS WHY THIS IS A DEADBAND AND NOT A WEIGHT
# (owner, 2026-08-31). A 90 playing like an 85 tells you nothing. A 90 playing like a
# 75, or a 75 playing like a 90, is worth acting on. Inside the band the term is
# exactly zero, so ordinary variation cannot move a decision at all.
FO_PERF_ENABLED = True
FO_PERF_DEADBAND = 10.0       # rating points of divergence treated as noise
# How much of the divergence PAST the band reaches the valuation. Deliberately partial:
# production is evidence about a player, not a replacement for what he can do.
FO_PERF_WEIGHT = 0.5
FO_PERF_MAX_ADJUST = 8.0      # cap, so one freak season cannot rewrite a player
# ⚠️ ONE SEASON IS AN OUTLIER, TWO IS A PATTERN (owner). A single divergent season is
# discounted to this fraction; a player with more seasons on record is trusted further,
# and a player whose seasons DISAGREE with each other is discounted back toward noise.
FO_PERF_SINGLE_SEASON_TRUST = 0.5
FO_PERF_HISTORY_SEASONS = 3   # how far back the GM reads

# The Scouting Department facility adds to the GM's EFFECTIVE scouting, in the
# same attribute points the coach attribute uses. This is what finally consumes
# FACILITY_CATALOG['scouting']['effect'] = 'scouting_bonus' (levels 0/0/0/3/5/7):
# a maxed department is +7 points of vision on a 40-point span, so it buys a
# sharper read of the board without ever replacing the GM's own eye. Before
# this the facility had no reader anywhere in the codebase.
FO_SCOUT_FACILITY_ENABLED = True

# Correct the winner's curse when the GM prices "the best player I can get".
# Picking the highest of N noisy reads preferentially finds whoever this GM
# overrated, so the free agent market reads better than it is and reads better
# the DEEPER the pool. Measured with it OFF: an average scout saw a 20-man pool
# as +6.1 above its actual best player (a poor scout +16.2) and cut a clearly
# better incumbent 20% of the time (60% for the poor scout) — and across four
# simulated seasons the 66 resulting cuts landed a better player 52% of the time
# and a worse one 47%, moving roster quality +0.6 against the +6.0 every one of
# those decisions claimed. That is a coin flip dressed as judgement.
# ⚠️ This corrects the SCALAR compared against a threshold, never the per-player
# ordering — GMs reaching for different men is a design goal, not the bug.
# Off only for A/B; see frontOfficeBrain._deWinnersCurse.
FO_SCOUT_WINNERS_CURSE_CORRECTION = True

# ── Free agent destination preference ───────────────────────────────────────
# Players decide where they are willing to sign BEFORE the draft, so a team's
# board only ever holds players who would actually come, and a GM never plans a
# cut around an upgrade that was never available to them. `demand` is the
# minimum team Appeal (the weighted facility sum) a player will accept.
#
# AGE ONLY. Talent is deliberately NOT an input: if demand tracked rating, the
# best players would pool at the best-funded clubs and the league would stratify
# by treasury. Keyed on service time instead, a 95-rated second-year player will
# sign anywhere, and what a rich club buys is veterans, not talent.
#
# Measured against the live league when it held 24 teams: Appeal min 4, p25 4, median 11,
# p75 17, max 20. The curve is set against those numbers, not a 0-25 ideal.
#
#   rookie      demand 0            -> signs anywhere
#   4 seasons   demand ~2 to 6      -> nearly anywhere
#   8+ seasons  demand ~4 to 11     -> anywhere, or the top half, depending on
#                                      the player
#
# The jitter is scaled BY the veteran term, so young players have almost no
# spread (they all go anywhere) while veterans differ a lot from each other.
# That's what keeps preference wide rather than a hard tier gate.
FA_PREFERENCE_ENABLED = True
FA_PREF_MAX_DEMAND = 11.0         # Appeal a maximally-picky player demands
FA_PREF_VET_FULL_SEASONS = 8      # service seasons at which the veteran term maxes
FA_PREF_VET_WEIGHT = 0.75         # how much of the scale a full veteran uses
FA_PREF_JITTER = 0.35             # per-player swing, deterministic from player id

# Development-minded GMs credit part of a young player's CEILING (not just the
# trueSkill they'd reach on their own) because they back themselves to develop them.
FO_CEILING_CREDIT = 0.45          # fraction of the remaining (ceiling - current) gap a GM
                                  # expects to realise at max playerDevelopment; 0 at the floor

# Potential headroom required before a player reads as DEVELOPING rather than
# PRIME. Nearly every player carries a point or two of slack, so without a
# floor here 'developing' would describe the whole league.
FO_DEVELOPING_HEADROOM = 2

# Age decline: no constants. A player at or past his peak season is projected with the
# sim's own development at its average (frontOfficeBrain._nextSeasonRatingPastPeak), so
# the GM's read of aging cannot drift from what aging does. FO_DECLINE_PER_YEAR_PAST /
# FO_DECLINE_MAX were a separate guess and were removed 2026-10-09 (see trueForwardRating).

# Re-sign decision. A walk-year incumbent only takes one of the scarce re-sign
# slots if their perceived value beats the replacement the team can REALISTICALLY sign
# by this margin (in value points). Slots then go to the biggest surpluses
# first, so a team spends them where the incumbent genuinely wins.
FO_RESIGN_SURPLUS_MARGIN = 0.5
# ⚠️ A WALK-YEAR PLAYER UNDER 3 STARS IS NOT RE-SIGNED (owner, 2026-10-03: "not
# re-signing low star rated players and take a chance with FA or rookie draft to
# improve"). Rated under this (2 stars or fewer) he walks, and the slot goes to free
# agency, a promoted prospect or the draft. The one exception is a DEVELOPING player the
# team projects to this rating or better (owner: "except rising players"). The value is
# the 3-star line, `PlayerTier.TierB`. In season 8 this would have let 17 of 52 re-signs
# walk.
FO_RESIGN_MIN_RATING = 76

# ⚠️ CLEAR FAN RATINGS DECIDE (owner, 2026-10-03: "make sure that fan ratings play a role
# in cut/re-sign decisions"). Sentiment is the player's own team's fans' average rating
# mapped onto -1..+1 (`normalizeSentiment`: 3 is 0), so 0.5 is an average of 4 and -0.5
# an average of 2. At or above KEEP his fans want him: he is re-signed ahead of anyone
# else (under 3 stars too) and cannot be cut. At or below WALK they want him gone: he
# is not re-signed and is first in line for a cut. In between, the GM's own
# sentiment tilt applies as before.
# ⚠️ NO RATINGS IS NO VERDICT, NOT A ZERO (owner): a player below his team's rater quorum
# is absent from the sentiment map and neither rule applies to him.
FAN_VERDICT_KEEP_SENTIMENT = 0.5
FAN_VERDICT_WALK_SENTIMENT = -0.5

# Cut-for-upgrade. A GM cuts a player under contract only when the replacement
# it can REALISTICALLY sign beats them by this margin in value points. Bigger
# than the re-sign margin on purpose: letting a walk-year player leave is free,
# whereas cutting someone under contract opens a hole you may not fill.
#
# NOTE — the plan describes an upgrade threshold that scales with draft position
# as "the aggression dial". That dial is ALREADY expressed by FO_FA_CONTENTION
# below: an early picker is measured against the top of the board and a late
# picker against thin leftovers, which is the same early-aggressive /
# late-conservative behavior. Scaling the threshold by pick slot TOO would
# double-count it and, with a near-minimum pool, suppress cuts almost entirely.
# So the threshold is flat and the dial lives in one place.
FO_CUT_ENABLED = True
# ⚠️ LOWERED 6.0 -> 3.0 (2026-08-31). The 6.0 comment below is superseded: it was
# raised from 4.0 to guard against "the risk of a hole you may not refill", and
# `upgradeConfidence` now does exactly that job properly, as a probability rather than
# as a margin standing in for one.
# ⚠️ AND THE MARGIN IS PROBABLY NOT THE BINDING CONSTRAINT. Measured on the season-4
# pool, the number of teams holding at least ONE qualifying free agent barely moves with
# the margin (20 at 6.0, 22 at 2.0) and the number holding TWO is ZERO at every margin.
# With one qualifying free agent only picks 1-2 clear FO_CUT_MIN_CONFIDENCE, which
# predicts ~2 cuts a season against the 3.3 measured. The real limit is pool depth per
# position: ~17 free agents over 5 positions is ~3 each. If lowering this does not move
# delivery, raise FA_INJECTION_PER_SEASON rather than dropping the margin further.
FO_CUT_UPGRADE_MARGIN = 3.0   # value points the replacement must beat the
                              # incumbent by. Was 4.0, then 6.0: at 4.0 a QB was
                              # cut for a 4-rating-point upgrade, which isn't
                              # worth the risk of a hole you may not refill.

# ⚠️ AND A CLUB CAN CUT FOR AN UPGRADE DURING THE DRAFT ITSELF (owner, 2026-09-13). Until now
# `_attemptRosterFill` only ever built candidates for positions with an EMPTY slot, so a club
# with a filled position simply could not take a far better player at it -- the documented
# "only upgrade path over a filled slot" was the pre-draft cut decider, which fires rarely and
# is measured near-neutral. This is a MUCH higher bar than `FO_CUT_UPGRADE_MARGIN` on purpose:
# that one is a considered offseason decision with a confidence gate in front of it, this one
# happens with the player sitting right there on the board, so it has to be an obvious
# upgrade rather than a marginal one. Expressed in BOARD currency (position-weighted
# decisionValue), so 12 points at RB's 0.72 weight is roughly a 17-point raw rating gap.
#
# ⚠️ A SLOT FILLED DURING THIS DRAFT IS OFF LIMITS (owner), or a club would sign a man and
# cut him again a round later as a better one surfaced -- churn that reads as incompetence
# and costs the fan the player they just watched arrive.
FO_DRAFT_CUT_UPGRADE_MARGIN = 12.0
# Soft per-team cap. The plan left cuts uncapped and expected churn to
# self-limit; a fresh-league sim produced 70 cuts in ONE offseason (half the
# league), because a brand-new FA pool is fat and every roster has an upgrade
# available. In an ongoing league cuts settle near zero, so this cap only ever
# binds on that transient — but 70 would read as absurd, so it is bounded.
# Mirrors the re-sign cap: a GM makes at most a couple of decisive moves a year.
FO_CUT_MAX_PER_TEAM = 2

# How sure a GM must be that it can come away with SOMEONE better before it cuts.
# ⚠️ THE CUT USED TO REST ON GETTING ONE PARTICULAR PLAYER, and measured, the club
# signed that exact man **8% of the time** — 92% went elsewhere, because deciding
# and acquiring are separate phases with a worst-first draft between them and
# `_leftThisTeamThisOffseason` blocks re-signing your own cut player, so there is
# no fallback. Cut results were consequently a coin flip (44% better / 46% worse)
# NO MATTER HOW HONEST THE VALUATION WAS: fixing the estimate cut volume 66 -> 50
# and moved the hit rate not at all.
# A club does not need the man it wants, it needs someone better than the man it
# has — so the gate is now P(at least one upgrade survives to my pick), from a
# Binomial over the clubs picking ahead. See frontOfficeBrain.upgradeConfidence.
# The behaviour falls out rather than being scripted: a club with a POOR starter
# can cut confidently (much of the pool beats him, so some of it survives a run
# on the position) while a club with a decent one cannot, because only the top of
# the board beats him and the top always goes.
FO_CUT_MIN_CONFIDENCE = 0.60

# How deep into the FA pool a team should look when judging its own incumbent.
# Benchmarking every team against the single league-best free agent is wrong:
# every club would conclude their starter is replaceable, yet only one can
# actually sign that player, so the whole league sheds its incumbents. Instead
# each team looks at the free agent it can expect to still be there at ITS slot
# in the worst-first FA order. Not every team ahead takes the same position, so
# only this fraction of them is assumed to.
#   effectiveDepth = floor(faOrderIndex x FO_FA_CONTENTION)
# This is also the plan's aggression dial in its natural home: a bad team
# picking early benchmarks against the best available and churns boldly, while
# a good team picking late sees thin leftovers and holds onto its own.
FO_FA_CONTENTION = 0.30

# FO_PROSPECT_PROMOTE_EDGE (0.88, a value bar for promoting into an open slot at the
# kickoff) was removed 2026-10-17: open slots are filled in the FA draft, where a
# prospect takes the slot unless a free agent the team can sign is better today AND this
# season (`frontOfficeBrain.prospectTakesSlot`).

# ---- Attitude: a toxic player damages the room, and the GM could not see it ----
# ⚠️ THE SIM MODELS THE DAMAGE AND GAVE THE GM NO WAY TO PERCEIVE IT.
# `seasonManager._propagateAttitudeContagion` runs EVERY WEEK, nudging each starter's
# confidence and determination toward the room's average attitude — its own docstring
# says "a toxic veteran genuinely poisons teammates' confidence". `frontOfficeBrain`
# never read `attitude`. Not once.
#
# Points off a player's valuation per attitude point below neutral (80). Anchored on a
# decision that should flip: Chud Bumpington (TE, rating 85, attitude 45) on a Melons
# roster whose room averages 62.8 —
#     0     -> effective 85.0, rank 2 of 6 on his own roster
#     0.10  -> 81.5, still 2 of 6
#     0.20  -> 78.0, rank 3 of 6      <- the point the decision actually changes
#     0.30  -> 74.5, rank 4 of 6      <- overstates it; he drops under a clean 78
# 0.20 is where a 45-attitude 85 first falls below a clean 79.
#
# ⚠️ SOFT, FOR THE REASON THE APPEAL GATE ALREADY TAUGHT. Discount difficult players
# hard enough and they pool in free agency, never get signed, and the supply floor
# generates replacements around them — the exact failure that made
# FLOOS_SOFT_APPEAL_PENALTY a 0.90 multiplier rather than a veto.
#
# ✅ Not double-counting rating: corr(rating, attitude) = +0.293 across 192 rostered
# players — 85+ attitude averages 84.2 rating against 79.3 for sub-55, nowhere near
# enough that rating already carries it.
FO_ATTITUDE_ENABLED = True
FO_ATTITUDE_NEUTRAL = 80.0
FO_ATTITUDE_PENALTY_PER_POINT = 0.20

# ⚠️ THE TRADE COMES FROM THE ROOM, NOT FROM BLINDNESS. The naive version (seller
# discounts, buyer does not) would have GMs palming headcases off on each other. But
# the drift lands in whichever room he is IN, so every club prices it and a difficult
# player is simply worth less to everybody. What differs is the ROOM: drift works off
# `(avgAttitude x 3 + coachAttitude) / 4`, so a strong room with a leader coach absorbs
# one bad apple while an already-toxic room compounds. Exoticos (room 82.8) can take a
# headcase Grillmeisters (62.7) cannot, and pays less than his rating suggests — change
# of scenery as arithmetic, and it makes a good locker room a tradeable asset in itself.
#
# ⚠️ A NEUTRAL ROOM (80) REPRODUCES THE ANCHOR TABLE ABOVE EXACTLY, and so does a
# valuation with no team attached — the room only ever scales a penalty that is already
# correct, it never invents one. Bounded so the room can never dominate the attribute.
FO_ATTITUDE_ROOM_SENSITIVITY = 0.02     # per point the room sits away from neutral
FO_ATTITUDE_ROOM_MIN = 0.60             # the best room in the league absorbs this much
FO_ATTITUDE_ROOM_MAX = 1.40             # the worst compounds it this much

# ---- Starter standing: who the man in the slot is, beyond his rating ----
# (owner, 2026-10-10). Keeping a starter or replacing him (with a prospect, or by letting
# him walk at re-sign) is weighed on more than the two values: where the starter is in
# his career, whether he has been playing to or past his rating, whether the team won
# with him, and how ready this GM is to move on. Each GM weighs it differently off
# attributes it already has. `frontOfficeBrain.starterStanding` / `moveOnBar`.
FO_STANDING_ENABLED = True
# ⚠️ THE DECISION COMMITS SEVERAL SEASONS, AND THE VALUE ONLY LOOKS AT ONE. A past-peak
# starter's value is next season's projection (`trueForwardRating`), but keeping him
# over a prospect (or re-signing him) is a multi-season choice: a promotion contract
# runs at least the prospect's seasons left, and re-sign terms run 2-5. So his projected
# decline is extended over the rest of this horizon. A developing starter needs no such
# term, because his value already credits growth toward his ceiling.
FO_STANDING_HORIZON_SEASONS = 3
# A rookie pick looks further ahead than the rest of the plan (owner, 2026-11-13: teams
# "have a ceiling expectation for their prospects, so they should be able to see that
# after 3 seasons theres probably more upside than an ageing or holding steady veteran").
# `rookiePlanValue` sums its gain over ROOKIE_PLAN_HORIZON_SEASONS, each season past
# FO_STANDING_HORIZON_SEASONS counted at ROOKIE_PLAN_LATE_SEASON_WEIGHT: those seasons
# fall past the prospect window, the ceiling read, the veteran's aging and the market are
# all further from today, and a season further out is worth less to a GM now.
ROOKIE_PLAN_HORIZON_SEASONS = 5
ROOKIE_PLAN_LATE_SEASON_WEIGHT = 0.5
# Free agents are priced over the contract they would sign, not next season alone
# (`FrontOfficeBrain.contractValue`, owner 2026-11-01): the average projected value across
# its seasons, so a veteran's declining years cost and a rising player's later years count.
FO_CONTRACT_VALUE_ENABLED = True
# Rating points a starter's standing moves for playing a full FO_RESULTS_PERF_SCALE
# over (or under) his rating last season, at a neutral GM. Sized to about one cut
# margin: a season of clearly better football than the sheet says is worth roughly
# what the league already demands of any upgrade.
FO_RESULTS_WEIGHT = 3.0
FO_RESULTS_PERF_SCALE = 10.0   # performance-minus-rating points for the full term
# Team results scale it by up to half again: winning with a starter who played well
# makes him harder to move, losing with one who played badly makes it time to move on.
# A good player on a bad team (or a poor one carried by a good team) gets the smaller
# share of the credit or blame. Win% over .500, full at +-FO_RESULTS_TEAM_SCALE.
FO_RESULTS_TEAM_SCALE = 0.25
FO_RESULTS_TEAM_SHARE = 0.5
# How far a GM's aggressiveness moves the bar for replacing a starter, in value points
# each way: an aggressive GM bets on the prospect (or the market) on a close call, a
# conservative one keeps the man he knows. Neutral (80) moves nothing.
FO_MOVE_ON_SHIFT = 2.0
# A prospect on his LAST window only has to roughly match the starter (owner,
# 2026-10-10): the alternative is losing him for nothing. Earlier windows still need
# FO_CUT_UPGRADE_MARGIN and to be rated higher today.
FO_PROSPECT_LAST_WINDOW_BAR = 0.0
# ⚠️ AND HE HAS TO ROUGHLY MATCH HIM TODAY, not only in projection: within half a star
# tier (tiers are 8 rating points wide). Without it, aging and the prospect's projected
# growth let a last-window prospect take the job from a clearly better player. Measured
# on a prod copy: Anaheim cut Mandy Hernder (TE, 90, three years left) for an 82.
FO_PROSPECT_LAST_WINDOW_TODAY_GAP = 4.0

# ---- Fan sentiment on a DEPARTURE clears a bar; on a CHOICE it tips the order ----
# ⚠️ THESE ARE DIFFERENT QUESTIONS AND ONE TERM CANNOT SERVE BOTH.
#
# Where a club is choosing AMONG players — which walk-year men to keep with a scarce
# re-sign slot, whose name sits where on a draft board — sentiment belongs on the VALUE,
# because the value is what sets the ORDER and the order is the decision. That is
# `SENTIMENT_MAX_VALUE_SWING` and it stays exactly where it is.
#
# Where a club is choosing WHETHER TO LET ONE GO, the value side measurably does
# nothing, because the club's own constraint does not bind: measured on a trade, letting
# a beloved player's tilt raise his club's valuation left every buyer's clearing price
# IDENTICAL across the full tilt range — the seller was losing him for nothing, so any
# offer beat keeping him and only the BUYER could refuse. So on a departure, sentiment
# raises THE SURPLUS THE MOVE MUST CLEAR.
#
# Multiplier on that bar at full love and full fanTrust. At +30% a favourite costs a
# contender about three extra picks of value; at +100% he is only movable to the
# strongest buyer in the league. A disliked player lowers the bar by the same rule,
# floored so it can never reach zero and make a departure free.
# See docs/TRADING_PLAN.md §2 ("it must raise the BAR, not the seller's valuation").
SENTIMENT_BAR_MAX_RAISE = 1.00
SENTIMENT_BAR_MIN_SCALE = 0.40

# ⚠️ ON A PROSPECT'S LAST WINDOW THE EDGE ABOVE IS THE WRONG COMPARISON ENTIRELY.
# It prices the prospect against the free agent this club could sign instead —
# correct in every earlier window, where declining to promote means "leave him in
# the pipeline and revisit next year". On the FINAL window there is no next year:
# `_advanceProspectWindow` releases him for nothing the moment it runs, so the club
# is choosing between the prospect and NOTHING, not between the prospect and a free
# agent. That is the third instance of one structural error (a decision written for
# one context, reused where the alternative changed and the comparison did not) —
# see docs/TRADING_PLAN.md §9.
#
# The consequence lands squarely on the prospect draft's own story: a bottom-feeder
# drafts the headline prospect, develops him for three seasons and loses him free
# because its slot at his position happened to be occupied.
LAST_WINDOW_PROMOTE_ENABLED = True

# ---- Cutting a player with term left costs Treasury ----
# `cutFee = remainingSeasons x (rating - REPLACEMENT_RATING) x CUT_FEE_RATE` Floobits.
#
# ⚠️ THIS IS THE SAFE USE OF A CURRENCY WITH A 227x SPREAD. Treasury was rejected as a
# trade ASSET precisely because that spread let the richest club fund the entire market;
# as a COST the same spread constrains the poor instead of empowering the rich. A club
# cannot buy a player with Treasury, only ROSTER SPACE, and a club that churns talent
# pays for it — Treasury's other claim is facility upkeep (`resolvePaymentRun` spends it
# in the offseason payment run), so cutting freely costs a facility level later. No extra rule needed.
#
# ⚠️ FLOORED AT ZERO, NEVER A DEBT: a club that cannot pay simply cannot cut. Letting the
# fee go negative hands a broke club unlimited roster churn, the opposite of the intent.
#
# At 50 F per surplus-season, measured against the live Treasury spread: a filler with
# 1 year left is 250F (25 of 32 clubs can pay), a good starter with 2 is 1,700F (16/32),
# an elite player with 3 is 4,350F (15/32) — the median club affords roughly one cut of
# a good starter a season. See docs/TRADING_PLAN.md §3.7.
CUT_FEE_RATE = 50.0

# ⚠️ THE FEE PRICES THE SAME LOSS THE VALUATION ALREADY CHARGES, so it must not enter a
# trade decision at full weight. `cutFeeFor` is `termRemaining x surplus x CUT_FEE_RATE` and
# `playerValue` is `surplus x seasonsOfControl x weights` — the same quantity in two
# currencies. `bidFor` already subtracts the displaced man's VALUE, so converting his fee
# 1:1 and subtracting that too charges one loss about three times over: measured, the
# converted fee came to **2.1-2.8x the displaced value itself**, because the fee counts
# WHOLE remaining seasons while `playerValue` discounts the part-season and weights later
# years down.
#
# ⚠️ IT IS STILL A REAL COST AND MUST NOT BE DROPPED. Treasury pays facility upkeep, so
# spending it has a genuine opportunity cost, and the fee is what stops a rich club churning
# its roster. It enters as a minority term rather than a second full price.
#
# ⚠️ IT LANDS ALMOST ENTIRELY IN-SEASON, which is how the error surfaced. In the offseason a
# buyer often has an open slot (holes left by earlier trades) and pays nothing; in-season
# every roster is full, so a cut — and the fee — is unavoidable. At full weight in-season
# trades fell to **1.9 a season across 32 clubs**, 14 of 27 of them bunched in week 15.
TRADE_CUT_FEE_WEIGHT = 0.25

# Replacement level: what a club can always have for free. NOT zero — a roster hole can
# be filled from the free-agent pool, so an 80 is worth 13 of surplus and not 80. This is
# the anchor every surplus-over-replacement number in the front office and the trade
# market prices against, and it is measured off the pool rather than guessed.
REPLACEMENT_RATING = 67.0
# Share of the distance to 1500 a team's ELO gives back at the season reset
# (`teamManager.updateEloRatings`). The trade market's offseason prior reads the same
# number (`trading.priorContention`) so the two cannot drift.
ELO_SEASON_REGRESSION = 0.5

# ============================================================================
# IN-SEASON AND OFFSEASON TRADING  (docs/TRADING_PLAN.md)
# ============================================================================
# ⚠️ ON AS OF 2026-09-17 (owner), so the first offseason after production's week 22 runs
# with a live market. It shipped False while the market was being measured, matching
# RULE_VOTE_ENABLED / WEATHER_ENABLED / RUNNER_MOVE_ENABLED.
# ⚠️ OFF AGAIN AS OF 2026-10-03 (owner): fans were frustrated by this offseason's trades
# (the Waffles bought a prospect with picks and flipped him for a declining veteran within
# the same pass). Trading is off and every trade surface is hidden while it is off
# (`api.main._tradesHidden`), the season-8 trades that reverse cleanly were undone, and
# every unused pick went back to its original team (a one-shot at boot, run on prod and removed).
TRADING_ENABLED = False


PHYSICAL_RESOLVER_ENABLED = False


def physicalResolverEnabled(session=None) -> bool:
    """THE reading of whether a game kicking off now is played on the physical field (`physical_resolver`): the
    `FLOOS_PHYSICAL_RESOLVER` environment over the `physical_resolver_enabled` app setting over the constant.

    ⚠️ HERE, NOT IN `physical_resolver`, so a legacy game never imports the physics: that module loads the player pool
    at import, and a legacy game must run exactly as it always has (`Game._choosePhysical`).
    ⚠️ FAILS CLOSED, unlike the market (`tradingEnabled`): an unreadable switch plays the legacy game, the one the league
    has always played.
    """
    import os
    env = os.environ.get('FLOOS_PHYSICAL_RESOLVER')
    if env is not None:
        return env not in ('0', 'False', 'false', '')
    try:
        from database.models import AppSetting
        own = session is None
        if own:
            from database.connection import get_session
            session = get_session()
        try:
            row = session.query(AppSetting).filter_by(key='physical_resolver_enabled').first()
            if row is None or row.value is None:
                return bool(PHYSICAL_RESOLVER_ENABLED)
            return str(row.value).lower() == 'true'
        finally:
            if own:
                session.close()
    except Exception:
        return False


def tradingEnabled(session=None) -> bool:
    """THE single reading of whether the market runs — constant, overridden live by the
    `trading_enabled` app_setting the Admin panel writes.

    ⚠️ CALL IT; DO NOT READ THE CONSTANT. `from constants import TRADING_ENABLED` copies
    the value at import time, so a module-level binding cannot be toggled and a kill switch
    written that way silently does nothing. `TRADE_WINDOW_ENABLED` already paid for this
    lesson — it is read lazily inside `_computeWindow` for exactly this reason.

    ⚠️ IT EXISTS BECAUSE THE OFFSEASON IS DAYS AWAY AND A DEPLOY IS NOT INSTANT. The market
    settles trades that move real players between real rosters; if it misbehaves mid-
    offseason the owner needs to stop it now rather than after a redeploy.

    ⚠️ FAILS OPEN TO THE CONSTANT. An unreachable or locked database must not silently
    switch a live market off half way through an offseason — that would leave some clubs
    having traded and others not, which is worse than either state.

    `session` is the caller's, to avoid opening a second one against SQLite's single write
    lock (the `getAnomalySetting` convention).
    """
    try:
        from database.models import AppSetting
        own = session is None
        if own:
            from database.connection import get_session
            session = get_session()
        try:
            row = session.query(AppSetting).filter_by(key='trading_enabled').first()
            if row is None or row.value is None:
                return bool(TRADING_ENABLED)
            return str(row.value).lower() == 'true'
        finally:
            if own:
                session.close()
    except Exception:
        return bool(TRADING_ENABLED)

# ---- Fan approval votes on trades (owner, 2026-10-30) ----
# A trade the market agrees is a PROPOSAL until fans approve it (`managers/tradeVotes.py`).
# Everyone signed in can vote on every trade; the trade goes through only if, when the vote
# closes:
#   - the league-wide vote has more yes than no, and
#   - each team involved with fans gets at least `TRADE_VOTE_FAN_FRACTION` of its fans
#     (minimum 1) voting yes, and its own fans do not vote it down (more no than yes).
# "Fans" means ACTIVE fans: signed in since the trade's season started (an offseason trade
# runs under the season that just ended), or voted on this trade (`tradeVotes.activeFanCounts`,
# owner 2026-11-11; was the 14-day SUPPORTER_ACTIVITY_WINDOW_DAYS, which spans two seasons).
# A team with no active fans needs no fan approvals of its own: the league-wide yes it already
# needs is the "anyone can approve it" the owner asked for. No vote, or too few fan
# approvals, and the trade fails.
# Votes close at the next roster event: in season at the deadline day's first kickoff
# (week GM_ACTIVE_WEEK); the offseason pass after the front office at the rookie draft;
# the pass after the FA draft when the next season starts. Nothing trades on draft day.
TRADE_VOTES_ENABLED = True
TRADE_VOTE_FAN_FRACTION = 0.34      # the per-team fan-rating quorum, SENTIMENT_QUORUM_FAN_FRACTION


def tradeVotesEnabled() -> bool:
    """Whether market trades wait for a fan vote. `NO_TRADE_VOTES=1` turns the vote off so
    a trade settles the moment the market agrees it, which the market harnesses need: a
    sim has no fans, so every proposal would fail for want of votes."""
    import os
    if os.environ.get('NO_TRADE_VOTES', '').lower() in ('1', 'true', 'yes'):
        return False
    return bool(TRADE_VOTES_ENABLED)


# ---- Why trades happen ----
# ⚠️ THE ENGINE IS CONTRACT CONGESTION, NOT GM DISAGREEMENT. The obvious model — two GMs
# value a player differently, so they swap — is noise wearing a strategy's clothes: with
# six position-locked slots there are no holes and no surpluses, every club has exactly
# one of each, and nothing creates a NEED. `RESIGN_LIMIT_PER_OFFSEASON` is 2, and on the
# live league 89 of 192 players (46%) are on walk years, 18 of 32 clubs have more than
# two expiring, and 33 players — 2,420 rating points — walk for ZERO return at season
# end. A club about to lose a player for nothing should sell him for something.

# ---- Valuation: surplus over replacement x seasons of control ----
# Value = how much better than freely available, multiplied by how long you keep it.
# `termRemaining` already carries the time half: a walk-year player traded in week 10 is
# 0.64 seasons of control against 2.64 for the same player with three years left — a 4x
# spread on identical talent, which is what makes a contract an asset rather than a
# detail. Replacement is REPLACEMENT_RATING above, not zero.

# ⚠️ THE CONTENTION WEIGHT IS WHAT MAKES A MARKET EXIST AT ALL. On the raw scale picks
# dominate rentals ~10x and nothing would ever clear. The missing term is that clubs do
# not share a discount rate: a contender prices THIS season high and the future low, a
# club going nowhere does the reverse, BOTH ARE RIGHT, and that gap is the trade.
#
#   nowWeight = (contention / leagueMean) ** TRADE_CONTENTION_EXPONENT
#
# Swept on a real rental at week 10 — the earliest pick each buyer would part with:
#
#   buyer                  e=1.0   e=1.25   e=1.5   e=2.0
#   Pinecones (25.6W)        20      17       12       2
#   Curd (21.0W)             24      22       20      15
#   Waffles (15.8W)          26      26       26      25
#
# At 2.0 the best club in the league pays a top-two pick for a six-week rental, which no
# real club does. Linear compresses the whole market into picks 20-26 — a 6-slot spread
# with little separating a 25-win club from a 16-win one. 1.25 gives 9 slots and lands a
# rental mid-round.
TRADE_CONTENTION_EXPONENT = 1.25

# ⚠️ CONTENTION IS UNCERTAIN EARLY, AND THAT PRODUCES THE DEADLINE FOR FREE. A club does
# not know in week 2 whether it is a contender, so `nowWeight` reads off a blend of prior
# expectation and this season's evidence — the same shape
# `teamManager.applyRegularSeasonPressureBlend` already uses.
#
#   week  Pinecones  Bees   gap
#     1     1.00     1.00   1.00     <- nobody can tell yet
#     8     1.54     0.84   1.84
#    12     1.87     0.75   2.50
#    15+    2.12     0.68   3.12
#
# ⚠️ IN WEEK 1 EVERY CLUB SITS AT 1.00, so buyer and seller price the future identically,
# there is no gap to trade across, and NOTHING FIRES. The market opens as the table
# separates — a deadline without a deadline rule. Certainty arrives at week 15 and the
# deadline is week 22, leaving a seven-week window where clubs KNOW and must act.
TRADE_CONTENTION_RAMP_WEEKS = 14

# ⚠️ AND A CLUB DOES NOT ACT ON A POSITION IT CANNOT YET READ (owner, 2026-09-15:
# "ideally teams wait until closer to the deadline as thats when they would have more
# clarity on their postseason position").
#
# The plan expected the market to open by itself as the table separated — "a deadline
# without a deadline rule" — and it did not, for a reason the ramp cannot fix. Measured
# over three seasons: **80% of trades were `horizon_mismatch` and 60% of in-season trades
# landed in weeks 1-7.** The cause is that in week 1 `nowWeight` is EXACTLY 1.00 for every
# club, so `isContending` (>= 1.0) is TRUE LEAGUE-WIDE — which correctly silences the
# expiring-surplus trigger and simultaneously fires the horizon trigger for all 32 clubs
# at once, on a confidence none of them has earned. The market's busiest week was the one
# where nobody knew anything.
#
# So listing requires CLARITY, expressed as the same ramp: a club will not put a man on
# the block until this much of the season's evidence is in. At 0.5 that is week 8, which
# opens the market halfway to certainty (week 15) and leaves the whole run-in to the
# week-22 deadline for the contention gradient to do the rest.
#
# ⚠️ IN-SEASON ONLY. In the offseason `contentionRamp` is 0.0 BY DEFINITION — contention
# is unknown for a season that has not been played — so applying this there would shut the
# offseason market completely, when the plan explicitly wants it running on the
# blocked-prospect / locker-room / horizon triggers.
#
# ⚠️ 1.0, WHICH IS FULL CERTAINTY AT WEEK 15 — and the plan names that window itself:
# "certainty arrives at week 15 while the deadline is week 22, leaving a SEVEN-WEEK WINDOW
# WHERE CLUBS KNOW AND MUST ACT." Measured at 0.5 (week 8) the market opened the instant
# it was allowed and emptied itself there — 5 of 6 in-season trades in weeks 8-10 — which
# is the week-1 cluster moved rather than removed, because supply is exhausted by the
# first pass that can see it. Anchoring on certainty rather than on a chosen week means
# the gate moves with `TRADE_CONTENTION_RAMP_WEEKS` instead of drifting away from it.
TRADE_MIN_CERTAINTY = 1.0

# ---- Deadline desperation: the buyer's clock ----
# ⚠️ ONLY THE SELLER HAD A CLOCK, AND THE MARKET RAN BACKWARDS BECAUSE OF IT. The ask
# decays toward the deadline (`reserveDecay`, 0.48 at week 15 down to 0.22 at week 22)
# while the buyer's `nowWeight` is FLAT from week 15 — the contention ramp completes there
# and nothing pushes afterwards. Measured over six seasons, the price actually PAID fell
# as the deadline approached: median bid-to-ask 3.17 in weeks 15-17 against 2.12 in weeks
# 19-21. A club making a playoff push got its best bargains on the last day, which is the
# reverse of every real deadline.
#
# Both sides are under the same force and it should act on both: the seller's asset is
# expiring, and so is the BUYER'S OPPORTUNITY. Before the deadline a contender can decline
# and wait for a better listing; at week 21 this is the last one there will be, so the
# option it is giving up by refusing is worth less and less. That is what makes a deadline
# deal expensive in reality, and it is the missing half of the model.
#
# How far above a player's plain value a maximally-contending club will go on the final
# day. At 0.6 a club weighting the present 1.8x the league pays up to ~1.5x — a real
# premium, not a blank cheque.
#
# ⚠️ SCALED BY CONTENTION, so it is DESPERATION rather than a date: a club going nowhere
# has nothing to push for and pays exactly what the player is worth, on the deadline as on
# any other day. And ⚠️ NOTHING in the offseason, where there is no closing window at all.
TRADE_DEADLINE_PREMIUM = 0.6

# ---- Clubs trade for what they NEED, not just for the biggest number ----
# ⚠️ `playerRating` IS LITERALLY `(offensiveRating + defensiveRating) / 2`, so the two
# halves are averaged away before the market ever sees them and a club with a defensive
# hole gets no signal at all. Every player in the league is the same KIND of asset to
# every club, which is why the market reads as "buy the best number available" rather than
# as a front office addressing a weakness.
#
# The tilt is how far a club's defense lags its offense RELATIVE TO THE LEAGUE, so it says
# "weak here compared to everyone else" rather than "weak in absolute terms" — a club that
# is simply bad at both has no particular need and should just take talent.
#
# ⚠️ IT MUST BE NEUTRAL FOR A BALANCED CLUB. At tilt 0 a player is worth exactly his
# `playerRating`, so this only ever redistributes value between clubs with genuine
# imbalances and never inflates the whole market.
TRADE_NEED_SENSITIVITY = 2.5

# How far the tilt can move a player's effective rating, at maximum need. Half the gap
# between his two halves: a player 20 points better defensively than offensively is worth
# up to 10 points more to a club that badly needs defense, and 10 less to one that does not.
TRADE_NEED_MAX_TILT = 1.0

# ---- A coach's offense/defense preference (docs/TEAM_PLAN.md) ----
# Owner, 2026-11-06: "coaches should have a preference, are they a defensive minded team,
# offensive, or both?" Read off the attributes every coach already has: defensiveMind minus
# offensiveMind over FO_SIDE_COACH_SPAN (the full 60-100 attribute range) is the lean, -1
# offense to +1 defense, and FO_SIDE_COACH_WEIGHT is how much of the side tilt it can supply
# (`FrontOfficeBrain.sideTilt`, added to the team's own need, `sideNeedTilt`). At 0.5 the
# most one-sided coach moves a player's read by a quarter of the gap between his offense
# and defense; a coach with equal minds is neutral.
FO_SIDE_COACH_SPAN = 40.0
FO_SIDE_COACH_WEIGHT = 0.5
# A team planning a later offseason (docs/TEAM_PLAN.md) cannot count on another team's
# player reaching free agency if he is rated at least this (the 4-star line) and not past
# his longevity: his team is likely to re-sign him (owner, 2026-11-06). A deal ending after
# next season is decided by the GM's own re-sign read instead (`walkYearResignIntent`).
FO_MARKET_KEEP_RATING = 84
# The team plan's commitments (docs/TEAM_PLAN.md, stage 3): when the re-sign step lets a
# starter walk because a prospect (or a top-pick rookie) will take over, the FA draft and
# the washout last look honor it. Saved as {"season": N, "teams": {teamId: {playerId:
# positionValue}}} so a restart between step 3 and the FA draft keeps it. Season-scoped:
# `clear_db` deletes it.
PROSPECT_COMMITMENTS_SETTING = 'prospect_commitments'

# ---- The core a club builds around is NOT a trade asset ----
# ⚠️ BEING HIGHLY RATED IS NOT THE SAME AS BEING AVAILABLE (owner, 2026-09-15: "teams
# should also be identifying star players to build around and not consider every highly
# rated player as a trade asset"). Every trigger priced a star as an asset with a big
# number on it, so a club's best man went on the block whenever the arithmetic said the
# return cleared — which is how a rebuilder ends up selling the one player its rebuild is
# supposed to be for.
#
# How many players a club treats as untouchable. Two, against a six-slot roster: enough to
# be a core, small enough that the other two thirds of the roster is still a market.
TRADE_CORE_SIZE = 2

# ⚠️ AND A CORE PLAYER HAS TO ACTUALLY BE A STAR, or "the best two players on a 2-14 club"
# become untouchable and the worst clubs stop trading altogether — the exact opposite of
# what a rebuild does. Keyed to the game's own notion of one: 4-star (TierA, 84+) or
# better.
TRADE_CORE_MIN_RATING = 84.0

# ⚠️ A DECLINING STAR IS A LEGITIMATE ASSET, AND EXEMPTING HIM WOULD BE THE WORSE ERROR.
# Selling high on a fading veteran is one of the few genuinely smart things a front office
# can do, and the arc is already classified (`frontOfficeBrain.classifyArc`). The core is
# who you build around; a player on the way down is not that, however good he still looks.
TRADE_CORE_EXCLUDES_DECLINING = True

# ---- The ask decays toward the floor ----
# Hold out early, take what you can get late. Both ends decay together, so a late seller
# is never squeezed into a giveaway.
#   week      1     10     15     20     22
#   reserve  100%   67%    48%    30%    22%
TRADE_RESERVE_DECAY_FLOOR = 0.20

# ---- The four modifiers — all a PRICE, never a VETO ----
# Matching how `sentimentTilt` is described everywhere else in the front office: it tips
# close calls, it never dictates.

# ⚠️ A DIVISION RIVAL IS FACED FOUR TIMES AS OFTEN AS ANYBODY ELSE, and the ratio is the
# premium rather than a chosen number: 12 division games across 3 rivals is 4 apiece,
# while the other 12 league games spread over 12 clubs and the 4 interleague over 4. They
# are also the only clubs that can take a DIVISION TITLE, which at 8 divisions is what
# most of the league is playing for.
#
# ⚠️ SCALED BY THE RIVAL'S THREAT, NOT FLAT. Selling a rental to a 3-9 rival costs
# nothing; selling to the club you are chasing is self-harm.
TRADE_DIVISION_PREMIUM = 0.35       # at a rival of average contention
TRADE_LEAGUE_PREMIUM = 0.09         # same league, other division: 1 game a season
# (cross-league is 1 game and no shared title — no premium at all)

# ---- Rate limits ----
# ⚠️ THE MARKET IS SUPPLY-CONSTRAINED, SO THESE ARE A SAFETY RAIL RATHER THAN A BALANCE
# LEVER. Counted on the live league the triggers produce ~14 expiring-surplus listings
# across 8 non-contending clubs and ~18 locker-room listings across 15 clubs, against 16
# buyers — and each listing sells ONCE. The ceiling is departing players, not appetite.
# So: ship with the weekly limits and NO per-season cap, then count. A per-season cap
# constrains something that is not currently the binding constraint, and guessing its
# value before a season has run is how it ends up wrong.
TRADE_LISTINGS_PER_TEAM = 1         # else every congested club posts three in week 1
TRADE_BIDS_PER_TEAM_PER_WEEK = 1    # stops a contender hoovering the block in one pass
TRADE_CANDIDATES_PER_LISTING = 4    # approach the best few, not all 31

# ---- The blockbuster: a buyer kicking the tires, in the offseason only ----
# ⚠️ EVERY TRIGGER ABOVE IS SELLER-INITIATED, so a star under contract was unreachable
# from BOTH ends: his club had no reason to post him, and no buyer could ask. Measured
# over six seasons, all 44 in-season buyers were already contenders (win% .611 to .867,
# median .733), 37 of their 44 acquisitions had exactly one season left, and not one club
# below the playoff line bought anything mid-season. A middling club trying to get over
# the hump had no path at all.
#
# ⚠️ OFFSEASON ONLY (owner, 2026-09-15: "it makes sense that these trades would only
# happen in the offseason. but its definitely buyer initiated. a team would 'kick the
# tires' on players theyre interested in"). In-season the market stays what it is — a
# contender buying the present from clubs that cannot keep it.
TRADE_INQUIRY_ENABLED = True
TRADE_INQUIRIES_PER_TEAM = 2        # kick a couple of tires, not all 31

# ⚠️ THE BUYER MUST HAVE BEEN CLOSE, or this is not "over the hump" — it is a bad club
# mortgaging a future it needs. Missed the playoffs, and within this much win% of the
# worst club that made them.
#
# ⚠️ MEASURED AT 0.18 THIS ADMITTED 9-19 CLUBS, because with 16 of 32 qualifying the cut
# sits near .500 and five games is 0.179 of win% — so the band's whole width was spent on
# teams nobody would call middling. The blockbusters it produced were all bought by clubs
# five games adrift. At 0.09 the buyer is within about two and a half games of the field,
# which is a club one player short rather than one rebuild short.
TRADE_HUMP_BAND = 0.09              # ~2.5 games over a 28-game season

# ⚠️ AN UNSOLICITED APPROACH COSTS MORE THAN A LISTING, and that is the whole difference
# between the two paths. A club that posted a player has decided to move him; a club
# answering the phone has decided nothing and is under no pressure, so it quotes over the
# odds. ⚠️ THIS MUST LIFT THE FLOOR, NOT ONLY THE ASK — `settle` clears at the floor, so a
# premium on the ask alone is decoration.
TRADE_INQUIRY_PREMIUM = 1.35

# ⚠️ A CORE PLAYER CAN BE PRISED AWAY, AND HAS TO BE, OR THERE IS NO BLOCKBUSTER. The core
# rule stops a club SHOPPING its franchise player; it was never meant to make him
# non-existent to the rest of the league, and the players worth a blockbuster are exactly
# the ones it covers. So he has a price, and it is a punishing one — on top of the
# unsolicited premium, so prising a core player runs ~3x a normal ask.
TRADE_CORE_PREMIUM = 1.25

# ⚠️ AND THE BUYER HAS TO BE WILLING TO OVERPAY, OR THE TWO RANGES NEVER OVERLAP AND NO
# INQUIRY CAN CLEAR AT ANY PIECE CAP. `_assemble` refuses once the bundle costs the buyer
# more than the player is worth TO IT, so the buyer's ceiling is exactly 1.0x linear value
# while the seller is quoting 1.35x — the premium was unpayable by construction, and the
# first two attempts at this (retargeting the hole, then raising the piece cap) each moved
# the measured rate between 0 and 1 trade in six seasons because neither touched the
# arithmetic.
#
# ⚠️ THE OVERPAY BELONGS ON THE BUYER, NOT AS A DISCOUNT ON THE SELLER. A franchise player
# costs a franchise price and that valuation is correct; what a linear model cannot express
# is why a club on the cusp wants him MORE than his parts are worth — the marginal win
# converts a near-miss into a berth, which is what "getting over the hump" actually means.
# `deadlineUrgency` is this same term in-season and returns parity in the offseason, which
# is precisely the window this path runs in.
TRADE_HUMP_APPETITE = 1.70

# ⚠️ AND THE SEASON NEEDS ITS OWN, because an unsolicited quote is unpayable without one.
# Owner, 2026-09-16: "in season trades should also be buyers kicking the tires on seller
# teams, not just sellers posting players they want to sell." A contender approaching a
# club that is going nowhere pays above the player's linear worth for the same reason a
# hump club does — the man converts a contending season into a deeper run — but LESS than
# a hump club, because the marginal win is worth most exactly at the cut line.
#
# ⚠️ `deadlineUrgency` CANNOT DO THIS JOB and it is worth recording why: it scales the bar
# AND the ceiling together, so it changes the SIZE of the package and never whether the
# buyer clears at all. It also peaks at 1.36 (week 22, a strong contender), which would put
# in-season inquiries at "the final week, sometimes" rather than a market.
TRADE_INQUIRY_APPETITE = 1.50

# ---- Trading UP the draft ----
# ⚠️ A PICK COULD ONLY EVER BE CHANGE, NEVER THE THING BEING BOUGHT. A `Listing` was always
# a player, so there was no pick-for-pick trade in the system at all and the classic
# draft-day move could not be expressed. Measured over 8 seasons before this: of 86 picks
# that changed hands, **one** was a top-8 and 66% sat in the 17-24 band — because picks flow
# FROM buyers, buyers are contenders (median win% .641), and a contender's own pick lands
# late. The valuable picks belong to the clubs that never pay with them.
#
# ⚠️ AND THE PRICES ALREADY MAKE THE TRADE WORK. Slot 1 is worth 55.0 against slot 4's 40.2,
# so moving down three spots costs 14.8 — while a 78-rated starter on two years is worth
# 15.8. "Drop a few spots and take a real player" is close to break-even with a slight edge
# to the club moving down, which is exactly why both sides do it in real drafts.
#
# ⚠️ OFFSEASON ONLY, because a pick's SLOT is only known once the season has finished, and
# because the buyer is shopping for an upgrade (owner, 2026-09-16: "offseason is buyers
# looking for ways to upgrade, which can include jumping up in the draft").
# ---- Where a club is in its contention cycle ----
# ⚠️ THE MARKET READ THIS SEASON'S RECORD AND NOTHING ELSE, so a club's window was invisible
# to it. `_computeContention`, `isContending`, `nowWeight`/`laterWeight` and `isOverTheHump`
# all key off wins and losses, and the only career arc in the system is per-PLAYER
# (`frontOfficeBrain.classifyArc`) with nothing aggregating it.
#
# ⚠️ MEASURED OVER 224 CLUB-SEASONS (seasons 8+ of a 14-season run): **corr(win%,
# regressing share) = +0.000**. The record carries literally zero information about where a
# club is in its cycle. The pair that makes the case: Caddies at **.750 with 0% of their
# weighted starters in decline**, and Cranes at **.893 with 60%** — the best team in the
# league, two-thirds of it fading, priced identically to a young one.
#
# ⚠️ AND THE POPULATION ONLY EXISTS AFTER SEASON 6 (owner, 2026-09-16: "you'd need to let
# the sim run for 10+ seasons to see it, thats when players start retiring, so there's a mix
# of old vets and rookies"). Measured: 0% regressing through season 5, 8% at season 6,
# settling at ~20% from season 10. A six-season sample says this feature is inert; it is not,
# it is just younger than the question.
TRADE_WINDOW_ENABLED = True

# Position-weighted share of the starting six, so a fading quarterback counts for more than
# a fading kicker. Bands chosen off the measured spread (median 17%, max 68%).
# ⚠️ SIZED SO ONE FADING QUARTERBACK CLOSES A WINDOW AND ONE FADING KICKER DOES NOT, which
# is the whole reason it is position-weighted. Against a starting six weighing 4.17, one
# fading man is: QB 24%, RB 19%, WR 17%, TE 14%, K 8%. At 0.30 nothing short of two starters
# qualified and an aging franchise quarterback — the textbook closing window — read as wide
# open. The measured median regressing share is 17%, so this sits just above it.
# ⚠️ RE-SIZED 0.22 -> 0.20 WITH THE 2026-11-24 POSITION_VALUE RE-PRICE: the six now weigh
# 4.69 and one fading man is RB 21.3%, WR 20.3%, QB 16.0%, TE 15.8%, K 6.4%, so at 0.22 no
# single fading starter could close a window. Same intent: one fading player at the most
# valuable position closes it, a fading kicker does not (and now neither does a QB alone).
TRADE_WINDOW_DECLINE_HIGH = 0.20
# ⚠️ A MAJORITY STILL RISING (2026-11-02; was 0.70). The old bar was set off a spread measured
# while `classifyArc` called every past-peak player with headroom "developing"; with the label
# meaning "still rising" no non-contender on the season-11 prod snapshot reached 0.70 (max
# 0.68), so the window could never open. 'Opening' is a team most of whose weighted starters
# are still climbing.
TRADE_WINDOW_ASCENT_HIGH = 0.50

# ⚠️ IT MOVES `nowWeight`, WHICH IS THE ONE DIAL THE WHOLE MARKET ALREADY TURNS ON. A
# closing contender pays up because next season is worse — the alternative to winning now is
# not winning later, it is not winning. A club whose window has not opened does the reverse.
TRADE_WINDOW_NOW_CLOSING = 1.25
TRADE_WINDOW_NOW_OPENING = 0.80

TRADE_PICK_SWAP_ENABLED = True

# How much better the target pick must be, as a share of the buyer's own best, before it is
# worth a phone call. Below this the two slots are interchangeable and the move is churn.
# Half-width, in rating points, of the blend either side of each rookie-term threshold.
# ⚠️ For PICKS only — see `trading.expectedRookieTerm`. A real player's contract is a whole
# number of years and keeps the step.
ROOKIE_TERM_BLEND = 5.0
TRADE_PICK_SWAP_MIN_GAIN = 1.6
# ⚠️ AND AN ABSOLUTE FLOOR, BECAUSE A RATIO CANNOT SAY "MEANINGFUL" (owner: a team going
# "from 14 to 20 or something like that" is churn). A relative bar asks whether the new slot
# is 1.6x the old one, which mid-board is a handful of places and about four ceiling points
# on a prospect who may never be promoted at all — measured, moving 20 -> 14 clears 1.6x
# exactly. The floor says the jump has to be worth something in its own right, which is what
# separates a trade-up from shuffling.
TRADE_PICK_SWAP_MIN_ABS = 8.0

# ⚠️ A TOP PICK IS A CENTERPIECE AND IS PRICED LIKE ONE. Slots 1-3 carry an extra premium on
# top of the unsolicited one — a club does not give up the first selection in the draft at
# the going rate (owner: "a pick in the 1-3 zone would be considered a centerpiece just
# because of what kind of player comes with a pick that high").
# ⚠️ AND IT MUST STAY UNDER THE BUYER'S APPETITE OR THE FEATURE CANNOT FIRE AT ALL. At 1.30
# the top-3 quote came to 1.35 x 1.30 = 1.755 against a ceiling of 1.70, so the only picks
# the feature exists for were the ones it could never move — the same arithmetic that
# defeated the blockbuster twice, for the third time. `test_pick_swap.py` pins the
# relationship rather than the number.
TRADE_PICK_PREMIUM_TOP = 1.20
TRADE_PICK_PREMIUM_TOP_SLOTS = 3
# ⚠️ A HEADLINE PICK — one of the top `TRADE_HEADLINE_PICK_SLOTS` in the upcoming draft
# where the prospect the holder expects to land there projects as a 5-star (believed
# ceiling at least `TRADE_HEADLINE_PICK_CEILING`, the 5-star line) — is protected three
# ways (owner, 2026-10-01). It keys on the PLAYER, not the slot number: "if its a weak
# draft class then it could still be possible" to move one for a package, and then it
# trades like any other pick.
#   1. it is never offered as a piece inside a bundle for something else
#      (`_tradeableAssets`); it can still be bought on purpose with a move-up;
#   2. the seller counts the payment for it QUALITY FIRST — best piece in full, each
#      further piece `TRADE_TOP_PICK_PIECE_DECAY` of the one before ("a 'first' means
#      nothing because there's only one round"). Simulated before: Beans traded #2, a
#      99-ceiling QB on the board, for #9 plus two future firsts and two prospects;
#   3. the payment must include an established STAR ("a 4-5 star rated roster player in
#      their prime"): rated at least `TRADE_TOP_PICK_STAR_RATING` (the 4-star line), on
#      the PRIME arc, with `TRADE_TOP_PICK_STAR_MIN_TERM` seasons of contract.
# Future-draft picks are unaffected: their class does not exist yet.
TRADE_HEADLINE_PICK_SLOTS = 5
# ⚠️ THE TOP THREE ARE HEADLINE PICKS IN ANY CLASS (owner, 2026-11-04: "a trade for a top 3
# pick must have a return that guarantees a 4-5 star impact player, not just a bunch of
# middle picks and average prospects that equal a star player in total value"). This
# overrides the 2026-10-01 weak-class exception for slots 1-3; slots 4 to
# TRADE_HEADLINE_PICK_SLOTS stay headline only when the class projects a 5-star there.
TRADE_HEADLINE_PICK_ALWAYS_SLOTS = 3
TRADE_HEADLINE_PICK_CEILING = 92
TRADE_TOP_PICK_PIECE_DECAY = 0.5
TRADE_TOP_PICK_STAR_RATING = 84
TRADE_TOP_PICK_STAR_MIN_TERM = 2
# ⚠️ A RISING STAR IS PAID FOR THE SAME WAY (owner, 2026-10-02). A developing player whose
# projected mature rating reaches the 4-star line is bought with QUALITY, not volume: the
# seller counts the package best piece first, each further piece worth
# `TRADE_TOP_PICK_PIECE_DECAY` of the one before. Replayed on the prod copy, Norman
# Slithers (74 today, expected 88) went for a 71-rated veteran plus two late future firsts
# even after projection pricing doubled his ask.
TRADE_RISING_STAR_RATING = 84
# ⚠️ STACKED PICKS DO NOT ADD UP (owner, 2026-10-02: "having multiple of them doesnt move
# the needle much"). In every package the seller counts the PICKS best first, each further
# pick worth `TRADE_TOP_PICK_PIECE_DECAY` of the one before; players and prospects count in
# full (headline picks and rising stars already count everything quality-first). A club has
# six roster spots and a capped pipeline, so a third late first adds almost nothing.
TRADE_PICK_STACKING_DECAY_ENABLED = True

# So an ordinary star (1.35) clears comfortably, and a CORE player (1.35 x 1.25 = 1.69)
# sits a whisker under the ceiling — he moves only when the buyer's own scout rates him
# above the league's read and its incumbent is genuinely poor. A club's franchise player
# changing hands should need someone to be convinced, not just solvent.

# ⚠️ AND THE BUYER MUST ACTUALLY BE FIXING SOMETHING. Without a real gap over the
# incumbent every club inquires about every star every offseason, which is a carousel
# rather than a blockbuster.
TRADE_INQUIRY_MIN_UPGRADE = 5.0     # rating points over the man he would replace

# ⚠️ A BLOCKBUSTER IS ALLOWED TO BE A PARAGRAPH. `TRADE_MAX_PIECES` is 3 so an ordinary
# trade reads as a sentence, which is right for a walk-year rental and wrong for the one
# trade type that is SUPPOSED to be a haul. Measured at three pieces, the typical inquiry
# bundle reached only **0.78 of the bar** — so the piece cap, not the premium, was what
# refused nearly every call, and lowering the price would have been the wrong fix to a
# problem the price was not causing.
TRADE_INQUIRY_MAX_PIECES = 5

# ---- A club addresses its biggest problems, not whatever is on the block ----
# ⚠️ `positionWeight` MULTIPLIES BOTH THE ASK AND THE BUYER'S WORTH, SO IT DIVIDES OUT OF
# THE COMPARISON ENTIRELY — position value sets a trade's PRICE and had no effect at all on
# WHETHER it happened. The same cancellation `nowWeight` had, one level up. Measured over
# six seasons: kickers were 17% of all trades against 17% of the league's starters, i.e.
# they traded at their HEADCOUNT while being worth 0.35 of a quarterback, and quarterbacks
# were 1%. The market traded what was CHEAP rather than what mattered.
#
# ⚠️ A FLAT VALUE FLOOR DOES NOT FIX IT — tried and measured. The kicker trades that clear
# have genuinely large upgrades (a 96 replacing a 70), so a floor removes marginal trades
# at every position and leaves kickers alone: at a floor of 15 their share ROSE to 16%.
#
# ⚠️ NOR DOES GIVING THE BUYER THE FREE-AGENT ALTERNATIVE, which is the principled mirror
# of `_backfillRating` and was also tried. The supply floor tops every position up equally,
# so the pool is uniform (best free agent 79-86 at all five positions) and the alternative
# suppresses every position alike: trades 71 -> 59, kickers 12 -> 12, and it took the
# blockbuster path to zero.
#
# What a front office actually does is spend its attention and its picks on the problems
# that cost it the most, and a kicker deficit is worth 0.35 of the same deficit at
# quarterback. So a club bids only on positions among its biggest gaps against the league.
# Three of five: wide enough that a club is not locked to one hole all season, narrow
# enough that the least important position has to genuinely matter to make the list.
TRADE_BUYER_NEEDS = 3

# ---- A club will not spend assets at every position ----
# ⚠️ THIS IS A FRONT-OFFICE CONVENTION, NOT A VALUATION, AND IT IS DELIBERATELY EXPLICIT.
# Owner, 2026-09-15: "I dont think teams should be trying to trade for kickers that often
# in the first place." Three mechanisms were tried first and none of them works, for a
# reason worth recording:
#
#   * `positionWeight` MULTIPLIES THE ASK AND THE BUYER'S WORTH ALIKE, so it divides out of
#     every comparison — position value sets a trade's PRICE and had no effect at all on
#     whether it happened. Measured over six seasons, kickers were 17% of trades against
#     17% of the league's starters, i.e. they traded at their headcount; quarterbacks 1%.
#   * NEEDS-RANKING does not separate them. `_positionalGaps` weights the deficit linearly,
#     so a 14-point kicker gap (x0.35 = 4.9) genuinely ties an 8-point tight end gap
#     (x0.60 = 4.8). At three needs kickers were still 16% of trades, at two needs 14%, and
#     every blockbuster in both arms was a kicker.
#   * A MAGNITUDE BAR cannot either, because the sizes really are the same: the measured
#     blockbusters came out at 21.6 (a 92 TE), 21.0 (a 90 K) and 20.2 (a 94 WR). A bar that
#     excludes the kicker excludes the other two.
#
# ⚠️ AND THE SIM'S OWN NUMBERS SIDE WITH THE MARKET, WHICH IS WHY NOTHING EMERGENT WORKED.
# `FLOOS_POS_FORCE` measures a better kicker at **+0.87 wins** against a quarterback's
# +1.70 — about 51%, while `POSITION_VALUE` already prices him at 0.35. Under this
# simulation a good kicker genuinely is worth trading for. That real football says
# otherwise is a design call about how the league should FEEL, so it is written here as
# one rather than disguised as a derivation.
#
# ⚠️ IT SCALES THE BUYER'S WILLINGNESS ONLY. A kicker's VALUE is untouched everywhere it
# matters — cards, draft boards, re-sign decisions, the cut fee — because he is worth what
# he is worth; clubs simply do not spend picks there.
TRADE_POSITION_APPETITE = {'QB': 1.0, 'RB': 1.0, 'WR': 1.0, 'TE': 1.0, 'K': 0.35}

# ⚠️ BUT A CLUB WHOSE KICKER IS ACTUALLY BLOWING GAMES SHOULD GO AND GET ONE (owner,
# 2026-09-15: "if a team actually needs a K (their own K is underperforming, has blown
# games) then it makes sense to look for one at the trade deadline. I just dont think it
# makes sense for teams to unload mulitple assets for one in the offseason"). That is two
# rules, not one, and they pull in opposite directions:
#
#   IN-SEASON the low appetite is LIFTED when the incumbent is genuinely missing kicks —
#   read off what he has actually done this season, not his rating. A kicker can rate 82
#   and be 9 for 17; the rating gap `_positionalGaps` measures cannot see that, and
#   "has blown games" is precisely a performance claim.
#
#   IN THE OFFSEASON nothing is lifted and the bundle is capped at a single piece. There
#   are no blown kicks to react to yet, and the objection is specifically to a club
#   unloading several assets for one.
#
# League FG% runs ~80% (see the field-goal entry), so a kicker under 70 has cost his club
# real games rather than been unlucky once.
TRADE_KICKER_CRISIS_FG_PCT = 70.0
TRADE_KICKER_CRISIS_MIN_ATT = 10    # enough kicks that it is a record, not a bad afternoon

# ⚠️ AND IN THE OFFSEASON A LOW-APPETITE POSITION COSTS ONE PIECE, FULL STOP. Not a
# discount — a hard cap, because the complaint is about the SHAPE of the deal ("unload
# multiple assets") rather than its price, and a price rule can always be cleared by a
# club that wants him enough.
TRADE_LOW_APPETITE_MAX_PIECES = 1

# ---- A forfeited draft slot is paid out, not simply lost ----
# ⚠️ NO NEW EXCHANGE RATE. `cutFeeFor` already converts "seasons of control x surplus over
# replacement" into Floobits at `CUT_FEE_RATE`, and that is the same quantity `playerValue`
# is built from — so a slot can be paid at the rate the league already uses for destroying
# control, with nothing invented.
#
# ⚠️ PRICED ON WHO IS ACTUALLY LEFT, NOT ON THE SLOT NUMBER — the same correction the buyer
# needed. A forfeit only happens late, where `pickSlotSkill` expects a replacement-level
# player and would pay **0F at slot 30**, making the compensation cosmetic exactly where it
# is owed. The board empties unevenly and the man still sitting there is what the slot was
# actually worth.
#
# ⚠️ THE FAUCET IS NEGLIGIBLE AND THAT IS WHAT MAKES THIS SAFE. Measured over twelve
# seasons, FOUR slots went unsold league-wide — so even a generous payment is on the order
# of **4F per club-season** against a production median Treasury of 1,896F. There is also
# no exploit: forfeiting pays LESS than trading the slot, and a club cannot engineer one
# anyway (it would have to be full at exactly the positions the board still holds, which
# depends on picks other clubs have not made yet).
FORFEIT_PAYOUT_ENABLED = True
FORFEIT_PAYOUT_RATE = 0.5           # share of the sale it did not get; must stay < 1.0
TRADE_MAX_PIECES = 3                # a trade should read as a sentence

# ---- Rookie picks ----
# Expected true skill of the player taken at each slot (order statistics of 32 draws from
# the live generation constants, 4,000 classes):
#   pick     1     3     8    12    16    24    32
#   skill  98.6  92.0  85.2  81.6  78.4  71.8  57.2
# Pick 1 is a future superstar, pick 16 league-average, pick 32 a token. That steepness
# is what makes an early pick a real asset and gives the market denominations to settle a
# gap with.
TRADE_PICK_HORIZON_SEASONS = 2      # how far out a pick may be traded

# What a pick in each slot band typically becomes, shown to fans on trade votes (owner,
# 2026-11-04: fans could not tell what a traded pick was worth). Rows are
# ((first, last), median best rating, share reaching 3 stars, share reaching 4 stars): the
# best rating a drafted player reaches within five seasons. MEASURED on the CURRENT prospect
# model, not the league's own drafts, which ran under the old one (owner): 200 generated
# 48-player classes, drafted 32 deep off an average scout's board (vision 0.5; the league
# averages ~0.6) and developed in the league's average environment (coach development 83,
# Training Facility level 3; prod season 11: 82.8 and 2.9). ⚠️ It drafts on rating alone,
# so it ignores position value and need, and it reads the best rating reached rather than a
# roster spot. Re-measure whenever prospect generation, development or the class size moves:
#   .venv/bin/python prospect_redraft_check.py --classes 100 --quick --by-slot --seed 1
# The public consensus projection of the prospect at each slot (index 0 = pick 1), averaged
# over generated 48-player classes, for a trade vote's star column on a pick whose class does
# not exist yet. ⚠️ THE SAME MEASURE AS AN UPCOMING PICK'S STARS (the real class prospect's
# consensus projection), so a future pick and this year's pick at one slot read alike;
# PICK_OUTCOME_BY_SLOT's best-rating-reached runs a few points higher and would make every
# future pick look better than the current draft (owner review, 2026-11-04). Re-measure with:
#   .venv/bin/python prospect_redraft_check.py --consensus-by-slot --classes 200 --seed 1
PICK_CONSENSUS_BY_SLOT = (93, 90, 89, 88, 87, 86, 85, 84, 84, 83, 83, 82, 82, 81, 81, 80,
                          80, 79, 79, 78, 78, 77, 77, 77, 76, 76, 75, 75, 75, 74, 74, 73)

# ⚠️ WHAT THE MARKET PRICES A PICK IN A FUTURE DRAFT ON (`trading.pickSlotSkill`, owner
# 2026-11-04): the ceiling an average GM reads at each class rank (index 0 = pick 1), the
# same read the draft board and an upcoming pick's price use (`_ceilingRating`: the
# projection's ceiling at the GM's vision plus its standing scouting error). It replaced
# an order-statistic formula fitted to the OLD model (32-player classes, no hidden talent),
# which put pick 24 at 72 and pick 32 at 57 against 80 and 76 here, so the market priced a
# future late pick at about nothing while the same slot in the upcoming draft was worth a
# real prospect. Measured at the league's average vision (0.62); 0.45 and 0.85 move it by
# under a point. Re-measure whenever prospect generation, scouting or the class size moves:
#   .venv/bin/python prospect_redraft_check.py --ceiling-by-slot 0.62 --classes 200 --seed 1
PICK_CEILING_BY_SLOT = (95.1, 92.9, 91.5, 90.4, 89.5, 88.8, 88.1, 87.4, 86.8, 86.2, 85.7,
                        85.2, 84.6, 84.1, 83.7, 83.2, 82.7, 82.3, 81.9, 81.5, 81.0, 80.5,
                        80.1, 79.7, 79.2, 78.8, 78.4, 78.0, 77.5, 77.1, 76.6, 76.2)

PICK_OUTCOME_BY_SLOT = (
    ((1, 3), 92, 1.00, 0.99),
    ((4, 8), 87, 1.00, 0.85),
    ((9, 16), 84, 0.98, 0.51),
    ((17, 24), 80, 0.86, 0.13),
    ((25, 32), 76, 0.57, 0.03),
)

# ⚠️ NOBODY USED TO WATCH THE CUPBOARD (owner, 2026-11-03: "there should be some decisions to
# rebuild pick supply"). A team is SHORT when it holds no pick in any of the next
# TRADE_PICK_SHORT_DRAFTS drafts (the drafts still to be held, so after the draft has run the
# window starts next season). A short team lists a player it does not need for a return
# that must include one (`pick_restock`; a contender only in the offseason).
# ⚠️ THE PREMIUM A SHORT TEAM PUT ON A PICK IT WAS OFFERED (`TRADE_PICK_SCARCITY_PREMIUM`,
# 1.5x) IS REMOVED (owner, 2026-11-04): once no trade may take a team's last window pick
# (below), it could only act on a cupboard emptied before that rule.
TRADE_PICK_SHORT_DRAFTS = 2
TRADE_PICK_RESTOCK_ENABLED = True   # read lazily, so a harness can switch it off
# ⚠️ AND NO TRADE MAY TAKE A TEAM'S LAST PICK IN THOSE DRAFTS (owner, 2026-11-04): a
# bundle skips it (`TradeMarket._assemble`), a restock payment and the draft-day slot sale
# (`playerManager.findPickBuyer`) need a second one. Pricing the emptied cupboard instead
# changed nothing measurable, so it was replaced by this rule.

# ⚠️ A FUTURE PICK IS DISCOUNTED BY SLOT, NOT FLAT, and the measurement says why. Variance
# by slot over 6,000 simulated classes, as a fraction of the surplus that slot delivers:
#   pick      1     3     5    16    24     32
#   sd/surp  0.15  0.13  0.13  0.19  0.49  50.3
# A top-5 pick's class-to-class variation is a small fraction of what it delivers — the
# worst class in 6,000 still gave pick 1 an 86. A late pick's variation is comparable to
# its ENTIRE value. So not knowing the class costs a late pick most and a top pick least.
#
# ⚠️ And the discount is for TIME AND RISK, NOT EXPECTATION: every class is drawn from the
# same distribution, so a future pick's expected class is identical to this year's. What
# is worse is that it pays later and it pays less predictably.
TRADE_FUTURE_PICK_DISCOUNT_TOP = 0.95      # near-nil in the top 5
TRADE_FUTURE_PICK_DISCOUNT_LATE = 0.55     # steep in the back half

# ⚠️ A FUTURE PICK'S SLOT IS NOT KNOWN, and reading it off TODAY'S table is what made a
# contender's own picks worthless. The draft order is derived from the current standings;
# applied to a pick two seasons out it priced an 11-4 club's own first-rounders as slot
# 30 — below replacement level, therefore worth literally nothing — so it handed over
# THREE OF THEM for a rental kicker. The plan says it plainly: with a future pick "you know
# neither your slot NOR the class."
#
# A future pick's slot is pulled toward the middle of the draft by this factor. This
# season's pick is untouched: by the time the market opens at week 15 the table is settled.
# ⚠️ MEASURED, AND APPLIED ONCE — NOT COMPOUNDED PER SEASON (2026-10-02). It was 0.45 raised
# to the number of seasons out, which held a contender's pick two drafts away at 0.20 of
# its distance from the middle. Over 8 production seasons (32 teams) the share of a club's
# draft position that carries over is 0.53 one season out and 0.44 two out: team quality
# persists, so the slot stops regressing after the first year. A club picking 24th or later
# picked a median 24th the next season (83% still 17th or later, 5% reached the top 8).
# Owner: late picks are "inevitable replacement level players".
TRADE_PICK_SLOT_REGRESSION = 0.5

# ---- A prospect's control is a DEADLINE, not a term ----
# `seasonsOfControl` measures seasons of CONTRIBUTION off `termRemaining`. A prospect has
# neither: he contributes nothing while in the pipeline, and PROSPECT_DEVELOPMENT_WINDOW
# is the number of offseasons his club has to PROMOTE HIM OR LOSE HIM.
#
#   prospect_seasons  window left  p(promoted)  value
#          0               3          0.83       52.5   fresh, full runway
#          1               2          0.70       43.9   mid-window
#          2               1          0.45       28.3   ⚠️ DISTRESSED
#
# ⚠️ A PROSPECT AT 2/3 IS A DISTRESSED ASSET — his holder must find him a slot this
# offseason or lose him for nothing, which is the walk-year squeeze one level down.
# ✅ AND THE DEADLINE TRAVELS. `prospect_seasons` moves with the player, so a buyer
# inherits the same clock: a distressed prospect is worth buying only if you have the
# slot the seller does not, which is exactly the trade that should happen — and it cannot
# be gamed by passing him around, because each pass burns the same window.
TRADE_PROSPECT_SLOT_OPENS_CHANCE = 0.45

# ---- Mid-season free-agent signing, and the roster window ----
# A club may sign a free agent to fill an EMPTY slot mid-season, which is the piece that
# makes player-for-picks available to everybody rather than only to clubs with a pipeline.
#
# ⚠️ SCOPE IS FILLING A HOLE, NOT UPGRADING. A signing is available when a roster slot is
# empty — after a trade, and nowhere else. Letting clubs sign over a filled slot would be
# a second, continuous free-agency market and would undo the position-lock logic the rest
# of the design rests on.
#
# ⚠️ THE TERM IS THIS SEASON OR ONE MORE, NEVER A FULL `_getPlayerTerm` DEAL. Anything
# longer makes hole-filling a cheap way to ACQUIRE TERM: a club could trade a player away
# in week 15 and sign a three-year replacement, converting a roster hole into an asset.
#
# ⚠️ AND THE THIN POOL IS THE REAL DETERRENT, BY DESIGN. Best available today is 68 at QB
# and 70 at WR against a league median of 79 — so what a trade COSTS depends sharply on
# position: a kicker is nearly free to move (the pool replaces him at -3) and a
# quarterback is expensive (-12). The market will move kickers and hoard quarterbacks
# without a rule saying so. Signing is what a club does when it has no prospect and no
# better option, not a strategy.
TRADE_MIDSEASON_SIGNING_TERM = 1

# ⚠️ CUT / SIGN / TRADE ARE ALL LIVE UNTIL WEEK 22, THEN ROSTERS FREEZE until the
# offseason. One window, one deadline, three verbs: a club can reshape its roster right up
# to the final game day and then must play what it has through the run-in and the
# playoffs. That the deadline is GM_ACTIVE_WEEK is convenient rather than coincidental —
# the Front Office block already opens there, so the freeze and the offseason machinery
# share a boundary.

# ---- Cores rule-change vote (docs/RULE_CHANGES_PLAN.md) ----
# A Core-driven, user-voted live rule mutation. Each game day (weeks 1/8/15/22) there's
# an escalating chance a vote fires: Aris opens a CHANGE vote, Pyre opens a REVERT vote.
# Most-voted option wins (no quorum); the winner applies immediately and lasts the rest of
# the season (`maybeResetRuleOverridesForSeason` returns the rulebook to standard when a new
# season starts). The engine (game_rules.applyRuleChange/revertRule) is safe: only
# floosball_game.py reads the mutable fields (WP/pick-em/MVP are insulated).
# ⚠️ READ IT THROUGH `ruleVotesEnabled()`, never the constant: the Admin panel's
# `rule_votes_enabled` app_setting overrides it live (owner, 2026-10-23: run the league in
# standard for a while). Criticality's per-game chaos rules do NOT read this switch.
RULE_VOTE_ENABLED = True


def ruleVotesEnabled(session=None) -> bool:
    """THE single reading of whether Cores rule-change votes run: the constant, overridden
    live by the `rule_votes_enabled` app_setting the Admin panel writes.

    Off means no new ballot opens, an open one closes with no rule change at the next
    resolve point, and the API reports no vote open. ⚠️ It does NOT touch Criticality's
    chaos rules (`ruleVoteManager.randomChaosRules`), which keep randomizing each
    Criticality game, and it does not revert rules already voted in this season (the
    rulebook returns to standard at the next season start).

    Same shape as `tradingEnabled`: an ABSENT row means "use the constant" (no row is
    seeded, so a deploy can change the default), and it fails open to the constant.
    `session` is the caller's, to avoid a second session against SQLite's write lock.
    """
    try:
        from database.models import AppSetting
        own = session is None
        if own:
            from database.connection import get_session
            session = get_session()
        try:
            row = session.query(AppSetting).filter_by(key='rule_votes_enabled').first()
            if row is None or row.value is None or row.value == '':
                return bool(RULE_VOTE_ENABLED)
            return str(row.value).lower() == 'true'
        finally:
            if own:
                session.close()
    except Exception:
        return bool(RULE_VOTE_ENABLED)
# Fire chance keyed to consecutive prior game-days THIS season that didn't fire
# (0 misses -> 25%, ramping to a guaranteed fire once three in a row have missed).
RULE_VOTE_RAMP = [0.25, 0.50, 0.75, 1.0]
RULE_VOTE_REVERT_GATE = 3          # changed-rule count that unlocks Pyre reverts (then 50/50 change/revert)
RULE_VOTE_BALLOT_SIZE = 4          # candidate rules offered per vote (plus a "None" option)
RULE_VOTE_CLOSE_LEAD_MINUTES = 15  # vote closes this many minutes before the day's first game
RULE_VOTE_SIM_AUTOPICK = False     # headless sims: random-pick a winner for engine testing (prod stays user-driven)

# The rules Aris/Pyre can vote on. Each field declares its ALTERNATE space, either:
#   "values": [...]           a discrete list of allowed alternates, or
#   "range": [lo, hi]         a numeric range (with "float": True to allow one-decimal
#                             values, e.g. a touchdown worth 6.4; otherwise whole numbers).
# A CHANGE vote proposes one specific value from that space (chosen when the vote opens,
# always different from the current value AND the default), so a rule can be changed again
# to a NEW value before it is ever reverted. A REVERT vote (Pyre) always returns a rule to
# its default. Structural rules stay integer (lists); scoring values may be float (ranges).
RULE_VOTE_CANDIDATES = {
    "downsPerSeries":             {"label": "Downs per series",              "values": [3, 5]},
    "firstDownDistance":          {"label": "Yards to a first down",         "values": [5, 8, 12, 15]},
    "touchdownPoints":            {"label": "Touchdown points",              "range": [4, 9], "float": True},
    "fieldGoalPoints":            {"label": "Field goal points",             "range": [1, 5], "float": True},
    # safetyPoints intentionally NOT votable — safeties are too infrequent for the
    # option to feel worth it (owner 2026-07-12).
    # One general dead-ball clock rule (incompletion / out of bounds / turnover). Default
    # True; the only proposable CHANGE is turning it OFF (a running clock).
    # `requiresClock` withholds the candidate under formats whose game clock doesn't
    # actually run (innings / play_limit / chess_clock — see GameFormat.consumesRealTime).
    # A running-clock rule can't mean anything when nothing is driven by the clock.
    "clockStopsOnDeadBall":       {"label": "Clock stops on dead balls", "values": [False],
                                   "requiresClock": True},
    # Display-only ENUM: how the score is shown (no engine effect). `valueLabels`
    # gives each option a clean display name for the ballot/Rulebook.
    "scoringModel":               {"label": "How the score is shown",
                                   "values": ["additive", "spread", "subtractive"],
                                   "valueLabels": {"additive": "Additive",
                                                   "spread": "Spread",
                                                   "subtractive": "Subtractive"}},
    # On/off MECHANIC toggle (the Conversion Ladder). A bool default False, so the
    # only proposable CHANGE is enabling it; disabling is a REVERT to default.
    "conversionLadderEnabled":    {"label": "Conversion Ladder",
                                   "values": [True], "valueLabels": {True: "On", False: "Off"}},
    # On/off MECHANIC toggle (Sideline Goals). Bool default False — the only proposable
    # CHANGE is enabling it; disabling is a REVERT to default.
    "sidelineGoalsEnabled":       {"label": "Sideline Goals",
                                   "values": [True], "valueLabels": {True: "On", False: "Off"}},
    # On/off MECHANIC toggle (Contested Scoring). Same shape — the only proposable
    # CHANGE is enabling it; disabling is a REVERT to default.
    "contestedScoringEnabled":    {"label": "Contested Scoring",
                                   "values": [True], "valueLabels": {True: "On", False: "Off"}},
    # PRESET candidate (the Drive Clock). Not a scalar field=value — each option is
    # a full {unit, reset, limit} bundle applied as a patch. `gate` is the on/off
    # field used to tell whether the mechanic is currently changed (for revert +
    # changed-count). A CHANGE proposes one random preset (offered only when off);
    # a REVERT resets all the preset's fields to their defaults.
    "driveClock":                 {"label": "Drive Clock", "gate": "driveClockEnabled",
                                   "presets": None},  # filled below (needs DRIVE_CLOCK_PRESETS)
    # PRESET candidate (the Game Format / win condition). One format at a time; each
    # preset is a full {gameFormat, ...config} bundle. `gate` = gameFormat (changed
    # when != 'standard'). Swap-directly: a CHANGE can propose a different format even
    # when one is already active (see ruleVoteManager). Only built formats appear.
    "gameFormat":                 {"label": "Game Format", "gate": "gameFormat",
                                   "presets": None},  # filled below (needs GAME_FORMAT_PRESETS)
}

# The score-display model (additive/spread/subtractive) is a lens over the two
# CUMULATIVE point totals — it only reads sensibly when the raw point total IS the
# meaningful score. So it's offerable on the ballot ONLY under these formats; under
# 'target'/'bust' (the number's race to X is the story) and 'frames' (the score shown
# is frames-won, not points) only additive makes sense, so the candidate is withheld
# (owner 2026-07-12). A REVERT to additive is always allowed (see ruleVoteManager).
SCORING_MODEL_FORMATS = frozenset({'standard', 'play_limit', 'chess_clock', 'innings'})

# Criticality chaos: chance a chaos game picks a non-standard game FORMAT (the format is
# chosen FIRST, then the other rules are randomized within ranges that fit it). Not 1.0
# so some chaos games stay standard-format-with-scrambled-rules.
CHAOS_FORMAT_CHANCE = 0.65

# How the non-format candidates READ on the ballot. A SCALAR shows "<short>: <proposed>"
# with a "Current: <current>" sub-line. An ON/OFF toggle shows an "<enable>" action line
# with a brief "<desc>" under it. (Formats have their own GAME_FORMAT_DESCRIPTIONS; the
# Drive Clock uses "Enable Drive Clock" + the chosen preset's label as the sub-line.)
RULE_BALLOT_META = {
    # scalars — short main-line label
    "downsPerSeries":          {"short": "Downs"},
    "firstDownDistance":       {"short": "Yards to 1st"},
    "touchdownPoints":         {"short": "Touchdown"},
    "fieldGoalPoints":         {"short": "Field goal"},
    "scoringModel":            {"short": "Score display"},
    # on/off toggles — action label + brief explanation
    "conversionLadderEnabled": {"enable": "Enable Conversion Ladder",
                                "desc": "After a touchdown, go for 3, 4, or 5 points from further out instead of the safe kick."},
    "sidelineGoalsEnabled":    {"enable": "Enable Sideline Goals",
                                "desc": "Throw at the sideline goals for a bonus point while driving down the field."},
    "contestedScoringEnabled": {"enable": "Enable Contested Scoring",
                                "desc": "A touchdown only counts if the scorer beats a defender in a one-on-one contest at the goal line."},
    "clockStopsOnDeadBall":    {"enable": "Enable Running Clock",
                                "desc": "The clock keeps running through incompletions, out of bounds, and turnovers."},
    "driveClock":              {"enable": "Enable Drive Clock"},
}

# ── Conversion Ladder (dormant mechanic — docs/CONVERSION_LADDER_PLAN.md) ──
# After a touchdown the offense picks ONE rung. The safe 1-pt kick and the 2-pt
# try always exist (from extraPointPoints / twoPointConversionPoints); the ladder
# adds higher-value tries snapped from further out (harder to convert). Each rung
# is one run/pass from its distance — "harder from further" emerges from the play
# resolution, not a dial. Off by default; switched on by a Cores vote.
# ⚠️ THE 3 IS SNAPPED FROM THE 3, NOT THE 5 (owner, 2026-10-15). From the 5 it converted
# no better than the 4 from the 10 (36.4% against 36.2%), so the 3 was a rung nobody should
# pick: the same odds for a point less. The engine's rate is nearly FLAT from 3 to 13 yards
# (36-43%, see `CONVERSION_MAKE_BY_DISTANCE`) and falls off at 14, where the try becomes a
# deep throw, so the only place the 3 sits between its neighbors is the 3-yard line: 41.7%,
# midway between the 2 (46.9%) and the 4 (36.2%). The ladder then gets harder at every rung.
CONVERSION_LADDER_RUNGS = [
    {"points": 3, "distance": 3},
    {"points": 4, "distance": 10},
    {"points": 5, "distance": 15},
]
# How often a post-touchdown try converts from each distance (yards), the coaches' read used
# by every conversion decision (`Game._estimateConversionProb`). It is the ENGINE'S OWN rate,
# measured with `conversion_rate_check.py` (200 matchups x 20 tries a yard, +/- 0.008),
# 2026-10-15. ⚠️ It replaced a fixed `0.70 - 0.028 x (yards - 2)` guess from before the
# goal-line and catch-model work, which read the two-pointer as 70% against a measured 47%,
# so every team went for two in the fourth quarter about twice as often as the odds justify
# (45% of Q4 touchdowns). ⚠️ The shape is not smooth and should not be smoothed: the try's
# play call changes tier at 3 / 8 / 13 yards (`_simulateConversionPlay`), which is where the
# steps are. Re-measure when that play call or the passing / goal-line models move.
CONVERSION_MAKE_BY_DISTANCE = {
    1: 0.514, 2: 0.469, 3: 0.417, 4: 0.375, 5: 0.364, 6: 0.431, 7: 0.383,
    8: 0.363, 9: 0.389, 10: 0.362, 11: 0.431, 12: 0.398, 13: 0.404, 14: 0.229,
    15: 0.209, 16: 0.193, 17: 0.196, 18: 0.192, 19: 0.189, 20: 0.178,
}
# "No kick" mode (gameRules.conversionKickEnabled=False): every post-TD try is a forced
# go-for-it. When NOT in a Q4 comeback, a coach reaches for the highest-value rung whose
# make estimate clears a personal floor — aggressive coaches accept lower odds (reach
# higher up the ladder), conservative coaches stick to the safe 2-pt.
CONVERSION_FORCEGO_MAKE_FLOOR = 0.72     # a neutral coach's minimum make% to reach past the 2-pt
CONVERSION_FORCEGO_AGGR_SWING = 0.30     # +/- the floor across the coach-aggressiveness range
CONVERSION_FORCEGO_JITTER = 0.08         # per-attempt randomness on the floor (variety)

# ── Darts: take the dart, or bank the points? ────────────────────────────────
# In darts a rung that lands EXACTLY on the target wins outright, so at a need of 3, 4
# or 5 the ladder offers a try that ends the game — but the rung that lands is always
# the LONGEST one still legal, so winning now is always the least likely make. The
# alternative is to take a shorter non-busting rung, bank the points, and land the
# remainder on a later drive (a field goal covers 3, a hoop covers 1).
#
# ⚠️ NEITHER LINE IS STRICTLY BETTER, which is what makes this a coach call rather than
# a rule (owner, 2026-08-26: "an aggressive coach would go for the higher score to win,
# conservative will bank easy points"). Measured at the shipped rung distances, a need of
# 5 is a 0.34 shot at winning immediately against a 0.70 shot at reaching a need of 3 —
# and a failed try costs nothing either way, since the touchdown is already banked.
#
# Same shape as the CONVERSION_FORCEGO_* floor above: the landing rung is taken when its
# make estimate clears a floor that aggressiveness lowers.
# ⚠️ RESCALED 2026-10-15 with `CONVERSION_MAKE_BY_DISTANCE`, which replaced an estimate that
# read every rung far too high (the 5 at 34% against a measured 21%). The floors keep each
# coach where they were on the ladder: a neutral coach lands the 4 most of the time and banks
# instead of trying the 5, an aggressive one tries every rung, a conservative one banks.
# They were 0.45 / 0.26 / 0.06 on the old scale.
DARTS_LAND_MAKE_FLOOR = 0.33   # a neutral coach's minimum make% to try to win it outright
DARTS_LAND_AGGR_SWING = 0.21   # +/- the floor across the coach-aggressiveness range
DARTS_LAND_JITTER     = 0.05   # per-attempt randomness on the floor (variety)
# Only defer to the coach when banking is MATERIALLY safer. Below this the landing rung
# is close enough in odds that declining a win is just leaving the game on the field.
DARTS_LAND_MIN_EDGE   = 0.06

# How boldly a TRAILING team reaches for a ladder rung (or the 2-pt) instead of the safe
# kick — the desire chart in _conversionDesire, now tuned aggressive so comebacks lean on
# the rungs. Each tier is the base go-for-it probability (before coach aggressiveness and
# the CONVERSION_GO_AGGRESSION master dial).
CONVERSION_DESIRE_TIE_OR_WIN = 0.92      # the try ties / takes the lead now; the kick leaves you behind
CONVERSION_DESIRE_SAVE_POSS  = 0.78      # the try saves a whole scoring possession vs kicking
CONVERSION_DESIRE_ONE_SCORE  = 0.50      # still a one-score game — real aggression (was a rare 0.25)
CONVERSION_DESIRE_LONGSHOT   = 0.20      # multi-score & doesn't save a possession — occasional reach (was 0)
CONVERSION_GO_AGGRESSION     = 1.3       # master multiplier on the whole chart — raise for even bolder teams
# Go-for-it is now considered in the whole SECOND HALF when trailing (was Q4 only); Q3 is
# dampened since it's earlier and a miss has more time to hurt.
CONVERSION_GO_Q3_DAMPEN      = 0.55

# ── Conversion by win value (Game._chooseConversionByValue, standard games) ────
# Per-possession outcome rates for the win model, [nothing, FG, TD, TD] — the two touchdown
# entries are summed, because the conversion after a FUTURE touchdown is chosen by the
# model itself. From the sim's own drives (~11 per team a game: ~24% end in a touchdown,
# ~12% in a made field goal). Uses the sim's REAL two-point make rate (~70%, vs the NFL's ~48%), which is
# why the chart comes out more aggressive than the NFL's (owner, 2026-09-14).
CONVERSION_DRIVE_ODDS = (0.64, 0.12, 0.22, 0.02)
CONVERSION_SECS_PER_DRIVE = 165.0     # regulation seconds per drive, both teams combined
CONVERSION_MIN_DRIVE_SECS = 15.0      # less time than this left: no opponent drive to value
CONVERSION_TRAIL_SECS_PER_DRIVE = 150.0   # a trailing team's hurry-up drive, for counting the drives it can still get
# How the coach reads the team's own defense (Game._opponentDriveOdds). The opponent's points per
# drive this game is shrunk toward the league rate by this many drives of prior: about a third
# of a team's ~11 drives, so by the fourth quarter the game's own evidence outweighs the prior
# roughly two to one.
CONVERSION_DEFENSE_PRIOR_DRIVES = 4
# Temperament: the opponent's scoring chance as the coach perceives it is scaled by
# 1 + aggressiveness lean x this, so the most conservative coach (60) rates the threat at a
# quarter of its measured size and trusts the defense to get the stop, the most aggressive
# (100) at 1.75x and goes for it now. Temperament works ONLY through this perception, so the
# defense's showing always counts: a conservative coach whose defense is being shredded still
# goes for the win, an aggressive one whose defense is pitching a shutout may take the tie.
# Owner (2026-10-15): given the tie or the win, a conservative coach goes for the tie.
CONVERSION_DEFENSE_TRUST_SWING = 0.75
CONVERSION_CHASE_WIN_BELOW = 0.10     # below this win chance a trailing team weighs edges relative to its odds
CONVERSION_VALUE_MIN_GAIN = 0.005     # win-chance edge below which the kick is automatic
CONVERSION_VALUE_BASE = 0.35          # go probability at the smallest real edge ...
CONVERSION_VALUE_GAIN_SCALE = 20.0    # ... rising 20 pts per point of win chance gained
# Quarters where the value model decides; standard games kick before that. Q4 only
# (owner, 2026-09-14): at a ~70% make rate the model would otherwise go for two on
# nearly every touchdown whenever plenty of game is left.
CONVERSION_VALUE_QUARTERS = (4,)

# ── Innings: conversion-gated continuation (docs/INNINGS_REDESIGN_PLAN.md) ──────
# In the innings format a TD whose TOP conversion (the max-value 'go' rung — the 2-pt
# when the ladder is off, the longest rung when it's on) is MADE keeps the at-bat alive
# WITHOUT consuming a try (baseball-style: scoring doesn't make an out). A kick, a lesser
# rung, or a miss all consume a try. Removes the old hard comeback ceiling; self-limiting
# because conversions miss. Master toggle for A/B validation:
INNINGS_CONTINUATION_ENABLED = True
INNINGS_MAX_CONTINUATIONS = 6            # safety cap: max free continuations per at-bat
                                         # (a freak no-miss streak can't hang the game;
                                         # rarely hit — probability ends most at-bats first)
# Innings post-TD go-for-the-top-rung eagerness (the ONLY way to continue the at-bat, so
# teams reach for it far more than in a clock game). desire = base (+trail / -lead) + aggr,
# then tempered by the top rung's make odds. Tunable against sim measurements.
INNINGS_CONVERSION_BASE_GO   = 0.55      # baseline eagerness to extend the at-bat
INNINGS_CONVERSION_TRAIL_STEP = 0.12     # + per point of deficit (trailing → chase harder)
INNINGS_CONVERSION_TRAIL_CAP  = 0.45     # cap on the trailing boost
INNINGS_CONVERSION_LEAD_STEP  = 0.12     # − per point of lead (ahead → bank the safe point,
INNINGS_CONVERSION_LEAD_CAP   = 0.55     #   don't run it up); a ~score-plus lead ≈ never gambles
INNINGS_CONVERSION_AGGR_SPAN  = 0.15     # ± across the coach-aggressiveness range
# Last try of the final at-bat: the conversion is weighed by expected OUTCOME, not by
# whether it buys another drive. Relative worth of where the try leaves you.
INNINGS_LASTCHANCE_WIN_VALUE  = 1.0      # the try takes the lead
INNINGS_LASTCHANCE_TIE_VALUE  = 0.5      # the try only ties (roughly a coin flip after)
INNINGS_LASTCHANCE_CONTINUE_BONUS = 0.15 # extra for a TYING top rung — it extends the at-bat
# Last try, already ahead, opponent still to bat: take the sure points by default. The
# spread is what separates coaches — a conservative one basically never gambles the safe
# point, an aggressive one reaches for the extra margin fairly often.
INNINGS_LASTCHANCE_LEAD_GO_BASE   = 0.10
INNINGS_LASTCHANCE_LEAD_AGGR_SPAN = 0.25

# ── Sideline Goals (dormant mechanic — docs/SIDELINE_GOALS_PLAN.md) ────────────
# Hoop shots at sideline hoops for `sidelineGoalPoints`. TWO pairs per attacking
# direction: a MIDFIELD pair (~the 50) and an END-ZONE pair (flanking the goal being
# attacked). Each pair is usable ONCE per drive (make or miss locks it). A MAKE banks
# the point + counts as a completion; a MISS is just an INCOMPLETION — both consume the
# down and the drive continues (no turnover). Difficulty EMERGES from the throw: the
# downfield distance from the ball to the near hoop, plus the QB's accuracy/arm vs
# coverage. So a point-blank shot is easy and a long one is hard.
SIDELINE_GOAL_POINTS = 1                 # default points per make (mirrors GameRules default)
# Make-probability model: base (point-blank) − distance − coverage + QB skill.
SIDELINE_GOAL_BASE_MAKE = 0.85           # point-blank make prob (neutral QB, neutral coverage)
SIDELINE_GOAL_DISTANCE_PENALTY = 0.02    # − make prob per yard of downfield distance to the hoop
SIDELINE_GOAL_ACCURACY_SPAN = 0.008      # +/- make prob per skill point off 80 (±~0.16 over the range)
SIDELINE_GOAL_PRESSURE_PENALTY = 0.15    # max make-prob reduction under elite coverage
SIDELINE_GOAL_MIN_MAKE = 0.30            # floor
SIDELINE_GOAL_MAX_MAKE = 0.92            # ceiling — never automatic
# Hoop geometry (in yardsToEndzone terms — distance to the attacking goal line).
SIDELINE_GOAL_MIDFIELD_YARD = 50         # the midfield pair sits at the 50
SIDELINE_GOAL_MIDFIELD_RANGE = 14        # midfield pair in range this many yards BEFORE the 50 only
                                         # (once the LOS is PAST midfield the hoops are behind you)
# ⚠️ EXPERIMENTAL THIRD PAIR (2026-08-18). With only the midfield (50) and end-zone (18-in)
# pairs there is a 31-yard DEAD ZONE between them, and measurement showed that is where a
# team one point short spends its time: 81% of snaps while stuck have no hoop in range at
# all. This pair sits between the two to give that stretch something to shoot at. Reached
# like the midfield pair — while APPROACHING it only, since once the ball is past, the
# hoops are behind the offense. Set `SIDELINE_GOAL_MIDRANGE_YARD = 0` to switch it off and
# get the shipped two-pair field back.
# Placement was measured over 170 games an arm against the two-pair field. At the 30 with a
# 20-yard reach it covers yte 30-50, meeting the midfield window exactly and leaving only
# yte 19-29 dead. Alternatives tried: 34/14 (covers 34-48, leaves two gaps) and 25/25
# (covers 25-49, but reaches so far back the shot is long and rarely makes).
#
# ⚠️ WHAT IT ACTUALLY BUYS IS CONVERSION, NOT SPEED. Across three seeds the time a team
# spends one or two short did NOT reliably shorten (7.4 -> 5.9, 6.0 -> 6.9, 7.4 -> 7.4
# minutes), because a third pair does not make possessions arrive faster. What it does
# reliably is end those spells in a LANDING instead of a fizzle: 68 -> 74%, 58 -> 70%,
# 62 -> 70%, and target finishes overall 67 -> 81%. Snaps-while-stuck with something to
# shoot at go 22% -> 30%. Game length is unchanged (~141 plays).
#
# The cost is a little comeback tension: the chaser closed the gap on 46% of stuck spells
# with two pairs and 40% with three.
SIDELINE_GOAL_MIDRANGE_YARD = 30         # the third pair sits at the 30
SIDELINE_GOAL_MIDRANGE_RANGE = 20        # in range this many yards BEFORE it

SIDELINE_GOAL_ENDZONE_MIN = 3            # end-zone pair reachable from the ... 3 ...
SIDELINE_GOAL_ENDZONE_RANGE = 18         # ... out to the 18 (the red zone; not from the goal line itself)
# Play-caller: attempt chance when a fresh pair is in range (a low-risk point-grab now).
SIDELINE_GOAL_ATTEMPT_INRANGE = 0.55     # base chance when in range of an unused pair (a
                                         # low-risk point — teams grab it readily when they can)
SIDELINE_GOAL_ATTEMPT_STALL_MULT = 1.4   # x when the drive is stalling (salvage a point)
SIDELINE_GOAL_ATTEMPT_AGGR_SPAN = 0.25   # + up to this for a max-aggressiveness coach
SIDELINE_GOAL_ATTEMPT_MAX = 0.90         # cap on the attempt chance
# Late-game deficit awareness: a hoop shot consumes the down with no yardage, so a MAKE
# or a MISS both push the offense to the next down. The play-caller therefore skips the
# PENULTIMATE down normally (a hoop there forces the final down regardless of the result)
# and never shoots on the FINAL down (it would forfeit the scoring play). BUT when the
# bonus point(s) are what bridge a FG/TD to a tie/lead late (see _hoopPointsNeeded), the
# offense goes out of its way to bank BOTH hoops — reliably, and (when the points are
# mandatory) even on the penultimate down / in hurry-up.
SIDELINE_GOAL_DESPERATION_SECS = 360     # "late": Q4 game clock at/under this (all of OT qualifies)
SIDELINE_GOAL_DESPERATION_CHANCE = 0.92  # attempt chance when the hoop point is needed to tie/win
# ⚠️ HOLD THE END-ZONE SHOT UNTIL IT IS MAKEABLE. That pair only gets easier as the drive
# advances (0.02 make prob per yard over an 18-yard window — 49% from the 18 against 79%
# from the 3 for a neutral QB), so firing it the moment it comes into range is dominated
# by driving one more snap. 0.60 sits at roughly the 12-13 yard line. ⚠️ It applies to the
# END-ZONE pair alone: the midfield and mid-range pairs are approach-only, so declining
# one loses it, and a 49% shot in hand beats no shot at all.
SIDELINE_GOAL_LATE_MIN_MAKE = 0.60

# ── Contested Scoring (dormant mechanic — docs/CONTESTED_SCORING_PLAN.md) ──────
# Rugby-flavored: a rushing / receiving / QB-scramble TD is only PROVISIONAL — the
# scorer must complete an ACTION to bank it, and the best-suited defender gets one
# last-resort contest to cancel it. The defense winning is RARE and dramatic (a stuff
# = no points, back to the play's LOS, down advances) — not a scoring nerf. Everything
# emerges from player attributes (natural-emergence principle); off by default.
# Each contest TYPE keys off a different attribute so different players shine; the
# scorer/defender attribute is a weighted blend of real `floosball_player` stats.
CONTEST_TYPES = [
    # key            label            scorer attrs (weighted)          defender attrs (weighted)     solo   weight
    {'key': 'dunk',        'label': 'DUNK',           'scorer': [('power', 0.7), ('xFactor', 0.3)],      'defender': [('power', 0.6), ('agility', 0.4)],      'solo': False, 'weight': 1.0},
    {'key': 'race',        'label': 'RACE',           'scorer': [('speed', 1.0)],                        'defender': [('speed', 1.0)],                        'solo': False, 'weight': 1.0},
    {'key': 'arm_wrestle', 'label': 'ARM WRESTLE',    'scorer': [('power', 1.0)],                        'defender': [('power', 1.0)],                        'solo': False, 'weight': 1.0},
    {'key': 'beauty',      'label': 'BEAUTY CONTEST', 'scorer': [('xFactor', 0.6), ('creativity', 0.4)], 'defender': [('xFactor', 0.6), ('creativity', 0.4)], 'solo': False, 'weight': 0.8},
    {'key': 'backflip',    'label': 'BACKFLIP',       'scorer': [('agility', 1.0)],                      'defender': None,                                    'solo': True,  'weight': 1.0},
    {'key': 'dance_off',   'label': 'DANCE-OFF',      'scorer': [('creativity', 0.6), ('agility', 0.4)], 'defender': [('creativity', 0.6), ('agility', 0.4)], 'solo': False, 'weight': 1.0},
    {'key': 'staredown',   'label': 'STARING CONTEST','scorer': [('xFactor', 1.0)],                      'defender': [('xFactor', 1.0)],                      'solo': False, 'weight': 0.8},
    {'key': 'goalpost',    'label': 'GOALPOST CLIMB', 'scorer': [('agility', 0.6), ('power', 0.4)],      'defender': None,                                    'solo': True,  'weight': 0.9},
    {'key': 'punt_catch',  'label': 'PUNT & CATCH',   'scorer': [('power', 0.4), ('speed', 0.4), ('xFactor', 0.2)], 'defender': None,                         'solo': True,  'weight': 0.9},
]
# Balance — P(defense wins) scales with the attribute ratio (see the plan). Even-matchup
# ~13%; a star scorer vs a weak defender almost always banks (~5%); a weak scorer vs a
# stud defender is the danger zone (~25-30%).
CONTEST_DEFENSE_BASE = 0.13              # even-matchup (ratio 1.0) defense-win probability
CONTEST_RATIO_POWER = 2.0               # how sharply the def/scorer attr ratio swings it
CONTEST_DEFENSE_FLOOR = 0.03            # a star scorer is never a sure loss for the defense-win roll
CONTEST_DEFENSE_CEIL = 0.32            # even a mismatch tops out here — offense still wins most
CONTEST_BOTCH_BASE = 0.11              # solo (backflip) botch prob at a neutral (80) scorer
# Mental modifier (phase 2, light): a clutch scorer finishes, a choker fumbles the dunk.
CONTEST_MENTAL_SPAN = 0.05             # max +/- to P(def wins) from pressureHandling + selfBelief
# During a Criticality the contest goes haywire — the defense-win rate is boosted.
CONTEST_CRITICALITY_DEFENSE_MULT = 2.2  # x P(def wins) while a Criticality is live
# Per-type phrasing for the contest play-feed entry (its own beat). "TOUCHDOWN" appears
# ONLY on a win (the entry that books the score), so a stuffed score never shows a TD
# that then vanishes. Gender-neutral; {scorer}/{defender} filled at narration time.
CONTEST_NARRATION = {
    'dunk': {
        'win':   ["{scorer} leaps and HAMMERS the ball over the crossbar. TOUCHDOWN!",
                  "{scorer} absolutely posterizes {defender} with the dunk over the crossbar. TOUCHDOWN!"],
        'stuff': ["{scorer} goes up for the slam but {defender} swats it away. No touchdown.",
                  "{defender} rises with {scorer} and stuffs the dunk. No points."],
    },
    'race': {
        'win':   ["{scorer} and {defender} line up on one sideline and race across the field to the other sideline. {scorer} wins by a nose. TOUCHDOWN!",
                  "{scorer} and {defender} race across the endzone. {scorer} leaves {defender} in the dust. TOUCHDOWN!"],
        'stuff': ["{scorer} and {defender} begin to race, but {scorer} trips and falls flat on their face. No score.",
                  "{scorer} and {defender} line up on one 10 yard line and race, but {defender} beats them to the endzone cleanly. No touchdown."],
    },
    'arm_wrestle': {
        'win':   ["{scorer} and {defender} set up a folding table in the endzone. {scorer} slams {defender}'s arm down as the crowd erupts. TOUCHDOWN!",
                  "{scorer} locks hands with {defender}, stares deep into their soul, and pins them immediately. TOUCHDOWN!"],
        'stuff': ["{scorer} grunts mightily for a full thirty seconds before {defender} casually pins them. No touchdown, only embarrassment.",
                  "{defender} slams {scorer}'s arm through the folding table. The table did not survive. No touchdown."],
    },
    'beauty': {
        'win':   ["{scorer} struts down an imaginary runway, hits a pose at the goal line, and blows a kiss to the judges, who begin weeping. TOUCHDOWN!",
                  "{scorer} serves a stone cold pose, their hair somehow flowing perfectly under their helmet. All 10's across the board. TOUCHDOWN!"],
        'stuff': ["{scorer} attempts a smolder but it reads more like indigestion. The judges do not approve. No touchdown.",
                  "{scorer} trips on the runway walk and takes out a judge's table. Rejected."],
    },
    'backflip': {
        'win':   ["{scorer} launches into a backflip and sticks the landing like they've been waiting their whole life for this. TOUCHDOWN!",
                  "{scorer} throws a full backflip in pads and helmet and lands it clean. TOUCHDOWN!"],
        'stuff': ["{scorer} gets about 40% of the way around a backflip and lands face-first in the endzone. No touchdown.",
                  "{scorer} attempts the backflip, panics mid-air, and absolutely beefs it. No points awarded."],
    },
    'dance_off': {
        'win':   ["{scorer} breaks into a routine so filthy that {defender} just walks off the field mid-song. TOUCHDOWN!",
                  "{scorer} hits a move that could be considered illegal in some jurisdictions. {defender} counters with something resembling a seizure. Judges side with {scorer}. TOUCHDOWN!"],
        'stuff': ["{scorer} opens with the sprinkler. Who do they think they are? {defender} wins by default. No touchdown.",
                  "{defender} unleashes footwork nobody knew they had while {scorer} is still doing warmup shoulder rolls. No points."],
    },
    'staredown': {
        'win':   ["{scorer} and {defender} lock eyes at midfield. Ninety seconds of pure silence later, {defender} blinks and immediately regrets everything. TOUCHDOWN!",
                  "{scorer} stares directly into {defender}'s soul and apparently finds nothing there worth fearing. {defender} looks away. TOUCHDOWN!"],
        'stuff': ["{scorer} lasts eleven seconds before a gnat flies into their eye. {defender} never even flinched. No touchdown.",
                  "{defender} stares back with the dead-eyed calm of someone who has seen things. {scorer} cracks immediately. No points."],
    },
    'goalpost': {
        'win':   ["{scorer} scales the goalpost like there's money at the top and perches on the crossbar, arms raised. TOUCHDOWN!",
                  "{scorer} shimmies up the upright, sits on top, and waves down at everyone like this is completely normal. TOUCHDOWN!"],
        'stuff': ["{scorer} gets about four feet up the post, loses grip, and slides down in embarrassment. No touchdown.",
                  "{scorer} jumps for the crossbar, misses it entirely, and lands in a heap of shattered confidence. No points."],
    },
    'punt_catch': {
        'win':   ["{scorer} booms a punt into the stratosphere, sprints fifty yards, and catches their own kick without breaking stride. TOUCHDOWN!",
                  "{scorer} punts it sky-high and sprints down the field to catch it. TOUCHDOWN!"],
        'stuff': ["{scorer} launches a beautiful punt, sprints after it and dives to try and catch it, but it lands a full ten yards further. No touchdown.",
                  "{scorer} shanks the punt directly sideways into the bench. Good luck catching that. No points."],
    },
}
CONTEST_TYPE_LABELS = {t['key']: t['label'] for t in CONTEST_TYPES}

# ── Card gate — the FP power bar (fantasy/cards fusion, docs/CARD_ONCARD_REBASE_PLAN.md) ──
# Every equipped card has a POWER BAR tied to the depicted player's weekly fantasy points.
# You always get the player's FP; the card's EFFECT is a bonus on top, unlocked by the bar.
# One stat (FP), one number per position, a pure on/off gate (no scaling):
#   * MOST cards fill the bar with FP — the effect unlocks once it's full (player clears the
#     threshold), and a bench-warmer never fills it.
#   * INVERSE / underdog cards (insurance, "reward a rough week") run the bar in REVERSE — it
#     starts full and DEPLETES as the player scores; the effect is disabled once it empties.
CARD_GATE_ENABLED = True
# Per-position FP threshold (1-based QB=1…K=5). This is the METALLIC (base effect tier) row —
# ~0.6-0.75 of each position's median weekly FP, so a decent game fills the bar (~70% of weeks).
# It is also the fallback used by gate-EXEMPT mechanics (chance FP-fill, metronome's grow check,
# the amplifier fallback) that read a position bar without a frozen edition gate. Rebalanced
# from the median-relative data: QB was the loosest (77% clear -> 8→9), RB the strictest
# (60% -> 9→7); WR/TE/K were on target.
# ⚠️ RESTORED TO THE PRE-SEPTEMBER BARS (owner, 2026-10-07). They were lowered by 2 FP on every
# row on 2026-09-13, when TE's median game was 3.0 FP and the bars cleared QB 72%/31%, WR
# 57%/32%, TE 44%/17% (metallic/diamond). Scoring has since risen (TE median 6.0, seasons 6-8),
# and on seasons 7-8 the lowered bars cleared 84-93% at metallic and 65-88% at diamond, so the
# bar was barely a gamble. Restored, the same games clear 71-82% at metallic and 57-84% at
# diamond, back near the ~70% / ~55% this table is calibrated for (RB runs high at every
# edition). FROZEN AT MINT: already-minted cards keep the bar they were minted with.
CARD_GATE_FP_THRESHOLDS = {1: 9, 2: 7, 3: 8, 4: 4, 5: 6}
# Higher editions only mint on higher-rated players (holo ≥75, prismatic ≥80, diamond ≥90), who
# score ABOVE the position median — so a flat bar gets EASIER at higher rarity. To keep the gate
# a real gamble (and offset the higher ceilings), the threshold RISES with edition. Calibrated
# per (edition, position) from the FP distribution WITHIN each rarity's rating band, targeting a
# clear rate that falls with rarity (~70% metallic → ~55% diamond). buildGateSpec picks the row
# for the card's edition; frozen into gate.threshold at mint. The floor 'base' is gate-exempt.
CARD_GATE_FP_THRESHOLDS_BY_EDITION = {
    'metallic':    {1: 9,  2: 7,  3: 8,  4: 4, 5: 6},
    'holographic': {1: 11, 2: 9,  3: 10, 4: 5, 5: 7},
    'prismatic':   {1: 13, 2: 11, 3: 12, 4: 6, 5: 8},
    'diamond':     {1: 15, 2: 13, 3: 14, 4: 7, 5: 9},
}
# All-Pro classification (prior-season All-Pro selections, holo+ only) lowers ITS OWN card's
# gate threshold — an individual accolade, so it buys individual reliability ("the best
# players deliver even on an off day"). On-card only (each card's gate.threshold is
# independent in its effect_config); never touches the hand. Frozen at mint.
# e.g. 0.7 -> QB 8->6, RB 9->6, WR 8->6, TE 4->3, K 6->4. Floored at 1.
CARD_GATE_ALLPRO_MULT = 0.7

# Chance cards work differently from the on/off bar above. Their power bar IS the trigger
# probability for the enhanced payout, filled ADDITIVELY from two sources: the depicted
# player's own FP (toward their position threshold) plus the card's own condition (struggling
# roster, favorite-team losses, etc.). Each source maxes out at its weight below; the two sum
# (capped at 100%) so a big on-card week AND a maxed condition together guarantee the enhanced
# hit. Group-C chance cards whose condition already IS the on-card player's performance
# (crescendo/traverse/bonsai) skip the FP source and fill the whole bar from their condition.
CARD_CHANCE_FP_WEIGHT = 0.5         # max bar fill from the depicted player's FP
CARD_CHANCE_CONDITION_WEIGHT = 0.5  # max bar fill from the card's own condition
# How many struggling roster players (or failed cards) max out the condition source.
CARD_CHANCE_CONDITION_FULL_COUNT = 3

# Team stacking — the lineup-synergy mechanic. Fielding N cards whose depicted players share
# a real team grants a lineup-wide FPx that ESCALATES with the size of the largest such group
# (correlated upside: when a team's offense goes off, its players score together — and it's
# higher variance, trading against the FP meter's reward for consistency). Keyed by stack
# size, capped at the highest key; a lone same-team pair starts at 2.
CARD_TEAM_STACK_BONUS = {2: 0.05, 3: 0.12, 4: 0.22, 5: 0.35, 6: 0.50}
# Champion classification (prior-season title winners = one team) AMPLIFIES a stack: the
# stack bonus is multiplied by (1 + championFraction × premium), so a stack of the reigning
# champions ("Dynasty") pays more than the same-size stack of a random team. A team accolade
# → a team-synergy perk. Per-champion (championFraction = champions in the stack / stack
# size), so no cliff. e.g. 0.5 -> an all-champion stack pays 1.5× the base stack bonus.
CARD_CHAMPION_STACK_PREMIUM = 0.5
# The "Synergy" weekly modifier AMPLIFIES the team-stack bonus for that week (mirrors how
# Amplify doubles FPx portions). It scales the applied stack delta by this factor, so a
# stacked lineup is rewarded and a non-stacked one is unaffected (the old unique-position
# formula was dead under fusion — every equipped card is a different slot). e.g. 2.0 -> a
# 0.22 four-stack pays +0.44 FPx that week.
SYNERGY_MODIFIER_STACK_MULT = 2.0

# ── Drive Clock (dormant mechanic — docs/DRIVE_CLOCK_PLAN.md) ──
# A shot-clock for possessions. Two mode knobs: unit ('seconds' of game clock vs
# 'plays' per snap) × reset ('possession' = a hard cap on the whole drive,
# 'series' = refills on each first down). Expire before scoring (or a first down,
# in series mode) = turnover on downs. Off by default; a Cores vote picks a PRESET
# (each a full {enabled, unit, reset, limit} bundle — the compound-rule vote).
DRIVE_CLOCK_DEFAULT_LIMIT = {"seconds": 120, "plays": 8}
# Tuned against the clock-management behavior: when the drive clock is low the
# offense hurries up (~17s/play instead of ~40s), so the seconds limits are kept
# tight enough to still bite. plays/series is deliberately OMITTED — a snap counter
# that refills on each first down is just the down system (N tries to convert).
#
# Limits are set so the clock ends roughly 1 drive in 7 rather than dominating the
# down system. Measured on live games the original 6-plays and 45s/series presets
# ended 27% and 32% of all drives — at 45s/series the clock killed as many drives as
# PUNTS did. Both were structurally too tight: 6 snaps allows at most ONE first down
# before expiry, and 45s is barely two hurry-up snaps (DRIVE_CLOCK_SECS_PER_SNAP=18),
# so it forced permanent hurry-up and expired anyway. Re-measured with
# `tune_drive_clock.py`: 6 plays 26% -> 8 plays 10%, 45s/series 51% -> 70s 17%.
# 120s/possession is left alone — it already sits at/under target on both the local
# sweep (9%) and live games (19%), and loosening it to 150s made it nearly inert (5%).
DRIVE_CLOCK_PRESETS = [
    {"key": "dc_120s_possession", "label": "120 seconds, whole drive",
     "patch": {"driveClockEnabled": True, "driveClockUnit": "seconds",
               "driveClockReset": "possession", "driveClockLimit": 120}},
    {"key": "dc_70s_series", "label": "70 seconds, resets each first down",
     "patch": {"driveClockEnabled": True, "driveClockUnit": "seconds",
               "driveClockReset": "series", "driveClockLimit": 70}},
    {"key": "dc_8plays_possession", "label": "8 plays, whole drive (first downs and sideline goals don't count)",
     "patch": {"driveClockEnabled": True, "driveClockUnit": "plays",
               "driveClockReset": "possession", "driveClockLimit": 8}},
]
# A PLAYS drive clock does not count a snap that gains a first down or makes a sideline
# goal (`Game._driveClockFreeSnaps`, owner 2026-10-23). Measured with chunk-pace play
# calling, 100 games x 2 seeds at 8 plays: field goals 72% -> 49-52% of offensive scores
# (no drive clock ~40%), TDs 1.6 -> 2.5 per team-game, clock expiries 0.41 -> 0.15. A
# behavior of the plays unit rather than a rule field, so a persisted "8 plays" override
# picks it up without a re-vote.
DRIVE_CLOCK_FREE_SNAPS = True
# Wire the presets into the vote candidate (declared above with presets=None to
# avoid a forward-reference).
RULE_VOTE_CANDIDATES["driveClock"]["presets"] = DRIVE_CLOCK_PRESETS

# Drive-clock SHOT SELECTION (play-caller awareness): the offense plans the drive
# around the pace the clock demands, yards still needed / snaps left
# (`_applyDriveClockMods`). It used to react only with 3 or fewer snaps left, so a drive
# chipped away at the normal pace (~6 yds a snap), ran out of snaps around the opponent's
# 25 and kicked: under "8 plays, whole drive" 75% of scores were field goals.
DRIVE_CLOCK_SECS_PER_SNAP = 18.0        # est. seconds/snap in hurry-up (12s huddle + play)
# What the normal mix gains per snap: ~40% runs at ~4.5 a carry, ~60% throws at ~7.0 a
# dropback. A pace above this cannot be kept by chipping away.
DRIVE_CLOCK_NORMAL_YDS_PER_SNAP = 6.0
# Twice the normal pace: only chunk plays get there, so the lean is full.
DRIVE_CLOCK_CHUNK_CEILING = 12.0

# Drive-clock behavior thresholds are FRACTIONS of the configured seconds-limit, so
# they scale to any preset instead of being hardcoded for the 120s default. Under a
# 45s/series clock, a fixed `remaining <= 75` was ALWAYS true — the offense pinned in
# permanent hurry-up and never managed the game clock. Values reproduce the old 120s
# absolutes: 90→0.75, 75→0.625, 20→0.167, 15→0.125, 12→0.10.
DRIVE_CLOCK_OOB_FRAC = 0.75             # seek out-of-bounds (pause the clock) below this
DRIVE_CLOCK_HURRY_FRAC = 0.625          # 2-minute-drill tempo below this
DRIVE_CLOCK_TAKE_POINTS_FRAC = 0.167    # ~one snap left: take a makeable FG / heave a hail mary
DRIVE_CLOCK_LOW_FRAC = 0.125            # amber chip / spike-to-stop trigger
DRIVE_CLOCK_SPIKE_FRAC = 0.10           # critically low: spike to stop the game clock
# Last-snap PUNT (own territory, out of FG range): rather than hand the ball back on
# downs at your own spot, punt to flip field position. Applies on EVERY down, the final
# one included, and it also bars the drive-clock Hail Mary from this territory (see
# `playCaller`): a heave from your own side almost never scores, and its incompletion
# hands the opponent a short field.
DRIVE_CLOCK_PUNT_MIN_YTE = 50           # your own half of the field (>=50 yds to EZ)
# 'series' reset only: a first down refills the clock there, so a short-yardage snap is
# worth running for the conversion. Under 'possession' a conversion does not save the
# drive, so the yardage is irrelevant and the punt applies at any distance.
DRIVE_CLOCK_PUNT_MIN_TOGO = 7
# Coach roll for that punt: base + span x clock IQ (0..1). A staff that snaps into a
# turnover at its own 30 is not making a subtle error, so the floor is high.
DRIVE_CLOCK_PUNT_BASE = 0.75
DRIVE_CLOCK_PUNT_IQ_SPAN = 0.25

# ── Game Formats / win conditions (docs/GAME_FORMATS_PLAN.md) ──
# Each preset is a full {gameFormat, ...config} bundle. One format at a time. ONLY the
# formats we've tested enough to ship are offerable here (a vote / Criticality can only
# pick from this list). The target / play_limit / bust FORMATS still exist in
# game_formats.py (dormant) — re-add their presets below to re-enable them (owner
# 2026-07-13: hold target/play_limit/bust until they're tested).
GAME_FORMAT_PRESETS = [
    {"key": "gf_chess_clock_30", "label": "Chess Clock (30:00 each)",
     "patch": {"gameFormat": "chess_clock", "offenseClockBudgetSeconds": 1800}},
    {"key": "gf_innings_3", "label": "Innings (3, try-driven)",
     "patch": {"gameFormat": "innings", "inningsPerGame": 3, "triesPerInning": 3}},
    {"key": "gf_frames_6", "label": "Frames (6, match play)",
     "patch": {"gameFormat": "frames", "framesPerGame": 6}},
    # HELD until tested (re-add to re-enable) — the formats themselves are still built:
    #   {"key": "gf_target_30",      "label": "First to 30",
    #    "patch": {"gameFormat": "target", "targetScore": 30}},
    #   {"key": "gf_play_limit_30",  "label": "30 Plays a Quarter",
    #    "patch": {"gameFormat": "play_limit", "playsPerQuarter": 30}},
    # Certified 2026-08-17 (test_darts_format.py): scores never exceed X, are always whole
    # numbers, 87% of games are decided by landing exactly on it, and ties are gone.
    #
    # ⚠️ THE TARGET HAS A USABLE RANGE, AND 30 IS OUTSIDE IT. Darts is only a game about
    # landing on a number while the number is reachable inside four quarters; above that
    # the clock decides it and the format is ordinary football with a ceiling. Measured
    # over 50 games at each target, share of games decided by LANDING on it:
    #
    #     X=10  98%   X=12  98%   X=15  88%   X=18  84%
    #     X=21  66%   X=24  58%   X=30  30%
    #
    # ⚠️ SHIPPED AT 24 (owner, 2026-08-23), the far end of the range they gave on
    # 2026-08-18 ("higher is better. 21-24"). It was 21 first, and the trade is stated
    # plainly rather than hidden: 58% of games are decided by LANDING on the number
    # against 21's 66%, so ~46% go to the clock instead — the owner raised it knowing
    # that ("I understand that less games will end with reaching the target"). What it
    # buys is a longer game and a later finish.
    # ⚠️ 24 IS THE CEILING, not a step on a ladder. Above it the clock decides most games
    # and darts stops being a game about landing on a number at all (30 lands only 30% of
    # the time). `test_darts_format.py` asserts the preset stays at or under it.
    #
    # ⚠️ `GameRules.targetScore` DEFAULTS to 30 — it belongs to the 'target' format ("first
    # to 30") — so darts activated without a patch inherits a target it plays badly at.
    # `BustFormat._target` documents its own fallback and cannot apply it, because the
    # field is always present. The preset is the supported way in; anything else needs the
    # target set deliberately.
    #
    # Scoring stays mixed at 18 rather than degenerating into dinking 1-pointers:
    # TD 38% / FG 33% / hoop 30% of all points banked.
    #
    # GAME LENGTH at the shipped 21: the target is reached at a median 73% of regulation
    # (~44 of 60 game-minutes, ~141 plays against a standard game's ~155, i.e. 91% of a
    # full game), split Q2 18% / Q3 38% / Q4 43% — none in Q1. 18% finish before halftime,
    # and ⚠️ THOSE ARE THE DECIDED GAMES, not truncated close ones: measured at 18, the
    # loser's median score in a pre-halftime finish was 6 of 18 and NOT ONE was within 4,
    # against a loser's median of 12 after halftime. The format mercy-rules itself.
    #
    # ⚠️ THE LAST POINT IS THE HARD ONE, AND THE WAIT IS FIELD POSITION RATHER THAN
    # MARKSMANSHIP. Measured over 90 games at 21: a team that gets within 2 of the target
    # sits there a median 30 plays / 8 game-minutes (p90 ~19 minutes), and 39% never land
    # at all. Per spell it gets only ~2 snaps with a hoop in range out of ~12 stuck, takes
    # ~2 shots and makes ~1, across ~2.6 drives.
    #
    # The diagnosis: 81% of stuck snaps have NO hoop in range. The pairs sit at the 50 and
    # inside the 18, so a team one point short spends most of its downs in the dead zone
    # between them with literally nothing to shoot at. It is not hesitancy (61% of in-range
    # chances are taken) and not accuracy (68% of those go in). If that wait is ever
    # judged too long, the lever is hoop GEOMETRY — a third pair, or a wider midfield
    # window — NOT the trigger rates, and darts already has precedent for its own geometry
    # (`_hoopTarget` lowers the end-zone pair's near edge to the 1 for this format alone).
    #
    # The wait is what makes the endgame a contest rather than a formality, and the numbers
    # say it is a real one: while a team is stuck the chaser scores 58% of the time, closes
    # the gap 45%, and draws level or goes ahead 10%, with the stuck team going on to lose
    # 10%. The hoop is the winning play in 56% of all target finishes (field goal 28%,
    # touchdown 15%), so it is the format's primary win condition and not a consolation.
    # ⚠️ Deliberately NOT covered by a test — these are emergent distributions with enough
    # run-to-run spread to make any threshold flaky (see the note in test_darts_format.py).
    #
    # A TIE AT THE END OF REGULATION GOES TO ORDINARY OVERTIME — `checkEarlyEnd` returns
    # None when nobody has landed, so the standard clock/OT path takes it, and darts
    # scoring still applies inside OT (a busting score is still void, so it is usually
    # decided by landing). Measured over 270 games at 18/21/24: OT is reached 0-2% of the
    # time, every OT game ended by landing on the target, and there were ZERO draws. The
    # engine's `MAX_OT_PERIODS` (5) backstop accepts a tie and was never reached.
    # ⚠️ `sidelineGoalsEnabled` is NOT listed here any more, and removing it was the fix
    # rather than an omission: the 1-point hoop is darts' prerequisite (without it the
    # smallest score is 3, so a team on X-1 can never land) and it now lives in
    # `BustFormat.bundledRules`, where every activation path gets it. It was here alone,
    # so darts switched on any other way was a different game — 8% of finishes landed on
    # X instead of 85%.
    # ⚠️ `chaosEligible: False` KEEPS DARTS OUT OF CRITICALITY CHAOS (owner, 2026-08-18)
    # while the format is still being worked on. Chaos picks a format per game at random,
    # hides it from users, and the results COUNT — which is the wrong place to debut a
    # format whose endgame is still being tuned. It stays a normal vote preset, so a league
    # can still choose it deliberately; this only stops it arriving by surprise.
    # ⚠️ THE KEY CARRIES THE TARGET, so it moves with it — `RuleVote.option_key` is
    # persisted, so renaming orphans any darts vote already cast in an OPEN window. Ship
    # a target change between windows, not during one.
    {"key": "gf_bust_24",        "label": "Darts (land on 24)", "chaosEligible": False,
     "patch": {"gameFormat": "bust", "targetScore": 24,
               "touchdownPoints": 6, "fieldGoalPoints": 3, "safetyPoints": 2,
               "extraPointPoints": 1, "twoPointConversionPoints": 2}},
]
RULE_VOTE_CANDIDATES["gameFormat"]["presets"] = GAME_FORMAT_PRESETS

# Brief, number-free descriptions of each game format for the vote ballot (keyed by the
# format's `gameFormat` value). Shown as the sub-line under "Game Format: <name>".
GAME_FORMAT_DESCRIPTIONS = {
    "standard":    "The usual game. Most points at the final whistle wins.",
    "target":      "A race to the target score. First team to reach it wins.",
    "play_limit":  "No clock. Each quarter is a fixed number of plays.",
    "chess_clock": "Each team gets a set amount of time to possess the ball. Once a team runs out, they can't get the ball back.",
    "innings":     "Teams get 3 \"tries\" per inning. Most points wins.",
    "frames":      "Match play. The game splits into frames. The team with the most points in a frame wins the frame. Most frames wins.",
    "bust":        "Land directly on the target score to win. Overshoot it and the points are voided. Auto-enables sideline targets.",
}

# ---- Player Fatigue ----
# The Recovery Center decides how much of this a team actually carries (owner,
# 2026-10-05: "a team with a level 1 recovery center [should be] heavily
# fatigued and a team with level 5 almost still fresh"). The base rate is what
# a team with NO Recovery Center accumulates: at the league's mean resilience
# (gain multiplier ~1.14) that is ~0.20 fatigue by week 28, i.e. ~10% off every
# physical attribute by the end of the regular season. Was 0.0025, which left
# even an unprotected team only ~4-5% down, so there was nothing for the
# facility to save. Level 5 removes 90% of it (FACILITY_CATALOG['recovery']).
BASE_FATIGUE_PER_WEEK = 0.0063      # weekly fatigue gain with no Recovery Center
FATIGUE_RESILIENCE_SCALE = 0.8      # How much resilience reduces fatigue rate
FATIGUE_RESILIENCE_CEILING = 1.4    # Max multiplier for low-resilience players
# 0.5 -> 0.3 (owner, 2026-10-30: rebalance so no single facility carries the set). At 0.5 a
# level-5 Recovery Center was worth ~4.9 of the full set's ~6.4 wins. The fatigue GAUGE fans
# see is unchanged (level 0 still ends the season ~0.21 fatigued, level 5 ~0.02); only what
# that fatigue costs on the field is smaller. Env override for the facility harness.
FATIGUE_PHYSICAL_IMPACT = float(_os.environ.get('FLOOS_FATIGUE_IMPACT', '0.3'))
FATIGUE_MENTAL_IMPACT = 0.2         # Was 0.3 — softened to match

# Playoff bye reprieve: the top-2 seeds rest through round 1, so their players
# recover a little fatigue while everyone else takes another week of wear.
# Modest by design ("a bit") and scaled by market tier — richer clubs have the
# facilities/medical staff to recover more (same logic as FUNDING_FATIGUE_REDUCTION).
# Each value is a flat fatigue reduction (gauge is 0..1, ~0.0025 gained/week),
# applied once after round 1 and floored at 0.
PLAYOFF_BYE_FATIGUE_RECOVERY = {'MEGA_MARKET': 0.012, 'LARGE_MARKET': 0.009, 'MID_MARKET': 0.006, 'SMALL_MARKET': 0.004}

# Mental / form / fatigue modifiers can compound multiplicatively into a
# heavy reduction on a high-rated player's effective rating. The soft floor
# below caps that aggregate so a star never drops more than (1 - ratio) of
# their baseline gameAttributes overall rating, even if every modifier
# stacks negative. Trades off some narrative extremes for fewer
# "great player had a nightmare game with no visible cause" outcomes.
MENTAL_FLOOR_RATIO = 0.85           # 15% max aggregate reduction from baseline

# League compression — at game start, every rostered player's in-game
# attributes get pulled toward the league mean by this factor. A 95-rated
# player effectively plays as ~90.5; a 65 plays as ~69.5. Closes the
# auto-win gap without erasing skill order. Profile ratings stay
# untouched; only `gameAttributes` is compressed. Set factor=1.0 to
# disable.
# ⚠️ OFF since 2026-11-23 (owner). It covered 12 attributes but not the locker-room
# ones, and until RUN_READS_GAME_ATTRIBUTES it never reached the running game at all,
# so backs played at full strength while passers and receivers played at 45% of their
# gap. Measured on the season-16 rosters, 8,000 games a side, off vs 0.45: upsets (a
# team 3+ worse by average starter rating winning) 36.7% -> 25.6%, 21+ blowouts 18.1%
# -> 23.2%, one-score games 44.9% -> 39.6%, scoring 41.4 -> 41.1; over 50 full seasons
# the within-season win SD 4.17 -> 4.89 and the best record took the title 40% -> 44%.
# With it off, LEAGUE_COMPRESSION_MEAN below does nothing.
LEAGUE_COMPRESSION_FACTOR = float(_os.environ.get('FLOOS_COMPRESSION', '1.0'))  # 1.0 = none, 0.45 = the old setting
# Center of the compression curve — this is the effective baseline every player
# plays at, so it also sets the league's overall scoring level (higher = more
# offense). Raised 80 -> 84 to recover the scoring the attribute remap cost:
# the remap (skill-creep fix) lowered profile ratings and pulled total scoring
# from ~38 to ~33 pts/game; nudging the in-game baseline up restores ~35 without
# re-inflating any displayed rating (compression only touches the live
# gameAttributes copy). Measured: +1 mean ~= +0.2 pts/team. See _applyLeagueCompression.
LEAGUE_COMPRESSION_MEAN = 84        # Center of the curve

# ⚠️ THE PHYSICAL FIELD PLAYS PLAYERS AT THEIR REAL GAPS (owner, 2026-10-27: *"I'd like to remove the skill compression with
# this physical model"*). Compression was written for the legacy dice, where a rating gap bought an outcome directly and had
# to be damped; on the field a gap only buys a step, a degree or a yard, and squeezed to 45% an elite passer played 7
# in-game points above a poor one (skill harness: one elite QB 66% to win, his arm strength unmeasurable). A physical game
# keeps every gap and lifts the whole league by `PHYSICAL_ATTR_LIFT` instead -- the same lift compression gave the
# league's average man (raw ~77 -> ~81), so the average player still plays where the engine was tuned (80).
# `PHYSICAL_COMPRESSION` on restores the old squeeze. Legacy games are untouched.
# ⚠️ ...BUT NOT ALL OF THEM (owner, 2026-10-27, after the skill harness: *"lets put some compression back in"*). At the full
# gaps a p90 lineup beat an average one 98% of the time by 19 points (both receivers p90: 94%), against 75% under the legacy
# squeeze. `PHYSICAL_SPREAD` keeps 0.6 of every gap: p90 v average 80%, one p90 QB 75% (was 65), the receiver pair 85%; the
# real league's higher-rated team wins 67.6% (66.5 under the legacy squeeze, 200 games each, `tools/parity_check.py`),
# 82% at a 4+ rating gap (76). 0.75 measured 89% / 72% / 87% -- most games settled before kickoff.
PHYSICAL_COMPRESSION = _os.environ.get('FLOOS_PHYSICAL_COMPRESSION', '0') not in ('0', 'False')
PHYSICAL_ATTR_LIFT = float(_os.environ.get('FLOOS_PHYSICAL_LIFT', '3.5'))
# ...and keeps this share of every gap, squeezed toward the lifted average man (`PHYSICAL_SPREAD_CENTER`), so the average
# player plays at the same level whatever the share. 1.0 = the real gaps; the legacy squeeze is 0.45.
# ⚠️ FULL GAPS AGAIN, 1.0 (owner, 2026-11-26: *"lets keep it off"*, matching prod, which set LEAGUE_COMPRESSION_FACTOR 1.0
# on 2026-11-24). The engine had drifted under 0.6 until ratings barely mattered: real league (`parity_check.py physical`,
# 180 games a side, arm limits on), 0.6 -> 1.0: higher-rated team won 60.4 -> 68.2%, at a 4+ gap 60.3 -> 72.4% (0.6 had
# measured 82% here in October), 21+ margins 27.8 -> 37.8%, points 47.1 -> 49.9, ypc 3.96 -> 4.60, 20+ runs 1.63 -> 2.42%,
# INT 2.94%, pass Y/A flat. The owner took the blowouts and the scoring ("makes for more exciting games").
PHYSICAL_SPREAD = float(_os.environ.get('FLOOS_PHYSICAL_SPREAD', '1.0'))
PHYSICAL_SPREAD_CENTER = 80.5


def physicalAttribute(v):
    """A profile attribute as the physical field plays it."""
    if PHYSICAL_COMPRESSION:
        return LEAGUE_COMPRESSION_MEAN + (v - LEAGUE_COMPRESSION_MEAN) * LEAGUE_COMPRESSION_FACTOR
    # held to the 30-100 the game's own pass clamps to (`Game._applyLeagueCompression`), so light games read the same: at
    # full gaps the lift alone puts a 97 past 100
    return max(30.0, min(100.0, PHYSICAL_SPREAD_CENTER + (v + PHYSICAL_ATTR_LIFT - PHYSICAL_SPREAD_CENTER) * PHYSICAL_SPREAD))

# ── End-game snap estimate ────────────────────────────────────────────────
# A play (or a FG) only needs to be SNAPPED before the clock hits 0:00 — it may finish
# after. So the closing-snap estimate (_estimateAvailablePlays) reserves only a snap's
# worth of time for the final kick/play, not a whole play's duration. Roughly the pre-snap
# time to get lined up and get the ball off. Was implicitly ~7s (a full play), which
# undercounted the last snap in tight windows.
FINAL_SNAP_SECS = 2
# An end-of-game field goal that ties or takes the lead snaps with about this much left
# (`_classifyTempoIntent` 'setupFG'; the coach's clock IQ moves it up to 2s either way).
# The kick takes 4-6s and a kickoff takes no time, so the kick ends the game.
FG_DRAIN_SNAP_TARGET_SECS = 3
# ⚠️ A FIELD GOAL UNIT HAS TO GET ON THE FIELD (owner, 2026-12-08, game 323 Q2: *"they ran a play with about 10 seconds left,
# the clock didnt stop, they didnt take a timeout ... then there was a camera cut and the FG unit was out and they kicked the
# FG as the time ran down. ... a FG attempt cant be part of a hurry up offense. what they should have done is taken their
# last timeout"*). On a running clock the kicking unit runs on, sets and snaps -- the NFL's fire drill, 12-15 s at its
# fastest. The kick's pre-snap is at least this (`Game.calculatePreSnapTime`), it is no longer squeezed in under the clock,
# and short of it a team with a timeout calls it (`Game._maybeCallTimeoutToSaveSnap`).
FG_FIRE_DRILL = _os.environ.get('FLOOS_FG_FIRE_DRILL', '1') not in ('0', 'False')
FG_FIRE_DRILL_SECS = int(_os.environ.get('FLOOS_FG_FIRE_DRILL_SECS', '13'))

# "There is no snap after this one" — the window `_lastSnapBeforeBreak` uses to take a
# makeable end-of-half field goal on ANY down (`downsPerSeries` is mutable, 3 to 5, so
# "the final down" and "the last chance" are not the same question).
#
# ⚠️ IT IS NOT ONE NUMBER, because a stopped clock changes the cost of a snap entirely:
#
#   clock running, no timeout : huddle (~12s) + live ball (~5s) + the FG snap = ~19s
#   clock stopped or a timeout in hand : huddle skipped, live ball + FG snap  = ~7s
#
# A fixed value is wrong in both directions — 18 kicks while a well-managed offense
# could still fit a sideline throw AND the kick, and it is barely enough for one that
# cannot stop the clock at all. So the window is built from these two parts instead, and
# an offense that has managed its clock keeps the wider set of options it earned.
# Chess clock: punt on the last snap the budget allows when no field goal is available,
# rather than let the clock die and hand the opponent the ball AT THE SPOT (a lockout is
# `turnover(..., yardsToSafety)`). Off restores the old behaviour exactly.
CHESS_CLOCK_PUNT_ENABLED = True

# How close the end zone has to be for ONE desperation play to plausibly reach it — the
# only situation in which a TRAILING offense should spend its last snap going for it
# rather than punting. Beyond this a heave is not a chance, it is a giveaway: the drive
# ends either way and the only thing still on the table is where the opponent starts.
#
# ⚠️ This is now used ONLY to pick the DEPTH of the desperation throw (deep vs long). It
# used to also gate whether a TRAILING team punted, which is what let a losing team punt
# its last possession away — see the punt block in floosball_game for why that was wrong.
CHESS_CLOCK_STRIKE_YARDS = 45

# ---- Chess clock: the TIED punt decision ----
# Losing teams never punt (they cannot score again, so field position is worthless to
# them) and leading teams always do. Tied is the interesting case, and it comes down to
# what a giveaway actually hands the opponent (owner, 2026-08-13).
#
# `yardsToEndzone` is distance to the opponent's end zone, so a giveaway leaves them
# `100 - ytez` yards out and kicking from about 17 yards further back:
#     ytez 85 (own 15) -> a 32 yard chip shot
#     ytez 75 (own 25) -> a 42 yard kick, still very makeable
#     ytez 65 (own 35) -> a 52 yarder
#     ytez 50 (midfield) -> a 67 yarder, i.e. nothing
# At or beyond PIN_YARDS a turnover on downs is a gift of makeable field goal range, so a
# tied team always punts. Closer to midfield it is a genuine choice between pinning them
# and taking a shot — "probably more heavily weighted to punting though".
CHESS_CLOCK_TIED_PIN_YARDS = 72

# How much the tied near-midfield case DAMPENS the coach's punt decision. It multiplies
# the existing acceptance rather than adding a second roll, so there is still exactly one
# decision per snap. Net punt rate near midfield when tied: about 56% for an average staff
# and 80% for an elite one, against 70%/100% when pinned deep.
CHESS_CLOCK_TIED_MIDFIELD_PUNT = 0.8


LAST_SNAP_HUDDLE_SECS = 12   # hurry-up pre-snap; 9-15 across the coach clock-IQ range
LAST_SNAP_LIVE_SECS = 5      # snap to whistle on a run (4-6)
# ── Offensive timeouts in the two-minute drill (`Game._offensiveTimeoutNeeded`) ──
# A timeout saves one running-clock huddle, the same seconds now or later, so an offense
# spends one when the clock has become the constraint: either the snaps the drive still
# needs no longer fit, or it holds more timeouts than the running-clock snaps left, so
# keeping one means losing it. Before 2026-10-26 it called one on ~75-100% of running
# snaps anywhere inside 2:00 near FG range (NFL 2019-23: 0-16% above 1:00, ~60% under
# 0:40), and three teams burned all three inside ten seconds of clock on prod.
TWO_MINUTE_YARDS_PER_SNAP = 5.5   # the sim's hurry-up gain per snap in the last 2:00 (5.6 measured)
TWO_MINUTE_CLOCK_STOP_SHARE = 0.5  # share of hurry-up snaps in the last 2:00 that stop the clock themselves (50% measured)
TWO_MINUTE_PRESNAP_SECS = 8        # hurry-up pre-snap on a running clock, no-huddle and huddle mixed (8.0s measured)
OFFENSE_TIMEOUT_MISREAD = 0.06    # chance to burn one anyway when the clock is fine, x (1 - clock IQ): 3% for an average coach, the NFL rate above 1:00 with all three in hand (1-5%)
# ── Trailing-defense timeouts before the last 2:00 (`Game._checkDefensiveTimeout`) ──
# NFL 2019-23, Q4, trailing defense holding a timeout, per running-clock snap: 41-60%
# from 2:30 to 4:00 down one score, 54-60% down two (35-45% from 2:00 to 2:30, where the
# warning is still to come; the sim holds its timeouts there for the free stop). Flat
# across the window; the coach's clock IQ moves it, 50% for an average one.
DEF_TIMEOUT_TRAILING_WINDOW_SECS = 240
DEF_TIMEOUT_EARLY_BASE = 0.30
DEF_TIMEOUT_EARLY_IQ = 0.40

# ── No-huddle ─────────────────────────────────────────────────────────────
# ⚠️ THE OFFENSE HAD NO PRESENCE BETWEEN THE WHISTLE AND THE SNAP. Tempo was one
# coach-scaled number, so "hurry-up" meant a 12-second huddle instead of a 25-40 second
# one and the team ALWAYS huddled. There was no state in which they did not.
#
# The trigger is the CLOCK, not a coach preference (owner, 2026-08-12): if the clock did
# not stop on the last play and the offense is in hurry-up, they stay at the line. That
# falls straight out of state the engine already has — `clockRunning` and the `hurryUp`
# intent — so it needs no new attribute and no new decision.
#
# ⚠️ These numbers are the whole cost model, and the pre-snap drain nearly vanishing is
# the entire point of the state:
#     huddle, neutral   25-40s
#     huddle, hurry-up  ~12s   (LAST_SNAP_HUDDLE_SECS)
#     no-huddle         ~4-9s  (here)
# The tighter jitter is deliberate: a no-huddle snap is a repeated, rehearsed action, so
# it should not vary as much as a huddle call does.
NO_HUDDLE_ENABLED = True
NO_HUDDLE_PRESNAP_SECS = 6    # base; coach clock IQ moves it +/-2 and jitter +/-1
NO_HUDDLE_PRESNAP_FLOOR = 4   # below the 8s huddle floor on purpose — that floor IS a huddle
NO_HUDDLE_IQ_SPREAD = 4       # +/-2 across the clock-IQ range, half the huddle's spread
NO_HUDDLE_JITTER = 1          # +/-1, against the huddle's +/-3
NO_HUDDLE_CRITICAL_SECS = 30  # inside this, out of timeouts with the clock against them, the next call is already made (`Game._noTimeToSpare`)

# ⚠️ THE TIGHT END IS THE SECURITY BLANKET, and the menu restriction alone did not make
# him one. Restricting to short/medium moved TE involvement only 67.2% -> 64.8% of called
# plays, because most plays list all three receivers anyway — so which receiver the play
# NAMES was never the lever. The lever is who the quarterback LOOKS AT.
#
# A perceived-openness nudge, the same mechanism `AWAKENED_RECEIVER_OPENNESS_BONUS` uses
# to make a powered-up receiver draw the read. Sized well below it (22): this is a
# tendency, not a compulsion, and the TE should still lose a read to a genuinely wide-open
# receiver. It nudges the QB's PERCEPTION, so it never makes the throw safer than it is —
# a covered TE stays covered and the ball can still be broken up.
#
# ⚠️ It rides on the no-huddle state only. Outside a drill the TE's share should come from
# the playbook and the matchup, where it already does.
NO_HUDDLE_TE_OPENNESS_BONUS = 10

# ── Chess-clock timeouts ──────────────────────────────────────────────────
# In the Chess Clock format the offense's possession budget IS its real clock,
# and a timeout stops the pre-snap huddle drain — so a team preserves its budget
# by calling timeouts once it's GETTING low (not just at the final snap). When
# the offense's remaining budget drops to this many seconds and it's trailing or
# tied, it spends a timeout before the huddle to squeeze more plays out of what's
# left. ~2-3 plays of budget; bounded by the 3 timeouts a team holds.
CHESS_CLOCK_TIMEOUT_PRESERVE_SECS = 90
# Chess-clock huddle when the budget isn't yet low. Chess clock never burns clock
# (there's no shared clock to run out — burning only wastes the budget and hands
# over possession sooner), so this replaces the burn/neutral huddles there. This is
# the AVERAGE-coach huddle; the actual length is gated by the coach's clock
# management (below), so a team's budget efficiency is a coaching skill. Leaner than
# a standard neutral so teams conserve budget from the opening drive, not just late.
CHESS_CLOCK_NEUTRAL_HUDDLE = 20
# How much clock management swings the chess-clock huddle (total spread, seconds).
# A sharp clock manager (IQ~1.0) snaps ~half this faster to save budget; a poor one
# (IQ~0.0) lets that much extra time roll off each huddle. 20 → roughly 10s (great)
# to 30s (poor) around the 20s average.
CHESS_CLOCK_HUDDLE_IQ_SPREAD = 20
# Baseline chance a clock-conscious coach gets a pass out of bounds to stop the clock
# in chess clock BEFORE the budget is low — mixed into the normal play mix, not every
# play. Scaled by clock management: a sharp coach (IQ~1.0) hits this rate, a poor one
# (~0) rarely bothers and burns budget away. The rate ramps well above this once the
# budget is actually running low.
CHESS_CLOCK_BASE_SIDELINE_PROB = 0.30
# Huddle when a chess-clock team is UP BIG (more than two scores ahead). The game is
# in hand, so it stops actively saving budget and plays a relaxed, normal pace (still
# never burns — that only wastes budget). Roughly the standard neutral huddle.
CHESS_CLOCK_RELAXED_HUDDLE = 35
# Budget (seconds) at which a chess-clock team STARTS actively conserving — the lean
# huddle and the sideline clock-stopping only kick in once the offense is down to about
# this much of its budget ("a few minutes left"). Above it teams play a normal, relaxed
# pace and let the budget drain, so games don't drag on with 130+ plays of clock-milking.
CHESS_CLOCK_CONSERVE_SECS = 180
# Budget drained from a chess-clock possession on a snap where the game clock was
# already STOPPED (incompletion / out of bounds) and no timeout was called. Running
# a play still uses possession time, so these snaps aren't free — without this floor
# a pass-heavy defensive game stops the clock constantly and the play count explodes
# (200+ plays, very long games). A deliberate TIMEOUT still fully preserves the budget
# (drains nothing) — that's the intentional conservation tool; this is for the cheap,
# unchosen stops.
CHESS_CLOCK_STOPPED_HUDDLE_DRAIN = 25

# What a snap costs, as a fraction of the tempo's normal huddle, when the game clock is
# already STOPPED (an incompletion or a catch out of bounds). Stopping the clock has to be
# a STRATEGY — it must always save budget — but it must not be free, or a pass-heavy
# offense buys near-unlimited snaps and the play count explodes. 0.6 makes getting out of
# bounds worth roughly 40% of a snap, capped by CHESS_CLOCK_STOPPED_HUDDLE_DRAIN above so
# a slow offense cannot pay more for a stopped clock than a running one.
CHESS_CLOCK_STOPPED_HUDDLE_FRACTION = 0.6

# Budget at which a chess-clock offense hurries REGARDLESS of the score. The tempo logic
# otherwise relaxes when the game is in hand, which kept a 35s huddle on a nearly-empty
# budget — the offense then could not fit a snap at all and punted with ~37s still
# showing. Running out is not a scoreboard question: a lockout is a turnover at the spot
# whatever the lead. Sized at roughly two hurried snaps, so the last of the budget gets
# spent rather than strolled away.
CHESS_CLOCK_LAST_GASP_SECS = 60
# Budget a scoring drive costs, used to decide whether a TRAILING chess-clock team can
# still realistically catch up: it needs (scoresNeeded x TD-drive) of budget, OR just a
# short FG-drive when a field goal ties/wins. These are OPTIMISTIC — a well-executed
# hurry-up drive with a couple of chunk plays — because a team only "eases up" when even
# a great drive can't get there; otherwise it keeps preserving the clock to fight. So a
# ONE-score deficit stays catchable with ~a minute of budget; it's a MULTI-score deficit
# against little budget (e.g. two scores with under a minute left) that's out of reach.
CHESS_CLOCK_CATCHUP_DRIVE_SECS = 50   # one hurry-up touchdown drive
CHESS_CLOCK_CATCHUP_FG_SECS = 30      # a field-goal-to-tie drive (shorter)
# Game-winning FG (chess clock): when a FG would WIN and the opponent is locked out
# (can't answer), a team takes it the moment it's a short, high-confidence kick — on
# any down, no need to drain the budget first. These gate that: the kick must be within
# WIN_FG_MAX_YARDS and clear FG_CONFIDENCE make probability; a longer / lower-confidence
# look means keep driving for a chip shot.
CHESS_CLOCK_WIN_FG_MAX_YARDS = 30     # kick distance (yardsToEndzone + snap) ceiling
CHESS_CLOCK_FG_CONFIDENCE = 0.80      # minimum make probability to take the game-winner

# ── QB scrambles ──────────────────────────────────────────────────────────
# A pressured QB can escape a would-be sack and run instead. AGILITY gates the
# escape (whether they scramble at all); SPEED drives the yardage. A pocket QB
# (low agility) almost never gets out and still takes the sack. Tunable; flip
# QB_SCRAMBLE_ENABLED to disable without code changes.
QB_SCRAMBLE_ENABLED = True
QB_SCRAMBLE_AGILITY_THRESHOLD = 78    # below this agility → essentially no scrambling
QB_SCRAMBLE_CHANCE_PER_AGILITY = 2.0  # % escape chance per agility point above the threshold
QB_SCRAMBLE_MAX_CHANCE = 65           # cap on escape chance (% of would-be sacks)
QB_SCRAMBLE_BASE_YARDS = 4.0          # mean scramble yards at the speed pivot
QB_SCRAMBLE_SPEED_PIVOT = 78          # speed at which base yards apply
QB_SCRAMBLE_YARDS_PER_SPEED = 0.25    # mean yards added per speed point above the pivot
QB_SCRAMBLE_OOB_CHANCE = 20           # % a scramble goes out of bounds (stops the clock)
QB_SCRAMBLE_FUMBLE_CHANCE = 3         # % a scramble ends in a fumble
# Sacks are rare (~0.8/game), so sack-escape scrambles alone barely register. The
# realistic primary trigger is "no one open": instead of throwing it away, a mobile
# QB tucks and runs. This is the dominant scramble path; agility gates the decision.
QB_SCRAMBLE_OPEN_RUN_PER_AGILITY = 3.0  # % tuck-and-run chance per agility pt above the threshold
QB_SCRAMBLE_OPEN_RUN_MAX = 75           # cap on the tuck-and-run chance (% of would-be throwaways)

# ── Defensive returns (INT / fumble run-backs) ──────────────────────────────
# After a turnover the recovering defender runs it back. Return distance is
# SPEED-driven (small mean, exponential tail); a speed-scaled breakaway can take
# it a long way and, if it clears the field, produces a pick-six / scoop-and-score
# (the existing defensive-TD branch fires off the resulting field position). The
# geometry self-limits TDs — a house-call needs a near-full-field return. Flip
# RETURN_ENABLED to disable. Tune the breakaway constants to set the pick-six rate.
RETURN_ENABLED = True
RETURN_BASE_YARDS = 4.0          # mean return yards at the speed pivot
RETURN_SPEED_PIVOT = 80          # speed at which base yards apply
RETURN_YARDS_PER_SPEED = 0.3     # mean yards added per speed point above the pivot
RETURN_BREAKAWAY_BASE = 1.5      # % base breakaway (long return) chance
RETURN_BREAKAWAY_PER_SPEED = 0.15  # added breakaway % per speed point above the pivot
RETURN_BREAKAWAY_MAX = 8         # cap on breakaway chance
RETURN_BREAKAWAY_MEAN = 18       # mean EXTRA yards a breakaway adds (exponential tail);
                                 # added on top of the base return, then clamped to the
                                 # field — so a breakaway rarely reaches the end zone
                                 # unless the recovery was already deep (keeps TDs rare)
RETURN_INT_SPOT_BY_DEPTH = {     # where an INT is caught (air yards), by pass depth
    # ⚠️ 'deep' WAS MISSING, so every deep pick fell through to the caller's (0, 8) default
    # and was spotted at the line rather than 27 yards downfield — the deepest throw in the
    # game returned the WORST field position of any interception. Harmless only while deep
    # picks were rare; it scales with the deep INT rate.
    'short': (0, 6), 'medium': (4, 14), 'long': (10, 28), 'deep': (18, 38),
    'hailMary': (15, 45),
}

# ── Blocked kicks (FG / punt) ───────────────────────────────────────────────
# Rare special-teams blocks. The defense recovers at the line of scrimmage and
# can run it back (reuses the return model above). Geometry makes blocked-punt
# scoop-and-scores likelier than blocked FGs — a punting team is backed up, so
# the return to the end zone is short. Tuned for a handful of blocks per league
# season; flip the ENABLED flags to disable.
FG_BLOCK_ENABLED = True
FG_BLOCK_CHANCE = 0.25     # % of FG attempts blocked
PUNT_BLOCK_ENABLED = True
PUNT_BLOCK_CHANCE = 0.1    # % of punts blocked (punts are far more frequent than FGs)

# ── RB pass option (safety-valve checkdown) ─────────────────────────────────
# RBs catch passes: a dump-off to the back when the QB is about to be sacked, or
# when no one downfield is open (instead of throwing it away). Resolves as a short
# completion to the RB — the RB stat + fantasy plumbing already supports receiving,
# so pass-catching backs get realistic receiving production. Keep volume modest (a
# few catches a game). Flip RB_CHECKDOWN_ENABLED to disable.
RB_CHECKDOWN_ENABLED = True
RB_CHECKDOWN_PRESSURE_CHANCE = float(_os.environ.get('FLOOS_CHECKDOWN', '12'))   # % of would-be sacks dumped to the RB instead
RB_CHECKDOWN_OPEN_CHANCE = 55       # % of "no one open" dropbacks checked down to the RB
RB_CHECKDOWN_BASE_YAC = 3.5         # mean YAC on a dump-off at RB speed pivot 78
RB_CHECKDOWN_YAC_PER_SPEED = 0.12   # mean YAC added per RB speed point above 78
# Designed RB screen — a called play (not a pressure reaction) on clean dropbacks.
# Blockers set up out front, so screens carry more YAC upside than a dump-off.
RB_SCREEN_ENABLED = True
RB_SCREEN_CHANCE = 1                # % of clean (non-pressure) dropbacks that are a screen
RB_SCREEN_BASE_YAC = 5.5           # mean YAC on a screen at RB speed pivot 78

# Power-Up Shop
# RETIRED (fantasy/cards fusion): roster swaps are gone, so Dispensation has nothing
# to grant. Kept for display of any historical purchases; removed from POWERUP_CATALOG
# so it can't be bought.
POWERUP_EXTRA_SWAP = {
    "slug": "extra_swap",
    "displayName": "Dispensation",
    "description": "+1 roster swap to make an additional player change.",
    "price": 50,
}
# RETIRED (owner, 2026-11-18): Annulment is no longer needed. Removed from
# POWERUP_CATALOG so it can't be bought; kept for display of historical purchases.
# Overrides already written still apply to the week they were bought for.
POWERUP_MODIFIER_NULLIFIER = {
    "slug": "modifier_nullifier",
    "displayName": "Annulment",
    "description": "Your cards operate under Steady (no modifier effect) this week.",
    "price": 60,
}
# RETIRED (fantasy/cards fusion): the FLEX slot is now unlocked by Accession
# (temp_card_slot) or an MVP card, so Conscription is redundant. Kept for display of
# any historical purchases; removed from POWERUP_CATALOG so it can't be bought.
POWERUP_TEMP_FLEX = {
    "slug": "temp_flex",
    "displayName": "Conscription",
    "description": "Adds a FLEX roster slot (any position) for 4 weeks.",
    "price": 200,
    "durationWeeks": 4,
    "seasonLimit": 2,
}
POWERUP_TEMP_CARD_SLOT = {
    "slug": "temp_card_slot",
    "displayName": "Accession",
    "description": "Unlocks the FLEX lineup slot (any position) for 4 weeks.",
    "price": 200,
    "durationWeeks": 4,
    "seasonLimit": 2,
}

POWERUP_FORTUNES_FAVOR = {
    "slug": "fortunes_favor",
    "displayName": "Patronage",
    "description": "Boosts all chance card trigger rates by 10% for 3 weeks.",
    "price": 125,
    "durationWeeks": 3,
    "seasonLimit": 2,
}

POWERUP_INCOME_BOOST = {
    "slug": "income_boost",
    "displayName": "Endowment",
    "description": "+25% on all Floobit income (fantasy, pick-em, showcase, and supporter dividends) for 4 weeks.",
    "price": 100,
    "durationWeeks": 4,
    "seasonLimit": 2,
    # Flat +25% on anything credited while active, applied at the bank
    # (CurrencyRepository.addFunds). See INCOME_BOOST_MULTIPLIER.
    "boostMultiplier": INCOME_BOOST_MULTIPLIER,
}

# extra_swap + temp_flex retired in the fantasy/cards fusion, modifier_nullifier
# (Annulment) on 2026-11-18 (see notes above). Not listed here so the shop never
# offers them; their defs remain for historical display.
POWERUP_CATALOG = {
    "temp_card_slot": POWERUP_TEMP_CARD_SLOT,
    "fortunes_favor": POWERUP_FORTUNES_FAVOR,
    "income_boost": POWERUP_INCOME_BOOST,
}

# ⚠️ EDITION ELIGIBILITY: a strong previous season opens every edition, whatever the
# rating. Measured on season 20, diamond-eligible BY RATING was six players of 192 — QB 1
# / RB 1 / WR 3 / TE 0 / K 1 — and a one-player bucket mints that bucket's ENTIRE effect
# set onto that one man, so at diamond the card simply is the player. Diamond TE had
# nobody, making every TE-exclusive diamond effect unmintable.
#
# 90 is roughly the p90 of the previous-season performance distribution (median 80, p90
# 93). It takes diamond from 6 players to 37 while moving prismatic only 53 -> 66 — the
# change lands almost entirely on the tier whose scarcity is pathological.
#
# ⚠️ It cannot inflate diamond SUPPLY: `_weightedDraw` rolls the EDITION from packWeights
# first and only then picks a template within it, so rates are independent of pool size.
# It changes what a diamond DEPICTS — stage two weights by `120 - rating`, so a 65 is
# about twice as likely to be drawn within the tier as a 94.
EDITION_ELIGIBILITY_PERF_BAR = 90

# ─── Synth Components ────────────────────────────────────────────────────────
# The consumable that gates synthetic cards: graft any effect onto any player's base
# card. Named for the family it joins — the chrome plan already writes "chrome
# components" throughout, so this is synth joining an existing vocabulary rather than
# coining one.
#
# ⚠️ IT STACKS ON `TRANSPLANT_COST_BY_EDITION`, IT IS NOT A FEE. Floobits accumulate, so
# a price can never cap grinding; a per-day item makes the real constraint DAYS ELAPSED.
# A diamond build therefore costs SYNTH_COMPONENT_PRICE + 180.
#
# ⚠️ "2 PER DAY" IS 8 A SEASON, NOT 56, and the number wants choosing on purpose because
# it reads like an order of magnitude more than it is. The regular season is FOUR real
# calendar days (28 weeks at 7 rounds a day, cross-day boundaries at weeks 8/15/22) and
# `shop_repository._dailyResetBoundary` resets per calendar day. Against a seven-slot
# lineup that is one full lineup's worth a season, if you spend every day and miss none.
# Want a lineup plus room to iterate? The number is 3.
#
# ⚠️ EVERY BUILD ALSO BURNS A PULLED DONOR, so for a newer user donors bind long before
# the daily cap does and they will never see it. The gate lands on deep collections —
# the right shape, given the friction this feature answers was reported by new users, but
# it is also why the Floobit price stays modest. Measured against a median user-week of
# 84 F and Accession at 200 F (which buys a whole lineup slot for four weeks, where this
# buys one card).
SYNTH_COMPONENT_SLUG = 'synth_component'
# ⚠️ "SYNTHESIS", NOT "SYNTH" (owner). The family will hold Chrome Components too, so the
# user-facing name has to say WHICH kind it is and say it in full — "Synth" reads as an
# abbreviation of the card type ("a synth component" sounds like a part OF a synthetic)
# rather than as the process it pays for. The SLUG stays `synth_component`: it is a
# database key with rows already written against it, and renaming it would need a
# migration to buy nothing.
SYNTH_COMPONENT_NAME = 'Synthesis Component'
SYNTH_COMPONENT_PRICE = 80
SYNTH_COMPONENT_DAILY_LIMIT = 2
# ⚠️ ACHIEVEMENT GRANTS BYPASS THE DAILY CAP — a burst of completions arrives at once and
# the shop's day boundary cannot see it. Measured on production, an engaged user finishes
# ~2 of the 13 guidance capstones a season (36% finish none, and the tail reaches 9), so
# one per capstone is self-limiting; this caps the tail at 4 rather than 9 without
# touching the typical player. ⚠️ Widening the grant list later IS a change to this cap,
# whether or not it gets discussed as one.
SYNTH_COMPONENT_ACHIEVEMENT_CAP = 4
# ⚠️ ANTI-HOARD: A HOLDING CAP ON WHAT CAN BE BOUGHT, NOT ON WHAT CAN BE HELD.
# The shop refuses to sell while a user is already sitting on this many unspent
# components; achievement grants are NEVER refused, because a reward the game promised
# must not evaporate because the shop is full.
#
# ⚠️ HOARDING IS ALREADY EXPENSIVE, WHICH IS WHY THE CAP CAN BE GENEROUS. A synthetic
# only scores in the weeks it is EQUIPPED, so a component spent in week 1 buys 28 weeks
# of that card and one spent in week 22 buys 7. Sitting on components is paying full
# price for a card and then leaving it in the box. And the shop allowance does not
# accumulate on its own — `getPurchasesToday` counts purchases since the day boundary,
# so a user who skips a day does not get four the next.
#
# What the cap actually removes is the INFORMATION play: buy early, watch who is
# producing, then build a whole lineup at once late with hindsight the pacing was meant
# to deny. At 3 a user can still bank toward one expensive build; they cannot bank a
# lineup.
SYNTH_COMPONENT_HOLD_CAP = 3

# Shop reroll (not a powerup — lives in the Daily Selection section)
SHOP_REROLL_BASE_COST = 10
SHOP_REROLL_COST_INCREMENT = 5   # Each reroll costs 5 more than the last
SHOP_REROLL_FREE_PER_DAY = 1     # the first reroll of each shop day costs nothing


def shopRerollCost(rerollCount: int) -> int:
    """Cost of the NEXT featured-card reroll, given how many have been used today.

    ⚠️ THE FIRST REROLL OF THE DAY IS FREE, AND IT IS THE REPLACEMENT FOR THE DAILY
    AUTO-REFRESH, not a bonus on top of it. The shop used to repopulate its card slate on
    its own every day, which meant a user saving up for a specific single would find it
    simply gone the next morning — reported as the shop "making the card they're trying to
    buy disappear". The slate now persists until the user chooses to change it, and the
    free reroll is what lets them change it without paying to undo an unwanted refresh.

    The paid ladder is unchanged, just shifted one place right: free, then 10, 15, 20 ...
    So a user who rerolls once a day never pays, and someone churning the shelf inside a
    single day pays exactly what they used to from their second roll on.
    """
    paid = max(0, rerollCount - SHOP_REROLL_FREE_PER_DAY)
    if rerollCount < SHOP_REROLL_FREE_PER_DAY:
        return 0
    return SHOP_REROLL_BASE_COST + paid * SHOP_REROLL_COST_INCREMENT

# Themed pack rotation reroll — pricier than the featured-card reroll because
# the rotation pool includes the higher pack tiers. Rerolling for a premium pack
# should be a real commitment, but not a wall.
THEMED_PACK_REROLL_BASE_COST = 35
THEMED_PACK_REROLL_COST_INCREMENT = 20

# ---- Card Upgrade Tiers (Level Up) ----
# Cards level I->IV (tier 1->4) by feeding ONE same-effect duplicate + Floobits.
# Same effect ⇒ same edition (effects are edition-locked), so the duplicate is a
# free rarity gate. Tier is per-instance, seasonal (expires with the card unless
# vaulted). Tune all of the below via simcheck_cards_v3.
CARD_TIER_MAX = 4
# Single value multiplier on a card's OWN output (FP / FPx-delta / Floobits).
CARD_TIER_MULT = {1: 1.0, 2: 1.15, 3: 1.32, 4: 1.5}
# Structural cards produce no own output (isAmplifier / isAdvantage) — leveling
# them adds a flat per-tier dividend instead. Sized PER EDITION to land near that
# edition's output band at max tier, so a fully-upgraded card is worth the cost
# (a Diamond should pay Diamond-band FP, not a flat 55). FP for FP/FPx-side
# cards, Floobits for floobit-output ones.
CARD_TIER_DIVIDEND_FP = {
    "metallic":        {1: 0, 2: 12, 3: 24, 4: 36},
    "holographic": {1: 0, 2: 18, 3: 34, 4: 52},
    "prismatic":   {1: 0, 2: 26, 3: 48, 4: 72},
    "diamond":     {1: 0, 2: 34, 3: 60, 4: 90},
}
CARD_TIER_DIVIDEND_FLOOBITS = {
    "metallic":        {1: 0, 2: 8,  3: 16, 4: 24},
    "holographic": {1: 0, 2: 11, 3: 21, 4: 32},
    "prismatic":   {1: 0, 2: 14, 3: 27, 4: 40},
    "diamond":     {1: 0, 2: 18, 3: 34, 4: 50},
}
# Floobit cost to perform the upgrade INTO a tier (I->II uses [2], etc.), before
# the edition multiplier. Escalating so maxing is a multi-week sink (the
# same-effect duplicate requirement is the primary gate), but cut next-season
# alongside the broader economy pass — a Diamond T4 was ~1080 F. Mults chosen so
# base×mult lands on a round 5 at every tier (e.g. Diamond: 80/240/560).
CARD_TIER_UPGRADE_COST = {2: 50, 3: 150, 4: 350}
CARD_TIER_EDITION_COST_MULT = {
    "metallic": 1.0, "holographic": 1.2, "prismatic": 1.4, "diamond": 1.6,
}

# ─── Effect Transplant ("The Transplant") ────────────────────────────────────
# Graft one card's effect onto another player card you own. Both cards must be the
# SAME edition and SAME position; the target keeps its identity + upgrade tier and
# takes on the donor's effect (re-scaled to the target's rating), the donor is
# consumed. Cost scales with edition — the pricier the effect, the pricier the move.
# ('metallic' slug = the Metallic display edition; the 'base' no-effect floor can't transplant.)
TRANSPLANT_COST_BY_EDITION = {
    "metallic": 40, "holographic": 70, "prismatic": 120, "diamond": 180,
}

# ─── Card Showcase (seasonal collection payout) ──────────────────────────────
# An 8-slot showcase filled from the permanent Vault. Scored each season into a
# letter grade (F→S) that pays out flat Floobits at season end, then clears.
# Scoring is hidden (grade + named sets only) — see showcaseManager. All values
# below are owner-approved starting points; tune via /simcheck before balancing.
SHOWCASE_SLOTS = 8
# Per-card base = EDITION_POINTS × recency + Σ CLASSIFICATION_POINTS, ×tier mult.
SHOWCASE_EDITION_POINTS = {"metallic": 1, "holographic": 4, "prismatic": 12, "diamond": 30}
# `enshrined` = a Hall of Fame showpiece. Highest classification points because
# induction is the terminal accolade and the card can never be fielded — the
# Showcase is the only place it earns anything.
# NOTE: the showcase SET named "Hall of Fame" (8 MVP/Champion/All-Pro cards)
# predates this and is a DIFFERENT thing. Key deliberately `enshrined` rather
# than `hall_of_fame` so the two never collide in code; the set's display name
# is the collision that remains and wants an owner call.
# Editions a Hall of Fame showpiece is minted in. Deliberately the top tiers
# only — an enshrined player does not get a common print.
SHOWPIECE_EDITIONS = ("prismatic", "diamond")

SHOWCASE_CLASSIFICATION_POINTS = {"rookie": 5, "all_pro": 10, "champion": 12, "mvp": 20,
                                  "enshrined": 26}
# Recency: newer cards pay more, keyed by card age (seasons old). Newest score full;
# older cards taper but stay meaningfully valuable (the decline was too aggressive
# before — old cards fell off a cliff). Ages past the table use the floor. Non-linear
# on purpose (a flat per-season step can't do this).
SHOWCASE_RECENCY_BY_AGE = {0: 1.0, 1: 0.9, 2: 0.75, 3: 0.6}
SHOWCASE_RECENCY_FLOOR = 0.5   # 4+ seasons old — keep a strong floor so old cards still count
# Upgrade tier lifts a card's showcase value: ×(1 + (tier−1) × THIS).
SHOWCASE_TIER_BONUS_PER_LEVEL = 0.15
# Set bonuses are FLAT completion rewards that ADD into one multiplier:
# score = Σ cardPoints × (1 + Σ bonuses), with the sum capped here so stacked sets
# can't run away. Card quality is already priced into cardPoints (edition/recency/
# tier), so a completed set pays its full bonus regardless of the editions in it.
# Cap on stacked set bonuses. Lowered 1.5 -> 1.10 (owner, 2026-08-02) so no build
# holds S into a second season. At 1.5 the best real showcase (base 363) scored
# 908 fresh and 817 a week later, both S; at 1.10 it scores 762 then 686, so S
# lasts exactly one season and staying there means adding cards.
#
# 1.20 was tried first and is NOT enough — it still lands 719 at age 1, above the
# 700 S line. The curve is steep here, hence the precise value.
#
# Recency was deliberately NOT touched: the Collection Pack exists for collectors,
# and cutting old-card value would work against it. This dial does the job on its
# own without devaluing anything anyone owns.
#
# Trade-off, stated plainly: a typical 3-set stack is +105%, just under this cap,
# so a 4th set now adds almost nothing. Diminishing returns is the intent of
# having a cap at all, but if the 4-set diamond route should feel meaningfully
# better than three sets, the individual bonuses want scaling down rather than
# the cap coming further in.
SHOWCASE_MAX_SET_BONUS = 1.10
# Classification rarity ladder — how likely each accolade combination is to be
# DRAWN, relative to an undecorated card at 100. Owner's order, least to most
# rare: AP -> CH -> MVP -> AP/CH -> AP/MVP -> CH/MVP -> AP/CH/MVP.
#
# Before this, draw odds keyed on edition and player rating only, so a
# triple-crown card was exactly as likely as a plain All-Pro of the same
# edition — the pool's natural scarcity was the only thing making decorated
# cards rare, and in the collection pool that scarcity doesn't match the ladder
# (mvp_all_pro sits at 9.4% while all_pro_champion is 8.2%).
#
# Keyed by the SET of tags, not the joined string: the strings are ordered
# inconsistently ('mvp_all_pro' vs 'all_pro_champion') and matching them
# literally would silently miss combinations.
CLASSIFICATION_DRAW_WEIGHTS = {
    frozenset({'all_pro'}):                     100,
    frozenset({'champion'}):                     70,
    frozenset({'mvp'}):                          45,
    frozenset({'all_pro', 'champion'}):          25,
    frozenset({'mvp', 'all_pro'}):               14,
    frozenset({'mvp', 'champion'}):               8,
    frozenset({'mvp', 'all_pro', 'champion'}):    4,
}
CLASSIFICATION_TAGS = ('mvp', 'champion', 'all_pro')

# Rookie legacy premium — a rookie card is worth what the player BECAME.
#
# Real card collecting works this way round: a rookie card of a future great is
# the prize, precisely because nobody knew at the time. The scoring model had the
# opposite instinct (rookie = 5 points, the lowest classification, then decaying
# with age), so rookie cards meant nothing. This is applied ONLY to rookie cards —
# MVP / Champion / All-Pro keep exactly the values they already had.
#
# Counted from the player's career AFTER that rookie season, so the premium is
# genuinely "what they went on to do".
SHOWCASE_ROOKIE_LEGACY = {
    "hof": 30,        # inducted — the terminal accolade
    "mvp": 12,        # per MVP
    "all_pro": 5,     # per All-Pro season
}
SHOWCASE_ROOKIE_LEGACY_CAP = 60   # a rookie card can't outrun a full diamond MVP by much
# Score → grade (first threshold the score meets, scanning high to low).
# Calibrated against target card-quality profiles + the real season-9 showcases.
# The top grades demand QUALITY (fresh, high-edition, decorated cards), not
# volume or holo set-stacking — edition-scaled sets + steep recency see to that:
#   F/D/C  random accumulation (casual→F/D, regular→D, dedicated/whale→C)
#   B      a deliberately curated showcase, even of holos (full sets)
#   A      a strong fresh showcase (8 decorated prismatics, 8 bare diamonds,
#          or a few decorated diamonds among prismatics)
#   S      ~5-6+ fresh decorated diamonds (compound classifications) — the
#          collector trophy, reached via the collectible shop over time
# S is set so a strong-but-imperfect diamond showcase clears it (not a perfect
# 8/8), since only ~18 players can ever be a decorated diamond — assembling 8
# fresh would be unattainable. Re-featuring last season's diamonds (all 1 yr
# old, ×0.85) still grades well; two seasons old falls off (the recency cliff).
SHOWCASE_GRADE_THRESHOLDS = [
    ("S", 700), ("A", 480), ("B", 240), ("C", 120), ("D", 45), ("F", 0),
]
# Grade is now a legible LABEL only (it no longer sets the payout) — the showcase
# pays a WEEKLY DIVIDEND scaled continuously by the live score, not a flat lump.
#
# Weekly dividend = round(SHOWCASE_DIVIDEND_RATE × finalScore), paid every regular-
# season week (28 weeks) off whatever is featured that week. Calibrated so a
# sustained top showcase earns roughly the OLD end-of-season lump across a full
# season, but the top end is now rewarded above the old flat cap (a perfect S
# out-earns a barely-S one). Reference points at this rate (×28 weeks, if held all
# season): D-entry (45)≈164F, C-entry (120)≈437F, B-entry (240)≈874F, A-entry
# (480)≈1747F, S-entry (700)≈2548F, perfect-ish (~1000)≈3640F. Realized totals run
# lower since the showcase is empty/partial early-season. Re-tune via
# tune_showcase.py / simcheck.
SHOWCASE_DIVIDEND_RATE = 0.13

# Swap cycle length (weeks) — used for All-Pro grant cadence and testing-mode daily limits
SWAP_CYCLE_WEEKS = 7

# ⚠️ HOW SOON THE NEXT GAME DAY OPENS. A game day is 7 rounds on the hour, 12:00-18:00
# ET; the next day's first round is 12:00 ET, so a cross-day boundary is an 18-hour gap.
# This is the lead BEFORE that next kickoff at which the week rolls over — which is what
# publishes the next day's slate for pick-em and advances `shopDay` for the pack rotation.
#
# 1020 = 17h, i.e. 19:00 ET the evening before, roughly 15 minutes after the day's last
# game ends. It was 480 (8h), which lands at 04:00 ET on the game day itself — so the next
# slate stayed hidden for ~9 hours after the day's games finished, which is what users
# reported. ⚠️ Both this file and the engine comment described 480 as "the prior evening";
# it never was. Measured against the real schedule, 480 -> 04:00 ET, 1020 -> 19:00 ET.
#
# ⚠️ Do NOT raise this past ~1035 (18:45 ET). The lead is measured back from kickoff, and
# the day's last game starts at 18:00 ET; a round must finish inside 45 minutes because
# the intra-day rollover is 15 minutes before the next hourly round. Past that the rollover
# time lands while the final game is still being played. It is self-limiting rather than
# unsafe — the wait no-ops when its moment has already passed, so the rollover simply
# happens as soon as the slate finishes — but the intent is a real buffer, not a race.
#
# ⚠️ DST-STABLE, unlike a fixed UTC hour: the lead is subtracted from an ET-anchored
# kickoff, so 1020 is 19:00 ET in both EDT and EST.
CROSS_DAY_ROLLOVER_LEAD_MINUTES = 1020

# ⚠️ THE SEASON OPENS THE EVENING BEFORE IT PLAYS, like every other day boundary in the league
# (owner, 2026-09-13). It used to open at 04:00 ET Monday -- four hours before nobody is awake
# and eight before the first kickoff -- so the schedule, the shop's first day and the opening
# rule ballot all appeared in the middle of the night. 19:00 ET Sunday is the SAME moment the
# cross-day rollover already lands on (`CROSS_DAY_ROLLOVER_LEAD_MINUTES`, 17h back from a 12:00
# ET kickoff), so a new season now opens exactly like a new game day.
#
# ⚠️ THIS IS THE ANCHOR, NOT THE FIRST KICKOFF. Week 1 still kicks at 12:00 ET Monday --
# `seasonManager._firstGameDate` derives day 0 as the Monday on or after the anchor, so the
# anchor's own weekday and hour cannot move the schedule.
# ⚠️ THE ANCHOR IS DERIVED FROM THE FIRST GAME DAY, NOT STATED INDEPENDENTLY, and stating it
# independently cost a week of production (2026-09-13). It was `SEASON_START_WEEKDAY = 6` /
# `SEASON_START_HOUR_ET = 19` with the helper answering "the next Sunday 19:00 ET that has not
# passed". At 22:33 on a Sunday that is SEVEN DAYS AWAY, so a deploy landing late on a Sunday
# evening anchored season 6 to the FOLLOWING Sunday and pushed its first game day from Monday
# the 14th to Monday the 21st. The old code could not do this: it asked for "this Monday
# 04:00" and simply landed slightly in the past.
#
# ⚠️ THE ANCHOR MAY BE IN THE PAST AND THAT IS CORRECT. It is the moment the league OPENS --
# 17 hours before the first kickoff -- so once the offseason finishes, the imminent Monday is
# the first game day whether or not 19:00 the night before has already gone. Deriving it means
# the 19:00 ET Sunday figure falls out of `CROSS_DAY_ROLLOVER_LEAD_MINUTES` instead of being a
# second copy of it that can drift.
SEASON_FIRST_GAME_WEEKDAY = 0    # Monday (Monday=0, matching datetime.weekday())
SEASON_FIRST_KICKOFF_HOUR_ET = 12   # mirrors getWeekStartTime's startTimeHoursList[0]

# ⚠️ THERE IS NO `DAILY_RESET_HOUR_UTC` ANY MORE, AND REINTRODUCING ONE REOPENS A BUG.
# The shop's daily allowances (reroll costs, per-day buy limits) used to reset at a fixed
# UTC hour while the pack rotation followed the week rollover above — two boundaries for
# one "shop day". They drifted apart the moment the clocks changed: under EST the rollover
# lands at 12:00 + 5 - 17h = 00:00 UTC, exactly the old constant, so the two agreed and
# the fixed hour looked correct; under EDT the rollover is 23:00 UTC and the reset stayed
# at 00:00, leaving a ONE-HOUR WINDOW each game day, 19:00-20:00 ET, where the new day's
# packs were on sale beside yesterday's reroll prices. Reported by a user in exactly those
# terms.
#
# The boundary is now DERIVED from the lead above by `shop_repository._dailyResetBoundary`,
# so both halves of the shop refresh at one instant and move together if the lead moves.
# The old note here said a fixed UTC hour cannot track an ET-anchored schedule and
# concluded that the hour needed slack; the right conclusion was to stop using an hour.

# ─── GM Mode ────────────────────────────────────────────────────────────────────

# RETIRED (plan step 7). The binding fan votes are gone — the GM brain decides
# roster moves and gmTurnover decides coach changes. Kept as an empty set so any
# stray reader degrades to "no vote types" rather than an AttributeError.
GM_VOTE_TYPES: set = set()

# Cost per vote (Floobits)
# ── Discord name submissions (/name) ──────────────────────────────────────────
# Suggested names wait in `name_submissions` for admin approval; only Discord-LINKED
# users may submit. The cap is per user and counts only PENDING rows, so approving or
# rejecting frees a slot back up — it throttles a flood without punishing a regular
# contributor whose suggestions keep getting used.
NAME_SUBMISSION_PENDING_CAP = 10
NAME_SUBMISSION_MIN_LENGTH = 2
NAME_SUBMISSION_MAX_LENGTH = 60
# How close two names must read before the admin name tools flag them (`name_similarity`,
# 0..1 on the normalized base name). 0.8 catches one-letter swaps ("Bob Smith" / "Rob
# Smith" 0.89) and a shared surname with a near first name ("John Smith" / "Jane Smith"
# 0.80), and leaves a shared surname alone ("Bob Smith" / "Al Smith" 0.71).
NAME_SIMILARITY_THRESHOLD = 0.8

GM_VOTE_COST = {
    "fire_coach": 15,
    "cut_player": 10,
    "resign_player": 10,
    "sign_fa": 12,
    "hire_coach": 10,
}

# Action weight for threshold calculation
GM_VOTE_WEIGHT = {
    "fire_coach": 1.5,
    "cut_player": 1.0,
    "resign_player": 0.75,
    "sign_fa": 1.0,
    "hire_coach": 1.0,
}

# Base minimum votes required (floor of threshold)
GM_VOTE_BASE_MIN = {
    "fire_coach": 3,
    "cut_player": 2,
    "resign_player": 2,
    "sign_fa": 2,
    "hire_coach": 2,
}

# Fire / cut / resign pass threshold as a fraction of the team's active fanbase.
# net (yea − nay) votes must reach ceil(fanCount × GM_PASS_FRACTION) to pass —
# a majority of the fanbase, not the whole of it. 0.5 = simple majority; raise
# toward 1.0 for a stricter near-consensus bar. ceil() keeps a tiny fanbase
# honest (e.g. 1 fan still needs net 1). Single-vote means each fan contributes
# at most ±1, so this is a genuine "majority of fans agree" gate.
GM_PASS_FRACTION = 0.5

# Per-user GM limits.
#
# LEGACY: the per-season / per-type / per-target caps below are retired. The
# single-vote model (one vote per fan per target, withdraw to change, flat
# per-vote cost) replaced hard caps entirely, so nothing in the live vote path
# reads these anymore. Kept defined only so any stray importer doesn't break.
GM_VOTES_PER_SEASON = 20
GM_VOTES_PER_TYPE = {
    "fire_coach":     4,
    "hire_coach":     4,
    "resign_player":  8,
    "cut_player":     8,
    "sign_fa":        8,
}
GM_VOTES_PER_TYPE_DEFAULT = 4
GM_VOTES_PER_TARGET = 4

# Tribune secret achievement: cast this many GM votes in a single season. Under
# single-vote a fan votes at most once per decision, so a season's ceiling is
# roughly their team's slate (~6 roster calls plus the coach). 6 reads as
# "voted on basically everything" while staying reachable across seasons.
GM_TRIBUNE_VOTE_THRESHOLD = 6

# Front Office voting window opens at this week. Before this, GM vote UIs show
# a "convening..." state. Mirrors the frontend const GM_ACTIVE_WEEK in
# FrontOfficePanel.tsx — keep them in sync.
GM_ACTIVE_WEEK = 22

# ── Fan-voted awards (MVP & Hall of Fame) — see docs/AWARDS_VOTING_PLAN.md ──
# Voting is free. Below the quorum (and in fast/sim modes, where no one votes),
# the awards fall back to the algorithm: value-metric MVP, HoF-points induction.
AWARD_MVP_QUORUM = 3                # FLOOR for distinct voters before the fan MVP stands
AWARD_MVP_BALLOT_SIZE = 5   # top N players overall on the MVP ballot (by mvpScore)
AWARD_HOF_QUORUM = 3                # FLOOR for distinct voters before fan induction stands
# Quorum scales with engagement: required voters = max(floor, ceil(activeUsers ×
# this fraction)), where active users = the recent-login + engaged base the
# anomaly threshold uses (anomalyManager._countActiveUsers).
AWARD_QUORUM_ACTIVE_FRACTION = 0.20
# Points needed to make the BALLOT. Lowered 10 -> 6 (owner, 2026-08-02): being on
# the ballot only means fans get to consider you, and the approval floor is the
# real filter. A tight pre-filter just shrinks the electorate's choices, which is
# the opposite of what a fan vote wants.
AWARD_HOF_BALLOT_PREFILTER = 6
AWARD_HOF_CLASS_CAP = 5             # max inductions per season
AWARD_HOF_BALLOT_TENURE = 5         # seasons a candidate stays on the ballot before being dropped
AWARD_HOF_APPROVAL_FRACTION = 0.5   # fraction of HoF voters who must approve to be induct-eligible
AWARD_HOF_AUTO_INDUCT_POINTS = 40   # below quorum, only auto-induct slam-dunks at/above this _computeHofPoints
                                    # (multiple MVPs/rings/records). Merely-qualified players (>=22) need fan votes.

# FA ballot
GM_FA_BALLOT_COST = 15
GM_FA_BALLOT_MAX_RANKINGS = 18  # 6 roster slots × 3 ranked candidates each

# Rookie draft ballot — single flat cost (GM_VOTE_COST is a per-type dict and
# doesn't fit here). Slightly cheaper than FA ballot since it's a lower-stakes
# preference than a full FA requisition.
GM_ROOKIE_BALLOT_COST = 10

# FA voting window duration (seconds)
GM_FA_WINDOW_FAST = 30
GM_FA_WINDOW_SEQUENTIAL = 180  # 3 minutes (for testing)
GM_FA_WINDOW_SCHEDULED = 64800  # 18 hours

# Threshold formula: threshold = max(baseMin, ceil(engagedFans * factor * weight))
# "Engaged fans" = users with favorite_team_id who cast ≥1 GM vote this season
GM_THRESHOLD_USER_FACTOR = 0.35

# Probability: at threshold = 45%, linear to 100% at 2x threshold. Hitting
# 2× threshold is the UI-maxed scenario — making that deterministic avoids
# the "I hit the vote ceiling and it still failed" bad UX.
GM_PROB_BASE = 0.45
GM_PROB_RANGE = 0.55
GM_PROB_CAP = 1.0

# Minimum ballot appearance rate for a player to be an eligible directive target
GM_FA_MIN_APPEARANCE_PCT = 0.25

# Coach pool
GM_COACH_POOL_SIZE = 5

# ─── Pick-Em ("Prognostications") ────────────────────────────────────────────

PICKEM_CORRECT_REWARD = 5           # (Legacy) Floobits per correct pick
PICKEM_CLAIRVOYANT_THRESHOLD = 80    # Points threshold for Clairvoyant bonus. Favorites pay <1.0x (0.5/winProb), so a perfect 12-game week scores ~83-103 and most great weeks land 70-90. Was 96 — unreachable, since even a flawless week often fell short. 80 makes a perfect week always clear it and lands ~top 8-13% of strong weeks.
PICKEM_CLAIRVOYANT_BONUS = 35       # Bonus Floobits when threshold is met (was 25, bumped 40% in v0.16.1 economy pass)

# Points-based system (v2)
PICKEM_BASE_POINTS = 10              # Max points per correct pick (pre-game)
PICKEM_QUARTER_MULTIPLIERS = {       # Multiplier by game quarter at time of pick
    0: 1.0,   # Pre-game (Scheduled status)
    1: 0.8,   # Q1
    2: 0.6,   # Q2
    3: 0.4,   # Q3
    4: 0.2,   # Q4
    5: 0.1,   # OT
}
PICKEM_POINTS_TO_FLOOBITS = 0.65    # 1 point = 0.65 Floobits (was 0.5, bumped 30% in v0.16.1 economy pass)
PICKEM_WEEKLY_PRIZES = {1: 20, 2: 13, 3: 7}    # was {15, 10, 5}
PICKEM_WEEKLY_TOP_PCT = 0.25
PICKEM_WEEKLY_TOP_PCT_PRIZE = 4                 # was 3
PICKEM_SEASON_PRIZES = {1: 100, 2: 65, 3: 33}  # was {75, 50, 25}
PICKEM_SEASON_TOP_PCT = 0.25
PICKEM_SEASON_TOP_PCT_PRIZE = 13                # was 10

# Playoff bracket challenge — floobit prizes by final rank (one-time/season).
PLAYOFF_BRACKET_PRIZES = {1: 120, 2: 75, 3: 40}
PLAYOFF_BRACKET_TOP_PCT = 0.25
PLAYOFF_BRACKET_TOP_PCT_PRIZE = 15

# Win-probability multiplier (applies at any pick time)
PICKEM_UNDERDOG_MAX = 3.0           # Max multiplier for extreme underdogs
PICKEM_FAVORITE_MIN = 0.4           # Floor multiplier for heavy favorites
PICKEM_UNDERDOG_EXPONENT = 1.2     # Power applied to underdog multipliers (>1 = EV edge)

# Certainty-adjusted decay
PICKEM_MIN_DECAY_FRACTION = 0.3     # 30% of normal decay applies even in close games


def calculateWinProbMultiplier(pickedWinProb):
    """Calculate payout multiplier from picked team's win probability (0.0-1.0).
    Underdogs (< 50%) get > 1.0x bonus with EV edge via exponent.
    Favorites (> 50%) get < 1.0x penalty at exactly fair odds."""
    baseMult = 0.5 / max(pickedWinProb, 0.01)
    if baseMult > 1.0:
        rawMult = baseMult ** PICKEM_UNDERDOG_EXPONENT
    else:
        rawMult = baseMult
    return round(max(PICKEM_FAVORITE_MIN, min(PICKEM_UNDERDOG_MAX, rawMult)), 2)


def calculateUnderdogMultiplier(homeElo, awayElo, pickedIsHome):
    """Calculate payout multiplier from pre-game ELO.
    Underdogs get up to PICKEM_UNDERDOG_MAX, favorites down to PICKEM_FAVORITE_MIN."""
    eloDiff = homeElo - awayElo
    homeWp = 1.0 / (1.0 + 10 ** (-eloDiff / 400))
    pickedWp = homeWp if pickedIsHome else (1.0 - homeWp)
    return calculateWinProbMultiplier(pickedWp)


def calculateCertaintyMultiplier(quarter, homeWinProb):
    """Calculate points multiplier adjusted for game certainty.
    Close games retain more value; blowouts decay faster. Pre-game always 1.0."""
    if quarter == 0:
        return 1.0
    baseMult = PICKEM_QUARTER_MULTIPLIERS.get(quarter, 0.2)
    certainty = min(1.0, max(0.0, abs(homeWinProb - 50.0) / 50.0))
    fullDecay = 1.0 - baseMult
    effectiveDecay = fullDecay * (PICKEM_MIN_DECAY_FRACTION + (1.0 - PICKEM_MIN_DECAY_FRACTION) * certainty)
    return round(1.0 - effectiveDecay, 2)


# ─── Play Reactions ─────────────────────────────────────────────────────────────
# Six reactions for plays + sideline quotes. UI renders SVG icons (no emoji).

REACTION_TYPES = {"hype", "love", "wow", "laugh", "cry", "mad"}


# ─── Anomaly System / The Criticality ──────────────────────────────────────────────
# The anomaly system has three layers:
#   Layer 1 — universal cosmetic micro-glitches (fires from Stirring up)
#   Layer 2 — personality-flavored cosmetic glitches (fires from Erratic up)
#   Criticality — the dramatic event: a Core takes control and the card-bonus
#              math switches to that Core's signature equation
#
# Layer 1 + Layer 2 are PURE FLAVOR — no mechanical impact regardless of flag.
# This flag gates ONLY the Criticality event itself. When False, the aggregate
# can still climb to threshold and Core warnings/news still fire (visible
# tease), but the trigger is suppressed and the math never swaps.
#
# Roadmap (full event DEFERRED — decided 2026-06-04):
#   This season (shipping): False — the tease. Whispers, warnings, glitches, the
#     instability dial, and the near-miss SUPPRESSION cycle + Cores dialogue. The
#     full event never fires.
#   A future season (deferred, NOT the next one): flip True — the payoff. A Core
#     seizes the card-bonus math, the Reset purges the awakened, L4 control powers
#     land. Pushed back beyond the upcoming season. Do NOT enable without an
#     explicit go from the owner.
ANOMALY_CRITICALITY_ENABLED = False

# How hard a Criticality week amplifies the term its controlling Core owns (Pyre FPx,
# Cassian card flat FP, Halverson roster FP, Aris all three at the cube root). A build
# specialized in that term gains up to this many times its normal week; Aris gives every
# build between the cube root of it and its 2/3 power. Owner, 2026-10-07;
# see managers/coreEquations.py for the equations and why they replaced the exponential ones.
CRITICALITY_AMPLIFICATION = 4

# Awakened (L4) signature powers — the mechanical L4 layer (docs/AWAKENED_POWERS_PLAN.md).
# Separate gate from Criticality so the powers can be built + tested on a branch without going live.
# When False: awakening assigns no signature abilities, nothing is surfaced, no game effect.
# When True: awakened players get a fixed offensive + defensive ability + a per-game charge meter
# that fires the ability (~1-2/game), with Criticality as the overdrive. Default OFF.
ANOMALY_AWAKENED_POWERS_ENABLED = False

# Runtime anomaly-intensity presets — the 'anomaly_intensity' app_settings knob maps to one of these
# numeric multipliers, applied to the per-play glitch probability AND the per-game glitch cap. 'normal'
# is the design baseline (1.0); 'chaos' floods, 'low' dampens. Default preset is 'normal'.
ANOMALY_INTENSITY_PRESETS = {'low': 0.5, 'normal': 1.0, 'high': 2.5, 'chaos': 5.0}

# Awakened charge meter (P2) — a per-game bar per awakened player, fed by impact-weighted positive
# involvement (yards on offense, stops on defense, made kicks). Fills ~1-2x/game for a focal player;
# each fill = the signature ability is ready to fire (P3). Tuned in playtest (Criticality scales these
# up via the instability dial in P5).
AWAKENED_CHARGE_THRESHOLD = 100.0   # meter fills at this, then resets and the ability is "ready"
# Charge per PLAY THE PLAYER IS INVOLVED IN (a carry / pass attempt / reception / kick) — a FLAT amount,
# NOT scaled by yards, so a 2-yarder and a 60-yarder charge the same and game-to-game variance is low.
# Each value is the typical number of such involvements a position gets per game; the per-involvement
# charge is THRESHOLD / value, so a position fills ~once over a normal game (late), and falls short on
# a quiet game (so it can fail to fire). Tune these to move the rate per position.
AWAKENED_INVOLVE_PER_GAME = {'QB': 16.0, 'RB': 13.0, 'WR': 5.5, 'TE': 5.5, 'K': 0.5}
AWAKENED_CHARGE_DEF_EVENT = 0.0     # flat charge per defensive stop — kept small so offense dominates
AWAKENED_POWERING_UP_PCT = 0.5      # charge fraction that triggers the "powering up..." feed beat
AWAKENED_DEF_FIRE_CHANCE = 35       # % a ready, position-appropriate defender discharges on a covered snap
                                    # (gates defensive fires so they don't dominate offense — A-lite)
AWAKENED_CRITICALITY_CHARGE_MULT = 4.0  # during a Criticality the charge meter fills this much faster

# A charged awakened kicker extends their FG range, but NOT to infinity — an
# 87-yard attempt reads as broken even for a powered kicker. This is the max
# KICK distance (yardsToEndzone + fgSnapDistance) a charged kicker will attempt;
# their in-range check uses max(normal max, this). ~70 = a huge-but-believable
# "superpowered" boot (the real record is 66). Set very high to restore the old
# "from anywhere" behavior.
AWAKENED_FG_MAX_YARDS = 70

# Play-calling bias toward an AWAKENED (powered-up) skill player — the offense
# feeds the star. Without this the play-caller ignores awakened state entirely,
# so a powered-up RB could sit through six straight passes. Applied as a weight
# multiplier on the play type that targets the awakened player, and (for pass
# catchers) a perceived-openness nudge so the QB actually looks their way.
# Moderate on purpose: it steers the game toward the awakened player without
# making the offense one-dimensional, and it stacks multiplicatively under the
# situational/clock layers so desperation passing still overrides a run bias.
AWAKENED_PLAYCALL_RUN_BIAS = 2.2        # awakened RB: run-weight multiplier
AWAKENED_PLAYCALL_PASS_BIAS = 1.7       # awakened WR/TE: pass-tier (short/medium/long/deep) multiplier
AWAKENED_RECEIVER_OPENNESS_BONUS = 22   # awakened receiver: perceived-openness nudge (0-100 scale)
                                        # (the OVERDRIVE: ~1/game normally -> ~several/game = "frequent")

# Awakened fire outcomes (P3) — when a power fires (run/scramble/pass) the play is always SUCCESSFUL:
# it gains at least a first down (floored at AWAKENED_FORCE_MIN_GAIN), PLUS an exponential tail so
# longer breakaways are progressively rarer instead of every fire being a 40+ bomb. Capped at the end
# zone (reaching it = a TD). So a fired play is usually a clean conversion, occasionally a chunk play,
# rarely a house call. Tail = the exponential mean of the bonus yardage above the first-down floor.
AWAKENED_FORCE_MIN_GAIN = 10   # floor: never less than a first down's worth (max'd with yardsToFirstDown)
AWAKENED_FORCE_GAIN_TAIL = 12  # exponential mean of bonus yards beyond the floor (lower = tighter to the floor)

# ── Glitch firing hygiene ─────────────────────────────────────────────────────
# Per-play per-candidate glitch probability = min(CAP, attention / SCALE ×
# instability). Tuned DOWN hard from last season (was attention/1000 with no
# per-game cap), which flooded game feeds with glitch lines. Now glitches are
# rare, spaced by a cooldown, and hard-capped per game so each one reads as a
# notable "huh" instead of wallpaper. (The league instability dial that scales
# these with the suppression cycle lands in P3.)
ANOMALY_GLITCH_PROB_SCALE = 3000.0   # higher = rarer (was effectively 1000)
ANOMALY_GLITCH_PROB_CAP = 0.12       # per-candidate probability ceiling
ANOMALY_GLITCH_MAX_PER_GAME = 3      # hard cap on glitch lines per game
ANOMALY_GLITCH_COOLDOWN_PLAYS = 10   # minimum plays between glitch lines
# Cumulative layer weights — a player's ladder state is the CEILING; each glitch
# rolls a layer up to it. L1 = cosmetic micro, L2 = cosmetic personality.
# (L3 = game-impacting, added at rampant+ in P2.)
ANOMALY_L2_WEIGHT_ERRATIC = 0.35     # P(L2 vs L1) at erratic
ANOMALY_L2_WEIGHT_RAMPANT = 0.50     # P(L2 vs L1) at rampant / awakened

# ── L3 (game-impacting) glitch effects ────────────────────────────────────────
# At rampant/awakened a ball-carrier's play can glitch and the YARDAGE changes
# for real — involuntary, NOT the deliberate Control powers (those are a later
# season). Skewed heavily positive. Negatives are modest "stumbles" that only
# fire on short, down-advancing plays and never change possession or score —
# no turnovers this season. All tunable.
ANOMALY_L3_TRIGGER_PROB = 0.12       # chance per qualifying touch (then capped/cooled per game)
ANOMALY_L3_HELP_CHANCE = 0.78        # P(bonus yards) vs a stumble
ANOMALY_L3_POS_YARDS = (3, 12)       # bonus-yard range (can extend a drive; rarely score near the goal line)
ANOMALY_L3_NEG_YARDS = (2, 5)        # stumble loss range (field position only)
ANOMALY_L3_MAX_NEG_PER_TEAM = 1      # cap stumbles per team per game
ANOMALY_L3_LATE_QUARTER = 4          # Q4+ counts as "late"
ANOMALY_L3_CLOSE_MARGIN = 8          # within this margin in a late game → no stumbles
# During a Criticality the mechanical glitch spreads league-wide: ANY carrier can
# warp (parity — every team is in the chaos), but non-cultivated players (not
# rampant/awakened) fire at this fraction of the full rate, so genuinely-awakened
# players still trigger more (the retained edge). 1.0 = full parity, 0 = old behavior.
CRITICALITY_L3_FLOOR_FRACTION = 0.4

REACTION_TARGET_TYPES = {"play", "sideline_quote"}

# ── Offseason phase-rollback snapshots ────────────────────────────────────────
# Only these phases make non-idempotent mutations (drafts compound picks), so a
# mid-phase restart must roll the DB back to the phase-entry snapshot and re-run
# the phase cleanly. Other phases resume via offseason_completed_steps alone.
# Shared by seasonManager._snapshotDbForPhase (writer) and
# run_api._restorePartialPhaseSnapshotIfNeeded (reader) — keep them in sync here.
OFFSEASON_PARTIAL_PHASES = {'rookie_draft', 'fa_draft', 'training'}

# Large, in-season, append-only tables that offseason phases provably never
# write (no games/weeks/pick-ems happen during a draft). Excluded from the
# phase-rollback snapshot so it stays small AND flat across seasons — these are
# exactly the tables that grow every season. Everything not listed IS snapshotted
# (safe direction: a missed table is merely copied, never silently un-rolled-back).
OFFSEASON_SNAPSHOT_EXCLUDE_TABLES = {
    'game_player_stats',    # ~20MB at S14 — per-game per-player box scores
    'weekly_card_bonuses',  # ~16MB — weekly fantasy card settlement
    'weekly_player_fp',     # weekly fantasy points
    'pick_em_picks',        # weekly pick-em selections
    'games',                # game records
}

# ─── Glitch Cards (docs/GLITCH_CARDS.md) ─────────────────────────────────────
# A card marked during a Criticality. Each week it rolls ONCE for an extra payout on
# top of whatever it already does. It never degrades the printed effect and is never
# taken away — the locked no-wipe constraint names collections as never at risk.
# ─── Holding a go-ahead touchdown (Game._isTdDrainMode) ─────────────────────
# Scoring is not the goal late in a one-score game; scoring LAST is. An offense at the
# goal line, down 4-8 with under a minute, used to hurry — measured at 1st-and-goal from
# the 3 down 5 with 0:55, it took a 12-second huddle and handed the opponent ~45 seconds
# plus timeouts for a winning kick. `_isFgDrainMode` had covered the same idea for a
# deficit of 0-3 all along; this is the touchdown band it never reached.
#
# Both numbers are safety rails, not flavour: draining when you might NOT score is how a
# won game gets lost.
TD_DRAIN_MIN_SECONDS = 25   # below this there is no room to drain AND still snap the ball
TD_DRAIN_MAX_YARDS = 5      # close enough that the score is near-certain, not hoped for

# How close the offense must be before the DEFENSE treats a touchdown as the expected end
# of the drive and starts stopping the clock (Game._leadIsAboutToEvaporate). Wider than
# TD_DRAIN_MAX_YARDS on purpose: the offense only drains once a score is near-certain, but
# a defense that waits for that same certainty has already lost the clock it was trying to
# save. This is a threat, not a bet.
LEAD_THREAT_TD_YARDS = 10

# ⚠️ A TIMEOUT DOES NOT ONLY BANK TIME FOR THE ANSWER — IT HANDS THE SAME TIME TO THE
# DRIVE IT IS REACTING TO. That trade is only good when the extra seconds cannot improve
# the offense's outcome. Inside LEAD_THREAT_TD_YARDS they cannot: the score is one snap
# away either way. But limb 1 fired at the kicker's MAXIMUM range, which is a kick he
# would often miss, and stopping the clock there buys him ~18 yards of field position —
# measured against fgMakeProbability, that is worth +0.54 of a made kick at 0.42, +0.27
# at 0.69, +0.12 at 0.84 and ~0.00 by 0.90. The defense was paying a timeout to turn a
# coin-flip into a gimme. The bar sits where the curve flattens: at 0.75 and above the
# 18 yards is worth under a fifth of a kick, so the clock is close to free to give back.
LEAD_THREAT_FG_MIN_PROB = 0.75

# ⚠️ AND THE SAVED TIME HAS TO BE USABLE. The whole justification for a LEADING defense
# burning a timeout is that it "buys a possession to win in regulation instead of a
# coin-flip overtime" — but nothing checked that a possession was still possible, and
# measured over a 432-state sweep the rule fired at exactly the same 74% rate with 0:15
# on the clock as with 1:50. Reported as the leader stopping the clock at 0:20 and then
# getting the ball back nowhere near able to do anything with it.
#
# ⚠️ THE FLOOR IS READ AT THE TIMEOUT AND MUST GUARANTEE TIME ON THE *ANSWER*, WHICH IS
# A LATER MOMENT. The first version budgeted the sequence as one snap for the offense to
# score (~7s) plus a kickoff plus a minimal answering drive, and set 30. That underprices
# the first term badly: the offense does not score on the very next snap, it plays out
# the REST OF ITS DRIVE, and the timeout only stops the clock between snaps rather than
# shortening it. Measured over a real season 7 on production rosters, across 28 drives
# where a leading defense's timeout was followed by the offense scoring, the clock fell a
# MEDIAN OF 15 SECONDS from the timeout to the leader's answering possession, worst case
# 32. So a 30-second floor routinely delivered a 15-second answer — five of those 28
# started under 0:25 and one at 0:02 — and every one traced back to a fire in the 0:31 to
# 0:46 band, i.e. the cases that had only just cleared the gate. Every fire at 0:55 or
# later produced an answer at 0:37 or later.
#
# 50 puts the guarantee where the rule's own justification needs it: past the measured
# worst-case drop, the answering possession still opens with ~18s, and past the median it
# opens with ~35s — a real two-snap-and-kick drill rather than a kneel-down.
#
# ⚠️ LEADING ONLY. A TRAILING defense at 0:15 is right to burn timeouts: it loses
# otherwise, so a 2% chance beats none. The leader is trading a real asset — the clock
# that is protecting its lead — for that 2%, which is why the gate is asymmetric.
LEAD_ANSWER_MIN_SECONDS = 50

# ── Frames: every frame ending is managed like the end of a game (owner, 2026-10-09) ──
# A frame is a mini-game, and the end-of-period clock decisions (timeouts on both sides,
# spikes, sideline throws, the field-goal and touchdown drains, the last-play kick and
# Hail Mary, the late fourth-down branches) used to be gated on Q2/Q4, so they only ever
# fired at the end of frames 3 and 6. Measured over 60 games, offensive timeouts in the
# last 2:00 of frames 1/2/4/5 ran 0.00-0.32 a game against 3.45 at frame 3.
# Timeouts each team gets at the start of EVERY frame (not 3 a half). There is no
# two-minute warning in Frames (FramesFormat.usesQuarterBreaks is False).
FRAMES_TIMEOUTS_PER_FRAME = 2
# The end-of-frame window: with this much frame left or less, the frame's ending is the
# deadline the clock decisions manage toward (FramesFormat.periodEnd). The standard
# decisions' own thresholds (2:00, 3:00, 5:00) sit inside it, as they sit inside a quarter.
FRAMES_END_WINDOW_SECS = 300

# ⚠️ A TEAM ALREADY IN FIELD-GOAL RANGE RUNS THE CLOCK, NOT STOPS IT (2026-10-19). Tied or
# within a field goal at the end of the game (or of a frame), inside a kick this kicker
# makes at least FG_SECURE_MIN_PROB, with between 1:00 and FG_SECURE_DRAIN_SECS left: the
# offense plays slowly (no hurry-up, no clock-stopping timeouts, spikes or sideline throws)
# so it scores last, and the existing FG drain (`_isFgDrainMode`) takes over inside 1:00.
# It used to stop the clock: prod game 4688, tied on the 12 with 1:39 left, used both
# timeouts, kicked with 1:22 left and conceded the tying kick at 0:00; a standard Q4 in
# the same spot called a timeout 87% of the time. Recognising the spot is a coach call:
# FG_SECURE_READ_BASE + (1 - base) x clock IQ, decided once per drive.
FG_SECURE_DRAIN_SECS = 180
FG_SECURE_MIN_PROB = 0.75
FG_SECURE_READ_BASE = 0.4
# ⚠️ SCORE LAST WHEN THERE IS TIME TO (owner, 2026-12-07, `Game._scoresLast`): an offense that needs to score in the last
# SCORE_LAST_WINDOW_SECS huddles at SCORE_LAST_PRESNAP_SECS while the drive's need at that pace (`_driveSecsNeeded`) plus
# SCORE_LAST_CUSHION_SECS still fits the clock. NFL 2018-23, down 1-8 in Q4 with 0:30-4:00 left: 5.8 yards a snap, 40% of
# snaps stop the clock, a running clock 25 s snap to snap after a huddle and 22 after none. A coach call, once a drive.
SCORE_LAST_ENABLED = _os.environ.get('FLOOS_SCORE_LAST', '1') not in ('0', 'False')
SCORE_LAST_WINDOW_SECS = 120
SCORE_LAST_PRESNAP_SECS = 20
SCORE_LAST_CUSHION_SECS = 25
SCORE_LAST_READ_BASE = 0.4

GLITCH_CARDS_ENABLED = True

# Trigger base, by the on-card player's position on the attention ladder. Chosen over an
# event-led design (much lower bases, events doing the work) because 89% of player-weeks
# contain NO anomaly event at all — a low base would leave a glitched card dormant most
# weeks at current volumes, and the event rate for a larger user base is unknowable from
# the one league that exists. This degrades gracefully if events stay rare.
# 'awakened' keeps a real base deliberately: awakened players fire a power on only 37% of
# their weeks, LESS often than glitching, so keying the card solely to power use would
# make awakening quieten the card rather than upgrade it.
# ⚠️ RAISED after live testing showed the bonus almost never paying. Two things compound
# that the original numbers ignored:
#   1. 85% of players have NO anomaly row at all and default to 'stable', so most glitched
#      cards sat on the FLOOR rather than spread across the ladder;
#   2. a trigger only pays if the card itself produced something that week (the surge
#      scales the card's own output), and the FP power bar gates ~30% of weeks — so the
#      effective rate was base x 0.70.
# At the old 5% floor that was 3.5%, a median wait of TWENTY WEEKS to see one payout. The
# ladder still orders the odds; the floor is simply no longer a punishment.
# ⚠️ RAISED AGAIN (owner, 2026-08-07: "needs to trigger more"). Measured before: a blended
# 20.8% a week, i.e. a glitched card sat dormant for nearly FIVE weeks at a time. The lift
# has to come from the BOTTOM of the ladder, not the top: 85% of players are 'stable', so
# that one number sets the realized rate almost by itself, while the top is boxed in by the
# cap (rampant already reaches 0.83 of a 0.90 cap during a live Criticality — see
# GLITCH_DIAL_SHARE). Raising the floor to 0.28 takes the blended rate to ~31%, about once
# every three weeks.
# The cost is honest: the ladder's spread compresses from 0.16-0.46 to 0.28-0.46, so WHERE a
# player sits matters less than it did. That is the trade for the common case not being
# dormant, and it is the ceiling — not the design — that forces it.
GLITCH_TRIGGER_BASE = {
    'stable':   0.28,
    'stirring': 0.35,
    'erratic':  0.41,
    'rampant':  0.46,
    'awakened': 0.43,
    'cleansed': 0.28,
}

# Each anomaly event the player fired THIS WEEK raises the chance, escalating with the
# level of the anomaly. Stacks per event. A week where something actually happened roughly
# doubles the chance (rampant 35% -> 69%).
GLITCH_EVENT_BOOST = {
    'micro':       0.15,   # cosmetic flicker, generic
    'personality': 0.25,   # glitch keyed to who they are
    'signature':   0.40,   # an actual L4 power, real mechanical effect
}
GLITCH_TRIGGER_CAP = 0.90

# The instability dial (anomalyManager.getCriticalityMultiplier) already lifts a glitched
# card INDIRECTLY — a hot league fires more events. But only from ~37% to ~45%, so the
# event people spent a season building toward barely shows. Applying the dial to the base
# at FULL strength overcorrects the other way: both terms rise together, pinning a rampant
# card at the cap through a whole Criticality. This fraction splits the difference —
# a live Criticality moves a rampant card 35% -> ~59% instead of 90%.
# Lowered 0.30 -> 0.20 when the bases were raised. The two multiply: at a 0.46 rampant
# base a 0.30 share reached 1.01 during a live Criticality and clamped to the 0.90 cap,
# which is the exact pinning this fraction exists to prevent — a card that is reliably on
# is not wild magic. At 0.20 a Criticality takes rampant to 0.83, still a visible lift.
GLITCH_DIAL_SHARE = 0.20

# Magnitude, rolled on a trigger. Multiplies the CARD'S OWN output, so a surge scales with
# whatever it is attached to rather than being a flat FP number that trivialises metallic
# and vanishes on diamond. (weight, multiplier)
# Rebalanced upward with the trigger rate (owner, 2026-08-07: rewards "slightly better").
# EV moves 1.367x -> 1.603x of the card's own output. Weight shifts from the flicker tier
# into cascade/runaway as well as the multipliers rising, so the improvement lands on the
# MEMORABLE outcomes rather than making the small one less small — a glitch should be worth
# noticing when it hits, which is what a rare, cultivated card is for.
GLITCH_SURGE_TABLE = [
    ('flicker', 34, 0.40),
    ('surge',   34, 1.10),
    ('cascade', 23, 2.60),
    ('runaway',  9, 5.50),
]

# An FP surge is a FIXED amount; an FPx surge multiplies the whole lineup, so it grows with
# the rest of the hand. At the ~250 lineup the ladder is anchored to an undamped FPx surge
# is actually slightly WEAKER (0.88x) — the imbalance only appears in rich hands, reaching
# 1.59x at 450. 0.80 holds parity through a typical hand and clips only the top end.
# A deeper cut (0.55) was tried and halves FPx everywhere, fixing a problem that does not
# exist at normal lineup sizes.
GLITCH_FPX_DAMP = 0.80

# What a surge pays per 1.0 of multiplier when the card itself produced NOTHING that week.
# Without this a trigger on a gated-out card pays zero, which is indistinguishable from no
# trigger at all — the reported symptom was "I see the glitch line but never a score". A
# glitch is supposed to be something happening TO the card, so it should not be silently
# cancelled by the card having a quiet week. Deliberately modest: the surge still scales
# the card's own output when there IS output, and this is only the fallback.
GLITCH_SURGE_FLOOR_FP = 11.0

# How many surges a glitch survives before it fades and the card goes back to normal
# (owner, 2026-08-17). A glitch was PERMANENT — `user_cards.glitched` is a boolean nothing
# ever cleared — so a Criticality's marks accumulated forever. Measured on production after
# ONE season: 3 Criticalities (weeks 9, 14, 27), 48 glitched cards across 22 users, and 9
# users already holding three apiece. Over five seasons a regular would be carrying fifteen.
#
# ⚠️ COUNTED IN TRIGGERS, NOT WEEKS, so the lifespan is tied to value actually received: a
# card that never surges keeps its glitch rather than expiring having given nothing, and a
# hot card burns out fastest. At the ~0.28-0.46 trigger bases above, three surges is roughly
# eight or nine weeks of being fielded — a window inside a season rather than a ratchet
# across careers.
#
# ⚠️ The trigger is consumed WHERE THE WEEK IS BANKED, never in the calculator. The
# calculator re-runs on every projection and every page load, and its RNG is deliberately
# stable per (user, season, week, card) so a week's result never moves — counting there
# would burn a glitch's whole life on one week of refreshes.
GLITCH_MAX_TRIGGERS = 3

# ─── Darts (bust format) — hoop hunting and dead drives ─────────────────────────
# How often the offense throws at a sideline hoop when a hoop is the ONLY score that
# does not bust (remaining need below a field goal, so a TD is held up short and a FG is
# refused). Coach-scaled (owner, 2026-08-17): an aggressive coach hunts it, a cautious one
# plays field position and waits for a better spot, so the same position produces different
# football from different clubs. Aggressiveness runs 60-100 around a neutral 80, giving
# 0.20 at the cautious end, 0.55 neutral, 0.90 at the aggressive end.
#
# ⚠️ It applies on EVERY down including the last, which inverts the standing final-down
# guard on purpose — that guard exists because a hoop consumes the down without gaining
# yards, and under a target there is no scoring play it could be forfeiting.
# How deep into opponent territory counts as "losing the ball here costs little" when a
# busting field goal is refused on a final down (owner, 2026-08-23). Inside this, go for
# it — a failed try hands over poor field position anyway, and a hoop can still land the
# exact remainder. Outside it, punt.
DARTS_GO_FOR_IT_YARDS = 40.0

DARTS_HOOP_HUNT_BASE = 0.55
DARTS_HOOP_HUNT_AGGR_SPAN = 0.35

# ⚠️ THE MIDFIELD HOOP IS USE-IT-OR-LOSE-IT (owner, 2026-08-17): it is only reachable while
# APPROACHING the 50, and once the line of scrimmage crosses it that pair is behind the
# offense and gone for the drive. Driving forward is normally pure progress; here it
# destroys one of the two scoring options a team needing 1-2 points has. So within
# `DARTS_HOOP_CLOSING_YARDS` of the crossing the shot gets up to `_LAST_CHANCE_LIFT` added
# to the coach-scaled chance, ramping as the window shuts — an aggressive coach becomes
# near-certain and even a cautious one usually takes the last look.
#
# The END-ZONE pair needs no equivalent: it OPENS as the offense advances rather than
# closing, so there is never a last chance at it.
DARTS_HOOP_CLOSING_YARDS = 6.0
DARTS_HOOP_LAST_CHANCE_LIFT = 0.40

# ⚠️ A HOOP THE DRIVE CANNOT AFFORD TO LOSE IS SHOT, NOT WEIGHED (owner report, 2026-08-24:
# teams needing a single point were driving straight past the midfield goal).
#
# Declining a pair is normally fine — a shot costs a down and no yards, and the END-ZONE
# pair is always still ahead, so a team needing 1 with everything unused has two more
# chances and is right to keep driving. It stops being fine when the hoops that remain
# REACHABLE after this one can no longer cover the need: then driving on forfeits the only
# path the drive had. Measured over 300 games, of 26 snaps where a team needing 2 or fewer
# drove past the midfield pair, **12 were left unable to cover their need** — that is the
# half that is a mistake, and the other 14 are ordinary football.
#
# ⚠️ IT ALSO COVERS A CLOSING SHOT THAT SIMPLY WINS THE GAME (owner, 2026-08-24: needing one
# point, the midfield goals are the nearest score and driving past them risks the ball for
# nothing). That case is DOMINATED rather than merely risky, because crossing the pair loses
# it either way: declining loses it for nothing, shooting loses it only after a ~71% chance
# of ending the match, and a miss is an incompletion — the down is spent, the ball is kept,
# and the end-zone pair is still ahead. Measured over 400 games, drives that passed up an
# in-range midfield hoop needing 2 points or fewer went on to score AT ALL 11 times out of
# 22, so "there are chances left" was buying a coin flip with a 71% shot in hand.
#
# ⚠️ CLOSING pairs only, in both cases. The END-ZONE pair is not lost by driving on, so
# declining it costs a down rather than the chance, and forcing it would erase the coach dial
# across the whole red zone.
#
# Sits at the same height as `SIDELINE_GOAL_DESPERATION_CHANCE` (0.92), which is the
# standard game's "this point is needed to tie or win" rate; the reasoning is identical.
DARTS_HOOP_LOADBEARING_CHANCE = 0.92


# ⚠️ APPROACHING THE MIDFIELD HOOP, A DISCIPLINED SIDE STOPS TRYING TO GO DOWNFIELD (owner,
# 2026-08-17). It is the only scoring chance a drive can drive PAST: a chunk gain over the
# 50 is an ordinary good outcome that destroys the pair, and for a team needing 1-2 points
# that is one of only two ways left to score. So the deep and long tiers are damped, the
# controlled ones lifted, and the pass works the sideline the hoops stand on.
#
# Scaled by `_dartsHoopApproach`, which blends the COACH seeing it (`clockManagement`, the
# attribute the engine already uses for situational reads) with the TEAM holding the
# discipline to run short when a big play is there (`collectiveDiscipline`) — then by how
# little ROOM is left. Beyond the horizon there is no conflict at all: advancing IS what the
# offense wants, so the term goes to zero and normal football is played.
DARTS_APPROACH_HORIZON_YARDS = 25.0
DARTS_APPROACH_CONTROL_BIAS = 1.9      # run + short pass, at full discipline
DARTS_APPROACH_DOWNFIELD_DAMP = 0.25   # long + deep, at full discipline

# Run bias while LEADING on a darts drive that can no longer score (both hoop pairs spent,
# need under a field goal). The drive is worth nothing but clock, and if time expires the
# higher score wins — so a leader drains it. Runs keep the clock moving; an incompletion
# stops it and hands the time back. Not applied when trailing: that team wants the drive
# over so it can restock its hoops on the next possession.
DARTS_DEAD_DRIVE_RUN_BIAS = 2.5

# ⚠️ A DEAD DARTS DRIVE AT THE GOAL LINE KNEELS IT OUT (owner, 2026-08-24). Both hoop pairs
# are spent and the remaining need is under a field goal, so nothing this possession does
# can score — and because a would-bust touchdown is held up short, the offense cannot even
# cross the goal line. Every snap from there is PURE DOWNSIDE: it cannot gain a point, it
# can lose yards, and it can lose the ball on a fumble or a pick. A kneel gives up nothing
# the drive still had (the down is going anyway), removes that risk, drains the play clock,
# and hands the opponent the ball on their own doorstep.
#
# Inside this many yards there is nothing left to gain — `_holdUpShortCap` caps a carrier at
# `yardsToEndzone - 1`, so from the 3 the whole remaining prize is two yards of pin. Beyond
# it the offense plays on and works closer first, which is the "as close as possible" half.
DARTS_KNEEL_OUT_YARDS = 3

# ⚠️ THERE IS A POINT WHERE A TEAM STOPS TRYING TO LAND ON THE TARGET AND JUST ACCUMULATES
# POINTS, because the clock is going to decide it and the higher score wins (owner,
# 2026-08-24). Every darts read is deliberately blind to the opponent — what matters is
# distance to X, and a team leading 17-3 needs a hoop as badly as anyone — but that is only
# true while landing on X is still achievable. Once it is not, the blindness is the bug: it
# had teams spending their last downs on an exact landing they had no time to reach.
#
# The crossover is whether a plan that LANDS still fits, measured rather than picked:
#   * on THIS possession — the hoop shots the plan needs, plus a scoring drive. Over 3,475
#     darts possessions a scoring drive took a median 9 plays and a p25 of 7, so 7 is the
#     conservative floor (a plan needing more than that is not fitting into two snaps).
#   * or on a LATER one — a possession averaged 108 seconds, so a team needs roughly 216s
#     on the clock to expect the ball back.
# Neither fits -> the target is gone, and the decision reverts to the ordinary
# points-against-the-opponent logic every other format uses.
DARTS_PLAYS_TO_SCORE = 7
DARTS_NEXT_POSSESSION_SECS = 216


# ⚠️ A DARTS KICK THAT LANDS ON THE TARGET WINS THE GAME, SO IT IS NOT WORTH WAITING FOR
# FOURTH DOWN ONCE IT IS COMFORTABLE (owner, 2026-08-24). On an ordinary drive there is no
# rush — yards cannot bust, only scores can, so playing on improves the kick for free. That
# stops being true once the kick is already good: every further snap is a fumble, a sack or
# an interception standing between the team and a won game, and it cannot make a 96% kick
# meaningfully better.
#
# Expressed as a MAKE PROBABILITY rather than a yard line so it scales with the kicker, who
# is the one taking it. Measured against the live curve over 16 real kickers: 0.80 sits at
# roughly the opponent's 30 (a 47-yard attempt) for a median leg — inside the 30 the median
# kicker is at 0.82 or better, and by the 35 (52 yards) it has fallen to 0.69. A big-leg,
# accurate kicker earns the early kick from further out; a poor one has to get closer.
#
# On the FINAL down this does not apply — there the ordinary coach threshold governs, because
# the alternative is losing the ball rather than getting a better look at it.
DARTS_WINNING_KICK_COMFORT = 0.80



# Added trigger chance per ADDITIONAL glitched card in the same lineup (owner, 2026-08-17).
# Rewards FIELDING several at once rather than merely owning them, which is the half that
# pairs with expiry above: the stockpile is gone, so what is left to reward is assembling a
# window. Deliberately small against bases of 0.28-0.46 — at the full six-card lineup it is
# +0.25, enough to feel and not enough to reach `GLITCH_TRIGGER_CAP` on its own.
GLITCH_SWARM_STEP = 0.05


# ── League news feed ─────────────────────────────────────────────────────────
# ELO gap at which beating a club becomes an upset worth publishing. Set from the
# rating-to-win-probability curve: 120 points is roughly a 33% underdog, which is the
# point where a neutral watcher would call the result surprising rather than close.
UPSET_NEWS_ELO_GAP = 120

# ⚠️ Nothing is called an upset until the ELO has settled (owner, 2026-08-09). Every
# club's ELO REGRESSES HALFWAY TO 1500 at the season reset (`teamManager.updateEloRatings`),
# so the opening weeks of EVERY season — not just the league's first — price the whole
# league as roughly average, and a 120-point gap there is as likely to be last season's
# residue as this season's form. A quarter of the way in is where the games played
# outweigh the carried prior. 1-indexed, and the first week with a full quarter of
# results behind it, so at 28 weeks that is week 8. Gates BOTH the live UPSET badge
# (`floosball_game`) and the feed's upset story (`seasonManager._publishGameNewsInner`).
UPSET_MIN_WEEK = 8

# ── What the league news feed is FOR (owner, 2026-08-08) ────────────────────
# The feed is Cores/meta-simulation centric, not a box score. An individual player's big
# afternoon is not news here — it is on the Players page and the game board, and when it
# was in the feed it WAS the feed (measured: 48% of all rows, and with the per-category
# display cap that meant every visible row was box score).
#
# The machinery stays behind this flag rather than being deleted: `BIG_GAME_TESTS` records
# the measured p99 of this sim's player-game distribution, which is expensive to rederive
# and is the reference for any future "notable performance" surface.
BIG_GAME_NEWS_ENABLED = False

# How often the Cores speak into the feed, in week slots (a slot is one slate of games).
# Reactions are tied to results, so they land every slate; ambient banter has no
# triggering event and lands rarely enough to stay a pleasure rather than noise.
CORES_GAME_NEWS_EVERY_WEEKS = 1
CORES_AMBIENT_NEWS_EVERY_WEEKS = 3

# How many DISTINCT effects each player carries in every edition they are eligible for.
# A FLOOR, not a cap: a bucket still tops up to one template per effect where that would
# otherwise leave effects unminted (see cardManager._assignEffects).
#
# 1 reproduces the pre-2026-08-18 rule exactly. The knob exists because the two failure
# modes are opposite: a player in a THIN bucket (13 prismatic QBs against 26 effects)
# already collected ~2 cards from the top-up cycling, while a player in a DENSE one
# (43 eligible WRs against 36 holographic effects) got exactly ONE and never more.
#
# Measured against prod season 2 (749 templates today):
#   K=1  749     K=2  1,084     K=3  1,502     K=4  1,921     K=5  2,340
# The full player x effect cross-product would be 11,069 (14.8x) — rejected, it stops
# a pull being a chase.
#
# ⚠️ Templates mint ONCE PER SEASON, so a change here lands at the next season boundary.
CARD_EFFECTS_PER_PLAYER = 3

# ─── Venue-aware roster building ──────────────────────────────────────────────
# A GM knows their own stadium. Where the venue suppresses the passing game they
# should value the run (RB, and TE for its blocking) over QB and WR, and the inverse
# where passing is favored. Sign convention matches stadiumManager.phaseBias:
# +1 = run-side position, -1 = pass-side, 0 = unaffected.
VENUE_PHASE_POSITIONS = {'RB': 1, 'TE': 1, 'QB': -1, 'WR': -1, 'K': 0}

# ⚠️ DELIBERATELY MODEST. A team plays 14 home games and 14 away, so a roster fitted
# hard to one venue is paid for in the other half of the season. At 0.10 a max-bias
# venue moves RB from 0.72 to 0.79 and QB from 1.00 to 0.90 — enough to flip a close
# call between two comparable players, never enough to invert the position hierarchy.
# This is the same "tips close calls, never dictates" bar the sentiment tilt is held to.
VENUE_POSITION_WEIGHT = 0.10


# ─── Weather at its call sites ────────────────────────────────────────────────
# The venue's own effects and the weather rolled at kickoff arrive as one dict of
# multipliers (see managers/stadiumManager.py). This flag is the master switch for
# whether any of them REACH the sim — with it off the league plays in a neutral
# world and every call site below is a no-op, which is what an A/B arm needs.
#
# ⚠️ Weather is a PRE-GAME RATING-ADJACENT LAYER, and this codebase has a measured
# rule for those: rating-multiplier -> win-probability transfer is 1.619, i.e. a
# +/-10% roster-wide multiplier is worth +/-4.5 wins a season. A weather layer that
# looks like a few percent can be decisive. Measure with a forced-intensity arm
# before tuning.
# ⚠️ OFF FOR THIS SEASON (owner, 2026-08-30). Weather and the venues it reads from are
# built and tested but are not shipping yet. The flag returns from `_resolveWeather` BEFORE
# any roll, so with it off the game consumes no extra randomness and plays exactly as it
# does on main — it is a real no-op, not an approximate one.
WEATHER_ENABLED = False

# ⚠️ WEATHER IS SYMMETRIC (owner, 2026-08-19): a wet ball is wet for everyone. No
# key is ever applied to one side only, so nothing below reads home/away. The venue
# is only asymmetric in EXPOSURE — the home team plays 14 games a year in it — which
# is a fairness question handled in the authored severity bands, not here.

# How far a punt's DISTANCE key is allowed to move the gross kick, and how far the
# pre-snap key is allowed to move the huddle. Both clamp because they feed decisions
# downstream (the punt/kick tree reads distance; the clock tree reads pre-snap time),
# and an unclamped multiplier at Unreal could hand those trees a number outside
# anything they were tuned against.
WEATHER_PUNT_MIN = 0.55
WEATHER_PUNT_MAX = 1.30
WEATHER_PACE_MIN = 0.75
WEATHER_PACE_MAX = 1.45

# How hard a dark field pushes a returner into waving the punt off. ⚠️ This is the
# quiet half of `visibility`: the same darkness that hands a CARRIER yards (the
# tackler cannot see him) costs the RETURNER the chance to become one, so sight
# stays two-sided on special teams too rather than only helping the offense.
PUNT_FAIRCATCH_SIGHT_K = 0.45

# ─── Expected-points imminence (win probability) ──────────────────────────────
# ⚠️ Win probability damped EXPECTED points by 1/possessions-remaining while REALIZED
# points went undamped, so a drive in field-goal range banked ~1/24th of the points it
# was about to score and the kick banked the rest. That is the whole source of the
# kicker's inflated WPA: measured over 20 seasons, kickers ran 9.8x a QB's WPA per snap.
#
# Once a drive is in range the points are imminent rather than speculative, so EP is
# weighted by how close it is to converting instead. Only ever RAISES the weight, so
# nothing outside range changes and late-game drives (already near 1.0) are untouched.
#
# ⚠️ APPLIED TO THE CREDIT MODEL ONLY (`calculateWinProbability(forAttribution=True)`),
# never to the win probability fans see. WP is not just a readout — `isBigPlay` fires
# MOMENTUM_BIG_PLAY_BONUS, the one path from WP back into play outcomes — and applying
# this floor to the display model shifts that distribution. Unifying the two models
# means retuning the 7.0 big-play threshold to hold the big-play RATE, or accepting the
# resulting scoring move as a deliberate balance call.
#
# ⚠️ Do NOT try to size that scoring move by comparing two fresh sims: between-league
# variance is ~2.8 pts/game (two leagues with PROVABLY identical gameplay measured 36.06
# and 33.26), which is as large as the effect, and seasons within one league are not
# independent samples.
EP_IMMINENCE_MIN_FIELD_POS = 60          # opponent's 40 — the same line EP calls FG range
EP_IMMINENCE_POSITIONS = [60, 75, 90, 100]
EP_IMMINENCE_WEIGHTS = [0.45, 0.70, 0.85, 0.90]


# ⚠️ SCREENS ARE CALLED FOR A REASON (owner, 2026-09-28). A screen concept is drawn at this share of an
# ordinary concept's weight (`Game._selectPassPlay`) and rises by `SCREEN_BIAS_GAIN` times the coach's
# lean (`OffensiveGameplan.screenBias` / `.rbScreenBias`, 0-1). A dial, not a fit: set so a screen is a
# change-up in a game going normally and becomes a staple in one where the coach is leaning on it.
# ⚠️ THE BOOTLEG IS CALLED, AND CALLED MORE INTO A BLITZ (owner, 2026-10-16: *"make it something coaches call when the
# defense is blitzing often"*). A play-action rollout moves the launch point away from the rush: NFL 2021
# (`tools/nfl_reference/bdb_play_action.py`) 4.3% of dropbacks, sacked 4.1% against a blitz where a dropback is 8.8%.
# Its base rate is that share; the offensive plan's `bootBias` (blitzes faced, `gameplan.adjustOffensiveGameplan`) lifts
# it by `BOOT_BIAS_GAIN`. Only on a resolver that can play it -- the legacy one has no fake or roll (`_selectPassPlay`).
BOOT_BASE_SHARE = 0.043
BOOT_BIAS_GAIN = 2.0              # a plan fully leaning on it: 3x the base, ~13% of dropbacks
BOOT_BLITZ_NORM = 0.25            # blitzes on this share of dropbacks is ordinary (NFL 2021: 24.6% five or more)
SCREEN_BASE_SHARE = 0.25
SCREEN_BIAS_GAIN = 7.0
# ── Win probability: the fitted clock model (`Game.clockModelWp`) ──
# WP = Phi(margin / spread), from the home team's side:
#   margin = lead + WP_FIELD_VALUE(yards to go) + WP_DOWN_PENALTY[downs left] x min(to go, 15)/10
#            (both for the team with the ball) + WP_STRENGTH_PER_LOGIT x logit(ELO odds) x time left
#   spread = WP_MARGIN_SIGMA x sqrt(time left + WP_TIME_FLOOR), time left as a fraction of 60:00
# FITTED, not tuned: `wp_fit.py` plays seasons on real rosters with ELO updated the way the
# league updates it (so the prior is as noisy as production's) and fits these by log loss
# to who actually won. Re-fit whenever scoring, the clock or ELO moves; the harness prints a
# replacement block. Used by standard and play limit (`GameFormat.clockWinProbability`).
#
# The hand-built core it replaced (`_legacyCoreHomeWp`, still used by target / darts /
# frames / innings) was audited against 5,000 sim games and 416k NFL plays (2026-10-18):
# underconfident (75% won 84%), field position nearly ignored (tied in the red zone read
# 55%, won 68%), the ELO prior faded on a straight line to 5% (an 83% favorite tied at
# the start of Q4 read 61%, won 80%), and the first quarter was inert (average WP move
# per snap 0.27 against the NFL's 2.59; no big play in Q1 across 5,000 games).
WP_FIELD_VALUE_YTE = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
WP_FIELD_VALUE = [5.11, 4.36, 3.99, 3.43, 2.92, 2.36, 1.68, 1.12, 0.67, -0.25, -0.52]
WP_DOWN_PENALTY = [-2.98, -1.29, -0.41]   # by downs left in the series: last down, one left, two left
WP_STRENGTH_PER_LOGIT = 12.7
WP_MARGIN_SIGMA = 15.17
WP_TIME_FLOOR = 0.0448

# A play is a BIG PLAY (and fires MOMENTUM_BIG_PLAY_BONUS) when either side's WPA reaches
# this. Set to hold the big-play RATE the hand-built model produced, because the fitted
# model moves WP about twice as much and the bonus feeds back into play outcomes. Measured
# on `wp_fit.py` seasons: the hand-built core tagged 3.42 big plays a game at 7.0; under
# the fitted model 7.0 would tag 7.8, 10.5 tags 3.51 and 10.75 tags 3.26. Re-derive with
# `wp_fit.py --hold-rate` whenever the WP constants are re-fit.
BIG_PLAY_WPA_THRESHOLD = 10.6

# ── Overtime win probability, tied (measured) ──
# The offense's chance of winning a TIED overtime, by yards to the end zone. Measured,
# not fitted: `ot_wp_check.py` plays games whose regulation is one second a quarter, so
# nearly every one reaches a fresh 0-0 overtime, and counts how often the team with the
# ball goes on to win (two seeds, ~9,700 overtimes, adjacent buckets pooled where a
# farther spot read higher). Re-measure if OT rules, the kicking model or the offense
# move.
#
# ⚠️ The formula these replaced squashed every first-possession spot into 43-57% and
# put "next score wins" at ~70% from the opponent's 25, against a measured 95%. It also
# rated a TIE at regulation's 0:00 off field position (31-79% observed) while the first
# OT snap read 43%, so the WP chart jumped on the first play of overtime.
#
# FIRST POSSESSION: the first OT possession is in progress; the other team is still
# guaranteed a possession. The receiving team wins ~46% of overtimes in this sim, so a
# kickoff to the own 20 reads ~42%.
OT_FIRST_POSS_WP_YTE = [5, 15, 25, 35, 45, 55, 65, 75, 85, 95]
OT_FIRST_POSS_WP = [76.0, 73.5, 69.3, 66.0, 58.2, 55.2, 50.1, 42.1, 42.1, 42.1]
# NEXT SCORE WINS: either sudden death, or the second team's guaranteed possession
# after the first team failed to score (any score by the offense ends it).
OT_NEXT_SCORE_WP_YTE = [5, 15, 25, 35, 45, 55, 65, 75, 85, 95]
OT_NEXT_SCORE_WP = [96.7, 96.4, 95.3, 88.5, 77.0, 70.2, 60.8, 51.1, 48.1, 43.3]
# ANSWERING: the first team scored on its possession and the second team is on its one
# guaranteed possession, trailing; if it fails, it loses. Measured as DRIVE rates from the
# answering team's spot (two seeds, ~8,100 answering possessions, adjacent buckets pooled
# where a farther spot read higher), because what a score is WORTH follows from the rules
# and is computed (`Game._overtimeAnswerWp`): a tie becomes sudden death with the other
# team receiving (the next-score table above), a touchdown's conversion is valued off
# the engine's own make rates. Two drive types, since a team that a field goal can tie or
# beat kicks one where a team needing a touchdown goes for it on fourth down:
#   FG drive (trailing by a field goal or less): touchdown rate, and any-score rate.
#   TD drive (trailing by more): touchdown rate.
# The formula these replaced read down 7 on the 5 at 14% (measured 32%) and down 3 on the
# 25 at 41% (measured 63%).
OT_ANSWER_WP_YTE = [5, 15, 25, 35, 45, 55, 65, 75, 85, 95]
OT_ANSWER_FG_DRIVE_TD = [48.9, 43.2, 34.9, 24.7, 24.7, 23.3, 21.0, 18.5, 18.5, 18.5]
OT_ANSWER_FG_DRIVE_SCORE = [95.0, 92.2, 91.8, 83.3, 69.5, 59.2, 52.9, 45.4, 45.4, 45.4]
OT_ANSWER_TD_DRIVE_TD = [69.4, 58.6, 51.0, 44.5, 38.4, 34.3, 29.3, 24.5, 24.5, 24.5]
