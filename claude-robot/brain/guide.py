"""What is on TV: a file with a provider's channel numbers, joined with free public listings.

A lineup is {"about": "...", "channels": {"600": {"name": "CNN", "id": "CNN.HD.us2"}}}; an id is that channel in the listings.
Those in channels/ come with the program; a file of the same name in the robot's home adds to it or corrects it.
The listings are fetched once a day and only the channels in a lineup are kept. Nothing about the house is sent.
"""
import gzip
import json
import os
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from calendar import timegm

OWN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "channels")
SOURCE = "https://epgshare01.online/epgshare01/epg_ripper_%s.xml.gz"
FILES = {"us2": "US2", "us_locals1": "US_LOCALS1"}  # the end of an id says which file it is in
FRESH = 20 * 3600


def when(text):
    """20261226050000 -0600 as seconds."""
    t = timegm(time.strptime(text[:14], "%Y%m%d%H%M%S"))
    sign = -1 if text[15:16] == "-" else 1
    return t - sign * (int(text[16:18] or 0) * 3600 + int(text[18:20] or 0) * 60)


def clock(t):
    return time.strftime("%I:%M %p", time.localtime(t)).lstrip("0")


class Guide:
    def __init__(self, home):
        self.home, self.cache = os.path.join(home, "channels"), os.path.join(home, "listings.json")
        self.lock, self.error = threading.Lock(), None

    def lineups(self):
        found = {}
        for folder in (OWN, self.home):
            for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
                if f.endswith(".json"):
                    with open(os.path.join(folder, f), encoding="utf-8") as r:
                        one = json.load(r)
                    old = found.setdefault(f[:-5], {"about": "", "channels": {}})
                    old["about"] = one.get("about") or old["about"]
                    old["channels"].update(one["channels"])
        return found

    def ids(self):
        return {c["id"] for one in self.lineups().values() for c in one["channels"].values() if c.get("id")}

    def save(self, lineup, channels):
        """Add or correct channels: {"505": {"name": "WCVB ABC", "id": "WCVB-DT.us_locals1"}}."""
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,30}", lineup):
            raise ValueError("lineup: lowercase letters, digits, _ and -")
        for number, c in channels.items():
            if not re.fullmatch(r"\d{1,4}", number) or not isinstance(c, dict) or not c.get("name"):
                raise ValueError(f'{number}: write it as "505": {{"name": "...", "id": "..."}}')
        os.makedirs(self.home, exist_ok=True)
        path, one = os.path.join(self.home, lineup + ".json"), {"channels": {}}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                one = json.load(f)
        one["channels"].update(channels)
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump(one, f, indent=1, ensure_ascii=False)
        os.replace(path + ".new", path)

    def listings(self):
        """What is kept, fetched again when it is old or lacks a channel. An old copy is better than none."""
        with self.lock:
            kept = {"at": 0, "ids": [], "shows": []}
            if os.path.exists(self.cache):
                with open(self.cache, encoding="utf-8") as f:
                    kept = json.load(f)
            want = self.ids()
            if time.time() - kept["at"] < FRESH and want <= set(kept["ids"]):
                return kept
            try:
                kept = self.fetch(want)
                self.error = None
            except Exception as e:
                self.error = f"New listings could not be fetched ({type(e).__name__})."
                if not kept["shows"]:
                    raise ValueError(self.error)
                return kept
            with open(self.cache + ".new", "w", encoding="utf-8") as f:
                json.dump(kept, f, ensure_ascii=False)
            os.replace(self.cache + ".new", self.cache)
            return kept

    def fetch(self, want):
        shows, lock, errors = [], threading.Lock(), []
        since = time.time() - 6 * 3600

        def one(name, mine):
            try:
                request = urllib.request.Request(SOURCE % name, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(request, timeout=30) as r:
                    root = None
                    for event, e in ET.iterparse(gzip.GzipFile(fileobj=r), events=("start", "end")):
                        root = e if root is None else root
                        if event == "end" and e.tag == "programme":
                            if e.get("channel") in mine and when(e.get("stop")) > since:
                                show = [e.get("channel"), when(e.get("start")), when(e.get("stop")), e.findtext("title") or "",
                                        e.findtext("sub-title") or "", " ".join(c.text or "" for c in e.findall("category")),
                                        (e.findtext("desc") or "")[:160]]
                                with lock:
                                    shows.append(show)
                            root.clear()
            except Exception as error:
                errors.append(error)

        jobs = []
        for end, name in FILES.items():
            mine = {i for i in want if i.endswith("." + end)}
            if mine:
                jobs.append(threading.Thread(target=one, args=(name, mine)))
        [j.start() for j in jobs]
        [j.join() for j in jobs]
        if errors:
            raise errors[0]
        return {"at": time.time(), "ids": sorted(want), "shows": sorted(shows, key=lambda s: s[1])}

    def find(self, words="", hours=3, now=None):
        """Lines such as "600 CNN: now until 7:00 PM, Title". Those on now come first. Every word must be found."""
        now, lines = now or time.time(), []
        kept = self.listings()
        wanted = [w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"\w+", words.lower())]
        for lineup, one in self.lineups().items():
            numbers = {}
            for number, c in one["channels"].items():
                numbers.setdefault(c.get("id"), []).append((number, c["name"]))
            for i, start, stop, title, part, kind, about in kept["shows"]:
                if stop <= now or start > now + hours * 3600:
                    continue
                for number, name in numbers.get(i, []):
                    strong, all_ = f"{title} {part} {name} {number}".lower(), f"{title} {part} {kind} {about} {name} {number}".lower()
                    if all(re.search(r"\b" + re.escape(w), all_) for w in wanted):
                        rank = (start > now, not all(re.search(r"\b" + re.escape(w), strong) for w in wanted), start, int(number))
                        time_ = f"now until {clock(stop)}" if start <= now else f"{clock(start)} to {clock(stop)}"
                        lines.append((rank, f"{number} {name}: {time_}, {title}{': ' + part if part else ''}"
                                            f"{' (' + kind.split(' ')[0] + ')' if kind else ''}{'. ' + about if wanted and about else ''}"))
        return [text for _, text in sorted(lines)]

    def channels(self, words=""):
        wanted = re.findall(r"\w+", words.lower())
        return [f"{n} {c['name']}" for one in self.lineups().values() for n, c in sorted(one["channels"].items(), key=lambda x: int(x[0]))
                if all(w in f"{n} {c['name']}".lower() for w in wanted)]
