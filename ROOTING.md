# Rooting the TP-Link Archer AX20 (v1) and getting a persistent terminal

This is the end-to-end procedure to get root on the AX20 and have an
**interactive root terminal available on a normal boot** (both on the serial
console and over the network), surviving reboots.

> Read `DEVICE-NOTES.md` for *why* each step is needed — this file is the recipe,
> that file is the reasoning + reference.

---

## 0. Hardware / connection

- SoC **BCM6755 / BCM947622**, ARM Cortex-A7, 32-bit (`armv7l`). Kernel 4.1.52,
  glibc 2.26, busybox 1.19.4.
- Serial console on **ttyAMA0**, **115200 8N1**, reached here through an **RP2040
  (debugprobe) USB-UART bridge** on **COM4**.
- The TX line is noisy; send **throttled** (byte-by-byte with delays). Tools here:
  - `ax20term.py` – interactive throttled serial terminal (manual use).
  - `ax20raw.py`  – scripted throttled sender (`line` / `script` / `cfe` / `read`).
  - `ax20unlock.py` – one-shot: catch CFE -> boot `/bin/sh` -> remount rw.

---

## 1. Enter CFE (the bootloader)

Power-cycle the router and **spam Enter** during the ~1-second autoboot window.
You land at `CFE>`.

`ax20unlock.py` does the CR-spam for you, but the window is tight; catching it by
hand in your own terminal also works (just free COM4 afterwards so the scripts
can use it).

Useful CFE commands: `ba` (boot args), `r` (run/boot), `reset`, `help`.

---

## 2. Temporary passwordless root (recovery shell)

At `CFE>`, replace the boot args so `init` is a shell, then boot:

```
ba r "isolcpus=3 root=ubi:rootfs_ubifs ubi.mtd=0 rootfstype=ubifs console=ttyAMA0 init=/bin/sh earlyprintk debug irqaffinity=0 pci=pcie_bus_safe"
r
```

You get a root `/ #` shell with **no password**. One-liner for all of the above:

```powershell
py ax20unlock.py -p COM4 unlock
```

**Gotcha:** in this mode the root filesystem is mounted **read-only**, so any
`passwd`/edits silently don't persist. Fix before changing anything:

```sh
mount -t proc proc /proc
mount -o remount,rw /
```

(`ax20unlock.py unlock` already does the remount.)

---

## 3. Writing to flash that survives a *normal* boot

On a **normal** boot the firmware rebuilds `/etc` as a **tmpfs/ramfs copied from
flash every boot** (see DEVICE-NOTES). So to persist an `/etc` change you must
write the **flash** copy, which you can only reliably reach from the recovery
`/bin/sh` (where `/` *is* the raw flash rootfs):

```sh
mount -o remount,rw /
# ...edit /etc/... , /etc/init.d/... , /etc/rc.d/... directly...
sync
```

`/data` and the USB (`/mnt/sda1`) are normal writable UBIFS/VFAT and persist
directly — prefer putting payloads there and keeping flash edits to tiny,
never-changing boot hooks that *call* those payloads.

---

## 4. Set the root password (optional but recommended)

```sh
# in the rw /bin/sh:
passwd root        # or: H=$(openssl passwd -1 'YOURPASS'); sed -i "s|^root:[^:]*:|root:$H:|" /etc/shadow
sync
```

**`/bin/login` on this firmware is broken** (it rejects even correct/fresh
passwords — see DEVICE-NOTES), so the password here is only honored by programs
that do their *own* crypt check (like `ax20sh`, below), not by console/telnet/ssh
`login`.

---

## 5. Passwordless root shell on the *serial* console (normal boot)

Edit the flash `/etc/inittab` (from recovery `/bin/sh`) so the console runs a
shell directly instead of the broken `login`:

```sh
mount -o remount,rw /
sed -i 's#^ttyAMA0::askfirst:/bin/login#ttyAMA0::askfirst:/bin/ash --login#' /etc/inittab
sync
```

Now on a normal boot, press Enter on the serial console -> `root@Archer_AX20`.
This is your **break-glass** access (works even if the network is broken).

---

## 6. Network SSH

Stock dropbear/telnetd can't spawn sessions here (they use glibc
`openpty`/`grantpt`, which fails — see DEVICE-NOTES gotcha #5) and `/bin/login`
is broken. Two working options:

### 6a. Real SSH — a patched dropbear (recommended, what this unit runs)

