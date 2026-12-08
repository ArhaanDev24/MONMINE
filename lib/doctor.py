#!/usr/bin/env python3
"""monmine doctor: checks everything this PC needs to mine for the group and
says how to fix whatever isn't working."""
import email.utils
import os
import platform
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mm   # noqa: E402
import tui  # noqa: E402
from tui import BOLD, DIM, GOLD, GREEN, ORANGE, RED, RESET  # noqa: E402


class Report:
    def __init__(self):
        self.problems = 0
        self.warnings = 0

    def section(self, title):
        print("\n  %s%s%s" % (ORANGE + BOLD, title, RESET))

    def ok(self, msg):
        print("   %s✓%s %s" % (GREEN, RESET, msg))

    def warn(self, msg, fix=""):
        self.warnings += 1
        print("   %s!%s %s" % (GOLD, RESET, msg))
        if fix:
            print("     %s→ %s%s" % (DIM, fix, RESET))

    def bad(self, msg, fix=""):
        self.problems += 1
        print("   %s✗%s %s" % (RED, RESET, msg))
        if fix:
            print("     %s→ %s%s" % (DIM, fix, RESET))

    def info(self, msg):
        print("     %s%s%s" % (DIM, msg, RESET))


def output(cmd):
    return mm._quiet_output(cmd)


def powershell(script):
    return output(["powershell", "-NoProfile", "-Command", script])


def leftover_xmrig():
    """Is an XMRig from this install running (e.g. left behind after a stop)?"""
    if mm.IS_WINDOWS:
        out = powershell("(Get-CimInstance Win32_Process -Filter \"Name = 'xmrig.exe'\" | Where-Object "
                         "{ $_.ExecutablePath -ieq '%s' }).ProcessId" % mm.XMRIG_BIN.replace("'", "''"))
    else:
        out = output(["pgrep", "-f", "^" + mm.XMRIG_BIN + " --config"])
    return bool((out or "").strip())


# ── checks ───────────────────────────────────────────────────────────────────
def check_pc(r, cfg):
    r.section("This PC")
    r.ok("%s · %s · %.1f GB RAM · %s" % (cfg["WORKER_NAME"], mm.os_label(), mm.ram_mb() / 1024, mm.cpu_name()))
    if platform.machine().lower() not in ("x86_64", "amd64", "arm64", "aarch64"):
        r.bad("this CPU (%s) is not 64-bit: Monero can't be mined on it" % platform.machine())
    rx, why = mm.rx_mode(cfg), mm.rx_reason()
    if rx == "light":
        r.warn("RandomX light mode (slower, but leaves RAM for your apps)%s" % (": " + why if why else ""))
    else:
        r.ok("RandomX fast mode%s" % (" (" + why + ")" if why else ""))
    try:
        import tune
        line = tune.summary_line()
    except Exception:
        line = ""
    r.info(line[0].upper() + line[1:] if line else "not benchmarked yet: MONMINE does it by itself in the first half hour of mining")
    if cfg.get("LAPTOP") == "1":
        if mm.on_battery():
            r.warn("laptop on battery: mining rests until you plug in the charger")
        else:
            st = mm.read_json(mm.STATE_FILE, {}) or {}
            r.ok("laptop plugged in (%s mode)" % mm.MODES[mm.resolve_mode(cfg, st.get("group"), st.get("pc_mode", ""))[1]][0])
    boot = mm.boot_start_get()
    if boot is True:
        r.ok("starts mining by itself when the PC turns on")
    elif boot is False:
        r.warn("doesn't start by itself when the PC turns on" + (": while the hub is off, you can't control the group"
                                                                if cfg["ROLE"] == "hub" else ""),
               "turn it on: monmine autostart hub on" if cfg["ROLE"] == "hub" else
               "turn it on on the hub: monmine → P Each PC → this PC (or the web dashboard)")


