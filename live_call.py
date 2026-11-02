"""The defense's call on a physical snap (2026-10-20, `docs/PHYSICAL_RESOLVER_AUDIT.md` H).

The legacy resolver read the defensive game plan inside its own code (`gameplan.getDefensiveScheme`: a coverage type,
a blitz package, run and pass emphasis), so a physical play played the field's own league-rate call instead. Here the
same scheme is rolled the same way -- the play's pre-rolled one when the play caller left it (an RPO or a trick read
it), else the game plan's -- and the field plays it:
- coverage: man -> Cover 1 or Cover 2 man, zone -> Cover 3, 4 or 2, each at its league share within the family
  (`initiative.COVERAGE_SHARES`); match -> Cover 4, quarters being the matching coverage
- blitz: a blitz package sends its rushers (`realroster_check.BLITZ_CALL`) where the field otherwise flipped a coin: a
  linebacker, a safety, or both (`initiative.BLITZ_PACKAGES`)
- run or pass: the field's guess from the situation (`realroster_check.runRate`), tilted by the plan's run-stop focus at
  the scale the legacy emphasis used ((focus - 0.5) x 0.5)
The rating multipliers themselves have no place on a field of players; what they stood for is the call above.
"""
import realroster_check as RC

MAN_CALLS = (('cover1', 0.24), ('cover2man', 0.05))
ZONE_CALLS = (('cover3', 0.35), ('cover4', 0.18), ('cover2', 0.13))
FOCUS_TILT = 0.5
# the game plan's package, as the field sends it (`initiative.BLITZ_PACKAGES`)
BLITZ_KINDS = {'LB_BLITZ': 'lb', 'SAFETY_BLITZ': 'safety', 'ALL_OUT': 'allOut'}


def scheme(play):
    """The defense's scheme for this snap, as the legacy resolver took it: pre-rolled, else the game plan's."""
    pre = getattr(play, '_preRolledScheme', None)
    if pre is not None:
        play._preRolledScheme = None
        return pre
    g = play.game
    home = g.offensiveTeam is g.homeTeam
    plan = g.awayDefGameplan if home else g.homeDefGameplan
    try:
        import gameplan as GP
    except Exception:                                  # pragma: no cover
        return None
    if plan is None:
        return None
    diff = (g.homeScore - g.awayScore) if home else (g.awayScore - g.homeScore)
    return GP.getDefensiveScheme(plan, g.down, g.yardsToFirstDown, 100 - g.yardsToEndzone, diff,
                                 g.currentQuarter, g.gameClockSeconds)


def _plan(play):
    g = play.game
    return g.awayDefGameplan if g.offensiveTeam is g.homeTeam else g.homeDefGameplan


def coverageCall(sch, rng):
    """The field's named coverage for the scheme's type, or None to let the field call its own."""
    kind = getattr((sch or {}).get('coverageType'), 'name', None)
    if kind == 'MATCH':
        return 'cover4'
    calls = MAN_CALLS if kind == 'MAN' else ZONE_CALLS if kind == 'ZONE' else None
    if calls is None:
        return None
    pick = rng.random() * sum(w for _n, w in calls)
    for name, w in calls:
        pick -= w
        if pick <= 0.0:
            return name
    return calls[-1][0]


def expects(play, sit, rng):
    """Run or pass: the field's guess from the situation, tilted by the plan's run-stop focus."""
    p = RC.runRate(sit['down'], sit['ytg'], sit['toEndzone'])
    plan = _plan(play)
    if plan is not None:
        p += (float(getattr(plan, 'runStopFocus', 0.5) or 0.5) - 0.5) * FOCUS_TILT
    p = max(0.03, min(0.97, p))
    return 'run' if rng.random() < p else 'pass'


def fooled(play, kind):
    """The defense guessed wrong by design (audit I): a correct RPO read, or a trick play's fake, left the legacy resolver
    a bonus to apply -- open receivers on the throw, a light box for the run. On the field that IS the defense expecting
    the other play."""
    if kind == 'pass':
        return (getattr(play, '_rpoOpennessBonus', 0.0) or 0.0) > 0.0 or (getattr(play, '_trickOpennessBonus', 0.0) or 0.0) > 0.0
    return (getattr(play, '_rpoRunRelief', 0.0) or 0.0) > 0.0 or (getattr(play, '_trickRunRelief', 0.0) or 0.0) > 0.0


def arm(play, sit, rng, kind):
    """Set the builders' calls for this snap; returns the scheme (for the coverage name, on a pass)."""
    sch = scheme(play)
    pkg = sch.get('blitzPackage') if (sch is not None and kind == 'pass') else None
    RC.BLITZ_CALL = (BLITZ_KINDS.get(getattr(pkg, 'name', None), 'lb') if pkg is not None else False) \
        if (sch is not None and kind == 'pass') else None
    RC.EXPECTS_CALL = ('run' if kind == 'pass' else 'pass') if fooled(play, kind) else expects(play, sit, rng)
    return sch


def disarm():
    RC.BLITZ_CALL = None
    RC.EXPECTS_CALL = None
