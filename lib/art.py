"""ASCII art for the MONMINE terminal UI: a miner hacking at a giant potato."""

# Each frame is the same height; the UI pads widths. Frames cycle while mining:
# wind-up, swing, impact (chips fly), recoil.
MINER_FRAMES = [
    r"""
      _____     .-^-.
     [_____]  ./  |  \.
     ( o o )      |
      \ - /      /
    ___\|/______/
       /|
      / |
     /  |           .-~~~~~~~-.
       / \       .-'  .    o   '-.
      /   \     (   o    .   o    )
     /     \     '-.   o    .  .-'
  ~~~~~~~~~~~~~~~~~~'~-.....-~'~~~~
""",
    r"""
      _____
     [_____]
     ( o o )
      \ o /____
    ___\|/     \_____
       /|            \\
      / |             \\
     /  |           .-~~~~~~~-.
       / \       .-'  .    o   '-.
      /   \     (   o    .   o    )
     /     \     '-.   o    .  .-'
  ~~~~~~~~~~~~~~~~~~'~-.....-~'~~~~
""",
    r"""
      _____
     [_____]
     ( > < )     *  .    +
      \ O /         *
    ___\|/__         \ +  *
       /|   \_____    \\    .
      / |         \___ \\ *
     /  |           .-~~~~~~~-.  *
       / \       .-'  .  \ o   '-.
      /   \     (   o   \.   o    )
     /     \     '-.   o    .  .-'
  ~~~~~~~~~~~~~~~~~~'~-.....-~'~~~~
""",
    r"""
      _____
     [_____]          ,
     ( ^ ^ )     XMR!
      \ u /____
    ___\|/     \_____
       /|            \\
      / |             \\
     /  |           .-~~~~~~~-.
       / \       .-'  .  \ o   '-.
      /   \     (   o   \.   o    )
     /     \     '-.   o    .  .-'
  ~~~~~~~~~~~~~~~~~~'~-.....-~'~~~~
""",
]

# Shown when mining is paused: the miner takes a nap on the potato.
RESTING = r"""
                      z
                    z
      _____       Z
     [_____]
     ( - - )
      \ ~ /
    ___\|/___
       /|
      / |     __    .-~~~~~~~-.
       / \   / /  .-'  .    o   '-.
      /   \ / /  (   o    .   o    )
  ~~~~~~~~~~/_/~~~'-.   o    .  .-'~
"""

LOGO = r"""
 __  __  ___  _  _ __  __ ___ _  _ ___
|  \/  |/ _ \| \| |  \/  |_ _| \| | __|
| |\/| | (_) | .` | |\/| || || .` | _|
|_|  |_|\___/|_|\_|_|  |_|___|_|\_|___|
"""


def lines(block):
    rows = block.strip("\n").split("\n")
    width = max(len(r) for r in rows)
    return [r.ljust(width) for r in rows]


FRAMES = [lines(f) for f in MINER_FRAMES]
REST = lines(RESTING)
LOGO_LINES = lines(LOGO)
ART_HEIGHT = max(len(f) for f in FRAMES + [REST])
ART_WIDTH = max(len(f[0]) for f in FRAMES + [REST])


def frame(i, mining=True):
    rows = FRAMES[i % len(FRAMES)] if mining else REST
    rows = [r.ljust(ART_WIDTH) for r in rows]
    return [" " * ART_WIDTH] * (ART_HEIGHT - len(rows)) + rows


if __name__ == "__main__":
    for i in range(len(FRAMES)):
        print("\n".join(frame(i)))
        print("-" * ART_WIDTH)
    print("\n".join(frame(0, mining=False)))
    print("\n".join(LOGO_LINES))
