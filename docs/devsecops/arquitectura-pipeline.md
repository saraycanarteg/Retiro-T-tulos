# Arquitectura del pipeline DevSecOps

El workflow `.github/workflows/ci.yml` ejecuta las pruebas funcionales y los controles de seguridad del repositorio. El job `DevSecOps gate` resume todos los demás jobs y falla si alguno no termina con éxito. Para que bloquee el merge, ese check debe estar marcado como obligatorio en `main` (ver [Configuración administrativa](#configuración-administrativa-requerida)).

## Jobs y criterios de bloqueo

| Job | Herramienta | Bloquea cuando | Reporte |
|---|---|---|---|
| `policy-base` | git | No se puede resolver un commit base de `main` | Log |
| `backend-unit` | pytest con dependencias hash-locked y comparación OpenAPI | Cualquier fallo o diferencia con `app.openapi()` | Log |
| `backend-integration` | PostgreSQL 16 (ECR Public), Alembic, SeaweedFS (S3 SigV4, por digest) y pytest | Cualquier fallo | Log |
| `frontend` | `npm ci --ignore-scripts`, TypeScript y Vite build | Cualquier fallo | Log |
| `devsecops-tests` | `unittest` sobre `scripts/devsecops` | Cualquier fallo del bootstrap o de los evaluadores | Log |
| `sca` | pip-audit (`--strict --disable-pip --require-hashes`) y `npm audit --audit-level=high` | Cualquier vulnerabilidad Python; HIGH/CRITICAL en npm | JSON, 14 días |
| `sast` | Semgrep CE (`p/python`, `p/typescript`) + evaluador confiable | ERROR nuevo o cuyo contexto cambió | JSON, 14 días |
| `secrets` | Gitleaks con configuración confiable | Cualquier hallazgo en los commits del cambio | SARIF redactado, 14 días |
| `container-security` | Trivy config + build y escaneo de cada Dockerfile + evaluador confiable | HIGH/CRITICAL/UNKNOWN, cualquier secreto, excepción no autorizada o fallo de ejecución | JSON sanitizado, 14 días |
| `devsecops-gate` | Resumen de `needs` | Cualquier job distinto de `success` | Log |

## Modelo de confianza

### Qué puede y qué no puede cambiar un PR

| Elemento | Origen en la ejecución | ¿Puede alterarlo el PR para su propia ejecución? |
|---|---|---|
| `.gitleaks.toml`, `semgrep-reviewed-findings.json`, `trivy-reviewed-findings.json` | Commit base de `main`, verificado por SHA-256 | No |
| `prepare_trusted_policy.py`, `evaluate_semgrep.py`, `evaluate_trivy.py`, `safe_paths.py` | Commit base de `main`, verificado por SHA-256 | No |
| `.semgrepignore`, comentarios `nosemgrep` | Rechazado / desactivado (`--disable-nosem`) | No |
| `.gitleaksignore`, comentarios `gitleaks:allow` | Desactivados (`--gitleaks-ignore-path` vacío, `--ignore-gitleaks-allow`) | No |
| `.trivyignore`, `trivy.yaml` | Desactivados (`--ignorefile=`, `--config=/dev/null`) | No |
| `.github/workflows/ci.yml` | Árbol del PR | **Sí**: lo impide solo la revisión obligatoria de CODEOWNERS y el check requerido |

### Commit base de políticas

El job `policy-base` resuelve un único commit que ya pertenece a `main` y lo comparte con los jobs de seguridad:

| Evento | Commit base |
|---|---|
| `pull_request` | `pull_request.base.sha` |
| `push` a `main` | `before` (el `main` anterior); si es un push inicial, `HEAD^` |
| `push` a otra rama, `merge_group`, `workflow_dispatch` | `git merge-base origin/main HEAD` |

En una merge queue con varios PRs, `merge_group.base_sha` puede ser el commit temporal del grupo anterior, que todavía no está en `main`; por eso no se usa. En un push a una rama de trabajo, `before` es un commit del propio autor. Por eso se usa el merge-base con `main`: así una ejecución por push no puede cargar políticas modificadas por el autor ni publicar un `DevSecOps gate` verde basado en ellas. El job comprueba además que el commit resuelto sea ancestro de `origin/main`.

### Materialización

Cada job de seguridad ejecuta:

1. `git show <base>:scripts/devsecops/prepare_trusted_policy.py` hacia `RUNNER_TEMP`.
2. `prepare_trusted_policy.py <base> $RUNNER_TEMP/devsecops/trusted-policy`, que:
   - acepta solo un SHA completo en hexadecimal (no refs ni opciones);
   - lee las 7 entradas del manifiesto `trusted-policy.sha256.json` desde `<base>` y exige ese conjunto exacto;
   - verifica el SHA-256 de cada archivo y el del propio script en ejecución;
   - escribe el paquete en modo solo lectura, fuera del checkout.
3. Ejecuta los evaluadores **desde ese directorio**. `safe_paths.py` se carga desde el mismo directorio, también con `python -I`.

Si falta cualquier archivo o un hash no coincide, el job falla cerrado.

Los reportes de los escáneres se escriben en `RUNNER_TEMP/devsecops/reports`, separado del paquete de confianza. Los contenedores no montan el paquete con escritura.

### Aislamiento de código no confiable

Los jobs `sast`, `secrets` y `container-security` no ejecutan código del PR en el runner: solo analizan archivos. `container-security` construye los Dockerfiles del PR con BuildKit, que aísla los `RUN` del sistema de archivos del runner. Los jobs que sí ejecutan código del PR (`backend-*`, `frontend`, `devsecops-tests`) no cargan el paquete de confianza.

Todo el workflow usa `permissions: contents: read` y `persist-credentials: false`, no usa secretos y no debe migrarse a `pull_request_target`. Las acciones están fijadas por SHA y las imágenes de escáneres por digest.

## Excepciones revisadas

| Herramienta | Clave de la excepción | Efecto de un cambio |
|---|---|---|
| Semgrep | ruta, línea, regla y SHA-256 de ±5 líneas de contexto | Vuelve a bloquear |
| Trivy | ruta, ID, severidad (solo HIGH/CRITICAL) y SHA-256 del archivo | Vuelve a bloquear |
| Gitleaks | `[[allowlists]]` en `.gitleaks.toml` limitadas por ruta y expresión exacta | — |

Cambiar una excepción requiere un PR que modifique el archivo de política y `trusted-policy.sha256.json`; ese cambio solo surte efecto en las ejecuciones posteriores a su integración en `main`.

## Configuración administrativa requerida

El YAML no puede imponer estas reglas; un administrador debe configurarlas en GitHub:

1. Ruleset o protección de rama en `main`: PR obligatorio, al menos una aprobación, **revisión obligatoria de CODEOWNERS**, descartar aprobaciones con nuevos commits, conversaciones resueltas, sin force-push ni borrado y sin bypass.
2. Checks obligatorios: `DevSecOps gate` y `SonarCloud Code Analysis`, con la rama actualizada.
3. Actions: aprobación para workflows de forks, `GITHUB_TOKEN` en solo lectura por defecto y sin permiso para crear o aprobar PRs.
4. Confirmar que `@saraycanarteg` y `@Sebaslv1503` tienen permiso de escritura; si no, GitHub no aplica CODEOWNERS.

Opcionalmente, con Rulesets de organización, un *required workflow* desde la rama protegida elimina también la dependencia de que el PR no edite `ci.yml`.

## Límites conocidos

- Las reglas `p/python` y `p/typescript` de Semgrep se descargan del registro en cada ejecución; pueden aparecer hallazgos nuevos sin cambios de código.
- `pip-audit` se instala fijado por versión pero sin hashes.
- No hay pruebas funcionales de frontend; el job valida TypeScript y el build.
- `trivy-reviewed-findings.json` contiene una excepción para `frontend/Dockerfile` cuyo hash ya no coincide con el archivo actual. No autoriza nada; debe eliminarse o actualizarse en un PR de política aparte.
- No hay notificaciones (por ejemplo, Telegram). Si se añaden, deben ir en un job separado que solo se ejecute en `push` a `main` y use secretos de un *environment* protegido.
