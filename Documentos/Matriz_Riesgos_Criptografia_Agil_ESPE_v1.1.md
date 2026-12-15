# Matriz de riesgos — Criptografía ágil, resiliente, modular, escalable y segura

**Proyecto:** sistema web ESPE para solicitar, validar, legalizar y retirar el título profesional.
**Versión:** 1.1 · **Fecha:** 15-12-2026 · **Riesgos:** 30

> Matriz preliminar para análisis y diseño. Los controles son propuestas, no una declaración de implementación. Validar responsables, niveles, legislación aplicable, arquitectura y acuerdos con ESPE/SNIESE/SENESCYT. Las referencias MITRE ATT&CK describen técnicas pertinentes, no afirman que ocurrieron incidentes.

## Contexto y criterios

El flujo cubierto es: solicitud/expediente → cumplimiento curricular → revisión UAR → certificado, libro, acta y nómina SNIESE → legalización SENESCYT → verificación UAR → aviso → turno y retiro con verificación de identidad. Antes de legalizar, el estudiante ve una copia claramente marcada **NO OFICIAL — SIN LEGALIZACIÓN SENESCYT**; después de la carga legalizada, el documento se oculta y se muestran únicamente carrera y fecha de emisión.

El nivel inherente y residual usa la matriz impacto × probabilidad inspirada en `ejemploMatrizRiesgo.xlsx`. El residual es una estimación posterior a implantar y comprobar los controles; si no hay evidencia, debe mantenerse el nivel inherente. “Condicional” indica que el mapeo depende de tecnología o arquitectura. “Sin mapeo directo” señala riesgos operativos/de privacidad que ATT&CK no representa bien.

Referencias del proyecto: [diagrama de flujo](diagrama-propuesta-flujo.png), [diagrama de estados](diagrama-propuesta-estados-estudiantes.png) y [ejemplo de matriz](ejemploMatrizRiesgo.xlsx).

## Escala de valoración

| Impacto | Criterio | Probabilidad | Criterio |
|---|---|---|---|
| Muy bajo | Incidente puntual, sin datos sensibles y fácilmente reversible. | Insignificante | Excepcional; no se espera en el periodo. |
| Bajo | Impacto limitado a un caso; reversible y sin invalidar el título. | Poco probable | Raro, aunque posible; hay barreras preventivas. |
| Medio | Afecta varios casos o genera retraso/retrabajo; recuperable. | Probable | Puede ocurrir en el periodo; es plausible. |
| Alto | Compromete grupo de estudiantes, integridad, privacidad o continuidad. | Muy probable | Más probable que no o controles débiles/exposición frecuente. |
| Muy alto | Compromiso amplio o difícil de revertir; confianza/validez o interrupción grave. | Inminente | Ya ocurre o se espera casi con seguridad. |

### Matriz de nivel

| Impacto \ Probabilidad | Insignificante | Poco probable | Probable | Muy probable | Inminente |
|---|---|---|---|---|---|
| Muy bajo | Bajo | Bajo | Bajo | Bajo | Bajo |
| Bajo | Bajo | Bajo | Medio | Medio | Medio |
| Medio | Bajo | Medio | Medio | Alto | Alto |
| Alto | Medio | Medio | Alto | Crítico | Crítico |
| Muy alto | Medio | Alto | Crítico | Crítico | Crítico |

## Registro de riesgos

### R-01 — 1 Solicitud / estado 1

- **Activo:** Cuenta y expediente del estudiante
- **Riesgo / escenario:** Toma de cuenta permite consultar, modificar o iniciar trámites en nombre de otra persona.
- **Causa o debilidad:** Phishing, credenciales reutilizadas, MFA ausente o recuperación débil.
- **Consecuencia:** Exposición de datos, solicitud fraudulenta y pérdida de confianza.
- **Táctica MITRE ATT&CK:** Credential Access
- **Técnica / referencia:** T1110 · Brute Force; T1566 · Phishing
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** TI ESPE / IAM
- **Controles propuestos:** MFA resistente a phishing para personal/acciones sensibles; rate limit y bloqueo progresivo; recuperación robusta; alertas de inicio y cambios; notificar cambios sensibles.
- **Riesgo inherente:** impacto Alto × probabilidad Muy probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Pruebas de autenticación; intentos bloqueados; pruebas de recuperación.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-02 — 1–3 Portal / UAR

- **Activo:** Expediente e historial académico
- **Riesgo / escenario:** Acceso horizontal/vertical indebido a expedientes ajenos por fallo de autorización en portal/API.
- **Causa o debilidad:** Autorización solo en interfaz; controles de rol/objeto incompletos.
- **Consecuencia:** Divulgación o alteración de datos de varios estudiantes; decisión de titulación errónea.
- **Táctica MITRE ATT&CK:** Initial Access
- **Técnica / referencia:** T1190 · Exploit Public-Facing Application; T1213 · Data from Information Repositories (condicional)
- **Tipo de mapeo:** Condicional
- **Responsable sugerido:** TI ESPE / Desarrollo
- **Controles propuestos:** Autorización server-side por objeto y acción; deny-by-default; mínimo privilegio; pruebas rol×expediente en CI; limitar campos API y consultas; alertar acceso masivo.
- **Riesgo inherente:** impacto Muy alto × probabilidad Muy probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Matriz rol×endpoint×expediente; pruebas de autorización y alertas.
- **Riesgo residual estimado:** impacto Alto × probabilidad Poco probable = **Medio**

### R-03 — 2 Cumplimiento curricular

- **Activo:** Resultado y estado del trámite
- **Riesgo / escenario:** Actor no autorizado altera cumplimiento curricular o elimina/añade impedimentos.
- **Causa o debilidad:** Permisos excesivos; doble control ausente; bitácora modificable.
- **Consecuencia:** Emisión indebida o bloqueo injustificado; disputa sobre quién aprobó.
- **Táctica MITRE ATT&CK:** Impact
- **Técnica / referencia:** T1078 · Valid Accounts; T1565.001 · Stored Data Manipulation
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** Dirección de carrera / TI
- **Controles propuestos:** RBAC por carrera/expediente; aprobación segregada; transiciones server-side; auditoría inmutable con actor/fecha/antes-después; alertas retroactivas.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Trazas auditables; pruebas de transición; conciliación de decisiones.
- **Riesgo residual estimado:** impacto Alto × probabilidad Poco probable = **Medio**

### R-04 — 3 Revisión y emisión UAR

- **Activo:** Certificado, libro de grado y acta
- **Riesgo / escenario:** Cuenta comprometida o funcionario crea, sustituye o aprueba documentos sin atribución suficiente.
- **Causa o debilidad:** Cuentas compartidas, privilegios amplios, segregación y registro insuficientes.
- **Consecuencia:** Documento inválido; afecta validez y reputación institucional.
- **Táctica MITRE ATT&CK:** Persistence
- **Técnica / referencia:** T1078 · Valid Accounts; T1098 · Account Manipulation
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** UAR / TI ESPE
- **Controles propuestos:** Cuenta individual y MFA; separar preparación/aprobación; aprobación ligada a identidad; registro append-only; revisión periódica de accesos.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Revisión de roles; evidencia de aprobación y auditoría por documento.
- **Riesgo residual estimado:** impacto Alto × probabilidad Poco probable = **Medio**