Build a dropbear fork ([or use mine](https://github.com/raytopoulos/dropbear)) that allocates the pty the **busybox way** (`/dev/ptmx` +
`TIOCSPTLCK`/`TIOCGPTN`, **skip `grantpt`**). A `dropbearmulti` built that way is
full real SSH (crypto, scp/sftp, port-forwarding). Install it the **USB way** so
SSH is only on when the stick is inserted (see section 7 for `ax20ctl`):

```sh
# binary lives on the USB; host key on /data (persistent)
/mnt/sda1/bin/dropbearmulti dropbearkey -t rsa -s 2048 -f /data/dropbear_rsa_host_key
ax20ctl enable "killall dropbear 2>/dev/null; sleep 2; /tmp/ax20/bin/dropbearmulti dropbear -r /data/dropbear_rsa_host_key -p 22"
ax20ctl apply          # start now; also runs automatically on every boot
```

Connect from the PC (clear any stale host key first; add the flag since the
fork's host key is `ssh-rsa`):

```powershell
ssh-keygen -R 192.168.0.1
ssh -o HostKeyAlgorithms=+ssh-rsa root@192.168.0.1     # your root password
```

Pull the USB -> SSH is gone (by design). The fork build is in `build/dropbearmulti`;
source is the user's fork at `A:\Projects\dropbear`.

### 6b. Minimal fallback — `ax20sh` (no external deps)

If you don't want to build a fork, `ax20sh` is a tiny self-contained server that
(a) authenticates against `/etc/shadow` with `crypt()` and (b) uses the same
working pty method. On this unit it's kept on the USB (`/mnt/sda1/bin/ax20sh`),
**disabled** — start it by hand if ever needed (`/mnt/sda1/bin/ax20sh 2323 &`).

Build + deploy (see `src/ax20sh.c`, binary in `build/ax20sh`):

```powershell
# build (static musl ARMv7 soft-float) — see DEVICE-NOTES "Building binaries"
zig cc -target arm-linux-musleabi -mcpu=cortex_a7 -O2 src\ax20sh.c -o build\ax20sh
```

Put the binary on the USB and run it by hand (or register with `ax20ctl` if you
actually want it on boot — normally you don't, since §6a is the real SSH):

```sh
cp ax20sh /mnt/sda1/bin/ax20sh     # deploy via PC `python -m http.server` + router `curl`
chmod 755 /mnt/sda1/bin/ax20sh
/mnt/sda1/bin/ax20sh 2323 &                        # run once, by hand
# ax20ctl enable "/tmp/ax20/bin/ax20sh 2323 &"     # only if you want it on boot
```

Connect from your PC (PuTTY "Raw" mode is flaky; use the included client):

```powershell
py ax20net.py                 # 192.168.0.1 : 2323
# at "AX20 root password:" type your root password -> interactive root shell
```

---

## 7. Custom program loader (run things from USB on boot)

Layout:

- **Flash (immutable bootstrap):** `/etc/init.d/ax20run` (`S98`) -> runs `/data/ax20boot.sh`.
- **/data (loader, editable live):** `src/ax20boot.sh` -> waits for USB, copies
  `/mnt/sda1/bin` into `/tmp/ax20/bin`, adds it to PATH (`/etc/profile`), runs
  `/mnt/sda1/startup.txt`.
- **USB (your stuff, no flash/serial to change):** `/mnt/sda1/bin/` (programs +
  `ax20ctl`), `/mnt/sda1/startup.txt` (one command per line, run on boot).

Install the bootstrap once (recovery `/bin/sh`):

```sh
mount -o remount,rw /
cat > /etc/init.d/ax20run <<'EOF'
#!/bin/sh /etc/rc.common
START=98
start() { [ -x /data/ax20boot.sh ] && /data/ax20boot.sh & }
stop()  { :; }
EOF
chmod 755 /etc/init.d/ax20run
ln -sf ../init.d/ax20run /etc/rc.d/S98ax20run
sync
```

Then manage everything over the network with `ax20ctl` (in PATH after boot):

```sh
ax20ctl list                     # programs + startup entries
ax20ctl install /mnt/sda1/mytool # add a program (also copied to RAM/PATH)
ax20ctl enable "mytool --flag"   # run on every boot
ax20ctl disable mytool           # comment it out
ax20ctl apply                    # sync USB->RAM and run startup now (no reboot)
```

---

## 8. Reboot back to normal

From a recovery `/bin/sh`, boot normally by setting the normal init and running:

```
ba r "isolcpus=3 root=ubi:rootfs_ubifs ubi.mtd=0 rootfstype=ubifs console=ttyAMA0 init=/etc/preinit earlyprintk debug irqaffinity=0 pci=pcie_bus_safe"
r
```

Or just `reboot -f` and let CFE autoboot (its default is the normal firmware).

---

## Result

On a normal boot you now have: Wi-Fi/LAN up as usual, **passwordless root on
serial**, **real SSH (patched dropbear) on :22 whenever the USB is inserted**, a
**USB program loader** (`ax20ctl`), and **dnsmasq ad-blocking** — all
auto-starting, all manageable over the network. `ax20sh` remains on the USB as a
disabled fallback. The only thing that ever needs the serial console again is
editing the handful of tiny flash boot hooks (`S98ax20run` loader + `S99adblock`).
