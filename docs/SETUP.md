# Setup guide: from zero to mining, step by step

No experience needed. Follow the steps in order and copy exactly what's in the grey boxes.
The same guide is built into MONMINE: press **H** in setup or in the menu, or type `monmine guide`.

**Time:** about 10 minutes for the first PC, 2 minutes for every other PC.

- [Before you start](#before-you-start)
- [Step 1: Get a Monero wallet](#step-1-get-a-monero-wallet)
- [Step 2: Open a terminal](#step-2-open-a-terminal)
- [Step 3: Install on your first PC (the hub)](#step-3-install-on-your-first-pc-the-hub)
- [Step 4: Add your other PCs](#step-4-add-your-other-pcs)
- [Step 5: Check that it works](#step-5-check-that-it-works)
- [Step 6: Watch it from your phone](#step-6-watch-it-from-your-phone)
- [Everyday use](#everyday-use)
- [If something goes wrong](#if-something-goes-wrong)

---

## Before you start

✅ Computers you **own** (Mac, Windows 10/11 or Linux, 64-bit)
✅ All of them on the **same Wi-Fi or router**
✅ Internet at **home** (school, office and public Wi-Fi often block mining)
✅ Your computer password (Mac/Linux), or an admin account (Windows)

---

## Step 1: Get a Monero wallet

Your Monero is paid into **your own wallet**. MONMINE only needs its **address**. Skip this step if you already have a wallet.

1. On your phone, install **Cake Wallet**: [cakewallet.com](https://cakewallet.com) (App Store or Google Play, publisher *Cake Labs*).
   On a computer, use **Feather Wallet** instead: [featherwallet.org](https://featherwallet.org).
2. Tap **Create New Wallet** → **Monero (XMR)**.
3. Write the **secret words** on paper. ⚠️ Anyone with these words can take your money. No photos, never share them. MONMINE never asks for them.
4. Copy your address:
   - **Cake Wallet:** tap **Receive**, use the address that starts with **4**.
   - **Feather:** **Wallet → Keys → Primary address**.

It starts with **4** and is **95 characters** long, like `4AbC…` (copy the whole thing, never type it).

Wallet on your phone and hard to copy to the PC? No problem: in Step 3 you can type **P** and paste it on your phone instead.

More detail: **[wallet guide](WALLET.md)**.

---

## Step 2: Open a terminal

A terminal is a window where you paste a command. Pick your computer:

| Computer | How to open it |
|---|---|
| **Mac** | Press **⌘ Cmd + Space**, type `Terminal`, press **Enter** |
| **Windows 11** | Right-click the **Start** button → **Terminal (Admin)** → click **Yes** |
| **Windows 10** | Right-click the **Start** button → **Windows PowerShell (Admin)** → click **Yes** |
| **Linux** | Press **Ctrl + Alt + T** |

**How to paste** in a terminal:

| Mac | Windows | Linux |
|---|---|---|
| **⌘ Cmd + V** | **Ctrl + V** or right-click | **Ctrl + Shift + V** |

---

## Step 3: Install on your first PC (the hub)

The first PC becomes the **hub**: it holds your wallet, and the other PCs join it. Pick a PC that's usually switched on.

### 3.1 Paste the install command

**Mac / Linux**, copy this:

```bash
curl -fsSL https://monmine.vercel.app/install.sh | bash
```

**Windows**, copy this:

```powershell
irm https://monmine.vercel.app/install.ps1 | iex
```

Paste it into the terminal and press **Enter**. It downloads MONMINE (about a minute) and opens the setup.

> **Mac:** a window may ask to install the *Command Line Tools*. Click **Install** and wait. MONMINE continues by itself.

### 3.2 Answer the setup questions

Use the keyboard. Press the letter shown in brackets, or **Enter** to accept the suggestion.

| The screen asks | What to do |
|---|---|
| **How should this PC mine?** | Press **N** (*Start a new mining group*) |
| **Monero wallet address** | Paste your address, press **Enter**. You should see *✔ valid Monero address*. <br>No wallet? Type **H**. Wallet on your phone? Type **P**. |
| **Mining pool** | Press **1** (SupportXMR, recommended) |
| **Group name** | Press **Enter** (or type a name like `Home miners`) |
| **Name for this PC** | Press **Enter** (or type a name like `Office-PC`) |
| **Donate 1% to the XMRig developers?** | Press **N** or **Y**, your choice |
| **Mining mode** | Press **A** (*Automatic*). Want it to never stop? Press **O** (*Always on*). [What the modes do](#mining-modes) |
| **Stay awake** | Press **P** (*While plugged in*), the safe choice |
| **Currency** | Type yours, for example `USD`, `EUR` or `INR`, press **Enter** |
| **Price of 1 kWh** | Type the price from your electricity bill (like `0.25`), or press **Enter** to skip |
| **Start mining with these settings?** | Press **Y** |

### 3.3 Allow the install

- **Mac / Linux:** it asks *"Your password is needed once…"*. Type your computer password and press **Enter**. ⚠️ Nothing shows while you type. That's normal.
- **Mac:** if asked *"Terminal would like to find devices on your local network"*, click **Allow**.
- **Windows:** if **Windows Security** pops up about *xmrig.exe*, see [Windows Security](#windows-security-says-trojan-or-coinminer) below.

### 3.4 Write down your PIN

At the end you see **You're mining!** and a big **4-digit PIN**, for example:

```
GROUP PIN
 4827
Web dashboard: http://192.168.1.20:8080
```

📝 Write down the **PIN** and the **web dashboard address**. You need them for your other PCs and your phone.

Lost it? Type `monmine` on the hub and press **A** (*Add another PC*).

**Did you type P for the wallet?** Do this now:
1. On your phone (on the same Wi-Fi), open the **web dashboard address** in the browser.
2. Type the **PIN**.
3. Paste your wallet address into the orange **Connect your Monero wallet** box and tap **Connect wallet**.

---

## Step 4: Add your other PCs

Do this on every other computer. Same Wi-Fi as the hub.

1. Open a terminal ([Step 2](#step-2-open-a-terminal)).
2. Paste the **same install command** as in [3.1](#31-paste-the-install-command) and press **Enter**.
3. Answer the questions:

| The screen asks | What to do |
|---|---|
| **How should this PC mine?** | Press **1** (*Join "Home miners"*, found on your network) |
| **PIN** | Type the 4-digit PIN from the hub, press **Enter** |
| **Name for this PC** | Press **Enter** |
| Password (Mac/Linux) | Type your computer password, press **Enter** |

Done. This PC now mines into the same wallet, with the group's settings. Mode, stay awake and start at boot are changed only on the hub (or your phone).

**No "Join" option?** The PC didn't find the hub by itself:
1. Press **J** (*Join a group by address*).
2. Type the hub's address, the number from the web dashboard address, like `192.168.1.20`.
3. Type the PIN.

---

## Step 5: Check that it works

On the hub, paste this into the terminal and press **Enter**:

```bash
monmine doctor
```

✓ means good. ✗ means a problem, and the line below tells you the fix.

These are the important lines:

```
✓ wallet 4AbCdE…xYz123 is valid
✓ pool pool.supportxmr.com:443 accepts your wallet and sends work
```

**Check at the pool** after 10–30 minutes:
1. Open **[supportxmr.com](https://supportxmr.com)**.
2. Paste your wallet address into the box at the top.
3. You see each PC by name, and your balance growing.

---

## Step 6: Watch it from your phone

1. Connect your phone to the **same Wi-Fi** as the hub (not mobile data).
2. Open the **web dashboard address** from [3.4](#34-write-down-your-pin) in the browser, like `http://192.168.1.20:8080`.
3. Type the **PIN**.

You see every PC mining, the total hashrate and the Monero mined so far. You can also stop and start all PCs and change modes from there.

📌 Tip: use **Add to Home Screen** in your browser to get it as an app.

On a PC, type `monmine dashboard` for the same view in the terminal.

---

## Everyday use

**You don't need to do anything.** Every PC mines in the background, starts again after a restart and updates itself.

To change something, type `monmine` in a terminal to open the menu, or use these commands:

| I want to… | Type this |
|---|---|
| Open the menu | `monmine` |
| Watch all PCs mine | `monmine dashboard` |
| Stop only this PC | `monmine stop` |
| See electricity cost | `monmine power` |
| Change or pause one PC (on the hub) | `monmine` → **P** Each PC |
| Stop all PCs (on the hub) | `monmine group stop` |
| Start all PCs again (on the hub) | `monmine group start` |
| Start mining when the PC turns on (on the hub; on by default) | `monmine autostart on` |
| Make one PC quieter (on the hub) | `monmine mode eco HP-Laptop` |
| One PC mines nonstop, never sleeps (on the hub) | `monmine mode always HP-Laptop` |
| Same for every PC (on the hub) | `monmine mode eco all` |
| Use less electricity (on the hub) | `monmine power save on` |
| See the PIN again (on the hub) | `monmine code` |
| Change the wallet (on the hub) | `monmine wallet` |
| Find a problem | `monmine doctor` |
| Read this guide in the terminal | `monmine guide` |
| Delete MONMINE from this PC | `monmine remove` |

### Mining modes

| Mode | Use it when |
|---|---|
| **Full speed** | The PC only mines |
| **Balanced** | You use the PC while it mines |
| **Eco** | Laptops, or you want it cool and quiet |
| **Night** | Eco during the day, full speed at night |
| **Always on** | Full speed, never sleeps until you switch it off |

### Getting paid

You don't need to claim anything. The pool sends Monero to your wallet by itself once you have **0.3 XMR**. On [supportxmr.com](https://supportxmr.com) you can lower that to 0.1 XMR: paste your address, then open **Settings**.

Be realistic: a few home PCs earn cents to about a dollar a day, so the first payout can take a while.

---

## If something goes wrong

First, always run:

```bash
monmine doctor
```

### "monmine: command not found"

Close the terminal, open a new one and try again. Still not working? Paste the install command from [3.1](#31-paste-the-install-command) again. It keeps your settings.

### A PC doesn't find the group

- Is it on the **same Wi-Fi** as the hub?
- **Mac:** open **System Settings → Privacy & Security → Local Network** and switch on **Terminal**.
- Run `monmine doctor` **on the hub**. It checks the hub's firewall.
- Still nothing? Use **J** (*Join a group by address*) from [Step 4](#step-4-add-your-other-pcs).

### Windows Security says "Trojan" or "CoinMiner"

Windows says this about **every** Monero miner. MONMINE uses the official open-source XMRig and checks it before installing.
1. Open **Windows Security → Virus & threat protection → Protection history**.
2. Click the **xmrig.exe** entry.
3. Click **Actions → Allow on device**.
4. Type `monmine` again.

Shortcut: type `monmine defender` to open that page. Don't turn Windows Security off. If you see a **WinRing0** entry, leave it blocked: MONMINE doesn't need it.

### "Can't reach the mining pool"

Your network blocks mining. That's common at schools, offices and on public Wi-Fi. Try at home, or pick another pool with `monmine wallet`.

### The phone can't open the dashboard

The phone must be on the **same Wi-Fi** as the hub, with mobile data off. Check the address with `monmine code` on the hub.

### The hub PC is switched off

Nothing to do. The other PCs keep mining to your wallet with the last settings, also after a restart. You just can't see or change the group until the hub is back on. Then the mined counter catches up.

### Laptop isn't mining

By default, laptops mine **only while plugged in**. Plug it in. To mine on battery too, type `monmine awake always <the laptop's name>` on the hub (it stops at 15% battery).

### A PC doesn't mine after a restart

On the hub: `monmine` → **X Settings** → **A Start when the PC turns on**, and switch it on for that PC. Or type `monmine start` on the PC.

### Start over

Type `monmine setup` to create or join a different group.

---

📖 Everything else, like how it works, the electricity numbers and the security details, is in **[the full guide](GUIDE.md)**.

**Only use computers you own.** Mining uses electricity, and an old PC can cost more than it earns. Check yours with the [calculator](https://monmine.vercel.app/#cost) first.
