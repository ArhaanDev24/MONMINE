#!/usr/bin/env python3
"""MONMINE cluster dashboard: polls the XMRig HTTP API on every node.

  dashboard.py --once            print a table and exit (monmine status)
  dashboard.py --port 8080       serve a live web dashboard

Settings (NODES, API_PORT, API_TOKEN, WALLET, POOL_URL) come from the
environment exported by bin/monmine. Standard library only.
"""
import argparse
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_PORT = int(os.environ.get("API_PORT", "18088"))
API_TOKEN = os.environ.get("API_TOKEN", "")
WALLET = os.environ.get("WALLET", "")
POOL_URL = os.environ.get("POOL_URL", "")
ATOMIC = 1e12  # piconero per XMR


def fetch_json(url, headers=None, timeout=4):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def node_stats(node):
    # NODES entries look like: local | host | user@host | win:host | win:user@host
    host = "127.0.0.1" if node == "local" else node.split(":", 1)[-1].split("@")[-1]
    headers = {"Authorization": "Bearer " + API_TOKEN} if API_TOKEN else {}
    try:
        s = fetch_json("http://%s:%d/2/summary" % (host, API_PORT), headers)
    except Exception as e:  # node off, miner stopped, firewall...
        return {"node": node, "online": False, "error": str(e)[:120]}
    hr = (s.get("hashrate") or {}).get("total") or [None, None, None]
    res = s.get("results") or {}
    conn = s.get("connection") or {}
    cpu = s.get("cpu") or {}
    return {
        "node": node,
        "online": True,
        "worker": s.get("worker_id") or node,
        "hashrate": [h or 0 for h in hr[:3]],
        "highest": (s.get("hashrate") or {}).get("highest") or 0,
        "shares_good": res.get("shares_good", 0),
        "shares_total": res.get("shares_total", 0),
        "pool": conn.get("pool", ""),
        "ping": conn.get("ping", 0),
        "uptime": s.get("uptime", 0),
        "cpu": cpu.get("brand", ""),
        "threads": len(((s.get("hashrate") or {}).get("threads")) or []),
        "version": s.get("version", ""),
        "paused": s.get("paused", False),
    }


def pool_stats():
    """Wallet balance from the pool's public API (SupportXMR-compatible only)."""
    if "supportxmr" not in POOL_URL or not WALLET:
        return None
    try:
        s = fetch_json("https://supportxmr.com/api/miner/%s/stats" % WALLET, timeout=6)
        return {
            "pool": "SupportXMR",
            "hashrate": s.get("hash", 0),
            "pending_xmr": s.get("amtDue", 0) / ATOMIC,
            "paid_xmr": s.get("amtPaid", 0) / ATOMIC,
        }
    except Exception:
        return None


def cluster_stats(nodes, with_pool=True):
    with ThreadPoolExecutor(max_workers=max(1, len(nodes) + 1)) as ex:
        pool_f = ex.submit(pool_stats) if with_pool else None
        stats = list(ex.map(node_stats, nodes))
    total = [sum(n["hashrate"][i] for n in stats if n["online"]) for i in range(3)]
    return {
        "nodes": stats,
        "total": total,
        "online": sum(1 for n in stats if n["online"]),
        "pool": pool_f.result() if pool_f else None,
        "wallet": WALLET[:8] + "…" + WALLET[-6:] if WALLET else "",
    }


def fmt_hr(h):
    return "%.1f kH/s" % (h / 1000) if h >= 1000 else "%.0f H/s" % h


