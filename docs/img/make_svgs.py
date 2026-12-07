"""Builds docs/img/banner.svg and docs/img/terminal.svg (animated README art) from the site's pixel sprites. Run: python3 docs/img/make_svgs.py"""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import re, json, random
S = open(ROOT + '/site/index.html').read()
F = json.loads('{' + re.search(r'const F = \{(.*?)\};', S, re.S).group(1).replace('\n', '') + '}')
WIDE = {"M": ["10001", "11011", "10101", "10001", "10001"], "N": ["1001", "1101", "1011", "1001", "1001"],
        "W": ["10001", "10001", "10101", "11011", "10001"]}
SP = json.loads(re.search(r'const SP = (\{.*?\});\n', S, re.S).group(1))
PAL = SP['palette']


def glyph(ch):
    if ch in WIDE:
        return WIDE[ch]
    g = F.get(ch, F[' '])
    return [g[r * 3:r * 3 + 3] for r in range(5)]


def text_w(s):
    return sum(len(glyph(c)[0]) + 1 for c in s) - 1


def text_path(s, x, y, k=1):
    """One <path> d-string of 1-px (k-scaled) squares."""
    d = []
    for ch in s:
        g = glyph(ch)
        for r, row in enumerate(g):
            for c, b in enumerate(row):
                if b == '1':
                    d.append('M%g %gh%gv%gh-%gz' % (x + c * k, y + r * k, k, k, k))
        x += (len(g[0]) + 1) * k
    return ''.join(d)


def sprite(rows, x, y, cols, flip=False):
    """Group pixels of a sprite by colour into paths."""
    by = {}
    for dy, row in enumerate(rows):
        if flip:
            row = row[::-1]
        for dx, ch in enumerate(row):
            if ch == '.':
                continue
            c = cols.get(ch) or PAL.get(ch, '#f0f')
            by.setdefault(c, []).append('M%d %dh1v1h-1z' % (x + dx, y + dy))
    return ''.join('<path fill="%s" d="%s"/>' % (c, ''.join(p)) for c, p in by.items())


COIN = ["..ooooo..", ".ollllooo", "ollwolwoo", "olwwwwwod", "olwowowod", "oowooowod", "ooooooodd", ".oooooddd", "..ddddd.."]
CC = {'o': '#ff6600', 'l': '#ff9a4d', 'w': '#ffffff', 'd': '#b34700'}
W, H, GROUND = 320, 96, 80
rnd = random.Random(7)
out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="960" height="288" shape-rendering="crispEdges">' % (W, H)]
out.append('''<style>
.tw{animation:tw 3s steps(2) infinite}
@keyframes tw{50%{opacity:.15}}
.shoot{animation:shoot 7s linear infinite;opacity:0}
@keyframes shoot{0%{transform:translate(0,0);opacity:0}2%{opacity:1}12%{transform:translate(-90px,36px);opacity:0}100%{opacity:0}}
.up{animation:up .5s steps(1) infinite}.hit{animation:hit .5s steps(1) infinite}
.b{animation-delay:-.25s}
@keyframes up{0%{opacity:1}50%{opacity:0}}
@keyframes hit{0%{opacity:0}50%{opacity:1}}
.pot{animation:pot .5s steps(1) infinite}
@keyframes pot{0%{transform:translate(0,0)}50%{transform:translate(0,1px)}}
.coin{animation:coin 2s ease-out infinite;opacity:0}
@keyframes coin{0%{transform:translate(0,0);opacity:0}10%{opacity:1}100%{transform:translate(var(--dx),-34px);opacity:0}}
.blink{animation:tw 1s steps(1) infinite}
.cloud{animation:cloud 60s linear infinite}
@keyframes cloud{from{transform:translateX(0)}to{transform:translateX(-360px)}}
</style>''')
out.append('<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0e0b25"/><stop offset=".7" stop-color="#2b2160"/><stop offset="1" stop-color="#4a2f6e"/></linearGradient></defs>')
out.append('<rect width="%d" height="%d" fill="url(#sky)"/>' % (W, H))
# stars
for i in range(70):
    x, y = rnd.randrange(W), rnd.randrange(GROUND - 22)
    sz = 2 if rnd.random() < .12 else 1
    col = rnd.choice(['#ffffff', '#ffffff', '#ffe9a8', '#c9c3ff'])
    cls = ' class="tw" style="animation-delay:-%.1fs;animation-duration:%.1fs"' % (rnd.random() * 3, 2 + rnd.random() * 3) if rnd.random() < .6 else ''
    out.append('<rect x="%d" y="%d" width="%d" height="%d" fill="%s"%s/>' % (x, y, sz, sz, col, cls))
