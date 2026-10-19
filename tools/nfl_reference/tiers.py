"""What a low-rated player looks like against a high-rated one (2026-10-14; owner: *"we need to see what a low rated player
looks like vs a high rated player"*).

The same seeded real-roster plays are run with ONE player's ratings set to a tier -- every rating he carries into the
engine (and his speed) -- and everything else left as drawn, so the only difference between the rows is that man. The
league is fitted with average players; this is the check that the attributes then make players play differently.
  qb  -- dropbacks: completion, yards per attempt, interceptions, sacks, scrambles, throwaways, aDOT
  rb  -- carries: yards per carry, stuffed, 10+ and 20+
  wr  -- dropbacks with wr1 at the tier: how often he is the target, and his catch rate, yards and YAC per target
  cb  -- dropbacks with cb1 at the tier (he covers wr1): throws to wr1 -- completion, yards per target, his picks
  de  -- dropbacks with the end at the tier: sacks, and how many are his
`attr:NAME` sets that one rating alone (everything else at 80), to find which one makes the spread.
GROUP (owner: *"I'd also like to see how mental/non physical atributes affect performance"*): `all` sets every rating;
`mental` sets only the mind -- instinct, focus, discipline, poise, vision, creativity, xFactor -- with his body held at
80; `physical` the reverse (accuracy and hands count as body: they are skills of the hands and arm). `experience` sets
his experience alone (the tiers are experience, 0 his first game to 100), everything else as drawn (base attributes 4b).
Usage: python tools/nfl_reference/tiers.py qb|rb|wr|cb|de N [all|mental|physical] [tiers...]   (run from the repo root)"""
import os
import sys
import random
import logging
import statistics as st
from multiprocessing import Pool

TIERS = (60.0, 70.0, 80.0, 90.0, 99.0)
MENTAL = ('instinct', 'focus', 'discipline', 'poise', 'vision', 'creativity', 'xFactor', 'pressureHandling')
GROUP = 'all'
# ⚠️ ARCHETYPES (owner: *"id hope that archetypes would emerge with different mental attributes"*): the body at 80, the
# mind a mix -- `profile:NAME` in place of a tier runs that mix.
PROFILES = {
    'average': {},
    'gunslinger': {'creativity': 95, 'xFactor': 95, 'discipline': 65},
    'manager': {'discipline': 95, 'creativity': 65, 'xFactor': 65},
    'general': {'instinct': 95, 'vision': 95, 'focus': 95},
    'rattled': {'poise': 60, 'focus': 60},
    'cool': {'poise': 95, 'focus': 95},
    'acc60': {'accuracy': 60}, 'acc99': {'accuracy': 99},   # one attribute alone: how much it moves a passer
    'scrambler': {'agility': 95, 'speed': 92, 'armStrength': 72},   # owns the escape (the QB arsenal)
    'improvisor': {'agility': 95, 'vision': 72},                     # owns the throw on the run
    'surgeon': {'accuracy': 95, 'armStrength': 72},                  # owns the touch throw
    # backs (owner: *"what about archetypes for other positions, like RB or WR?"*) -- mind and body
    'patient': {'vision': 95, 'discipline': 95, 'instinct': 90},
    'improviser': {'creativity': 95, 'xFactor': 95, 'discipline': 65},
    'power': {'power': 95, 'agility': 70, 'speed': 75},
    'scat': {'agility': 95, 'speed': 92, 'power': 65},
    # receivers
    'technician': {'discipline': 95, 'instinct': 95, 'focus': 95},
    'playmaker': {'creativity': 95, 'xFactor': 95},
    'possession': {'hands': 95, 'physicality': 90, 'speed': 72, 'quickness': 75},
    'deepthreat': {'speed': 95, 'quickness': 90, 'hands': 75},
    'contested': {'physicality': 95, 'reach': 95, 'hands': 90, 'speed': 75},
}


def setTier(d, tier, skip=('route',)):
    if GROUP == 'experience':          # his experience alone (0 his first game .. 100), everything else as drawn
        d['experience'] = float(tier)
        return
    if isinstance(tier, str):
        prof = PROFILES[tier.split(':', 1)[1]]
        for k, v in list(d.items()):
            if k not in skip and isinstance(v, (int, float)) and not isinstance(v, bool):
                d[k] = float(prof.get(k, 80.0))
                if k == 'pressureHandling':
                    d[k] = max(-10.0, min(10.0, (d[k] - 80.0) / 2.0))
        return
    for k, v in list(d.items()):
        if k not in skip and isinstance(v, (int, float)) and not isinstance(v, bool):
            mind = k in MENTAL
            if GROUP.startswith('attr:'):
                d[k] = tier if k == GROUP.split(':', 1)[1] else 80.0     # one attribute alone (`attr:NAME`)
            elif GROUP == 'all' or (GROUP == 'mental') == mind:
                d[k] = tier
            else:
                d[k] = 80.0
            if k == 'pressureHandling':
                d[k] = max(-10.0, min(10.0, (d[k] - 80.0) / 2.0))   # a signed nerve, not a rating


def _speed(tier):
    if isinstance(tier, str):
        return float(PROFILES[tier.split(':', 1)[1]].get('speed', 80.0))
    return tier if (GROUP in ('all', 'physical') or GROUP == 'attr:speed') else 80.0