def fmt_uptime(sec):
    d, sec = divmod(int(sec), 86400)
    h, sec = divmod(sec, 3600)
    return ("%dd " % d if d else "") + "%dh%02dm" % (h, sec // 60)


def print_table(data):
    print("%-22s %-8s %12s %12s %12s %10s %10s  %s" % (
        "NODE", "STATE", "10s", "60s", "15m", "SHARES", "UPTIME", "POOL"))
    for n in data["nodes"]:
        if not n["online"]:
            print("%-22s %-8s  %s" % (n["node"], "OFFLINE", n["error"]))
            continue
        print("%-22s %-8s %12s %12s %12s %10s %10s  %s" % (
            n["worker"][:22], "paused" if n["paused"] else "mining",
            fmt_hr(n["hashrate"][0]), fmt_hr(n["hashrate"][1]), fmt_hr(n["hashrate"][2]),
            "%d/%d" % (n["shares_good"], n["shares_total"]), fmt_uptime(n["uptime"]), n["pool"]))
    t = data["total"]
    print("%-22s %-8s %12s %12s %12s" % (
        "TOTAL", "%d/%d up" % (data["online"], len(data["nodes"])), fmt_hr(t[0]), fmt_hr(t[1]), fmt_hr(t[2])))
    p = data.get("pool")
    if p:
        print("\n%s: pool sees %s · pending %.6f XMR · paid %.6f XMR" % (
            p["pool"], fmt_hr(p["hashrate"]), p["pending_xmr"], p["paid_xmr"]))


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MONMINE</title>
<style>
 :root{--bg:#0f1115;--card:#181b22;--fg:#e8eaed;--mut:#8b919c;--acc:#f26822;--ok:#3ccf7a;--bad:#ef5350}
 *{box-sizing:border-box} body{margin:0;font:15px/1.45 -apple-system,system-ui,sans-serif;background:var(--bg);color:var(--fg)}
 main{max-width:1000px;margin:0 auto;padding:28px 20px}
 h1{margin:0 0 4px;font-size:22px} h1 span{color:var(--acc)} .mut{color:var(--mut)}
 .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:22px 0}
 .kpi{background:var(--card);border-radius:12px;padding:14px 16px}
 .kpi b{display:block;font-size:24px;font-variant-numeric:tabular-nums;margin-top:2px}
 table{width:100%;border-collapse:collapse;background:var(--card);border-radius:12px;overflow:hidden}
 th,td{padding:10px 12px;text-align:left;border-bottom:1px solid #252a33;font-variant-numeric:tabular-nums}
 th{color:var(--mut);font-weight:500;font-size:13px} td.r,th.r{text-align:right}
 .dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:7px}
 .on{background:var(--ok)} .off{background:var(--bad)} small{color:var(--mut)}
</style></head><body><main>
<h1><span>MONMINE</span> cluster</h1>
<div class="mut" id="sub">loading…</div>
<div class="kpis">
 <div class="kpi"><span class="mut">Cluster hashrate (60s)</span><b id="hr">–</b></div>
 <div class="kpi"><span class="mut">Nodes online</span><b id="up">–</b></div>
 <div class="kpi"><span class="mut">Accepted shares</span><b id="sh">–</b></div>
 <div class="kpi"><span class="mut">Pending balance</span><b id="bal">–</b></div>
</div>
<table><thead><tr><th>Node</th><th class="r">10s</th><th class="r">60s</th><th class="r">15m</th>
<th class="r">Shares</th><th class="r">Uptime</th><th>CPU</th></tr></thead><tbody id="rows"></tbody></table>
<p class="mut"><small>Refreshes every 10 s. Pool-side hashrate and balance lag by a few minutes.</small></p>
</main><script>
const hr=h=>h>=1000?(h/1000).toFixed(2)+' kH/s':Math.round(h)+' H/s';
const up=s=>{const d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);return(d?d+'d ':'')+h+'h '+m+'m'};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function tick(){
 try{
  const d=await (await fetch('api/stats')).json();
  document.getElementById('sub').textContent='Wallet '+d.wallet+' · updated '+new Date().toLocaleTimeString();
  document.getElementById('hr').textContent=hr(d.total[1]||d.total[0]);
  document.getElementById('up').textContent=d.online+' / '+d.nodes.length;
  document.getElementById('sh').textContent=d.nodes.reduce((a,n)=>a+(n.shares_good||0),0);
  document.getElementById('bal').textContent=d.pool?d.pool.pending_xmr.toFixed(6)+' XMR':'n/a';
  document.getElementById('rows').innerHTML=d.nodes.map(n=>n.online?
   `<tr><td><span class="dot on"></span>${esc(n.worker)}<br><small>${esc(n.pool)}</small></td>
    <td class="r">${hr(n.hashrate[0])}</td><td class="r">${hr(n.hashrate[1])}</td><td class="r">${hr(n.hashrate[2])}</td>
    <td class="r">${n.shares_good} / ${n.shares_total}</td><td class="r">${up(n.uptime)}</td>
    <td><small>${esc(n.cpu)} · ${n.threads} thr</small></td></tr>`:
   `<tr><td><span class="dot off"></span>${esc(n.node)}</td><td colspan="6"><small>offline — ${esc(n.error)}</small></td></tr>`).join('');
 }catch(e){document.getElementById('sub').textContent='dashboard error: '+e}
}
tick();setInterval(tick,10000);
</script></body></html>"""


def serve(nodes, port):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.split("?")[0].endswith("/api/stats"):
                body = json.dumps(cluster_stats(nodes)).encode()
                ctype = "application/json"
            else:
                body, ctype = PAGE.encode(), "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("MONMINE dashboard on http://localhost:%d  (Ctrl+C to quit)" % port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="print a table and exit")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--nodes", default=os.environ.get("NODES", "local"))
    a = ap.parse_args()
    nodes = a.nodes.split()
    if a.once:
        data = cluster_stats(nodes)
        print_table(data)
        sys.exit(0 if data["online"] else 1)
    serve(nodes, a.port)


if __name__ == "__main__":
    main()
