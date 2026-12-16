# Auditoría de controles del PR #3

## Alcance

Revisión de solo lectura del PR abierto `feat/endurecimiento-y-evidencias` hacia `main` (HEAD revisado: `de68a40db9386e441336661e0017c8677ac23d90`). No se modificó ni integró el PR. El PR añade Compose, Dockerfiles, almacenamiento compatible con S3, PKI, CI y pruebas, componentes que no están en la arquitectura de `main` de esta rama. En el workflow del PR, Gitleaks falla antes de Trivy; por ello el resultado de Trivy no fue un resultado exitoso del check de Actions. Se reprodujo el escaneo de configuración por separado.

## Gitleaks

La ejecución pública del PR indica “Leaks detected”. El escaneo reproducido sobre el rango de commits `39e6c298..de68a40` con Gitleaks 8.30.1 encontró dos patrones:

| Ubicación | Hallazgo | Evaluación |
|---|---|---|
| `.env.example:10` | Patrón genérico de API key en `S3_SECRET_KEY=` sin valor | Falso positivo confirmado: placeholder vacío; excepción limitada a esa asignación vacía en `.env.example`. |
| `backend/app/modules/cripto/pki_lab.py:53` | Patrón genérico sobre `private_key.curve` | Falso positivo confirmado: acceso a metadato público del objeto de clave, no a bytes de clave privada. Excepción limitada a esa línea/contexto. |

La configuración `.gitleaks.toml` conserva las reglas predeterminadas. No se inhabilitó ninguna regla general. El SARIF del PR no se pudo recuperar anónimamente (GitHub respondió 401); no se usaron credenciales.

### Cuatro alertas heredadas revisadas sin divulgar valores

| Ubicación | Clasificación | Evidencia contextual | Tratamiento propuesto |
|---|---|---|---|
| `Documentos/Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md:681` | Falso positivo | El término “token” aparece como escenario de pruebas de concurrencia; no hay valor, token utilizable ni credencial. | No necesita excepción de secreto; el escáner de árbol completo puede evitar ruido con una regla de texto muy exacta ligada a este documento y al match literal, solo si se confirma formato Gitleaks y se aprueba. No incorporada. |
| `backend/tests/integracion/test_pg_api.py:16` | Credencial ficticia / dato de prueba | Constante `PASSWORD` del fixture, utilizada por las funciones de creación/login de usuarios de tests; el archivo es una suite de integración. | Preferible mantener un valor sintético explícito de test. Si Gitleaks continúa detectándolo, proponer allowlist acotada a archivo y match exacto verificado localmente; no incluir una expresión amplia para toda contraseña. No incorporada. |
| `backend/tests/integracion/test_pg_api.py:674` | Credencial ficticia / dato de prueba | Payload inline con campos de usuario y password dentro de una prueba de login/logout que espera HTTP 401. | Si el responsable de tests confirma que el valor es negativo/sintético, preferir dato de test no parecido a secreto o excepción solo para ese match y ruta. No incorporada. |
| `backend/tests/integracion/test_pg_api.py:827` | Credencial ficticia / dato de prueba | Payload inline en test de roles/login que espera HTTP 401; no es un secreto cargado desde entorno. | Igual: conservar evidencia de fixture; cualquier excepción limitada al match exacto de esa ubicación, con revisión del dueño del test. No incorporada. |

La inspección estructural confirmó asignaciones literales dentro de tests, no credenciales leídas del entorno ni conectadas a servicios externos. No se imprimieron ni copiaron los valores detectados. No encontramos evidencia de un secreto real; si su propietario identifica alguno como credencial efectiva, revocar/rotar primero, retirar el valor del árbol actual y revisar logs/servicios asociados. La eliminación del historial requiere coordinar forks, clones, PRs y referencias antes de reescribirlo; no ejecutar force-push de manera aislada. El escaneo completo sigue saliendo con cuatro findings porque no se agregaron allowlists; el escaneo de commits del PR de Etapa C no detectó findings nuevos en esos archivos heredados.

