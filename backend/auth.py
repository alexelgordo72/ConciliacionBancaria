import base64
import hashlib
import hmac
import json
import os
import time
import bcrypt
from fastapi import Header, HTTPException
from backend.db import scoped_db

SECRET_KEY = os.getenv("PYJ_AUTH_SECRET", "pyj-consultoria-secret-key-2026")
TOKEN_TTL_SECONDS = 60 * 60 * 12  # 12 horas


def hash_password(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_token(user: dict) -> str:
    payload = {
        "id": user["id"],
        "uid": user["id"],
        "username": user["username"],
        "full_name": user["full_name"],
        "role": user["role"],
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("utf-8")
    sig = hmac.new(SECRET_KEY.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def decode_token(token: str) -> dict:
    if not token or "." not in token:
        raise HTTPException(status_code=401, detail="Token de sesión inválido.")
    raw, sig = token.rsplit(".", 1)
    expected = hmac.new(SECRET_KEY.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(status_code=401, detail="Firma de sesión no válida.")
    padded = raw + "=" * (-len(raw) % 4)
    payload = json.loads(base64.urlsafe_b64decode(padded.encode("utf-8")).decode("utf-8"))
    if int(payload.get("exp", 0)) < int(time.time()):
        raise HTTPException(status_code=401, detail="La sesión ha expirado. Inicia sesión nuevamente.")
    uid = payload.get("id") if payload.get("id") is not None else payload.get("uid")
    if uid is None:
        raise HTTPException(status_code=401, detail="Token sin identificador de usuario.")
    payload["id"] = int(uid)
    payload["role"] = (payload.get("role") or "CONTADOR").upper()
    return payload


def ensure_seed_users() -> None:
    seed_accounts = [
        ("superusuario", "Superusuario PyJ", "SUPERUSUARIO", "SuperPyJ*2026"),
        ("contador1", "Contador PyJ 01", "CONTADOR", "Contador1*2026"),
        ("contador2", "Contador PyJ 02", "CONTADOR", "Contador2*2026"),
        ("admin_pyj", "Dirección / Auditoría PyJ", "ADMIN", "AdminPyJ*2026"),
    ]
    with scoped_db() as conn:
        with conn.cursor() as cur:
            for uname, fname, role, pwd in seed_accounts:
                cur.execute("SELECT id FROM users WHERE username = %s", (uname,))
                if not cur.fetchone():
                    cur.execute(
                        "INSERT INTO users (username, full_name, role, password_hash) VALUES (%s, %s, %s, %s)",
                        (uname, fname, role, hash_password(pwd)),
                    )


def authenticate_user(username: str, password: str) -> dict:
    clean_user = (username or "").strip().lower()
    with scoped_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, full_name, role, password_hash, is_active FROM users WHERE LOWER(username) = %s",
                (clean_user,),
            )
            row = cur.fetchone()
    if not row or not row["is_active"] or not verify_password(password or "", row["password_hash"]):
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos.")
    return {
        "id": row["id"],
        "username": row["username"],
        "full_name": row["full_name"],
        "role": (row["role"] or "CONTADOR").upper(),
    }


def get_current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Autenticación requerida.")
    token = authorization.split(" ", 1)[1].strip()
    return decode_token(token)


def require_superuser(current_user: dict) -> None:
    if (current_user.get("role") or "").upper() != "SUPERUSUARIO":
        raise HTTPException(status_code=403, detail="Acceso restringido al rol SUPERUSUARIO.")
