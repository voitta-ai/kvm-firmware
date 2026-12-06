# Optional: an analog clock on the Comet Q's round screen

Until the screen is touched it shows an analog clock; a touch gives GL's own screen back, and a minute without a touch
brings the clock again. A quick double tap on GL's screen brings it back at once. Three dials: `noir`, `enamel`, `bleu`.

**Not tested on a Comet Q from these instructions yet**: the program is the one running on Voitta's own Comet Q
(firmware `rmq1-1.8.3`), but this package of it has not been installed from scratch. Do the main set-up
([../GUIDE.md](../GUIDE.md)) first. This is not part of `setup.sh install`; `setup.sh uninstall` removes it too.

## How it works

- **Taking the screen:** GL's screen app (`gl_kvm_gui`) is paused (SIGSTOP). The process stays, so GL's watchdog, which
  restarts the app when it is gone, leaves it alone. GL's whole framebuffer is kept first and put back exactly before
  the app resumes. If anything goes wrong, the app is resumed first.
- **Touches:** while the clock shows it holds the touchscreen, so the tap that dismisses it presses nothing underneath.
- **Turned panel:** frames are rotated by GL's `Direction` setting (`/etc/glinet/kvm-gui.conf`).
- **Load:** all the art is drawn in advance by `make_clock.py`; the KVM only composites, at 8 frames a second, about
  6% of one core.

## 1. Draw the art (on your computer)

Needs Python 3 with `numpy` and `pillow`. The fonts are Google Fonts under the SIL Open Font License, fetched here
and not kept in this repository:

```sh
mkdir -p fonts art
curl -fL -o fonts/Cinzel.ttf "https://raw.githubusercontent.com/google/fonts/main/ofl/cinzel/Cinzel%5Bwght%5D.ttf"
curl -fL -o fonts/CormorantGaramond.ttf "https://raw.githubusercontent.com/google/fonts/main/ofl/cormorantgaramond/CormorantGaramond%5Bwght%5D.ttf"
curl -fL -o fonts/BarlowCondensed-Medium.ttf "https://raw.githubusercontent.com/google/fonts/main/ofl/barlowcondensed/BarlowCondensed-Medium.ttf"
python3 comet-q/clock/preview.py fonts preview.png     # optional: the three dials side by side
python3 comet-q/clock/make_clock.py fonts art          # about 35 MB of pictures
cp fonts/BarlowCondensed-Medium.ttf art/               # the date window of `bleu` is drawn on the KVM
```

## 2. Install it on the KVM

`voitta-kvm-q` is the SSH name from [../GUIDE.md](../GUIDE.md), step 4.

```sh
ssh voitta-kvm-q 'mkdir -p /etc/kvmd/user/voitta/clock && echo noir > /etc/kvmd/user/voitta/clock/face'
tar -cf - -C comet-q/clock clock.py -C ../.. art | ssh voitta-kvm-q 'tar -xf - -C /etc/kvmd/user/voitta/clock'
cat comet-q/clock/S97voitta-clock | ssh voitta-kvm-q 'cat > /etc/kvmd/user/scripts/S97voitta-clock && chmod 755 /etc/kvmd/user/scripts/S97voitta-clock'
ssh voitta-kvm-q '/etc/kvmd/user/scripts/S97voitta-clock start; sleep 3; /etc/kvmd/user/scripts/S97voitta-clock status; tail -3 /var/log/voitta-clock.log'
```

The round screen shows the clock within a few seconds. It starts by itself after a reboot.

## Settings

- **Dial:** write `noir`, `enamel` or `bleu` into `/etc/kvmd/user/voitta/clock/face`, then
  `/etc/kvmd/user/scripts/S97voitta-clock restart`.
- **Time zone, brightness, idle time:** `CLOCK_TZ` (default `America/New_York`), `CLOCK_BRIGHTNESS`, `CLOCK_IDLE_S`
  (seconds without a touch, default 60). Add them before `python3` in the start line of `S97voitta-clock`.
- **Log:** `/var/log/voitta-clock.log`.
- **Testing without a finger:** `kill -USR1 $(cat /var/run/voitta-clock.pid)` acts as a touch, `-USR2` as a double tap.
  `python3 comet-q/clock/test_doubletap.py` checks the double-tap rules on made-up touches.

## Remove it

```sh
ssh voitta-kvm-q '/etc/kvmd/user/scripts/S97voitta-clock stop; rm -f /etc/kvmd/user/scripts/S97voitta-clock; rm -rf /etc/kvmd/user/voitta/clock'
```

`stop` always resumes GL's screen app.