### R-05 — 3–5 Nómina CSV / SNIESE

- **Activo:** Archivo y asociación estudiante-título
- **Riesgo / escenario:** CSV manipulado, mal formado o cargado en lote equivocado causa asociación errónea o inyección al procesarlo.
- **Causa o debilidad:** Importación sin esquema estricto, doble validación, control de versión ni conciliación.
- **Consecuencia:** Emisión a persona incorrecta, corrupción o exposición de datos.
- **Táctica MITRE ATT&CK:** Impact
- **Técnica / referencia:** T1565.002 · Transmitted Data Manipulation; T1190 (solo si hay endpoint explotable)
- **Tipo de mapeo:** Condicional
- **Responsable sugerido:** UAR / Integraciones
- **Controles propuestos:** Validar esquema/encoding/columnas/límites; rechazar fórmulas; vista previa y aprobación; firma/hash de lote y manifiesto; idempotencia; reconciliar conteos/IDs; cuarentena y reintento seguro.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Pruebas de archivos inválidos/duplicados; hash y conciliación del lote.
- **Riesgo residual estimado:** impacto Alto × probabilidad Poco probable = **Medio**

### R-06 — 5–6 Legalización SENESCYT

- **Activo:** Título legalizado e integración
- **Riesgo / escenario:** Suplantación de carga o integración comprometida incorpora un título no autorizado.
- **Causa o debilidad:** Canal sin autenticación mutua, credenciales compartidas o validación insuficiente del emisor.
- **Consecuencia:** Falsificación del título profesional y alteración de estado oficial.
- **Táctica MITRE ATT&CK:** Credential Access
- **Técnica / referencia:** T1078 · Valid Accounts; T1552.001 · Credentials In Files
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** SENESCYT / UAR / TI
- **Controles propuestos:** Identidades de servicio separadas; mTLS si lo soportan; credenciales de alcance mínimo/rotación; emisores confiables; firma digital verificable; aprobación de carga; vault de secretos.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Prueba de identidad extremo a extremo; inventario/rotación de secretos; registro del evento.
- **Riesgo residual estimado:** impacto Alto × probabilidad Poco probable = **Medio**

### R-07 — 5–7 Transferencia cifrada

- **Activo:** Copia legalizada y manifiesto
- **Riesgo / escenario:** Intercepción o alteración del archivo/manifest durante transferencia entre SENESCYT y UAR.
- **Causa o debilidad:** Canal inseguro, validación TLS desactivada o endpoint no autenticado.
- **Consecuencia:** Sustitución o exposición de documentos/datos personales.
- **Táctica MITRE ATT&CK:** Credential Access
- **Técnica / referencia:** T1557 · Adversary-in-the-Middle; T1565.002 · Transmitted Data Manipulation
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** Integraciones / TI / SENESCYT
- **Controles propuestos:** TLS 1.3 preferente; TLS 1.2 endurecido como mínimo; validar cadena/hostname/expiración; no desactivar verificación; mTLS viable; firma digital del archivo/manifest y anti-replay.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Escaneo TLS; falla ante certificado inválido; evidencia firma y anti-replay.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-08 — 6–7 Verificación UAR

- **Activo:** Título legalizado e integridad
- **Riesgo / escenario:** Se confía en un hash sin autenticidad, se compara referencia no confiable o no se vincula al documento correcto.
- **Causa o debilidad:** Hash en el mismo canal/almacenamiento; algoritmo obsoleto; canonicalización inconsistente.
- **Consecuencia:** Manipulación no detectada; aviso basado en evidencia falsa.
- **Táctica MITRE ATT&CK:** Impact
- **Técnica / referencia:** T1565.002 · Transmitted Data Manipulation; T1565.001 · Stored Data Manipulation
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** UAR / TI
- **Controles propuestos:** SHA-256/384 del archivo exacto; manifiesto con trámite/versión; validar firma, cadena y revocación; bloquear ante mismatch, formato inválido o emisor desconocido; pedir recarga y auditar.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Pruebas: archivo alterado, firma inválida/expirada/revocada y manifest discordante.
- **Riesgo residual estimado:** impacto Alto × probabilidad Poco probable = **Medio**

### R-09 — 5–8 Custodia de firma

- **Activo:** Clave privada institucional
- **Riesgo / escenario:** Robo/uso indebido de clave permite emitir documentos aparentemente auténticos.
- **Causa o debilidad:** Clave exportable en servidor, secretos en código, administración sin doble control o sin rotación/revocación.
- **Consecuencia:** Compromiso de confianza en títulos firmados; revocación y reemisión.
- **Táctica MITRE ATT&CK:** Credential Access
- **Técnica / referencia:** T1552.004 · Private Keys; T1552.001 · Credentials In Files
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** Seguridad TI / PKI
- **Controles propuestos:** Clave no exportable en HSM/KMS o servicio aprobado; separación por entorno/propósito; acceso just-in-time/doble autorización; rotación, respaldo controlado y plan de revocación; nunca clave en app/CI.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Inventario de claves; pruebas de recuperación/revocación; logs HSM y revisión de privilegios.
- **Riesgo residual estimado:** impacto Muy alto × probabilidad Poco probable = **Alto**

### R-10 — 5 Legalización / estado 5

- **Activo:** Copia digital prelegalizada
- **Riesgo / escenario:** Estudiante presenta como oficial una copia temporal aún sin legalización SENESCYT.
- **Causa o debilidad:** Marca ausente, poco visible, fácilmente recortable o descarga fuera de contexto.
- **Consecuencia:** Uso indebido frente a terceros y confusión de estatus.
- **Táctica MITRE ATT&CK:** Sin mapeo directo
- **Técnica / referencia:** ATT&CK no representa directamente la confusión de estatus del documento.
- **Tipo de mapeo:** Sin mapeo directo
- **Responsable sugerido:** Producto / UAR
- **Controles propuestos:** Marca visible en cada página: NO OFICIAL — SIN LEGALIZACIÓN SENESCYT; fecha/estado; evitar apariencia de firma oficial; retirar copia al iniciar legalización; explicar que no reemplaza el título.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Pruebas de pantalla/impresión; verificar marca en cada página generada.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-11 — 6–8 Visibilidad posterior

- **Activo:** Portal, API, caché y almacenamiento
- **Riesgo / escenario:** Copia digital sigue accesible tras carga legalizada, aunque el flujo exige ocultarla y mostrar solo carrera/fecha.
- **Causa o debilidad:** Caché/CDN, URL persistente, endpoint de descarga o permisos no sincronizados al estado.
- **Consecuencia:** Divulgación de documento y contradicción del proceso.
- **Táctica MITRE ATT&CK:** Collection
- **Técnica / referencia:** T1213 · Data from Information Repositories (condicional)
- **Tipo de mapeo:** Condicional
- **Responsable sugerido:** TI ESPE / Producto
- **Controles propuestos:** Autorización backend por estado actual; invalidar URLs/tokens y cachés al legalizar; no usar URLs públicas permanentes; API solo entrega carrera/fecha; probar enlace antiguo y purga; auditar descargas.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Pruebas end-to-end estado 5→6; URL/API/caché/CDN verificados.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-12 — 4 Aviso de título listo

