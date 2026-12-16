# AGENTS.md — Prototipo Sistema de Emisión y Retiro de Títulos ESPE

Reglas operativas para personas y agentes que trabajan en la **Fase 3 (Implementación)** dentro de este repositorio.

- **Plan vigente:** [`Documentos/planv2.0.0.md`](Documentos/planv2.0.0.md) (conserva [`Documentos/planv1.0.0.md`](Documentos/planv1.0.0.md) como referencia histórica).
- **Contrato API vigente:** [`backend/openapi.json`](backend/openapi.json) (`v0.2.0`, generado desde `backend/app/main.py`).
- **Matriz de riesgos:** [`Documentos/Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md`](Documentos/Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md).
- **Investigación (Fase 1) y SRS/Contratos (Fase 2):** carpeta hermana `../RetiroFuentes/`.

---

## Reglas duras de trabajo

1. **Escribe solo en las carpetas de tu dueño** (tabla de propiedad abajo). Si necesitas cambiar algo fuera de tu área, coordínalo con su dueño mediante PR o issue.
2. **Contrato congelado para ramas en paralelo:** [`backend/openapi.json`](backend/openapi.json), los 4 roles operativos (`estudiante`, `director`, `uar` — UREG, antes UAR —, `senescyt`) y los nombres de estado vigentes no se rompen ni renombran en silencio; cualquier cambio requiere regenerar `backend/openapi.json`, pasar `pytest` y avisar al equipo.
3. **Un módulo usa a otro solo por su adaptador/contrato:** `Store` (memoria → PostgreSQL de Carlos) y `demo_verify` (integridad demo → verificador PKI/OCSP de Stiven) se sustituyen sin acoplar lógica de negocio a detalles internos.
4. **Roles PostgreSQL separados al integrar BD:** la app usa `DATABASE_URL` (rol sin DDL `espe_app`, sin `UPDATE`/`DELETE` en la tabla de auditoría); las migraciones Alembic y seeds usan `DATABASE_MIGRATION_URL` (dueño), jamás expuesta a FastAPI.
5. **Todo evento relevante deja rastro encadenado y sin PII:** cada transición, carga, verificación criptográfica, denegación/revocación, cambio de `CryptoProfile`, cierre de calendario y entrega registra un evento hash-encadenado verificable por `/audit/verify`, sin nombres, cédulas, correos, tokens ni binarios en claro.
6. **Reloj determinista (`backend/app/clock.py` / `utc_now()` / `DEMO_NOW`):** toda regla de horario (`07:00–16:00` en `America/Guayaquil`), feriados 2027, cierres de sede, plazos y vigencia de certificados consume `utc_now()`; nunca uses `datetime.now()` o `date.today()` directo en lógica de negocio.
7. **Verificación criptográfica automática y fail-closed:** el digest (`SHA-256`/`SHA-384`), firma, cadena CA y estado OCSP/CRL se evalúan automáticamente en servidor al ingerir `resolucion`; ante fallo (`VERIFICACION_FALLIDA`) o estado desconocido/caído (`VERIFICACION_PENDIENTE_REVOCACION`), bloquea `/confirm` y avisos.
8. **Minimización LOPDP en retiro por familiar:** el portal muestra ambos mensajes informativos al agendar y **jamás pide datos ni copias de cédula del familiar**; `uar` registra el receptor al entregar (`estudiante` o `familiar`) y sube la constancia institucional en `PENDIENTE_CONSTANCIA_ENTREGA`.
9. **Proporcionalidad (*«no toda la seguridad es buena»*):** no añadir controles desproporcionados (biometría, blockchain, HSM físico, microservicios innecesarios, roles extra que dupliquen pantallas sin aporte proporcional); todo control debe enlazarse a un `R-##` / `T-##`.
10. **Solo datos 100 % sintéticos y PKI de prueba claramente etiquetada:** prohibido subir secretos, claves privadas reales, cédulas o documentos reales.
11. **Antes de abrir PR a `develop`/`main`:** actualizar desde la rama base, ejecutar pruebas + linters + `gitleaks` en verde y adjuntar evidencia de pruebas en la descripción del PR.

---

## Propiedad de carpetas por integrante (5 personas)

| Integrante | Rol principal | Carpetas y archivos bajo su responsabilidad |
|---|---|---|
| **Alexander** | Núcleo API, contratos, estados e integración final (Tareas 1 y 6) | `backend/app/main.py`, `backend/app/domain.py`, `backend/app/clock.py`, `backend/openapi.json`, `backend/README.md`, `backend/tests/test_api.py` y capa de integración de módulos |
| **Carlos** | PostgreSQL, roles BD, auth/RBAC, bitácora y calendario/cupos (Tarea 2) | `backend/alembic/**`, `backend/app/db/**`, `backend/app/modules/identidad/**`, `backend/app/modules/agenda/**`, `backend/app/modules/auditoria/**`, `scripts/db/**`, `scripts/auditoria/**`, `backend/tests/seguridad/**`, `backend/tests/agenda/**` |
| **Stiven** | Motor de criptografía ágil, PKI/OCSP local y evidencias (Tarea 4) | `backend/app/modules/cripto/**`, `infra/pki-lab/**` (CA de prueba + simulador OCSP/CRL), `backend/tests/cripto/**`, consolidación de evidencias de la matriz `R-01..R-30` |
| **Saray** | Interfaz web por rol, marca provisional y experiencia (Tareas 3 y 7) | `frontend/**` (React + TypeScript + Vite, `VITE_USE_MOCKS`, portal estudiante, paneles Director y UAR/UREG, copia provisional, agenda con los dos mensajes de retiro, pruebas Vitest) |
| **Lazo** | VM Windows + Network Notepad, Docker/Nginx, CI y pruebas integradas (Tareas 5 y 8) | `docker-compose.yml`, `infra/gateway/nginx.conf`, `.github/**`, `scripts/concurrencia.py`, `scripts/caida_servicios.py`, `tests/e2e/**`, `Documentos/red/**` (Network Notepad obligatorio) |

---

## Mocks incrementales en frontend

El frontend soporta `VITE_USE_MOCKS`:
- `all`: toda la interfaz opera con datos sintéticos alineados a [`backend/openapi.json`](backend/openapi.json).
- Lista separada por comas (ej. `agenda,cripto`): solo esos módulos usan mocks mientras los demás ya hablan con FastAPI real.
- `none`: 100 % integrado contra la API real.
