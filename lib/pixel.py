"""Pixel-art potato mine for the MONMINE dashboard.

Every PC in the group is drawn as its own little miner around a giant potato.
Sprites are small character grids; the terminal renderer packs two pixels into
each character cell with the half-block "▀" (foreground = top pixel,
background = bottom pixel) using the 256-colour palette, which works in macOS
Terminal, Linux terminals and the Windows console. The web dashboard draws
the same sprites on a <canvas> (served by the hub at /api/sprites).
"""
import hashlib

# ── palette: char -> (xterm-256 index, "#rrggbb") ───────────────────────────
PALETTE = {
    "P": (179, "#d7af5f"),  # potato
    "p": (136, "#af8700"),  # potato shadow
    "h": (222, "#ffd787"),  # potato highlight
    "e": (94, "#875f00"),   # potato eyes / spots
    "S": (223, "#ffd7af"),  # skin
    "K": (16, "#000000"),   # eyes
    "B": (60, "#5f5f87"),   # trousers
    "F": (52, "#5f0000"),   # boots
    "W": (130, "#af5f00"),  # pickaxe handle
    "I": (250, "#bcbcbc"),  # pickaxe iron
    "L": (226, "#ffff00"),  # helmet lamp
    "c": (214, "#ffaf00"),  # flying chips
    "z": (153, "#afd7ff"),  # sleeping Zz
    "g": (242, "#6c6c6c"),  # grey (offline)
    "G": (238, "#444444"),  # dark grey (offline)
    "d": (101, "#87875f"),  # dirt / ground
}
SKY = (17, 17, 18)  # backdrop of the terminal scene: a navy night sky

# Each PC gets its own helmet (H) and shirt (C) colours, picked from its id.
OUTFITS = [
    ((208, "#ff8700"), (31, "#0087af")),   # orange helmet, blue shirt
    ((196, "#ff0000"), (28, "#008700")),   # red / green
    ((33, "#0087ff"), (166, "#d75f00")),   # blue / rust
    ((201, "#ff00ff"), (37, "#00afaf")),   # magenta / teal
    ((46, "#00ff00"), (91, "#8700af")),    # green / purple
    ((231, "#ffffff"), (160, "#d70000")),  # white / red
    ((220, "#ffd700"), (25, "#005faf")),   # gold / navy
    ((51, "#00ffff"), (130, "#af5f00")),   # cyan / brown
]

