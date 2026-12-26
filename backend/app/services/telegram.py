"""Telegram Bot API helper. Owner: FS3.

Never log or expose the bot URL because it contains the bot token.
"""
import logging
import time
from typing import Any

import httpx

from app.config import settings

# httpx logs full request URLs at INFO level, and Telegram URLs include the bot token.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

API_BASE = "https://api.telegram.org"
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_MESSAGE_LEN = 4096
MAX_ATTEMPTS = 3
MAX_RETRY_WAIT = 5

API_TIMEOUT = httpx.Timeout(connect=5.0, read=15.0, write=15.0, pool=5.0)
DOWNLOAD_TIMEOUT = httpx.Timeout(connect=5.0, read=30.0, write=15.0, pool=5.0)

# Tests can swap this to inspect mock responses without hitting Telegram.
_transport: httpx.BaseTransport | None = None


class TelegramError(Exception):
    """A safe error that never includes the bot token or request URL."""

    def __init__(
        self,
        message: str,
        *,
        error_code: int | None = None,
        retry_after: int | float | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.retry_after = retry_after


class FileTooLargeError(TelegramError):
    """Raised when a Telegram file exceeds the 20 MB limit."""


def _client(timeout: httpx.Timeout) -> httpx.Client:
    return httpx.Client(timeout=timeout, transport=_transport)


def _retry_after_from(body: dict[str, Any]) -> int | float | None:
    params = body.get("parameters")
    if not isinstance(params, dict):
        return None
    value = params.get("retry_after")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return value


def _api_call(method: str, payload: dict[str, Any] | None = None) -> Any:
    token = settings().telegram_bot_token
    url = f"{API_BASE}/bot{token}/{method}"

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with _client(API_TIMEOUT) as client:
                response = client.post(url, json=payload or {})
        except httpx.TimeoutException:
            # Do not retry on timeout: Telegram may already have delivered the message.
            raise TelegramError(f"Telegram {method} timed out; result is unknown") from None
        except httpx.HTTPError:
            raise TelegramError(f"Telegram {method} request failed; result is unknown") from None

        try:
            body = response.json()
        except ValueError:
            body = {}

        if not isinstance(body, dict):
            body = {}

        if response.status_code == 200 and body.get("ok") is True:
            return body.get("result")

        error_code = body.get("error_code")
        if not isinstance(error_code, int):
            error_code = response.status_code

        description = body.get("description")
        if not isinstance(description, str) or not description:
            description = f"Telegram {method} failed"
        # Scrub token defensively in case an upstream message ever echoes it.
        if token:
            description = description.replace(token, "[redacted]")

        retry_after = _retry_after_from(body)
        if error_code == 429:
            if retry_after is None:
                raise TelegramError(description, error_code=429, retry_after=None)
            if retry_after > MAX_RETRY_WAIT or attempt >= MAX_ATTEMPTS:
                raise TelegramError(description, error_code=429, retry_after=retry_after)
            time.sleep(retry_after)
            continue

        if method == "getFile" and "file is too big" in description.lower():
            raise FileTooLargeError(description, error_code=error_code)

        raise TelegramError(description, error_code=error_code, retry_after=retry_after)

    raise TelegramError(f"Telegram {method} failed")


def _extract_message_id(result: Any) -> int:
    if not isinstance(result, dict) or not isinstance(result.get("message_id"), int):
        raise TelegramError("Telegram response did not include message_id")
    return result["message_id"]


def _clip_text(text: str) -> str:
    """Cut messages over Telegram's 4,096-character limit and end with an ellipsis."""
    if len(text) <= MAX_MESSAGE_LEN:
        return text
    return text[: MAX_MESSAGE_LEN - 1] + "…"


def send_message(chat_id: int, text: str) -> int:
    """Send plain text (no parse_mode) and return Telegram's message_id."""
    result = _api_call("sendMessage", {"chat_id": chat_id, "text": _clip_text(text)})
    return _extract_message_id(result)


def send_buttons(chat_id: int, text: str, buttons: list[list[dict[str, str]]]) -> int:
    """Send plain text (no parse_mode) with an inline keyboard and return message_id."""
    result = _api_call(
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": _clip_text(text),
            "reply_markup": {"inline_keyboard": buttons},
        },
    )
    return _extract_message_id(result)


def remove_buttons(chat_id: int, message_id: int) -> None:
    """Remove the inline keyboard from a previously sent message."""
    try:
        _api_call(
            "editMessageReplyMarkup",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "reply_markup": {"inline_keyboard": []},
            },
        )
    except TelegramError as error:
        if error.error_code == 400 and "message is not modified" in str(error).lower():
            return
        raise


def answer_callback(callback_query_id: str, text: str | None = None) -> None:
    """Acknowledge a Telegram button tap."""
    payload: dict[str, Any] = {"callback_query_id": callback_query_id}
    if text is not None:
        payload["text"] = text
    _api_call("answerCallbackQuery", payload)


def set_menu_button() -> None:
    """Show the /menu command button in private chats only (never in the staff group)."""
    _api_call(
        "setMyCommands",
        {
            "commands": [{"command": "menu", "description": "Open the menu"}],
            "scope": {"type": "all_private_chats"},
        },
    )
    _api_call(
        "setChatMenuButton",
        {"menu_button": {"type": "commands"}},
    )


def download_file(file_id: str) -> bytes:
    """Check file size with getFile, then download up to 20 MB."""
    info = _api_call("getFile", {"file_id": file_id})
    if not isinstance(info, dict):
        raise TelegramError("Telegram getFile returned unexpected data")

    file_size = info.get("file_size")
    if isinstance(file_size, int) and file_size > MAX_FILE_BYTES:
        raise FileTooLargeError("File is larger than 20 MB", error_code=400)

    file_path = info.get("file_path")
    if not isinstance(file_path, str) or not file_path:
        raise TelegramError("Telegram getFile did not include file_path")

    token = settings().telegram_bot_token
    url = f"{API_BASE}/file/bot{token}/{file_path}"

    try:
        with _client(DOWNLOAD_TIMEOUT) as client:
            with client.stream("GET", url) as response:
                if response.status_code != 200:
                    raise TelegramError(
                        "Telegram file download failed",
                        error_code=response.status_code,
                    )
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > MAX_FILE_BYTES:
                        raise FileTooLargeError("File is larger than 20 MB", error_code=400)
                    chunks.append(chunk)
                return b"".join(chunks)
    except FileTooLargeError:
        raise
    except httpx.TimeoutException:
        raise TelegramError("Telegram file download timed out; result is unknown") from None
    except httpx.HTTPError:
        raise TelegramError("Telegram file download failed; result is unknown") from None