- **Activo:** Notificaciones y contacto
- **Riesgo / escenario:** Aviso antes de confirmación UAR o con documentos/datos sensibles; destinatario incorrecto.
- **Causa o debilidad:** Evento disparado por carga sin verificar; cola duplicada; destino desactualizado/contenido excesivo.
- **Consecuencia:** Fraude, confusión, divulgación a tercero o desplazamiento innecesario.
- **Táctica MITRE ATT&CK:** Initial Access
- **Técnica / referencia:** T1566 · Phishing (suplantación como riesgo relacionado)
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** UAR / Producto
- **Controles propuestos:** Avisar solo tras hash válido y confirmación UAR; outbox/idempotencia; validar destino; mensaje mínimo sin adjunto; portal autenticado como fuente oficial.
- **Riesgo inherente:** impacto Medio × probabilidad Probable = **Medio**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Prueba que bloquea aviso sin hash/UAR; trazabilidad de evento y destino.
- **Riesgo residual estimado:** impacto Bajo × probabilidad Poco probable = **Bajo**

### R-13 — Toda la plataforma

- **Activo:** Base, documentos, servicios y respaldos
- **Riesgo / escenario:** Ransomware cifra o destruye expedientes, títulos, servicios y respaldos accesibles.
- **Causa o debilidad:** Segmentación, privilegios, respaldo inmutable/offline y recuperación insuficientes.
- **Consecuencia:** Indisponibilidad y pérdida de documentos/evidencia.
- **Táctica MITRE ATT&CK:** Impact
- **Técnica / referencia:** T1486 · Data Encrypted for Impact
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** Operaciones TI / Seguridad
- **Controles propuestos:** MFA y mínimo privilegio; segmentar; EDR/parches; backups cifrados offline/inmutables con credenciales separadas; restauraciones periódicas; continuidad y acceso de escritura limitado.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Restauración probada con RTO/RPO medidos; backup inmutable y alertas EDR.
- **Riesgo residual estimado:** impacto Alto × probabilidad Poco probable = **Medio**

### R-14 — 8–10 Agenda

- **Activo:** Portal, API, agenda y notificaciones
- **Riesgo / escenario:** Agotamiento de recursos impide consultar estados, agendar o reagendar.
- **Causa o debilidad:** Límites insuficientes, automatización abusiva, colas/capacidad elástica ausentes.
- **Consecuencia:** Retraso del trámite y saturación de UAR.
- **Táctica MITRE ATT&CK:** Impact
- **Técnica / referencia:** T1499.003 · Application Exhaustion Flood; T1498 · Network Denial of Service (condicional)
- **Tipo de mapeo:** Condicional
- **Responsable sugerido:** Operaciones TI / Proveedor
- **Controles propuestos:** Rate limit por cuenta/IP/endpoint; mitigación DDoS/WAF; colas con backpressure; cuotas/autoscaling con límites; modo degradado; monitoreo; reagendamiento sin penalizar fallas.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Prueba de carga; alertas/recuperación; simulacro de continuidad.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-15 — 8–10 Turno y retiro físico

- **Activo:** Agenda, cupos, identidad y entrega
- **Riesgo / escenario:** Manipulan cupo/turno o entregan título físico a persona no autorizada.
- **Causa o debilidad:** Agenda sin auditoría; verificación débil de identidad; comprobante reutilizable.
- **Consecuencia:** Pérdida o entrega indebida del título y fraude.
- **Táctica MITRE ATT&CK:** Impact
- **Técnica / referencia:** T1078 · Valid Accounts; T1565.001 · Stored Data Manipulation (agenda)
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** UAR / Seguridad física
- **Controles propuestos:** Calendario/cupos server-side; token de turno de un uso/caducidad; verificar identidad según política; doble control/recibo firmado; reagendamiento trazable.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Prueba de cupos concurrentes, token reutilizado y cotejo/registro de entrega.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-16 — Plataforma / CI-CD

- **Activo:** Código, dependencias, pipeline y despliegues
- **Riesgo / escenario:** Dependencia o pipeline comprometido inserta código malicioso, roba secretos o altera artefactos.
- **Causa o debilidad:** Dependencias sin pin/escaneo; runners privilegiados; artefactos no firmados o secretos de CI expuestos.
- **Consecuencia:** Compromiso de sistema, títulos, datos o persistencia del atacante.
- **Táctica MITRE ATT&CK:** Initial Access
- **Técnica / referencia:** T1195.002 · Compromise Software Supply Chain
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** Desarrollo / DevSecOps
- **Controles propuestos:** SCA/SBOM; fijar dependencias y revisar cambios; runners aislados/efímeros; secretos OIDC/vault de corta duración; firma/proveniencia de artefactos; revisión de código y parcheo.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** SBOM por release; SCA; atestación/firma de build; auditoría del pipeline.
- **Riesgo residual estimado:** impacto Alto × probabilidad Poco probable = **Medio**

### R-17 — Toda la plataforma

- **Activo:** Bitácoras y evidencia del trámite
- **Riesgo / escenario:** Actor borra/altera registros para ocultar accesos/cambios; se dificulta investigar o probar emisión.
- **Causa o debilidad:** Logs locales modificables, cobertura parcial, relojes desincronizados o retención indefinida/insuficiente.
- **Consecuencia:** Repudio y respuesta tardía a fraude/incidente.
- **Táctica MITRE ATT&CK:** Defense Evasion
- **Técnica / referencia:** T1070 · Indicator Removal on Host (mapeo general; detalle depende del SO)
- **Tipo de mapeo:** Condicional
- **Responsable sugerido:** Seguridad TI / Auditoría
- **Controles propuestos:** Logs centralizados append-only/WORM; separar admin de auditoría; NTP; actor/objeto/decisión/correlación; alertas de borrado/pausa; retención conforme política.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Prueba integridad/retención; detección de pérdida de logs; revisión de eventos críticos.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-18 — Integraciones

- **Activo:** Credenciales ESPE, SNIESE, SENESCYT, correo y almacenamiento
- **Riesgo / escenario:** Secretos filtrados permiten acceso no autorizado o uso fuera de propósito.
- **Causa o debilidad:** Credenciales en código/config/logs, reutilización entre ambientes, permisos amplios o sin rotar.
- **Consecuencia:** Acceso masivo, manipulación del trámite y exposición de datos.
- **Táctica MITRE ATT&CK:** Credential Access
- **Técnica / referencia:** T1552.001 · Credentials In Files; T1078 · Valid Accounts
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** TI ESPE / Integraciones
- **Controles propuestos:** Vault; secretos fuera de repos/logs; identidades distintas por servicio/ambiente; alcance mínimo/allowlist; rotación/revocación y detección anómala; revisar scopes de terceros.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Escaneo de secretos; inventario/rotación; pruebas de revocación y scopes.
- **Riesgo residual estimado:** impacto Alto × probabilidad Poco probable = **Medio**

### R-19 — Toda la plataforma

