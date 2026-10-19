"""Simulated careers: the old single arc against per-base development (base attributes step 4), the same players.
Owner, 2026-10-18: *"measure age curves against the NFL (top speed by age) over simulated careers"*.

N players a position drawn the way a rookie class is (`playerManager.createPlayer` seeds, the entry discount), each trained
every offseason under an average coach for 14 seasons with no retirement, once with the old generation and arc and once
with bases (`base_attributes`), the same seeds. By career season (age ~21 + season): the mean player rating, top speed in
yards a second (`field.yardsPerSecond`), and the mind skills; and for bases each base. The NFL reference for speed:
`tools/nfl_reference/bdb_speed_by_age.py` (holds to ~25, then ~0.1 yd/s a season).
Usage: python tools/career_check.py [N] [seasons]"""
import os
import sys
import random
import statistics as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np                                      # noqa: E402
import base_attributes as BA                            # noqa: E402
import floosball_player as FP                           # noqa: E402
import field                                            # noqa: E402
from constants import GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD, PROSPECT_ENTRY_DISCOUNT   # noqa: E402

CLASSES = {'QB': FP.PlayerQB, 'RB': FP.PlayerRB, 'WR': FP.PlayerWR, 'TE': FP.PlayerTE, 'K': FP.PlayerK}


def careers(pos, n, seasons, bases, seed):
    BA.BASE_ATTRIBUTES = bases
    random.seed(seed)
    np.random.seed(seed)
    out = []
    for i in range(n):
        ps = int(np.clip(np.random.normal(GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD), 60, 100))
        ms = int(np.clip(np.random.normal(GEN_TRUESKILL_MEAN, GEN_TRUESKILL_STD), 60, 100))
        p = CLASSES[pos](ps, ms)
        p.id = 100000 + i
        p.seasonsPlayed = 0
        p.applyEntryDiscount(PROSPECT_ENTRY_DISCOUNT)
        line = []
        for k in range(1, seasons + 1):
            a = p.attributes
            rec = {'rating': p.playerRating, 'yps': field.yardsPerSecond(a.speed), 'instinct': a.instinct,
                   'focus': a.focus, 'creativity': a.creativity, 'discipline': a.discipline,
                   'expected': p.computeExpectedRating(), 'longevity': a.longevity}
            if bases:
                rec.update(a.bases)
            line.append(rec)
            p.seasonsPlayed = k
            p.offseasonTraining(coachDevRating=80, fundingDevBonus=0.0)
        out.append(line)
    return out


ACTIVE_PAST = 1                  # a season counts while season <= longevity + this (retirement comes around there)


def active(l, k):
    return k + 1 <= l[k]['longevity'] + ACTIVE_PAST


def mean(lines, k, key):
    v = [l[k][key] for l in lines if key in l[k] and active(l, k)]
    return st.mean(v) if v else float('nan')


def league(lines, key):
    """Every season inside a career, together -- roughly the league at steady state."""
    v = [l[k][key] for l in lines for k in range(len(l)) if active(l, k)]
    return st.mean(v), st.pstdev(v)


def fitStretch(n, seasons):
    """`base_attributes.RATING_STRETCH` refitted on careers: unstretched base ratings over every season inside a career,
    scaled and shifted so their mean and spread are the old arc's (the league the tiers, cards and front office read)."""
    saved = dict(BA.RATING_STRETCH)
    BA.RATING_STRETCH.clear()
    for pos in CLASSES:
        om, osd = league(careers(pos, n, seasons, False, 11), 'rating')
        rm, rsd = league(careers(pos, n, seasons, True, 11), 'rating')
        centre = saved[pos][0]
        k = osd / rsd
        print("    '%s': (%.1f, %.1f, %.2f)," % (pos, centre, om - k * (rm - centre), k))
    BA.RATING_STRETCH.update(saved)


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    seasons = int(sys.argv[2]) if len(sys.argv) > 2 else 14
    if os.environ.get('FLOOS_FIT_STRETCH') == '1':
        fitStretch(n, seasons)
        return
    allOld, allNew = [], []
    for pos in CLASSES:
        old = careers(pos, n, seasons, False, 11)
        new = careers(pos, n, seasons, True, 11)
        allOld += old if pos != 'K' else []
        allNew += new if pos != 'K' else []
        print('\n%s: player rating by career season (old arc | bases)' % pos)
        print('  season  ' + ''.join('%6d' % k for k in range(1, seasons + 1)))
        print('  old     ' + ''.join('%6.1f' % mean(old, k, 'rating') for k in range(seasons)))
        print('  bases   ' + ''.join('%6.1f' % mean(new, k, 'rating') for k in range(seasons)))
        print('  league (every season inside a career): old %.1f sd %.1f | bases %.1f sd %.1f'
              % (league(old, 'rating') + league(new, 'rating')))
    print('\nRB / WR / TE / QB together, by career season (age ~21 + season)')
    print('  season          ' + ''.join('%6d' % k for k in range(1, seasons + 1)))
    for key, label in (('rating', 'rating'), ('expected', 'expected'), ('yps', 'top yd/s'), ('instinct', 'instinct'),
                       ('focus', 'focus'), ('creativity', 'creativity'), ('discipline', 'discipline')):
        fmt = '%6.2f' if key == 'yps' else '%6.1f'
        print('  %-8s old    ' % label + ''.join(fmt % mean(allOld, k, key) for k in range(seasons)))
        print('  %-8s bases  ' % label + ''.join(fmt % mean(allNew, k, key) for k in range(seasons)))
    print('\nbases, mean by career season')
    for name in BA.AGING:
        print('  %-13s' % name + ''.join('%6.1f' % mean(allNew, k, name) for k in range(seasons)))
    # Speed against the NFL: the change from his own fastest season, by season.
    for label, lines in (('old', allOld), ('bases', allNew)):
        d = []
        for k in range(seasons):
            v = [l[k]['yps'] - max(x['yps'] for x in l[:k + 1]) for l in lines if active(l, k)]
            d.append(st.mean(v) if v else float('nan'))
        print('  %-6s top speed below his fastest so far, yd/s: ' % label + ' '.join('%+.2f' % x for x in d))


if __name__ == '__main__':
    main()
