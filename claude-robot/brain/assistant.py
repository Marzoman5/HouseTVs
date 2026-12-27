"""Changes the channel of a cable box that is linked in the owner's Google Home, over the internet: no aim and no pairing.

Only this one sentence is ever sent. Google could also open locks or send messages, so nothing else goes through here.
tools/google_signin.py makes google.json in the robot's home. It holds a key to the owner's Google account: never print or copy it.
"""
import json
import os
import re

SCOPE = "https://www.googleapis.com/auth/assistant-sdk-prototype"
BOX = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ]{0,30}")
WAIT = 15  # seconds for Google's answer


class Assistant:
    def __init__(self, home):
        self.path = os.path.join(home, "google.json")

    def ready(self):
        return os.path.exists(self.path)

    def tune(self, channel):
        with open(self.path, encoding="utf-8") as f:
            saved = json.load(f)
        if not BOX.fullmatch(saved["box"]):
            raise ValueError("The cable box's name may only have letters, digits and spaces. Sign in to Google again.")
        return self._send(f"Tune to channel {int(channel)} on {saved['box']}", saved["key"])

    def _send(self, sentence, key):
        try:
            import grpc
            from gassist_text import TextAssistant
            from google.auth.exceptions import RefreshError, TransportError
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
        except ImportError:
            raise ValueError("The library for Google is not installed on the laptop.") from None
        try:
            who = Credentials.from_authorized_user_info(key, [SCOPE])
            who.refresh(Request())  # here, because inside the call a refused sign-in looks like a lost connection
            with TextAssistant(who, deadline_sec=WAIT) as google:
                return google.assist(sentence)[0]
        except TransportError:
            raise ValueError("Google can't be reached.") from None
        except RefreshError:
            raise ValueError("Google no longer accepts the sign-in. The owner has to sign in again on the laptop.") from None
        except grpc.RpcError as e:
            raise ValueError(f"Google did not take it: {e.code().name}.") from None
