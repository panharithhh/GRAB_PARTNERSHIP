"""All Telegram buttons and their callback data. Owner: FS3."""
from typing import Any

MENU_HOME = "menu:home"
MENU_SEND = "menu:send"
MENU_MINE = "menu:mine"
MENU_ASK = "menu:ask"
PROPOSAL_UPLOAD = "proposal:upload"

DRAFT_CONTINUE = "draft:continue"
DRAFT_CONFIRM_PREFIX = "draft:confirm:"
DRAFT_EDIT_PREFIX = "draft:edit:"
EDIT_FIELD_PREFIX = "edit:field:"
EDIT_PKG_PREFIX = "edit:pkg:"

OFFER_ACCEPT_PREFIX = "offer:accept:"
OFFER_COUNTER_PREFIX = "offer:counter:"
OFFER_DECLINE_PREFIX = "offer:decline:"
OFFER_YES_PREFIX = "offer:yes:"
OFFER_KEEP_PREFIX = "offer:keep:"
COUNTER_CONFIRM_PREFIX = "counter:ok:"
COUNTER_EDIT_PREFIX = "counter:edit:"
INFO_ANSWER_PREFIX = "info:answer:"

LABEL_CONTINUE = "▶️ Continue my proposal"
LABEL_SEND = "📄 Send a proposal"
LABEL_MINE = "📋 My proposals"
LABEL_ASK = "💭 Ask a question"
LABEL_UPLOAD_ANOTHER = "📄 Upload another file"
LABEL_BACK_TO_MENU = "↩️ Back to menu"
LABEL_CONFIRM = "✅ Confirm"
LABEL_EDIT = "✏️ Edit"

LABEL_OFFER_ACCEPT = "✅ Accept"
LABEL_OFFER_COUNTER = "💬 Counter"
LABEL_OFFER_DECLINE = "❌ Decline"
LABEL_SUGGEST_CHANGE = "💬 Suggest a change"
LABEL_KEEP_OFFER = "↩️ Keep the offer"
LABEL_YES_DECLINE = "❌ Yes, decline"
LABEL_ANSWER = "✍️ Answer"

EDIT_FIELD_LABELS: tuple[tuple[str, str], ...] = (
    ("name", "Event name"),
    ("event_type", "Event type"),
    ("city", "City"),
    ("event_date", "Date"),
    ("venue", "Venue"),
    ("people", "People"),
)
LABEL_EDIT_SUPPORT = "Support amount"


def menu_keyboard(
    has_proposals: bool,
    *,
    has_open_draft: bool = False,
) -> list[list[dict[str, str]]]:
    """Build the main menu inline keyboard."""
    rows: list[list[dict[str, str]]] = []
    if has_open_draft:
        rows.append([{"text": LABEL_CONTINUE, "callback_data": DRAFT_CONTINUE}])
    rows.append([{"text": LABEL_SEND, "callback_data": MENU_SEND}])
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


def summary_keyboard(draft_id: str) -> list[list[dict[str, str]]]:
    """Confirm and Edit buttons on the proposal summary."""
    return [
        [
            {"text": LABEL_CONFIRM, "callback_data": f"{DRAFT_CONFIRM_PREFIX}{draft_id}"},
            {"text": LABEL_EDIT, "callback_data": f"{DRAFT_EDIT_PREFIX}{draft_id}"},
        ]
    ]


def edit_fields_keyboard(packages: list[dict[str, Any]]) -> list[list[dict[str, str]]]:
    """One button for each editable detail, plus Support amount or each package price."""
    rows: list[list[dict[str, str]]] = [
        [{"text": label, "callback_data": f"{EDIT_FIELD_PREFIX}{key}"}]
        for key, label in EDIT_FIELD_LABELS
    ]
    if packages:
        for index, pkg in enumerate(packages):
            pkg_name = str(pkg.get("name") or f"Package {index + 1}").strip()
            rows.append(
                [
                    {
                        "text": f"{pkg_name} price",
                        "callback_data": f"{EDIT_PKG_PREFIX}{index}",
                    }
                ]
            )
    else:
        rows.append(
            [{"text": LABEL_EDIT_SUPPORT, "callback_data": f"{EDIT_FIELD_PREFIX}support"}]
        )
    return rows


def offer_keyboard(offer_id: str) -> list[list[dict[str, str]]]:
    """Three answer buttons under an offer message (no Back to menu)."""
    return [
        [
            {"text": LABEL_OFFER_ACCEPT, "callback_data": f"{OFFER_ACCEPT_PREFIX}{offer_id}"},
            {"text": LABEL_OFFER_COUNTER, "callback_data": f"{OFFER_COUNTER_PREFIX}{offer_id}"},
            {"text": LABEL_OFFER_DECLINE, "callback_data": f"{OFFER_DECLINE_PREFIX}{offer_id}"},
        ]
    ]


def decline_confirm_keyboard(offer_id: str) -> list[list[dict[str, str]]]:
    """Confirmation buttons shown after tapping Decline on an offer."""
    return [
        [{"text": LABEL_SUGGEST_CHANGE, "callback_data": f"{OFFER_COUNTER_PREFIX}{offer_id}"}],
        [{"text": LABEL_KEEP_OFFER, "callback_data": f"{OFFER_KEEP_PREFIX}{offer_id}"}],
        [{"text": LABEL_YES_DECLINE, "callback_data": f"{OFFER_YES_PREFIX}{offer_id}"}],
    ]


def counter_check_keyboard(offer_id: str) -> list[list[dict[str, str]]]:
    """Buttons on the organizer's counter-offer summary."""
    return [
        [
            {"text": LABEL_CONFIRM, "callback_data": f"{COUNTER_CONFIRM_PREFIX}{offer_id}"},
            {"text": LABEL_EDIT, "callback_data": f"{COUNTER_EDIT_PREFIX}{offer_id}"},
        ],
        [{"text": LABEL_KEEP_OFFER, "callback_data": f"{OFFER_KEEP_PREFIX}{offer_id}"}],
    ]


def answer_keyboard(info_id: int) -> list[list[dict[str, str]]]:
    """Answer button attached to a staff question."""
    return [[{"text": LABEL_ANSWER, "callback_data": f"{INFO_ANSWER_PREFIX}{info_id}"}]]
