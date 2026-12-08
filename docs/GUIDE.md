# MONMINE: the full guide

The short version is in the [README](../README.md). Setting up for the first time? The **[step-by-step setup guide](SETUP.md)** shows every click.

MONMINE turns every computer you own (Mac, Windows or Linux, old ones too) into a Monero miner, and they all pay into **one wallet**. You set up the first PC (the **hub**). Every other PC joins with a **4‑digit PIN**.

![Every PC that joins becomes another miner hitting the potato](img/potato.gif)

## Install

One command, on every PC. No git, nothing else to install first. Website: **[monmine.vercel.app](https://monmine.vercel.app/)**

**Mac / Linux** (Terminal):

```bash
curl -fsSL https://monmine.vercel.app/install.sh | bash
```

**Windows** (PowerShell; right-click Start → *Terminal* or *Windows PowerShell*):

```powershell
irm https://monmine.vercel.app/install.ps1 | iex
```

This downloads MONMINE into your home folder (`~/MONMINE` or `%USERPROFILE%\MONMINE`) and opens the setup. Running the command again updates MONMINE and keeps your settings.

After that, just type **`monmine`** in any terminal. It first checks for a new version (and installs it, keeping your settings), then opens.

<details><summary>Other ways: straight from GitHub, git clone or ZIP</summary>

- **From GitHub:** `curl -fsSL https://raw.githubusercontent.com/ArhaanDev24/MONMINE/HEAD/install.sh | bash` or `irm https://raw.githubusercontent.com/ArhaanDev24/MONMINE/HEAD/install.ps1 | iex`
- **git:** `git clone https://github.com/ArhaanDev24/MONMINE && cd MONMINE && ./monmine`
- **ZIP:** on GitHub, **Code → Download ZIP** and unzip. Then double-click **`MONMINE.command`** (Mac) or **`monmine.cmd`** (Windows), or run `./monmine` (Linux).
</details>

## 1. First PC: start a group

The setup opens in the terminal:

1. It checks the PC: CPU, RAM, and whether it's a laptop.
2. Choose **[N] Start a new mining group**.
3. Paste your **Monero wallet address**:
   - No wallet yet? Press **H** for a step-by-step guide (Cake Wallet on your phone, or Feather Wallet on a computer). There's also the [full wallet guide](WALLET.md).
   - Wallet on your phone? Press **P**, and paste the address on your phone after setup.

   MONMINE checks the address's checksum, so a typo can't send your money to the wrong address.
4. Pick a pool (SupportXMR is recommended) and give the PC a name.
5. MONMINE installs itself and starts mining. It shows your **group PIN** in big digits, for example **`4827`**.

![Wallet help](img/wallet-help.png)

## 2. Every other PC: join with the PIN

Run MONMINE the same way on the next PC. Use the same Wi‑Fi or network as the hub. The first option is already filled in:

```
[1] Join "Home miners"  (found on your network)
```

Press **1**, type the **4‑digit PIN**, and confirm the PC's name. That's all. The PC gets the wallet and pool from the hub and starts digging, and a new miner walks up to the potato on the dashboard.

![Joining a group](img/join.png)

The PIN is only used to join. After that, each PC uses a long secret key it received from the hub. After 5 wrong PINs from one PC, that PC is blocked from joining for 10 minutes. You can change the PIN any time in **Settings** on the hub.

After setup, type `monmine` anywhere to open the menu.

## Your Monero wallet, step by step

**Full guide: [docs/WALLET.md](WALLET.md)**, with every step and every error message explained. The short version:

1. **Make a wallet** (3 minutes):
   - **Phone:** install **Cake Wallet** → **Create New Wallet** → **Monero**.
   - **Computer:** install **Feather** (featherwallet.org) → **Create new wallet**.
2. **Write the secret words on paper.** They *are* your money. No photos, never share them. MONMINE never asks for them.
3. **Copy your main address.** It starts with **4** and is 95 characters long.
   - **Cake:** Receive → *primary* address.
   - **Feather:** Wallet → Keys → *Primary address*.
4. **Connect MONMINE** on the hub PC. Either:
   - paste the address during setup; or
   - type **P** during setup, then on your phone open the web address setup shows (for example `http://192.168.1.20:8080`), enter the PIN, and paste the address into **Connect your Monero wallet**.
5. **Check it:** run `monmine doctor`. It should say *"pool … accepts your wallet and sends work"*. After 10–30 minutes, your PCs appear on supportxmr.com when you paste your address there.
6. **Change it later:** on the hub, `monmine` → **Wallet & pool**. All PCs switch by themselves.

## Getting paid

Your PCs don't mine *into* your wallet directly. They mine for the **pool**, and the pool counts every share your PCs find for **your wallet address**. Once your balance reaches the pool's payout minimum, the pool **sends the XMR to your wallet automatically**. You don't need to claim or withdraw anything.

- **SupportXMR** (the default) pays out at **0.3 XMR**. You can lower the minimum to **0.1 XMR**: on [supportxmr.com](https://supportxmr.com), enter your wallet address, open the settings, and set the payout threshold.
- The dashboard's **Pending balance** shows what the pool owes you. It updates every few minutes.
- When a payout arrives, the dashboard says *"Payout received"*, and the XMR shows up in Cake or Feather Wallet within about 20 minutes.
- Only the person with the wallet's **secret words** (seed) can spend the money. MONMINE never asks for them. It only needs the public address.

## The UI

**Terminal dashboard** (`monmine dashboard`): each PC is a pixel miner with its own colours. New PCs walk in, a PC that goes offline falls asleep, and a laptop on battery sits down and rests.

![Terminal dashboard](img/terminal-dashboard.png)

**Web dashboard**: open `http://<hub-PC>:8080` on any device, then sign in with the PIN. It has the same miners, plus a button that stops or starts the whole group.

![Web dashboard](img/web-dashboard.png)

Want to see it without mining? Run `monmine demo`: three PCs join a fake group.

## Laptops (cool & safe)

MONMINE detects laptops by itself and sets them up so the laptop stays usable:

- It **mines only while the charger is plugged in**, and stops as soon as the laptop runs on battery.
- It uses **about half the CPU**, at low priority, so the laptop stays cool and responsive. You can switch to *Full speed* in **Settings**.
- **Windows and Linux** laptops keep mining with the lid closed while plugged in. A **MacBook** sleeps when the lid closes, unless you choose *Until switched off* (see [Stay awake](#stay-awake)).

## What else you get

- **One switch for everything.** *Stop mining on all PCs* pauses the whole group within about 15 seconds, and it stays paused after reboots until you start it again.
- **Change the wallet once.** If you change the wallet or pool on the hub, every PC switches by itself.
- **Self-healing.** If the hub's IP address changes, the other PCs find it again on the network. If the hub is switched off, the other PCs keep mining to your wallet with the last settings, also after they restart. When the hub is back, what they mined meanwhile is added to the *Mined so far* counter.
- **Starts when the PC turns on** (no login needed), restarts the miner if it crashes, and keeps desktops awake. See [Start when the PC turns on](#start-when-the-pc-turns-on).
- **Speed:**
  - Macs and Linux compile XMRig for their own CPU, with a 0% dev fee.
  - Linux and Windows get huge pages and MSR tweaks.
  - **Auto-tune:** in its first half hour of mining (and after an XMRig update), each PC tries a few thread counts while it keeps mining, and keeps the fastest. `monmine tune` runs a full benchmark by hand (mining pauses for a few minutes) and shows before → after.
  - **RAM:** RandomX fast mode (about twice the hashrate) needs 2.3 GB. MONMINE uses it only when that still leaves room for your apps, and switches to light mode if the PC runs short of memory.
  - **Huge pages (Linux):** reserved to fit the RandomX mode and thread count, not a fixed amount. `monmine remove` puts the old value back.

## Commands

You rarely need these, because the menu does everything.

| Command | What it does |
|---|---|
| `monmine` | Open the menu (on the first run: the setup) |
| `monmine doctor` | **Check everything** and explain how to fix any problem |
| `monmine guide` [1-7] | The step-by-step setup guide in the terminal (also **[H]** in the menu) |
| `monmine dashboard` / `status` | Live dashboard / one-shot status |
| `monmine demo` | Show the dashboard with a fake 3‑PC group |
| `monmine group start` / `stop` | Start or stop mining on every PC (hub) |
| `monmine start` / `stop` | This PC only (`stop` stays off after a reboot) |
| `monmine code` | Show the group PIN and how to join |
| `monmine wallet` | Change the group's wallet or pool (on the hub) |
| `monmine tune` [sec\|quick] | Benchmark this PC: fastest and most efficient thread counts (MONMINE also does this by itself) |
| `monmine logs` / `update` | Miner log / update MONMINE |
| `monmine uninstall` | Remove the background service, keep the folder and settings |
| `monmine mode` [full\|balanced\|eco\|night\|always] [PC\|all] | Mining mode for a PC by name, `all` PCs, or the hub itself (hub; no argument: a menu) |
| `monmine power` [save on\|off] | Electricity use and cost; *Save electricity* on or off (hub) |
| `monmine autostart` [on\|off] | Start mining when the PC turns on (hub; `autostart hub on\|off` for the hub itself) |
| `monmine awake` [always\|plugged\|off] [PC\|all] | Stay awake for a PC by name or `all`: mine until switched off, only while plugged in, or let the PC sleep (hub) |

**Each PC (hub):** `monmine` → **[P] Each PC** sets one PC's mode, stay awake, save electricity and start at boot, or pauses it. On the web dashboard each PC's row has the same controls.

**Joined PCs follow the hub.** Mining settings (mode, stay awake, start at boot, electricity, stop/start all) are changed only on the hub or the web dashboard. On a joined PC these commands just show the current setting.
| `monmine remove` | **Delete MONMINE completely** from this PC (asks you to type DELETE) |
| `monmine defender` | Windows: open Windows Security to allow the miner |
| `monmine setup` | Run the setup again (create or join a different group) |
| `monmine firewall` | Re-apply the hub's firewall settings |


## If something doesn't work

Run **`monmine doctor`**, or **[C] Check everything** in the menu. It tests this PC, the network, the hub, the firewall, the pool (it logs in with your wallet to prove the pool accepts it), mining, and the group. Every ✗ line comes with the fix.

The usual suspects:

| Problem | Fix |
|---|---|
| A PC doesn't find the group | Same Wi‑Fi/router as the hub? Run `monmine doctor` **on the hub**, which checks its firewall. If it still doesn't show up, use **[J] Join a group by address**. |
| Mac: "can't reach" / no group found | macOS 15+ asks whether Terminal may use the local network. Turn it on in **System Settings → Privacy & Security → Local Network → Terminal**. |
| Hub on a Mac with the firewall on | Run `monmine firewall` on the hub. It allows MONMINE through the macOS firewall. |
| "Can't reach the mining pool" | Schools, offices and public Wi‑Fi often block mining. At home it works. You can also pick another pool with `monmine wallet`. |
| "The hub doesn't recognise this PC" | The hub was set up again. Open `monmine` on that PC: it asks for the PIN and joins again. It keeps mining meanwhile. |
| Hub's IP address changed | Nothing to do: the PCs find it again by themselves within 2 minutes. |
| Something else uses port 8080 on the hub | Nothing to do: the hub moves to 8081–8089 and tells the other PCs. |
| Two PCs have the same name | Nothing to do: the second becomes e.g. `Mac-mini-2`, so the pool counts them separately. |

## Requirements

- **Mac:** nothing to install first. If the Xcode Command Line Tools are missing, MONMINE opens Apple's installer and waits for it. [Homebrew](https://brew.sh) is optional: with it, XMRig is compiled with a 0% fee; without it, MONMINE uses the official build (1% fee).
- **Windows 10/11 (64-bit):** nothing. MONMINE installs Python if needed. If your network is marked *Public*, MONMINE offers to switch it to *Private*, so the PCs can find each other.
- **Linux:** any distro with systemd. Missing packages are installed with apt, dnf, yum, pacman, zypper or apk.
- Every PC needs a **64-bit** CPU and OS, and must be on the **same network as the hub**. If a PC can't find the hub, choose *[J] Join a group by address* and type the address that the hub shows under *Add another PC*.

## Mining modes

Choose how hard each PC works: **`monmine` → [M] Mining mode**, the dashboard on your phone, or `monmine mode eco HP-Laptop` (one PC) / `monmine mode eco all` on the hub.

| Mode | What it does |
|---|---|
| **Full speed** | All CPU threads. For PCs that only mine. Default on desktops. |
| **Balanced** | About ¾ of the CPU at low priority: the PC stays smooth while you use it. |
| **Eco / quiet** | About half the CPU at the lowest priority: cool, quiet fans, less electricity. Default on laptops. |
| **Night** | Eco from 08:00 to 22:00, Full speed from 22:00 to 08:00 (each PC's own clock). |
| **Always on** | Full speed, and *Stay awake* set to *Until switched off*: the PC mines until you switch it off. `monmine mode always` |

Set one mode for all PCs, or give a single PC its own. Laptops don't mine on battery, whatever the mode, unless *Stay awake* is set to *Until switched off*.

## Start when the PC turns on

Every PC starts mining by itself in the background when it's switched on or restarts. Nobody has to log in or type anything.

It's on by default. Switch it on the hub: **`monmine` → [X] Settings → [A] Start when the PC turns on**, the *Start PCs when they turn on* checkbox on the web dashboard, or:

| Command (on the hub) | What it does |
|---|---|
| `monmine autostart on` / `off` | all joined PCs |
| `monmine autostart hub on` / `off` | the hub itself (keep it on: while the hub is off, nobody can control the group) |

One PC can have its own setting: pick it in the menu, use the checkbox in its row on the web dashboard, or on the hub. A PC with it off keeps mining until it restarts; after that, type `monmine start` on it.

## Stay awake

A sleeping PC doesn't mine. Setup asks this on the hub; joined PCs follow it. Change it on the hub: **`monmine` → [Z] Stay awake** (for all PCs or one), or the *Stay awake* menu on the web dashboard.

| Setting | What it does |
|---|---|
| **Until switched off** (`always`) | Never sleeps: not when idle, not with the lid closed (MacBooks too), not on battery. It mines until you shut it down. Laptops pause below 15% battery so they can shut down cleanly. |
| **While plugged in** (`plugged`) | The default. No sleep while charging; on battery the PC sleeps and rests as usual. |
| **Normal sleep** (`off`) | The PC sleeps as it always did and mines while it's awake. |

Set it for all PCs or give one PC its own. The background service changes the power settings itself (`pmset`, `powercfg` or systemd), within about 15 seconds. `monmine remove` puts them back. Don't carry a laptop in a bag while it's set to *Until switched off*: it stays on and gets hot.

## Mined so far

The dashboard (terminal and web) shows a live counter of the Monero your group has mined: the total, today, and per hour, ticking every second. The hub adds up each PC's hashrate between check-ins, so it's an estimate; the pool's own balance (*Pending*) is the real number that gets paid out.

## Electricity

MONMINE shows how much power each PC uses while mining, the energy per day, and with your electricity price what it costs and whether mining pays off. Look in the dashboard, under **`monmine` → [E] Electricity**, or run `monmine power`.

**Save electricity** (off by default) makes each PC mine with the thread count that gives the most hashes per watt in its benchmark, as long as that keeps at least 85% of its best hashrate. Turn it on with `monmine power save on`, in [E] Electricity, or with the checkbox on the web dashboard. Where the power is measured, a PC that gets much less efficient (usually from heat) steps down one thread count. The **H/W** column (hashes per watt) is only shown for measured power.

- **Measured** on Macs (`powermetrics`) and most Linux PCs (RAPL), because the background service may read the CPU's power sensors.
- **Estimated** elsewhere (Windows), from the CPU model and how many threads mine. Estimated values show a `~`.
- Plus an allowance for the rest of the PC and power-supply losses. A plug-in power meter at the wall can read a little different.
- Set your price per kWh and currency during setup, in **[E] Electricity**, or on the web dashboard. Earnings use the live XMR price in your currency, from CoinGecko.

## Remove MONMINE

To delete MONMINE completely from a PC, type:

```bash
monmine remove
```

After you type `DELETE` to confirm, it:
- stops mining and removes the background service;
- removes the `monmine` command, the hub's firewall rules and the PC from the group's dashboard;
- puts the power settings back to normal, so the PC can sleep again;
- deletes the MONMINE folder with its settings, the miner and the logs.

Your Monero is not affected: it's in your wallet, or at the pool for your address. Python (and on a Mac, Apple's Command Line Tools) stay installed, because other apps may use them. It's also in the menu: **Settings → Remove MONMINE completely**.

## Good to know

- **Fees:** the pool takes about 0.6–1%. PCs that use the official XMRig build (Windows, or a Mac without Homebrew) keep a 1% XMRig dev fee. Compiled builds use 0%.
- **Windows Security says "Trojan" / "CoinMiner":** Windows reports **every** Monero miner like this, because criminals hide miners on other people's PCs. MONMINE uses the official open-source [XMRig](https://github.com/xmrig/xmrig) and checks its SHA-256 against XMRig's published list before installing it. MONMINE never changes Windows Security settings itself: you decide.
  - To allow it: **Windows Security → Virus & threat protection → Protection history**, click the *xmrig.exe* entry (in `MONMINE\build\bin`) → **Actions → Allow on device** (or **Restore**). Then type `monmine`. `monmine defender` opens that page for you, and `monmine doctor` shows what Windows Security flagged.
  - Allow only *xmrig.exe* in MONMINE's folder. Don't turn Windows Security off.
  - MONMINE no longer installs XMRig's *WinRing0* driver (flagged as *HackTool:WinRing0*, a known-vulnerable driver) and removes it from earlier installs. Leave a *WinRing0* entry blocked.
  - Another antivirus: allow the same folder there.
- **Firewall:** the hub needs TCP `8080`–`8089` and UDP `18089` open to your local network. MONMINE opens them itself on macOS, Windows (local network only, even on *Public* networks) and Linux (ufw or firewalld).
- **Security:** each PC's XMRig API listens only on that PC. The hub accepts only requests that carry the group's secret key. On Linux the miner runs as root, and on Windows as SYSTEM, because the speed-ups need it. Only run MONMINE on computers you own.
- **Be realistic:** CPU mining earns little.

  | CPU | Hashrate |
  |---|---|
  | Old dual-core | 0.3–0.8 kH/s |
  | Mac mini M1/M2 | about 2–3 kH/s |
  | Modern 8-core desktop | 6–10 kH/s |

  A few home PCs usually make cents to about a dollar a day. The dashboard shows an estimate based on the live network difficulty. Old PCs can cost more in electricity than they earn.
