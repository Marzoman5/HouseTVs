#!/usr/bin/env python3
"""The only way to put firmware on the robot.

  python tools/flash.py --port COM10 status     which slot boots, and what is in it
  python tools/flash.py --port COM10 body APP   write APP to ota_0, verify it, boot it on trial
  python tools/flash.py --port COM10 factory    go back to M5Stack's firmware

What it never writes: the bootloader, the partition table, NVS (Wi-Fi password and servo zeros),
the assets partition, and ota_1, which holds M5Stack's 1.6.2 as the fallback.

Trial boot: our image is marked NEW. If it resets before it confirms itself (about 20 s), the
bootloader marks it ABORTED and boots M5Stack's firmware again.
"""
import argparse
import os
import struct
import subprocess
import sys
import tempfile
import zlib

SECTOR = 0x1000
PTABLE = 0x8000
OTADATA = 0xD000
OTA0, OTA1, SLOT = 0x20000, 0x510000, 0x4F0000
# label -> (type, subtype, offset, size). Flashing is refused if the robot differs.
EXPECTED = {
    "nvs": (1, 2, 0x9000, 0x4000),
    "otadata": (1, 0, OTADATA, 0x2000),
    "ota_0": (0, 0x10, OTA0, SLOT),
    "ota_1": (0, 0x11, OTA1, SLOT),
}
NEW, UNDEFINED = 0, 0xFFFFFFFF
STATES = {0: "NEW", 1: "PENDING_VERIFY", 2: "VALID", 3: "INVALID", 4: "ABORTED", UNDEFINED: "UNDEFINED"}


class Refused(Exception):
    pass


def seq_crc(seq):
    return zlib.crc32(struct.pack("<I", seq), 0xFFFFFFFF) & 0xFFFFFFFF


def make_entry(seq, state):
    return struct.pack("<I20sII", seq, b"\xff" * 20, state, seq_crc(seq))


def parse_otadata(raw):
    """Two copies, one per sector. Returns [{seq, state, crc_ok, slot, bootable}, ...]."""
    out = []
    for i in range(2):
        seq, _, state, crc = struct.unpack("<I20sII", raw[i * SECTOR:i * SECTOR + 32])
        ok = seq not in (0, 0xFFFFFFFF) and crc == seq_crc(seq)
        out.append(dict(seq=seq, state=state, crc_ok=ok, slot=(seq - 1) % 2 if ok else None,
                        bootable=ok and state not in (3, 4)))
    return out


def active(entries):
    good = [i for i, e in enumerate(entries) if e["bootable"]]
    return max(good, key=lambda i: entries[i]["seq"]) if good else None


def factory_copy(entries):
    """Index of the newest bootable copy that points at ota_1. This copy is never written."""
    good = [i for i, e in enumerate(entries) if e["bootable"] and e["slot"] == 1]
    if not good:
        raise Refused("No boot record points at M5Stack's firmware in ota_1, so there would be no fallback.")
    return max(good, key=lambda i: entries[i]["seq"])


def plan_body(entries):
    """(copy index, 32-byte entry) that boots ota_0 on trial."""
    keep = factory_copy(entries)
    seq = entries[keep]["seq"] + 1  # ota_1 has even numbers, so the next one is ota_0
    return 1 - keep, make_entry(seq, NEW)


def check_partitions(raw):
    found = {}
    for off in range(0, 0xC00, 32):
        magic, typ, sub, start, size, label, _ = struct.unpack("<HBBII16sI", raw[off:off + 32])
        if magic != 0x50AA:
            break
        found[label.rstrip(b"\0").decode()] = (typ, sub, start, size)
    for name, want in EXPECTED.items():
        if found.get(name) != want:
            raise Refused(f"Partition '{name}' on the robot is {found.get(name)}, expected {want}.")


def describe_image(raw):
    """(project, version) from an ESP32-S3 app image."""
    if len(raw) < 288 or raw[0] != 0xE9:
        return None
    if struct.unpack("<H", raw[12:14])[0] != 9:
        raise Refused("That image is not for an ESP32-S3.")
    if struct.unpack("<I", raw[32:36])[0] != 0xABCD5432:
        raise Refused("That image has no app description, so it is not an app (a bootloader?).")
    return tuple(raw[a:a + 32].split(b"\0")[0].decode() for a in (80, 48))


class Robot:
    def __init__(self, port):
        self.port = port

    def esptool(self, *args, after="no-reset"):
        cmd = [sys.executable, "-m", "esptool", "--chip", "esp32s3", "--port", self.port, "--baud", "921600",
               "--after", after, *args]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            raise Refused(f"esptool failed:\n{r.stdout[-1500:]}{r.stderr[-1500:]}")
        return r.stdout

    def read(self, offset, size):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.bin")
            self.esptool("read-flash", hex(offset), hex(size), path)
            with open(path, "rb") as f:
                return f.read()

    def write(self, offset, path):
        # Settings are kept: esptool must not patch the flash mode in the image header.
        self.esptool("write-flash", "--flash-mode", "keep", "--flash-freq", "keep", "--flash-size", "keep",
                     hex(offset), path)
        self.esptool("verify-flash", "--flash-mode", "keep", "--flash-freq", "keep", "--flash-size", "keep",
                     hex(offset), path)

    def write_sector(self, offset, data):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "w.bin")
            with open(path, "wb") as f:
                f.write(data.ljust(SECTOR, b"\xff"))
            self.write(offset, path)

    def restart(self):
        self.esptool("flash-id", after="hard-reset")


def show(robot, entries):
    a = active(entries)
    for i, e in enumerate(entries):
        what = f"ota_{e['slot']}, number {e['seq']}, {STATES.get(e['state'], e['state'])}" if e["crc_ok"] else "empty"
        print(f"boot record {i}: {what}{'  <- boots' if i == a else ''}")
    for name, off in (("ota_0", OTA0), ("ota_1", OTA1)):
        print(f"{name}: {describe_image(robot.read(off, 0x1000)) or 'no app'}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", required=True)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("factory")
    sub.add_parser("body").add_argument("app")
    a = p.parse_args()
    robot = Robot(a.port)
    try:
        if a.cmd == "body":
            with open(a.app, "rb") as f:
                image = f.read()
            info = describe_image(image)
            if not info:
                raise Refused("That file is not an ESP32 app image.")
            if len(image) > SLOT:
                raise Refused(f"The app is {len(image)} bytes; the slot holds {SLOT}.")
        check_partitions(robot.read(PTABLE, 0xC00))
        entries = parse_otadata(robot.read(OTADATA, 2 * SECTOR))
        if a.cmd == "body":
            copy, entry = plan_body(entries)
            if not describe_image(robot.read(OTA1, 0x1000)):
                raise Refused("ota_1 holds no app, so there would be no fallback.")
            # Boot M5Stack's firmware if the write below is interrupted.
            robot.write_sector(OTADATA + copy * SECTOR, b"")
            robot.write(OTA0, a.app)
            robot.write_sector(OTADATA + copy * SECTOR, entry)
            print(f"Wrote and verified {info[0]} {info[1]} in ota_0.")
        elif a.cmd == "factory":
            robot.write_sector(OTADATA + (1 - factory_copy(entries)) * SECTOR, b"")
        show(robot, parse_otadata(robot.read(OTADATA, 2 * SECTOR)))
        robot.restart()
        print("Restarted.")
    except Refused as e:
        try:
            robot.restart()
        except Refused:
            pass
        sys.exit(f"REFUSED: {e}")


if __name__ == "__main__":
    main()
