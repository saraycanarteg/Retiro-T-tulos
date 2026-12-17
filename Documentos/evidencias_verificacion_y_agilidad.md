# Evidencias de verificación y agilidad criptográfica — Stiven

Fecha de ejecución: **2026-12-16**  
Matriz de referencia: [Matriz de Riesgos de Criptografía Ágil ESPE v1.1](./Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md)

Este documento consolida la evidencia de Stiven para los riesgos R-07, R-08,
R-09, R-29 y R-30, y los controles criptográficos CR-01, CR-02, CR-03, CR-04,
CR-08 y CR-09. Los certificados y las claves del laboratorio son sintéticos:
no representan la PKI de ESPE/SENESCYT ni acreditan interoperabilidad oficial.

## Ejecución reproducible

Desde `backend`, ejecutar:

```text
python -m pytest -q -rs tests/cripto/test_crypto_verifier.py tests/criptografia/test_verificacion.py tests/criptografia/test_integracion_emision.py tests/integracion/test_pg_crypto_storage.py
```

Resultado de esta ejecución: **15 passed, 1 skipped**. La prueba omitida fue
`tests/integracion/test_pg_crypto_storage.py`: requiere `TEST_DATABASE_URL` y
una base PostgreSQL de pruebas dedicada. Por tanto, este resultado acredita las
pruebas unitarias del verificador, no la integración criptográfica con PostgreSQL.

## Trazabilidad de riesgos de Stiven

| Riesgo y controles | Evidencia automatizada y ubicación | Resultado y límite |
|---|---|---|
| **R-07** — CR-01, CR-02, CR-03 | Firma vinculada al expediente, tipo, digest y perfil para detectar alteración y replay cruzado: `test_tampered_content_and_cross_case_replay_fail` en [test_crypto_verifier.py](../backend/tests/cripto/test_crypto_verifier.py). | **Parcial.** Se prueba el vínculo criptográfico y anti-replay en laboratorio. No se ejecutó escaneo TLS ni se probó mTLS/certificado del canal en esta evidencia. |
| **R-08** — CR-02, CR-03, CR-08 | Digest del contenido, firma, CA/ámbito, vigencia y fortaleza de clave: `test_valid_signature_with_fresh_ocsp_across_algorithms` y `test_untrusted_ca_wrong_scope_expired_cert_and_weak_rsa_fail` en [test_crypto_verifier.py](../backend/tests/cripto/test_crypto_verifier.py). La carga demo con hash discordante o estado criptográfico no válido tiene casos separados en [test_verificacion.py](../backend/tests/criptografia/test_verificacion.py) y [test_integracion_emision.py](../backend/tests/criptografia/test_integracion_emision.py). | **Verificado en laboratorio.** Incluye contenido alterado, replay en otro expediente, emisor/ámbito no confiable, certificado vencido y clave RSA débil. No usa certificados oficiales. |
| **R-09** — CR-04, CR-09 | [pki_lab.py](../backend/app/modules/cripto/pki_lab.py) crea CA, firmantes y claves efímeras rotuladas `ESPE LAB - SOLO PRUEBAS`. | **Parcial.** No se guardan claves institucionales en el laboratorio; HSM/KMS, custodia, recuperación y revocación operativa deben probarse con la institución. |
| **R-29** — CR-03, CR-08, CR-09 | `test_revocation_ocsp_crl_and_fail_closed_unknown_or_stale` en [test_crypto_verifier.py](../backend/tests/cripto/test_crypto_verifier.py) cubre OCSP/CRL revocados, OCSP desconocido y respuesta vencida. La integración de carga y bloqueo de confirmación está en [test_pg_crypto_storage.py](../backend/tests/integracion/test_pg_crypto_storage.py). | **Verificado en unidad; integración PostgreSQL pendiente.** Revocado falla; estado desconocido o vencido resulta `PENDIENTE_REVOCACION` (fail-closed). La prueba de extremo a extremo no corrió por falta de `TEST_DATABASE_URL`. |
| **R-30** — CR-08, CR-09 | `test_profile_rejects_obsolete_algorithms_and_enforces_anti_downgrade` en [test_crypto_verifier.py](../backend/tests/cripto/test_crypto_verifier.py) valida algoritmos obsoletos, mínimos de clave, downgrade y lectura histórica. El escenario PostgreSQL de aprobación dual y rotación de perfil está en [test_pg_crypto_storage.py](../backend/tests/integracion/test_pg_crypto_storage.py). | **Parcial.** Validaciones unitarias pasaron; aprobación dual/rotación en PostgreSQL no se ejecutó en esta corrida. El rollback de configuración todavía requiere evidencia específica. |

## Evidencia por control

| Control | Evidencia disponible | Pendiente |
|---|---|---|
| **CR-01 — Canal** | La firma de laboratorio detecta contenido/contexto manipulado. | Escaneo TLS, validación de hostname/cadena y prueba mTLS del entorno desplegado. |
| **CR-02 — Integridad** | Hash del contenido y discrepancia de bytes probados; digest se incluye en el payload firmado. | Probar manifiesto institucional y su canal confiable al integrar SENESCYT. |
| **CR-03 — Autenticidad** | Firma X.509, cadena hasta ancla de prueba, ámbito del emisor, vigencia, uso de clave y revocación verificados con CA sintética. | Interoperabilidad con CA/perfil oficial, OCSP/CRL institucional y política aprobada. |
| **CR-04 — Custodia** | Claves efímeras generadas durante pruebas; el código del laboratorio advierte que son solo de prueba. | Evidencia de HSM/KMS, roles, rotación, recuperación y revocación en producción. |
| **CR-08 — Agilidad** | Perfiles restringen algoritmos, versión/estado y mínimos de claves; pruebas de cambio ECDSA-P256 a RSA-PSS-3072/SHA-384 y anti-downgrade definidas en la integración PostgreSQL. | Ejecutar la suite PostgreSQL y adjuntar salida del cambio, lectura histórica y rollback. |
| **CR-09 — Respuesta** | Revocación confirmada como revocada falla; respuesta desconocida o vencida bloquea la validación en las pruebas unitarias. | Simulacro operativo de compromiso y medición de revocación de certificados/documentos afectados. |

## Tratamientos vinculados

- **T-03:** la especificación de formato, canal, CA, firma, revocación y recarga
  con SENESCYT sigue siendo un acuerdo institucional pendiente.
- **T-07:** esta ejecución no demuestra TLS productivo ni custodia KMS/HSM.
- **T-16:** la decisión fail-closed ante revocación desconocida o vencida está
  probada unitariamente; falta ejecutar el escenario integrado PostgreSQL.
- **T-17:** la validación unitaria de perfiles y anti-downgrade pasó; falta
  ejecutar la aprobación dual, auditoría y rollback integrados.

## Alcance del verificador de demostración

El endpoint demo `/crypto/verify` y el flujo de `MemoryBackend` aceptan estados
de firma/certificado simulados; sus pruebas no constituyen una verificación
criptográfica X.509 real. La evidencia de firma, cadena y revocación real de
laboratorio corresponde a [verifier.py](../backend/app/modules/cripto/verifier.py)
y [test_crypto_verifier.py](../backend/tests/cripto/test_crypto_verifier.py).
No se debe presentar ninguno de estos certificados de laboratorio como título
oficial o certificado institucional.
