# Plan de desarrollo v2.0.0 — Sistema de emisión y retiro de títulos ESPE

> **Evolución respecto a [`planv1.0.0.md`](planv1.0.0.md):** incorpora la verificación normativa vigente al 15 de diciembre de 2026 (`../RetiroFuentes/`), los requerimientos explícitos de clase (traslados, criptografía ágil ante protocolos obsoletos, SHA-256 automático, depósito SENESCYT sin lectura y seguridad proporcional *«no toda la seguridad es buena»*), corrige callejones sin salida de los diagramas v1, rebalancea la carga del equipo y adopta prácticas probadas de `Prueba` y `Sistema-ANT` (contratos congelados, roles BD sin DDL, bitácora RFC 8785, gateway de origen único, PKI/OCSP de laboratorio y CI DevSecOps).

---

## 1. Problema, objetivo y alcance

### 1.1 El problema operativo («es más grave de lo que parece»)
Graduandos que residen en otras provincias o ciudades deben viajar presencialmente a la ESPE para gestionar o retirar su título; ante un impedimento no advertido, un expediente incompleto o la indisponibilidad de atención, pierden el viaje y deben regresar otro día. A esto se suman:
- riesgo de exposición o suplantación documental (copias provisionales sin control, adjuntos en correo, acceso indebido a expedientes);
- verificación frágil cuando se confunde un hash manual con autenticidad criptográfica;
- rigidez frente a protocolos criptográficos obsoletos que obliga a reescribir sistemas enteros cuando un algoritmo deja de ser seguro.

### 1.2 Objetivo
Desarrollar un sistema web **modular, resiliente, escalable y seguro** para solicitar, certificar, registrar/legalizar y retirar títulos profesionales de la ESPE, implementando **criptografía ágil** y justificando cada control de forma **proporcional** según [`Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md`](Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md).

### 1.3 Alineación normativa vigente (verificada al 15-dic-2026) y alcance académico
La investigación en `../RetiroFuentes/` verificó en vivo tres hechos normativos actuales:
1. **SENESCYT → MINEDEC (vigente):** mediante el **Decreto Ejecutivo No. 100 (agosto de 2025)**, la SENESCYT fue absorbida por el **Ministerio de Educación, Deporte y Cultura (MINEDEC)** como **Viceministerio de Educación Superior**; el portal `titulos-edusuperior.minedec.gob.ec` y las FAQ vigentes de la ESPE operan bajo `SNIESE-MINEDEC`.
2. **Auto-registro SNIESE vs. resolución externa:** bajo el **Acuerdo `SENESCYT-2022-009` (vigente)**, en el trámite nacional ordinario la ESPE realiza **auto-registro institucional en el SNIESE** dentro de los **45 días** desde el *Acta consolidada* (la legalización ante el Viceministerio aplica para uso exterior y existen resoluciones en casos excepcionales/anulaciones).
3. **`UAR` → `Unidad de Registro (UREG)` (documentado):** mediante reformas al ROGOP (`ESPE-HCU-RES-2023-015`, `ESPE-HCU-RES-2024-056`) y el Manual de Puestos (`OR-2024-255-ESPE-a-1`), la histórica *Unidad de Admisión y Registro (UAR)* se dividió en **Unidad de Admisión (UAD)** y **Unidad de Registro (UREG)** (`ureg@espe.edu.ec`). En este plan se usa **`UREG (antes UAR)`** para mantener rigor oficial y trazabilidad con la matriz v1.1.

**Conciliación técnica mediante puerto conectable (`IntegracionNacionalPort`):**
Para cumplir simultáneamente con la **realidad normativa** y el **escenario de clase** (*«personal de la SENESCYT no debería ser capaz de leer los archivos pero sí subir la resolución de aprobación»*), el sistema expone un puerto intercambiable con dos adaptadores sin modificar el flujo de negocio:
- **`SnieseAutoRegistroAdapter` (modo ordinario real):** UREG genera y envía la nómina CSV validada al simulador SNIESE-MINEDEC y recibe constancia/resolución firmada de registro.
- **`DepositoResolucionExternaAdapter` (modo depósito externo write-only):** la cuenta externa `SENESCYT/MINEDEC` solo puede invocar `POST` autenticado para depositar la resolución firmada + manifiesto hash, con **cero acceso de lectura, listado o descarga (`403`)** sobre expedientes o archivos de la ESPE.

> **Frontera del prototipo:** la PKI local, el simulador OCSP/CRL y los adaptadores SNIESE/MINEDEC son entornos de prueba claramente identificados con datos 100 % sintéticos. Ningún documento generado en la demostración se presentará como título oficial.

---

## 2. «No toda la seguridad es buena»: justificación proporcional de controles

Todo control incluido se justifica por un riesgo concreto (`R-01..R-30`) y se documentan explícitamente los controles **descartados** para evitar sobre-ingeniería:

