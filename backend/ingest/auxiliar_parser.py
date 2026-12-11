from decimal import Decimal
import io
import pandas as pd
from backend.engine.normalizer import clean_text, parse_aux_date, parse_cop_amount


def parse_auxiliar_file(filename: str, content: bytes, opening_override: Decimal | None = None) -> dict:
    lower = filename.lower()
    if lower.endswith(".csv"):
        df_raw = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)
    elif lower.endswith((".xlsx", ".xls")):
        df_raw = pd.read_excel(io.BytesIO(content), dtype=str).fillna("")
    else:
        raise ValueError("Formato de auxiliar no soportado. Usa .csv, .xlsx o .xls")

    records = []
    for idx, row in df_raw.iterrows():
        fecha_dt = parse_aux_date(row.get("Fecha", ""))
        if not fecha_dt:
            continue
        debito = parse_cop_amount(row.get("Débito", row.get("Debito", "0")))
        credito = parse_cop_amount(row.get("Crédito", row.get("Credito", "0")))
        neto_rep = parse_cop_amount(row.get("Neto", "0"))
        neto_calc = (debito - credito).quantize(Decimal("0.01"))
        valor = neto_calc if neto_calc != Decimal("0.00") else neto_rep

        tipo_tx = clean_text(row.get("Tipo Transaccion", row.get("Tipo Transacción", "")))
        records.append(
            {
                "aux_id": idx + 1,
                "fecha": fecha_dt,
                "cuenta": clean_text(row.get("Cuenta", "")),
                "contacto": clean_text(row.get("Nombre Contacto", row.get("Contacto", ""))),
                "tipo_transaccion": tipo_tx,
                "es_anulacion": tipo_tx.lower().startswith("anulación") or tipo_tx.lower().startswith("anulacion"),
                "ref": clean_text(row.get("Ref. (#)", row.get("Ref", ""))),
                "cbte": clean_text(row.get("Cbte.", row.get("Cbte", ""))),
                "debito": float(debito),
                "credito": float(credito),
                "valor": float(valor),
                "saldo_anterior_rep": float(parse_cop_amount(row.get("Saldo Anterior", "0"))),
                "saldo_final_rep": float(parse_cop_amount(row.get("Saldo Final", "0"))),
            }
        )

    df_aux = pd.DataFrame(records)
    if df_aux.empty:
        return {"df": df_aux, "saldo_inicial": 0.0, "saldo_final_cronologico": 0.0}

    saldo_inicial = (
        opening_override
        if opening_override is not None
        else parse_cop_amount(df_aux.iloc[0]["saldo_anterior_rep"])
    )

    df_sorted = df_aux.sort_values(by=["fecha", "aux_id"], kind="mergesort").reset_index(drop=True)
    cur = saldo_inicial
    saldos_cron = []
    for v in df_sorted["valor"]:
        cur = (cur + Decimal(str(v))).quantize(Decimal("0.01"))
        saldos_cron.append(float(cur))
    df_sorted["saldo_cronologico"] = saldos_cron

    df_final = df_sorted.sort_values(by="aux_id", kind="mergesort").reset_index(drop=True)

    return {
        "df": df_final,
        "saldo_inicial": float(saldo_inicial),
        "saldo_final_cronologico": float(cur),
        "total_debitos": float(df_final["debito"].sum()),
        "total_creditos": float(df_final["credito"].sum()),
        "neto_total": float(df_final["valor"].sum()),
    }
