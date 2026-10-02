"""NFL Big Data Bowl 2022: when a team kicks off deep, flat, pooch or squib. 2018-20. Reference only (licensed data).

The kick type's share by the moment of the game (quarter, clock) and the score, from the kicking team's side.
Usage: python tools/nfl_reference/bdb_kick_choice.py"""
import collections, csv, os

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
KINDS = ('D', 'F', 'P', 'Q')


def _secs(clock):
    m, s = clock.split(':')[:2]
    return int(m) * 60 + int(s)


def main():
    pff = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'PFFScoutingData.csv')))}
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    by = collections.defaultdict(collections.Counter)
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if r['specialTeamsPlayType'] != 'Kickoff':
            continue
        kt = pff.get((r['gameId'], r['playId']), {}).get('kickType')
        if kt not in KINDS:
            continue
        own = r['yardlineSide'] == r['possessionTeam']
        if not own or r['yardlineNumber'] != '35':
            continue
        q, secs = int(r['quarter']), _secs(r['gameClock'])
        home = games[r['gameId']]['homeTeamAbbr'] == r['possessionTeam']
        lead = (int(r['preSnapHomeScore']) - int(r['preSnapVisitorScore'])) * (1 if home else -1)
        if q in (2, 4) and secs <= 120:
            when = 'Q%d last 2:00' % q
        elif q in (2, 4) and secs <= 300:
            when = 'Q%d 2:00-5:00' % q
        else:
            when = 'other'
        by[when][kt] += 1
        if q == 4 and secs <= 300:
            by['Q4 last 5:00, ' + ('ahead' if lead > 0 else 'tied' if lead == 0 else 'behind')][kt] += 1
    for when in sorted(by):
        c = by[when]
        n = sum(c.values())
        print('%-26s %5d  ' % (when, n) + '  '.join('%s %4.1f%%' % (k, 100.0 * c[k] / n) for k in KINDS))


if __name__ == '__main__':
    main()
