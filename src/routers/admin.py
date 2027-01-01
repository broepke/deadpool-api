"""Endpoints for admins. See utils/admin.py for how access is checked."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..models.deadpool import DraftRequest, DraftResponse
from ..services.deaths import DeathRecorder, DeathRecordError
from ..utils.admin import get_caller_id, require_admin
from ..utils.caching import clear_caches
from ..utils.dynamodb import DynamoDBClient
from ..utils.logging import cwlogger
from .deadpool import draft_person

router = APIRouter(prefix="/api/v1/deadpool/admin", tags=["deadpool-admin"])


class DeathRequest(BaseModel):
    """A death to record. birth_date is only needed if we don't have one."""
    death_date: date
    birth_date: Optional[date] = None


@router.get("/me")
async def get_admin_status(request: Request):
    """Tell the signed-in player whether they are an admin."""
    caller_id = get_caller_id(request)
    is_admin = bool(caller_id) and await DynamoDBClient().is_admin(caller_id)
    return {"message": "Successfully retrieved admin status", "data": {"is_admin": is_admin}}


@router.post("/draft", response_model=DraftResponse)
async def draft_for_player(draft_request: DraftRequest, admin_id: str = Depends(require_admin)):
    """Draft on behalf of a player. All the usual draft rules apply."""
    result = await draft_person(draft_request)
    cwlogger.info(
        "ADMIN_DRAFT", "Admin drafted on behalf of a player",
        data={"admin_id": admin_id, "player_id": draft_request.player_id,
              "person_id": result["data"]["person_id"], "person_name": draft_request.name},
    )
    return result


@router.get("/deaths")
async def get_deaths_overview(admin_id: str = Depends(require_admin)):
    """Living picks this season, and deaths that were recorded by hand."""
    return {
        "message": "Successfully retrieved deaths overview",
        "data": await DeathRecorder(DynamoDBClient()).get_overview(),
    }


@router.post("/people/{person_id}/death")
async def record_death(
    person_id: str, death: DeathRequest, admin_id: str = Depends(require_admin)
):
    """Record a death by hand."""
    try:
        result = await DeathRecorder(DynamoDBClient()).record(
            person_id, death.death_date, death.birth_date
        )
    except DeathRecordError as e:
        raise HTTPException(status_code=400, detail=str(e))
    clear_caches()
    cwlogger.info(
        "ADMIN_DEATH_RECORDED", f"Recorded death of {result['name']}",
        data={"admin_id": admin_id, "person_id": person_id,
              "death_date": death.death_date.isoformat(), **result},
    )
    return {"message": "Successfully recorded death", "data": result}


@router.delete("/people/{person_id}/death")
async def undo_death(person_id: str, admin_id: str = Depends(require_admin)):
    """Undo a death that was recorded by hand."""
    try:
        result = await DeathRecorder(DynamoDBClient()).undo(person_id)
    except DeathRecordError as e:
        raise HTTPException(status_code=400, detail=str(e))
    clear_caches()
    cwlogger.info(
        "ADMIN_DEATH_UNDONE", f"Undid death of {result['name']}",
        data={"admin_id": admin_id, "person_id": person_id, **result},
    )
    return {"message": "Successfully undid death", "data": result}