def _pass(args):
    pos, tier, i, group = args
    global GROUP
    GROUP = group
    logging.disable(50)
    import realroster_check as RC
    import initiative
    rng = random.Random(4242 * 1000003 + i)
    o, d, c, dep, _r, _q = RC.buildPass(rng)
    if pos == 'qb':
        setTier(o['qb'], tier)
    elif pos == 'wr':
        if 'wr1' in c['receivers']:
            setTier(c['receivers']['wr1'], tier)
    elif pos in ('cb', 'de'):
        slot = 'cb1' if pos == 'cb' else 'de'
        if slot in d['attrs']:
            setTier(d['attrs'][slot], tier)
            if group != 'experience':
                d['speeds'][slot] = _speed(tier)
        # ⚠️ AND HIS COVERAGE ENTRY, WHICH WINS: the harness also describes a cover man under the receiver he covers
        # (`defense['coverage']`), and the field lays that over his profile -- set only the profile, a corner's instinct and
        # vision stayed his own and his mind read as reaching nothing
        man = {'cb': 'wr1', 'de': 'te'}.get(pos)
        cov = (d.get('coverage') or {}).get(man)
        if isinstance(cov, dict):
            setTier(cov, tier, skip=('route', 'technique'))
            if 'speed' in cov and group != 'experience':
                cov['speed'] = _speed(tier)
    r = initiative.resolve(o, d, c, dep, rng)
    return (r['outcome'], r.get('target'), r.get('aimYards'), r.get('airYards'), r.get('yac'), r.get('sackedBy'),
            r.get('interceptedBy'))


def _run(args):
    _pos, tier, i, group = args
    global GROUP
    GROUP = group
    logging.disable(50)
    import realrun_check as RR
    import initiative as I
    import field_state as FS
    rng = random.Random(4242 * 1000003 + 7 + i)
    off, dfn = RR.carry(rng)
    setTier(off['attrs']['rb'], tier)
    if group != 'experience':
        off['speeds']['rb'] = _speed(tier)
    gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
    r = I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))
    return (r['yards'], r.get('afterContact'), len(r.get('moves') or ()), r.get('gap'), r.get('atLine'))


def report(pos, tier, rows):
    if pos == 'rb':
        n = len(rows)
        ys = [r[0] for r in rows]
        ac = [r[1] for r in rows if r[1] is not None]
        return 'ypc %5.2f | stuffed %4.1f%% | 10+ %4.1f%% | 20+ %4.1f%% | after contact %4.2f | moves a carry %4.2f' % (
            st.mean(ys), 100 * sum(y <= 0 for y in ys) / n, 100 * sum(y >= 10 for y in ys) / n,
            100 * sum(y >= 20 for y in ys) / n, st.mean(ac) if ac else 0.0, st.mean(r[2] for r in rows))
    n = len(rows)
    att = [r for r in rows if r[0] in ('complete', 'incomplete', 'interception', 'throwaway')]
    yards = lambda r: ((r[3] or 0) + (r[4] or 0)) if r[0] == 'complete' else 0.0
    if pos == 'qb':
        aimed = [r for r in att if r[2] is not None]
        return 'comp %4.1f%% | Y/A %5.2f | INT %3.1f%% | sack %4.1f%% | scramble %3.1f%% | throwaway %3.1f%% | aDOT %4.1f' % (
            100 * sum(r[0] == 'complete' for r in att) / len(att), st.mean(yards(r) for r in att),
            100 * sum(r[0] == 'interception' for r in att) / len(att), 100 * sum(r[0] == 'sack' for r in rows) / n,
            100 * sum(r[0] == 'scramble' for r in rows) / n, 100 * sum(r[0] == 'throwaway' for r in rows) / n,
            st.mean(r[2] for r in aimed))
    if pos in ('wr', 'cb'):
        t = [r for r in att if r[1] == 'wr1']
        comps = [r for r in t if r[0] == 'complete']
        return '%s wr1 targeted %4.1f%% at %4.1f yd | caught %4.1f%% | yards/target %5.2f | YAC %4.1f | picked %3.1f%%%s' % (
            '' if pos == 'wr' else 'throws at his man:', 100 * len(t) / max(1, len(att)),
            st.mean([r[2] for r in t if r[2] is not None] or [0.0]),
            100 * len(comps) / max(1, len(t)), st.mean(yards(r) for r in t) if t else 0.0,
            st.mean((r[4] or 0) for r in comps) if comps else 0.0, 100 * sum(r[0] == 'interception' for r in t) / max(1, len(t)),
            (' | his picks %d' % sum(r[6] == 'cb1' for r in rows)) if pos == 'cb' else '')
    if pos == 'de':
        return 'sack %4.1f%% | by the end %4.1f%% of dropbacks | comp %4.1f%%' % (
            100 * sum(r[0] == 'sack' for r in rows) / n, 100 * sum(r[5] == 'de' for r in rows) / n,
            100 * sum(r[0] == 'complete' for r in att) / max(1, len(att)))


if __name__ == '__main__':
    sys.path.insert(0, '.')
    pos, n = sys.argv[1], int(sys.argv[2])
    rest = sys.argv[3:]
    group = rest.pop(0) if rest and (rest[0] in ('all', 'mental', 'physical', 'experience') or rest[0].startswith('attr:')) else 'all'
    tiers = [x if x.startswith('profile:') else float(x) for x in rest] or TIERS
    fn = _run if pos == 'rb' else _pass
    with Pool(4) as p:
        for tier in tiers:
            rows = p.map(fn, [(pos, tier, i, group) for i in range(n)], chunksize=25)
            print('%s %-8s %-18s | %s' % (pos, group, tier, report(pos, tier, rows)), flush=True)
