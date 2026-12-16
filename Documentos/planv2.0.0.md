# Plan de desarrollo v2.0.0 — Sistema de emisión y retiro de títulos ESPE

> **Evolución respecto a [`planv1.0.0.md`](planv1.0.0.md):** integra el contrato real publicado en [`backend/openapi.json`](../backend/openapi.json) (`v0.2.0`), las reglas operativas de agenda/feriados 2027 y retiro por familiar sin recolección previa de PII incorporadas en `main`, la verificación normativa vigente al 15 de diciembre de 2026 (`../RetiroFuentes/`), los requerimientos explícitos de clase (traslados, criptografía ágil ante protocolos obsoletos, SHA-256 automático, depósito SENESCYT sin lectura y seguridad proporcional *«no toda la seguridad es buena»*), la corrección de callejones sin salida de los diagramas v1 y el flujo de trabajo paralelo de 8 tareas con prácticas de ingeniería segura (roles BD sin DDL, bitácora hash-encadenada, reloj determinista, PKI/OCSP de laboratorio y CI DevSecOps).

---

## 1. Problema, objetivo y alcance

### 1.1 El problema operativo («es más grave de lo que parece»)
Graduandos que residen en otras provincias o ciudades deben viajar presencialmente a la ESPE para gestionar o retirar su título; ante un impedimento no advertido, un expediente incompleto o la indisponibilidad de atención (feriados locales, cierres o turnos agotados), pierden el viaje y deben regresar otro día. A esto se suman:
- riesgo de exposición o suplantación documental (copias provisionales sin control, adjuntos en correo, acceso indebido a expedientes, recolección innecesaria de copias de cédula de familiares);
- verificación frágil cuando se confunde un hash manual con autenticidad criptográfica;
- rigidez frente a protocolos criptográficos obsoletos que obliga a reescribir sistemas enteros cuando un algoritmo deja de ser seguro.

### 1.2 Objetivo
Desarrollar un sistema web **modular, resiliente, escalable y seguro** para solicitar, certificar, registrar/legalizar y retirar títulos profesionales de la ESPE, implementando **criptografía ágil** y justificando cada control de forma **proporcional** según [`Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md`](Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md).

### 1.3 Alineación normativa vigente (verificada al 15-dic-2026) y frontera del prototipo
La investigación en `../RetiroFuentes/` verificó en vivo tres hechos normativos actuales:
1. **SENESCYT → MINEDEC (vigente):** mediante el **Decreto Ejecutivo No. 100 (agosto de 2025)**, la SENESCYT fue absorbida por el **Ministerio de Educación, Deporte y Cultura (MINEDEC)** como **Viceministerio de Educación Superior**; el portal `titulos-edusuperior.minedec.gob.ec` y las FAQ vigentes de la ESPE operan bajo `SNIESE-MINEDEC`.
2. **Auto-registro SNIESE vs. resolución externa:** bajo el **Acuerdo `SENESCYT-2022-009` (vigente)**, en el trámite nacional ordinario la ESPE realiza **auto-registro institucional en el SNIESE** dentro de los **45 días** desde el *Acta consolidada* (la legalización ante el Viceministerio aplica para uso exterior y existen resoluciones en casos excepcionales/anulaciones).
3. **`UAR` → `Unidad de Registro (UREG)` y `Secretario/a Académico/a`:** mediante reformas al ROGOP (`ESPE-HCU-RES-2023-015`, `ESPE-HCU-RES-2024-056`) y el Manual de Puestos (`OR-2024-255-ESPE-a-1`), la histórica *Unidad de Admisión y Registro (UAR)* se dividió en **Unidad de Admisión (UAD)** y **Unidad de Registro (UREG)** (`ureg@espe.edu.ec`). En el Reglamento de Régimen Académico real de la ESPE (`OR-2024-059`), el *Secretario/a Académico/a* certifica la malla/actas y *UREG* registra en SNIESE y entrega el título. **En este prototipo**, por proporcionalidad, ambas acciones internas de registro se consolidan en el rol técnico `uar` (etiquetado en documentación/UI como **`UREG (antes UAR)`**), manteniendo segregación frente a `director` y control nominal dual (`ENFORCE_DUAL_UAR` y aprobación dual de perfiles criptográficos).

