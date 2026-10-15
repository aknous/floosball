"""NFL Big Data Bowl 2022: a kick return up to first contact (2026-10-15, the return game's refit). For each kickoff
returned (2018, `specialTeamsResult` 'Return'): at the catch, the nearest coverage man; at the 'first_contact' event, the
yards the returner has gained from the catch, the seconds since it, his speed, the speeds of the two nearest coverage
men, and how many coverage men are in front of him (closer to his goal line than he is, by the play's direction) --
and the return's final yards. Reference only (licensed data outside version control).
Usage: python tools/nfl_reference/bdb_kick_return_contact.py"""
import csv, collections, math, os, statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
WANT = {'kick_received', 'first_contact'}


def q(v):
    v = sorted(v)
    return '  '.join('p%d %.1f' % (p, v[min(len(v) - 1, int(p / 100 * len(v)))]) for p in (10, 25, 50, 75, 90)) if v else '-'


def main():
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Kickoff' and r['specialTeamsResult'] == 'Return'
             and r['returnerId'] not in ('NA', '')}
    frames = collections.defaultdict(lambda: collections.defaultdict(list))
    with open(os.path.join(D, 'tracking2018.csv')) as fh:
        for r in csv.DictReader(fh):
            if r['event'] in WANT:
                k = (r['gameId'], r['playId'])
                if k in plays:
                    frames[k][r['event']].append(r)
    gained, secs, rs, cs, ahead, atCatch, final = [], [], [], [], [], [], []
    for k, ev in frames.items():
        p = plays[k]
        rid = p['returnerId'].split(';')[0].split('.')[0]
        if 'kick_received' not in ev or 'first_contact' not in ev:
            continue
        rec, fc = ev['kick_received'], ev['first_contact']
        r0 = next((r for r in rec if r['nflId'].split('.')[0] == rid), None)
        r1 = next((r for r in fc if r['nflId'].split('.')[0] == rid), None)
        if r0 is None or r1 is None:
            continue
        kicking = p['possessionTeam']
        team = r0['team']
        cov0 = [r for r in rec if r['team'] not in (team, 'football')]
        cov1 = [r for r in fc if r['team'] not in (team, 'football')]
        sgn = 1.0 if r1['playDirection'] == 'left' else -1.0      # the return runs against the kick's direction
        x0, x1 = float(r0['x']), float(r1['x'])
        gained.append(sgn * (x1 - x0))
        secs.append((float(fc[0]['frameId']) - float(rec[0]['frameId'])) / 10.0)
        rs.append(float(r1['s']))
        near = sorted(cov1, key=lambda r: math.hypot(float(r['x']) - x1, float(r['y']) - float(r1['y'])))[:2]
        cs += [float(r['s']) for r in near]
        ahead.append(sum(1 for r in cov1 if sgn * (float(r['x']) - x1) > 0))
        atCatch.append(min(math.hypot(float(r['x']) - x0, float(r['y']) - float(r0['y'])) for r in cov0))
        try:
            final.append(float(p['kickReturnYardage']))
        except ValueError:
            pass
    print('kick returns with a catch and a first contact: %d' % len(gained))
    print('nearest coverage at the catch      ', q(atCatch))
    print('yards gained to first contact      ', q(gained))
    print('seconds from catch to first contact', q(secs))
    print('returner speed at first contact    ', q(rs))
    print('two nearest cover men speed        ', q(cs))
    print('cover men still in front of him    ', q(ahead))
    print('return yards                       ', q(final))


if __name__ == '__main__':
    main()
