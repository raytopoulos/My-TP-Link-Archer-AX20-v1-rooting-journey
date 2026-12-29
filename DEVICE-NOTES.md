# TP-Link Archer AX20 (v1) — device notes & reference

Everything learned while rooting this unit: hardware, the non-obvious gotchas,
cross-compiling, useful commands, and the file inventory. Companion to
`ROOTING.md` (the step-by-step).

---

## Hardware / platform

| | |
|---|---|
| SoC | Broadcom **BCM6755 / BCM947622**, ARM **Cortex-A7** quad-core @ ~1.5 GHz |
| Arch | **ARMv7-A, 32-bit, little-endian** (`armv7l`). Features: vfpv3/vfpv4, neon, idiva/idivt, lpae |
| RAM | 256 MB |
| Flash | 128 MB SLC NAND — ESMT **F50L1G41A** (2 KB page, 128 KB erase) |
| Kernel | Linux **4.1.52** (Broadcom SDK), built with gcc 5.5 / Buildroot 2017.11 |
| libc | **glibc 2.26** (Buildroot); dynamic loader `/lib/ld-linux.so.3` (**soft-float** ABI) |
| userland | **busybox 1.19.4**; firmware is OpenWrt-flavored on the Broadcom SDK |
| CFE | version 1.0.38-163.243 (32-bit, SP, LE) |
| USB | **host-only** (EHCI + xHCI); auto-mounts VFAT at `/mnt/sda1` (TP-Link share) |

### Flash layout (`/proc/mtd`)
```
mtd0 rootfs (UBIFS, ~45 MB, vol "rootfs_ubifs")   mtd5 image
mtd1 rootfs_update                                 mtd6 bootfs
mtd2 data (UBIFS -> /data, ~4.5 MB)                mtd7 bootfs_update
mtd3 nvram                                         mtd8 misc2
mtd4 image_update                                  mtd9 rootfs_ubifs (sub)
```
Writable persistent space: **`/` (rootfs UBIFS, ~7 MB free)**, **`/data` (~4 MB)**,
**`/tp_data` (~4 MB)**, and the **USB** (`/mnt/sda1`, GBs). No USB block device
without a stick; no `/dev/sd*` otherwise.

---

## The non-obvious gotchas (the hard-won lessons)

1. **CFE `init=/bin/sh` mounts rootfs READ-ONLY.** That's why `passwd`/edits in
   recovery never persisted. Fix: `mount -t proc proc /proc; mount -o remount,rw /`.

