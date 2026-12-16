# Plan de desarrollo — Sistema de emisión y retiro de títulos ESPE

## Reparto de tareas

Todos empiezan en paralelo. Cada persona sigue su fila y usa datos simulados mientras se conectan los módulos.

| Integrante | Primero                               | Después                                                           | Al final                                                                    |
| ---------- | ------------------------------------- | ------------------------------------------------------------------ | --------------------------------------------------------------------------- |
| Alexander  | Crear API y estados                   | Implementar reglas de citas, representación y registro de entrega | Integrar avisos y carga UAR del certificado de entrega                      |
| Carlos     | Crear base de datos                   | Implementar permisos, auditoría y calendario de feriados          | Guardar citas y pruebas de calendario, probar restauración                 |
| Saray      | Diseñar pantallas                    | Crear agenda y mostrar las dos instrucciones de retiro             | Probar instrucciones y selección del receptor en UAR                       |
| Stiven     | Preparar SHA-256                      | Verificar firmas y perfiles                                        | Probar agilidad y reunir evidencias                                         |
| Lazo       | Preparar VM Windows y Network Notepad | Dibujar red y preparar pruebas de integración                     | Probar feriados, horario, entrega por representante y carga del comprobante |

Alexander y Carlos comparten contratos y ejemplos al inicio. Saray y Stiven trabajan con simulaciones. Lazo usa la arquitectura propuesta. Cada integrante avisa al equipo al pasar sus pruebas.

## Tecnologías propuestas

| Área         | Tecnología                                                                  | Uso y justificación                                                                             |
| ------------- | ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------ |
| Frontend      | React, TypeScript y Vite                                                     | Pantallas por rol y tipos compartidos con la API                                                 |
| Backend       | Python y FastAPI                                                             | API modular, validación y documentación OpenAPI                                                |
| Datos         | PostgreSQL, SQLAlchemy y Alembic                                             | Relaciones, transacciones y migraciones                                                          |
| Documentos    | Almacenamiento privado compatible con S3; MinIO local                        | Separar archivos de metadatos; acceso mediado por permisos                                       |
| Criptografía | hashlib para SHA-256; biblioteca de firma PDF mantenida, por ejemplo pyHanko | Verificación mediante adaptador; validar compatibilidad con el perfil oficial antes de integrar |
| Pruebas       | pytest, Vitest y Playwright                                                  | Pruebas unitarias, API e interfaz de extremo a extremo                                           |
| Entorno       | Docker Compose, Git y GitHub Actions                                         | Arranque reproducible, ramas y pruebas automáticas                                              |
| Red           | Windows virtualizado y Network Notepad obligatorio                           | Diagrama editable de componentes y conexiones                                                    |

Fijar versiones compatibles en archivos de dependencias al iniciar. Network Notepad en VM Windows es obligatorio para el diagrama de red. La firma y la confianza institucional requieren validación específica. Referencia de arquitectura del conjunto web: https://fastapi.tiangolo.com/project-generation/

## Fichas de trabajo por integrante

### Alexander — API y reglas del trámite

| Orden | Trabajo y dependencia                                                                                                | Prueba antes de subir                                                          | Criterio de aceptación                                                                                     |
| ----- | -------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------- |
| A1    | Crear estructura, API de salud y contrato OpenAPI con ejemplos independientes                                        | Arranque limpio y consulta de salud                                            | API responde y contrato documenta entradas, salidas y errores                                               |
| A2    | Implementar solicitud, revisión curricular y UAR con repositorio en memoria; sustituirlo por PostgreSQL al integrar | Solicitud válida, impedimento y transición inválida                         | Solo avanza con requisitos y permisos válidos                                                              |
| A3    | Integrar carga UAR y adaptador externo de depósito sin lectura                                                      | Director intenta cargar; externo intenta descargar; carga duplicada            | Acciones prohibidas rechazadas y duplicado no crea otra versión                                            |
| A4    | Integrar verificador, reglas de agenda y autorización de representante                                              | Firma inválida, turno fuera de horario, entrega a representante no registrado | No hay aviso sin verificación; entrega con identidad cotejada y comprobante UAR si retira un representante |

