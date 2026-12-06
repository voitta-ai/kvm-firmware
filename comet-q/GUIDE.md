# Comet Q (GL-RMQ1, the round screen): set-up guide

> **Status.** The device files here (the VPN, the notes drive, the VPN line on the home screen) run on a real Comet Q
> with firmware **rmq1 1.8.3**. The `setup.sh` that installs them is new and has **not yet been run on a real unit**:
> the first run is a test. Read every line it prints, and report what `check` says.

> **Rules for an agent carrying this out**
> - Steps marked **[person]** need a human at the KVM or at a keyboard. Ask, and wait for the answer.
> - Never print, log or paste the contents of the WireGuard file or any password. Send the file to the KVM over
>   SSH's standard input, as shown; never put a key or a password on a command line.
> - Run `setup.sh` only on the KVM. Change nothing else on the KVM and nothing on the person's router.
> - If a step prints `STOP:` or `FAIL`, stop and tell the person what it said. Do not work around it.

The commands below use the name `voitta-kvm-q` for the KVM; step 4 sets that name up on your computer.

## 1. Connect it [person]

The Comet Q has two USB-C ports and no Ethernet. One port goes to the computer it will control (video in; keyboard,
mouse and a small drive out). The other is power only. See
[GL's quick setup guide](https://docs.gl-inet.com/kvm/en/user_guide/gl-rmq1/quick_setup_guide/).

## 2. Wi-Fi first [person]

Nothing else is possible until the KVM is on Wi-Fi: it has no other way onto a network.

1. On the round screen, swipe in from the right edge.
2. Tap **Wi-Fi**, choose your network, type its password.
3. The home screen now shows the KVM's IP address. Note it.

To move to another network later: the web console, **Settings > Network > Switch Wi-Fi**, or the same screen again.

## 3. First start [person]

1. On a computer on the same Wi-Fi, open `https://` followed by that address in a browser. The certificate warning
   is expected (the KVM signs its own certificate): continue.
2. Set the admin password when asked. The same password is the `root` password for SSH.
3. Look at the firmware version in the top right corner. This set-up was made on **1.8.3**. On another version it
   may still work (the script checks for what it needs, and step 6 proves the result);
   [how to upgrade](https://docs.gl-inet.com/kvm/en/faq/firmware_upgrade/), images at
   [GL's download centre](https://dl.gl-inet.com/kvm/rmq1/stable).

## 4. Let your computer in without a password

After this step `ssh voitta-kvm-q` works without a password, so an agent can do the rest.

An ECDSA key is used because GL's Comet Pro accepts no other kind, and every SSH server accepts it. (On our Comet Q
an RSA key also worked.)

```sh
# a key just for this KVM
ssh-keygen -t ecdsa -N "" -f ~/.ssh/voitta_kvm_q

# a name for the KVM; replace 192.168.1.60 with the address from step 2
cat >> ~/.ssh/config <<'END'

Host voitta-kvm-q
    HostName 192.168.1.60
    User root
    IdentityFile ~/.ssh/voitta_kvm_q
    IdentitiesOnly yes
END
```

**[person]** Run this in a terminal and type the admin password when asked (the only time it is needed):

```sh
ssh-copy-id -i ~/.ssh/voitta_kvm_q.pub voitta-kvm-q
```

Check: `ssh voitta-kvm-q 'ls /etc/rmq1-gui'` asks for nothing and lists a few folders.

## 5. Install

From the unpacked **release zip** (not a clone of the repository: the zip has `wireguard-go` and `wgset` in
`comet-q/device/`, which the Comet Q needs because its kernel has no WireGuard). Replace the path of your WireGuard
file.

```sh
ls comet-q/device/wireguard-go comet-q/device/wgset      # both must be there

# the set-up files, into a private folder in the KVM's memory (gone at the next reboot)
ssh voitta-kvm-q 'rm -rf /tmp/voitta && mkdir /tmp/voitta'
COPYFILE_DISABLE=1 tar -C comet-q/device -cf - . | ssh voitta-kvm-q 'tar -C /tmp/voitta -xof - && chown 0:0 /tmp/voitta && chmod 700 /tmp/voitta'

# the WireGuard file, over SSH's standard input
ssh voitta-kvm-q 'umask 077; cat > /tmp/voitta/client.conf' < ~/Downloads/my-kvm.conf

# install, then delete the copy of the file
ssh voitta-kvm-q 'cd /tmp/voitta && sh setup.sh install client.conf; rc=$?; rm -f client.conf; exit $rc'
```

What it does:

- **VPN.** Writes `/etc/kvmd/user/wireguard/wg0.conf` (readable by root only) from your file, and starts the tunnel
  now and at every boot.
  - Only the VPN's own network goes through the tunnel, whatever `AllowedIPs` your file has; the KVM keeps its own
    internet connection. A "send everything through the VPN" file is fine to use as it is.
  - To reach more networks through the tunnel, add `--routes "10.8.0.0/24, 10.9.0.0/24"`.
  - The file's `DNS` line is not used.
- **Notes drive.** The computer the KVM controls sees a small read-only USB drive with two notes on it: how to put
  the KVM on Wi-Fi, and where things are. Useful when someone has the KVM in hand and no instructions.

If it stops with `overlaps`: the VPN and your Wi-Fi use the same addresses, so the two cannot work together. Whoever
runs the VPN has to help; do not go on.

## 6. Reboot and check

```sh
ssh voitta-kvm-q reboot
# wait about two minutes, then:
ssh voitta-kvm-q 'rm -rf /tmp/voitta && mkdir /tmp/voitta'
COPYFILE_DISABLE=1 tar -C comet-q/device -cf - setup.sh | ssh voitta-kvm-q 'tar -C /tmp/voitta -xof -'
ssh voitta-kvm-q 'sh /tmp/voitta/setup.sh check'
```

Every line must start with `ok` or `note`, and the last line must be `ALL OK`. If `ssh` cannot connect after the
reboot, the router may have given the KVM another address: **[person]** read it off the round screen and change
`HostName` in `~/.ssh/config`.

| It says | It means |
|---|---|
| `tunnel not up (yet)` | Normal in the first minute after a start: the KVM is checking its clock. Check again. |
| `no handshake yet` | The server does not answer. The file is wrong or was replaced, the server has no such client, or the network blocks UDP. |
| `last handshake ... s ago` (large) | The tunnel worked and stopped. The KVM retries by itself. Its log: `/tmp/voitta-wg.log`. |

## 7. Voitta pictures and the VPN line (optional)

GL's screen cannot be told what to draw, but it reads its pictures from files. This step replaces three of them with
the Voitta mark, and puts a line on the home screen: **VPN** and the address in green when the tunnel is up, **VPN
off** in grey when it is not.

On your computer (needs Python with Pillow: `pip install pillow`), with the KVM's VPN address from your WireGuard
file's `Address` line, without the `/24`:

```sh
python3 comet-q/make_logos.py out/q --vpn 10.8.0.7
```

Look at `out/q/preview-boot-logo.png` and `out/q/background-vpn-up.png`, then:

```sh
ssh voitta-kvm-q 'rm -rf /tmp/voitta/pic && mkdir -p /tmp/voitta/pic'
tar -C out/q -cf - boot-logo.png logo.bmp background-vpn-up.png background-vpn-off.png | ssh voitta-kvm-q 'tar -C /tmp/voitta/pic -xof -'
ssh voitta-kvm-q 'sh /tmp/voitta/setup.sh pictures /tmp/voitta/pic'
```

GL's own three pictures are saved on the KVM first and come back with `uninstall`. The picture shown for a second by
the bootloader, before the system starts, is not changed: that needs a write to the KVM's flash, which this set-up
does not do.

## 8. Tell whoever runs the VPN [person]

They need two things to use the KVM from their side: that `check` said `ALL OK`, and the KVM's admin password (step
3), given to them privately. With Voitta, the KVM is then added at https://kvm.voitta.ai with its VPN address.

## Optional: an analog clock on the round screen

Shown until the screen is touched; GL's own screen while the KVM is used. See [clock/README.md](clock/README.md).

## Later

| To | Do |
|---|---|
| See the state | `ssh voitta-kvm-q '/etc/kvmd/user/scripts/S90voitta-wg status'` |
| Change to another WireGuard file | Step 5 again with the new file. The old one is kept as `wg0.conf.previous`. |
| Change the notes on the drive | Eject it on the computer; on the KVM `S95voitta-share stop`, write to `/userdata/media`, `S95voitta-share start` |
| Remove everything | Copy `setup.sh` as in step 6, then `ssh voitta-kvm-q 'sh /tmp/voitta/setup.sh uninstall'`, and reboot |
| Start over completely | Factory reset (hold the reset button about 8 seconds): clears the password, Wi-Fi and these files |

## Good to know

- **The drive is read-only on purpose.** The KVM keeps the same storage open itself; when a Mac was once given it
  read-write, both wrote to it and the files were destroyed.
- **No network over the USB cable for a Mac.** This firmware offers only RNDIS, which macOS has no driver for.
  Windows and Linux can use GL's own USB networking.
- **Never set `WG_PROCESS_FOREGROUND`** when starting `wireguard-go` on this device: on this system it makes every
  copy start another, about 150 in a minute. The boot script uses `-f` instead.
