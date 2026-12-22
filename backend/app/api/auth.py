import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_bearer_token, get_current_user_id, get_otp_sender
from app.core.config import get_settings
from app.core.security import limit_auth_by_address
from app.db.session import get_db
from app.models import ContactMethod, User
from app.services import auth as svc
from app.services.contacts import InvalidContact
from app.services.otp_sender import OtpSender

router = APIRouter(prefix="/auth", tags=["auth"])

Db = Annotated[Session, Depends(get_db)]
Kind = Literal["email", "mobile"]


class OtpRequest(BaseModel):
    kind: Kind
    value: str = Field(min_length=1, max_length=320)


class OtpRequested(BaseModel):
    expires_in_seconds: int
    resend_after_seconds: int


class OtpVerify(BaseModel):
    kind: Kind
    value: str = Field(min_length=1, max_length=320)
    code: str = Field(min_length=1, max_length=16)


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
    user_id: uuid.UUID


class ContactOut(BaseModel):
    kind: str
    masked: str


class MeOut(BaseModel):
    id: uuid.UUID
    preferred_language: str | None
    contacts: list[ContactOut]


def mask_contact(kind: str, value: str) -> str:
    if kind == "email":
        name, _, domain = value.partition("@")
        return f"{name[:1]}***@{domain}"
    return f"{value[:3]}{'*' * max(len(value) - 7, 3)}{value[-4:]}"


@router.post(
    "/otp/request",
    response_model=OtpRequested,
    status_code=202,
    dependencies=[Depends(limit_auth_by_address)],
)
def request_code(
    body: OtpRequest, db: Db, sender: Annotated[OtpSender, Depends(get_otp_sender)]
) -> OtpRequested:
    """Send a login code. The answer is the same whether or not the contact has an account."""
    try:
        svc.request_otp(db, sender, kind=body.kind, value=body.value)
    except InvalidContact as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except svc.UnsupportedContact as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except svc.NotInvited as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except svc.TooManyRequests as exc:
        raise HTTPException(
            status_code=429, detail=str(exc), headers={"Retry-After": str(exc.retry_after)}
        ) from exc
    except (svc.AuthNotConfigured, svc.CodeDeliveryFailed) as exc:
        raise HTTPException(status_code=503, detail="Login is not available right now") from exc
    settings = get_settings()
    return OtpRequested(
        expires_in_seconds=settings.otp_ttl_seconds,
        resend_after_seconds=settings.otp_resend_cooldown_seconds,
    )


@router.post("/otp/verify", response_model=TokenOut, dependencies=[Depends(limit_auth_by_address)])
def verify_code(body: OtpVerify, db: Db) -> TokenOut:
    try:
        result = svc.verify_otp(db, kind=body.kind, value=body.value, code=body.code)
    except svc.InvalidCode as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except svc.AuthNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Login is not available right now") from exc
    return TokenOut(access_token=result.token, expires_at=result.expires_at, user_id=result.user_id)


@router.post("/logout", status_code=204)
def logout(token: Annotated[str, Depends(get_bearer_token)], db: Db) -> Response:
    svc.logout(db, token)
    return Response(status_code=204)


@router.get("/me", response_model=MeOut)
def me(user_id: Annotated[uuid.UUID, Depends(get_current_user_id)], db: Db) -> MeOut:
    user = db.get(User, user_id)
    methods = db.scalars(
        select(ContactMethod)
        .where(ContactMethod.user_id == user_id, ContactMethod.is_verified.is_(True))
        .order_by(ContactMethod.created_at)
    )
    return MeOut(
        id=user_id,
        preferred_language=user.preferred_language if user else None,
        contacts=[ContactOut(kind=m.kind, masked=mask_contact(m.kind, m.value)) for m in methods],
    )
