from decimal import Decimal
import io
import re
import pandas as pd
import pdfplumber
from backend.engine.normalizer import clean_text, parse_cop_amount, parse_extracto_date


DATE_LINE_RE = re.compile(r"^(\d{1,2}/\d{1,2})(?:\s+(.*))?$")
AMOUNT_RE = re.compile(r"^-?[\d,]*\.\d{2}$")


def _extract_bank_account_label(text: str) -> str:
    upper = text.upper()
    bank = ""
    for b in (
        "BANCOLOMBIA",
        "BANCO DE OCCIDENTE",
        "BANCO DE BOGOTA",
        "BANCO DE BOGOTÁ",
        "DAVIVIENDA",
        "BBVA",
        "BANCO AV VILLAS",
        "BANCO POPULAR",
        "SCOTIABANK COLPATRIA",
        "BANCO AGRARIO",
        "ITAU",
        "ITAÚ",
    ):
        if b in upper:
            bank = b
            break

    tipo = ""
    if "AHORRO" in upper:
        tipo = "CUENTA DE AHORROS"
    elif "CORRIENTE" in upper:
        tipo = "CUENTA CORRIENTE"

    acct = ""
    m = re.search(
        r"(?:CUENTA(?:\s+DE\s+AHORROS|\s+CORRIENTE)?|N[UÚ]MERO(?:\s+DE\s+CUENTA)?|CTA\.?)\s*(?:NO\.?|NRO\.?|#|:)?\s*([0-9][0-9\-]{5,20})",
        upper,
    )
    if m:
        acct = m.group(1).strip()

    parts = [p for p in (bank, tipo, f"No. {acct}" if acct else "") if p]
    return " ".join(parts) if parts else "CUENTA BANCARIA"


def _build_result(movimientos: list[dict], saldo_anterior: Decimal, default_year: int, banco_cuenta: str = "CUENTA BANCARIA") -> dict:
    df_ext = pd.DataFrame(movimientos)
    if df_ext.empty:
        return {
            "df": df_ext,
            "saldo_anterior": float(saldo_anterior),
            "saldo_final_recalculado": float(saldo_anterior),
            "total_abonos": 0.0,
            "total_cargos": 0.0,
            "banco_cuenta": banco_cuenta,
        }
    return {
        "df": df_ext,
        "saldo_anterior": float(saldo_anterior),
        "saldo_final_recalculado": float(df_ext["saldo_recalculado"].iloc[-1]),
        "total_abonos": float(df_ext[df_ext["valor"] > 0]["valor"].sum()),
        "total_cargos": float(df_ext[df_ext["valor"] < 0]["valor"].sum()),
        "banco_cuenta": banco_cuenta,
    }


def _parse_pdf_extracto(content: bytes, default_year: int = 2026) -> dict:
    saldo_anterior = Decimal("0.00")
    banco_cuenta = "CUENTA BANCARIA"
    raw_items: list[dict] = []

    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages:
            text = page.extract_text(layout=True) or page.extract_text() or ""
            if banco_cuenta == "CUENTA BANCARIA" and text:
                banco_cuenta = _extract_bank_account_label(text)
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

    for item in raw_items:
        if parse_extracto_date(item["fecha_raw"], default_year=default_year) and len(item["amounts"]) >= 2:
            first_val = parse_cop_amount(item["amounts"][0])
            first_saldo = parse_cop_amount(item["amounts"][1])
            saldo_anterior = (first_saldo - first_val).quantize(Decimal("0.01"))
            break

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

    return _build_result(movimientos, saldo_anterior, default_year, banco_cuenta=banco_cuenta)


def parse_extracto_file(filename: str, content: bytes, default_year: int = 2026) -> dict:
    if not filename.lower().endswith(".pdf"):
        raise ValueError("Formato de extracto no soportado. Los extractos bancarios solo se permiten en formato .pdf")
    return _parse_pdf_extracto(content, default_year=default_year)
