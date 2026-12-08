"""MONMINE core: config files, Monero address verification, group codes,
LAN discovery, hub HTTP client and XMRig config generation.

Standard library only, Python 3.6+ (old Linux PCs and macOS's python3).
"""
import json
import os
import platform
import re
import secrets
import socket
import subprocess
import urllib.error
import urllib.request

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = os.path.join(HOME, "monmine.conf")
LOCAL_CONF = os.path.join(HOME, "monmine.local.conf")
RUN_DIR = os.path.join(HOME, "run")
LOG_DIR = os.path.join(HOME, "logs")
STATE_FILE = os.path.join(RUN_DIR, "state.json")
HUB_FILE = os.path.join(RUN_DIR, "hub.json")
IS_WINDOWS = os.name == "nt"
XMRIG_BIN = os.path.join(HOME, "build", "bin", "xmrig.exe" if IS_WINDOWS else "xmrig")
XMRIG_CONFIG = os.path.join(RUN_DIR, "config.json")
LOG_FILE = os.path.join(LOG_DIR, "xmrig.log")
def _read_release(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


RELEASE = _read_release(os.path.join(HOME, "version.json"))
VERSION = str(RELEASE.get("version") or "3.1")
# Updates come from the public GitHub repo; HEAD = its default branch, whatever it's called
REPO = os.environ.get("MONMINE_REPO", "ArhaanDev24/MONMINE")
RELEASE_URL = os.environ.get("MONMINE_RELEASE_URL", "https://raw.githubusercontent.com/%s/HEAD/version.json" % REPO)
ARCHIVE_URL = os.environ.get("MONMINE_ARCHIVE_URL", "https://github.com/%s/archive/HEAD.tar.gz" % REPO)
DISCOVERY_PORT = 18089
ATOMIC = 1e12  # piconero per XMR

DEFAULTS = {
    "ROLE": "",                 # hub | member
    "GROUP_NAME": "",
    "GROUP_PIN": "",            # hub: 4-digit PIN new PCs type to join
    "GROUP_SECRET": "",         # long random key every PC uses after joining
    "HUB_ADDRS": "",            # member: "ip hostname.local"
    "HUB_PORT": "8080",
    "WALLET": "",
    "POOL_URL": "pool.supportxmr.com:443",
    "POOL_TLS": "true",
    "BACKUP_POOL_URL": "pool.hashvault.pro:443",
    "BACKUP_POOL_TLS": "true",
    "DONATE_LEVEL": "0",
    "CPU_PRIORITY": "3",
    "THREADS": "auto",          # mining threads at Full speed (set by the benchmark; auto = XMRig decides)
    "THREADS_EFFICIENT": "",    # the most hashes per watt (benchmark); used when "Save electricity" is on
    "RX_MODE": "auto",
    "BUILD_MODE": "auto",
    "WORKER_NAME": "",
    "API_PORT": "18088",
    "API_TOKEN": "",
    "LAPTOP": "",               # 1 = laptop detected
    "LAPTOP_MODE": "cool",      # cool (~half CPU) | full; laptops never mine on battery
    "XMRIG_VERSION": "v6.27.0",
    # set on the hub by "Update all PCs": every PC updates itself to this version
    "UPDATE_TO": "",
    "MODE": "",                 # group mining mode: full | balanced | eco | night ("" = automatic)
    "POWER_PRICE": "",          # electricity price per kWh (group setting), e.g. 8
    "CURRENCY": "USD",          # currency of POWER_PRICE, e.g. INR, USD, EUR
    "AWAKE": "",                # group sleep setting: always | plugged | off ("" = plugged)
    "EFFICIENT": "",            # group "Save electricity": 1 = most hashes per watt instead of most hashes
    "AUTOSTART": "",            # joined PCs start mining when they turn on ("" = yes, 0 = no); the hub has its own
}

# ── mining modes ─────────────────────────────────────────────────────────────
# key: (name, description, % of CPU threads, XMRig priority (None = group's), yield to other apps)
MODES = {
    "full": ("Full speed", "all CPU threads, normal priority (for PCs that only mine)", 100, None, False),
    "balanced": ("Balanced", "about 3/4 of the CPU, low priority: the PC stays smooth to use", 75, 1, True),
    "eco": ("Eco / quiet", "about half the CPU, lowest priority: cool, quiet, less electricity", 50, 0, True),
    "night": ("Night", "Eco from 08:00 to 22:00, Full speed from 22:00 to 08:00", None, None, None),
}
MODE_ORDER = ("full", "balanced", "eco", "night")
NIGHT_START, NIGHT_END = 22, 8


def resolve_mode(cfg, group=None, pc_mode="", hour=None):
    """(chosen mode, mode in effect right now). pc_mode = this PC's own choice on
    the hub; otherwise the group's; otherwise laptops Eco and desktops Full speed."""
    chosen = pc_mode if pc_mode in MODES else (group or {}).get("MODE", "")
    if chosen not in MODES:
        laptop = cfg.get("LAPTOP") == "1"
        chosen = "eco" if laptop and cfg.get("LAPTOP_MODE", "cool") == "cool" else "full"
    now = chosen
    if chosen == "night":
        import time
        h = time.localtime().tm_hour if hour is None else hour
        now = "full" if (h >= NIGHT_START or h < NIGHT_END) else "eco"
    return chosen, now


def mode_label(chosen, now=None):
    name = MODES.get(chosen, MODES["full"])[0]
    if chosen == "night" and now:
        return "%s (%s now)" % (name, MODES[now][0].split(" /")[0].lower())
    return name

# ── stay awake: when a PC may sleep ─────────────────────────────────────────
AWAKE = {
    "always": ("Until switched off", "never sleeps, not even with the lid closed or on battery: "
               "it mines until you shut it down"),
    "plugged": ("While plugged in", "no sleep while charging; on battery it sleeps and rests as usual"),
    "off": ("Normal sleep", "the PC sleeps as usual and mines while it's awake"),
}
AWAKE_ORDER = ("always", "plugged", "off")
BATTERY_FLOOR = 15  # "until switched off" stops mining below this battery %, so the laptop can shut down cleanly


def resolve_awake(group=None, pc_awake=""):
    """This PC's own choice on the hub, otherwise the group's, otherwise 'plugged'."""
    for v in (pc_awake, (group or {}).get("AWAKE", "")):
        if v in AWAKE:
            return v
    return "plugged"


def battery_percent():
    """Battery charge in %, or None if unknown / no battery."""
    try:
        if IS_WINDOWS:
            import ctypes

            class SPS(ctypes.Structure):
                _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                            ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_byte),
                            ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
            st = SPS()
            ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st))
            return None if st.BatteryLifePercent > 100 else int(st.BatteryLifePercent)
        if platform.system() == "Darwin":
            import re
            out = subprocess.check_output(["pmset", "-g", "batt"], stderr=subprocess.DEVNULL).decode()
            m = re.search(r"(\d+)%", out)
            return int(m.group(1)) if m else None
        base = "/sys/class/power_supply"
        for n in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            if n.startswith("BAT"):
                with open(os.path.join(base, n, "capacity")) as f:
                    return int(f.read().strip())
    except Exception:
        pass
    return None


