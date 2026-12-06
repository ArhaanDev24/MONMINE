#!/usr/bin/env python3
"""MONMINE daemon — runs on every Mac/Linux PC as a boot service.

agent : keeps XMRig running with the group's wallet/pool, reports stats to the
        hub every 15 s, and follows the group's start/stop switch. If the hub is
        unreachable it keeps mining with the last known settings.
hub   : (first PC only) serves the group: check-ins, stats, start/stop, the web
        dashboard, and answers LAN discovery so new PCs find it by themselves.
"""
import hmac
import json
import os
import platform
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mm  # noqa: E402

CHECKIN_EVERY = 15
NODE_TIMEOUT = 60   # a node is "offline" after this many seconds without a check-in
GROUP_KEYS = ("WALLET", "POOL_URL", "POOL_TLS", "BACKUP_POOL_URL", "BACKUP_POOL_TLS",
              "DONATE_LEVEL", "CPU_PRIORITY")


def log(msg):
    sys.stdout.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    sys.stdout.flush()


# ═════════════════════════════════════════════════════════════════════════════
#  HUB
# ═════════════════════════════════════════════════════════════════════════════
class Hub:
    def __init__(self, cfg):
        self.cfg = cfg
        self.token = mm.group_token(cfg["GROUP_CODE"])
        self.lock = threading.Lock()
        state = mm.read_json(mm.HUB_FILE, {}) or {}
        self.mining = state.get("mining", True)
        self.nodes = state.get("nodes", {})
        self.started = time.time()
        self.balance = None
        self.balance_at = 0

    def group_settings(self):
        c = mm.load()  # re-read so wallet/pool edits apply without a restart
        self.cfg = c
        return {k: c[k] for k in GROUP_KEYS}

    def save(self):
        with self.lock:
            mm.write_json(mm.HUB_FILE, {"mining": self.mining, "nodes": self.nodes})

    def checkin(self, ip, body):
        node_id = str(body.get("id", ""))[:64]
        if not node_id:
            raise ValueError("missing id")
        with self.lock:
            n = self.nodes.setdefault(node_id, {"first_seen": time.time()})
            n.update({
                "name": str(body.get("name", "?"))[:40], "ip": ip, "os": str(body.get("os", ""))[:20],
                "cpu": str(body.get("cpu", ""))[:80], "ram_mb": int(body.get("ram_mb", 0) or 0),
                "mining": bool(body.get("mining")), "status": str(body.get("status", ""))[:120],
                "stats": body.get("stats") if isinstance(body.get("stats"), dict) else None,
                "last_seen": time.time(), "version": str(body.get("version", ""))[:20],
            })
        self.save()
        return {"mining": self.mining, "group": self.group_settings(),
                "group_name": self.cfg["GROUP_NAME"]}

    def stats(self):
        now = time.time()
        if now - self.balance_at > 120:
            self.balance_at = now
            c = self.cfg
            threading.Thread(target=self._fetch_balance, args=(c["WALLET"], c["POOL_URL"]), daemon=True).start()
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
            nodes.append({
                "id": nid, "name": n.get("name"), "ip": n.get("ip"), "os": n.get("os"),
                "cpu": n.get("cpu"), "online": online, "mining": online and self.mining and n.get("mining"),
                "status": (n.get("status") if self.mining else "paused by group") if online else "offline",
                "hashrate": hr, "shares_good": st.get("shares_good", 0), "shares_total": st.get("shares_total", 0),
                "uptime": st.get("uptime", 0) if online else 0, "threads": st.get("threads", 0),
                "pool": st.get("pool", ""), "last_seen": int(now - n.get("last_seen", 0)),
            })
        nodes.sort(key=lambda n: (not n["online"], n["name"] or ""))
        w = self.cfg["WALLET"]
        return {
            "group": self.cfg["GROUP_NAME"], "mining": self.mining, "nodes": nodes, "total": total,
            "online": sum(1 for n in nodes if n["online"]),
            "wallet": w[:6] + "…" + w[-6:] if w else "", "pool": self.cfg["POOL_URL"],
            "balance": self.balance, "hub_uptime": int(now - self.started),
        }

    def _fetch_balance(self, wallet, pool):
        b = mm.pool_balance(wallet, pool)
        if b is not None:
            self.balance = b

    def control(self, body):
        if "mining" in body:
            self.mining = bool(body["mining"])
            log("group mining switched %s" % ("ON" if self.mining else "OFF"))
        if body.get("forget"):
            with self.lock:
                self.nodes.pop(str(body["forget"]), None)
        self.save()
        return {"mining": self.mining}

    # ── HTTP ────────────────────────────────────────────────────────────────
    def serve(self):
        hub = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "MONMINE"

            def authorized(self):
                got = self.headers.get("Authorization", "")[7:]
                ok = hmac.compare_digest(got.encode(), hub.token.encode())
                if not ok:
                    time.sleep(1)  # slows down code guessing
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
                if n > 65536:
                    raise ValueError("too large")
                return json.loads(self.rfile.read(n).decode() or "{}") if n else {}

            def do_GET(self):
                path = self.path.split("?")[0]
                if path in ("/", "/index.html"):
                    return self.reply(200, body=PAGE.encode(), ctype="text/html; charset=utf-8")
                if path == "/api/ping":
                    return self.reply(200, {"monmine": "hub", "group": hub.cfg["GROUP_NAME"]})
                if not self.authorized():
                    return self.reply(401, {"error": "wrong group code"})
                if path == "/api/stats":
                    return self.reply(200, hub.stats())
                if path == "/api/hello":
                    return self.reply(200, {"group": hub.cfg["GROUP_NAME"], "wallet": hub.stats()["wallet"],
                                            "pool": hub.cfg["POOL_URL"]})
                self.reply(404, {"error": "not found"})

            def do_POST(self):
                if not self.authorized():
                    return self.reply(401, {"error": "wrong group code"})
                try:
                    body = self.body()
                    path = self.path.split("?")[0]
                    if path == "/api/checkin":
                        return self.reply(200, hub.checkin(self.client_address[0], body))
                    if path == "/api/control":
                        return self.reply(200, hub.control(body))
                except (ValueError, TypeError) as e:
                    return self.reply(400, {"error": str(e)})
                self.reply(404, {"error": "not found"})

            def log_message(self, *a):
                pass

        class Server(ThreadingMixIn, HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        port = int(self.cfg["HUB_PORT"])
        srv = Server(("0.0.0.0", port), Handler)
        log("hub listening on port %d (group %s)" % (port, self.cfg["GROUP_NAME"]))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        threading.Thread(target=self.discovery, daemon=True).start()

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
                    s.sendto(json.dumps({"monmine": "hub", "group": self.cfg["GROUP_NAME"],
                                         "port": int(self.cfg["HUB_PORT"]),
                                         "host": self.cfg["WORKER_NAME"]}).encode(), addr)
            except OSError:
                time.sleep(1)


# ═════════════════════════════════════════════════════════════════════════════
#  AGENT
# ═════════════════════════════════════════════════════════════════════════════
class Agent:
    def __init__(self, hub=None):
        self.hub = hub
        self.proc = None
        self.caffeinate = None
        self.config_hash = None
        self.fails = 0
        self.status = "starting"
        self.stopping = False
        self.started_at = 0

    def node_id(self, cfg):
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
        return {
            "hashrate": [h or 0 for h in hr[:3]], "shares_good": res.get("shares_good", 0),
            "shares_total": res.get("shares_total", 0), "uptime": s.get("uptime", 0),
            "threads": len((s.get("hashrate") or {}).get("threads") or []),
            "pool": (s.get("connection") or {}).get("pool", ""),
        }

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start_xmrig(self, cfg, group):
        conf = mm.xmrig_config(cfg, group)
        h = json.dumps(conf, sort_keys=True)
        if self.running() and h == self.config_hash:
            return
        if self.running():
            log("settings changed, restarting XMRig")
            self.stop_xmrig()
        if not os.path.exists(mm.XMRIG_BIN):
            self.status = "XMRig not installed: run monmine install"
            return
        mm.write_json(mm.XMRIG_CONFIG, conf)
        self.config_hash = h
        os.makedirs(mm.LOG_DIR, exist_ok=True)
        try:
            if os.path.getsize(mm.LOG_FILE) > 50 * 1024 * 1024:
                os.replace(mm.LOG_FILE, mm.LOG_FILE + ".1")
        except OSError:
            pass
        log("starting XMRig → %s (%s…)" % (group["POOL_URL"], group["WALLET"][:8]))
        self.proc = subprocess.Popen([mm.XMRIG_BIN, "--config=" + mm.XMRIG_CONFIG], cwd=mm.RUN_DIR,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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

    def keep_awake(self):
        if platform.system() == "Darwin" and self.caffeinate is None:
            # holds a "no sleep" assertion for as long as this daemon runs
            self.caffeinate = subprocess.Popen(["/usr/bin/caffeinate", "-ims", "-w", str(os.getpid())])
        elif mm.IS_WINDOWS:
            import ctypes
            ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)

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

    def step(self):
        cfg = mm.load()
        stats = self.local_stats(cfg)
        report = {
            "id": self.node_id(cfg), "name": cfg["WORKER_NAME"], "os": platform.system(),
            "cpu": mm.cpu_name(), "ram_mb": mm.ram_mb(), "mining": self.running(),
            "status": self.status, "stats": stats, "version": mm.VERSION,
        }
        state = mm.read_json(mm.STATE_FILE, {}) or {}
        try:
            if self.hub:
                reply = self.hub.checkin("127.0.0.1", report)
            else:
                reply = mm.hub_call(cfg, "/api/checkin", report)
            state = {"mining": reply["mining"], "group": reply["group"], "at": time.time()}
            mm.write_json(mm.STATE_FILE, state)
            hub_ok = True
        except PermissionError:
            self.status = "hub rejected our group code: run 'monmine' to rejoin"
            hub_ok = False
        except Exception as e:
            hub_ok = False
            if not state:
                self.status = "waiting for hub (%s)" % e
        group = state.get("group")
        if not group or not group.get("WALLET"):
            self.stop_xmrig()
            return
        ok, why = mm.check_address(group["WALLET"])
        if not ok:
            self.status = "invalid group wallet: " + why
            self.stop_xmrig()
            return
        if state.get("mining", True):
            if self.proc is not None and self.proc.poll() is not None:
                self.fails += 1
                log("XMRig exited (code %s)" % self.proc.returncode)
                self.proc = None
                self.config_hash = None
                if self.fails > 3:
                    time.sleep(min(60, 5 * self.fails))  # crash loop backoff
            elif self.running() and time.time() - self.started_at > 300:
                self.fails = 0
            self.start_xmrig(cfg, group)
            if self.running():
                self.status = "mining" + ("" if hub_ok else " (hub offline, using last settings)")
        else:
            self.stop_xmrig()
            self.status = "paused by group"

    def run(self):
        self.keep_awake()
        self.kill_stale()
        while not self.stopping:
            try:
                self.step()
            except Exception as e:  # never die: log and retry
                log("agent error: %r" % e)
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
    hub = None
    if cfg["ROLE"] == "hub":
        hub = Hub(cfg)
        hub.serve()
    agent = Agent(hub)

    def shutdown(*_):
        agent.stopping = True
    for sig in (signal.SIGTERM, signal.SIGINT, getattr(signal, "SIGBREAK", None)):
        if sig is not None:
            signal.signal(sig, shutdown)
    log("MONMINE %s daemon started as %s on %s" % (mm.VERSION, cfg["ROLE"], cfg["WORKER_NAME"]))
    agent.run()
    log("daemon stopped")


# ── web dashboard (served by the hub) ────────────────────────────────────────
PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MONMINE</title>
<style>
 :root{--bg:#0e1014;--card:#171a21;--line:#252a33;--fg:#e8eaed;--mut:#8b919c;--acc:#f26822;--ok:#3ccf7a;--bad:#ef5350;--warn:#e0b341}
 *{box-sizing:border-box} body{margin:0;font:15px/1.45 -apple-system,system-ui,Segoe UI,sans-serif;background:var(--bg);color:var(--fg)}
 main{max-width:1040px;margin:0 auto;padding:28px 20px}
 header{display:flex;align-items:center;gap:18px;flex-wrap:wrap}
 pre.art{margin:0;color:var(--acc);font-size:11px;line-height:1.15}
 h1{margin:0;font-size:24px;letter-spacing:.5px} h1 span{color:var(--acc)} .mut{color:var(--mut)}
 .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin:22px 0}
 .kpi{background:var(--card);border-radius:12px;padding:14px 16px}
 .kpi b{display:block;font-size:24px;font-variant-numeric:tabular-nums;margin-top:2px}
 table{width:100%;border-collapse:collapse;background:var(--card);border-radius:12px;overflow:hidden}
 th,td{padding:10px 12px;text-align:left;border-bottom:1px solid var(--line);font-variant-numeric:tabular-nums}
 th{color:var(--mut);font-weight:500;font-size:13px} .r{text-align:right}
 .dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:8px}
 .on{background:var(--ok)} .off{background:var(--bad)} .pause{background:var(--warn)} small{color:var(--mut)}
 button{background:var(--acc);color:#fff;border:0;border-radius:8px;padding:9px 16px;font:inherit;cursor:pointer}
 button.sec{background:#2a2f3a} .bar{height:4px;background:var(--line);border-radius:2px;margin-top:5px}
 .bar i{display:block;height:4px;background:var(--acc);border-radius:2px}
 #login{max-width:360px;margin:12vh auto;background:var(--card);padding:24px;border-radius:14px}
 input{width:100%;padding:10px;border-radius:8px;border:1px solid var(--line);background:#0e1014;color:var(--fg);font:16px monospace;margin:10px 0}
</style></head><body>
<div id="login" hidden><h1><span>MONMINE</span></h1><p class="mut">Enter your group code (shown by <code>monmine</code> on the hub).</p>
<input id="code" placeholder="XXXX-XXXX-XXXX" autocomplete="off"><button onclick="saveCode()">Open dashboard</button><p id="err" style="color:var(--bad)"></p></div>
<main id="app" hidden>
<header><pre class="art">     o
    /|\__/
    / \  \
  .------.
 ( potato )
  '------'</pre>
<div><h1><span>MONMINE</span> <span id="gname" style="color:var(--fg)"></span></h1>
<div class="mut" id="sub">loading…</div></div>
<div style="margin-left:auto"><button id="toggle" onclick="toggle()">…</button></div></header>
<div class="kpis">
 <div class="kpi"><span class="mut">Group hashrate</span><b id="hr">–</b></div>
 <div class="kpi"><span class="mut">PCs online</span><b id="up">–</b></div>
 <div class="kpi"><span class="mut">Accepted shares</span><b id="sh">–</b></div>
 <div class="kpi"><span class="mut">Pending balance</span><b id="bal">–</b></div>
</div>
<table><thead><tr><th>PC</th><th class="r">10s</th><th class="r">60s</th><th class="r">15m</th>
<th class="r">Shares</th><th class="r">Uptime</th><th>CPU</th></tr></thead><tbody id="rows"></tbody></table>
<p class="mut"><small>Refreshes every 5 s. Pool balance updates every few minutes. <a href="#" style="color:var(--mut)" onclick="localStorage.removeItem('mmcode');location.reload()">sign out</a></small></p>
</main><script>
const $=id=>document.getElementById(id);
const hr=h=>h>=1e6?(h/1e6).toFixed(2)+' MH/s':h>=1000?(h/1000).toFixed(2)+' kH/s':Math.round(h||0)+' H/s';
const up=s=>{const d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);return(d?d+'d ':'')+h+'h '+m+'m'};
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let code=localStorage.getItem('mmcode'), mining=true;
const tok=()=>(code||'').toUpperCase().replace(/[^A-Z0-9]/g,'');
async function api(p,body){const r=await fetch(p,{method:body?'POST':'GET',headers:{'Authorization':'Bearer '+tok(),'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});if(r.status==401)throw 401;return r.json()}
function saveCode(){code=$('code').value;localStorage.setItem('mmcode',code);start()}
async function toggle(){if(mining&&!confirm('Stop mining on ALL PCs in the group?'))return;await api('api/control',{mining:!mining});tick()}
async function tick(){
 try{
  const d=await api('api/stats'); $('login').hidden=true; $('app').hidden=false; mining=d.mining;
  $('gname').textContent=d.group; $('sub').textContent='Wallet '+d.wallet+' · '+d.pool+' · updated '+new Date().toLocaleTimeString();
  $('toggle').textContent=d.mining?'■ Stop all mining':'▶ Start all mining'; $('toggle').className=d.mining?'sec':'';
  $('hr').textContent=hr(d.total[1]||d.total[0]); $('up').textContent=d.online+' / '+d.nodes.length;
  $('sh').textContent=d.nodes.reduce((a,n)=>a+(n.shares_good||0),0);
  $('bal').textContent=d.balance?d.balance.pending_xmr.toFixed(6)+' XMR':'n/a';
  const max=Math.max(1,...d.nodes.map(n=>n.hashrate[1]||n.hashrate[0]));
  $('rows').innerHTML=d.nodes.map(n=>{const h=n.hashrate[1]||n.hashrate[0];
   const cls=!n.online?'off':n.mining?'on':'pause';
   return `<tr><td><span class="dot ${cls}"></span>${esc(n.name)} <small>${esc(n.os)} · ${esc(n.ip)}</small><br><small>${esc(n.status)}</small>
   <div class="bar"><i style="width:${(h/max*100).toFixed(1)}%"></i></div></td>
   <td class="r">${hr(n.hashrate[0])}</td><td class="r">${hr(n.hashrate[1])}</td><td class="r">${hr(n.hashrate[2])}</td>
   <td class="r">${n.shares_good} / ${n.shares_total}</td><td class="r">${n.online?up(n.uptime):'–'}</td>
   <td><small>${esc(n.cpu)}${n.threads?' · '+n.threads+' thr':''}</small></td></tr>`}).join('');
 }catch(e){ if(e===401){$('app').hidden=true;$('login').hidden=false;$('err').textContent=code?'Wrong group code':''} else $('sub').textContent='hub unreachable: '+e }
}
function start(){tick();clearInterval(window.t);window.t=setInterval(tick,5000)}
start();
</script></body></html>"""

if __name__ == "__main__":
    main()
