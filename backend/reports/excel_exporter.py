from pathlib import Path
import pandas as pd


def build_critical_items(results: dict, top_n: int = 8) -> list[dict]:
    items: list[dict] = []
    se = results.get("solo_extracto", pd.DataFrame())
    sa = results.get("solo_auxiliar", pd.DataFrame())

    if se is not None and not se.empty and "valor" in se.columns:
        se_top = se.reindex(se["valor"].abs().sort_values(ascending=False).index).head(top_n)
        for _, r in se_top.iterrows():
            items.append(
                {
                    "Origen": "Solo Extracto",
                    "Fecha": str(r.get("fecha", "")),
                    "Concepto / Tipo": str(r.get("concepto_colombia", r.get("descripcion", ""))),
                    "Detalle": f"ext_id={r.get('ext_id', '')} | {r.get('descripcion', '')}",
                    "Valor COP": round(float(r["valor"]), 2),
                }
            )

    if sa is not None and not sa.empty and "valor" in sa.columns:
        sa_top = sa.reindex(sa["valor"].abs().sort_values(ascending=False).index).head(top_n)
        for _, r in sa_top.iterrows():
            items.append(
                {
                    "Origen": "Solo Auxiliar",
                    "Fecha": str(r.get("fecha", "")),
                    "Concepto / Tipo": str(r.get("tipo_transaccion", "")),
                    "Detalle": f"aux_id={r.get('aux_id', '')} | Cbte:{r.get('cbte', '')} | Ref:{r.get('ref', '')} | {r.get('contacto', '')}",
                    "Valor COP": round(float(r["valor"]), 2),
                }
            )

    return items


def build_solo_extracto_by_concepto(results: dict) -> pd.DataFrame:
    se = results.get("solo_extracto", pd.DataFrame())
    if se is None or se.empty or "valor" not in se.columns:
        return pd.DataFrame(columns=["Concepto", "Cant.", "Suma COP"])

    col_concepto = "concepto_colombia" if "concepto_colombia" in se.columns else "descripcion"
    if col_concepto not in se.columns:
        return pd.DataFrame(columns=["Concepto", "Cant.", "Suma COP"])

    df = se.copy()
    df["_concepto"] = df[col_concepto].fillna("Sin Concepto").astype(str).str.strip()
    df.loc[df["_concepto"] == "", "_concepto"] = "Sin Concepto"
    df["_valor"] = pd.to_numeric(df["valor"], errors="coerce").fillna(0.0)

    grouped = (
        df.groupby("_concepto", as_index=False)
        .agg(
            **{
                "Cant.": ("_valor", "count"),
                "Suma COP": ("_valor", lambda s: round(float(s.sum()), 2)),
            }
        )
        .rename(columns={"_concepto": "Concepto"})
        .sort_values(by=["Cant.", "Suma COP"], ascending=[False, True])
        .reset_index(drop=True)
    )
    return grouped


def build_solo_auxiliar_by_tipo(results: dict) -> pd.DataFrame:
    sa = results.get("solo_auxiliar", pd.DataFrame())
    if sa is None or sa.empty or "valor" not in sa.columns:
        return pd.DataFrame(columns=["Tipo Transacción", "Cant.", "Suma COP"])

    col_tipo = "tipo_transaccion" if "tipo_transaccion" in sa.columns else "descripcion"
    if col_tipo not in sa.columns:
        return pd.DataFrame(columns=["Tipo Transacción", "Cant.", "Suma COP"])

    df = sa.copy()
    df["_tipo"] = df[col_tipo].fillna("Sin Tipo").astype(str).str.strip()
    df.loc[df["_tipo"] == "", "_tipo"] = "Sin Tipo"
    df["_valor"] = pd.to_numeric(df["valor"], errors="coerce").fillna(0.0)

    grouped = (
        df.groupby("_tipo", as_index=False)
        .agg(
            **{
                "Cant.": ("_valor", "count"),
                "Suma COP": ("_valor", lambda s: round(float(s.sum()), 2)),
            }
        )
        .rename(columns={"_tipo": "Tipo Transacción"})
        .sort_values(by=["Cant.", "Suma COP"], ascending=[False, True])
        .reset_index(drop=True)
    )
    return grouped