### Carlos — Datos, autorización y consistencia

| Orden | Trabajo y dependencia                                                                        | Prueba antes de subir                                                    | Criterio de aceptación                                                       |
| ----- | -------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------ | ----------------------------------------------------------------------------- |
| C1    | Diseñar entidades, estados y permisos a partir del plan y compartir propuesta con Alexander | Revisar relaciones y ejecutar migraciones en base vacía                 | Esquema reproducible con claves y restricciones                               |
| C2    | Implementar autorización por rol y expediente y bitácora                                   | Probar estudiante ajeno, director y UAR                                  | Acceso limitado por acción y expediente; eventos atribuidos                  |
| C3    | Implementar cupos, calendario anual de feriados y horario de atención                       | Probar feriado, sede, zona horaria, límites 07:00 y 16:00, concurrencia | No ofrece feriados ni horas fuera del horario; conserva cita y reagendamiento |
| C4    | Preparar respaldo y restauración de prueba                                                  | Restaurar en base aislada y comparar registros                           | Datos sintéticos y relaciones recuperados correctamente                      |

### Saray — Interfaz y experiencia

| Orden | Trabajo y dependencia                                                         | Prueba antes de subir                                           | Criterio de aceptación                                                         |
| ----- | ----------------------------------------------------------------------------- | --------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| S1    | Diseñar pantallas tras acordar estados con Alexander                         | Recorrer solicitud, impedimento y revisión con datos simulados | Cada estado tiene mensaje y acción coherentes                                  |
| S2    | Crear portal estudiante y panel UAR usando contrato publicado                 | Validar formularios, errores y permisos visuales                | Pantallas muestran solo acciones habilitadas; errores comprensibles             |
| S3    | Conectar API y construir agenda con opción de retiro personal o por familiar | Reservar/reagendar y comprobar los dos mensajes informativos    | Solo muestra horas disponibles y ambos mensajes; no recopila datos del familiar |
| S4    | Validar copia provisional, accesibilidad e instrucciones de retiro            | Revisar marca, teclado y textos para retiro personal/familiar   | Copia marcada antes de legalizar; el portal no solicita copias de cédula       |

### Stiven — Verificación y agilidad criptográfica

| Orden | Trabajo y dependencia                                                     | Prueba antes de subir                                         | Criterio de aceptación                                          |
| ----- | ------------------------------------------------------------------------- | ------------------------------------------------------------- | ---------------------------------------------------------------- |
| V1    | Definir contrato del verificador y perfiles de prueba                     | Comparar hash de archivo original y alterado                  | Resultado determinista y discrepancia detectada                  |
| V2    | Implementar verificación de firma y confianza con certificados de prueba | Firma alterada, emisor desconocido y certificado inválido    | Rechazo o pendiente explícito; jamás validación silenciosa    |
| V3    | Integrar perfiles versionados con Alexander                               | Cambiar perfil permitido y solicitar uno desconocido          | Flujo conserva contrato; perfil no permitido se rechaza          |
| V4    | Consolidar evidencias de la matriz                                        | Ejecutar pruebas de integridad, privacidad y bloqueo de aviso | Evidencias reproducibles por riesgo y fallos críticos resueltos |

### Lazo — Red y pruebas de integración

| Orden | Trabajo                                              | Prueba antes de subir                                          | Criterio de aceptación                     |
| ----- | ---------------------------------------------------- | -------------------------------------------------------------- | ------------------------------------------- |
| L1    | Preparar VM Windows y Network Notepad                | Abrir, guardar y reabrir diagrama                              | VM y herramienta funcionan                  |
| L2    | Dibujar red con componentes y límites de confianza  | Comparar conexiones con arquitectura                           | Archivo editable e imagen legibles          |
| L3    | Preparar pruebas de integración con datos ficticios | Probar feriados, horario, retiro personal/familiar y carga UAR | Casos repetibles con resultados registrados |
| L4    | Actualizar red y ejecutar integración real          | Solicitud hasta retiro y fallo de verificación                | Evidencia del flujo y diagrama actualizado  |