## Trivy

El job del PR no llegó a ejecutar Trivy porque el paso previo de Gitleaks falló. Una ejecución independiente de Trivy 0.77.0 sobre la configuración encontró `DS-0002` HIGH en `frontend/Dockerfile` (“Image user should not be 'root'”). El Dockerfile usa `nginxinc/nginx-unprivileged:1.27-alpine`; se inspeccionó el contenedor y su usuario configurado es UID 101. Esto hace que el hallazgo estático sea un falso positivo para esa imagen base. La excepción local coincide solo con el Dockerfile exacto y su SHA-256; agregar explícitamente `USER 101` en el PR sería una corrección de claridad que debe proponer su responsable.

Se escaneó la imagen base solamente (no la imagen construida de la aplicación): Trivy registró 3 CRITICAL, 75 HIGH, 109 MEDIUM y 49 LOW registros. Alpine 3.21.3 estaba reportado como no soportado por la base de datos de Trivy. Hallazgos CRITICAL y paquete instalado/fix mínimo reportado:

| Paquete | Instalado | Corregido indicado |
|---|---:|---:|
| `brotli-libs` | 1.1.0-r2 | 1.1.1-r0 |
| `libcrypto3`, `libssl3` | 3.3.3-r0 | 3.3.7-r0 (otros advisories de severidad menor del mismo paquete requieren r1/r2) |

Paquetes con findings HIGH y versión de corrección más alta reportada para cada grupo: `busybox`, `busybox-binsh`, `ssl_client` 1.37.0-r12 → 1.37.0-r15; `c-ares` 1.34.5-r0 → 1.34.8-r0; `curl`/`libcurl` 8.12.1-r1 → 8.14.1-r3; `libcrypto3`/`libssl3` 3.3.3-r0 → hasta 3.3.7-r2; `libexpat` 2.7.0-r0 → hasta 2.9.0-r0; `libpng` 1.6.47-r0 → hasta 1.6.55-r0; `libxml2` 2.13.4-r6 → hasta 2.13.9-r2; `libxslt` 1.1.42-r2 → 1.1.42-r3; `musl`/`musl-utils` 1.2.5-r9 → hasta 1.2.5-r12; `nghttp2-libs` 1.64.0-r0 → 1.68.1; `pcre2` 10.43-r0 → 10.43-r1; `tiff` 4.7.0-r0 → 4.7.2-r0; `zlib` 1.3.1-r2 → hasta 1.3.2-r1. Son máximos entre advisories reportados, no sustituyen validar cada CVE y repositorio Alpine.

