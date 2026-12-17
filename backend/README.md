# Backend — API del prototipo

FastAPI + Pydantic. La misma API funciona en dos modos:

- **PostgreSQL (recomendado, C6):** `create_app(database_url)` o variable
  `RETIRO_DB_URL`. Usa el esquema/migraciones de `app/db`, sesiones con cookie o
  Bearer, RBAC, auditoría encadenada, calendario versionado y reservas
  transaccionales.
- **Memoria (solo demo/tests):** módulo `app.main:app` o
  `create_app(demo=True)` / `ESPE_DEMO_MODE=1`. Usa cabeceras demo
  `X-Demo-User` / `X-Demo-Role`; sin autenticación real. Si se arranca la fábrica
  `create_app()` sin `RETIRO_DB_URL` ni `ESPE_DEMO_MODE=1`, falla al iniciar.

Requisitos: Python 3.11+ (probado en 3.12/3.13/3.14) y, para PostgreSQL, Docker
o los binarios cliente de PostgreSQL 16 (`pg_dump`/`pg_restore`).

## Ejecución local

Linux/macOS:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Abrir http://127.0.0.1:8000/docs. `app.main:app` es el modo memoria demo: las
operaciones protegidas requieren `X-Demo-User` y `X-Demo-Role` (`estudiante`,
`director`, `uar`, `senescyt`).

## Modo PostgreSQL

Con `uv` desde la raíz del repositorio no hace falta activar el venv:

```bash
# 1. Base desechable (puerto libre; ejemplo 55433)
docker run --rm -d --name retiro-db \
  -e POSTGRES_USER=retiro -e POSTGRES_PASSWORD=retiro -e POSTGRES_DB=retiro_test \
  -p 55433:5432 postgres:16-alpine

# 2. Migrar
cd backend
DATABASE_MIGRATION_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test' \
  uv run --with-requirements requirements.txt alembic upgrade head
cd ..

# 3. Roles de mínimo privilegio (después de migrar)
DATABASE_ADMIN_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test' \
ESPE_APP_PASSWORD='app_local_test_password' \
  uv run --with-requirements backend/requirements.txt python scripts/db/roles.py

# 4. Usuarios sintéticos de demo (password de ESPE_DEMO_PASSWORD)
DATABASE_ADMIN_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test' \
ESPE_DEMO_PASSWORD='Demo-segura-2026' \
  uv run --with-requirements backend/requirements.txt python scripts/db/seed_demo.py

# 5. API con rol espe_app
cd backend
RETIRO_DB_URL='postgresql+psycopg://espe_app:app_local_test_password@127.0.0.1:55433/retiro_test' \
  uv run --with-requirements requirements.txt uvicorn app.main:create_app --factory \
  --host 127.0.0.1 --port 8000
```

`espe_app` no puede hacer DDL, no puede modificar `identidad.usuarios` ni
`identidad.roles_asignados`, y solo tiene `SELECT`/`INSERT` sobre
`auditoria.eventos` (ver `scripts/db/verificar_roles.py`). En
`expedientes.documentos`, solo puede actualizar las columnas de resultado de
verificación para la acción de re-verificación; no puede cambiar hash ni
metadatos. Ejecutar nuevamente `scripts/db/roles.py` al actualizar estos grants.
`espe_migrador` (opcional) solo recibe DDL; para alterar tablas existentes debe
ser su dueño (transferencia por el DBA).

### Autenticación

- `POST /auth/login` acepta `{"usuario": ..., "password": ...}` o el alias
  `{"username": ..., "password": ...}` que envía `frontend/src/App.tsx`. Devuelve
  `{usuario, rol, token, expires_in}` y, por compatibilidad con el frontend,
  también `{role, user_id, username, display_name, access_token}` (`display_name`
  es `nombre_visible`, o el usuario si está vacío); fija cookie `sesion`
  (`HttpOnly`, `SameSite=Lax`, **`Secure` por defecto**). Enviar luego
  `Authorization: Bearer <access_token>` (o `token`) o la cookie. Para HTTP local
  sin TLS, iniciar con `ESPE_COOKIE_SECURE=0` (Bearer sigue funcionando).
- `POST /auth/logout` revoca la sesión y limpia la cookie con los mismos
  atributos. `GET /auth/me` devuelve `{id, rol}`.