## 1. Objetivo y alcance

Desarrollar un sistema web modular, escalable, resiliente y seguro para solicitar, verificar, legalizar y retirar títulos profesionales. Incorporar agilidad criptográfica y justificar los controles según la matriz de riesgos v1.1.

El alcance académico incluye una integración simulada con SENESCYT y SNIESE. Las integraciones reales, formatos oficiales y competencias institucionales requieren validación de las entidades. No se presentará un documento simulado como título oficial.

## 2. Fuentes

- PLAN.md de referencia para gobierno y seguridad.
- Matriz_Riesgos_Criptografia_Agil_ESPE_v1.1.md y .xlsx
- diagrama-propuesta-flujo.png
- diagrama-propuesta-estados-estudiantes.png
- Apuntes de la reunión con el ingeniero y resumen aprobado por el equipo.

Ruta de referencia: D:\titulos_espe\Retiro-T-tulos\Documentos

## 3. Roles y permisos

| Rol                  | Acciones permitidas                                                                                                                                                                                                          |
| -------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Estudiante           | Solicitar título, consultar su expediente, ver copia provisional autorizada, agendar y reagendar con motivo.                                                                                                                |
| Director de carrera  | Registrar cumplimiento curricular mediante formulario y justificar impedimentos. Sin carga de archivos.                                                                                                                      |
| UAR                  | Único funcionario de la universidad autorizado para subir archivos firmados. Revisar expediente, generar o registrar documentos institucionales, verificar y confirmar disponibilidad, gestionar citas y registrar entrega. |
| SENESCYT             | Acceso externo restringido para depositar resolución o documento oficial firmado. Sin lectura, descarga ni acceso a expedientes completos.                                                                                  |
| Servicio del sistema | Verificación automática, notificaciones y auditoría con permisos mínimos.                                                                                                                                                |

La autorización se aplicará en el servidor por rol, expediente, acción y estado. Los permisos de carga externa no conceden lectura. Los administradores técnicos no obtienen acceso ordinario a documentos por administrar infraestructura.

## 4. Flujo y estados

1. Solicitud enviada por el estudiante.
2. Director registra cumplimiento curricular. Si no cumple, registrar impedimento y devolver para corrección.
3. UAR revisa requisitos. Si no cumple, devolver con motivo.
4. UAR registra certificado de estudios, libro de grado y acta firmada según el procedimiento institucional.
5. UAR prepara nómina CSV para SNIESE. Mientras se espera legalización, el estudiante puede consultar copia provisional marcada en cada página «NO OFICIAL — SIN LEGALIZACIÓN SENESCYT».
6. SENESCYT deposita resolución/documento firmado. Desde la recepción de la versión legalizada, ocultar la copia provisional al estudiante y mostrar carrera y fecha de emisión.
7. El sistema verifica automáticamente hash, firma, emisor y vínculo con expediente. Si falla, bloquear avance, registrar incidencia y solicitar nueva carga.
8. UAR confirma título listo. Solo entonces se envía aviso sin adjuntos.
9. El estudiante elige sede, día y hora entre los cupos disponibles. La agenda ofrece solo horarios configurados de 07:00 a 16:00, en la zona horaria de la sede, y bloquea fines de semana no laborables, feriados nacionales y locales y cierres institucionales. Estudiante o UAR pueden reagendar con motivo obligatorio. Registrar actor, motivo y fechas anterior y nueva.
10. Al agendar, mostrar al estudiante ambos mensajes informativos: «Si retiras el título personalmente, lleva tu cédula» y «Si lo retirará un familiar, debe llevar una autorización firmada y copias de las cédulas del estudiante y del familiar». No pedir datos ni documentos del familiar en la cita. En la entrega, la UAR verifica los documentos según la política aprobada y registra quién recibió el título. Si el receptor es un familiar, UAR carga el acta o comprobante de entrega. Impedir una segunda entrega.