| Decisión | Control | Justificación proporcional |
|---|---|---|
| **Incluido** | Verificación automática server-side (`SHA-256/384` + firma + cadena + OCSP/CRL fail-closed) | Elimina el riesgo de error u omisión humana de un clic manual y cubre `R-07`, `R-08`, `R-29` sin fricción para el usuario. |
| **Incluido** | `CryptoProfile` versionado + aprobación dual + lectura histórica dual | Cumple directamente el requisito central de **criptografía ágil** (`CR-08`, `R-30`) con bajo costo de código (JSON Schema + patrón adaptador). |
| **Incluido** | Roles PostgreSQL sin DDL + bitácora hash-encadenada RFC 8785 + verificador externo | Garantiza no repudio y detección de alteración (`R-17`) sin necesidad de infraestructura distribuida pesada. |
| **Incluido** | Separación `pii_vault` vs. `auditoria.eventos` + QR JWS sin PII | Cumple LOPDP (`R-15`, `R-24`, `R-26`) sin destruir la inmutabilidad ni contradecir la conservación legal del libro de grados (`LOPDP art. 18`). |
| **Incluido** | Monolito modular FastAPI + gateway Nginx de origen único + simuladores desacoplados en Docker | Resuelve cookies/CSRF/CORS (`R-21`, `R-22`) y demuestra resiliencia/modularidad sin la complejidad de microservicios prematuros. |
| **Descartado** | Biometría para login o retiro presencial | Dato sensible bajo LOPDP (exige ley habilitante y EIPD); innecesario cuando un QR firmado sin PII + cédula presencial + entrega única en BD mitiga `R-15`. |
| **Descartado** | Blockchain / DLT | Complejidad y costo injustificados frente a PostgreSQL *append-only* + cadena criptográfica verificable externamente. |
| **Descartado** | HSM físico / Keycloak en clúster / Kubernetes en el prototipo | Desproporcionado para 5 estudiantes; se modela mediante interfaces limpias (`KmsPort`, `PkiPort`) con PKI/OCSP local y Argon2id + TOTP, dejando lista la sustitución en producción. |
| **Descartado** | Confirmación manual de UREG para cada turno normal de retiro | Genera cuellos de botella y retrasa viajes; el cupo se confirma atómicamente en servidor y UREG solo reagenda por excepción (con motivo obligatorio). |

---

## 3. Roles, segregación de funciones y permisos

La autorización se aplica en el servidor por `(rol, expediente, acción, estado)` con política *deny-by-default*.

| Rol | Acciones permitidas | Restricciones clave |
|---|---|---|
| **Estudiante** | Abrir solicitud, consultar su expediente, ver copia provisional marcada antes de recepción oficial, agendar/reagendar con motivo, autorizar tercero para retiro. | Sin acceso a expedientes ajenos (`403`/`404`); sin copia provisional desde `RESOLUCION_RECIBIDA`; sin carga de documentos firmados. |
| **Director/a de Carrera** | Registrar *Informe de cumplimiento curricular* o impedimentos **mediante formulario estructurado**. | **Prohibida toda carga de archivos (`403`)**; limitado a sus carreras. |
| **Secretario/a Académico/a** | Verificar legalidad/completitud, emitir *Certificado de malla*, registrar *Acta del libro de grados* (firmada por Director, Secretario y Estudiante) y elaborar *Acta consolidada*; devolver con impedimentos. | No puede aprobar cumplimiento curricular del Director ni confirmar entrega física (segregación real de la ESPE). |
| **UREG (antes UAR)** | **Único funcionario universitario autorizado a subir archivos firmados** (acta consolidada firmada, certificación provisional, nómina CSV SNIESE), revisar verificación, confirmar disponibilidad, reagendar por excepción con motivo y registrar entrega física única (titular o tercero autorizado). | Cuenta nominal + MFA (TOTP en prototipo); bloqueado de confirmar/avisar sin verificación criptográfica `VALIDA`; imposible doble entrega. |
| **SENESCYT / MINEDEC (Externo)** | **Acceso externo estrictamente `write-only`:** depositar resolución oficial firmada + manifiesto hash (`POST` autenticado con firma + `nonce` + idempotencia). | **Cero lectura, listado o descarga (`403`)** de expedientes o archivos universitarios. |
| **Admin Seguridad / PKI** | Proponer/aprobar cambios de `CryptoProfile`, anclas CA de prueba y gestión de roles. | **Aprobación dual obligatoria (`requested_by <> approved_by`)**; sin acceso ordinario a PDFs/expedientes estudiantiles. |
| **Auditor / DPO** | Solo lectura sobre bitácora encadenada, verificador de integridad, conciliaciones diarias y solicitudes LOPDP. | Cero permisos de escritura/mutación. |
| **Servicio del sistema** | Verificación criptográfica automática, *outbox* de avisos/integración, alertas SLA 3d/45d y conciliación diaria. | Cuentas internas con privilegio mínimo. |

---

## 4. Flujo corregido y máquina de estados

Diagramas editables de referencia: [`diagramas/propuesta-flujo-v2.mmd`](diagramas/propuesta-flujo-v2.mmd) y [`diagramas/propuesta-estados-v2.mmd`](diagramas/propuesta-estados-v2.mmd).