# ── sprites (facing right, toward the potato) ───────────────────────────────
MINER_UP = [   # pickaxe raised
    "..IIII......",
    ".I..W.......",
    "....W.......",
    ".....W.HHH..",
    ".....SHHHHL.",
    "......SSSSS.",
    "......SSKSK.",
    "......SSSSS.",
    "......CCCC..",
    ".....CCCCCC.",
    ".....CCCCCC.",
    "......CCCC..",
    "......BBBB..",
    "......BB.BB.",
    "......BB.BB.",
    ".....FFF.FFF",
]
MINER_HIT = [  # pickaxe striking forward
    "............",
    "............",
    "............",
    "........HHH.",
    ".......HHHHL",
    "........SSSS",
    "........SKSK",
    "........SSSS",
    "......CCCC..",
    ".....CCCCCSW",
    ".....CCCCC.SW.I",
    "......CCCC...WI",
    "......BBBB...II",
    "......BB.BB...",
    "......BB.BB...",
    ".....FFF.FFF..",
]
MINER_SIT = [  # resting (on battery / group paused): sitting, pickaxe down
    "............",
    "............",
    "............",
    "............",
    "............",
    "......HHH...",
    ".....HHHHL..",
    "......SSSS..",
    "......SKSK..",
    "......SSSS..",
    ".....CCCC...",
    "....SCCCCS..",
    "....CCCCCC.I",
    "....BBBBBBWI",
    "....BBBBBBW.",
    "...FFF..FFF.",
]
MINER_SLEEP = [  # offline: grey and asleep
    "........z...",
    "..........z.",
    ".........z..",
    "............",
    "............",
    "............",
    "............",
    "............",
    "............",
    "............",
    ".....GGGG...",
    "....gggggGG.",
    "...gggggggKg",
    "..GGGGGGGgg.",
    "..GGGGGGGG..",
    "..GG....GG..",
]
POTATO = [
    "..........pPPPPPPPp...........",
    "......ppPPPPhhPPPPPPPPp.......",
    "....pPPPPPhhhhPPPePPPPPPp.....",
    "...pPPePPPPhhPPPPPPPPPPPPp....",
    "..pPPPPPPPPPPPPPPPPPPePPPPPp..",
    ".pPPPPPPPPPPPePPPPPPPPPPPPPPp.",
    ".pPPPPPPPPPPPPPPPPPPPPPPPPPPp.",
    "pPPPPPePPPPPPPPPPPPPPPePPPPPPp",
    "pPPPPPPPPPPPPPPPPPPPPPPPPPPPPp",
    "pPPPPPPPPPPPPPePPPPPPPPPPPPPpp",
    ".pPPPPPPPPPPPPPPPPPPPPPPPPPPp.",
    ".ppPPPPPPePPPPPPPPPPPPPePPPpp.",
    "..ppPPPPPPPPPPPPPPPPPPPPPPpp..",
    "...pppPPPPPPPPPPPPPPPPPpppp...",
    ".....pppppPPPPPPPPPppppp......",
    "..........pppppppppp.........",
]
CHIPS = [
    ["c...", "..c.", ".c..", "...."],
    ["..c.", "c...", "...c", ".c.."],
]
MINER_W = max(len(r) for r in MINER_UP + MINER_HIT + MINER_SIT + MINER_SLEEP)
# pad every miner sprite to the same width so mirrored sprites line up
MINER_UP, MINER_HIT, MINER_SIT, MINER_SLEEP = [[r.ljust(MINER_W, ".") for r in sp]
                                               for sp in (MINER_UP, MINER_HIT, MINER_SIT, MINER_SLEEP)]
POTATO = [r.ljust(max(len(x) for x in POTATO), ".") for r in POTATO]
SPRITES = {"up": MINER_UP, "hit": MINER_HIT, "sit": MINER_SIT, "sleep": MINER_SLEEP, "potato": POTATO}
MINER_H = 16
MAX_VISIBLE = 6


def outfit_index(node_id):
    return int(hashlib.sha1(str(node_id).encode()).hexdigest(), 16) % len(OUTFITS)


def outfit(node_id):
    return OUTFITS[outfit_index(node_id)]


def web_sprites():
    """Sprites + palette for the web dashboard canvas."""
    return {"palette": {k: v[1] for k, v in PALETTE.items()},
            "outfits": [[h[1], c[1]] for h, c in OUTFITS],
            "sprites": SPRITES, "chips": CHIPS, "miner_w": MINER_W, "miner_h": MINER_H}


# ── canvas ───────────────────────────────────────────────────────────────────
class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = [[None] * w for _ in range(h)]   # xterm-256 index or None

    def blit(self, sprite, x, y, colors=None, flip=False, grey=False):
        colors = colors or {}
        for dy, row in enumerate(sprite):
            if flip:
                row = row[::-1]
            for dx, ch in enumerate(row):
                if ch == ".":
                    continue
                if ch in colors:
                    c = colors[ch][0]
                else:
                    c = PALETTE.get(ch, (15, ""))[0]
                if grey and ch not in "zK":
                    c = 242 if ch in "HCSL" else 238
                X, Y = x + dx, y + dy
                if 0 <= X < self.w and 0 <= Y < self.h:
                    self.px[Y][X] = c

    def to_ansi(self, bg=None):
        """Two pixel rows per text line. Solid cells are a space with a background
        colour, not the "█" glyph: block glyphs don't fill the whole cell in many
        terminals (macOS Terminal, or any line spacing other than 1), and the
        uncovered strip showed up as black lines through the picture."""
        lines = []
        for y in range(0, self.h, 2):
            top, bot = self.px[y], self.px[y + 1] if y + 1 < self.h else [None] * self.w
            out, last = [], None
            for t, b in zip(top, bot):
                t = t if t is not None else bg
                b = b if b is not None else bg
                if t is None and b is None:
                    code, ch = "\033[0m", " "
                elif t is None:
                    code, ch = "\033[0;38;5;%dm" % b, "▄"
                elif b is None:
                    code, ch = "\033[0;38;5;%dm" % t, "▀"
                elif t == b:
                    code, ch = "\033[0;48;5;%dm" % t, " "
                else:
                    code, ch = "\033[0;38;5;%d;48;5;%dm" % (t, b), "▀"
                if code != last:
                    out.append(code)
                    last = code
                out.append(ch)
            out.append("\033[0m")
            lines.append("".join(out))
        return lines