def awake_commands(want, laptop, system=None, was=None):
    """The commands that put this PC's sleep settings in line with `want`
    (run as root / SYSTEM by the background service). Battery and lid settings
    are only put back when leaving "always" (was), so your own stay untouched."""
    undo = was == "always"
    system = system or platform.system()
    if system == "Darwin":
        if want == "always":   # disablesleep also keeps a MacBook awake with the lid closed
            return [["/usr/bin/pmset", "-a", "sleep", "0", "disksleep", "0", "powernap", "0"],
                    ["/usr/bin/pmset", "-a", "disablesleep", "1"]]
        if want == "plugged":
            cmds = [["/usr/bin/pmset", "-a", "disablesleep", "0"]]
            if laptop:
                return cmds + [["/usr/bin/pmset", "-c", "sleep", "0", "disksleep", "0", "powernap", "0"]] + \
                    ([["/usr/bin/pmset", "-b", "sleep", "10"]] if undo else [])
            return cmds + [["/usr/bin/pmset", "-a", "sleep", "0", "disksleep", "0", "powernap", "0"]]
        return [["/usr/bin/pmset", "-a", "disablesleep", "0"],
                ["/usr/bin/pmset", "-c", "sleep", "10"], ["/usr/bin/pmset", "-b", "sleep", "10"]]
    if system == "Windows":
        pc = ["powercfg", "/change"]
        def lid(ac, dc):  # 0 = do nothing, 1 = sleep; dc None = leave the battery setting alone
            out = [["powercfg", "/setacvalueindex", "SCHEME_CURRENT", "SUB_BUTTONS", "LIDACTION", str(ac)]]
            if dc is not None:
                out.append(["powercfg", "/setdcvalueindex", "SCHEME_CURRENT", "SUB_BUTTONS", "LIDACTION", str(dc)])
            return out + [["powercfg", "/setactive", "SCHEME_CURRENT"]]
        if want == "always":
            return [pc + ["standby-timeout-ac", "0"], pc + ["standby-timeout-dc", "0"],
                    pc + ["hibernate-timeout-ac", "0"], pc + ["hibernate-timeout-dc", "0"]] + (lid(0, 0) if laptop else [])
        if want == "plugged":
            return [pc + ["standby-timeout-ac", "0"], pc + ["hibernate-timeout-ac", "0"]] + \
                ([pc + ["standby-timeout-dc", "15"]] if undo else []) + (lid(0, 1 if undo else None) if laptop else [])
        return [pc + ["standby-timeout-ac", "30"], pc + ["standby-timeout-dc", "15"]] + (lid(1, 1) if laptop else [])
    # Linux (systemd)
    targets = ["sleep.target", "suspend.target", "hibernate.target", "hybrid-sleep.target"]
    if want == "always" or (want == "plugged" and not laptop):
        mask = ["systemctl", "mask", "-q"] + targets
    else:
        mask = ["systemctl", "unmask", "-q"] + targets
    return [mask, ["systemctl", "kill", "-s", "HUP", "systemd-logind"]]


LOGIND_CONF = "/etc/systemd/logind.conf.d/90-monmine.conf"


def apply_awake(want, laptop, was=None):
    """Apply the sleep setting. Returns (ok, message). Needs root / SYSTEM."""
    system = platform.system()
    if system == "Linux":
        lines = {"always": "HandleLidSwitch=ignore\nHandleLidSwitchExternalPower=ignore\nHandleLidSwitchDocked=ignore\n",
                 "plugged": "HandleLidSwitchExternalPower=ignore\n" if laptop else ""}.get(want, "")
        try:
            if lines:
                os.makedirs(os.path.dirname(LOGIND_CONF), exist_ok=True)
                with open(LOGIND_CONF, "w") as f:
                    f.write("[Login]\n" + lines)
            elif os.path.exists(LOGIND_CONF):
                os.remove(LOGIND_CONF)
        except OSError as e:
            return False, "can't change the lid setting (%s)" % e
    failed = 0
    for cmd in awake_commands(want, laptop, system, was):
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
                           **({"creationflags": 0x08000000} if IS_WINDOWS else {}))
        except Exception:
            failed += 1
    return failed == 0, AWAKE[want][0]


POOLS = [
    # (name, url, tls, note)
    ("SupportXMR", "pool.supportxmr.com:443", "true", "0.6% fee, very reliable, balance shown in MONMINE"),
    ("HashVault", "pool.hashvault.pro:443", "true", "0.9% fee, large pool"),
    ("Nanopool", "xmr-eu1.nanopool.org:10343", "true", "1% fee, low payout threshold"),
]


# ── KEY="value" config files (shared format with bash and PowerShell) ───────
def read_conf_file(path):
    out = {}
    if not os.path.exists(path):
        return out
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip()
            if " #" in v and not v.startswith(('"', "'")):
                v = v.split(" #", 1)[0].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            out[k.strip()] = v
    return out


def load():
    c = dict(DEFAULTS)
    c.update(read_conf_file(CONF))
    c.update(read_conf_file(LOCAL_CONF))
    if not c["WORKER_NAME"]:
        c["WORKER_NAME"] = default_worker_name()
    return c


def configured():
    c = load()
    return c["ROLE"] in ("hub", "member") and bool(c["GROUP_SECRET"])


def save_values(path, values):
    """Set KEY="value" lines in a config file, keeping comments and other keys."""
    lines = []
    if os.path.exists(path):
        with open(path) as f:
            lines = f.read().splitlines()
    done = set()
    for i, line in enumerate(lines):
        k = line.split("=", 1)[0].strip()
        if "=" in line and not line.lstrip().startswith("#") and k in values:
            lines[i] = '%s="%s"' % (k, safe_value(values[k]))
            done.add(k)
    for k, v in values.items():
        if k not in done:
            lines.append('%s="%s"' % (k, safe_value(v)))
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def safe_value(v):
    v = str(v)
    for bad in '"\\$`\n\r':
        if bad in v:
            raise ValueError("unsupported character in setting: %r" % v)
    return v


def default_worker_name():
    name = ""
    if platform.system() == "Darwin":
        try:
            name = subprocess.check_output(["scutil", "--get", "LocalHostName"],
                                           stderr=subprocess.DEVNULL).decode().strip()
        except Exception:
            pass
    if not name:
        name = socket.gethostname().split(".")[0]
    return "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in name)[:24] or "monmine"


# ── Monero address verification (base58 blocks + Keccak-256 checksum) ───────
_RC = [0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
       0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
       0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
       0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
       0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
       0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008]
_ROT = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61],
        [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
_M64 = (1 << 64) - 1


def _rol(x, n):
    return ((x << n) | (x >> (64 - n))) & _M64 if n else x


def _keccak_f(a):
    for rc in _RC:
        c = [a[x][0] ^ a[x][1] ^ a[x][2] ^ a[x][3] ^ a[x][4] for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rol(c[(x + 1) % 5], 1) for x in range(5)]
        a = [[a[x][y] ^ d[x] for y in range(5)] for x in range(5)]
        b = [[0] * 5 for _ in range(5)]
        for x in range(5):
            for y in range(5):
                b[y][(2 * x + 3 * y) % 5] = _rol(a[x][y], _ROT[x][y])
        a = [[b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y]) for y in range(5)] for x in range(5)]
        a[0][0] ^= rc
    return a


