# Reproducción local

## Requisitos

Python 3.12, Node 22/npm, Git y Docker Engine. El pipeline usa runners `ubuntu-24.04` de GitHub.

## Backend

```powershell
Set-Location backend
python -m pip install --only-binary :all: --require-hashes -r requirements-lock.txt
python -m pytest -q
python -c "import json; from app.main import app; assert json.load(open('openapi.json', encoding='utf-8')) == app.openapi()"
```

Para la integración, iniciar PostgreSQL 16 y un S3 compatible (SeaweedFS con `infra/seaweedfs/entrypoint.sh`) y definir `TEST_DATABASE_URL`, `DATABASE_MIGRATION_URL`, `ESPE_BACKUP_USE_DOCKER=1` y `TEST_S3_ENDPOINT`, `TEST_S3_ACCESS_KEY`, `TEST_S3_SECRET_KEY`, `TEST_S3_BUCKET`, como en el job `backend-integration`. Después, desde `backend/`: `alembic upgrade head`, `alembic check` y `python -m pytest -q`.

## Frontend

```powershell
Set-Location frontend
npm ci --ignore-scripts
npm run build
npm audit --package-lock-only --audit-level=high
```

## Scripts DevSecOps

```powershell
python -m unittest discover --start-directory scripts/devsecops --pattern "test_*.py" --verbose
```

## Paquete de políticas confiable

Para reproducir lo que hace CI, materializar el paquete desde un commit de `main` fuera del checkout y ejecutar los evaluadores desde ahí:

```powershell
$base = git rev-parse origin/main
$out = Join-Path $env:TEMP "trusted-policy-$base"
# Redirección de cmd: conserva los bytes exactos (en PowerShell 5.1, ">" convierte a UTF-16 y rompe el hash).
cmd /c "git show ${base}:scripts/devsecops/prepare_trusted_policy.py > `"$env:TEMP\prepare_trusted_policy.py`""
python "$env:TEMP\prepare_trusted_policy.py" $base $out
python "$out\evaluate_trivy.py" "$env:TEMP\trivy-sanitized.json" "$out\trivy-reviewed-findings.json" "$env:TEMP\trivy-config.raw.json"
```

No pasar como confiable una política o un evaluador del árbol de trabajo. No guardar reportes sin sanear ni imprimir valores de secretos.

## SCA Python

```powershell
python -m venv "$env:TEMP\pip-audit-venv"
& "$env:TEMP\pip-audit-venv\Scripts\python" -m pip install --only-binary :all: "pip-audit==2.10.1"
& "$env:TEMP\pip-audit-venv\Scripts\pip-audit" --strict --disable-pip --require-hashes --requirement backend/requirements-lock.txt
```

SAST, Gitleaks y Trivy se ejecutan en CI con imágenes fijadas por digest; los comandos exactos están en el workflow.

Un YAML válido no demuestra que el pipeline funcione: la evidencia de ejecución es la ejecución en GitHub Actions del PR correspondiente.