**Conciliación técnica mediante puerto conectable (`IntegracionNacionalPort`):**
Para cubrir simultáneamente la **realidad normativa** y el **escenario de clase** (*«personal de la SENESCYT no debería ser capaz de leer los archivos pero sí subir la resolución de aprobación»*), la integración externa queda detrás de un puerto intercambiable:
- **Adaptador depósito externo write-only (activo en el prototipo, rol `senescyt`):** solo permite `POST /cases/{case_id}/documents` con `kind="resolucion"`, con **cero lectura, listado o descarga (`403`)** sobre expedientes o archivos de la ESPE.
- **Adaptador auto-registro SNIESE-MINEDEC (extensión de producción):** UREG envía la nómina CSV validada y recibe constancia/resolución firmada que alimenta exactamente la misma compuerta automática de verificación.

> **Frontera del prototipo:** la PKI local, el simulador OCSP/CRL, las identidades locales y el depósito externo son entornos de prueba claramente identificados con datos 100 % sintéticos. Ningún documento generado en la demostración acredita validez legal ni reemplaza un título oficial.

---

## 2. «No toda la seguridad es buena»: justificación proporcional de controles

Todo control incluido responde a un riesgo concreto (`R-01..R-30`) y se justifican explícitamente las simplificaciones y controles **descartados**:

| Decisión | Control | Justificación proporcional |
|---|---|---|
| **Incluido** | Verificación automática server-side (`SHA-256/384` + firma + cadena CA + OCSP/CRL fail-closed) | Elimina el error/omisión humana de un clic manual y cubre `R-07`, `R-08`, `R-29` sin añadir fricción al usuario. |
| **Incluido** | `CryptoProfile` versionado + aprobación dual (`proposed_by != approved_by`) + anti-downgrade + lectura histórica dual | Cumple directamente el requisito central de **criptografía ágil** (`CR-08`, `R-30`) sin acoplar el flujo de negocio a un algoritmo fijo. |
| **Incluido** | Retiro por familiar **sin pedir PII ni copias de cédula al agendar** + carga UAR de constancia (`PENDIENTE_CONSTANCIA_ENTREGA`) | Minimización LOPDP real (`R-19`, `R-26`): reduce la superficie de datos personales guardados y audita la entrega al representante con comprobante único de UAR. |
| **Incluido** | Horario estricto `07:00–16:00` (`America/Guayaquil`), feriados nacionales 2027, cierres por sede (`/calendar/closures`) y cupos transaccionales | Previene citas imposibles y viajes perdidos desde otras provincias (`R-14`, `R-15`). |
| **Incluido** | Roles PostgreSQL sin DDL + bitácora hash-encadenada verificable (`/audit/verify`) + reloj determinista (`utc_now()`) | Garantiza no repudio y detección de alteración (`R-17`) con bajo costo operativo y pruebas reproducibles. |
| **Simplificado (justificado)** | Consolidar *Secretario Académico* y *UREG* en un solo rol técnico `uar` (`UREG (antes UAR)`) en el prototipo | Evita duplicar paneles y complejidad innecesaria en el sprint; la segregación clave (`R-03`, `R-04`) se cubre separando `director` vs. `uar` y exigiendo dos cuentas nominales `uar` distintas (`ENFORCE_DUAL_UAR=1` y aprobación dual de perfiles). En producción se separa limpiamente. |
| **Descartado** | Biometría para login o retiro presencial | Dato sensible bajo LOPDP (requiere ley habilitante y EIPD); innecesario cuando el cotejo presencial de cédula + autorización física + comprobante UAR + entrega única mitigan `R-15`. |
| **Descartado** | Blockchain / DLT | Complejidad y costo injustificados frente a PostgreSQL *append-only* + cadena SHA-256 verificable externamente. |
| **Descartado** | HSM físico / Keycloak en clúster / Kubernetes en el prototipo | Desproporcionado para 5 estudiantes; se modela detrás de adaptadores limpios (`demo_verify` → PKI/OCSP lab de Stiven; `Store` → PostgreSQL de Carlos). |
| **Descartado** | Recolectar nombres/cédulas del familiar en el portal de citas o confirmación manual de UAR por cada turno normal | Aumenta exposición de PII de terceros sin beneficio de seguridad y genera cuellos de botella en ventanilla. |

---

## 3. Roles operativos del prototipo y permisos

La autorización se aplica en el servidor por `(rol, expediente, acción, estado)` con política *deny-by-default*.

