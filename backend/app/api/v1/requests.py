"""Staff: the request list, one request, and decisions. See docs/API.md. Owner: FS1"""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.models.requests import ApproveCounterIn, ApproveIn, AskIn, DeclineIn, OfferIn
from app.security import Staff, current_staff
from app.services import supabase, views

router = APIRouter(prefix="/requests", tags=["requests"])


def _run(fn, *args):
    try:
        return fn(*args)
    except supabase.RuleError as err:
        code = str(err)
        raise HTTPException(404 if code == "not_found" else 409, code) from err


@router.get("")
def request_list(status: str | None = None, q: str = "", sort: str = "newest", _: Staff = Depends(current_staff)) -> dict:
    return views.request_list(status, q.strip(), sort)


@router.get("/{request_id}")
def request_detail(request_id: UUID, _: Staff = Depends(current_staff)) -> dict:
    found = views.request_detail(str(request_id))
    if not found:
        raise HTTPException(404, "not_found")
    return found


@router.post("/{request_id}/approve")
def approve(request_id: UUID, body: ApproveIn, staff: Staff = Depends(current_staff)) -> dict:
    return {"amount": _run(supabase.approve, str(request_id), staff.user_id, body.package_id)}


@router.post("/{request_id}/approve-counter")
def approve_counter(request_id: UUID, body: ApproveCounterIn, staff: Staff = Depends(current_staff)) -> dict:
    return {"amount": _run(supabase.approve_counter, str(request_id), staff.user_id, str(body.offer_id))}


@router.post("/{request_id}/offers")
def counter_offer(request_id: UUID, body: OfferIn, staff: Staff = Depends(current_staff)) -> dict:
    if body.amount == 0 and not body.includes:
        raise HTTPException(422, "Write what is included.")
    return {"offer_id": _run(supabase.send_offer, str(request_id), staff.user_id, body.amount, body.includes)}


@router.post("/{request_id}/offers/keep")
def keep_offer(request_id: UUID, staff: Staff = Depends(current_staff)) -> dict:
    return {"offer_id": _run(supabase.send_offer, str(request_id), staff.user_id, None, None, True)}


@router.post("/{request_id}/ask")
def ask(request_id: UUID, body: AskIn, staff: Staff = Depends(current_staff)) -> dict:
    return {"info_id": _run(supabase.ask_info, str(request_id), staff.user_id, body.question)}


@router.post("/{request_id}/decline")
def decline(request_id: UUID, body: DeclineIn, staff: Staff = Depends(current_staff)) -> dict:
    _run(supabase.decline, str(request_id), staff.user_id, body.reason)
    return {"ok": True}
