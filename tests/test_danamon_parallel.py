import threading
import time
from unittest.mock import Mock

import pytest
import requests

import danamon as d
from test_danamon import email, message_data, page, response, router


def numbered(count):
    messages = []
    for number in range(count):
        message = email()
        message["id"] = f"message-{number}"
        messages.append(message)
    return messages


def test_messages_are_retrieved_in_parallel_and_keep_listing_order():
    messages = numbered(8)
    active = peak = 0
    lock = threading.Lock()
    plain = router([page(messages)], {"/messages/" + m["id"]: response(message_data(m)) for m in messages})

    def slow_get(url, **kwargs):
        nonlocal active, peak
        if not url.endswith("/messages"):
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


def test_any_parallel_failure_stops_the_whole_batch():
    messages = numbered(8)
    routes = {"/messages/" + m["id"]: response(message_data(m)) for m in messages}
    routes["/messages/message-5"] = requests.Timeout()
    session = Mock()
    session.get.side_effect = router([page(messages)], routes)
    with pytest.raises(d.ImportProblem):
        d.fetch_emails(session, "key", "inbox")
