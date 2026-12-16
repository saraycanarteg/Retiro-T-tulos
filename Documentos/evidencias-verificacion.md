# Evidencias de Verificación y Trazabilidad de Riesgos (`R-01..R-30`, `CR-01..CR-09`)

Fecha de corte: `2026-12-16` · Contrato OpenAPI: `v0.6.0` (26 rutas) · Migración Alembic: `0005_cripto_perfiles`.

## 1. Resumen de verificación ejecutada

| Suite / Control | Comando / Entorno | Resultado |
|---|---|---|
| Pruebas unitarias + cripto + almacenamiento local (sin BD) | `cd backend && python -m pytest -q` | **33 passed, 43 skipped** |
| Pruebas completas (PostgreSQL 16 + S3 SigV4 real SeaweedFS) | `TEST_DATABASE_URL=... TEST_S3_ENDPOINT=... pytest -q` | **76 passed** |
| Migraciones y esquema | `alembic upgrade head`, `downgrade 0004`, `upgrade head`, `alembic check` | **OK (0 diffs)** |
| Roles de mínimo privilegio PostgreSQL (`espe_app`) | `scripts/db/verificar_roles.py` | **11/11 checks `ok: true`** |
| Simulacro de respaldo cifrado `.rtb` + restauración aislada | `tests/respaldo/test_backup_restore.py` (`RTB1/v1` AES-256-GCM + Scrypt `N=2^17`) | **Passed** |
| Frontend React/TypeScript | `cd frontend && npm ci && npm audit --audit-level=high && npm run build` | **0 errores, 0 vulns high/critical** |
| Stack Docker Compose (`db` + `s3` + `init` + `backend` + `web` Nginx) | `docker compose --profile app up -d --build --wait` + flujo E2E por `127.0.0.1:8088` | **5/5 saludables, E2E OK** |
| CI GitHub Actions | `.github/workflows/ci.yml` (`unit`, `frontend`, `integration`, `security` Gitleaks + Trivy) | **Configurado y alineado** |

## 2. Trazabilidad de riesgos (`R-01..R-30`)

Leyenda: **Verificado** = implementado y cubierto por pruebas automáticas · **Parcial (prototipo)** = control base implementado y límites de producción documentados explícitamente.