1. **Solicitud (`SOLICITUD_ENVIADA`):** el estudiante abre expediente; el sistema valida carrera habilitada por CES (`vigente` o `no_vigente_habilitado`) y evita duplicados activos.
2. **Cumplimiento curricular (`REVISION_CURRICULAR`):** el Director/a registra cumplimiento vía formulario (sin archivos). Si hay impedimentos, pasa a `DETENIDO_IMPEDIMENTOS` con motivo y **permite subsanación y retorno** sin borrar historial.
3. **Certificación documental (`REVISION_SECRETARIA`):** el Secretario/a Académico/a verifica legalidad, registra *Certificado de malla*, *Acta del libro de grados* y elabora *Acta consolidada*; si falta algo, devuelve a `DETENIDO_IMPEDIMENTOS` con retorno trazable.
4. **Emisión UREG y nómina SNIESE (`PENDIENTE_EMISION_UREG` → `NOMINA_SNIESE_ENVIADA`):** UREG sube el *Acta consolidada* firmada (activando el **reloj SLA de 3 días** de portafolio y **45 días** de registro SNIESE), registra refrendación del Rector/a y envía lote CSV validado (anti-fórmulas, esquema estricto, idempotencia). Mientras tanto, el estudiante ve copia provisional marcada en cada página **«NO OFICIAL — SIN LEGALIZACIÓN/REGISTRO SNIESE-MINEDEC»**.
5. **Recepción oficial (`RESOLUCION_RECIBIDA`):** entra por `SnieseAutoRegistroAdapter` o por depósito externo `write-only` de `SENESCYT/MINEDEC` (`DepositoResolucionExternaAdapter`). **Desde este instante el backend revoca/oculta la copia provisional y expone al estudiante únicamente carrera y fecha de emisión** (`Cache-Control: no-store`).
6. **Verificación criptográfica automática (`VERIFICACION_AUTOMATICA`):** disparada **automáticamente en servidor (sin clic manual)** al ingerir el archivo bajo el `CryptoProfile` activo:
   - calcula digest exacto (`SHA-256`/`SHA-384`), valida manifiesto, firma digital (PAdES / manifiesto), cadena CA, vigencia y OCSP/CRL (**fail-closed**);
   - si falla → `VERIFICACION_FALLIDA` (bloquea avance/aviso, audita incidencia y solicita nueva carga);
   - si OCSP/CRL está caído o `unknown` → `VERIFICACION_PENDIENTE_REVOCACION` (fail-closed, reintento en *outbox*);
   - si pasa todo → `VERIFICADO_PENDIENTE_CONFIRMACION`.
7. **Confirmación y aviso (`TITULO_LISTO_RETIRO`):** UREG confirma disponibilidad física; solo entonces el *outbox* idempotente envía correo **sin adjuntos ni PII sensible**.
8. **Agenda atómica (`TURNO_AGENDADO`):** estudiante elige sede, día hábil (validando feriados y fines de semana) y franja con `SELECT ... FOR UPDATE`; el sistema emite **token QR JWS sin PII** de un solo uso. Estudiante o UREG pueden reagendar con **motivo obligatorio** (revoca QR previo y registra fecha anterior, nueva fecha, actor y motivo). Opcionalmente el estudiante registra autorización de tercero.
9. **Entrega única (`TITULO_ENTREGADO`):** UREG verifica identidad presencial del titular (o tercero autorizado), consume atómicamente el QR y registra entrega con comprobante (`UNIQUE (expediente_id)` impide segunda entrega).
10. **Conciliación y correcciones post-registro:** corte diario cruza actas/lotes/verificaciones/entregas; eventuales correcciones o anulaciones (30 días) usan `CORRECCION_SOLICITADA` / `ANULADO` con aprobación dual.

---

## 5. Arquitectura y stack técnico

Monolito modular con puertos explícitos, contratos congelados y simuladores desacoplados en Docker Compose:

| Área | Tecnología | Uso y justificación |
|---|---|---|
| **Gateway** | Nginx (`nginx:1.27-alpine`) | Origen único para SPA + API (resuelve cookies `HttpOnly`/`SameSite` y CSRF), oculta cabeceras técnicas y aplica rate limit base. |
| **Frontend** | React, TypeScript y Vite | Pantallas por rol, tipos alineados con OpenAPI y mocks incrementales por módulo (`VITE_USE_MOCKS`). |
| **Backend** | Python 3.12+ y FastAPI | API modular por dominios (`identidad`, `expedientes`, `documentos`, `cripto`, `integracion`, `agenda`, `auditoria`, `privacidad`), RFC 9457, OpenAPI 3.1 y reloj centralizado `hoy()`. |
| **Datos** | PostgreSQL 17, SQLAlchemy y Alembic | Esquemas separados por módulo, invariantes `CHECK`/`UNIQUE`, rol operativo sin DDL (`espe_app`) y transacciones ACID para cupos. |
| **Documentos** | MinIO (S3 privado local) | Separación física de binarios y metadatos; bucket privado sin URLs públicas; entrega mediada por autorización de estado. |
| **Criptografía y PKI Lab** | `hashlib`, `cryptography`, `pyHanko` + contenedor `pki-lab` (CA de prueba + mock OCSP/CRL) | Verificación automática mediante adaptador gobernado por `CryptoProfile` versionado; permite probar `good`, `revoked`, `unknown`, `expired` y caída `503` de OCSP/CRL. |
| **Pruebas y DevSecOps** | `pytest`, `httpx`, Vitest, Playwright, `gitleaks`, `trivy` (SBOM CycloneDX), `ruff`, `mypy` | Cobertura unitaria, contratos, autorización negativa, concurrencia `50 → 1`, cadena de auditoría y E2E. |
| **Diagrama de red** | VM Windows + **Network Notepad (obligatorio)** | Diagrama editable alineado con zonas de confianza y redes reales de Docker Compose. |