- **Rate limit y CSRF:** `/auth/login` limita intentos con ventana deslizante
  (`ESPE_LOGIN_RATE_LIMIT=10`, `ESPE_LOGIN_RATE_WINDOW=60`, `429` + `Retry-After`
  + evento `login_bloqueado_rate_limit`; usa `X-Forwarded-For` solo si
  `ESPE_TRUSTED_PROXY=1`). Las mutaciones autenticadas únicamente por cookie
  exigen doble envío CSRF (`X-CSRF-Token` == cookie `csrf_token`).
- **Copia provisional y verificación de bitácora:** `GET /cases/{id}/provisional-copy`
  descarga un PDF con marca diagonal solo durante `EN_LEGALIZACION`; antes de
  esa etapa devuelve `409` y desde que se legaliza devuelve `410`. La respuesta
  no se almacena en caché. `GET /audit/verify` (solo `uar`) ejecuta
  `verify_audit_chain` sobre la bitácora encadenada.
- **Las cabeceras demo están deshabilitadas por defecto en PostgreSQL.** Solo se
  aceptan si `ESPE_ALLOW_DEMO_AUTH=1` (o `create_app(..., allow_demo_auth=True)`)
  y el usuario/rol existen en la base; es un opt-in exclusivo de desarrollo.
- Usuarios de demo: `estudiante1`, `estudiante2`, `director1`, `uar1`,
  `senescyt1` con `ESPE_DEMO_PASSWORD`.
- Un usuario con varios roles inicia sesión con la precedencia determinista
  `estudiante > director > uar > senescyt`; las cabeceras demo (si están
  habilitadas) permiten elegir otro rol asignado.

### RBAC, operación y auditoría

- Estudiante: crea solicitudes, ve/agenda/cancela/reingresa solo su expediente.
  Solo puede pedir carreras registradas en el catálogo con `ces_estado`
  `vigente` o `no_vigente_habilitado` (RF-01, RRA art. 247; en otro caso `422`)
  y tener una sola solicitud no entregada por carrera (`409`).
- Director: solo carreras donde está asignado (`PUT /careers/{nombre}/director`
  con UAR); otro director recibe `404`.
- UAR: revisión UAR, carga de documentos no-resolución, confirmación, sedes,
  cupos, cierres, catálogo de carreras (`GET /careers`, `PUT /careers/{nombre}`
  con `ces_estado`), asignación de director (`GET /directors` lista las cuentas
  con ese rol), calendario versionado, agenda, cancelación e inasistencia de
  turnos, entrega y constancia. No asigna su propio rol ni cambia usuarios.
- SENESCYT: solo depósito de `resolucion`; no lee expedientes.
- Cada escritura (`solicitud`, revisión, reingreso, depósito, confirmación,
  aviso, cita, entrega, entrega rechazada, constancia, cupo, cierre, sede,
  calendario, asignación de director, inicio de sesión) llama a `append_event`
  dentro de la misma transacción de negocio.
- `GET /cases` y `GET /cases/{id}` incluyen `detained_stage` (`curricular` o
  `uar`, solo en `DETENIDO`), `legalized_at` (resolución válida) y
  `delivered_at`; el estudiante también recibe `recipient`.
- `GET /cases` lista expedientes filtrados por rol (estudiante: solo propios;
  director: solo carreras asignadas; UAR: todos con `student_username`; SENESCYT:
  `403`). `GET /cases/{id}` para UAR devuelve `documents`, `history`, `recipient`,
  `delivery_certificate`, `student_username` y `appointment` (activo o `null` tras
  la entrega). Ambas rutas incluyen `appointment_slot` (`id`, `site`, `starts_at`,
  `duration_minutes`) para mostrar la fecha del turno, que ya no figura en `/slots`.
- Para ejecutar el frontend (`frontend/`) contra un puerto distinto de `8000`:
  `VITE_API_TARGET=http://127.0.0.1:8010 npm run dev`.
- Rechazo de entrega: `POST /cases/{id}/deliver` con `identity_checked=false` o
  estado inválido registra `entrega_rechazada` con motivo (`reason` opcional) y
  responde `409`. La constancia debe ser un PDF básico (`file_name .pdf` y
  contenido que empiece con `%PDF-`, en `content` o `content_base64`).

### Verificación criptográfica ágil y almacenamiento (MinIO/S3)

