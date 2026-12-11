def classify_bank_item(descripcion: str, valor: float) -> str:
    u = (descripcion or "").upper()
    if "4X1000" in u:
        return "Impuesto GMF / 4x1000"
    if "INTERESES" in u:
        return "Rendimientos / Intereses"
    if any(k in u for k in ("COMISION", "MANEJO", "MORA", "CXC DE CTA")):
        return "Comisiones, Manejo o Mora"
    if any(k in u for k in ("ABONO NETO", "REDEBAN")):
        return "Recaudo Tarjetas / Adquirencia"
    if any(k in u for k in ("CONSIGNACION", "CONSIG LOCAL")):
        return "Consignación"
    if "NEQUI" in u:
        return "Transferencia / Movimiento Nequi"
    if "SUC VIRTUAL" in u:
        return "Sucursal Virtual"
    if any(k in u for k in ("COMPRA INTL", "RETIRO INTL", "AJUSTE COMPRA INTL")):
        return "Operación Internacional"
    if "DESEMBOLSO" in u:
        return "Desembolso de Crédito"
    if "PAGO PSE" in u:
        return "Pago PSE"
    if "PAGO QR" in u:
        return "Pago / Recaudo QR"
    if "PAGO INTERBANC" in u:
        return "Pago Interbancario"
    if "PAGO OR" in u:
        return "Pago / Recaudo OR"
    if "COMPRA EN" in u:
        return "Compra Débito / Comercio"
    if "RETIRO" in u:
        return "Retiro Efectivo / Cajero / Corresponsal"
    if "TRANSF A" in u:
        return "Transferencia a Terceros"
    if "DEBITO POR ABONO CARTERA" in u:
        return "Débito Abono Cartera"
    return "Abono / Crédito por Revisar" if valor > 0 else "Cargo / Débito por Revisar"
