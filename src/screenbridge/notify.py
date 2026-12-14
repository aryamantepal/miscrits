"""Send short progress messages to the player's phone or inbox while an agent plays.

    imessage:+15551234567     Messages on this Mac, to a phone number or Apple ID email
    mail:me@example.com       Mail on this Mac, from its default account (text only)
    ntfy:some-long-topic      a push through ntfy.sh (or ntfy:https://host/topic)

iMessage and ntfy can carry a picture too, such as a newly captured miscrit's card.

iMessage and Mail send from this Mac's own accounts. The first send asks for permission
to control Messages or Mail. ntfy's server sees the text, and so does anyone who knows the
topic name: pick a long, unguessable one. A send that fails is reported and dropped, so
it never stops the agent.
"""

import shutil
import subprocess
import urllib.request
from collections.abc import Callable
from pathlib import Path

from .errors import BridgeError

_IMESSAGE = """on run argv
tell application "Messages"
set svc to 1st account whose service type = iMessage
send (item 1 of argv) to participant (item 2 of argv) of svc
end tell
end run"""

_IMESSAGE_FILE = """on run argv
tell application "Messages"
set svc to 1st account whose service type = iMessage
send (POSIX file (item 1 of argv)) to participant (item 2 of argv) of svc
end tell
end run"""

# Messages often fails to send files from outside ~/Pictures, so pictures are copied here.
PICTURES = Path.home() / "Pictures" / "screenbridge"

_MAIL = """on run argv
tell application "Mail"
set m to make new outgoing message with properties {subject:(item 1 of argv), content:(item 2 of argv), visible:false}
tell m to make new to recipient at end of to recipients with properties {address:(item 3 of argv)}
send m
end tell
end run"""

KINDS = ("imessage", "mail", "ntfy")


class NotifyError(BridgeError):
    pass


def _osascript(script: str, *args: str) -> None:
    lines = [part for line in script.splitlines() for part in ("-e", line)]
    try:
        done = subprocess.run(["osascript", *lines, *args], capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise NotifyError("osascript took over 30 s") from exc
    if done.returncode != 0:
        raise NotifyError(done.stderr.strip() or f"osascript exited {done.returncode}")


def _imessage(address: str, title: str, body: str, image: Path | None = None) -> None:
    _osascript(_IMESSAGE, f"{title}\n{body}", address)
    if image:
        PICTURES.mkdir(parents=True, exist_ok=True)
        copy = PICTURES / image.name
        shutil.copyfile(image, copy)
        _osascript(_IMESSAGE_FILE, str(copy), address)


def _mail(address: str, title: str, body: str, image: Path | None = None) -> None:
    _osascript(_MAIL, title, body, address)


def _header(text: str) -> str:
    return " ".join(text.split()).encode("ascii", "replace").decode()  # headers: one ASCII line


def _ntfy(address: str, title: str, body: str, image: Path | None = None) -> None:
    url = address if address.startswith(("https://", "http://")) else f"https://ntfy.sh/{address}"
    if image:  # an attachment: the file is the body, the text goes in a header
        headers = {"Title": _header(title), "Message": _header(body), "Filename": image.name}
        request = urllib.request.Request(url, data=image.read_bytes(), headers=headers, method="PUT")
    else:
        request = urllib.request.Request(url, data=body.encode(), headers={"Title": _header(title)}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            response.read()
    except OSError as exc:
        raise NotifyError(f"ntfy: {exc}") from exc


Sender = Callable[[str, str, str, Path | None], None]
SENDERS: dict[str, Sender] = {"imessage": _imessage, "mail": _mail, "ntfy": _ntfy}


def parse(target: str) -> tuple[str, str]:
    kind, _, address = target.partition(":")
    if kind not in KINDS or not address.strip():
        raise NotifyError(f"--notify {target!r}: use imessage:<phone or Apple ID>, mail:<address> or ntfy:<topic>")
    return kind, address.strip()


class Notifier:
    def __init__(self, targets: list[str], senders: dict[str, Sender] | None = None):
        self.targets = [parse(t) for t in targets]  # bad targets fail before the run starts
        self.senders = senders or SENDERS

    def send(self, title: str, body: str, image: Path | None = None) -> list[str]:
        """Send to every target; return one error line per target that failed."""
        errors = []
        for kind, address in self.targets:
            try:
                self.senders[kind](address, title, body, image)
            except Exception as exc:  # a message must never stop or crash the run
                errors.append(f"{kind}: {exc}")
        return errors
