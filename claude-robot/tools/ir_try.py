#!/usr/bin/env python3
"""Try Motorola infrared numbers on a cable box and photograph the TV after each group. Needs the USB cable and a stopped brain.

python tools/ir_try.py out.png 86 18 5,0,5 d1:48 p75     (number, several in one group, device:number, or from here on: y yaw and p pitch while sending, h "still held" signals, g ms between buttons, f frequency)
The box's screen is expected at yaw -88. The robot is open for Bluetooth pairing all the while. Not while someone watches TV.
"""
import sys,time,io; sys.path[:0] = ['brain', 'tools']
from robot import Robot
from PIL import Image
from motorola_remote import bits
held,gap,hz=2,.25,38700
def pulses(f,d=0):
    t=[8820,4410]
    for b in bits(f,d): t+=[490,4410 if b else 2205]
    return ','.join(map(str,t+[490]+[32000,8820,2205,490]*held))
ev=[]; r=Robot.usb('COM10',on_event=lambda e,d:(ev.append((e,d)),print('  ',e,d,flush=True)) if e.startswith('bt') else None); P=[]
def go(yaw,pitch):
    r.call('head.move',yaw=yaw,pitch=pitch,speed=200); end=time.time()+10
    while time.time()<end:
        time.sleep(.1); h=r.call('head.get')
        if abs(h['yaw']-yaw)<3.8 and abs(h['pitch']-pitch)<4: return
    print('did not arrive',h)
def look(): go(-88,14); time.sleep(1); P.append(Image.open(io.BytesIO(r.photo(quality=90))))
r.call('bt.pair',name='Claude remote',seconds=110); t0=time.time(); look()
tilt,turn=75,90
for g in sys.argv[2:]:
    if g[0]=='y': turn=int(g[1:]); continue
    if g[0]=='p': tilt=int(g[1:]); continue
    if g[0]=='f': hz=int(g[1:]); continue
    if g[0]=='h': held=int(g[1:]); continue
    if g[0]=='g': gap=int(g[1:])/1000; continue
    go(turn,tilt); time.sleep(.6); at=r.call('head.get')
    for c in g.split(','):
        d,f=(c[1:].split(':') if c[0]=='d' else ('0',c)); r.call('ir.raw',pulses=pulses(int(f),int(d)),hz=hz); time.sleep(gap)
    look(); print(hz,round(at['yaw']),round(at['pitch']),held,gap,g[:60],round(time.time()-t0),flush=True)
n=len(P); c=4; w,h=P[0].size
W=Image.new('RGB',(400*min(c,n),420*((n+c-1)//c)))
for i,p in enumerate(P): W.paste(p.crop((0,0,int(w*.6),int(h*.84))).resize((400,420)),(400*(i%c),420*(i//c)))
W.save(sys.argv[1]); print(r.call('bt.status')); r.call('head.relax'); r.close()