La base sí es actualizable. El upstream publica variantes Alpine más nuevas; la etiqueta estable `nginxinc/nginx-unprivileged:1.30.9-alpine3.24` aparece disponible como candidata. Validar digest, compatibilidad NGINX/config/healthcheck y repetir el escaneo de la imagen final antes de seleccionar. [Tags upstream](https://hub.docker.com/r/nginx/nginx-unprivileged/tags). No se modificó el PR #3 ni se añadieron excepciones generales HIGH/CRITICAL.

## SonarCloud

El resultado público de calidad del PR muestra Security Rating **C**, frente al umbral **A**. Las anotaciones accesibles señalan duplicación y complejidad de mantenibilidad, pero no identifican públicamente cuáles issues causaron la calificación de seguridad. El detalle del issue no estuvo disponible sin token/proyecto autorizado, así que no se afirma que esos avisos sean la causa del C. Se necesita que un integrante con acceso a SonarCloud comparta issue keys, reglas, archivos y ubicación. La Etapa C utiliza Semgrep CE como SAST reproducible sin credenciales; no reemplaza la investigación del Security Rating de SonarCloud.

## SCA y SAST de la rama Etapa C

- `npm audit --package-lock-only --audit-level=high`: 0 vulnerabilidades reportadas en el lock frontend inspeccionado.
- `pip-audit` sobre `backend/requirements-lock.txt`: 7 registros de advisories (incluye alias duplicados) para `cryptography==46.0.7`, cuatro advisories únicos. Entre ellos, GHSA-537c-gmf6-5ccf está calificado High y afecta el OpenSSL empaquetado. La versión corregida indicada es 48.0.1 para este advisory; otros requieren 49.0.0 o 50.0.0. La restricción `<47` actual impide resolverlos sin coordinar y modificar constraint y lock. Fuentes: [GHSA-537c-gmf6-5ccf](https://github.com/advisories/GHSA-537c-gmf6-5ccf), [CVE-2026-69247](https://access.redhat.com/security/cve/cve-2026-69247), [CVE-2026-69248](https://access.redhat.com/security/cve/cve-2026-69248), [CVE-2026-69249](https://access.redhat.com/security/cve/cve-2026-69249).
- Semgrep CE Python/TypeScript encontró cuatro alertas ERROR de una regla sobre `sqlalchemy.text`. Se revisaron: identificadores de inspector validados y entrecomillados; fragmentos SQL fijos con valores enlazados; constante de ordenación fija con ID enlazado; y cláusula `FOR UPDATE` elegida por booleano con UUID parseado/enlazado. Se mantienen como advisories exactos con hashes de contexto; cualquier cambio los vuelve bloqueantes hasta revisión.

### Informe técnico para Stiven: `cryptography`

El lock contiene `cryptography==46.0.7` y el constraint `<47` impide subir a las versiones corregidas:

| Advisory | Identificador alterno | Riesgo resumido | Corregido desde |
|---|---|---|---:|
| PYSEC-2026-3554 | CVE-2026-69248 / GHSA-m2h6-j472-rp4c | Validación de nombres DNS con wildcard puede aceptar una cadena fuera de la restricción de CA. | 49.0.0 |
| PYSEC-2026-3552 | CVE-2026-69247 / GHSA-g6cj-pr64-35w5 | Diferencias en errores/tiempo de descifrado PKCS#7 pueden crear oracle bajo precondiciones específicas. | 50.0.0 |
| PYSEC-2026-3553 | CVE-2026-69249 / GHSA-jwv3-5hgf-82ww | Advisory de disponibilidad/consumo de recursos en validación criptográfica. | 49.0.0 |
| GHSA-537c-gmf6-5ccf | OpenSSL estático incluido en wheels | OpenSSL empaquetado vulnerable. | 48.0.1 |

La salida de pip-audit tuvo 7 registros incluyendo aliases, correspondientes a esos 4 advisories. Fuentes: [GHSA-537c-gmf6-5ccf](https://github.com/advisories/GHSA-537c-gmf6-5ccf), [CVE-2026-69247](https://access.redhat.com/security/cve/cve-2026-69247), [CVE-2026-69248](https://access.redhat.com/security/cve/cve-2026-69248), [CVE-2026-69249](https://access.redhat.com/security/cve/cve-2026-69249).

Plan de compatibilidad recomendado: (1) Stiven acuerda el rango destino y actualiza constraint/lock con hashes; (2) revisar cambios de API en x509/verificación, PKCS#7, firmas ECDSA y uso del OpenSSL empaquetado; (3) ejecutar pruebas PKI, autenticación/certificados y respaldo/restauración; (4) ejecutar todo pytest unitario e integración PostgreSQL, OpenAPI y SCA en Python 3.12; (5) probar una muestra de certificados existentes y cadenas inválidas para detectar cambios de aceptación. No se actualizó `cryptography` en este trabajo.

## Coordinación requerida

1. Responsable de criptografía: decidir actualización de `cryptography`, constraints/lock y compatibilidad de pruebas; hasta entonces el job SCA debe permanecer rojo.
2. Responsable del PR #3: valorar agregar `USER 101`, actualizar NGINX/Alpine y repetir el escaneo de la imagen final; compartir el detalle autenticado de SonarCloud.
3. Responsable del workflow del PR #3: separar los pasos de modo que el fallo de Gitleaks no oculte el resultado de Trivy en ejecuciones futuras. Esta recomendación no implica editar ese PR.