def check_network(r, cfg):
    r.section("Network")
    ips = mm.local_ipv4s()
    if not ips:
        r.bad("this PC has no network address", "connect it to your Wi-Fi or router")
        return
    r.ok("addresses: %s" % ", ".join(ips))
    if mm.mac_local_network_blocked():
        r.bad("macOS blocks Terminal from your local network (this check and setup can't reach other PCs)",
              "System Settings > Privacy & Security > Local Network > turn on Terminal. "
              "(The background miner itself isn't affected.)")
    if mm.IS_WINDOWS:
        cats = powershell("Get-NetConnectionProfile | ForEach-Object { $_.Name + '=' + $_.NetworkCategory }")
        public = [line.split("=")[0] for line in cats.splitlines() if line.strip().endswith("=Public")]
        if public and cfg["ROLE"] == "hub":
            r.warn("network '%s' is set to Public" % public[0],
                   "MONMINE's firewall rule still allows your local network, but if PCs can't join: "
                   "Settings > Network > Properties > Private")


def check_firewall(r, cfg):
    port = cfg["HUB_PORT"]
    system = platform.system()
    if system == "Darwin":
        fw = "/usr/libexec/ApplicationFirewall/socketfilterfw"
        state = output([fw, "--getglobalstate"]).lower()
        if "enabled" not in state:
            r.ok("macOS firewall is off: other PCs can reach this hub")
            return
        if "enabled" in output([fw, "--getblockall"]).lower():
            r.bad("macOS firewall blocks ALL incoming connections, so other PCs can't reach this hub",
                  "System Settings > Network > Firewall > Options > uncheck 'Block all incoming connections'")
            return
        py = os.path.realpath(sys.executable)
        app = os.path.join(sys.base_prefix, "Resources/Python.app/Contents/MacOS/Python")
        blocked = [p for p in (py, app) if os.path.exists(p) and "block" in output([fw, "--getappblocked", p]).lower()
                   and "not" not in output([fw, "--getappblocked", p]).lower()]
        if blocked:
            r.bad("macOS firewall blocks Python, so other PCs can't reach this hub",
                  "run: monmine firewall   (it allows MONMINE through the macOS firewall)")
        else:
            r.ok("macOS firewall is on and allows MONMINE")
    elif mm.IS_WINDOWS:
        rules = powershell("(Get-NetFirewallRule -DisplayName 'MONMINE hub*' -ErrorAction SilentlyContinue | "
                           "Where-Object Enabled -eq 'True').Count").strip()
        if rules.isdigit() and int(rules) >= 2:
            r.ok("Windows firewall allows MONMINE (TCP %s, UDP %d)" % (port, mm.DISCOVERY_PORT))
        else:
            r.bad("the Windows firewall rules for the hub are missing", "run: monmine firewall")
    else:
        if os.geteuid() != 0:
            r.info("(run 'sudo monmine doctor' to also check the Linux firewall)")
            return
        ufw = output(["ufw", "status"])
        if "Status: active" in ufw:
            if "8080:8089/tcp" in ufw or "%s/tcp" % port in ufw:
                r.ok("ufw firewall allows MONMINE")
            else:
                r.bad("ufw firewall is on and blocks the hub port", "run: monmine firewall")
        else:
            r.ok("no active Linux firewall in the way")


def check_hub_self(r, cfg):
    r.section("Hub (this PC)")
    port = cfg["HUB_PORT"]
    try:
        mm.http_json("http://127.0.0.1:%s/api/ping" % port, timeout=3)
        r.ok("hub is running on port %s" % port)
    except Exception:
        r.bad("the hub isn't answering on port %s" % port,
              "start it: monmine start   (if that doesn't help: monmine logs)")
        return False
    seen = [h for h in mm.discover_hubs(timeout=1.5, scan=False) if h.get("port") == int(port)]
    if seen:
        r.ok("new PCs can find it automatically (network discovery answers)")
    else:
        r.warn("discovery didn't answer",
               "new PCs can still join with [J] Join a group by address: %s" % mm.hub_addresses().split()[0])
    check_firewall(r, cfg)
    r.info("other PCs join with:  %s  (PIN %s)" % (" or ".join(mm.hub_addresses().split()[:2]),
                                                   cfg["GROUP_PIN"] or "?"))
    return True