def keccak256(data):
    """Original Keccak-256 (as used by Monero), not NIST SHA3-256."""
    rate = 136
    msg = bytearray(data) + b"\x01"
    msg += b"\x00" * (-len(msg) % rate)
    msg[-1] |= 0x80
    a = [[0] * 5 for _ in range(5)]
    for off in range(0, len(msg), rate):
        block = msg[off:off + rate]
        for i in range(rate // 8):
            x, y = i % 5, i // 5
            a[x][y] ^= int.from_bytes(block[8 * i:8 * i + 8], "little")
        a = _keccak_f(a)
    out = b""
    for i in range(4):
        out += a[i % 5][i // 5].to_bytes(8, "little")
    return out


_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BLOCK_SIZES = [0, 2, 3, 5, 6, 7, 9, 10, 11]  # encoded length for 0..8 bytes


def _b58_decode(s):
    out = b""
    for i in range(0, len(s), 11):
        chunk = s[i:i + 11]
        if len(chunk) not in _BLOCK_SIZES:
            raise ValueError("bad length")
        nbytes = _BLOCK_SIZES.index(len(chunk))
        num = 0
        for ch in chunk:
            idx = _B58.find(ch)
            if idx < 0:
                raise ValueError("bad character %r" % ch)
            num = num * 58 + idx
        if num >= 1 << (8 * nbytes):
            raise ValueError("overflow")
        out += num.to_bytes(nbytes, "big")
    return out


ADDRESS_KINDS = {18: "standard address", 19: "integrated address", 42: "subaddress"}


def clean_address(addr):
    """Accept what people paste: spaces, quotes, or a monero:ADDRESS?amount=… link."""
    addr = (addr or "").strip().strip("'\"<> ")
    if addr.lower().startswith("monero:"):
        addr = addr[7:]
    return addr.split("?")[0].strip()


def check_address(addr):
    """Return (ok, message). Verifies the network prefix and checksum, so a
    single mistyped character is caught before any mining is wasted."""
    addr = clean_address(addr)
    if not addr:
        return False, "no address entered"
    if len(addr) not in (95, 106):
        return False, "a Monero address is 95 characters long (you entered %d)" % len(addr)
    try:
        raw = _b58_decode(addr)
    except ValueError as e:
        return False, "not a valid Monero address (%s)" % e
    if keccak256(raw[:-4])[:4] != raw[-4:]:
        return False, "checksum mismatch: there is a typo in this address"
    kind = ADDRESS_KINDS.get(raw[0])
    if not kind:
        if raw[0] in (24, 25, 36, 53, 54, 63):
            return False, "this is a testnet/stagenet address, not a real (mainnet) wallet"
        return False, "unknown Monero network prefix"
    if kind == "integrated address":
        return False, "integrated addresses (exchange deposit IDs) don't work for mining; use your main wallet address"
    return True, "valid Monero %s" % kind


# ── group PIN + secret ───────────────────────────────────────────────────────
# New PCs join with a short 4-digit PIN (hub limits wrong guesses); the hub then
# gives them a long random GROUP_SECRET that is used for everything else.
def new_pin():
    while True:
        pin = "%04d" % secrets.randbelow(10000)
        if len(set(pin)) > 1 and pin not in ("1234", "4321", "0123", "9876"):
            return pin


def normalize_pin(pin):
    return "".join(ch for ch in str(pin or "") if ch.isdigit())


def new_token(n=24):
    return "".join(secrets.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")
                   for _ in range(n))


# ── network ──────────────────────────────────────────────────────────────────
def lan_ip():
    """This computer's LAN address (UDP connect sends no packets)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def _quiet_output(cmd):
    """Run a command and return its output ('' if it fails), without a window on Windows."""
    try:
        flags = 0x08000000 if IS_WINDOWS else 0  # CREATE_NO_WINDOW
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5,
                              creationflags=flags).stdout.decode(errors="ignore")
    except Exception:
        return ""


def _usable_ip(ip):
    p = ip.split(".")
    return (len(p) == 4 and all(x.isdigit() and int(x) < 256 for x in p)
            and p[0] not in ("0", "127") and not ip.startswith("169.254.") and int(p[0]) < 224)


def local_ipv4s():
    """Every IPv4 address of this PC (Wi-Fi, Ethernet, …), the default one first.
    PCs often have several adapters (VPN, Hyper-V, VirtualBox), and the hub or the
    broadcast may only be reachable through one of them."""
    import re
    found = [lan_ip()]
    try:
        found += [i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    if IS_WINDOWS:
        out = _quiet_output(["ipconfig"])
        found += re.findall(r"IPv4[^:\r\n]*:\s*(\d+\.\d+\.\d+\.\d+)", out)
    elif platform.system() == "Darwin":
        found += re.findall(r"\binet (\d+\.\d+\.\d+\.\d+)", _quiet_output(["ifconfig"]))
    else:
        found += re.findall(r"\binet (\d+\.\d+\.\d+\.\d+)", _quiet_output(["ip", "-4", "-o", "addr"]))
        found += _quiet_output(["hostname", "-I"]).split()
    out = []
    for ip in found:
        if _usable_ip(ip) and ip not in out:
            out.append(ip)
    return out


def _private(ip):
    p = [int(x) for x in ip.split(".")]
    return p[0] == 10 or (p[0] == 172 and 16 <= p[1] < 32) or (p[0] == 192 and p[1] == 168)


def hub_addresses():
    """How other PCs can reach this hub: every LAN address, then the .local name."""
    names = local_ipv4s() or ["127.0.0.1"]
    host = socket.gethostname()
    if platform.system() == "Darwin":
        names.append(default_worker_name() + ".local")
    elif host and "." not in host and not IS_WINDOWS:
        names.append(host + ".local")
    return " ".join(names)


def sort_addresses(addrs):
    """Put the hub addresses on this PC's own subnet first (fewest timeouts)."""
    mine = {ip.rsplit(".", 1)[0] for ip in local_ipv4s()}
    return sorted(addrs, key=lambda a: (a.rsplit(".", 1)[0] not in mine, a.endswith(".local")))


def _hub_info(addr, info, port):
    addrs = [a for a in str(info.get("addrs", "")).split() if a]
    if addr not in addrs:
        addrs.insert(0, addr)
    return {"addr": addr, "port": int(info.get("port", port)), "name": info.get("group", "?"),
            "host": info.get("host", ""), "addrs": sort_addresses(addrs)}


def discover_hubs(timeout=2.5, scan=True):
    """Find MONMINE hubs on the local network: UDP broadcast on every adapter first,
    then (if nothing answered, e.g. a router that drops broadcasts) a quick scan of
    the local /24 networks for the hub's web port."""
    import time
    found = {}
    ips = local_ipv4s()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.settimeout(0.3)
        targets = ["255.255.255.255", "127.0.0.1"] + [ip.rsplit(".", 1)[0] + ".255" for ip in ips]
        end = time.time() + timeout
        next_send = 0
        while time.time() < end:
            if time.time() >= next_send:
                for t in targets:
                    try:
                        s.sendto(b"MONMINE?", (t, DISCOVERY_PORT))
                    except OSError:
                        pass
                next_send = time.time() + 1.0
            try:
                data, (addr, _) = s.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                info = json.loads(data.decode())
            except ValueError:
                continue
            if isinstance(info, dict) and info.get("monmine") == "hub":
                if addr.startswith("127.") and ips:
                    addr = ips[0]
                h = _hub_info(addr, info, 8080)
                key = (info.get("secret_id") or info.get("host") or addr, info.get("group"))
                found.setdefault(key, h)
    finally:
        s.close()
    if not found and scan:
        for h in scan_subnet():
            found.setdefault((h["host"] or h["addr"], h["name"]), h)
    return list(found.values())


def scan_subnet(ports=(8080, 8081, 8082), timeout=0.4):
    """Look for a hub by trying its web port on every address of the local /24s."""
    from concurrent.futures import ThreadPoolExecutor
    nets = []
    for ip in local_ipv4s():
        if _private(ip) and ip.rsplit(".", 1)[0] not in nets:
            nets.append(ip.rsplit(".", 1)[0])
    targets = [("%s.%d" % (n, i), p) for n in nets[:4] for i in range(1, 255) for p in ports]

    def probe(t):
        addr, port = t
        try:
            with socket.create_connection((addr, port), timeout=timeout):
                pass
        except OSError:
            return None
        try:
            info = http_json("http://%s:%d/api/ping" % (addr, port), timeout=2)
        except Exception:
            return None
        if isinstance(info, dict) and info.get("monmine") == "hub":
            return _hub_info(addr, info, port)
        return None

    if not targets:
        return []
    with ThreadPoolExecutor(max_workers=128) as ex:
        hits = [h for h in ex.map(probe, targets) if h]
    seen, out = set(), []
    for h in hits:
        k = (h["host"] or h["addr"], h["name"])
        if k not in seen:
            seen.add(k)
            out.append(h)
    return out


# Trusted certificates for HTTPS. Python from python.org on a Mac has none until
# its "Install Certificates" step runs; then every download fails with
# CERTIFICATE_VERIFY_FAILED. Fall back to the list the operating system ships.
CA_FILES = ("/etc/ssl/cert.pem",                     # macOS, Alpine, BSD
            "/etc/ssl/certs/ca-certificates.crt",    # Debian, Ubuntu, Arch
            "/etc/pki/tls/certs/ca-bundle.crt",      # Fedora, RHEL
            "/etc/ssl/ca-bundle.pem")                # openSUSE
_ssl_ctx = []


def _system_ssl_context():
    """Python's own certificates plus every list the system (and certifi) has."""
    import ssl
    ctx = ssl.create_default_context()
    files = [f for f in CA_FILES if os.path.isfile(f)]
    try:
        import certifi  # if it happens to be installed
        files.append(certifi.where())
    except Exception:
        pass
    seen = set()
    for f in files:
        real = os.path.realpath(f)
        if real in seen:
            continue
        seen.add(real)
        try:
            ctx.load_verify_locations(real)
        except Exception:
            pass
    return ctx


def ssl_context():
    if not _ssl_ctx:
        import ssl
        ctx = ssl.create_default_context()
        if not ctx.cert_store_stats().get("x509_ca"):
            ctx = _system_ssl_context()
        _ssl_ctx.append(ctx)
    return _ssl_ctx[0]


def urlopen(req, timeout=10):
    """urllib.request.urlopen that works even when Python has no certificates of its own."""
    import ssl
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=ssl_context())
    except urllib.error.URLError as e:
        if not isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError):
            raise
        _ssl_ctx[:] = [_system_ssl_context()]
        return urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx[0])


