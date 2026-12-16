# Sistema de Emisión y Retiro de Títulos — ESPE (Prototipo)

Prototipo web modular para gestionar el flujo de emisión, verificación criptográfica ágil y retiro presencial de títulos universitarios con PostgreSQL 16, almacenamiento binario privado compatible con S3 (AWS4-HMAC-SHA256) y gateway Nginx en un solo origen.

## Componentes

- **Backend (`backend/`):** FastAPI + SQLAlchemy + Alembic (`0001..0005`), sesiones con Argon2id, RBAC por rol y expediente (`estudiante`, `director`, `uar`, `senescyt`), auditoría hash-encadenada, agenda transaccional con calendario versionado, respaldos cifrados `.rtb`, verificación X.509/OCSP/CRL fail-closed con perfiles criptográficos versionados y almacenamiento binario local o S3/MinIO. Ver [backend/README.md](backend/README.md).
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

- Con `ESPE_SEED_DEMO=1`, `init` crea usuarios sintéticos: `estudiante1`, `estudiante2`, `director1`, `uar1`, `uar2` y `senescyt1` con `ESPE_DEMO_PASSWORD`.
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
