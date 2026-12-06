# MONMINE

A Monero miner and cluster controller for Mac minis (Apple Silicon or Intel), built around XMRig, the fastest open-source RandomX CPU miner.

- **Built from source on each Mac.** It compiles natively for that CPU, with a 0% developer fee by default (`DONATE_LEVEL`) and only the RandomX code included.
- **Tuned for performance.** It uses RandomX fast mode (the full 2 GB dataset), threads that don't yield, and high CPU priority. `monmine tune` benchmarks different thread counts on each machine and keeps the fastest.
- **Runs as a boot service.** It uses a launchd daemon, so no login is needed. The `Interactive` process type keeps macOS from throttling it and keeps it on the performance cores. `caffeinate` and `pmset` stop the Mac from sleeping, and the Mac restarts itself after a power cut. If the miner crashes, it restarts.
- **Cluster.** Every Mac mines to the same wallet, under its own worker name. One command sets up, starts, stops or updates all of them, and a live dashboard adds up the hashrate.
- **Failover.** If the primary pool goes down, the miner switches to a backup pool, still paying the same wallet.

## Requirements (on each Mac)

1. Xcode Command Line Tools: `xcode-select --install`
2. [Homebrew](https://brew.sh)
3. For the cluster: **System Settings → General → Sharing → Remote Login** turned on for the second Mac. Set up SSH keys so you aren't asked for a password every time:

```bash
ssh-copy-id you@mac-mini-2.local
```

## Quick start

Run this on the Mac you'll use to control the others (Mac mini #1):

```bash
git clone <this repo> ~/MONMINE && cd ~/MONMINE
```

```bash
./bin/monmine init
```

`init` asks for your wallet address and the cluster nodes. For two minis, enter: `local mac-mini-2.local`

```bash
./bin/monmine cluster setup
```

`cluster setup` copies MONMINE to each node, builds XMRig, installs the boot service and starts mining. You'll type your Mac password (for `sudo`) once per node.

```bash
./bin/monmine cluster tune
```

`cluster tune` is optional (it takes about 5 minutes per Mac). It finds the fastest thread count on each machine.

```bash
./bin/monmine dashboard
```

This serves the dashboard at http://localhost:8080.

From then on, both Macs mine to your wallet **all the time, including after reboots and power cuts**, until you stop them:

```bash
./bin/monmine cluster stop
```

`cluster stop` stops every Mac, and they stay stopped after a reboot. To mine again:

```bash
./bin/monmine cluster start
```

## Commands

| Command | What it does |
|---|---|
| `monmine init` | Create `monmine.conf` (wallet, nodes, API token) |
| `monmine install` | Build, install the service and start mining on this Mac |
| `monmine start` / `stop` / `restart` | Control this Mac's miner |
| `monmine status` | This Mac's hashrate, shares and pool |
| `monmine logs` | Follow the miner log |
| `monmine tune [sec]` | Benchmark thread counts and save the fastest |
| `monmine uninstall` | Remove the boot service |
| `monmine cluster setup` | Deploy to every node and start |
| `monmine cluster update` | Push changed settings (wallet, pool…) to every node and restart |
| `monmine cluster start` / `stop` / `restart` / `tune` | Run the same command on every node |
| `monmine cluster status` | Hashrate table for every node, plus the total |
| `monmine dashboard` | Live web dashboard |

## Configuration

Everything is set in `monmine.conf`. See `monmine.conf.example` for every option:

- `WALLET`: your XMR address. Every node mines to it.
- `POOL_URL` / `BACKUP_POOL_URL`: SupportXMR (0.6% fee) is the default, with HashVault as the backup. For a fee-free, decentralized option, run [P2Pool](https://p2pool.io) and point `POOL_URL` at it, for example `192.168.1.10:3333` with `POOL_TLS="false"`.
- `THREADS`, `CPU_PRIORITY`, `DONATE_LEVEL`, `API_PORT`, `DASHBOARD_PORT`.

Settings for one machine only (for example the result of `tune`) go in that machine's `monmine.local.conf`, which is never copied to the other nodes.

After you edit `monmine.conf`, run `./bin/monmine cluster update`.

## Be realistic

Monero mining on a CPU works, but a Mac mini earns little. Rough figures: an M1 does about 2–3 kH/s, and newer M-series chips and the 6-core Intel models do somewhat more. Two minis together typically earn a few cents to a few tens of cents a day, at roughly 20–40 W each. Before you leave them running, put your measured hashrate and your electricity price into a mining calculator. SupportXMR pays out once your balance reaches its minimum payout, which you can lower on its website.

## Security notes

- Each Mac's XMRig API listens on port `API_PORT` on your LAN. It is **read-only**: restricted mode means nobody can reconfigure the miner remotely. It also requires the random token in `monmine.conf`.
- `monmine.conf` contains your wallet address and that token. It is in `.gitignore`, and it is created with mode 600.