def http_json(url, payload=None, token=None, timeout=5):
    data = None
    headers = {"Content-Type": "application/json", "User-Agent": "MONMINE/" + VERSION}
    if token:
        headers["Authorization"] = "Bearer " + token
    if payload is not None:
        data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers=headers)
    with urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


_last_good = {}


def hub_call(cfg, path, payload=None, timeout=5, addrs=None):
    """Call the group hub with the group secret, trying each known address."""
    err = None
    if addrs is None:
        addrs = ["127.0.0.1"] if cfg["ROLE"] == "hub" else cfg["HUB_ADDRS"].split()
        if _last_good.get("addr") in addrs:  # the address that worked last time goes first
            addrs = [_last_good["addr"]] + [a for a in addrs if a != _last_good["addr"]]
    if path == "/api/control" and cfg.get("ROLE") != "hub" and isinstance(payload, dict):
        # tells the hub this comes from a joined PC: those only follow the hub's settings
        payload = dict(payload, from_pc=read_conf_file(LOCAL_CONF).get("NODE_ID") or "?")
    for a in addrs:
        try:
            out = http_json("http://%s:%s%s" % (a, cfg["HUB_PORT"], path), payload,
                            token=cfg["GROUP_SECRET"], timeout=timeout)
            _last_good["addr"] = a
            return out
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise PermissionError("this PC's group key was not accepted")
            err = err or (a, e)
        except Exception as e:  # unreachable address, try the next
            err = err or (a, e)  # the first (main) address's error is the useful one
    if not err:
        raise ConnectionError("no hub address known")
    a, e = err
    raise ConnectionError("no answer from %s:%s: %s" % (a, cfg["HUB_PORT"], getattr(e, "reason", None) or e))


def mac_local_network_blocked():
    """macOS 15+ asks before an app (here: Terminal) may talk to PCs on the local
    network. If that was denied, LAN connections fail with 'No route to host'.
    Returns True if that's what is happening right now."""
    if platform.system() != "Darwin":
        return False
    import errno
    router_guess = [ip.rsplit(".", 1)[0] + ".1" for ip in local_ipv4s() if _private(ip)]
    for addr in router_guess[:2]:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.sendto(b"\0", (addr, 9))
        except OSError as e:
            if e.errno == errno.EHOSTUNREACH:
                return True
        finally:
            s.close()
    return False


MAC_LOCAL_NETWORK_FIX = ("macOS is blocking Terminal from your local network. Open System Settings > "
                         "Privacy & Security > Local Network, turn on Terminal, then run monmine again.")


def vtuple(v):
    """'3.10' -> (3, 10) so versions compare correctly ('3.10' > '3.9')."""
    out = []
    for part in str(v or "0").lstrip("vV").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out)


def newer(a, b):
    return vtuple(a) > vtuple(b)


UPDATE_CACHE = os.path.join(RUN_DIR, "update.json")


def check_update(max_age=6 * 3600, timeout=4):
    """The latest release on GitHub: {"version", "notes", "date", "newer"}, or None
    if it can't be checked (offline). Cached so PCs don't ask GitHub too often."""
    import time
    cached = read_json(UPDATE_CACHE, None)
    if not (cached and time.time() - cached.get("checked_at", 0) < max_age):
        try:
            req = urllib.request.Request(RELEASE_URL, headers={"User-Agent": "MONMINE/" + VERSION,
                                                               "Cache-Control": "no-cache"})
            with urlopen(req, timeout=timeout) as r:
                rel = json.loads(r.read().decode())
            cached = {"version": str(rel.get("version", "")), "notes": rel.get("notes") or [],
                      "date": rel.get("date", ""), "checked_at": time.time()}
            try:
                write_json(UPDATE_CACHE, cached, mode=0o644)
            except OSError:
                pass  # e.g. the menu runs as a normal user and run/ belongs to the service
        except Exception:
            if not cached:
                return None
    out = dict(cached)
    out["newer"] = newer(out.get("version"), VERSION)
    return out


