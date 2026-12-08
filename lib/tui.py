#!/usr/bin/env python3
"""MONMINE terminal interface: setup wizard, main menu and live dashboard.

  monmine              menu (or the setup wizard on first run)
  monmine setup        setup wizard
  monmine dashboard    live dashboard
  monmine status       one-shot status
  monmine code         show the PIN for adding PCs
  monmine wallet       change the group wallet / pool (hub)
  monmine group start|stop
  monmine demo         preview the dashboard with pretend PCs (no mining)
  monmine doctor       check everything (network, hub, pool, mining) and explain fixes
  monmine update       update MONMINE on this PC (the menu can update every PC)
"""
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import art    # noqa: E402
import mm     # noqa: E402
import pixel  # noqa: E402

BIN = os.path.join(mm.HOME, "bin", "monmine")
PS1 = os.path.join(mm.HOME, "windows", "monmine.ps1")
TTY = sys.stdin.isatty() and sys.stdout.isatty()
if mm.IS_WINDOWS:
    os.system("")  # turns on ANSI colours in the Windows console
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

# ── terminal helpers ─────────────────────────────────────────────────────────
COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None and os.environ.get("TERM") != "dumb"
if COLOR:
    ORANGE, GOLD, GREEN, RED, BLUE = "\033[38;5;208m", "\033[38;5;179m", "\033[38;5;77m", "\033[38;5;203m", "\033[38;5;75m"
    DIM, BOLD, RESET, CYAN = "\033[2m", "\033[1m", "\033[0m", "\033[38;5;80m"
else:
    ORANGE = GOLD = GREEN = RED = BLUE = DIM = BOLD = RESET = CYAN = ""
ANSI = re.compile(r"\033\[[0-9;?]*[A-Za-z]")


def vlen(s):
    return len(ANSI.sub("", s))


def cut(s, width):
    """Truncate a string containing ANSI codes to a visible width."""
    if vlen(s) <= width:
        return s
    out, n, i = "", 0, 0
    while i < len(s) and n < width:
        m = ANSI.match(s, i)
        if m:
            out += m.group(0)
            i = m.end()
            continue
        out += s[i]
        n += 1
        i += 1
    return out + RESET


def center(s, width):
    pad = max(0, (width - vlen(s)) // 2)
    return " " * pad + s


def term_size():
    s = shutil.get_terminal_size((100, 30))
    return s.columns, s.lines


def pixels_ok():
    """Pixel art needs colour, UTF-8 and a reasonably wide terminal."""
    enc = (getattr(sys.stdout, "encoding", "") or "").lower()
    return COLOR and "utf" in enc and term_size()[0] >= 70


def clear():
    if TTY:
        sys.stdout.write("\033[H\033[2J\033[3J")
        sys.stdout.flush()


def home():
    """Redraw in place (less flicker than clearing every frame)."""
    if TTY:
        sys.stdout.write("\033[H")


def cursor(show):
    if TTY:
        sys.stdout.write("\033[?25h" if show else "\033[?25l")
        sys.stdout.flush()


class RawInput:
    """Single-key input without Enter (Unix terminals and the Windows console)."""
    def __enter__(self):
        self.old = None
        if TTY and not mm.IS_WINDOWS:
            import termios
            import tty
            self.fd = sys.stdin.fileno()
            self.old = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)
        return self

    def key(self, timeout=None):
        if not TTY:
            line = sys.stdin.readline()
            if not line:
                raise EOFError
            return line.strip()[:1] or "\n"
        if mm.IS_WINDOWS:
            import msvcrt
            end = None if timeout is None else time.time() + timeout
            while not msvcrt.kbhit():
                if end is not None and time.time() >= end:
                    return None
                time.sleep(0.03)
            ch = msvcrt.getwch()
            if ch in ("\x00", "\xe0"):  # arrow/function keys
                msvcrt.getwch()
                return "\033"
            return ch
        import select
        r, _, _ = select.select([sys.stdin], [], [], timeout)
        if not r:
            return None
        ch = os.read(sys.stdin.fileno(), 1).decode(errors="ignore")
        if ch == "\033":  # swallow arrow-key sequences
            while select.select([sys.stdin], [], [], 0.01)[0]:
                os.read(sys.stdin.fileno(), 8)
            return "\033"
        return ch

    def __exit__(self, *a):
        if self.old is not None:
            import termios
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)

    def normal(self):
        """Back to line input (typing shows) until resume(), e.g. for a question."""
        self.__exit__()

    def resume(self):
        if self.old is not None:
            import tty
            tty.setcbreak(self.fd)


def getkey(valid=None):
    with RawInput() as r:
        while True:
            try:
                k = r.key()
            except EOFError:
                print()
                sys.exit(1)
            if k is None:
                continue
            k = k.lower()
            if valid is None or k in valid:
                return k


def ask(label, default="", check=None):
    """Line input with an optional default and validator(value) -> (ok, message)."""
    while True:
        d = " %s[%s]%s" % (DIM, default, RESET) if default else ""
        try:
            v = input("  %s?%s %s%s%s%s " % (ORANGE, RESET, BOLD, label, RESET, d) + "").strip()
        except EOFError:
            print()
            sys.exit(1)
        v = v or default
        if check is None:
            return v
        ok, msg = check(v)
        if ok:
            ok_line(msg)
            return v
        bad_line(msg)


def ok_line(msg):
    print("    %s✔%s %s" % (GREEN, RESET, msg))


def bad_line(msg):
    print("    %s✘%s %s" % (RED, RESET, msg))


def note(msg):
    print("    %s%s%s" % (DIM, msg, RESET))


def confirm(label, default=True):
    hint = "Y/n" if default else "y/N"
    print("  %s?%s %s%s%s %s(%s)%s " % (ORANGE, RESET, BOLD, label, RESET, DIM, hint, RESET), end="", flush=True)
    k = getkey(["y", "n", "\n", "\r"])
    yes = default if k in ("\n", "\r") else k == "y"
    print("yes" if yes else "no")
    return yes


def choose(options, prompt="Choose"):
    """options: list of (key, label, description). Returns the chosen key."""
    for key, label, desc in options:
        line = "    %s%s[%s]%s %s%s%s" % (BOLD, ORANGE, key.upper(), RESET, BOLD, label, RESET)
        if desc:
            line += "  %s%s%s" % (DIM, desc, RESET)
        print(cut(line, term_size()[0] - 1))
    print("\n  %s%s ›%s " % (DIM, prompt, RESET), end="", flush=True)
    k = getkey([o[0] for o in options])
    print(k.upper())
    return k


def logo_lines():
    return ["%s%s%s%s" % (ORANGE, BOLD, l, RESET) for l in art.LOGO_LINES]


def header(subtitle="", frame=0, mining=True):
    """ASCII miner on the left, logo + subtitle on the right (wizard screens)."""
    clear()
    width, _ = term_size()
    left = art.frame(frame, mining)
    right = [""] * 3 + logo_lines()
    right += ["", "%s  Monero mining for every PC you own%s" % (DIM, RESET)]
    if subtitle:
        right += ["", "  " + subtitle]
    rows = []
    for i in range(max(len(left), len(right))):
        l = left[i] if i < len(left) else " " * art.ART_WIDTH
        r = right[i] if i < len(right) else ""
        rows.append(cut(color_art(l) + "  " + r, width - 1))
    if width < art.ART_WIDTH + 44:  # narrow terminal: logo only
        rows = logo_lines() + ([subtitle] if subtitle else [])
    print("\n".join(rows))
    print()


def color_art(line):
    """Potato in gold, chips in orange, the miner in the default colour."""
    out = ""
    for i, ch in enumerate(line):
        if ch == "~" or (ch in ".-'()o" and i >= 13):
            out += GOLD + ch + RESET
        elif ch in "*+XMR!":
            out += ORANGE + BOLD + ch + RESET
        else:
            out += ch
    return out


def section(title):
    print("\n  %s%s%s%s" % (BOLD, BLUE, title, RESET))
    print("  %s%s%s" % (DIM, "─" * min(60, vlen(title) + 30), RESET))


