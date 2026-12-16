# Arquitectura de red del prototipo ESPE

**Estado:** diseño de referencia para Etapa B, contrastado contra `main` (`39e6c29`) y el PR #3 abierto. El PR sigue sin integrar. Esta arquitectura no representa un despliegue activo ni asigna direcciones de VM.

## Fuentes y diagrama

- [Revisión comparativa del PR #3](revision-pr3.md): componentes, puertos revisados y preguntas para coordinar con el equipo.
- [Diagrama editable en Mermaid](../diagramas/topologia-red-main-pr3.mmd) y [vista PNG](../diagramas/topologia-red-main-pr3.png). El PNG/SVG es un render del diseño y no un archivo nativo `.ndg` de Network Notepad; la VM Windows requerida y Network Notepad no están disponibles según la inspección.
- [Inventario y guía de VM/Network Notepad](vm-windows-network-notepad.md).

## Componentes y estado

| Componente | Estado observado | Ubicación/límite | Función y observaciones |
|---|---|---|---|
| Usuario/navegador | Existe como cliente de la aplicación; despliegue local | Host/desarrollador o navegador de la VM futura | Consume la UI. No se conoce IP de VM. |
| React + Vite | Implementado en `main` | Proceso local | Puerto de desarrollo `localhost:5174`; proxy `/api` hacia FastAPI local. |
| React + Nginx | Definido por PR #3, aún no integrado | Contenedor `web` | Nginx escucha HTTP en `:8080`; el mapeo default enlaza `127.0.0.1:8080` del host a `:8080` del contenedor. Sin TLS. |
| FastAPI | Implementado en `main`; Compose propuesto en PR #3 | Proceso local en `main`; contenedor `backend` en PR | Backend documentado localmente en `127.0.0.1:8000`. En PR escucha `:8000` en la red Compose; `EXPOSE` no publica el puerto al host. Incluye auth/RBAC, expedientes, emisión, auditoría y módulos de aplicación. |
| PostgreSQL | Esquema/migraciones en `main`; servicio PR #3 | `db` en red Compose o DB del entorno local | Puerto interno PR `db:5432`; host default PR `127.0.0.1:5439`. `55433` es ejemplo de README, no configuración general de `main`. |
| Motor criptográfico/verificación | `main`: verificación demo por hash esperado. PR #3: PKI/OCSP de laboratorio | Interno al proceso FastAPI | No hay servicio criptográfico de red aparte ni CA institucional probada. |
| Auditoría | Módulo integrado en aplicación y PostgreSQL | FastAPI/DB | Cadena de hashes; no equivale a SIEM ni a almacenamiento WORM con ancla externa. |
| SeaweedFS S3 | Añadido por PR #3, no en `main` | Contenedor `s3` | Compatible con API S3; no es MinIO. Interno `s3:8333`, host default `127.0.0.1:9009`. Tráfico configurado HTTP/SigV4, no TLS. |
| Simulador SENESCYT | Simulación en la API; PR #3 implementa depósito write-only | Módulo del backend, sin contenedor institucional | No hay ruta de red hacia SENESCYT/MINEDEC. |
| Adaptador SNIESE | Pendiente / futuro | Sin servicio desplegado | No se conoce contrato de integración, endpoint ni credenciales institucionales. |
| Autenticación/autorización | Módulos backend/RBAC en `main` y PR | FastAPI + PostgreSQL | No hay IdP externo independiente en Compose. La UI no es una frontera de autorización. |
| Notificaciones | Eventos internos; entrega externa pendiente | Aplicación | No existe relay SMTP, SMS ni puerto asociado en Compose. |
| ESPE/UREG, SNIESE/MINEDEC, SENESCYT, CA/OCSP oficiales | Externos y no conectados | Fuera de la red de laboratorio | Sin IP, puerto, protocolo ni flujo configurado/verificado. |
| Network Notepad | Pendiente | VM Windows aún no existente | La guía registra instalación y comprobación manual; no se afirma prueba de exportación `.ndg`/PNG en la app. |

## Puertos y protocolos

Los puertos del PR son la configuración fuente revisada, no evidencia de procesos ejecutándose. Los valores host son defaults de `.env.example`/Compose.

| Flujo | Protocolo/puerto | Clasificación |
|---|---|---|
| Navegador → Vite (main) | HTTP `localhost:5174` | Configurado en Vite para desarrollo local. |
| Vite → FastAPI (main) | HTTP `127.0.0.1:8000`, `/api` | Proxy configurado; proceso local documentado. |
| FastAPI → PostgreSQL (main) | PostgreSQL según `RETIRO_DB_URL` | Puerto depende del entorno; `55433` solo aparece en un ejemplo de ejecución. |
| Navegador → Nginx (PR) | HTTP `127.0.0.1:8080` host → `:8080` contenedor | Default Compose; acceso loopback, sin TLS. |
| Nginx → FastAPI (PR) | HTTP `backend:8000` | Solo red interna Compose. |
| FastAPI/init → PostgreSQL (PR) | PostgreSQL `db:5432` | Red interna; host default `127.0.0.1:5439` → `5432`. |
| FastAPI → SeaweedFS (PR) | HTTP S3 con SigV4 `s3:8333` | Red interna; host default `127.0.0.1:9009` → `8333`. |
| FastAPI → SENESCYT/SNIESE/CA institucional | No configurado | Sin flujo ni puerto real que documentar. |
| Aplicación → SMTP/SMS | No configurado | Proveedor y puertos pendientes de decisión. |

No se asignó dirección al invitado Windows. NAT/host-only, publicación de puertos de Compose desde la VM al host y TLS para demo remota son opciones por acordar; no son propiedades actuales.

## Límites de confianza

1. **Equipo físico:** usuario/host Windows. Recursos limitan alojar una VM Windows de 8 GB junto con el resto del stack; consultar el inventario antes de iniciarla.
2. **VM invitada propuesta:** frontera aún no desplegada. Usar NAT o host-only en laboratorio; no se presupone que los puertos loopback de Compose sean accesibles desde el host físico.
3. **Red bridge predeterminada de Compose (PR):** DNS por nombre de servicio. `web`, `backend`, `db`, `s3` e `init` se aíslan en la red del proyecto. La configuración PR no declara una red personalizada.
4. **Entrada web/API:** en PR el navegador llega por HTTP a Nginx; Nginx proxy a FastAPI por HTTP interno. TLS no está configurado. FastAPI aplica autorización por operación.
5. **Datos:** PostgreSQL y S3 conservan datos en volúmenes del proyecto. Documentos pasan por autorización backend; proteger secretos y respaldos queda a cargo de configuración/operación aún por definir.
6. **Instituciones y proveedores:** zona externa sin ruta configurada. Simulación local no implica intercambio de datos con organismos oficiales.

## Reproducción del diseño

1. Revisar primero [el informe del PR](revision-pr3.md) y el [inventario Windows](vm-windows-network-notepad.md).
2. Para inspeccionar la topología textual, abrir `docs/diagramas/topologia-red-main-pr3.mmd` en un visor Mermaid compatible.
3. Para reproducir el Compose candidato, usar la rama del PR #3 y seguir su README/`.env.example`; no aplicar ni integrar el PR desde estas instrucciones. Los puertos publicados corresponden a los defaults descritos arriba.
4. Para reproducción del diagrama nativo, crear la VM Windows según la guía, instalar Network Notepad desde el sitio oficial y seguir la prueba de guardado/reapertura/exportación. Hasta entonces el PNG es el render de revisión, no una exportación de Network Notepad.

## Decisiones pendientes

- Alcance de la VM: solo Network Notepad o también Docker Desktop/WSL2 y Compose.
- Disponibilidad de Windows 11 autorizado, licencia y virtualización anidada; asignación de RAM acorde al host.
- NAT frente a host-only y necesidad de acceso desde host físico.
- Aceptar SeaweedFS S3 del PR o definir MinIO.
- Confirmar contratos y simulación de SNIESE/SENESCYT y si serán módulos o contenedores.
- TLS, exposición externa y terminación TLS para cualquier demo que salga del loopback.
- Proveedor/canal de notificaciones.
- Estrategia de respaldo/restauración, secretos, escaneo SAST/SCA/secretos, CI/CD y pruebas API/integración; reservar como etapas siguientes sin implementarlas aquí.
- Alinear este trabajo al plan v2.0.0 de la rama documental remota: no existe `PLAN.md` en la raíz de `main`.

## Criterios de aceptación de Etapa B

| Criterio | Estado |
|---|---|
| Revisión PR #3 y comparación con main sin modificar PR | Cumplido |
| Inspección de VM/recursos sin asumir acceso a invitado | Cumplido; no hay VM Windows adecuada verificada |
| Arquitectura y puertos distinguen configuración de ejecución real | Cumplido en documentación y fuentes del diagrama |
| Límites, simuladores, componentes pendientes y preguntas de coordinación documentados | Cumplido |
| Fuente editable de topología disponible | Cumplido en Mermaid; `.ndg` de Network Notepad pendiente |
| PNG generado | Cumplido como render del diseño; no como exportación desde Network Notepad |
| Prueba real de Network Notepad crear/guardar/reabrir/exportar | Pendiente de VM Windows y aplicación |
| Ejecutar etapas CI/CD, SAST/SCA, API security, backup y flujo integral | Fuera de alcance en esta etapa |