---

## 6. Reparto rebalanceado de tareas (5 integrantes en paralelo)

Se elimina el cuello de botella de v1 (donde Alexander concentraba 11 riesgos y todo el backend + Docker) y el repositorio en memoria descartable de A2. **Día 1:** todos trabajan sobre `contracts/` congelados y PostgreSQL + MinIO + `pki-lab` levantados con Docker Compose.

| Integrante | Primero (Sprint 1) | Después (Sprint 2) | Al final (Sprint 3) |
|---|---|---|---|
| **Alexander** | Congelar `contracts/` (OpenAPI 3.1, errores, semillas) y crear núcleo FastAPI + reloj `hoy()` | Implementar flujo de expedientes (solicitud, Director, Secretario, UREG, SLA 3d/45d) y cargas privadas en MinIO | Implementar `IntegracionNacionalPort` (SNIESE CSV + depósito externo write-only), outbox de avisos y conciliación diaria |
| **Carlos** | Diseñar esquemas PostgreSQL + Alembic + roles BD sin DDL (`scripts/db/roles.py` y `verificar_roles.py`) | Implementar autenticación (Argon2id + TOTP + sesiones), RBAC server-side, `pii_vault` y bitácora RFC 8785 + verificador externo | Implementar módulo de agenda/cupos atómicos (`SELECT ... FOR UPDATE`), QR JWS sin PII, entrega única y respaldo/restauración cifrada |
| **Stiven** | Levantar `infra/pki-lab` (CA prueba v1/v2 + simulador OCSP/CRL) y validar `crypto-profile.schema.json` | Implementar motor de verificación automática (`SHA-256/384` + `pyHanko`/manifiesto + cadena + OCSP fail-closed) | Implementar gestión dual de perfiles (`v1 → v2`, no-downgrade, lectura dual, rollback) y consolidar matriz de evidencias `R-01..R-30` |
| **Saray** | Diseñar vistas por rol con `VITE_USE_MOCKS=all` (estados, impedimentos, mensajes claros que evitan viajes) | Construir portal estudiante (watermark por página + ocultamiento posterior), paneles Director, Secretario y UREG | Conectar API real progresivamente, construir agenda/reagendamiento/autorización tercero, panel Auditor/PKI y pruebas Vitest + accesibilidad |
| **Lazo** | Armar `docker-compose.yml` + gateway Nginx + CI GitHub Actions (`gitleaks`, `trivy`, SBOM, linters) y preparar VM Windows + Network Notepad | Dibujar red con zonas de confianza en Network Notepad y crear suites de integración, concurrencia (`50 → 1`) y caída externa/OCSP | Actualizar diagrama de red, ejecutar pruebas E2E Playwright completas, empaquetar ZIP y preparar guía de defensa |

---

## 7. Fichas detalladas de trabajo y criterios de aceptación

### Alexander — Contratos, expedientes e integraciones
| Orden | Trabajo | Prueba antes de subir | Criterio de aceptación |
|---|---|---|---|
| **A1** | Publicar `contracts/` congelados (OpenAPI 3.1, RFC 9457, estados, semillas sintéticas), estructura FastAPI y `core/clock.py` (`hoy()`) | Arranque en Docker + `GET /api/salud` + validación OpenAPI | Contratos versionados consumibles por frontend, backend y pruebas |
| **A2** | Implementar expedientes (elegibilidad CES, formulario Director sin archivos, certificación Secretario Académico, devolución y retorno de impedimentos, reloj SLA 3d/45d) sobre PostgreSQL | Solicitud válida, carrera no habilitada, impedimento + subsanación, transición inválida y prueba de segregación | Solo avanza con permisos/requisitos válidos; historial de revisiones intacto |
| **A3** | Implementar carga UREG a MinIO privado, copia provisional con marca por página, nómina CSV SNIESE (anti-fórmulas) y `IntegracionNacionalPort` (`SnieseAutoRegistroAdapter` + `DepositoResolucionExternaAdapter` write-only) | Director intenta cargar (`403`); `SENESCYT` intenta leer/descargar (`403`); CSV con `=CMD()` rechazado (`422`); depósito duplicado/replay (`MA-03`, `MA-06`) | Permisos asimétricos probados; copia provisional bloqueada desde `RESOLUCION_RECIBIDA` (`MA-07`) |
| **A4** | Integrar verificación automática de Stiven, confirmación UREG, *outbox* idempotente de avisos sin adjuntos y conciliación aritmética diaria | Confirmar/avisar con verificación fallida o pendiente (`409`); reintento sin doble correo; discrepancia detectada en conciliación | Cero avisos antes de `VALIDA` + confirmación UREG; conciliación reporta varianzas |