def hub_clock_drift(cfg):
    """Seconds this PC's clock is off from the hub's (None if unknown)."""
    for a in cfg["HUB_ADDRS"].split():
        try:
            with urllib.request.urlopen("http://%s:%s/api/ping" % (a, cfg["HUB_PORT"]), timeout=3) as resp:
                d = resp.headers.get("Date")
            if d:
                return time.time() - email.utils.parsedate_to_datetime(d).timestamp()
        except Exception:
            continue
    return None


def check_hub_link(r, cfg):
    r.section("Connection to the hub")
    try:
        hello = mm.hub_call(cfg, "/api/hello", timeout=4)
        r.ok("connected to “%s” (%s)" % (hello.get("group", "?"), mm._last_good.get("addr", "")))
    except PermissionError:
        r.bad("the hub doesn't accept this PC's group key (the hub was set up again?)",
              "run: monmine setup   → join the group again with the PIN")
        return False
    except Exception as e:
        r.bad("can't reach the hub (%s)" % e)
        print("     %slooking for it on the network…%s" % (DIM, RESET), end="\r", flush=True)
        found = mm.discover_hubs()
        print(" " * 40, end="\r")
        mine = [h for h in found if h["name"] == cfg["GROUP_NAME"]]
        if mine:
            h = mine[0]
            r.info("found “%s” at %s:%s; MONMINE switches to it by itself within 2 minutes" %
                   (h["name"], h["addr"], h["port"]))
            mm.save_values(mm.CONF, {"HUB_ADDRS": " ".join(h["addrs"]), "HUB_PORT": str(h["port"])})
            r.info("(saved the new address now)")
        elif found:
            r.info("found other groups: %s" % ", ".join("“%s”" % h["name"] for h in found))
        else:
            r.info("no hub found. Is the hub PC on, awake and on the same Wi-Fi/router?")
            r.info("on the hub PC run 'monmine doctor': it checks its firewall")
        r.info("this PC keeps mining with the last settings it got from the hub")
        return False
    drift = hub_clock_drift(cfg)
    if drift is not None and abs(drift) > 300:
        r.warn("this PC's clock is %d minutes off" % (abs(drift) // 60),
               "turn on 'Set time automatically' (wrong clocks can break secure pool connections)")
    return True


def check_pool(r, cfg, group):
    r.section("Mining pool")
    wallet = group.get("WALLET", "")
    wallet_ok, why = mm.check_address(wallet) if wallet else (False, "no wallet yet")
    if wallet_ok:
        r.ok("wallet %s…%s is valid" % (wallet[:6], wallet[-6:]))
    else:
        r.bad("wallet problem: %s" % why,
              "connect it on the hub: monmine → Wallet & pool, or paste it on your phone at http://%s:%s"
              % (cfg["HUB_ADDRS"].split()[0] if cfg["HUB_ADDRS"] else mm.lan_ip(), cfg["HUB_PORT"]))
    pools = [(group.get("POOL_URL", ""), group.get("POOL_TLS", "true"))]
    if group.get("BACKUP_POOL_URL"):
        pools.append((group["BACKUP_POOL_URL"], group.get("BACKUP_POOL_TLS", "true")))
    good = 0
    for i, (url, tls) in enumerate(pools):
        if not url:
            continue
        ok, msg = mm.pool_check(url, tls, wallet if wallet_ok else None)
        label = "backup pool " if i else "pool "
        if ok:
            good += 1
            r.ok("%s%s %s" % (label, url, msg))
        elif i:
            r.warn("%s%s: %s" % (label, url, msg))
        else:
            r.bad("%s%s: %s" % (label, url, msg),
                  "school/office/public Wi-Fi often blocks mining. Try your home network, "
                  "or pick another pool on the hub (monmine wallet)")
    return good > 0


DEFENDER_FIX = ("Windows Security > Virus & threat protection > Protection history: click the xmrig.exe "
                "entry > Actions > Allow on device (or Restore), then run: monmine start")


def defender_detections():
    """Windows Security detections that hit MONMINE's folder: [(threat name, file)]."""
    ps = ("Get-MpThreatDetection -ErrorAction SilentlyContinue | ForEach-Object { $d = $_; "
          "Get-MpThreat -ThreatID $d.ThreatID -ErrorAction SilentlyContinue | ForEach-Object { "
          "foreach ($r in $d.Resources) { $_.ThreatName + '|' + $r } } }")
    out = mm._quiet_output(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps]) or ""
    home = mm.HOME.lower()
    hits = []
    for line in out.splitlines():
        name, _, res = line.strip().partition("|")
        if res and home in res.lower() and (name, res) not in hits:
            hits.append((name, res.split("->")[-1].replace("file:_", "")))
    return hits


