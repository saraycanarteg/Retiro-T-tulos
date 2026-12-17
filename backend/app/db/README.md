# Capa PostgreSQL, autorización, auditoría, agenda, respaldos e integración — C1–C6

Documentación técnica del track de Carlos tras la ronda de endurecimiento
(`fix/c6-verificacion`). El plan base es `Documentos/planv1.0.0.md`; el backend en
memoria se conserva solo como demo/tests explícitos.

## Archivos clave

- `backend/app/db/models.py`, `base.py`, `session.py`: modelos SQLAlchemy 2.0 y
  fábrica de engine/sesiones usada por `PostgresBackend`.
- `backend/alembic/versions/0001_initial_schema.py` a
  `0004_endurecimiento.py`: esquema, sesiones, calendario y endurecimiento.
- `backend/app/db/roles.py` + `scripts/db/roles.py`: roles `espe_app` y
  `espe_migrador`; `scripts/db/verificar_roles.py` comprueba privilegios en vivo.
- `backend/app/pg_backend.py` + `backend/app/memory_backend.py`: implementaciones
  del contrato de la API; `backend/app/main.py` es la fábrica `create_app`.
- `backend/app/modules/identidad/`: `authz.py` (RBAC), `passwords.py` (Argon2id),
  `sessions.py` (token opaco + SHA-256 en BD).
- `backend/app/modules/auditoria/service.py`: bitácora hash-encadenada.
- `backend/app/modules/agenda/`: `calendario.py` (versiones/feriados/días hábiles)
  y `reservas.py` (cupos, reserva y reagendamiento atómicos).
- `backend/app/db/backup.py` + `scripts/db/backup_restore.py`: respaldo cifrado,
  restauración y simulacro aislado.
- `scripts/db/seed_demo.py`: usuarios sintéticos de demo con Argon2id.

## Esquemas y migraciones

| Esquema | Tablas | Notas |
|---|---|---|
| `identidad` | `usuarios`, `roles_asignados`, `sesiones` | Roles: `estudiante`, `director`, `uar`, `senescyt`; sesiones con `token_hash`, expiración y revocación. |
| `expedientes` | `carreras` (con `ces_estado` y `director_id`), `expedientes`, `revisiones`, `documentos`, `entregas` | Solo carreras `ces_estado = 'vigente'` admiten nuevas solicitudes; un estudiante mantiene un expediente no entregado por carrera. Estados del contrato: `SOLICITADO` → `CURRICULO_APROBADO` → `EN_LEGALIZACION` → `PENDIENTE_CONFIRMACION_DEMO` → `LISTO_PARA_RETIRO` → `TURNO_AGENDADO` → (`PENDIENTE_CONSTANCIA_ENTREGA`) → `ENTREGADO`; `DETENIDO` se recupera con `/resubmit`. |
| `agenda` | `sedes` (provincia/cantón/zona/horario), `cupos`, `cierres` (con `fuente`), `citas`, `reagendamientos`, `calendario_versiones`, `feriados` | Una cita `ACTIVA` por expediente y cupo; una versión `vigente` por año; `COMPLETADA` al entregar. |
| `auditoria` | `eventos` | Cadena SHA-256; `espe_app` solo `SELECT`/`INSERT`. |

- `0004_endurecimiento` agrega `carreras.director_id`, `cierres.fuente` y el
  trigger `trg_sedes_horario` (valida zona horaria y que un cambio de horario/zona
  no deje cupos existentes fuera de la jornada). El trigger `trg_cupos_horario`
  (0003) valida día hábil y horario local de cada sede al insertar/actualizar cupos.
- `alembic upgrade head` + `alembic check` deben quedar limpios. Los triggers no
  son detectados por `alembic check`; si se edita su lógica, hacerlo en migración.

## Roles y privilegios

Después de migrar (y tras cada migración que agregue tablas):

