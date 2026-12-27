"""Checks the boot-record logic in tools/flash.py without a robot."""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import flash  # noqa: E402

BLANK = b"\xff" * flash.SECTOR


def sector(entry):
    return entry.ljust(flash.SECTOR, b"\xff")


class BootRecords(unittest.TestCase):
    def test_crc_matches_esp_idf(self):
        # ESP-IDF's otatool uses binascii.crc32(seq, 0xFFFFFFFF); 0x4743989A is its value for number 1.
        self.assertEqual(flash.seq_crc(1), 0x4743989A)

    def test_body_goes_beside_the_factory_record(self):
        for factory_at in (0, 1):
            raw = [BLANK, BLANK]
            raw[factory_at] = sector(flash.make_entry(6, 2))
            copy, entry = flash.plan_body(flash.parse_otadata(b"".join(raw)))
            self.assertEqual(copy, 1 - factory_at)
            raw[copy] = sector(entry)
            after = flash.parse_otadata(b"".join(raw))
            self.assertEqual(after[flash.active(after)]["slot"], 0)
            self.assertEqual(after[copy]["state"], flash.NEW)

    def test_aborted_body_falls_back_to_factory(self):
        raw = sector(flash.make_entry(6, 2)) + sector(flash.make_entry(7, 4))
        e = flash.parse_otadata(raw)
        self.assertEqual(e[flash.active(e)]["slot"], 1)

    def test_refuses_without_a_fallback(self):
        raw = sector(flash.make_entry(7, 2)) + BLANK
        with self.assertRaises(flash.Refused):
            flash.plan_body(flash.parse_otadata(raw))

    def test_refuses_other_partition_layout(self):
        with self.assertRaises(flash.Refused):
            flash.check_partitions(b"\xff" * 0xC00)

    def test_refuses_wrong_chip(self):
        raw = bytearray(400)
        raw[0] = 0xE9
        struct.pack_into("<H", raw, 12, 5)
        with self.assertRaises(flash.Refused):
            flash.describe_image(bytes(raw))


if __name__ == "__main__":
    unittest.main()
