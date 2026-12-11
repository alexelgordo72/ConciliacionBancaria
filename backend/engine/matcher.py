from itertools import combinations
import pandas as pd
from rapidfuzz import fuzz
from backend.engine.colombia_rules import classify_bank_item


def _extract_annulment_pairs(aux: pd.DataFrame) -> tuple[pd.DataFrame, set[int]]:
    anul_pairs = []
    used_indices: set[int] = set()
    anul_rows = aux[aux["es_anulacion"] == True]

    for a_idx, r in anul_rows.iterrows():
        if a_idx in used_indices:
            continue
        ref_val = str(r.get("ref", "")).strip()
        target_val = round(-float(r["valor"]), 2)
        if not ref_val:
            continue
        candidates = aux[
            (~aux.index.isin(used_indices))
            & (aux["es_anulacion"] == False)
            & (aux["ref"].astype(str).str.strip() == ref_val)
            & ((aux["valor"].round(2) - target_val).abs() < 0.01)
        ]
        if not candidates.empty:
            orig_idx = candidates.index[0]
            orig_row = aux.loc[orig_idx]
            used_indices.add(a_idx)
            used_indices.add(orig_idx)
            anul_pairs.append(
                {
                    "ref": ref_val,
                    "fecha_original": str(orig_row["fecha"]),
                    "cbte_original": orig_row["cbte"],
                    "tipo_original": orig_row["tipo_transaccion"],
                    "valor_original": orig_row["valor"],
                    "fecha_anulacion": str(r["fecha"]),
                    "cbte_anulacion": r["cbte"],
                    "tipo_anulacion": r["tipo_transaccion"],
                    "valor_anulacion": r["valor"],
                }
            )

    return pd.DataFrame(anul_pairs), used_indices


def _find_grouped_matches(
    rem_ext: pd.DataFrame,
    rem_aux: pd.DataFrame,
    ext_matched: set[int],
    aux_matched: set[int],
    tolerance_days: int = 3,
    max_group_size: int = 4,
    max_pool_size: int = 12,
) -> list[dict]:
    grouped_rows: list[dict] = []

    # 1. Many-to-one: varios movimientos del extracto suman 1 registro del auxiliar
    for a_idx, a_row in rem_aux.iterrows():
        if a_idx in aux_matched:
            continue
        target = round(float(a_row["valor"]), 2)
        if target == 0.0:
            continue

        pool = rem_ext[
            (~rem_ext.index.isin(ext_matched))
            & ((rem_ext["valor"] > 0) == (target > 0))
            & ((rem_ext["fecha"] - a_row["fecha"]).abs().apply(lambda d: d.days) <= tolerance_days)
        ]
        pool_ids = list(pool.index)
        if len(pool_ids) < 2 or len(pool_ids) > max_pool_size:
            continue

        matched_comb = None
        for r_len in range(2, min(max_group_size, len(pool_ids)) + 1):
            for comb in combinations(pool_ids, r_len):
                s = round(float(rem_ext.loc[list(comb), "valor"].sum()), 2)
                if abs(s - target) < 0.01:
                    matched_comb = list(comb)
                    break
            if matched_comb is not None:
                break

        if matched_comb is not None:
            ext_matched.update(matched_comb)
            aux_matched.add(a_idx)
            sub_ext = rem_ext.loc[matched_comb]
            grouped_rows.append(
                {
                    "tipo_agrupacion": "VARIOS_EXTRACTO_A_UNO_AUXILIAR",
                    "confianza": 85.0,
                    "cantidad_ext": len(matched_comb),
                    "cantidad_aux": 1,
                    "ext_ids": ",".join(str(x) for x in sub_ext["ext_id"].tolist()),
                    "fechas_ext": ",".join(str(x) for x in sub_ext["fecha"].tolist()),
                    "descripciones_ext": " | ".join(str(x) for x in sub_ext["descripcion"].tolist()),
                    "monto_agrupado": target,
                    "aux_ids": str(a_row["aux_id"]),
                    "fechas_aux": str(a_row["fecha"]),
                    "detalle_aux": f"{a_row['tipo_transaccion']} ({a_row['contacto']}) Ref:{a_row['ref']} Cbte:{a_row['cbte']}",
                }
            )

    # 2. One-to-many: 1 movimiento del extracto equivale a la suma de varios registros del auxiliar
    for e_idx, e_row in rem_ext.iterrows():
        if e_idx in ext_matched:
            continue
        target = round(float(e_row["valor"]), 2)
        if target == 0.0:
            continue

        pool = rem_aux[
            (~rem_aux.index.isin(aux_matched))
            & ((rem_aux["valor"] > 0) == (target > 0))
            & ((rem_aux["fecha"] - e_row["fecha"]).abs().apply(lambda d: d.days) <= tolerance_days)
        ]
        pool_ids = list(pool.index)
        if len(pool_ids) < 2 or len(pool_ids) > max_pool_size:
            continue

        matched_comb = None
        for r_len in range(2, min(max_group_size, len(pool_ids)) + 1):
            for comb in combinations(pool_ids, r_len):
                s = round(float(rem_aux.loc[list(comb), "valor"].sum()), 2)
                if abs(s - target) < 0.01:
                    matched_comb = list(comb)
                    break
            if matched_comb is not None:
                break

        if matched_comb is not None:
            aux_matched.update(matched_comb)
            ext_matched.add(e_idx)
            sub_aux = rem_aux.loc[matched_comb]
            detalles = [
                f"{r['tipo_transaccion']} (Ref:{r['ref']}/Cbte:{r['cbte']}:{r['valor']})"
                for _, r in sub_aux.iterrows()
            ]
            grouped_rows.append(
                {
                    "tipo_agrupacion": "UNO_EXTRACTO_A_VARIOS_AUXILIAR",
                    "confianza": 85.0,
                    "cantidad_ext": 1,
                    "cantidad_aux": len(matched_comb),
                    "ext_ids": str(e_row["ext_id"]),
                    "fechas_ext": str(e_row["fecha"]),
                    "descripciones_ext": e_row["descripcion"],
                    "monto_agrupado": target,
                    "aux_ids": ",".join(str(x) for x in sub_aux["aux_id"].tolist()),
                    "fechas_aux": ",".join(str(x) for x in sub_aux["fecha"].tolist()),
                    "detalle_aux": " | ".join(detalles),
                }
            )

    return grouped_rows


