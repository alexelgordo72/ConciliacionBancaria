from typing import Optional
from pydantic import BaseModel


class ReconciliationConfig(BaseModel):
    date_tolerance_days: int = 3
    include_text_candidates: bool = True
    min_text_score: float = 65.0
    opening_balance_extracto: Optional[float] = None
    opening_balance_auxiliar: Optional[float] = None
