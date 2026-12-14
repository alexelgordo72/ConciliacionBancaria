# Conciliación Bancaria Inteligente y Forense — PyJ Consultoría

**De horas de cruce manual en hojas sueltas a una conciliación bancaria auditable, trazable y privada por contador.**

Este sistema fue desarrollado y desplegado para **PyJ Consultoría** con el objetivo de agilizar el cierre contable y elevar la confiabilidad de la revisión bancaria en el contexto financiero colombiano (Bancolombia, Sucursal Virtual, Nequi, QR, PSE, adquirencia/tarjetas, rendimientos, GMF 4x1000, anulaciones contables y cruces agrupados).

## Por qué este sistema aporta valor a PyJ Consultoría

* **Velocidad de diagnóstico sin descargar primero:** al procesar los archivos, el contador ve de inmediato en pantalla el **Resumen Ejecutivo**, los desgloses por concepto/tipo, las **partidas críticas de mayor impacto** y las **pestañas filtrables** (*Conciliados*, *Agrupados*, *Solo Extracto*, *Solo Auxiliar*, *Anulaciones* y *Candidatos*), además de poder descargar el libro `.xlsx` consolidado.
* **Auditoría forense integrada:** valida la integridad de conteos, diferencias de monto en cruces, recálculo de saldos, anomalías cronológicas en el auxiliar contable, pares de anulación y partidas de alto impacto, tanto en una **ventana modal** en la interfaz como en las hojas `Informe_Forense` y `Partidas_Criticas` del Excel.
* **Privacidad y aislamiento real por contador:** cada contador inicia sesión con su cuenta, procesa y guarda sus archivos y conciliaciones en **PostgreSQL 17**, y solo visualiza su propio historial gracias a filtros de aplicación y políticas de **Row-Level Security (`RLS`)** en base de datos.
* **Administración centralizada de usuarios:** el rol `SUPERUSUARIO` cuenta con un **CRUD completo** para crear, editar, activar/desactivar, restablecer contraseñas o eliminar cuentas, y cualquier usuario autenticado puede **cambiar su propia contraseña**.

## Arquitectura y Despliegue

| Capa | Tecnología / Implementación | Responsabilidad |
| :--- | :--- | :--- |
| **Frontend Web** | HTML5, CSS y JavaScript (SPA ligera) | Login, vista por pestañas, filtro en vivo, modal de informe forense, cambio de clave, CRUD de superusuario e historial privado. |
| **Backend & Motor** | Python + FastAPI + Uvicorn + Pandas + RapidFuzz + OpenPyXL | Ingesta de extractos (PDF, CSV, XLSX) y auxiliares, clasificación colombiana, cruce multi-etapa, informe forense y exportación `.xlsx`. |
| **Base de Datos** | PostgreSQL 17 (`conciliacion_pyj`) + `RLS` | Persistencia de usuarios (`bcrypt`), archivos subidos (`SHA-256`), corridas conciliadas (`JSONB`) y aislamiento por `owner_user_id`. |
| **Infraestructura** | Linux Debian (`10.147.17.4:8090`) + `systemd` | Servicio `conciliacion-pyj.service` en ejecución continua y control de versiones en GitHub. |

## Capacidades del Motor de Conciliación y Clasificación

1. **Aislamiento de anulaciones contables:** identifica pares de comprobantes con la misma referencia y valores opuestos en el auxiliar contable para evitar falsos pendientes o cruces erróneos.
2. **Cruce 1-a-1 exacto y por ventana de días:** empareja movimientos coincidentes en fecha y valor (`100%` de confianza) y dentro de la tolerancia configurable de días (`± tolerance_days`).
3. **Cruces agrupados (*many-to-one* y *one-to-many*):** detecta combinaciones de movimientos del mismo signo dentro de la ventana de días cuya suma iguala un registro de contraparte, reduciendo pendientes agrupados.
4. **Clasificación asistida para Colombia:** categoriza conceptos frecuentes del extracto (*Sucursal Virtual*, *Impuesto GMF / 4x1000*, *Rendimientos / Intereses*, *Pago / Recaudo QR*, *Consignación*, *Transferencia / Nequi*, *Recaudo Tarjetas / Adquirencia*, *Compra Débito*, *Operación Internacional*, *Pago PSE*, entre otros).
5. **Candidatos de revisión y partidas críticas:** propone pares similares para revisión manual y resalta los movimientos no conciliados de mayor monto en pesos colombianos (`COP`).

## Uso de la IA en el Proceso Forense y Cruce Transversal

La Inteligencia Artificial opera como **copiloto de auditoría forense y clasificación asistida**, complementando el motor determinístico en Python para garantizar exactitud matemática al centavo y trazabilidad completa (`ext_id` ↔ `aux_id`):