- **Activo:** Datos personales, títulos y respaldos
- **Riesgo / escenario:** Exposición por almacenamiento, respaldo o transferencia sin cifrado adecuado o mala gestión de llaves.
- **Causa o debilidad:** TLS débil; discos/objetos sin cifrar; claves compartidas; dumps reales en test.
- **Consecuencia:** Confidencialidad comprometida y obligaciones de respuesta/notificación.
- **Táctica MITRE ATT&CK:** Collection / Exfiltration
- **Técnica / referencia:** T1213 · Data from Information Repositories; T1041 · Exfiltration Over C2 Channel (condicional)
- **Tipo de mapeo:** Condicional
- **Responsable sugerido:** Seguridad TI / Datos
- **Controles propuestos:** TLS 1.3 preferido, TLS 1.2 endurecido mínimo; AES-256-GCM/KMS para DB, objetos/backups; rotación y segregación de llaves; minimización; datos sintéticos; egress restringido/alertas.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Escaneo TLS; configuración KMS; restore cifrado; revisión de datos de prueba y egress.
- **Riesgo residual estimado:** impacto Alto × probabilidad Poco probable = **Medio**

### R-20 — Estados 1–10

- **Activo:** Máquina de estados y eventos
- **Riesgo / escenario:** Saltarse pasos, repetir eventos o ejecutar transiciones fuera de orden; aviso antes de hash/UAR o agenda prematura.
- **Causa o debilidad:** Lógica distribuida, carreras, reintentos no idempotentes o validación solo cliente.
- **Consecuencia:** Trámite inconsistente, aviso prematuro, emisión o entrega no autorizada/duplicada.
- **Táctica MITRE ATT&CK:** Impact
- **Técnica / referencia:** T1565.001 · Stored Data Manipulation; T1078 (si abusan de cuenta válida)
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** Producto / Desarrollo / UAR
- **Controles propuestos:** Máquina de estados server-side; transiciones permitidas; transacción/lock; idempotency keys; autorización por transición; eventos correlacionados; probar rutas inválidas/concurrencia; bloqueo ante hash inválido.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Pruebas transiciones/concurrencia; auditoría antes/después; alerta de secuencia imposible.
- **Riesgo residual estimado:** impacto Alto × probabilidad Poco probable = **Medio**

### R-21 — 1–10 Sesiones autenticadas

- **Activo:** Cookies, tokens y sesión web
- **Riesgo / escenario:** Robo o reutilización de una sesión activa permite actuar con la identidad del estudiante o funcionario sin volver a autenticar.
- **Causa o debilidad:** Tokens persistentes, robo desde navegador/dispositivo, cookies sin atributos seguros o sesión no revocada al cerrar/cambiar privilegios.
- **Consecuencia:** Consulta o cambio no autorizado, aprobación fraudulenta y exposición de datos.
- **Táctica MITRE ATT&CK:** Credential Access
- **Técnica / referencia:** T1539 · Steal Web Session Cookie
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** TI ESPE / IAM
- **Controles propuestos:** Cookies Secure, HttpOnly y SameSite apropiado; tokens fuera de localStorage cuando sea viable; expiración por inactividad y duración máxima; rotar ID tras login/cambio de privilegio; revocación en logout/cambio de credencial; CSP y alertas de sesiones anómalas.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Pruebas de robo/reutilización simuladas en entorno de prueba, expiración, rotación y revocación de sesión.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-22 — 1–10 Portal web

- **Activo:** Navegador del estudiante y personal UAR
- **Riesgo / escenario:** Contenido no confiable interpretado por el portal ejecuta acciones o código en la sesión de otro usuario (XSS/CSRF).
- **Causa o debilidad:** Codificación de salida/contexto insuficiente, política CSP ausente, endpoints de cambio sin token anti-CSRF o validación de origen.
- **Consecuencia:** Robo de sesión, cambios no autorizados o exposición de datos en el navegador de una víctima.
- **Táctica MITRE ATT&CK:** Initial Access / Execution
- **Técnica / referencia:** T1189 · Drive-by Compromise (relacionado, no específico de XSS); T1059.007 · JavaScript (condicional)
- **Tipo de mapeo:** Indirecto / condicional
- **Responsable sugerido:** Desarrollo / AppSec
- **Controles propuestos:** Codificar salida por contexto y sanitizar HTML permitido; CSP estricta; cookies SameSite; token anti-CSRF y validación Origin/Referer en operaciones con estado; evitar HTML dinámico; pruebas SAST/DAST y de regresión.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Pruebas de seguridad de formularios/campos, CSP activa, y verificación de que acciones no se ejecutan desde origen externo.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-23 — 1–8 Consulta de estado

- **Activo:** Endpoints de consulta, búsqueda y API
- **Riesgo / escenario:** Automatización enumera solicitudes o extrae en volumen estados/datos que deberían estar disponibles solo al titular autenticado.
- **Causa o debilidad:** Identificadores predecibles, diferencias de respuesta que revelan existencia, cuotas ausentes o endpoints de consulta demasiado amplios.
- **Consecuencia:** Exposición agregada de información académica y privacidad de estudiantes.
- **Táctica MITRE ATT&CK:** Collection
- **Técnica / referencia:** T1119 · Automated Collection; T1213 · Data from Information Repositories
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** TI ESPE / Producto
- **Controles propuestos:** Autenticación para información por expediente; respuestas uniformes ante no autorizado/no existente; IDs opacos no considerados control de acceso; cuotas por cuenta/IP, rate limit y detección de patrones de enumeración; minimizar campos.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Prueba de enumeración con cuenta autorizada de prueba; límites, alertas y revisión de campos API.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-24 — Transversal: monitoreo y soporte

- **Activo:** Logs, APM, trazas y sistema de tickets
- **Riesgo / escenario:** Documentos, tokens, identificadores o datos personales quedan expuestos en logs, trazas, reportes de error o tickets de soporte.
- **Causa o debilidad:** Registro de payloads completos, redacción insuficiente, acceso amplio y retención indefinida en servicios de terceros.
- **Consecuencia:** Divulgación secundaria de datos y credenciales fuera del expediente con controles más débiles.
- **Táctica MITRE ATT&CK:** Collection
- **Técnica / referencia:** T1005 · Data from Local System; T1213 · Data from Information Repositories (si logs centralizados)
- **Tipo de mapeo:** Condicional
- **Responsable sugerido:** Operaciones TI / Privacidad
- **Controles propuestos:** Lista de campos permitidos para logging; enmascarar identificadores y excluir documentos/tokens/secretos; acceso por rol; cifrado; retención limitada; revisar integraciones APM/tickets y usar datos sintéticos en diagnóstico.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Muestreo automatizado de logs/APM/tickets; evidencia de redacción, permisos y borrado según plazo.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-25 — Transversal: nube y almacenamiento

- **Activo:** Buckets/objetos, exportaciones y respaldos
- **Riesgo / escenario:** Un recurso de almacenamiento mal configurado permite lectura pública o acceso entre ambientes a documentos/títulos y respaldos.
- **Causa o debilidad:** Política pública accidental, ACL heredada, URL compartida sin expiración o configuración no revisada en despliegues.
- **Consecuencia:** Exposición masiva de datos personales, documentos académicos y evidencia de integridad.
- **Táctica MITRE ATT&CK:** Collection
- **Técnica / referencia:** T1530 · Data from Cloud Storage Object (si se usa almacenamiento en nube)
- **Tipo de mapeo:** Condicional
- **Responsable sugerido:** Operaciones TI / Cloud
- **Controles propuestos:** Bloquear acceso público por defecto; policies de mínimo privilegio; URLs firmadas cortas y restringidas si son necesarias; cifrado KMS; escaneo continuo de postura; separar ambientes; alertar cambios de ACL/policies.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Escaneo de configuración; prueba anónima negativa; alertas de policy/ACL y revisión de permisos por ambiente.
- **Riesgo residual estimado:** impacto Alto × probabilidad Poco probable = **Medio**

