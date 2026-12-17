# Sistema de Emisión y Retiro de Títulos — ESPE (Prototipo)

Prototipo web modular para gestionar el flujo de emisión, verificación criptográfica ágil y retiro presencial de títulos universitarios con PostgreSQL 16, almacenamiento binario privado compatible con S3 (AWS4-HMAC-SHA256) y gateway Nginx en un solo origen.

## Componentes

- **Backend (`backend/`):** FastAPI + SQLAlchemy + Alembic (`0001..0006`), sesiones con Argon2id, RBAC por rol y expediente (`estudiante`, `director`, `uar`, `senescyt`), auditoría hash-encadenada, agenda transaccional con calendario versionado, respaldos cifrados `.rtb`, verificación X.509/OCSP/CRL fail-closed con perfiles criptográficos versionados y almacenamiento binario local o S3/MinIO. Ver [backend/README.md](backend/README.md).
- **Frontend (`frontend/`):** React + TypeScript + Vite detrás de Nginx (`infra/nginx/default.conf`) sirviendo la SPA y el proxy `/api/`.
- **Infraestructura (`docker-compose.yml`, `infra/`):** PostgreSQL 16, SeaweedFS S3 privado, contenedor `init` (migraciones, roles de mínimo privilegio `espe_app` y usuarios sintéticos de demo), FastAPI no-root y Nginx no-root.
- **Documentación (`Documentos/`):** plan de trabajo, matriz de riesgos (`Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md`) y diagramas.

## Arranque rápido con Docker Compose

```bash
cp .env.example .env
# Completar contraseñas aleatorias en .env (ej. openssl rand -hex 24)
docker compose --profile app up -d --build
```

Abrir `http://127.0.0.1:8080` (o `PUERTO_WEB` configurado en `.env`).

- Con `ESPE_SEED_DEMO=1`, `init` carga cuentas y expedientes sintéticos con `ESPE_DEMO_PASSWORD`. Los directores son `director.sistemas`, `director.civil`, `director.administracion`, `director.electronica` y `director1` (Medicina). Se asignan a las carreras que todavía no tienen director.
- En cada carrera hay un expediente de `estudiante.cumple` y otro de `estudiante.pendiente`. En Medicina también hay un expediente sin malla (`estudiante.sin-datos`) y otro con malla completa al que le falta un acta (`estudiante.documentos`). Las cuentas `estudiante1`, `estudiante2`, `uar1`, `uar2` y `senescyt1` siguen disponibles.
- El seed también publica cupos futuros de demostración en Sangolquí hasta el 31 de enero de 2027, de lunes a viernes de 07:00 a 16:00 (último turno 15:00–16:00). Respeta feriados, cierres y cupos existentes según el calendario configurado.
- El seed conserva las decisiones previas al volver a ejecutarse. La evidencia de demostración queda almacenada por expediente y la API la entrega según el rol.
- Las solicitudes nuevas de las cuentas sintéticas también guardan evidencia por carrera cuando está activo `ESPE_DEMO_ACADEMIC_DATA` (en Compose sigue `ESPE_SEED_DEMO` por defecto). Usa `estudiante1` para una malla completa o `estudiante2` para ver pendientes; si el director registra un impedimento y el estudiante reenvía la solicitud, la evidencia sintética se da por corregida para poder mostrar el flujo completo. Esta opción no genera datos para otras cuentas.
- Para desarrollo local solo de infraestructura (`db` + `s3`): `docker compose up -d`.
- Para detener y limpiar volúmenes: `docker compose --profile app down -v`.

## Pruebas

```bash
# Sin base de datos (unitarias + contrato + cripto + almacenamiento local)
cd backend && python -m pytest -q

# Frontend (pruebas de interfaz + typecheck + build)
cd frontend && npm ci && npm test && npm run build
```

Con PostgreSQL 16 (`TEST_DATABASE_URL`) y un endpoint S3 (`TEST_S3_ENDPOINT`, `TEST_S3_ACCESS_KEY`, `TEST_S3_SECRET_KEY`), `pytest` ejecuta las 70 pruebas completas (esquema, roles `espe_app`, auditoría, agenda, respaldos, PKI/OCSP/CRL, rotación de perfiles y S3 SigV4). Ver también `.github/workflows/ci.yml`.
