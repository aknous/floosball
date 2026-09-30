"""NFL Big Data Bowl 2021: where the tackle comes from on a caught pass.

Reference only -- the data is licensed for the competition and lives outside version control, in the
main checkout's data/datasets/ (excluded locally). 2021 tracks the skill players and the defense (no
linemen), and labels 'first_contact' and 'tackle', which is what this reads.

For every completed pass that ends in a tackle: the carrier is the offensive player nearest the ball
at the catch, the tackler is the first name in the description's parentheses (matched to the
defense by initial + surname; nearest defender at the tackle when it will not match). Measured on
the tackler at first contact, and half a second before it:

- distance to the carrier (centre to centre, yards);
- bearing from the carrier's heading: 0 = square in his path, 180 = dead behind;
- the carrier's speed, and how fast the tackler closes along the line between them (negative = the
  carrier is pulling away).

Relative geometry only, so no field normalisation is needed. Compare with `sim_tackle.py`.
Usage: python tools/nfl_reference/bdb_tackle.py [weeks]"""
import csv, collections, glob, math, os, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
LOOKBACK_FRAMES = 5                                          # 0.5 s at 10 Hz
ARRIVE_YARDS = 1.0                                           # centre to centre: his body is on him

plays = {}
for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
    if r['passResult'] == 'C':
        plays[(r['gameId'], r['playId'])] = r

frames = collections.defaultdict(lambda: collections.defaultdict(list))
weeks = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
for w in weeks[:int(sys.argv[1]) if len(sys.argv) > 1 else 4]:
    for r in csv.DictReader(open(w)):
        k = (r['gameId'], r['playId'])
        if k in plays:
            frames[k][int(r['frameId'])].append(r)


def vel(r):
    s = float(r['s'])
    th = math.radians(float(r['dir'])) if r['dir'] not in ('NA', '') else 0.0
    return s * math.sin(th), s * math.cos(th), s


def geometry(car, tk):
    cx, cy, tx, ty = float(car['x']), float(car['y']), float(tk['x']), float(tk['y'])
    cvx, cvy, cs = vel(car)
    tvx, tvy, ts = vel(tk)
    dx, dy = tx - cx, ty - cy
    d = math.hypot(dx, dy) or 1e-9
    bearing = 0.0
    if cs > 0.5:
        cosb = (dx * cvx + dy * cvy) / (d * cs)
        bearing = math.degrees(math.acos(max(-1.0, min(1.0, cosb))))
    closing = -((tvx - cvx) * dx + (tvy - cvy) * dy) / d     # rate the gap shrinks
    return d, bearing, cs, ts, closing


def tacklerName(desc):
    m = re.search(r'\(([^)]*)\)\.?\s*$', desc) or re.search(r'\(([^)]*)\)', desc)
    if not m:
        return None
    name = m.group(1).split(',')[0].split(';')[0].strip()
    return name if '.' in name else None


def matches(abbrev, display):
    ini, _, last = abbrev.partition('.')
    parts = display.split()
    return bool(parts) and parts[0][:1] == ini[:1] and parts[-1].lower() == last.strip().lower()


rows = []
for k, fr in frames.items():
    ids = sorted(fr)
    evs = {f: next((r['event'] for r in fr[f] if r['event'] not in ('None', '')), None) for f in ids}
    caught = next((f for f in ids if evs[f] == 'pass_outcome_caught'), None)
    tackle = next((f for f in ids if evs[f] == 'tackle'), None)
    if caught is None or tackle is None or tackle <= caught:
        continue
    contact = next((f for f in ids if evs[f] == 'first_contact' and caught <= f <= tackle), tackle)
    ball = next((r for r in fr[caught] if r['team'] == 'football'), None)
    if ball is None:
        continue
    bx, by = float(ball['x']), float(ball['y'])
    offense = {r['team'] for r in fr[ids[0]] if r['position'] == 'QB'}
    if not offense:
        continue
    oTeam = next(iter(offense))
    off = [r for r in fr[caught] if r['team'] == oTeam]
    if not off:
        continue
    carId = min(off, key=lambda r: math.hypot(float(r['x']) - bx, float(r['y']) - by))['nflId']
    def row(f, pid):
        return next((r for r in fr[f] if r['nflId'] == pid), None)
    car = row(tackle, carId)
    defense = [r for r in fr[tackle] if r['team'] not in (oTeam, 'football')]
    if car is None or not defense:
        continue
    nm = tacklerName(plays[k]['playDescription'])
    named = [r for r in defense if nm and matches(nm, r['displayName'])]
    tk = named[0] if named else min(defense, key=lambda r: math.hypot(float(r['x']) - float(car['x']), float(r['y']) - float(car['y'])))
    out = {'named': bool(named), 'contactToTackle': (tackle - contact) / 10.0}
    # his own arrival: the first frame after the catch with his body on the carrier
    arrive = None
    for f in ids:
        if caught <= f <= tackle:
            c, t = row(f, carId), row(f, tk['nflId'])
            if c and t and math.hypot(float(c['x']) - float(t['x']), float(c['y']) - float(t['y'])) <= ARRIVE_YARDS:
                arrive = f
                break
    if arrive is None:
        continue
    for tag, f in (('contact', contact), ('before', max(ids[0], contact - LOOKBACK_FRAMES)),
                   ('approach', max(caught, arrive - 1)), ('approach5', max(caught, arrive - LOOKBACK_FRAMES))):
        c, t = row(f, carId), row(f, tk['nflId'])
        if c is None or t is None:
            break
        out[tag] = geometry(c, t)
    else:
        rows.append(out)


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(q * len(v)))]


print('caught passes ending in a tackle: %d (tackler named %.0f%%)' % (len(rows), 100 * sum(r['named'] for r in rows) / max(1, len(rows))))
for tag, label in (('contact', 'AT FIRST CONTACT (anyone\'s)'), ('before', '0.5 s BEFORE CONTACT'),
                   ('approach', 'THE TACKLER, THE FRAME BEFORE HIS OWN ARRIVAL'), ('approach5', 'THE TACKLER, 0.5 s BEFORE HIS ARRIVAL')):
    d = [r[tag][0] for r in rows]
    b = [r[tag][1] for r in rows]
    print('\n%s' % label)
    print('  distance  p10 %.2f  p50 %.2f  p90 %.2f' % (pct(d, .1), pct(d, .5), pct(d, .9)))
    print('  bearing   in front (<60) %.0f%%  side (60-120) %.0f%%  behind (>120) %.0f%%' % (
        100 * sum(x < 60 for x in b) / len(b), 100 * sum(60 <= x <= 120 for x in b) / len(b), 100 * sum(x > 120 for x in b) / len(b)))
    for name, sel in (('front', lambda x: x < 60), ('side', lambda x: 60 <= x <= 120), ('behind', lambda x: x > 120)):
        sub = [r[tag] for r in rows if sel(r[tag][1])]
        if sub:
            print('    %-6s n=%3d  dist p50 %.2f  carrier %.1f yd/s  tackler %.1f yd/s  closing p50 %.2f  pulling away %.0f%%' % (
                name, len(sub), st.median(s[0] for s in sub), st.median(s[2] for s in sub), st.median(s[3] for s in sub),
                st.median(s[4] for s in sub), 100 * sum(s[4] < 0 for s in sub) / len(sub)))
print('\ncontact -> tackle  p50 %.1f s  p90 %.1f s' % (pct([r['contactToTackle'] for r in rows], .5), pct([r['contactToTackle'] for r in rows], .9)))
