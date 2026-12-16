# Capa PostgreSQL, autorización, auditoría, agenda, respaldos e integración API — C1–C6 (Carlos)

Esquema relacional, política RBAC, bitácora hash-encadenada, roles de mínimo
privilegio, agenda/calendario versionado, respaldo cifrado con restauración
verificada e integración en la API (`create_app(database_url)` / `RETIRO_DB_URL`),
alineados con el contrato de `backend/app/main.py` y `Documentos/planv1.0.0.md`.
El backend en memoria se conserva como modo demo/pruebas sin PostgreSQL.

## Qué incluye

- `backend/app/db/base.py`: `Base` y convención de nombres de restricciones.
- `backend/app/db/models.py`: modelos SQLAlchemy 2.0.
- `backend/app/db/session.py`: fábrica de engine/sesiones (`DATABASE_URL`).
- `backend/app/db/roles.py` + `scripts/db/roles.py`: aprovisionamiento idempotente
  de `espe_app` y `espe_migrador` (mínimo privilegio).
- `backend/app/modules/identidad/authz.py`: matriz de autorización por rol,
  acción y propiedad del expediente.
- `backend/app/modules/identidad/passwords.py`: hash/verificación Argon2id.
- `backend/app/modules/identidad/sessions.py`: sesiones con token opaco; en BD
  solo se guarda el SHA-256 del token, con expiración y revocación.
- `backend/app/modules/auditoria/service.py`: `append_event` con bloqueo de
  transacción y `verify_audit_chain` (SHA-256 encadenado).
- `scripts/db/verificar_roles.py`: comprueba en vivo que `espe_app` no puede hacer
  DDL ni `UPDATE`/`DELETE`/`TRUNCATE` sobre `auditoria.eventos`.
- `backend/app/modules/agenda/calendario.py`: calendario anual versionado,
  feriados nacionales/locales/de sede, cierres y `es_dia_habil`.
- `backend/app/modules/agenda/reservas.py`: `crear_cupo`, `listar_cupos_disponibles`
  y `reservar_cupo` (reserva/reagendamiento atómico con `FOR UPDATE`).
- `backend/app/db/backup.py` + `scripts/db/backup_restore.py`: respaldo cifrado
  AES-256-GCM (clave Scrypt), restauración con `pg_restore` y simulacro completo en
  base aislada con comparación por tabla y verificación de la cadena de auditoría.
- `backend/app/pg_backend.py` + `backend/app/memory_backend.py`: dos backends del
  mismo contrato; `create_app(database_url)` elige PostgreSQL y `create_app()` sin
  URL usa memoria (o `RETIRO_DB_URL` si está definida).
- `scripts/db/seed_demo.py`: usuarios sintéticos de demostración con Argon2id.
- `backend/alembic/`: configuración y migraciones `0001_initial_schema`,
  `0002_sesiones` y `0003_calendario`.
- `backend/tests/db/`, `backend/tests/identidad/`, `backend/tests/auditoria/`,
  `backend/tests/seguridad/`: pruebas de esquema, RBAC, cadena de auditoría y
  privilegios de base de datos.

## Esquemas y tablas

| Esquema | Tablas | Propósito |
|---|---|---|
| `identidad` | `usuarios`, `roles_asignados`, `sesiones` | Actores nominales, roles del prototipo (`estudiante`, `director`, `uar`, `senescyt`) y sesiones con token hasheado. |
| `expedientes` | `carreras`, `expedientes`, `revisiones`, `documentos`, `entregas` | Solicitud, estados, revisiones curricular/UAR, documentos firmados y entrega única. |
| `agenda` | `sedes`, `cupos`, `cierres`, `citas`, `reagendamientos`, `calendario_versiones`, `feriados` | Sedes (provincia/cantón/zona/horario), cupos, cierres, una cita activa por expediente/cupo, historial de reagendamiento y calendario anual versionado (borrador/vigente/reemplazado). |
| `auditoria` | `eventos` | Bitácora encadenada por hash; `espe_app` solo puede `SELECT` e `INSERT`. |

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
- **Jornada**: desde C3, un trigger (`agenda.validar_cupo`) valida que el cupo
  caiga en día hábil y dentro de `hora_apertura`/`hora_cierre` de la sede,
  calculando la hora local con `sedes.zona_horaria` (no fija a Guayaquil). Las
  sedes siguen limitadas a 07:00–16:00. Los feriados y cierres se validan con el
  calendario versionado y `agenda.cierres` al crear/listar/reservar.
