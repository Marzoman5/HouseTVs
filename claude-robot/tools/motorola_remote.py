#!/usr/bin/env python3
"""Writes remotes/motorola-cable.json: the "G.I. Cable" codes of Motorola, General Instrument and older Verizon cable boxes.

Button numbers: github.com/probonopd/irdb, Motorola/Unknown_QIP2500 (a Verizon box).
Format (hifi-remote.com): {38.7k,490} <1,-4.5|1,-9> (18,-9, F:8, D:4, C:4, 1), low bit first, C = -(D + F:4 + F:4:4).
"""
import json
import os

BUTTONS = {**{str(n): n for n in range(10)}, "power": 10, "ch+": 11, "ch-": 12, "ok": 17, "exit": 18, "last": 19, "favorites": 21,
           "menu": 25, "on_demand": 26, "play": 27, "stop": 28, "fast_forward": 29, "rewind": 30, "pause": 31, "guide": 48,
           "record": 49, "info": 51, "up": 52, "down": 53, "left": 54, "right": 55, "page_up": 58, "page_down": 59, "dvr": 61, "live_tv": 62}

HZ = 37000  # measured on a Fios VMS4100: 36, 37 and 38 kHz brought 6 of 6 presses across a room, 38.7 about half, 40 none


def bits(function, device=0):
    check = -(device + (function & 15) + (function >> 4)) & 15
    return [function >> i & 1 for i in range(8)] + [device >> i & 1 for i in range(4)] + [check >> i & 1 for i in range(4)]


def pulses(function):
    times = [8820, 4410]
    for b in bits(function):
        times += [490, 4410 if b else 2205]
    # Then "still held" once, as a real remote does: a captured Verizon one (Flipper-IRDB, QIP2500) has 33 ms before it.
    return ",".join(map(str, times + [490] + [32000, 8820, 2205, 490]))


if __name__ == "__main__":
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "remotes", "motorola-cable.json")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"about": "Cable boxes by Motorola, General Instrument and Arris, also sold by Verizon Fios.", "hz": HZ,
                   "buttons": {b: pulses(n) for b, n in BUTTONS.items()}}, f, indent=1)
        f.write("\n")
