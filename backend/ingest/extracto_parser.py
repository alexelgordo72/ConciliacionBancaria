from decimal import Decimal
import io
import re
import pandas as pd
import pdfplumber
from backend.engine.normalizer import clean_text, parse_cop_amount, parse_extracto_date


DATE_LINE_RE = re.compile(r"^(\d{1,2}/\d{1,2})(?:\s+(.*))?$")
AMOUNT_RE = re.compile(r"^-?[\d,]*\.\d{2}$")


def _build_result(movimientos: list[dict], saldo_anterior: Decimal, default_year: int) -> dict:
    df_ext = pd.DataFrame(movimientos)
    if df_ext.empty:
        return {
            "df": df_ext,
            "saldo_anterior": float(saldo_anterior),
            "saldo_final_recalculado": float(saldo_anterior),
            "total_abonos": 0.0,
            "total_cargos": 0.0,
        }
    return {
        "df": df_ext,
        "saldo_anterior": float(saldo_anterior),
        "saldo_final_recalculado": float(df_ext["saldo_recalculado"].iloc[-1]),
        "total_abonos": float(df_ext[df_ext["valor"] > 0]["valor"].sum()),
        "total_cargos": float(df_ext[df_ext["valor"] < 0]["valor"].sum()),
    }


def _parse_pdf_extracto(content: bytes, default_year: int = 2026) -> dict:
    saldo_anterior = Decimal("0.00")
    raw_items: list[dict] = []

    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages:
            text = page.extract_text(layout=True) or page.extract_text() or ""
            lines = [clean_text(line) for line in text.splitlines() if clean_text(line)]

            for idx, line in enumerate(lines):
                if "SALDO ANTERIOR" in line.upper() and saldo_anterior == Decimal("0.00"):
                    # Buscar monto en la misma línea o en las siguientes 3 líneas
                    window = " ".join(lines[idx : idx + 4])
                    nums = re.findall(r"-?[\d,]+\.\d{2}", window)
                    if nums:
                        saldo_anterior = parse_cop_amount(nums[0])

            current_item = None
            for line in lines:
                upper = line.upper()
                if upper.startswith(("FECHA ", "VIGILADO ", "DCF:", "PÁGINA:", "PAGINA:", "ESTADO DE CUENTA")):
                    continue

                m_date = DATE_LINE_RE.match(line)
                if m_date and parse_extracto_date(m_date.group(1), default_year=default_year):
                    if current_item:
                        raw_items.append(current_item)
                    rest = clean_text(m_date.group(2) or "")
                    tokens = rest.split()
                    amounts = []
                    while tokens and AMOUNT_RE.match(tokens[-1].replace("$", "")):
                        amounts.insert(0, tokens.pop())
                    current_item = {
                        "fecha_raw": m_date.group(1),
                        "desc_parts": [" ".join(tokens)] if tokens else [],
                        "amounts": amounts,
                    }
                elif current_item is not None:
                    tokens = line.split()
                    line_amounts = []
                    while tokens and AMOUNT_RE.match(tokens[-1].replace("$", "")):
                        line_amounts.insert(0, tokens.pop())
                    if tokens:
                        current_item["desc_parts"].append(" ".join(tokens))
                    if line_amounts:
                        current_item["amounts"].extend(line_amounts)

            if current_item:
                raw_items.append(current_item)

    movimientos = []
    running_calc = saldo_anterior
    seq = 0

    for item in raw_items:
        fecha_dt = parse_extracto_date(item["fecha_raw"], default_year=default_year)
        if not fecha_dt or not item["amounts"]:
            continue
        seq += 1
        valor = parse_cop_amount(item["amounts"][0])
        saldo_rep = parse_cop_amount(item["amounts"][1]) if len(item["amounts"]) >= 2 else Decimal("0.00")
        running_calc = (running_calc + valor).quantize(Decimal("0.01"))
        desc = clean_text(" ".join(item["desc_parts"]))

        movimientos.append(
            {
                "ext_id": seq,
                "fecha": fecha_dt,
                "descripcion": desc,
                "sucursal": "",
                "documento": "",
                "valor": float(valor),
                "saldo_reportado": float(saldo_rep),
                "saldo_recalculado": float(running_calc),
                "diferencia_saldo": float((saldo_rep - running_calc).quantize(Decimal("0.01"))),
            }
        )

    return _build_result(movimientos, saldo_anterior, default_year)


def parse_extracto_file(filename: str, content: bytes, default_year: int = 2026) -> dict:
    lower = filename.lower()
    if lower.endswith(".pdf"):
        return _parse_pdf_extracto(content, default_year=default_year)
    if lower.endswith(".csv"):
        df_raw = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)
    elif lower.endswith((".xlsx", ".xls")):
        df_raw = pd.read_excel(io.BytesIO(content), dtype=str).fillna("")
    else:
        raise ValueError("Formato de extracto no soportado. Usa .pdf, .csv, .xlsx o .xls")

    saldo_anterior = Decimal("0.00")
    for i in range(min(len(df_raw), 20)):
        row_vals = [clean_text(x) for x in df_raw.iloc[i].tolist()]
        for idx, cell in enumerate(row_vals):
            if cell.upper() == "SALDO ANTERIOR" and i + 1 < len(df_raw):
                next_vals = [clean_text(x) for x in df_raw.iloc[i + 1].tolist()]
                if idx < len(next_vals) and next_vals[idx]:
                    saldo_anterior = parse_cop_amount(next_vals[idx])
                    break

    header_idx = None
    for i in range(min(len(df_raw), 30)):
        row_upper = [clean_text(x).upper() for x in df_raw.iloc[i].tolist()]
        if "FECHA" in row_upper and ("DESCRIPCIÓN" in row_upper or "DESCRIPCION" in row_upper):
            header_idx = i
            break

    if header_idx is None:
        raise ValueError("No se encontró la fila de encabezados (FECHA / DESCRIPCIÓN) en el extracto.")

    headers = [clean_text(x) for x in df_raw.iloc[header_idx].tolist()]
    body = df_raw.iloc[header_idx + 1 :].copy()
    body.columns = headers

    movimientos = []
    running_calc = saldo_anterior
    seq = 0

    for _, row in body.iterrows():
        fecha_dt = parse_extracto_date(row.get("FECHA", ""), default_year=default_year)
        if not fecha_dt:
            continue
        seq += 1
        desc = clean_text(row.get("DESCRIPCIÓN", row.get("DESCRIPCION", "")))
        sucursal = clean_text(row.get("SUCURSAL", ""))
        dcto = clean_text(row.get("DCTO.", row.get("DCTO", "")))
        valor = parse_cop_amount(row.get("VALOR", "0"))
        saldo_rep = parse_cop_amount(row.get("SALDO", "0"))
        running_calc = (running_calc + valor).quantize(Decimal("0.01"))

        movimientos.append(
            {
                "ext_id": seq,
                "fecha": fecha_dt,
                "descripcion": desc,
                "sucursal": sucursal,
                "documento": dcto,
                "valor": float(valor),
                "saldo_reportado": float(saldo_rep),
                "saldo_recalculado": float(running_calc),
                "diferencia_saldo": float((saldo_rep - running_calc).quantize(Decimal("0.01"))),
            }
        )

    return _build_result(movimientos, saldo_anterior, default_year)
