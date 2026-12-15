import hashlib
import json
from pathlib import Path
import uuid
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
import pandas as pd
from pydantic import BaseModel
from backend.auth import (
    authenticate_user,
    create_token,
    ensure_seed_users,
    get_current_user,
    hash_password,
    require_superuser,
    verify_password,
)
from backend.db import scoped_db
from backend.engine.matcher import run_reconciliation
from backend.ingest.auxiliar_parser import parse_auxiliar_file
from backend.ingest.extracto_parser import parse_extracto_file
from backend.reports.excel_exporter import build_critical_items, build_forensic_rows, export_reconciliation_excel

BASE_DIR = Path("/opt/conciliacion_pyj")
UPLOADS_DIR = BASE_DIR / "uploads"
EXPORTS_DIR = BASE_DIR / "exports"
FRONTEND_FILE = BASE_DIR / "frontend" / "index.html"

app = FastAPI(title="Conciliación Bancaria - PyJ Consultoría", version="0.4.0")


@app.on_event("startup")
def on_startup():
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    ensure_seed_users()


class LoginRequest(BaseModel):
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class CreateUserRequest(BaseModel):
    username: str
    full_name: str
    role: str = "CONTADOR"
    password: str
    is_active: bool = True


class UpdateUserRequest(BaseModel):
    full_name: str
    role: str = "CONTADOR"
    is_active: bool = True
    new_password: str | None = None


def _df_to_records(df: pd.DataFrame, limit: int = 1000) -> list[dict]:
    if df is None or df.empty:
        return []
    safe_df = df.head(limit).copy()
    for col in safe_df.columns:
        if pd.api.types.is_datetime64_any_dtype(safe_df[col]):
            safe_df[col] = safe_df[col].dt.strftime("%Y-%m-%d")
        else:
            safe_df[col] = safe_df[col].apply(
                lambda v: v.isoformat() if hasattr(v, "isoformat") else (None if pd.isna(v) else v)
            )
    return safe_df.to_dict(orient="records")


def _build_concept_breakdown(df_solo_ext: pd.DataFrame, df_solo_aux: pd.DataFrame) -> dict:
    ext_por_concepto = []
    if not df_solo_ext.empty and "concepto_colombia" in df_solo_ext.columns:
        grp = (
            df_solo_ext.groupby("concepto_colombia", dropna=False)["valor"]
            .agg(["count", "sum"])
            .reset_index()
            .sort_values("count", ascending=False)
        )
        for _, r in grp.iterrows():
            ext_por_concepto.append(
                {
                    "concepto": str(r["concepto_colombia"]),
                    "cantidad": int(r["count"]),
                    "suma_cop": round(float(r["sum"]), 2),
                }
            )

    aux_por_tipo = []
    if not df_solo_aux.empty and "tipo_transaccion" in df_solo_aux.columns:
        grp_a = (
            df_solo_aux.groupby("tipo_transaccion", dropna=False)["valor"]
            .agg(["count", "sum"])
            .reset_index()
            .sort_values("count", ascending=False)
        )
        for _, r in grp_a.iterrows():
            aux_por_tipo.append(
                {
                    "tipo_transaccion": str(r["tipo_transaccion"]),
                    "cantidad": int(r["count"]),
                    "suma_cop": round(float(r["sum"]), 2),
                }
            )

    return {
        "solo_extracto_por_concepto": ext_por_concepto,
        "solo_auxiliar_por_tipo": aux_por_tipo,
    }


