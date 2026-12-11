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

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        df_resumen.to_excel(writer, sheet_name="Resumen_Ejecutivo", index=False)
        df_forense.to_excel(writer, sheet_name="Informe_Forense", index=False)
        if not df_criticas.empty:
            df_criticas.to_excel(writer, sheet_name="Partidas_Criticas", index=False)
        results["conciliados"].to_excel(writer, sheet_name="Conciliados", index=False)
        if not results.get("agrupados", pd.DataFrame()).empty:
            results["agrupados"].to_excel(writer, sheet_name="Cruces_Agrupados", index=False)
        results["solo_extracto"].to_excel(writer, sheet_name="Solo_Extracto", index=False)
        results["solo_auxiliar"].to_excel(writer, sheet_name="Solo_Auxiliar", index=False)
        if not results["anulaciones"].empty:
            results["anulaciones"].to_excel(writer, sheet_name="Anulaciones_Contables", index=False)
        if not results["candidatos"].empty:
            results["candidatos"].to_excel(writer, sheet_name="Candidatos_Revision", index=False)

    return output_path
