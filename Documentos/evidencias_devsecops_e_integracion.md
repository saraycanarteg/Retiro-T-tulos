# Evidencias de DevSecOps e integración — Lazo

Fecha de ejecución: **2026-12-16**
Matriz de referencia: [Matriz de Riesgos de Criptografía Ágil ESPE v1.1](./Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md)

Este documento consolida la evidencia de Lazo para el riesgo **R-16** y los tratamientos **T-04** y **T-08** (este último compartido con Carlos), además de las pruebas de integración L3–L4 del plan. Todas las pruebas usan datos, usuarios y documentos ficticios. Los resultados de CI provienen de ejecuciones reales en GitHub Actions; no se declara como cumplido ningún control sin evidencia.

## Fuentes de evidencia

| Fuente | Estado | Ubicación |
|---|---|---|
| Pipeline DevSecOps endurecido | PR abierto, pendiente de revisión | [PR #9](https://github.com/saraycanarteg/Retiro-T-tulos/pull/9) · `.github/workflows/ci.yml`, `docs/devsecops/` |
| Ejecución de CI sobre el PR #9 (commit `3f4e9f4`) | Completada | [Run 49945958689](https://github.com/saraycanarteg/Retiro-T-tulos/actions/runs/49945958689) |
| Bootstrap de políticas confiables | Integrado en `main` (PR #7) | `scripts/devsecops/` |
| Pruebas finales de integración L3–L4 | PR abierto, checks en verde | [PR #12](https://github.com/saraycanarteg/Retiro-T-tulos/pull/12) · `docs/testing/pruebas-finales-integracion.md` |

Hasta que se integren los PR #9 y #12, las rutas `docs/devsecops/`, `docs/testing/` y el nuevo `ci.yml` existen solo en esas ramas.

## Ejecución reproducible

**Pruebas del pipeline** (desde la raíz del repositorio):

```text
python -m unittest discover --start-directory scripts/devsecops --pattern "test_*.py" --verbose
```

Resultado en CI (run 49945958689): **71 tests, OK**.

**Pruebas de integración** (stack completo de Docker Compose, ver `docs/testing/pruebas-finales-integracion.md`):

```text
python tests/e2e/pruebas_finales_integracion.py --report resultados.json
```

Resultado sobre `main` @ `ada1a39`: **7/7 escenarios, 86/86 comprobaciones PASS**.

## Resultado de CI en el PR #9 (commit `3f4e9f4`)

| Job | Resultado | Detalle |
|---|---|---|
| Backend unit tests y OpenAPI | ✅ | 40 passed, 45 skipped (los omitidos requieren PostgreSQL y se ejecutan en el job de integración) |
| Integración PostgreSQL 16 + S3 SigV4 | ✅ | 85 passed |
| Frontend TypeScript, Vitest y build | ✅ | Vitest: 20 passed |
| Pruebas de scripts DevSecOps | ✅ | 71 tests OK |
| SCA (pip-audit + npm audit) | ✅ | "No known vulnerabilities found" / "found 0 vulnerabilities" |
| SAST Semgrep | ✅ | ERROR=2, ambos cubiertos por excepciones revisadas; ninguno bloqueante |
| Secret scanning Gitleaks | ✅ | "no leaks found" en los commits del PR |
| SonarCloud | ✅ | Quality Gate aprobado |
| Trivy configuración e imágenes | ❌ | Imagen backend (Debian 13.8): 49 HIGH y 21 UNKNOWN; ningún CRITICAL |
| DevSecOps gate | ❌ | Bloquea por `container-security` (Trivy), como exige la política |

## Trazabilidad de riesgos y tratamientos de Lazo

### R-16 — Plataforma / CI-CD (compromiso de dependencias o del pipeline)

| Control propuesto en la matriz | Evidencia | Estado |
|---|---|---|
| SCA | Job `sca`: `pip-audit --strict --require-hashes` sobre `backend/requirements-lock.txt` y `npm audit --audit-level=high` sobre `frontend/package-lock.json`. Bloquea ante vulnerabilidades | ✅ Implementado y en verde |
| Fijar dependencias | Python: lock con hashes (`--require-hashes`, `--only-binary :all:`). npm: `package-lock.json` v3 con `npm ci --ignore-scripts`. Acciones de GitHub fijadas por SHA completo. Imágenes de Semgrep, Gitleaks, Trivy y SeaweedFS fijadas por digest | ✅ Implementado. Excepción: la imagen de servicio PostgreSQL usa etiqueta y no digest |
| Revisar cambios | Políticas y evaluadores se cargan desde un commit de `main` y se verifican por SHA-256 (`trusted-policy.sha256.json`); un PR no puede sustituirlos. Prueba local: un PR con evaluadores que siempre devuelven 0 sigue bloqueado | ✅ Implementado. ⏳ Falta la protección de rama: `main` no exige revisión ni checks |
| Runners aislados / efímeros | Runners alojados por GitHub (`ubuntu-24.04`), efímeros por job. `GITHUB_TOKEN` con `contents: read` en todo el workflow; `persist-credentials: false`; sin `pull_request_target`; escáneres en contenedores con el código montado en solo lectura | ✅ Implementado |
| Secretos OIDC / vault de corta duración | El pipeline no usa secretos del repositorio. Las credenciales S3 de integración se generan aleatoriamente por ejecución y se enmascaran | ✅ No aplica por ahora: no hay despliegue. Pasa a ser obligatorio si se añade un despliegue |
| Detección de secretos | Gitleaks con configuración confiable, sin `.gitleaksignore` del PR, `--redact=100` | ✅ Implementado y en verde |
| Análisis estático | Semgrep (`p/python`, `p/typescript`) sin `nosem` ni `.semgrepignore` del PR; bloquea severidad ERROR no revisada | ✅ Implementado y en verde |
| Imágenes de contenedor | Trivy sobre configuración, imágenes construidas y secretos en imágenes | ⚠️ Implementado; **bloquea** por CVE de la imagen base del backend |
| **SBOM por release** | No se genera | ❌ Pendiente |
| **Firma / atestación de build** | No se firman ni atestan artefactos | ❌ Pendiente |
| Auditoría del pipeline | Historial de Actions con informes publicados como artefactos (Semgrep, SARIF de Gitleaks redactado, Trivy saneado, SCA), con retención de 14 días | ✅ Implementado |

**Riesgo residual:** no se puede reducir todavía al nivel estimado (Medio). Faltan SBOM, firma de artefactos y protección de `main`, y el gate está en rojo por Trivy.

### T-04 — Seguridad de API y pruebas SAST/DAST/SCA/pentest con foco en acceso entre expedientes

| Componente | Evidencia | Estado |
|---|---|---|
| SAST | Semgrep en CI (arriba) y SonarCloud con Quality Gate aprobado | ✅ |
| SCA | pip-audit y npm audit en CI (arriba) | ✅ |
| Acceso entre expedientes | Integración backend (`tests/integracion/test_pg_api.py`: aislamiento por rol en `GET /cases`, otro estudiante y otro director reciben 404, SENESCYT 403). E2E por el gateway: otro estudiante recibe 404 y SENESCYT no lee ni lista expedientes (E3, E7) | ✅ Aprobado |
| Autorización por acción | E2E: el estudiante no crea cupos, no registra entregas, no carga constancias, no descarga documentos ni verifica la auditoría (403); la UAR no deposita resoluciones (403) | ✅ Aprobado |
| Validación de entradas | E2E: constancias no PDF o con extensión inválida, horarios de sede fuera de rango y resoluciones con hash discordante se rechazan (422) | ✅ Aprobado |
| **DAST** | No se ejecutó un escaneo dinámico (por ejemplo OWASP ZAP) contra el stack | ❌ Pendiente |
| **Pentest** | No realizado | ❌ Pendiente |

Criterio de la matriz, "sin hallazgos críticos abiertos; pruebas de autorización aprobadas": **las pruebas de autorización están aprobadas y no hay CRITICAL abiertos**. Quedan HIGH de la imagen base, DAST y pentest.

### T-08 — Auditoría inmutable, alertas, respuesta, backups aislados y restauración (con Carlos)

| Componente | Evidencia | Estado |
|---|---|---|
| Auditoría encadenada | Cada operación de negocio registra un evento con `prev_hash` y `event_hash` (`tests/auditoria/test_audit_chain.py` en CI) | ✅ |
| Detección de alteración | E2E E6: se modificó un evento de entrega directamente en la BD y `GET /audit/verify` devolvió `valid=false`, `broken_seq=33`, "event_hash no coincide con el contenido almacenado" | ✅ Probado |
| Integridad de documentos | E2E E6: se sobrescribió en S3 una constancia; la descarga se bloqueó con "Integridad comprometida" y no entregó los bytes alterados | ✅ Probado |
| Backups cifrados y restauración | Responsabilidad de Carlos (C4): `tests/respaldo/` se ejecuta en el job de integración de CI (85 passed) | ✅ En CI (detalle en la evidencia de Carlos) |
| **Alertas y respuesta a incidentes** | No existe alerta automática ante `valid=false` o "Integridad comprometida", ni un procedimiento de respuesta documentado | ❌ Pendiente |
| Borrado del último evento | Limitación documentada: sin ancla externa no se detecta | ⚠️ Limitación conocida |

## Pruebas de integración L3–L4

Detalle completo en `docs/testing/pruebas-finales-integracion.md` ([PR #12](https://github.com/saraycanarteg/Retiro-T-tulos/pull/12)).

| Escenario del plan | Resultado |
|---|---|
| Feriados y cierres de sede (incluye "Feriado o cierre de sede", Carlos y Lazo) | PASS |
| Horario 07:00–16:00 (incluye "Hora fuera de 07:00–16:00", Carlos y Lazo) | PASS |
| Retiro personal, de la solicitud al retiro (L4) | PASS |
| Retiro por representante y constancia UAR | PASS (sin datos del representante, ver límites) |
| Fallo de verificación (L4) | PASS |
| SENESCYT simulado | PASS (SNIESE no existe en el código) |

## Pendientes y límites

| Pendiente | Afecta a | Responsable sugerido |
|---|---|---|
| Decidir el tratamiento de los CVE de la imagen base del backend (actualizar imagen o excepciones revisadas con caducidad) | R-16, gate del PR #9 | Equipo |
| Proteger `main` con "DevSecOps gate" y SonarCloud obligatorios y revisión requerida | R-16 | Saray (administradora) |
| Generar SBOM por release (por ejemplo Syft o `trivy sbom`) | R-16 | Lazo |
| Firmar o atestar artefactos de build | R-16 | Lazo |
| DAST contra el stack (por ejemplo OWASP ZAP baseline) | T-04 | Lazo |
| Pentest con foco en acceso entre expedientes | T-04 | Lazo / institución |
| Alertas y procedimiento de respuesta ante integridad fallida | T-08 | Lazo y Carlos |
| Pruebas de interfaz E2E automatizadas (Playwright, según el plan) | L4 | Lazo y Saray |
| Diagrama de red editable en Network Notepad (VM Windows) | L2, L4 | Lazo |

Estas evidencias provienen de un prototipo académico con datos sintéticos. No acreditan la seguridad de un despliegue de producción ni sustituyen la validación institucional.
