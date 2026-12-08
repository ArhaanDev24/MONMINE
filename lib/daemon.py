#!/usr/bin/env python3
"""MONMINE daemon — runs on every PC as a boot service.

agent : keeps XMRig running with the group's wallet/pool, reports stats to the
        hub every 15 s, follows the group's start/stop switch, rests laptops
        on battery, and finds the hub again if its address changes. If the hub
        is unreachable it keeps mining with the last known settings.
hub   : (first PC only) serves the group: PIN joining, check-ins, stats,
        start/stop, the web dashboard, and answers LAN discovery so new PCs
        find it by themselves.
"""
import collections
import hmac
import json
import math
import os
import platform
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mm  # noqa: E402
import pixel  # noqa: E402
import tune  # noqa: E402

CHECKIN_EVERY = 15
NODE_TIMEOUT = 60        # a node is "offline" after this many seconds without a check-in
REDISCOVER_AFTER = 120   # members look for a moved hub after this long without contact
OFFLINE_FILE = os.path.join(mm.RUN_DIR, "offline.json")  # hashes mined while the hub was off
GROUP_KEYS = ("WALLET", "POOL_URL", "POOL_TLS", "BACKUP_POOL_URL", "BACKUP_POOL_TLS",
              "DONATE_LEVEL", "CPU_PRIORITY", "UPDATE_TO", "MODE", "POWER_PRICE", "CURRENCY",
              "AWAKE", "EFFICIENT", "AUTOSTART")
UPDATE_CHECK_EVERY = 6 * 3600   # ask GitHub for a new MONMINE version this often
UPDATE_RETRY = 1800             # a failed self-update is retried after 30 min
# PIN guessing limits
IP_FAILS, IP_WINDOW = 5, 600          # 5 wrong PINs from one address → blocked 10 min
ALL_FAILS, ALL_WINDOW = 20, 3600      # 20 wrong PINs in total → joining paused 1 hour


NODE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def text(v, n):
    """A PC's own text (name, status…) without control characters (no terminal escapes)."""
    return CONTROL.sub("", str(v if v is not None else ""))[:n]


def num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return f if math.isfinite(f) and f >= 0 else 0.0


def clean_stats(st):
    """A PC's miner stats with only the fields and types the hub uses (it shows them
    on the web page, so nothing else gets through)."""
    if not isinstance(st, dict):
        return None
    hr = st.get("hashrate") if isinstance(st.get("hashrate"), (list, tuple)) else []
    hp = st.get("hugepages")
    return {"hashrate": ([num(h) for h in hr[:3]] + [0.0, 0.0, 0.0])[:3],
            "shares_good": int(num(st.get("shares_good"))), "shares_total": int(num(st.get("shares_total"))),
            "uptime": int(num(st.get("uptime"))), "threads": int(num(st.get("threads"))),
            "mem_mb": num(st.get("mem_mb")), "pool": text(st.get("pool"), 120), "rx": text(st.get("rx"), 10),
            "hugepages": [int(num(x)) for x in hp[:2]] if isinstance(hp, (list, tuple))
            else hp if isinstance(hp, bool) else None}


