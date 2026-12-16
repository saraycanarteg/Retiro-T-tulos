# Arquitectura del pipeline DevSecOps

## Estado previo

El workflow existente ya ejecutaba pruebas backend unitarias, comparaba `backend/openapi.json` con el esquema generado y ejecutaba integración con PostgreSQL 16 y Alembic. No cubría la compilación de React/TypeScript ni SAST, SCA, escaneo de secretos o seguridad Docker. Además, el filtro de ramas de `push` no incluía `feature/**`.

La Etapa C amplía `.github/workflows/ci.yml` sin crear un workflow duplicado. Los jobs permanecen separados para localizar fallos: backend unit/OpenAPI, PostgreSQL/migraciones, frontend, SCA, SAST, secretos y Docker/Trivy. `devsecops-gate` falla si cualquiera de ellos no finaliza con éxito.

## Controles y umbrales

| Control | Herramienta | Bloquea cuando | Reporte |
|---|---|---|---|
| Backend | pytest con dependencias hash-locked | Cualquier fallo | Log del job |
| OpenAPI | Comparación exacta con `app.openapi()` | Cualquier diferencia | Log del job |
| PostgreSQL/migraciones | PostgreSQL 16, Alembic y pytest | Cualquier fallo | Log del job |
| Frontend | `npm ci`, TypeScript y Vite build | Cualquier fallo | Log del job |
| SCA Python | pip-audit sobre requirements lock | Cualquier vulnerabilidad reportada | JSON, 14 días |
| SCA npm | `npm audit`, severidad alta | HIGH/CRITICAL | JSON, 14 días |
| SAST | Semgrep CE Python y TypeScript | ERROR nuevo o cambiado | JSON, 14 días |
| Secretos | Gitleaks en commits del cambio | Hallazgo no exceptuado | SARIF redactado, 14 días |
| Docker | Trivy config; build e imagen si hay Dockerfiles | HIGH/CRITICAL, cualquier secreto o error de ejecución | JSON sanitizado, 14 días |

Las excepciones están versionadas en `.gitleaks.toml`, `scripts/devsecops/semgrep-reviewed-findings.json` y `scripts/devsecops/trivy-reviewed-findings.json`. Gitleaks solo exceptúa las dos líneas verificadas del PR #3. Semgrep compara ruta, regla, línea y hash del contexto. Trivy compara ruta, regla, severidad y hash del Dockerfile. Las excepciones de SAST/Trivy no eliminan los registros del artefacto; cambios en el contexto rompen la excepción.

En PR, push y merge queue, el workflow carga el propio `prepare_trusted_policy.py` desde el commit base y extrae Gitleaks config y baselines Semgrep/Trivy a `RUNNER_TEMP`. Un manifiesto SHA-256 tomado del mismo commit valida cada config/baseline antes de que el escáner la use. Los archivos modificados dentro del PR no autorizan el mismo PR. Si el commit base no contiene el helper, el manifiesto o las políticas, la preparación falla cerrada; esa es la situación de arranque hasta que responsables incorporen los controles a una rama protegida.

### Bootstrap inicial: alternativas y decisión

| Alternativa | Ventaja | Límite |
|---|---|---|
| A. Incorporación revisada a la rama por defecto | Viable para el repo actual; las políticas quedan versionadas y las ejecuciones normales las leen desde el commit base. | En el primer PR CODEOWNERS aún no existe en la rama base; debe ser una revisión manual explícita y un merge inicial aprobado por responsables/admin. El workflow no puede autocertificar ese primer cambio. |
| B. Política mínima en repositorio independiente | Separa políticas/evaluador del código de aplicación; consumirla por SHA/tag firmado permite revisión y releases aparte. | Requiere un repo de políticas, permisos y mantenimiento adicionales; no existe actualmente en el proyecto. |
| C. Required workflow desde rama por defecto protegida | GitHub puede imponer un workflow tomado de una rama protegida, fuera del workflow editable por el PR, en Rulesets de organización/empresa. | Requiere administración y disponibilidad de Rulesets de organización/empresa; no se ha verificado que este repo personal tenga esa capacidad. No activa CODEOWNERS por sí solo. |

**Recomendación:** aplicar A como bootstrap único y auditado: (1) solicitar revisiones explícitas a la responsable de código/arquitectura y al responsable DevSecOps; (2) revisar workflow, manifest SHA-256 y políticas y validar los 15 archivos; (3) un administrador verifica las identidades/permisos y hace la incorporación inicial autorizada; (4) inmediatamente activa protección de ramas/CODEOWNERS y exige el gate; (5) abrir un cambio inocuo para confirmar el run con políticas ya en el commit base. No usar una excepción de reglas que permanezca activa. En operación normal, helper y políticas se obtienen del commit base y se comparan contra el manifest; si faltan o sus hashes no coinciden, el job falla cerrado. Para mayor separación o varios repositorios, usar B y C si la cuenta/organización tiene Rulesets requeridos. Este bootstrap no es un bypass permanente y no se ha realizado en GitHub.