| ID | Etapa / Área | Estado | Control implementado y evidencia en código/pruebas |
|---|---|---|---|
| `R-01` | 1 Solicitud / estado 1 | Verificado | Solo rol `estudiante` crea solicitudes (`authz.py`, `pg_backend.py`); textos validados (`_required_text`, 422); auditoría transaccional (`test_pg_api.py`). |
| `R-02` | 1–3 Portal / UAR | Verificado | Aislamiento por propietario en `GET /cases` y `GET /cases/{id}` (`404` anti-enumeración para estudiante ajeno y director no asignado a la carrera; `test_pg_api.py`). |
| `R-03` | 2 Cumplimiento curricular | Verificado | Director limitado a carreras asignadas (`carreras.director_id`, `PUT /careers/{nombre}/director`), sin permiso de subida de archivos (`403`; `test_authz.py`, `test_pg_api.py`). |
| `R-04` | 3 Revisión y emisión UAR | Parcial (prototipo) | Separación Director vs. UAR, transición `DETENIDO` → `POST /cases/{id}/resubmit` conservando historial, y aprobación dual obligatoria en perfiles criptográficos (`ck_perfiles_criptograficos_aprobacion_dual`). Separación orgánica *Secretario Académico* vs. *UREG* documentada para producción. |
| `R-05` | 3–5 Nómina CSV / SNIESE | Parcial (prototipo) | Carga controlada por tipo y rol (`ck_documentos_emisor_por_tipo`, unicidad por `sha256` contra duplicados). Integración directa con el portal institucional SNIESE-MINEDEC fuera del alcance del prototipo académico. |
| `R-06` | 5–6 Legalización SENESCYT | Verificado | Rol `senescyt` estrictamente *write-only* (`DEPOSITAR_RESOLUCION` únicamente; `403` en lectura, listado, descarga y copia provisional; `test_authz.py`, `test_pg_api.py`). |
| `R-07` | 5–7 Transferencia cifrada | Verificado | Almacenamiento binario privado S3/MinIO con firma `AWS4-HMAC-SHA256` y `x-amz-content-sha256` firmado (`storage.py`, `test_storage.py`); gateway Nginx listo para TLS en producción. |
| `R-08` | 6–7 Verificación UAR | Verificado | Verificación automática en servidor (`verifier.py`): digest real + firma digital X.509 (`ECDSA-P256/384`, `RSA-PSS >= 3072`, `Ed25519`) + cadena CA + vinculación `(case_id, kind, digest, profile_id)` anti-*replay* (`test_crypto_verifier.py`, `test_pg_crypto_storage.py`). |
| `R-09` | 5–8 Custodia de firma | Parcial (prototipo) | Laboratorio PKI sintético efímero (`pki_lab.py`, cero claves privadas reales en Git); en producción requiere HSM/KMS institucional. |
| `R-10` | 5 Legalización / estado 5 | Verificado | `GET /cases/{id}/provisional-copy` con marca de agua explícita (`valid_for_official_use: false`) y `Cache-Control: no-store` (`test_api.py`, `test_pg_api.py`, `frontend/src/App.tsx`). |
| `R-11` | 6–8 Visibilidad posterior | Verificado | `GET /cases/{id}/provisional-copy` responde **`410 Gone`** automáticamente al recibirse la resolución legalizada (`test_api.py`, `test_pg_api.py`). |
| `R-12` | 4 Aviso de título listo | Verificado | `POST /cases/{id}/confirm` exige estado `PENDIENTE_CONFIRMACION_DEMO` **y** resolución en BD con `estado_verificacion = 'VALIDA'` (`pg_backend.py`), bloqueando avisos si falla o queda `PENDIENTE_REVOCACION`. |
| `R-13` | Toda la plataforma | Verificado | Respaldos cifrados `.rtb` (`RTB1/v1` AES-256-GCM + Scrypt `N=2^17`) con simulacro automático de restauración aislada, comparación determinista por tabla y verificación de bitácora (`backup.py`, `test_backup_restore.py`). |
| `R-14` | 8–10 Agenda | Verificado | Calendario versionado (`borrador`/`vigente`/`reemplazado`), feriados nacionales/locales, cierres por sede, jornada `07:00–16:00` en BD (`trg_sedes_horario`) y reservas transaccionales con `SELECT ... FOR UPDATE` (`test_calendario.py`, `test_reservas.py`). |
| `R-15` | 8–10 Turno y retiro físico | Verificado | Cero datos del familiar en la reserva (minimización LOPDP); entrega exige turno + `identity_checked=true`; retiro por familiar exige carga de constancia PDF (`%PDF-`) en `PENDIENTE_CONSTANCIA_ENTREGA` → `ENTREGADO`; rechazos auditados (`test_pg_api.py`). |
| `R-16` | Plataforma / CI-CD | Verificado | `.github/workflows/ci.yml` con `--only-binary :all: --require-hashes`, `npm audit --audit-level=high`, Gitleaks, Trivy y acciones pineadas por SHA; contenedores no-root (`backend/Dockerfile`, `frontend/Dockerfile`). |
| `R-17` | Toda la plataforma | Verificado | Bitácora encadenada SHA-256 canónica (`auditoria/service.py`), sin `UPDATE`/`DELETE` para `espe_app` (`roles.py`), verificable por `GET /audit/verify` y `test_audit_chain.py`. |
| `R-18` | Integraciones | Verificado | `PostgresBackend` y `StoragePort` desacoplados por interfaces; `SENESCYT` aislado en rol *write-only*; límites de cuerpo `10m` en Nginx. |
| `R-19` | Toda la plataforma | Verificado | Aprovisionamiento reproducible con Alembic `0001..0005`, `roles.py` idempotente, `docker-compose.yml` con `healthcheck` y arranque ordenado (`init` → `backend` → `web`). |
| `R-20` | Estados 1–10 | Verificado | Máquina de estados validada en servicio y `CHECK` en PostgreSQL (`estado_valido`, `uq_citas_expediente_activa`, `uq_citas_cupo_activo`, `entregas.expediente_id` único). |
| `R-21` | 1–10 Sesiones autenticadas | Verificado | Argon2id (`passwords.py`), mitigación de timing en login, sesiones con token SHA-256 revocables en servidor (`sessions.py`), cookie `HttpOnly`/`Secure`/`SameSite=Lax`, auth demo deshabilitada por defecto y **rate limit** en `/auth/login` (`rate_limit.py`, `429` + `Retry-After` + auditoría). |
| `R-22` | 1–10 Portal web | Verificado | Cabeceras Nginx (`CSP`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`), validación estricta de rutas en `App.tsx` y **CSRF doble envío** (`X-CSRF-Token` == `csrf_token`) en mutaciones por cookie (`test_pg_api.py`). |
| `R-23` | 1–8 Consulta de estado | Verificado | Respuestas mínimas por rol (estudiante no recibe documentos internos ni bitácora UAR); `404` uniforme ante expedientes inexistentes o ajenos. |
| `R-24` | Transversal: monitoreo y soporte | Verificado | Redacción de credenciales en salida de `backup_restore.py`, entorno mínimo en subprocesos `pg_dump`/`pg_restore`, cero secretos en bitácora y `/health` sin filtrar detalles internos. |
| `R-25` | Transversal: nube y almacenamiento | Verificado | Bucket S3 privado por defecto (`storage.py`), validación de `SHA-256` al leer (detecta alteración en disco/S3), rol `espe_app` sin DDL ni tablas temporales (`verificar_roles.py`). |
| `R-26` | Transversal: ciclo de vida de datos | Parcial (prototipo) | Minimización LOPDP aplicada (sin PII de familiares ni cédulas escaneadas en agenda; datos 100% sintéticos). Retención diferenciada de PII vault vs. libro de grados documentada para fase productiva. |
| `R-27` | 3–7 Integraciones institucionales | Parcial (prototipo) | Falla cerrada en verificación OCSP/CRL (`PENDIENTE_REVOCACION`) y errores controlados `502`/`503` si S3 o BD no responden; cola outbox asíncrona hacia SNIESE real queda fuera del prototipo. |
| `R-28` | 5–7 Callbacks y trabajos de integración | Verificado | Idempotencia en reservas (mismo cupo activo no duplica evento ni cita), prevención de documentos duplicados por `(expediente_id, tipo, sha256)` (`uq_documento_hash`). |
| `R-29` | 6–7 Verificación de firma | Verificado | Revocación OCSP (RFC 6960) y CRL (RFC 5280) en modo **fail-closed**: `REVOKED` → `FALLIDA` (`422`), `UNKNOWN`/vencido/caído → `PENDIENTE_REVOCACION` bloqueando `/confirm` (`test_crypto_verifier.py`, `test_pg_crypto_storage.py`). |
| `R-30` | Transversal: administración de configuración | Verificado | `expedientes.perfiles_criptograficos` con índice parcial único de perfil activo, `CHECK` de aprobación dual (`creado_por <> aprobado_por`), rechazo de algoritmos obsoletos, anti-downgrade en cargas nuevas y lectura histórica dual (`GET /cases/{id}/documents/{doc_id}/verify`). |

## 3. Controles criptográficos (`CR-01..CR-09`)

| Control | Implementación verificada |
|---|---|
| `CR-01` Canales | Gateway Nginx en un solo origen + cookies `Secure` por defecto (`ESPE_COOKIE_SECURE=0` solo HTTP local); TLS externo en despliegue productivo. |
| `CR-02` Integridad del título | `SHA-256` (y `SHA-384`/`SHA-512` según perfil) calculado en servidor, almacenado en `expedientes.documentos` y re-verificado en descarga y lectura histórica. |
| `CR-03` Autenticidad | Verificación X.509 completa (`BasicConstraints`, `KeyUsage`, vigencia, ancla CA por `role_scope`, firma sobre payload canónico). |
| `CR-04` Custodia de clave | Cero claves reales en el repo; `pki_lab.py` genera claves efímeras de laboratorio etiquetadas `ESPE LAB - SOLO PRUEBAS`. |
| `CR-05` Respaldos | Formato versionado `RTB1/v1` (AES-256-GCM + Scrypt `N=2^17`, cabecera autenticada como AAD). |
| `CR-06` Contraseñas | Argon2id (`argon2-cffi`) con verificación dummy ante usuarios inexistentes. |
| `CR-07` Sesiones y tokens | Tokens aleatorios de alta entropía almacenados únicamente como hash `SHA-256` en `identidad.sesiones`; token CSRF independiente por sesión. |
| `CR-08` Agilidad criptográfica | `CryptoProfile` versionado en PostgreSQL con rotación probada `ECDSA-P256 → RSA-PSS-3072`, anti-downgrade y lectura histórica dual sin interrumpir negocio. |
| `CR-09` Rotación y respuesta | `POST /crypto-profiles/{id}/activate` (aprobación dual y rollback a perfil `deprecated`) y `POST /crypto-profiles/{id}/revoke` (revocación inmediata auditada). |

## 4. Proporcionalidad («No toda la seguridad es buena»)

Controles **excluidos intencionalmente** en este prototipo con justificación:

- **Biometría en línea o captura de cédulas de familiares:** recopilaría datos sensibles innecesarios (riesgo LOPDP); se reemplaza por verificación presencial y constancia PDF (`PENDIENTE_CONSTANCIA_ENTREGA`).
- **Blockchain / libro distribuido:** añade complejidad operativa sin ventaja frente a una bitácora hash-encadenada en PostgreSQL con rol `espe_app` sin `UPDATE`/`DELETE` y anclaje externo verificable.
- **HSM físico, Keycloak productivo o Kubernetes:** desproporcionado para el alcance de laboratorio; se usan puertos pluggables (`DocumentStorage`, `CryptoProfile`, `TestCA`) listos para sustituir en producción.
- **MFA/TOTP y separación de rol *Secretario Académico* en código:** documentados como evolución productiva; en el prototipo 4 roles + aprobación dual en perfiles criptográficos + aislamiento Director por carrera cubren el objetivo de seguridad sin multiplicar fricción innecesaria.