- **Perfiles criptográficos versionados:** `GET/POST /crypto-profiles`,
  `POST /crypto-profiles/{profile_id}/activate` (aprobación dual obligatoria
  `creado_por <> aprobado_por`, anti-downgrade y lectura histórica dual) y
  `POST /crypto-profiles/{profile_id}/revoke`. Rechaza algoritmos obsoletos
  (`MD5`, `SHA-1`, `RSA-1024`, etc.).
- **Verificación automática:** al cargar documentos con `signature_bundle` (o
  siempre que `ESPE_REQUIRE_PKI_VERIFICATION=1`), valida cadena X.509 contra el
  ancla del perfil (`UREG` o `SENESCYT_MINEDEC`), firma digital (`ECDSA-P256`,
  `ECDSA-P384`, `RSA-PSS >= 3072`, `Ed25519`) y revocación OCSP/CRL en modo
  **fail-closed** (`PENDIENTE_REVOCACION` bloquea `/confirm`).
- **Verificación histórica y descarga:** `GET /cases/{id}/documents/{doc_id}/verify`
  consulta sin modificar el documento. `POST /cases/{id}/documents/{doc_id}/reverify`
  (solo `uar`) repite la verificación y persiste el resultado; si una resolución
  pendiente pasa OCSP/CRL, actualiza el documento y mueve el expediente a
  `PENDIENTE_CONFIRMACION_DEMO`. Para consultar OCSP fresco, el paquete debe
  incluir `ocsp_url`; para obtener una CRL fresca, el certificado debe incluir
  un punto de distribución HTTP(S). `GET /cases/{id}/documents/{doc_id}/download`
  valida SHA-256 al leer.
- **Almacenamiento binario:** local por defecto (`ESPE_STORAGE_DIR`) o MinIO/S3
  privado con firma `AWS4-HMAC-SHA256` al definir `ESPE_S3_ENDPOINT`,
  `ESPE_S3_ACCESS_KEY`, `ESPE_S3_SECRET_KEY` y `ESPE_S3_BUCKET`.
- `POST /cases/{id}/resubmit`: el estudiante reingresa un expediente `DETENIDO` a
  `SOLICITADO` (impedimento curricular) o `CURRICULO_APROBADO` (impedimento UAR)
  sin borrar revisiones ni historial. Admite `{"note": "..."}` opcional (máx. 500),
  que queda en el evento `reingreso` como `nota`. Mientras la revisión de esa etapa
  esté pendiente, el expediente de la UAR (ambas etapas) o del director (solo la
  curricular) incluye `resubmission` (`at`, `stage`, `note`, `previous_reason`).
  Con `ESPE_DEMO_ACADEMIC_DATA=1`, el reingreso también marca como resuelto lo
  observado en la evidencia sintética de esa etapa (materias y requisitos, o
  documentos pendientes) y lo registra en el evento como `evidencia_demo_actualizada`;
  sin esa opción la evidencia no cambia.
- `POST /sites`, `POST /calendar/versions`, `POST /calendar/versions/{id}/publish`
  y `POST /calendar/closures` (con `fuente`): calendario anual versionado con
  feriados nacionales/provincia/cantón/sede, auditoría y validación de que un
  cambio de horario/zona no invalide cupos existentes. Un cierre cancela las
  citas `TURNO_AGENDADO` de esa sede y día (`cancelled_appointments`), devuelve
  los expedientes a `LISTO_PARA_RETIRO` y registra `cita_cancelada` +
  `aviso_simulado`. `POST /calendar/closures/preview` (`day`, `site`) devuelve
  `known_site` y cuántos turnos cancelaría, sin registrar nada: la UI lo muestra
  antes de confirmar. `GET /sites`, `GET /calendar/versions` y
  `GET /calendar/closures` (cierres desde hoy) alimentan la pantalla de la UAR.
- Calendario fail-closed: sin versión vigente para el año, solo se usan los
  feriados nacionales de respaldo (2026 y 2027, con traslados); en otros años
  `POST /slots` y la reserva responden `422` hasta publicar el calendario.
- `POST /slots`, `POST /cases/{id}/appointment`: reserva atómica con `FOR UPDATE`;
  mismo cupo activo es idempotente (sin evento nuevo); reagendar exige motivo y
  conserva `agenda.reagendamientos`.
- `POST /cases/{id}/appointment/cancel` (`reason` obligatorio): antes de la hora
  el estudiante o la UAR cancelan el turno; después, solo la UAR registra la
  inasistencia con `no_show: true`. El cupo se libera y el expediente vuelve a
  `LISTO_PARA_RETIRO`. En ese estado, el expediente del estudiante y de la UAR
  incluye `last_cancellation` (`at`, `kind`: `estudiante`, `uar`, `inasistencia`
  o `cierre`, `reason`). Si el turno ya comenzó, el `409` al estudiante le explica
  que la UAR registrará la inasistencia.