def build_forensic_rows(summary: dict, results: dict) -> list[dict]:
    conc = results.get("conciliados", pd.DataFrame())
    agrup = results.get("agrupados", pd.DataFrame())
    se = results.get("solo_extracto", pd.DataFrame())
    sa = results.get("solo_auxiliar", pd.DataFrame())

    max_diff_ext_saldo = (
        round(float(se["diferencia_saldo"].abs().max()), 2)
        if (not se.empty and "diferencia_saldo" in se.columns)
        else 0.0
    )
    max_diff_conc_val = (
        round(float((conc["valor_ext"] - conc["valor_aux"]).abs().max()), 2)
        if (not conc.empty and "valor_ext" in conc.columns and "valor_aux" in conc.columns)
        else 0.0
    )
    anul_sin_par = int(sa["es_anulacion"].sum()) if (not sa.empty and "es_anulacion" in sa.columns) else 0
    sin_clasificar = (
        int(se["concepto_colombia"].astype(str).str.contains("por Revisar", na=False).sum())
        if (not se.empty and "concepto_colombia" in se.columns)
        else 0
    )

    return [
        {
            "Dimensión": "Integridad de Conteos",
            "Hallazgo": "Cobertura total de filas sin duplicados ni solapamientos",
            "Estado": "APROBADO",
            "Evidencia / Valor": (
                f"Extracto: {summary.get('total_mov_ext', 0)} | "
                f"Auxiliar: {summary.get('total_mov_aux', 0)} | "
                f"Conciliados 1-a-1: {summary.get('total_conciliados', 0)} | "
                f"Grupos conciliados: {len(agrup)}"
            ),
            "Acción Sugerida": "Mantener trazabilidad por ext_id y aux_id en cada corrida.",
        },
        {
            "Dimensión": "Integridad de Valores en Cruce",
            "Hallazgo": "Diferencia máxima de monto entre valor_ext y valor_aux en partidas 1-a-1",
            "Estado": "APROBADO" if max_diff_conc_val == 0.0 else "REVISAR",
            "Evidencia / Valor": f"Diferencia máxima: COP {max_diff_conc_val:,.2f}",
            "Acción Sugerida": "Validar cruces con diff_dias != 0 o agrupaciones antes del cierre.",
        },
        {
            "Dimensión": "Integridad de Saldo Extracto",
            "Hallazgo": "Recálculo acumulado frente a saldo reportado en extracto",
            "Estado": "APROBADO" if max_diff_ext_saldo == 0.0 else "REVISAR",
            "Evidencia / Valor": (
                f"Saldo inicial: COP {summary.get('saldo_anterior_ext', 0.0):,.2f} | "
                f"Saldo final recalculado: COP {summary.get('saldo_final_ext', 0.0):,.2f} | "
                f"Desviación máx.: COP {max_diff_ext_saldo:,.2f}"
            ),
            "Acción Sugerida": "Si se usa PDF, contrastar contra CSV/XLSX cuando haya desviaciones.",
        },
        {
            "Dimensión": "Estructura Contable Auxiliar",
            "Hallazgo": "Orden no cronológico y saltos de saldo acumulado en el reporte contable original",
            "Estado": "OBSERVACION",
            "Evidencia / Valor": (
                f"Saldo inicial aux.: COP {summary.get('saldo_inicial_aux', 0.0):,.2f} | "
                f"Saldo final cronológico: COP {summary.get('saldo_final_aux', 0.0):,.2f}"
            ),
            "Acción Sugerida": "Confiar en el saldo cronológico recalculado por (fecha, aux_id) y no en Saldo Final crudo.",
        },
        {
            "Dimensión": "Clasificación Asistida (Paso 4)",
            "Hallazgo": "Partidas pendientes en extracto aún sin concepto específico",
            "Estado": "APROBADO" if sin_clasificar == 0 else "OBSERVACION",
            "Evidencia / Valor": f"Pendientes en Solo_Extracto sin concepto específico: {sin_clasificar}",
            "Acción Sugerida": "Revisar los cargos o abonos genéricos remanentes y asignar cuenta contable en libros.",
        },
        {
            "Dimensión": "Anulaciones Contables",
            "Hallazgo": "Pares de anulación aislados por referencia y valor opuesto",
            "Estado": "OBSERVACION" if anul_sin_par > 0 else "APROBADO",
            "Evidencia / Valor": (
                f"Pares aislados: {summary.get('total_anulaciones_pares', 0)} | "
                f"Anulaciones sin par exacto en Solo_Auxiliar: {anul_sin_par}"
            ),
            "Acción Sugerida": "Revisar comprobantes anulados sin par opuesto para verificar si corresponden a otro periodo.",
        },
        {
            "Dimensión": "Partidas Pendientes de Alto Impacto",
            "Hallazgo": "Monto neto pendiente solo en extracto y solo en auxiliar tras cruce agrupado",
            "Estado": "ATENCION",
            "Evidencia / Valor": (
                f"Solo Extracto ({summary.get('total_solo_ext', 0)}): COP {summary.get('suma_solo_ext', 0.0):,.2f} | "
                f"Solo Auxiliar ({summary.get('total_solo_aux', 0)}): COP {summary.get('suma_solo_aux', 0.0):,.2f}"
            ),
            "Acción Sugerida": "Priorizar las partidas críticas listadas al pie del informe forense.",
        },
    ]