| Rol técnico | Denominación institucional | Acciones permitidas | Restricciones clave |
|---|---|---|---|
| `estudiante` | Estudiante / Graduando | Abrir solicitud, consultar su expediente (`career`, `state`, `issued_at`), subsanar impedimentos (`POST /cases/{id}/resubmit`), consultar copia provisional marcada solo en `EN_LEGALIZACION`, agendar/reagendar cita (con motivo obligatorio). | Sin acceso a expedientes ajenos (`404`); sin copia provisional tras recepción oficial (`410`); sin carga de documentos ni constancias (`403`). |
| `director` | Director/a de Carrera | Registrar cumplimiento curricular o impedimento con motivo vía formulario (`POST /cases/{id}/review/curricular`). | **Prohibida toda carga de archivos (`403`)**; sin acceso a copias provisionales ni constancias. |
| `uar` | **UREG (antes UAR)** *(consolida Secretaría + Registro en el prototipo)* | Revisar expediente (`review/uar`), **único funcionario universitario que sube archivos** (`certificado`, `libro`, `acta`, `nomina`, `constancia_entrega`), proponer/activar `CryptoProfile` con aprobación dual entre cuentas `uar`, verificar documentos históricos y bitácora (`/audit/verify`), confirmar disponibilidad (`confirm`), gestionar cupos/cierres (`/slots`, `/calendar/closures`), reagendar con motivo y registrar entrega física (`estudiante` o `familiar`). | Bloqueado de confirmar sin verificación `VALIDA`; con `ENFORCE_DUAL_UAR=1` requiere un segundo usuario `uar` para confirmar (`R-04`); autoaprobación de `CryptoProfile` bloqueada (`403`); imposible doble entrega. |
| `senescyt` | SENESCYT / MINEDEC *(Externo)* | **Estrictamente `write-only`:** depositar resolución oficial en `POST /cases/{id}/documents` con `kind="resolucion"`. | **Cero lectura, listado o descarga (`403`)** sobre expedientes, perfiles o copias provisionales. |

---

## 4. Flujo completo, máquina de estados y reglas de negocio

Diagramas editables alineados 1:1 con los estados de [`backend/app/main.py`](../backend/app/main.py):
- Flujo: [`diagramas/propuesta-flujo-v2.mmd`](diagramas/propuesta-flujo-v2.mmd)
- Estados: [`diagramas/propuesta-estados-v2.mmd`](diagramas/propuesta-estados-v2.mmd)

### 4.1 Estados y transiciones válidas
1. **`SOLICITADO`:** el estudiante abre su expediente (`POST /cases`).
2. **Revisión curricular (`POST /cases/{id}/review/curricular`, rol `director`):**
   - Aprobado → **`CURRICULO_APROBADO`**.
   - Rechazado (motivo obligatorio) → **`DETENIDO`** (`detained_stage="curricular"`).
3. **Revisión UAR (`POST /cases/{id}/review/uar`, rol `uar`):**
   - Aprobado → **`EN_LEGALIZACION`**.
   - Rechazado (motivo obligatorio) → **`DETENIDO`** (`detained_stage="uar"`).
4. **Subsanación de impedimentos (`POST /cases/{id}/resubmit`, rol `estudiante`):**
   - Saca el expediente de **`DETENIDO`** y lo devuelve a **`SOLICITADO`** o **`CURRICULO_APROBADO`** según `detained_stage`, **conservando todo el historial**.
5. **Emisión UAR y copia provisional (`EN_LEGALIZACION`):**
   - Solo `uar` puede subir documentos institucionales (`certificado`, `libro`, `acta`, `nomina`).
   - Mientras esté en `EN_LEGALIZACION`, `GET /cases/{id}/provisional-copy` entrega copia con marca en cada página **«NO OFICIAL — SIN LEGALIZACIÓN/REGISTRO SNIESE-MINEDEC»** y `Cache-Control: no-store`.
6. **Depósito externo y verificación criptográfica automática (`POST /cases/{id}/documents`, rol `senescyt`, `kind="resolucion"`):**
   - Rechaza degradación a perfiles `deprecated` (`422` anti-downgrade).
   - Ejecuta **automáticamente en servidor (sin clic manual)** la verificación bajo el `CryptoProfile` activo (digest exacto + firma + cadena CA + OCSP/CRL fail-closed):
     - Hash/firma/CA inválida o certificado revocado → **`VERIFICACION_FALLIDA`** (`422`, bloquea `/confirm`, permite nueva carga autenticada).
     - OCSP/CRL `unknown` o `unavailable` (fail-closed) → **`VERIFICACION_PENDIENTE_REVOCACION`** (`201`, registra `issued_at`, bloquea `/confirm`, permite reintento/recarga).
     - Verificación exitosa → **`PENDIENTE_CONFIRMACION_DEMO`** (`201`, registra `issued_at`).
   - **Revocación inmediata de copia provisional:** desde la recepción oficial, `GET /cases/{id}/provisional-copy` responde **`410 Gone`** con `Cache-Control: no-store`, y `GET /cases/{id}` expone al estudiante únicamente carrera (`career`), estado y fecha de emisión (`issued_at`).