2. **`/etc` is a RAMFS copied from flash on every normal boot**
   (`/lib/preinit/71_init_etc_ramfs`). Editing `/etc` on a running normal system
   is lost on reboot. To persist an `/etc` change you must write the **flash**
   copy — reliably only from the recovery `/bin/sh` (where `/` is the raw flash
   rootfs). `/data` and the USB persist directly.

   - A live trick *sometimes* works: `mount -t ubifs ubi:rootfs_ubifs /tmp/fr`
     exposes flash `/etc` at `/tmp/fr/etc`. But it's **refused when the USB-share
     feature has already mounted the rootfs on `/mnt`** (UBIFS won't multi-mount),
     which is the usual state — so treat recovery `/bin/sh` as the reliable path.

3. **busybox `/bin/login` is BROKEN here.** It rejects *correct* passwords —
   even one `passwd` just set with the same crypt. Proven by setting a fresh
   password and having `login` reject it. Consequence: the factory console
   "times out," and dropbear/telnet (which hand off to `login`) can't log you in.
   Work around it by doing your **own** `crypt()` check against `/etc/shadow`
   (see `ax20sh.c`), or bypass login entirely (`inittab` -> `/bin/ash --login`).

4. **`/etc/shells` must contain root's shell.** If root's shell isn't listed,
   `login`/dropbear reject with "invalid shell." This one *was* real and we fixed
   it (`/etc/shells` = `/bin/sh` + `/bin/ash`) — but #3 means login still fails.

5. **PTY allocation: use the busybox method, not glibc's.** glibc
   `openpty()`/`grantpt()` fails on this box (the `grantpt` chown/helper step).
   The busybox method works: `open("/dev/ptmx")` + `ioctl(TIOCSPTLCK,0)` +
   `ioctl(TIOCGPTN)` + open `/dev/pts/N`, **skipping grantpt**. dropbear/telnetd
   use the failing path, which is why they get "PTY allocation request failed."
   `busybox script` and our `ax20sh` use the working path. (`/dev/ptmx` exists,
   kernel `devpts` present, `pty/max`=4096 — the hardware is fine.)
   A **dropbear patched to allocate the pty the busybox way works** — that's the
   `dropbearmulti` fork now running as the real SSH here (so you get full SSH:
   crypto, scp/sftp, port forwarding), instead of the minimal `ax20sh`.

6. **USB is host-only, Mass-Storage only.** No USB device/OTG controller
   (`/sys/class/udc` absent), no gadget drivers, and **no `usbnet`/`cdc_ether`/
   `cdc-acm`/`usbhid` host drivers** either. So: no USB-serial dongles, no USB
   NIC, no "router pretends to be a COM port." If you want a USB data channel it
   must be **Mass Storage** (e.g. an RP2040 presenting MSC + a raw-sector mailbox).

7. **DNS is dnsmasq.** `/usr/sbin/dnsmasq -C /var/etc/dnsmasq.conf`, which
   `conf-file=/etc/dnsmasq.conf`. It reads `/etc/hosts` and honors `addn-hosts`.
   That's how the Pi-hole-style blocklist is injected.

---

## Cross-compiling for the device

- **Target: ARMv7-A, soft-float EABI (`gnueabi`), glibc 2.26 — NOT arm64, NOT
  armhf.** The loader is `/lib/ld-linux.so.3` (soft-float); an `armhf`
  (`ld-linux-armhf.so.3`) binary won't even find its loader. The CPU has
  NEON/VFP, so `-mfloat-abi=softfp -mfpu=neon-vfpv4` is fine for codegen, but the
  **calling convention must be soft-float**.
- **No on-device compiler.** Build on a PC.
- **Easiest = static musl via Zig** (no toolchain install, one binary):
  ```
  zig cc  -target arm-linux-musleabi -mcpu=cortex_a7 -O2 src/ax20sh.c -o build/ax20sh
  zig c++ -target arm-linux-musleabi -mcpu=cortex_a7 -O2 app.cpp     -o build/app
  ```
  Static musl -> runs regardless of the device's glibc version; sidesteps the
  missing on-device `libstdc++` for C++.
- **Match the device (dynamic glibc 2.26):** OpenWrt SDK for bcm47622, or a
  Buildroot `arm / glibc / EABI soft-float` toolchain. On Ubuntu/WSL,
  `gcc-arm-linux-gnueabi` is the soft-float one — **static-link** (`-static`)
  because Ubuntu's glibc is newer than the device's 2.26.
- **Sanity check:** `file build/ax20sh` -> `ELF 32-bit LSB ... ARM, EABI5 ...`
  (soft-float), and the raw bytes have `e_machine=40` (ARM), ELF class 1 (32-bit).

### Getting binaries onto the device (no serial)
Device has `curl`/`wget` and is on the LAN. On the PC (which is on the router's
LAN, e.g. `192.168.0.24`):
```powershell
py -m http.server 8000 --bind 0.0.0.0        # serve the folder with the binary
```
On the device:
```sh
curl -sS -m 30 -o /data/ax20sh http://192.168.0.24:8000/ax20sh   # NO `| head` (SIGPIPE kills curl mid-download)
chmod 755 /data/ax20sh
```
Or copy to the USB stick from the PC and read it at `/mnt/sda1`.

---

## Useful commands

### From the PC (serial, over the RP2040 bridge on COM4)
```powershell
py ax20unlock.py -p COM4 unlock               # CFE -> rw /bin/sh (recovery root)
py ax20unlock.py -p COM4 unlock --password 'YOURPASS'
py ax20unlock.py -p COM4 reboot
py ax20raw.py line 6 "<cmd>"                   # throttled: send cmd, read 6s
py ax20raw.py script 2 cmds.txt               # run each line of a file
py ax20raw.py cfe 25                           # spam CR until CFE> / shell
py ax20term.py -p COM4                         # interactive serial terminal
py ax20net.py                                  # network client -> ax20sh (:2323)
```
Boot-arg strings for CFE `ba r "..."`:
- recovery: `isolcpus=3 root=ubi:rootfs_ubifs ubi.mtd=0 rootfstype=ubifs console=ttyAMA0 init=/bin/sh earlyprintk debug irqaffinity=0 pci=pcie_bus_safe`
- normal:   same but `init=/etc/preinit`

### On the device
```sh
cat /proc/mtd ; cat /proc/mounts ; df                 # storage
grep '^root:' /etc/shadow ; cat /etc/shells            # creds
logread ; dmesg                                        # logs
/etc/init.d/dnsmasq restart                            # DNS
nslookup doubleclick.net 127.0.0.1                     # test adblock (-> 0.0.0.0)
ax20ctl list|install|uninstall|enable|disable|apply    # custom programs
```

---

## What's installed on this unit (persistent)

| Thing | Location | Boot hook |
|---|---|---|
| Root password | flash `/etc/shadow` (`$1$` MD5-crypt) | — |
| Serial console root shell | flash `/etc/inittab` (`/bin/ash --login`) | inittab |
| dnsmasq ad-block (~92k domains, v4+v6) | `/data/adblock/block.hosts.gz` | `/etc/init.d/adblock` (`S99adblock`) |
| **Real SSH — `dropbearmulti` fork, port 22** | binary USB `/mnt/sda1/bin/dropbearmulti`; host key `/data/dropbear_rsa_host_key` | via USB `startup.txt` (run by loader `S98ax20run`) — **USB-only: no stick = no SSH** |
| USB program loader | `/data/ax20boot.sh` + USB `/mnt/sda1/{bin,startup.txt}` | `/etc/init.d/ax20run` (`S98ax20run`) |
| `ax20sh` custom shell (disabled fallback) | USB `/mnt/sda1/bin/ax20sh` | none — removed from flash; run manually if needed |

The old `ax20term` and `zssh` flash hooks were removed; flash now holds only
`S98ax20run` (loader) and `S99adblock`, plus the `inittab` console shell. SSH is
intentionally **USB-only** (insert the stick to enable it). Removing the USB
disables SSH + the program loader but does **not** affect routing / Wi-Fi / DNS /
ad-block / serial console — TP-Link's firmware never used dropbear or the USB for
core function.

---

## Repo file inventory

```
ROOTING.md          this unit's rooting + persistent-terminal recipe
DEVICE-NOTES.md     this file
ax20term.py         interactive throttled serial terminal
ax20unlock.py       CFE -> rw /bin/sh (recovery root) automation
ax20raw.py          scripted throttled serial sender (line/script/cfe/read)
ax20send.py         echo-locked serial sender (verifies each byte's echo)
ax20net.py          TCP client for the ax20sh network shell
putty.log           original boot/CFE capture used during RE (password hash + MACs redacted)
*.bin               stock firmware image (not in this repo, get it from TP-Link)

src/
  ax20sh.c          network terminal server (crypt auth vs /etc/shadow, pty, /bin/sh)
  ptytest.c         minimal test that proved the busybox pty method works as a daemon
  ax20boot.sh       /data loader: USB bin -> RAM, PATH, run startup.txt
  ax20ctl           USB program manager (list/install/uninstall/enable/disable/apply)
  startup.txt       sample boot command list (one command per line)

build/
  dropbearmulti     patched dropbear fork = the real SSH (built from A:\Projects\dropbear);
                    deployed to USB /mnt/sda1/bin, host key /data/dropbear_rsa_host_key
  ax20sh            static musl ARMv7 build of ax20sh.c  (disabled fallback, kept on USB)
  ptytest           static musl ARMv7 build of ptytest.c  (pty-method proof)
```

Build with the Zig command above; the exact invocation is also in each `.c`
file's header comment.
