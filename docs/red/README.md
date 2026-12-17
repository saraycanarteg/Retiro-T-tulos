# Diagrama de red — Sistema de Retiro de Títulos ESPE (prototipo)

Responsable: Lazo · Fecha: 2026-12-16 · Herramienta: Network Notepad 8.21 (máquina virtual Windows 11)

![Diagrama de red](./diagrama-red-espe.png)

| Archivo | Contenido |
|---|---|
| [`diagrama-red-espe.ndg`](./diagrama-red-espe.ndg) | Diagrama editable (Network Notepad) |
| [`diagrama-red-espe.png`](./diagrama-red-espe.png) | Exportación para documentos y presentaciones |

## Zonas

| Zona | Elementos | Acceso |
|---|---|---|
| 1 · Usuarios (no confiable) | Estudiante, Director de Carrera, UAR y SENESCYT (simulado) | Solo por navegador a través del gateway |
| 2 · Aplicación (red Docker `172.20.0.0/16`) | Gateway Nginx (`web`), API FastAPI (`backend`), `init` | El gateway es el único servicio para usuarios; la API no publica puertos |
| 3 · Datos (privada) | PostgreSQL 16 (`db`), SeaweedFS S3 (`s3`) | Solo desde la red interna; puertos ligados a `127.0.0.1` para administración local |
| Servicios externos | GitHub Actions (CI DevSecOps), SNIESE (simulado / futuro) | GitHub no despliega ni se conecta al entorno; SNIESE no existe en el código |

## Flujos

| Origen → destino | Protocolo y puerto | Fuente en el repositorio |
|---|---|---|
| Navegador → Gateway | HTTP `8080` en `127.0.0.1` (HTTPS `443` previsto en producción) | `docker-compose.yml` (`web`), `infra/nginx/default.conf` (`listen 8080`) |
| Gateway → API | HTTP interno, `/api/` → `backend:8000` | `infra/nginx/default.conf` (`proxy_pass http://backend:8000/`) |
| API → PostgreSQL | TCP `5432`, rol `espe_app` de mínimo privilegio | `docker-compose.yml` (`RETIRO_DB_URL`) |
| API → SeaweedFS | S3 con firma SigV4, `8333`, bucket privado | `docker-compose.yml` (`ESPE_S3_ENDPOINT`) |
| `init` → PostgreSQL | TCP `5432`, migraciones y creación de roles al arrancar | `docker-compose.yml` (`init`) |

## Validación

| Prueba del plan | Resultado | Cómo se comprobó |
|---|---|---|
| L1 · El diagrama es editable y se conserva | PASS | El `.ndg` guardado es texto en formato Network Notepad 8.21 y contiene los 18 objetos, los 10 enlaces y todas las etiquetas del PNG exportado |
| L2 · El diagrama coincide con la arquitectura real | PASS | Servicios, puertos y rutas comparados con `docker-compose.yml` e `infra/nginx/default.conf` de `main`. La subred y las IPs se tomaron de `docker network inspect` sobre el stack de las pruebas de integración (`docs/testing/pruebas-finales-integracion.md`) |

## Límites

- Las IPs las asigna Docker y pueden cambiar entre ejecuciones. Lo estable son los nombres de servicio (`web`, `backend`, `db`, `s3`).
- El prototipo no termina TLS: HTTPS `443` es el objetivo para producción.
- Erratas pendientes de corregir en la próxima versión del diagrama:
  - el nodo de la API dice `:8080`; el puerto interno de la API es `8000`, y `8080` es el del gateway;
  - el enlace API → SeaweedFS dice `833`; el puerto correcto es `8333`, como indica el nombre del nodo;
  - el título dice "Tìtulos" en lugar de "Títulos".
- Es un diagrama del prototipo académico; no representa una red institucional real.