Los estados y transiciones se validarán en el servidor. Los eventos duplicados no deben duplicar emisiones, avisos ni entregas. Definir transiciones de corrección sin borrar historial.

## 5. Arquitectura propuesta

Aplicación web con frontend, API backend modular, base de datos relacional y almacenamiento privado de objetos. Módulos de identidad, expedientes, documentos, verificación criptográfica, integraciones, agenda, notificaciones y auditoría. Usar un monolito modular para el prototipo, con contratos explícitos que permitan separar servicios cuando sea necesario.

El stack del prototipo queda definido como FastAPI, React con TypeScript, PostgreSQL y MinIO. Alexander documentará el arranque con Docker Compose y las versiones fijadas.

### Entidades principales

- Usuario, rol y asignación de rol.
- Estudiante, carrera, expediente y solicitud.
- Evaluación curricular y revisión UAR con actor, fecha, resultado y motivo.
- Documento con tipo, versión, ubicación privada, hash, emisor y resultado de firma.
- Lote de nómina y registro de conciliación.
- Sede, horario, cupo, calendario versionado de feriados y cierres, cita e historial de reagendamiento.
- Cita y constancia de entrega, con el tipo real de receptor y acceso restringido. No almacenar datos del familiar al agendar.
- Entrega, notificación y evento de auditoría.
- Perfil criptográfico versionado y registro de verificación.

### Contratos de integración

Alexander y Carlos publicarán primero los estados, identificadores, esquema de datos y contratos de API. Cada operación definirá entrada, salida, errores, permisos y reglas de idempotencia. Los demás trabajarán con datos sintéticos y respuestas simuladas hasta disponer de la API.

## 6. Seguridad y criptografía ágil

- SHA-256 sobre los bytes exactos del archivo, calculado automáticamente al recibir y verificar. Guardar una referencia confiable vinculada al expediente y versión. La consulta manual puede mostrar el resultado a UAR.
- Verificar firma digital, cadena de confianza, vigencia y revocación según el perfil aprobado. Un hash por sí solo no acredita al emisor. Ante validación desconocida, mantener pendiente y bloquear avisos.
- TLS para comunicaciones y cifrado en reposo con claves gestionadas separadamente. Usar bibliotecas mantenidas y servicios de claves aprobados. Nunca incluir claves privadas en el repositorio.
- Definir una interfaz de verificación y perfiles permitidos versionados. Probar cambio de perfil sin modificar el flujo de negocio. Rechazar perfiles débiles o desconocidos y auditar cambios.
- MFA para personal en producción, sesiones seguras, mínimo privilegio, controles de carga por formato y tamaño, análisis de archivos y almacenamiento privado.
- Bitácora protegida de modificaciones, sin contenido documental ni secretos. Respaldos cifrados y restauración comprobada.
- Aplicar controles según riesgo. La matriz contiene 30 riesgos y controles propuestos. Registrar evidencia antes de reducir el riesgo residual. Validar con la institución privacidad, conservación y tratamiento de datos.

## 7. Integración

Seguir el reparto inicial. Usar datos simulados hasta disponer de los componentes reales. Integrar y ejecutar el flujo completo antes de la entrega.

## 8. Reglas para subir cada parte

1. Trabajar en una rama por tarea con cambios pequeños.
2. Ejecutar las pruebas de la fase y añadir pruebas automatizadas cuando corresponda.
3. Revisar que no existan secretos, documentos reales ni datos personales en el cambio.
4. Registrar comando, resultado y evidencia de pruebas en la solicitud de integración.
5. Solicitar revisión de otro integrante. Integrar cuando las pruebas pasen.
6. Avisar al siguiente responsable de la versión integrada, contratos y limitaciones. Si cambia el contrato, actualizar documentación y pruebas de consumidores.

## 9. Pruebas de aceptación

