#!/usr/bin/env python3
"""Writes remotes/samsung-tv.json: the widely published 32-bit Samsung TV codes (0xE0E0....), high bit first, 38 kHz."""
import json
import os

BUTTONS = {"power": 0x40BF, "source": 0x807F, "volume_up": 0xE01F, "volume_down": 0xD02F, "mute": 0xF00F, "up": 0x06F9, "down": 0x8679,
           "left": 0xA659, "right": 0x46B9, "ok": 0x16E9, "back": 0x1AE5, "home": 0x9E61, "exit": 0xB44B}


def pulses(code):
    times = [4500, 4500]
    for i in range(31, -1, -1):
        times += [560, 1690 if (0xE0E00000 | code) >> i & 1 else 560]
    return ",".join(map(str, times + [560]))


if __name__ == "__main__":
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "remotes", "samsung-tv.json")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"about": "Samsung TVs. power turns it off as well as on.", "hz": 38000, "buttons": {b: pulses(n) for b, n in BUTTONS.items()}}, f, indent=1)
        f.write("\n")