### 1. Inteligencia Artificial en el Análisis Forense
* **Diagnóstico Forense de Anomalías:** detección asistida de inconsistencias en los archivos fuente antes y durante la conciliación, incluyendo desviaciones de saldo acumulado en PDF (evitando lecturas erróneas de encabezados mediante validación directa desde el primer movimiento: `saldo_reportado - valor`), inversiones de fecha (`MM/DD/YYYY` vs `DD/MM/YYYY`) en auxiliares exportados desde Excel/ERP y saltos cronológicos en libros.
* **Clasificación Asistida de Conceptos Bancarios (Colombia):** categorización inteligente de descripciones bancarias (GMF / 4x1000, impuestos, comisiones, intereses, rendimientos, pagos PSE, transferencias, notas débito/crédito) para separar automáticamente los cargos bancarios ya consolidados en el resumen de las partidas operativas reales por conciliar.
* **Tablero Forense Automatizado (`Informe_Forense`):** evaluación en cada corrida de integridad de conteos sin duplicados, exactitud de valores cruzados (diferencia máxima `$0.00`), recálculo de saldo acumulado vs. saldo reportado, estructura cronológica del auxiliar, anulaciones contables y partidas críticas de alto impacto.

### 2. Motor de Cruce Transversal Multicapa
* **Normalización Transversal (`normalizer.py`):** estandarización estricta de montos en COP, limpieza de texto y normalización segura de fechas (`dd/mm/yyyy`) sin inversión día/mes.
* **Cruce 1-a-1 y Agrupado (`matcher.py`):** emparejamiento exacto por valor priorizando la menor diferencia de días y similitud textual (`RapidFuzz`), además de detección de cruces agrupados (`Cruces_Agrupados`) donde múltiples movimientos consolidan una sola partida.
* **Separación Limpia de Pendientes:** eliminación de cruces ambiguos duplicados, entregando `No_Conciliados_Banco` (filtrando cargos bancarios/impuestos ya reflejados en `Resumen`) y `No_Conciliados_Auxiliar` de forma independiente.

### 3. Estandarización del Entregable Corporativo (PyJ Consultoría)
* **Extractos Bancarios Exclusivos en PDF:** ingesta restringida a `.pdf` con lectura dinámica del **banco y número de cuenta** directamente desde el extracto.
* **Resumen Ejecutivo y `Resumen_Detallado` Expandible:** estructura corporativa bajo **PYJ CONSULTORÍA** con agrupación nativa de filas en Excel (`outline` expandible/comprimible) y fórmulas vivas (`=SUM(...)`) para auditar cada concepto hasta el nivel de transacción individual.
* **Formato Contable Estricto:** todas las fechas del libro estandarizadas en `dd/mm/yyyy` y todos los valores monetarios en pesos colombianos (`$ #,##0.00`) conservando exactitud a 2 decimales sin redondeo.

## Estructura del Repositorio

![Estructura de Archivos del Proyecto](docs/estructura_archivos.svg)


* `backend/auth.py`: autenticación, JWT, `bcrypt`, roles y validación de `SUPERUSUARIO`.
* `backend/db.py`: conexión a PostgreSQL 17 y contexto `RLS` por transacción.
* `backend/main.py`: endpoints de auth, CRUD de usuarios, conciliación, historial y descarga.
* `backend/models.py`: modelos de datos del dominio.
* `backend/engine/colombia_rules.py`: reglas de clasificación bancaria para Colombia.
* `backend/engine/matcher.py`: cruce 1-a-1, ventana de días, agrupados M:1 / 1:M, anulaciones y candidatos.
* `backend/engine/normalizer.py`: normalización de montos, fechas y descripciones.
* `backend/ingest/auxiliar_parser.py` y `backend/ingest/extracto_parser.py`: ingesta y recálculo de saldos.
* `backend/reports/excel_exporter.py`: generación de Excel multi-hoja, informe forense y partidas críticas.
* `frontend/index.html`: interfaz web con pestañas, modal forense, CRUD y cambio de contraseña.
* `.env.example` y `.gitignore`: plantilla de entorno y exclusión de secretos, `.venv`, `uploads`, `exports` y datos sensibles.

## Puesta en Marcha y Seguridad

* **Variables de entorno:** copia `.env.example` a `.env` (excluido en `.gitignore`) y define `DATABASE_URL` y `PYJ_AUTH_SECRET`.
* **Servicio en servidor:** `conciliacion-pyj.service` ejecuta `uvicorn backend.main:app --host 0.0.0.0 --port 8090` desde `/opt/conciliacion_pyj`.
* **Roles iniciales:** `SUPERUSUARIO` (CRUD de usuarios), `CONTADOR` (historial y archivos estrictamente aislados por usuario) y `ADMIN`.
* **Recomendación de cierre:** cambiar las contraseñas iniciales desde la interfaz (**Cambiar contraseña** o **CRUD de usuarios**) y proteger el acceso al puerto `8090` en la red interna de **PyJ Consultoría**.

## Diagramas y Gráficas del Sistema

![Arquitectura y Despliegue](docs/architecture_diagram.png)

![Reducción de Pendientes y Clasificación Colombia](docs/reconciliation_impact.png)