# moon
moon = []
for y in range(9):
    for x in range(9):
        if (x - 4) ** 2 + (y - 4) ** 2 <= 17 and (x - 6) ** 2 + (y - 2) ** 2 > 10:
            moon.append('M%d %dh1v1h-1z' % (290 + x, 8 + y))
out.append('<path fill="#f4ecd8" d="%s"/>' % ''.join(moon))
# shooting star
out.append('<g class="shoot"><rect x="250" y="6" width="2" height="1" fill="#fff"/><rect x="252" y="5" width="3" height="1" fill="#fff" opacity=".6"/><rect x="255" y="4" width="3" height="1" fill="#fff" opacity=".3"/></g>')
# drifting clouds (two copies so the loop is seamless)
cl = 'M0 2h4v-1h3v-1h6v1h3v1h4v2h-20z'
out.append('<g class="cloud" fill="#3d3478">' + ''.join('<path transform="translate(%d %d)" d="%s"/>' % (x, y, cl) for x, y in
           [(40, 30), (150, 18), (230, 36), (400, 30), (510, 18), (590, 36)]) + '</g>')
# hills
h1 = ''.join('M%d %dh1v%dh-1z' % (x, int(64 + 5 * __import__('math').sin(x / 17) + 3 * __import__('math').sin(x / 7 + 1)), GROUND) for x in range(W))
out.append('<path fill="#2c3f5c" d="%s"/>' % h1)
h2 = ''.join('M%d %dh1v%dh-1z' % (x, int(72 + 3 * __import__('math').sin(x / 11 + 2) + 2 * __import__('math').sin(x / 5)), GROUND) for x in range(W))
out.append('<path fill="#2f5c3f" d="%s"/>' % h2)
# ground
out.append('<rect y="%d" width="%d" height="2" fill="#5aa93c"/><rect y="%d" width="%d" height="1" fill="#3f7d2a"/><rect y="%d" width="%d" height="%d" fill="#6b4423"/>' % (GROUND, W, GROUND + 2, W, GROUND + 3, W, H - GROUND - 3))
dots = ''.join('M%d %dh1v1h-1z' % (rnd.randrange(W), rnd.randrange(GROUND + 5, H)) for _ in range(60))
out.append('<path fill="#4e301a" d="%s"/>' % dots)
# title
title = 'MONMINE'
k = 5
tx = 14
out.append('<path fill="#1d1b17" d="%s"/>' % text_path(title, tx + 3, 14 + 3, k))
out.append('<path fill="#e8641c" d="%s"/>' % text_path(title, tx + 1.5, 14 + 1.5, k))
out.append('<path fill="#f4ecd8" d="%s"/>' % text_path(title, tx, 14, k))
tag = 'ALL YOUR PCS. ONE MONERO WALLET.'
out.append('<path fill="#ffb37a" d="%s"/>' % text_path(tag, tx, 48, 1))
out.append('<path fill="#1d1b17" d="%s"/><path fill="#ffd23f" class="blink" d="%s"/>' % (text_path('PRESS START', tx + 1, 59, 1), text_path('PRESS START', tx, 58, 1)))
# potato + miners
P = SP['sprites']['potato']
px, py = 220, GROUND - len(P)
out.append('<g class="pot">' + sprite(P, px, py, {}) + '</g>')
outfits = SP['outfits']
miners = [(px - 13, False, 0, ''), (px + len(P[0]) - 3, True, 1, ' b'), (px - 27, False, 2, ' b'), (px + len(P[0]) + 11, True, 3, '')]
for x, flip, o, extra in miners:
    cols = {'H': outfits[o][0], 'C': outfits[o][1]}
    y = GROUND - 15
    out.append('<g class="up%s">%s</g><g class="hit%s">%s</g>' % (extra, sprite(SP['sprites']['up'], x, y, cols, flip), extra, sprite(SP['sprites']['hit'], x, y, cols, flip)))