def _save_upload_for_user(user_id: int, kind: str, filename: str, content: bytes, mime_type: str | None, cur) -> int:
    user_dir = UPLOADS_DIR / str(user_id)
    user_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(content).hexdigest()
    safe_name = Path(filename or f"{kind.lower()}.bin").name
    disk_name = f"{uuid.uuid4().hex[:10]}_{safe_name}"
    full_path = user_dir / disk_name
    full_path.write_bytes(content)

    cur.execute(
        """
        INSERT INTO uploaded_files (owner_user_id, kind, filename, sha256, mime_type, stored_path, size_bytes)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (user_id, kind, safe_name, digest, mime_type or "application/octet-stream", str(full_path), len(content)),
    )
    rec = cur.fetchone()
    if not rec or rec.get("id") is None:
        raise RuntimeError("No se obtuvo id al insertar en uploaded_files.")
    return int(rec["id"])


@app.get("/", response_class=HTMLResponse)
def home():
    return FRONTEND_FILE.read_text(encoding="utf-8")


@app.get("/health")
def health():
    return {"status": "ok", "service": "conciliacion_pyj", "persistence": "postgresql_rls"}


@app.post("/api/auth/login")
def login(req: LoginRequest):
    user = authenticate_user(req.username, req.password)
    return {"token": create_token(user), "user": user}


@app.get("/api/auth/me")
def me(current_user: dict = Depends(get_current_user)):
    return {"user": current_user}


@app.post("/api/auth/change-password")
def change_password(req: ChangePasswordRequest, current_user: dict = Depends(get_current_user)):
    if not req.new_password or len(req.new_password) < 6:
        raise HTTPException(status_code=400, detail="La nueva contraseña debe tener al menos 6 caracteres.")
    with scoped_db() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, password_hash FROM users WHERE id = %s", (current_user["id"],))
            row = cur.fetchone()
            if not row or not verify_password(req.current_password or "", row["password_hash"]):
                raise HTTPException(status_code=400, detail="La contraseña actual es incorrecta.")
            cur.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s",
                (hash_password(req.new_password), current_user["id"]),
            )
    return {"ok": True, "message": "Contraseña actualizada correctamente."}


# --- CRUD de usuarios exclusivo para SUPERUSUARIO ---
@app.get("/api/users")
def list_users(current_user: dict = Depends(get_current_user)):
    require_superuser(current_user)
    with scoped_db() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, full_name, role, is_active, created_at FROM users ORDER BY id ASC")
            rows = cur.fetchall()
    items = []
    for r in rows:
        items.append(
            {
                "id": r["id"],
                "username": r["username"],
                "full_name": r["full_name"],
                "role": r["role"],
                "is_active": bool(r["is_active"]),
                "created_at": r["created_at"].isoformat() if hasattr(r["created_at"], "isoformat") else str(r["created_at"]),
            }
        )
    return {"items": items}


@app.post("/api/users")
def create_user(req: CreateUserRequest, current_user: dict = Depends(get_current_user)):
    require_superuser(current_user)
    uname = (req.username or "").strip().lower()
    fname = (req.full_name or "").strip()
    role = (req.role or "CONTADOR").strip().upper()
    if len(uname) < 3 or not fname:
        raise HTTPException(status_code=400, detail="Debes indicar usuario (mín. 3 caracteres) y nombre completo.")
    if role not in {"CONTADOR", "SUPERUSUARIO", "ADMIN"}:
        raise HTTPException(status_code=400, detail="Rol no válido.")
    if not req.password or len(req.password) < 6:
        raise HTTPException(status_code=400, detail="La contraseña inicial debe tener al menos 6 caracteres.")

    with scoped_db() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE LOWER(username) = %s", (uname,))
            if cur.fetchone():
                raise HTTPException(status_code=400, detail="Ese nombre de usuario ya existe.")
            cur.execute(
                """
                INSERT INTO users (username, full_name, role, password_hash, is_active)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id, username, full_name, role, is_active, created_at
                """,
                (uname, fname, role, hash_password(req.password), bool(req.is_active)),
            )
            created = cur.fetchone()
    return {
        "user": {
            "id": created["id"],
            "username": created["username"],
            "full_name": created["full_name"],
            "role": created["role"],
            "is_active": bool(created["is_active"]),
        }
    }


@app.put("/api/users/{target_user_id}")
def update_user(target_user_id: int, req: UpdateUserRequest, current_user: dict = Depends(get_current_user)):
    require_superuser(current_user)
    fname = (req.full_name or "").strip()
    role = (req.role or "CONTADOR").strip().upper()
    if not fname:
        raise HTTPException(status_code=400, detail="El nombre completo es obligatorio.")
    if role not in {"CONTADOR", "SUPERUSUARIO", "ADMIN"}:
        raise HTTPException(status_code=400, detail="Rol no válido.")

    with scoped_db() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE id = %s", (target_user_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Usuario no encontrado.")
            if req.new_password and req.new_password.strip():
                if len(req.new_password.strip()) < 6:
                    raise HTTPException(status_code=400, detail="La nueva contraseña debe tener al menos 6 caracteres.")
                cur.execute(
                    """
                    UPDATE users
                    SET full_name = %s, role = %s, is_active = %s, password_hash = %s
                    WHERE id = %s
                    """,
                    (fname, role, bool(req.is_active), hash_password(req.new_password.strip()), target_user_id),
                )
            else:
                cur.execute(
                    """
                    UPDATE users
                    SET full_name = %s, role = %s, is_active = %s
                    WHERE id = %s
                    """,
                    (fname, role, bool(req.is_active), target_user_id),
                )
    return {"ok": True, "message": "Usuario actualizado."}


@app.delete("/api/users/{target_user_id}")
def delete_user(target_user_id: int, current_user: dict = Depends(get_current_user)):
    require_superuser(current_user)
    if target_user_id == current_user["id"]:
        raise HTTPException(status_code=400, detail="No puedes eliminar tu propio usuario activo.")
    with scoped_db() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE id = %s RETURNING id", (target_user_id,))
            deleted = cur.fetchone()
    if not deleted:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")
    return {"ok": True, "message": "Usuario eliminado."}


@app.get("/api/reconciliations")
def list_reconciliations(current_user: dict = Depends(get_current_user)):
    with scoped_db(user_id=current_user["id"], role=current_user["role"]) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT r.id AS job_id, r.tolerance_days, r.default_year, r.summary_json, r.created_at,
                       fe.filename AS extracto_filename, fa.filename AS auxiliar_filename
                FROM reconciliation_runs r
                LEFT JOIN uploaded_files fe ON fe.id = r.extracto_file_id
                LEFT JOIN uploaded_files fa ON fa.id = r.auxiliar_file_id
                ORDER BY r.created_at DESC
                LIMIT 50
                """
            )
            rows = cur.fetchall()

    items = []
    for row in rows:
        summary = row["summary_json"] if isinstance(row["summary_json"], dict) else json.loads(row["summary_json"])
        items.append(
            {
                "job_id": row["job_id"],
                "created_at": row["created_at"].isoformat() if hasattr(row["created_at"], "isoformat") else str(row["created_at"]),
                "extracto_filename": row["extracto_filename"] or "",
                "auxiliar_filename": row["auxiliar_filename"] or "",
                "tolerance_days": row["tolerance_days"],
                "summary": summary,
                "download_url": f"/api/download/{row['job_id']}",
            }
        )
    return {"items": items}


