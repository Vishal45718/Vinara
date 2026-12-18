from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import DbSession
from app.api.rate_limits import enforce_auth_rate_limit
from app.modules.auth.schemas import AuthResponse, LoginRequest, RefreshRequest, RegisterRequest
from app.modules.auth.service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(enforce_auth_rate_limit)])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: DbSession, request: Request) -> AuthResponse:
    """Public. Creates a listener account. 409 `email_taken`, 422 on weak/invalid input."""
    return AuthResponse.model_validate(AuthService(db, request.app.state.settings).register(body))


@router.post("/login", response_model=AuthResponse)
def login(body: LoginRequest, db: DbSession, request: Request) -> AuthResponse:
    """Public. 401 `invalid_credentials` for any failure (no account enumeration)."""
    return AuthResponse.model_validate(AuthService(db, request.app.state.settings).login(body))


@router.post("/refresh", response_model=AuthResponse)
def refresh(body: RefreshRequest, db: DbSession, request: Request) -> AuthResponse:
    """Public. Rotates one refresh token; reuse revokes the entire token family."""
    return AuthResponse.model_validate(
        AuthService(db, request.app.state.settings).refresh(body.refresh_token)
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(body: RefreshRequest, db: DbSession, request: Request) -> Response:
    """Public and idempotent. Revokes the family containing the supplied refresh token."""
    AuthService(db, request.app.state.settings).logout(body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