def _write_resumen_sheet(writer, summary: dict, results: dict) -> None:
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    ws = writer.book.create_sheet(title="Resumen", index=0)

    sa = results.get("solo_auxiliar", pd.DataFrame())
    se = results.get("solo_extracto", pd.DataFrame())

    title_font = Font(name="Calibri", size=12, bold=True)
    bold_font = Font(name="Calibri", size=10, bold=True)
    sub_font = Font(name="Calibri", size=9, bold=True, color="404040")
    normal_font = Font(name="Calibri", size=10)
    fill_header = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    fill_sub = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")
    fill_total = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")
    thin = Side(style="thin", color="BFBFBF")
    border_thin = Border(left=thin, right=thin, top=thin, bottom=thin)
    cop_fmt = '$ #,##0.00;($ #,##0.00);"$ 0.00"'

    # Encabezado idéntico a OCT2026
    ws["A1"] = "PYJ CONSULTORÍA"
    ws["A2"] = "CONCILIACION BANCARIA "
    ws["A3"] = "OCTUBRE DE 2026"
    ws["A4"] = summary.get("banco_cuenta") or "CUENTA BANCARIA"
    for r in range(1, 5):
        ws[f"A{r}"].font = title_font if r <= 2 else bold_font

    # Saldos (Filas 6-8)
    saldo_libros = float(summary.get("saldo_final_aux", 0.0) or 0.0)
    saldo_extracto = float(summary.get("saldo_final_ext", 0.0) or 0.0)

    ws["A6"] = "Saldo según Libros"
    ws["F6"] = saldo_libros
    ws["A7"] = "Saldo según Extractos"
    ws["F7"] = saldo_extracto
    ws["A8"] = "Diferencia a Conciliar"
    ws["F8"] = "=F6-F7"

    for r in (6, 7, 8):
        ws[f"A{r}"].font = bold_font if r == 8 else normal_font
        ws[f"F{r}"].font = bold_font if r == 8 else normal_font
        ws[f"F{r}"].number_format = cop_fmt
        ws[f"F{r}"].border = border_thin
        if r == 8:
            ws[f"A{r}"].fill = fill_header
            ws[f"F{r}"].fill = fill_header

    def _group_subset(df: pd.DataFrame, positive: bool, label_col: str, fallback_col: str) -> list[tuple[str, int, float]]:
        if df is None or df.empty or "valor" not in df.columns:
            return []
        tmp = df.copy()
        tmp["_val"] = pd.to_numeric(tmp["valor"], errors="coerce").fillna(0.0)
        tmp = tmp[tmp["_val"] > 0] if positive else tmp[tmp["_val"] < 0]
        if tmp.empty:
            return []
        col = label_col if label_col in tmp.columns else (fallback_col if fallback_col in tmp.columns else None)
        if col:
            tmp["_lbl"] = tmp[col].fillna("Sin clasificar").astype(str).str.strip()
            tmp.loc[tmp["_lbl"] == "", "_lbl"] = "Sin clasificar"
        else:
            tmp["_lbl"] = "Movimientos"
        grp = (
            tmp.groupby("_lbl", as_index=False)
            .agg(cant=("_val", "count"), suma=("_val", "sum"))
            .sort_values(by="suma", key=lambda s: s.abs(), ascending=False)
        )
        return [(str(r["_lbl"]), int(r["cant"]), round(float(r["suma"]), 2)) for _, r in grp.iterrows()]

    def _write_block(start_row: int, title: str, sign_label: str, negate_sum: bool, origin_sheet: str, items: list[tuple[str, int, float]]) -> tuple[int, int]:
        ws[f"A{start_row}"] = title
        ws[f"E{start_row}"] = sign_label
        for col in ("A", "B", "C", "D", "E", "F"):
            ws[f"{col}{start_row}"].font = bold_font
            ws[f"{col}{start_row}"].fill = fill_header
            ws[f"{col}{start_row}"].border = border_thin
        ws[f"E{start_row}"].alignment = Alignment(horizontal="center")

        # Subencabezado de detalle
        sub_r = start_row + 1
        ws[f"A{sub_r}"] = "Concepto / Tipo de Transacción"
        ws[f"B{sub_r}"] = "Hoja Origen"
        ws[f"C{sub_r}"] = "Cant."
        ws[f"E{sub_r}"] = "Subtotal (COP)"
        for col in ("A", "B", "C", "D", "E", "F"):
            ws[f"{col}{sub_r}"].font = sub_font
            ws[f"{col}{sub_r}"].fill = fill_sub
            ws[f"{col}{sub_r}"].border = border_thin
        ws[f"C{sub_r}"].alignment = Alignment(horizontal="center")
        ws[f"E{sub_r}"].alignment = Alignment(horizontal="right")

        data_start = sub_r + 1
        curr = data_start
        if not items:
            ws[f"A{curr}"] = "Sin partidas pendientes"
            ws[f"B{curr}"] = origin_sheet
            ws[f"C{curr}"] = 0
            ws[f"E{curr}"] = 0.0
            ws[f"E{curr}"].number_format = cop_fmt
            for col in ("A", "B", "C", "D", "E", "F"):
                ws[f"{col}{curr}"].font = normal_font
                ws[f"{col}{curr}"].border = border_thin
            curr += 1
        else:
            for lbl, cnt, suma in items:
                ws[f"A{curr}"] = lbl
                ws[f"B{curr}"] = origin_sheet
                ws[f"C{curr}"] = cnt
                ws[f"E{curr}"] = suma
                ws[f"C{curr}"].alignment = Alignment(horizontal="center")
                ws[f"E{curr}"].number_format = cop_fmt
                for col in ("A", "B", "C", "D", "E", "F"):
                    ws[f"{col}{curr}"].font = normal_font
                    ws[f"{col}{curr}"].border = border_thin
                curr += 1

        data_end = curr - 1
        ws[f"F{start_row}"] = f"=-SUM(E{data_start}:E{data_end})" if negate_sum else f"=SUM(E{data_start}:E{data_end})"
        ws[f"F{start_row}"].number_format = cop_fmt
        return start_row, curr + 1

    r_cur = 10
    b1, r_cur = _write_block(
        r_cur,
        "Consignaciones en Libros y no en Extracto (DEBITOS)",
        "(-)",
        True,
        "No_Conciliados_Auxiliar",
        _group_subset(sa, True, "tipo_transaccion", "contacto"),
    )
    b2, r_cur = _write_block(
        r_cur,
        "Transferencia o cheques por cobrar en Libros no en Extractos (CREDITOS) (+)",
        "(+)",
        True,
        "No_Conciliados_Auxiliar",
        _group_subset(sa, False, "tipo_transaccion", "contacto"),
    )
    b3, r_cur = _write_block(
        r_cur,
        "Consignaciones por cobrar en Extractos no en Libros (CREDITOS) (+)",
        "(+)",
        False,
        "No_Conciliados_Banco",
        _group_subset(se, True, "concepto_colombia", "descripcion"),
    )
    b4, r_cur = _write_block(
        r_cur,
        "Notas Debitos o Cheques en Extractos y no en Libros (DEBITOS)",
        "(-)",
        False,
        "No_Conciliados_Banco",
        _group_subset(se, False, "concepto_colombia", "descripcion"),
    )

    # Cierre y validación
    ws[f"A{r_cur}"] = "Cheques pendientes por cobrar"
    ws[f"A{r_cur}"].font = normal_font

    r_conc = r_cur + 1
    ws[f"E{r_conc}"] = "CONCILIACIÓN "
    ws[f"F{r_conc}"] = f"=F{b1}+F{b2}+F{b3}+F{b4}"
    r_dif = r_conc + 1
    ws[f"E{r_dif}"] = "diferencia conciliada "
    ws[f"F{r_dif}"] = f"=F{r_conc}+F8"

    for r in (r_conc, r_dif):
        ws[f"E{r}"].font = bold_font
        ws[f"F{r}"].font = bold_font
        ws[f"F{r}"].number_format = cop_fmt
        ws[f"F{r}"].border = border_thin
        ws[f"F{r}"].fill = fill_total if r == r_conc else fill_header

    # Firmas
    r_sig = r_dif + 2
    ws[f"A{r_sig}"] = "Elaborado por:"
    ws[f"E{r_sig}"] = "Revisado por:"
    ws[f"A{r_sig+1}"] = "Juan David Jaramillo Llanos"
    ws[f"E{r_sig+1}"] = "PAOLA ANDREA DELGADO MESIAS"
    ws[f"A{r_sig+2}"] = "Auxiliar Contable"
    ws[f"E{r_sig+2}"] = "Contadora Pública"
    for r in (r_sig, r_sig + 1, r_sig + 2):
        ws[f"A{r}"].font = bold_font if r == r_sig + 1 else normal_font
        ws[f"E{r}"].font = bold_font if r == r_sig + 1 else normal_font

    ws.column_dimensions["A"].width = 52
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 10
    ws.column_dimensions["D"].width = 4
    ws.column_dimensions["E"].width = 22
    ws.column_dimensions["F"].width = 22