7. **Confirmación y aviso (`POST /cases/{id}/confirm`, rol `uar`):**
   - Exige estado `PENDIENTE_CONFIRMACION_DEMO` y `verification.status == "VALIDA"` (y opcionalmente segundo usuario `uar` con `ENFORCE_DUAL_UAR=1`).
   - Pasa a **`LISTO_PARA_RETIRO`** y emite aviso sin adjuntos ni PII sensible.
8. **Agenda, feriados 2027 y horario `07:00–16:00` (`POST /slots`, `POST /calendar/closures`, `POST /cases/{id}/appointment`):**
   - Turnos restringidos a **`07:00–16:00` (`America/Guayaquil`)**; el turno completo debe terminar hasta las `16:00`.
   - Bloquea fines de semana, **feriados nacionales 2027** (Ministerio de Producción 2025–2030: `01-ene`, `08/09-feb`, `26-mar`, `30-abr`, `24-may`, `09-ago`, `08-oct`, `01/02-nov`, `25-dic`) y cierres locales/institucionales por sede registrados por `uar` en `/calendar/closures`.
   - Reserva atómica en servidor → **`TURNO_AGENDADO`**. Estudiante o `uar` pueden reagendar únicamente con **motivo obligatorio** (`422` si falta).
9. **Retiro personal o por familiar y entrega única (`POST /cases/{id}/deliver`, `POST /cases/{id}/delivery-certificate`):**
   - **Cero PII del familiar al agendar:** al confirmar la cita, el portal muestra **ambos mensajes informativos** sin preguntar ni almacenar datos o copias de cédula del familiar:
     1. *Retiro personal:* «Para retirar tu título, lleva tu cédula original».
     2. *Retiro por representante:* «Si lo retirará un familiar, debe llevar una autorización firmada y copias de las cédulas del estudiante y del familiar. La UAR verificará los documentos antes de entregar el título».
   - En ventanilla, `uar` verifica identidad y documentación física y registra `recipient` (`estudiante` o `familiar`):
     - Si `recipient == "estudiante"` → **`ENTREGADO`** (entrega única; segundo intento retorna `409`).
     - Si `recipient == "familiar"` → **`PENDIENTE_CONSTANCIA_ENTREGA`** hasta que **solo `uar`** suba la constancia/acta institucional vía `POST /cases/{id}/delivery-certificate` (validando formato `application/pdf`, tamaño y hash) → **`ENTREGADO`**. No adjuntar copias de cédulas al archivo salvo autorización expresa de la ESPE.

---

## 5. Arquitectura y stack técnico

Monolito modular con contrato congelado [`backend/openapi.json`](../backend/openapi.json) y adaptadores intercambiables:

| Área | Tecnología | Uso y evolución dentro del sprint |
|---|---|---|
| **Backend** | Python 3.12+ y FastAPI | Contrato activo en `backend/app/main.py`, `domain.py` y `clock.py`; `Store` en memoria se reemplaza por PostgreSQL en la integración (Tarea 6) y `demo_verify` por el verificador PKI/OCSP de Stiven. |
| **Base de datos** | PostgreSQL 17, SQLAlchemy y Alembic | Esquema relacional, transacciones ACID para cupos/entregas, calendario versionado de feriados/cierres, bitácora hash-encadenada sin `UPDATE`/`DELETE` para el rol operativo `espe_app`. |
| **Documentos** | Almacenamiento privado (MinIO S3 local / volumen privado) | Binarios fuera del árbol público; solo metadatos y digests en API; entrega mediada por estado. |
| **Criptografía y PKI Lab** | `hashlib`, `cryptography`, `pyHanko` + CA/OCSP de prueba (`infra/pki-lab`) | Verificación automática gobernada por `CryptoProfile` (`v1 → v2`), aprobación dual, anti-downgrade, lectura histórica dual y simulación OCSP `good`/`revoked`/`unknown`/`503`. |
| **Frontend** | React, TypeScript y Vite | Pantallas por rol generadas sobre `backend/openapi.json`, mocks incrementales (`VITE_USE_MOCKS`), marca provisional por página, los dos mensajes de retiro sin pedir datos del familiar y selección de receptor en UAR. |
| **Gateway / Contenedores / CI** | Docker Compose, Nginx (origen único), GitHub Actions (`gitleaks`, `trivy`, `pytest`, `vitest`) | Entorno reproducible y controles DevSecOps automatizados. |
| **Red (obligatorio)** | VM Windows + **Network Notepad** | Diagrama editable alineado con los componentes y zonas de confianza reales. |

