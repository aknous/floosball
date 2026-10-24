import json, pathlib, sys
from PIL import Image
T = json.load(open('teams.json'))
out = pathlib.Path('sheets')
for t in T[int(sys.argv[1]):int(sys.argv[2])]:
    ab = t['abbr']
    S = Image.new('RGB', (960, 13 * 540 + 36), (11, 18, 32))
    for n in range(6):
        S.paste(Image.open(f'teams/{ab}_L{n}.png').convert('RGB'), (0, 540 * n))
        S.paste(Image.open(f'teams/{ab}_kick{n}.png').convert('RGB'), (0, 540 * (6 + n)))
    S.paste(Image.open(f'teams/{ab}_kick0d.png').convert('RGB'), (0, 540 * 12))
    S.paste(Image.open(f'teams/{ab}_kit.png').convert('RGB'), (0, 7020))
    S.save(out / f'{ab}.webp', lossless=True, quality=100, method=4)
