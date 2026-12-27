"""Hearing and speaking. Both run on this PC; no sound is sent anywhere or saved."""
import base64
import os
import re
import subprocess
import tempfile
import wave

import numpy as np

RATE = 24000


class Voice:
    """Text to 24 kHz sound with the voices built into Windows."""

    SCRIPT = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice($env:STACKCHAN_VOICE)
$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(24000, 'Sixteen', 'Mono')
while ($null -ne ($line = [Console]::In.ReadLine())) {
  $s.SetOutputToWaveFile($env:STACKCHAN_WAV, $f)
  $s.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line)))
  $s.SetOutputToNull()
  [Console]::Out.WriteLine('ok')
}
"""

    def __init__(self, voice="Microsoft Zira Desktop"):
        fd, self._wav = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        code = base64.b64encode(self.SCRIPT.encode("utf-16-le")).decode()
        self._p = subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", code],
            env=os.environ | {"STACKCHAN_VOICE": voice, "STACKCHAN_WAV": self._wav}, text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def make(self, text):
        self._p.stdin.write(base64.b64encode(text.encode()).decode() + "\n")
        self._p.stdin.flush()
        if self._p.stdout.readline().strip() != "ok":
            raise RuntimeError("the Windows voice stopped")
        with wave.open(self._wav) as w:
            return w.readframes(w.getnframes())

    def alive(self):
        return self._p.poll() is None

    def close(self):
        try:
            self._p.stdin.close()
        except OSError:
            pass
        self._p.wait(5)
        os.unlink(self._wav)


# Whisper leans towards what it has just "heard". With a TV voice nearly as loud as the person, these words find the name in 29 of 32
# clips, where a description of the robot found 8; both woke for nothing in 1 of 74 (C:/esp/live/false.py, computer voices, 2026-12-26).
# Now and then it repeats them out of nothing, so they are things nobody asks, and text() drops them. Never put a real request here.
PROMPT = "Hey Claude, water the purple tulips. Hey Claude, polish the trombone. Hey Claude, where do walruses sleep?"
PLAIN = "Claude, the desk robot, is being spoken to. People ask for Netflix, YouTube, Airbnb and photos."  # without the card
# How sure the model must be of its name. In 3 minutes of talk without a call: never above 0.000. With one: 12 of 12 above 0.01 when 5 dB
# louder than a TV voice, 11 of 12 when 10 dB louder than three people talking, 7 of 12 when 5 dB louder than them.
SURE = 0.01
ECHO = re.compile(r"(hey,? claude\W*)?[^.!?]*\b(tulips?|trombones?|walrus(es)?)\b[^.!?]*[.!?]*\s*", re.I)


def on_graphics_card(model):
    """The better model on an NVIDIA card. Needs: pip install nvidia-cublas-cu12 nvidia-cudnn-cu12"""
    import ctypes
    import glob
    import importlib.util
    folders = [os.path.join(place, name, "bin") for place in importlib.util.find_spec("nvidia").submodule_search_locations
               for name in ("cuda_nvrtc", "cublas", "cudnn")]
    for folder in filter(os.path.isdir, folders):
        os.add_dll_directory(folder)
    for folder in folders:  # by full path: Python from the Microsoft Store doesn't look in PATH; cublas needs cublasLt first
        for file in sorted(glob.glob(os.path.join(folder, "*.dll")), key=lambda f: "Lt" not in f):
            if not re.search(r"\.alt\.dll$|nvblas", file):
                ctypes.WinDLL(file)
    ready = model("small.en", device="cuda", compute_type="float16", local_files_only=True)
    list(ready.transcribe(np.zeros(16000, np.float32), language="en")[0])  # a missing file only shows when it is used
    return ready


class OwnVoice:
    """Takes what the robot's speaker plays out of what its microphone hears. The robot sends both, sampled together: the speaker's
    signal is wired back into the microphone chip. An adaptive filter learns how the one sounds in the other, and keeps learning."""

    SIZE, BLOCKS = 480, 10  # 20 ms, and how many of them an echo in the case and the room may last

    def __init__(self):
        n = self.SIZE + 1
        self._weight, self._past = np.zeros((self.BLOCKS, n), complex), np.zeros((self.BLOCKS, n), complex)
        self._last, self._power, self._quiet = np.zeros(self.SIZE), np.zeros(n), self.BLOCKS + 1
        self._zero = 0.0

    def remove(self, heard, played):
        """Both 16 bit, a whole number of blocks."""
        size, out = self.SIZE, heard.astype(float)
        for i in range(0, len(heard), size):
            new = played[i:i + size].astype(float)
            silent = np.ptp(new) < 80
            if silent:
                self._zero = new.mean()  # the chip's own offset
            self._quiet = self._quiet + 1 if silent else 0
            new -= self._zero
            self._past = np.roll(self._past, 1, 0)
            self._past[0] = np.fft.rfft(np.r_[self._last, new])
            self._last = new
            if self._quiet > self.BLOCKS:
                continue  # it is silent, and so is its echo
            out[i:i + size] -= np.fft.irfft((self._weight * self._past).sum(0))[size:]
            now = (np.abs(self._past) ** 2).sum(0)
            self._power = np.maximum(0.9 * self._power + 0.1 * now, now)
            left = np.fft.rfft(np.r_[np.zeros(size), out[i:i + size] - out[i:i + size].mean()])
            step = np.fft.irfft(0.5 * np.conj(self._past) * left / (self._power + 1e6), axis=1)
            step[:, size:] = 0
            self._weight += np.fft.rfft(step, axis=1)
        return np.clip(out, -32768, 32767).astype(np.int16)


class Ears:
    """Cuts the microphone stream into utterances, and turns each into text."""

    _talking = False
    CHECK, STOP, MAX = 0.24, 0.7, 15.0  # seconds: between checks, silence that ends an utterance, longest

    def __init__(self):
        """Measured on the robot's own microphone in a living room (12-26): small.en heard the name in 6 of 6 requests, base.en in 4.
        base.en is quick enough to listen along while somebody is still speaking."""
        from faster_whisper import WhisperModel, vad
        self.fast = True  # quick enough to follow a sentence word by word
        try:
            self._quick = self._model = on_graphics_card(WhisperModel)
        except Exception as e:  # no NVIDIA card or files: slower, but it works
            print(f"hearing runs on the processor ({type(e).__name__}: {str(e)[:120]})", flush=True)
            self.fast = False
            self._quick, self._model = (WhisperModel(m, device="cpu", compute_type="int8", cpu_threads=8, local_files_only=True)
                                        for m in ("base.en", "small.en"))
        self._find = lambda x: vad.get_speech_timestamps(
            x, vad.VadOptions(min_speech_duration_ms=200, min_silence_duration_ms=100, speech_pad_ms=0))
        self._own = OwnVoice()
        self.reset()

    def reset(self):
        self._sound, self._new = np.zeros(0, np.int16), 0
        self._peeked, self._longest = 0, self.MAX

    def peek(self):
        """The last moments of someone still talking, once or twice a second; else None. For noticing the name at once."""
        if len(self._sound) - self._peeked < (0.5 if self.fast else 0.8) * RATE or not self._talking:
            return None
        self._peeked = len(self._sound)
        return self._sound[-int(2.5 * RATE):]

    def so_far(self):
        """All of what is being said, every 0.4 s; else None."""
        if not self.fast or len(self._sound) - self._peeked < 0.4 * RATE:
            return None
        self._peeked = len(self._sound)
        return self._sound

    def start_here(self):
        """The name just fell: forget what others said before it, and don't wait long for a noisy room to fall silent."""
        self._sound, self._longest = self._sound[-int(2.5 * RATE):], 7.0
        self._peeked = len(self._sound)

    def feed(self, pcm):
        """Give it 16-bit sound, microphone and speaker by turns. Returns a finished utterance, or None."""
        both = np.frombuffer(pcm, np.int16).reshape(-1, 2)
        self._sound = np.concatenate([self._sound, self._own.remove(both[:, 0], both[:, 1])])
        self._new += len(both)
        if self._new < self.CHECK * RATE:
            return None
        self._new = 0
        x = self._prepare(self._sound)
        speech = self._find(x)
        self._talking = bool(speech)
        if not speech:
            self._peeked = 0
            self._sound = self._sound[-RATE:]  # keep the last second, for a word that is just starting
            return None
        if (len(x) - speech[-1]["end"]) / 16000 < self.STOP and len(x) / 16000 < self._longest:
            return None
        utterance, cut = self._sound, len(x) / 16000 >= self._longest
        self.reset()
        if cut:  # by length, not by silence: its name may be right on the cut
            self._sound = utterance[-int(1.5 * RATE):]
            self._peeked = len(self._sound)
        return utterance

    @staticmethod
    def _prepare(sound):
        """24 kHz to 16 kHz, without hum, and louder when it is quiet."""
        n = np.arange(-60, 61)
        window = np.hamming(121)
        low, high = np.sinc(n * 0.6) * window, np.sinc(n * 2 * 120 / RATE) * window
        taps = low / low.sum()
        taps = taps - high / high.sum()  # passes about 120 Hz to 7.2 kHz
        x = np.convolve(sound.astype(np.float32) / 32768, taps, "same")
        x = np.interp(np.arange(0, len(x) - 1, 1.5), np.arange(len(x)), x)
        return (x * min(350, 0.4 / max(1e-6, float(np.abs(x).max())))).astype(np.float32)

    def text(self, sound, quick=False):
        parts, _ = (self._quick if quick else self._model).transcribe(self._prepare(sound), language="en", beam_size=1 if quick and not self.fast else 5, vad_filter=True,
                                          vad_parameters={"threshold": 0.3, "speech_pad_ms": 500},  # keep a quiet last word
                                          condition_on_previous_text=False,
                                          initial_prompt=PROMPT if self.fast else PLAIN)
        return ECHO.sub("", " ".join(p.text.strip() for p in parts if p.no_speech_prob < 0.6)).strip()

    def sure(self, sound):
        """Was its name really said, or did the priming words make it up out of other people's talk?"""
        if not self.fast:
            return True
        parts, _ = self._model.transcribe(self._prepare(sound), language="en", beam_size=5, vad_filter=True, word_timestamps=True,
                                          vad_parameters={"threshold": 0.3, "speech_pad_ms": 500},
                                          condition_on_previous_text=False, initial_prompt=PROMPT)
        return any("claud" in w.word.lower() and w.probability >= SURE for p in parts for w in p.words or [])

    def repair(self):
        """After an error, for example when the graphics card was taken away while the laptop slept."""
        self.__init__()
