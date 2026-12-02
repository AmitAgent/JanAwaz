import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.complaints import ComplaintOut
from app.api.deps import get_current_user_id
from app.db.session import get_db
from app.services import connections as svc
from app.services.ca_number import InvalidCANumber, normalize_ca_number

router = APIRouter(prefix="/connections", tags=["connections"])


class ValidateRequest(BaseModel):
    discom: Literal["SBPDCL", "NBPDCL"]
    ca_number: str = Field(min_length=1, max_length=64)


class ValidateResponse(BaseModel):
    discom: str
    ca_number_normalized: str


@router.post("/validate", response_model=ValidateResponse)
def validate_connection(body: ValidateRequest) -> ValidateResponse:
    """Check and normalize a CA Number. Stateless: stores nothing, reveals nothing."""
    try:
        normalized = normalize_ca_number(body.discom, body.ca_number)
    except InvalidCANumber as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ValidateResponse(discom=body.discom, ca_number_normalized=normalized)


UserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
Db = Annotated[Session, Depends(get_db)]


class ConnectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    discom: str
    ca_number_normalized: str


@router.post("", response_model=ConnectionOut)
def link_connection(body: ValidateRequest, user_id: UserId, db: Db) -> ConnectionOut:
    """Link a connection to the logged-in user. Safe to repeat."""
    try:
        connection = svc.link_connection(
            db, user_id=user_id, discom=body.discom, ca_number=body.ca_number
        )
    except InvalidCANumber as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ConnectionOut.model_validate(connection)


@router.get("", response_model=list[ConnectionOut])
def list_connections(user_id: UserId, db: Db) -> list[ConnectionOut]:
    return [ConnectionOut.model_validate(c) for c in svc.list_user_connections(db, user_id=user_id)]


@router.get("/{connection_id}/complaints", response_model=list[ComplaintOut])
def list_connection_complaints(
    connection_id: uuid.UUID, user_id: UserId, db: Db
) -> list[ComplaintOut]:
    """The user's own complaints on a connection they linked. Never anyone else's."""
    try:
        complaints = svc.list_own_complaints_for_connection(
            db, user_id=user_id, connection_id=connection_id
        )
    except svc.ConnectionAccessDenied as exc:
        raise HTTPException(status_code=404, detail="Connection not found") from exc
    return [ComplaintOut.model_validate(c) for c in complaints]
