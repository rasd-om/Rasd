# Reaching RASD from anywhere, privately, with Tailscale

Tailscale puts your own devices on a private network. Your iPhone can then open RASD on your Mac
from anywhere — another city, mobile data — while nobody else on the internet can reach it at all.
It is free for personal use. About ten minutes.

RASD keeps running on your Mac; the phone and iPad only display it. **The Mac must be switched on,
awake, and running RASD** whenever you want to use it remotely.

## 1. On the Mac

1. Install Tailscale from the **Mac App Store** (search "Tailscale") or from
   https://tailscale.com/download.
2. Open it. A Tailscale icon appears in the menu bar at the top of the screen. Click it and choose
   **Log in**. Sign in with Apple, Google or Microsoft — this creates your private network.
3. Click the menu-bar icon again. Your Mac now has a name, such as `alis-macbook-pro`, and an
   address starting with `100.`. Note both.

## 2. On the iPhone, iPad or Android phone

1. Install **Tailscale** from the App Store or Google Play.
2. Open it and sign in with the **same account** you used on the Mac.
3. Allow it to add a VPN configuration when asked, and switch it on.

## 3. Open RASD

On the phone, in Safari or Chrome, go to:

```
http://alis-macbook-pro:8080
```

using your Mac's own name from step 1. If the name does not work, use the `100.` address instead,
for example `http://100.101.102.103:8080`.

Sign in as usual. Done.

If the page does not load:

- **Is RASD running on the Mac?** In Terminal, in the project folder: `docker compose ps` — every
  service should say *running* or *healthy*.
- **Is Tailscale switched on** on both devices?
- **Is the Mac firewall blocking it?** System Settings → Network → Firewall → Options, and allow
  Docker.

## 4. Optional: a proper HTTPS address

Tailscale can give RASD a real encrypted address such as
`https://alis-macbook-pro.your-tailnet.ts.net`, with a valid certificate — no browser warnings.

1. In the Tailscale admin console (https://login.tailscale.com/admin/dns), turn on **MagicDNS** and
   **HTTPS Certificates**.
2. Click the Tailscale menu-bar icon → **Settings** → install the command-line tool if offered.
3. In Terminal:

```bash
tailscale serve --bg 8080
```

4. It prints the `https://…ts.net` address. Open that on your phone.

To stop serving it:

```bash
tailscale serve reset
```

This address is still visible **only to devices signed in to your Tailscale account**. It is not
on the public internet. Do not use Tailscale **Funnel**, which is the feature that *does* publish to
the public internet — this build is not ready for that (see
[security-limitations.md](security-limitations.md)).

## 5. Keep the Mac awake

If the Mac sleeps, RASD stops answering. While you need remote access, either:

- System Settings → Battery (or Energy) → turn on *Prevent automatic sleeping when the display is
  off*, and keep it plugged in; or
- in Terminal, run this and leave the window open:

```bash
caffeinate -dis
```

## Sharing with someone else

Invite them in the Tailscale admin console under **Users**, or share just this one Mac with them
under **Machines → Share**. They install Tailscale, accept the invitation, and can then open the
same address. Give them their own RASD account rather than sharing yours — every action is recorded
against the account that performed it.