def pool_check(url, tls=True, wallet=None, timeout=8):
    """Can this PC mine at this pool? DNS → TCP → TLS → (with a wallet) a stratum
    login, which proves the pool accepts the address and sends work.
    Returns (ok, message)."""
    import ssl
    import time
    host, _, port = str(url).rpartition(":")
    if not host or not port.isdigit():
        return False, "pool address should look like host:port"
    try:
        socket.getaddrinfo(host, int(port), 0, socket.SOCK_STREAM)
    except OSError:
        return False, "can't look up %s (no internet, or DNS blocks it)" % host
    t = time.time()
    try:
        raw = socket.create_connection((host, int(port)), timeout=timeout)
    except OSError as e:
        return False, "can't connect to %s:%s (%s); this network may block mining" % (
            host, port, e.strerror or e)
    try:
        sock = raw
        if str(tls).lower() in ("true", "1", "yes") or tls is True:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE  # XMRig doesn't pin certificates either
            try:
                sock = ctx.wrap_socket(raw, server_hostname=host)
            except ssl.SSLError as e:
                return False, "TLS handshake with %s failed (%s): is this PC's clock right?" % (host, e.reason or e)
            except OSError as e:
                return False, "TLS connection to %s was cut (%s); this network may block mining" % (
                    host, e.strerror or e)
        ms = int((time.time() - t) * 1000)
        if not wallet:
            return True, "reachable (%d ms)" % ms
        sock.settimeout(timeout)
        login = {"id": 1, "jsonrpc": "2.0", "method": "login",
                 "params": {"login": wallet, "pass": "monmine-check", "agent": "MONMINE/" + VERSION,
                            "rigid": "monmine-check"}}
        sock.sendall((json.dumps(login) + "\n").encode())
        buf = b""
        while b"\n" not in buf and len(buf) < 65536:
            chunk = sock.recv(4096)
            if not chunk:
                break
            buf += chunk
        if buf.startswith(b"HTTP/"):
            return False, ("something on this network (a proxy or firewall) answered instead of the pool, "
                           "so mining traffic is blocked here")
        try:
            reply = json.loads(buf.split(b"\n")[0].decode())
        except ValueError:
            return False, "the pool answered with something unexpected (wrong port, or not a Monero pool?)"
        if reply.get("error"):
            err = reply["error"]
            return False, "the pool refused the login: %s" % (err.get("message") if isinstance(err, dict) else err)
        if (reply.get("result") or {}).get("job"):
            return True, "accepts your wallet and sends work (%d ms)" % ms
        return False, "the pool sent no work"
    except socket.timeout:
        return False, "the pool didn't answer in time"
    except OSError as e:
        return False, "connection problem: %s" % (e.strerror or e)
    finally:
        try:
            raw.close()
        except OSError:
            pass


class JoinError(Exception):
    pass


def join_hub(addr, port, pin, timeout=5):
    """Exchange the PIN for the group secret. Raises JoinError with a friendly message."""
    try:
        return http_json("http://%s:%s/api/join" % (addr, port), {"pin": normalize_pin(pin)}, timeout=timeout)
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode()).get("error")
        except Exception:
            msg = None
        raise JoinError(msg or "the hub said no (HTTP %d)" % e.code)
    except Exception as e:
        raise JoinError("can't reach %s:%s (%s)" % (addr, port, getattr(e, "reason", None) or e))


# ── system facts ─────────────────────────────────────────────────────────────
def ram_mb():
    try:
        if IS_WINDOWS:
            import ctypes

            class MEMSTAT(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MEMSTAT()
            m.dwLength = ctypes.sizeof(MEMSTAT)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return int(m.ullTotalPhys // 1048576)
        if platform.system() == "Darwin":
            return int(subprocess.check_output(["sysctl", "-n", "hw.memsize"])) // 1048576
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) // 1024
    except Exception:
        pass
    return 0


def cpu_name():
    try:
        if IS_WINDOWS:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        if platform.system() == "Darwin":
            return subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"]).decode().strip()
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.lower().startswith(("model name", "hardware")):
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return platform.processor() or platform.machine()


def is_laptop():
    """True if this computer has a built-in battery."""
    try:
        if IS_WINDOWS:
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Battery | Measure-Object).Count"],
                stderr=subprocess.DEVNULL, timeout=20).decode().strip()
            return out not in ("", "0")
        if platform.system() == "Darwin":
            out = subprocess.check_output(["pmset", "-g", "batt"], stderr=subprocess.DEVNULL).decode()
            return "InternalBattery" in out
        base = "/sys/class/power_supply"
        return any(n.startswith("BAT") for n in os.listdir(base)) if os.path.isdir(base) else False
    except Exception:
        return False


def on_battery():
    """True if a laptop is currently running on battery (False if unknown)."""
    if os.environ.get("MONMINE_FAKE_BATTERY") == "1":  # for testing
        return True
    try:
        if IS_WINDOWS:
            import ctypes

            class SPS(ctypes.Structure):
                _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                            ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
                            ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
            st = SPS()
            ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st))
            return st.ACLineStatus == 0
        if platform.system() == "Darwin":
            out = subprocess.check_output(["pmset", "-g", "batt"], stderr=subprocess.DEVNULL).decode()
            return "Battery Power" in out
        base = "/sys/class/power_supply"
        for n in os.listdir(base) if os.path.isdir(base) else []:
            if n.startswith(("AC", "ADP", "ACAD")):
                with open(os.path.join(base, n, "online")) as f:
                    return f.read().strip() == "0"
    except Exception:
        pass
    return False


def os_label():
    return {"Darwin": "macOS", "Windows": "Windows", "Linux": "Linux"}.get(platform.system(), platform.system())