def die_with_parent():
    """Linux: XMRig gets SIGTERM if the daemon dies, even when it's killed hard."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, int(signal.SIGTERM))  # PR_SET_PDEATHSIG
    except Exception:
        pass


def log(msg):
    sys.stdout.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    sys.stdout.flush()


# ═════════════════════════════════════════════════════════════════════════════
#  HUB
# ═════════════════════════════════════════════════════════════════════════════
class Hub:
    def __init__(self, cfg):
        self.port = int(cfg["HUB_PORT"] or 8080)
        self._addrs, self._addrs_at = "", 0
        self.cfg = cfg
        self.lock = threading.Lock()
        state = mm.read_json(mm.HUB_FILE, {}) or {}
        self.mining = state.get("mining", True)
        self.nodes = state.get("nodes", {})
        self.first_share = state.get("first_share", False)
        self.events = collections.deque(state.get("events", [])[-30:], maxlen=30)
        # estimated XMR mined by the group: every check-in adds hashrate × time since the last one
        self.mined = state.get("mined") or {"total": 0.0, "today": 0.0, "day": "", "since": time.time()}
        self.started = time.time()
        self.balance, self.balance_wallet = None, ""
        self.network = None
        self.price = None  # 1 XMR in the group's currency
        self.ext_at = 0
        self.fails = {}       # ip -> [timestamps]
        self.all_fails = []   # timestamps
        self.join_lock = threading.Lock()

    # ── state ───────────────────────────────────────────────────────────────
    def reload(self):
        self.cfg = mm.load()  # wallet/pool/PIN edits apply without a restart
        return self.cfg

    def group_settings(self):
        c = self.reload()
        return {k: c[k] for k in GROUP_KEYS}

    def save(self):
        with self.lock:
            mm.write_json(mm.HUB_FILE, {"mining": self.mining, "nodes": self.nodes, "mined": self.mined,
                                        "first_share": self.first_share, "events": list(self.events)})

    def event(self, kind, text):
        self.events.append({"t": time.time(), "kind": kind, "text": text})
        log(text)

    # ── joining with the PIN ────────────────────────────────────────────────
    def join(self, ip, body):
        # Count the try BEFORE checking the PIN, under a lock: the server is threaded,
        # so parallel guesses must not all pass the limit check before any is counted.
        with self.join_lock:
            now = time.time()
            self.all_fails = [t for t in self.all_fails if now - t < ALL_WINDOW]
            mine = [t for t in self.fails.get(ip, []) if now - t < IP_WINDOW]
            self.fails[ip] = mine
            if len(self.all_fails) >= ALL_FAILS:
                wait = int((ALL_WINDOW - (now - self.all_fails[0])) / 60) + 1
                return 429, {"error": "too many wrong PINs on this network; joining is paused for %d min "
                                      "(or restart MONMINE on the hub PC)" % wait}
            if len(mine) >= IP_FAILS:
                wait = int((IP_WINDOW - (now - mine[0])) / 60) + 1
                return 429, {"error": "too many wrong PINs; try again in %d min" % wait}
            mine.append(now)
            self.all_fails.append(now)
        pin = mm.normalize_pin(body.get("pin"))
        cfg = self.reload()
        if not cfg["GROUP_PIN"] or not hmac.compare_digest(pin.encode(), cfg["GROUP_PIN"].encode()):
            time.sleep(1)
            left = IP_FAILS - len(mine)
            if left <= 0:
                return 403, {"error": "wrong PIN; too many tries, wait 10 minutes"}
            return 403, {"error": "wrong PIN (%d tr%s left)" % (left, "y" if left == 1 else "ies")}
        with self.join_lock:  # right PIN: this try doesn't count
            self.fails.pop(ip, None)
            if now in self.all_fails:
                self.all_fails.remove(now)
        return 200, {"secret": cfg["GROUP_SECRET"], "group": cfg["GROUP_NAME"],
                     "wallet": self.masked_wallet(), "pool": cfg["POOL_URL"], "names": self.names()}

    def join_locked(self):
        now = time.time()
        recent = [t for t in self.all_fails if now - t < ALL_WINDOW]
        return len(recent) >= ALL_FAILS

    def hub_only_text(self):
        me = next((n.get("name") for n in self.nodes.values() if n.get("is_hub")), None) or "the hub PC"
        return ("Mining settings are changed on the hub (%s): run monmine there, or open http://%s:%s on your phone."
                % (me, mm.lan_ip(), self.port))

    def masked_wallet(self):
        w = self.cfg["WALLET"]
        return w[:6] + "…" + w[-6:] if w else ""

    # ── check-ins from every PC ─────────────────────────────────────────────
    def checkin(self, ip, body):
        node_id = str(body.get("id", ""))
        if not NODE_ID_RE.match(node_id):
            raise ValueError("missing or invalid id")
        stats = clean_stats(body.get("stats"))
        self.refresh_external()
        with self.lock:
            name = self.unique_name(node_id, text(body.get("name") or "PC", 40).strip() or "PC")
            new = node_id not in self.nodes
            n = self.nodes.setdefault(node_id, {"first_seen": time.time()})
            offline_xmr = self.add_offline(n, body.get("offline"), stats)
            if not offline_xmr:  # (the offline report already covers the gap)
                self.add_mined(n, stats, bool(body.get("mining")))
            n.update({
                "name": name, "ip": ip, "os": text(body.get("os"), 20),
                "cpu": text(body.get("cpu"), 80), "ram_mb": int(num(body.get("ram_mb"))),
                "mining": bool(body.get("mining")), "status": text(body.get("status"), 120),
                "laptop": bool(body.get("laptop")), "battery": bool(body.get("battery")),
                "stats": stats, "last_seen": time.time(), "version": text(body.get("version"), 20),
                "latest": text(body.get("latest"), 20),
                "mode_now": text(body.get("mode_now"), 10),
                "awake_now": text(body.get("awake"), 10),
                "power_w": min(5000.0, num(body.get("power_w"))),
                "power_src": "measured" if body.get("power_src") == "measured" else "estimated",
                "efficient_now": bool(body.get("efficient")), "tuning": bool(body.get("tuning")),
                "autostart_now": body.get("autostart") if body.get("autostart") in (True, False) else None,
                "is_hub": bool(body.get("hub")),
            })
            req = str(body.get("awake_req", "") or "")
            if new and (req in mm.AWAKE or req == "group"):
                n["awake"] = "" if req == "group" else req  # chosen in setup; the PC sends it once
            pc_mode, pc_awake, pc_eff = n.get("mode", ""), n.get("awake", ""), n.get("efficient", "")
            pc_auto = n.get("autostart", "")
            paused = bool(n.get("paused"))
        if new:
            self.event("join", "%s joined the dig!" % n["name"])
        if offline_xmr:
            self.event("share", "%s mined about %s while the hub was off" % (
                n["name"], mm.fmt_xmr(offline_xmr) if offline_xmr >= 0.0001 else "%.8f XMR" % offline_xmr))
        if stats and (stats.get("shares_good") or 0) > 0 and not self.first_share:
            self.first_share = True
            self.event("share", "First share found by %s! The potato cracks." % n["name"])
        self.save()
        return {"mining": self.mining and not paused, "group": self.group_settings(), "group_name": self.cfg["GROUP_NAME"],
                "name": name, "mode": pc_mode, "awake": pc_awake, "efficient": pc_eff, "autostart": pc_auto}

    def old_key(self, node_id):
        """A PC we know still uses the group's previous key (the hub was set up
        again): show that instead of plain 'offline'."""
        with self.lock:
            if node_id in self.nodes:
                self.nodes[node_id]["old_key_at"] = time.time()

    def unique_name(self, node_id, name):
        """Every PC needs its own name, or the pool merges them into one worker
        (two Mac minis both called "Mac-mini"). Call with self.lock held."""
        now = time.time()
        for other_id, o in list(self.nodes.items()):
            if other_id != node_id and o.get("name", "").lower() == name.lower() \
                    and now - o.get("last_seen", 0) > NODE_TIMEOUT * 10:
                del self.nodes[other_id]  # same PC set up again (new id); drop the old entry
        taken = {o.get("name", "").lower() for i, o in self.nodes.items() if i != node_id}
        base, k = name, 2
        while name.lower() in taken:
            suffix = "-%d" % k
            name = base[:24 - len(suffix)] + suffix
            k += 1
        return name

    def names(self):
        with self.lock:
            return [{"id": i, "name": n.get("name", "")} for i, n in self.nodes.items()]

    def refresh_external(self):
        """Network difficulty, XMR price and pool balance, at most every 2 minutes (in the background)."""
        now = time.time()
        if now - self.ext_at > 120:
            self.ext_at = now
            threading.Thread(target=self._fetch_external, args=(self.cfg["WALLET"], self.cfg["POOL_URL"]),
                             daemon=True).start()

    def add_mined(self, n, stats, mining):
        """Add what this PC mined since its last check-in (call with the lock held)."""
        now = time.time()
        dt = now - n.get("last_seen", now)
        day = time.strftime("%Y-%m-%d")
        if self.mined.get("day") != day:
            self.mined["day"], self.mined["today"] = day, 0.0
        if not (stats and mining and self.mining and self.network) or not 0 < dt <= 120:
            return  # a PC that was away for longer doesn't get credited for the gap
        hr = [float(h or 0) for h in (list(stats.get("hashrate") or []) + [0, 0, 0])[:3]]
        x = (mm.xmr_per_day(hr[1] or hr[0] or hr[2], self.network) or 0.0) * dt / 86400.0
        n["mined"] = n.get("mined", 0.0) + x
        self.mined["total"] = self.mined.get("total", 0.0) + x
        self.mined["today"] = self.mined.get("today", 0.0) + x

    def add_offline(self, n, off, stats):
        """Credit what a PC mined while it couldn't reach the hub (hub switched off).
        The PC counts its hashes meanwhile and sends them once; implausible numbers
        are ignored. Returns the XMR credited (call with the lock held)."""
        if not isinstance(off, dict) or not self.network:
            return 0.0
        try:
            hashes, secs, since = float(off.get("hashes") or 0), float(off.get("secs") or 0), float(off.get("since") or 0)
        except (TypeError, ValueError):
            return 0.0
        now = time.time()
        if not (0 < secs <= 30 * 86400 and hashes > 0) or since > now or since < now - 31 * 86400:
            return 0.0
        hr_now = [float(h or 0) for h in (list((stats or {}).get("hashrate") or []) + [0, 0, 0])[:3]]
        if hashes / secs > 2 * max(hr_now) + 10000:
            return 0.0  # faster than this PC can mine: ignore
        x = (mm.xmr_per_day(hashes / secs, self.network) or 0.0) * secs / 86400.0
        n["mined"] = n.get("mined", 0.0) + x
        self.mined["total"] = self.mined.get("total", 0.0) + x
        midnight = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
        today_part = min(1.0, max(0.0, (now - max(since, midnight)) / max(1.0, now - since)))
        self.mined["today"] = self.mined.get("today", 0.0) + x * today_part
        return x

    def stats(self):
        now = time.time()
        self.refresh_external()
        nodes, total = [], [0.0, 0.0, 0.0]
        with self.lock:
            items = list(self.nodes.items())
        for nid, n in items:
            online = now - n.get("last_seen", 0) < NODE_TIMEOUT
            st = n.get("stats") or {}
            hr = (st.get("hashrate") or [0, 0, 0]) if online else [0, 0, 0]
            hr = [float(h or 0) for h in (list(hr) + [0, 0, 0])[:3]]
            for i in range(3):
                total[i] += hr[i]
            if not online and now - n.get("old_key_at", 0) < NODE_TIMEOUT:
                status = "needs the PIN again: open monmine on that PC"
            elif not online:
                status = "offline"
            elif not self.mining:
                status = "napping (group paused)"
            elif n.get("paused"):
                status = "paused on the hub"
            else:
                status = n.get("status") or ""
            nodes.append({
                "id": nid, "name": n.get("name"), "ip": n.get("ip"), "os": n.get("os"),
                "cpu": n.get("cpu"), "online": online, "version": n.get("version", ""),
                "mining": bool(online and self.mining and n.get("mining")),
                "laptop": n.get("laptop", False), "battery": bool(online and n.get("battery")),
                "status": status, "hashrate": hr,
                "shares_good": st.get("shares_good", 0), "shares_total": st.get("shares_total", 0),
                "uptime": st.get("uptime", 0) if online else 0, "threads": st.get("threads", 0),
                "pool": st.get("pool", ""), "last_seen": int(now - n.get("last_seen", 0)),
                "first_seen": n.get("first_seen", 0),
                "xmr_day": mm.xmr_per_day(hr[2] or hr[1] or hr[0], self.network),
                "mode": n.get("mode") or self.cfg.get("MODE") or "", "pc_mode": n.get("mode", ""),
                "mode_now": n.get("mode_now", ""),
                "awake": n.get("awake_now") or n.get("awake") or self.cfg.get("AWAKE") or "plugged",
                "pc_awake": n.get("awake", ""),
                "mined": n.get("mined", 0.0),
                "efficient": bool(n.get("efficient_now")), "pc_efficient": n.get("efficient", ""),
                "tuning": bool(online and n.get("tuning")),
                "hub": bool(n.get("is_hub")), "autostart": n.get("autostart_now"),
                "pc_autostart": n.get("autostart", ""), "paused": bool(n.get("paused")),
                "mem_mb": st.get("mem_mb", 0), "rx": st.get("rx", ""), "hugepages": st.get("hugepages"),
            })
            nd = nodes[-1]
            watts = n.get("power_w", 0.0) if nd["mining"] else 0.0
            nd.update(self.money(watts, nd["xmr_day"]), power_src=n.get("power_src", "estimated"))
            # hashes per watt: only from measured power (an estimate would just restate the model)
            nd["hpw"] = round(hr[0] / watts, 1) if watts and hr[0] and nd["power_src"] == "measured" else None
        # stable order: the PC that joined first stands closest to the potato
        nodes.sort(key=lambda n: n["first_seen"])
        for i, n in enumerate(nodes):  # distinct helmet/shirt colours in join order
            n["outfit"] = i % len(pixel.OUTFITS)
        group_xmr = mm.xmr_per_day(total[2] or total[1] or total[0], self.network)
        power = self.money(sum(n["power_w"] for n in nodes), group_xmr)
        return {
            "power": dict(power, currency=self.cfg.get("CURRENCY") or "USD",
                          price_set=bool(self.power_price()), xmr_price=self.price),
            "mode": self.cfg.get("MODE") or "",
            "awake": self.cfg.get("AWAKE") or "",
            "efficient": self.cfg.get("EFFICIENT") == "1",
            "autostart": self.cfg.get("AUTOSTART") != "0",
            "group": self.cfg["GROUP_NAME"], "mining": self.mining, "nodes": nodes, "total": total,
            "online": sum(1 for n in nodes if n["online"]),
            "wallet": self.masked_wallet(), "pool": self.cfg["POOL_URL"], "wallet_set": bool(self.cfg["WALLET"]),
            "version": mm.VERSION, "latest": self.latest_version(), "update_to": self.cfg.get("UPDATE_TO", ""),
            "balance": self.balance, "hub_uptime": int(now - self.started),
            "xmr_day": mm.xmr_per_day(total[2] or total[1] or total[0], self.network),
            "events": list(self.events)[-10:], "join_locked": self.join_locked(), "now": now,
            "mined": {"total": self.mined.get("total", 0.0),
                      "today": self.mined.get("today", 0.0) if self.mined.get("day") == time.strftime("%Y-%m-%d") else 0.0,
                      "since": self.mined.get("since", now),
                      "rate": (group_xmr or 0.0) / 86400.0 if self.mining else 0.0},
        }

    def power_price(self):
        return num(self.cfg.get("POWER_PRICE"))

    def money(self, watts, xmr_day):
        """Power, energy and money per day for some watts and XMR/day."""
        kwh = watts * 24 / 1000.0
        price = self.power_price()
        cost = kwh * price if price else None
        earn = xmr_day * self.price if (xmr_day is not None and self.price) else None
        profit = earn - cost if (earn is not None and cost is not None) else None
        return {"power_w": round(watts, 1), "kwh_day": round(kwh, 3), "cost_day": cost,
                "earn_day": earn, "profit_day": profit}

    def _fetch_external(self, wallet, pool):
        net = mm.network_stats()
        if net:
            self.network = net
        price = mm.xmr_price(self.cfg.get("CURRENCY") or "USD")
        if price:
            self.price = price
        b = mm.pool_balance(wallet, pool) if wallet else None
        if b is not None:
            # a new wallet's earlier payouts are not a payout now
            if self.balance and self.balance_wallet == wallet and b["paid_xmr"] > self.balance["paid_xmr"] + 1e-9:
                self.event("payout", "Payout received: %s sent to your wallet!"
                           % mm.fmt_xmr(b["paid_xmr"] - self.balance["paid_xmr"]))
                self.save()
            self.balance, self.balance_wallet = b, wallet

    def latest_version(self):
        """Newest MONMINE version any PC in the group has heard of."""
        best = mm.VERSION
        with self.lock:
            for n in self.nodes.values():
                for v in (n.get("latest"), n.get("version")):
                    if v and mm.newer(v, best):
                        best = v
        return best

    def control(self, body):
        if body.get("from_pc"):
            # a joined PC: it may only take itself off the list ('monmine remove');
            # every mining setting is changed on the hub (or the web dashboard it serves)
            if set(body) - {"from_pc", "forget"} or str(body.get("forget", "")) != str(body["from_pc"]):
                return {"error": self.hub_only_text()}
        if body.get("update"):
            # "Update all PCs": every PC (this hub included) updates itself to the
            # newest version and restarts. Only ever installs the official release.
            info = mm.check_update(max_age=0, timeout=8)
            target = info["version"] if info and info.get("version") else self.latest_version()
            if not mm.newer(target, mm.VERSION) and not any(
                    mm.newer(target, n.get("version") or "0") for n in self.nodes.values()):
                return {"ok": True, "message": "Every PC already runs MONMINE %s, the latest version." % mm.VERSION}
            mm.save_values(mm.CONF, {"UPDATE_TO": target})
            self.reload()
            self.event("update", "Updating every PC to MONMINE %s…" % target)
            return {"ok": True, "message": "Every PC updates to MONMINE %s within a minute or two." % target,
                    "version": target}
        if "wallet" in body:
            cfg = self.reload()
            if cfg["WALLET"]:
                # Anyone with the PIN can open the web page, so it may only connect
                # the FIRST wallet; changing it is done on the hub PC itself.
                return {"error": "A wallet is already connected. To change it, use the hub PC: "
                                 "monmine → Wallet & pool."}
            ok, why = mm.check_address(str(body["wallet"])[:400])
            if not ok:
                return {"error": why}
            mm.save_values(mm.CONF, {"WALLET": mm.clean_address(str(body["wallet"]))})
            self.reload()
            self.event("wallet", "Wallet connected! Every PC starts digging for it within 15 seconds.")
            return {"ok": True, "message": why}
        if "mining" in body and body.get("node"):
            node = str(body["node"])
            with self.lock:
                if node not in self.nodes:
                    return {"error": "unknown PC"}
                if body["mining"]:
                    self.nodes[node].pop("paused", None)
                else:
                    self.nodes[node]["paused"] = True
                name = self.nodes[node].get("name", "a PC")
            self.event("control", "%s %s" % (name, "mines again" if body["mining"] else "paused from the hub"))
        elif "mining" in body:
            self.mining = bool(body["mining"])
            self.event("control", "Group mining switched %s" % ("ON" if self.mining else "OFF"))
        if str(body.get("mode") or "") == "always":
            # "Always on": full speed and never sleeps, in the same scope (group or one PC)
            body = dict(body, mode="full", awake="always")
        if "mode" in body:
            mode = str(body.get("mode") or "")
            if mode not in mm.MODES and mode != "":
                return {"error": "unknown mode"}
            node = body.get("node")
            if node:
                with self.lock:
                    if str(node) not in self.nodes:
                        return {"error": "unknown PC"}
                    self.nodes[str(node)]["mode"] = mode
                    name = self.nodes[str(node)].get("name", "a PC")
                self.event("mode", "%s now mines in %s mode" % (name, mm.MODES[mode][0] if mode else "the group's"))
            else:
                mm.save_values(mm.CONF, {"MODE": mode})
                self.reload()
                with self.lock:
                    for n in self.nodes.values():
                        n.pop("mode", None)
                self.event("mode", "All PCs now mine in %s mode" % (mm.MODES[mode][0] if mode else "automatic"))
        if "awake" in body:
            awake = str(body.get("awake") or "")
            if awake not in mm.AWAKE and awake != "":
                return {"error": "unknown sleep setting (use always, plugged or off)"}
            label = mm.AWAKE[awake][0].lower() if awake else "the group's setting"
            node = body.get("node")
            if node:
                with self.lock:
                    if str(node) not in self.nodes:
                        return {"error": "unknown PC"}
                    self.nodes[str(node)]["awake"] = awake
                    name = self.nodes[str(node)].get("name", "a PC")
                self.event("awake", "%s now stays awake: %s" % (name, label))
            else:
                mm.save_values(mm.CONF, {"AWAKE": awake})
                self.reload()
                with self.lock:
                    for n in self.nodes.values():
                        n.pop("awake", None)
                self.event("awake", "All PCs now stay awake: %s" % (label if awake else "while plugged in"))
        if "efficient" in body:
            eff = str(body.get("efficient") if body.get("efficient") is not None else "")
            eff = {"true": "1", "on": "1", "false": "0", "off": "0", "True": "1", "False": "0"}.get(eff, eff)
            if eff not in ("1", "0", ""):
                return {"error": "use on or off"}
            node = body.get("node")
            if node:
                with self.lock:
                    if str(node) not in self.nodes:
                        return {"error": "unknown PC"}
                    self.nodes[str(node)]["efficient"] = eff
                    name = self.nodes[str(node)].get("name", "a PC")
                self.event("power", "%s: save electricity %s" % (name, {"1": "on", "0": "off"}.get(eff, "as the group")))
            else:
                mm.save_values(mm.CONF, {"EFFICIENT": "1" if eff == "1" else ""})
                self.reload()
                with self.lock:
                    for n in self.nodes.values():
                        n.pop("efficient", None)
                self.event("power", "All PCs: save electricity %s" % ("on" if eff == "1" else "off"))
        if "autostart" in body:
            auto = body.get("autostart")
            auto = {True: "1", False: "0", None: "", "true": "1", "on": "1", "false": "0", "off": "0"}.get(auto, str(auto))
            if auto not in ("1", "0", ""):
                return {"error": "use on or off"}
            node = body.get("node")
            if node:
                with self.lock:
                    if str(node) not in self.nodes:
                        return {"error": "unknown PC"}
                    self.nodes[str(node)]["autostart"] = auto
                    name = self.nodes[str(node)].get("name", "a PC")
                self.event("power", "%s: start when it turns on: %s" % (name, {"1": "on", "0": "off"}.get(auto, "as the group")))
            else:  # the group setting is for the joined PCs; the hub keeps its own
                mm.save_values(mm.CONF, {"AUTOSTART": "0" if auto == "0" else ""})
                self.reload()
                with self.lock:
                    for n in self.nodes.values():
                        if not n.get("is_hub"):
                            n.pop("autostart", None)
                self.event("power", "Joined PCs %s when they turn on" % ("start mining" if auto != "0" else "no longer start"))
        if "power_price" in body:
            try:
                price = float(str(body.get("power_price") or "0").replace(",", "."))
                if not math.isfinite(price) or price < 0:
                    raise ValueError
            except ValueError:
                return {"error": "the price must be a number, like 8 or 0.25"}
            cur = str(body.get("currency") or self.cfg.get("CURRENCY") or "USD").strip().upper()[:5]
            if not cur.isalpha():
                return {"error": "the currency must be a code like USD, EUR or INR"}
            mm.save_values(mm.CONF, {"POWER_PRICE": ("%g" % price) if price > 0 else "", "CURRENCY": cur})
            self.reload()
            self.price = None
            self.ext_at = 0  # fetch the XMR price in the new currency now
        if body.get("forget"):
            with self.lock:
                self.nodes.pop(str(body["forget"]), None)
        if body.get("forget_offline"):
            now = time.time()
            with self.lock:
                for nid in [k for k, n in self.nodes.items() if now - n.get("last_seen", 0) > NODE_TIMEOUT]:
                    self.nodes.pop(nid, None)
        self.save()
        return {"mining": self.mining}

    # ── HTTP ────────────────────────────────────────────────────────────────
    def serve(self):
        hub = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "MONMINE"

            def authorized(self):
                got = self.headers.get("Authorization", "")[7:]
                secret = hub.cfg["GROUP_SECRET"]
                ok = bool(secret) and hmac.compare_digest(got.encode(), secret.encode())
                if not ok:
                    time.sleep(1)
                return ok

            def reply(self, code, obj=None, body=None, ctype="application/json"):
                data = body if body is not None else json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def body(self):
                n = int(self.headers.get("Content-Length") or 0)
                if n > 65536 or n < 0:
                    raise ValueError("bad request size")
                body = json.loads(self.rfile.read(n).decode() or "{}") if n else {}
                if not isinstance(body, dict):
                    raise ValueError("expected a JSON object")
                return body

            def do_GET(self):
                path = self.path.split("?")[0]
                if path in ("/", "/index.html"):
                    return self.reply(200, body=PAGE.encode(), ctype="text/html; charset=utf-8")
                if path == "/api/ping":
                    return self.reply(200, hub.beacon())
                if path == "/api/sprites":
                    return self.reply(200, pixel.web_sprites())
                if not self.authorized():
                    return self.reply(401, {"error": "not a member of this group"})
                if path == "/api/stats":
                    return self.reply(200, hub.stats())
                if path == "/api/hello":
                    return self.reply(200, {"group": hub.cfg["GROUP_NAME"], "wallet": hub.masked_wallet(),
                                            "pool": hub.cfg["POOL_URL"]})
                self.reply(404, {"error": "not found"})

            def do_POST(self):
                path = self.path.split("?")[0]
                try:
                    body = self.body()
                    if path == "/api/join":
                        code, obj = hub.join(self.client_address[0], body)
                        return self.reply(code, obj)
                    if not self.authorized():
                        if path == "/api/checkin" and isinstance(body, dict):
                            hub.old_key(str(body.get("id", ""))[:64])
                        return self.reply(401, {"error": "not a member of this group"})
                    if path == "/api/checkin":
                        return self.reply(200, hub.checkin(self.client_address[0], body))
                    if path == "/api/control":
                        return self.reply(200, hub.control(body))
                except (ValueError, TypeError, AttributeError) as e:
                    return self.reply(400, {"error": str(e)})
                self.reply(404, {"error": "not found"})

            def log_message(self, *a):
                pass

        class Server(ThreadingMixIn, HTTPServer):
            daemon_threads = True
            # On Windows SO_REUSEADDR lets two programs share a port; never do that there.
            allow_reuse_address = not mm.IS_WINDOWS

        want = int(self.cfg["HUB_PORT"] or 8080)
        srv = None
        # Another app already on 8080? Use the next free port; discovery tells the
        # other PCs where to find us, so nobody has to type it. Our own port is
        # tried a few times first: right after a restart the old copy may still be
        # letting go of it, and moving would make the other PCs search.
        for port in [want] * 5 + [p for p in range(8080, 8090) if p != want]:
            try:
                srv = Server(("0.0.0.0", port), Handler)
                break
            except OSError as e:
                if port == want:
                    time.sleep(2)
                    continue
                log("port %d is busy (%s)" % (port, e.strerror or e))
        if srv is None:
            log("hub page unavailable: ports 8080-8089 are all in use. This PC keeps mining.")
            return
        self.port = port
        if port != want:
            mm.save_values(mm.CONF, {"HUB_PORT": str(port)})
            self.cfg["HUB_PORT"] = str(port)
            log("port %d was taken, the hub uses port %d instead" % (want, port))
        log("hub listening on port %d (group %s)" % (port, self.cfg["GROUP_NAME"]))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        threading.Thread(target=self.discovery, daemon=True).start()

    def beacon(self):
        """What a PC looking for its hub gets told (no secrets)."""
        now = time.time()
        if now - self._addrs_at > 60:  # Wi-Fi/Ethernet changes: refresh once a minute
            self._addrs_at, self._addrs = now, mm.hub_addresses()
        return {"monmine": "hub", "group": self.cfg["GROUP_NAME"], "port": int(self.port),
                "host": self.cfg["WORKER_NAME"], "addrs": self._addrs, "version": mm.VERSION}

    def discovery(self):
        """Answer 'MONMINE?' broadcasts so new PCs find this hub automatically."""
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("", mm.DISCOVERY_PORT))
        except OSError as e:
            log("discovery disabled: %s" % e)
            return
        while True:
            try:
                data, addr = s.recvfrom(64)
                if data.strip() == b"MONMINE?":
                    s.sendto(json.dumps(self.beacon()).encode(), addr)
            except OSError:
                time.sleep(1)


# ═════════════════════════════════════════════════════════════════════════════
#  AGENT
# ═════════════════════════════════════════════════════════════════════════════
class AutoTune:
    """Finds this PC's best thread count while it mines: each candidate runs for a
    few minutes (the shares still count), then the fastest is kept, and the most
    efficient one for "Save electricity". Runs once, and again after an XMRig update."""
    FILE = os.path.join(mm.RUN_DIR, "autotune.json")
    WARMUP = int(os.environ.get("MONMINE_TUNE_WARMUP", "90"))    # dataset + ramp-up, not counted
    SAMPLE = int(os.environ.get("MONMINE_TUNE_SAMPLE", "240"))   # measured per candidate

    def __init__(self):
        self.state = mm.read_json(self.FILE, None)

    def needed(self, cfg):
        if os.environ.get("MONMINE_NO_AUTOTUNE") == "1":
            return False
        if self.state:
            return True
        last = tune.last_result()
        return not last or last.get("xmrig") != cfg.get("XMRIG_VERSION", "")

    def threads(self, cfg):
        """The thread count to mine with right now (None = auto-tune isn't running)."""
        if not self.state:
            cands = mm.thread_candidates(mm.cpu_topology())
            # first the current setting, as the baseline the result must beat
            cur = str(cfg.get("THREADS") or "")
            first = int(cur) if cur.isdigit() else 0
            self.state = {"cands": [first] + [c for c in cands if c != first], "idx": 0, "results": [],
                          "samples": [], "watts": [], "since": 0, "measured": True}
            log("auto-tune: trying %d thread settings for about %d min while mining"
                % (len(self.state["cands"]), len(self.state["cands"]) * (self.WARMUP + self.SAMPLE + 15) // 60 + 1))
            self.save()
        return self.state["cands"][self.state["idx"]]

    def save(self):
        try:
            mm.write_json(self.FILE, self.state, mode=0o644)
        except OSError:
            pass

    def pause(self):
        """Not at full speed right now (Eco, on battery, group paused): this candidate starts over later."""
        if self.state and self.state["samples"]:
            self.state.update(samples=[], watts=[], since=0)

    def feed(self, started_at, stats, power_w, measured):
        """One check-in's numbers for the running candidate. Returns True when finished."""
        st = self.state
        if not st or time.time() - started_at < self.WARMUP or not stats:
            return False
        hr = (stats.get("hashrate") or [0])[0]
        if not hr:
            return False
        if not st["since"]:
            st["since"] = time.time()
        st["samples"].append(hr)
        if power_w:
            st["watts"].append(power_w)
        st["measured"] = st["measured"] and measured
        if time.time() - st["since"] < self.SAMPLE:
            return False
        sm = st["samples"][len(st["samples"]) // 4:] or st["samples"]
        threads = stats.get("threads") or st["cands"][st["idx"]]
        w = sum(st["watts"]) / len(st["watts"]) if st["watts"] else None
        st["results"].append({"threads": threads, "hr": round(sum(sm) / len(sm), 1),
                              "w": round(w, 1) if w else None, "measured": bool(measured and w),
                              "mem_mb": stats.get("mem_mb", 0)})
        st.update(idx=st["idx"] + 1, samples=[], watts=[], since=0)
        if st["idx"] < len(st["cands"]):
            self.save()
            return False
        results = st["results"]
        fast, eff = tune.save_result(results, "auto-tune", baseline=results[0])
        self.state = None
        try:
            os.remove(self.FILE)
        except OSError:
            pass
        if fast:
            base = results[0]["hr"]
            log("auto-tune done: %d threads at %s%s; most efficient: %d threads"
                % (fast["threads"], mm.fmt_hr(fast["hr"]),
                   " (%+.0f%% vs before)" % ((fast["hr"] / base - 1) * 100) if base else "", eff["threads"]))
        return True


class Agent:
    def __init__(self, hub=None):
        self.hub = hub
        self.proc = None
        self.boot_start, self.boot_want, self.boot_checked = None, None, 0.0
        self.caffeinate = None
        self.config_hash = None
        self.fails = 0
        self.status = "starting"
        self.stopping = False
        self.started_at = 0
        self.hub_ok_at = time.time()
        self.rediscover_at = 0
        self.rediscover_wait = REDISCOVER_AFTER   # grows to 30 min while the hub stays off
        self.hub_down_logged, self.offline_at = False, None
        self.battery = False
        self.key_rejected = False
        self.latest = ""          # newest MONMINE version on GitHub (as far as we know)
        self.update_checked = 0
        self.update_tried = 0
        self.mode, self.mode_now = "", "full"
        self.awake, self.awake_applied, self.awake_held = "plugged", None, None
        self.meter = mm.PowerMeter()
        self.power_w, self.power_src = 0.0, "estimated"
        self.autotune = AutoTune()
        self.efficient = False
        self.eff_threads, self.eff_step_at, self.eff_log = None, 0.0, []   # Save electricity step-down
        self.rx, self.mem_low_since, self.mem_free_since = None, 0.0, 0.0
        self.autotune_threads = None

    def node_id(self):
        nid = mm.read_conf_file(mm.LOCAL_CONF).get("NODE_ID")
        if not nid:
            nid = mm.new_token(16)
            mm.save_values(mm.LOCAL_CONF, {"NODE_ID": nid})
        return nid

    def local_stats(self, cfg):
        if not self.running():
            return None
        try:
            s = mm.http_json("http://127.0.0.1:%s/2/summary" % cfg["API_PORT"], token=cfg["API_TOKEN"], timeout=3)
        except Exception:
            return None
        hr = (s.get("hashrate") or {}).get("total") or [0, 0, 0]
        res = s.get("results") or {}
        stats = {
            "hashrate": [h or 0 for h in hr[:3]], "shares_good": res.get("shares_good", 0),
            "shares_total": res.get("shares_total", 0), "uptime": s.get("uptime", 0),
            "threads": mm.xmrig_threads(cfg["API_PORT"], cfg["API_TOKEN"]),
            "pool": (s.get("connection") or {}).get("pool", ""),
            "mem_mb": mm.miner_mem_mb(s), "hugepages": s.get("hugepages"), "rx": self.rx or "",
        }
        mm.write_json(os.path.join(mm.RUN_DIR, "local_stats.json"), dict(stats, at=time.time()), mode=0o644)
        return stats

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def measure_power(self, cfg, stats):
        """Wall power while mining: measured CPU power where the OS allows it, else estimated."""
        if not self.running() or not stats:
            self.power_w, self.power_src = 0.0, "estimated"
            return
        laptop = cfg.get("LAPTOP") == "1"
        cpu = mm.cpu_name()
        measured = self.meter.read()
        if measured:
            self.power_w, self.power_src = mm.wall_watts(measured, cpu, laptop), "measured"
        else:
            threads = stats.get("threads") or 0
            if not threads:  # XMRig still starting: the threads this mode will use
                n = int(cfg["THREADS"]) if cfg["THREADS"] not in ("", "auto") else (os.cpu_count() or 2)
                threads = max(1, (n * mm.MODES[self.mode_now][2] + 99) // 100)
            self.power_w = mm.estimate_watts(cpu, threads, laptop)
            self.power_src = "estimated"

    def check_memory(self, cfg):
        """RandomX fast mode needs 2.3 GB. Switch to light if the PC runs short of RAM for
        10 minutes, and back to fast once there's plenty again for 30 minutes."""
        if cfg.get("RX_MODE") in ("fast", "light"):
            self.rx = cfg["RX_MODE"]
            return
        if self.rx is None:  # once per start, before XMRig holds any memory
            self.rx = mm.rx_mode(cfg, refresh=not self.running())
            log("RandomX %s mode (%s)" % (self.rx, mm.rx_reason() or "chosen earlier"))
        total, avail, now = mm.ram_mb(), mm.mem_available_mb(), time.time()
        if not total or not avail or not self.running():
            return
        if self.rx == "fast":
            self.mem_free_since = 0.0
            if avail < max(256, total * 0.04):
                self.mem_low_since = self.mem_low_since or now
                if now - self.mem_low_since > 600:
                    self.set_rx("light", "the PC ran short of RAM (%d MB free): light mode leaves 2 GB for your apps" % avail)
            else:
                self.mem_low_since = 0.0
        elif total >= 4000:
            self.mem_low_since = 0.0
            mode, why = mm.rx_choice(cfg, total, avail - 1024, running_mb=mm.RX_LIGHT_MB)
            if mode == "fast":
                self.mem_free_since = self.mem_free_since or now
                if now - self.mem_free_since > 1800:
                    self.set_rx("fast", why)
            else:
                self.mem_free_since = 0.0

    def set_rx(self, mode, why):
        self.rx, self.mem_low_since, self.mem_free_since = mode, 0.0, 0.0
        mm.write_json(mm.RX_FILE, {"mode": mode, "why": why, "at": time.time()}, mode=0o644)
        log("RandomX %s mode: %s" % (mode, why))

    def watch_efficiency(self, stats):
        """Save electricity, with measured power only: if hashes per watt stay 15% below
        the benchmark for 30 minutes (usually heat), use the next smaller thread count
        (at most once an hour)."""
        if not self.efficient:
            self.eff_threads, self.eff_log = None, []
            return
        if self.power_src != "measured" or not stats or not self.running() \
                or time.time() - self.started_at < AutoTune.WARMUP or not self.power_w:
            return
        hr, cur, now = (stats.get("hashrate") or [0])[0], stats.get("threads") or 0, time.time()
        if not hr or not cur:
            return
        self.eff_log = [(t, v) for t, v in self.eff_log if now - t < 1800] + [(now, hr / self.power_w)]
        results = [r for r in (tune.last_result().get("results") or []) if r.get("hr") and r.get("w") and r.get("measured")]
        bench = next((r for r in results if r["threads"] == cur), None)
        if not bench or now - self.eff_log[0][0] < 1700 or now - self.eff_step_at < 3600:
            return
        avg = sum(v for _, v in self.eff_log) / len(self.eff_log)
        if avg < 0.85 * bench["hr"] / bench["w"]:
            lower = sorted(r["threads"] for r in results if r["threads"] < cur)
            if lower:
                self.eff_threads, self.eff_step_at, self.eff_log = lower[-1], now, []
                log("save electricity: %.1f H/W is well below the benchmark's %.1f (heat?): now %d threads"
                    % (avg, bench["hr"] / bench["w"], lower[-1]))

    def top_up_hugepages(self, threads):
        """Linux: make sure enough 2 MB huge pages are reserved for this RandomX mode and
        thread count (only ever raises the number; 'monmine remove' resets it)."""
        if mm.IS_WINDOWS or platform.system() == "Darwin" or not hasattr(os, "geteuid") or os.geteuid() != 0:
            return
        want = mm.hugepages_wanted(self.rx or "fast", threads or os.cpu_count() or 1)
        path = "/proc/sys/vm/nr_hugepages"
        try:
            with open(path) as f:
                cur = int(f.read())
            if cur >= want:
                return
            with open(path, "w") as f:
                f.write(str(want))
            with open(path) as f:
                got = int(f.read())
            log("huge pages: %d of %d reserved%s" % (got, want, "" if got >= want else " (memory is fragmented; a reboot helps)"))
            conf = "/etc/sysctl.d/90-monmine.conf"
            if os.path.exists(conf):
                with open(conf, "w") as f:
                    f.write("vm.nr_hugepages = %d\n" % want)
        except (OSError, ValueError):
            pass

    def start_xmrig(self, cfg, group, threads=None):
        if self.stopping:  # stopping: never start the miner again
            return
        conf = mm.xmrig_config(cfg, group, self.mode_now, efficient=self.efficient, threads=threads, rx=self.rx)
        h = json.dumps(conf, sort_keys=True)
        if self.running() and h == self.config_hash:
            return
        if self.running():
            log("settings changed, restarting XMRig")
            self.stop_xmrig()
        if not os.path.exists(mm.XMRIG_BIN):
            self.status = "XMRig is missing: run 'monmine' and choose Update"
            return
        mm.write_json(mm.XMRIG_CONFIG, conf)
        self.config_hash = h
        self.top_up_hugepages(len(conf["cpu"].get("rx") or []) or os.cpu_count())
        os.makedirs(mm.LOG_DIR, exist_ok=True)
        try:
            if os.path.getsize(mm.LOG_FILE) > 50 * 1024 * 1024:
                os.replace(mm.LOG_FILE, mm.LOG_FILE + ".1")
        except OSError:
            pass
        log("starting XMRig → %s (%s…)" % (group["POOL_URL"], group["WALLET"][:8]))
        self.proc = subprocess.Popen([mm.XMRIG_BIN, "--config=" + mm.XMRIG_CONFIG], cwd=mm.RUN_DIR,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     preexec_fn=die_with_parent if platform.system() == "Linux" else None)
        self.started_at = time.time()

    def stop_xmrig(self):
        if self.running():
            log("stopping XMRig")
            self.proc.terminate()
            try:
                self.proc.wait(15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc = None
        self.config_hash = None

    def battery_ok(self):
        pct = mm.battery_percent()
        return pct is None or pct >= mm.BATTERY_FLOOR

    def battery_status(self):
        if self.awake == "always":
            return "resting: battery below %d%% (plug in to mine)" % mm.BATTERY_FLOOR
        return "resting: on battery (plug in to mine)"

    def set_awake(self, want, laptop):
        """Apply the stay-awake setting when it changes (and once at start)."""
        self.awake = want
        if self.awake_applied is None:  # what was applied before this start (survives restarts)
            self.awake_applied = (mm.read_json(os.path.join(mm.RUN_DIR, "awake.json"), {}) or {}).get("applied", "")
        if want != self.awake_applied:
            ok, label = mm.apply_awake(want, laptop, self.awake_applied)
            log("stay awake: %s%s" % (label.lower(), "" if ok else " (some power settings could not be changed)"))
            self.awake_applied = want
            try:
                mm.write_json(os.path.join(mm.RUN_DIR, "awake.json"), {"applied": want, "at": time.time()}, mode=0o644)
            except OSError:
                pass
        self.keep_awake(laptop)

    def set_autostart(self, want):
        """Start when the PC turns on: switch the service's boot trigger to match the hub's
        setting. Looked at again every 30 minutes, because 'monmine start' or an update
        can switch it back on."""
        if os.environ.get("MONMINE_NO_BOOTSTART"):
            return
        now = time.time()
        if want == self.boot_want and now - self.boot_checked < 1800:
            return
        self.boot_want, self.boot_checked = want, now
        state = mm.boot_start_get()
        if state is None or state == want:
            self.boot_start = state
            return
        self.boot_start = mm.boot_start_set(want)
        if self.boot_start == want:
            log("start when the PC turns on: %s" % ("yes" if want else "no (mines until the PC restarts)"))
        else:
            log("couldn't change whether MONMINE starts when the PC turns on")

    def keep_awake(self, laptop=False):
        """Hold off sleep while this process runs, as the setting allows."""
        want = self.awake
        if platform.system() == "Darwin":
            # caffeinate -s only works on AC power; -i also blocks idle sleep on battery
            flags = {"always": "-ims", "plugged": "-s" if laptop else "-ims"}.get(want)
            if self.awake_held != flags:
                if self.caffeinate:
                    try:
                        self.caffeinate.terminate()
                    except OSError:
                        pass
                    self.caffeinate = None
                if flags:
                    self.caffeinate = subprocess.Popen(["/usr/bin/caffeinate", flags, "-w", str(os.getpid())])
                self.awake_held = flags
        elif mm.IS_WINDOWS:
            import ctypes
            ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
            hold = want == "always" or (want == "plugged" and not (laptop and mm.on_battery()))
            if self.awake_held != hold:
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if hold else 0))
                self.awake_held = hold

    def kill_stale(self):
        """Stop an XMRig left behind by a daemon that was killed hard, so a PC
        never runs two miners."""
        try:
            if mm.IS_WINDOWS:
                subprocess.call(["powershell", "-NoProfile", "-Command",
                                 "Get-Process xmrig -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq '%s' }"
                                 " | Stop-Process -Force" % mm.XMRIG_BIN.replace("'", "''")],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                subprocess.call(["pkill", "-f", "^" + mm.XMRIG_BIN + " --config"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    # ── updates ─────────────────────────────────────────────────────────────
    def check_for_update(self):
        """Every few hours, ask GitHub (in the background) whether there's a new MONMINE."""
        if time.time() - self.update_checked < UPDATE_CHECK_EVERY and self.update_checked:
            return
        self.update_checked = time.time()

        def work():
            info = mm.check_update(max_age=UPDATE_CHECK_EVERY - 60)
            if info and info.get("version"):
                if info["newer"] and info["version"] != self.latest:
                    log("MONMINE %s is available (this PC has %s)" % (info["version"], mm.VERSION))
                self.latest = info["version"]
        threading.Thread(target=work, daemon=True).start()

    def maybe_update(self, target):
        """The hub asked every PC to update ("Update all PCs"). Returns True if this
        PC is busy updating (the daemon restarts itself when done)."""
        if not target or not mm.newer(target, mm.VERSION):
            return False
        if time.time() - self.update_tried < UPDATE_RETRY:
            return False
        self.update_tried = time.time()
        self.status = "updating MONMINE to %s…" % target
        log("updating MONMINE %s → %s (asked by the group)" % (mm.VERSION, target))
        self.stop_xmrig()
        import update
        ok, msg, xmrig_changed = update.run(log)
        log(msg)
        if not ok:
            self.status = "update to %s failed, retrying in 30 min: %s" % (target, msg)
            return False
        got = str(mm._read_release(os.path.join(mm.HOME, "version.json")).get("version") or mm.VERSION)
        if not mm.newer(got, mm.VERSION) and not xmrig_changed:
            log("MONMINE %s isn't available to this PC yet (it has the latest it can get); trying again in 30 min" % target)
            return False
        if xmrig_changed:
            log("installing the new XMRig")
            if mm.IS_WINDOWS:
                cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                       os.path.join(mm.HOME, "windows", "monmine.ps1"), "xmrig"]
            else:
                cmd = [os.path.join(mm.HOME, "bin", "monmine"), "build"]
            try:
                subprocess.call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3600)
            except Exception as e:
                log("XMRig update failed (%s); the old one keeps working" % e)
        self.restart_self()
        return True

    def restart_self(self):
        """Load the new code: replace this process with a fresh copy of the daemon."""
        log("restarting MONMINE with the new version")
        self.stop_xmrig()
        if self.caffeinate:
            try:
                self.caffeinate.terminate()
            except OSError:
                pass
        sys.stdout.flush()
        if mm.IS_WINDOWS:
            # Ask Task Scheduler to start us again once this process has ended.
            flags = 0x00000008 | 0x00000200 | 0x08000000  # detached, new group, no window
            cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                   "Start-Sleep 5; Start-ScheduledTask -TaskName MONMINE"]
            try:
                subprocess.Popen(cmd, creationflags=flags | 0x01000000)  # + break away from the task's job
            except OSError:
                subprocess.Popen(cmd, creationflags=flags)
            os._exit(0)
        os.execv(sys.executable, [sys.executable] + sys.argv)

    def count_offline(self, stats):
        """Hub unreachable: count this PC's hashes, so the hub can add them to the
        mined counter when it's back. Kept in a file, so a restart doesn't lose them."""
        now = time.time()
        hr = float(((stats or {}).get("hashrate") or [0])[0] or 0) if self.running() else 0.0
        if self.offline_at and hr:
            dt = min(now - self.offline_at, 60.0)
            off = mm.read_json(OFFLINE_FILE, {}) or {}
            off = {"hashes": float(off.get("hashes") or 0) + hr * dt, "secs": float(off.get("secs") or 0) + dt,
                   "since": off.get("since") or self.offline_at}
            try:
                mm.write_json(OFFLINE_FILE, off)
            except OSError:
                pass
        self.offline_at = now if hr else None

    def rediscover(self, cfg):
        """The hub's address changed (new IP from the router)? Find it again.
        While the hub stays off, look less and less often (up to every 30 min)."""
        if self.hub or time.time() - self.rediscover_at < self.rediscover_wait:
            return
        self.rediscover_at = time.time()
        self.rediscover_wait = min(1800, self.rediscover_wait * 2)
        for h in mm.discover_hubs():
            try:
                mm.hub_call(dict(cfg, HUB_PORT=str(h["port"])), "/api/hello", addrs=[h["addr"]], timeout=3)
            except Exception:
                continue
            addrs = " ".join(h["addrs"])
            mm.save_values(mm.CONF, {"HUB_ADDRS": addrs, "HUB_PORT": str(h["port"])})
            log("found the hub again at %s" % addrs)
            return

    def step(self):
        cfg = mm.load()
        laptop = cfg.get("LAPTOP") == "1"
        prev = mm.read_json(mm.STATE_FILE, {}) or {}
        self.set_awake(mm.resolve_awake(prev.get("group"), prev.get("pc_awake", "")), laptop)
        self.set_autostart(mm.autostart_on(prev.get("group"), prev.get("pc_autostart", ""), cfg["ROLE"] == "hub"))
        on_batt = laptop and mm.on_battery()
        self.battery = on_batt and not (self.awake == "always" and self.battery_ok())
        if self.battery:
            self.stop_xmrig()
            self.status = self.battery_status()
        stats = self.local_stats(cfg)
        self.measure_power(cfg, stats)
        report = {
            "id": self.node_id(), "name": cfg["WORKER_NAME"], "os": mm.os_label(),
            "cpu": mm.cpu_name(), "ram_mb": mm.ram_mb(), "mining": self.running(),
            "status": self.status, "stats": stats, "version": mm.VERSION,
            "laptop": laptop, "battery": self.battery, "latest": self.latest,
            "mode_now": self.mode_now, "awake": self.awake, "power_w": round(self.power_w, 1), "power_src": self.power_src,
            "efficient": self.efficient, "tuning": bool(self.autotune.state),
            "autostart": self.boot_start, "hub": cfg["ROLE"] == "hub",
        }
        awake_want = mm.read_conf_file(mm.LOCAL_CONF).get("AWAKE_WANT", "")
        if awake_want:
            report["awake_req"] = awake_want
        offline = mm.read_json(OFFLINE_FILE, {}) or {}
        if offline.get("hashes"):
            report["offline"] = offline
        self.check_for_update()
        state = mm.read_json(mm.STATE_FILE, {}) or {}
        hub_ok = False
        try:
            if self.hub:
                reply = self.hub.checkin("127.0.0.1", report)
            else:
                reply = mm.hub_call(cfg, "/api/checkin", report)
            if reply.get("name") and reply["name"] != cfg["WORKER_NAME"]:
                # another PC already uses this name: take the one the hub picked
                log("another PC is already called %s; this PC is now %s" % (cfg["WORKER_NAME"], reply["name"]))
                mm.save_values(mm.LOCAL_CONF, {"WORKER_NAME": reply["name"]})
                cfg["WORKER_NAME"] = reply["name"]
            state = {"mining": reply["mining"], "group": reply["group"], "at": time.time(),
                     "pc_mode": reply.get("mode", ""), "pc_awake": reply.get("awake", ""),
                     "pc_efficient": reply.get("efficient", ""), "pc_autostart": reply.get("autostart", "")}
            mm.write_json(mm.STATE_FILE, state)
            if awake_want:  # the hub has it now (or the PC already had its own setting)
                mm.save_values(mm.LOCAL_CONF, {"AWAKE_WANT": ""})
            hub_ok = True
            self.key_rejected = False
            self.hub_ok_at = time.time()
            if offline.get("hashes"):  # the hub has counted it
                mm.write_json(OFFLINE_FILE, {})
            if self.hub_down_logged:
                log("the hub is back")
            self.hub_down_logged, self.offline_at, self.rediscover_wait = False, None, REDISCOVER_AFTER
        except PermissionError:
            if not self.key_rejected:
                log("the hub rejected this PC's group key (was the hub set up again?). "
                    "Run 'monmine' on this PC to join again with the PIN; mining continues meanwhile.")
            self.key_rejected = True
            self.status = "the hub doesn't recognise this PC any more: run 'monmine' → Setup again"
        except Exception as e:
            if not state:
                self.status = "waiting for the hub (%s)" % e
            elif not self.hub_down_logged:
                log("can't reach the hub (switched off?): this PC keeps mining with the last settings")
                self.hub_down_logged = True
            self.count_offline(stats)
            if time.time() - self.hub_ok_at > REDISCOVER_AFTER:
                self.rediscover(cfg)
        group = state.get("group")
        if group and self.maybe_update(group.get("UPDATE_TO", "")):
            return
        if not group or not group.get("WALLET"):
            self.stop_xmrig()
            if group is not None or self.hub:
                self.status = ("waiting for your wallet address: open http://%s:%s on your phone to paste it"
                               % (mm.lan_ip(), cfg["HUB_PORT"]) if self.hub else
                               "waiting for the group's wallet address (set it on the hub)")
            return
        ok, why = mm.check_address(group["WALLET"])
        if not ok:
            self.status = "the group's wallet is invalid: " + why
            self.stop_xmrig()
            return
        if self.battery:
            self.stop_xmrig()
            self.status = self.battery_status()
            return
        if not state.get("mining", True):
            self.stop_xmrig()
            self.status = "napping (paused on the hub)"
            return
        if self.proc is not None and self.proc.poll() is not None:
            self.fails += 1
            log("XMRig exited (code %s)" % self.proc.returncode)
            self.proc = None
            self.config_hash = None
            if self.fails > 3:
                time.sleep(min(60, 5 * self.fails))  # crash loop backoff
        elif self.running() and time.time() - self.started_at > 300:
            self.fails = 0
        self.mode, self.mode_now = mm.resolve_mode(cfg, group, state.get("pc_mode", ""))
        self.efficient = mm.efficient_on(cfg, group, state.get("pc_efficient", ""))
        self.check_memory(cfg)
        threads = None
        if self.mode_now == "full" and self.autotune.needed(cfg):
            # measure the candidate that ran since the last check-in, then (maybe) move on
            if self.running() and self.autotune.state and stats \
                    and self.autotune_threads == self.autotune.threads(cfg):
                if self.autotune.feed(self.started_at, stats, self.power_w, self.power_src == "measured"):
                    cfg = mm.load()  # the new THREADS, so XMRig keeps running as it is
            if self.autotune.needed(cfg):
                threads = self.autotune.threads(cfg)
        else:
            self.autotune.pause()
            self.watch_efficiency(stats)
            if self.efficient and self.eff_threads:
                threads = self.eff_threads
        self.autotune_threads = threads
        self.start_xmrig(cfg, group, threads)  # restarts XMRig only if the settings changed
        if self.running():
            how = " · %s" % mm.mode_label(self.mode, self.mode_now)
            if self.autotune.state:
                how += " · finding the best settings"
            elif self.efficient:
                how += " · saving electricity"
            self.status = ("digging" + how) if hub_ok else "digging (hub offline, using last settings)"
            if self.key_rejected:
                self.status = "digging, but the hub doesn't recognise this PC: run 'monmine' to join again"
            if stats is not None and not stats.get("pool") and time.time() - self.started_at > 90:
                self.status = "can't reach the mining pool: run 'monmine doctor'"

    def run(self):
        self.kill_stale()
        while not self.stopping:
            try:
                self.step()
            except Exception as e:  # never die: log and retry
                log("agent error: %r" % e)
            try:  # heartbeat for 'monmine doctor' and the menu
                mm.write_json(os.path.join(mm.RUN_DIR, "agent.json"),
                              {"status": self.status, "mining": self.running(), "at": time.time(),
                               "hub_ok_at": self.hub_ok_at, "pid": os.getpid(),
                               "power_w": round(self.power_w, 1), "power_src": self.power_src,
                               "mode": self.mode, "mode_now": self.mode_now, "awake": self.awake}, mode=0o644)
            except OSError:
                pass
            for _ in range(CHECKIN_EVERY):
                if self.stopping:
                    break
                time.sleep(1)
        self.stop_xmrig()


def main():
    if "--logfile" in sys.argv:  # Windows scheduled tasks have no stdout
        path = sys.argv[sys.argv.index("--logfile") + 1]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            if os.path.getsize(path) > 10 * 1024 * 1024:
                os.replace(path, path + ".1")
        except OSError:
            pass
        sys.stdout = sys.stderr = open(path, "a", buffering=1)
    cfg = mm.load()
    if not mm.configured():
        log("not set up yet: run 'monmine' first")
        sys.exit(1)
    # Only one MONMINE daemon per install, or two miners would fight over the CPU
    # (e.g. 'monmine run' while the background service is running). A port on
    # 127.0.0.1 works as a lock on every OS and is freed even if we crash.
    lock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if not mm.IS_WINDOWS:
        lock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        lock.bind(("127.0.0.1", 20000 + zlib.crc32(mm.HOME.encode()) % 10000))
        lock.listen(1)
    except OSError:
        log("MONMINE is already running on this PC (only one copy can mine at a time)")
        sys.exit(0)
    os.makedirs(mm.RUN_DIR, exist_ok=True)
    hub = None
    if cfg["ROLE"] == "hub":
        hub = Hub(cfg)
        hub.serve()
    agent = Agent(hub)

    def shutdown(*_):
        agent.stopping = True
        try:  # stop the miner now: launchd/systemd only wait a few seconds before killing us
            if agent.proc is not None and agent.proc.poll() is None:
                agent.proc.terminate()
        except OSError:
            pass
    for sig in (signal.SIGTERM, signal.SIGINT, getattr(signal, "SIGBREAK", None)):
        if sig is not None:
            signal.signal(sig, shutdown)
    log("MONMINE %s daemon started as %s on %s" % (mm.VERSION, cfg["ROLE"], cfg["WORKER_NAME"]))
    agent.run()
    log("daemon stopped")


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MONMINE</title>
<style>
 :root{--bg:#0e1014;--card:#171a21;--line:#252a33;--fg:#e8eaed;--mut:#8b919c;--acc:#f26822;--ok:#3ccf7a;--bad:#ef5350;--warn:#e0b341}
 *{box-sizing:border-box} body{margin:0;font:15px/1.45 -apple-system,system-ui,Segoe UI,sans-serif;background:var(--bg);color:var(--fg)}
 main{max-width:1180px;margin:0 auto;padding:24px 20px}
 header{display:flex;align-items:center;gap:16px;flex-wrap:wrap}
 h1{margin:0;font-size:24px;letter-spacing:.5px} h1 span{color:var(--acc)} .mut{color:var(--mut)}
 #scene{display:block;width:100%;image-rendering:pixelated;background:#101318;border-radius:12px;margin:16px 0 6px}
 .mined{background:linear-gradient(90deg,#2a1608,#16181d 70%);border:1px solid var(--acc);border-radius:12px;padding:14px 18px;margin:14px 0 0;display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 18px}
 .mined .mut{font-size:13px} .mined b{font:600 30px ui-monospace,Menlo,Consolas,monospace;color:var(--acc);font-variant-numeric:tabular-nums}
 .mined small{color:var(--mut)}
 .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:14px 0 20px}
 .kpi{background:var(--card);border-radius:12px;padding:14px 16px}
 .kpi b{display:block;font-size:22px;font-variant-numeric:tabular-nums;margin-top:2px}
 table{width:100%;border-collapse:collapse;background:var(--card);border-radius:12px;overflow:hidden}
 th,td{padding:10px 12px;text-align:left;border-bottom:1px solid var(--line);font-variant-numeric:tabular-nums}
 th{color:var(--mut);font-weight:500;font-size:13px} .r{text-align:right}
 .dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:8px}
 .on{background:var(--ok)} .off{background:var(--bad)} .pause{background:var(--warn)} small{color:var(--mut)}
 button{background:var(--acc);color:#fff;border:0;border-radius:8px;padding:9px 16px;font:inherit;cursor:pointer}
 button.sec{background:#2a2f3a}
 #login{max-width:360px;margin:12vh auto;background:var(--card);padding:24px;border-radius:14px;text-align:center}
 input{width:100%;padding:12px;border-radius:8px;border:1px solid var(--line);background:#0e1014;color:var(--fg);font:28px monospace;letter-spacing:12px;text-align:center;margin:12px 0}
 #wcard{background:var(--card);border:1px solid var(--acc);border-radius:12px;padding:16px 18px;margin:16px 0} #wcard h2{margin:0 0 6px;font-size:18px}
 #wcard textarea{width:100%;padding:10px;border-radius:8px;border:1px solid var(--line);background:#0e1014;color:var(--fg);font:14px monospace;word-break:break-all;margin:6px 0 10px}
 #wcard details{margin-top:12px;color:var(--mut)} #wcard summary{cursor:pointer;color:var(--fg)} #wcard li{margin:4px 0}
 #ubanner{background:#1d2a1f;border:1px solid var(--ok);border-radius:12px;padding:12px 16px;margin:16px 0;display:flex;align-items:center;gap:12px;flex-wrap:wrap}
 #ubanner[hidden]{display:none} #ubanner span{flex:1;min-width:200px}
 select{background:#0e1014;color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:6px 8px;font:inherit}
 .pw b{color:#5fd7d7} #pl{margin:-6px 0 14px} .good{color:var(--ok)} .loss{color:var(--bad)}
 #ecard{background:var(--card);border-radius:12px;padding:12px 16px;margin:0 0 16px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
 #ecard input{width:110px;font:15px/1.4 -apple-system,system-ui,sans-serif;letter-spacing:0;margin:0;padding:8px;text-align:left} #ecard #ecur{width:80px}
 .ctl{margin-left:auto;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
 .ctl label small{display:block} .chk{display:flex;flex-direction:column;align-items:center;gap:4px;max-width:120px;text-align:center}
 input[type=checkbox]{width:18px;height:18px;margin:0;accent-color:var(--acc)}
 .boot{display:flex;gap:6px;align-items:center;margin-top:6px;color:var(--mut);font-size:12px;line-height:1.2}
 td.nm{min-width:150px} td select{max-width:150px} td.full{min-width:110px}
 @media (max-width:640px){
  main{padding:16px 14px} h1{font-size:21px} header>div:first-child{width:100%}
  .ctl{margin:4px 0 0;width:100%;display:grid;grid-template-columns:1fr 1fr;gap:10px}
  .ctl select{width:100%;min-height:44px}
  .chk{grid-column:1/-1;flex-direction:row;justify-content:space-between;max-width:none;text-align:left;background:var(--card);border-radius:10px;padding:12px 14px}
  .chk small{font-size:15px;color:var(--fg)} input[type=checkbox]{width:24px;height:24px}
  #toggle{grid-column:1/-1;min-height:48px;font-size:16px}
  #scene{margin:12px 0 4px}
  .mined b{font-size:22px;word-break:break-all}
  .kpis{grid-template-columns:1fr 1fr;gap:10px;margin:12px 0 16px} .kpi{padding:12px} .kpi b{font-size:18px} .kpi .mut{font-size:13px}
  #ecard input{flex:1;min-width:0;min-height:44px} #ecard span{width:100%} #ecard button{min-height:44px} #emsg{width:100%}
  table,tbody{display:block;background:none} thead{display:none}
  tr{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:8px 14px;background:var(--card);border-radius:12px;padding:14px;margin:0 0 12px}
  td{display:block;padding:0;border:0;text-align:left} td.r{text-align:left}
  td[data-l]::before{content:attr(data-l);display:block;color:var(--mut);font-size:12px}
  td.nm,td.full,td.wide{grid-column:1/-1} td.nm{font-size:16px;padding-bottom:6px;border-bottom:1px solid var(--line)}
  td select{width:100%;max-width:none;min-height:44px} td.nm,td.full{min-width:0} .boot{font-size:15px;margin-top:10px}
  #wcard button,#login button{width:100%;min-height:48px} #login{margin:8vh 14px}
 }
 #toast{position:fixed;left:50%;top:18px;transform:translateX(-50%);background:var(--acc);color:#fff;padding:10px 18px;border-radius:10px;font-weight:600;opacity:0;transition:opacity .4s}
</style></head><body>
<div id="toast"></div>
<div id="login" hidden><h1><span>MONMINE</span></h1><p class="mut">Enter your group's 4-digit PIN<br><small>(shown on the hub PC: monmine → Add another PC)<br>New here? <a href="https://github.com/ArhaanDev24/MONMINE/blob/HEAD/docs/SETUP.md" target="_blank" rel="noopener" style="color:inherit">Step-by-step guide</a></small></p>
<input id="pin" inputmode="numeric" maxlength="4" placeholder="••••" autocomplete="off"><button onclick="login()">Open dashboard</button><p id="err" style="color:var(--bad)"></p></div>
<main id="app" hidden>
<header><div><h1><span>MONMINE</span> <span id="gname" style="color:var(--fg)"></span></h1>
<div class="mut" id="sub">loading…</div></div>
<div class="ctl"><label class="mut sel"><small>Mode for all PCs</small>
<select id="gmode" onchange="setMode(null,this.value)"></select></label>
<label class="mut sel"><small>Stay awake</small>
<select id="gawake" onchange="setAwake(null,this.value)"></select></label>
<label class="mut chk" title="Most hashes per watt instead of the most hashes"><small>Save electricity</small><input type="checkbox" id="geff" onchange="setEff(this.checked)"></label>
<label class="mut chk" title="Joined PCs start mining by themselves when they are switched on"><small>Start PCs when they turn on</small><input type="checkbox" id="gauto" onchange="setAuto(null,this.checked)"></label>
<button id="toggle" onclick="toggle()">…</button></div></header>
<div id="ubanner" hidden><span id="utext"></span> <button id="ubtn" onclick="updateAll()">Update all PCs</button></div>
<div id="wcard" hidden>
 <h2>Connect your Monero wallet</h2>
 <p>Your PCs are ready to dig. Paste your wallet's <b>main address</b> (it starts with <b>4</b>) and every PC starts mining for it within 15 seconds.</p>
 <textarea id="waddr" rows="3" placeholder="4…" spellcheck="false" autocomplete="off" autocapitalize="off"></textarea>
 <button onclick="setWallet()">Connect wallet</button> <span id="wmsg"></span>
 <details><summary>I don't have a wallet yet</summary><ol>
  <li>Install <b>Cake Wallet</b> (App Store / Google Play) on this phone and open it.</li>
  <li>Set a PIN, tap <b>Create New Wallet</b>, choose <b>Monero</b> and give it a name.</li>
  <li>Write the <b>secret words</b> on paper. Never share, photograph or type them into a website: they are your money.</li>
  <li>Tap <b>Receive</b>, copy the address that starts with <b>4</b> (choose the <i>primary</i> address if the one shown starts with 8), then paste it above.</li>
 </ol></details>
</div>
<canvas id="scene" width="240" height="60"></canvas>
<div class="mined"><span class="mut">⛏ Mined so far (estimate)</span><b id="mined">–</b><small id="mtoday"></small></div>
<div class="kpis">
 <div class="kpi"><span class="mut">Group hashrate</span><b id="hr">–</b></div>
 <div class="kpi"><span class="mut">PCs digging</span><b id="up">–</b></div>
 <div class="kpi"><span class="mut">Estimated / day</span><b id="est">–</b></div>
 <div class="kpi"><span class="mut">Pending balance</span><b id="bal">–</b></div>
 <div class="kpi pw"><span class="mut">Power while mining</span><b id="pw">–</b></div>
 <div class="kpi pw"><span class="mut">Energy / day</span><b id="kwh">–</b></div>
 <div class="kpi pw"><span class="mut">Electricity / day</span><b id="cost">–</b></div>
 <div class="kpi pw"><span class="mut">Earns / day</span><b id="earn">–</b></div>
</div>
<div id="pl"></div>
<div id="ecard"><span>Electricity price per kWh</span><input id="eprice" inputmode="decimal" placeholder="e.g. 8">
<input id="ecur" maxlength="5" placeholder="USD"><button class="sec" onclick="setPrice()">Save</button><small class="mut" id="emsg"></small></div>
<table><thead><tr><th>PC</th><th class="r">Now</th><th class="r">15 min</th>
<th class="r">Shares</th><th class="r">Power</th><th class="r" title="hashes per watt (measured power only)">H/W</th><th class="r">Uptime</th><th>Mode</th><th>Stay awake</th><th>CPU</th></tr></thead><tbody id="rows"></tbody></table>
<p class="mut"><small>Refreshes every 5 s. Pool balance updates every few minutes. <a href="https://github.com/ArhaanDev24/MONMINE/blob/HEAD/docs/SETUP.md" target="_blank" rel="noopener" style="color:var(--mut)">step-by-step guide</a> · <a href="#" style="color:var(--mut)" onclick="localStorage.removeItem('mmkey');location.reload()">sign out</a></small></p>
</main><script>
const $=id=>document.getElementById(id);
const hr=h=>h>=1e6?(h/1e6).toFixed(2)+' MH/s':h>=1000?(h/1000).toFixed(2)+' kH/s':Math.round(h||0)+' H/s';
const xmr=x=>x==null?'n/a':(x<0.001?x.toFixed(6):x.toFixed(4))+' XMR';
const up=s=>{const d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);return(d?d+'d ':'')+h+'h '+m+'m'};
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let key=localStorage.getItem('mmkey'), data=null, SP=null, seen=null, walk={}, frame=0, lastEvent=0;
async function api(p,body){const r=await fetch(p,{method:body?'POST':'GET',headers:{'Authorization':'Bearer '+(key||''),'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});if(r.status==401)throw 401;return r.json()}
async function login(){$('err').textContent='';let j;try{const r=await fetch('api/join',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pin:$('pin').value})});j=await r.json()}catch(e){$('err').textContent='The hub didn\'t answer. Is it switched on?';return}
 if(j.secret){key=j.secret;localStorage.setItem('mmkey',key);start()}else $('err').textContent=j.error||'wrong PIN'}
$('pin').addEventListener('keyup',e=>{if(e.key==='Enter')login()});
async function setWallet(){$('wmsg').textContent='checking…';$('wmsg').style.color='';
 const j=await api('api/control',{wallet:$('waddr').value.trim()});
 if(j.error){$('wmsg').textContent='✗ '+j.error;$('wmsg').style.color='var(--bad)'}
 else{$('wmsg').textContent='';toast('✓ Wallet connected! Your PCs start digging for it.');tick()}}
const vt=v=>String(v||'0').split('.').map(x=>parseInt(x)||0);
const newer=(a,b)=>{const x=vt(a),y=vt(b);for(let i=0;i<Math.max(x.length,y.length);i++){if((x[i]||0)!==(y[i]||0))return (x[i]||0)>(y[i]||0)}return false};
async function updateAll(){if(!confirm('Update MONMINE on every PC in the group? Mining pauses for about a minute.'))return;
 $('ubtn').disabled=true;const j=await api('api/control',{update:true});toast(j.message||j.error||'Updating…');tick()}
const MODES=[['full','Full speed'],['balanced','Balanced'],['eco','Eco / quiet'],['night','Night']];
const ALWAYS=(m,a)=>m==='full'&&a==='always'?'always':(m||'');
const money=(x,c)=>{if(x==null)return 'n/a';const s={USD:'$',EUR:'€',GBP:'£',INR:'₹',JPY:'¥',CNY:'¥',KRW:'₩',AUD:'A$',CAD:'C$',BRL:'R$',RUB:'₽',TRY:'₺',NGN:'₦'}[c];
 const n=Math.abs(x)>=0.1||x===0?Math.abs(x).toFixed(2):Math.abs(x).toFixed(3);return (x<0?'-':'')+(s?s+n:n+' '+c)};
const watts=w=>(w>=10?Math.round(w):(w||0).toFixed(1))+' W';
function modeSel(id,cur,auto){return `<select onchange="setMode(${id?`'${esc(id)}'`:'null'},this.value)">`+
 `<option value=""${cur?'':' selected'}>${auto}</option>`+MODES.map(([k,l])=>`<option value="${k}"${cur===k?' selected':''}>${l}</option>`).join('')+`<option value="always"${cur==='always'?' selected':''}>Always on (until switched off)</option>`+'</select>'}
async function setMode(node,mode){const j=await api('api/control',node?{mode:mode,node:node}:{mode:mode});
 toast(j.error?'✗ '+j.error:mode==='always'?'✓ Saved: full speed, and these PCs now mine until they are switched off':'✓ Saved: the PCs switch within ~15 seconds');tick()}
const AWAKE=[['always','Until switched off'],['plugged','While plugged in'],['off','Normal sleep']];
function awakeSel(id,cur,auto){return `<select onchange="setAwake(${id?`'${esc(id)}'`:'null'},this.value)">`+
 (auto?`<option value=""${cur?'':' selected'}>${auto}</option>`:'')+AWAKE.map(([k,l])=>`<option value="${k}"${cur===k?' selected':''}>${l}</option>`).join('')+'</select>'}
async function setAwake(node,v){const j=await api('api/control',node?{awake:v,node:node}:{awake:v});
 toast(j.error?'✗ '+j.error:v==='always'?'✓ Saved: these PCs now mine until they are switched off (laptops too, lid closed and on battery)':'✓ Saved: the PCs change their sleep settings within ~15 seconds');tick()}
async function setEff(on){const j=await api('api/control',{efficient:on?'1':'0'});
 toast(j.error?'✗ '+j.error:on?'✓ Save electricity on: each PC uses its most efficient thread count':'✓ Save electricity off: every PC mines for the most XMR');tick()}
async function setAuto(node,on){const j=await api('api/control',node?{autostart:on?'1':'0',node:node}:{autostart:on?'1':'0'});
 toast(j.error?'✗ '+j.error:on?'✓ '+(node?'This PC starts':'Joined PCs start')+' mining by themselves when they turn on':'✓ '+(node?'This PC':'Joined PCs')+' won\'t start by themselves: they mine until they restart');tick()}
async function setPause(node,on){const j=await api('api/control',{mining:on,node:node});
 toast(j.error?'✗ '+j.error:on?'✓ This PC mines again within ~15 seconds':'✓ This PC pauses within ~15 seconds');tick()}
async function setEffPc(node,on){const j=await api('api/control',{efficient:on?'1':'0',node:node});
 toast(j.error?'✗ '+j.error:on?'✓ Save electricity on for this PC':'✓ Save electricity off for this PC');tick()}
async function setPrice(){const j=await api('api/control',{power_price:$('eprice').value.trim()||'0',currency:$('ecur').value.trim()||'USD'});
 $('emsg').textContent=j.error?'✗ '+j.error:'✓ saved';$('emsg').style.color=j.error?'var(--bad)':'var(--ok)';tick()}
async function toggle(){if(!data)return;if(data.mining&&!confirm('Stop mining on ALL PCs in the group?'))return;await api('api/control',{mining:!data.mining});tick()}
function toast(t){$('toast').textContent=t;$('toast').style.opacity=1;clearTimeout(window.tt);window.tt=setTimeout(()=>$('toast').style.opacity=0,4500)}
// ── pixel scene (same sprites as the terminal) ──
function blit(ctx,sp,x,y,cols,flip,grey){sp.forEach((row,dy)=>{if(flip)row=row.split('').reverse().join('');[...row].forEach((ch,dx)=>{if(ch==='.')return;
 let c=cols[ch]||SP.palette[ch]||'#f0f';if(grey&&!'zK'.includes(ch))c='HCSL'.includes(ch)?'#6c6c6c':'#444';ctx.fillStyle=c;ctx.fillRect(x+dx,y+dy,1,1)})})}
function draw(){
 if(!SP||!data)return;const cv=$('scene'),ctx=cv.getContext('2d');
 const ms=data.nodes.slice(0,6),W=SP.miner_w,H=SP.miner_h,pw=SP.sprites.potato[0].length,ph=SP.sprites.potato.length,gap=2;
 const rings=Math.max(1,Math.ceil(ms.length/2)),w=Math.max(rings*(W+gap)*2+pw+8,120),h=34;
 if(cv.width!==w){cv.width=w;cv.height=h}
 ctx.fillStyle='#101318';ctx.fillRect(0,0,w,h);ctx.fillStyle=SP.palette.d;ctx.fillRect(0,h-1,w,1);
 const px=Math.floor(w/2-pw/2),py=h-ph-1;blit(ctx,SP.sprites.potato,px,py,{},false,false);
 let strike=false;
 ms.forEach((n,i)=>{const side=i%2?'R':'L',ring=Math.floor(i/2);
  let st=!n.online?'sleep':(!n.mining?'sit':'up'),sp;
  if(st==='up'){const ph2=(frame+i*2)%4;sp=ph2===2?SP.sprites.hit:SP.sprites.up;strike=strike||ph2===2}else sp=SP.sprites[st];
  let x=side==='L'?px-(ring+1)*(W+gap)+3:px+pw+ring*(W+gap)-3;
  const wk=walk[n.id];if(wk!==undefined&&wk<1){const e=side==='L'?-W:w;x=Math.round(e+(x-e)*wk);sp=frame%2?SP.sprites.up:SP.sprites.sit;walk[n.id]=Math.min(1,wk+0.06)}
  const o=SP.outfits[n.outfit||0];
  blit(ctx,sp,x,h-1-H,{H:o[0],C:o[1]},side==='R',st==='sleep');
 });
 if(strike){const ch=SP.chips[frame%2];blit(ctx,ch,px-2,py-2,{},false,false);blit(ctx,ch,px+pw-2,py-2,{},false,false)}
}
async function tick(){
 try{
  const d=await api('api/stats');data=d;$('login').hidden=true;$('app').hidden=false;
  if(seen===null){seen=new Set(d.nodes.map(n=>n.id));lastEvent=d.now}
  d.nodes.forEach(n=>{if(!seen.has(n.id)){seen.add(n.id);walk[n.id]=0;toast('⛏ '+n.name+' joined the dig!')}});
  (d.events||[]).forEach(e=>{if(e.t>lastEvent){lastEvent=e.t;if(e.kind!=='join')toast(e.text)}});
  $('wcard').hidden=d.wallet_set!==false;
  const behind=d.nodes.filter(n=>n.online&&newer(d.latest,n.version)).length;
  const updating=d.update_to&&d.nodes.some(n=>n.online&&newer(d.update_to,n.version));
  $('ubanner').hidden=!(behind||updating);
  if(updating){$('utext').innerHTML='⟳ Updating your PCs to MONMINE <b>'+esc(d.update_to)+'</b>… (mining resumes by itself)';$('ubtn').hidden=true}
  else if(behind){$('utext').innerHTML='✨ <b>MONMINE '+esc(d.latest)+'</b> is available ('+behind+' PC'+(behind>1?'s':'')+' on an older version).';$('ubtn').hidden=false;$('ubtn').disabled=false}
  $('gname').textContent=d.group;$('sub').textContent=(d.wallet_set===false?'No wallet connected yet':'Wallet '+d.wallet)+' · '+d.pool+' · updated '+new Date().toLocaleTimeString();
  $('toggle').textContent=d.mining?'■ Stop all mining':'▶ Start all mining';$('toggle').className=d.mining?'sec':'';
  $('hr').textContent=hr(d.total[1]||d.total[0]);$('up').textContent=d.nodes.filter(n=>n.mining).length+' / '+d.nodes.length;
  if(d.mined)mined=Object.assign({got:Date.now()},d.mined);
  $('est').textContent=xmr(d.xmr_day);$('bal').textContent=d.balance?xmr(d.balance.pending_xmr):'n/a';
  const p=d.power||{},cur=p.currency||'USD';
  $('pw').textContent=watts(p.power_w);$('kwh').textContent=(p.kwh_day||0).toFixed(2)+' kWh';
  $('cost').textContent=p.price_set?money(p.cost_day,cur):'set price ↓';$('earn').textContent=money(p.earn_day,cur);
  $('pl').innerHTML=p.profit_day==null?'':p.profit_day>=0?`<span class="good">▲ ${money(p.profit_day,cur)} profit a day after electricity</span>`:
   `<span class="loss">▼ electricity costs ${money(-p.profit_day,cur)} a day more than mining earns</span>`;
  if(document.activeElement!==$('eprice')&&document.activeElement!==$('ecur')){
   if(!$('eprice').value&&p.price_set&&p.cost_day!=null&&p.kwh_day)$('eprice').value=+(p.cost_day/p.kwh_day).toFixed(4);
   if(!$('ecur').value)$('ecur').value=cur}
  if(document.activeElement!==$('geff'))$('geff').checked=!!d.efficient;
  if(document.activeElement!==$('gauto'))$('gauto').checked=d.autostart!==false;
  if(document.activeElement!==$('gawake'))$('gawake').innerHTML=awakeSel(null,d.awake||'plugged','').replace(/^<select[^>]*>|<\/select>$/g,'');
  if(document.activeElement!==$('gmode'))$('gmode').innerHTML=modeSel(null,ALWAYS(d.mode,d.awake),'Automatic').replace(/^<select[^>]*>|<\/select>$/g,'');
  const busy=document.activeElement&&document.activeElement.closest&&document.activeElement.closest('#rows');
  if(!busy)$('rows').innerHTML=d.nodes.map(n=>{const cls=!n.online?'off':n.mining?'on':'pause';
   const boot=n.hub?(n.pc_autostart!=='0'):(n.pc_autostart?n.pc_autostart==='1':d.autostart!==false);
   return `<tr><td class="nm"><span class="dot ${cls}"></span>${esc(n.name)} <small>${esc(n.os)}${n.laptop?' · laptop':''} · v${esc(n.version||'?')}</small><br><small>${n.battery?'🔋 ':''}${esc(n.status)}</small></td>
   <td class="r" data-l="Now">${hr(n.hashrate[0])}</td><td class="r" data-l="15 min">${hr(n.hashrate[2])}</td>
   <td class="r" data-l="Shares">${n.shares_good} / ${n.shares_total}</td>
   <td class="r" data-l="Power">${n.power_w?(n.power_src==='measured'?'':'~')+watts(n.power_w)+'<br><small>'+(n.kwh_day||0).toFixed(2)+' kWh/day</small>':'–'}</td>
   <td class="r" data-l="H/W">${n.hpw?Math.round(n.hpw):'–'}</td>
   <td class="r" data-l="Uptime">${n.online?up(n.uptime):'–'}</td>
   <td class="wide" data-l="Mode">${modeSel(n.id,ALWAYS(n.pc_mode,n.pc_awake),'Group ('+(MODES.find(m=>m[0]===d.mode)||['','Automatic'])[1]+')')}${n.mode_now&&n.mode==='night'?'<br><small>'+(n.mode_now==='full'?'full speed now':'eco now')+'</small>':''}</td>
   <td class="wide" data-l="Stay awake">${awakeSel(n.id,n.pc_awake||'','Same as group')}<label class="boot"><input type="checkbox" ${boot?'checked':''} onchange="setAuto('${esc(n.id)}',this.checked)">${n.hub?'hub starts':'starts'} when PC turns on</label><label class="boot"><input type="checkbox" ${(n.pc_efficient?n.pc_efficient==='1':d.efficient)?'checked':''} onchange="setEffPc('${esc(n.id)}',this.checked)">save electricity</label><label class="boot"><input type="checkbox" ${n.paused?'':'checked'} onchange="setPause('${esc(n.id)}',this.checked)">mining</label></td>
   <td class="full"><small>${esc(n.cpu)}${n.threads?' · '+n.threads+' thr':''}</small></td></tr>`}).join('');
 }catch(e){if(e===401){localStorage.removeItem('mmkey');key=null;$('app').hidden=true;$('login').hidden=false}else $('sub').textContent='hub unreachable: '+e}
}
// live counter: the hub's total, ticking along at the group's current rate between refreshes
let mined=null;
setInterval(()=>{if(!mined)return;const s=(Date.now()-mined.got)/1000,t=mined.total+mined.rate*s,d=mined.today+mined.rate*s;
 $('mined').textContent=t.toFixed(10)+' XMR';
 $('mtoday').textContent='today '+d.toFixed(8)+' XMR · '+(mined.rate*3600).toFixed(8)+' XMR an hour'+(data&&data.power&&data.power.xmr_price?' · ≈ '+money(t*data.power.xmr_price,data.power.currency||'USD'):'')},200);
async function start(){if(!SP)SP=await (await fetch('api/sprites')).json();if(!key){$('login').hidden=false;return}tick();clearInterval(window.t);window.t=setInterval(tick,5000)}
setInterval(()=>{frame++;draw()},450);
start();
</script></body></html>"""


if __name__ == "__main__":
    main()
