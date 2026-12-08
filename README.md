<p align="center">
  <a href="https://monmine.vercel.app/"><img src="docs/img/banner.svg" alt="MONMINE: pixel miners dig a giant potato under a starry sky while Monero coins fly out" width="100%"></a>
</p>

<p align="center">
  <a href="https://monmine.vercel.app/"><img src="https://img.shields.io/badge/website-monmine.vercel.app-e8641c?style=for-the-badge" alt="Website"></a>
  <a href="https://github.com/ArhaanDev24/MONMINE/stargazers"><img src="https://img.shields.io/github/stars/ArhaanDev24/MONMINE?style=for-the-badge&color=ffd23f&logo=github" alt="GitHub stars"></a>
  <img src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FArhaanDev24%2FMONMINE%2FHEAD%2Fversion.json&query=%24.version&label=version&style=for-the-badge&color=1d1b17" alt="Version">
  <img src="https://img.shields.io/badge/Mac%20·%20Windows%20·%20Linux-2f8a3c?style=for-the-badge" alt="Mac, Windows and Linux">
</p>

<h3 align="center">All your PCs. One Monero wallet.</h3>
<p align="center">Install it on every computer you own. They mine together, into one wallet.</p>

---

## ⛏ Install

**Mac / Linux** — in Terminal:

```bash
curl -fsSL https://monmine.vercel.app/install.sh | bash
```

**Windows** — right-click Start → **Terminal (Admin)**:

```powershell
irm https://monmine.vercel.app/install.ps1 | iex
```

<p align="center"><img src="docs/img/terminal.svg" alt="The install in a terminal: a PC finds the group, types the PIN and joins the dig" width="720"></p>

## 🎮 How it works

| 1. Install | 2. Get a PIN | 3. Add PCs |
|:---:|:---:|:---:|
| Run the command on your first PC and paste your Monero wallet. | That PC becomes the hub and shows a 4-digit PIN. | Install on your other PCs and type the PIN. Done. |

Every PC then mines by itself, keeps going after a restart and updates itself. No wallet yet? → [wallet guide](docs/WALLET.md)

🧭 **New to this?** Follow the **[step-by-step setup guide](docs/SETUP.md)**: what to click, what to copy, what to press.

## 👀 Watch them dig

<table>
  <tr>
    <td width="62%"><img src="docs/img/terminal-dashboard.png" alt="Terminal dashboard with pixel miners, hashrate, power and a live mined counter"><p align="center"><sub>In the terminal: <code>monmine dashboard</code></sub></p></td>
    <td width="38%"><img src="docs/img/web-dashboard.png" alt="Web dashboard on a phone: modes, stay awake, start when PCs turn on, and the mined counter"><p align="center"><sub>On your phone: open the hub's address</sub></p></td>
  </tr>
</table>

## 🕹 Pick a mode

| Mode | Best for |
|---|---|
| 🚀 **Full speed** | for PCs that only mine |
| ⚖️ **Balanced** | mine and still use the PC |
| 🍃 **Eco** | cool and quiet, good for laptops |
| 🌙 **Night** | Eco by day, full speed at night |
| 🔋 **Always on** | full speed, never sleeps until you switch it off |

Change it any time on the hub (`monmine mode eco` or the menu) or on your phone. Joined PCs follow the hub.

## ✨ What you get

- 💰 **Live mined counter**: see your Monero add up every second
- ⚡ **Electricity check**: watts and cost per PC, and whether mining pays off
- 📱 **Phone control**: start, stop and change modes from any device on your Wi-Fi
- 🔌 **Starts by itself** when a PC turns on: no login, nothing to type (switch it off per PC on the hub)
- 🔄 **Updates itself**, keeps mining when the hub PC is off, and finds the hub again if its address changes
- 🩺 **`monmine doctor`** finds problems and tells you the fix

## ⌨️ Commands

| Command | What it does |
|---|---|
| `monmine` | open the menu |
| `monmine dashboard` | watch every PC mine, live |
| `monmine doctor` | find problems and how to fix them |
| `monmine guide` | step-by-step guide in the terminal |
| `monmine mode always` | change the mining mode |
| `monmine remove` | delete MONMINE completely |

🧭 **[Step-by-step setup](docs/SETUP.md)** · 📖 Everything else is in **[the full guide](docs/GUIDE.md)**: getting paid, laptops, Windows Security, all commands.

---

<p align="center">
  <b>Only use computers you own.</b> CPU mining earns little, and an old PC can cost more in electricity than it earns.<br>
  Check yours with the <a href="https://monmine.vercel.app/#cost">calculator</a> first.
</p>
<p align="center">⭐ If MONMINE is useful to you, star the repo. It helps others find it.</p>
