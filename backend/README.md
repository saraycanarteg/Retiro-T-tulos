# Backend — Prototipo API Títulos ESPE

Prototipo local FastAPI. Ejecutar desde la carpeta `backend` con Python 3.12+.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Abrir `http://127.0.0.1:8000/docs` para consultar OpenAPI (o leer [`openapi.json`](openapi.json)). En las operaciones protegidas indicar `X-Demo-User` y `X-Demo-Role`. Roles operativos del prototipo: `estudiante`, `director`, `uar` (UREG, antes UAR), `senescyt`.

## Alcance y límites

La API usa memoria y reinicia sus datos al detenerse. Las cabeceras `X-Demo-*` permiten simular identidades exclusivamente para desarrollo local; no exponer esta aplicación a Internet. El depósito acepta contenido ficticio de texto y conserva solo metadatos y digest, no archivos reales. La verificación criptográfica actual (`demo_verify`) valida integridad y estados de contrato; Stiven la sustituye por firma digital, cadena CA y OCSP/CRL de laboratorio (`infra/pki-lab`). Carlos sustituye `Store` por PostgreSQL con migraciones Alembic, autenticación real y roles de mínimo privilegio.

## Puntos de contrato listos para ramas en paralelo

- **Reloj determinista (`app/clock.py`):** toda verificación de fechas/turnos y marcas de tiempo usa `utc_now()` (configurable vía `DEMO_NOW` en formato ISO-8601 o `set_now(...)` en pruebas).
- **Subsanación de impedimentos (`POST /cases/{case_id}/resubmit`):** saca un expediente de `DETENIDO` y lo devuelve a la etapa correspondiente (`SOLICITADO` o `CURRICULO_APROBADO`) conservando todo el historial.
- **Copia provisional y revocación (`GET /cases/{case_id}/provisional-copy`):** disponible con `Cache-Control: no-store` y marca `NO OFICIAL` únicamente en `EN_LEGALIZACION`; tras recibir la resolución oficial retorna `410 Gone` y el resumen del caso (`GET /cases/{case_id}`) expone `career` e `issued_at`.
- **Criptografía ágil y fail-closed (`CR-08`, `R-29`, `R-30`):**
  - `GET /crypto-profiles`, `POST /crypto-profiles` (rechaza algoritmos obsoletos como `SHA-1`), `POST /crypto-profiles/{profile_id}/activate` (exige aprobación dual con otro usuario `uar` y degrada el perfil anterior a `deprecated`).
  - `POST /cases/{case_id}/documents` valida anti-downgrade de `profile_id` y soporta estados `VERIFICACION_FALLIDA` (hash/certificado revocado) y `VERIFICACION_PENDIENTE_REVOCACION` (OCSP `unknown`/`unavailable` en modo fail-closed), permitiendo recarga autenticada y bloqueando `/confirm`.
  - `GET /cases/{case_id}/documents/{document_id}/verify` demuestra lectura histórica dual sobre perfiles `deprecated`.
- **Segregación nominal opcional (`R-04`):** activar `ENFORCE_DUAL_UAR=1` exige que quien confirma en `/confirm` sea un usuario `uar` distinto al que aprobó `/review/uar`.
- **Bitácora encadenada (`GET /audit/verify`):** verifica la cadena SHA-256 de eventos sin PII (`valid`, `count`, `broken_seq`, `head_hash`).

## Agenda y retiro por familiar

El backend aplica el horario de `07:00` a `16:00` en `America/Guayaquil` y rechaza fines de semana y feriados nacionales 2027 conocidos (Ministerio de Producción 2025–2030). `uar` puede agregar feriados locales o cierres mediante `POST /calendar/closures` con `day`, `site` y `reason`. La reserva también verifica la disponibilidad en el servidor.

El portal debe mostrar los dos mensajes de retiro al estudiante al tomar su turno y no solicita datos del familiar durante la cita. `uar` registra al entregar quién fue el receptor usando `recipient` (`estudiante` o `familiar`) en `POST /cases/{case_id}/deliver`.

Si `recipient` es `familiar`, el estado cambia a `PENDIENTE_CONSTANCIA_ENTREGA`. `uar` carga entonces el comprobante por `POST /cases/{case_id}/delivery-certificate`, registrando hash y metadatos y pasando a `ENTREGADO`.