- **Documentos**: `sha256` de 64 hexadecimales; solo `uar`/`sistema` suben actas,
  certificados, libros, nóminas y constancias; solo `senescyt` deposita
  `resolucion`; se bloquean duplicados por `(expediente, tipo, sha256)` y
  `(expediente, tipo, version)`.
- **Auditoría**: `prev_hash`/`event_hash` de 64 hexadecimales; `datos` JSONB sin
  PII en claro. El servicio C2 encadena cada evento y `verify_audit_chain` detecta
  alteración o borrado de un evento intermedio. La cadena usa JSON canónico con
  claves ordenadas; la alineación estricta con RFC 8785 queda para la integración
  con el verificador externo (C6/V4).

## C2 — autorización, bitácora y roles

### Matriz de autorización (`app.modules.identidad.authz`)

| Rol | Acciones |
|---|---|
| `estudiante` | `crear_solicitud`, `ver_expediente` (solo propio), `listar_cupos`, `agendar` (solo propio) |
| `director` | `ver_expediente`, `revisar_curricular` |
| `uar` | `ver_expediente`, `revisar_uar`, `subir_documento`, `confirmar_disponibilidad`, `gestionar_cupos`, `listar_cupos`, `agendar`, `entregar`, `subir_constancia_entrega` |
| `senescyt` | solo `depositar_resolucion` (sin lectura de expedientes) |

- Un estudiante que intenta ver/agendar un expediente ajeno recibe `False`; la API
  debe traducirlo a `404` uniforme (anti-enumeración).
- Las transiciones de estado y validaciones de motivo siguen en la API/servicio;
  esta matriz no las duplica.
- `puede(actor, accion, es_propietario=...)` y `autorizar(...)` son la API pública
  para Alexander en C6.

### Autenticación local (`passwords.py` + `sessions.py`)

- **Contraseñas**: Argon2id (`argon2-cffi`, 64 MiB, 3 pasadas, paralelismo 4, sal
  aleatoria de 16 bytes), longitud mínima 8; `verify_password` falla cerrado ante
  hashes inválidos y `needs_rehash` permite actualizar parámetros.
- **Sesiones**: token aleatorio de 32 bytes (`secrets.token_urlsafe`); se guarda
  solo `SHA-256(token)` en `identidad.sesiones`, con `expira_en` y `revocada_en`.
  `resolve_session` exige usuario activo, sesión no revocada y no vencida.
- `create_session`, `resolve_session`, `revoke_session` y
  `revoke_all_user_sessions` no hacen commit; C6 los conecta a endpoints/cookies
  `HttpOnly`/`Secure`/`SameSite` y reemplaza las cabeceras demo.

### Bitácora (`app.modules.auditoria.service`)

```text
prev_hash  = "0"*64 si es el primer evento; si no, event_hash del último evento
event_hash = SHA-256( prev_hash + ":" + canonical_json(cuerpo) )
cuerpo     = {seq, event_id, expediente_id, tipo, actor_id, actor_rol,
              correlacion_id, datos, ocurrido_en, prev_hash}
```

- `append_event(session, ...)` toma `pg_advisory_xact_lock` para serializar
  concurrencia, obtiene `seq` de la secuencia y no hace `commit` (el llamador
  conserva la transacción de la operación de negocio).
- `verify_audit_chain(session)` devuelve `{valid, total, broken_seq, reason}`.
- Limitación conocida: borrar el **último** evento no se detecta solo con la
  cadena; en producción se requiere un ancla externa (p. ej. hash publicado o
  verificador independiente), previsto para la integración.

### Roles de base de datos

