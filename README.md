# MONMINE

A Monero miner and cluster controller for any PC: Macs (Apple Silicon or Intel), Linux machines (any distro, old hardware included) and Windows 10/11 PCs. It is built around XMRig, the fastest open-source RandomX CPU miner.

Every computer you add mines to **one wallet**, under its own worker name. One command sets up, starts, stops or updates all of them, and a live dashboard adds up their hashrate.

## What it does on each machine

| | macOS | Linux | Windows |
|---|---|---|---|
| Miner | XMRig compiled on the machine (0% fee) | XMRig compiled on the machine (0% fee) | Official XMRig release, SHA-256 verified (1% minimum fee) |
| If compiling fails | Official release (1% fee) | Official static release (1% fee) | — |
| Runs at boot, no login needed | launchd daemon | systemd service | Scheduled task running as SYSTEM |
| Restarts if it crashes | ✓ | ✓ | ✓ |
| Sleep disabled | `pmset` + `caffeinate`, restarts after a power cut | sleep and suspend masked | `powercfg` |
| Speed boosts | Not throttled by macOS, runs on the performance cores | Huge pages + MSR mod (+10–50% on Intel/AMD) | Huge pages + MSR driver |

The same features apply on every system:

- **Old PCs:** if a PC has less than 3.5 GB of RAM, MONMINE switches to RandomX *light* mode by itself. It works with any 64-bit CPU, including ones without AES instructions. Monero cannot be mined on a 32-bit CPU or OS.
- **`tune`:** benchmarks several thread counts on each machine (cores, logical threads, and the L3-cache limit) and keeps the fastest.
- **Failover:** if the primary pool goes down, the miner switches to a backup pool, still paying the same wallet.

## 1. Set up the controller

The controller is the computer you run the commands from. It must be a Mac or Linux machine, and it also mines.

Requirements:

- **Mac:** Xcode Command Line Tools (`xcode-select --install`) and [Homebrew](https://brew.sh).
- **Linux:** nothing extra. Missing packages are installed with apt, dnf, yum, pacman, zypper or apk.

```bash
git clone <this repo> ~/MONMINE && cd ~/MONMINE
```

```bash
./bin/monmine init
```

`init` asks for your wallet address. For the nodes, enter `local` for now.

```bash
./bin/monmine install
```

## 2. Add your other PCs

**Mac:** turn on System Settings → General → Sharing → **Remote Login**, and install the Xcode Command Line Tools and Homebrew.

**Linux:** make sure SSH is running (`sudo apt install openssh-server` or the equivalent for your distro).

**Windows:** open PowerShell **as Administrator**, download the repo as a ZIP, unzip it to `C:\Users\<you>\MONMINE`, and run:

```powershell
powershell -ExecutionPolicy Bypass -File $HOME\MONMINE\windows\monmine.ps1 enable-ssh
```

This turns on Windows' built-in OpenSSH server. The SSH user must be an administrator.

Then, on the controller, copy your SSH key to each PC (this is optional, but saves typing passwords):

```bash
ssh-copy-id you@mac-mini-2.local
```

Add the PCs to the cluster. Prefix Windows PCs with `win:`:

```bash
./bin/monmine cluster add mac-mini-2.local me@192.168.1.40 win:Gamer@192.168.1.55
```

`cluster add` copies MONMINE and your config to each PC, installs it and starts mining. From then on, every PC mines to your wallet **all the time, including after reboots**, until you stop them:

```bash
./bin/monmine cluster stop
```

`cluster stop` stops every PC, and they stay stopped after a reboot. To mine again:

```bash
./bin/monmine cluster start
```

To watch the whole cluster:

```bash
./bin/monmine dashboard
```

The dashboard is at http://localhost:8080.

Optionally, find the fastest thread count on every PC (about 5 minutes per PC):

```bash
./bin/monmine cluster tune
```

### Windows PC without the cluster

You can also run a Windows PC on its own. Copy your `monmine.conf` into the MONMINE folder, or create one with `init`, then in an Administrator PowerShell:

```powershell
cd $HOME\MONMINE
```

```powershell
powershell -ExecutionPolicy Bypass -File windows\monmine.ps1 install
```

The other commands are `start`, `stop`, `status`, `logs`, `tune` and `uninstall`.

> **Antivirus:** Windows Defender and other antivirus tools flag every crypto miner as a "potentially unwanted app". On your own PC this is expected, and `install` adds a Defender exclusion for the MONMINE folder only. If you use another antivirus, exclude that folder there.

## Commands (controller: `./bin/monmine …`)

| Command | What it does |
|---|---|
| `init` | Create `monmine.conf` (wallet, nodes, API token) |
| `install` | Install XMRig and the boot service on this PC, then start mining |
| `start` / `stop` / `restart` | Control this PC's miner (`stop` stays off after a reboot) |
| `status` / `logs` | This PC's hashrate and shares, and the miner log |
| `tune [sec]` | Benchmark thread counts and save the fastest |
| `run` | Run in the foreground (for Linux without systemd) |
| `uninstall` | Remove the boot service |
| `cluster add <node>…` | Add PCs: `host`, `user@host`, `win:host`, `win:user@host` |
| `cluster remove <node>…` | Uninstall the miner on those PCs and drop them from the cluster |
| `cluster setup` | (Re)install on every node |
| `cluster update` | Push config changes (wallet, pool…) to every node and restart |
| `cluster start` / `stop` / `restart` / `tune` | Run the same command on every node |
| `cluster status` | Hashrate table for every node, plus the total |
| `dashboard` | Live web dashboard |

## Configuration

Everything is set in `monmine.conf`. See `monmine.conf.example` for every option:

- `WALLET`: your XMR address. Every node mines to it.
- `NODES`: the PCs in the cluster. `cluster add` and `cluster remove` edit this for you.
- `POOL_URL` / `BACKUP_POOL_URL`: SupportXMR (0.6% fee) is the default, with HashVault as the backup. For a fee-free, decentralized option, run [P2Pool](https://p2pool.io) on one PC and point `POOL_URL` at it, for example `192.168.1.10:3333` with `POOL_TLS="false"`.
- `RX_MODE`: `auto`, `fast` or `light`.
- `BUILD_MODE`: `auto`, `source` or `prebuilt`.
- `THREADS`, `CPU_PRIORITY`, `DONATE_LEVEL`, `API_PORT`, `DASHBOARD_PORT`.

Settings for one PC only (the result of `tune`, or `BUILD_MODE="prebuilt"` for a PC that can't compile) go in that PC's `monmine.local.conf`, which is never copied to other nodes.

After you edit `monmine.conf`, run `./bin/monmine cluster update`.

## Be realistic

CPU mining earns little. Rough hashrates per machine:

| CPU | Hashrate |
|---|---|
| Old dual-core | 300–800 H/s |
| Mac mini M1 | 2–3 kH/s |
| Modern 8-core desktop | 6–10 kH/s |
| Ryzen 7950X | 15–20+ kH/s |

A few home PCs typically earn cents to a dollar or so a day. Old PCs draw a lot of power for little hashrate. Before you leave anything running 24/7, put each machine's measured hashrate (`cluster status`) and your electricity price into a mining calculator.

## Security notes

- Each PC's XMRig API listens on port `API_PORT` on your LAN. It is **read-only**: restricted mode means nobody can reconfigure the miner remotely. It also requires the random token in `monmine.conf`.
- `monmine.conf` holds your wallet address and that token. It has mode 600 and is in `.gitignore`.
- On Linux the miner service runs as root, and on Windows as SYSTEM. This is needed for the huge-pages and MSR speed-ups. Only run it on machines you own.
