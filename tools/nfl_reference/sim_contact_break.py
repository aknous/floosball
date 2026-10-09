"""Does the first man to reach the carrier make the tackle -- the drills, measured the way `bdb_contact_break.py`
measures the NFL: the first live defender to come within CONTACT_YARDS of the carrier, the angle he came from (bearing
off the carrier's heading: front < 60 deg, side, behind > 120 deg), and whether HE brought him down. And when he did
not, how the carrier got away: a move before contact, a dive that missed, or tearing out of a grip.

The drills are one live defender each and deterministic per setup, so every Carry-vs-Tackle drill is replayed under
SEEDS different dice (`random.Random` re-seeded per replay). Usage: python tools/nfl_reference/sim_contact_break.py [seeds]"""
import collections, math, os, random, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.join(os.getcwd(), 'tools/viewer'))
import logging; logging.disable(logging.CRITICAL)
import field_state as FS
import drills as D

CONTACT_YARDS = 1.0
SEEDS = int(sys.argv[1]) if len(sys.argv) > 1 else 20

_Random = random.Random
offset = [0]


class _Seeded(_Random):
    def __init__(self, x=None):
        super().__init__((x or 0) + 7919 * offset[0])


random.Random = _Seeded
orig = FS.FieldState.step
cur = {}


def side(bearing):
    return 'front' if bearing < 60 else ('behind' if bearing > 120 else 'side')


def step(self, *a, **k):
    out = orig(self, *a, **k)
    rb = self.get('rb')
    for d in self.actors.values():
        if d.side != FS.DEFENSE or getattr(d, 'dummy', False):
            continue
        if getattr(d, 'wrapping', None) == 'rb':
            cur['wrapped'].add(d.slot)
        if cur['first'] is None and math.hypot(d.x - rb.x, d.y - rb.y) <= CONTACT_YARDS:
            sp = math.hypot(rb.vxs, rb.vys)
            hx, hy = (rb.vxs / sp, rb.vys / sp) if sp > 0.1 else (1.0, 0.0)
            bx, by = d.x - rb.x, d.y - rb.y
            n = math.hypot(bx, by) or 1.0
            cur['first'] = (d.slot, math.degrees(math.acos(max(-1.0, min(1.0, (hx * bx + hy * by) / n)))))
    return out


FS.FieldState.step = step
tally = collections.defaultdict(lambda: collections.Counter())
for s in range(SEEDS):
    offset[0] = s
    for kind, n in (('tackle', len(D.tackleConfigs())), ('run', len(D.runConfigs())),
                    ('oklahoma', len(D.okConfigs())), ('chase', len(D.chaseConfigs()))):
        for i in range(n):
            cur.update(first=None, wrapped=set())
            log0 = None
            r, _ = D.play(kind, i)
            if cur['first'] is None:
                continue
            slot, bearing = cur['first']
            by = r.get('madeTackle') or r.get('tackler_')
            sd = side(bearing)
            t = tally[sd]
            t['n'] += 1
            if by == slot:
                t['made'] += 1
            elif slot in cur['wrapped']:
                t['tore free of the grip'] += 1
            else:
                t['never got hold (move, dive, or passed by)'] += 1
for sd in ('front', 'side', 'behind'):
    t = tally[sd]
    if not t['n']:
        continue
    rest = ', '.join('%s %d' % (k, v) for k, v in t.items() if k not in ('n', 'made'))
    print('from %-6s n %4d  first man makes it %4.0f%%   %s' % (sd, t['n'], 100.0 * t['made'] / t['n'], rest))