### R-26 — Transversal: ciclo de vida de datos

- **Activo:** Copias, exports, staging y dispositivos de soporte
- **Riesgo / escenario:** Expedientes y títulos se conservan más tiempo del aprobado o quedan copias huérfanas en exportaciones, staging, cachés y dispositivos.
- **Causa o debilidad:** Plazos de retención no definidos, backups sin expiración, falta de inventario de réplicas o borrado no propagado.
- **Consecuencia:** Aumenta el impacto de una filtración y se incumplen finalidad/minimización o reglas institucionales de conservación.
- **Táctica MITRE ATT&CK:** Sin mapeo directo
- **Técnica / referencia:** ATT&CK no modela directamente la retención excesiva o eliminación reglamentaria.
- **Tipo de mapeo:** Sin mapeo directo
- **Responsable sugerido:** Dueño del dato / Privacidad / Operaciones
- **Controles propuestos:** Aprobar calendario de retención por categoría; inventariar réplicas/exports; purga segura y verificable; suspender borrado ante retención legal documentada; eliminar datos reales de staging; registrar ejecución sin guardar contenido.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Inventario y política aprobada; reportes de expiración/purga; muestreo de staging y copias.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-27 — 3–7 Integraciones institucionales

- **Activo:** Servicios ESPE, SNIESE y SENESCYT
- **Riesgo / escenario:** Caída, cambio de esquema o latencia de un servicio externo deja el trámite en estado ambiguo, duplica solicitudes o impide legalización/verificación.
- **Causa o debilidad:** Dependencia síncrona sin SLA/contrato versionado, timeouts/reintentos inadecuados o ausencia de conciliación y modo de contingencia.
- **Consecuencia:** Demoras, reproceso, pérdida de correspondencia entre nómina y título o notificaciones incorrectas.
- **Táctica MITRE ATT&CK:** Impact
- **Técnica / referencia:** Sin técnica ATT&CK directa para cambio de esquema/falla operacional; T1498 solo si indisponibilidad provocada por ataque.
- **Tipo de mapeo:** Sin mapeo directo / condicional
- **Responsable sugerido:** Dueño de integración / UAR / Operaciones
- **Controles propuestos:** Contratos y esquemas versionados; timeout/backoff con jitter y circuit breaker; cola durable con idempotencia; estados pendientes explícitos; conciliación tras recuperación; SLA/escalamiento y procedimiento manual controlado.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Pruebas de contrato/caos; métricas de cola y reconciliación; ejercicio de contingencia y recuperación.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-28 — 5–7 Callbacks y trabajos de integración

- **Activo:** Webhooks, respuestas y cola de eventos
- **Riesgo / escenario:** Reenvío o repetición de callback/evento antiguo provoca doble registro, asociación equivocada o transición repetida del trámite.
- **Causa o debilidad:** Sin firma verificable del emisor, nonce/ventana temporal, clave idempotente o control de versión del evento.
- **Consecuencia:** Estado contradictorio, duplicación de legalización o emisión/aviso basado en un evento obsoleto.
- **Táctica MITRE ATT&CK:** Impact
- **Técnica / referencia:** T1565.002 · Transmitted Data Manipulation (relacionado; ATT&CK no define replay como control específico)
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** Integraciones / Desarrollo
- **Controles propuestos:** Autenticar origen; verificar firma HMAC/firma digital según contrato y secreto protegido; timestamp + nonce/ID único con ventana anti-replay; idempotencia persistente; validar versión y correlación con solicitud; registrar duplicados sin reprocesar.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Pruebas de replay, duplicados, orden tardío y firma inválida; evidencia de eventos descartados y conciliación.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-29 — 6–7 Verificación de firma

- **Activo:** Servicio OCSP/CRL y estado de certificado
- **Riesgo / escenario:** Indisponibilidad o respuesta ambigua del servicio de revocación lleva a aceptar un título firmado por certificado revocado o a bloquear indefinidamente títulos legítimos.
- **Causa o debilidad:** Validación fail-open, uso de respuesta vencida o tratamiento de “estado desconocido” como válido; sin estrategia de disponibilidad.
- **Consecuencia:** Título fraudulento aceptado o interrupción injustificada de avisos y retiro.
- **Táctica MITRE ATT&CK:** Impact
- **Técnica / referencia:** T1489 · Service Stop (solo si un adversario interrumpe deliberadamente el servicio); de otro modo sin mapeo directo
- **Tipo de mapeo:** Condicional
- **Responsable sugerido:** PKI / UAR / Operaciones
- **Controles propuestos:** Definir política fail-closed para no declarar válido mientras la revocación no pueda confirmarse; estado pendiente y reintento; usar OCSP stapling/CRL firmada solo dentro de frescura aprobada; alertas, timeout y canal alternativo acordado con CA.
- **Riesgo inherente:** impacto Alto × probabilidad Probable = **Alto**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Simulacro OCSP/CRL indisponible, revocado, desconocido y dato vencido; demostrar que no se emite aviso prematuro.
- **Riesgo residual estimado:** impacto Medio × probabilidad Poco probable = **Medio**

### R-30 — Transversal: administración de configuración

- **Activo:** Reglas de flujo, emisores confiables, TLS, destinatarios y campos visibles
- **Riesgo / escenario:** Cambio accidental o malicioso de configuración altera reglas criptográficas, destinatarios, transiciones, visibilidad o endpoints institucionales.
- **Causa o debilidad:** Consola administrativa sin segregación, cambios directos no revisados, configuración no versionada o ausencia de alerta/rollback.
- **Consecuencia:** Aceptación de firma débil/emisor falso, aviso errado, exposición de documentos o bloqueo masivo del trámite.
- **Táctica MITRE ATT&CK:** Persistence / Impact
- **Técnica / referencia:** T1098 · Account Manipulation; T1565.001 · Stored Data Manipulation
- **Tipo de mapeo:** Plausible
- **Responsable sugerido:** Seguridad TI / Dueño de servicio / UAR
- **Controles propuestos:** Configuración como código/versionada; cambios con aprobación dual; roles separados; allowlist y validación al desplegar; bitácora inmutable; alerta de cambios críticos; credenciales break-glass limitadas y rollback probado.
- **Riesgo inherente:** impacto Muy alto × probabilidad Probable = **Crítico**
- **Tratamiento:** Reducir
- **Evidencia / indicador:** Prueba de cambio no aprobado; historial firmado/versionado; revisión de cambios y ejercicio de rollback.
- **Riesgo residual estimado:** impacto Muy alto × probabilidad Poco probable = **Alto**

## Controles criptográficos y de identidad

### CR-01 — Canales portal e integraciones

- **Control:** Cifrar tráfico externo e interno sensible; validar certificados/hostname; deshabilitar protocolos débiles y downgrade.
- **Algoritmo/parámetro:** TLS 1.3 preferido; TLS 1.2 mínimo endurecido con AEAD AES-GCM o ChaCha20-Poly1305.
- **Claves/confianza/ciclo de vida:** Certificados gestionados y renovados; alertar expiración; mTLS entre servicios/instituciones si lo soportan.
- **Etapas:** 1–10, sobre todo 5–7
- **Propiedad:** Confidencialidad y autenticación
- **Prueba/evidencia:** Escaneo TLS; conexión falla ante certificado inválido/expirado; prueba mTLS.
- **Prioridad:** Alta

