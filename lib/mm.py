"""MONMINE core: config files, Monero address verification, group codes,
LAN discovery, hub HTTP client and XMRig config generation.

Standard library only, Python 3.6+ (old Linux PCs and macOS's python3).
"""
import json
import os
import platform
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
VERSION = "2.0"
DISCOVERY_PORT = 18089
ATOMIC = 1e12  # piconero per XMR

DEFAULTS = {
    "ROLE": "",                 # hub | member
    "GROUP_NAME": "",
    "GROUP_CODE": "",
    "HUB_ADDRS": "",            # member: "ip hostname.local"
    "HUB_PORT": "8080",
    "WALLET": "",
    "POOL_URL": "pool.supportxmr.com:443",
    "POOL_TLS": "true",
    "BACKUP_POOL_URL": "pool.hashvault.pro:443",
    "BACKUP_POOL_TLS": "true",
    "DONATE_LEVEL": "0",
    "CPU_PRIORITY": "3",
    "THREADS": "auto",
    "RX_MODE": "auto",
    "BUILD_MODE": "auto",
    "WORKER_NAME": "",
    "API_PORT": "18088",
    "API_TOKEN": "",
    "XMRIG_VERSION": "v6.27.0",
}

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
    return c["ROLE"] in ("hub", "member") and bool(c["GROUP_CODE"])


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
    return "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in name)[:40] or "monmine"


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


def check_address(addr):
    """Return (ok, message). Verifies the network prefix and checksum, so a
    single mistyped character is caught before any mining is wasted."""
    addr = (addr or "").strip()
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


# ── group codes ──────────────────────────────────────────────────────────────
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I lookalikes


def new_group_code():
    raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(12))
    return "-".join(raw[i:i + 4] for i in range(0, 12, 4))


def normalize_code(code):
    c = "".join(ch for ch in (code or "").upper() if ch.isalnum())
    return "-".join(c[i:i + 4] for i in range(0, len(c), 4))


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


def hub_addresses():
    ip = lan_ip()
    names = [ip]
    host = socket.gethostname()
    if platform.system() == "Darwin":
        names.append(default_worker_name() + ".local")
    elif host and "." not in host and not IS_WINDOWS:
        names.append(host + ".local")
    return " ".join(names)


def discover_hubs(timeout=2.5):
    """Broadcast on the LAN; MONMINE hubs answer with their name and port."""
    found = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.settimeout(0.4)
        targets = ["255.255.255.255", "127.0.0.1"]
        ip = lan_ip()
        if ip.count(".") == 3 and not ip.startswith("127."):
            targets.append(ip.rsplit(".", 1)[0] + ".255")
        import time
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
                data, (addr, _) = s.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                info = json.loads(data.decode())
            except ValueError:
                continue
            if info.get("monmine") == "hub":
                if addr.startswith("127.") and ip and not ip.startswith("127."):
                    addr = ip
                found[(addr, int(info.get("port", 8080)))] = info
    finally:
        s.close()
    return [{"addr": a, "port": p, "name": i.get("group", "?"), "host": i.get("host", "")}
            for (a, p), i in found.items()]


def http_json(url, payload=None, token=None, timeout=5):
    data = None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if payload is not None:
        data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def hub_call(cfg, path, payload=None, timeout=5):
    """Call the group hub, trying each known address. Raises the last error."""
    err = None
    if cfg["ROLE"] == "hub":
        addrs = ["127.0.0.1"]
    else:
        addrs = cfg["HUB_ADDRS"].split()
    for a in addrs:
        try:
            return http_json("http://%s:%s%s" % (a, cfg["HUB_PORT"], path), payload,
                             token=group_token(cfg["GROUP_CODE"]), timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise PermissionError("wrong group code")
            err = e
        except Exception as e:  # unreachable address, try the next
            err = e
    raise ConnectionError("hub unreachable (%s)" % err)


def group_token(code):
    return normalize_code(code).replace("-", "")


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


def rx_mode(cfg):
    if cfg["RX_MODE"] in ("fast", "light"):
        return cfg["RX_MODE"]
    return "fast" if ram_mb() >= 3500 else "light"


# ── XMRig config ─────────────────────────────────────────────────────────────
def _pool(url, tls, wallet, worker):
    return {
        "algo": "rx/0", "coin": "monero", "url": url, "user": wallet,
        # Most Monero pools read the worker name from the password field.
        "pass": worker, "rig-id": worker, "keepalive": True, "enabled": True,
        "tls": str(tls).lower() == "true", "tls-fingerprint": None,
        "daemon": False, "nicehash": False,
    }


def xmrig_config(cfg, group):
    """cfg = local settings; group = wallet/pool settings (from the hub)."""
    worker = cfg["WORKER_NAME"]
    donate = max(int(group.get("DONATE_LEVEL", 0) or 0), int(cfg.get("MIN_DONATE", 0) or 0))
    pools = [_pool(group["POOL_URL"], group.get("POOL_TLS", "true"), group["WALLET"], worker)]
    if group.get("BACKUP_POOL_URL"):
        pools.append(_pool(group["BACKUP_POOL_URL"], group.get("BACKUP_POOL_TLS", "true"),
                           group["WALLET"], worker))
    cpu = {
        "enabled": True, "huge-pages": True, "huge-pages-jit": False, "hw-aes": None,
        "priority": int(group.get("CPU_PRIORITY", cfg["CPU_PRIORITY"]) or 3),
        "memory-pool": False, "yield": False, "max-threads-hint": 100, "asm": True,
    }
    if cfg["THREADS"] not in ("", "auto"):
        cpu["rx"] = [-1] * int(cfg["THREADS"])
    return {
        "api": {"id": None, "worker-id": worker},
        # Only reachable from this computer; the agent reports stats to the hub.
        "http": {"enabled": True, "host": "127.0.0.1", "port": int(cfg["API_PORT"]),
                 "access-token": cfg["API_TOKEN"] or None, "restricted": True},
        "autosave": False, "background": False, "colors": False, "title": False,
        "randomx": {
            "init": -1, "init-avx2": -1,
            "mode": rx_mode(cfg),  # fast = 2 GB dataset (~2x faster), light = 256 MB for low-RAM PCs
            "1gb-pages": True, "rdmsr": True, "wrmsr": True,  # MSR boost when root on Linux
            "cache_qos": False, "numa": True, "scratchpad_prefetch_mode": 1,
        },
        "cpu": cpu,
        "opencl": {"enabled": False}, "cuda": {"enabled": False},
        "donate-level": donate, "donate-over-proxy": donate,
        "log-file": LOG_FILE, "print-time": 60, "health-print-time": 300,
        "retries": 5, "retry-pause": 5, "syslog": False, "verbose": 0, "watch": False,
        "pause-on-battery": False, "pause-on-active": False,
        "pools": pools,
    }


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
        s = http_json("https://supportxmr.com/api/miner/%s/stats" % wallet, timeout=8)
        return {"pool": "SupportXMR", "hashrate": s.get("hash", 0) or 0,
                "pending_xmr": (s.get("amtDue", 0) or 0) / ATOMIC,
                "paid_xmr": (s.get("amtPaid", 0) or 0) / ATOMIC}
    except Exception:
        return None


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