```bash
# Desde la raíz del repo; usar uv run si no hay venv activo
DATABASE_ADMIN_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test' \
ESPE_APP_PASSWORD='app_local_test_password' \
ESPE_MIGRADOR_PASSWORD='migrador_local_test_password' \
  uv run --with-requirements backend/requirements.txt python scripts/db/roles.py

ESPE_APP_URL='postgresql+psycopg://espe_app:app_local_test_password@127.0.0.1:55433/retiro_test' \
  uv run --with-requirements backend/requirements.txt python scripts/db/verificar_roles.py
```

- `espe_app`: `NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`; sin privilegios
  por defecto de `PUBLIC` en la base (se revoca `CONNECT`/`TEMPORARY` de `PUBLIC`).
  Privilegios **por tabla**: `SELECT` en `usuarios`/`roles_asignados`;
  `SELECT/INSERT/UPDATE` en `sesiones`, `carreras`, `expedientes`, `entregas`,
  `sedes`, `cupos` (UPDATE por `FOR UPDATE`), `cierres`, `citas`,
  `calendario_versiones`; `SELECT/INSERT` en `revisiones`, `documentos`
  (UPDATE únicamente en `estado_verificacion` y `detalle_verificacion`),
  `reagendamientos`, `feriados` y `auditoria.eventos`. Sin `DELETE`/`TRUNCATE` ni
  DDL persistente ni temporal.
- `espe_migrador`: solo `CONNECT`, `USAGE, CREATE` en esquemas; sin DML sobre
  tablas existentes. Para alterar tablas existentes debe ser su dueño
  (transferencia por el DBA). Para una base nueva, migrar primero como
  dueño/superusuario y luego ejecutar `roles.py`.
- `verify_app_role` comprueba en vivo DDL, tablas temporales, `UPDATE` de usuarios,
  `INSERT` de roles, `DELETE` de expedientes y `UPDATE/DELETE/TRUNCATE` de
  auditoría.

## Autenticación y RBAC

- **Modo PostgreSQL:** `create_app(database_url)` o `RETIRO_DB_URL`. Si
  `create_app()` no recibe URL y no existe `RETIRO_DB_URL`, falla al iniciar salvo
  `ESPE_DEMO_MODE=1`; el módulo `app.main:app` es el demo explícito en memoria.
- **`ESPE_ALLOW_DEMO_AUTH` está deshabilitado por defecto**; solo `"1"` (o
  `create_app(..., allow_demo_auth=True)`) habilita cabeceras demo contra
  PostgreSQL, y exige usuario/rol existentes. En producción no debe usarse.
