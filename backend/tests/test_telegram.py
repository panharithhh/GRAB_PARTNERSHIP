import json
import logging

import httpx
import pytest

from app.config import settings
from app.services import telegram

FAKE_TOKEN = "999999:FAKE_SECRET_TOKEN_FOR_TEST"


@pytest.fixture(autouse=True)
def reset_telegram(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", FAKE_TOKEN)
    settings.cache_clear()
    yield
    telegram._transport = None
    settings.cache_clear()


def _json_response(status_code: int, payload: dict) -> httpx.Response:
    return httpx.Response(status_code, json=payload)


def test_send_message_returns_id_and_uses_plain_text():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return _json_response(200, {"ok": True, "result": {"message_id": 42}})

    telegram._transport = httpx.MockTransport(handler)
    message_id = telegram.send_message(12345, "Event <Food_Fair> *2026*")

    assert message_id == 42
    assert seen["path"].endswith("/sendMessage")
    assert seen["body"] == {"chat_id": 12345, "text": "Event <Food_Fair> *2026*"}
    assert "parse_mode" not in seen["body"]


def test_send_buttons_returns_id_and_uses_plain_text():
    seen = {}
    buttons = [[{"text": "Accept", "callback_data": "accept:1"}]]

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return _json_response(200, {"ok": True, "result": {"message_id": 77}})

    telegram._transport = httpx.MockTransport(handler)
    message_id = telegram.send_buttons(12345, "Choose <one_option>", buttons)

    assert message_id == 77
    assert seen["body"]["reply_markup"] == {"inline_keyboard": buttons}
    assert "parse_mode" not in seen["body"]


def test_token_never_appears_in_info_logs(caplog):
    caplog.set_level(logging.INFO)
    telegram._transport = httpx.MockTransport(
        lambda request: _json_response(200, {"ok": True, "result": {"message_id": 10}})
    )

    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING

    message_id = telegram.send_message(12345, "Hello")

    assert message_id == 10
    assert FAKE_TOKEN not in caplog.text


def test_remove_buttons_sends_empty_keyboard():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return _json_response(200, {"ok": True, "result": {"message_id": 77}})

    telegram._transport = httpx.MockTransport(handler)
    telegram.remove_buttons(12345, 77)

    assert seen["path"].endswith("/editMessageReplyMarkup")
    assert seen["body"] == {
        "chat_id": 12345,
        "message_id": 77,
        "reply_markup": {"inline_keyboard": []},
    }


def test_remove_buttons_ignores_message_not_modified():
    telegram._transport = httpx.MockTransport(
        lambda request: _json_response(
            400,
            {"ok": False, "error_code": 400, "description": "Bad Request: message is not modified"},
        )
    )
    telegram.remove_buttons(12345, 77)


def test_answer_callback_sends_id_and_optional_text():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return _json_response(200, {"ok": True, "result": True})

    telegram._transport = httpx.MockTransport(handler)
    telegram.answer_callback("cb-1", text="Got it")

    assert seen["path"].endswith("/answerCallbackQuery")
    assert seen["body"] == {"callback_query_id": "cb-1", "text": "Got it"}


def test_429_short_wait_retries_after_exact_delay(monkeypatch):
    sleeps = []
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls < 3:
            return _json_response(
                429,
                {
                    "ok": False,
                    "error_code": 429,
                    "description": "Too Many Requests: retry after 2",
                    "parameters": {"retry_after": 2},
                },
            )
        return _json_response(200, {"ok": True, "result": {"message_id": 99}})

    monkeypatch.setattr(telegram.time, "sleep", sleeps.append)
    telegram._transport = httpx.MockTransport(handler)

    assert telegram.send_message(12345, "Hi") == 99
    assert calls == 3
    assert sleeps == [2, 2]


def test_429_short_wait_stops_after_three_tries(monkeypatch):
    sleeps = []
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return _json_response(
            429,
            {
                "ok": False,
                "error_code": 429,
                "description": "Too Many Requests: retry after 3",
                "parameters": {"retry_after": 3},
            },
        )

    monkeypatch.setattr(telegram.time, "sleep", sleeps.append)
    telegram._transport = httpx.MockTransport(handler)

    with pytest.raises(telegram.TelegramError) as exc_info:
        telegram.send_message(12345, "Hi")

    assert calls == 3
    assert sleeps == [3, 3]
    assert exc_info.value.error_code == 429
    assert exc_info.value.retry_after == 3
    assert FAKE_TOKEN not in str(exc_info.value)


def test_429_wait_over_five_seconds_raises_without_sleeping(monkeypatch):
    sleeps = []
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return _json_response(
            429,
            {
                "ok": False,
                "error_code": 429,
                "description": "Too Many Requests: retry after 12",
                "parameters": {"retry_after": 12},
            },
        )

    monkeypatch.setattr(telegram.time, "sleep", sleeps.append)
    telegram._transport = httpx.MockTransport(handler)

    with pytest.raises(telegram.TelegramError) as exc_info:
        telegram.send_message(12345, "Hi")

    assert calls == 1
    assert sleeps == []
    assert exc_info.value.error_code == 429
    assert exc_info.value.retry_after == 12


def test_timeout_does_not_retry_and_hides_token():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout(f"timed out calling {request.url}", request=request)

    telegram._transport = httpx.MockTransport(handler)

    with pytest.raises(telegram.TelegramError) as exc_info:
        telegram.send_message(12345, "Hi")

    assert calls == 1
    assert "unknown" in str(exc_info.value).lower()
    assert FAKE_TOKEN not in str(exc_info.value)
    assert exc_info.value.__cause__ is None


def test_403_keeps_error_code_and_scrubs_token():
    telegram._transport = httpx.MockTransport(
        lambda request: _json_response(
            403,
            {
                "ok": False,
                "error_code": 403,
                "description": f"Forbidden: bot was blocked by the user {FAKE_TOKEN}",
            },
        )
    )

    with pytest.raises(telegram.TelegramError) as exc_info:
        telegram.send_message(12345, "Hi")

    assert exc_info.value.error_code == 403
    assert exc_info.value.retry_after is None
    assert FAKE_TOKEN not in str(exc_info.value)


def test_download_file_success():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getFile"):
            return _json_response(
                200,
                {
                    "ok": True,
                    "result": {"file_path": "documents/file_1.pdf", "file_size": 9},
                },
            )
        assert request.url.path.endswith("/documents/file_1.pdf")
        return httpx.Response(200, content=b"%PDF-test")

    telegram._transport = httpx.MockTransport(handler)
    assert telegram.download_file("file-id-1") == b"%PDF-test"


def test_download_file_rejects_oversize_before_downloading():
    download_called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal download_called
        if request.url.path.endswith("/getFile"):
            return _json_response(
                200,
                {
                    "ok": True,
                    "result": {
                        "file_path": "documents/big.pdf",
                        "file_size": telegram.MAX_FILE_BYTES + 1,
                    },
                },
            )
        download_called = True
        return httpx.Response(200, content=b"should not download")

    telegram._transport = httpx.MockTransport(handler)

    with pytest.raises(telegram.FileTooLargeError):
        telegram.download_file("big-file")

    assert download_called is False


def test_download_file_raises_file_too_large_when_get_file_says_so():
    telegram._transport = httpx.MockTransport(
        lambda request: _json_response(
            400,
            {"ok": False, "error_code": 400, "description": "Bad Request: file is too big"},
        )
    )

    with pytest.raises(telegram.FileTooLargeError) as exc_info:
        telegram.download_file("too-big-for-telegram")

    assert exc_info.value.error_code == 400


def test_download_file_enforces_streaming_cap_when_size_missing():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getFile"):
            return _json_response(
                200,
                {"ok": True, "result": {"file_path": "documents/stream.pdf"}},
            )
        return httpx.Response(200, content=b"x" * (telegram.MAX_FILE_BYTES + 1))

    telegram._transport = httpx.MockTransport(handler)

    with pytest.raises(telegram.FileTooLargeError):
        telegram.download_file("stream-big")
