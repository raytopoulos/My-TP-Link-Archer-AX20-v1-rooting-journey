#!/usr/bin/env python3
"""
ax20unlock.py - get a TP-Link AX20 (BCM947622) to a PERSISTENT passwordless
root over the RP2040 serial bridge, defeating the noisy TX line.

Why the old way failed
----------------------
Booting CFE with `init=/bin/sh` drops you to root, but the kernel mounts the
UBIFS root **read-only** ("VFS: Mounted root (ubifs filesystem) readonly").
So `passwd` appears to work but its write to /etc/shadow goes nowhere, and the
old password is back after every reboot. The fix is to remount root read-write
*before* changing the password:

    mount -t proc proc /proc      # so busybox mount can find '/'
    mount -o remount,rw /         # UBIFS runs deferred recovery, becomes rw
    passwd                        # now it persists
    sync

The noisy link
--------------
This script sends every byte "echo-locked": it writes one byte, waits for the
console to echo that exact byte back, and resends if it doesn't. That makes
long command lines reliable even when the TX line drops characters. (Your
earlier truncations were partly PowerShell mangling embedded quotes, but
echo-locking makes the transfer robust regardless.)

Usage
-----
  # 1) Power-cycle the router, then immediately run this. It spams Enter to
  #    catch CFE, sends the boot args, boots to the shell, and remounts rw:
  py ax20unlock.py -p COM4 unlock

  # 2) If you're ALREADY at the "/ #" shell (e.g. booted by hand), just:
  py ax20unlock.py -p COM4 rw

  # Optionally set the root password non-interactively (reliable, no prompts),
  #    then sync, in the same run:
  py ax20unlock.py -p COM4 unlock --password 'myNewRootPass'
  py ax20unlock.py -p COM4 rw     --password 'myNewRootPass'

  # Reboot back into normal firmware when done:
  py ax20unlock.py -p COM4 reboot

Notes
-----
* --password uses `openssl passwd -1` ON THE DEVICE to make an MD5-crypt hash
  (matching the firmware's existing format) and splices it into /etc/shadow with
  sed, then `sync`. The plaintext is single-quoted so the device shell can't
  mangle it; avoid a password containing a single quote.
* After setting, do `py ax20unlock.py -p COM4 reboot`, let it boot normally,
  and test the login to confirm the firmware doesn't regenerate /etc/shadow.
"""
import argparse, sys, time, serial

BOOTARGS = ('ba r "isolcpus=3 root=ubi:rootfs_ubifs ubi.mtd=0 rootfstype=ubifs '
            'console=ttyAMA0 init=/bin/sh earlyprintk debug irqaffinity=0 '
            'pci=pcie_bus_safe"')

