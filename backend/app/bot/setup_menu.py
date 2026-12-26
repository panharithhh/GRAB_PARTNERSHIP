"""Turn on Telegram's Menu button in private chats. Run once with:

    cd backend && .venv/bin/python -m app.bot.setup_menu
"""
import sys

from app.services import telegram
from app.services.telegram import TelegramError


def main() -> int:
    try:
        telegram.set_menu_button()
    except TelegramError as error:
        print(f"Could not turn on menu button: {error}")
        return 1
    except Exception as error:
        print(f"Could not turn on menu button ({type(error).__name__})")
        return 1
    print("Menu button is on")
    return 0


if __name__ == "__main__":
    sys.exit(main())