- `POST /cases/{id}/documents` con `media_type: application/pdf` exige que el
  contenido empiece con `%PDF-` (`422` en otro caso).

## Alcance y límites

- El flujo real ordinario de la ESPE es el auto-registro en SNIESE; la resolución
  SENESCYT simulada representa el caso excepcional/legalización, no el flujo
  ordinario. Validar formatos y competencias con las entidades antes de producción.
- No existen aún los roles reales Secretario Académico ni separación Director /
  Secretario / UREG; el prototipo consolida la certificación en Director y UAR.
- La elegibilidad CES depende de que la UAR mantenga el catálogo
  (`seed_demo.py` carga las carreras demo); no hay integración con el registro
  oficial del CES. No hay bóveda LOPDP.
- Verificación criptográfica de resoluciones: el adaptador versionado de Stiven
  separa hash, firma, emisor y certificado y conserva un resultado explícito.
  La interoperabilidad PKI/PAdES/OCSP oficial con SENESCYT y el almacenamiento
  privado real (MinIO) siguen sujetos a acuerdos institucionales.
- Sin MFA/TOTP, rate limit, rotación de sesión ni CSRF explícito (solo
  `SameSite=Lax` + cookie `Secure`); el token también se devuelve en JSON para
  clientes Bearer. Producción debe deshabilitar cualquier auth demo y usar TLS.
- La cadena de auditoría es service-enforced (la BD valida formato hex); detecta
  alteraciones/borrados intermedios, no la eliminación del último evento sin un
  ancla externa. La serialización canónica es JSON determinista, no RFC 8785
  estricto.
- Modo memoria: sin login/sesiones reales, sin calendario configurable (solo
  feriados nacionales de respaldo 2026–2027/Guayaquil) y con diferencias de alcance (no aplica director por carrera ni
  PDF); usar solo para demo/tests.
- `requirements-lock.txt` está compilado para Linux/CI con hashes
  (`pip install --only-binary :all: --require-hashes`); en Windows usar
  `requirements.txt` o regenerar el lock con `--python-platform windows
  --generate-hashes`. `ESPE_BACKUP_USE_DOCKER=1` fuerza `pg_dump`/`pg_restore`
  desde `postgres:16-alpine` (el CI lo usa para evitar desajustes de versión con
  el cliente del runner). El fallback Docker usa `--network host`, válido en
  Linux; en Windows/macOS usar binarios locales o Docker Desktop con red
  configurada.

## Frontend (`main`)

El frontend React/Vite de `frontend/` usa proxy `/api → 127.0.0.1:8000` y espera
las rutas del contrato (`/slots`, `/cases`, `/review/uar`, `/appointment`,
`/confirm`, `/deliver`, `/delivery-certificate`). El login real contra PostgreSQL
envía `usuario` y usa el rol devuelto por el servidor. En modo memoria, las cuentas
`estudiante.demo`, `director.demo`, `uar.demo` y `senescyt.demo` usan cabeceras
`X-Demo-*`. Con PostgreSQL se usan las cuentas creadas por `seed_demo.py`.
La UI también consume `/review/curricular`, `/resubmit`, `/careers`,
`/careers/.../director`, `/directors`, `/appointment/cancel`, `/sites` y
`/calendar/...` (incluida la vista previa de cierres). En modo memoria,
`GET /directors` ofrece la cuenta `director-demo` y los directores ya asignados.
SENESCYT deposita el PDF de la resolución desde su pantalla por ID de petición,
con el paquete de firma JSON cuando se exige verificación criptográfica.

## Pruebas

- Sin `TEST_DATABASE_URL`: `19 passed, 38 skipped`.
- Con PostgreSQL 16 desechable (`TEST_DATABASE_URL` con nombre de base que
  contenga `test`; el fixture se niega a borrar esquemas de otras bases):
  `57 passed`, incluidos API+PostgreSQL con rol `espe_app`, login/logout,
  contrato de login del frontend, reingreso, director por carrera,
  calendario/sedes, agenda, auditoría, roles, respaldos cifrados y restauración
  aislada.
- OpenAPI regenerado en `openapi.json` (`0.4.1`, 19 paths).