- Login (`POST /auth/login`): acepta `usuario` o el alias `username` del frontend;
  Argon2id con verificación contra hash ficticio cuando el usuario no
  existe/inactivo (mitiga timing), búsqueda determinista por `usuario` y luego
  `correo`, sesión con token opaco (solo hash en BD), cookie `sesion`
  `HttpOnly`/`SameSite=Lax`/**`Secure` por defecto** (`ESPE_COOKIE_SECURE=0`
  solo para HTTP local). Respuesta: `{usuario, rol, token, expires_in}` +
  `{role, user_id, username, access_token}` para compatibilidad con
  `frontend/src/App.tsx`.
- `POST /auth/logout` revoca y limpia cookie con los mismos atributos;
  `GET /auth/me` devuelve `{id, rol}`. Usuarios multi-rol: precedencia
  `estudiante > director > uar > senescyt`.
- Matriz RBAC (`authz.py`):
  - estudiante: `crear_solicitud`, `ver_expediente`/`agendar`/`reingresar` solo
    propios, `listar_cupos`;
  - director: `ver_expediente`, `revisar_curricular` **solo si la carrera tiene
    `director_id = actor`** (otro director recibe `404`); la asignación la hace
    UAR con `PUT /careers/{nombre}/director`;
  - UAR: `ver_expediente`, `revisar_uar`, `subir_documento`, confirmar, cupos,
    sedes, calendario, asignar director, agendar, entregar y constancia;
  - senescyt: solo `depositar_resolucion`, sin lectura de expedientes.
- El expediente ajeno se comporta como inexistente (`404`) para estudiantes y
  directores no asignados; `senescyt` recibe `403` antes de cargar el expediente.

## Auditoría

- `append_event(session, ...)` serializa con `pg_advisory_xact_lock`, obtiene
  `seq` de la secuencia, normaliza UUID (`event_id`, `expediente_id`,
  `correlacion_id`) a forma canónica y encadena:
  `event_hash = SHA-256(prev_hash + ":" + canonical_json(cuerpo))`. No hace commit.
- `verify_audit_chain(session)` detecta alteración/borrado intermedio; borrar el
  último evento requiere un ancla externa (limitación conocida).
- Operaciones auditadas en la misma transacción: solicitud, revisión, reingreso,
  depósito, confirmación, aviso simulado, cita, entrega, **entrega rechazada**
  (`entrega_rechazada` con motivo), constancia, cupo, cierre (con `fuente`), sede,
  calendario (crear/publicar), asignación de director e inicio de sesión.
- La serialización es JSON determinista (claves ordenadas, sin espacios), no
  RFC 8785 estricto; alinear con el verificador externo si se requiere.

## Agenda y calendario

- `POST /sites` (UAR) configura sede: `nombre`, `provincia`, `canton`,
  `zona_horaria`, `hora_apertura`/`hora_cierre` (07:00–16:00). `POST /slots` y
  `POST /calendar/closures` crean la sede si no existe (con provincia/cantón
  vacíos) hasta que UAR la configure.
- `POST /calendar/versions` crea una versión en borrador con feriados nacionales,
  traslados, locales (provincia/cantón) o cierres de sede; `POST
  /calendar/versions/{id}/publish` la publica (lock por año, degrada la vigente
  anterior) y ambas emiten auditoría. `POST /calendar/closures` acepta `fuente` y
  guarda cierres puntuales en `agenda.cierres`.
- `crear_cupo`/`listar_cupos_disponibles`/`reservar_cupo`: validan sede, zona,
  horario, feriados, cierres y cupo libre; `reservar_cupo` bloquea expediente y
  cupo (`FOR UPDATE`), exige motivo para reagendar y conserva
  `agenda.reagendamientos`. Repetir el mismo cupo activo es idempotente y no
  genera evento de auditoría nuevo. La entrega marca la cita como `COMPLETADA`.
- Fechas fuera de 2027 sin versión publicada no tienen feriados de respaldo; crear
  y publicar el calendario anual correspondiente.

## Respaldos

- Formato `.rtb` (`RTB1/v1`):
  `magic(4) || version(1) || kdf_id(1) || log2_n(1) || r(1) || p(1) || salt(16) ||
  nonce(12) || AES-256-GCM(ciphertext||tag)`. El header completo es AAD.
- KDF Scrypt por defecto `N=2^17` (128 MiB), `r=8`, `p=1`; los parámetros van en
  el header para poder rotarlos manteniendo lectura de respaldos antiguos. Frase
  mínima 12 caracteres, leída de `ESPE_BACKUP_PASSPHRASE` (nunca en argv/logs).
- Subprocesos `pg_dump`/`pg_restore` reciben un entorno mínimo con `PGPASSWORD`
  únicamente; no heredan `ESPE_BACKUP_PASSPHRASE`. Volcados en claro se borran
  siempre; `keep_artifacts` conserva solo el `.rtb`.
- CLI (`scripts/db/backup_restore.py`): `backup`, `restore` y `drill`. Para
  `restore` preferir `ESPE_RESTORE_URL` en entorno; la salida redacta la
  contraseña. `run_restore_drill` restaura en base aislada, compara snapshots por
  tabla, valida la cadena de auditoría y reporta errores de limpieza (no los
  oculta).
- `pg_dump`/`pg_restore`: binarios locales si existen; `ESPE_BACKUP_USE_DOCKER=1`
  fuerza Docker (`postgres:16-alpine`, `--network host` para bases locales Linux),
  como hace el CI para que el cliente coincida con el servidor. En Windows/macOS
  usar binarios locales o Docker Desktop con red configurada.
  `--no-owner --no-privileges`: re-ejecutar `scripts/db/roles.py` tras restaurar.

## Cómo probar

Con PostgreSQL 16 desechable (puerto libre; ejemplo 55433):

```bash
docker run --rm -d --name retiro-db \
  -e POSTGRES_USER=retiro -e POSTGRES_PASSWORD=retiro -e POSTGRES_DB=retiro_test \
  -p 55433:5432 postgres:16-alpine

cd backend
export DATABASE_MIGRATION_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test'
uv run --with-requirements requirements.txt alembic upgrade head
uv run --with-requirements requirements.txt alembic check
TEST_DATABASE_URL="$DATABASE_MIGRATION_URL" \
  uv run --with-requirements requirements.txt pytest -q
```

- `tests/conftest.py` exige que el nombre de la base de `TEST_DATABASE_URL`
  contenga `test` (o `ESPE_ALLOW_NON_TEST_DB=1` explícito con warning) antes de
  borrar esquemas.
- Sin `TEST_DATABASE_URL`: `19 passed, 38 skipped` (las pruebas que requieren
  PostgreSQL se omiten; la suite en memoria de Alexander sigue intacta).
- Con PostgreSQL: `57 passed` (esquema, authz, contraseñas, auditoría, roles,
  sesiones, agenda/calendario, cifrado, restauración, API memoria e integración
  API+PostgreSQL con `espe_app`, incluido el contrato de login del frontend).
- CI: `.github/workflows/ci.yml` ejecuta job unitario (sin DB + OpenAPI sync) y
  job de integración con servicio `postgres:16`, `alembic upgrade/check` y suite
  completa (instala `postgresql-client` para los binarios de respaldo).
- OpenAPI: `0.4.1`, 19 paths; regenerar `backend/openapi.json` con
  `app.openapi()` si cambian rutas/modelos. El frontend de `main` ya está
  integrado en esta rama; su login real es compatible con `/auth/login`.

## Límites y pendientes

- Flujo real ESPE: auto-registro SNIESE ordinario vs. resolución SENESCYT
  simulada (excepcional/legalización); sin Secretario Académico separado, sin
  validación de elegibilidad CES en la API (la columna `ces_estado` existe), sin
  copia provisional/watermark, sin bóveda LOPDP.
- Verificación criptográfica de resoluciones: `expected_hash` demo; integrar
  PAdES/CA/OCSP de Stiven y almacenamiento real/MinIO.
- Producción: deshabilitar auth demo (ya por defecto), MFA/TOTP, rate limit,
  rotación de sesión y CSRF explícito (hoy `SameSite=Lax` + cookie `Secure`);
  el token también viaja en JSON para clientes Bearer.
- `downgrade 0003_calendario` falla si existen cupos con zona distinta a
  `America/Guayaquil` (el `CHECK` histórico los rechaza); limpiar/migrar datos
  antes de revertir. `0004_endurecimiento` no revierte datos.
- Las pruebas de integración usan fechas futuras dinámicas; el calendario y los
  feriados de cada año deben publicarse por API para años distintos de 2027.
- `requirements-lock.txt` está compilado para Linux/CI con hashes
  (`pip install --only-binary :all: --require-hashes`); en Windows usar
  `requirements.txt` o regenerar el lock con `--python-platform windows
  --generate-hashes`. El CI usa `POSTGRES_HOST_AUTH_METHOD=trust` en el servicio
  efímero y DSN sin contraseña; `ESPE_BACKUP_USE_DOCKER=1` evita desajustes entre
  el cliente PostgreSQL del runner y el servidor 16.