# ── the scene ────────────────────────────────────────────────────────────────
def slots(n):
    """Positions around the potato for n miners: alternate left/right, then
    a second row further out."""
    order = []
    for i in range(n):
        side = "L" if i % 2 == 0 else "R"
        ring = i // 2           # 0 = next to the potato, 1/2 = further out
        order.append((side, ring))
    return order


def scene(miners, frame, width_cells, mining=True):
    """miners: list of dicts {id, name, state: up|sit|sleep, walk: 0..1, label}.
    Returns (lines, label_line). width_cells is the available terminal width."""
    shown = miners[:MAX_VISIBLE]
    n = max(1, len(shown))
    rings = (n + 1) // 2
    gap = 2
    side_w = rings * (MINER_W + gap)
    pot_w = len(POTATO[0])
    w = min(width_cells, side_w * 2 + pot_w + 4)
    h = 22
    cv = Canvas(w, h)
    cx = w // 2
    pot_x, pot_y = cx - pot_w // 2, h - len(POTATO) - 1
    # night-sky backdrop: every cell gets both colours, so no terminal shows gaps
    for y in range(h - 1):
        col = SKY[0] if y < 6 else SKY[1] if y < 14 else SKY[2]
        for x in range(w):
            cv.px[y][x] = col
    for k in range(0, w, 7):  # a few twinkling stars
        if (k * 7 + frame) % 5:
            cv.px[(k * 13) % 9][(k * 11 + 3) % w] = 250 if (k + frame) % 3 else 231
    # ground
    for x in range(w):
        cv.px[h - 1][x] = PALETTE["d"][0]
    cv.blit(POTATO, pot_x, pot_y)
    striking = False
    labels = []
    for i, (m, (side, ring)) in enumerate(zip(shown, slots(len(shown)))):
        state = m.get("state", "up")
        if state == "up":
            # staggered swings so the group doesn't move in lockstep
            phase = (frame + i * 2) % 4
            sprite = MINER_HIT if phase in (2,) else MINER_UP
            striking = striking or phase == 2
        elif state == "sit":
            sprite = MINER_SIT
        else:
            sprite = MINER_SLEEP
        y = h - 1 - MINER_H
        if side == "L":
            x = pot_x - (ring + 1) * (MINER_W + gap) + 3
        else:
            x = pot_x + pot_w + ring * (MINER_W + gap) - 3
        walk = m.get("walk", 1.0)
        if walk < 1.0:  # walking in from the edge
            edge = -MINER_W if side == "L" else w
            x = int(edge + (x - edge) * walk)
            sprite = MINER_UP if (frame % 2) else MINER_SIT
        helmet, shirt = OUTFITS[m["outfit"] % len(OUTFITS)] if "outfit" in m else outfit(m["id"])
        cv.blit(sprite, x, y, {"H": helmet, "C": shirt}, flip=(side == "R"), grey=(state == "sleep"))
        labels.append((x + MINER_W // 2, m.get("label", m["name"]), helmet[0] if state != "sleep" else 242))
    if striking:
        chips = CHIPS[frame % 2]
        for side_x in (pot_x - 2, pot_x + pot_w - 2):
            cv.blit(chips, side_x, pot_y - 2)
    lines = cv.to_ansi()
    # name labels under the miners (two lines: name, hashrate)
    name_line = [" "] * w
    rate_line = [" "] * w
    color_at = {}
    for (center, label, col) in labels:
        name, _, rate = label.partition("\n")
        for row, text in ((name_line, name[:MINER_W + 2]), (rate_line, rate[:MINER_W + 2])):
            start = max(0, min(w - len(text), center - len(text) // 2))
            for k, ch in enumerate(text):
                row[start + k] = ch
                color_at[(id(row), start + k)] = col
    def colored(row, dim=False):
        out, last = [], None
        for k, ch in enumerate(row):
            col = color_at.get((id(row), k))
            code = ("\033[0;38;5;%dm" % col) if col is not None else "\033[0m"
            if dim and col is not None:
                code = "\033[0;2;38;5;%dm" % col
            if code != last:
                out.append(code)
                last = code
            out.append(ch)
        return "".join(out) + "\033[0m"
    out = lines + [colored(name_line), colored(rate_line, dim=True)]
    if len(miners) > MAX_VISIBLE:  # on its own line, so the scene never gets wider than the terminal
        more = ("+%d more PCs" % (len(miners) - MAX_VISIBLE))[:w]
        out.append("\033[2m" + more.center(w).rstrip() + "\033[0m")
    return out


def preview_png(path, miners, frame=0, scale=8):
    """Render the scene to a PNG (for screenshots / checking the art)."""
    from PIL import Image
    rgb = {v[0]: v[1] for v in PALETTE.values()}
    for h, c in OUTFITS:
        rgb[h[0]] = h[1]
        rgb[c[0]] = c[1]
    rgb[242], rgb[238] = PALETTE["g"][1], PALETTE["G"][1]
    rgb.update({17: "#00005f", 18: "#000087", 235: "#262626", 231: "#ffffff", 250: "#bcbcbc"})
    lines = None
    # rebuild the canvas directly to avoid parsing ANSI
    import re
    lines = scene(miners, frame, 200)[:-3 if len(miners) > MAX_VISIBLE else -2]
    h = len(lines) * 2
    w = max(len(re.sub(r"\033\[[0-9;]*m", "", l)) for l in lines)
    img = Image.new("RGB", (w, h), "#101318")
    for row, line in enumerate(lines):
        x = 0
        fg = bg = None
        for m in re.finditer(r"\033\[([0-9;]*)m|(.)", line):
            if m.group(1) is not None:
                parts = m.group(1).split(";")
                fg = bg = None
                if "38" in parts:
                    fg = int(parts[parts.index("38") + 2])
                if "48" in parts:
                    bg = int(parts[parts.index("48") + 2])
                continue
            ch = m.group(2)
            top = bot = None
            if ch == "▀":
                top, bot = fg, bg
            elif ch == "▄":
                bot = fg
            elif ch == "█":
                top = bot = fg
            elif ch == " " and bg is not None:
                top = bot = bg
            for yy, col in ((row * 2, top), (row * 2 + 1, bot)):
                if col is not None:
                    img.putpixel((x, yy), tuple(int(rgb.get(col, "#ff00ff")[i:i + 2], 16) for i in (1, 3, 5)))
            x += 1
    img = img.resize((w * scale, h * scale), Image.NEAREST)
    img.save(path)


if __name__ == "__main__":
    import sys
    demo = [{"id": "mac", "name": "MacBook", "state": "up", "label": "MacBook\n2.4 kH/s"},
            {"id": "mini2", "name": "Mac-mini", "state": "up", "label": "Mac-mini\n2.6 kH/s"},
            {"id": "hp", "name": "HP-Laptop", "state": "sit", "label": "HP-Laptop\n🔋 resting"}]
    if len(sys.argv) > 1:
        for f in range(4):
            preview_png(sys.argv[1].replace(".png", "-%d.png" % f), demo, frame=f)
    else:
        for f in range(3):
            print("\n".join(scene(demo, f, 100)))