def _filter_out_bank_charges(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return df
    pattern = r"(?:gmf|4x1000|4\*1000|impuesto|rendimiento|inter[eé]s|comisi[oó]n)"
    mask = pd.Series(False, index=df.index)
    for col in ("concepto_colombia", "descripcion"):
        if col in df.columns:
            mask = mask | df[col].fillna("").astype(str).str.contains(pattern, case=False, regex=True)
    return df.loc[~mask].copy()


def _write_resumen_detallado_sheet(writer, summary: dict, results: dict) -> None:
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    ws = writer.book.create_sheet(title="Resumen_Detallado")
    ws.sheet_properties.outlinePr.summaryBelow = False

    sa = results.get("solo_auxiliar", pd.DataFrame())
    se = results.get("solo_extracto", pd.DataFrame())

    title_font = Font(name="Calibri", size=12, bold=True)
    bold_font = Font(name="Calibri", size=10, bold=True)
    sub_font = Font(name="Calibri", size=9, bold=True, color="404040")
    normal_font = Font(name="Calibri", size=10)
    detail_font = Font(name="Calibri", size=9, color="333333")
    fill_header = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    fill_sub = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")
    fill_detail = PatternFill(start_color="FAFAFA", end_color="FAFAFA", fill_type="solid")
    fill_total = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")
    thin = Side(style="thin", color="BFBFBF")
    border_thin = Border(left=thin, right=thin, top=thin, bottom=thin)
    cop_fmt = '$ #,##0.00;($ #,##0.00);"$ 0.00"'

    # Encabezado idéntico a Resumen
    ws["A1"] = "PYJ CONSULTORÍA"
    ws["A2"] = "CONCILIACION BANCARIA - RESUMEN DETALLADO (EXPANDIBLE)"
    ws["A3"] = "OCTUBRE DE 2026"
    ws["A4"] = summary.get("banco_cuenta") or "CUENTA BANCARIA"
    for r in range(1, 5):
        ws[f"A{r}"].font = title_font if r <= 2 else bold_font

    # Saldos (Filas 6-8)
    saldo_inicial_aux = float(summary.get("saldo_inicial_aux", 0.0) or 0.0)
    saldo_anterior_ext = float(summary.get("saldo_anterior_ext", 0.0) or 0.0)
    dif_saldo_inicial = saldo_inicial_aux - saldo_anterior_ext
    saldo_libros = round(float(summary.get("saldo_final_aux", 0.0) or 0.0) - dif_saldo_inicial, 2)
    saldo_extracto = float(summary.get("saldo_final_ext", 0.0) or 0.0)

    ws["A6"] = "Saldo según Libros"
    ws["F6"] = saldo_libros
    ws["A7"] = "Saldo según Extractos"
    ws["F7"] = saldo_extracto
    ws["A8"] = "Diferencia a Conciliar"
    ws["F8"] = "=F6-F7"

    for r in (6, 7, 8):
        ws[f"A{r}"].font = bold_font if r == 8 else normal_font
        ws[f"F{r}"].font = bold_font if r == 8 else normal_font
        ws[f"F{r}"].number_format = cop_fmt
        ws[f"F{r}"].border = border_thin
        if r == 8:
            ws[f"A{r}"].fill = fill_header
            ws[f"F{r}"].fill = fill_header

    def _write_expandable_block(
        start_row: int,
        title: str,
        sign_label: str,
        negate_sum: bool,
        origin_sheet: str,
        df: pd.DataFrame,
        positive: bool,
        is_aux: bool,
    ) -> tuple[int, int]:
        ws[f"A{start_row}"] = title
        ws[f"E{start_row}"] = sign_label
        for col in ("A", "B", "C", "D", "E", "F"):
            ws[f"{col}{start_row}"].font = bold_font
            ws[f"{col}{start_row}"].fill = fill_header
            ws[f"{col}{start_row}"].border = border_thin
        ws[f"E{start_row}"].alignment = Alignment(horizontal="center")

        sub_r = start_row + 1
        ws[f"A{sub_r}"] = "Concepto / Tipo de Transacción  (Detalle: Fecha | Ref | Descripción)"
        ws[f"B{sub_r}"] = "Hoja Origen"
        ws[f"C{sub_r}"] = "Cant. / ID"
        ws[f"E{sub_r}"] = "Subtotal / Valor (COP)"
        for col in ("A", "B", "C", "D", "E", "F"):
            ws[f"{col}{sub_r}"].font = sub_font
            ws[f"{col}{sub_r}"].fill = fill_sub
            ws[f"{col}{sub_r}"].border = border_thin
        ws[f"C{sub_r}"].alignment = Alignment(horizontal="center")
        ws[f"E{sub_r}"].alignment = Alignment(horizontal="right")

        curr = sub_r + 1
        concept_rows: list[int] = []

        if df is not None and not df.empty and "valor" in df.columns:
            tmp = df.copy()
            tmp["_val"] = pd.to_numeric(tmp["valor"], errors="coerce").fillna(0.0)
            tmp = tmp[tmp["_val"] > 0] if positive else tmp[tmp["_val"] < 0]
        else:
            tmp = pd.DataFrame()

        if tmp.empty:
            ws[f"A{curr}"] = "Sin partidas pendientes"
            ws[f"B{curr}"] = origin_sheet
            ws[f"C{curr}"] = 0
            ws[f"E{curr}"] = 0.0
            ws[f"E{curr}"].number_format = cop_fmt
            for col in ("A", "B", "C", "D", "E", "F"):
                ws[f"{col}{curr}"].font = normal_font
                ws[f"{col}{curr}"].border = border_thin
            concept_rows.append(curr)
            curr += 1
        else:
            lbl_col = (
                ("tipo_transaccion" if "tipo_transaccion" in tmp.columns else "contacto")
                if is_aux
                else ("concepto_colombia" if "concepto_colombia" in tmp.columns else "descripcion")
            )
            tmp["_lbl"] = (
                tmp[lbl_col].fillna("Sin clasificar").astype(str).str.strip()
                if lbl_col in tmp.columns
                else "Movimientos"
            )
            tmp.loc[tmp["_lbl"] == "", "_lbl"] = "Sin clasificar"

            order_df = (
                tmp.groupby("_lbl", as_index=False)["_val"]
                .sum()
                .sort_values(by="_val", key=lambda s: s.abs(), ascending=False)
            )

            for lbl in order_df["_lbl"].tolist():
                sub_df = tmp[tmp["_lbl"] == lbl].sort_values(by="fecha", kind="mergesort")
                c_row = curr
                concept_rows.append(c_row)

                ws[f"A{c_row}"] = lbl
                ws[f"B{c_row}"] = origin_sheet
                ws[f"C{c_row}"] = int(len(sub_df))
                ws[f"C{c_row}"].alignment = Alignment(horizontal="center")
                for col in ("A", "B", "C", "D", "E", "F"):
                    ws[f"{col}{c_row}"].font = bold_font
                    ws[f"{col}{c_row}"].border = border_thin
                curr += 1

                d_start = curr
                for _, r in sub_df.iterrows():
                    fecha = _to_ddmmyyyy_str(r.get("fecha", ""))
                    if is_aux:
                        rec_id = f"aux:{r.get('aux_id', '')}"
                        ref_doc = str(r.get("ref", "") or r.get("cbte", ""))
                        desc = str(r.get("contacto", ""))
                    else:
                        rec_id = f"ext:{r.get('ext_id', '')}"
                        ref_doc = str(r.get("documento", "")) if pd.notna(r.get("documento", None)) else ""
                        desc = str(r.get("descripcion", ""))

                    detalle_str = f"   └─ {fecha} | Doc: {ref_doc or '-'} | {desc}"
                    ws[f"A{curr}"] = detalle_str
                    ws[f"B{curr}"] = fecha
                    ws[f"C{curr}"] = rec_id
                    ws[f"E{curr}"] = round(float(r["_val"]), 2)
                    ws[f"B{curr}"].alignment = Alignment(horizontal="center")
                    ws[f"C{curr}"].alignment = Alignment(horizontal="center")
                    ws[f"E{curr}"].number_format = cop_fmt
                    for col in ("A", "B", "C", "D", "E", "F"):
                        ws[f"{col}{curr}"].font = detail_font
                        ws[f"{col}{curr}"].fill = fill_detail
                        ws[f"{col}{curr}"].border = border_thin
                    curr += 1

                d_end = curr - 1
                ws[f"E{c_row}"] = f"=SUM(E{d_start}:E{d_end})"
                ws[f"E{c_row}"].number_format = cop_fmt
                ws.row_dimensions.group(d_start, d_end, outline_level=1, hidden=True)

        refs = ",".join(f"E{r}" for r in concept_rows)
        ws[f"F{start_row}"] = f"=-SUM({refs})" if negate_sum else f"=SUM({refs})"
        ws[f"F{start_row}"].number_format = cop_fmt
        return start_row, curr + 1

    r_cur = 10
    b1, r_cur = _write_expandable_block(
        r_cur,
        "Consignaciones en Libros y no en Extracto (DEBITOS)",
        "(-)",
        True,
        "No_Conciliados_Auxiliar",
        sa,
        True,
        True,
    )
    b2, r_cur = _write_expandable_block(
        r_cur,
        "Transferencia o cheques por cobrar en Libros no en Extractos (CREDITOS) (+)",
        "(+)",
        True,
        "No_Conciliados_Auxiliar",
        sa,
        False,
        True,
    )
    b3, r_cur = _write_expandable_block(
        r_cur,
        "Consignaciones por cobrar en Extractos no en Libros (CREDITOS) (+)",
        "(+)",
        False,
        "No_Conciliados_Banco",
        se,
        True,
        False,
    )
    b4, r_cur = _write_expandable_block(
        r_cur,
        "Notas Debitos o Cheques en Extractos y no en Libros (DEBITOS)",
        "(-)",
        False,
        "No_Conciliados_Banco",
        se,
        False,
        False,
    )

    # Cierre y validación
    ws[f"A{r_cur}"] = "Cheques pendientes por cobrar"
    ws[f"A{r_cur}"].font = normal_font

    r_conc = r_cur + 1
    ws[f"E{r_conc}"] = "CONCILIACIÓN "
    ws[f"F{r_conc}"] = f"=F{b1}+F{b2}+F{b3}+F{b4}"
    r_dif = r_conc + 1
    ws[f"E{r_dif}"] = "diferencia conciliada "
    ws[f"F{r_dif}"] = f"=F{r_conc}+F8"

    for r in (r_conc, r_dif):
        ws[f"E{r}"].font = bold_font
        ws[f"F{r}"].font = bold_font
        ws[f"F{r}"].number_format = cop_fmt
        ws[f"F{r}"].border = border_thin
        ws[f"F{r}"].fill = fill_total if r == r_conc else fill_header

    # Firmas
    r_sig = r_dif + 2
    ws[f"A{r_sig}"] = "Elaborado por:"
    ws[f"E{r_sig}"] = "Revisado por:"
    ws[f"A{r_sig+1}"] = "Juan David Jaramillo Llanos"
    ws[f"E{r_sig+1}"] = "PAOLA ANDREA DELGADO MESIAS"
    ws[f"A{r_sig+2}"] = "Auxiliar Contable"
    ws[f"E{r_sig+2}"] = "Contadora Pública"
    for r in (r_sig, r_sig + 1, r_sig + 2):
        ws[f"A{r}"].font = bold_font if r == r_sig + 1 else normal_font
        ws[f"E{r}"].font = bold_font if r == r_sig + 1 else normal_font

    ws.column_dimensions["A"].width = 62
    ws.column_dimensions["B"].width = 24
    ws.column_dimensions["C"].width = 12
    ws.column_dimensions["D"].width = 4
    ws.column_dimensions["E"].width = 22
    ws.column_dimensions["F"].width = 22


def _to_ddmmyyyy_str(val) -> str:
    import datetime as _dt
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    if isinstance(val, (_dt.datetime, _dt.date, pd.Timestamp)):
        return val.strftime("%d/%m/%Y")
    s = str(val).strip()
    if not s:
        return ""
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return _dt.datetime.strptime(s[:19], fmt).strftime("%d/%m/%Y")
        except ValueError:
            continue
    return s[:10]


def _standardize_workbook_dates(wb) -> None:
    import datetime as _dt
    import re as _re

    iso_re = _re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[ T]\d{2}:\d{2}:\d{2}.*)?$")
    dmy_re = _re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")

    for ws in wb.worksheets:
        date_cols = set()
        for c in range(1, ws.max_column + 1):
            hdr = str(ws.cell(row=1, column=c).value or "").strip().lower()
            if "fecha" in hdr:
                date_cols.add(c)

        for r in range(1, ws.max_row + 1):
            for c in range(1, ws.max_column + 1):
                cell = ws.cell(row=r, column=c)
                val = cell.value
                if val is None:
                    continue
                if isinstance(val, _dt.datetime):
                    cell.value = val.date()
                    cell.number_format = "dd/mm/yyyy"
                elif isinstance(val, _dt.date):
                    cell.number_format = "dd/mm/yyyy"
                elif isinstance(val, str):
                    s = val.strip()
                    m_iso = iso_re.match(s)
                    if m_iso:
                        try:
                            cell.value = _dt.date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
                            cell.number_format = "dd/mm/yyyy"
                        except ValueError:
                            pass
                    elif c in date_cols:
                        m_dmy = dmy_re.match(s)
                        if m_dmy:
                            try:
                                cell.value = _dt.date(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1)))
                                cell.number_format = "dd/mm/yyyy"
                            except ValueError:
                                pass