def mem_available_mb():
    """RAM other programs could still get without swapping (MB; 0 = unknown)."""
    try:
        if IS_WINDOWS:
            import ctypes

            class MEMSTAT(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MEMSTAT()
            m.dwLength = ctypes.sizeof(MEMSTAT)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return int(m.ullAvailPhys // 1048576)
        if platform.system() == "Darwin":
            out = subprocess.check_output(["vm_stat"], stderr=subprocess.DEVNULL).decode()
            return parse_vm_stat(out)
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except Exception:
        pass
    return 0


def parse_vm_stat(text):
    """macOS `vm_stat` -> MB free for other programs (free + inactive + speculative + purgeable)."""
    import re
    m = re.search(r"page size of (\d+) bytes", text)
    size = int(m.group(1)) if m else 4096
    pages = 0
    for key in ("Pages free", "Pages inactive", "Pages speculative", "Pages purgeable"):
        m = re.search(key + r":\s+(\d+)", text)
        if m:
            pages += int(m.group(1))
    return pages * size // 1048576


RX_FAST_MB = 2080 + 256          # RandomX fast mode: 2080 MB dataset + 256 MB cache
RX_LIGHT_MB = 256                # light mode: only the cache
RX_FILE = os.path.join(RUN_DIR, "rx_mode.json")


def mem_headroom_mb(total):
    """RAM to leave for the OS and the apps people use (MB)."""
    return max(768, int(total * 0.12))


def rx_choice(cfg, total=None, available=None, threads=None, running_mb=0):
    """(fast|light, reason). Fast (about 2x the hashrate) only when its 2.3 GB fit
    in the RAM that is free now and still leave headroom for everything else.
    running_mb = RAM the miner already holds (so it isn't counted twice)."""
    if cfg.get("RX_MODE") in ("fast", "light"):
        return cfg["RX_MODE"], "set by you (RX_MODE=%s)" % cfg["RX_MODE"]
    total = ram_mb() if total is None else total
    available = mem_available_mb() if available is None else available
    if not total:
        return "fast", "RAM size unknown"
    if total < 4000:
        return "light", "%.1f GB RAM is too little for fast mode (needs 4 GB)" % (total / 1024.0)
    if not available:
        return "fast", "%.1f GB RAM" % (total / 1024.0)
    threads = threads or os.cpu_count() or 4
    need = RX_FAST_MB + 2 * threads
    left = available + running_mb - need
    room = mem_headroom_mb(total)
    if left < room:
        return "light", ("only %.1f GB RAM free: fast mode would leave %.1f GB for your apps (needs %.1f GB)"
                         % ((available + running_mb) / 1024.0, max(0, left) / 1024.0, room / 1024.0))
    return "fast", "%.1f GB RAM free" % ((available + running_mb) / 1024.0)


def rx_mode(cfg, refresh=False):
    """The RandomX mode to use. Decided once (when the background service starts, or with
    refresh) and remembered in run/rx_mode.json, so XMRig doesn't rebuild its 2 GB dataset
    every time free memory moves a little."""
    if cfg.get("RX_MODE") in ("fast", "light"):
        return cfg["RX_MODE"]
    saved = read_json(RX_FILE, {}) or {}
    if not refresh and saved.get("mode") in ("fast", "light"):
        return saved["mode"]
    mode, why = rx_choice(cfg)
    try:
        write_json(RX_FILE, {"mode": mode, "why": why, "at": __import__("time").time()}, mode=0o644)
    except OSError:
        pass
    return mode


def rx_reason():
    return (read_json(RX_FILE, {}) or {}).get("why", "")


def xmrig_threads(port, token):
    """Mining threads XMRig runs right now (its /2/backends; 0 = unknown). /2/summary has no thread list."""
    try:
        for b in http_json("http://127.0.0.1:%s/2/backends" % port, token=token, timeout=3) or []:
            if b.get("type") == "cpu" and b.get("enabled"):
                return len(b.get("threads") or [])
    except Exception:
        pass
    return 0


def miner_mem_mb(summary):
    """RAM XMRig holds, from its /2/summary: resident memory plus its huge pages
    (which don't show up in resident memory)."""
    rss = int(((summary.get("resources") or {}).get("memory") or {}).get("resident_set_memory", 0) or 0)
    hp = summary.get("hugepages")
    used = hp[0] if isinstance(hp, list) and hp else 0
    return rss // 1048576 + 2 * int(used or 0)


def hugepages_wanted(rx, threads, total=None):
    """2 MB huge pages XMRig can use: the RandomX dataset (fast) and cache, one per
    mining thread, plus a few for its JIT code. Never more than 35% of the RAM."""
    total = ram_mb() if total is None else total
    pages = (1040 if rx == "fast" else 0) + 128 + max(1, threads) + 8
    if total:
        pages = min(pages, int(total * 0.35) // 2)
    return max(0, pages)


def cpu_topology():
    """{logical, physical, perf (performance cores), l3_mb}; 0 = unknown."""
    import re
    logical = os.cpu_count() or 1
    t = {"logical": logical, "physical": 0, "perf": 0, "l3_mb": 0}
    try:
        if platform.system() == "Darwin":
            def sc(k):
                try:
                    return int(subprocess.check_output(["sysctl", "-n", k], stderr=subprocess.DEVNULL))
                except Exception:
                    return 0
            t["physical"] = sc("hw.physicalcpu")
            t["perf"] = sc("hw.perflevel0.physicalcpu")
            # Apple Silicon has no L3; its big shared L2 plays that role for RandomX
            t["l3_mb"] = (sc("hw.l3cachesize") or sc("hw.perflevel0.l2cachesize")) // 1048576
        elif IS_WINDOWS:
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_Processor | ForEach-Object { \"$($_.NumberOfCores) $($_.L3CacheSize)\" }"],
                stderr=subprocess.DEVNULL, timeout=30).decode()
            for line in out.split("\n"):
                f = line.split()
                if len(f) == 2 and f[0].isdigit():
                    t["physical"] += int(f[0])
                    t["l3_mb"] += int(f[1] or 0) // 1024
        else:
            out = subprocess.check_output(["lscpu", "-p=core,socket"], stderr=subprocess.DEVNULL).decode()
            t["physical"] = len({l for l in out.splitlines() if l and not l.startswith("#")})
            seen = set()
            base = "/sys/devices/system/cpu"
            for cpu in sorted(os.listdir(base)):
                if not re.match(r"cpu\d+$", cpu):
                    continue
                for idx in ("index3",):
                    d = os.path.join(base, cpu, "cache", idx)
                    try:
                        with open(os.path.join(d, "shared_cpu_list")) as f:
                            who = f.read().strip()
                        with open(os.path.join(d, "size")) as f:
                            size = f.read().strip()
                    except OSError:
                        continue
                    if who in seen:
                        continue
                    seen.add(who)
                    m = re.match(r"(\d+)([KMG]?)", size)
                    if m:
                        t["l3_mb"] += int(m.group(1)) * {"K": 1, "M": 1024, "G": 1048576, "": 1}[m.group(2)] // 1024
    except Exception:
        pass
    return t


def thread_candidates(topo):
    """Thread counts worth benchmarking: performance cores, physical cores, all logical
    CPUs, the middle, and the L3 limit (RandomX wants about 2 MB of L3 per thread)."""
    lg = max(1, topo.get("logical") or 1)
    ph = topo.get("physical") or lg
    perf = topo.get("perf") or 0
    c = {lg, ph, (ph + lg) // 2}
    if perf:
        c.add(perf)
    l3 = (topo.get("l3_mb") or 0) // 2
    if l3:
        c.add(l3)
        c.add(max(1, l3 - 1))
    return sorted(n for n in c if 1 <= n <= lg)


# ── XMRig config ─────────────────────────────────────────────────────────────
def _pool(url, tls, wallet, worker):
    user, password = wallet, worker  # most Monero pools read the worker name from the password
    if "nanopool.org" in url:
        user, password = "%s.%s" % (wallet, worker), "x"  # Nanopool: WALLET.WORKER as the username
    return {
        "algo": "rx/0", "coin": "monero", "url": url, "user": user,
        "pass": password, "rig-id": worker, "keepalive": True, "enabled": True,
        "tls": str(tls).lower() == "true", "tls-fingerprint": None,
        "daemon": False, "nicehash": False,
    }


def xmrig_config(cfg, group, mode=None, efficient=False, threads=None, rx=None):
    """cfg = local settings; group = wallet/pool settings (from the hub);
    mode = the mining mode in effect (full | balanced | eco);
    efficient = Save electricity on; threads = a thread count to try (auto-tune);
    rx = the RandomX mode to use (default: rx_mode)."""
    if mode not in ("full", "balanced", "eco"):
        mode = resolve_mode(cfg, group)[1]
    _, _, share, prio, gentle = MODES[mode]
    worker = cfg["WORKER_NAME"]
    donate = max(int(group.get("DONATE_LEVEL", 0) or 0), int(cfg.get("MIN_DONATE", 0) or 0))
    pools = [_pool(group["POOL_URL"], group.get("POOL_TLS", "true"), group["WALLET"], worker)]
    if group.get("BACKUP_POOL_URL"):
        pools.append(_pool(group["BACKUP_POOL_URL"], group.get("BACKUP_POOL_TLS", "true"),
                           group["WALLET"], worker))
    cpu = {
        "enabled": True, "huge-pages": True, "huge-pages-jit": False, "hw-aes": None,
        # Balanced/Eco: low priority and yielding, so the PC stays usable
        "priority": prio if prio is not None else int(group.get("CPU_PRIORITY", cfg["CPU_PRIORITY"]) or 3),
        "memory-pool": False, "yield": gentle, "max-threads-hint": share, "asm": True,
    }
    base = threads or base_threads(cfg, efficient)
    if base:
        cpu["rx"] = [-1] * max(1, (base * share + 99) // 100)
    return {
        "api": {"id": None, "worker-id": worker},
        # Only reachable from this computer; the agent reports stats to the hub.
        "http": {"enabled": True, "host": "127.0.0.1", "port": int(cfg["API_PORT"]),
                 "access-token": cfg["API_TOKEN"] or None, "restricted": True},
        "autosave": False, "background": False, "colors": False, "title": False,
        "randomx": {
            "init": -1, "init-avx2": -1,
            "mode": rx or rx_mode(cfg),  # fast = 2 GB dataset (~2x faster), light = 256 MB for low-RAM PCs
            # MSR boost only on Linux (root): on Windows it needs the WinRing0 driver,
            # which Windows Security blocks, so MONMINE doesn't install it there
            "1gb-pages": True, "rdmsr": not IS_WINDOWS, "wrmsr": not IS_WINDOWS,
            "cache_qos": False, "numa": True, "scratchpad_prefetch_mode": 1,
        },
        "cpu": cpu,
        "opencl": {"enabled": False}, "cuda": {"enabled": False},
        "donate-level": donate, "donate-over-proxy": donate,
        "log-file": LOG_FILE, "print-time": 60, "health-print-time": 300,
        "retries": 5, "retry-pause": 5, "syslog": False, "verbose": 0, "watch": False,
        # laptops only mine while plugged in (the agent also checks this)
        "pause-on-battery": cfg.get("LAPTOP") == "1",
        "pause-on-active": False,
        "pools": pools,
    }


def efficient_on(cfg, group=None, pc_efficient=None):
    """Save electricity: this PC's own choice on the hub, else the group's."""
    if pc_efficient in ("1", "0"):
        return pc_efficient == "1"
    return str((group or {}).get("EFFICIENT", "") or "") == "1"


# ── start when the PC turns on (only the boot trigger; the running service is left alone) ──
LAUNCHD_LABEL = "com.monmine.daemon"
WIN_TASK = "MONMINE"


def autostart_on(group=None, pc_autostart="", is_hub=False):
    """This PC's own choice on the hub first; joined PCs then follow the group. Default: yes."""
    if pc_autostart in ("1", "0"):
        return pc_autostart == "1"
    if is_hub:
        return True
    return str((group or {}).get("AUTOSTART", "") or "") != "0"


def parse_boot_start(system, out):
    """Read the boot setting from the service manager's output -> True/False/None (unknown)."""
    out = (out or "").strip()
    if system == "Linux":
        word = out.split()[0] if out else ""
        return {"enabled": True, "disabled": False}.get(word)
    if system == "Darwin":  # launchctl print-disabled system:  "com.monmine.daemon" => disabled|true
        m = re.search(r'"%s"\s*=>\s*(\w+)' % re.escape(LAUNCHD_LABEL), out)
        if not m:
            return True  # never disabled: it loads at boot
        return m.group(1) in ("enabled", "false")
    if system == "Windows":
        return {"True": True, "False": False}.get(out.splitlines()[-1].strip() if out else "")
    return None


def _boot_cmd(system, on=None):
    if system == "Linux":
        return ["systemctl", "is-enabled", "monmine"] if on is None else \
            ["systemctl", "enable" if on else "disable", "-q", "monmine"]
    if system == "Darwin":
        return ["launchctl", "print-disabled", "system"] if on is None else \
            ["launchctl", "enable" if on else "disable", "system/" + LAUNCHD_LABEL]
    if system == "Windows":
        ps = "$t=Get-ScheduledTask -TaskName %s -ErrorAction Stop;" % WIN_TASK
        if on is not None:
            ps += "$t.Triggers[0].Enabled=$%s;Set-ScheduledTask -InputObject $t|Out-Null;" % ("true" if on else "false")
            ps += "$t=Get-ScheduledTask -TaskName %s;" % WIN_TASK
        ps += "[string]$t.Triggers[0].Enabled"
        return ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps]
    return None


def boot_start_get():
    """Does the background service start when the PC turns on? True/False/None (can't tell)."""
    system = platform.system()
    cmd = _boot_cmd(system)
    if not cmd:
        return None
    try:
        flags = 0x08000000 if IS_WINDOWS else 0
        out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30,
                             creationflags=flags).stdout.decode(errors="ignore")
    except Exception:
        return None
    return parse_boot_start(system, out)


def boot_start_set(on):
    """Switch the boot start on or off (needs root / SYSTEM). Returns the state afterwards."""
    system = platform.system()
    cmd = _boot_cmd(system, bool(on))
    if not cmd:
        return None
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
                       **({"creationflags": 0x08000000} if IS_WINDOWS else {}))
    except Exception:
        return None
    return boot_start_get()


def base_threads(cfg, efficient=False):
    """Threads at 100% (0 = let XMRig decide). Save electricity uses the benchmark's
    most-efficient count; otherwise the fastest (THREADS)."""
    for key in (("THREADS_EFFICIENT", "THREADS") if efficient else ("THREADS",)):
        v = str(cfg.get(key) or "")
        if v.isdigit() and int(v) > 0:
            return int(v)
    return 0


def laptop_cool(cfg):
    """Kept for older callers: True when this PC mines gently by default."""
    return resolve_mode(cfg)[1] != "full"


# ── electricity ──────────────────────────────────────────────────────────────
def cpu_watts_per_thread(cpu, laptop=False):
    """(watts per RandomX mining thread, kind of CPU, usual CPU power limit)."""
    import re
    n = (cpu or "").lower()
    if "apple m" in n or n.startswith("apple"):
        return 2.0, "Apple Silicon", 30.0
    mobile = laptop or "mobile" in n or re.search(r"\d{4,5}(u|y|h|hs|hx|hk|g[1-7])\b", n)
    if mobile:
        if re.search(r"\d(h|hs|hx|hk)\b", n):
            return 5.0, "laptop CPU", 45.0
        return 3.5, "laptop CPU", 25.0
    old = re.search(r"core\(tm\) 2|core 2|pentium|celeron|athlon|phenom|\bfx-|i[3579]-[234]\d{3}", n)
    if old:
        return 10.0, "older desktop CPU", 95.0
    return 7.0, "desktop CPU", 125.0  # per thread, up to the usual package limit


def rest_of_pc_watts(cpu, laptop=False):
    """Power the rest of the PC adds while it works (board, RAM, fans, PSU)."""
    n = (cpu or "").lower()
    if laptop:
        return 5.0
    if "apple" in n or platform.system() == "Darwin":
        return 4.0  # Mac mini / iMac logic board
    return 20.0


def estimate_watts(cpu, threads, laptop=False):
    per, _, cap = cpu_watts_per_thread(cpu, laptop)
    return wall_watts(min(cap, per * max(0, threads)), cpu, laptop)


def wall_watts(cpu_watts, cpu, laptop=False):
    """CPU power -> power from the wall socket (power supply losses + the rest of the PC)."""
    return cpu_watts * 1.15 + rest_of_pc_watts(cpu, laptop)


def parse_powermetrics(text):
    """CPU power in watts from `powermetrics --samplers cpu_power` (Apple Silicon or Intel)."""
    import re
    m = re.search(r"CPU Power:\s*([\d.]+)\s*mW", text)
    if m:
        return float(m.group(1)) / 1000.0
    m = re.search(r"package power[^:\n]*:\s*([\d.]+)\s*W", text, re.I)
    if m:
        return float(m.group(1))
    return None


class PowerMeter:
    """Measures this PC's CPU power where the OS allows it (the background service
    runs as root): macOS powermetrics, Linux RAPL. read() -> watts or None."""
    RAPL = "/sys/class/powercap"

    def __init__(self):
        self.prev = None
        self.mac_w, self.mac_at, self.mac_ok = None, 0.0, platform.system() == "Darwin"

    def _rapl_total(self):
        total, rng = 0, 0
        try:
            for d in sorted(os.listdir(self.RAPL)):
                if d.count(":") != 1:  # top-level packages only (intel-rapl:0, not intel-rapl:0:1)
                    continue
                base = os.path.join(self.RAPL, d)
                with open(os.path.join(base, "name")) as f:
                    if not f.read().startswith("package"):
                        continue
                with open(os.path.join(base, "energy_uj")) as f:
                    total += int(f.read())
                try:
                    with open(os.path.join(base, "max_energy_range_uj")) as f:
                        rng += int(f.read())
                except OSError:
                    pass
        except OSError:
            return None
        return (total, rng) if total else None

    def read(self):
        import time
        if self.mac_ok:
            if time.time() - self.mac_at > 300:
                self.mac_at = time.time()
                out = _quiet_output(["/usr/bin/powermetrics", "-n", "1", "-i", "1000", "--samplers", "cpu_power"])
                w = parse_powermetrics(out)
                if w is None and not out:
                    self.mac_ok = False  # not allowed (not root) or not available
                self.mac_w = w
            return self.mac_w
        if IS_WINDOWS:
            return None
        cur = self._rapl_total()
        if cur is None:
            return None
        now = time.time()
        prev, self.prev = self.prev, (cur, now)
        if not prev or now - prev[1] < 1:
            return None
        delta = cur[0] - prev[0][0]
        if delta < 0 and cur[1]:
            delta += cur[1]  # counter wrapped
        return max(0.0, delta / 1e6 / (now - prev[1])) if delta >= 0 else None


CURRENCY_SIGNS = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "JPY": "¥", "CNY": "¥", "KRW": "₩",
                  "AUD": "A$", "CAD": "C$", "BRL": "R$", "RUB": "₽", "TRY": "₺", "PKR": "Rs ", "NGN": "₦"}