---

## 6. Flujo paralelo de 8 tareas (5 integrantes)

Alineado con el reparto acordado en el equipo para evitar bloqueos: **Tareas 1 a 5 avanzan en paralelo** sobre el contrato congelado [`backend/openapi.json`](../backend/openapi.json) (`v0.2.0`) y convergen en las **Tareas 6, 7 y 8**.

```text
[1. Alexander: API + contrato congelado v0.2.0 (listo para ramificar)]
      ├──► [2. Carlos: PostgreSQL, roles sin DDL, auth, bitácora, calendario/cupos]
      ├──► [3. Saray: UI por rol con mocks, copia provisional, agenda + 2 mensajes retiro]
      ├──► [4. Stiven: Verificador PKI/OCSP fail-closed + perfiles v1→v2 + evidencias]
      └──► [5. Lazo: VM Windows + Network Notepad + pruebas integración/concurrencia/CI]
                    │
                    ▼
      [6. Alexander: Integra BD/auth (Carlos) + verificador (Stiven) + Docker]
                    │
                    ▼
      [7. Saray: Conecta UI real a API integrada y valida flujos E2E visuales]
                    │
                    ▼
      [8. Lazo: Ejecuta pruebas integradas completas, actualiza Network Notepad y arma ZIP]
```

| Tarea | Responsable | Entregable verificable | Pruebas mínimas antes de abrir PR |
|---|---|---|---|
| **T1** | **Alexander** | Contrato `backend/openapi.json` (`v0.2.0`), estados + `resubmit`, `provisional-copy` (`410`), `crypto-profiles`, `audit/verify`, reloj `utc_now()`, reglas `07:00–16:00` + feriados 2027 + retiro familiar (`PENDIENTE_CONSTANCIA_ENTREGA`) | `python -m pytest -v` (13/13 en verde) y `openapi.json` actualizado |
| **T2** | **Carlos** | Migraciones Alembic PostgreSQL, roles BD sin DDL (`espe_app` sin `UPDATE`/`DELETE` en auditoría), autenticación/RBAC real, persistencia transaccional de cupos (`SELECT ... FOR UPDATE`), calendario versionado de feriados/cierres, bitácora RFC 8785 + verificador externo y respaldo/restauración | Matriz `rol × endpoint × expediente` (`MA-01`, `MA-02`), concurrencia cupos, verificación de roles BD, detección de alteración (`MA-10`) y restauración en base aislada |
| **T3** | **Saray** | Frontend React + TS + Vite por rol con `VITE_USE_MOCKS`: solicitud + subsanación de impedimentos, copia provisional con marca `NO OFICIAL` por página y ocultamiento tras recepción oficial (solo carrera y fecha), agenda con horario válido y **los dos mensajes de retiro sin pedir datos del familiar**, panel UAR con selección de receptor y carga de constancia | Recorrido completo con mocks, pruebas Vitest de permisos visuales, marca provisional y ausencia de campos del familiar |
| **T4** | **Stiven** | Adaptador criptográfico real sustituyendo `demo_verify` + `infra/pki-lab` (CA prueba `v1`/`v2` + simulador OCSP/CRL), verificación automática de firma/cadena/OCSP fail-closed, rotación `CryptoProfile` `v1 → v2` con aprobación dual + lectura histórica dual + rollback, y matriz consolidada de evidencias `R-01..R-30` | 1 byte alterado, firma inválida, cert revocado, OCSP `unknown`/`503` fail-closed (`MA-04`, `MA-05`), intento `SHA-1`, autoaprobación `403`, downgrade `422` y lectura histórica `v1` (`MA-09`) |
| **T5** | **Lazo** | VM Windows + diagrama de red editable en **Network Notepad** con zonas de confianza, `docker-compose.yml` + CI (`gitleaks`, `trivy`, `pytest`, `vitest`), y suite reproducible de integración (feriados, `07:00–16:00`, concurrencia cupos, caída OCSP, retiro personal/familiar) | Abrir/reabrir archivo Network Notepad, CI verde y ejecución reproducible de pruebas contra API local |
| **T6** | **Alexander** | Integración de `Store` PostgreSQL + auth/auditoría (Carlos) y verificador PKI/OCSP (Stiven) en `backend/` con Docker Compose | Toda la suite integrada en verde (`MA-01..MA-10` + agenda/feriados + retiro familiar) |
| **T7** | **Saray** | Conexión del frontend a la API integrada (`VITE_USE_MOCKS=none`) y validación visual/accesibilidad completa | Flujo extremo a extremo desde navegador para los 4 roles, copia provisional revocada y retiro por familiar |
| **T8** | **Lazo** | Ejecución final de integración + demostración de rotación criptográfica y alteración de bitácora, actualización del diagrama en Network Notepad y empaquetado del ZIP final (programa + evidencias + diapositivas) | Arranque limpio desde el ZIP siguiendo las instrucciones + checklist de entregables completo |