# coins popping from the potato
for i, dx in enumerate([-14, 6, -4, 16, -20, 10]):
    out.append('<g class="coin" style="--dx:%dpx;animation-delay:%.2fs">%s</g>' % (dx, i * .33, sprite(COIN, px + 11, py - 2, CC)))
# counter top-right
out.append('<path fill="#1d1b17" d="%s"/><path fill="#3ce68a" d="%s"/>' % (text_path('PCS 4/4', 247, 25, 1), text_path('PCS 4/4', 246, 24, 1)))
out.append('</svg>')
open(ROOT + '/docs/img/banner.svg', 'w').write('\n'.join(out))

# ── animated terminal ──
lines = [
    ('$ ', 'curl -fsSL https://monmine.vercel.app/install.sh | bash', '#e8641c', '#f4ecd8'),
    ('', '  ✓ Mac mini · Apple M2 · 8 threads', '', '#3ce68a'),
    ('', '  [1] Join "Home miners"  (found on your network)', '', '#f4ecd8'),
    ('', '  PIN › 4827', '', '#ffb37a'),
    ('', '  ✓ Welcome to "Home miners"!', '', '#3ce68a'),
    ('', '  ⛏  MAC-MINI joined the dig · 2.6 kH/s', '', '#ffd23f'),
]
T = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 230" width="720" height="230">',
     '<style>text{font:15px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;white-space:pre}'
     '.l{opacity:0;animation:show 12s steps(1) infinite}'
     '@keyframes show{0%{opacity:0}100%{opacity:1}}'
     '.cur{animation:cur 1s steps(1) infinite}@keyframes cur{50%{opacity:0}}</style>',
     '<rect width="720" height="230" rx="10" fill="#1d1b17"/>',
     '<rect width="720" height="34" rx="10" fill="#2a2722"/><rect y="24" width="720" height="10" fill="#2a2722"/>',
     '<circle cx="20" cy="17" r="6" fill="#ff5f57"/><circle cx="40" cy="17" r="6" fill="#febc2e"/><circle cx="60" cy="17" r="6" fill="#28c840"/>',
     '<text x="360" y="22" text-anchor="middle" fill="#a79f8d" style="font-size:13px">Terminal</text>']
# each line appears at its own moment; the loop resets every 12 s
times = [0.0, 2.2, 3.4, 4.8, 6.0, 7.2]
for i, ((pre, body, pc, bc), t) in enumerate(zip(lines, times)):
    y = 66 + i * 28
    pct = t / 12 * 100
    anim = 'animation-name:s%d' % i
    T.append('<style>@keyframes s%d{0%%,%.2f%%{opacity:0}%.2f%%,96%%{opacity:1}100%%{opacity:0}}</style>' % (i, max(pct - 0.01, 0), pct + 0.01 if pct else 0))
    if i == 0:
        # typed command: reveal it with a sliding mask
        T.append('<clipPath id="type"><rect x="20" y="%d" height="26" width="0"><animate attributeName="width" values="0;0;660;660;0" keyTimes="0;.02;.16;.96;1" dur="12s" repeatCount="indefinite"/></rect></clipPath>' % (y - 18))
        T.append('<text x="20" y="%d" fill="%s">%s</text><text x="38" y="%d" fill="%s" clip-path="url(#type)">%s</text>' % (y, pc, pre, y, bc, body))
    else:
        T.append('<text class="l" style="%s" x="20" y="%d" fill="%s">%s</text>' % (anim, y, bc, body.replace('"', '&quot;')))
T.append('<rect class="cur" x="20" y="%d" width="9" height="17" fill="#f4ecd8"/>' % (66 + len(lines) * 28 - 14))
T.append('</svg>')
open(ROOT + '/docs/img/terminal.svg', 'w').write('\n'.join(T))
print('ok')
