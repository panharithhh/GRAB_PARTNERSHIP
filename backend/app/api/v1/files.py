"""Staff: the proposal PDF, after the sign-in check. No public link. Owner: FS1"""
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response

from app.security import Staff, current_staff
from app.services import storage, supabase

router = APIRouter(prefix="/requests", tags=["requests"])


@router.get("/{request_id}/file")
def proposal_pdf(request_id: UUID, _: Staff = Depends(current_staff)) -> Response:
    request = supabase.get_request(str(request_id))
    file = supabase.get_file(request["file_id"]) if request else None
    if not file:
        raise HTTPException(404, "not_found")
    try:
        data = storage.read_pdf(file["r2_key"])
    except storage.StorageError as error:
        raise HTTPException(502, "Can’t open the file right now.") from error
    # the file name comes from the organizer, so it is encoded before it goes into a header
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(file['file_name'], safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
