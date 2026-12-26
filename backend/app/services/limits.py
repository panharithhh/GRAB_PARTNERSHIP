"""Daily upload limits for organizers. Owner: FS3."""
from dataclasses import dataclass

from app.services import supabase


@dataclass(frozen=True)
class UploadLimitResult:
    allowed: bool
    reason: str | None  # "wrong_files", "daily_limit", or None
    max_proposals_per_day: int
    max_wrong_files_per_day: int


def get_limit_settings() -> tuple[int, int]:
    """Return (max_proposals_per_day, max_wrong_files_per_day) from settings."""
    rows = (
        supabase.db()
        .table("settings")
        .select("max_proposals_per_day,max_wrong_files_per_day")
        .eq("id", 1)
        .limit(1)
        .execute()
        .data
    )
    row = rows[0]
    return int(row["max_proposals_per_day"]), int(row["max_wrong_files_per_day"])


def check_upload_limit(organizer_id: str) -> UploadLimitResult:
    """Check daily wrong-file and proposal limits using files_today."""
    max_proposals, max_wrong = get_limit_settings()
    counts = supabase.files_today(organizer_id)
    if int(counts.get("wrong", 0)) >= max_wrong:
        return UploadLimitResult(False, "wrong_files", max_proposals, max_wrong)
    if int(counts.get("proposals", 0)) >= max_proposals:
        return UploadLimitResult(False, "daily_limit", max_proposals, max_wrong)
    return UploadLimitResult(True, None, max_proposals, max_wrong)


def wrong_files_limit_reached(organizer_id: str) -> bool:
    """True when today's wrong files have reached settings.max_wrong_files_per_day."""
    _, max_wrong = get_limit_settings()
    counts = supabase.files_today(organizer_id)
    return int(counts.get("wrong", 0)) >= max_wrong


def proposal_over_daily_limit(organizer_id: str) -> tuple[bool, int]:
    """Post-insert check: (is_over_limit, max_proposals_per_day)."""
    max_proposals, _ = get_limit_settings()
    counts = supabase.files_today(organizer_id)
    return int(counts.get("proposals", 0)) > max_proposals, max_proposals
