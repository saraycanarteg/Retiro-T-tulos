"""Reglas de revisión de la evidencia académica sintética."""
import pytest
from fastapi import HTTPException

from app.modules.demo_academics import CAREERS, demo_evidence, resolve_after_resubmission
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


def test_reingreso_demo_resuelve_solo_la_etapa_observada():
    career = CAREERS[0][0]
    pending = demo_evidence("estudiante2", career)
    resolved = resolve_after_resubmission(pending, "curricular")
    assert academic_status(resolved["curriculum"]) == "cumple"
    assert academic_status(pending["curriculum"]) == "pendiente"  # no muta la original
    assert resolve_after_resubmission(pending, "uar") is None

    missing = demo_evidence("estudiante.documentos", career)
    fixed = resolve_after_resubmission(missing, "uar")
    validate_approval(fixed, "uar", ["identidad", "historial", "acta"])

    assert resolve_after_resubmission(demo_evidence("estudiante1", career), "curricular") is None
    assert resolve_after_resubmission(demo_evidence("estudiante.sin-datos", career), "curricular") is None
    assert resolve_after_resubmission(None, "curricular") is None

