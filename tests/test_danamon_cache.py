import stat
import threading
import time
from unittest.mock import Mock

import pytest
import requests

import danamon as d
from test_danamon import email, message_data, response, router
from test_danamon_attachments import attachment_setup, download, eml


def listing(*messages):
    return response({"messages": [message_data(m) if "body" in m else m for m in messages]})


def detail_routes(*messages):
    return {"/messages/" + m["id"]: response(message_data(m)) for m in messages}


def test_second_run_reuses_cached_messages(tmp_path):
    cache = d.MessageCache(tmp_path / "cache")
    messages = (email(), email("bank_transfer"))
    session = Mock()
    session.get.side_effect = router([listing(*messages)], detail_routes(*messages))
    first = d.fetch_emails(session, "key", "inbox", cache=cache)
    assert (cache.hits, cache.misses) == (0, 2)

    cache = d.MessageCache(tmp_path / "cache")
    session = Mock()
    session.get.side_effect = router([listing(*messages)], {})  # Only the listing is requested.
    assert d.fetch_emails(session, "key", "inbox", cache=cache) == first
    assert session.get.call_count == 1
    assert (cache.hits, cache.misses) == (2, 0)


def test_cache_files_are_private(tmp_path):
    cache = d.MessageCache(tmp_path / "cache")
    session = Mock()
    session.get.side_effect = router([listing(email())], detail_routes(email()))
    d.fetch_emails(session, "key", "inbox", cache=cache)
    assert stat.S_IMODE(cache.directory.stat().st_mode) == 0o700
    files = list(cache.directory.iterdir())
    assert len(files) == 1 and stat.S_IMODE(files[0].stat().st_mode) == 0o600
    assert "sample-email-qris" not in files[0].name  # Names are hashes, not message IDs.


@pytest.mark.parametrize("content", [b"not json", b'{"inbox_id": "other", "message_id": "sample-email-qris"}'])
def test_corrupt_or_mismatched_cache_entry_is_downloaded_again(tmp_path, content):
    cache = d.MessageCache(tmp_path / "cache")
    session = Mock()
    session.get.side_effect = router([listing(email())], detail_routes(email()))
    d.fetch_emails(session, "key", "inbox", cache=cache)
    next(cache.directory.iterdir()).write_bytes(content)
    session = Mock()
    session.get.side_effect = router([listing(email())], detail_routes(email()))
    [message] = d.fetch_emails(session, "key", "inbox", cache=cache)
    assert d.parse_email(message) == d.parse_email(email())
    assert session.get.call_count == 2


def test_unwritable_cache_does_not_fail_import(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("")
    cache = d.MessageCache(blocker / "cache")
    session = Mock()
    session.get.side_effect = router([listing(email())], detail_routes(email()))
    assert len(d.fetch_emails(session, "key", "inbox", cache=cache)) == 1


def test_cached_attachments_skip_metadata_and_download(tmp_path, monkeypatch):
    names = ("qris", "bank_transfer")
    wrapper, metadata = attachment_setup(names)
    routes = {"/attachments/" + item["attachment_id"].replace("/", "%2F"): response(item) for item in metadata}
    session = Mock()
    session.get.side_effect = router([response({"messages": [wrapper]})], routes)
    monkeypatch.setattr(requests, "get", Mock(side_effect=[download(eml(name).as_bytes()) for name in names]))
    cache = d.MessageCache(tmp_path / "cache")
    first = d.fetch_emails(session, "key", "inbox", cache=cache)

    monkeypatch.setattr(requests, "get", Mock(side_effect=AssertionError("downloaded again")))
    session = Mock()
    session.get.side_effect = router([response({"messages": [wrapper]})], {})
    assert d.fetch_emails(session, "key", "inbox", cache=cache) == first
    assert session.get.call_count == 1


def test_default_cache_separates_inboxes(monkeypatch, tmp_path):
    monkeypatch.setenv("DANAMON_CACHE_DIR", str(tmp_path))
    first, second = d.MessageCache.default("a@agentmail.to"), d.MessageCache.default("b@agentmail.to")
    assert first.directory.parent == second.directory.parent == tmp_path / "agentmail"
    assert first.directory != second.directory


def test_messages_are_retrieved_in_parallel_and_keep_listing_order():
    messages = []
    for number in range(8):
        message = email()
        message["id"] = f"message-{number}"
        messages.append(message)
    active = peak = 0
    lock = threading.Lock()
    routes = detail_routes(*messages)
    plain = router([listing(*messages)], routes)

    def slow_get(url, **kwargs):
        nonlocal active, peak
        if url.endswith("/messages"):
            return plain(url, **kwargs)
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return plain(url, **kwargs)

    session = Mock()
    session.get.side_effect = slow_get
    result = d.fetch_emails(session, "key", "inbox")
    assert [m["id"] for m in result] == [m["id"] for m in messages]
    assert peak > 1


def test_no_cache_flag_disables_cache(monkeypatch, capsys):
    monkeypatch.setenv("AGENTMAIL_API_KEY", "key")
    monkeypatch.setenv("AGENTMAIL_INBOX_ID", "inbox")
    fetch = Mock(return_value=[email()])
    monkeypatch.setattr(d, "fetch_emails", fetch)
    assert d.main(["2024-10-01", "--rate", "12636", "--no-cache"]) == 0
    assert fetch.call_args.kwargs["cache"] is None
    assert "Message cache" not in capsys.readouterr().err