### CR-02 — Integridad del título

- **Control:** Hash del archivo exacto y manifest con trámite, versión, emisor y fecha; especificar bytes/canonicalización.
- **Algoritmo/parámetro:** SHA-256 o SHA-384; no MD5 ni SHA-1.
- **Claves/confianza/ciclo de vida:** Hash no cifra ni autentica; referencia debe estar firmada o venir de canal autenticado.
- **Etapas:** 5–7
- **Propiedad:** Integridad
- **Prueba/evidencia:** Archivo alterado, hash inválido o manifest discordante bloquea aviso y genera alerta.
- **Prioridad:** Crítica

### CR-03 — Autenticidad de título y emisor

- **Control:** Verificar firma digital y cadena de confianza autorizada; comprobar uso, vigencia y revocación.
- **Algoritmo/parámetro:** Perfil exigido por PKI institucional; ECDSA P-256 o RSA-PSS ≥3072 bits solo si autoridad lo admite.
- **Claves/confianza/ciclo de vida:** Acordar con ESPE/SENESCYT CA, perfil, OCSP/CRL, renovación y sello de tiempo; no inventar CA para títulos oficiales.
- **Etapas:** 5–7
- **Propiedad:** Autenticidad / integridad
- **Prueba/evidencia:** Probar firma alterada, CA desconocida, certificado vencido/revocado y uso no permitido.
- **Prioridad:** Crítica

### CR-04 — Clave privada de firma

- **Control:** Usar HSM/KMS o servicio aprobado con clave no exportable; separar firma y administración.
- **Algoritmo/parámetro:** Parámetros definidos por PKI aprobada.
- **Claves/confianza/ciclo de vida:** Mínimo privilegio, acceso just-in-time/doble aprobación, rotación, respaldo controlado y plan de revocación; nunca clave en código/CI.
- **Etapas:** 5–7
- **Propiedad:** Custodia / no repudio
- **Prueba/evidencia:** Evidencia HSM/KMS, política de acceso, log de uso, recuperación y revocación.
- **Prioridad:** Crítica

### CR-05 — Datos/documentos/respaldos

- **Control:** Cifrar base, objetos, backups y exportaciones; segregar llaves por entorno; minimizar datos en logs y pruebas.
- **Algoritmo/parámetro:** AES-256-GCM para cifrado autenticado en reposo cuando aplique; KMS gestionado.
- **Claves/confianza/ciclo de vida:** Separación datos/llaves, rotación y restauración probada. Cifrado de disco no reemplaza autorización.
- **Etapas:** 1–10
- **Propiedad:** Confidencialidad / resiliencia
- **Prueba/evidencia:** Revisar KMS/almacenamiento; restaurar backup cifrado; buscar datos reales en test/logs.
- **Prioridad:** Alta

### CR-06 — Contraseñas

- **Control:** No cifrar de forma reversible; guardar verificadores con sal única y coste configurable; limitar intentos y ofrecer MFA.
- **Algoritmo/parámetro:** Argon2id recomendado; alternativa compatible scrypt/bcrypt.
- **Claves/confianza/ciclo de vida:** Sal aleatoria por contraseña; pepper opcional en vault; nunca plaintext ni SHA-256 directo.
- **Etapas:** 1–3
- **Propiedad:** Autenticación
- **Prueba/evidencia:** Revisar configuración, rehash, rate limit, MFA y ausencia de exposición de secretos.
- **Prioridad:** Alta

### CR-07 — Enlaces, códigos y turnos

- **Control:** Tokens de alta entropía, alcance mínimo, un solo uso si aplica, caducidad y revocación; no usar IDs secuenciales como secreto.
- **Algoritmo/parámetro:** CSPRNG; al menos 128 bits de entropía para bearer tokens.
- **Claves/confianza/ciclo de vida:** Guardar hash del token si es viable; excluir tokens de logs, URL de analítica y referer.
- **Etapas:** 4–10
- **Propiedad:** Autenticación / anti-replay
- **Prueba/evidencia:** Pruebas expiración, reutilización, revocación, fuerza bruta y fuga en logs.
- **Prioridad:** Alta

### CR-08 — Agilidad criptográfica

- **Control:** Perfiles y configuración versionados para cambiar algoritmos/certificados sin reescribir flujo ni aceptar opciones débiles.
- **Algoritmo/parámetro:** Allowlist; esquema/manifiesto versionado; sin downgrade.
- **Claves/confianza/ciclo de vida:** Inventario y revisión periódica; migración/dual-read controlada con fecha de retiro; interoperar con autoridad oficial.
- **Etapas:** Toda
- **Propiedad:** Mantenibilidad
- **Prueba/evidencia:** Prueba migración en staging; rechazar algoritmos no permitidos; rollback documentado.
- **Prioridad:** Media

### CR-09 — Rotación y respuesta

- **Control:** Procedimiento ante compromiso, expiración o indisponibilidad de clave/CA; detener aviso, revocar, reevaluar y comunicar.
- **Algoritmo/parámetro:** Política aprobada de PKI/CA.
- **Claves/confianza/ciclo de vida:** Dueño asignado; custodia separada; secretos en vault; ejercicio de revocación; llaves de test no productivas.
- **Etapas:** 5–8
- **Propiedad:** Resiliencia / confianza
- **Prueba/evidencia:** Simulacro de compromiso; medir revocación y listar títulos afectados.
- **Prioridad:** Alta

## Plan de tratamiento

### T-01 — Definir modelo de amenazas, inventario de datos/activos, flujos de confianza y clasificación de documentos.

- **Riesgos:** R-01 a R-30
- **Responsable sugerido:** Arquitectura / Seguridad / UAR
- **Horizonte:** Antes del diseño
- **Evidencia / aceptación:** Diagrama de confianza aprobado; propietarios y límites identificados.
- **Bloquea producción si:** Se desconoce dónde se guardan/transfieren documentos o quién autoriza cada estado.

### T-02 — Especificar identidad, roles y autorización por expediente, acción y transición; incluir revisión de accesos y MFA.

- **Riesgos:** R-01 a R-04, R-15, R-18, R-20
- **Responsable sugerido:** IAM / TI ESPE / UAR
- **Horizonte:** Antes del piloto
- **Evidencia / aceptación:** Matriz rol×acción; pruebas negativas; MFA y baja de cuentas verificadas.
- **Bloquea producción si:** Hay cuentas compartidas o acciones críticas sin atribución/MFA.

### T-03 — Acordar formato, cadena de confianza, firma, hash/manifest, revocación, canal y protocolo de carga/recarga con SENESCYT.

- **Riesgos:** R-05 a R-09, R-19
- **Responsable sugerido:** UAR / SENESCYT / PKI
- **Horizonte:** Antes de integrar
- **Evidencia / aceptación:** Especificación interoperable y pruebas positivas/negativas con emisor confiable.
- **Bloquea producción si:** Se acepta el título por hash sin validar emisor/firma o hay clave sin custodia.

### T-04 — Implementar seguridad API y pruebas SAST/DAST/SCA/pentest con foco en acceso entre expedientes.