---

## 7. Pruebas de aceptación mínimas (trazadas a `MA-01..MA-10` y reglas de agenda/retiro)

| Caso | Escenario | Resultado esperado | Responsable |
|---|---|---|---|
| `MA-01` | Estudiante A intenta consultar expediente o copia provisional de Estudiante B | `404`/`403` uniforme + evento auditado | Carlos / Alexander |
| `MA-02` | Director intenta subir archivo; estudiante o director intenta cargar constancia de entrega | `403 Forbidden` | Alexander / Carlos |
| `MA-03` | Cuenta externa `senescyt` intenta leer expediente, perfiles o copia provisional | `403 Forbidden`; solo `POST /documents` (`resolucion`) aceptado | Alexander |
| `MA-04` | Resolución con 1 byte alterado, firma inválida, CA desconocida o cert revocado | `422` + `VERIFICACION_FALLIDA`; `/confirm` bloqueado (`409`); recarga válida permitida | Stiven / Alexander |
| `MA-05` | Caída simulada de OCSP/CRL o estado `unknown` (fail-closed) | `VERIFICACION_PENDIENTE_REVOCACION`; `/confirm` bloqueado (`409`) | Stiven / Lazo |
| `MA-06` | Depósito duplicado o reenvío (*replay*) de documento | `409` sin duplicar versión ni aviso | Alexander |
| `MA-07` | Consulta a `GET /cases/{id}/provisional-copy` tras recepción oficial | `410 Gone` + `Cache-Control: no-store`; `GET /cases/{id}` expone solo carrera y `issued_at` | Saray / Alexander |
| `MA-08` | Impedimento en curricular o UAR + subsanación (`POST /resubmit`) | Sale de `DETENIDO` hacia etapa correcta sin borrar historial | Alexander / Saray |
| `MA-09` | Rotación `CryptoProfile` `v1 → v2`, rechazo `SHA-1`, autoaprobación, anti-downgrade y lectura histórica `v1` | `422`/`403` en abusos; `v2` activo sin tocar flujo y documento `v1` verificable | Stiven |
| `MA-10` | `DELETE`/`UPDATE` desde `espe_app` y alteración directa en bitácora | PostgreSQL deniega a `espe_app`; `/audit/verify` y verificador externo reportan `valid=false` y `broken_seq` | Carlos |
| `AG-01` | Reserva en fin de semana, feriado nacional 2027, cierre local `/calendar/closures` o fuera de `07:00–16:00` | `422`/`409` en API; cupo no ofrecido en `GET /slots` | Carlos / Lazo |
| `AG-02` | Concurrencia sobre último cupo y reagendamiento sin motivo | Solo 1 reserva confirmada; `422` si falta motivo | Carlos / Lazo |
| `RF-01` | Al agendar cita en portal | Muestra ambos mensajes informativos; cero campos de datos o cédulas del familiar | Saray |
| `RF-02` | Entrega a `familiar` sin identidad cotejada vs. con cotejo + carga UAR de constancia | Bloqueada sin cotejo (`409`); con cotejo pasa a `PENDIENTE_CONSTANCIA_ENTREGA` y solo `uar` sube constancia → `ENTREGADO`; doble entrega `409` | Alexander / Saray / Lazo |
| `RES-01` | Restauración de respaldo en base aislada | Expedientes, citas y cadena de auditoría íntegros | Carlos |

---

## 8. DevSecOps, ramas y entregables finales

1. **Trabajo en ramas:** partir desde la base integrada con el contrato `v0.2.0`; abrir PR pequeño con pruebas en verde y revisión de al menos otro integrante antes de integrar a `develop`/`main`.
2. **Controles CI recomendados:** `gitleaks` (cero secretos), `pytest` (backend + contrato + seguridad), `vitest`/build (frontend), `pip-audit`/`npm audit` y `trivy` (con SBOM).
3. **Entregables del ZIP final:**
   - código fuente completo, migraciones, `openapi.json` y semillas 100 % sintéticas;
   - instrucciones de instalación, configuración y arranque reproducible;
   - diagramas editables y exportados: flujo y estados (`Documentos/diagramas/*.mmd`), arquitectura y red obligatoria en **Network Notepad** (VM Windows);
   - matriz de riesgos v1.1 + evidencias ejecutables de pruebas (`MA-01..MA-10`, `AG-01..02`, `RF-01..02`, `RES-01`) y justificación de proporcionalidad;
   - diapositivas de exposición.

