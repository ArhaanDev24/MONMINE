#!/usr/bin/env python3
"""MONMINE terminal interface: setup wizard, main menu and live dashboard.

  monmine              menu (or the setup wizard on first run)
  monmine setup        setup wizard
  monmine dashboard    live dashboard
  monmine status       one-shot status
  monmine code         show the group code
  monmine wallet       change the group wallet / pool (hub)
  monmine group start|stop
"""
import os
import re
import select
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import art  # noqa: E402
import mm   # noqa: E402

BIN = os.path.join(mm.HOME, "bin", "monmine")
PS1 = os.path.join(mm.HOME, "windows", "monmine.ps1")
TTY = sys.stdin.isatty() and sys.stdout.isatty()
if mm.IS_WINDOWS:
    os.system("")  # turns on ANSI colors in the Windows console
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

# ── terminal helpers ─────────────────────────────────────────────────────────
if sys.stdout.isatty() and os.environ.get("NO_COLOR") is None:
    ORANGE, GOLD, GREEN, RED, BLUE = "\033[38;5;208m", "\033[38;5;179m", "\033[38;5;77m", "\033[38;5;203m", "\033[38;5;75m"
    DIM, BOLD, REV, RESET = "\033[2m", "\033[1m", "\033[7m", "\033[0m"
else:
    ORANGE = GOLD = GREEN = RED = BLUE = DIM = BOLD = REV = RESET = ""
ANSI = re.compile(r"\033\[[0-9;?]*[A-Za-z]")


def vlen(s):
    return len(ANSI.sub("", s))


def cut(s, width):
    """Truncate a string with ANSI codes to a visible width."""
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


def term_size():
    s = shutil.get_terminal_size((100, 30))
    return s.columns, s.lines


def clear():
    if TTY:
        sys.stdout.write("\033[H\033[2J\033[3J")
        sys.stdout.flush()


def cursor(show):
    if TTY:
        sys.stdout.write("\033[?25h" if show else "\033[?25l")
        sys.stdout.flush()


class RawInput:
    """Single-key input without Enter (Unix terminals)."""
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


def getkey(valid=None):
    with RawInput() as r:
        while True:
            k = r.key()
            if k is None:
                continue
            k = k.lower()
            if valid is None or k in valid:
                return k


def ask(label, default="", check=None, secret_hint=""):
    """Line input with an optional default and validator(value) -> (ok, message)."""
    while True:
        d = " %s[%s]%s" % (DIM, default, RESET) if default else ""
        try:
            v = input("  %s?%s %s%s%s: " % (ORANGE, RESET, BOLD, label, RESET) + d + " ").strip()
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
        print("    %s%s[%s]%s %s%s%s" % (BOLD, ORANGE, key.upper(), RESET, BOLD, label, RESET))
        if desc:
            print("        %s%s%s" % (DIM, desc, RESET))
    print("\n  %s%s ›%s " % (DIM, prompt, RESET), end="", flush=True)
    k = getkey([o[0] for o in options])
    print(k.upper())
    return k


def header(subtitle="", frame=0, mining=True):
    """Miner art on the left, logo + subtitle on the right."""
    clear()
    width, _ = term_size()
    left = art.frame(frame, mining)
    right = [""] * 3 + ["%s%s%s%s" % (ORANGE, BOLD, l, RESET) for l in art.LOGO_LINES]
    right += ["", "%s  Monero mining for every PC you own%s" % (DIM, RESET)]
    if subtitle:
        right += ["", "  " + subtitle]
    rows = []
    for i in range(max(len(left), len(right))):
        l = left[i] if i < len(left) else " " * art.ART_WIDTH
        r = right[i] if i < len(right) else ""
        rows.append(cut(color_art(l) + "  " + r, width - 1))
    if width < art.ART_WIDTH + 44:  # narrow terminal: logo only
        rows = ["%s%s%s%s" % (ORANGE, BOLD, l, RESET) for l in art.LOGO_LINES] + ([subtitle] if subtitle else [])
    print("\n".join(rows))
    print()


