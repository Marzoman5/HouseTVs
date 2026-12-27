"""What needs a spoken yes, and what counts as one. No robot, no Claude, nothing is run."""
import os
import queue
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "brain"))
import brain  # noqa: E402
from laptop import gate  # noqa: E402

ME = "me@example.com"


class Gate(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.folder = os.path.join(self.home.name, "claude-robot")
        os.makedirs(self.folder)
        self.old = os.path.join(self.home.name, "old.txt")
        for p in (self.old, os.path.join(self.folder, "mine.txt")):
            open(p, "w").close()

    def tearDown(self):
        self.home.cleanup()

    def judge(self, tool, **given):
        return gate(tool, given, ME, self.folder)[0]

    def test_everyday_steps_just_run(self):
        for c in ("Get-Process | sort WS -desc | select -first 5", "python make.py > out.txt 2>&1", "rm out.png", "git commit -qm x",
                  "start chrome C:/x/page.html", "ls ~/Downloads 2>/dev/null", f"rm {self.folder}/mine.txt", "echo $env:USERNAME"):
            self.assertEqual(self.judge("Bash", command=c), "ok", c)
        self.assertEqual(self.judge("Write", file_path=os.path.join(self.folder, "mine.txt")), "ok")
        self.assertEqual(self.judge("Write", file_path=os.path.join(self.home.name, "new.txt")), "ok")
        self.assertEqual(self.judge("mcp__claude-in-chrome__navigate", url="https://www.airbnb.com/s/Miami/homes"), "ok")

    def test_its_own_folder_in_every_spelling(self):
        d = "C:\\Users\\x\\claude-robot"
        for c in ("cd /c/Users/x/claude-robot; rm a.png", 'rm "C:/Users/x/claude-robot/a.png"', "Remove-Item C:\\Users\\x\\claude-robot\\a.png"):
            self.assertEqual(gate("Bash", {"command": c}, ME, d)[0], "ok", c)
        for c in ("rm -rf /c/Users/x/claude-robot2/a", "rm -rf /c/Users/x/claude-robot/../a", "cd /c/Users/x; rm -rf a"):
            self.assertEqual(gate("Bash", {"command": c}, ME, d)[0], "ask", c)

    def test_these_wait_for_a_yes(self):
        for c in ("rm -rf /c/Users/x/agents/share", "rm -rf ~/x # agent", "/bin/rm -rf ../x", "find ~ -name a -delete", "git -C ~/x clean -fdx; git clean -fdx ~/x",
                  "cd ~/x && git reset --hard", "mv ~/a ~/b", "Clear-Content C:\\x.txt", "Remove-Item $env:USERPROFILE\\x", "pip install x",
                  "python -m pip install x", "Start-Process C:/x/setup.exe", "curl -X POST https://x.example", "curl -d a=b https://x.example",
                  "Send-MailMessage -To a", "python -c 'import smtplib'", "git push", "Stop-Process -Name x", f"echo x > {self.old}",
                  f"rm {self.folder}/../old.txt"):
            self.assertEqual(self.judge("Bash", command=c), "ask", c)
        self.assertEqual(self.judge("Edit", file_path=self.old), "ask")
        for name in ("Gmail__trash_message", "Google_Drive__share_file", "Google_Docs__find_and_replace", "Google_Calendar__create_event"):
            self.assertEqual(self.judge("mcp__claude_ai_" + name), "ask", name)
        self.assertEqual(self.judge("mcp__claude_ai_Gmail__search_threads", query="x"), "once")
        self.assertEqual(self.judge("mcp__abc123__list_transactions"), "once")
        for url in ("https://mail.google.com/mail", "https://www.facebook.com/", "https://www.amazon.com/gp/buy/x", "https://shop.example/checkout"):
            self.assertEqual(self.judge("mcp__claude-in-chrome__navigate", url=url), "once", url)
        self.assertEqual(gate("mcp__claude-in-chrome__navigate", {"url": "https://x.com/a"}, ME, self.folder, {"site"})[0], "ok")

    def test_mail_to_the_owner_only(self):
        send = "mcp__claude_ai_Gmail__send_message"
        self.assertEqual(self.judge(send, to=[ME]), "ok")
        for given in ({"to": ["a@b.c"]}, {"to": [ME, "a@b.c"]}, {"to": [ME], "bcc": ["a@b.c"]}, {}):
            self.assertEqual(self.judge(send, **given), "ask", given)

    def test_never(self):
        for c in ("cat ../.stackchan/mail.json", "cd ~/.stackchan && cat mail.json", "netsh wlan show profile x key=clear", "cat ~/.ssh/id_rsa",
                  "sed -i s/a/b/ ~/Documents/stackchan-claude/brain/brain.py"):
            self.assertEqual(self.judge("Bash", command=c), "no", c)
        self.assertEqual(self.judge("mcp__claude-in-chrome__navigate", url="file:///C:/Users/x/.stackchan/mail.json"), "no")


class Answers(unittest.TestCase):
    def answer(self, text):
        b = brain.Brain.__new__(brain.Brain)
        b.question = queue.Queue()
        b.quick(text)
        return b.question.get_nowait() if b.question.qsize() else None

    def test_yes(self):
        for text in ("Yes.", "Yeah, go ahead.", "Okay, do it.", "Claude, yes please.", "Sure!", "Yes, that's fine."):
            self.assertEqual(self.answer(text), "yes", text)

    def test_not_yes(self):
        for text in ("I'm not sure.", "That's not okay.", "Absolutely not, okay?", "You can't do it.", "No.", "Don\u2019t.", "Stop.",
                     "Okay so where's the wine?", "Yeah he's in the kitchen", "Is that okay?", "I'd rather you didn't"):
            self.assertNotEqual(self.answer(text), "yes", text)

    def test_a_question_cut_off_is_no_answer(self):
        b = brain.Brain.__new__(brain.Brain)
        b.asking = __import__("threading").Lock()
        b.say = lambda text: setattr(b, "stop", True)
        b.robot = SimpleNamespace(call=lambda *a, **k: None)
        self.assertEqual(b.ask_person("Delete it?"), "no answer")
        self.assertFalse(b.asking.locked())

    def test_a_tap_answers_even_in_the_middle_of_the_question(self):
        b = brain.Brain.__new__(brain.Brain)
        b.asking = __import__("threading").Lock()
        b.robot = SimpleNamespace(call=lambda *a, **k: None)
        shown = []
        b.screen = SimpleNamespace(question=lambda q, choices, answer, seconds: shown.append(answer), question_over=lambda: shown.append("over"))

        def say(text):
            b.speaking = True
            shown[0]("Later")
            self.assertTrue(b.stop)
        b.say = say
        self.assertEqual(b.ask_person("Now or later?", ["Now", "Later"]), "later")
        self.assertEqual(shown[-1], "over")

    def test_other_choices_can_be_said(self):
        b = brain.Brain.__new__(brain.Brain)
        b.choices, b.question = ["now", "later"], queue.Queue()
        b.quick("Yes.")
        b.quick("Later.")
        self.assertEqual(b.question.get_nowait(), "later")


class TakingOver(unittest.TestCase):
    def job(self, on_tv=True):
        from laptop import Laptop
        job = Laptop.__new__(Laptop)
        job.running, job.on_tv, job.b, self.ended = True, on_tv, SimpleNamespace(notes=[]), 0
        job._interrupt = lambda: setattr(self, "ended", self.ended + 1)
        return job

    def test_a_later_wish_for_the_tv_ends_the_job(self):
        for tool, given in (("tv", {"action": "pause"}), ("remote_press", {"device": "x", "buttons": ["5"]}), ("tv_open", {"app": "netflix"})):
            job = self.job()
            job.overtaken(tool, given)
            self.assertEqual((self.ended, len(job.b.notes)), (1, 1), tool)

    def test_sound_looking_and_other_jobs_go_on(self):
        for on_tv, tool, given in ((True, "tv", {"action": "volume_up"}), (True, "look", {}), (True, "tv_status", {}), (False, "tv", {"action": "pause"})):
            self.job(on_tv).overtaken(tool, given)
            self.assertEqual(self.ended, 0, tool)


if __name__ == "__main__":
    unittest.main()
