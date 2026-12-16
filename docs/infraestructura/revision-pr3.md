# Revisión de arquitectura de red — PR #3

**Fecha de revisión:** 16 de diciembre de 2026
**Referencia base:** `main` en `39e6c29`
**Cambio revisado:** [PR #3](https://github.com/saraycanarteg/Retiro-T-tulos/pull/3), rama `feat/endurecimiento-y-evidencias` hacia `main`
**Estado del cambio:** abierto; no integrado. Esta revisión no modifica el PR.

## Resumen

El PR añade una topología de contenedores para el prototipo. `docker-compose.yml` define `db`, `s3`, `init`, `backend` y `web`. `web` es una imagen de React servida por Nginx no privilegiado; Nginx reenvía `/api/` a `backend:8000`. FastAPI contiene los módulos de autenticación/autorización, cripto/PKI y almacenamiento; no son contenedores independientes. `db` usa PostgreSQL 16. `s3` usa **SeaweedFS**, que expone una API compatible con S3; no es el producto MinIO. `init` ejecuta migraciones, aprovisiona roles y puede sembrar datos sintéticos.

Compose no declara redes personalizadas, así que los servicios se resuelven por nombre en la red bridge predeterminada del proyecto. Los puertos publicados se ligan a `127.0.0.1` en el host. No hay conexión directa configurada con redes o servicios de ESPE, SNIESE, SENESCYT/MINEDEC, CA, OCSP/CRL, correo ni otros proveedores externos. Tampoco se configura TLS en el Nginx del PR.

## Comparación con `main`

| Elemento | `main` (`39e6c29`) | PR #3 | Efecto sobre el diagrama |
|---|---|---|---|
| Frontend | React/TypeScript con Vite. `frontend/vite.config.ts` fija `localhost:5174` y proxy `/api` hacia `http://127.0.0.1:8000`. | Imagen que compila React y lo sirve por Nginx en el contenedor `web`, puerto 8080. | Mostrar Vite solo en la vista de `main`; en PR mostrar React dentro de `web` y Nginx. |
| Backend | FastAPI; el README documenta el modo local en `127.0.0.1:8000`, y conexión PostgreSQL mediante URL de configuración. | Contenedor `backend`, escucha `0.0.0.0:8000` dentro de Docker. Sin `ports` publicados; `EXPOSE 8000` es metadato de imagen, no publicación al host. | Flecha Nginx → `backend:8000` solo dentro de la red Docker. |
| PostgreSQL | Esquema/migraciones PostgreSQL disponibles. El README da `55433` como puerto de un comando local de ejemplo, no como valor por defecto de `main`. | Servicio `db`, PostgreSQL 16; el puerto interno 5432 se publica en `127.0.0.1:${PUERTO_DB:-5439}`. | Marcar por separado el ejemplo de `main` y el default propuesto por PR. |
| Documentos/S3 | README describe almacenamiento documental como simulado; no hay MinIO ni stack Compose en `main`. | Interfaz `DocumentStorage` local/S3 y servicio SeaweedFS. `backend` usa `http://s3:8333` con SigV4; puerto host default `127.0.0.1:9009`. | SeaweedFS se dibuja como candidato del PR, no como MinIO instalado ni servicio de `main`. |
| Criptografía | La comprobación de resolución en `main` compara un SHA-256 esperado (`expected_hash`); el README declara pendiente PKI/PAdES/OCSP. | Módulos internos `app/modules/cripto` y perfil/certificados/OCSP/CRL de laboratorio. | Dibujar el verificador dentro del backend y marcarlo `PR #3`; OCSP de laboratorio no es una CA institucional. |
| Identidad/RBAC | Módulos internos de FastAPI/BD; sesiones y roles PostgreSQL. | Endurece controles en el mismo backend. | No añadir un contenedor IAM externo. |
| Auditoría | Módulo interno con cadena de hash y tabla PostgreSQL; README limita la garantía frente a borrar el último evento sin ancla externa. | Conserva/aumenta la verificación en API; no añade almacenamiento WORM externo. | Auditoría se representa en backend/DB, no como SIEM ni WORM. |
| Notificaciones | Eventos del flujo/auditoría, sin proveedor de correo/SMS desplegado. | No añade un servicio de entrega de correo/SMS en Compose. | Marcar notificación como interna/simulada; sin flecha a Internet. |
| SENESCYT/SNIESE | Rol y flujo de depósito de resolución simulados en API; no hay integración institucional externa. El README identifica auto-registro SNIESE como asunto institucional a validar. | SENESCYT sigue siendo una operación de API; no hay contenedor institucional. El auto-registro SNIESE es una extensión, no un endpoint institucional configurado. | Dibujar el adaptador/simulador en la zona de API; servicios institucionales quedan separados y sin conexión. |

## Puertos, protocolos y estado

Los valores de la columna PR son valores internos/defaults del Compose y `.env.example` revisados; no prueban que los servicios estén ejecutándose. Los valores host están ligados a loopback en la configuración del PR. Ningún IP de VM o dirección institucional se conoce o se asigna aquí.

| Origen → destino | Puerto/protocolo | Estado y alcance |
|---|---|---|
| Navegador → Vite (`main`) | HTTP, `localhost:5174` | Configurado en `frontend/vite.config.ts`, uso de desarrollo local. |
| Vite → FastAPI (`main`) | HTTP, `127.0.0.1:8000` | Target de proxy configurado; el API no es accesible desde otros hosts según el comando local del README. |
| FastAPI → PostgreSQL (`main`) | PostgreSQL sobre `RETIRO_DB_URL` | Puerto depende de la URL; `55433` aparece solo en el ejemplo del README. |
| Navegador → `web`/Nginx (PR) | HTTP, loopback host `127.0.0.1:8080` → contenedor `:8080` | Default de `PUERTO_WEB` en Compose; sin TLS. |
| Nginx → FastAPI (PR) | HTTP, `backend:8000` | Nombre DNS del servicio en la red Compose; no publicado al host. |
| FastAPI → PostgreSQL (PR) | PostgreSQL, `db:5432` | Red Compose; puerto host default `127.0.0.1:5439` → `5432`. |
| FastAPI → SeaweedFS S3 (PR) | HTTP S3 con SigV4, `s3:8333` | Red Compose; puerto host default `127.0.0.1:9009` → `8333`. El canal es HTTP, no TLS. |
| `init` → PostgreSQL (PR) | PostgreSQL, `db:5432` | Migraciones, roles y seed; ejecución única bajo perfil `app`. |
| FastAPI → auth, auditoría, agenda, PKI (PR) | Llamadas internas de proceso y consultas DB | No hay puertos independientes ni microservicios para estos módulos. |
| FastAPI → proveedor email/SMS | No configurado | No aparece un servicio ni una conexión externa en Compose. |
| API → SNIESE/MINEDEC, SENESCYT, CA/OCSP oficial | No configurado | Integraciones reales fuera del prototipo; no hay IP, puerto ni credenciales verificadas. |

## Límites de confianza

1. **Host físico Windows:** VMware Workstation está instalado. La auditoría encontró una VM Ubuntu apagada, pero no una VM Windows. El diagrama de despliegue Windows se marca como propuesto.
2. **Invitado Windows/hipervisor:** frontera propuesta. NAT o host-only debe confirmarse. Para el Compose PR, el navegador dentro del invitado puede usar el loopback del propio invitado; no se supone acceso desde la LAN.
3. **Red bridge de Compose (PR):** zona interna entre `web`, `backend`, `db`, `s3` e `init`. Solo web, PostgreSQL y S3 tienen publicación host, y esta queda ligada a `127.0.0.1` por los defaults del archivo.
4. **API/identidad:** todo acceso a expedientes pasa por FastAPI; las etiquetas de rol de UI no son controles de red ni sustituyen la autorización backend.
5. **Persistencia:** PostgreSQL y SeaweedFS usan volúmenes del proyecto. La descarga documental de S3 debe pasar por autorización backend; el bucket se configura como privado en la implementación del PR.
6. **Instituciones:** SENESCYT/SNIESE/MINEDEC y proveedores PKI reales quedan fuera de la red de prueba. Los resultados de simulación no son una respuesta oficial.

## Decisiones por coordinar antes de cerrar el diagrama final

- Si la VM Windows solo alojará Network Notepad o también ejecutará Docker Desktop/WSL2 y el stack. La segunda opción requiere validar virtualización anidada y memoria disponible; el equipo no tiene 8 GB libres en la observación actual.
- Modo de red del invitado: NAT/host-only recomendado para el laboratorio aislado; no usar bridge sin justificar exposición. El Compose actual liga puertos a loopback del host invitado.
- Confirmar SeaweedFS como almacén S3 del prototipo o sustituirlo por MinIO. El PR implementa SeaweedFS; no corresponde dibujar MinIO como ya configurado.
- Confirmar si los simuladores SENESCYT y SNIESE permanecen como módulos/API simulados o serán servicios separados en Docker. Hoy no están declarados como servicios de Compose.
- Confirmar si se añade TLS al punto de entrada si la demo debe accederse desde otro equipo. El Nginx del PR sirve HTTP en 8080.
- Confirmar qué mecanismo de notificación se demostrará. No hay relay SMTP/SMS en el Compose del PR.
- Alinear la documentación local con `Documentos/planv2.0.0.md` de la rama remota `docs/plan-v2-alineacion-normativa`; no existe `PLAN.md` en la raíz y ese plan no está integrado en `main`.

## Revisión recomendada del equipo

- **Responsable de contratos de API e integración institucional:** confirmar puertos/contratos de API y qué simulación SNIESE exige el prototipo.
- **Responsable de datos y persistencia:** validar PostgreSQL, roles, persistencia, respaldos y si el almacenamiento S3 propuesto coincide con el diseño de datos.
- **Responsable de frontend y experiencia de acceso:** validar navegación, origen único por Nginx y qué accesos de browser necesita la demo.
- **Responsable de criptografía y verificación:** confirmar que PKI/OCSP del PR es solo laboratorio, y los límites del flujo de verificación.
- **Responsable de infraestructura, CI y QA:** validar VM, red local, CI, pruebas y evidencia sin declarar configurada una topología no ejecutada.
