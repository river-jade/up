from unittest.mock import Mock

import pytest

import up


@pytest.mark.parametrize("missing", ["UP_ACCOUNT_ID", "UP_ACCESS_TOKEN"])
def test_missing_settings_stop_before_request(missing, monkeypatch, capsys):
    monkeypatch.setenv("UP_ACCOUNT_ID", "test-account")
    monkeypatch.setenv("UP_ACCESS_TOKEN", "test-token")
    monkeypatch.delenv(missing)
    get = Mock(side_effect=AssertionError("unexpected API request"))
    monkeypatch.setattr(up.requests, "get", get)
    with pytest.raises(SystemExit) as caught:
        up.convert_json_to_csv("2026-10-01T00:00:00+10:00")
    assert caught.value.code == 1
    output = capsys.readouterr()
    assert missing in output.err
    assert output.out == ""
    get.assert_not_called()


def test_up_uses_configured_account_and_token(monkeypatch, capsys):
    monkeypatch.setenv("UP_ACCOUNT_ID", "test-account")
    monkeypatch.setenv("UP_ACCESS_TOKEN", "test-token")
    response = Mock(status_code=200)
    response.json.return_value = {"data": [], "links": {"next": None}}
    get = Mock(return_value=response)
    monkeypatch.setattr(up.requests, "get", get)
    since = "2026-10-01T00:00:00+10:00"
    up.convert_json_to_csv(since)
    get.assert_called_once_with(
        "https://api.up.com.au/api/v1/accounts/test-account/transactions",
        headers={"Authorization": "Bearer test-token", "Accept": "application/json"},
        params={"filter[since]": since, "page[size]": 100},
    )
    assert capsys.readouterr().out == ""


def transaction(created_at, payee, value):
    return {
        "attributes": {
            "createdAt": created_at,
            "description": payee,
            "message": None,
            "amount": {"currencyCode": "AUD", "value": value},
            "foreignAmount": None,
            "roundUp": None,
            "settledAt": None,
        }
    }


@pytest.fixture
def api(monkeypatch):
    """Mock one page of two transactions (the API returns newest first)."""
    monkeypatch.setenv("UP_ACCOUNT_ID", "test-account")
    monkeypatch.setenv("UP_ACCESS_TOKEN", "test-token")
    response = Mock(status_code=200)
    response.json.return_value = {
        "data": [
            transaction("2026-10-02T09:00:00+10:00", "Example Cafe", "-4.50"),
            transaction("2026-10-01T08:00:00+10:00", "Example Shop", "-12.00"),
        ],
        "links": {"next": None},
    }
    monkeypatch.setattr(up.requests, "get", Mock(return_value=response))
    return response


@pytest.fixture
def clipboard(monkeypatch):
    copy = Mock()
    monkeypatch.setattr(up, "copy_to_clipboard", copy)
    return copy


EXPECTED_TSV = (
    "2026-10-01T08:00:00+10:00\tExample Shop\t\tAUD\t-12.00\t-12.00\t\r\n"
    "2026-10-02T09:00:00+10:00\tExample Cafe\t\tAUD\t-4.50\t-4.50\t\r\n"
)


def test_default_prints_tsv_oldest_first(api, clipboard, capsys):
    assert up.main(["2026-10-01"]) == 0
    assert capsys.readouterr().out == EXPECTED_TSV
    clipboard.assert_not_called()


def test_copy_puts_tsv_on_clipboard_not_stdout(api, clipboard, capsys):
    assert up.main(["2026-10-01", "--copy"]) == 0
    clipboard.assert_called_once_with(EXPECTED_TSV)
    output = capsys.readouterr()
    assert output.out == ""
    assert "Copied 2 rows" in output.err


def test_copy_with_no_transactions_leaves_clipboard_unchanged(api, clipboard, capsys):
    api.json.return_value = {"data": [], "links": {"next": None}}
    assert up.main(["2026-10-01", "--copy"]) == 0
    clipboard.assert_not_called()
    assert "Clipboard unchanged" in capsys.readouterr().err


def test_api_failure_exits_without_output_or_copy(api, clipboard, capsys):
    api.status_code = 401
    api.text = "unauthorized"
    with pytest.raises(SystemExit) as caught:
        up.main(["2026-10-01", "--copy"])
    assert caught.value.code == 1
    clipboard.assert_not_called()
    output = capsys.readouterr()
    assert output.out == ""
    assert "HTTP 401" in output.err


def test_clipboard_failure_is_reported(api, monkeypatch, capsys):
    monkeypatch.setattr(up.subprocess, "run", Mock(side_effect=OSError("no pbcopy")))
    assert up.main(["2026-10-01", "--copy"]) == 1
    assert "pbcopy failed" in capsys.readouterr().err


def test_invalid_date_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as caught:
        up.main(["01/10/2026"])
    assert caught.value.code == 2
    assert "expected YYYY-MM-DD" in capsys.readouterr().err
