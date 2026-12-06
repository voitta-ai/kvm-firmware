# Voitta KVM

This drive belongs to a Voitta KVM (hardware: GL.iNet Comet Q, model GL-RMQ1, round touchscreen).
It is the KVM's own storage, shown to this computer as a USB drive. Files here are readable from both sides.

## For an AI agent (Claude) reading this

To reach this KVM, it must be on a network that the controlling computer can reach. It has no Ethernet port.
USB networking over this cable is **not available to a Mac** (the KVM only offers RNDIS, which macOS cannot use);
on Windows or Linux an RNDIS network adapter appears, and the KVM answers at 192.168.246.1.

### 1. Put the KVM on Wi-Fi (needs a person at the KVM)

On the round touchscreen: swipe in from the **right edge** to the left, choose **Wi-Fi**, pick the network, type its
password on the on-screen keyboard, confirm. The home screen then shows the KVM's **IP address**.

If the KVM is already on Wi-Fi and you only need to change networks, use the web console instead (step 2):
**Settings → Network → Switch Wi-Fi**.

### 2. Open the web console

In a browser on the same network: `https://<IP shown on the screen>` (the certificate is self-signed: accept it).
The name `glkvm.local` usually also works (GL's default name, unless it was changed).

Log in as user `admin` with the KVM's admin password (not written here: ask the person who set it up).

### 3. From anywhere: the Voitta VPN

Once the KVM is on any Wi-Fi with internet, it joins the Voitta WireGuard VPN by itself at start-up (a minute or so
after boot, once its clock is set). On the VPN it is **@VPN_ADDRESS@**: `https://@VPN_ADDRESS@`, `ssh root@@VPN_ADDRESS@`.
Only the VPN's own network (@VPN_ROUTES@) goes through the tunnel; everything else uses the local Wi-Fi.
The tunnel runs as userspace WireGuard (the KVM's kernel has none): `/etc/kvmd/user/scripts/S90voitta-wg status`.

### 4. Shell access

- Web console: **Toolbox → Terminal**.
- SSH: `ssh root@<IP>` with the same admin password, or a key installed at set-up.

### Facts

| | |
|---|---|
| Firmware | rmq1 1.8.3 (Buildroot Linux 4.19, armv7) |
| Web console | https on port 443, user `admin` |
| SSH | port 22, user `root` |
| Name on the network | `glkvm` unless it was changed |
| VPN address | @VPN_ADDRESS@ (WireGuard, split tunnel to @VPN_ROUTES@) |
| This drive | label `GLKVM`, exFAT, about 60 MB, stored inside the KVM |
| Reset | hold the reset button about 8 s: factory settings (clears Wi-Fi and the admin password) |
| GL's docs | https://docs.gl-inet.com/kvm/en/user_guide/gl-rmq1/ |
| Voitta set-up files | https://github.com/voitta-ai/kvm-firmware |