| Caso                                          | Resultado esperado                    | Responsable principal |
| --------------------------------------------- | ------------------------------------- | --------------------- |
| Solicitud sin cumplimiento                    | Se detiene con motivo                 | Alexander             |
| Acceso a expediente ajeno                     | Denegado                              | Carlos                |
| Carga por director                            | Denegada                              | Carlos                |
| Carga externa SENESCYT                        | Puede depositar, no leer ni descargar | Alexander             |
| Documento modificado                          | Verificación falla y no se avisa     | Stiven                |
| Firma o emisor inválido                      | Estado pendiente o rechazado          | Stiven                |
| Documento legalizado                          | Copia provisional inaccesible         | Saray y Alexander     |
| Dos reservas del mismo cupo                   | Solo una se confirma                  | Carlos                |
| Reagendar sin motivo                          | Rechazado para ambos roles            | Saray                 |
| Entrega sin verificar identidad               | Bloqueada                             | Alexander             |
| Retiro por familiar sin autorización firmada | Bloqueado                             | Alexander             |
| El portal solicita copias de cédulas         | No las solicita ni almacena           | Saray y Carlos        |
| UAR registra retiro por representante         | Solo UAR carga la constancia          | Alexander             |
| Reserva en feriado o fuera de 07:00–16:00    | Rechazada por API                     | Carlos y Alexander    |
| Feriado local de la sede                      | No se ofrecen cupos                   | Carlos                |
| Cambio de perfil criptográfico               | Flujo continúa con perfil permitido  | Stiven                |
| Restauración de respaldo                     | Expedientes de prueba recuperados     | Carlos                |

## Agenda, feriados y jornada