- **Riesgos:** R-02, R-05, R-11, R-16, R-18
- **Responsable sugerido:** Desarrollo / AppSec
- **Horizonte:** CI antes de producción
- **Evidencia / aceptación:** Resultados por versión; sin hallazgos críticos abiertos; pruebas de autorización aprobadas.
- **Bloquea producción si:** Acceso no autorizado a expedientes o hallazgos críticos sin mitigación.

### T-05 — Probar máquina de estados, bloqueo de aviso, concurrencia, reintentos y recarga por hash fallido.

- **Riesgos:** R-03, R-05, R-08, R-12, R-20
- **Responsable sugerido:** Producto / QA / UAR
- **Horizonte:** Antes del piloto
- **Evidencia / aceptación:** Pruebas de rutas 1–10; aviso imposible antes de hash válido y confirmación UAR.
- **Bloquea producción si:** Hash inválido o falta de confirmación genera aviso/turno.

### T-06 — Aplicar watermark no oficial, retirar/inutilizar copia al legalizar y reducir datos visibles a carrera/fecha.

- **Riesgos:** R-10, R-11, R-12
- **Responsable sugerido:** Producto / UAR / Privacidad
- **Horizonte:** Antes del piloto
- **Evidencia / aceptación:** Pruebas UI, API, caché/CDN, enlace antiguo, móvil e impresión.
- **Bloquea producción si:** Copia accesible o presentada como oficial desde estado 6.

### T-07 — Aplicar cifrado en tránsito/reposo, vault/KMS, rotación y hardening TLS.

- **Riesgos:** R-06 a R-09, R-13, R-18, R-19
- **Responsable sugerido:** Seguridad TI / Operaciones
- **Horizonte:** Antes de producción
- **Evidencia / aceptación:** Informe TLS; inventario de llaves; KMS; recuperación/revocación probadas.
- **Bloquea producción si:** Secretos en repos/logs, clave exportable no aprobada o TLS no validado.

### T-08 — Operar auditoría inmutable, alertas, respuesta, backups aislados y restauración/continuidad probadas.

- **Riesgos:** R-03, R-06, R-13, R-14, R-17, R-18
- **Responsable sugerido:** Seguridad TI / Operaciones / Auditoría
- **Horizonte:** Antes y durante producción
- **Evidencia / aceptación:** Alertas probadas, restauración con RTO/RPO, runbooks y revisión de logs.
- **Bloquea producción si:** No se reconstruyen cambios o no se restauran servicio/documentos.

### T-09 — Probar calendario, feriados, cupos, identidad presencial y reagendamiento por rechazo UAR o falla.

- **Riesgos:** R-14, R-15, R-20
- **Responsable sugerido:** UAR / Operaciones
- **Horizonte:** Antes del piloto
- **Evidencia / aceptación:** Pruebas de concurrencia, token reutilizado, feriados/cupos y reagendamiento.
- **Bloquea producción si:** Entrega sin cotejo de identidad o calendario/cupos manipulables.

### T-10 — Aprobar revisión legal/privacidad: base/finalidad, minimización, plazos, derechos, comunicación entre entidades e incidentes.

- **Riesgos:** R-02, R-10 a R-12, R-19
- **Responsable sugerido:** Delegado / Asesoría jurídica / dueño
- **Horizonte:** Antes del piloto
- **Evidencia / aceptación:** Aprobación institucional y avisos de privacidad por etapa.
- **Bloquea producción si:** No hay responsables, base, retención ni mecanismo de corrección.

### T-11 — Endurecer gestión de sesión, navegador y defensa ante XSS/CSRF.

- **Riesgos:** R-21, R-22
- **Responsable sugerido:** Desarrollo / IAM / AppSec
- **Horizonte:** Antes del piloto
- **Evidencia / aceptación:** Pruebas de expiración, revocación, CSP, CSRF y acciones desde origen externo.
- **Bloquea producción si:** Sesiones no se invalidan o acciones sensibles aceptan solicitudes de origen no confiable.

### T-12 — Limitar consultas y revisar exposición en endpoints de estado, logs, APM y tickets.

- **Riesgos:** R-23, R-24
- **Responsable sugerido:** TI ESPE / Privacidad / Operaciones
- **Horizonte:** Antes del piloto y continuo
- **Evidencia / aceptación:** Pruebas anti-enumeración; muestreo de logs; retención/permisos verificados.
- **Bloquea producción si:** Se puede extraer información masiva o aparecen tokens/documentos en telemetría.

### T-13 — Asegurar almacenamiento y aplicar política de retención/borrado a datos y copias.

- **Riesgos:** R-25, R-26, R-19
- **Responsable sugerido:** Cloud / Operaciones / Dueño del dato
- **Horizonte:** Antes de producción
- **Evidencia / aceptación:** Escaneo sin recursos públicos; inventario y purga de copias; política aprobada.
- **Bloquea producción si:** Objetos/backups son públicos o no existe inventario y plazo de conservación aprobado.

### T-14 — Versionar contratos de integración, implementar tolerancia a fallos y reconciliación tras recuperación.

- **Riesgos:** R-27
- **Responsable sugerido:** Dueño integración / Operaciones / UAR
- **Horizonte:** Antes del piloto
- **Evidencia / aceptación:** Pruebas de contrato y caída; cola conciliada; estados pendientes y procedimiento operativo documentados.
- **Bloquea producción si:** Una caída/cambio externo puede generar estado ambiguo o emitir aviso incorrecto.

### T-15 — Autenticar y proteger callbacks contra replay, duplicación y eventos desordenados.

- **Riesgos:** R-28, R-20
- **Responsable sugerido:** Integraciones / Desarrollo
- **Horizonte:** Antes de integración
- **Evidencia / aceptación:** Pruebas de replay, duplicado, orden tardío y firma inválida.
- **Bloquea producción si:** Un evento repetido puede legalizar, emitir o notificar dos veces.

### T-16 — Definir disponibilidad/verificación de revocación y comportamiento seguro ante estado desconocido.

- **Riesgos:** R-29, R-08, R-09
- **Responsable sugerido:** PKI / UAR / Operaciones
- **Horizonte:** Antes de producción
- **Evidencia / aceptación:** Simulacro de CA no disponible, certificado revocado y respuesta vencida; aviso permanece bloqueado.
- **Bloquea producción si:** El sistema acepta un certificado sin estado confiable de revocación.

### T-17 — Gobernar configuración crítica con aprobación dual, versionado, auditoría y rollback.

- **Riesgos:** R-30, R-03, R-08, R-12, R-20
- **Responsable sugerido:** Seguridad TI / Dueño servicio / UAR
- **Horizonte:** Antes de producción y continuo
- **Evidencia / aceptación:** Prueba de cambio no autorizado, alertas y rollback; revisión periódica de configuración efectiva.
- **Bloquea producción si:** Cambios críticos se aplican sin identidad, aprobación ni recuperación.

## Trazabilidad del flujo y MITRE ATT&CK

### 1 Solicitud y currículo — estados 1–2

- **Actor/sistema:** Estudiante / plataforma / director
- **Dato/decisión sensible:** Identidad, expediente, cumple/no cumple
- **Control/barrera:** Autenticación; autorización por carrera/expediente; validación servidor; registrar motivo/decisión.
- **Riesgos:** R-01,02,03,18,20
- **MITRE ATT&CK:** T1110, T1566, T1190, T1078, T1565.001
- **Comportamiento seguro esperado:** No exponer/modificar expedientes ajenos; atribuir acciones y permitir revisión.

