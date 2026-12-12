"""Authentication: password login with lockout, TOTP MFA, password change, logout, current user."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta

import pyotp
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from rasd.api.common import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    ApiError,
    Principal,
    audit,
    get_db,
    invalid,
    load_principal,
    utcnow,
)
from rasd.config import get_settings
from rasd.db import bind_tenant
from rasd.models import AuthSession, Tenant, User
from rasd.security.crypto import (
    decrypt_field,
    encrypt_field,
    hash_password,
    needs_rehash,
    new_token,
    password_problems,
    sha256_hex,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger("rasd.auth")

GENERIC_LOGIN_ERROR = "Invalid username or password"


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


class CodeBody(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class PasswordBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


def _set_cookies(response: Response, token: str, csrf: str) -> None:
    s = get_settings()
    max_age = s.session_ttl_minutes * 60
    response.set_cookie(SESSION_COOKIE, token, max_age=max_age, httponly=True, secure=s.cookie_secure,
                        samesite="strict", path="/")
    # Readable by the SPA so it can echo the value in the X-CSRF-Token header (double submit).
    response.set_cookie(CSRF_COOKIE, csrf, max_age=max_age, httponly=False, secure=s.cookie_secure,
                        samesite="strict", path="/")


def _clear_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


def _new_session(db: Session, request: Request, user: User, *, mfa_passed: bool) -> tuple[str, str]:
    s = get_settings()
    token, csrf = new_token(), new_token()
    now = utcnow()
    db.add(AuthSession(
        tenant_id=user.tenant_id, user_id=user.id, token_hash=sha256_hex(token), csrf_hash=sha256_hex(csrf),
        mfa_passed=mfa_passed, expires_at=now + timedelta(minutes=s.session_ttl_minutes), last_seen_at=now,
        ip=(request.client.host if request.client else None),
        user_agent=(request.headers.get("user-agent") or "")[:300],
    ))
    db.flush()
    return token, csrf


def me_payload(db: Session, p: Principal) -> dict:
    user = db.get(User, p.user_id)
    tenant = db.get(Tenant, p.tenant_id)
    return {
        "id": str(p.user_id), "username": p.username, "display_name": p.display_name,
        "display_name_ar": user.display_name_ar if user else None, "roles": p.roles,
        "permissions": sorted(str(x) for x in p.permissions), "branch_code": p.branch_code, "locale": p.locale,
        "tenant": {"id": str(p.tenant_id), "code": tenant.code if tenant else None, "name": p.tenant_name,
                   "name_ar": tenant.name_ar if tenant else None, "is_synthetic": p.tenant_is_synthetic,
                   "is_platform": p.tenant_is_platform},
        "mfa_enabled": p.mfa_enabled, "mfa_passed": p.mfa_passed or not p.mfa_enabled,
        "mfa_setup_required": p.mfa_setup_required, "must_change_password": p.must_change_password,
    }


@router.post("/login")
def login(body: LoginBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    s = get_settings()
    username = body.username.strip().lower()
    row = db.execute(text("SELECT * FROM rasd_auth_user(:u)"), {"u": username}).mappings().first()
    if row is None:
        verify_password(None, body.password)  # equalise timing for unknown usernames
        log.info("login failed for unknown username")
        raise ApiError(401, "invalid_credentials", GENERIC_LOGIN_ERROR)
    bind_tenant(db, row["tenant_id"], row["id"])
    user = db.get(User, row["id"])
    now = utcnow()
    if row["tenant_status"] != "active" or not user.active:
        verify_password(None, body.password)
        audit(db, None, "auth.login", "user", user.id, outcome="denied", reason="inactive",
              tenant_id=user.tenant_id, actor_name=username)
        db.commit()
        raise ApiError(401, "invalid_credentials", GENERIC_LOGIN_ERROR)
    if user.locked_until and user.locked_until > now:
        verify_password(None, body.password)
        audit(db, None, "auth.login", "user", user.id, outcome="denied", reason="locked",
              tenant_id=user.tenant_id, actor_name=username)
        db.commit()
        raise ApiError(423, "account_locked", "Account temporarily locked after repeated failures")
    if not verify_password(user.password_hash, body.password):
        user.failed_attempts += 1
        locked = user.failed_attempts >= s.login_max_failures
        if locked:
            user.locked_until = now + timedelta(minutes=s.login_lockout_minutes)
            user.failed_attempts = 0
        audit(db, None, "auth.login", "user", user.id, outcome="denied",
              reason="bad_password_locked" if locked else "bad_password", tenant_id=user.tenant_id,
              actor_name=username)
        db.commit()
        raise ApiError(401, "invalid_credentials", GENERIC_LOGIN_ERROR)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    token, csrf = _new_session(db, request, user, mfa_passed=False)
    _set_cookies(response, token, csrf)
    audit(db, None, "auth.login", "user", user.id, tenant_id=user.tenant_id, actor_name=username,
          changes={"mfa_pending": user.mfa_enabled})
    return {"mfa_required": user.mfa_enabled, "csrf_token": csrf}


@router.post("/mfa/verify")
def mfa_verify(body: CodeBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    p = load_principal(db, request, allow_pending_mfa=True)
    user = db.get(User, p.user_id)
    if not user.mfa_enabled or not user.mfa_secret_enc:
        raise invalid("mfa_not_enabled", "MFA is not enabled for this account")
    if not pyotp.TOTP(decrypt_field(user.mfa_secret_enc)).verify(body.code, valid_window=1):
        user.failed_attempts += 1
        if user.failed_attempts >= get_settings().login_max_failures:
            user.locked_until = utcnow() + timedelta(minutes=get_settings().login_lockout_minutes)
            user.failed_attempts = 0
            db.execute(update(AuthSession).where(AuthSession.id == p.session_id).values(revoked_at=utcnow()))
        audit(db, p, "auth.mfa_verify", "user", user.id, outcome="denied", reason="bad_code")
        db.commit()
        raise ApiError(401, "invalid_mfa_code", "Invalid verification code")
    user.failed_attempts = 0
    # Rotate the session after the second factor so a pre-MFA token can never become fully authenticated.
    db.execute(update(AuthSession).where(AuthSession.id == p.session_id).values(revoked_at=utcnow()))
    token, csrf = _new_session(db, request, user, mfa_passed=True)
    _set_cookies(response, token, csrf)
    audit(db, p, "auth.mfa_verify", "user", user.id)
    return {"ok": True, "csrf_token": csrf}


@router.post("/mfa/setup")
def mfa_setup(request: Request, db: Session = Depends(get_db)) -> dict:
    p = load_principal(db, request)
    user = db.get(User, p.user_id)
    if user.mfa_enabled:
        raise invalid("mfa_already_enabled", "MFA is already enabled")
    secret = pyotp.random_base32()
    user.mfa_secret_enc = encrypt_field(secret)
    audit(db, p, "auth.mfa_setup_started", "user", user.id)
    issuer = "RASD"
    return {"secret": secret, "otpauth_uri": pyotp.TOTP(secret).provisioning_uri(name=user.username, issuer_name=issuer)}


@router.post("/mfa/enable")
def mfa_enable(body: CodeBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    p = load_principal(db, request)
    user = db.get(User, p.user_id)
    if user.mfa_enabled or not user.mfa_secret_enc:
        raise invalid("mfa_setup_not_started", "Start MFA setup first")
    if not pyotp.TOTP(decrypt_field(user.mfa_secret_enc)).verify(body.code, valid_window=1):
        audit(db, p, "auth.mfa_enable", "user", user.id, outcome="denied", reason="bad_code")
        db.commit()
        raise ApiError(401, "invalid_mfa_code", "Invalid verification code")
    user.mfa_enabled = True
    db.execute(update(AuthSession).where(AuthSession.id == p.session_id).values(revoked_at=utcnow()))
    token, csrf = _new_session(db, request, user, mfa_passed=True)
    _set_cookies(response, token, csrf)
    audit(db, p, "auth.mfa_enabled", "user", user.id)
    return {"ok": True, "csrf_token": csrf}


@router.post("/password")
def change_password(body: PasswordBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    p = load_principal(db, request)
    user = db.get(User, p.user_id)
    if not verify_password(user.password_hash, body.current_password):
        audit(db, p, "auth.password_change", "user", user.id, outcome="denied", reason="bad_current_password")
        db.commit()
        raise ApiError(401, "invalid_credentials", "Current password is incorrect")
    problems = password_problems(body.new_password, user.username)
    if body.new_password == body.current_password:
        problems.append("must_differ")
    if problems:
        raise invalid("weak_password", "Password does not meet the policy", {"problems": problems})
    user.password_hash = hash_password(body.new_password)
    user.password_changed_at = utcnow()
    user.must_change_password = False
    # Revoke every session of this user, then issue a fresh one for the current browser.
    db.execute(update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
               .values(revoked_at=utcnow()))
    token, csrf = _new_session(db, request, user, mfa_passed=p.mfa_passed)
    _set_cookies(response, token, csrf)
    audit(db, p, "auth.password_changed", "user", user.id)
    return {"ok": True, "csrf_token": csrf}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    try:
        p = load_principal(db, request, allow_pending_mfa=True)
    except ApiError:
        _clear_cookies(response)
        return {"ok": True}
    db.execute(update(AuthSession).where(AuthSession.id == p.session_id).values(revoked_at=utcnow()))
    audit(db, p, "auth.logout", "user", p.user_id)
    _clear_cookies(response)
    return {"ok": True}


@router.get("/me")
def me(request: Request, db: Session = Depends(get_db)) -> dict:
    p = load_principal(db, request, allow_pending_mfa=True)
    return me_payload(db, p)


@router.get("/sessions")
def my_sessions(request: Request, db: Session = Depends(get_db)) -> list[dict]:
    p = load_principal(db, request)
    rows = db.scalars(select(AuthSession).where(AuthSession.user_id == p.user_id, AuthSession.revoked_at.is_(None),
                                               AuthSession.expires_at > utcnow())
                      .order_by(AuthSession.created_at.desc()).limit(20)).all()
    return [{"id": str(r.id), "created_at": r.created_at, "last_seen_at": r.last_seen_at, "ip": r.ip,
             "user_agent": r.user_agent, "current": r.id == p.session_id} for r in rows]


@router.post("/sessions/{session_id}/revoke")
def revoke_session(session_id: uuid.UUID, request: Request, db: Session = Depends(get_db)) -> dict:
    p = load_principal(db, request)
    n = db.execute(update(AuthSession).where(AuthSession.id == session_id, AuthSession.user_id == p.user_id)
                   .values(revoked_at=utcnow())).rowcount
    if not n:
        raise ApiError(404, "not_found", "session not found")
    audit(db, p, "auth.session_revoked", "session", session_id)
    return {"ok": True}
