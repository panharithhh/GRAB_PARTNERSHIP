"""Who is calling? Used by every portal endpoint. See docs/SECURITY.md."""
import hmac
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException

from app.services import supabase


@dataclass(frozen=True)
class Staff:
    user_id: str
    name: str
    role: str


def current_staff(authorization: str = Header(default="")) -> Staff:
    kind, _, token = authorization.partition(" ")
    user_id = supabase.user_id_from_token(token) if kind.lower() == "bearer" and token else None
    if not user_id:
        raise HTTPException(401, "Please sign in.")
    row = supabase.get_staff(user_id)
    if not row or row["disabled_at"]:
        raise HTTPException(403, "This account has no access. Ask an admin.")
    return Staff(row["user_id"], row["display_name"], row["role"])


def admin_only(staff: Staff = Depends(current_staff)) -> Staff:
    if staff.role != "admin":
        raise HTTPException(403, "Only an admin can do this.")
    return staff


def same_secret(given: str, expected: str) -> bool:
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())