def check_defender(r):
    if not mm.IS_WINDOWS:
        return
    hits = defender_detections()
    gone = not os.path.exists(mm.XMRIG_BIN)
    if gone:
        r.bad("the miner (xmrig.exe) is missing: Windows Security probably removed it", DEFENDER_FIX)
    for name, res in hits[:3]:
        if "winring0" in name.lower() or "winring0" in res.lower():
            r.info("Windows Security flagged the old WinRing0 driver (%s). MONMINE no longer uses it "
                   "and removes it by itself; that entry can be ignored." % name)
        elif not gone:
            r.warn("Windows Security reported the miner as %s" % name,
                   "every Monero miner is reported like this. If mining stops: " + DEFENDER_FIX)
    if not gone and not hits:
        r.ok("Windows Security isn't blocking the miner")


def check_mining(r, cfg):
    r.section("Mining on this PC")
    check_defender(r)
    agent = mm.read_json(os.path.join(mm.RUN_DIR, "agent.json"), {}) or {}
    if not agent or time.time() - agent.get("at", 0) > 90:
        if leftover_xmrig():
            r.bad("XMRig is still running although MONMINE is stopped",
                  "run: monmine stop   (it stops the miner too; or restart the PC)")
        r.bad("MONMINE's background service isn't running",
              "run: monmine start   (it also starts by itself when the PC boots)")
        return
    r.ok("background service running · %s" % agent.get("status", ""))
    if agent.get("power_w"):
        r.info("power while mining: about %.0f W (%s), %.2f kWh a day · mode: %s" % (
            agent["power_w"], "measured" if agent.get("power_src") == "measured" else "estimated from the CPU",
            agent["power_w"] * 24 / 1000, mm.mode_label(agent.get("mode") or "full", agent.get("mode_now"))))
    awake = agent.get("awake") or "plugged"
    r.info("stay awake: %s (%s) · change on the hub: monmine → P Each PC" % (mm.AWAKE.get(awake, mm.AWAKE["plugged"])[0].lower(),
                                                                mm.AWAKE.get(awake, mm.AWAKE["plugged"])[1]))
    if awake != "always" and cfg.get("LAPTOP") == "1" and platform.system() == "Darwin":
        r.info("MacBooks sleep when the lid closes. To keep mining with it closed, on the hub: monmine awake always %s"
               % cfg["WORKER_NAME"])
    if not agent.get("mining"):
        return
    try:
        s = mm.http_json("http://127.0.0.1:%s/2/summary" % cfg["API_PORT"], token=cfg["API_TOKEN"], timeout=3)
    except Exception:
        r.warn("XMRig is starting…")
        return
    hr = ((s.get("hashrate") or {}).get("total") or [0])[0] or 0
    res = s.get("results") or {}
    good, total = res.get("shares_good", 0), res.get("shares_total", 0)
    up = s.get("uptime", 0)
    conn = s.get("connection") or {}
    hp = s.get("hugepages") or [0, 0]
    if hr > 0:
        t = mm.xmrig_threads(cfg["API_PORT"], cfg["API_TOKEN"])
        r.ok("hashing at %s on %d thread%s" % (mm.fmt_hr(hr), t, "" if t == 1 else "s"))
    elif not conn.get("pool") and up > 60:
        pass  # no pool connection = no work to hash; reported just below
    elif up < 120:
        r.warn("XMRig is warming up (preparing the RandomX dataset, up to a minute)")
    else:
        r.bad("XMRig runs but isn't hashing", "see: monmine logs")
    if conn.get("pool"):
        r.ok("connected to %s · shares accepted %d / %d" % (conn["pool"], good, total))
        if total >= 10 and good < total * 0.9:
            r.warn("many rejected shares", "usually a bad network or an overloaded PC; see monmine logs")
    elif up > 60:
        r.bad("XMRig isn't connected to the pool", last_pool_error() or "see: monmine logs")
    if isinstance(hp, list) and len(hp) == 2 and hp[1]:
        if hp[0] < hp[1]:
            r.info("huge pages %d/%d in use (more = faster; a reboot usually frees enough)" % (hp[0], hp[1]))
        else:
            r.ok("huge pages: all %d in use · XMRig holds %.1f GB RAM" % (hp[1], mm.miner_mem_mb(s) / 1024.0))


