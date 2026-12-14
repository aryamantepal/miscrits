"""Send short progress messages to the player's phone or inbox while an agent plays.

    imessage:+15551234567     Messages on this Mac, to a phone number or Apple ID email
    mail:me@example.com       Mail on this Mac, from its default account
    ntfy:some-long-topic      a push through ntfy.sh (or ntfy:https://host/topic)

iMessage and Mail send from this Mac's own accounts. The first send asks for permission
to control Messages or Mail. ntfy's server sees the text, and so does anyone who knows the
topic name: pick a long, unguessable one. A send that fails is reported and dropped, so
it never stops the agent.
"""

import subprocess
import urllib.request
from collections.abc import Callable

from .errors import BridgeError

_IMESSAGE = """on run argv
tell application "Messages"
set svc to 1st account whose service type = iMessage
send (item 1 of argv) to participant (item 2 of argv) of svc
end tell
end run"""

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


def _imessage(address: str, title: str, body: str) -> None:
    _osascript(_IMESSAGE, f"{title}\n{body}", address)


def _mail(address: str, title: str, body: str) -> None:
    _osascript(_MAIL, title, body, address)


def _ntfy(address: str, title: str, body: str) -> None:
    url = address if address.startswith(("https://", "http://")) else f"https://ntfy.sh/{address}"
    title = title.encode("ascii", "replace").decode()  # HTTP headers are not UTF-8
    request = urllib.request.Request(url, data=body.encode(), headers={"Title": title}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            response.read()
    except OSError as exc:
        raise NotifyError(f"ntfy: {exc}") from exc


Sender = Callable[[str, str, str], None]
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

    def send(self, title: str, body: str) -> list[str]:
        """Send to every target; return one error line per target that failed."""
        errors = []
        for kind, address in self.targets:
            try:
                self.senders[kind](address, title, body)
            except Exception as exc:  # a message must never stop or crash the run
                errors.append(f"{kind}: {exc}")
        return errors
