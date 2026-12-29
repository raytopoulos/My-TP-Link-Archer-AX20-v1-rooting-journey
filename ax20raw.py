#!/usr/bin/env python3
"""Raw throttled serial driver (no echo verification) for the AX20.
TX to the device is reliable at slow rates; the echo BACK to the PC is what
drops, so we do NOT echo-lock (that duplicates bytes). We just send slowly.

  ax20raw.py read  <secs>
  ax20raw.py line  <readsecs> STR        send STR+CR (8ms/char), then read
  ax20raw.py script <gap> FILE           send each nonblank line + CR, drain(gap)
  ax20raw.py cfe   <secs>                spam CR until 'CFE>' or '/ #'
"""
import sys, time, serial
PORT="COM4"; BAUD=115200; CD=0.008; LD=0.08
CAP=__file__.rsplit("\\",1)[0]+"\\capraw.log"
def op():
    return serial.Serial(PORT,BAUD,bytesize=serial.EIGHTBITS,parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,timeout=0.05,rtscts=False,xonxoff=False,dsrdtr=False)
def drain(ser,secs,cap):
    end=time.time()+secs; buf=bytearray()
    while time.time()<end:
        d=ser.read(4096)
        if d: buf+=d; cap.write(d); cap.flush(); sys.stdout.buffer.write(d); sys.stdout.buffer.flush()
    return bytes(buf)
def sline(ser,line,cap):
    for b in line.encode("utf-8","replace"):
        ser.write(bytes([b])); ser.flush(); time.sleep(CD)
    ser.write(b"\r"); ser.flush(); time.sleep(LD)
def main():
    c=sys.argv[1]; ser=op(); cap=open(CAP,"ab")
    try:
        if c=="read": drain(ser,float(sys.argv[2]),cap)
        elif c=="line":
            sline(ser,sys.argv[3],cap); drain(ser,float(sys.argv[2]),cap)
        elif c=="script":
            gap=float(sys.argv[2])
            with open(sys.argv[3],encoding="utf-8") as f:
                lines=[l.rstrip("\r\n") for l in f if l.strip()]
            for ln in lines:
                print(f"\n>>> {ln}"); sline(ser,ln,cap); drain(ser,gap,cap)
        elif c=="cfe":
            secs=float(sys.argv[2]); end=time.time()+secs; got=bytearray()
            while time.time()<end:
                ser.write(b"\r"); ser.flush(); time.sleep(0.02); got+=drain(ser,0.12,cap)
                if b"CFE>" in bytes(got[-200:]): print("\n[CFE]"); return
                if b"/ #" in bytes(got[-200:]): print("\n[SHELL]"); return
            print("\n[no prompt]")
    finally: cap.close(); ser.close()
if __name__=="__main__": main()