def run_bin(*args):
    """Run the platform service script with the terminal attached (sudo/UAC work)."""
    if mm.IS_WINDOWS:
        return subprocess.call(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", PS1] + list(args))
    return subprocess.call([BIN] + list(args))


def pause():
    print("\n  %sPress any key…%s" % (DIM, RESET), end="", flush=True)
    getkey()


BIG_DIGITS = {
    "0": ["█▀▀█", "█  █", "█▄▄█"], "1": [" ▄█ ", "  █ ", " ▄█▄"], "2": ["▀▀▀█", "█▀▀▀", "█▄▄▄"],
    "3": ["▀▀▀█", " ▀▀█", "▄▄▄█"], "4": ["█  █", "▀▀▀█", "   █"], "5": ["█▀▀▀", "▀▀▀█", "▄▄▄█"],
    "6": ["█▀▀▀", "█▀▀█", "█▄▄█"], "7": ["▀▀▀█", "  █ ", " █  "], "8": ["█▀▀█", "█▀▀█", "█▄▄█"],
    "9": ["█▀▀█", "▀▀▀█", "▄▄▄█"],
}


def big_pin(pin):
    rows = ["", "", ""]
    for d in pin:
        g = BIG_DIGITS.get(d, ["    "] * 3)
        for i in range(3):
            rows[i] += g[i] + "  "
    return rows


# ═════════════════════════════════════════════════════════════════════════════
#  SETUP WIZARD
# ═════════════════════════════════════════════════════════════════════════════
def system_check():
    import platform
    section("1. Checking this computer")
    cfg = mm.load()
    machine = platform.machine()
    ok64 = machine in ("x86_64", "AMD64", "amd64", "arm64", "aarch64", "ARM64")
    ram = mm.ram_mb()
    laptop = mm.is_laptop()
    print("    %-10s %s %s" % ("System", mm.os_label(), machine))
    print("    %-10s %s" % ("CPU", mm.cpu_name()))
    print("    %-10s %s" % ("Cores", os.cpu_count()))
    print("    %-10s %.1f GB" % ("Memory", ram / 1024.0))
    if laptop:
        print("    %-10s %s" % ("Type", "laptop (has a battery)"))
    if not ok64:
        bad_line("Monero mining needs a 64-bit CPU and operating system. This PC can't mine.")
        sys.exit(1)
    if mm.rx_mode(cfg) == "fast":
        ok_line("Ready for full-speed mining")
    else:
        note("Less than 3.5 GB of RAM: MONMINE will use light mode (about half speed). That's fine!")
    if laptop:
        ok_line("Laptop care: mines only while plugged in and uses about half the CPU so it stays cool")
    return laptop


WALLET_HELP = """
  %(b)sGetting a Monero wallet takes 3 minutes. Pick one:%(r)s

  %(o)sPHONE — Cake Wallet%(r)s %(d)s(easiest; iPhone & Android)%(r)s
    1. Install %(b)sCake Wallet%(r)s from the App Store / Google Play.
    2. Tap %(b)sCreate New Wallet%(r)s → choose %(b)sMonero (XMR)%(r)s → give it a name.
    3. It shows your %(b)ssecret words%(r)s (16 or 25 words, the "seed"). Write them on paper.
    4. Tap %(b)sReceive%(r)s and copy the address that starts with %(b)s4%(r)s (if it starts with 8,
       switch to the %(b)sprimary%(r)s address). Then either paste it below (AirDrop, email or
       notes to yourself), or press %(b)sP%(r)s and paste it on your phone after setup.

  %(o)sCOMPUTER — Feather Wallet%(r)s %(d)s(Mac, Windows, Linux)%(r)s
    1. Download from %(b)sfeatherwallet.org%(r)s and open it.
    2. %(b)sCreate new wallet%(r)s → write down the %(b)ssecret words%(r)s it shows (the seed).
    3. Menu %(b)sWallet → Keys%(r)s → copy the %(b)sPrimary address%(r)s (starts with 4), paste below.

  %(y)s🔒 Keep the secret words safe:%(r)s
    • They ARE your money: anyone with them can take it, without them it's gone.
    • Write them on paper. No photos, no screenshots, never type them into a website.
    • MONMINE never asks for them. It only needs the public address (safe to share).
"""


def show_wallet_help():
    clear()
    print("  %s%s MONMINE %s %sWallet help%s" % ("\033[48;5;208m\033[38;5;16m" if COLOR else "", BOLD, RESET, BOLD, RESET))
    print(WALLET_HELP % {"b": BOLD, "r": RESET, "o": ORANGE + BOLD, "d": DIM, "y": GOLD + BOLD})


def ask_wallet(default="", allow_later=False):
    print("""
    Your earnings are paid to %syour own Monero wallet%s. Paste its main address
    below (it starts with 4).
      %sH%s  I don't have a wallet yet: show me how to make one (3 minutes)%s
""" % (BOLD, RESET, BOLD, RESET, ("\n      %sP%s  My wallet is on my phone: I'll paste the address there later"
                                   % (BOLD, RESET)) if allow_later else ""))
    while True:
        v = ask("Monero wallet address" + ("" if default else " (or H for help)"), default)
        if v.strip().lower() in ("h", "help", "?"):
            show_wallet_help()
            continue
        if allow_later and v.strip().lower() in ("p", "later", "phone"):
            ok_line("OK! When setup is done, MONMINE shows a web address to open on your phone.")
            note("Your PCs wait (without mining) until you paste the wallet address there.")
            return ""
        ok, msg = mm.check_address(v)
        if not ok:
            bad_line(msg)
            continue
        addr = mm.clean_address(v)
        if addr.startswith("8"):
            # SupportXMR & co. pay subaddresses too, but not every pool does; the
            # main address works everywhere.
            note("This is a %ssubaddress%s (starts with 8). It works with most pools, but your wallet's" % (BOLD, RESET))
            note("main address (starts with 4) works with every pool. In Cake Wallet: Receive → primary")
            note("address; in Feather: Wallet → Keys → Primary address.")
            if not confirm("Use this subaddress anyway?", default=False):
                continue
        ok_line(msg + " — checksum verified, no typos")
        return addr


def payout_note(pool_url, wallet):
    if "supportxmr" in pool_url:
        note("How you get paid: SupportXMR sends your XMR automatically once you've earned")
        note("0.3 XMR (you can lower it to 0.1 XMR on supportxmr.com → enter your address).")
        note("CPU mining is slow, so expect that to take a while. MONMINE shows the progress.")
    else:
        note("How you get paid: the pool sends XMR automatically once you reach its minimum payout.")


def ask_pool():
    section("Mining pool")
    note("A pool combines your PCs' work with other miners so you get paid regularly.")
    opts = []
    for i, (name, url, tls, desc) in enumerate(mm.POOLS):
        opts.append((str(i + 1), name + (" (recommended)" if i == 0 else ""), desc))
    opts.append(("c", "Custom pool / my own P2Pool", "enter host:port"))
    k = choose(opts)
    if k == "c":
        pat = r"^[A-Za-z0-9.-]+:\d{2,5}$"
        url = ask("Pool address (host:port)",
                  check=lambda v: (bool(re.match(pat, v)), "looks good" if re.match(pat, v) else "use the form host:port"))
        tls = "true" if confirm("Does this pool use TLS/SSL?", default=False) else "false"
        return {"POOL_URL": url, "POOL_TLS": tls, "BACKUP_POOL_URL": "", "BACKUP_POOL_TLS": "true"}
    name, url, tls, _ = mm.POOLS[int(k) - 1]
    backup = [p for p in mm.POOLS if p[1] != url][0]
    note("Backup pool if %s is down: %s (same wallet)" % (name, backup[0]))
    return {"POOL_URL": url, "POOL_TLS": tls, "BACKUP_POOL_URL": backup[1], "BACKUP_POOL_TLS": backup[2]}


def worker_check(v):
    ok = bool(re.match(r"^[A-Za-z0-9_.-]{1,24}$", v))
    return ok, ("this PC will show up as “%s”" % v) if ok else "use letters, numbers, - _ . (max 24)"


def parse_hub_address(v):
    """Accept 192.168.1.20, 192.168.1.20:8081, My-Mac.local, http://192.168.1.20:8080/…
    Returns (host, port or None) or None if it doesn't look like an address."""
    v = (v or "").strip()
    m = re.match(r"^(?:https?://)?([A-Za-z0-9][A-Za-z0-9.-]*)(?::(\d{2,5}))?(?:/\S*)?$", v)
    if not m:
        return None
    return m.group(1), (int(m.group(2)) if m.group(2) else None)


def write_local(worker, laptop):
    local = mm.read_conf_file(mm.LOCAL_CONF)
    values = {"WORKER_NAME": worker, "LAPTOP": "1" if laptop else ""}
    if not local.get("NODE_ID"):
        values["NODE_ID"] = mm.new_token(16)
    if not local.get("API_TOKEN"):
        values["API_TOKEN"] = mm.new_token(24)
    mm.save_values(mm.LOCAL_CONF, values)


def wizard_new(laptop):
    cfg = mm.load()
    section("2. Your Monero wallet")
    wallet = ask_wallet(cfg["WALLET"] if cfg["ROLE"] == "hub" else "", allow_later=True)
    while True:
        pool = ask_pool()
        print("    %sChecking that this network can reach the pool…%s" % (DIM, RESET), end="\r", flush=True)
        ok, msg = mm.pool_check(pool["POOL_URL"], pool["POOL_TLS"], wallet or None)
        if not ok and pool.get("BACKUP_POOL_URL"):
            ok_b, msg_b = mm.pool_check(pool["BACKUP_POOL_URL"], pool["BACKUP_POOL_TLS"], wallet or None)
            if ok_b:
                ok, msg = True, "main pool unreachable, but the backup pool works: %s" % msg_b
        print(" " * 60, end="\r")
        if ok:
            ok_line("Pool %s" % msg)
            break
        bad_line("Pool check: %s" % msg)
        note("Your PCs can't mine from this network with this pool. On a school, office or public")
        note("network that's normal; at home it's usually fine. You can still continue.")
        if confirm("Continue with this pool anyway?", default=False):
            break
    payout_note(pool["POOL_URL"], wallet)
    section("3. Name things")
    name_pat = r"^[A-Za-z0-9 _.'-]{1,30}$"
    group = ask("Group name", cfg["GROUP_NAME"] or "Home miners",
                lambda v: (bool(re.match(name_pat, v)), "ok" if re.match(name_pat, v) else "letters, numbers and spaces, max 30"))
    worker = ask("Name for this PC", cfg["WORKER_NAME"], worker_check)
    section("4. Developer fee")
    note("XMRig, the mining engine, is free software. By default 100% of the rewards go to you.")
    donate = "1" if confirm("Donate 1% of hashrate to the XMRig developers?", default=False) else "0"

    section("5. Mining mode")
    mode = choose_mode(cfg.get("MODE") or "", auto_ok=True)
    if mode == "always":
        mode, awake = "full", "always"
    else:
        section("6. Stay awake")
        note("Should the PCs keep mining when nobody is using them?")
        awake = choose_awake()
    section("7. Electricity (optional)")
    note("With your electricity price, MONMINE shows what mining costs and whether it pays off.")
    price, cur = ask_power_price(cfg)

    keep = cfg["ROLE"] == "hub" and cfg["GROUP_PIN"] and cfg["GROUP_SECRET"]
    pin = cfg["GROUP_PIN"] if keep else mm.new_pin()
    secret = cfg["GROUP_SECRET"] if keep else mm.new_token(32)
    if mm.lan_ip().startswith("127."):
        bad_line("This PC doesn't seem to be connected to a network: other PCs won't be able to join.")
        note("Connect it to your Wi-Fi/router, then run: monmine setup")
    section("Summary")
    print("    Wallet   %s%s%s" % (BOLD, wallet[:12] + "…" + wallet[-12:] if wallet
                                     else "you'll paste it on your phone after setup", RESET))
    print("    Pool     %s" % pool["POOL_URL"])
    print("    Group    %s  (this PC is the hub the others join)" % group)
    print("    This PC  %s%s" % (worker, "  (laptop: mines only when plugged in)" if laptop and awake != "always" else ""))
    print("    Mode     %s" % (mm.MODES[mode][0] if mode else "automatic (Full speed; Eco on laptops)"))
    print("    Awake    %s" % mm.AWAKE[awake][0])
    if price:
        print("    Power    %s per kWh" % mm.fmt_money(float(price), cur))
    print()
    if not confirm("Start mining with these settings?"):
        return False
    values = {"ROLE": "hub", "GROUP_NAME": group, "GROUP_PIN": pin, "GROUP_SECRET": secret,
              "HUB_ADDRS": mm.hub_addresses(), "HUB_PORT": cfg["HUB_PORT"] or "8080",
              "WALLET": wallet, "DONATE_LEVEL": donate,
              "MODE": mode, "AWAKE": awake, "POWER_PRICE": price, "CURRENCY": cur}
    values.update(pool)
    mm.save_values(mm.CONF, values)
    write_local(worker, laptop)
    return True


def wizard_join(laptop, hub=None):
    cfg = mm.load()
    if hub:
        addrs, port = list(hub.get("addrs") or [hub["addr"]]), hub["port"]
        if hub.get("host") and not any(a.endswith(".local") for a in addrs) and not hub["host"].endswith(".local"):
            addrs.append(hub["host"] + ".local")
        addr = " ".join(addrs)
    else:
        section("2. Where is your hub PC?")
        note("On the hub PC, run monmine → “Add another PC”: it shows its address and the PIN.")
        while True:
            raw = ask("Hub address (e.g. 192.168.1.20)", cfg["HUB_ADDRS"].split()[0] if cfg["HUB_ADDRS"] else "",
                      lambda v: (parse_hub_address(v) is not None, "ok" if parse_hub_address(v) else
                                 "type an address like 192.168.1.20 or My-Mac.local"))
            addr, port = parse_hub_address(raw)
            if port is None:  # not given: ask the hub which port it uses (8080, or 8081… if busy)
                port = 8080
                for p in range(8080, 8090):
                    try:
                        mm.http_json("http://%s:%d/api/ping" % (addr, p), timeout=1.5)
                        port = p
                        break
                    except Exception:
                        continue
            try:
                info = mm.http_json("http://%s:%s/api/ping" % (addr, port), timeout=4)
                ok_line("Found the hub of “%s”" % info.get("group", "?"))
                extra = [a for a in str(info.get("addrs", "")).split() if a != addr]
                addr = " ".join([addr] + extra)
                break
            except Exception as e:
                bad_line("Can't reach %s:%s (%s)" % (addr, port, getattr(e, "reason", None) or e))
                if mm.mac_local_network_blocked():
                    note(mm.MAC_LOCAL_NETWORK_FIX)
                note("Check that the hub PC is on and on the same Wi-Fi/router. "
                     "On the hub, 'monmine doctor' checks its firewall.")
                if not confirm("Try another address?"):
                    return False
    section("%s. Enter the group PIN" % ("2" if hub else "3"))
    note("The 4-digit PIN is shown on the hub PC under “Add another PC”.")
    while True:
        pin = ask("PIN")
        reply, err = None, "can't reach the hub"
        for a in addr.split():
            try:
                reply = mm.join_hub(a, port, pin)
                break
            except mm.JoinError as e:
                err = str(e)
                if "can't reach" not in err:
                    break
        if reply:
            break
        bad_line(err)
        if "can't reach" in err and mm.mac_local_network_blocked():
            note(mm.MAC_LOCAL_NETWORK_FIX)
        if "can't reach" in err:
            note("Is the hub PC switched on, with MONMINE set up? Are both on the same Wi-Fi/router?")
            if not confirm("Try again?"):
                return False
    ok_line("Welcome to “%s”! Mining for wallet %s on %s" % (reply["group"], reply["wallet"], reply["pool"]))
    section("Name this PC")
    me = mm.read_conf_file(mm.LOCAL_CONF).get("NODE_ID")
    taken = {n["name"].lower() for n in reply.get("names", []) if n.get("id") != me}
    worker = cfg["WORKER_NAME"]
    if worker.lower() in taken:
        def numbered(k):  # stays within the 24 characters a name may have
            return "%s-%d" % (worker[:23 - len(str(k))], k)
        k = 2
        while numbered(k).lower() in taken:
            k += 1
        note("Another PC in the group is already called %s, so this one gets its own name." % worker)
        worker = numbered(k)

    def name_check(v):
        if v.lower() in taken:
            return False, "another PC in the group already uses that name"
        return worker_check(v)
    worker = ask("Name for this PC", worker, name_check)
    mm.save_values(mm.CONF, {"ROLE": "member", "GROUP_NAME": reply["group"], "GROUP_SECRET": reply["secret"],
                             "GROUP_PIN": "", "HUB_ADDRS": addr, "HUB_PORT": str(port), "WALLET": ""})
    write_local(worker, laptop)
    mm.save_values(mm.LOCAL_CONF, {"AWAKE_WANT": ""})
    ok_line("This PC follows the group's settings (mode, stay awake, start at boot); change them on the hub")
    return True


def wizard():
    header("%sSetup%s" % (BOLD, RESET))
    if not os.path.exists(mm.CONF):
        shutil.copy(os.path.join(mm.HOME, "monmine.conf.example"), mm.CONF)
        try:
            os.chmod(mm.CONF, 0o600)
        except OSError:
            pass
    laptop = system_check()
    print("\n    %sLooking for a MONMINE group on your network…%s" % (DIM, RESET), end="", flush=True)
    mine = set(mm.local_ipv4s()) | {"127.0.0.1"}
    hubs = [h for h in mm.discover_hubs() if not (mm.configured() and mm.load()["ROLE"] == "hub"
                                                   and h["addr"] in mine)]
    print("\r" + " " * 60 + "\r", end="")
    section("How should this PC mine?")
    opts = []
    for i, h in enumerate(hubs[:5]):
        opts.append((str(i + 1), "Join “%s”" % h["name"], "found on your network (hub: %s)" % (h["host"] or h["addr"])))
    if not hubs and mm.mac_local_network_blocked():
        bad_line("Can't look for other PCs: " + mm.MAC_LOCAL_NETWORK_FIX)
    if hubs:
        ok_line("Found %d group%s on your network!" % (len(hubs), "" if len(hubs) == 1 else "s"))
    opts.append(("n", "Start a new mining group", "first PC: you enter your wallet, others join this one"))
    opts.append(("j", "Join a group by address", "if your hub PC wasn't found automatically"))
    opts.append(("h", "Show me how", "step-by-step guide: wallet, first PC, other PCs"))
    opts.append(("q", "Quit", ""))
    k = choose(opts)
    while k == "h":
        guide_screen(mm.load())
        clear()
        header("%sSetup%s" % (BOLD, RESET))
        section("How should this PC mine?")
        k = choose(opts)
    if k == "q":
        return False
    if k == "n":
        done = wizard_new(laptop)
    elif k == "j":
        done = wizard_join(laptop)
    else:
        done = wizard_join(laptop, hubs[int(k) - 1])
    if not done:
        print("\n  Nothing was changed.")
        return False
    section("Installing")
    if run_bin("install") != 0:
        bad_line("Installation didn't finish (see the messages above). Fix it and run: monmine setup")
        sys.exit(1)
    finished()
    return True


def finished():
    cfg = mm.load()
    header("%s%sYou're mining!%s" % (GREEN, BOLD, RESET), frame=2)
    print("  This PC mines in the background, starts by itself after a restart, and")
    print("  keeps going until you stop it. Type %smonmine%s any time to watch.\n" % (BOLD, RESET))
    if cfg["ROLE"] == "hub" and not cfg["WALLET"]:
        show_wallet_link(cfg)
    if cfg["ROLE"] == "hub":
        show_code(cfg, title=False)
    pause()


def show_wallet_link(cfg):
    """No wallet yet: tell the user how to paste it from their phone."""
    url = "http://%s:%s" % (mm.lan_ip(), cfg["HUB_PORT"])
    section("Last step: connect your wallet from your phone")
    print("    1. On your phone (same Wi-Fi), open:  %s%s%s" % (ORANGE + BOLD, url, RESET))
    print("    2. Type the PIN:                      %s%s%s" % (BOLD, cfg["GROUP_PIN"], RESET))
    print("    3. Paste your wallet address in the orange box and tap %sConnect wallet%s." % (BOLD, RESET))
    print("    %sAll PCs start digging within 15 seconds. (Or here: monmine → Wallet & pool.)%s\n" % (DIM, RESET))


def show_code(cfg, title=True):
    if title:
        header("%sAdd another PC%s" % (BOLD, RESET))
    if cfg["ROLE"] != "hub":
        print("  The PIN is shown on the hub PC. Run %smonmine%s there → “Add another PC”." % (BOLD, RESET))
        return
    ip = mm.lan_ip()
    print("  %sGROUP PIN%s" % (DIM, RESET))
    for row in big_pin(cfg["GROUP_PIN"]):
        print("    " + ORANGE + BOLD + row + RESET)
    print("""
  %sOn each other PC%s (connected to the same Wi-Fi/router):
    %sMac / Linux:%s  open Terminal and paste:
                  curl -fsSL https://monmine.vercel.app/install.sh | bash
                  %s(step-by-step guide: monmine.vercel.app → Guide)%s
    %sWindows:%s      right-click Start → Terminal (Admin) and paste:
                  %sirm https://monmine.vercel.app/install.ps1 | iex%s
  It finds this group by itself: choose %sJoin “%s”%s and type the PIN.
  %sNot found automatically? Join by address: %s%s

  %sWeb dashboard:%s http://%s:%s  (any phone/PC on your network, PIN to sign in)
""" % (BOLD, RESET, BOLD, RESET, DIM, RESET, BOLD, RESET, BOLD, RESET, BOLD, cfg["GROUP_NAME"], RESET,
       DIM, ip + ("" if cfg["HUB_PORT"] == "8080" else ":" + cfg["HUB_PORT"]), RESET,
       BOLD, RESET, ip, cfg["HUB_PORT"]))


# ═════════════════════════════════════════════════════════════════════════════
#  DASHBOARD
# ═════════════════════════════════════════════════════════════════════════════
def fetch(cfg, timeout=2):
    try:
        return mm.hub_call(cfg, "/api/stats", timeout=timeout), None
    except PermissionError:
        return None, "the hub doesn't recognise this PC: run monmine → Setup again"
    except Exception as e:
        return None, str(e)


def hub_web(cfg):
    addrs = (cfg.get("HUB_ADDRS") or "").split()
    return "http://%s:%s" % (addrs[0], cfg["HUB_PORT"]) if addrs else ""


def hub_only_text(cfg, data=None):
    """Where a joined PC's owner changes mining settings: on the hub."""
    name = next((n["name"] for n in (data or {}).get("nodes", []) if n.get("hub")), "") or "the hub PC"
    web = hub_web(cfg)
    return "Mining settings are changed on the hub (%s): run monmine there%s." % (
        name, ", or open %s on your phone" % web if web else "")


def follows_hub(cfg, args=None, screen=True):
    """On a joined PC, settings are read-only. Returns an exit code there, None on the hub."""
    if cfg.get("ROLE") == "hub":
        return None
    data, err = fetch(cfg, timeout=3)
    if args:
        print(hub_only_text(cfg, data))
        return 1
    if screen and TTY:
        clear()
        header("%sThis PC's settings%s" % (BOLD, RESET))
    lid = mm.read_conf_file(mm.LOCAL_CONF).get("NODE_ID")
    me = next((n for n in data["nodes"] if n["id"] == lid), None) if data else None
    if me:
        print("  Mining mode:       %s" % mm.mode_label(me.get("mode") or "", me.get("mode_now")))
        print("  Stay awake:        %s" % mm.AWAKE.get(me.get("awake") or data.get("awake") or "plugged",
                                                         mm.AWAKE["plugged"])[0])
        print("  Starts at boot:    %s" % autostart_label(me))
        print("  Save electricity:  %s" % ("on" if me.get("efficient") else "off"))
        print()
    elif err:
        bad_line("Can't reach the hub: %s" % err)
    note(hub_only_text(cfg, data))
    if screen and TTY:
        pause()
    return 0


def local_snapshot(cfg):
    """What this PC knows by itself when the hub can't be reached."""
    st = mm.read_json(os.path.join(mm.RUN_DIR, "local_stats.json"), {}) or {}
    fresh = st and time.time() - st.get("at", 0) < 60
    hr = st.get("hashrate", [0, 0, 0]) if fresh else [0, 0, 0]
    node = {"id": mm.read_conf_file(mm.LOCAL_CONF).get("NODE_ID", "me"), "name": cfg["WORKER_NAME"],
            "os": mm.os_label(), "online": bool(fresh), "mining": bool(fresh), "laptop": cfg.get("LAPTOP") == "1",
            "battery": False, "status": "digging (hub offline)" if fresh else "not running", "hashrate": hr,
            "shares_good": st.get("shares_good", 0), "shares_total": st.get("shares_total", 0),
            "uptime": st.get("uptime", 0), "threads": st.get("threads", 0), "cpu": mm.cpu_name(), "xmr_day": None,
            "outfit": pixel.outfit_index(mm.read_conf_file(mm.LOCAL_CONF).get("NODE_ID", "me"))}
    return node


def mining_here():
    """Is this PC's background service mining right now (from its heartbeat)?"""
    a = mm.read_json(os.path.join(mm.RUN_DIR, "agent.json"), {}) or {}
    return bool(a.get("mining")) and time.time() - a.get("at", 0) < 90


def miner_state(n, group_mining):
    if not n["online"]:
        return "sleep"
    if not group_mining or not n["mining"] or n.get("battery"):
        return "sit"
    return "up"


class Scene:
    """Keeps track of who is on screen so new PCs walk in."""
    def __init__(self):
        self.seen = None
        self.walk = {}
        self.banners = []    # (until, text)
        self.last_event = 0

    def update(self, data):
        now = time.time()
        if self.seen is None:
            self.seen = set(n["id"] for n in data["nodes"])
            self.last_event = data.get("now", now)
        for n in data["nodes"]:
            if n["id"] not in self.seen:
                self.seen.add(n["id"])
                self.walk[n["id"]] = 0.0
                self.banners.append((now + 7, "⛏  %s joined the dig!" % n["name"]))
        for e in data.get("events", []):
            if e["t"] > self.last_event:
                self.last_event = e["t"]
                if e["kind"] in ("share", "payout"):
                    self.banners.append((now + 8, ("🥔 " if e["kind"] == "share" else "💰 ") + e["text"]))

    def miners(self, data):
        out = []
        for n in data["nodes"]:
            w = self.walk.get(n["id"], 1.0)
            if w < 1.0:
                self.walk[n["id"]] = min(1.0, w + 0.08)
            rate = mm.fmt_hr(n["hashrate"][0] or n["hashrate"][1]) if n["online"] else "offline"
            if n.get("battery"):
                rate = "🔋 resting"
            elif n["online"] and (not data["mining"] or n.get("paused")):
                rate = "napping" if not data["mining"] else "paused"
            out.append({"id": n["id"], "name": n["name"], "state": miner_state(n, data["mining"]),
                        "outfit": n.get("outfit", pixel.outfit_index(n["id"])),
                        "walk": w, "label": "%s\n%s" % (n["name"], rate)})
        return out

    def banner(self):
        now = time.time()
        self.banners = [b for b in self.banners if b[0] > now]
        return self.banners[-1][1] if self.banners else ""


def fmt_w(w):
    w = w or 0
    return ("%.0f" % w) if w >= 10 else ("%.1f" % w)


def render_dashboard(data, err, frame, scene, notice="", demo=False, hub=True):
    width, height = term_size()
    mining = bool(data and data["mining"])
    out = []
    # title bar
    state = (GREEN + "● digging" if mining else GOLD + "● paused") + RESET if data else \
        (GOLD + "● hub is off · this PC keeps mining" if mining_here() else RED + "● hub unreachable") + RESET
    title = "%s%s MONMINE %s %s%s%s  %s" % ("\033[48;5;208m\033[38;5;16m" if COLOR else "", BOLD, RESET,
                                         BOLD, data["group"] if data else "", RESET, state)
    if demo:
        title += "   %s(demo — pretend PCs, nothing is mining)%s" % (DIM, RESET)
    out.append(title)
    out.append("")
    if data:
        scene.update(data)
        banner = scene.banner()
        if pixels_ok():
            for line in pixel.scene(scene.miners(data), frame, width - 2, mining=mining):
                out.append(center(line, width))
        else:
            for line in art.frame(frame, mining):
                out.append("  " + color_art(line))
        out.append(center("%s%s%s" % (ORANGE + BOLD, banner, RESET), width) if banner else "")
        t = data["total"]
        bal = data.get("balance")
        cards = [
            ("HASHRATE", mm.fmt_hr(t[1] or t[0])),
            ("PCS DIGGING", "%d / %d" % (sum(1 for n in data["nodes"] if n["mining"]), len(data["nodes"]))),
            ("EST. PER DAY", mm.fmt_xmr(data.get("xmr_day"))),
            ("PENDING", mm.fmt_xmr(bal["pending_xmr"]) if bal else "n/a"),
        ]
        out.append("  " + "  ".join("%s%-15s%s" % (DIM, c[0], RESET) for c in cards))
        out.append("  " + "  ".join("%s%s%-15s%s" % (BOLD, ORANGE, c[1], RESET) for c in cards))
        mined = data.get("mined")
        if mined:
            s = max(0.0, time.time() - data.get("_got", time.time()))
            total = mined["total"] + mined["rate"] * s
            line = "  %s⛏ MINED SO FAR%s %s%s%.10f XMR%s  %stoday %.8f · %.8f XMR an hour" % (
                DIM, RESET, BOLD, ORANGE, total, RESET, DIM, mined["today"] + mined["rate"] * s, mined["rate"] * 3600)
            price = (data.get("power") or {}).get("xmr_price")
            if price:
                line += " · ≈ %s" % mm.fmt_money(total * price, (data.get("power") or {}).get("currency", "USD"))
            out.append(line + RESET)
        pw = data.get("power")
        if pw:
            cur = pw.get("currency", "USD")
            cards = [("POWER", "%s W" % fmt_w(pw.get("power_w"))),
                     ("ENERGY / DAY", "%.2f kWh" % (pw.get("kwh_day") or 0)),
                     ("COST / DAY", mm.fmt_money(pw.get("cost_day"), cur) if pw.get("price_set") else "set price (E)"),
                     ("EARNS / DAY", mm.fmt_money(pw.get("earn_day"), cur) if pw.get("earn_day") is not None else "n/a")]
            out.append("  " + "  ".join("%s%-15s%s" % (DIM, c[0], RESET) for c in cards))
            out.append("  " + "  ".join("%s%s%-15s%s" % (BOLD, CYAN, c[1], RESET) for c in cards))
            if pw.get("profit_day") is not None:
                p = pw["profit_day"]
                out.append("  %s%s%s" % (GREEN if p >= 0 else RED,
                           ("▲ %s profit a day after electricity" % mm.fmt_money(p, cur)) if p >= 0 else
                           ("▼ electricity costs %s a day more than mining earns" % mm.fmt_money(-p, cur)), RESET))
        out.append("  %swallet %s · pool %s%s" % (DIM, data["wallet"], data["pool"], RESET))
        out.append("")
        wide = width >= 96
        hdr = "  %s  %-16s %11s %11s %9s %7s  %s%s" % (DIM, "PC", "NOW", "15 MIN", "SHARES", "POWER",
                                                  "STATUS" if not wide else "H/W   UPTIME     STATUS", RESET)
        out.append(hdr)
        for n in data["nodes"]:
            dot = (GREEN + "●" if n["mining"] else GOLD + "●" if n["online"] else RED + "●") + RESET
            hr_now = n["hashrate"][0] or n["hashrate"][1]
            status = ("🔋 " if n.get("battery") else "") + (n["status"] or "")
            watts = n.get("power_w") or 0
            pw_txt = ("%s%s W" % ("" if n.get("power_src") == "measured" else "~", fmt_w(watts))) if watts else "–"
            row = "  %s %-16s %11s %11s %9s %7s  " % (
                dot, (n["name"] or "?")[:16], mm.fmt_hr(hr_now), mm.fmt_hr(n["hashrate"][2]),
                "%d/%d" % (n.get("shares_good") or 0, n.get("shares_total") or 0), pw_txt)
            if wide:  # hashes per watt: only where the power is measured
                row += "%-5s %-10s " % (("%.0f" % n["hpw"]) if n.get("hpw") else "–",
                                        mm.fmt_uptime(n["uptime"]) if n["online"] else "–")
            out.append(row + DIM + status + RESET)
        if not data["nodes"]:
            out.append("  %sNo PCs have checked in yet (give it ~15 seconds).%s" % (DIM, RESET))
        if data.get("join_locked"):
            out.append("  %s⚠ Too many wrong PINs were tried: joining is paused for up to an hour.%s" % (GOLD, RESET))
    if err:
        out.append("  %s✘ Can't reach the hub:%s %s" % (RED, RESET, err))
        out.append("  %sThis PC keeps mining with its last settings. Is the hub PC switched on?%s" % (DIM, RESET))
    out.append("")
    if notice:
        out.append("  " + notice)
    toggle = "stop all" if mining else "start all"
    keys = ([("G", toggle), ("A", "add a PC"), ("E", "electricity")] if hub else [("A", "add a PC")]) + [
        ("R", "refresh"), ("Q", "back")]
    out.append("  " + "   ".join("%s[%s]%s %s" % (ORANGE, k, RESET, v) for k, v in keys))
    home()
    lines = [cut(l, width - 1) + "\033[K" for l in out[: max(5, height - 1)]]
    sys.stdout.write("\n".join(lines) + "\033[J")
    sys.stdout.flush()


def dashboard(cfg, demo_source=None):
    if not TTY:
        return status(cfg)
    cursor(False)
    clear()
    frame, data, err, last, notice = 0, None, None, 0, ""
    scene = Scene()
    try:
        with RawInput() as r:
            while True:
                if time.time() - last > 4:
                    if demo_source:
                        data, err = demo_source(), None
                    else:
                        data, err = fetch(cfg)
                    last = time.time()
                    if data:
                        data["_got"] = last  # the mined counter ticks on from here
                render_dashboard(data, err, frame, scene, notice, demo=bool(demo_source),
                                 hub=cfg["ROLE"] == "hub" or bool(demo_source))
                frame += 1
                k = r.key(0.4)
                if not k:
                    continue
                k = k.lower()
                if k in ("q", "\033"):
                    return 0
                if k == "r":
                    last = 0
                if k == "a" and not demo_source:
                    cursor(True)
                    show_code(cfg)
                    pause()
                    cursor(False)
                    clear()
                if k == "e" and not demo_source and cfg["ROLE"] == "hub":
                    cursor(True)
                    r.normal()
                    try:
                        power_screen(cfg)
                    finally:
                        r.resume()
                    cursor(False)
                    clear()
                    last = 0
                if k == "g" and data and not demo_source and cfg["ROLE"] == "hub":
                    want = not data["mining"]
                    try:
                        mm.hub_call(cfg, "/api/control", {"mining": want})
                        notice = "%sAll PCs will %s within ~15 seconds.%s" % (
                            GREEN, "start digging" if want else "stop and rest", RESET)
                    except Exception as e:
                        notice = "%s%s%s" % (RED, e, RESET)
                    last = 0
    finally:
        cursor(True)
        clear()


class Demo:
    """Pretend group for `monmine demo`: a Mac hub, then a Mac mini and an HP
    laptop join; the laptop goes on battery for a bit."""
    def __init__(self):
        self.t0 = time.time()

    def node(self, nid, name, os_, hr, t, **kw):
        n = {"id": nid, "name": name, "os": os_, "online": True, "mining": True, "laptop": False, "battery": False,
             "status": "digging", "hashrate": [hr, hr * 0.98, hr * 0.97], "shares_good": int(t // 9),
             "shares_total": int(t // 9), "uptime": t, "threads": 8, "cpu": "", "outfit": pixel.outfit_index(nid),
             "xmr_day": None, "first_seen": 0}
        n.update(kw)
        return n

    def __call__(self):
        t = time.time() - self.t0
        net = {"difficulty": 6.8e11, "reward": 0.6}
        nodes = [self.node("hub-mac", "My-Mac", "macOS", 2450 + 40 * (int(t) % 3), t,
                           power_w=21.6, power_src="measured", mode="", mode_now="full",
                           status="digging · Full speed")]
        if t > 6:
            nodes.append(self.node("mini-2", "Mac-mini", "macOS", 2610, t - 6, power_w=19.8, power_src="measured",
                                   mode="night", pc_mode="night", mode_now="full",
                                   status="digging · Night (full now)"))
        if t > 14:
            on_batt = 30 < t < 45
            nodes.append(self.node("hp-lap", "HP-Laptop", "Windows", 0 if on_batt else 1720, t - 14, laptop=True,
                                   battery=on_batt, mining=not on_batt,
                                   status="resting: on battery (plug in to mine)" if on_batt else "digging · Eco / quiet",
                                   power_w=0 if on_batt else 21.1, power_src="estimated", mode="eco", mode_now="eco"))
        for i, n in enumerate(nodes):
            n["outfit"] = i
        total = [sum(n["hashrate"][i] for n in nodes) for i in range(3)]
        price_xmr, price_kwh = 27000.0, 8.0  # pretend: INR
        for n in nodes:
            n.setdefault("power_w", 0)
            n["xmr_day"] = mm.xmr_per_day(n["hashrate"][2], net)
            n["kwh_day"] = n["power_w"] * 24 / 1000
        watts = sum(n["power_w"] for n in nodes)
        xday = mm.xmr_per_day(total[2], net)
        cost, earn = watts * 24 / 1000 * price_kwh, xday * price_xmr
        power = {"power_w": watts, "kwh_day": watts * 24 / 1000, "cost_day": cost, "earn_day": earn,
                 "profit_day": earn - cost, "currency": "INR", "price_set": True, "xmr_price": price_xmr}
        events = [{"t": self.t0 + 25, "kind": "share", "text": "First share found by Mac-mini! The potato cracks."}] if t > 25 else []
        return {"group": "Home miners", "mining": True, "nodes": nodes, "total": total, "online": len(nodes),
                "wallet": "44AFFq…QBEP3A", "pool": "pool.supportxmr.com:443",
                "balance": {"pending_xmr": 0.000012 * t / 10, "paid_xmr": 0, "pool": "SupportXMR", "hashrate": total[2]},
                "xmr_day": mm.xmr_per_day(total[2], net), "events": events, "join_locked": False, "now": self.t0,
                "power": power, "mode": "",
                "mined": {"total": 0.000412 + xday / 86400.0 * t, "today": 0.000083 + xday / 86400.0 * t,
                          "since": self.t0 - 9 * 86400, "rate": xday / 86400.0}}


def status(cfg):
    data, err = fetch(cfg, timeout=4)
    if err:
        me = local_snapshot(cfg)
        print("hub unreachable (%s)" % err)
        print("this PC: %s, %s" % (me["status"], mm.fmt_hr(me["hashrate"][0])))
        if mining_here():
            print("this PC keeps mining with the last settings until the hub is back")
            return 0
        return 1
    print("%s — %s — %s across %d/%d PCs — est. %s per day" % (
        data["group"], "digging" if data["mining"] else "PAUSED", mm.fmt_hr(data["total"][1] or data["total"][0]),
        data["online"], len(data["nodes"]), mm.fmt_xmr(data.get("xmr_day"))))
    for n in data["nodes"]:
        print("  %-20s %-8s %12s  %s" % (n["name"], "online" if n["online"] else "OFFLINE",
                                         mm.fmt_hr(n["hashrate"][1] or n["hashrate"][0]), n["status"]))
    if data.get("balance"):
        print("pending balance: %s (paid so far %s)" % (mm.fmt_xmr(data["balance"]["pending_xmr"]),
                                                       mm.fmt_xmr(data["balance"]["paid_xmr"])))
    return 0


def group_control(cfg, on):
    if cfg["ROLE"] != "hub":
        return follows_hub(cfg, ["group"])
    try:
        mm.hub_call(cfg, "/api/control", {"mining": on})
        ok_line("Every PC in “%s” will %s within ~15 seconds." % (cfg["GROUP_NAME"], "start mining" if on else "stop mining"))
        return 0
    except Exception as e:
        bad_line(str(e))
        return 1


def change_wallet(cfg):
    header("%sWallet & pool%s" % (BOLD, RESET))
    if cfg["ROLE"] != "hub":
        print("  The wallet is managed on the hub PC. Run %smonmine%s there → “Wallet & pool”." % (BOLD, RESET))
        pause()
        return 0
    print("  Current wallet: %s%s%s" % (BOLD, cfg["WALLET"] or "none yet: choose Connect wallet below", RESET))
    print("  Current pool:   %s\n" % cfg["POOL_URL"])
    print("  Every PC in the group switches automatically within ~15 seconds.\n")
    if not cfg["WALLET"]:
        show_wallet_link(cfg)
    k = choose([("w", "Change wallet" if cfg["WALLET"] else "Connect wallet", "paste the address here"),
                ("p", "Change pool", ""), ("h", "Wallet help", "how to get a Monero wallet"),
                ("b", "Back", "")])
    if k == "w":
        wallet = ask_wallet()
        if not cfg["WALLET"] or confirm("Send all future earnings to this new wallet?"):
            mm.save_values(mm.CONF, {"WALLET": wallet})
            ok_line("Saved.")
    elif k == "p":
        pool = ask_pool()
        mm.save_values(mm.CONF, pool)
        payout_note(pool["POOL_URL"], cfg["WALLET"])
        ok_line("Saved.")
    elif k == "h":
        show_wallet_help()
    if k != "b":
        pause()
    return 0


def choose_mode(current="", auto_ok=False):
    """Pick a mining mode. Returns its key ("" = automatic when auto_ok)."""
    opts = []
    for key in mm.MODE_ORDER:
        name, desc = mm.MODES[key][:2]
        mark = " ✓" if key == current else ""
        opts.append((key[0], name + mark, desc))
    if auto_ok:
        opts.append(("a", "Automatic" + (" ✓" if not current else ""), "Full speed on desktops, Eco on laptops"))
    opts.append(("o", "Always on", "Full speed and never sleeps, until you switch the PC off"))
    k = choose(opts, "Mode")
    if k == "a":
        return ""
    if k == "o":
        return "always"  # full speed + stay awake until switched off (the hub expands it)
    return next(key for key in mm.MODE_ORDER if key[0] == k)


def choose_awake(group_ok=False):
    """Stay-awake choice for setup. Returns always|plugged|off, or "group"."""
    opts = [(key[0], mm.AWAKE[key][0], mm.AWAKE[key][1]) for key in mm.AWAKE_ORDER]
    if group_ok:
        opts.append(("g", "Same as the group", "use whatever the hub's group is set to"))
    k = choose(opts, "Stay awake")
    return "group" if k == "g" else next(key for key in mm.AWAKE_ORDER if key[0] == k)


def always_note():
    note("Laptops keep mining with the lid closed and on battery (they rest below %d%%)." % mm.BATTERY_FLOOR)
    note("Don't put a running laptop in a bag: it stays on and gets hot.")


def ask_power_price(cfg):
    """(price per kWh as text, currency code); price "" = not set."""
    cur = ask("Currency (USD, EUR, GBP, INR …)", (cfg.get("CURRENCY") or "USD").upper(),
              lambda v: (v.strip().isalpha() and 2 <= len(v.strip()) <= 5, "ok" if v.strip().isalpha() else "a code like USD or INR")).strip().upper()
    def check(v):
        if v.strip() == "":
            return True, "skipped (you can set it later in Settings)"
        try:
            f = float(v.replace(",", "."))
            ok = 0 <= f < 1e6
        except ValueError:
            ok = False
        return ok, ("ok" if ok else "a number, like 8 or 0.25")
    v = ask("Price of 1 kWh of electricity in %s (Enter to skip)" % cur, cfg.get("POWER_PRICE") or "", check).strip()
    if not v:
        return "", cur
    return "%g" % float(v.replace(",", ".")), cur


def mode_screen(cfg):
    if follows_hub(cfg) is not None:
        return
    clear()
    header("%sMining mode%s" % (BOLD, RESET))
    data, err = fetch(cfg, timeout=3)
    if not data:
        bad_line("Can't reach the hub: %s" % err)
        pause()
        return
    group_mode = data.get("mode") or ""
    print("  Group mode: %s%s%s\n" % (BOLD, mm.MODES[group_mode][0] if group_mode else "Automatic", RESET))
    for key in mm.MODE_ORDER:
        print("    %s%-12s%s %s" % (BOLD, mm.MODES[key][0], RESET, mm.MODES[key][1]))
    print()
    nodes = data["nodes"][:9]
    for i, n in enumerate(nodes, 1):
        own = n.get("pc_mode")
        mode = mm.mode_label(n.get("mode") or "", n.get("mode_now")) if (n.get("mode") or "") else "automatic"
        print("    %s[%d]%s %-16s %s%s%s" % (ORANGE, i, RESET, n["name"][:16], mode,
                                         DIM + "  (own setting)" + RESET if own else "", ""))
    print()
    opts = [("a", "Set the mode for all PCs", "")] + \
           [(str(i), n["name"][:16], "set this PC's own mode") for i, n in enumerate(nodes, 1)] + [("b", "Back", "")]
    k = choose(opts)
    if k == "b":
        return
    if k == "a":
        mode = choose_mode(group_mode, auto_ok=True)
        body = {"mode": mode}
    else:
        n = nodes[int(k) - 1]
        print("\n  %s%s%s:" % (BOLD, n["name"], RESET))
        opts = [(key[0], mm.MODES[key][0], mm.MODES[key][1]) for key in mm.MODE_ORDER]
        opts.append(("o", "Always on", "Full speed and never sleeps, until you switch the PC off"))
        opts.append(("g", "Same as the group", ""))
        kk = choose(opts, "Mode")
        mode = "" if kk == "g" else "always" if kk == "o" else next(key for key in mm.MODE_ORDER if key[0] == kk)
        body = {"mode": mode, "node": n["id"]}
    try:
        r = mm.hub_call(cfg, "/api/control", body)
        if r.get("error"):
            bad_line(r["error"])
        else:
            ok_line("Saved. The PCs switch within about 15 seconds.")
            if mode == "always":
                note("Full speed, and they now mine until they are switched off.")
                always_note()
    except Exception as e:
        bad_line("The hub didn't answer: %s" % e)
    pause()


def pc_settings_line(data, n):
    mode = mm.mode_label(n.get("mode") or "", n.get("mode_now")) if n.get("mode") else "Automatic"
    awake = mm.AWAKE.get(n.get("awake") or "plugged", mm.AWAKE["plugged"])[0]
    eff = n["pc_efficient"] == "1" if n.get("pc_efficient") else bool(data.get("efficient"))
    parts = [mode, "awake: " + awake.lower(), "boot: " + autostart_label(n)]
    if eff:
        parts.append("saves electricity")
    if n.get("paused"):
        parts.insert(0, "PAUSED")
    return " · ".join(parts)


def pcs_screen(cfg):
    """Hub only: every setting for one PC in one place."""
    if follows_hub(cfg) is not None:
        return
    while True:
        clear()
        header("%sEach PC%s" % (BOLD, RESET))
        data, err = fetch(cfg, timeout=3)
        if not data:
            bad_line("Can't reach the hub: %s" % err)
            pause()
            return
        nodes = data["nodes"][:9]
        note("Pick a PC to change only that one. Mining mode / Stay awake in the menu change all PCs.")
        print()
        k = choose([(str(i), "%-16s" % n["name"][:16], pc_settings_line(data, n)) for i, n in enumerate(nodes, 1)]
                   + [("b", "Back", "")], "PC")
        if k == "b":
            return
        n = nodes[int(k) - 1]
        while True:
            clear()
            header("%s%s%s" % (BOLD, n["name"], RESET))
            print("  %s\n" % pc_settings_line(data, n))
            eff = n["pc_efficient"] == "1" if n.get("pc_efficient") else bool(data.get("efficient"))
            boot = n.get("pc_autostart") != "0" if n.get("hub") else (
                n["pc_autostart"] == "1" if n.get("pc_autostart") else data.get("autostart", True))
            kk = choose([("m", "Mining mode", "how hard it works: Full, Balanced, Eco, Night, Always on"),
                         ("z", "Stay awake", "until switched off, while plugged in, or normal sleep"),
                         ("e", "Turn save electricity %s" % ("off" if eff else "on"), ""),
                         ("a", "Turn start when it turns on %s" % ("off" if boot else "on"), ""),
                         ("p", "Start mining again" if n.get("paused") else "Pause this PC",
                          "" if n.get("paused") else "it stops mining until you start it again here"),
                         ("g", "Use the group's settings", "clear this PC's own mode, stay awake and save electricity"),
                         ("b", "Back", "")], n["name"][:16])
            body = {"node": n["id"]}
            if kk == "b":
                break
            if kk == "m":
                opts = [(key[0], mm.MODES[key][0], mm.MODES[key][1]) for key in mm.MODE_ORDER]
                opts += [("o", "Always on", "Full speed and never sleeps, until you switch the PC off"),
                         ("g", "Same as the group", "")]
                m = choose(opts, "Mode")
                body["mode"] = "" if m == "g" else "always" if m == "o" else next(x for x in mm.MODE_ORDER if x[0] == m)
            elif kk == "z":
                body["awake"] = choose_awake(group_ok=True)
                body["awake"] = "" if body["awake"] == "group" else body["awake"]
            elif kk == "e":
                body["efficient"] = "0" if eff else "1"
            elif kk == "a":
                body["autostart"] = "0" if boot else "1"
            elif kk == "p":
                body["mining"] = bool(n.get("paused"))
            elif kk == "g":
                body.update(mode="", awake="", efficient="")
            try:
                r = mm.hub_call(cfg, "/api/control", body)
                if r.get("error"):
                    bad_line(r["error"])
                    pause()
                else:
                    ok_line("Saved. %s changes within about 15 seconds." % n["name"])
                    time.sleep(1.2)
            except Exception as e:
                bad_line("The hub didn't answer: %s" % e)
                pause()
            data, err = fetch(cfg, timeout=3)
            n = next((x for x in (data or {}).get("nodes", []) if x["id"] == n["id"]), None)
            if not n:
                break


def awake_screen(cfg):
    if follows_hub(cfg) is not None:
        return
    clear()
    header("%sStay awake%s" % (BOLD, RESET))
    data, err = fetch(cfg, timeout=3)
    if not data:
        bad_line("Can't reach the hub: %s" % err)
        pause()
        return
    group = data.get("awake") or ""
    print("  Group setting: %s%s%s\n" % (BOLD, mm.AWAKE[group or "plugged"][0], RESET))
    for key in mm.AWAKE_ORDER:
        print("    %s%-19s%s %s" % (BOLD, mm.AWAKE[key][0], RESET, mm.AWAKE[key][1]))
    print()
    nodes = data["nodes"][:9]
    for i, n in enumerate(nodes, 1):
        print("    %s[%d]%s %-16s %s%s" % (ORANGE, i, RESET, n["name"][:16], mm.AWAKE.get(n.get("awake"), mm.AWAKE["plugged"])[0],
                                        DIM + "  (own setting)" + RESET if n.get("pc_awake") else ""))
    print()
    opts = [("a", "Set it for all PCs", "")] + \
           [(str(i), n["name"][:16], "set this PC's own setting") for i, n in enumerate(nodes, 1)] + [("b", "Back", "")]
    k = choose(opts)
    if k == "b":
        return
    print()
    opts = [(key[0], mm.AWAKE[key][0], mm.AWAKE[key][1]) for key in mm.AWAKE_ORDER]
    if k != "a":
        opts.append(("g", "Same as the group", ""))
    kk = choose(opts, "Stay awake")
    awake = "" if kk == "g" else next(key for key in mm.AWAKE_ORDER if key[0] == kk)
    body = {"awake": awake} if k == "a" else {"awake": awake, "node": nodes[int(k) - 1]["id"]}
    try:
        r = mm.hub_call(cfg, "/api/control", body)
        if r.get("error"):
            bad_line(r["error"])
        else:
            ok_line("Saved. The PCs change their sleep settings within about 15 seconds.")
            if awake == "always":
                always_note()
    except Exception as e:
        bad_line("The hub didn't answer: %s" % e)
    pause()


def awake_cli(cfg, args):
    """monmine awake [always|plugged|off|group] [PC name|all] (hub)."""
    if cfg["ROLE"] != "hub" and args:
        return follows_hub(cfg, args)
    if not args:
        return awake_screen(cfg) or 0
    want = args[0].lower()
    want = {"on": "always", "yes": "always", "forever": "always", "nonstop": "always", "charging": "plugged",
            "ac": "plugged", "no": "off", "sleep": "off", "normal": "off", "group": "", "auto": ""}.get(want, want)
    if want not in mm.AWAKE and want != "":
        print("Choose: always (until switched off), plugged (while plugged in), off (normal sleep), or group")
        print("Add a PC's name, or 'all':  monmine awake always HP-Laptop")
        return 1
    nid, who = cli_target(cfg, args[1:])
    if nid is False:
        print(who)
        return 1
    if nid is None and want == "":
        want = "plugged"  # 'all' back to the default
    try:
        r = mm.hub_call(cfg, "/api/control", {"awake": want, "node": nid} if nid else {"awake": want})
    except Exception as e:
        print("The hub didn't answer: %s" % e)
        return 1
    if r.get("error"):
        print(r["error"])
        return 1
    if want:
        print("%s: %s. %s (within ~15 seconds)." % (who, mm.AWAKE[want][0], mm.AWAKE[want][1][0].upper() + mm.AWAKE[want][1][1:]))
    else:
        print("%s now follows the group's setting (within ~15 seconds)." % who)
    return 0


HUB_OFF_NOTE = "While the hub is off, the other PCs keep mining, but you can't see or control the group."


def autostart_label(n):
    """'yes' / 'no' / '?' for a PC on the dashboard data."""
    return {True: "yes", False: "no"}.get(n.get("autostart"), "?")


def autostart_screen(cfg):
    """Start when the PC turns on: for the joined PCs (group) and the hub (its own)."""
    if follows_hub(cfg) is not None:
        return
    clear()
    header("%sStart when the PC turns on%s" % (BOLD, RESET))
    data, err = fetch(cfg, timeout=3)
    if not data:
        bad_line("Can't reach the hub: %s" % err)
        pause()
        return
    group_on = data.get("autostart", True)
    print("  When a PC is switched on or restarts, MONMINE starts mining by itself in the background.")
    print("  Joined PCs: %s%s%s\n" % (BOLD, "start by themselves" if group_on else "don't start by themselves", RESET))
    nodes = data["nodes"][:9]
    hub_node = next((n for n in nodes if n.get("hub")), None)
    hub_on = bool(hub_node) and hub_node.get("pc_autostart") != "0"
    if hub_node:
        print("  Hub (%s): %s%s%s\n" % (hub_node["name"], BOLD, "starts by itself" if hub_on else "doesn't start by itself", RESET))
    opts = [("a", "Turn %s for all joined PCs" % ("off" if group_on else "on"), "")]
    if hub_node:
        opts.append(("h", "Turn %s for the hub" % ("off" if hub_on else "on"), "keep it on, so you can always control the group"
                     if hub_on else ""))
    opts += [(str(i), n["name"][:16], "starts by itself: %s%s" % (autostart_label(n), " (own setting)" if n.get("pc_autostart") else ""))
             for i, n in enumerate(nodes, 1) if not n.get("hub")]
    opts.append(("b", "Back", ""))
    k = choose(opts)
    if k == "b":
        return
    if k == "a":
        body = {"autostart": "0" if group_on else "1"}
    elif k == "h":
        body = {"autostart": "0" if hub_on else "1", "node": hub_node["id"]}
        if hub_on:
            note(HUB_OFF_NOTE)
    else:
        print()
        kk = choose([("y", "Start by itself", ""), ("n", "Don't start by itself", "mines until the PC restarts"),
                     ("g", "Same as the other joined PCs", "")], "Start when it turns on")
        body = {"autostart": {"y": "1", "n": "0", "g": ""}[kk], "node": nodes[int(k) - 1]["id"]}
    try:
        r = mm.hub_call(cfg, "/api/control", body)
        if r.get("error"):
            bad_line(r["error"])
        else:
            ok_line("Saved. The PCs pick it up within about 15 seconds.")
            if body["autostart"] == "0":
                note("A PC with this off mines until it restarts. After that, type 'monmine start' on it.")
    except Exception as e:
        bad_line("The hub didn't answer: %s" % e)
    pause()


def autostart_cli(cfg, args):
    """monmine autostart [on|off|group] (hub: [hub] on|off)."""
    if cfg["ROLE"] != "hub" and args:
        return follows_hub(cfg, args)
    if not args:
        return autostart_screen(cfg) or 0
    words = [a.lower() for a in args]
    for_hub = cfg["ROLE"] == "hub" and words[0] in ("hub", "me", "this")
    if for_hub:
        words = words[1:] or ["show"]
    want = {"on": "1", "yes": "1", "1": "1", "off": "0", "no": "0", "0": "0", "group": "", "auto": ""}.get(words[0])
    if want is None:
        print("Choose: monmine autostart on | off%s" % (" (joined PCs)   ·   monmine autostart hub on | off"
                                                      if cfg["ROLE"] == "hub" else " | group"))
        return 1
    nid = mm.read_conf_file(mm.LOCAL_CONF).get("NODE_ID")
    body = {"autostart": want}
    if cfg["ROLE"] != "hub" or for_hub:
        body["node"] = nid
    try:
        r = mm.hub_call(cfg, "/api/control", body)
    except Exception as e:
        print("The hub didn't answer: %s" % e)
        return 1
    if r.get("error"):
        print(r["error"])
        return 1
    if want == "":
        print("This PC now does what the other joined PCs do (within ~15 seconds).")
    elif "node" in body:
        print("This PC %s when it turns on (within ~15 seconds)." % ("starts mining by itself" if want == "1" else "won't start by itself"))
    else:
        print("Joined PCs %s when they turn on (within ~15 seconds)." % ("start mining by themselves" if want == "1" else "won't start by themselves"))
    if for_hub and want == "0":
        print(HUB_OFF_NOTE)
    return 0


def awake_hint(data, me):
    if me and me.get("awake"):
        return "this PC: " + mm.AWAKE.get(me["awake"], mm.AWAKE["plugged"])[0].lower()
    return mm.AWAKE[(data or {}).get("awake") or "plugged"][0].lower()


def power_screen(cfg):
    clear()
    header("%sElectricity%s" % (BOLD, RESET))
    data, err = fetch(cfg, timeout=3)
    pw = (data or {}).get("power") or {}
    if data:
        cur = pw.get("currency", "USD")
        print("  Your PCs use about %s%s W%s while mining: %.2f kWh a day.\n" % (
            BOLD, fmt_w(pw.get("power_w")), RESET, pw.get("kwh_day") or 0))
        for n in data["nodes"]:
            if n.get("power_w"):
                extra = []
                if n.get("hpw"):
                    extra.append("%.0f H/W" % n["hpw"])
                if n.get("rx"):
                    extra.append("RandomX %s" % n["rx"])
                if n.get("mem_mb"):
                    extra.append("%.1f GB RAM" % (n["mem_mb"] / 1024.0))
                print("    %-16s %7s W  %s%s%s%s" % (n["name"][:16], fmt_w(n["power_w"]),
                      DIM, "measured" if n.get("power_src") == "measured" else "estimated from its CPU",
                      ("  · " + " · ".join(extra)) if extra else "", RESET))
        print()
        print("  Save electricity: %s%s%s  %s(most hashes per watt instead of the most hashes)%s\n" % (
            BOLD, "ON" if data.get("efficient") else "off", RESET, DIM, RESET))
        if pw.get("price_set"):
            print("  Cost %s/day · earns %s/day" % (mm.fmt_money(pw.get("cost_day"), cur),
                                                  mm.fmt_money(pw.get("earn_day"), cur)))
            print()
    note("Measured where the computer allows it (Macs, most Linux PCs), otherwise estimated")
    note("from the CPU and how hard it mines. The wall socket can read a little higher.")
    print()
    if cfg["ROLE"] != "hub":
        note(hub_only_text(cfg, data))
        pause()
        return
    if data:
        on = bool(data.get("efficient"))
        k = choose([("p", "Set the electricity price", ""),
                    ("s", "Turn save electricity %s" % ("off" if on else "on"),
                     "all PCs: fewer threads where that gives more hashes per watt" if not on else "back to the most XMR"),
                    ("b", "Back", "")])
        if k == "b":
            return
        if k == "s":
            power_save(cfg, not on)
            pause()
            return
    cfg = mm.load()
    if cfg["ROLE"] != "hub":
        cfg.setdefault("CURRENCY", "USD")
    price, cur = ask_power_price(dict(cfg, CURRENCY=pw.get("currency") or cfg.get("CURRENCY"),
                                      POWER_PRICE=cfg.get("POWER_PRICE", "")))
    try:
        r = mm.hub_call(cfg, "/api/control", {"power_price": price or "0", "currency": cur})
        if r.get("error"):
            bad_line(r["error"])
        else:
            ok_line("Saved for the whole group." if price else "Saved. No price set: only power and kWh are shown.")
    except Exception as e:
        bad_line("The hub didn't answer: %s" % e)
    pause()


def settings_menu(cfg):
    header("%sSettings%s" % (BOLD, RESET))
    opts = []
    if cfg["ROLE"] == "hub":
        opts.append(("p", "Change the group PIN", "current: %s (PCs that already joined keep working)" % cfg["GROUP_PIN"]))
        opts.append(("o", "Remove offline PCs from the list", ""))
        opts += [("m", "Mining mode", "Full speed, Balanced, Eco or Night, for all PCs or one"),
                 ("e", "Electricity price", "to see what mining costs and whether it pays off"),
                 ("z", "Stay awake", "mine until the PC is switched off, only while plugged in, or let it sleep"),
                 ("a", "Start when the PC turns on", "joined PCs and the hub start mining by themselves")]
    else:
        opts.append(("v", "This PC's settings", "mode, stay awake, start at boot: changed on the hub"))
    opts += [("t", "Benchmark this PC", "MONMINE does this by itself; run it again after changing hardware"),
             ("u", "Update MONMINE", ""), ("s", "Run setup again", "create or join a different group"),
             ("x", "Remove MONMINE completely from this PC", ""), ("b", "Back", "")]
    k = choose(opts)
    if k == "p":
        pin = mm.new_pin()
        mm.save_values(mm.CONF, {"GROUP_PIN": pin})
        ok_line("New PIN: %s" % pin)
        pause()
    elif k == "o":
        try:
            mm.hub_call(cfg, "/api/control", {"forget_offline": True})
            ok_line("Offline PCs removed (they reappear if they come back online).")
        except Exception as e:
            bad_line(str(e))
        pause()
    elif k == "m":
        mode_screen(cfg)
    elif k == "e":
        power_screen(cfg)
    elif k == "z":
        awake_screen(cfg)
    elif k == "a":
        autostart_screen(cfg)
    elif k == "v":
        follows_hub(cfg)
    elif k == "t":
        run_bin("tune")
        pause()
    elif k == "u":
        update_screen(cfg)
        pause()
    elif k == "s":
        wizard()
    elif k == "x":
        if remove_screen() != "cancelled":
            sys.exit(0)
        pause()


# ═════════════════════════════════════════════════════════════════════════════
#  GUIDE  (monmine guide: the step-by-step setup guide, filled in with this group's details)
# ═════════════════════════════════════════════════════════════════════════════
GUIDE_URL = "https://github.com/ArhaanDev24/MONMINE/blob/HEAD/docs/SETUP.md"
INSTALL_UNIX = "curl -fsSL https://monmine.vercel.app/install.sh | bash"
INSTALL_WIN = "irm https://monmine.vercel.app/install.ps1 | iex"


def guide_pages(cfg):
    """[(key, title, [lines])]. Lines starting with '$ ' are things to copy."""
    hub = cfg.get("ROLE") == "hub"
    configured = mm.configured()
    pin = cfg.get("GROUP_PIN") if hub else ""
    web = ""
    if configured:
        host = mm.lan_ip() if hub else (cfg.get("HUB_ADDRS") or "").split(" ")[0]
        if host:
            web = "http://%s:%s" % (host, cfg.get("HUB_PORT") or "8080")
    pin_txt = pin or "the 4-digit PIN (on the hub: monmine → A)"
    web_txt = web or "the web address the hub shows (like http://192.168.1.20:8080)"
    return [
        ("1", "Get a Monero wallet", [
            "Your Monero is paid into your own wallet. MONMINE only needs its address.",
            "",
            "1. On your phone install Cake Wallet (cakewallet.com, publisher Cake Labs).",
            "   On a computer use Feather Wallet (featherwallet.org).",
            "2. Tap Create New Wallet → Monero (XMR).",
            "3. Write the secret words on PAPER. Anyone with them can take your money.",
            "   No photos. MONMINE never asks for them.",
            "4. Copy your address: Cake → Receive (starts with 4).",
            "   Feather → Wallet → Keys → Primary address.",
            "   It is 95 characters long. Always copy and paste, never type it.",
            "",
            "Wallet only on your phone? In setup type P and paste it on the phone later.",
        ]),
        ("2", "Install on the first PC (the hub)", [
            "Open a terminal:",
            "  Mac      ⌘ Cmd + Space, type Terminal, Enter",
            "  Windows  right-click Start → Terminal (Admin) → Yes",
            "  Linux    Ctrl + Alt + T",
            "",
            "Paste the command (Mac ⌘V · Windows Ctrl+V · Linux Ctrl+Shift+V), press Enter:",
            "  Mac / Linux:",
            "$ " + INSTALL_UNIX,
            "  Windows:",
            "$ " + INSTALL_WIN,
            "",
            "Then answer the setup:",
            "  How should this PC mine?   N  (start a new group)",
            "  Monero wallet address      paste it, Enter   (H = help, P = on my phone)",
            "  Mining pool                1  (SupportXMR)",
            "  Group name / PC name       Enter",
            "  Donate 1%?                 N or Y",
            "  Mining mode                A  (automatic)   O = always on",
            "  Stay awake                 P  (while plugged in)",
            "  Electricity price          your price per kWh, or Enter to skip",
            "  Start mining?              Y",
            "",
            "Mac/Linux ask for your computer password: type it (nothing shows), Enter.",
            "At the end: write down the PIN and the web dashboard address.",
        ]),
        ("3", "Add your other PCs", [
            "On every other PC, on the same Wi-Fi as the hub:",
            "",
            "1. Open a terminal and paste the same command:",
            "  Mac / Linux:",
            "$ " + INSTALL_UNIX,
            "  Windows:",
            "$ " + INSTALL_WIN,
            "2. How should this PC mine?   1  (Join your group, found on your network)",
            "3. PIN                        " + pin_txt,
            "4. Name for this PC           Enter",
            "",
            "Each PC now mines by itself, also after it restarts, with the group's settings.",
            "Mode, stay awake and start at boot are changed on the hub (or your phone).",
            "",
            "No Join option? Press J and type the hub's address, then the PIN.",
        ]),
        ("4", "Check that it works", [
            "On the hub, run:",
            "$ monmine doctor",
            "✓ = good. ✗ = a problem, with the fix right below it.",
            "You want: “pool … accepts your wallet and sends work”.",
            "",
            "After 10–30 minutes, check at the pool:",
            "  open supportxmr.com and paste your wallet address in the box at the top.",
            "  Each PC shows up by name, and your balance grows.",
        ]),
        ("5", "Watch from your phone", [
            "1. Put the phone on the same Wi-Fi as the hub (not mobile data).",
            "2. Open in the browser:   " + web_txt,
            "3. Type the PIN:          " + pin_txt,
            "",
            "You see every PC, the hashrate and the Monero mined, and you can",
            "stop, start and change modes. Tip: browser menu → Add to Home Screen.",
        ]),
        ("6", "Everyday use", [
            "Nothing to do: every PC mines by itself, restarts after a reboot and updates itself.",
            "",
            "  open the menu              monmine",
            "  watch all PCs              monmine dashboard",
            "  stop / start this PC       monmine stop   ·   monmine start",
            "  electricity cost           monmine power",
            "",
            "  On the hub (or your phone):",
            "  one PC's mode, pause…      monmine → P Each PC",
            "  stop / start all PCs       monmine group stop   ·   monmine group start",
            "  one PC quieter             monmine mode eco <PC name>   (all: monmine mode eco all)",
            "  one PC never sleeps        monmine mode always <PC name>",
            "  start when the PC turns on monmine autostart on   (on by default)",
            "  use less electricity       monmine power save on",
            "  show the PIN (hub)         monmine code",
            "  change wallet (hub)        monmine wallet",
            "  delete MONMINE             monmine remove",
            "",
            "Payouts are automatic: the pool sends Monero to your wallet at 0.3 XMR",
            "(lower it to 0.1 at supportxmr.com → your address → Settings).",
        ]),
        ("7", "If something goes wrong", [
            "Always first:  monmine doctor",
            "",
            "monmine: command not found  open a new terminal, or paste the install command again",
            "PC doesn't find the group   same Wi-Fi? Mac: System Settings → Privacy & Security →",
            "                            Local Network → Terminal on. Or press J and type the address.",
            "Windows Security: Trojan    Windows Security → Virus & threat protection → Protection",
            "                            history → xmrig.exe → Actions → Allow on device (monmine defender)",
            "Can't reach the pool        school/office/public Wi-Fi blocks mining: try at home",
            "Phone can't open dashboard  same Wi-Fi as the hub, mobile data off",
            "Laptop not mining           plug it in, or on the hub: monmine awake always <laptop name>",
            "Hub PC switched off         nothing to do: the other PCs keep mining (also after a restart)",
            "Start over                  monmine setup",
        ]),
    ]


def print_guide_page(title, lines, num=None):
    section(("%s. " % num if num else "") + title)
    for l in lines:
        if l.startswith("$ "):
            print("        %s%s%s" % (ORANGE + BOLD, l[2:], RESET))
        else:
            print("    " + l)


def guide_screen(cfg=None, page=None):
    """monmine guide [1-7]: the setup guide in the terminal."""
    cfg = cfg or mm.load()
    pages = guide_pages(cfg)
    if page and page not in [p[0] for p in pages]:
        print("The guide has steps 1-%d:  monmine guide 4" % len(pages))
        return 1
    if not TTY or page:
        for k, title, lines in pages:
            if not page or page == k:
                print_guide_page(title, lines, k)
        print("\n  Full guide with pictures: %s" % GUIDE_URL)
        return 0
    i = 0
    while True:
        clear()
        header("%sStep-by-step guide%s" % (BOLD, RESET))
        k, title, lines = pages[i]
        print("  " + "  ".join(("%s%s%s" % (ORANGE + BOLD, p[0], RESET)) if p[0] == k else DIM + p[0] + RESET
                               for p in pages))
        print_guide_page(title, lines, k)
        print("\n  %sFull guide with pictures: %s%s\n" % (DIM, GUIDE_URL, RESET))
        opts = ([("n", "Next", pages[i + 1][1])] if i + 1 < len(pages) else []) + \
               ([("p", "Previous", pages[i - 1][1])] if i else []) + [("b", "Back", "")]
        print("    " + "   ".join("%s[%s]%s %s" % (BOLD + ORANGE, o[0].upper(), RESET, o[1]) for o in opts) +
              "   %s[1–7]%s jump to a step" % (BOLD + ORANGE, RESET))
        key = getkey([o[0] for o in opts] + [p[0] for p in pages])
        if key == "b":
            return 0
        if key == "n":
            i += 1
        elif key == "p":
            i -= 1
        else:
            i = int(key) - 1


# ═════════════════════════════════════════════════════════════════════════════
#  MAIN MENU
# ═════════════════════════════════════════════════════════════════════════════
def rejoin(cfg):
    """The hub was set up again (new group key): join once more with the PIN."""
    clear()
    header("%sJoin your group again%s" % (BOLD, RESET))
    note("The hub PC was set up again, so this PC needs the group PIN once more.")
    if not confirm("Join again now?"):
        return
    hubs = [h for h in mm.discover_hubs()]
    hub = next((h for h in hubs if h["name"] == cfg["GROUP_NAME"]), hubs[0] if hubs else None)
    if wizard_join(cfg.get("LAPTOP") == "1", hub):
        ok_line("Done! This PC picks up the new key within 15 seconds.")
        time.sleep(2)


_UPDATE_INFO = {}


def latest_release(data=None):
    """Newest version we know of: GitHub (cached, quick) or what the group heard."""
    if "info" not in _UPDATE_INFO:
        _UPDATE_INFO["info"] = mm.check_update(max_age=6 * 3600, timeout=2) or {}
    info = dict(_UPDATE_INFO["info"])
    group_latest = (data or {}).get("latest")
    if group_latest and mm.newer(group_latest, info.get("version") or "0"):
        info = {"version": group_latest, "notes": []}
    info["newer"] = bool(info.get("version")) and mm.newer(info["version"], mm.VERSION)
    return info


def restart_ui():
    """Reload the menu with the new code after an update."""
    cursor(True)
    os.execv(sys.executable, [sys.executable] + sys.argv)


def update_screen(cfg):
    clear()
    header("%sUpdate MONMINE%s" % (BOLD, RESET))
    _UPDATE_INFO.pop("info", None)
    print("  %sChecking for updates…%s" % (DIM, RESET), end="\r", flush=True)
    data, _ = fetch(cfg, timeout=3)
    info = latest_release(data)
    print(" " * 40, end="\r")
    nodes = [n for n in (data or {}).get("nodes", []) if n.get("online")]
    behind = [n for n in nodes if info.get("version") and mm.newer(info["version"], n.get("version") or "0")]
    if not info.get("version"):
        bad_line("Couldn't reach GitHub to check for updates (no internet?).")
        pause()
        return
    if not info["newer"] and not behind:
        ok_line("You have the latest version: MONMINE %s" % mm.VERSION)
        pause()
        return
    print("  %s✨ MONMINE %s is available%s (this PC has %s)\n" % (GREEN + BOLD, info["version"], RESET, mm.VERSION))
    for line in info.get("notes", []):
        print("    • %s" % line)
    if nodes:
        print()
        for n in nodes:
            old = mm.newer(info["version"], n.get("version") or "0")
            print("    %s%-16s%s v%s %s" % (BOLD, n["name"], RESET, n.get("version") or "?",
                                         (GOLD + "→ needs the update" if old else GREEN + "✓ up to date") + RESET))
    print()
    opts = []
    if data and cfg["ROLE"] == "hub":
        opts.append(("a", "Update all PCs", "recommended: every PC updates itself and keeps mining"))
    if info["newer"]:
        opts.append(("t", "Update only this PC", ""))
    opts.append(("b", "Not now", ""))
    k = choose(opts)
    if k == "a":
        try:
            r = mm.hub_call(cfg, "/api/control", {"update": True}, timeout=15)
        except Exception as e:
            bad_line("The hub didn't answer: %s" % e)
            pause()
            return
        ok_line(r.get("message", "Updating…"))
        target = r.get("version") or info["version"]
        print("  %sWaiting for the PCs (usually under 2 minutes; mining pauses briefly)…%s" % (DIM, RESET))
        end = time.time() + 300
        while time.time() < end:
            time.sleep(5)
            d, _ = fetch(cfg, timeout=3)
            if not d:
                continue  # the hub itself is restarting
            pending = [n["name"] for n in d["nodes"] if n.get("online") and mm.newer(target, n.get("version") or "0")]
            print("\r    %s%s%s" % (DIM, ("still updating: " + ", ".join(pending)) if pending else "", RESET) + " " * 20,
                  end="", flush=True)
            if not pending and not mm.newer(target, d.get("version") or "0"):
                print()
                ok_line("Every PC runs MONMINE %s now. Happy digging!" % target)
                break
        else:
            print()
            note("Some PCs are still updating (or are switched off); they finish by themselves.")
        pause()
        restart_ui()
    elif k == "t":
        if run_bin("update") == 0:
            ok_line("This PC runs the new version.")
            pause()
            restart_ui()
        pause()


def power_save(cfg, on):
    """Save electricity on/off for all PCs."""
    if cfg["ROLE"] != "hub":
        return follows_hub(cfg, ["power"])
    try:
        r = mm.hub_call(cfg, "/api/control", {"efficient": "1" if on else "0"})
    except Exception as e:
        bad_line("The hub didn't answer: %s" % e)
        return 1
    if r.get("error"):
        bad_line(r["error"])
        return 1
    if on:
        ok_line("Save electricity is on: each PC uses its most efficient thread count (from its benchmark).")
        note("It can mine a little slower. PCs that haven't been benchmarked yet stay as they are.")
    else:
        ok_line("Save electricity is off: every PC mines for the most XMR.")
    return 0


def power_cli(cfg, args):
    """monmine power [save on|off]"""
    if cfg["ROLE"] != "hub" and args:
        return follows_hub(cfg, args)
    if len(args) >= 2 and args[0] == "save" and args[1] in ("on", "off"):
        return power_save(cfg, args[1] == "on")
    if args:
        print("Use: monmine power   or   monmine power save on|off")
        return 1
    return power_screen(cfg) or 0


def mode_hint(data, me):
    if me and me.get("mode_now"):
        return "this PC: " + mm.mode_label(me.get("mode") or "", me.get("mode_now"))
    return "Full speed, Balanced, Eco or Night"


def power_hint(data):
    pw = (data or {}).get("power") or {}
    if not pw.get("power_w"):
        return "power use and cost"
    txt = "%s W · %.2f kWh/day" % (fmt_w(pw["power_w"]), pw.get("kwh_day") or 0)
    if pw.get("cost_day") is not None:
        txt += " · %s/day" % mm.fmt_money(pw["cost_day"], pw.get("currency"))
    else:
        txt += " · set your price"
    return txt


def cli_target(cfg, words):
    """Hub CLI: which PC a setting is for. No words = this PC, 'all' = every PC (the
    group's setting), otherwise a PC's name. Returns (node id or None for all, label),
    or (False, error)."""
    if not words:
        return mm.read_conf_file(mm.LOCAL_CONF).get("NODE_ID"), "This PC"
    name = " ".join(words)
    if name.lower() in ("all", "every", "group", "everyone"):
        return None, "All PCs"
    data, err = fetch(cfg, timeout=4)
    if not data:
        return False, "The hub didn't answer: %s" % err
    nodes = data["nodes"]
    hit = [n for n in nodes if n["name"].lower() == name.lower()] or \
          [n for n in nodes if n["name"].lower().startswith(name.lower())]
    if len(hit) != 1:
        return False, "No single PC called '%s'. PCs: %s, or: all" % (name, ", ".join(n["name"] for n in nodes))
    return hit[0]["id"], hit[0]["name"]


def mode_cli(cfg, args):
    """monmine mode [full|balanced|eco|night|always|auto] [PC name|all] (hub)."""
    if cfg["ROLE"] != "hub" and args:
        return follows_hub(cfg, args)
    if not args:
        return mode_screen(cfg) or 0
    want = args[0].lower()
    want = {"auto": "", "group": "", "max": "full", "quiet": "eco", "on": "always", "nonstop": "always",
            "always-on": "always"}.get(want, want)
    if want not in mm.MODES and want not in ("", "always"):
        print("Modes: full, balanced, eco, night, always (full speed, never sleeps) or auto = same as the group")
        print("Add a PC's name, or 'all':  monmine mode eco HP-Laptop")
        return 1
    nid, who = cli_target(cfg, args[1:])
    if nid is False:
        print(who)
        return 1
    try:
        r = mm.hub_call(cfg, "/api/control", {"mode": want, "node": nid} if nid else {"mode": want})
    except Exception as e:
        print("The hub didn't answer: %s" % e)
        return 1
    if r.get("error"):
        print(r["error"])
        return 1
    if want == "always":
        print("%s: full speed until switched off (within ~15 seconds)." % who)
    elif nid:
        print("%s: %s mode (within ~15 seconds)." % (who, mm.MODES[want][0] if want else "the group's"))
    else:
        print("All PCs: %s mode (within ~15 seconds)." % (mm.MODES[want][0] if want else "automatic"))
    return 0


def menu():
    asked_rejoin = False
    while True:
        cfg = mm.load()
        data, err = fetch(cfg)
        if err and "doesn't recognise" in err and cfg["ROLE"] == "member" and TTY and not asked_rejoin:
            asked_rejoin = True
            rejoin(cfg)
            continue
        local_id = mm.read_conf_file(mm.LOCAL_CONF).get("NODE_ID")
        me = next((n for n in data["nodes"] if n["id"] == local_id), None) if data else local_snapshot(cfg)
        clear()
        width, height = term_size()
        for l in logo_lines():
            print(" " + l)
        if data:
            line = "%s%s%s · %s · %s" % (BOLD, data["group"], RESET, mm.fmt_hr(data["total"][1] or data["total"][0]),
                                        (GREEN + "digging" if data["mining"] else GOLD + "paused") + RESET)
            if data.get("xmr_day"):
                line += " · est. %s/day" % mm.fmt_xmr(data["xmr_day"])
        elif mining_here():
            line = "%s%s%s · %shub is off · this PC keeps mining (last settings)%s" % (
                BOLD, cfg["GROUP_NAME"], RESET, GOLD, RESET)
        else:
            line = "%s%s%s · %shub unreachable%s %s(press C to find out why)%s" % (
                BOLD, cfg["GROUP_NAME"], RESET, RED, RESET, DIM, RESET)
        print("  " + line)
        upd = latest_release(data)
        if upd.get("newer"):
            print("  %s✨ MONMINE %s is available%s (you have %s) %s— press U to update%s" % (
                GREEN + BOLD, upd["version"], RESET, mm.VERSION, DIM, RESET))
        if data and pixels_ok() and height >= 40:
            sc = Scene()
            for l in pixel.scene(sc.miners(data), 0, width - 2, mining=data["mining"]):
                print(center(l, width))
        else:
            print()
        if me and me.get("battery"):
            here = "%s🔋 resting on battery (plug in to mine)%s" % (GOLD, RESET)
        elif me and me["mining"]:
            here = "%sdigging%s" % (GREEN, RESET)
        elif me and me["online"]:
            here = "%s%s%s" % (GOLD, me["status"], RESET)
        else:
            here = "%snot running%s" % (RED, RESET)
        role = "hub" if cfg["ROLE"] == "hub" else "member"
        print("  This PC: %s%s%s (%s%s) — %s\n" % (BOLD, cfg["WORKER_NAME"], RESET, role,
                                                 ", laptop" if cfg.get("LAPTOP") == "1" else "", here))
        group_on = bool(data and data["mining"])
        is_hub = cfg["ROLE"] == "hub"
        if not is_hub and me and me.get("mode_now"):
            print("  %sMode: %s · Stay awake: %s · set on the hub%s\n" % (
                DIM, mm.mode_label(me.get("mode") or "", me.get("mode_now")), awake_hint(data, me).replace("this PC: ", ""),
                RESET))
        opts = [
            ("d", "Live dashboard", "watch every PC dig"),
            ("a", "Add another PC", "show the PIN" if is_hub else ""),
        ] + ([("g", "Stop mining on all PCs" if group_on else "Start mining on all PCs", "")] if is_hub else []) + [
            ("s", "Stop this PC" if me and me["online"] else "Start this PC", ""),
            ("w", "Wallet & pool", "where your earnings go" if cfg["WALLET"] or not is_hub
             else ORANGE + "connect your wallet to start mining!" + RESET),
        ] + ([("p", "Each PC", "mode, stay awake, pause… for one PC"),
              ("m", "Mining mode", mode_hint(data, me))] if is_hub else []) + [
            ("e", "Electricity", power_hint(data) if is_hub else "see what your PCs use"),
        ] + ([("z", "Stay awake", awake_hint(data, me))] if is_hub else []) + [
            ("c", "Check everything", "finds and explains connection or pool problems"),
            ("l", "Logs", ""),
            ("x", "Settings", "PIN, tune, update, remove" if is_hub else "tune, update, remove"),
            ("h", "Help & guide", "step by step: wallet, adding PCs, phone, problems"),
        ] + ([("u", "Update MONMINE", "version %s is ready" % upd["version"])] if upd.get("newer") else []) + [
            ("q", "Quit", "mining continues in the background"),
        ]
        k = choose(opts)
        if k == "q":
            clear()
            return 0
        if k == "d":
            dashboard(cfg)
        elif k == "a":
            show_code(cfg)
            pause()
        elif k == "g":
            group_control(cfg, not group_on)
            time.sleep(1.5)
        elif k == "s":
            run_bin("stop" if me and me["online"] else "start")
            time.sleep(1.5)
        elif k == "w":
            change_wallet(cfg)
        elif k == "p":
            pcs_screen(cfg)
        elif k == "m":
            mode_screen(cfg)
        elif k == "e":
            power_screen(cfg)
        elif k == "z":
            awake_screen(cfg)
        elif k == "u":
            update_screen(cfg)
        elif k == "c":
            import doctor
            doctor.run()
            pause()
        elif k == "l":
            try:
                run_bin("logs")
            except KeyboardInterrupt:
                pass
        elif k == "x":
            settings_menu(cfg)
        elif k == "h":
            guide_screen(cfg)


def remove_screen():
    """`monmine remove`: delete MONMINE completely from this PC, after a typed confirmation."""
    cfg = mm.load()
    if TTY:
        clear()
    header("%sRemove MONMINE from this PC%s" % (BOLD, RESET))
    print("  This deletes %severything%s MONMINE put on %s%s%s:" % (BOLD, RESET, BOLD, cfg.get("WORKER_NAME") or "this PC", RESET))
    print("    • stops mining and removes the background service")
    print("    • removes the 'monmine' command and the hub's firewall rules")
    print("    • sets the power settings back to normal (the PC can sleep again)")
    print("    • deletes the folder %s%s%s: settings, the miner, logs" % (BOLD, mm.HOME, RESET))
    print()
    print("  %sYour Monero is not affected:%s it's in your wallet, or at the pool for your address." % (GREEN, RESET))
    if cfg.get("ROLE") == "hub":
        print("  %sThis PC is the hub.%s The other PCs keep mining to your wallet, but nothing can manage" % (GOLD + BOLD, RESET))
        print("  them until you run %smonmine setup%s on another PC and join them to it." % (BOLD, RESET))
    print()
    ans = ask("Type DELETE to remove MONMINE completely (anything else cancels)")
    if ans.strip() != "DELETE":
        note("Cancelled. Nothing was removed.")
        return "cancelled"
    if cfg.get("ROLE") != "hub" and mm.configured():
        nid = mm.read_conf_file(mm.LOCAL_CONF).get("NODE_ID")
        if nid:
            try:  # so the PC disappears from the dashboard instead of showing "offline"
                mm.hub_call(cfg, "/api/control", {"forget": nid}, timeout=4)
                ok_line("Removed this PC from the group's dashboard")
            except Exception:
                pass
    cursor(True)
    return run_bin("remove", "--confirmed")


def update_first():
    """`monmine` starts by checking for a new version, and installs it before opening."""
    if not TTY or os.environ.get("MONMINE_JUST_UPDATED") or os.environ.get("MONMINE_NO_UPDATE"):
        return
    print("  %sChecking for updates…%s" % (DIM, RESET), end="\r", flush=True)
    info = mm.check_update(max_age=0, timeout=4)
    print(" " * 40, end="\r", flush=True)
    if not info or not info.get("newer"):
        return
    print("  %s✨ MONMINE %s is available%s (you have %s). Updating first…\n" % (GREEN + BOLD, info["version"], RESET, mm.VERSION))
    for line in info.get("notes", []):
        print("    • %s" % line)
    print()
    if mm.configured():
        rc = run_bin("update")  # files, miner and the background service
    else:
        rc = subprocess.call([sys.executable, os.path.join(mm.HOME, "lib", "update.py")])
    if rc != 0:
        bad_line("The update didn't work; opening this version. Try again later from the menu (U).")
        time.sleep(2)
        return
    os.environ["MONMINE_JUST_UPDATED"] = "1"
    restart_ui()


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else ""
    try:
        if cmd in ("", "setup", "dashboard"):
            update_first()
        if cmd == "demo":
            return dashboard(mm.load(), demo_source=Demo())
        if cmd == "doctor":
            import doctor
            return doctor.run()
        if cmd in ("guide", "howto"):
            return guide_screen(mm.load(), args[1] if len(args) > 1 else None)
        if cmd in ("remove", "delete"):
            rc = remove_screen()
            return 0 if rc == "cancelled" else rc
        if cmd == "setup" or (not mm.configured() and cmd in ("", "dashboard", "code", "wallet")):
            if not TTY and cmd != "setup":
                print("MONMINE is not set up yet. Run 'monmine' in a terminal.")
                return 1
            wizard()
            if cmd == "setup":
                return 0
            return menu() if mm.configured() else 1
        if not mm.configured():
            print("MONMINE is not set up yet. Run: monmine")
            return 1
        cfg = mm.load()
        if cmd == "":
            return menu()
        if cmd == "dashboard":
            return dashboard(cfg)
        if cmd == "status":
            return status(cfg)
        if cmd == "code":
            show_code(cfg, title=TTY)
            return 0
        if cmd == "wallet":
            return change_wallet(cfg)
        if cmd == "mode":
            return mode_cli(cfg, args[1:])
        if cmd in ("power", "electricity"):
            return power_cli(cfg, args[1:])
        if cmd in ("awake", "sleep"):
            return awake_cli(cfg, args[1:])
        if cmd in ("autostart", "boot"):
            return autostart_cli(cfg, args[1:])
        if cmd == "group" and len(args) > 1 and args[1] in ("start", "stop"):
            return group_control(cfg, args[1] == "start")
        print("unknown command; see: monmine help")
        return 1
    except KeyboardInterrupt:
        cursor(True)
        print()
        return 130


if __name__ == "__main__":
    sys.exit(main() or 0)