```bash
# Desde la raíz del repo, con una base ya migrada:
DATABASE_ADMIN_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test' \
ESPE_APP_PASSWORD='app_local_test_password' \
ESPE_MIGRADOR_PASSWORD='migrador_local_test_password' \
python scripts/db/roles.py

ESPE_APP_URL='postgresql+psycopg://espe_app:app_local_test_password@127.0.0.1:55433/retiro_test' \
python scripts/db/verificar_roles.py
```

- `espe_app`: sin `SUPERUSER`/`CREATEDB`/`CREATEROLE`/`BYPASSRLS`; `USAGE` en los
  cuatro esquemas; `SELECT/INSERT/UPDATE` en tablas operativas; `SELECT/INSERT`
  en `auditoria.eventos`; sin `UPDATE/DELETE/TRUNCATE` en auditoría; sin DDL.
- `espe_migrador` (opcional): rol de migraciones; en una base nueva debe ser el
  dueño de las tablas. El script no transfiere propiedad de tablas existentes.
- Las pruebas `tests/seguridad/` aprovisionan ambos roles en la base desechable y
  verifican los privilegios en vivo.

## C3 — agenda, calendario versionado y concurrencia

### Calendario (`app.modules.agenda.calendario`)

- `crear_version_calendario(session, anio, fuente, feriados, creado_por)` crea una
  versión en `borrador` y numera correlativamente por año; valida fechas del año,
  tipo, ámbito y motivo antes de tocar la BD.
- `publicar_version_calendario(session, version_id, publicado_por, ahora)` pasa la
  anterior `vigente` a `reemplazado` y publica la nueva; el índice único parcial
  garantiza una sola versión vigente por año.
- `feriados_nacionales_2027()` contiene los 11 feriados/traslados oficiales 2027
  (MIPRO 2025–2030) listos para cargar.
- `es_dia_habil(session, sede_id, dia)` bloquea:
  - sábados y domingos;
  - cierres puntuales de `agenda.cierres` (flujo `/calendar/closures`);
  - feriados `nacional`/`traslado` (ámbito nacional);
  - feriados `local` por `provincia` o `canton` comparando con la sede;
  - `cierre_institucional` por `sede_id`.
  Si no hay versión vigente para 2027, aplica el respaldo nacional 2027.
- `listar_feriados_vigentes(session, anio)` devuelve los feriados de la versión
  vigente.

### Cupos y reservas (`app.modules.agenda.reservas`)

- `crear_cupo(...)`: valida sede, zona horaria, día hábil, horario particular de la
  sede y calendario antes de insertar; el trigger de BD repite la validación de
  día/horario como última barrera.
- `listar_cupos_disponibles(...)`: solo devuelve cupos futuros, sin cita `ACTIVA`,
  hábiles, no cerrados y dentro del horario de la sede.
- `reservar_cupo(session, expediente_id, cupo_id, actor_id, motivo="", ahora=None)`:
  - bloquea primero el expediente (`FOR UPDATE`) y luego el cupo;
  - exige estado `LISTO_PARA_RETIRO` o `TURNO_AGENDADO`, cupo futuro y fecha hábil;
  - si el expediente ya tiene cita `ACTIVA` en otro cupo, exige motivo no vacío,
    marca la anterior como `REAGENDADA`, inserta la nueva `ACTIVA`, registra
    `agenda.reagendamientos` (actor, motivo, cupos anterior/nuevo) y deja libre el
    cupo anterior;
  - repetir el mismo cupo activo es idempotente (no duplica citas);
  - actualiza `expedientes.estado` a `TURNO_AGENDADO` e incrementa `version`.
- Excepciones para mapear en C6: `AgendaError` (fecha/horario/calendario),
  `CupoNoDisponible`, `MotivoRequerido`, `EstadoExpedienteInvalido`,
  `ExpedienteNoEncontrado`.
- Concurrencia: dos transacciones sobre el mismo cupo se serializan por el
  `FOR UPDATE` + índice único parcial de citas `ACTIVAS`; solo una confirma.
- `reservar_cupo` no hace commit; C6 lo llamará dentro de la misma transacción que
  el evento de auditoría.

## C4 — respaldo cifrado y restauración aislada

