#!/usr/bin/env python3
"""How well does the infrared light reach the house TV? Sends volume steps by infrared and reads the volume over Wi-Fi. No picture needed.

python tools/ir_count.py COM10 118,68 126,74     head yaw and pitch while sending: straight opposite the TV, tilt about 66. Stop the brain first.
"""
import json, os, sys, time  # noqa: E401
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "brain"))
from robot import Robot  # noqa: E402
import tv  # noqa: E402

HOUSE = next(c for c in vars(tv).values() if isinstance(c, type) and hasattr(c, "button"))(os.path.expanduser("~/.stackchan"))
with open(os.path.join(ROOT, "remotes", "samsung-tv.json"), encoding="utf-8") as f:
    REMOTE = json.load(f)


def volume():
    return HOUSE.status("house")["volume"]


with Robot.usb(sys.argv[1]) as robot:
    robot.call("sys.hello")
    before = volume()
    for aim in sys.argv[2:]:
        yaw, pitch = map(int, aim.split(","))
        robot.call("head.move", yaw=yaw, pitch=pitch, speed=90)
        time.sleep(0.3)
        while robot.call("head.get")["moving"]:
            time.sleep(0.05)
        time.sleep(0.3)
        arrived, last = 0, volume()
        for button in ("volume_up", "volume_down"):
            for _ in range(6):
                robot.call("ir.raw", pulses=REMOTE["buttons"][button], hz=REMOTE["hz"])
                time.sleep(0.25)
            time.sleep(0.5)
            now = volume()
            arrived, last = arrived + abs(now - last), now
        print(f"{aim}: {arrived} of 12 arrived", flush=True)
    if now := volume() - before:
        HOUSE.press("volume_down" if now > 0 else "volume_up", abs(now), "house")
