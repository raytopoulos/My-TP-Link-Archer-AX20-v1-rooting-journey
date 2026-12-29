#!/usr/bin/env python3
"""Echo-locked serial driver for the AX20 CFE/Linux console over RP2040.
Each byte is sent, then we wait for the console to echo it; resend if lost.

  ax20send.py cfe   <secs>          spam CR until 'CFE>' (<=secs)
  ax20send.py vline <readsecs> STR  echo-locked send STR+CR, read result
  ax20send.py script <gap> FILE     each nonblank line -> echo-locked send + drain(gap)
  ax20send.py read  <secs>          passive read
"""
import sys, time, serial
PORT="COM4"; BAUD=115200; INTERCHAR=0.004; ECHO_TIMEOUT=0.5; RETRY=8
CAP=__file__.rsplit("\\",1)[0]+"\\capture.log"
def op():
    return serial.Serial(PORT,BAUD,bytesize=serial.EIGHTBITS,parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,timeout=0.02,rtscts=False,xonxoff=False,dsrdtr=False)
def drain(ser,secs,cap):
    buf=bytearray(); end=time.time()+secs
    while time.time()<end:
        d=ser.read(4096)
        if d: buf+=d; cap.write(d); cap.flush(); sys.stdout.buffer.write(d); sys.stdout.buffer.flush()
    return bytes(buf)
def sbyte(ser,b,cap):
    for att in range(RETRY+1):
        ser.write(bytes([b])); ser.flush(); dl=time.time()+ECHO_TIMEOUT
        while time.time()<dl:
            d=ser.read(64)
            if d:
                cap.write(d); cap.flush(); sys.stdout.buffer.write(d); sys.stdout.buffer.flush()
                if b in d: return True,att
    return False,RETRY
def vline(ser,line,rd,cap):
    bad=0
    for b in line.encode("utf-8","replace"):
        ok,_=sbyte(ser,b,cap)
        if not ok: bad+=1
        time.sleep(INTERCHAR)
    ser.write(b"\r"); ser.flush()
    if bad: print(f"\n[!] {bad} unconfirmed byte(s)")
    drain(ser,rd,cap)
def main():
    c=sys.argv[1]; ser=op(); cap=open(CAP,"ab")
    cap.write(f"\n\n===== {c} {sys.argv[2:4]} @ {time.strftime('%H:%M:%S')} =====\n".encode())
    try:
        if c=="cfe":
            secs=float(sys.argv[2]); end=time.time()+secs; got=bytearray()
            while time.time()<end:
                ser.write(b"\r"); ser.flush(); time.sleep(0.02); got+=drain(ser,0.12,cap)
                if b"CFE>" in bytes(got[-200:]): print("\n[*** CFE ***]"); return
                if b"/ #" in bytes(got[-200:]): print("\n[*** SHELL ***]"); return
            print("\n[!!! no prompt]")
        elif c=="vline": vline(ser,sys.argv[3],float(sys.argv[2]),cap)
        elif c=="script":
            gap=float(sys.argv[2])
            with open(sys.argv[3],encoding="utf-8") as f:
                lines=[l.rstrip("\r\n") for l in f if l.strip()]
            for ln in lines:
                print(f"\n===== CMD: {ln} ====="); vline(ser,ln,gap,cap)
        elif c=="read": drain(ser,float(sys.argv[2]),cap)
        else: print("unknown",c)
    finally: cap.close(); ser.close()
if __name__=="__main__": main()