### Carlos — Datos, seguridad BD, auditoría y agenda/entrega
| Orden | Trabajo | Prueba antes de subir | Criterio de aceptación |
|---|---|---|---|
| **C1** | Crear migraciones Alembic por esquema con invariantes `CHECK`/`UNIQUE`, `scripts/db/roles.py` (`espe_app` sin DDL ni `UPDATE`/`DELETE` en auditoría) y `verificar_roles.py` | Ejecutar migraciones en base limpia + `verificar_roles.py` | Esquema reproducible y `espe_app` bloqueado por PostgreSQL ante DDL o alteración de bitácora |
| **C2** | Implementar identidad (Argon2id, TOTP MFA para personal, cookies seguras, rate limit, rotación/revocación de sesión), RBAC server-side, `pii_vault` y bitácora RFC 8785 + verificador externo + `alterar_bitacora_demo.py` | Matriz `rol × endpoint × expediente` (`MA-01`, `MA-02`), demo de alteración DBA detectada por verificador externo (`MA-10`), logs sin PII | Acceso denegado por defecto; cadena detecta `seq` alterado; cero PII en logs/bitácora |
| **C3** | Implementar API + transacciones de agenda/cupos (`SELECT ... FOR UPDATE`), feriados, reagendamiento con motivo obligatorio, autorización de tercero, QR JWS sin PII y entrega única (`UNIQUE (expediente_id)`) | Concurrencia `50 → 1`, feriado, reagendar sin motivo (`422`), reuso de QR (`409`), fallo de cotejo con rollback y doble entrega (`MA-08`) | Exactamente 1 cupo otorgado; historial conserva actor y motivo; entrega única y trazable |
| **C4** | Implementar respaldo cifrado de PostgreSQL/MinIO y procedimiento reproducible de restauración + verificación de cadena de auditoría | Destruir base de prueba, restaurar en instancia aislada y ejecutar verificador de cadena | Registros, relaciones e integridad de bitácora recuperados al 100 % |

### Stiven — Criptografía ágil, PKI/OCSP de laboratorio y evidencias
| Orden | Trabajo | Prueba antes de subir | Criterio de aceptación |
|---|---|---|---|
| **V1** | Construir `infra/pki-lab` (CA raíz/intermedia de prueba v1 y v2, emisores UREG y MINEDEC, simulador OCSP/CRL controlable) y contrato del verificador | Emitir PDF PAdES + manifiesto de prueba y consultar OCSP `good`/`revoked`/`unknown`/`503` | Laboratorio PKI reproducible en Docker Compose, etiquetado como prueba |
| **V2** | Implementar verificación automática (`SHA-256/384` sobre bytes exactos + firma PAdES/manifiesto + cadena + vigencia + OCSP/CRL fail-closed) | 1 byte alterado, firma inválida, CA desconocida, cert revocado/expirado y OCSP caído (`MA-04`, `MA-05`) | Jamás validación silenciosa; fail-closed verificado y persistido en `cripto.verificaciones` |
| **V3** | Implementar gestión versionada de `CryptoProfile` con aprobación dual (`requested_by <> approved_by`), rechazo de algoritmos obsoletos, migración `v1 → v2` sin downgrade, lectura histórica dual y rollback | Autoaprobación (`403`), perfil con `SHA-1` (`422`), rotar `v1 → v2`, validar archivo histórico `v1` y rechazar nueva carga `v1` (`MA-09`) | Flujo de negocio intacto al cambiar protocolo; rollback auditable |
| **V4** | Consolidar paquete de evidencias trazado a `R-01..R-30` y `MA-01..MA-10` con comandos, salidas y estado residual justificado | Verificar que cada riesgo crítico/alto tenga evidencia ejecutable y proporcional | Matriz de evidencias reproducible y lista para defensa |

