"""Admin authorization.

API Gateway verifies the caller's Cognito token on /admin routes and passes the
claims along. Callers can't supply these themselves, and other routes never
have them. Admins are players whose DETAILS record has IsAdmin = true.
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
