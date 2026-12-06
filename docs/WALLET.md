# Your Monero wallet: set it up and connect MONMINE

This takes about 10 minutes, and you only do it once. At the end, every PC in your group mines into **your** wallet, and the pool sends your XMR there automatically.

- [Part 1: Make a wallet](#part-1-make-a-wallet) (skip it if you already have one)
- [Part 2: Copy your address](#part-2-copy-your-address)
- [Part 3: Connect MONMINE to it](#part-3-connect-monmine-to-it)
- [Part 4: Check that it works](#part-4-check-that-it-works)
- [Part 5: Getting paid](#part-5-getting-paid)
- [Problems?](#problems)

> **Two words to know**
> - **Address**: like an account number. It's safe to share, and it's all MONMINE needs.
> - **Secret words** (the "seed"): like the key to the safe. **Anyone who has them can take your money.** MONMINE never asks for them. Nobody honest ever will.

---

## Part 1: Make a wallet

Pick **one** of the two. The phone is easiest.

### Option A: Cake Wallet on your phone (iPhone or Android)

1. Install **Cake Wallet** from the App Store or Google Play. Check the publisher is *Cake Labs*: there are fake wallet apps.
2. Open it. When asked, choose a **PIN** for the app.
3. Tap **Create New Wallet**, choose **Monero (XMR)**, and give the wallet a name (for example "Mining").
4. The app shows your **secret words** (16 or 25 words, depending on the wallet type):
   - Write them **on paper**, in order, with the numbers.
   - Check every word twice.
   - Store the paper somewhere safe.
   - **No photos, no screenshots, no cloud notes, no email.**
5. The app may ask you to confirm a few of the words. Do that, and your wallet is ready.

### Option B: Feather Wallet on a computer (Mac, Windows, Linux)

1. Download Feather from **featherwallet.org**. Only from there.
2. Open it. Choose **Create new wallet**, and give it a name and a password.
3. Feather shows your **secret words**. Write them on paper, exactly as in step 4 of Option A.
4. Finish the steps. Feather connects to the Monero network by itself.

> Don't use an **exchange** deposit address (Binance, Kraken, Coinbase …) for mining. Exchanges don't recommend it, payouts can get lost, and MONMINE refuses integrated exchange addresses anyway. Mine to your own wallet. You can send the XMR on to an exchange later.

---

## Part 2: Copy your address

You need your wallet's **main address**. It is **95 characters** long and **starts with `4`**.

- **Cake Wallet:**
  1. Open the wallet and tap **Receive**.
  2. If the address shown starts with `8`, that's a *subaddress*. Switch to the **primary** address, which starts with `4`.
  3. Tap the address to copy it.
- **Feather:** open the menu **Wallet → Keys** and copy the **Primary address**. Feather's *Receive* tab shows subaddresses starting with `8`; it hides the primary one there on purpose.

Why the main address? Addresses starting with `8` (subaddresses) work at most pools, but the main address works at **every** pool. MONMINE accepts both, and warns you about an `8…` address.

You never have to type it: always copy and paste. MONMINE checks the address's built-in checksum, so a single wrong character is caught before you mine anything.

---

## Part 3: Connect MONMINE to it

Do this on your **hub**, the first PC (your Mac). The other PCs get the wallet from the hub automatically.

### Way 1: paste it during setup

1. Run `./monmine` (Mac/Linux) or double-click `monmine.cmd` (Windows).
2. Choose **[N] Start a new mining group**.
3. At **"Monero wallet address"**, paste the address and press Enter. You'll see:
   ```
   ✔ valid Monero address — checksum verified, no typos
   ```
4. Finish the setup (pool, names). Mining starts right away.

To get the address from your phone onto the computer:
- **iPhone → Mac:** use AirDrop, or Universal Clipboard (copy on the iPhone, paste on the Mac).
- **Anything else:** email it or send it in a chat to yourself.

Or use Way 2, which needs no copying between devices.

### Way 2: paste it on your phone (wallet on your phone)

1. During setup, at the wallet question, type **`P`** (*"My wallet is on my phone"*).
2. At the end, setup shows something like:
   ```
   Last step: connect your wallet from your phone
     1. On your phone (same Wi-Fi), open:  http://192.168.1.20:8080
     2. Type the PIN:                      4827
     3. Paste your wallet address in the orange box and tap Connect wallet.
   ```
3. On your phone, open that address in the browser and type the PIN.
4. In the orange **Connect your Monero wallet** box, paste the address from Cake Wallet and tap **Connect wallet**.

   <img src="img/phone-wallet.png" alt="Connect your Monero wallet on the phone" width="300">

5. Every PC starts digging within 15 seconds.

For safety, the web page can only connect the **first** wallet. Changing it later is only possible on the hub PC itself, so nobody else on your Wi‑Fi who knows the PIN can redirect your earnings.

### Change the wallet later

On the hub: run `monmine`, choose **[W] Wallet & pool**, then **Change wallet**, and paste the new address. Every PC switches within about 15 seconds. You don't need to do anything on the other PCs.

---

## Part 4: Check that it works

1. Run **`monmine doctor`** on the hub. Under **Mining pool** you should see:
   ```
   ✓ wallet 4xxxxx…xxxxxx is valid
   ✓ pool pool.supportxmr.com:443 accepts your wallet and sends work
   ```
   The doctor really logs in to the pool with your address, so this proves the pool accepts it.
2. Open the dashboard (`monmine dashboard`, or `http://<hub>:8080`). Each PC shows a hashrate and its miner hitting the potato.
3. After about **10–30 minutes**, check the pool's own website:
   1. Open **supportxmr.com** and paste your address into the address box.
   2. You'll see your PCs as workers (*My-Mac*, *Mac-mini*, *Mac-mini-2*, *HP-Laptop* …) and your pending balance growing.

---

## Part 5: Getting paid

- You don't need to claim anything. The **pool sends XMR to your wallet automatically** once your balance reaches the payout minimum.
- SupportXMR's default minimum is **0.3 XMR**. You can lower it to **0.1 XMR**: on supportxmr.com, enter your address, open the settings, and set the payout threshold.
- MONMINE's dashboard shows **Pending balance** (what the pool owes you), and announces *"Payout received"* when the pool sends it.
- The XMR shows up in Cake or Feather about **20 minutes** after the payout. The wallet may need a minute to sync when you open it.
- **Be realistic:** a few home PCs usually make well under 0.001 XMR a day, so reaching the minimum can take months. The dashboard's **Estimated / day** shows your own number, calculated from the live network.

---

## Problems?

| What you see | What to do |
|---|---|
| *"checksum mismatch: there is a typo"* | Copy and paste the address again; don't type it. |
| *"a Monero address is 95 characters long"* | Part of the address is missing. Copy it again in one piece. |
| *"integrated addresses … don't work for mining"* | That's an exchange deposit address. Use your own wallet's main address (Part 2). |
| *"this is a testnet/stagenet address"* | The wallet is in test mode. Create a normal (mainnet) wallet. |
| The phone can't open `http://…:8080` | The phone must be on the **same Wi‑Fi** as the hub, not mobile data. Run `monmine doctor` on the hub. |
| *"A wallet is already connected"* on the web page | Change it on the hub PC: `monmine` → **Wallet & pool**. |
| No balance at the pool after an hour | Run `monmine doctor`. If the pool shows **✗**, this network blocks mining: try another network, or pick another pool with `monmine wallet`. |
| You lost the secret words | If the wallet still opens, write them down again **now**: look for *Show seed* or *Backup* in the wallet's settings (in Cake Wallet: **Security and backup**). If the wallet is gone too, the money in it can't be recovered. |