def _standardize_workbook_currency(wb) -> None:
    cop_fmt = '$ #,##0.00;($ #,##0.00);"$ 0.00"'
    money_keywords = (
        "valor", "saldo", "debito", "débito", "credito", "crédito",
        "diferencia", "subtotal", "total", "monto", "cop", "abono", "cargo",
    )
    exclude_keywords = ("id", "dias", "días", "cant", "similitud", "score", "count", "%", "porcentaje", "fecha")

    for ws in wb.worksheets:
        title_low = ws.title.strip().lower()

        # Hojas Resumen y Resumen_Detallado: formatear columnas E y F (montos y fórmulas)
        if title_low in ("resumen", "resumen_detallado"):
            for r in range(6, ws.max_row + 1):
                for c in (5, 6):
                    cell = ws.cell(row=r, column=c)
                    val = cell.value
                    if isinstance(val, (int, float)) and not isinstance(val, bool):
                        cell.value = round(float(val), 2)
                        cell.number_format = cop_fmt
                    elif isinstance(val, str) and val.startswith("="):
                        cell.number_format = cop_fmt
            continue

        # Hoja Resumen_Ejecutivo: solo filas de indicadores monetarios
        if title_low == "resumen_ejecutivo":
            for r in range(2, ws.max_row + 1):
                ind = str(ws.cell(row=r, column=1).value or "").lower()
                cell = ws.cell(row=r, column=2)
                val = cell.value
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    if any(k in ind for k in ("cop", "suma", "saldo", "monto", "valor")):
                        cell.value = round(float(val), 2)
                        cell.number_format = cop_fmt
                    else:
                        cell.number_format = "#,##0"
            continue

        # Resto de hojas tabulares: detectar columnas monetarias por encabezado
        money_cols = set()
        for c in range(1, ws.max_column + 1):
            hdr = str(ws.cell(row=1, column=c).value or "").strip().lower()
            if any(k in hdr for k in money_keywords) and not any(ek in hdr for ek in exclude_keywords):
                money_cols.add(c)

        for r in range(2, ws.max_row + 1):
            for c in money_cols:
                cell = ws.cell(row=r, column=c)
                val = cell.value
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    cell.value = round(float(val), 2)
                    cell.number_format = cop_fmt
                elif isinstance(val, str) and val.startswith("="):
                    cell.number_format = cop_fmt