### Formato y seguridad

- Archivo `.rtb` (`RTB1`): `magic(4) || salt(16) || nonce(12) || ciphertext||tag`.
- Cifrado **AES-256-GCM**; clave derivada de la frase de respaldo con **Scrypt**
  (`n=2^14, r=8, p=1`, 32 bytes). El header completo es AAD: alterar magic, salt,
  nonce o ciphertext invalida la autenticación. Frase mínima: 12 caracteres.
- La frase se lee de `ESPE_BACKUP_PASSPHRASE`; nunca se pasa por argumento ni se
  escribe en logs. Los archivos `.rtb` y `backups/` están en `.gitignore`.
- Los volcados en claro se crean solo en un directorio temporal con permisos
  restringidos y se eliminan inmediatamente después de cifrar/restaurar (incluso
  con `--keep-artifacts`, solo queda el `.rtb`).

### Volcado y restauración

- `dump_database`: `pg_dump --format=custom --no-owner --no-privileges`; usa
  binarios locales `pg_dump`/`pg_restore` si existen; si no, Docker
  (`postgres:16-alpine`, `--network host` para bases locales). La contraseña se
  pasa por `PGPASSWORD`, no en la línea de comandos.
- `restore_database`: `pg_restore --no-owner --no-privileges --exit-on-error` en
  una base nueva/aislada.
- `snapshot_database`: huella determinista por tabla (filas ordenadas por PK,
  timestamps normalizados a UTC, JSON canónico, SHA-256 por tabla) + conteo total.
- `compare_snapshots`: compara origen vs. restaurada por tabla.
- `run_restore_drill`: respaldo → cifrado → descifrado → creación de base aislada
  (`DROP DATABASE IF EXISTS ... WITH (FORCE)` / `CREATE DATABASE ... TEMPLATE
  template0`) → restauración → snapshot → comparación → `verify_audit_chain` →
  limpieza de base y temporales. `keep_artifacts=True` conserva solo el `.rtb`.

### CLI

```bash
export ESPE_BACKUP_PASSPHRASE='frase-de-respaldo-segura-2026'
export DATABASE_BACKUP_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test'

# Respaldo cifrado
python scripts/db/backup_restore.py backup --output backups/retiro.rtb

# Simulacro completo en base aislada
python scripts/db/backup_restore.py drill

# Restaurar un .rtb en una base existente (previamente creada)
python scripts/db/backup_restore.py restore \
  --backup backups/retiro.rtb \
  --target-url postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_restaurada
```

`--docker` fuerza el uso de contenedores; sin él se usan los binarios locales si
están disponibles. En el simulacro, el resultado `ok` exige comparación exacta y
cadena de auditoría válida en la base restaurada.

## C6 — integración en la API

- `create_app(database_url=None)` en `app/main.py`:
  - sin URL (y sin `RETIRO_DB_URL`) → `MemoryBackend(store)` con las mismas rutas y
    cabeceras demo originales (tests en memoria intactos);
  - con URL → `PostgresBackend`, que persiste expedientes, revisiones, documentos,
    entregas, cupos, citas, reagendamientos, sesiones y auditoría.
- Autenticación: `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`. Login
  verifica Argon2id, crea sesión (token hash en BD), fija cookie `sesion`
  (`HttpOnly`, `SameSite=Lax`, `Secure` según `ESPE_COOKIE_SECURE`) y devuelve
  `{usuario, rol, token, expires_in}`. Se acepta cookie o `Authorization: Bearer`.
  `X-Demo-User`/`X-Demo-Role` siguen válidos en PostgreSQL solo si el usuario y el
  rol existen en BD y `ESPE_ALLOW_DEMO_AUTH != "0"`.
- RBAC en servidor: `authz` para cada acción; estudiante ajeno a un expediente
  recibe `404` uniforme; `senescyt` no lee expedientes; director no sube archivos;
  UAR no deposita resoluciones.
- Auditoría: cada operación de escritura llama a `append_event` en la misma
  transacción (solicitud, revisión, depósito, confirmación, aviso simulado, cita,
  entrega, constancia, cupo, cierre, inicio de sesión). El `history` que ve UAR se
  deriva de `auditoria.eventos`.
