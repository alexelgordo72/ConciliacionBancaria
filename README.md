# Sistema de Conciliación Bancaria Forense — PyJ Consultoría

Plataforma web y motor analítico en Python/FastAPI diseñado para estandarizar, auditar y automatizar la conciliación bancaria de **PyJ Consultoría**, combinando reglas contables determinísticas, análisis forense de datos y asistencia de Inteligencia Artificial.

---

## 1. Uso de la Inteligencia Artificial en el Proceso Forense

La Inteligencia Artificial se integra como **copiloto de auditoría forense y clasificación asistida**, operando bajo un principio de trazabilidad total (la IA asiste el diagnóstico y la estructuración, mientras que el motor determinístico garantiza exactitud matemática al centavo):

* **Diagnóstico Forense de Anomalías:** identificación asistida de inconsistencias estructurales en los archivos fuente antes y durante la conciliación, incluyendo:
  * Desviaciones en saldos acumulados de extractos PDF (ej. confusión de encabezados como *Total Abonos* con *Saldo Anterior*).
  * Inversiones de formato de fecha (`MM/DD/YYYY` vs `DD/MM/YYYY`) en auxiliares exportados desde Excel/ERP.
  * Saltos cronológicos en el libro auxiliar y partidas duplicadas o sin referencia.
* **Clasificación Asistida de Conceptos Bancarios (Colombia):** categorización automática de descripciones bancarias (GMF / 4x1000, comisiones, intereses, rendimientos, pagos PSE, transferencias, notas débito/crédito) para separar cargos bancarios operativos de partidas reales por conciliar.
* **Informe Forense Automatizado (`Informe_Forense`):** cada corrida genera un tablero de control que evalúa integridad de conteos, exactitud de valores cruzados (diferencia máxima `$0.00`), recálculo de saldo acumulado frente al saldo reportado, estructura cronológica del auxiliar, anulaciones contables y partidas críticas de alto impacto.

---

## 2. Motor de Cruce Transversal y Conciliación

El motor (`backend/engine/matcher.py`) ejecuta un cruce transversal multicapa con trazabilidad por identificador único (`ext_id` para banco y `aux_id` para auxiliar):

1. **Normalización Transversal (`normalizer.py`):** estandarización de montos en COP, limpieza de texto y normalización estricta de fechas evitando inversión día/mes en formatos ISO y latinos.
2. **Aislamiento de Anulaciones Contables:** detección de comprobantes anulados y sus contrapartidas en el auxiliar contable.
3. **Cruce 1-a-1 Exacto:** emparejamiento por valor exacto priorizando la menor diferencia de días y similitud textual entre la descripción del extracto y el detalle contable (`tipo_transaccion + contacto + ref/cbte`).
4. **Cruces Agrupados (`Cruces_Agrupados`):** identificación de relaciones consolidadas (1-a-N / N-a-1) donde múltiples movimientos suman exactamente una partida bancaria o contable.
5. **Separación Limpia de Pendientes:** eliminación de cruces ambiguos duplicados, generando dos hojas independientes:
   * `No_Conciliados_Banco`: movimientos bancarios pendientes, filtrando automáticamente cargos bancarios e impuestos ya consolidados en el resumen (GMF, 4x1000, comisiones, intereses, rendimientos).
   * `No_Conciliados_Auxiliar`: movimientos contables en libros sin contrapartida en extracto.

---

## 3. Reglas de Ingesta y Estandarización de Reportes

* **Extractos Bancarios (Solo PDF):** la ingesta restringe los extractos únicamente a formato `.pdf`, extrayendo dinámicamente el **nombre del banco y número de cuenta** y validando el `Saldo Anterior` directamente desde el primer movimiento (`saldo_reportado - valor`).
* **Auxiliares Contables:** soporta `.xlsx`, `.xls` y `.csv` con lectura flexible de referencias (`Ref.(#)`, `Ref. (#)`, `Cbte`).
* **Entregable Corporativo en Excel (`excel_exporter.py`):**
  * Encabezado corporativo **PYJ CONSULTORÍA** con banco y cuenta dinámicos.
  * **`Resumen`** y **`Resumen_Detallado`**: este último replica la estructura ejecutiva del resumen pero incorpora **agrupación nativa expandible/comprimible (`outline`)** con fórmulas vivas (`=SUM(...)`) para inspeccionar cada transacción de cada concepto.
  * **Estandarización Global:** todas las fechas del libro se exportan en formato nativo `dd/mm/yyyy` y todos los montos en moneda colombiana **`$ #,##0.00`** conservando valores exactos a 2 decimales sin redondeo.

---

## 4. Arquitectura y Operación

* **Backend:** Python 3, FastAPI, Pandas, OpenPyXL, pdfplumber, RapidFuzz.
* **Frontend:** Interfaz web (`frontend/index.html`) con carga validada (`.pdf` para extracto, `.xlsx/.xls/.csv` para auxiliar) y descarga directa del libro de conciliación.
* **Servicio en Producción (Debian Linux):** administrado vía `systemd` (`conciliacion-pyj.service`).

```bash
# Verificar estado del servicio
sudo systemctl status conciliacion-pyj.service

# Reiniciar tras cambios
sudo systemctl restart conciliacion-pyj.service
