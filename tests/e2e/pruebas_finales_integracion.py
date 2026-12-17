"""Pruebas finales de integración L3-L4 contra el stack completo de Docker Compose.

Ejercita frontend (Nginx), API FastAPI, PostgreSQL 16, almacenamiento S3 privado
(SeaweedFS) y los servicios institucionales simulados a través del gateway
`/api/`, con datos y documentos ficticios exclusivamente.

Uso (stack levantado con `docker compose --profile app up -d --build`):

    E2E_BASE_URL=http://127.0.0.1:8080 \
    E2E_S3_URL=http://127.0.0.1:9009 \
    E2E_DEMO_PASSWORD=<ESPE_DEMO_PASSWORD> \
    E2E_COMPOSE="docker compose -p <proyecto> --env-file <archivo .env>" \
    python tests/e2e/pruebas_finales_integracion.py --report resultados.json

Los escenarios de manipulación (escenario 6) alteran a propósito un objeto en S3
y un evento de auditoría de la base desechable: no ejecutar contra datos reales.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import shlex
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from entorno_desechable import validar_entorno

TZ = ZoneInfo("America/Guayaquil")
BASE = os.environ.get("E2E_BASE_URL", "http://127.0.0.1:8080").rstrip("/")
API = BASE + "/api"
S3_URL = os.environ.get("E2E_S3_URL", "http://127.0.0.1:9009").rstrip("/")
PASSWORD = os.environ.get("E2E_DEMO_PASSWORD", "")
COMPOSE = shlex.split(os.environ.get("E2E_COMPOSE", "docker compose"))
BUCKET = os.environ.get("E2E_S3_BUCKET", "retiro-titulos-privado")

# Calendario ficticio 2027: fechas laborables elegidas para no coincidir con
# feriados nacionales reales; el feriado y los cierres son de prueba.
FERIADO = date(2027, 1, 12)            # martes: feriado nacional ficticio
CIERRE_INSTITUCIONAL = date(2027, 1, 13)  # miércoles: cierre institucional de la sede
CIERRE_PUNTUAL = date(2027, 1, 14)     # jueves: cierre puntual tras crear un cupo
SABADO = date(2027, 1, 16)
DIA_HABIL = date(2027, 1, 18)          # lunes
DIA_HABIL_2 = date(2027, 1, 19)        # martes
SEDE = "Matriz E2E"
CARRERA = "Ingeniería de Software (prueba E2E)"

PDF_CONSTANCIA = (
    b"%PDF-1.4\n% Documento FICTICIO de prueba E2E - sin validez oficial\n"
    b"1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"
)


@dataclass
class Check:
    name: str
    expected: str
    obtained: str
    ok: bool


@dataclass
class Scenario:
    key: str
    title: str
    checks: list[Check] = field(default_factory=list)
    error: str = ""

    @property
    def status(self) -> str:
        if self.error or not self.checks:
            return "FAIL"
        return "PASS" if all(c.ok for c in self.checks) else "FAIL"


class Http:
    def __init__(self, base: str):
        self.base = base

    def call(
        self,
        method: str,
        path: str,
        body: Any = None,
        token: str | None = None,
        raw: bool = False,
    ) -> tuple[int, Any, dict[str, str]]:
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        url = path if path.startswith("http") else self.base + path
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = response.read()
                status = response.status
                resp_headers = {k.lower(): v for k, v in response.headers.items()}
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            status = exc.code
            resp_headers = {k.lower(): v for k, v in exc.headers.items()}
        if raw:
            return status, payload, resp_headers
        try:
            parsed = json.loads(payload.decode("utf-8")) if payload else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            parsed = payload.decode("utf-8", "replace")
        return status, parsed, resp_headers


def local_iso(day: date, hh: int, mm: int = 0) -> str:
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=TZ).isoformat()


def detail(body: Any) -> str:
    if isinstance(body, dict) and "detail" in body:
        value = body["detail"]
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)[:160]
    return json.dumps(body, ensure_ascii=False)[:160] if body is not None else ""


class Runner:
    def __init__(self) -> None:
        self.http = Http(API)
        self.tokens: dict[str, str] = {}
        self.ids: dict[str, str] = {}
        self.scenarios: list[Scenario] = []
        self.current: Scenario | None = None
        self.data: dict[str, Any] = {}

    # ---------------------------------------------------------------- helpers
    def check(self, name: str, expected: str, obtained: str, ok: bool) -> bool:
        assert self.current is not None
        self.current.checks.append(Check(name, expected, obtained, bool(ok)))
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {name} | esperado: {expected} | obtenido: {obtained}")
        return bool(ok)

    def expect(self, name: str, method: str, path: str, status: int, *,
               user: str | None = None, body: Any = None) -> tuple[int, Any]:
        code, resp, _ = self.http.call(method, path, body, self.tokens.get(user or ""))
        self.check(name, f"HTTP {status}", f"HTTP {code} {detail(resp) if code >= 400 else ''}".strip(),
                   code == status)
        return code, resp

    def scenario(self, key: str, title: str) -> Scenario:
        scenario = Scenario(key, title)
        self.scenarios.append(scenario)
        self.current = scenario
        print(f"\n=== {key}: {title}")
        return scenario

    def history(self, case_id: str) -> list[str]:
        _, case, _ = self.http.call("GET", f"/cases/{case_id}", None, self.tokens["uar1"])
        return [h["action"] for h in case.get("history", [])]

    def compose(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([*COMPOSE, "--profile", "app", *args], input=stdin, capture_output=True,
                              text=True, check=False, timeout=120)

    def advance_to_legalization(self, student: str) -> str:
        code, case, _ = self.http.call("POST", "/cases", {"career": CARRERA}, self.tokens[student])
        if code != 201:
            raise RuntimeError(f"No se pudo crear el expediente: {code} {case}")
        cid = case["id"]
        for stage, user in (("curricular", "director1"), ("uar", "uar1")):
            code, resp, _ = self.http.call(
                "POST", f"/cases/{cid}/review/{stage}", {"approved": True}, self.tokens[user]
            )
            if code != 200:
                raise RuntimeError(f"Revisión {stage} falló: {code} {resp}")
        return cid

    def deposit_valid_resolution(self, cid: str, label: str) -> dict[str, Any]:
        content = f"Resolución FICTICIA de prueba E2E ({label}) - no es un título oficial"
        code, resp, _ = self.http.call(
            "POST", f"/cases/{cid}/documents",
            {"kind": "resolucion", "content": content,
             "expected_hash": sha256(content.encode()).hexdigest()},
            self.tokens["senescyt1"],
        )
        if code != 201:
            raise RuntimeError(f"Depósito de resolución falló: {code} {resp}")
        return resp

    def ready_for_pickup(self, student: str, label: str) -> str:
        cid = self.advance_to_legalization(student)
        self.deposit_valid_resolution(cid, label)
        code, resp, _ = self.http.call("POST", f"/cases/{cid}/confirm", None, self.tokens["uar1"])
        if code != 200:
            raise RuntimeError(f"Confirmación falló: {code} {resp}")
        return cid

    # ------------------------------------------------------------ preparación
    def setup(self) -> None:
        self.scenario("E0", "Preparación del entorno integrado")
        code, body, headers = Http(BASE).call("GET", "/", raw=True)
        self.check("Gateway Nginx sirve la SPA", "HTTP 200 con index.html",
                   f"HTTP {code}, {len(body)} bytes", code == 200 and b"<div id=\"root\"" in body)
        self.check("Cabeceras de seguridad del gateway", "CSP y X-Frame-Options DENY",
                   f"CSP={'content-security-policy' in headers}, XFO={headers.get('x-frame-options')}",
                   "content-security-policy" in headers and headers.get("x-frame-options") == "DENY")
        code, body, _ = self.http.call("GET", "/health")
        self.check("API /health vía gateway", "HTTP 200", f"HTTP {code} {body}", code == 200)
        for user in ("estudiante1", "estudiante2", "director1", "uar1", "uar2", "senescyt1"):
            code, body, _ = self.http.call("POST", "/auth/login",
                                           {"username": user, "password": PASSWORD})
            ok = code == 200 and bool(body.get("access_token"))
            self.check(f"Login {user}", "HTTP 200 con token",
                       f"HTTP {code} rol={body.get('role') if isinstance(body, dict) else '-'}", ok)
            if ok:
                self.tokens[user] = body["access_token"]
                _, me, _ = self.http.call("GET", "/auth/me", None, body["access_token"])
                self.ids[user] = me["id"]
        code, _, _ = self.http.call("POST", "/auth/login", {"username": "uar1", "password": "incorrecta"})
        self.check("Login con contraseña incorrecta", "HTTP 401", f"HTTP {code}", code == 401)
        self.expect("UAR asigna director a la carrera", "PUT",
                    f"/careers/{quote(CARRERA, safe='')}/director", 200,
                    user="uar1", body={"director_id": self.ids["director1"]})

    # ------------------------------------------------------------- escenarios
    def scenario_1_feriados(self) -> None:
        self.scenario("E1", "Feriados y cierres institucionales")
        code, site = self.expect("UAR registra sede 07:00-16:00", "POST", "/sites", 200, user="uar1",
                                 body={"nombre": SEDE, "provincia": "Pichincha", "canton": "Rumiñahui",
                                       "hora_apertura": "07:00:00", "hora_cierre": "16:00:00"})
        sede_id = site.get("id") if isinstance(site, dict) else None
        code, version = self.expect(
            "UAR crea calendario 2027 con feriado y cierre institucional", "POST",
            "/calendar/versions", 201, user="uar1",
            body={"anio": 2027, "fuente": "Calendario ficticio de prueba E2E",
                  "feriados": [
                      {"fecha": FERIADO.isoformat(), "tipo": "nacional", "ambito": "nacional",
                       "motivo": "Feriado nacional ficticio de prueba"},
                      {"fecha": CIERRE_INSTITUCIONAL.isoformat(), "tipo": "cierre_institucional",
                       "ambito": "sede", "sede_id": sede_id,
                       "motivo": "Cierre institucional ficticio de la sede"},
                  ]})
        if code == 201:
            self.expect("UAR publica la versión del calendario", "POST",
                        f"/calendar/versions/{version['id']}/publish", 200, user="uar1")
        for name, day in (("feriado nacional", FERIADO),
                          ("cierre institucional de la sede", CIERRE_INSTITUCIONAL),
                          ("sábado", SABADO)):
            self.expect(f"Cupo en {name} ({day}) rechazado", "POST", "/slots", 422, user="uar1",
                        body={"id": f"e1-{day}", "site": SEDE, "starts_at": local_iso(day, 9),
                              "duration_minutes": 60})
        self.expect("Cupo en día hábil aceptado", "POST", "/slots", 201, user="uar1",
                    body={"id": "e1-cierre-posterior", "site": SEDE,
                          "starts_at": local_iso(CIERRE_PUNTUAL, 9), "duration_minutes": 60})
        self.expect("UAR registra cierre puntual del día del cupo", "POST", "/calendar/closures", 201,
                    user="uar1", body={"day": CIERRE_PUNTUAL.isoformat(), "site": SEDE,
                                       "reason": "Cierre ficticio por mantenimiento",
                                       "fuente": "Prueba E2E"})
        _, slots, _ = self.http.call("GET", "/slots", None, self.tokens["estudiante1"])
        ids = {s["id"] for s in slots} if isinstance(slots, list) else set()
        self.check("Cupo del día cerrado ya no se ofrece al estudiante",
                   "e1-cierre-posterior ausente de GET /slots", f"cupos visibles={sorted(ids)}",
                   "e1-cierre-posterior" not in ids)
        cid = self.ready_for_pickup("estudiante1", "E1")
        self.data["e1_case"] = cid
        self.expect("Reserva sobre cupo de día cerrado rechazada", "POST",
                    f"/cases/{cid}/appointment", 409, user="estudiante1",
                    body={"slot_id": "e1-cierre-posterior"})
        actions = self.history(cid)
        self.check("Sin cita registrada tras el rechazo", "sin evento 'cita'",
                   f"eventos={actions}", "cita" not in actions)

    def scenario_2_horarios(self) -> None:
        self.scenario("E2", "Horario de atención 07:00-16:00")
        for name, body in (
            ("apertura 06:00", {"hora_apertura": "06:00:00", "hora_cierre": "16:00:00"}),
            ("cierre 17:00", {"hora_apertura": "07:00:00", "hora_cierre": "17:00:00"}),
        ):
            self.expect(f"Sede con {name} rechazada", "POST", "/sites", 422, user="uar1",
                        body={"nombre": "Sede horario inválido E2E", **body})
        for name, hh, mm, dur, status in (
            ("06:30 (antes de apertura)", 6, 30, 60, 422),
            ("06:59 (un minuto antes)", 6, 59, 60, 422),
            ("15:30 + 60 min (termina 16:30)", 15, 30, 60, 422),
            ("16:00 (hora de cierre)", 16, 0, 30, 422),
            ("07:00 (límite de apertura)", 7, 0, 60, 201),
            ("15:00 + 60 min (termina 16:00)", 15, 0, 60, 201),
        ):
            self.expect(f"Cupo a las {name}", "POST", "/slots", status, user="uar1",
                        body={"id": f"e2-{hh:02d}{mm:02d}-{dur}", "site": SEDE,
                              "starts_at": local_iso(DIA_HABIL, hh, mm), "duration_minutes": dur})
        self.expect("Estudiante no puede crear cupos", "POST", "/slots", 403, user="estudiante1",
                    body={"id": "e2-estudiante", "site": SEDE,
                          "starts_at": local_iso(DIA_HABIL, 10), "duration_minutes": 60})
        _, slots, _ = self.http.call("GET", "/slots", None, self.tokens["estudiante1"])
        hours = sorted(datetime.fromisoformat(s["starts_at"]).astimezone(TZ).strftime("%H:%M")
                       + f"+{s['duration_minutes']}" for s in slots)
        within = all(
            datetime.fromisoformat(s["starts_at"]).astimezone(TZ).time() >= datetime.strptime("07:00", "%H:%M").time()
            and (datetime.fromisoformat(s["starts_at"]).astimezone(TZ)
                 + timedelta(minutes=s["duration_minutes"])).time() <= datetime.strptime("16:00", "%H:%M").time()
            for s in slots)
        self.check("Todos los cupos ofrecidos están dentro de 07:00-16:00",
                   "inicio >= 07:00 y fin <= 16:00", f"cupos={hours}", within and bool(slots))
        cid = self.data["e1_case"]
        code, resp = self.expect("Estudiante reserva el cupo de las 07:00", "POST",
                                 f"/cases/{cid}/appointment", 200, user="estudiante1",
                                 body={"slot_id": "e2-0700-60"})
        self.check("Expediente en TURNO_AGENDADO", "state=TURNO_AGENDADO",
                   f"state={resp.get('state') if isinstance(resp, dict) else resp}",
                   isinstance(resp, dict) and resp.get("state") == "TURNO_AGENDADO")

    def scenario_3_retiro_personal(self) -> None:
        self.scenario("E3", "Retiro personal del título")
        cid = self.data["e1_case"]
        self.expect("Estudiante no puede registrar su propia entrega", "POST",
                    f"/cases/{cid}/deliver", 403, user="estudiante1",
                    body={"identity_checked": True, "recipient": "estudiante"})
        self.expect("Entrega sin cotejo de identidad rechazada", "POST", f"/cases/{cid}/deliver", 409,
                    user="uar1", body={"identity_checked": False, "recipient": "estudiante",
                                       "reason": "Cédula ficticia no coincide"})
        code, resp = self.expect("UAR registra entrega al estudiante", "POST", f"/cases/{cid}/deliver",
                                 200, user="uar1",
                                 body={"identity_checked": True, "recipient": "estudiante"})
        self.check("Estado final ENTREGADO y receptor estudiante",
                   "state=ENTREGADO, recipient=estudiante",
                   f"state={resp.get('state')}, recipient={resp.get('recipient')}",
                   resp.get("state") == "ENTREGADO" and resp.get("recipient") == "estudiante")
        self.expect("Segunda entrega del mismo expediente rechazada", "POST", f"/cases/{cid}/deliver",
                    409, user="uar1", body={"identity_checked": True, "recipient": "estudiante"})
        _, own, _ = self.http.call("GET", f"/cases/{cid}", None, self.tokens["estudiante1"])
        self.check("El estudiante ve su expediente ENTREGADO", "state=ENTREGADO",
                   f"state={own.get('state')}", own.get("state") == "ENTREGADO")
        self.expect("Otro estudiante no puede ver el expediente", "GET", f"/cases/{cid}", 404,
                    user="estudiante2")
        actions = self.history(cid)
        needed = ["solicitud", "curricular", "uar", "deposito", "confirmacion_demo", "cita",
                  "entrega_rechazada", "entrega"]
        present = [a for a in needed if any(a in x for x in actions)]
        self.check("Historial auditado del flujo completo", f"contiene {needed}",
                   f"eventos={actions}", present == needed)

    def scenario_4_representante(self) -> None:
        self.scenario("E4", "Retiro por representante autorizado")
        cid = self.ready_for_pickup("estudiante2", "E4")
        self.data["e4_case"] = cid
        self.expect("Estudiante reserva cupo", "POST", f"/cases/{cid}/appointment", 200,
                    user="estudiante2", body={"slot_id": "e2-1500-60"})
        self.expect("Representante sin autorización/identidad verificada rechazado", "POST",
                    f"/cases/{cid}/deliver", 409, user="uar1",
                    body={"identity_checked": False, "recipient": "familiar",
                          "reason": "No presentó autorización notarizada ficticia"})
        self.expect("Constancia antes de la entrega rechazada", "POST",
                    f"/cases/{cid}/delivery-certificate", 409, user="uar1",
                    body={"content_base64": base64.b64encode(PDF_CONSTANCIA).decode(),
                          "file_name": "constancia-temprana.pdf"})
        code, resp = self.expect("UAR registra entrega a representante verificado", "POST",
                                 f"/cases/{cid}/deliver", 200, user="uar1",
                                 body={"identity_checked": True, "recipient": "familiar"})
        self.check("Entrega a representante queda pendiente de constancia",
                   "state=PENDIENTE_CONSTANCIA_ENTREGA, recipient=familiar",
                   f"state={resp.get('state')}, recipient={resp.get('recipient')}",
                   resp.get("state") == "PENDIENTE_CONSTANCIA_ENTREGA"
                   and resp.get("recipient") == "familiar")
        _, own, _ = self.http.call("GET", f"/cases/{cid}", None, self.tokens["estudiante2"])
        self.check("El expediente no figura ENTREGADO sin constancia", "state != ENTREGADO",
                   f"state={own.get('state')}", own.get("state") != "ENTREGADO")
        actions = self.history(cid)
        self.check("Rechazo y entrega a representante auditados",
                   "eventos entrega_rechazada y entrega", f"eventos={actions}",
                   "entrega_rechazada" in actions and "entrega" in actions)

    def scenario_5_comprobante(self) -> None:
        self.scenario("E5", "Comprobante de entrega cargado por UAR")
        cid = self.data["e4_case"]
        self.expect("Constancia que no es PDF rechazada", "POST", f"/cases/{cid}/delivery-certificate",
                    422, user="uar1", body={"content": "texto plano", "file_name": "constancia.pdf"})
        self.expect("Constancia con extensión no PDF rechazada", "POST",
                    f"/cases/{cid}/delivery-certificate", 422, user="uar1",
                    body={"content": "%PDF-1.4\nx", "file_name": "constancia.exe"})
        self.expect("Estudiante no puede cargar la constancia", "POST",
                    f"/cases/{cid}/delivery-certificate", 403, user="estudiante2",
                    body={"content_base64": base64.b64encode(PDF_CONSTANCIA).decode(),
                          "file_name": "constancia.pdf"})
        expected_hash = sha256(PDF_CONSTANCIA).hexdigest()
        code, resp = self.expect("UAR carga constancia PDF ficticia", "POST",
                                 f"/cases/{cid}/delivery-certificate", 201, user="uar1",
                                 body={"content_base64": base64.b64encode(PDF_CONSTANCIA).decode(),
                                       "file_name": "constancia-entrega-ficticia.pdf"})
        doc = resp.get("document", {}) if isinstance(resp, dict) else {}
        self.data["e5_doc"] = doc
        self.check("SHA-256 registrado coincide con el calculado localmente", expected_hash,
                   str(doc.get("sha256")), doc.get("sha256") == expected_hash)
        self.check("Expediente pasa a ENTREGADO tras la constancia", "state=ENTREGADO",
                   f"state={resp.get('state')}", resp.get("state") == "ENTREGADO")
        code, raw, headers = self.http.call(
            "GET", f"/cases/{cid}/documents/{doc.get('id')}/download", None,
            self.tokens["uar1"], raw=True)
        self.check("UAR descarga la constancia íntegra", "HTTP 200, bytes y X-Document-SHA256 iguales",
                   f"HTTP {code}, sha256(bytes)={sha256(raw).hexdigest()[:16]}..., "
                   f"cabecera={headers.get('x-document-sha256', '')[:16]}..., "
                   f"Cache-Control={headers.get('cache-control')}",
                   code == 200 and raw == PDF_CONSTANCIA
                   and headers.get("x-document-sha256") == expected_hash
                   and headers.get("cache-control") == "no-store")
        self.expect("Estudiante no puede descargar documentos", "GET",
                    f"/cases/{cid}/documents/{doc.get('id')}/download", 403, user="estudiante2")
        code, body, _ = Http(S3_URL).call("GET", f"{S3_URL}/{BUCKET}/{doc.get('storage_key')}", raw=True)
        self.check("Objeto S3 no accesible de forma anónima", "HTTP 403 (bucket privado)",
                   f"HTTP {code}", code in (401, 403))
        code, body, _ = Http(S3_URL).call("GET", f"{S3_URL}/{BUCKET}?list-type=2", raw=True)
        self.check("Listado anónimo del bucket denegado", "HTTP 403", f"HTTP {code}", code in (401, 403))
        code, body, _ = Http(BASE).call("GET", f"{BASE}/{BUCKET}/{doc.get('storage_key')}", raw=True)
        self.check("El gateway web no expone el almacenamiento",
                   "sin bytes del PDF (fallback a la SPA)",
                   f"HTTP {code}, contiene PDF={PDF_CONSTANCIA in body}", PDF_CONSTANCIA not in body)
        _, case, _ = self.http.call("GET", f"/cases/{cid}", None, self.tokens["uar1"])
        cert = case.get("delivery_certificate") or {}
        self.check("Expediente referencia la constancia", "delivery_certificate con mismo sha256",
                   f"file={cert.get('file_name')}, sha256={str(cert.get('sha256'))[:16]}...",
                   cert.get("sha256") == expected_hash)
        actions = [h["action"] for h in case.get("history", [])]
        self.check("Evento de auditoría de la carga", "constancia_entrega_cargada",
                   f"eventos={actions}", "constancia_entrega_cargada" in actions)
        code, audit, _ = self.http.call("GET", "/audit/verify", None, self.tokens["uar1"])
        self.check("Cadena de auditoría íntegra", "valid=true", f"HTTP {code} {audit}",
                   code == 200 and audit.get("valid") is True)
        self.expect("Estudiante no puede verificar la auditoría", "GET", "/audit/verify", 403,
                    user="estudiante1")

    def scenario_6_verificacion(self) -> None:
        self.scenario("E6", "Detección de comprobante alterado e integridad fallida")
        cid_b = self.data["e4_case"]
        doc = self.data["e5_doc"]
        cid_c = self.advance_to_legalization("estudiante1")
        self.data["e7_case"] = cid_c
        content = "Resolución FICTICIA E2E - contenido original"
        self.expect("Resolución con hash que no coincide rechazada", "POST",
                    f"/cases/{cid_c}/documents", 422, user="senescyt1",
                    body={"kind": "resolucion", "content": content + " (alterado)",
                          "expected_hash": sha256(content.encode()).hexdigest()})
        actions = self.history(cid_c)
        self.check("Intento fallido auditado", "evento verificacion_fallida", f"eventos={actions}",
                   "verificacion_fallida" in actions)
        tamper = (
            "from app.modules.almacenamiento.storage import build_storage_from_env as b;"
            f"b().put_bytes({doc['storage_key']!r}, b'%PDF-1.4 ALTERADO', 'application/pdf');"
            "print('objeto sobrescrito')"
        )
        result = self.compose("exec", "-T", "backend", "python", "-c", tamper)
        self.check("Simulación: objeto de la constancia sobrescrito en S3",
                   "sobrescritura con credenciales del servicio", (result.stdout + result.stderr).strip()[-120:],
                   result.returncode == 0)
        code, raw, _ = self.http.call("GET", f"/cases/{cid_b}/documents/{doc['id']}/download", None,
                                      self.tokens["uar1"], raw=True)
        body = raw.decode("utf-8", "replace")
        self.check("Descarga de comprobante alterado bloqueada", "HTTP 500 'Integridad comprometida'",
                   f"HTTP {code} {body[:110]}",
                   code == 500 and "Integridad comprometida" in body and b"ALTERADO" not in raw)
        sql = (
            "UPDATE auditoria.eventos SET datos = jsonb_set(datos, '{recipient}', '\"estudiante\"') "
            "WHERE seq = (SELECT seq FROM auditoria.eventos WHERE tipo = 'entrega' "
            f"AND expediente_id = '{cid_b}' LIMIT 1);"
        )
        result = self.compose("exec", "-T", "db", "psql", "-v", "ON_ERROR_STOP=1", "-U", "retiro",
                              "-d", "retiro", "-c", sql)
        self.check("Simulación: evento de entrega alterado directamente en la BD",
                   "UPDATE 1", (result.stdout + result.stderr).strip()[-80:],
                   result.returncode == 0 and "UPDATE 1" in result.stdout)
        code, audit, _ = self.http.call("GET", "/audit/verify", None, self.tokens["uar1"])
        self.check("Verificación de auditoría detecta la alteración", "valid=false",
                   f"HTTP {code} {json.dumps(audit, ensure_ascii=False)[:200]}",
                   code == 200 and audit.get("valid") is False)

    def scenario_7_institucional(self) -> None:
        self.scenario("E7", "Servicios institucionales simulados (SENESCYT)")
        cid = self.data["e7_case"]
        self.expect("SENESCYT no puede leer expedientes", "GET", f"/cases/{cid}", 403, user="senescyt1")
        self.expect("SENESCYT no puede listar expedientes", "GET", "/cases", 403, user="senescyt1")
        self.expect("SENESCYT no puede depositar otro tipo de documento", "POST",
                    f"/cases/{cid}/documents", 403, user="senescyt1",
                    body={"kind": "acta", "content": "acta ficticia"})
        self.expect("UAR no puede depositar resoluciones", "POST", f"/cases/{cid}/documents", 403,
                    user="uar1", body={"kind": "resolucion", "content": "x",
                                       "expected_hash": sha256(b"x").hexdigest()})
        code, copy, _ = self.http.call("GET", f"/cases/{cid}/provisional-copy", None,
                                       self.tokens["estudiante1"])
        self.check("Copia provisional marcada como no oficial", "valid_for_official_use=false y marca de agua",
                   f"HTTP {code} watermark={copy.get('watermark')!r} oficial={copy.get('valid_for_official_use')}",
                   code == 200 and copy.get("valid_for_official_use") is False
                   and "NO OFICIAL" in copy.get("watermark", ""))
        for name, extra, status in (
            ("firma inválida", {"signature_status": "FALLIDA"}, 422),
            ("certificado revocado", {"certificate_status": "REVOCADO"}, 422),
            ("certificado expirado", {"certificate_status": "EXPIRADO"}, 422),
        ):
            content = f"Resolución FICTICIA E2E - {name}"
            self.expect(f"Resolución con {name} rechazada", "POST", f"/cases/{cid}/documents", status,
                        user="senescyt1",
                        body={"kind": "resolucion", "content": content,
                              "expected_hash": sha256(content.encode()).hexdigest(), **extra})
        for name, extra, expected in (
            ("emisor no reconocido", {"issuer": "EMISOR_DESCONOCIDO"}, "PENDIENTE"),
            ("revocación pendiente", {"certificate_status": "PENDIENTE_REVOCACION"}, "PENDIENTE_REVOCACION"),
        ):
            content = f"Resolución FICTICIA E2E - {name}"
            code, resp, _ = self.http.call(
                "POST", f"/cases/{cid}/documents",
                {"kind": "resolucion", "content": content,
                 "expected_hash": sha256(content.encode()).hexdigest(), **extra},
                self.tokens["senescyt1"])
            status = (resp.get("document") or {}).get("verification_status") if isinstance(resp, dict) else None
            self.check(f"Resolución con {name} queda {expected} sin habilitar retiro",
                       f"HTTP 201, verificación={expected}, estado=EN_LEGALIZACION",
                       f"HTTP {code}, verificación={status}, estado={resp.get('state') if isinstance(resp, dict) else '-'}",
                       code == 201 and status == expected and resp.get("state") == "EN_LEGALIZACION")
            self.expect(f"Confirmación bloqueada tras {name}", "POST", f"/cases/{cid}/confirm", 409,
                        user="uar1")
        resp = self.deposit_valid_resolution(cid, "E7")
        self.check("Resolución simulada válida se marca como demo", "demo=true, PENDIENTE_CONFIRMACION_DEMO",
                   f"demo={resp.get('demo')}, state={resp.get('state')}, emisor=SENESCYT_TEST",
                   resp.get("demo") is True and resp.get("state") == "PENDIENTE_CONFIRMACION_DEMO")
        self.expect("Copia provisional retirada tras la legalización", "GET",
                    f"/cases/{cid}/provisional-copy", 410, user="estudiante1")
        code, resp = self.expect("UAR confirma disponibilidad (aviso simulado)", "POST",
                                 f"/cases/{cid}/confirm", 200, user="uar1")
        actions = self.history(cid)
        self.check("Aviso al estudiante registrado como canal simulado", "evento aviso_simulado",
                   f"eventos={actions}", "aviso_simulado" in actions)

    def run(self) -> int:
        steps = (self.setup, self.scenario_1_feriados, self.scenario_2_horarios,
                 self.scenario_3_retiro_personal, self.scenario_4_representante,
                 self.scenario_5_comprobante, self.scenario_6_verificacion,
                 self.scenario_7_institucional)
        for step in steps:
            try:
                step()
            except Exception as exc:  # registra el fallo y continúa con el siguiente escenario
                if self.current is not None:
                    self.current.error = f"{type(exc).__name__}: {exc}"
                print(f"  [ERROR] {type(exc).__name__}: {exc}")
        print("\n=== Resumen")
        for s in self.scenarios:
            passed = sum(c.ok for c in s.checks)
            print(f"{s.key} {s.status} ({passed}/{len(s.checks)} comprobaciones){' - ' + s.error if s.error else ''}")
        return 0 if all(s.status == "PASS" for s in self.scenarios) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", help="Ruta del JSON de resultados")
    parser.add_argument("--entorno-desechable", action="store_true",
                        help="Confirma que todo el proyecto Compose es desechable")
    args = parser.parse_args()
    if not args.entorno_desechable:
        print("Se requiere --entorno-desechable. No se ejecutaron pruebas.", file=sys.stderr)
        return 2
    try:
        validar_entorno(COMPOSE, BASE, S3_URL)
    except (ValueError, OSError, subprocess.SubprocessError, KeyError, IndexError) as exc:
        print(f"Entorno E2E no validado: {exc}", file=sys.stderr)
        return 2
    if not PASSWORD:
        print("Defina E2E_DEMO_PASSWORD", file=sys.stderr)
        return 2
    runner = Runner()
    started = datetime.now(timezone.utc).isoformat()
    code = runner.run()
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump({"started_at": started,
                       "finished_at": datetime.now(timezone.utc).isoformat(),
                       "base_url": BASE,
                       "scenarios": [{"key": s.key, "title": s.title, "status": s.status,
                                      "error": s.error,
                                      "checks": [c.__dict__ for c in s.checks]}
                                     for s in runner.scenarios]},
                      fh, ensure_ascii=False, indent=2)
    return code


if __name__ == "__main__":
    sys.exit(main())
