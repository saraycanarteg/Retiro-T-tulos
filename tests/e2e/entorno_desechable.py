"""Comprobaciones previas para ejecutar la batería E2E en un proyecto aislado."""
from __future__ import annotations

import json
import re
import subprocess
from urllib.parse import urlsplit


def proyecto_desechable(compose: list[str]) -> str:
    if len(compose) not in (4, 6) or compose[:3] != ["docker", "compose", "-p"]:
        raise ValueError("E2E_COMPOSE debe ser docker compose -p retiro-e2e-<id> [--env-file archivo].")
    if len(compose) == 6 and compose[4] != "--env-file":
        raise ValueError("Solo se admite --env-file después del nombre del proyecto.")
    if not re.fullmatch(r"retiro-e2e-[a-z0-9]{6,32}", compose[3]):
        raise ValueError("Usa un proyecto exclusivo con nombre retiro-e2e-<id>.")
    return compose[3]


def puerto_local(url: str) -> int:
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1"
            or parsed.username or parsed.password or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment or not parsed.port):
        raise ValueError("Las URL E2E deben ser http://127.0.0.1:<puerto> sin ruta.")
    return parsed.port


def validar_entorno(compose: list[str], web_url: str, s3_url: str) -> None:
    project = proyecto_desechable(compose)
    web_port, s3_port = puerto_local(web_url), puerto_local(s3_url)
    compose = [*compose, "--profile", "app"]

    def ejecutar(args: list[str]) -> str:
        result = subprocess.run(args, capture_output=True, text=True, timeout=30, check=False)
        if result.returncode:
            raise ValueError("No se pudo comprobar el proyecto Docker Compose.")
        return result.stdout.strip()

    config = json.loads(ejecutar([*compose, "config", "--format", "json"]))
    if config.get("name") != project:
        raise ValueError("El proyecto efectivo no coincide con el proyecto E2E.")
    for volume in config.get("volumes", {}).values():
        if volume.get("external") or not volume.get("name", "").startswith(project + "_"):
            raise ValueError("Los volúmenes deben pertenecer al proyecto E2E y no ser externos.")

    for service, container_port, expected in (("web", "8080", web_port), ("s3", "8333", s3_port)):
        binding = ejecutar([*compose, "port", service, container_port])
        if binding != f"127.0.0.1:{expected}":
            raise ValueError(f"La URL de {service} no coincide con su puerto local en Compose.")

    for service in ("backend", "db", "s3"):
        container_id = ejecutar([*compose, "ps", "-q", service])
        if not re.fullmatch(r"[0-9a-f]{12,64}", container_id):
            raise ValueError(f"Se esperaba un contenedor activo para {service}.")
        container = json.loads(ejecutar(["docker", "inspect", container_id]))[0]
        labels = container.get("Config", {}).get("Labels") or {}
        if labels.get("com.docker.compose.project") != project or not container.get("State", {}).get("Running"):
            raise ValueError(f"El contenedor {service} no pertenece al proyecto activo.")
        if service in ("db", "s3"):
            if not any(mount["Type"] == "volume" and mount.get("Name", "").startswith(project + "_")
                       for mount in container.get("Mounts", [])):
                raise ValueError(f"Falta un volumen propio del proyecto para {service}.")
            for mount in container.get("Mounts", []):
                if mount["Type"] == "volume" and mount.get("Name", "").startswith(project + "_"):
                    continue
                if mount["Type"] == "bind" and not mount.get("RW", True):
                    continue
                raise ValueError(f"El almacenamiento de {service} no está aislado.")
        if service == "backend":
            env = dict(item.split("=", 1) for item in container["Config"].get("Env", []) if "=" in item)
            db_url = urlsplit(env.get("RETIRO_DB_URL", ""))
            s3_url = urlsplit(env.get("ESPE_S3_ENDPOINT", ""))
            if (db_url.hostname != "db" or db_url.port != 5432 or db_url.path != "/retiro"
                    or s3_url.hostname != "s3" or s3_url.port != 8333):
                raise ValueError("El backend debe usar la base y S3 del proyecto E2E.")
