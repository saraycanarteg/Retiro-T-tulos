# AGENTS.md — Prototipo Sistema de Emisión y Retiro de Títulos ESPE

Reglas operativas para personas y agentes que trabajan en la **Fase 3 (Implementación)** dentro de este repositorio.

- **Plan vigente:** [`Documentos/planv2.0.0.md`](Documentos/planv2.0.0.md) (reemplaza a `planv1.0.0.md`, conservado como referencia histórica).
- **Matriz de riesgos:** [`Documentos/Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md`](Documentos/Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md).
- **Investigación (Fase 1) y SRS/Contratos (Fase 2):** carpeta hermana `../RetiroFuentes/`.

---

## Reglas duras de trabajo

1. **Escribe solo en las carpetas de tu dueño** (tabla de propiedad abajo). Si necesitas cambiar algo fuera de tu área, coordínalo con su dueño mediante PR o issue.
2. **Contratos congelados desde el Día 1:** `contracts/` (OpenAPI 3.1, códigos de error RFC 9457, estados, `crypto-profile.schema.json`, `event-envelope.schema.json` y semillas sintéticas) solo se modifica con revisión del integrador y aviso a todo el equipo; nunca se renombra ni borra en silencio.
3. **Un módulo usa a otro solo por su puerto:** nunca importes repositorios, modelos ORM ni tablas internas de otro módulo.
4. **Cero repositorio en memoria descartable:** el backend corre desde el Día 1 contra PostgreSQL en Docker Compose con migraciones Alembic y roles de mínimo privilegio.
5. **Roles PostgreSQL separados:** la app usa exclusivamente `DATABASE_URL` (rol sin DDL `espe_app`, sin `UPDATE`/`DELETE` en `auditoria.eventos`); las migraciones Alembic y seeds usan `DATABASE_MIGRATION_URL` (dueño), jamás expuesta a FastAPI.
6. **Todo evento relevante deja rastro sin PII:** cada transición, carga, verificación criptográfica, denegación de acceso y cambio de configuración emite un evento hash-encadenado RFC 8785 (`auditoria.eventos`), sin cédulas, nombres, correos, tokens ni PDFs en claro.
7. **Reloj determinista (`hoy()` / `DEMO_FECHA`):** toda regla de plazos (SLA 3d/45d, expiración de certificados, frescura OCSP/CRL, feriados, TTL de tokens QR) consume una función centralizada `hoy()` configurable en pruebas; nunca uses `datetime.now()` directo en lógica de negocio.
8. **Verificación criptográfica automática y fail-closed:** SHA-256/384, firma digital, cadena de confianza y revocación se ejecutan automáticamente en servidor al ingerir un artefacto; ante error u OCSP desconocido, bloquea avance y aviso.
9. **Proporcionalidad (*«no toda la seguridad es buena»*):** no añadir controles desproporcionados (biometría, blockchain, microservicios innecesarios, criptografía casera); todo control debe enlazarse a un `R-##` / `RSEG-##`.
10. **Solo datos 100 % sintéticos y PKI de prueba claramente etiquetada:** prohibido subir secretos, claves privadas reales, cédulas o documentos reales.
11. **Antes de abrir PR a `develop`/`main`:** actualizar desde la rama base, ejecutar pruebas + linters + `gitleaks` en verde y adjuntar evidencia de pruebas en la descripción del PR.

---

## Propiedad de carpetas por integrante (5 personas)

| Integrante | Rol principal | Carpetas y archivos bajo su responsabilidad |
|---|---|---|
| **Alexander** | Núcleo de expedientes, contratos API e integraciones | `contracts/**`, `backend/app/main.py`, `backend/app/core/clock.py`, `backend/app/modules/expedientes/**`, `backend/app/modules/documentos/**`, `backend/app/modules/integracion/**`, `backend/app/modules/notificaciones/**`, `backend/tests/expedientes/**`, `backend/tests/integracion/**` |
| **Carlos** | Datos, roles BD, autorización, auditoría y agenda/cupos | `backend/alembic/**`, `backend/app/db/**`, `backend/app/modules/identidad/**`, `backend/app/modules/agenda/**`, `backend/app/modules/auditoria/**`, `backend/app/modules/privacidad/**`, `scripts/db/**`, `scripts/auditoria/**`, `backend/tests/seguridad/**`, `backend/tests/agenda/**` |
| **Stiven** | Motor de criptografía ágil, PKI/OCSP local y evidencias | `backend/app/modules/cripto/**`, `infra/pki-lab/**` (CA de prueba + simulador OCSP/CRL), `contracts/perfiles/**`, `backend/tests/cripto/**`, consolidación de evidencias de la matriz `R-01..R-30` |
| **Saray** | Interfaz web por rol, UX, accesibilidad y marca provisional | `frontend/**` (React + TypeScript + Vite, mocks por módulo `VITE_USE_MOCKS`, portal estudiante, paneles Director, Secretario Académico, UREG, Auditor y Admin PKI, agenda/reagendamiento, pruebas Vitest) |
| **Lazo** | Infraestructura Docker/Nginx, DevSecOps CI, pruebas E2E y red | `docker-compose.yml`, `infra/gateway/nginx.conf`, `.github/**` (CI/CD, `gitleaks`, `trivy` + SBOM), `scripts/concurrencia.py`, `scripts/caida_servicios.py`, `tests/e2e/**` (Playwright), `Documentos/red/**` (VM Windows + Network Notepad obligatorio) |

**Integrador de ramas (`develop` / `main`):** definir 1 responsable de merge en la reunión inicial (recomendado: **Alexander** o **Lazo** con revisión cruzada obligatoria de al menos 1 compañero antes de integrar).

---

## Mocks incrementales en frontend

El frontend soporta una variable `VITE_USE_MOCKS` (inspirada en `Sistema-ANT`):
- `all`: toda la interfaz opera con datos sintéticos congelados de `contracts/`.
- Lista separada por comas (ej. `integracion,agenda`): solo esos módulos usan mocks mientras los demás ya hablan con FastAPI real a través del gateway Nginx.
- `none`: 100 % integrado contra la API real.