def color_art(line):
    """Potato in gold, chips in orange, the miner in the default color."""
    out = ""
    for i, ch in enumerate(line):
        if ch in "~" or (ch in ".-'()o" and i >= 13):
            out += GOLD + ch + RESET
        elif ch in "*+" or ch == "X" or ch == "M" or ch == "R" or ch == "!":
            out += ORANGE + BOLD + ch + RESET
        else:
            out += ch
    return out


def section(title):
    print("\n  %s%s%s%s" % (BOLD, BLUE, title, RESET))
    print("  %s%s%s" % (DIM, "─" * min(60, vlen(title) + 30), RESET))


def run_bin(*args):
    """Run bin/monmine with the terminal attached (sudo prompts work)."""
    if mm.IS_WINDOWS:
        return subprocess.call(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", PS1] + list(args))
    return subprocess.call([BIN] + list(args))


def pause():
    print("\n  %sPress any key…%s" % (DIM, RESET), end="", flush=True)
    getkey()


# ── setup wizard ─────────────────────────────────────────────────────────────
def system_check():
    import platform
    section("1. Checking this computer")
    cfg = mm.load()
    machine = platform.machine()
    ok64 = machine in ("x86_64", "AMD64", "amd64", "arm64", "aarch64")
    ram = mm.ram_mb()
    print("    %-10s %s" % ("System", "%s %s" % (platform.system(), machine)))
    print("    %-10s %s" % ("CPU", mm.cpu_name()))
    print("    %-10s %s" % ("Cores", os.cpu_count()))
    print("    %-10s %.1f GB" % ("Memory", ram / 1024.0))
    if not ok64:
        bad_line("Monero mining needs a 64-bit CPU and operating system. This PC can't mine.")
        sys.exit(1)
    if mm.rx_mode(cfg) == "fast":
        ok_line("Ready for full-speed mining (RandomX fast mode)")
    else:
        note("Less than 3.5 GB of RAM: MONMINE will use light mode (about half speed). That's fine!")


def wallet_check(v):
    return mm.check_address(v)


def ask_wallet(default=""):
    print("""
    Your earnings are paid to a Monero wallet. Paste its %saddress%s (starts with 4 or 8).
    %sNo wallet yet? Install one, create a wallet, and copy the "Receive" address:
      • Phone:   Cake Wallet  or  Monerujo (Android)
      • Desktop: Feather Wallet (featherwallet.org)  or  Monero GUI (getmonero.org)
    Never use an exchange deposit address: exchanges may not credit mining payouts.%s
""" % (BOLD, RESET, DIM, RESET))
    return ask("Monero wallet address", default, wallet_check)


def ask_pool(cfg):
    section("Mining pool")
    note("A pool combines your PCs' work with other miners so you get paid regularly.")
    opts = []
    for i, (name, url, tls, desc) in enumerate(mm.POOLS):
        opts.append((str(i + 1), name + (" (recommended)" if i == 0 else ""), desc))
    opts.append(("c", "Custom pool / my own P2Pool", "enter host:port"))
    k = choose(opts)
    if k == "c":
        url = ask("Pool address (host:port)", check=lambda v: (bool(re.match(r"^[A-Za-z0-9.-]+:\d{2,5}$", v)),
                                                              "looks good" if re.match(r"^[A-Za-z0-9.-]+:\d{2,5}$", v)
                                                              else "use the form host:port"))
        tls = "true" if confirm("Does this pool use TLS/SSL?", default=False) else "false"
        return {"POOL_URL": url, "POOL_TLS": tls, "BACKUP_POOL_URL": "", "BACKUP_POOL_TLS": "true"}
    name, url, tls, _ = mm.POOLS[int(k) - 1]
    backup = [p for p in mm.POOLS if p[1] != url][0]
    note("Backup pool if %s is down: %s (same wallet)" % (name, backup[0]))
    return {"POOL_URL": url, "POOL_TLS": tls, "BACKUP_POOL_URL": backup[1], "BACKUP_POOL_TLS": backup[2]}


def worker_check(v):
    ok = bool(re.match(r"^[A-Za-z0-9_.-]{1,40}$", v))
    return ok, ("this PC will show up as “%s”" % v) if ok else "use letters, numbers, - _ . (max 40)"


def write_local(cfg, worker):
    local = mm.read_conf_file(mm.LOCAL_CONF)
    values = {"WORKER_NAME": worker}
    if not local.get("NODE_ID"):
        values["NODE_ID"] = mm.new_token(16)
    if not local.get("API_TOKEN"):
        values["API_TOKEN"] = mm.new_token(24)
    mm.save_values(mm.LOCAL_CONF, values)


def wizard_new():
    cfg = mm.load()
    section("2. Your Monero wallet")
    wallet = ask_wallet(cfg["WALLET"] if cfg["ROLE"] == "hub" else "")
    pool = ask_pool(cfg)
    section("3. Name things")
    group = ask("Group name", cfg["GROUP_NAME"] or "Home miners",
                lambda v: (bool(re.match(r"^[A-Za-z0-9 _.'-]{1,40}$", v)), "ok" if re.match(r"^[A-Za-z0-9 _.'-]{1,40}$", v)
                           else "letters, numbers and spaces, max 40"))
    worker = ask("Name for this PC", cfg["WORKER_NAME"], worker_check)
    section("4. Developer fee")
    note("XMRig, the mining engine, is free software. By default 100% of the rewards go to you.")
    donate = "1" if confirm("Donate 1% of hashrate to the XMRig developers?", default=False) else "0"

    code = cfg["GROUP_CODE"] if cfg["ROLE"] == "hub" and cfg["GROUP_CODE"] else mm.new_group_code()
    section("Summary")
    print("    Wallet   %s%s%s" % (BOLD, wallet[:12] + "…" + wallet[-12:], RESET))
    print("    Pool     %s" % pool["POOL_URL"])
    print("    Group    %s  (this PC is the hub other PCs connect to)" % group)
    print("    This PC  %s" % worker)
    print()
    if not confirm("Start mining with these settings?"):
        return False
    values = {"ROLE": "hub", "GROUP_NAME": group, "GROUP_CODE": code, "HUB_ADDRS": mm.hub_addresses(),
              "HUB_PORT": cfg["HUB_PORT"] or "8080", "WALLET": wallet, "DONATE_LEVEL": donate}
    values.update(pool)
    mm.save_values(mm.CONF, values)
    write_local(cfg, worker)
    return True


def wizard_join():
    cfg = mm.load()
    section("2. Find your group's hub")
    print("    %sLooking for MONMINE on your network…%s" % (DIM, RESET), end="", flush=True)
    hubs = mm.discover_hubs()
    print("\r" + " " * 60 + "\r", end="")
    addr = port = None
    if hubs:
        opts = []
        for i, h in enumerate(hubs[:8]):
            opts.append((str(i + 1), "%s" % h["name"], "hub %s at %s:%s" % (h["host"], h["addr"], h["port"])))
        opts.append(("m", "Enter the hub address myself", ""))
        k = choose(opts, "Which group")
        if k != "m":
            h = hubs[int(k) - 1]
            addr, port = h["addr"], h["port"]
            if h["host"]:
                addr += " " + h["host"] + ".local"
    else:
        note("No hub found automatically (some routers block discovery). Enter it by hand:")
        note("It's shown on the hub PC under “Add another PC”.")
    if not addr:
        addr = ask("Hub address (IP or name, e.g. 192.168.1.20)", cfg["HUB_ADDRS"].split()[0] if cfg["HUB_ADDRS"] else "")
        port = ask("Hub port", cfg["HUB_PORT"] or "8080")
    section("3. Group code")
    note("Find it on the hub PC: run monmine → “Add another PC”.")
    while True:
        code = mm.normalize_code(ask("Group code (XXXX-XXXX-XXXX)"))
        trial = dict(cfg, ROLE="member", HUB_ADDRS=addr, HUB_PORT=str(port), GROUP_CODE=code)
        try:
            hello = mm.hub_call(trial, "/api/hello")
            break
        except PermissionError:
            bad_line("That code is wrong. Check it on the hub PC and try again.")
        except ConnectionError as e:
            bad_line("Can't reach the hub: %s" % e)
            note("Is the hub PC on and MONMINE running? Same network?")
            if not confirm("Try again?"):
                return False
    ok_line("Connected to “%s” (wallet %s, %s)" % (hello["group"], hello["wallet"], hello["pool"]))
    section("4. This PC")
    worker = ask("Name for this PC", cfg["WORKER_NAME"], worker_check)
    if not confirm("Join “%s” and start mining?" % hello["group"]):
        return False
    mm.save_values(mm.CONF, {"ROLE": "member", "GROUP_NAME": hello["group"], "GROUP_CODE": code,
                             "HUB_ADDRS": addr, "HUB_PORT": str(port), "WALLET": ""})
    write_local(cfg, worker)
    return True


def wizard():
    header("%sSetup%s" % (BOLD, RESET))
    if not os.path.exists(mm.CONF):
        shutil.copy(os.path.join(mm.HOME, "monmine.conf.example"), mm.CONF)
        os.chmod(mm.CONF, 0o600)
    system_check()
    section("How should this PC mine?")
    k = choose([
        ("1", "Start a new mining group", "First PC: enter your wallet. This PC becomes the hub the others join."),
        ("2", "Join my existing group", "You already set up MONMINE on another PC: just enter its group code."),
        ("q", "Quit", ""),
    ])
    if k == "q":
        return False
    done = wizard_new() if k == "1" else wizard_join()
    if not done:
        print("\n  Nothing was changed.")
        return False
    section("Installing")
    if run_bin("install") != 0:
        bad_line("Installation failed (see the messages above). Fix it and run: monmine setup")
        sys.exit(1)
    finished()
    return True


def finished():
    cfg = mm.load()
    header("%s%sYou're mining!%s" % (GREEN, BOLD, RESET), frame=2)
    print("  This PC mines in the background, starts by itself after a reboot, and")
    print("  never sleeps. Type %smonmine%s any time to see the dashboard." % (BOLD, RESET))
    if cfg["ROLE"] == "hub":
        show_code(cfg, title=False)
    pause()


def show_code(cfg, title=True):
    if title:
        header("%sAdd another PC%s" % (BOLD, RESET))
    ip = cfg["HUB_ADDRS"].split()[0] if cfg["HUB_ADDRS"] else mm.lan_ip()
    if cfg["ROLE"] == "hub":
        ip = mm.lan_ip()
    print()
    box = ["GROUP CODE", "", "  %s  " % cfg["GROUP_CODE"], ""]
    w = 34
    print("    %s╭%s╮%s" % (ORANGE, "─" * w, RESET))
    for i, line in enumerate(box):
        style = BOLD + ORANGE if i == 2 else DIM
        print("    %s│%s%s%s%s%s│%s" % (ORANGE, RESET, style, line.center(w), RESET, ORANGE, RESET))
    print("    %s╰%s╯%s" % (ORANGE, "─" * w, RESET))
    print("""
  %sOn each other PC%s (same network):
    %sMac / Linux:%s  git clone https://github.com/ArhaanDev24/MONMINE && cd MONMINE && ./monmine
    %sWindows:%s      download MONMINE (Code → Download ZIP), unzip, double-click %smonmine.cmd%s
  Choose “Join my existing group” and type the code above.
  If it isn't found automatically, the hub address is %s%s%s port %s.

  %sWeb dashboard:%s http://%s:%s  (sign in with the group code)
""" % (BOLD, RESET, BOLD, RESET, BOLD, RESET, BOLD, RESET, BOLD, ip, RESET, cfg["HUB_PORT"],
       BOLD, RESET, ip, cfg["HUB_PORT"]))


# ── live dashboard ───────────────────────────────────────────────────────────
def fetch(cfg):
    try:
        return mm.hub_call(cfg, "/api/stats", timeout=4), None
    except PermissionError:
        return None, "the hub rejected this PC's group code — run: monmine setup"
    except Exception as e:
        return None, str(e)


def bar(value, maximum, width):
    if maximum <= 0:
        return DIM + "·" * width + RESET
    n = int(round(width * min(1.0, value / maximum)))
    return ORANGE + "█" * n + RESET + DIM + "·" * (width - n) + RESET


def render_dashboard(cfg, data, err, frame, notice=""):
    width, height = term_size()
    mining = bool(data and data["mining"])
    sub = ""
    if data:
        sub = "%s%s%s  ·  %s" % (BOLD, data["group"], RESET,
                                 (GREEN + "● mining" if mining else GOLD + "● paused") + RESET)
    header(sub, frame=frame, mining=mining or not data)
    out = []
    if err:
        out.append("  %s✘ Can't reach the hub:%s %s" % (RED, RESET, err))
        out.append("  %sThis PC keeps mining with its last settings. Is the hub PC on?%s" % (DIM, RESET))
    if data:
        t = data["total"]
        bal = data.get("balance")
        cards = [
            ("HASHRATE", mm.fmt_hr(t[1] or t[0])),
            ("PCS ONLINE", "%d / %d" % (data["online"], len(data["nodes"]))),
            ("SHARES", str(sum(n.get("shares_good") or 0 for n in data["nodes"]))),
            ("PENDING", ("%.6f XMR" % bal["pending_xmr"]) if bal else "n/a"),
        ]
        out.append("  " + "   ".join("%s%-12s%s" % (DIM, c[0], RESET) for c in cards))
        out.append("  " + "   ".join("%s%s%-12s%s" % (BOLD, ORANGE, c[1], RESET) for c in cards))
        out.append("  %swallet %s  ·  pool %s%s" % (DIM, data["wallet"], data["pool"], RESET))
        out.append("")
        out.append("  %s%-18s %-6s %11s %11s %9s  %-10s %s%s" % (DIM, "PC", "OS", "NOW", "15 MIN", "SHARES", "UPTIME", "STATUS", RESET))
        mx = max([n["hashrate"][1] or n["hashrate"][0] for n in data["nodes"]] + [1])
        for n in data["nodes"]:
            dot = (GREEN + "●" if n["mining"] else GOLD + "●" if n["online"] else RED + "●") + RESET
            hr_now = n["hashrate"][0] or n["hashrate"][1]
            out.append("  %s %-16s %-6s %11s %11s %9s  %-10s %s" % (
                dot, (n["name"] or "?")[:16], (n["os"] or "")[:6], mm.fmt_hr(hr_now), mm.fmt_hr(n["hashrate"][2]),
                "%d/%d" % (n.get("shares_good") or 0, n.get("shares_total") or 0),
                mm.fmt_uptime(n["uptime"]) if n["online"] else "–", DIM + (n["status"] or "")[:40] + RESET))
            out.append("    " + bar(n["hashrate"][1] or n["hashrate"][0], mx, 30))
        if not data["nodes"]:
            out.append("  %sNo PCs have checked in yet (give it ~15 seconds).%s" % (DIM, RESET))
    out.append("")
    if notice:
        out.append("  " + notice)
    toggle = "stop all" if mining else "start all"
    out.append("  %s[G]%s %s   %s[A]%s add a PC   %s[R]%s refresh   %s[Q]%s back" % (
        ORANGE, RESET, toggle, ORANGE, RESET, ORANGE, RESET, ORANGE, RESET))
    used = art.ART_HEIGHT + 2
    for line in out[: max(3, height - used - 1)]:
        print(cut(line, width - 1))
    sys.stdout.flush()


def dashboard(cfg):
    if not TTY:
        return status(cfg)
    cursor(False)
    frame, data, err, last, notice = 0, None, None, 0, ""
    try:
        with RawInput() as r:
            while True:
                if time.time() - last > 4:
                    data, err = fetch(cfg)
                    last = time.time()
                render_dashboard(cfg, data, err, frame, notice)
                frame += 1
                k = r.key(0.45)
                if not k:
                    continue
                k = k.lower()
                if k in ("q", "\033"):
                    return
                if k == "r":
                    last = 0
                if k == "a":
                    cursor(True)
                    show_code(cfg)
                    pause()
                    cursor(False)
                if k == "g" and data:
                    want = not data["mining"]
                    try:
                        mm.hub_call(cfg, "/api/control", {"mining": want})
                        notice = "%sAll PCs will %s within ~15 seconds.%s" % (
                            GREEN, "start mining" if want else "stop mining", RESET)
                    except Exception as e:
                        notice = "%s%s%s" % (RED, e, RESET)
                    last = 0
    finally:
        cursor(True)


def status(cfg):
    data, err = fetch(cfg)
    if err:
        print("hub unreachable: %s" % err)
        return 1
    print("%s — %s — %s across %d/%d PCs" % (data["group"], "mining" if data["mining"] else "PAUSED",
                                            mm.fmt_hr(data["total"][1] or data["total"][0]),
                                            data["online"], len(data["nodes"])))
    for n in data["nodes"]:
        print("  %-20s %-8s %12s  %s" % (n["name"], "online" if n["online"] else "OFFLINE",
                                         mm.fmt_hr(n["hashrate"][1] or n["hashrate"][0]), n["status"]))
    if data.get("balance"):
        print("pending balance: %.6f XMR (paid %.6f)" % (data["balance"]["pending_xmr"], data["balance"]["paid_xmr"]))
    return 0


def group_control(cfg, on):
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
        return
    print("  Current wallet: %s%s%s" % (BOLD, cfg["WALLET"], RESET))
    print("  Current pool:   %s" % cfg["POOL_URL"])
    print("\n  Every PC in the group switches automatically within ~15 seconds.\n")
    k = choose([("w", "Change wallet", ""), ("p", "Change pool", ""), ("b", "Back", "")])
    if k == "w":
        wallet = ask_wallet()
        if confirm("Send all future earnings to this new wallet?"):
            mm.save_values(mm.CONF, {"WALLET": wallet})
            ok_line("Saved.")
    elif k == "p":
        mm.save_values(mm.CONF, ask_pool(cfg))
        ok_line("Saved.")
    if k != "b":
        pause()


# ── main menu ────────────────────────────────────────────────────────────────
def menu():
    while True:
        cfg = mm.load()
        data, err = fetch(cfg)
        me = None
        local_id = mm.read_conf_file(mm.LOCAL_CONF).get("NODE_ID")
        if data:
            me = next((n for n in data["nodes"] if n["id"] == local_id), None)
            line = "%s%s%s · %s · %s" % (BOLD, data["group"], RESET, mm.fmt_hr(data["total"][1] or data["total"][0]),
                                        (GREEN + "mining" if data["mining"] else GOLD + "paused") + RESET)
        else:
            line = "%s%s%s · %shub unreachable%s" % (BOLD, cfg["GROUP_NAME"], RESET, RED, RESET)
        header(line, frame=0, mining=bool(data and data["mining"]))
        here = ("%smining%s" % (GREEN, RESET) if me and me["mining"] else
                "%s%s%s" % (GOLD, me["status"], RESET) if me and me["online"] else "%snot running%s" % (RED, RESET))
        print("  This PC: %s%s%s (%s) — %s\n" % (BOLD, cfg["WORKER_NAME"], RESET, cfg["ROLE"], here))
        opts = [
            ("d", "Live dashboard", ""),
            ("a", "Add another PC", "show the group code"),
            ("g", "Stop mining on all PCs" if data and data["mining"] else "Start mining on all PCs", ""),
            ("s", "Stop this PC" if me and me["online"] else "Start this PC", ""),
            ("w", "Wallet & pool", ""),
            ("t", "Tune for max speed", "benchmark thread counts (~5 min)"),
            ("l", "Logs", ""),
            ("u", "Update MONMINE", ""),
            ("x", "Setup again / uninstall", ""),
            ("q", "Quit", "mining continues in the background"),
        ]
        k = choose(opts)
        if k == "q":
            clear()
            return
        if k == "d":
            dashboard(cfg)
        elif k == "a":
            show_code(cfg)
            pause()
        elif k == "g":
            group_control(cfg, not (data and data["mining"]))
            time.sleep(1.5)
        elif k == "s":
            run_bin("stop" if me and me["online"] else "start")
            time.sleep(1.5)
        elif k == "w":
            change_wallet(cfg)
        elif k == "t":
            run_bin("tune")
            pause()
        elif k == "l":
            try:
                run_bin("logs")
            except KeyboardInterrupt:
                pass
        elif k == "u":
            run_bin("update")
            pause()
        elif k == "x":
            header("%sSetup again / uninstall%s" % (BOLD, RESET))
            kk = choose([("s", "Run setup again", "create or join a different group"),
                         ("u", "Uninstall MONMINE from this PC", "stops mining and removes the service"),
                         ("b", "Back", "")])
            if kk == "s":
                wizard()
            elif kk == "u" and confirm("Really stop mining and uninstall?", default=False):
                run_bin("uninstall")
                return


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else ""
    try:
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
