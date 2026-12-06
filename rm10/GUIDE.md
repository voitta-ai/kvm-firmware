# Comet Pro (GL-RM10): set-up guide

Tested on a real unit with firmware **V1.7.2**. About 15 minutes.

> **Rules for an agent carrying this out**
> - Steps marked **[person]** need a human at the KVM or at a keyboard. Ask, and wait for the answer.
> - Never print, log or paste the contents of the WireGuard file or any password. Send the file to the KVM over
>   SSH's standard input, as shown; never put a key or a password on a command line.
> - Run `setup.sh` only on the KVM. Change nothing else on the KVM and nothing on the person's router.
> - If a step prints `STOP:` or `FAIL`, stop and tell the person what it said. Do not work around it.

The commands below use the name `voitta-kvm` for the KVM; step 3 sets that name up on your computer.

## 1. Connect it [person]

1. Power the KVM. Connect it to the computer it will control (HDMI and USB), as in
   [GL's quick setup guide](https://docs.gl-inet.com/kvm/en/user_guide/gl-rm10/quick_setup_guide/).
2. Plug in an Ethernet cable if you can. Without one, join Wi-Fi on the KVM's touch screen now; you can add Wi-Fi to
   the Voitta screen later (step 6).
3. Read the KVM's IP address off its screen.

## 2. First start [person]

1. On a computer on the same network, open `https://` followed by that address in a browser. The certificate warning is expected (the KVM
   signs its own certificate): continue.
2. Set the admin password when asked. The same password is the `root` password for SSH.
3. Look at the firmware version in the top right corner.
   - **V1.7.2:** go on.
   - **Anything else:** this set-up was not tested on it. Either go on and add `--any-firmware` in step 4 (the script
     still checks that everything it needs is there, and step 5 proves the result), or change the firmware first:
     [how to upgrade](https://docs.gl-inet.com/kvm/en/faq/firmware_upgrade/), images at
     [GL's download centre](https://dl.gl-inet.com/kvm/rm10/stable).

## 3. Let your computer in without a password

After this step `ssh voitta-kvm` works without a password, so an agent can do the rest.

The key must be an **ECDSA** key. The KVM's SSH server (Dropbear 2019.78) refuses the two usual kinds, ed25519 and
RSA, with "Permission denied", so a key you already have will most likely not work.

```sh
# a key just for this KVM
ssh-keygen -t ecdsa -N "" -f ~/.ssh/voitta_kvm

# a name for the KVM; replace 192.168.1.50 with the address from step 1
cat >> ~/.ssh/config <<'END'

Host voitta-kvm
    HostName 192.168.1.50
    User root
    IdentityFile ~/.ssh/voitta_kvm
    IdentitiesOnly yes
END
```

**[person]** Run this in a terminal and type the admin password when asked (the only time it is needed):

```sh
ssh-copy-id -i ~/.ssh/voitta_kvm.pub voitta-kvm
```

Check: `ssh voitta-kvm 'cat /etc/version'` asks for nothing and prints `RK_MODEL=RM10` and the firmware version.

## 4. Install

From the unpacked release folder. Replace the path of your WireGuard file.

```sh
# the set-up files, into a private folder in the KVM's memory (gone at the next reboot)
ssh voitta-kvm 'rm -rf /tmp/voitta && mkdir /tmp/voitta'
COPYFILE_DISABLE=1 tar -C rm10/device -cf - . | ssh voitta-kvm 'tar -C /tmp/voitta -xof - && chown 0:0 /tmp/voitta && chmod 700 /tmp/voitta'

# the WireGuard file, over SSH's standard input
ssh voitta-kvm 'umask 077; cat > /tmp/voitta/client.conf' < ~/Downloads/my-kvm.conf

# install, then delete the copy of the file
ssh voitta-kvm 'cd /tmp/voitta && sh setup.sh install client.conf; rc=$?; rm -f client.conf; exit $rc'
```

Expected output, with your own addresses:

```
firmware V1.7.2 release1 (tested)
VPN: 10.8.0.5, routes 10.8.0.0/24, server vpn.example.com:51820
mouse: relative from the next reboot
installed. ...
```

What it does:

- **VPN.** Writes `/etc/kvmd/user/wireguard/wg0.conf` (readable by root only) from your file, and starts the tunnel
  now and at every boot.
  - Only the VPN's own network goes through the tunnel, whatever `AllowedIPs` your file has. A "send everything
    through the VPN" file is fine to use as it is; the KVM keeps its own internet connection.
  - To reach more networks through the tunnel, add `--routes "10.8.0.0/24, 10.9.0.0/24"`.
  - The file's `DNS` line is not used.
- **Screen.** The KVM's screen shows the Voitta mark and the VPN state instead of GL's screen.
- **Mouse.** The computer sees one ordinary (relative) mouse instead of GL's default absolute one. Skip this with
  `--keep-mouse`.

If it stops with `overlaps`: the VPN and the KVM's own network use the same addresses, so the two cannot work
together. Whoever runs the VPN has to help; do not go on.

## 5. Reboot and check

```sh
ssh voitta-kvm reboot
# wait about two minutes, then:
ssh voitta-kvm 'rm -rf /tmp/voitta && mkdir /tmp/voitta'
COPYFILE_DISABLE=1 tar -C rm10/device -cf - setup.sh | ssh voitta-kvm 'tar -C /tmp/voitta -xof -'
ssh voitta-kvm 'sh /tmp/voitta/setup.sh check'
```

If `ssh` cannot connect after the reboot, the router may have given the KVM another address (it did in our test).
**[person]** Read the address off the KVM's screen again and change `HostName` in `~/.ssh/config`. Reserving the
address for the KVM in the router's settings avoids this.

Every line must start with `ok` or `note`, and the last line must be `ALL OK`:

```
ok    firmware V1.7.2 release1
ok    boot scripts in place
ok    wg0.conf is private (mode 600)
ok    tunnel up as 10.8.0.5
ok    handshake 31 s ago
ok    the VPN's first address, 10.8.0.1, answers
ok    Voitta screen running
ok    mouse relative
note  cable: 192.168.1.50/24   Wi-Fi: none
note  Wi-Fi on the screen: none set
ALL OK
```

| It says | It means |
|---|---|
| `tunnel not up yet` | Normal in the first minute after a start: the KVM is checking its clock. Check again. |
| `no handshake yet` | The server does not answer. The file is wrong or was replaced, the server has no such client, or the network blocks UDP. |
| `last handshake ... s ago` (large) | The tunnel worked and stopped. The KVM retries by itself within 5 minutes. |

**[person]** The KVM's screen now shows a blue **VPN connected** with its VPN address. Amber means it is still
starting; red means down.

## 6. Wi-Fi on the Voitta screen (optional)

The Voitta screen can show one or two Wi-Fi networks as buttons: tap to connect, tap again to disconnect. The first
one is joined automatically, now and after every start. Ethernet, when plugged in, keeps working beside it.

**[person]** Give the names and passwords in a file on your computer, one per line, the first network first:

```
Home 5G
the-home-password
Office
the-office-password
```

Then (the file's contents travel over SSH's standard input and are never on a command line):

```sh
ssh voitta-kvm 'sh /tmp/voitta/setup.sh wifi' < wifi.txt
rm wifi.txt
```

(If `/tmp/voitta/setup.sh` is gone after a reboot, copy it again as in step 5.) Remove the buttons with
`ssh voitta-kvm 'sh /tmp/voitta/setup.sh wifi clear'`.

Only WPA networks with a password are supported here. For anything else (an open network, WPA-Enterprise), stop the
Voitta screen with `ssh voitta-kvm '/etc/kvmd/user/scripts/S95voitta-screen stop'`, join on GL's own screen, and start
it again with `... S95voitta-screen start`.

## 7. Tell whoever runs the VPN [person]

They need two things to use the KVM from their side: that `check` said `ALL OK`, and the KVM's admin password (step
2), given to them privately. With Voitta, the KVM is then added at https://kvm.voitta.ai with its VPN address.

## Later

| To | Do |
|---|---|
| See the state | `ssh voitta-kvm '/etc/kvmd/user/scripts/S90voitta-wg status'`, or the KVM's screen |
| Change to another WireGuard file | Step 4 again with the new file. The old one is kept as `wg0.conf.previous`. |
| Get GL's screen back for a while | `ssh voitta-kvm '/etc/kvmd/user/scripts/S95voitta-screen stop'`; `start` brings ours back |
| Remove everything | Copy `setup.sh` as in step 5, then `ssh voitta-kvm 'sh /tmp/voitta/setup.sh uninstall'`, and reboot |
| Start over completely | [Factory reset](https://docs.gl-inet.com/kvm/en/faq/factory_reset/): clears the passwords, Wi-Fi and these files |

A firmware update by GL keeps `/etc/kvmd/user`, where the VPN and the screen live. It may reset
`/etc/kvmd/override.yaml` (the mouse): run step 4 again after an update, then `check`.

## What is on the KVM afterwards

| File | What it is |
|---|---|
| `/etc/kvmd/user/wireguard/wg0.conf` | the tunnel's settings, with the private key; root only |
| `/etc/kvmd/user/scripts/S90voitta-wg` | starts the tunnel at boot and restarts it when it stops passing traffic |
| `/etc/kvmd/user/scripts/S95voitta-screen`, `/etc/kvmd/user/voitta/voitta_screen.py` | the screen |
| `/etc/kvmd/user/connman/voitta-wifi.config` | the Wi-Fi networks of step 6, with their passwords; root only |
| `/etc/kvmd/override.yaml` | the mouse setting; GL's original is kept in `/etc/kvmd/user/voitta/gl-originals/` |
