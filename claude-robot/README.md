# Our own Claude robot

A desk robot that Claude lives in: our own program on the PC, and our own firmware for its body. The body today is an
M5Stack StackChan. That is only the hardware.
The rules for changing it are in [CLAUDE.md](CLAUDE.md), the commands in [docs/COMMANDS.md](docs/COMMANDS.md), the parts in
[docs/HARDWARE.md](docs/HARDWARE.md). A few notes in the code point to working notes that are not published.

## Setting up another PC
A Windows PC needs Python 3.11, a signed-in Claude Code, and once, from this folder:

    python -m pip install -r brain/requirements.txt
    python -c "from faster_whisper import WhisperModel; WhisperModel('base.en')"

The second line downloads the speech recognition model. For the TV it also needs the HouseTVs folder; see `brain/tv.py`.

## Talk to it
Plug the robot in by USB, then:

    python brain/brain.py

Say "Claude" and then what you want. For 12 seconds after it speaks, you can answer without the name. "Cloud" at the
start of a sentence also wakes it, because that is how "Claude" is often heard. Say "Hey Claude" while it talks to stop
it. Stroke its head when it is quiet to see the time, the date and any running timer (not yet tried by a real hand). Add `--typed` to type instead. Ctrl+C ends it, and the robot goes to sleep by
itself. If something fails, it reconnects and carries on.

**Without the cable:** start it with `--wifi`, wait for "ready", then pull the cable out. The robot joins Wi-Fi by itself at every start; the cable is needed once,
for the key it asks for. The traffic, sound and photos
included, isn't encrypted, so use it only on a network you trust.

## Its screen
Ask it to show words, a list, a photo or a timer, or to "give me the remote". Tap the screen to close what
it shows; the remote closes with "Close" at the top.

## The TV
Say it your own way: "a bit louder", "put on YouTube", "pause that". "The TV" is the house TV, the 58" Samsung from the
HouseTVs project. It can turn on or off, change volume, mute, play, pause, go back or home, move with the arrows, and open Netflix,
YouTube, Hulu, Disney+, Prime Video, HBO Max, Peacock, Paramount+, Apple TV, Spotify, Tubi or ESPN.

Or name what you want: "put on Stranger Things", "find that video with the squirrels". It looks at the TV with its camera,
presses, and looks again until it sees it. That takes from half a minute to two minutes. It needs to see the whole TV, and
can read titles but not small print. "Go to 45 minutes in" works too: at once on
YouTube, by holding the arrow on Netflix, so about right rather than to the second. It is told never to buy, rent or subscribe.

If the TV shows an Allow question, someone has to answer it with the TV's remote. Then ask again; if it said no, the robot waits ten minutes
before it lets the TV ask again.

Say "the projector" to control that one instead, through an app of our own that is not published.
## The cable box
It changes channels on a Verizon Fios box by Bluetooth, or by infrared from about 2 metres. The box keeps only one Bluetooth remote, so pairing the
robot unpairs the house's own. A third way, through Google Home (`brain/assistant.py`), is written but has not been tried with Google yet.

## Ask it anything

What its body can't do goes to a Claude Code agent on this PC (`brain/laptop.py`), which works in `~/claude-robot` and keeps
what it builds there as skills (`.claude/skills`, one commit each, so `git revert` undoes one). Risky steps wait for a spoken
yes. Mail to the address in `.stackchan/mail.json` (`{"to": "<you>"}`) needs none. Say "Claude, stop" to end a job.

## Drive it from a program
`python brain/tell.py say "Hi Mom"` makes it say exactly that. `ask`, `show`, `list`, `picture`, `timer`, `remote`, `do`,
`skill`, `tv` and `projector` work the same way; see `python brain/tell.py --help`. It goes through the running brain, or opens the
USB port itself when no brain runs. Only programs on this PC can use it.

It uses this PC's Claude Code sign-in, so it needs no API key. Claude itself can only use the robot, those TV buttons and
web search. What it remembers and the skills it writes are in `.stackchan` in your user folder.

`firmware/` is based on [M5Stack's StackChan firmware](https://github.com/m5stack/StackChan) (MIT, see
`firmware/LICENSE`).