### Saray — Interfaz por rol, marca provisional y experiencia
| Orden | Trabajo | Prueba antes de subir | Criterio de aceptación |
|---|---|---|---|
| **S1** | Diseñar pantallas por rol con `VITE_USE_MOCKS=all` (flujo estudiante, impedimentos y subsanación, Director, Secretario, UREG) | Recorrer todos los estados incluyendo impedimentos y verificación fallida | Mensajes claros por estado (evitan viajes innecesarios); navegación por teclado |
| **S2** | Implementar visor/descarga de copia provisional marcada en cada página y cambio de vista tras recepción oficial (solo carrera y fecha) + paneles operativos | Verificar marca en pantalla/impresión; comprobar ausencia de enlace tras `RESOLUCION_RECIBIDA` (`MA-07`) | Solo acciones habilitadas visibles; cero HTML dinámico sin sanitizar (`R-22`) |
| **S3** | Conectar API real vía Nginx (`VITE_USE_MOCKS=none`), construir agenda, reagendamiento con motivo obligatorio, autorización de tercero y vista QR sin PII | Reservar, reagendar como estudiante y UREG, omitir motivo (`422`), revisar payload QR | Confirmación clara con fecha/hora/sede y QR sin PII |
| **S4** | Construir paneles ligeros para `Auditor/DPO` (estado de cadena y conciliación) y `Admin PKI` (aprobación dual de perfiles) + pruebas Vitest y accesibilidad | Ejecutar suite Vitest + revisión teclado/contraste/CSP | Cobertura de flujos críticos y cero advertencias de seguridad frontend |

### Lazo — Infraestructura, DevSecOps CI, pruebas de resiliencia y red
| Orden | Trabajo | Prueba antes de subir | Criterio de aceptación |
|---|---|---|---|
| **L1** | Crear `docker-compose.yml` (Nginx, Frontend, FastAPI, PostgreSQL, MinIO, `pki-lab`), pipeline GitHub Actions (acciones fijadas por SHA, `gitleaks`, `trivy` + SBOM, `ruff`/`pytest`/`vitest`) y preparar VM Windows + Network Notepad | `docker compose up --build` limpio + ejecución verde de CI + abrir/guardar archivo en Network Notepad | Entorno reproducible con 1 comando y CI bloqueando secretos o fallos críticos |
| **L2** | Dibujar arquitectura de red en Network Notepad reflejando exactamente zonas de confianza (DMZ/Nginx, App, PKI/OCSP, BD/MinIO privados, zona externa SNIESE/MINEDEC) | Contrastar puertos y límites de confianza con `docker-compose.yml` y `T-01` | Archivo editable + exportación legible y coherente con el prototipo |
| **L3** | Implementar scripts reproducibles `scripts/concurrencia.py` (`50 → 1`), `scripts/caida_servicios.py` (caída OCSP y externo -> modo degradado + outbox) y pruebas E2E Playwright | Ejecutar suites contra stack Docker completo y guardar logs de evidencia | Pruebas repetibles con resultados deterministas (`MA-05`, `MA-08`) |
| **L4** | Actualizar diagrama final en Network Notepad, ejecutar recorrido E2E completo (incluyendo demo de rotación criptográfica y alteración de bitácora) y empaquetar ZIP entregable | Verificar que el ZIP arranque desde cero siguiendo las instrucciones | Entregable completo (código, diagramas editables, evidencias y diapositivas) |

---

## 8. Pruebas de aceptación mínimas (trazadas a `MA-01..MA-10`)

| Caso (`MA`) | Escenario | Resultado esperado | Responsable |
|---|---|---|---|
| `MA-01` | Acceso de Estudiante A al expediente o copia de Estudiante B | `403`/`404` uniforme + evento auditado | Carlos |
| `MA-02` | Director intenta subir archivo; UREG intenta aprobar cumplimiento curricular | `403 Forbidden` (segregación en API y BD) | Alexander / Carlos |
| `MA-03` | Cuenta externa `SENESCYT/MINEDEC` intenta leer o descargar expedientes | `403 Forbidden`; solo `POST` de depósito aceptado | Alexander |
| `MA-04` | Resolución con 1 byte alterado, firma inválida, CA desconocida o cert revocado | `VERIFICACION_FALLIDA`; aviso y avance bloqueados | Stiven |
| `MA-05` | Caída simulada de OCSP/CRL o respuesta `unknown` / vencida | `VERIFICACION_PENDIENTE_REVOCACION` (fail-closed) + reintento outbox | Stiven / Lazo |
| `MA-06` | Reenvío (*replay*) de depósito externo o callback con `nonce` repetido | Rechazado/idempotente sin duplicar versión ni aviso | Alexander |
| `MA-07` | Acceso a copia provisional (UI/API/URL guardada) tras `RESOLUCION_RECIBIDA` | `403`/`410`; solo muestra carrera y fecha de emisión | Saray / Alexander |
| `MA-08` | 50 reservas simultáneas por 1 cupo; reagendar sin motivo; doble entrega / reuso QR | Exactamente 1 cupo confirmado; `422` sin motivo; `409` en reuso/segunda entrega | Carlos / Lazo |
| `MA-09` | Rotación `CryptoProfile` `v1 → v2` (aprobación dual); intento de `SHA-1` o autoaprobación | `422`/`403` en abuso; `v2` activo sin tocar flujo y lectura histórica `v1` intacta | Stiven |
| `MA-10` | `DELETE` desde `espe_app` y alteración directa DBA en `auditoria.eventos` | `espe_app` denegado por PostgreSQL; verificador externo detecta `seq` alterado | Carlos |
| Extra | Restauración de respaldo cifrado en base aislada | Expedientes, relaciones y cadena de auditoría recuperados | Carlos |

