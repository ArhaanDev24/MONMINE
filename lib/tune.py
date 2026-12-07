"""MONMINE benchmark: finds this PC's fastest and most efficient thread counts.

  monmine tune [seconds|quick]

Each candidate runs XMRig's own offline benchmark (no pool, nothing earned), the
same binary and RandomX mode the background service uses. Shared with the
background service's auto-tune (pick_best / save_result).
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mm  # noqa: E402

TUNE_FILE = os.path.join(mm.RUN_DIR, "tune.json")
EFFICIENT_MIN = 0.85   # "Save electricity" keeps at least 85% of the best hashrate


def free_port():
    import socket
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        return so.getsockname()[1]


def pick_best(results):
    """results: [{threads, hr, w, measured}] -> (fastest, most efficient).
    The fastest is simply the highest hashrate (never a slower one). The most
    efficient has the most hashes per watt among those within 85% of the fastest."""
    ok = [r for r in results if r.get("hr", 0) > 0]
    if not ok:
        return None, None
    fast = max(ok, key=lambda r: (r["hr"], -r["threads"]))
    close = [r for r in ok if r["hr"] >= fast["hr"] * EFFICIENT_MIN and r.get("w")]
    eff = max(close, key=lambda r: (r["hr"] / r["w"], r["hr"])) if close else fast
    return fast, eff


def save_result(results, source, baseline=None):
    """Save the winners (THREADS, THREADS_EFFICIENT) and the whole run. Returns (fast, eff)."""
    fast, eff = pick_best(results)
    if not fast:
        return None, None
    values = {"THREADS": str(fast["threads"]), "THREADS_EFFICIENT": str(eff["threads"])}
    if baseline and baseline.get("hr", 0) >= fast["hr"]:
        values["THREADS"] = mm.read_conf_file(mm.LOCAL_CONF).get("THREADS") or "auto"  # what it had was best
    mm.save_values(mm.LOCAL_CONF, values)
    mm.write_json(TUNE_FILE, {
        "at": time.time(), "version": mm.VERSION, "xmrig": mm.load().get("XMRIG_VERSION", ""),
        "source": source, "rx": mm.rx_mode(mm.load()), "baseline": baseline, "results": results,
        "fastest": fast, "efficient": eff,
    }, mode=0o644)
    return fast, eff


def last_result():
    return mm.read_json(TUNE_FILE, {}) or {}


def summary_line(t=None):
    """'Tuned: 8 threads, +9% vs before' (or '' if never tuned)."""
    t = t or last_result()
    fast, base = t.get("fastest"), t.get("baseline")
    if not fast:
        return ""
    gain = ""
    if base and base.get("hr"):
        gain = ", %+.0f%% vs before" % ((fast["hr"] / base["hr"] - 1) * 100)
    return "tuned: %d threads at %s%s" % (fast["threads"], mm.fmt_hr(fast["hr"]), gain)


def power_estimate(threads, cfg):
    return mm.estimate_watts(mm.cpu_name(), threads, cfg.get("LAPTOP") == "1")


class PowerWindow:
    """CPU package power averaged over a window: start() ... stop() -> watts or None."""
    def __init__(self, meter):
        self.meter, self.proc = meter, None

    def start(self, secs):
        if not self.meter:
            return
        if self.meter.mac_ok:  # powermetrics samples the whole window by itself
            try:
                self.proc = subprocess.Popen(["/usr/bin/powermetrics", "-n", "1", "-i", str(int(secs * 1000)),
                                              "--samplers", "cpu_power"], stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL)
            except OSError:
                self.proc = None
        else:
            self.meter.read()

    def stop(self):
        if not self.meter:
            return None
        if self.proc:
            try:
                out = self.proc.communicate(timeout=15)[0].decode(errors="replace")
            except Exception:
                self.proc.kill()
                return None
            return mm.parse_powermetrics(out)
        if self.meter.mac_ok:
            return None
        return self.meter.read()


def bench(threads, secs, cfg, meter, rx):
    """One candidate: XMRig's offline benchmark for `secs` after its dataset is ready.
    threads 0 = XMRig's own choice. -> {threads, hr, w, measured, mem_mb, hugepages}."""
    token, port = mm.new_token(12), free_port()
    args = [mm.XMRIG_BIN, "--bench=10M", "--no-color", "--randomx-mode=" + rx, "--print-time=60",
            "--http-host=127.0.0.1", "--http-port=%d" % port, "--http-access-token=" + token]
    if threads:
        args.append("--threads=%d" % threads)
    kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if mm.IS_WINDOWS:
        kw["creationflags"] = 0x08000000  # no console window
    proc = subprocess.Popen(args, **kw)
    url = "http://127.0.0.1:%d/2/summary" % port
    res = {"threads": threads, "hr": 0.0, "w": None, "measured": False, "mem_mb": 0, "hugepages": None}
    try:
        # wait until it hashes (the dataset takes up to a minute to prepare)
        start, s = time.time(), None
        while time.time() - start < 180 and proc.poll() is None:
            time.sleep(3)
            try:
                s = mm.http_json(url, token=token, timeout=3)
            except Exception:
                continue
            if ((s.get("hashrate") or {}).get("total") or [0])[0]:
                break
        if not s:
            return res
        time.sleep(10)  # let it settle
        samples = []
        t_end = time.time() + secs
        pw = PowerWindow(meter)
        pw.start(secs)
        while time.time() < t_end and proc.poll() is None:
            try:
                s = mm.http_json(url, token=token, timeout=3)
                h = ((s.get("hashrate") or {}).get("total") or [0])[0]
                if h:
                    samples.append(h)
            except Exception:
                pass
            time.sleep(5)
        w = pw.stop()
        if not samples:
            return res
        samples = samples[len(samples) // 4:] or samples  # sustained: drop the start
        res["hr"] = round(sum(samples) / len(samples), 1)
        res["threads"] = mm.xmrig_threads(port, token) or threads
        res["hugepages"] = s.get("hugepages")
        res["mem_mb"] = mm.miner_mem_mb(s)
        if w:  # CPU package power -> power at the wall, the same basis as the estimate
            res["w"], res["measured"] = round(mm.wall_watts(w, mm.cpu_name(), cfg.get("LAPTOP") == "1"), 1), True
        else:
            res["w"] = round(power_estimate(res["threads"], cfg), 1)
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except Exception:
            proc.kill()
    return res


def fmt_row(r, mark=""):
    w = ("%5.1f W" % r["w"]) if r["measured"] else ("~%4.0f W" % r["w"]) if r.get("w") else "    ? W"
    eff = ("%6.1f H/W" % (r["hr"] / r["w"])) if r.get("w") else ""
    return "    %3d threads  %10s  %s  %s  %4d MB %s" % (r["threads"], mm.fmt_hr(r["hr"]), w, eff, r.get("mem_mb", 0), mark)


def main(argv):
    secs = 60
    if argv and argv[0] == "quick":
        secs = 25
    elif argv and argv[0].isdigit():
        secs = max(15, int(argv[0]))
    cfg = mm.load()
    if not os.path.exists(mm.XMRIG_BIN):
        print("XMRig isn't installed yet: run 'monmine update' first.")
        return 1
    rx = mm.rx_mode(cfg)
    topo = mm.cpu_topology()
    cands = mm.thread_candidates(topo)
    meter = mm.PowerMeter()
    current = cfg.get("THREADS") or "auto"
    print("  %s · %d cores / %d threads · RandomX %s · %d s per test" % (
        mm.cpu_name(), topo.get("physical") or topo["logical"], topo["logical"], rx, secs))
    print("  Testing %s thread counts, then picking the fastest. Mining is paused meanwhile.\n" % len(cands))
    results = []
    baseline = bench(int(current) if current.isdigit() else 0, secs, cfg, meter, rx)
    print(fmt_row(baseline, "(now: %s)" % current))
    for t in cands:
        if t == baseline["threads"]:
            results.append(baseline)
            continue
        r = bench(t, secs, cfg, meter, rx)
        print(fmt_row(r))
        results.append(r)
    if baseline not in results:
        results.append(baseline)
    fast, eff = save_result(results, "monmine tune", baseline)
    if not fast:
        print("\n  The benchmark produced no results (see: monmine logs).")
        return 1
    print()
    print("  Fastest:        %d threads, %s (saved)" % (fast["threads"], mm.fmt_hr(fast["hr"])))
    if baseline.get("hr"):
        print("  Before → after: %s → %s (%+.0f%%)" % (mm.fmt_hr(baseline["hr"]), mm.fmt_hr(fast["hr"]),
                                                     (fast["hr"] / baseline["hr"] - 1) * 100))
    if eff is not fast and eff.get("w"):
        print("  Save electricity: %d threads, %s at %s%s W" % (eff["threads"], mm.fmt_hr(eff["hr"]),
                                                          "" if eff["measured"] else "~", round(eff["w"])))
    if not any(r["measured"] for r in results):
        print("  (Power is estimated: this PC doesn't report its CPU power.)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