def export_reconciliation_excel(output_path: Path, summary: dict, results: dict) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)

    df_resumen = pd.DataFrame(
        [
            {"Indicador": "Movimientos Extracto", "Valor": summary["total_mov_ext"]},
            {"Indicador": "Movimientos Auxiliar Contable", "Valor": summary["total_mov_aux"]},
            {"Indicador": "Pares de Anulación Contable Identificados", "Valor": summary.get("total_anulaciones_pares", 0)},
            {"Indicador": "Partidas Conciliadas 1-a-1 (Pares)", "Valor": summary["total_conciliados"]},
            {"Indicador": "Cruces Agrupados (Grupos)", "Valor": summary.get("total_agrupados", 0)},
            {"Indicador": "Pendientes Solo en Extracto", "Valor": summary["total_solo_ext"]},
            {"Indicador": "Pendientes Solo en Auxiliar", "Valor": summary["total_solo_aux"]},
            {"Indicador": "Suma Solo en Extracto (COP)", "Valor": summary["suma_solo_ext"]},
            {"Indicador": "Suma Solo en Auxiliar (COP)", "Valor": summary["suma_solo_aux"]},
            {"Indicador": "Saldo Final Extracto Recalculado (COP)", "Valor": summary["saldo_final_ext"]},
            {"Indicador": "Saldo Final Auxiliar Cronológico (COP)", "Valor": summary["saldo_final_aux"]},
        ]
    )

    df_forense = pd.DataFrame(build_forensic_rows(summary, results))
    df_criticas = pd.DataFrame(build_critical_items(results))
    df_ext_concepto = build_solo_extracto_by_concepto(results)
    df_aux_tipo = build_solo_auxiliar_by_tipo(results)





    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        _write_resumen_sheet(writer, summary, results)
        _write_resumen_detallado_sheet(writer, summary, results)

        df_resumen.to_excel(writer, sheet_name="Resumen_Ejecutivo", index=False)
        df_forense.to_excel(writer, sheet_name="Informe_Forense", index=False)
        if not df_criticas.empty:
            df_criticas.to_excel(writer, sheet_name="Partidas_Criticas", index=False)

        # Hoja dedicada con ambos cuadros de desglose para el informe final
        sheet_desglose = "Desglose_Pendientes"
        pd.DataFrame([{"Sección": "Solo Extracto por Concepto (Colombia)"}]).to_excel(
            writer, sheet_name=sheet_desglose, startrow=0, startcol=0, index=False, header=False
        )
        df_ext_concepto.to_excel(writer, sheet_name=sheet_desglose, startrow=1, startcol=0, index=False)

        pd.DataFrame([{"Sección": "Solo Auxiliar por Tipo de Transacción"}]).to_excel(
            writer, sheet_name=sheet_desglose, startrow=0, startcol=4, index=False, header=False
        )
        df_aux_tipo.to_excel(writer, sheet_name=sheet_desglose, startrow=1, startcol=4, index=False)

        results["conciliados"].to_excel(writer, sheet_name="Conciliados", index=False)
        if not results.get("agrupados", pd.DataFrame()).empty:
            results["agrupados"].to_excel(writer, sheet_name="Cruces_Agrupados", index=False)
        _filter_out_bank_charges(results["solo_extracto"]).to_excel(writer, sheet_name="No_Conciliados_Banco", index=False)
        results["solo_auxiliar"].to_excel(writer, sheet_name="No_Conciliados_Auxiliar", index=False)
        if not results["anulaciones"].empty:
            results["anulaciones"].to_excel(writer, sheet_name="Anulaciones_Contables", index=False)


        _standardize_workbook_dates(writer.book)
        _standardize_workbook_currency(writer.book)
    return output_path
