"""Who is calling, and what they are allowed to do.

On routes with the Cognito authorizer, API Gateway verifies the caller's token
and passes the claims along. Callers can't supply these themselves, and routes
without the authorizer never have them. Admins are players whose DETAILS record has IsAdmin = true.
"""
from typing import Optional

from fastapi import HTTPException, Request

from .dynamodb import DynamoDBClient
from .logging import cwlogger


def get_caller_id(request: Request) -> Optional[str]:
    """Return the signed-in player's ID, or None if not verified."""
    event = request.scope.get("aws.event") or {}
    authorizer = (event.get("requestContext") or {}).get("authorizer") or {}
    return (authorizer.get("claims") or {}).get("sub")


async def require_admin(request: Request) -> str:
    """FastAPI dependency: allow only admins, and return the admin's player ID."""
    caller_id = get_caller_id(request)
    if caller_id and await DynamoDBClient().is_admin(caller_id):
        return caller_id
    cwlogger.warning(
        "ADMIN_DENIED", "Admin access denied",
        data={"player_id": caller_id, "path": request.url.path},
    )
    raise HTTPException(status_code=403, detail="Admin access is required")


def require_self(request: Request, player_id: str) -> None:
    """Allow only the signed-in player to act as player_id."""
    caller_id = get_caller_id(request)
    if not caller_id or caller_id != player_id:
        cwlogger.warning(
            "PLAYER_DENIED", "Player tried to act as someone else",
            data={"player_id": caller_id, "target_id": player_id, "path": request.url.path},
        )
        raise HTTPException(status_code=403, detail="You can only do this for yourself")


async def require_self_or_admin(request: Request, player_id: str) -> None:
    """FastAPI dependency for /players/{player_id} routes."""
    if get_caller_id(request) != player_id:
        await require_admin(request)
