"""Who is signed in. Owner: FS1"""
from fastapi import APIRouter, Depends

from app.security import Staff, current_staff

router = APIRouter(tags=["staff"])


@router.get("/me")
def me(staff: Staff = Depends(current_staff)) -> dict:
    return {"name": staff.name, "role": staff.role}