- Las citas se limitan a 07:00–16:00, hora local de la sede. El turno completo debe terminar hasta las 16:00. La UAR configura duración de turnos y días de atención.
- Bloquear feriados nacionales, feriados locales de la provincia o cantón de la sede, fines de semana no laborables, cierres institucionales y horas ya ocupadas.
- Mantener un calendario versionado por año y sede. Incluir feriados nacionales y traslados publicados oficialmente. Permitir registrar cierres extraordinarios y feriados locales con fuente, alcance geográfico, vigencia y responsable.
- Validar la disponibilidad en el backend y reservar el cupo dentro de una transacción para evitar duplicados.
- El calendario oficial nacional 2025–2030 publicado por el Ministerio de Producción incluye para 2027: 1 de enero, 8 y 9 de febrero, 26 de marzo, 30 de abril, 24 de mayo, 9 de agosto, 8 de octubre, 1 y 2 de noviembre y 25 de diciembre. Revisar decretos posteriores antes de abrir cupos, pues pueden añadir traslados o suspensiones. Los feriados locales dependen de la sede y se mantienen aparte.
- Fuentes: [Calendario oficial de feriados nacionales 2025–2030](https://www.produccion.gob.ec/wp-content/uploads/2026/11/Calendario-feriados-nacionales-2025-2030-1.pdf) y [Código del Trabajo, artículo 65](https://www.trabajo.gob.ec/wp-content/uploads/2024/01/CODIGO_DEL_TRABAJO-CT.pdf).

## Retiro por representante y comprobante UAR

Para reducir los datos personales guardados, el portal no pregunta quién será el receptor y no solicita ni conserva datos o imágenes de documentos del familiar. Al tomar el turno, el estudiante ve los dos mensajes siguientes. En el retiro, la UAR verifica la documentación que corresponda y registra el tipo de receptor. ESPE debe aprobar la política de verificación, archivo y devolución de los documentos físicos.

Mensajes mostrados al confirmar la cita:

1. Retiro personal: «Para retirar tu título, lleva tu cédula original».
2. Retiro por representante: «Si lo retirará un familiar, debe llevar una autorización firmada y copias de las cédulas del estudiante y del familiar. La UAR verificará los documentos antes de entregar el título».

Después de completar un retiro por representante, la UAR tendrá una acción para cargar al expediente el acta o comprobante institucional de entrega firmado o certificado. Solo UAR puede cargarlo. Validar formato y tamaño, guardar en almacenamiento privado, calcular SHA-256 y registrar actor, fecha, tipo de documento, hash, expediente y cita. El acceso de descarga seguirá la política institucional. No adjuntar copias de cédulas al archivo salvo que ESPE lo exija y apruebe.

| Prueba                                              | Criterio de aceptación                                       | Responsable        |
| --------------------------------------------------- | ------------------------------------------------------------- | ------------------ |
| Retiro personal seleccionado                        | Se muestra solo la instrucción de llevar cédula original    | Saray              |
| Al agendar cita                                     | Se muestran ambos mensajes y no se piden datos del familiar   | Saray              |
| Retiro por familiar sin autorización               | La UAR bloquea la entrega                                     | Alexander          |
| Falta autorización o cotejo de identidad           | Entrega bloqueada y motivo registrado                         | Alexander          |
| Retiro por representante completado                 | UAR carga constancia vinculada al expediente y queda auditada | Alexander y Carlos |
| Director o estudiante intenta cargar constancia UAR | API deniega la carga                                          | Alexander y Carlos |
| Comprobante con formato no permitido                | Se rechaza y no se marca como entregado                       | Alexander y Stiven |
| Feriado o cierre de sede                            | No aparecen cupos y la API rechaza reserva manipulada         | Carlos y Lazo      |
| Hora fuera de 07:00–16:00                          | La API rechaza la reserva                                     | Carlos y Lazo      |
| Actualización de calendario                        | Se conserva versión, fuente y responsable del cambio         | Carlos             |

### Evidencia criptográfica de Stiven

- Contrato versionado en `backend/app/modules/criptografia/verificacion.py`.
- Perfiles disponibles: `sha256-v1` para integridad y `demo-pades-v1` para
  pruebas explícitas de firma, emisor y certificado.
- Estados de resultado: `VALIDA`, `FALLIDA`, `PENDIENTE` y
  `PENDIENTE_REVOCACION`; nunca se considera válido un perfil desconocido.
- Endpoints reproducibles: `GET /crypto/profiles` y `POST /crypto/verify`.
- Comando de evidencia:
  `cd backend && python -m pytest tests/criptografia/test_verificacion.py tests/test_api.py -q`
- Resultado esperado: hash original válido, archivo alterado rechazado, firma
  alterada rechazada, emisor desconocido pendiente y perfil desconocido rechazado.

## 10. Entregables

- Código fuente, migraciones y datos sintéticos.
- Instrucciones de instalación, configuración y ejecución.
- Diagramas de flujo, estados, arquitectura y red, con fuentes editables disponibles.
- Matriz de riesgos con controles, responsables y evidencias de pruebas.
- Informe de pruebas y limitaciones del prototipo.
- Diapositivas y ZIP con programa y presentación.

## 11. Decisiones pendientes

Confirmar con ESPE y SENESCYT formatos oficiales, alcance de SNIESE, cadena de confianza y revocación, política de conservación, verificación presencial, autorización y documentos para representantes, tratamiento de copias físicas, capacidad de agenda y calendario por sede. Para la demostración usar una autoridad de prueba claramente identificada y documentos ficticios. La aprobación del prototipo no acredita validez legal ni autorización de producción.

## Trazabilidad de riesgos

Controles planificados. El responsable conserva evidencia y solo entonces se evalúa el riesgo residual. Las referencias se basan en la matriz v1.1 y en PLAN.md. Los controles institucionales requieren validación.

| Riesgo | Responsable | Controles           | Evidencia prevista                                           |
| ------ | ----------- | ------------------- | ------------------------------------------------------------ |
| R-01   | Alexander   | CR-06, CR-07        | autenticación, rate limit y recuperación; pruebas de abuso |
| R-02   | Carlos      | CR-06, CR-07        | autorización objeto/acción; rol×expediente negativo       |
| R-03   | Alexander   | CR-07, CR-09        | transiciones, segregación y auditoría                      |
| R-04   | Alexander   | CR-06, CR-07        | atribución, permisos y aprobación                          |
| R-05   | Alexander   | CR-02, CR-07, CR-08 | esquema, anti-inyección, duplicados y conciliación         |
| R-06   | Alexander   | CR-03, CR-07, CR-09 | carga limitada y emisor/operación auditada                  |
| R-07   | Stiven      | CR-01, CR-02, CR-03 | prueba TLS, manifest y anti-replay                           |
| R-08   | Stiven      | CR-02, CR-03, CR-08 | mismatch, manifiesto discordante y bloqueo                   |
| R-09   | Stiven      | CR-03, CR-04, CR-09 | custodia de prueba, rotación/revocación documentada        |
| R-10   | Saray       | CR-05, CR-07        | watermark en todas las páginas y prueba de descarga         |
| R-11   | Saray       | CR-05, CR-07        | API, URL antigua y caché denegadas                          |
| R-12   | Alexander   | CR-07, CR-09        | bloqueo antes de confirmación, outbox idempotente           |
| R-13   | Carlos      | CR-05, CR-09        | backup/restore y ejercicio documentado                       |
| R-14   | Carlos      | CR-07               | cuotas, concurrencia y degradación                          |
| R-15   | Alexander   | CR-06, CR-07        | token de un uso, cupos e identidad                           |
| R-16   | Lazo        | CR-09               | SAST/SCA/secret scan, runners y permisos mínimos            |
| R-17   | Carlos      | CR-09               | append-only, acceso separado y alerta de alteración         |
| R-18   | Alexander   | CR-04, CR-09        | secretos de prueba fuera de repo y rotación                 |
| R-19   | Carlos      | CR-01, CR-05, CR-09 | cifrado/ACL y datos sintéticos                              |
| R-20   | Alexander   | CR-07, CR-08        | transiciones inválidas, concurrencia y duplicados           |
| R-21   | Carlos      | CR-06, CR-07        | expiración, revocación, cookies y cambio de privilegio     |
| R-22   | Saray       | CR-06, CR-07        | XSS/CSRF, CSP, Origin y regresión                           |
| R-23   | Carlos      | CR-06, CR-07        | anti-enumeración, respuestas uniformes y cuotas             |
| R-24   | Carlos      | CR-09               | inspección de logs sin documentos/tokens/datos superfluos   |
| R-25   | Carlos      | CR-05, CR-09        | sin acceso público, ACL segregada                           |
| R-26   | Carlos      | CR-05, CR-09        | inventario y política pendiente aprobada                    |
| R-27   | Alexander   | CR-01, CR-07, CR-08 | contratos, timeout, circuit breaker y conciliación          |
| R-28   | Alexander   | CR-03, CR-07, CR-08 | firma/autenticación, nonce, duplicado y orden tardío       |
| R-29   | Stiven      | CR-03, CR-08, CR-09 | revocado/expirado/desconocido y fallo de servicio            |
| R-30   | Stiven      | CR-08, CR-09        | aprobación dual, versionado y rollback                      |

### Controles criptográficos

| Código | Aplicación                                            |
| ------- | ------------------------------------------------------ |
| CR-01   | TLS con validación de certificados                    |
| CR-02   | SHA-256 sobre bytes exactos y referencia confiable     |
| CR-03   | Firma, cadena, vigencia y revocación                  |
| CR-04   | Custodia y rotación de claves                         |
| CR-05   | Cifrado de datos, documentos y respaldos               |
| CR-06   | Argon2id para contraseñas si hay autenticación local |
| CR-07   | Sesiones, tokens y operaciones idempotentes            |
| CR-08   | Perfiles versionados y lista de permitidos             |
| CR-09   | Respuesta a compromiso, rotación y revocación        |

### Tratamientos

| Código | Acción                                                                                                                          |
| ------- | -------------------------------------------------------------------------------------------------------------------------------- |
| ---     | ---                                                                                                                              |
| T-01    | Definir modelo de amenazas, inventario de datos/activos, flujos de confianza y clasificación de documentos.                     |
| T-02    | Especificar identidad, roles y autorización por expediente, acción y transición; incluir revisión de accesos y MFA.          |
| T-03    | Acordar formato, cadena de confianza, firma, hash/manifest, revocación, canal y protocolo de carga/recarga con SENESCYT.        |
| T-04    | Implementar seguridad API y pruebas SAST/DAST/SCA/pentest con foco en acceso entre expedientes.                                  |
| T-05    | Probar máquina de estados, bloqueo de aviso, concurrencia, reintentos y recarga por hash fallido.                               |
| T-06    | Aplicar watermark no oficial, retirar/inutilizar copia al legalizar y reducir datos visibles a carrera/fecha.                    |
| T-07    | Aplicar cifrado en tránsito/reposo, vault/KMS, rotación y hardening TLS.                                                       |
| T-08    | Operar auditoría inmutable, alertas, respuesta, backups aislados y restauración/continuidad probadas.                          |
| T-09    | Probar calendario, feriados, cupos, identidad presencial y reagendamiento por rechazo UAR o falla.                               |
| T-10    | Aprobar revisión legal/privacidad: base/finalidad, minimización, plazos, derechos, comunicación entre entidades e incidentes. |
| T-11    | Endurecer gestión de sesión, navegador y defensa ante XSS/CSRF.                                                                |
| T-12    | Limitar consultas y revisar exposición en endpoints de estado, logs, APM y tickets.                                             |
| T-13    | Asegurar almacenamiento y aplicar política de retención/borrado a datos y copias.                                              |
| T-14    | Versionar contratos de integración, implementar tolerancia a fallos y reconciliación tras recuperación.                       |
| T-15    | Autenticar y proteger callbacks contra replay, duplicación y eventos desordenados.                                              |
| T-16    | Definir disponibilidad/verificación de revocación y comportamiento seguro ante estado desconocido.                             |
| T-17    | Gobernar configuración crítica con aprobación dual, versionado, auditoría y rollback.                                        |

## DevSecOps y gobierno

- Alexander mantiene contratos OpenAPI y revisa cambios incompatibles. Carlos revisa permisos y restauración. Stiven revisa perfiles y resultados criptográficos. Saray verifica pantallas. Lazo mantiene CI y pruebas de integración.
- Proteger `develop` y `main` con revisión y pruebas obligatorias. En GitHub Actions ejecutar pytest, pruebas frontend, detección de secretos, análisis estático y de dependencias. Bloquear integración ante fallos críticos.
- No subir claves, documentos reales ni contraseñas. Usar certificados de prueba, secretos de entorno y datos sintéticos.
- Verificar automáticamente la firma y revocación. Si el estado es desconocido, mantener pendiente y bloquear aviso y entrega. Los certificados de prueba carecen de validez institucional.
- Aplicar Argon2id para contraseñas locales y cifrado autenticado mediante bibliotecas mantenidas. Gestionar claves separadamente. En producción acordar KMS y cadena institucional.
- Registrar por entrega el responsable, código de riesgo, comando de prueba y resultado. T-10 y los acuerdos con SENESCYT requieren revisión institucional.
- Revisar cambios de configuración criptográfica con aprobación de dos responsables y conservar una versión recuperable.

### Aplicación por etapas

Los tratamientos T-01 y T-10 empiezan con el inventario de Carlos y la revisión institucional pendiente. Stiven coordina T-03, T-07 y T-16. Alexander implementa T-02, T-05, T-14 y T-15 con apoyo de Carlos. Saray implementa T-06 y T-11 en la interfaz. Carlos lidera T-09, T-12 y T-13. Lazo coordina T-04 y T-08 con Carlos. Stiven y Alexander revisan T-17. Cada responsable registra resultados y pendientes en la matriz.

### Entrega y revisión

Cada integrante sube su rama y adjunta resultados de pruebas. Otro integrante revisa antes de integrar en develop. Lazo verifica el recorrido completo y actualiza el diagrama obligatorio en Network Notepad dentro de la VM Windows. El ZIP final incluye código, instrucciones, diagramas editables, evidencias y diapositivas.
