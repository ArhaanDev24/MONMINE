# MONMINE

**All your PCs. One Monero wallet.**
Install it on every computer you own. They mine together.

![Every PC that joins becomes another miner digging the potato](docs/img/potato.gif)

## Install

**Mac / Linux** (Terminal):

```bash
curl -fsSL https://monmine.vercel.app/install.sh | bash
```

**Windows** (right-click Start → Terminal (Admin)):

```powershell
irm https://monmine.vercel.app/install.ps1 | iex
```

## How it works

1. **First PC:** run the command and paste your Monero wallet address. You get a 4-digit PIN.
2. **Other PCs:** run the same command and type the PIN.
3. **Done.** They mine by themselves, even after a restart, and update themselves.

No wallet yet? See the [wallet guide](docs/WALLET.md).

## Modes

| | |
|---|---|
| **Full speed** | for PCs that only mine |
| **Balanced** | mine and still use the PC |
| **Eco** | cool and quiet (laptops) |
| **Night** | Eco by day, full speed at night |
| **Always on** | full speed, never sleeps until you switch it off |

## Commands

| | |
|---|---|
| `monmine` | open the menu |
| `monmine dashboard` | watch every PC mine, live |
| `monmine doctor` | find problems and how to fix them |
| `monmine mode always` | change the mode |
| `monmine remove` | delete MONMINE completely |

Everything else: [the full guide](docs/GUIDE.md) · website: [monmine.vercel.app](https://monmine.vercel.app/)

> Only use computers you own. CPU mining earns little, and an old PC can cost more in electricity than it earns: check with the [calculator](https://monmine.vercel.app/#cost).