---

## 9. DevSecOps, CI y reglas de entrega

1. **Ramas protegidas (`develop` y `main`):** prohibido *push* directo; todo cambio entra por PR pequeño desde rama por tarea con revisión de otro integrante.
2. **Pipeline CI obligatorio (GitHub Actions, acciones fijadas por SHA):**
   - secretos efímeros generados por ejecución (cero credenciales en Git);
   - `gitleaks` (detección de secretos);
   - `ruff` + `mypy` + `pytest` (unitarias, contratos, `MA-01..MA-10`);
   - verificación automática `scripts/db/verificar_roles.py`, `scripts/concurrencia.py` y verificador externo de cadena RFC 8785;
   - `vitest` + build frontend;
   - `pip-audit` / `npm audit` + `trivy` (SARIF + SBOM CycloneDX).
3. **Regla de no publicar antes de validar:** trabajar en ramas locales/de tarea y solo integrar cuando las pruebas pasen.
4. **Entregables finales (ZIP):** código fuente + migraciones + semillas sintéticas; instrucciones de arranque; diagramas de flujo, estados, arquitectura y red (incluyendo fuente editable de Network Notepad y `.mmd`); matriz de riesgos v1.1 con evidencias reproducibles; informe de pruebas, proporcionalidad y limitaciones; diapositivas.

---

## 10. Trazabilidad consolidada de riesgos (`R-01..R-30`)

Controles planificados sobre [`Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md`](Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md). El riesgo residual solo se evalúa tras registrar evidencia ejecutable.

| Riesgo | Responsable | Controles `CR` | Tratamientos `T` | Evidencia verificable prevista |
|---|---|---|---|---|
| R-01 | Carlos | CR-06, CR-07 | T-02 | Argon2id, TOTP personal, rate limit y pruebas de abuso |
| R-02 | Carlos | CR-06, CR-07 | T-02, T-04 | Matriz automatizada `rol × endpoint × expediente` (`MA-01`) |
| R-03 | Alexander | CR-07, CR-09 | T-02, T-05, T-08 | Segregación Director/Secretario/UREG, transiciones server-side y auditoría (`MA-02`) |
| R-04 | Alexander | CR-06, CR-07 | T-02 | Atribución nominal, MFA y separación emisión/aprobación |
| R-05 | Alexander | CR-02, CR-07, CR-08 | T-03, T-05 | Esquema CSV estricto, anti-fórmulas, idempotencia y conciliación |
| R-06 | Alexander | CR-03, CR-07, CR-09 | T-03, T-07 | Depósito externo write-only (`403` lectura) y emisor verificado (`MA-03`) |
| R-07 | Stiven | CR-01, CR-02, CR-03 | T-03, T-07 | TLS endurecido, manifiesto firmado y anti-replay |
| R-08 | Stiven | CR-02, CR-03, CR-08 | T-03, T-05, T-16 | Mismatch de bytes, firma/CA inválida y bloqueo automático (`MA-04`) |
| R-09 | Stiven | CR-03, CR-04, CR-09 | T-03, T-07, T-16 | Custodia de claves de prueba separadas, rotación y revocación en `pki-lab` |
| R-10 | Saray | CR-05, CR-07 | T-06, T-10 | Marca `NO OFICIAL` en cada página verificada en visor e impresión |
| R-11 | Saray / Alexander | CR-05, CR-07 | T-04, T-06, T-10 | API, URL guardada y caché (`no-store`) bloqueadas tras recepción oficial (`MA-07`) |
| R-12 | Alexander | CR-07, CR-09 | T-05, T-06, T-10 | Bloqueo de aviso sin verificación + confirmación UREG; outbox sin adjuntos |
| R-13 | Carlos | CR-05, CR-09 | T-07, T-08 | Respaldo cifrado y restauración probada en base aislada |
| R-14 | Carlos / Lazo | CR-07 | T-08, T-09 | Rate limit, cuotas, concurrencia `50 → 1` y degradación controlada |
| R-15 | Carlos | CR-06, CR-07 | T-02, T-09 | QR JWS sin PII de un uso, cupos atómicos, cotejo identidad y entrega única (`MA-08`) |
| R-16 | Lazo | CR-09 | T-04 | CI con acciones por SHA, `gitleaks`, `trivy` SARIF + SBOM CycloneDX, auditoría deps |
| R-17 | Carlos | CR-09 | T-08 | Rol BD sin `UPDATE`/`DELETE`, cadena RFC 8785 y verificador externo (`MA-10`) |
| R-18 | Lazo / Alexander | CR-04, CR-09 | T-04, T-07 | Secretos fuera de repo, variables efímeras en CI y rotación |
| R-19 | Carlos | CR-01, CR-05, CR-09 | T-07, T-10, T-13 | Cifrado `pii_vault`, MinIO privado y datos 100 % sintéticos |
| R-20 | Alexander | CR-07, CR-08 | T-05, T-15 | Transiciones inválidas, `Idempotency-Key` y concurrencia probadas |
| R-21 | Carlos | CR-06, CR-07 | T-11 | Cookies `HttpOnly`/`Secure`/`SameSite`, expiración, rotación y revocación |
| R-22 | Saray / Lazo | CR-06, CR-07 | T-11 | Gateway Nginx origen único, CSP estricta, anti-CSRF y pruebas XSS |
| R-23 | Carlos | CR-06, CR-07 | T-12 | Anti-enumeración (respuestas uniformes), UUIDs opacos y cuotas |
| R-24 | Carlos | CR-09 | T-12 | Lista blanca de logs verificada sin documentos, tokens ni PII |
| R-25 | Carlos / Lazo | CR-05, CR-09 | T-13 | MinIO privado sin acceso anónimo y prueba negativa de bucket |
| R-26 | Carlos | CR-05, CR-09 | T-10, T-13 | Inventario de datos, `pii_vault` (*crypto-shredding* auxiliar) y excepción `art. 18` documentada |
| R-27 | Alexander / Lazo | CR-01, CR-07, CR-08 | T-14 | Contratos versionados, timeouts, *outbox*, simulacro de caída y conciliación |
| R-28 | Alexander | CR-03, CR-07, CR-08 | T-15 | Firma/autenticación, `timestamp` + `nonce` anti-replay y descarte de duplicados (`MA-06`) |
| R-29 | Stiven | CR-03, CR-08, CR-09 | T-16 | Simulacro OCSP/CRL revocado, desconocido, vencido y caído en modo fail-closed (`MA-05`) |
| R-30 | Stiven | CR-08, CR-09 | T-17 | `CryptoProfile` versionado con aprobación dual, no-downgrade y rollback (`MA-09`) |