GitHub usa el `CODEOWNERS` del branch base para solicitar revisiones; los owners deben tener permiso de escritura y el administrador debe activar la regla de revisión. Véase [About code owners](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners). Los required workflows provienen de una configuración de Rulesets de organización/empresa y tienen prerequisitos propios; véase [Require workflows to pass](https://docs.github.com/en/enterprise-cloud%40latest/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets).

Se usan Semgrep Community Edition (sin token), pip-audit/npm audit, Gitleaks y Trivy CLI en imágenes fijadas por digest. No se publican comentarios ni SARIF al Security tab, y el workflow tiene permiso `contents: read`; no usa credenciales personales ni permisos de escritura. Los escáneres producen artefactos sanitizados cuando podrían incluir evidencia sensible.

## Activación y protección de ramas

Se ejecuta en PR hacia `main`/`develop`, pushes a ramas relevantes (incluida `feature/**`) y manualmente. Configure en GitHub Rulesets/Branch protection el check requerido **DevSecOps gate** para cada rama protegida. El YAML no puede imponer branch protection por sí mismo. No se habilita merge automático.

`.github/CODEOWNERS` asigna workflow, configuración/baselines, manifests y locks de dependencias a `@saraycanarteg` y `@Sebaslv1503`. Roles de revisión: Saray cubre arquitectura e integración entre módulos; Sebas cubre controles de seguridad y DevSecOps. GitHub considera a ambos CODEOWNERS para estas rutas y una aprobación de cualquiera basta para el requisito CODEOWNER estándar. Para dos personas independientes, el administrador debe exigir dos aprobaciones y además una aprobación de CODEOWNER. Antes de depender del archivo, verificar en GitHub que ambos usuarios existan en el repo con permiso de escritura. Administrar las reglas/rulesets es un rol separado; no se infiere de estar listado en CODEOWNERS ni se verificó quién tiene permisos admin. CODEOWNERS solo solicita revisión: no la hace obligatoria por sí mismo. El archivo de esta rama no se aplica retroactivamente a su propio PR.

Para separar completamente evaluación y política, el administrador debe configurar un **required workflow** de ruleset proveniente de la rama por defecto protegida. Esto evita que un PR cambie el propio workflow gate; CODEOWNERS y los archivos protegidos cubren la revisión de política. No usar `pull_request_target` para checkout o ejecución de código del PR. La disponibilidad/configuración del required workflow, las reglas, aprobaciones y bypasses no se pueden verificar desde este workspace; no se declaran activos. El primer bootstrap no tiene todavía políticas en `main`, por lo que la extracción confiable falla cerrada hasta que un administrador las instale mediante una revisión inicial autorizada.

Todas las acciones de terceros están fijadas a SHA. Los contenedores de escaneo están fijados por digest. Los artefactos se retienen 14 días. Los eventos de PR desde forks se analizan sin secretos del repositorio, sin permisos de escritura y con `persist-credentials: false` en checkout. Trivy desactiva configuraciones/ignorefiles automáticos del checkout; Semgrep rechaza `.semgrepignore` del repo y desactiva supresiones `nosem`; Gitleaks desactiva ignorefiles y comentarios `gitleaks:allow` locales.

## Compatibilidad y límites

El repositorio de esta rama no contiene Dockerfiles ni Compose; por eso Trivy realiza análisis de configuración y reporta el escaneo de imágenes como no aplicable. Si aparecen Dockerfiles, CI los construye individualmente usando la raíz del repositorio como contexto (compatible con los Dockerfiles y Compose del PR #3) y analiza vulnerabilidades y secretos de cada imagen.

En el frontend no hay script ni suite de tests configurada; el job ejecuta el build, que incluye `tsc --noEmit` y Vite. La aceptación de pruebas funcionales frontend queda pendiente de que su responsable defina/añada suite y test script. No se editó `package.json` ni los módulos frontend por ser responsabilidad de otro integrante.

Propuesta a coordinar con Saray: añadir Vitest, `@testing-library/react`, `@testing-library/user-event`, `@testing-library/jest-dom` y `jsdom`; scripts `test` (una ejecución CI) y `test:watch`; cubrir renderizado, navegación/validaciones y estados de carga/error usando mocks HTTP deterministas (MSW si se aprueba). Acordar límites de componente y fixtures con quien mantiene frontend antes de tocar sus módulos.

El SCA encontrado en el lock actual bloquea: `cryptography==46.0.7` tiene advisories y el límite de `backend/requirements.txt` (`<47`) impide elevarlo al rango corregido. El requisito de crypto pertenece a su responsable; se necesita coordinación para actualizar constraint, lock y pruebas. npm audit del lock actual no reportó vulnerabilidades. Véase [auditoría PR #3 y resultados](auditoria-pr3.md).

Un workflow YAML correcto no demuestra que GitHub Actions haya ejecutado el pipeline. Esta rama aún requiere una ejecución real en GitHub y que el check sea configurado como requerido. Los resultados locales y sus límites están en [reproducción y resultados](reproduccion-resultados.md).
