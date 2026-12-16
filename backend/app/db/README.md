# Capa PostgreSQL — propuesta C1 (Carlos)

Esquema relacional inicial para el prototipo, alineado con el contrato vigente de
`backend/app/main.py` y con `Documentos/planv1.0.0.md`. Todavía **no** sustituye al
`Store` en memoria: esa integración corresponde a C2/C6 (Alexander + Carlos).

## Qué incluye

- `backend/app/db/base.py`: `Base` y convención de nombres de restricciones.
- `backend/app/db/models.py`: modelos SQLAlchemy 2.0.
- `backend/app/db/session.py`: fábrica de engine/sesiones (`DATABASE_URL`).
- `backend/alembic/`: configuración y migración `0001_initial_schema`.
- `backend/tests/db/`: pruebas de integración de claves, `CHECK`, índices únicos
  parciales y reproducibilidad de la migración.

## Esquemas y tablas

| Esquema | Tablas | Propósito |
|---|---|---|
| `identidad` | `usuarios`, `roles_asignados` | Actores nominales y roles del prototipo (`estudiante`, `director`, `uar`, `senescyt`). |
| `expedientes` | `carreras`, `expedientes`, `revisiones`, `documentos`, `entregas` | Solicitud, estados, revisiones curricular/UAR, documentos firmados y entrega única. |
| `agenda` | `sedes`, `cupos`, `cierres`, `citas`, `reagendamientos` | Sedes, cupos, cierres, una cita activa por expediente/cupo e historial de reagendamiento. |
| `auditoria` | `eventos` | Bitácora encadenada por hash (sin `UPDATE`/`DELETE` pendiente de privilegios C2). |

### Correspondencia con `main.py`

- **Estados de `expedientes.estado`**: exactamente los del contrato actual
  (`SOLICITADO`, `CURRICULO_APROBADO`, `EN_LEGALIZACION`,
  `PENDIENTE_CONFIRMACION_DEMO`, `LISTO_PARA_RETIRO`, `TURNO_AGENDADO`,
  `PENDIENTE_CONSTANCIA_ENTREGA`, `ENTREGADO`, `DETENIDO`).
- **Roles**: `estudiante`, `director`, `uar`, `senescyt`.
- **Tipos de documento**: `certificado`, `libro`, `acta`, `nomina`, `resolucion`,
  `constancia_entrega`.
- **Revisión**: `revisiones.etapa` = `curricular` | `uar`; si `aprobado = false`,
  `motivo` no puede estar vacío.
- **Citas**: una cita `ACTIVA` por expediente y por cupo (índices únicos parciales);
  el historial de reagendamiento exige motivo no vacío y cupos distintos.
- **Entrega**: `UNIQUE (expediente_id)` impide una segunda entrega; la identidad
  verificada es obligatoria; un retiro por estudiante no lleva constancia; el
  retiro por familiar puede completar la constancia después (modelada como
  documento `constancia_entrega` y `entregas.certificado_documento_id`).
- **Jornada**: `cupos` exige inicio >= 07:00 y fin <= 16:00 en
  `America/Guayaquil`, y día hábil (lunes a viernes). Los feriados nacionales y
  cierres locales se validan en la API/calendario, no con un `CHECK` inmutable.
- **Documentos**: `sha256` de 64 hexadecimales; solo `uar`/`sistema` suben actas,
  certificados, libros, nóminas y constancias; solo `senescyt` deposita
  `resolucion`; se bloquean duplicados por `(expediente, tipo, sha256)` y
  `(expediente, tipo, version)`.
- **Auditoría**: `prev_hash`/`event_hash` de 64 hexadecimales; `datos` JSONB sin
  PII en claro (la cadena y el verificador se implementan en C2/C6).

## Cómo ejecutar migraciones y pruebas

Base de datos desechable con Docker (puerto de ejemplo `55433`):

```bash
docker run --rm -d --name retiro-t-tulos-c1-db \
  -e POSTGRES_USER=retiro -e POSTGRES_PASSWORD=retiro -e POSTGRES_DB=retiro_test \
  -p 55433:5432 postgres:16-alpine
```

Migrar (desde `backend/`):

```bash
export DATABASE_MIGRATION_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test'
uv run --with-requirements requirements.txt alembic upgrade head
uv run --with-requirements requirements.txt alembic check
```

Probar el esquema:

```bash
TEST_DATABASE_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test' \
  uv run --with-requirements requirements.txt pytest tests/db -v
```

Sin `TEST_DATABASE_URL`, las pruebas de `tests/db/` se omiten (`skip`) y la suite
de Alexander sigue funcionando solo con memoria.

Resultado esperado: `7 passed` en `tests/db` y `7 passed, 7 skipped` en la suite
completa cuando no hay base de datos configurada.

## Decisiones y pendientes para C2/C6

- **Roles de base de datos**: la migración no crea `espe_app` ni `espe_migrador`.
  En C2 se agregan scripts de aprovisionamiento, `REVOKE UPDATE, DELETE` sobre
  `auditoria.eventos`, y la app usa `DATABASE_URL` sin DDL.
- **Cripto**: no se crean aún tablas de perfiles/verificaciones; Stiven y Carlos
  las incorporarán en la migración de integración (C2/V3).
- **Lotes de nómina SNIESE / conciliación**: por ahora `nomina` se representa como
  documento; el lote y su conciliación se modelan cuando exista el endpoint.
- **Autenticación real**: `usuarios.password_hash` queda nulo para datos
  sintéticos; C2 define Argon2id, sesiones/cookies y la matriz `rol × endpoint`.
- **Integración de la API**: sustituir `Store` por repositorios SQLAlchemy y
  mapear `case.appointment` a la cita `ACTIVA`; los endpoints y estados no cambian.
- **Calendario versionado**: los feriados 2027 y cierres locales siguen en la API;
  C2 puede normalizarlos en una tabla `calendario` versionada sin romper el
  contrato.