---

## 9. Trazabilidad consolidada de riesgos (`R-01..R-30`)

Controles planificados sobre [`Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md`](Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md). El riesgo residual se actualiza únicamente con evidencia verificable.

| Riesgo | Responsable | Controles `CR` | Tratamientos `T` | Evidencia verificable prevista |
|---|---|---|---|---|
| R-01 | Carlos | CR-06, CR-07 | T-02 | Autenticación robusta, MFA/TOTP personal, rate limit y pruebas negativas |
| R-02 | Carlos | CR-06, CR-07 | T-02, T-04 | Matriz automatizada `rol × endpoint × expediente` (`MA-01`) |
| R-03 | Alexander | CR-07, CR-09 | T-02, T-05, T-08 | Segregación `director`/`uar`, transiciones server-side y auditoría (`MA-02`) |
| R-04 | Alexander / Carlos | CR-06, CR-07 | T-02 | Atribución nominal, `ENFORCE_DUAL_UAR` y aprobación dual de configuración |
| R-05 | Alexander | CR-02, CR-07, CR-08 | T-03, T-05 | Validación estricta de nómina/documentos, idempotencia y conciliación |
| R-06 | Alexander | CR-03, CR-07, CR-09 | T-03, T-07 | Depósito externo `write-only` (`403` lectura) y emisor verificado (`MA-03`) |
| R-07 | Stiven | CR-01, CR-02, CR-03 | T-03, T-07 | TLS endurecido, manifiesto firmado y anti-replay |
| R-08 | Stiven | CR-02, CR-03, CR-08 | T-03, T-05, T-16 | Mismatch de bytes, firma/CA inválida y bloqueo automático (`MA-04`) |
| R-09 | Stiven | CR-03, CR-04, CR-09 | T-03, T-07, T-16 | Custodia de claves de prueba separadas, rotación y revocación en `pki-lab` |
| R-10 | Saray | CR-05, CR-07 | T-06, T-10 | Marca `NO OFICIAL` en cada página verificada en visor e impresión |
| R-11 | Saray / Alexander | CR-05, CR-07 | T-04, T-06, T-10 | `410 Gone` + `no-store` en `/provisional-copy` tras recepción oficial (`MA-07`) |
| R-12 | Alexander | CR-07, CR-09 | T-05, T-06, T-10 | Bloqueo de aviso sin verificación `VALIDA` + confirmación `uar`; sin adjuntos |
| R-13 | Carlos | CR-05, CR-09 | T-07, T-08 | Respaldo cifrado y restauración probada en base aislada (`RES-01`) |
| R-14 | Carlos / Lazo | CR-07 | T-08, T-09 | Horario `07:00–16:00`, feriados/cierres, rate limit y concurrencia (`AG-01`, `AG-02`) |
| R-15 | Carlos / Alexander | CR-06, CR-07 | T-02, T-09 | Cupos transaccionales, cotejo presencial, constancia familiar UAR y entrega única (`RF-02`) |
| R-16 | Lazo | CR-09 | T-04 | CI con `gitleaks`, `trivy` + SBOM y auditoría de dependencias |
| R-17 | Carlos | CR-09 | T-08 | Rol BD sin `UPDATE`/`DELETE`, cadena SHA-256 y `/audit/verify` (`MA-10`) |
| R-18 | Lazo / Alexander | CR-04, CR-09 | T-04, T-07 | Secretos fuera de repo, variables efímeras en CI y rotación |
| R-19 | Carlos | CR-01, CR-05, CR-09 | T-07, T-10, T-13 | Minimización LOPDP (cero PII familiar al agendar), almacenamiento privado y datos sintéticos |
| R-20 | Alexander | CR-07, CR-08 | T-05, T-15 | Transiciones inválidas, duplicados (`MA-06`) y concurrencia probadas |
| R-21 | Carlos | CR-06, CR-07 | T-11 | Cookies `HttpOnly`/`Secure`/`SameSite`, expiración y revocación de sesión |
| R-22 | Saray / Lazo | CR-06, CR-07 | T-11 | Gateway Nginx origen único, CSP estricta, anti-CSRF y pruebas XSS |
| R-23 | Carlos | CR-06, CR-07 | T-12 | Anti-enumeración (`404` uniforme), UUIDs opacos y cuotas |
| R-24 | Carlos | CR-09 | T-12 | Logs y bitácora verificados sin PII, tokens ni binarios |
| R-25 | Carlos / Lazo | CR-05, CR-09 | T-13 | Almacenamiento privado sin acceso anónimo y prueba negativa |
| R-26 | Carlos | CR-05, CR-09 | T-10, T-13 | Inventario LOPDP, minimización en retiro familiar (`RF-01`) y retención legal documentada |
| R-27 | Alexander / Lazo | CR-01, CR-07, CR-08 | T-14 | Contrato versionado, timeouts, reintentos y conciliación tras caída |
| R-28 | Alexander | CR-03, CR-07, CR-08 | T-15 | Autenticación de depósito externo, anti-replay e idempotencia (`MA-06`) |
| R-29 | Stiven | CR-03, CR-08, CR-09 | T-16 | Simulador OCSP/CRL revocado, desconocido y caído en modo fail-closed (`MA-05`) |
| R-30 | Stiven | CR-08, CR-09 | T-17 | `CryptoProfile` versionado con aprobación dual, anti-downgrade y lectura histórica (`MA-09`) |

