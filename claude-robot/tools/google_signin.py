"""Lets the robot change cable channels through the owner's Google Home. Run by the owner, once, on the laptop:

    python tools/google_signin.py CLIENT.json "Fios TV"

CLIENT.json is the "Desktop app" OAuth client from the owner's Google Cloud project; "Fios TV" is the box's name in Google Home.
The browser opens for the sign-in. The key stays in ~/.stackchan/google.json and is never shown.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "brain"))
from assistant import BOX, SCOPE, Assistant  # noqa: E402


def main():
    if len(sys.argv) != 3 or not BOX.fullmatch(sys.argv[2]):
        sys.exit(__doc__)
    from google_auth_oauthlib.flow import InstalledAppFlow
    key = InstalledAppFlow.from_client_secrets_file(sys.argv[1], [SCOPE]).run_local_server(host="127.0.0.1", port=0, prompt="consent")
    path = Assistant(os.path.expanduser("~/.stackchan")).path
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"box": sys.argv[2], "key": json.loads(key.to_json())}, f)
    print("Signed in. Start the robot's program again, and it can use it.")


if __name__ == "__main__":
    main()
