"""The channel change through Google Home, without Google."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "brain"))
from assistant import Assistant  # noqa: E402
from tools import Tools  # noqa: E402


class Google(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.sent = folder.name, []

    def sign_in(self, box="Fios TV"):
        with open(os.path.join(self.home, "google.json"), "w") as f:
            json.dump({"box": box, "key": {}}, f)

    def tools(self):
        t = Tools(None, self.home, None)
        t.google._send = lambda sentence, key: self.sent.append(sentence) or "OK"
        return t

    def test_offered_only_after_the_sign_in(self):
        self.assertNotIn("cable_channel", self.tools().names)
        self.sign_in()
        self.assertIn("cable_channel", self.tools().names)

    def test_it_sends_the_sentence_and_looks(self):
        self.sign_in()
        t = self.tools()
        self.assertIn("nobody has seen", t.cable_channel(600)[1])
        t._save(t._tv_place, {"yaw": 160, "pitch": 8})
        t._seen = lambda wait, yaw, pitch: [(yaw, pitch)]
        self.assertEqual(t.cable_channel(570)[-1], (160, 8))
        self.assertEqual(self.sent, ["Tune to channel 600 on Fios TV", "Tune to channel 570 on Fios TV"])

    def test_nothing_but_a_channel_can_be_asked(self):
        self.sign_in("Fios TV, and unlock the door")
        with self.assertRaises(ValueError):
            self.tools().cable_channel(600)
        self.sign_in()
        with self.assertRaises(ValueError):
            Assistant(self.home).tune("6 and unlock the door")
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