- Agenda: `/slots`, `/calendar/closures` y `/appointment` delegan en
  `crear_cupo`/`listar_cupos_disponibles`/`reservar_cupo`; se conservan las
  validaciones de 07:00–16:00, zona de sede, feriados/cierres, cupo único y
  motivo obligatorio para reagendar.
- Endpoints de entrega: `POST /cases/{id}/deliver` crea la fila única en
  `expedientes.entregas`; si el receptor es `familiar` deja
  `PENDIENTE_CONSTANCIA_ENTREGA` hasta que UAR suba la constancia por
  `/delivery-certificate` (documento `constancia_entrega` + estado `ENTREGADO`).
- Verificación criptográfica de resoluciones: sigue siendo la comprobación demo de
  integridad (`expected_hash`); el adaptador PKI/OCSP de Stiven se conecta antes
  de producción.
- `scripts/db/seed_demo.py` crea `estudiante1`, `estudiante2`, `director1`,
  `uar1`, `senescyt1` con `ESPE_DEMO_PASSWORD` para probar login manualmente.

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

Probar todo (con base de datos):

```bash
TEST_DATABASE_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test' \
  uv run --with-requirements requirements.txt pytest -q
```

Pruebas C1–C6 (con base): `52 passed` (7 esquema, 5 autorización, 3 contraseñas,
6 auditoría, 4 roles de BD, 2 sesiones, 9 agenda/calendario, 4 cifrado/comparación,
2 simulacro de restauración, 7 API en memoria y 3 integración API+PostgreSQL con
rol `espe_app`). Sin `TEST_DATABASE_URL`, las pruebas que requieren PostgreSQL se
omiten y la suite en memoria sigue funcionando: `19 passed, 33 skipped`.

## Decisiones y pendientes para C6 (integración)

- **Cripto**: no se crean aún tablas de perfiles/verificaciones; Stiven y Carlos
  las incorporarán en la migración de integración (V3/C6).
- **Lotes de nómina SNIESE / conciliación**: por ahora `nomina` se representa como
  documento; el lote y su conciliación se modelan cuando exista el endpoint.
- **Endurecimiento de autenticación para producción**: C6 deja login/logout,
  cookie/Bearer, Argon2id y sesiones revocables; faltan rate limit, MFA/TOTP,
  rotación de sesión y deshabilitar `ESPE_ALLOW_DEMO_AUTH` en producción.
- **Verificador criptográfico (Stiven)**: reemplazar la verificación demo de
  `expected_hash` por firma PAdES + cadena + OCSP/CRL y estados de verificación
  fallida/pendiente antes de confirmar; el campo `documentos.estado_verificacion`
  y `detalle_verificacion` ya existen.
- **Archivos reales / MinIO**: hoy los documentos guardan metadatos y hash del
  contenido de texto; integrar almacenamiento privado de objetos y carga PDF en
  la etapa de integración con el frontend/Docker (Lazo/Stiven).
- **Calendario versionado en la API**: C3 deja las tablas y servicios listos;
  falta que `main.py` deje de usar su lista fija de feriados 2027 y consulte
  `es_dia_habil`/`listar_cupos_disponibles`/`reservar_cupo` en C6. El endpoint
  `/calendar/closures` puede seguir escribiendo `agenda.cierres` o migrarse a
  `feriados` con ámbito sede.
- **C4 (respaldo/restauración)**: implementado y verificado con Docker; en el
  entorno Windows del equipo conviene instalar los binarios cliente de PostgreSQL
  16 o usar Docker Desktop (el fallback `--network host` está pensado para Linux).
  Las copias de seguridad reales deben programarse fuera del repo y con una frase
  custodiada (gestor de secretos/KMS); el `.rtb` no debe versionarse.
- **Auditoría RFC 8785**: la serialización canónica actual es JSON determinista
  (claves ordenadas, sin espacios). La integración con el verificador externo
  (Stiven) puede sustituirla por JCS RFC 8785 sin cambiar la tabla.
