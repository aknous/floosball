"""NFL Big Data Bowl 2022: how fast a returner is going when the first tackler reaches him, against his own top
speed on that return -- the open-field version of 'does a runner gather before contact'.

Reference only -- licensed competition data, kept outside version control in the main checkout's
data/datasets/. Punt and kick returns (specialTeamsResult 'Return'), 2018 season. At the 'first_contact'
event: the returner's speed, his peak speed earlier in the return, and the nearest opponent's speed and
bearing from the returner's heading (0 = in his path, 180 = behind). Relative geometry only.
Usage: python tools/nfl_reference/bdb_return_contact.py"""
import csv, collections, math, os, statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
plays = {}
for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
    if r['specialTeamsResult'] == 'Return' and r['returnerId'] not in ('NA', ''):
        plays[(r['gameId'], r['playId'])] = r['returnerId'].split(';')[0].split('.')[0]

frames = collections.defaultdict(lambda: collections.defaultdict(list))
for r in csv.DictReader(open(os.path.join(D, 'tracking2018.csv'))):
    k = (r['gameId'], r['playId'])
    if k in plays:
        frames[k][int(r['frameId'])].append(r)


def vel(r):
    s = float(r['s'])
    th = math.radians(float(r['dir'])) if r['dir'] not in ('NA', '') else 0.0
    return s * math.sin(th), s * math.cos(th), s


rows = []
for k, fr in frames.items():
    ret = plays[k]
    ids = sorted(fr)
    ev = {f: next((r['event'] for r in fr[f] if r['event'] not in ('None', '', 'NA')), None) for f in ids}
    start = next((f for f in ids if ev[f] in ('punt_received', 'kick_received', 'fair_catch')), None)
    contact = next((f for f in ids if ev[f] == 'first_contact'), None)
    if start is None or contact is None or contact <= start or ev[start] == 'fair_catch':
        continue
    me = lambda f: next((r for r in fr[f] if r['nflId'] == ret), None)
    c = me(contact)
    if c is None:
        continue
    peak = max((float(me(f)['s']) for f in ids if start <= f <= contact and me(f) is not None), default=0.0)
    team = c['team']
    opp = [r for r in fr[contact] if r['team'] not in (team, 'football')]
    if not opp:
        continue
    cx, cy = float(c['x']), float(c['y'])
    cvx, cvy, cs = vel(c)
    t = min(opp, key=lambda r: math.hypot(float(r['x']) - cx, float(r['y']) - cy))
    tx, ty = float(t['x']), float(t['y'])
    d = math.hypot(tx - cx, ty - cy) or 1e-9
    bearing = math.degrees(math.acos(max(-1.0, min(1.0, ((tx - cx) * cvx + (ty - cy) * cvy) / (d * cs))))) if cs > 0.5 else 0.0
    rows.append({'speed': cs, 'peak': peak, 'share': cs / peak if peak > 0.5 else 0.0,
                 'tackler': float(t['s']), 'bearing': bearing, 'secs': (contact - start) / 10.0})

q = lambda v, p: sorted(v)[int(p * (len(v) - 1))]
print('returns with a first contact: %d' % len(rows))
for key, lab in (('speed', 'returner speed at contact'), ('peak', 'his peak before it'), ('share', 'contact / peak'),
                 ('tackler', 'nearest tackler speed'), ('secs', 'seconds from the catch')):
    v = [r[key] for r in rows]
    print('  %-26s p25 %.2f  p50 %.2f  p75 %.2f' % (lab, q(v, .25), q(v, .5), q(v, .75)))
for name, sel in (('front', lambda b: b < 60), ('side', lambda b: 60 <= b <= 120), ('behind', lambda b: b > 120)):
    sub = [r for r in rows if sel(r['bearing'])]
    if sub:
        print('  from the %-6s n=%4d  returner %.1f yd/s (%.0f%% of his peak)  tackler %.1f' % (
            name, len(sub), st.median(r['speed'] for r in sub), 100 * st.median(r['share'] for r in sub),
            st.median(r['tackler'] for r in sub)))
