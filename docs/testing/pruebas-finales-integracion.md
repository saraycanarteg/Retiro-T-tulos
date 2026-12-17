# Pruebas finales de integración (L3–L4)

Sistema de emisión y retiro de títulos — ESPE (prototipo)

| Dato | Valor |
|---|---|
| Fecha de ejecución | 2026-12-16, 19:50 (America/Guayaquil) — 2026-12-17T00:50Z |
| Código probado | `main` @ `ada1a39` (incluye PR #6, #7, #8 y #10). Se verificó que el código de `backend/app` del contenedor coincide archivo por archivo con ese commit |
| Resultado global | **7 de 7 escenarios PASS** (86/86 comprobaciones), con las limitaciones de la sección 6 |
| Script | [`tests/e2e/pruebas_finales_integracion.py`](../../tests/e2e/pruebas_finales_integracion.py) |
| Evidencias | [`evidencias/`](evidencias/) |

## 1. Alcance y método

Las pruebas son de extremo a extremo sobre el **sistema integrado completo**, levantado con el `docker-compose.yml` del repositorio (perfil `app`). Todas las peticiones entran por el **gateway Nginx** (`/api/`), como lo hace el frontend.

Se hicieron tres ejecuciones. La 1 y la 2 fueron sobre `7d874e4` (rama del PR #9, antes de integrarse el PR #10). La 3, la definitiva, fue sobre `main` @ `ada1a39`, después de que el PR #10 refactorizara las consultas SQL de `backend/app/pg_backend.py`. Los resultados de este informe son los de la ejecución 3.

| Componente | Versión en la prueba |
|---|---|
| Gateway + SPA | `frontend/Dockerfile` (Nginx no-root, Alpine 3.24) |
| API | `backend/Dockerfile` (FastAPI 0.6.0, Python 3.12, rol `espe_app`) |
| Base de datos | PostgreSQL 16.16 (`public.ecr.aws/docker/library/postgres:16-alpine`) |
| Almacenamiento | SeaweedFS 4.58, S3 privado con firma AWS4-HMAC-SHA256 |
| Inicialización | contenedor `init`: `alembic upgrade head`, roles de mínimo privilegio, verificación de roles y usuarios sintéticos de `seed_demo.py` |

**Datos:** solo ficticios. Hay usuarios sintéticos (`estudiante1`, `estudiante2`, `director1`, `uar1`, `uar2`, `senescyt1`), una carrera de prueba, un calendario 2027 ficticio y documentos marcados como "FICTICIO / sin validez oficial". No se usaron servicios institucionales reales ni datos personales.

**Entorno aislado:** proyecto Compose exclusivo con prefijo `retiro-e2e-`, con puertos `127.0.0.1:18080` (web), `19009` (S3) y `15439` (BD). Las credenciales son aleatorias y están en un archivo de entorno temporal fuera del repositorio.

### Reproducción en PowerShell

Prepara un archivo nuevo fuera del repositorio a partir de `.env.example`.
Completa sus contraseñas y claves con valores aleatorios de prueba y configura
`PUERTO_WEB=18080`, `PUERTO_S3=19009`, `PUERTO_DB=15439` y `ESPE_SEED_DEMO=1`.
Elige otro identificador de proyecto si ese nombre ya se usa para datos que deseas conservar.

```powershell
Copy-Item .env.example ../retiro-e2e.env -NoClobber
# Edita ../retiro-e2e.env antes de continuar.
docker compose -p retiro-e2e-pr12demo --env-file ../retiro-e2e.env --profile app up -d --build
$env:E2E_COMPOSE = "docker compose -p retiro-e2e-pr12demo --env-file ../retiro-e2e.env"
$env:E2E_BASE_URL = "http://127.0.0.1:18080"
$env:E2E_S3_URL = "http://127.0.0.1:19009"
$clave = Read-Host "ESPE_DEMO_PASSWORD del entorno E2E" -AsSecureString
$env:E2E_DEMO_PASSWORD = [System.Net.NetworkCredential]::new("", $clave).Password
python tests/e2e/pruebas_finales_integracion.py --entorno-desechable --report resultados.json
Remove-Item Env:E2E_DEMO_PASSWORD
docker compose -p retiro-e2e-pr12demo --env-file ../retiro-e2e.env --profile app stop
```

El escenario 6 modifica datos de prueba deliberadamente. El indicador confirma
que todo el proyecto es desechable. El script comprueba el proyecto, los puertos
locales y los volúmenes antes de ejecutar la batería. La orden `stop` conserva
los volúmenes. Revisa el proyecto y sus datos antes de eliminarlos por separado.

Las comprobaciones del validador se pueden ejecutar sin levantar servicios.

```powershell
python -m unittest discover -s tests/e2e -p "test_entorno_desechable.py" -v
```

## 2. Resumen de resultados

| # | Escenario | Comprobaciones | Estado |
|---|---|---|---|
| E0 | Preparación del entorno integrado (gateway, API, logins) | 11/11 | PASS |
| E1 | Feriados y cierres institucionales | 11/11 | PASS |
| E2 | Horario de atención 07:00–16:00 | 12/12 | PASS |
| E3 | Retiro personal del título | 8/8 | PASS |
| E4 | Retiro por representante autorizado | 7/7 | PASS (ver limitación L2) |
| E5 | Comprobante de entrega cargado por UAR | 15/15 | PASS |
| E6 | Detección de comprobante alterado e integridad fallida | 6/6 | PASS |
| E7 | Servicios institucionales simulados (SENESCYT) | 16/16 | PASS (SNIESE no probado, ver L1) |
| UI | Inicio de sesión real en el frontend a través del gateway | 1/1 | PASS |

## 3. Resultados por escenario

La columna "Obtenido" resume la salida real. El detalle completo de cada comprobación está en [`evidencias/salida-ejecucion-3.txt`](evidencias/salida-ejecucion-3.txt) y [`evidencias/resultados-ejecucion-3.json`](evidencias/resultados-ejecucion-3.json).

### E0 — Preparación del entorno integrado

| Prueba | Esperado | Obtenido | Estado |
|---|---|---|---|
| Nginx sirve la SPA | HTTP 200 con `index.html` | HTTP 200 | PASS |
| Cabeceras de seguridad | CSP y `X-Frame-Options: DENY` | Presentes | PASS |
| `/api/health` | HTTP 200 en modo PostgreSQL | `{"status":"ok","mode":"postgres"}` | PASS |
| Login de los 6 usuarios sintéticos | HTTP 200 con token | HTTP 200 para todos | PASS |
| Contraseña incorrecta | HTTP 401 | HTTP 401 | PASS |
| UAR asigna director a la carrera | HTTP 200 | HTTP 200 | PASS |

### E1 — Feriados y cierres institucionales

| Prueba | Esperado | Obtenido | Estado |
|---|---|---|---|
| UAR registra la sede y publica el calendario 2027 (feriado nacional ficticio 2027-01-12 y cierre institucional de la sede 2027-01-13) | HTTP 200/201/200 | HTTP 200/201/200 | PASS |
| Cupo en el feriado nacional | HTTP 422 | 422 "La fecha no es hábil para la sede (feriado o cierre)" | PASS |
| Cupo en el cierre institucional | HTTP 422 | 422, mismo motivo | PASS |
| Cupo en sábado | HTTP 422 | 422 "No se ofrecen turnos en fin de semana" | PASS |
| Cierre puntual registrado **después** de crear un cupo | El cupo deja de ofrecerse | Ausente de `GET /slots` | PASS |
| Reserva del cupo de ese día cerrado | HTTP 409 y sin cita | 409 "La fecha no admite citas"; sin evento `cita` | PASS |

### E2 — Horario de atención 07:00–16:00

| Prueba | Esperado | Obtenido | Estado |
|---|---|---|---|
| Sede con apertura 06:00 / cierre 17:00 | HTTP 422 | 422 "El horario de atención debe estar entre 07:00 y 16:00" | PASS |
| Cupo a las 06:30, 06:59, 16:00, y 15:30 de 60 min (termina 16:30) | HTTP 422 | 422 "El turno está fuera del horario de atención de la sede" | PASS |
| Cupo en los límites: 07:00, y 15:00 de 60 min (termina 16:00) | HTTP 201 | HTTP 201 | PASS |
| Estudiante intenta crear cupos | HTTP 403 | HTTP 403 | PASS |
| Cupos ofrecidos al estudiante | Todos dentro de 07:00–16:00 | `07:00+60`, `15:00+60` | PASS |
| Estudiante reserva el cupo de las 07:00 | `TURNO_AGENDADO` | `TURNO_AGENDADO` | PASS |

### E3 — Retiro personal del título

Recorrido completo: solicitud → revisión curricular (director) → revisión UAR → resolución simulada (SENESCYT) → confirmación UAR → cita → entrega.

| Prueba | Esperado | Obtenido | Estado |
|---|---|---|---|
| El estudiante registra su propia entrega | HTTP 403 | HTTP 403 | PASS |
| Entrega sin cotejo de identidad | HTTP 409 y evento `entrega_rechazada` | 409 "Se requiere turno e identidad verificada" | PASS |
| UAR registra la entrega al estudiante | `ENTREGADO`, receptor `estudiante` | `ENTREGADO` / `estudiante` | PASS |
| Segunda entrega | HTTP 409 | HTTP 409 | PASS |
| El estudiante ve su expediente | `ENTREGADO` | `ENTREGADO` | PASS |
| Otro estudiante consulta el expediente | HTTP 404 | HTTP 404 | PASS |
| Historial auditado | `solicitud`, `curricular`, `uar`, `deposito`, `confirmacion_demo`, `cita`, `entrega_rechazada`, `entrega` | Todos presentes, más `aviso_simulado` | PASS |

### E4 — Retiro por representante autorizado

| Prueba | Esperado | Obtenido | Estado |
|---|---|---|---|
| Representante sin identidad ni autorización verificadas | HTTP 409 y rechazo auditado | 409; evento `entrega_rechazada` con motivo | PASS |
| Constancia antes de la entrega | HTTP 409 | 409 "La constancia solo se carga tras un retiro por familiar" | PASS |
| UAR registra la entrega a un representante verificado | `PENDIENTE_CONSTANCIA_ENTREGA`, receptor `familiar` | Igual | PASS |
| El expediente no figura entregado sin constancia | Estado distinto de `ENTREGADO` | `PENDIENTE_CONSTANCIA_ENTREGA` | PASS |
| Rechazo y entrega auditados | `entrega_rechazada` y `entrega` | Presentes | PASS |

### E5 — Comprobante de entrega cargado por UAR

| Prueba | Esperado | Obtenido | Estado |
|---|---|---|---|
| Constancia que no es PDF (sin `%PDF-`) / con extensión `.exe` | HTTP 422 | HTTP 422 con el motivo de validación | PASS |
| El estudiante carga la constancia | HTTP 403 | HTTP 403 | PASS |
| UAR carga un PDF ficticio | HTTP 201; el expediente pasa a `ENTREGADO` | HTTP 201; `ENTREGADO` | PASS |
| SHA-256 registrado | Igual al calculado localmente | `f2949bb4…3dc5455` en ambos | PASS |
| UAR descarga la constancia | Bytes idénticos; `X-Document-SHA256` igual; `Cache-Control: no-store` | Coinciden | PASS |
| El estudiante descarga documentos | HTTP 403 | HTTP 403 | PASS |
| **Almacenamiento privado:** GET anónimo del objeto y listado anónimo del bucket en S3 | HTTP 403 | HTTP 403 / 403 | PASS |
| El gateway web no expone el almacenamiento | Sin bytes del PDF | Devuelve la SPA y no el PDF | PASS |
| Auditoría | Evento `constancia_entrega_cargada`; `GET /audit/verify` con `valid=true` | Presente; `valid=true` | PASS |
| El estudiante verifica la auditoría | HTTP 403 | HTTP 403 | PASS |

### E6 — Detección de comprobante alterado e integridad fallida

| Prueba | Esperado | Obtenido | Estado |
|---|---|---|---|
| Resolución cuyo contenido no coincide con el hash esperado | HTTP 422 y evento `verificacion_fallida` | 422 "El archivo fue alterado"; evento presente | PASS |
| Simulación: se sobrescribe en S3 el objeto de la constancia con las credenciales del servicio | Sobrescritura aplicada | "objeto sobrescrito" | PASS |
| Descarga del comprobante alterado | Bloqueada y sin entregar los bytes alterados | HTTP 500 "Integridad comprometida: esperado f2949bb4aa3d…, leído 8710b814bac9…" | PASS (ver O1) |
| Simulación: se altera en la BD el receptor de un evento `entrega` | `UPDATE 1` | `UPDATE 1` | PASS |
| `GET /audit/verify` tras la alteración | `valid=false` con el evento roto | `valid=false`, `broken_seq=33`, "event_hash no coincide con el contenido almacenado" | PASS |

### E7 — Servicios institucionales simulados (SENESCYT)

SENESCYT se simula con un rol (`senescyt1`) que deposita resoluciones de prueba (emisor `SENESCYT_TEST`) y con el verificador del prototipo.

| Prueba | Esperado | Obtenido | Estado |
|---|---|---|---|
| SENESCYT lee o lista expedientes | HTTP 403 | 403 / 403 | PASS |
| SENESCYT deposita otro tipo de documento; UAR deposita una resolución | HTTP 403 | 403 / 403 | PASS |
| Copia provisional antes de la legalización | Marca de agua "NO OFICIAL" y `valid_for_official_use=false` | "COPIA PROVISIONAL - NO OFICIAL - SIN LEGALIZACIÓN", `false` | PASS |
| Resolución con firma inválida, certificado revocado o certificado expirado | HTTP 422 | 422 "Firma alterada o inválida" / "Certificado revocado" / "Certificado expirado" | PASS |
| Resolución con emisor no reconocido | Queda `PENDIENTE` y la confirmación se bloquea | `PENDIENTE`; confirmación con 409 | PASS |
| Resolución con revocación pendiente (OCSP/CRL) | Queda `PENDIENTE_REVOCACION` (fail-closed) y la confirmación se bloquea | `PENDIENTE_REVOCACION`; confirmación con 409 | PASS |
| Resolución simulada válida | Marcada como demostración | `demo=true`, `PENDIENTE_CONFIRMACION_DEMO` | PASS |
| Copia provisional tras la legalización | HTTP 410 | HTTP 410 | PASS |
| Confirmación UAR | Aviso por canal simulado | Evento `aviso_simulado` | PASS |

**No se presentan documentos de prueba como oficiales.** Todo depósito sin firma PKI queda con `demo=true` y estado `PENDIENTE_CONFIRMACION_DEMO`. La copia provisional declara que no tiene validez oficial, y el aviso al estudiante figura como canal simulado.

### UI — Prueba de humo del frontend

Se abrió `http://127.0.0.1:18080/` en un navegador, se inició sesión como `estudiante1` con el formulario real y se cargó el portal estudiantil. Mostraba los expedientes creados por la API ("Listo para retiro" y "Título entregado") y el avance (solicitud → revisión curricular → revisión UAR → legalización → listo para retiro). La prueba se hizo sobre las dos versiones del backend. **PASS** (ver O3).

## 4. Evidencias

| Archivo | Contenido |
|---|---|
| [`evidencias/salida-ejecucion-1.txt`](evidencias/salida-ejecucion-1.txt) | Ejecución 1 (`7d874e4`): con los fallos del script y del entorno descritos en la sección 5 |
| [`evidencias/salida-ejecucion-2.txt`](evidencias/salida-ejecucion-2.txt) | Ejecución 2 (`7d874e4`) sobre un stack recreado desde cero: 86/86 PASS |
| [`evidencias/salida-ejecucion-3.txt`](evidencias/salida-ejecucion-3.txt) | **Ejecución 3, definitiva** (`main` @ `ada1a39`) sobre un stack recreado desde cero: 86/86 PASS |
| [`evidencias/resultados-ejecucion-3.json`](evidencias/resultados-ejecucion-3.json) | Resultado estructurado de la ejecución 3 (inicio 00:50:14Z, fin 00:50:18Z) |

Antes de incluir las evidencias se comprobó que no contienen contraseñas, claves de S3 ni tokens de sesión.

## 5. Errores encontrados y correcciones

**No se encontró ningún defecto funcional ni de seguridad en el sistema.** No se modificó código de la aplicación, el pipeline DevSecOps ni sus políticas.

| # | Error | Causa | Corrección | Reprueba |
|---|---|---|---|---|
| 1 | El contenedor S3 no arrancaba: `set: line 2: illegal option -` | Copia de trabajo local antigua: `infra/seaweedfs/entrypoint.sh` estaba escrito con CRLF en Windows. El repositorio lo guarda con LF y el PR #8 añadió `.gitattributes` con `*.sh eol=lf`, pero el archivo se había obtenido antes | Se volvió a escribir el archivo desde el índice de Git (queda con LF). El contenido versionado no cambia | El stack arranca con todos los servicios en estado *healthy* |
| 2 | Puerto S3 `127.0.0.1:19009` sin publicar tras el reinicio (conexión rechazada en E5) | Docker Desktop no reactivó el puerto de un contenedor que había fallado en su primer arranque | Se recreó solo el contenedor `s3` | El acceso anónimo devuelve 403 |
| 3 | E3: historial "incompleto" | Error del script: esperaba un evento `revision`, pero el sistema registra `curricular` y `uar` | Expectativa corregida en el script | 8/8 PASS |
| 4 | E5: faltaban `X-Document-SHA256` y `Cache-Control` | Error del script: la API envía las cabeceras en minúsculas y el script las buscaba distinguiendo mayúsculas | Búsqueda de cabeceras sin distinguir mayúsculas | 15/15 PASS |
| 5 | E6: la sentencia SQL de manipulación falló, así que no se alteró la auditoría | Error del script: la clave de `auditoria.eventos` es `seq`, no `id` | Sentencia corregida | 6/6 PASS; alteración detectada |

Tras las correcciones se destruyó el stack con sus volúmenes y se volvió a ejecutar la batería completa desde cero (ejecución 2). Cuando el PR #10 se integró en `main`, se reconstruyó la imagen del backend, se comprobó que su código coincidía con `ada1a39` y se repitió todo desde cero (ejecución 3).

> Nota para reproducir: en `docker-compose.yml` la imagen `retiro-titulos-backend:local` se construye desde el servicio `init`, porque `backend` reutiliza esa imagen con `pull_policy: never`. Para probar código nuevo hay que usar `docker compose --profile app build init` o `up --build`. `build backend` no reconstruye nada.

**Recomendación al equipo:** para una copia de Windows anterior al PR #8,
conserva primero los cambios locales y usa un clon nuevo para obtener los
`*.sh` con finales LF según `.gitattributes`.

## 6. Limitaciones y funcionalidades no probadas

| # | Limitación | Detalle |
|---|---|---|
| L1 | **SNIESE no probado** | No existe ningún servicio, endpoint ni simulación de SNIESE en el código; solo se menciona en `backend/README.md` como flujo ordinario real. No se inventó una integración. |
| L2 | **Representante sin datos propios** | El sistema modela al representante solo como `recipient: "familiar"`, más el cotejo de identidad (`identity_checked`), el motivo de rechazo y la constancia PDF posterior. No registra la identidad del representante ni el documento de autorización o poder, ni valida su vigencia. Se probó lo que existe; esas validaciones institucionales no están implementadas. |
| L3 | SENESCYT simulado sin PKI externa | Se probó el depósito por rol con el verificador de demostración (hash y estados declarados de firma y certificado). La verificación X.509/OCSP/CRL con `signature_bundle` no se ejecutó en esta batería; la cubren `backend/tests/integracion/test_pg_crypto_storage.py` en CI. No hay conexión real con SENESCYT. |
| L4 | Frontend: solo prueba de humo | Se verificó el inicio de sesión y el panel del estudiante en el navegador. Los recorridos de UAR y director en la UI no se automatizaron; las pruebas de interfaz unitarias (Vitest) se ejecutan en CI. Según `backend/README.md`, la UI aún no tiene pantallas de sedes, calendario ni depósito SENESCYT, por eso esos pasos se probaron por API a través del gateway. |
| L5 | Alcance de la manipulación (E6) | Se simuló a un atacante con credenciales del servicio S3 y con acceso de administrador a la BD. La cadena de auditoría detecta alteraciones y borrados intermedios, pero, como documenta el proyecto, no detecta el borrado del último evento sin un ancla externa. Esto no se probó. |
| L6 | Feriados oficiales | Se usó un calendario 2027 ficticio cargado por API. No se verificó la carga automática de los feriados nacionales oficiales (`feriados_nacionales_2027`). |
| L7 | Carga y concurrencia | No se hicieron pruebas de rendimiento ni de reservas simultáneas sobre el mismo cupo; esto último lo cubren las pruebas de agenda del backend. |

### Observaciones (no bloquean)

- **O1.** Ante un objeto alterado, la descarga responde **HTTP 500** con el detalle "Integridad comprometida…". La detección funciona y no se entregan los bytes alterados, pero un 500 genérico se confunde con un fallo del servidor. Podría valorarse un código específico (por ejemplo 409) y un evento de auditoría de integridad fallida.
- **O2.** Los rechazos de validación de Pydantic devuelven en `detail` el `input` recibido, incluido el contenido enviado. Es aceptable en un prototipo, pero conviene revisarlo si se suben documentos con datos sensibles.
- **O3.** Si el navegador conserva un token de una sesión que ya no existe, la API lo rechaza correctamente (HTTP 401) y la UI muestra "Sesión inválida o expirada". Pero el aviso **sigue visible tras un nuevo inicio de sesión correcto**, hasta que se recarga la página. Es un detalle de la interfaz, sin impacto de seguridad.
