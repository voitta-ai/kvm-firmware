# Third-party software

## In this repository

Only Voitta's own files, under the MIT licence in `LICENSE`.

## In the release zip (Comet Q only)

The Comet Q's kernel has no WireGuard, so a release carries two programs built for it (Linux, armv7). They are built
by `.github/workflows/release.yml` from public sources, and the full licence text of every module in them is in the
zip's `licenses/` folder, copied from the module itself at build time.

| Program | Built from | Licence |
|---|---|---|
| `wireguard-go` | https://git.zx2c4.com/wireguard-go, tag `0.0.20250522`, unchanged | MIT |
| `wgset` | `comet-q/wgset/` in this repository | MIT (ours) |

Modules compiled into them (the exact versions are in each program's `go.mod`):

| Module | Licence |
|---|---|
| `golang.zx2c4.com/wireguard` | MIT |
| `golang.zx2c4.com/wireguard/wgctrl` | MIT |
| `github.com/mdlayher/genetlink`, `netlink`, `socket` | MIT |
| `github.com/josharian/native` | MIT |
| `golang.org/x/crypto`, `net`, `sync`, `sys` | BSD 3-Clause |
| The Go standard library and runtime | BSD 3-Clause |

## Not included: used where it already is

- **The KVM's firmware** is GL.iNet's, on the device as sold or downloaded from GL.iNet. Nothing of it is copied
  here. It contains software under the GPL and other licences; GL.iNet is the one to ask for those sources.
- **Fonts** (IBM Plex Sans, DM Sans; SIL Open Font License) are read from the KVM's own firmware at run time.
- **On the RM10**, the scripts call programs already in the firmware: `wg` and `wg-quick` (GPL-2.0), `connmanctl`
  (GPL-2.0), `curl`, Python and Pillow.

## Fonts for the optional Comet Q clock (not included)

`comet-q/clock/make_clock.py` draws with Cinzel, Cormorant Garamond and Barlow Condensed, all under the SIL Open Font
License 1.1 (https://openfontlicense.org). They are not in this repository or its release zip; the clock's README
fetches them from https://github.com/google/fonts. Barlow Condensed is then copied onto the KVM with the clock's art.