def run_reconciliation(
    df_ext: pd.DataFrame,
    df_aux: pd.DataFrame,
    tolerance_days: int = 3,
    min_score: float = 65.0,
    separate_annulments: bool = True,
    enable_grouped_matching: bool = True,
) -> dict:
    ext = df_ext.copy()
    aux = df_aux.copy()
    ext["concepto_colombia"] = ext.apply(lambda r: classify_bank_item(r["descripcion"], r["valor"]), axis=1)

    if separate_annulments:
        df_anulaciones, excluded_aux = _extract_annulment_pairs(aux)
    else:
        df_anulaciones, excluded_aux = pd.DataFrame(), set()

    ext_matched: set[int] = set()
    aux_matched: set[int] = set(excluded_aux)
    matches = []

    aux_by_amount: dict[float, list[int]] = {}
    for a_idx, row in aux.iterrows():
        if a_idx in aux_matched:
            continue
        aux_by_amount.setdefault(round(float(row["valor"]), 2), []).append(a_idx)

    # Etapa 1: Cruce exacto 1-a-1 por fecha y valor
    for e_idx, e_row in ext.iterrows():
        amt = round(float(e_row["valor"]), 2)
        for a_idx in aux_by_amount.get(amt, []):
            if a_idx in aux_matched:
                continue
            if aux.loc[a_idx, "fecha"] == e_row["fecha"]:
                ext_matched.add(e_idx)
                aux_matched.add(a_idx)
                a_row = aux.loc[a_idx]
                matches.append(
                    {
                        "regla": "EXACTO_FECHA_VALOR",
                        "confianza": 100.0,
                        "diff_dias": 0,
                        "ext_id": e_row["ext_id"],
                        "fecha_ext": str(e_row["fecha"]),
                        "descripcion_ext": e_row["descripcion"],
                        "concepto_colombia": e_row["concepto_colombia"],
                        "valor_ext": e_row["valor"],
                        "aux_id": a_row["aux_id"],
                        "fecha_aux": str(a_row["fecha"]),
                        "tipo_transaccion_aux": a_row["tipo_transaccion"],
                        "contacto_aux": a_row["contacto"],
                        "ref_aux": a_row["ref"],
                        "cbte_aux": a_row["cbte"],
                        "valor_aux": a_row["valor"],
                    }
                )
                break

    # Etapa 2: Cruce 1-a-1 por valor dentro de ventana de días
    for e_idx, e_row in ext.iterrows():
        if e_idx in ext_matched:
            continue
        amt = round(float(e_row["valor"]), 2)
        best_a = None
        best_abs_diff = None
        best_signed_diff = 0
        for a_idx in aux_by_amount.get(amt, []):
            if a_idx in aux_matched:
                continue
            diff_days = (aux.loc[a_idx, "fecha"] - e_row["fecha"]).days
            if abs(diff_days) <= tolerance_days:
                if best_abs_diff is None or abs(diff_days) < best_abs_diff:
                    best_abs_diff = abs(diff_days)
                    best_signed_diff = diff_days
                    best_a = a_idx

        if best_a is not None:
            ext_matched.add(e_idx)
            aux_matched.add(best_a)
            a_row = aux.loc[best_a]
            matches.append(
                {
                    "regla": f"VENTANA_{tolerance_days}D_VALOR",
                    "confianza": round(max(75.0, 95.0 - best_abs_diff * 5.0), 1),
                    "diff_dias": best_signed_diff,
                    "ext_id": e_row["ext_id"],
                    "fecha_ext": str(e_row["fecha"]),
                    "descripcion_ext": e_row["descripcion"],
                    "concepto_colombia": e_row["concepto_colombia"],
                    "valor_ext": e_row["valor"],
                    "aux_id": a_row["aux_id"],
                    "fecha_aux": str(a_row["fecha"]),
                    "tipo_transaccion_aux": a_row["tipo_transaccion"],
                    "contacto_aux": a_row["contacto"],
                    "ref_aux": a_row["ref"],
                    "cbte_aux": a_row["cbte"],
                    "valor_aux": a_row["valor"],
                }
            )

    # Etapa 3: Cruces agrupados (many-to-one y one-to-many)
    rem_ext_pre = ext.loc[~ext.index.isin(ext_matched)].copy()
    rem_aux_pre = aux.loc[~aux.index.isin(aux_matched)].copy()
    if enable_grouped_matching:
        grouped_list = _find_grouped_matches(
            rem_ext_pre,
            rem_aux_pre,
            ext_matched=ext_matched,
            aux_matched=aux_matched,
            tolerance_days=tolerance_days,
        )
    else:
        grouped_list = []

    df_agrupados = pd.DataFrame(grouped_list)
    solo_extracto = ext.loc[~ext.index.isin(ext_matched)].copy()
    solo_auxiliar = aux.loc[~aux.index.isin(aux_matched)].sort_values(by=["fecha", "aux_id"], kind="mergesort").copy()

    candidatos = []
    for e_idx, e_row in solo_extracto.iterrows():
        amt = round(float(e_row["valor"]), 2)
        for a_idx in aux_by_amount.get(amt, []):
            if a_idx in aux_matched:
                continue
            a_row = aux.loc[a_idx]
            diff_days = (a_row["fecha"] - e_row["fecha"]).days
            aux_text = f"{a_row['tipo_transaccion']} {a_row['contacto']} {a_row['ref']}".strip()
            score = fuzz.token_set_ratio(e_row["descripcion"].upper(), aux_text.upper())
            if score >= min_score or abs(diff_days) > tolerance_days:
                candidatos.append(
                    {
                        "ext_id": e_row["ext_id"],
                        "aux_id": a_row["aux_id"],
                        "fecha_ext": str(e_row["fecha"]),
                        "fecha_aux": str(a_row["fecha"]),
                        "diff_dias": diff_days,
                        "valor": e_row["valor"],
                        "similitud_texto": round(float(score), 1),
                        "descripcion_ext": e_row["descripcion"],
                        "detalle_aux": aux_text,
                    }
                )

    return {
        "conciliados": pd.DataFrame(matches),
        "agrupados": df_agrupados,
        "solo_extracto": solo_extracto,
        "solo_auxiliar": solo_auxiliar,
        "candidatos": pd.DataFrame(candidatos),
        "anulaciones": df_anulaciones,
    }
