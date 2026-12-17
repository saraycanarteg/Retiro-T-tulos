"""Reglas de revisión de la evidencia académica sintética."""
import pytest
from fastapi import HTTPException

from app.modules.demo_academics import CAREERS, demo_evidence
from app.modules.revision import academic_status, validate_approval


@pytest.mark.parametrize("username,status", [
    ("estudiante1", "cumple"),
    ("estudiante2", "pendiente"),
    ("estudiante.sin-datos", "sin_datos"),
    ("estudiante.documentos", "cumple"),
])
def test_estado_curricular_demo(username, status):
    evidence = demo_evidence(username, CAREERS[0][0])
    assert academic_status(evidence["curriculum"]) == status
    if status == "cumple":
        validate_approval(evidence, "curricular", [])
    else:
        with pytest.raises(HTTPException) as exc:
            validate_approval(evidence, "curricular", [])
        assert exc.value.status_code == 422


def test_cotejo_uar_requiere_todos_los_documentos_disponibles():
    evidence = demo_evidence("estudiante1", CAREERS[0][0])
    validate_approval(evidence, "uar", ["identidad", "historial", "acta"])
    with pytest.raises(HTTPException) as exc:
        validate_approval(evidence, "uar", ["identidad", "historial"])
    assert exc.value.status_code == 422
    missing = demo_evidence("estudiante.documentos", CAREERS[0][0])
    with pytest.raises(HTTPException) as exc:
        validate_approval(missing, "uar", ["identidad", "historial", "acta"])
    assert exc.value.status_code == 422


def test_catalogo_no_genera_datos_para_cuentas_o_carreras_desconocidas():
    assert demo_evidence("otra-cuenta", CAREERS[0][0]) is None
    assert demo_evidence("estudiante1", "Otra carrera") is None