@app.get("/api/reconciliations/{job_id}")
def get_reconciliation_detail(job_id: str, current_user: dict = Depends(get_current_user)):
    with scoped_db(user_id=current_user["id"], role=current_user["role"]) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM reconciliation_runs WHERE id = %s", (job_id,))
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Conciliación no encontrada o no pertenece a tu usuario.")

    parse_json = lambda v: v if isinstance(v, (dict, list)) else json.loads(v)
    return {
        "job_id": row["id"],
        "summary": parse_json(row["summary_json"]),
        "breakdown": parse_json(row["breakdown_json"]),
        "forensic_report": parse_json(row["forensic_json"]),
        "critical_items": parse_json(row["critical_json"]),
        "tabs": parse_json(row["tabs_json"]),
        "download_url": f"/api/download/{row['id']}",
    }


@app.delete("/api/reconciliations/{job_id}")
def delete_reconciliation(job_id: str, current_user: dict = Depends(get_current_user)):
    files_to_remove = []
    with scoped_db(user_id=current_user["id"], role=current_user["role"]) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, xlsx_path, extracto_file_id, auxiliar_file_id
                FROM reconciliation_runs
                WHERE id = %s
                """,
                (job_id,),
            )
            run = cur.fetchone()
            if not run:
                raise HTTPException(
                    status_code=404,
                    detail="Conciliación no encontrada o no pertenece a tu usuario.",
                )

            if run.get("xlsx_path"):
                files_to_remove.append(run["xlsx_path"])

            cur.execute("DELETE FROM reconciliation_runs WHERE id = %s", (job_id,))

            candidate_file_ids = [
                fid for fid in (run.get("extracto_file_id"), run.get("auxiliar_file_id"))
                if fid is not None
            ]
            for file_id in dict.fromkeys(candidate_file_ids):
                cur.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM reconciliation_runs
                    WHERE extracto_file_id = %s OR auxiliar_file_id = %s
                    """,
                    (file_id, file_id),
                )
                ref_count = cur.fetchone()["cnt"]
                if ref_count == 0:
                    cur.execute(
                        "DELETE FROM uploaded_files WHERE id = %s RETURNING stored_path",
                        (file_id,),
                    )
                    deleted_file = cur.fetchone()
                    if deleted_file and deleted_file.get("stored_path"):
                        files_to_remove.append(deleted_file["stored_path"])

    for raw_path in dict.fromkeys(files_to_remove):
        try:
            p = Path(raw_path)
            if p.exists() and p.is_file():
                p.unlink()
        except OSError:
            pass

    return {"ok": True, "message": "Conciliación y archivos asociados eliminados."}