class Link:
    def __init__(self, port, baud=115200, char_delay=0.004,
                 echo_timeout=0.5, retry=8):
        self.ser = serial.Serial(port, baud, bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE, stopbits=serial.STOPBITS_ONE,
            timeout=0.02, rtscts=False, xonxoff=False, dsrdtr=False)
        self.cd, self.et, self.retry = char_delay, echo_timeout, retry

    def read(self, secs):
        buf = bytearray(); end = time.time() + secs
        while time.time() < end:
            d = self.ser.read(4096)
            if d:
                buf += d
                sys.stdout.buffer.write(d); sys.stdout.buffer.flush()
        return bytes(buf)

    def _byte(self, b):
        for _ in range(self.retry + 1):
            self.ser.write(bytes([b])); self.ser.flush()
            end = time.time() + self.et
            while time.time() < end:
                d = self.ser.read(64)
                if d:
                    sys.stdout.buffer.write(d); sys.stdout.buffer.flush()
                    if b in d:
                        return True
        return False

    def line(self, text, read_after=1.0):
        """Echo-locked send of text + CR. Returns number of unrecoverable bytes."""
        bad = 0
        for b in text.encode("utf-8", "replace"):
            if not self._byte(b):
                bad += 1
            time.sleep(self.cd)
        self.ser.write(b"\r"); self.ser.flush()
        self.read(read_after)
        if bad:
            print(f"\n[!] {bad} byte(s) could not be confirmed", file=sys.stderr)
        return bad

    def catch_cfe(self, secs=20):
        print(f"[*] Spamming Enter to catch CFE (power-cycle the router now if needed)...")
        got = bytearray(); end = time.time() + secs
        while time.time() < end:
            self.ser.write(b"\r"); self.ser.flush(); time.sleep(0.02)
            got += self.read(0.12)
            tail = bytes(got[-200:])
            if b"CFE>" in tail:
                print("\n[*] CFE prompt detected."); return "cfe"
            if b"/ #" in tail:
                print("\n[*] Already at the Linux shell."); return "shell"
        print("\n[!] Neither CFE nor shell seen within timeout.")
        return None

    def wait_for_shell(self, secs=45):
        print("[*] Booting, waiting for '/ #' shell...")
        got = bytearray(); end = time.time() + secs
        while time.time() < end:
            got += self.read(0.5)
            if b"/ #" in bytes(got[-200:]):
                print("\n[*] At the shell."); return True
        print("\n[!] Shell prompt not seen."); return False

    def remount_rw(self):
        print("[*] Mounting /proc and remounting root read-write...")
        self.line("mount -t proc proc /proc", 0.6)
        self.line("mount -o remount,rw /", 1.5)
        self.line("grep -E ' / ' /proc/mounts", 0.8)
        self.line("touch /etc/.rwtest && echo RW_OK || echo RW_FAIL", 0.8)
        self.line("rm -f /etc/.rwtest", 0.4)

    def set_password(self, pw):
        if "'" in pw:
            sys.exit("Password contains a single quote; choose another.")
        print("[*] Setting root password via openssl+sed, then sync...")
        # hash on the device, splice into shadow, sync. '|' delimiter avoids the
        # '/' that appears in crypt hashes; plaintext is single-quoted.
        self.line("H=$(openssl passwd -1 '%s')" % pw, 0.8)
        self.line('echo "hash=$H"', 0.6)
        self.line('sed -i "s|^root:[^:]*:|root:$H:|" /etc/shadow', 1.0)
        self.line("sync", 1.0)
        self.line("awk -F: '/^root:/{print \"shadow now:\", substr($2,1,4)}' /etc/shadow", 0.8)
        print("\n[*] Done. Reboot and test:  py ax20unlock.py -p <port> reboot")

def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["unlock", "rw", "reboot", "read"])
    ap.add_argument("-p", "--port", default="COM4")
    ap.add_argument("-b", "--baud", type=int, default=115200)
    ap.add_argument("--password", help="set root password non-interactively after rw")
    ap.add_argument("--secs", type=float, default=5.0, help="seconds for 'read'")
    args = ap.parse_args()

    lk = Link(args.port, args.baud)
    if args.action == "read":
        lk.read(args.secs); return
    if args.action == "reboot":
        lk.line("sync", 1.0); lk.line("reboot -f", 2.0)
        print("\n[*] Reboot issued."); return

    if args.action == "unlock":
        state = lk.catch_cfe()
        if state == "cfe":
            lk.line(BOOTARGS, 1.0)   # set boot args (echo-locked)
            lk.line("r", 1.0)        # boot
            if not lk.wait_for_shell():
                sys.exit("Did not reach shell.")
        elif state != "shell":
            sys.exit("Could not reach CFE or shell. Power-cycle and retry.")
    # action == "rw" assumes we're already at the shell

    lk.remount_rw()
    if args.password:
        lk.set_password(args.password)
    else:
        print("\n[*] Root is now READ-WRITE. To set the password, either type at"
              "\n    the shell:   passwd   then   sync"
              "\n    or re-run with:  --password 'yourpass'")

if __name__ == "__main__":
    main()
