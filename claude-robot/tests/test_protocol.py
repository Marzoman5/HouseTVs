"""The command list matches the code, and the robot's own checks work. No robot needed."""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BODY = os.path.join(ROOT, "firmware", "main", "body")
CJSON = os.path.join(ROOT, "firmware", "managed_components", "espressif__cjson", "cJSON")

with open(os.path.join(ROOT, "protocol", "commands.json"), encoding="utf-8") as f:
    SPEC = json.load(f)
HANDLERS = {"cmd_" + c["name"].replace(".", "_"): c["name"] for c in SPEC["commands"]}


def read(pattern):
    return "\n".join(open(p, encoding="utf-8").read() for p in glob.glob(pattern))


class CommandList(unittest.TestCase):
    def test_generated_files_are_current(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "gen.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_every_command_has_one_handler(self):
        found = re.findall(r"^const char\* (cmd_\w+)\([^;]*$", read(os.path.join(BODY, "*.cpp")), re.M)
        self.assertEqual(sorted(found), sorted(HANDLERS))

    def test_every_command_has_a_live_test(self):
        text = read(os.path.join(ROOT, "tests", "live", "*.py"))
        missing = [n for n in HANDLERS.values() if f'"{n}"' not in text]
        self.assertEqual(missing, [], "add these to tests/live/")

    def test_every_event_is_sent_somewhere(self):
        text = read(os.path.join(BODY, "*.cpp"))
        self.assertEqual([e["name"] for e in SPEC["events"] if f'"{e["name"]}"' not in text], [])


class RobotChecks(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++") and os.path.isdir(CJSON), "needs g++ and one firmware build first")
    def test_framing_and_argument_checks(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "host_stubs.inc"), "w") as f:
                f.writelines(f"const char* {h}(const Args&, cJSON*, Link&) {{ ran++; return nullptr; }}\n"
                             for h in HANDLERS)
            exe = os.path.join(d, "host_test.exe")
            subprocess.run(["gcc", "-c", os.path.join(CJSON, "cJSON.c"), "-o", os.path.join(d, "cjson.o")], check=True)
            r = subprocess.run(["g++", "-std=c++20", "-Wall", "-static", "-I", d, "-I", CJSON,
                                "-I", os.path.dirname(BODY), os.path.join(ROOT, "tests", "host_test.cpp"),
                                os.path.join(BODY, "frame.cpp"), os.path.join(BODY, "command.cpp"),
                                os.path.join(d, "cjson.o"), "-o", exe], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run([exe], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
