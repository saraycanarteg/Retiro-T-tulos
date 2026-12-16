# Backend — API del prototipo

FastAPI + Pydantic. Funciona en dos modos con el mismo contrato:

- **Memoria (por defecto):** para pruebas rápidas y demo sin base de datos. Las
  cabeceras `X-Demo-User` / `X-Demo-Role` identifican al actor; los datos se
  pierden al detener el proceso.
- **PostgreSQL (C6):** `create_app(database_url)` o variable `RETIRO_DB_URL`.
  Usa el esquema/migraciones de `app/db`, sesiones con cookie/Bearer, RBAC,
  auditoría encadenada, calendario versionado y reservas transaccionales.

## Ejecución local

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Abrir http://127.0.0.1:8000/docs. En modo memoria, las operaciones protegidas
requieren `X-Demo-User` y `X-Demo-Role` (`estudiante`, `director`, `uar`,
`senescyt`).

## Modo PostgreSQL

Requisitos: PostgreSQL 16 (o 17) y las dependencias de `requirements.txt`.
Migrar y aprovisionar roles (ver `app/db/README.md`):

```bash
cd backend
export DATABASE_MIGRATION_URL='postgresql+psycopg://retiro:retiro@127.0.0.1:55433/retiro_test'
uv run --with-requirements requirements.txt alembic upgrade head
cd ..
DATABASE_ADMIN_URL="$DATABASE_MIGRATION_URL" \
  ESPE_APP_PASSWORD='app_local_test_password' \
  python scripts/db/roles.py
DATABASE_ADMIN_URL="$DATABASE_MIGRATION_URL" \
  ESPE_DEMO_PASSWORD='Demo-segura-2026' \
  python scripts/db/seed_demo.py
```

Arrancar la API con el rol de mínimo privilegio `espe_app`:

```bash
cd backend
RETIRO_DB_URL='postgresql+psycopg://espe_app:app_local_test_password@127.0.0.1:55433/retiro_test' \
  uv run --with-requirements requirements.txt uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

### Autenticación

- `POST /auth/login` con `{"usuario": "...", "password": "..."}` devuelve
  `{usuario, rol, token, expires_in}` y fija cookie `sesion` (`HttpOnly`,
  `SameSite=Lax`, `Secure` si `ESPE_COOKIE_SECURE=1`). Enviar luego
  `Authorization: Bearer <token>` o la cookie.
- `POST /auth/logout` revoca la sesión y limpia la cookie.
- `GET /auth/me` devuelve `{id, rol}`.
- Mientras `ESPE_ALLOW_DEMO_AUTH` no sea `0`, también se aceptan
  `X-Demo-User`/`X-Demo-Role` si el usuario y rol existen en la base (útil para
  pruebas manuales y Lazo). En producción debe deshabilitarse.
- Usuarios de demo creados por `scripts/db/seed_demo.py`:
  `estudiante1`, `estudiante2`, `director1`, `uar1`, `senescyt1` con la
  contraseña de `ESPE_DEMO_PASSWORD`.

### Operación y auditoría

- Cada operación de escritura (`solicitud`, revisión curricular/UAR, depósito,
  confirmación, cita, entrega, constancia, cupo, cierre, inicio de sesión) se
  registra en `auditoria.eventos` dentro de la misma transacción de negocio.
- `GET /cases/{id}` para `uar` devuelve `documents`, `history`, `recipient` y
  `delivery_certificate`; para `estudiante` solo si es su expediente (ajeno =
  `404`); `director` puede leer; `senescyt` nunca lee (`403`).
- RBAC: estudiante solo su expediente; director solo revisión curricular; UAR
  revisión UAR, carga de documentos no-resolución, confirmación, cupos, agenda,
  entrega y constancia; SENESCYT solo depósito de `resolucion`.
- Agenda: `POST /slots` y `POST /calendar/closures` usan el calendario/trigger
  de C3 (07:00–16:00 local de la sede, feriados 2027 de respaldo, cierres);
  `POST /cases/{id}/appointment` usa `reservar_cupo` (FOR UPDATE + motivo
  obligatorio para reagendar); no se duplican reservas del mismo cupo.

## Alcance y límites

- Modo memoria: cabeceras demo sin autenticación real; datos efímeros.
- Modo PostgreSQL: verificación criptográfica de resoluciones sigue siendo la
  verificación demo de integridad (`expected_hash`); falta integrar el verificador
  PKI/OCSP de Stiven antes de producción. El depósito conserva metadatos y hash,
  no archivos binarios reales (no hay MinIO aún). La confirmación y el aviso son
  simulados; no hay notificaciones externas.
- No exponer el modo demo a Internet. Usar datos sintéticos y certificados de
  prueba; nunca documentos reales ni contraseñas reales.

## Pruebas

- Sin `TEST_DATABASE_URL`: suite en memoria + unitarias → `19 passed, 33 skipped`.
- Con PostgreSQL desechable (`TEST_DATABASE_URL`): `52 passed` (incluye
  integración API+PostgreSQL con rol `espe_app`, login/logout, flujo completo,
  RBAC, agenda, auditoría y respaldos).
- Contrato OpenAPI regenerado en `openapi.json` (`0.3.0`, 14 paths).
