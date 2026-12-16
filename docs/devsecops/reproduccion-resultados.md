# Reproducción y resultados

## Requisitos

Python 3.12, Node 22/npm, Docker Engine y conexión para descargar imágenes/bases de vulnerabilidades. El pipeline usa GitHub-hosted Ubuntu 24.04. Para probar PostgreSQL localmente, Docker debe poder iniciar `postgres:16-alpine`.

## Comandos locales

Desde la raíz del repositorio:

```powershell
Set-Location backend
python -m pip install --only-binary :all: --require-hashes -r requirements-lock.txt
python -m pytest -q
```

La comparación OpenAPI utilizada en CI:

```powershell
Set-Location backend
python -c "import json; from app.main import app; assert json.load(open('openapi.json', encoding='utf-8')) == app.openapi()"
```

Para migraciones e integración, iniciar PostgreSQL 16 y establecer `TEST_DATABASE_URL`, `DATABASE_MIGRATION_URL` y `ESPE_BACKUP_USE_DOCKER=1`, como en el job `backend-postgres`; luego ejecutar `alembic upgrade head`, `alembic check` y pytest desde `backend/`.

Frontend:

```powershell
Set-Location frontend
npm ci
npm run build
npm audit --package-lock-only --audit-level=high
```

SCA Python: instalar `pip-audit==2.10.1` en un entorno separado y ejecutar `pip-audit --strict --requirement backend/requirements-lock.txt`. SAST, Gitleaks y Trivy se invocan en el workflow con imágenes fijadas por digest; el YAML contiene los comandos exactos y sus versiones. No guardar reportes sin sanitizar ni imprimir valores de secretos.

Para evaluar Trivy manualmente, suministrar una copia confiable de la baseline obtenida del commit base protegido: `python scripts/devsecops/evaluate_trivy.py OUT.json TRUSTED_BASELINE.json TRIVY_REPORT.json`. No pasar la baseline del árbol del PR como confiable.

## Resultados comprobados durante la preparación

| Control | Resultado | Contexto |
|---|---|---|
| actionlint | PASS | Workflow actualizado validado localmente. |
| Unit tests evaluadores/política confiable | PASS | 12 pruebas; incluye excepción exacta, hash/archivo distintos, no autorizada, vulnerabilidad nueva, baseline manipulada/en árbol PR, error de lectura e integridad de hashes del bootstrap. |
| TOML/JSON de configuración | PASS | `.gitleaks.toml` y JSON de baselines parsean correctamente. |
| `git diff --check` | PASS | Sin errores de whitespace. |
| Gitleaks escaneo árbol completo | FAIL | Cuatro alertas heredadas revisadas como un falso positivo documental y tres coincidencias de credenciales ficticias/datos de prueba. No se imprimieron valores ni se añadieron excepciones. Ninguna alerta está en archivos Etapa C. |
| npm audit | 0 vulnerabilidades | Ejecutado contra package-lock actual. |
| pip-audit | 7 registros, 4 advisories únicos para cryptography 46.0.7 | Resultado bloqueante; constraints requieren coordinación para subir a versión corregida. |
| Semgrep CE | 4 ERROR revisados como advisory exacto | Escaneo local ejecutado; evaluator devuelve éxito solo con contexto no cambiado. |
| Gitleaks | 2 patrones en rango PR #3 | Ejecutado en commits del PR; ambos revisados como falsos positivos estrechos. |
| Trivy config | 1 HIGH DS-0002 en Dockerfile frontend del PR #3 | Reproducido; excepción ligada al SHA del archivo y UID no-root de la imagen base. |
| Trivy imagen base | 3 CRITICAL, 75 HIGH, 109 MEDIUM, 49 LOW registros | Escaneo de imagen base nginx solamente; no imagen final de aplicación. |
| Backend pytest/OpenAPI, integración PostgreSQL y frontend build | No ejecutados en esta preparación | Host dispone de Python 3.14 sin dependencias del proyecto, no tiene node_modules; los contenedores de build de aplicación se omitieron por memoria disponible limitada. Deben confirmarse en GitHub Actions. |
| Tests funcionales frontend | Suite no configurada en el repositorio | El pipeline valida TypeScript/build; se requiere que el responsable frontend incorpore framework, script y pruebas antes de considerar este criterio cumplido. |
| Ejecución del workflow en GitHub | BLOCKED para el primer bootstrap | El commit base `main` no contiene todavía los archivos de política confiable. Deben instalarse/aprobarse desde una rama protegida antes de que `prepare_trusted_policy.py` pueda extraerlos. No hubo push/commit ni run real en esta etapa. |

Los hallazgos actuales no se ocultaron: SCA Python bloqueará el gate hasta resolver crypto. `devsecops-gate` debe marcarse como check requerido en Branch protection/Rulesets para que el bloqueo aplique al merge.

La configuración CODEOWNERS y branch protection/required workflow está pendiente de administración GitHub; su presencia en el repositorio no demuestra que se aplique. No usar `pull_request_target` para ejecutar código del PR. La protección contra cambios del workflow requiere además un required workflow desde la rama por defecto protegida, revisión CODEOWNER obligatoria y reglas sin bypass.
