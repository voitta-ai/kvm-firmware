# Voitta KVM set-up files

Scripts and guides that turn a GL.iNet KVM into a Voitta KVM: it joins a WireGuard VPN by itself at every start, so
it can be reached from anywhere, and it shows on its own screen whether it is connected.

There is no custom firmware here. The KVM keeps GL.iNet's firmware; these files are added on top of it, in the place
GL's firmware keeps for the owner's own scripts (`/etc/kvmd/user`), and they can be removed again.

## Which KVM do you have?

| | Comet Pro | Comet Q |
|---|---|---|
| Model | GL-RM10 | GL-RMQ1 |
| Looks like | a box with a small rectangular touch screen and an Ethernet port | a puck with a round touch screen, USB-C only |
| Network | Ethernet or Wi-Fi | Wi-Fi only: it must be on Wi-Fi before anything else |
| Guide | **[rm10/GUIDE.md](rm10/GUIDE.md)** | **[comet-q/GUIDE.md](comet-q/GUIDE.md)** |
| Status | tested on a real unit, firmware V1.7.2 | the device files run on a real unit (firmware rmq1 1.8.3); its `setup.sh` is new and not yet proven on one |

## What you need

1. **The KVM**, powered, and connected to the computer it will control.
2. **Your WireGuard file** (`something.conf`), sent to you by whoever runs the VPN. It holds a private key: treat it
   like a password, and never put it in a repository, a chat or a ticket.
3. **A computer on the same network as the KVM**, with `ssh` (macOS, Linux, or Windows 10 and later all have it).
4. **The release zip** from the [Releases page](../../releases), unpacked. Use the zip, not a clone of the
   repository: the zip also carries the two programs the Comet Q needs.

## Doing it with an AI coding agent

The guides are written so that an agent such as Claude Code can carry them out for you. Open the unpacked folder in
the agent and say, for example:

> Set up my Comet Pro following rm10/GUIDE.md. Its address is 192.168.1.50 and my WireGuard file is
> ~/Downloads/my-kvm.conf.

Each guide marks what **you** must do yourself (plugging things in, reading the KVM's screen, typing a password) and
what the agent can do. Read the "Rules for an agent" box at the top of each guide: it is short.

## What gets installed

| | Comet Pro (RM10) | Comet Q |
|---|---|---|
| VPN, always on, started at boot | yes (the firmware's own WireGuard) | yes (`wireguard-go`, from the zip) |
| Only the VPN's own network goes through the tunnel | yes | yes |
| VPN state on the KVM's screen | yes: Voitta screen with the VPN line | optional: a VPN line on the home screen |
| Wi-Fi networks as buttons on the screen | optional, up to two | no (GL's own Wi-Fi screen) |
| Relative mouse (the computer sees a normal mouse) | yes | no change |
| Notes for the computer's user, as a read-only USB drive | no | yes |
| Remove it all again | `setup.sh uninstall` | `setup.sh uninstall` |

The KVM waits for a correct clock before it connects. These devices have no clock battery, and a handshake sent with
a wrong date makes a WireGuard server ignore the device for hours; so the first connection comes about a minute after
start.

## Licence

MIT: see [LICENSE](LICENSE). Names and logos: [TRADEMARKS.md](TRADEMARKS.md). Software by others:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). This project is not affiliated with GL.iNet.

## Reporting a problem

Open an issue with the output of `sh setup.sh check`. It prints no keys and no passwords. Do not attach your
WireGuard file.
