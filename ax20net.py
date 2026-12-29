#!/usr/bin/env python3
"""
ax20net.py - interactive terminal client for the AX20 custom shell server
(ax20sh, listening on TCP :2323). Acts like a terminal: your keystrokes are
relayed raw and the router's pty provides the echo, so it behaves just like
the serial console - but over the network.

Usage:
    py ax20net.py                 # 192.168.0.1 : 2323
    py ax20net.py 192.168.0.1 2323

At the  "AX20 root password:"  prompt, type the root password and Enter.
Quit the client with  Ctrl-]   (the router session ends when you disconnect).
"""
import socket, sys, threading, os

def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "192.168.0.1"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 2323
    os.system("")  # turn on ANSI/VT escape handling in the Windows console

    try:
        s = socket.create_connection((host, port), timeout=8)
    except Exception as e:
        print(f"connect to {host}:{port} failed: {e}")
        return
    s.settimeout(None)
    sys.stdout.write(f"[connected to {host}:{port}  -  press Ctrl-] to quit]\r\n")
    sys.stdout.flush()

    stop = threading.Event()

    def reader():
        while not stop.is_set():
            try:
                d = s.recv(4096)
            except Exception:
                break
            if not d:
                break
            sys.stdout.buffer.write(d)
            sys.stdout.buffer.flush()
        stop.set()
        try:
            sys.stdout.write("\r\n[connection closed]\r\n"); sys.stdout.flush()
        except Exception:
            pass

    threading.Thread(target=reader, daemon=True).start()

    try:
        import msvcrt
    except ImportError:
        msvcrt = None

    # map the 2-char Windows special keys to ANSI escape sequences
    SPECIAL = {
        'H': b'\x1b[A', 'P': b'\x1b[B', 'M': b'\x1b[C', 'K': b'\x1b[D',   # arrows
        'G': b'\x1b[H', 'O': b'\x1b[F', 'S': b'\x1b[3~',                   # home/end/del
        'I': b'\x1b[5~', 'Q': b'\x1b[6~',                                  # pgup/pgdn
    }

    if msvcrt:
        while not stop.is_set():
            if not msvcrt.kbhit():
                stop.wait(0.01)
                continue
            ch = msvcrt.getwch()
            try:
                if ch == '\x1d':                 # Ctrl-]  -> quit
                    break
                if ch in ('\x00', '\xe0'):        # special-key prefix
                    k = msvcrt.getwch()
                    seq = SPECIAL.get(k)
                    if seq:
                        s.sendall(seq)
                    continue
                if ch == '\r':                    # Enter
                    s.sendall(b'\r')
                    continue
                if ch == '\x08':                  # Backspace -> DEL
                    s.sendall(b'\x7f')
                    continue
                s.sendall(ch.encode('utf-8', 'replace'))
            except Exception:
                break
    else:
        # Linux/Mac fallback: raw tty
        import tty, termios
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            while not stop.is_set():
                d = os.read(fd, 1)
                if not d or d == b'\x1d':
                    break
                s.sendall(d)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)

    stop.set()
    try:
        s.close()
    except Exception:
        pass
    sys.stdout.write("\r\n[closed]\r\n")

if __name__ == "__main__":
    main()