### 2 Revisión y emisión UAR — estados 3–4

- **Actor/sistema:** UAR
- **Dato/decisión sensible:** Documentos, certificado, libro, acta firmada
- **Control/barrera:** RBAC, segregación, validación de archivos/firma, bitácora append-only.
- **Riesgos:** R-02,04,05,17,20
- **MITRE ATT&CK:** T1190, T1078, T1098, T1565.001/.002, T1070
- **Comportamiento seguro esperado:** Solo UAR autorizada actúa; cambios y aprobaciones trazables.

### 2 Nómina SNIESE — estados 5

- **Actor/sistema:** UAR / integración
- **Dato/decisión sensible:** CSV y correspondencia título-estudiante
- **Control/barrera:** Esquema estricto, hash/firma de lote, doble aprobación, idempotencia y conciliación.
- **Riesgos:** R-05,06,18,20
- **MITRE ATT&CK:** T1565.002, T1190, T1552.001, T1078
- **Comportamiento seguro esperado:** Enviar solo lotes validados; rechazar entradas inesperadas/duplicadas.

### 3 Legalización SENESCYT — estados 5–6

- **Actor/sistema:** SENESCYT
- **Dato/decisión sensible:** Título firmado/sellado y manifest
- **Control/barrera:** Canal autenticado+cifrado, identidad de emisor, firma/PKI y custodia de clave.
- **Riesgos:** R-06,07,09,10,19
- **MITRE ATT&CK:** T1078, T1552.001/.004, T1557, T1565.002, T1213
- **Comportamiento seguro esperado:** Copia prelegalizada no oficial; aceptar título legalizado solo de emisor confiable.

### 3 Visibilidad estudiante — estados 5–6

- **Actor/sistema:** Portal estudiante
- **Dato/decisión sensible:** Copia no oficial; luego solo carrera/fecha
- **Control/barrera:** Marca por página; backend por estado; invalidar enlaces/caché; minimizar payload.
- **Riesgos:** R-10,11,12,19
- **MITRE ATT&CK:** T1213 (condicional); T1566 relacionado
- **Comportamiento seguro esperado:** Desde estado 6 no servir copia; mostrar solo datos permitidos.

### 4 Verificación — estados 7

- **Actor/sistema:** UAR / verificador
- **Dato/decisión sensible:** Hash, firma, certificado, emisor, revocación
- **Control/barrera:** SHA-256/384 + validar firma/cadena/revocación; fallo bloquea aviso y exige recarga.
- **Riesgos:** R-07,08,09,12
- **MITRE ATT&CK:** T1557, T1565.001/.002, T1552.004
- **Comportamiento seguro esperado:** Hash no es firma; no avanzar ni notificar con discrepancia.

### 4 Aviso — estados 8

- **Actor/sistema:** UAR / plataforma
- **Dato/decisión sensible:** Confirmación UAR y contacto
- **Control/barrera:** Avisar tras hash válido y confirmación explícita; idempotencia; mensaje mínimo.
- **Riesgos:** R-12,18,20
- **MITRE ATT&CK:** T1566 relacionado; T1078
- **Comportamiento seguro esperado:** No enviar título ni datos sensibles por SMS/correo; portal como fuente oficial.

### 5 Turno y retiro — estados 8–10

- **Actor/sistema:** Estudiante / plataforma / UAR
- **Dato/decisión sensible:** Sede, fecha, cupo, token, identidad, recibo
- **Control/barrera:** Calendario/cupos server-side; token con caducidad; cotejo identidad; recibo; reagendar trazable.
- **Riesgos:** R-14,15,20
- **MITRE ATT&CK:** T1499.003, T1498 condicional, T1078, T1565.001
- **Comportamiento seguro esperado:** Entregar solo con turno UAR confirmado e identidad verificada; registrar reagendamiento.

### Transversal — estados 1–10

- **Actor/sistema:** Desarrollo / TI / terceros
- **Dato/decisión sensible:** Código, llaves, datos, backups y logs
- **Control/barrera:** SCA/SBOM, CI aislado, vault, cifrado, backups inmutables, logs protegidos y respuesta.
- **Riesgos:** R-13,16,17,18,19
- **MITRE ATT&CK:** T1195.002, T1486, T1552.001/.004, T1070
- **Comportamiento seguro esperado:** Detectar/contener compromiso, recuperar y reconstruir eventos del trámite.

### Portal y sesiones — estados 1–10

- **Actor/sistema:** Estudiante / personal
- **Dato/decisión sensible:** Sesiones, formularios y consultas
- **Control/barrera:** Cookie segura; expiración/revocación; CSP/anti-CSRF; rate limit; respuesta mínima; proteger logs.
- **Riesgos:** R-21, R-22, R-23, R-24
- **MITRE ATT&CK:** T1539, T1189/T1059.007 (indirecto/condicional), T1119, T1213, T1005 (condicional)
- **Comportamiento seguro esperado:** Invalidar sesión comprometida; impedir acciones de origen externo y extracción automatizada.

### Almacenamiento y retención — estados 1–10

- **Actor/sistema:** Cloud / Operaciones / dueño del dato
- **Dato/decisión sensible:** Objetos, copias, exports y backups
- **Control/barrera:** Bloqueo público por defecto; KMS; revisión de permisos; inventario de copias y borrado conforme a política.
- **Riesgos:** R-25, R-26
- **MITRE ATT&CK:** T1530 (nube); sin mapeo directo para retención
- **Comportamiento seguro esperado:** No permitir lectura anónima; demostrar conservación y purga verificables.

### Integraciones y verificación — estados 3–7

- **Actor/sistema:** ESPE / SNIESE / SENESCYT / PKI
- **Dato/decisión sensible:** Contratos, callbacks, eventos y revocación
- **Control/barrera:** Esquema versionado; cola/reconciliación; firma/nonce anti-replay; estado pendiente si revocación desconocida.
- **Riesgos:** R-27, R-28, R-29
- **MITRE ATT&CK:** T1498 (solo ataque); T1565.002; T1489 (condicional)
- **Comportamiento seguro esperado:** Evitar duplicados y no aceptar un título si no se valida revocación.

### Administración de configuración — estados 1–10

- **Actor/sistema:** Seguridad TI / dueño de servicio / UAR
- **Dato/decisión sensible:** Políticas criptográficas, flujo, emisor y destinatarios
- **Control/barrera:** Cambios versionados y con doble aprobación; allowlist; auditoría inmutable; alerta y rollback.
- **Riesgos:** R-30
- **MITRE ATT&CK:** T1098, T1565.001
- **Comportamiento seguro esperado:** Rechazar cambios no aprobados y poder volver a una configuración confiable.

## Consideraciones y decisiones pendientes

- Confirmar base jurídica, responsable/encargados, minimización, plazos de conservación, derechos y transferencias de datos con las áreas institucionales competentes.
- Acordar con SENESCYT/ESPE el formato oficial, cadena de confianza, perfil de firma, consulta de revocación, protocolo de carga/recarga y prueba de interoperabilidad.
- No confundir hash con firma: el hash verifica igualdad del contenido; la firma y su cadena de confianza permiten verificar emisor e integridad.
- Validar RTO/RPO, capacidad, contratos de integración, responsables operativos y puntuaciones con la arquitectura final.