def fmt_money(x, cur):
    if x is None:
        return "n/a"
    sign = "-" if x < 0 else ""
    x = abs(x)
    s = CURRENCY_SIGNS.get((cur or "").upper())
    num = ("%.2f" % x) if x >= 0.1 or x == 0 else ("%.3f" % x)
    return sign + (s + num if s else num + " " + (cur or "").upper())


_price = {"at": 0, "cur": "", "value": None}


def xmr_price(cur, max_age=1800):
    """Price of 1 XMR in a currency (CoinGecko), or None."""
    import time
    cur = (cur or "USD").lower()
    if _price["cur"] == cur and time.time() - _price["at"] < max_age:
        return _price["value"]
    try:
        d = http_json("https://api.coingecko.com/api/v3/simple/price?ids=monero&vs_currencies=" + cur, timeout=8)
        v = float(d["monero"][cur])
    except Exception:
        return _price["value"] if _price["cur"] == cur else None
    _price.update(at=time.time(), cur=cur, value=v)
    return v


def write_json(path, obj, mode=0o600):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=2)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def pool_balance(wallet, pool_url):
    """Pending/paid balance from the pool's public API (SupportXMR only)."""
    if "supportxmr" not in pool_url or not wallet:
        return None
    try:
        s = http_json("https://www.supportxmr.com/api/miner/%s/stats" % wallet, timeout=8)
        return {"pool": "SupportXMR", "hashrate": s.get("hash", 0) or 0,
                "pending_xmr": (s.get("amtDue", 0) or 0) / ATOMIC,
                "paid_xmr": (s.get("amtPaid", 0) or 0) / ATOMIC}
    except Exception:
        return None