### Referencia rápida de tratamientos (`T-01..T-17`)
| Código | Acción | Responsable principal |
|---|---|---|
| T-01 | Modelo de amenazas, inventario de activos, límites de confianza y proporcionalidad | Lazo / Carlos |
| T-02 | Identidad, RBAC por expediente/acción/estado, segregación y MFA | Carlos / Alexander |
| T-03 | Formato de firma/manifiesto, cadena CA, revocación y puerto SNIESE/SENESCYT | Stiven / Alexander |
| T-04 | Seguridad API, CI SAST/SCA/secret-scan y pruebas de autorización entre expedientes | Lazo / Carlos |
| T-05 | Pruebas de máquina de estados, subsanación, bloqueo de aviso y recarga por fallo | Alexander / Carlos |
| T-06 | Watermark `NO OFICIAL` por página, `410 Gone` tras recepción oficial y vista carrera/fecha | Saray / Alexander |
| T-07 | Cifrado en tránsito/reposo, separación de secretos y endurecimiento TLS | Lazo / Stiven |
| T-08 | Bitácora hash-encadenada inmutable, verificador externo y respaldo/restauración probada | Carlos |
| T-09 | Horario `07:00–16:00`, feriados 2027/locales, cupos atómicos, retiro familiar sin PII previa y reagendamiento | Carlos / Alexander / Saray |
| T-10 | Privacidad LOPDP (base legal, minimización, cero copias de cédula en portal, retención) | Carlos / equipo |
| T-11 | Gestión segura de sesión, origen único Nginx, CSP y defensa XSS/CSRF | Saray / Carlos / Lazo |
| T-12 | Anti-enumeración, cuotas y saneamiento de logs sin PII ni tokens | Carlos |
| T-13 | Almacenamiento privado para documentos/constancias y política de purga auxiliar | Carlos / Lazo |
| T-14 | Contratos versionados, tolerancia a fallos y conciliación tras caída | Alexander / Lazo |
| T-15 | Autenticación de depósitos externos, anti-replay e idempotencia | Alexander |
| T-16 | Simulador OCSP/CRL y política fail-closed ante estado desconocido o indisponible | Stiven |
| T-17 | Gobierno dual, versionado, auditoría, lectura histórica y rollback de `CryptoProfile` | Stiven / Alexander |

---

## 10. Decisiones pendientes de validación institucional (fuera del prototipo)

Antes de cualquier despliegue en producción real deberán confirmarse con **ESPE (UREG / Secretaría General / DTI)** y **MINEDEC (Viceministerio de Educación Superior)**:
1. Esquema técnico vigente de carga masiva SNIESE-MINEDEC y si existe interfaz automatizada o convenio de interoperabilidad oficial.
2. Perfil PKI institucional oficial, autoridad de certificación (BCE / Security Data / ANF u otra autorizada), sello de tiempo (TSA) y SLA de OCSP/CRL.
3. Alcance operativo de la expresión *«legalización ante el órgano rector»* vs. auto-registro ordinario y legalización exterior ante MREMH, así como la separación operativa entre *Secretario/a Académico/a* y *UREG* en producción.
4. Política formal de verificación física, archivo o devolución de autorizaciones/copias de cédula en retiros por familiar, plazos de retención auxiliar, aprobación DPO y capacidad/feriados locales por sede (Sangolquí, Latacunga, Santo Domingo).
