import pytest

from screenbridge.notify import Notifier, NotifyError, _ntfy, parse


def test_targets_are_checked_before_anything_is_sent():
    assert parse("imessage:+15551234567") == ("imessage", "+15551234567")
    assert parse("ntfy:my-topic") == ("ntfy", "my-topic")
    for bad in ["sms:123", "imessage:", "nothing"]:
        with pytest.raises(NotifyError):
            Notifier([bad])


def test_a_failed_send_is_reported_and_the_rest_still_go():
    sent = []

    def broken(address, title, body, image):
        raise NotifyError("Messages is not signed in")

    def missing(address, title, body, image):
        raise FileNotFoundError("osascript")

    notifier = Notifier(["imessage:+1555", "mail:a@b.c", "ntfy:topic"],
                        senders={"imessage": broken, "mail": missing, "ntfy": lambda *a: sent.append(a)})  # fmt: skip
    errors = notifier.send("Miscrits bot stopped", "done: 3 battles")
    assert errors == ["imessage: Messages is not signed in", "mail: osascript"]
    assert sent == [("topic", "Miscrits bot stopped", "done: 3 battles", None)]


def test_ntfy_posts_the_body_with_the_title_header(monkeypatch, tmp_path):
    seen = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"{}"

    def urlopen(request, timeout):
        seen.update(url=request.full_url, data=request.data, method=request.get_method(),
                    title=request.get_header("Title"), message=request.get_header("Message"))  # fmt: skip
        return Response()

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    _ntfy("my-topic", "New miscrit: Nessy \u2605", "rating B")
    assert seen == {"url": "https://ntfy.sh/my-topic", "data": b"rating B", "method": "POST",
                    "title": "New miscrit: Nessy ?", "message": None}  # fmt: skip
    picture = tmp_path / "card.jpg"
    picture.write_bytes(b"jpeg")
    _ntfy("my-topic", "New miscrit", "7 battles,\n7 won", picture)
    assert seen["method"] == "PUT" and seen["data"] == b"jpeg" and seen["message"] == "7 battles, 7 won"
