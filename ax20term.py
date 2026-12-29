#!/usr/bin/env python3
"""
ax20term.py - a serial terminal that THROTTLES sending.

Reading from the port is normal/real-time (that direction is reliable for you).
Everything you type OR PASTE is sent one byte at a time with a small delay
between characters, so a big paste can't overrun a noisy/crosstalk-prone TX
line. Built for the TP-Link AX20 CFE/Linux console over an RP2040 (debugprobe)
USB-UART bridge, but it works with any serial port.

Install once:
    pip install pyserial

Run:
    python ax20term.py                  # lists ports, asks which to use
    python ax20term.py -p COM4          # open COM4 at 115200 8N1
    python ax20term.py -p COM4 -d 0.02  # slower: 20 ms between characters
    python ax20term.py -p COM4 -d 0.03 -l 0.15   # even gentler if still noisy

Keys:
    Type or paste normally; paste is auto-throttled.
    Enter      -> sends CR (change with --newline lf|crlf)
    Ctrl-C     -> forwarded to the device (abort a CFE line / interrupt a program)
    Ctrl-]     -> quit this terminal
"""

import argparse
import signal
import sys
import threading
import time

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    sys.exit("pyserial is not installed.  Run:  pip install pyserial")

IS_WINDOWS = sys.platform.startswith("win")
if IS_WINDOWS:
    import msvcrt

QUIT_KEY = "\x1d"  # Ctrl-]


def pick_port(preferred=None):
    if preferred:
        return preferred
    ports = list(list_ports.comports())
    if not ports:
        sys.exit("No serial ports found. Plug in the adapter and try again.")
    if len(ports) == 1:
        print(f"Using the only port found: {ports[0].device}  ({ports[0].description})")
        return ports[0].device
    print("Available serial ports:")
    for i, p in enumerate(ports):
        print(f"  [{i}] {p.device:8}  {p.description}")
    while True:
        sel = input("Pick a number, or type a name like COM4: ").strip()
        if sel.upper().startswith("COM"):
            return sel.upper()
        if sel.isdigit() and 0 <= int(sel) < len(ports):
            return ports[int(sel)].device
        print("Not valid, try again.")


def reader_loop(ser, stop):
    """Print everything that arrives. Binary-safe; never dies on junk bytes."""
    out = getattr(sys.stdout, "buffer", None)
    while not stop.is_set():
        try:
            data = ser.read(4096)  # returns what's buffered, or b'' after timeout
        except Exception as e:
            sys.stderr.write(f"\n[read error: {e}]\n")
            stop.set()
            return
        if not data:
            continue
        if out is not None:
            out.write(data)
            out.flush()
        else:
            sys.stdout.write(data.decode("utf-8", "replace"))
            sys.stdout.flush()


def win_input_loop(ser, stop, args, newline):
    """Windows: read keys one at a time so PASTE is throttled just like typing."""
    last_cr = False
    while not stop.is_set():
        if not msvcrt.kbhit():
            time.sleep(0.01)
            continue
        ch = msvcrt.getwch()

        if ch in ("\x00", "\xe0"):          # arrow/function key: 2-char seq, drop it
            if msvcrt.kbhit():
                msvcrt.getwch()
            last_cr = False
            continue
        if ch == QUIT_KEY:                  # Ctrl-]
            stop.set()
            return
        if ch == "\n" and last_cr:          # the \n of a pasted \r\n pair: skip
            last_cr = False
            continue

        last_cr = (ch == "\r")

        if ch == "\x08":                    # Backspace -> DEL (matches PuTTY default)
            ser.write(b"\x7f"); ser.flush()
            continue
        if ch in ("\r", "\n"):             # Enter / pasted newline
            ser.write(newline); ser.flush()
            if args.line_delay > 0:
                time.sleep(args.line_delay)
            continue

        ser.write(ch.encode("utf-8", "replace")); ser.flush()
        if args.delay > 0:
            time.sleep(args.delay)


def posix_input_loop(ser, stop, args, newline):
    """Linux/Mac fallback: raw tty, throttled send."""
    import termios, tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        last_cr = False
        while not stop.is_set():
            ch = sys.stdin.read(1)
            if not ch:
                continue
            if ch == QUIT_KEY:
                stop.set(); return
            if ch == "\n" and last_cr:
                last_cr = False; continue
            last_cr = (ch == "\r")
            if ch in ("\x7f", "\x08"):
                ser.write(b"\x7f"); ser.flush(); continue
            if ch in ("\r", "\n"):
                ser.write(newline); ser.flush()
                if args.line_delay > 0:
                    time.sleep(args.line_delay)
                continue
            ser.write(ch.encode("utf-8", "replace")); ser.flush()
            if args.delay > 0:
                time.sleep(args.delay)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def main():
    ap = argparse.ArgumentParser(
        description="Serial terminal with throttled (delayed) sending for noisy UART links.")
    ap.add_argument("-p", "--port", help="serial port, e.g. COM4 (default: ask)")
    ap.add_argument("-b", "--baud", type=int, default=115200, help="baud rate (default 115200)")
    ap.add_argument("-d", "--delay", type=float, default=0.008,
                    help="seconds between characters when sending (default 0.008 = 8 ms)")
    ap.add_argument("-l", "--line-delay", type=float, default=0.08,
                    help="extra seconds to wait after each newline (default 0.08)")
    ap.add_argument("--newline", choices=["cr", "lf", "crlf"], default="cr",
                    help="what Enter / pasted newlines send (default cr)")
    args = ap.parse_args()

    newline = {"cr": b"\r", "lf": b"\n", "crlf": b"\r\n"}[args.newline]
    port = pick_port(args.port)

    try:
        ser = serial.Serial(
            port=port, baudrate=args.baud,
            bytesize=serial.EIGHTBITS, parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.1, rtscts=False, xonxoff=False, dsrdtr=False,
        )
    except Exception as e:
        sys.exit(f"Could not open {port}: {e}")

    # Forward Ctrl-C to the device instead of killing this script.
    def _sigint(_sig, _frame):
        try:
            ser.write(b"\x03"); ser.flush()
        except Exception:
            pass
    try:
        signal.signal(signal.SIGINT, _sigint)
    except Exception:
        pass

    print(f"Connected to {port} @ {args.baud} 8N1  |  "
          f"{int(args.delay*1000)} ms/char, {int(args.line_delay*1000)} ms/line  |  "
          f"Ctrl-] quits, Ctrl-C goes to the device")
    print("-" * 72)

    stop = threading.Event()
    rt = threading.Thread(target=reader_loop, args=(ser, stop), daemon=True)
    rt.start()

    try:
        (win_input_loop if IS_WINDOWS else posix_input_loop)(ser, stop, args, newline)
    finally:
        stop.set()
        time.sleep(0.2)
        try:
            ser.close()
        except Exception:
            pass
        print("\n[closed]")


if __name__ == "__main__":
    main()
