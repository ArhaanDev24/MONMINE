#!/usr/bin/env python3
"""Generate the XMRig config.json for this machine from MONMINE settings.

All settings arrive as environment variables exported by bin/monmine, so the
values never pass through shell quoting into JSON.
"""
import json
import os
import sys


def env(name, default=""):
    return os.environ.get(name, default).strip()


def truthy(value):
    return value.lower() in ("1", "true", "yes", "on")


def pool(url, tls, wallet, worker):
    return {
        "algo": "rx/0",
        "coin": "monero",
        "url": url,
        "user": wallet,
        # Most Monero pools (SupportXMR, HashVault, ...) read the worker name
        # from the password field; rig-id covers the ones that use it.
        "pass": worker,
        "rig-id": worker,
        "keepalive": True,
        "enabled": True,
        "tls": truthy(tls),
        "tls-fingerprint": None,
        "daemon": False,
        "nicehash": False,
    }


def main():
    out_path = sys.argv[1]
    wallet = env("WALLET")
    worker = env("WORKER_NAME") or "monmine"
    threads = env("THREADS", "auto")
    donate = int(env("DONATE_LEVEL", "0") or 0)

    pools = [pool(env("POOL_URL"), env("POOL_TLS", "true"), wallet, worker)]
    if env("BACKUP_POOL_URL"):
        pools.append(pool(env("BACKUP_POOL_URL"), env("BACKUP_POOL_TLS", "true"), wallet, worker))

    cpu = {
        "enabled": True,
        "huge-pages": True,
        "huge-pages-jit": False,
        "hw-aes": None,
        "priority": int(env("CPU_PRIORITY", "3") or 3),
        "memory-pool": False,
        # Dedicated miner: never yield the CPU between hashes.
        "yield": False,
        "max-threads-hint": 100,
        "asm": True,
    }
    if threads not in ("", "auto"):
        # N threads without pinning (-1 = no affinity; macOS ignores it anyway).
        cpu["rx"] = [-1] * int(threads)

    config = {
        "api": {"id": None, "worker-id": worker},
        "http": {
            "enabled": True,
            "host": "0.0.0.0",
            "port": int(env("API_PORT", "18088")),
            "access-token": env("API_TOKEN") or None,
            "restricted": True,  # read-only: nobody can reconfigure the miner remotely
        },
        "autosave": False,
        "background": False,
        "colors": False,
        "title": False,
        "randomx": {
            "init": -1,
            "init-avx2": -1,
            # fast = full 2 GB dataset (~2x faster); light = 256 MB, for PCs with little RAM
            "mode": env("RX_MODE", "fast") or "fast",
            "1gb-pages": True,
            "rdmsr": True,
            "wrmsr": True,  # MSR boost on Intel/AMD when run as root on Linux
            "cache_qos": False,
            "numa": True,
            "scratchpad_prefetch_mode": 1,
        },
        "cpu": cpu,
        "opencl": {"enabled": False},
        "cuda": {"enabled": False},
        "donate-level": donate,
        "donate-over-proxy": donate,
        "log-file": env("LOG_FILE") or None,
        "print-time": 60,
        "health-print-time": 300,
        "dmi": True,
        "retries": 5,
        "retry-pause": 5,
        "syslog": False,
        "user-agent": None,
        "verbose": 0,
        "watch": False,
        "pause-on-battery": False,
        "pause-on-active": False,
        "pools": pools,
    }

    tmp = out_path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(config, f, indent=4)
        f.write("\n")
    os.chmod(tmp, 0o600)  # contains the API token
    os.replace(tmp, out_path)


if __name__ == "__main__":
    main()