_net = {"at": 0, "data": None}


def network_stats():
    """Monero network difficulty and block reward (cached 10 min), or None."""
    import time
    if time.time() - _net["at"] < 600 and _net["data"]:
        return _net["data"]
    try:
        d = http_json("https://www.supportxmr.com/api/network/stats", timeout=8)
        _net["data"] = {"difficulty": float(d["difficulty"]), "reward": float(d["value"]) / ATOMIC}
        _net["at"] = time.time()
    except Exception:
        pass
    return _net["data"]


def xmr_per_day(hashrate, net):
    """Expected XMR per day for a hashrate (before pool fee)."""
    if not net or net["difficulty"] <= 0:
        return None
    if not hashrate:
        return 0.0
    network_hashrate = net["difficulty"] / 120.0  # one block every 2 minutes
    return hashrate / network_hashrate * 720 * net["reward"]


def fmt_xmr(x):
    if x is None:
        return "n/a"
    if x == 0:
        return "0 XMR"
    if x < 0.001:
        return "%.6f XMR" % x
    return "%.4f XMR" % x


def fmt_hr(h):
    h = h or 0
    if h >= 1e6:
        return "%.2f MH/s" % (h / 1e6)
    if h >= 1000:
        return "%.2f kH/s" % (h / 1000)
    return "%.0f H/s" % h


def fmt_uptime(sec):
    sec = int(sec or 0)
    d, sec = divmod(sec, 86400)
    h, sec = divmod(sec, 3600)
    return ("%dd " % d if d else "") + "%dh %02dm" % (h, sec // 60)
