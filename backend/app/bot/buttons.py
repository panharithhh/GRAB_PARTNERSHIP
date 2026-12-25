"""All Telegram buttons and their callback data. Owner: FS3."""

MENU_HOME = "menu:home"
MENU_SEND = "menu:send"
MENU_MINE = "menu:mine"
MENU_ASK = "menu:ask"
PROPOSAL_UPLOAD = "proposal:upload"

LABEL_SEND = "📄 Send a proposal"
LABEL_MINE = "📋 My proposals"
LABEL_ASK = "💭 Ask a question"
LABEL_UPLOAD_ANOTHER = "📄 Upload another file"
LABEL_BACK_TO_MENU = "↩️ Back to menu"


def menu_keyboard(has_proposals: bool) -> list[list[dict[str, str]]]:
    """Build the main menu inline keyboard."""
    rows: list[list[dict[str, str]]] = [
        [{"text": LABEL_SEND, "callback_data": MENU_SEND}],
    ]
    if has_proposals:
        rows.append([{"text": LABEL_MINE, "callback_data": MENU_MINE}])
    rows.append([{"text": LABEL_ASK, "callback_data": MENU_ASK}])
    return rows


def back_to_menu_keyboard() -> list[list[dict[str, str]]]:
    """Single button returning the organizer to the main menu."""
    return [[{"text": LABEL_BACK_TO_MENU, "callback_data": MENU_HOME}]]


def upload_another_keyboard() -> list[list[dict[str, str]]]:
    """Buttons shown after a failed or rejected PDF upload."""
    return [
        [{"text": LABEL_UPLOAD_ANOTHER, "callback_data": PROPOSAL_UPLOAD}],
        [{"text": LABEL_BACK_TO_MENU, "callback_data": MENU_HOME}],
    ]