LICENSE_STATE_PATH = Path("/opt/conciliacion_pyj/data/license_state.json")


def _load_license_state() -> dict:
    if not LICENSE_STATE_PATH.exists():
        state = {"unlocked": False, "max_runs": 1, "runs_used": 0}
        LICENSE_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        LICENSE_STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
        return state
    try:
        data = json.loads(LICENSE_STATE_PATH.read_text(encoding="utf-8"))
        return {
            "unlocked": bool(data.get("unlocked", False)),
            "max_runs": int(data.get("max_runs", 1)),
            "runs_used": int(data.get("runs_used", 0)),
        }
    except Exception:
        return {"unlocked": False, "max_runs": 1, "runs_used": 0}


def _save_license_state(state: dict) -> None:
    LICENSE_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    LICENSE_STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _consume_reconcile_quota() -> None:
    state = _load_license_state()
    if state["unlocked"]:
        return
    if state["runs_used"] >= state["max_runs"]:
        raise HTTPException(
            status_code=402,
            detail="El uso de prueba (1 conciliación) ya fue utilizado. Contacta al administrador para activar la licencia.",
        )
    state["runs_used"] += 1
    _save_license_state(state)


@app.post("/api/reconcile")
async def reconcile(
    extracto: UploadFile = File(...),
    auxiliar: UploadFile = File(...),
    tolerance_days: int = Form(3),
    default_year: int = Form(2026),
    current_user: dict = Depends(get_current_user),
):
    try:
        _consume_reconcile_quota()
        ext_bytes = await extracto.read()
        aux_bytes = await auxiliar.read()

        ext_data = parse_extracto_file(extracto.filename or "extracto.pdf", ext_bytes, default_year=default_year)
        aux_data = parse_auxiliar_file(auxiliar.filename or "auxiliar.csv", aux_bytes)
        res = run_reconciliation(ext_data["df"], aux_data["df"], tolerance_days=tolerance_days)

        summary = {
            "total_mov_ext": int(len(ext_data["df"])),
            "total_mov_aux": int(len(aux_data["df"])),
            "total_anulaciones_pares": int(len(res["anulaciones"])),
            "total_conciliados": int(len(res["conciliados"])),
            "total_agrupados": int(len(res["agrupados"])),
            "total_solo_ext": int(len(res["solo_extracto"])),
            "total_solo_aux": int(len(res["solo_auxiliar"])),
            "suma_solo_ext": round(float(res["solo_extracto"]["valor"].sum()), 2) if not res["solo_extracto"].empty else 0.0,
            "suma_solo_aux": round(float(res["solo_auxiliar"]["valor"].sum()), 2) if not res["solo_auxiliar"].empty else 0.0,
            "saldo_anterior_ext": ext_data["saldo_anterior"],
            "banco_cuenta": ext_data.get("banco_cuenta", "CUENTA BANCARIA"),
            "saldo_final_ext": ext_data["saldo_final_recalculado"],
            "saldo_inicial_aux": aux_data["saldo_inicial"],
            "saldo_final_aux": aux_data["saldo_final_cronologico"],
        }

        job_id = str(uuid.uuid4())[:8]
        xlsx_path = EXPORTS_DIR / f"conciliacion_pyj_{current_user['username']}_{job_id}.xlsx"
        export_reconciliation_excel(xlsx_path, summary, res)

        breakdown = _build_concept_breakdown(res["solo_extracto"], res["solo_auxiliar"])
        forensic_report = build_forensic_rows(summary, res)
        critical_items = build_critical_items(res)
        tabs_payload = {
            "conciliados": _df_to_records(res["conciliados"]),
            "agrupados": _df_to_records(res["agrupados"]),
            "solo_extracto": _df_to_records(res["solo_extracto"]),
            "solo_auxiliar": _df_to_records(res["solo_auxiliar"]),
            "anulaciones": _df_to_records(res["anulaciones"]),
            "candidatos": _df_to_records(res["candidatos"]),
        }

        with scoped_db(user_id=current_user["id"], role=current_user["role"]) as conn:
            with conn.cursor() as cur:
                ext_file_id = _save_upload_for_user(
                    current_user["id"], "EXTRACTO", extracto.filename or "extracto.pdf", ext_bytes, extracto.content_type, cur
                )
                aux_file_id = _save_upload_for_user(
                    current_user["id"], "AUXILIAR", auxiliar.filename or "auxiliar.csv", aux_bytes, auxiliar.content_type, cur
                )
                cur.execute(
                    """
                    INSERT INTO reconciliation_runs (
                        id, owner_user_id, extracto_file_id, auxiliar_file_id,
                        tolerance_days, default_year, xlsx_path,
                        summary_json, breakdown_json, forensic_json, critical_json, tabs_json
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb)
                    """,
                    (
                        job_id,
                        current_user["id"],
                        ext_file_id,
                        aux_file_id,
                        tolerance_days,
                        default_year,
                        str(xlsx_path),
                        json.dumps(summary),
                        json.dumps(breakdown),
                        json.dumps(forensic_report),
                        json.dumps(critical_items),
                        json.dumps(tabs_payload),
                    ),
                )

        return {
            "job_id": job_id,
            "summary": summary,
            "breakdown": breakdown,
            "forensic_report": forensic_report,
            "critical_items": critical_items,
            "download_url": f"/api/download/{job_id}",
            "tabs": tabs_payload,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/download/{job_id}")
def download(job_id: str, current_user: dict = Depends(get_current_user)):
    with scoped_db(user_id=current_user["id"], role=current_user["role"]) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT xlsx_path, summary_json, tabs_json FROM reconciliation_runs WHERE id = %s",
                (job_id,),
            )
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Reporte no encontrado o no pertenece a tu usuario.")

    target_path = Path(row["xlsx_path"]) if row.get("xlsx_path") else (EXPORTS_DIR / f"conciliacion_pyj_{current_user['username']}_{job_id}.xlsx")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    if not target_path.exists():
        import pandas as pd
        tabs = row.get("tabs_json") or {}
        summary = row.get("summary_json") or {}
        res_rebuild = {
            "conciliados": pd.DataFrame(tabs.get("conciliados") or []),
            "agrupados": pd.DataFrame(tabs.get("agrupados") or []),
            "solo_extracto": pd.DataFrame(tabs.get("solo_extracto") or []),
            "solo_auxiliar": pd.DataFrame(tabs.get("solo_auxiliar") or []),
            "anulaciones": pd.DataFrame(tabs.get("anulaciones") or []),
            "candidatos": pd.DataFrame(tabs.get("candidatos") or []),
        }
        export_reconciliation_excel(target_path, summary, res_rebuild)

    return FileResponse(
        path=str(target_path),
        filename=target_path.name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
