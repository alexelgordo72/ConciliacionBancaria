from datetime import datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Optional
import pandas as pd


def parse_cop_amount(value) -> Decimal:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return Decimal("0.00")
    s = str(value).strip().replace('"', "").replace("$", "").replace(" ", "")
    if not s or s == ".00":
        return Decimal("0.00")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        if len(parts) == 2 and len(parts[1]) == 2:
            s = f"{parts[0].replace('.', '')}.{parts[1]}"
        else:
            s = s.replace(",", "")
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        cleaned = re.sub(r"[^0-9.-]", "", s)
        return Decimal(cleaned or "0.00").quantize(Decimal("0.01"))


def parse_extracto_date(raw_date: str, default_year: int = 2026):
    if raw_date is None:
        return None
    s = str(raw_date).strip()
    m = re.match(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?$", s)
    if not m:
        return None
    day = int(m.group(1))
    month = int(m.group(2))
    year_raw = m.group(3)
    if year_raw:
        year = int(year_raw) + (2000 if len(year_raw) == 2 else 0)
    else:
        year = default_year
    try:
        return datetime(year, month, day).date()
    except ValueError:
        return None


def parse_aux_date(raw_date):
    if raw_date is None or (isinstance(raw_date, float) and pd.isna(raw_date)):
        return None
    dt = pd.to_datetime(str(raw_date).strip(), dayfirst=True, errors="coerce")
    if pd.isna(dt):
        return None
    return dt.date()


def clean_text(text) -> str:
    if text is None or (isinstance(text, float) and pd.isna(text)):
        return ""
    s = str(text).replace("\ufffd", " ").replace("¥", "Ñ")
    return re.sub(r"\s+", " ", s).strip()