def last_pool_error():
    try:
        with open(mm.LOG_FILE, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 20000))
            lines = f.read().decode(errors="ignore").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        low = line.lower()
        if " net " in low and any(w in low for w in ("error", "failed", "timed out", "refused", "rejected")):
            return "last pool message: " + line.split("net", 1)[-1].strip()[:110]
    return ""


def check_group(r, cfg):
    r.section("Group")
    try:
        d = mm.hub_call(cfg, "/api/stats", timeout=4)
    except Exception:
        r.info("(group details need the hub)")
        return
    nodes = d.get("nodes", [])
    online = [n for n in nodes if n.get("online")]
    r.ok("%d of %d PCs online · %s total" % (len(online), len(nodes), mm.fmt_hr((d.get("total") or [0])[0])))
    for n in nodes:
        if not n.get("online") and "PIN again" in n.get("status", ""):
            r.warn("%s still uses the old group key" % n["name"],
                   "open monmine on %s: it asks for the PIN and joins again" % n["name"])
        elif not n.get("online"):
            r.warn("%s is offline (last seen %s ago)" % (n["name"], mm.fmt_uptime(n.get("last_seen", 0))),
                   "switch it on, or remove it: monmine → Settings → Remove offline PCs")
    bal = d.get("balance")
    if isinstance(bal, dict):
        r.ok("pool says: %s pending, %s paid to your wallet so far" % (
            mm.fmt_xmr(bal.get("pending_xmr", 0)), mm.fmt_xmr(bal.get("paid_xmr", 0))))
    if d.get("join_locked"):
        r.warn("joining is paused after too many wrong PINs", "wait an hour, or restart MONMINE on the hub")


def run():
    cfg = mm.load()
    tui.clear() if tui.TTY else None
    print("\n  %s MONMINE %s %sCheck everything%s" % ("\033[48;5;208m\033[38;5;16m" if tui.COLOR else "", RESET,
                                                   BOLD, RESET))
    r = Report()
    check_pc(r, cfg)
    if not mm.configured():
        r.bad("MONMINE isn't set up on this PC yet", "run: monmine")
        return 1
    check_network(r, cfg)
    if cfg["ROLE"] == "hub":
        hub_ok = check_hub_self(r, cfg)
        group = {k: cfg.get(k, "") for k in ("WALLET", "POOL_URL", "POOL_TLS", "BACKUP_POOL_URL", "BACKUP_POOL_TLS")}
    else:
        hub_ok = check_hub_link(r, cfg)
        group = (mm.read_json(mm.STATE_FILE, {}) or {}).get("group") or {}
        if not group:
            r.warn("this PC hasn't received the group's wallet yet", "it gets it at the first contact with the hub")
    if group:
        check_pool(r, cfg, group)
    check_mining(r, cfg)
    if hub_ok:
        check_group(r, cfg)
    print()
    if r.problems:
        print("  %s%d problem%s found.%s Fix the ✗ lines above (→ shows how), then run 'monmine doctor' again."
              % (RED + BOLD, r.problems, "" if r.problems == 1 else "s", RESET))
    elif r.warnings:
        print("  %sMining works.%s The ! lines are worth a look." % (GREEN + BOLD, RESET))
    else:
        print("  %sEverything works. Happy digging! 🥔⛏%s" % (GREEN + BOLD, RESET))
    print()
    return 1 if r.problems else 0


if __name__ == "__main__":
    sys.exit(run())
