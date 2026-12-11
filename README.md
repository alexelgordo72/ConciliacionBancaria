# Conciliación Bancaria — PyJ Consultoría

Sistema web en **FastAPI + PostgreSQL 17 (RLS)** para conciliación bancaria en Colombia (Bancolombia, 4x1000, intereses, Nequi, Sucursal Virtual, adquirencia, anulaciones contables y cruces 1-a-1 + agrupados), con:

- Ingesta de extractos (PDF / CSV / XLSX) y auxiliares contables.
- Motor de conciliación multi-etapa (exacto, ventana de días, cruces agrupados *many-to-one* / *one-to-many* y aislamiento de pares de anulación).
- Informe forense en ventana modal y en hoja `Informe_Forense` / `Partidas_Criticas` del Excel exportado.
- Autenticación con roles (`SUPERUSUARIO`, `CONTADOR`, `ADMIN`), CRUD de usuarios para `SUPERUSUARIO`, cambio de contraseña y aislamiento de datos por usuario con Row-Level Security (RLS) en PostgreSQL.
