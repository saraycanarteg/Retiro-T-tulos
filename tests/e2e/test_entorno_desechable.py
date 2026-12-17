import json
import subprocess
import unittest
from unittest.mock import patch

from entorno_desechable import puerto_local, proyecto_desechable, validar_entorno


class EntornoDesechableTests(unittest.TestCase):
    def test_rechaza_proyecto_por_defecto_y_opciones_inesperadas(self):
        for compose in (["docker", "compose"], ["docker", "compose", "-p", "retiro"],
                        ["docker", "compose", "-p", "retiro-e2e-pr12demo", "-f", "otro.yml"]):
            with self.subTest(compose=compose), self.assertRaises(ValueError):
                proyecto_desechable(compose)
        self.assertEqual(proyecto_desechable(
            ["docker", "compose", "-p", "retiro-e2e-pr12demo"]), "retiro-e2e-pr12demo")

    def test_solo_admite_puertos_locales_explicitos(self):
        self.assertEqual(puerto_local("http://127.0.0.1:18080"), 18080)
        for url in ("http://localhost:18080", "http://example.com:18080",
                    "http://127.0.0.1", "http://127.0.0.1:18080/api"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                puerto_local(url)

    def test_rechaza_volumen_externo_antes_de_abrir_conexiones(self):
        config = {"name": "retiro-e2e-pr12demo", "volumes": {
            "pgdata": {"name": "datos-compartidos", "external": True}}}
        result = subprocess.CompletedProcess([], 0, json.dumps(config), "")
        with patch("entorno_desechable.subprocess.run", return_value=result) as run:
            with self.assertRaisesRegex(ValueError, "volúmenes"):
                validar_entorno(["docker", "compose", "-p", "retiro-e2e-pr12demo"],
                                "http://127.0.0.1:18080", "http://127.0.0.1:19009")
            self.assertEqual(run.call_count, 1)

    def test_rechaza_puerto_que_no_pertenece_al_proyecto(self):
        responses = [
            subprocess.CompletedProcess([], 0, json.dumps({"name": "retiro-e2e-pr12demo"}), ""),
            subprocess.CompletedProcess([], 0, "127.0.0.1:8080", ""),
        ]
        with patch("entorno_desechable.subprocess.run", side_effect=responses):
            with self.assertRaisesRegex(ValueError, "URL de web"):
                validar_entorno(["docker", "compose", "-p", "retiro-e2e-pr12demo"],
                                "http://127.0.0.1:18080", "http://127.0.0.1:19009")

    def test_acepta_proyecto_aislado_y_rechaza_backend_externo(self):
        project = "retiro-e2e-pr12demo"
        ids = {"backend": "a" * 12, "db": "b" * 12, "s3": "c" * 12}
        db_host = ["db"]

        def fake_run(args, **kwargs):
            if args[0:2] == ["docker", "inspect"]:
                service = next(name for name, cid in ids.items() if cid == args[2])
                env = [f"RETIRO_DB_URL=postgresql+psycopg://retiro@{db_host[0]}:5432/retiro",
                       "ESPE_S3_ENDPOINT=http://s3:8333"]
                value = json.dumps([{
                    "Config": {"Labels": {"com.docker.compose.project": project}, "Env": env},
                    "State": {"Running": True},
                    "Mounts": [{"Type": "volume", "Name": project + "_" + service, "RW": True}],
                }])
            elif "config" in args:
                value = json.dumps({"name": project, "volumes": {
                    "pgdata": {"name": project + "_pgdata"}}})
            elif "port" in args:
                value = "127.0.0.1:" + ("18080" if "web" in args else "19009")
            else:
                value = ids[args[-1]]
            return subprocess.CompletedProcess(args, 0, value, "")

        compose = ["docker", "compose", "-p", project]
        with patch("entorno_desechable.subprocess.run", side_effect=fake_run):
            validar_entorno(compose, "http://127.0.0.1:18080", "http://127.0.0.1:19009")
            db_host[0] = "base-externa"
            with self.assertRaisesRegex(ValueError, "backend debe usar"):
                validar_entorno(compose, "http://127.0.0.1:18080", "http://127.0.0.1:19009")


if __name__ == "__main__":
    unittest.main()
