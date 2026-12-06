```
      _____     .-^-.
     [_____]  ./  |  \.         __  __  ___  _  _ __  __ ___ _  _ ___
     ( o o )      |            |  \/  |/ _ \| \| |  \/  |_ _| \| | __|
      \ - /      /             | |\/| | (_) | .` | |\/| || || .` | _|
    ___\|/______/              |_|  |_|\___/|_|\_|_|  |_|___|_|\_|___|
       /|
      / |                        Monero mining for every PC you own,
     /  |           .-~~~~~~~-.  pooled into one wallet.
       / \       .-'  .    o   '-.
      /   \     (   o    .   o    )
     /     \     '-.   o    .  .-'
  ~~~~~~~~~~~~~~~~~~'~-.....-~'~~~~
```

# MONMINE

MONMINE turns every computer you own (Mac, Linux or Windows, including old ones) into a Monero miner, and all of them pay into **one wallet**. You set up the wallet once on the first PC. Every other PC joins with a short group code.

## Start: first PC

**Mac / Linux:**

```bash
git clone https://github.com/ArhaanDev24/MONMINE
```

```bash
cd MONMINE && ./monmine
```

**Windows:** on GitHub, click **Code → Download ZIP**, unzip it, and double-click **`monmine.cmd`**.

The setup wizard opens in the terminal:

1. It checks the PC (64-bit CPU and how much RAM it has).
2. Choose **"Start a new mining group"**.
3. Paste your **Monero wallet address**. MONMINE verifies the address's built-in checksum, so a typo can't send your earnings to a wrong address. If you don't have a wallet yet, the wizard tells you where to get one (Cake Wallet, Feather, Monero GUI).
4. Pick a pool. SupportXMR is recommended. Then name the group and the PC.
5. MONMINE installs itself and starts mining. It shows your **group code**, for example `7KQ2-X9FD-3PLA`.

## More PCs: join the group

On each other PC on the same network, run the same command (`./monmine`, or `monmine.cmd` on Windows) and choose **"Join my existing group"**. MONMINE finds the first PC on the network automatically, so you only type the group code. That's all: the PC receives the wallet and pool settings from the group and starts mining.

After setup, typing `monmine` from anywhere opens the menu.

## What you get

- **A terminal UI:** a setup wizard, a menu, and a live dashboard with every PC's hashrate, shares, uptime and your pending balance. The ASCII miner keeps hitting the potato while you mine, and takes a nap on it when mining is paused.
- **A web dashboard** at `http://<first-PC>:8080`. Sign in with the group code. It has a button that starts or stops all mining.
- **One switch for the whole group.** "Stop mining on all PCs" pauses every PC within about 15 seconds, and they stay paused until you start them again, including after reboots. You can also stop just one PC.
- **Change the wallet once.** If you change the wallet or pool on the first PC (the hub), every PC switches by itself.
- **Mining keeps going if the hub is off.** PCs keep mining with the last settings they received.
- **Runs at boot without anyone logging in,** restarts if XMRig crashes, and stops the PC from sleeping.
- **Speed:**
  - Macs and Linux PCs compile XMRig for their own CPU, with a 0% dev fee.
  - Linux uses huge pages and the MSR mod (+10–50% on Intel/AMD).
  - Windows uses huge pages and the MSR driver.
  - Macs run unthrottled, on the performance cores.
  - **Tune** benchmarks each PC to find its fastest thread count.
- **Old PCs:** with less than 3.5 GB of RAM, MONMINE switches to RandomX light mode by itself. If a PC can't compile XMRig, MONMINE downloads the official release and verifies its checksum first. It works with any 64-bit CPU. Monero can't be mined on a 32-bit CPU or OS.

## Commands

You rarely need these, because the menu does everything.

| Command | What it does |
|---|---|
| `monmine` | Open the menu (on the first run: the setup wizard) |
| `monmine dashboard` / `status` | Live dashboard or a one-shot status |
| `monmine group start` / `stop` | Start or stop mining on every PC in the group |
| `monmine start` / `stop` | This PC only (`stop` stays off after a reboot) |
| `monmine code` | Show the group code |
| `monmine wallet` | Change the group's wallet or pool (on the hub) |
| `monmine tune` | Find the fastest thread count for this PC |
| `monmine logs` / `update` / `uninstall` | The miner log, update MONMINE, remove MONMINE |
| `monmine setup` | Run the wizard again (create or join a different group) |

## Requirements

- **Mac:** Xcode Command Line Tools (`xcode-select --install`). Optionally [Homebrew](https://brew.sh) so MONMINE can compile XMRig with 0% fee; without it, it uses the official build (1% fee).
- **Linux:** any distro with systemd. Missing packages are installed with apt, dnf, yum, pacman, zypper or apk. Without systemd, use `monmine run`.
- **Windows 10/11 (64-bit):** nothing. MONMINE asks for admin rights and installs Python if it's missing.
- All PCs must be on the same network as the first PC, so they can reach it. If discovery doesn't find it, type the hub's address, which the hub shows under "Add another PC".

## Good to know

- **Fees:** the pool takes about 0.6–1%. PCs that use the official XMRig build (all Windows PCs, and any Mac or Linux PC that can't compile) keep a 1% XMRig dev fee. PCs that compile XMRig keep 0% unless you choose to donate.
- **Antivirus:** Windows Defender flags every crypto miner as a "potentially unwanted app". MONMINE adds a Defender exclusion for its own folder only. If you use another antivirus, exclude that folder there.
- **Firewall:** the hub PC needs TCP port `8080` and UDP port `18089` open on your network. MONMINE opens them on Windows, and on Linux with ufw or firewalld. On a Mac with the firewall turned on, allow incoming connections for Python.
- **Security:** each PC's XMRig API listens only on that PC itself. The hub accepts only requests that carry the group code, and wrong guesses are slowed down. On Linux the miner runs as root, and on Windows as SYSTEM, which the speed-ups need. Only run MONMINE on computers you own.
- **Be realistic:** CPU mining earns little.

  | CPU | Hashrate |
  |---|---|
  | Old dual-core | 0.3–0.8 kH/s |
  | Mac mini M1 | about 2–3 kH/s |
  | Modern 8-core desktop | 6–10 kH/s |

  A few home PCs usually make cents to about a dollar a day. Old PCs often cost more in electricity than they earn, so check your hashrate against your power price.