### Referencia rápida de tratamientos (`T-01..T-17`)
| Código | Acción | Responsable principal |
|---|---|---|
| T-01 | Modelo de amenazas, inventario de activos, límites de confianza y proporcionalidad | Lazo / Carlos |
| T-02 | Identidad, RBAC por expediente/acción/estado, segregación y MFA | Carlos / Alexander |
| T-03 | Formato PAdES/manifiesto, cadena CA, revocación y puerto SNIESE/SENESCYT | Stiven / Alexander |
| T-04 | Seguridad API, CI SAST/SCA/secret-scan y pruebas de autorización entre expedientes | Lazo / Carlos |
| T-05 | Pruebas de máquina de estados, bloqueo de aviso, concurrencia y recarga por fallo | Alexander / Carlos |
| T-06 | Watermark `NO OFICIAL` por página, revocación al oficializarse y reducción a carrera/fecha | Saray / Alexander |
| T-07 | Cifrado en tránsito/reposo, separación de secretos y endurecimiento TLS | Lazo / Stiven |
| T-08 | Bitácora RFC 8785 inmutable, verificador externo y respaldo/restauración probada | Carlos |
| T-09 | Calendario, feriados, cupos atómicos, QR sin PII, identidad/tercero y reagendamiento | Carlos / Saray |
| T-10 | Privacidad LOPDP (base `art. 7.2/7.4`, minimización, excepción `art. 18`, brechas 2/5/3 d) | Carlos / equipo |
| T-11 | Gestión segura de sesión, origen único Nginx, CSP y defensa XSS/CSRF | Saray / Carlos / Lazo |
| T-12 | Anti-enumeración, cuotas y saneamiento de logs sin PII ni tokens | Carlos |
| T-13 | Almacenamiento privado MinIO y política de retención/purga de datos auxiliares | Carlos / Lazo |
| T-14 | Contratos versionados, tolerancia a fallos (*outbox*) y conciliación tras caída | Alexander / Lazo |
| T-15 | Autenticación de depósitos/callbacks con firma, `nonce` anti-replay e idempotencia | Alexander |
| T-16 | Simulador OCSP/CRL y política fail-closed ante estado desconocido o indisponible | Stiven |
| T-17 | Gobierno dual, versionado, auditoría y rollback de `CryptoProfile` y configuración crítica | Stiven / Alexander |

---

## 11. Decisiones pendientes de validación institucional (fuera del prototipo)

Antes de cualquier despliegue en producción real deberán confirmarse con **ESPE (UREG / Secretaría General / DTI)** y **MINEDEC (Viceministerio de Educación Superior)**:
1. Esquema técnico vigente de carga masiva SNIESE-MINEDEC y si existe interfaz automatizada o convenio de interoperabilidad oficial.
2. Perfil PKI institucional oficial, autoridad de certificación (BCE / Security Data / ANF u otra autorizada), sello de tiempo (TSA) y SLA de OCSP/CRL.
3. Alcance operativo de la expresión *«legalización ante el órgano rector»* vs. auto-registro ordinario y legalización exterior ante MREMH.
4. Plazos exactos de retención de copias auxiliares, aprobación jurídica LOPDP (DPO institucional) y capacidad real de ventanillas por sede (Sangolquí, Latacunga, Santo Domingo).
