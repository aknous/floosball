"""Re-film chosen plays of a captured game from their saved inputs, splicing the new tapes in.
Usage (repo root): python refilm.py game.json out.json IDX [IDX ...]   (IDX = the tape's _idx)"""
import sys, os, json, pickle
ROOT = os.getcwd(); sys.path[:0] = [ROOT, os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'tools', 'viewer')]
os.environ['FLOOS_PHYSICS_WORKERS'] = '0'
import physics_worker as PW, initiative as I
import export as EX
I.FILM_AFTER_WHISTLE = EX.AFTER_WHISTLE_SECONDS
src, dst, idxs = sys.argv[1], sys.argv[2], [int(x) for x in sys.argv[3:]]
d = json.load(open(src))
for idx in idxs:
    old = next(t for t in d['tapes'] if t['_idx'] == idx)
    module, name, s, args, kw = pickle.load(open(src + '.inputs/%d.pkl' % idx, 'rb'))
    tape = EX.Tape(); EX._TAPE[0] = tape
    try:
        PW._run(module, name, s, args, kw)
    finally:
        EX._TAPE[0] = None
    new = tape.payload({'kind': name})
    new['sides'] = {k: v.get('side') for k, v in (new.get('info') or {}).items()}
    new.pop('perception', None); new.pop('info', None)
    for k in ('playNumber', '_pid', 'names', 'offense', 'secs', '_idx'):
        new[k] = old.get(k)
    d['tapes'][d['tapes'].index(old)] = new
    print('refilmed', idx, len(old.get('frames', [])), '->', len(new.get('frames', [])))
json.dump(d, open(dst, 'w'))
