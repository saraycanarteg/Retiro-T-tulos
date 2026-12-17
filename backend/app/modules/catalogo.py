"""Catálogo de carreras y elegibilidad CES (RRA ESPE art. 247, RF-01).

Solo se emiten títulos de carreras aprobadas por el CES en estado `vigente` o
`no_vigente_habilitado` (carrera cerrada que conserva registro de títulos). El
catálogo inicial es de demostración; UREG/UAR lo mantiene con PUT /careers/{nombre}.
"""
from __future__ import annotations

from typing import Literal

from .demo_academics import CAREERS as CARRERAS_CON_EVIDENCIA

EstadoCES = Literal["vigente", "no_vigente_habilitado", "no_vigente"]
ESTADOS_CES: tuple[str, ...] = ("vigente", "no_vigente_habilitado", "no_vigente")
CES_ELEGIBLES = frozenset({"vigente", "no_vigente_habilitado"})

# Catálogo de demostración: las carreras con evidencia académica sintética más
# una carrera cerrada que conserva registro de títulos. No reemplaza el registro
# oficial del CES.
CARRERAS_DEMO: tuple[tuple[str, str], ...] = (
    *((nombre, "vigente") for nombre, *_ in CARRERAS_CON_EVIDENCIA),
    ("Ingeniería en Sistemas e Informática", "no_vigente_habilitado"),
)

MENSAJE_CARRERA_NO_REGISTRADA = "La carrera no está registrada en el catálogo institucional"
MENSAJE_CARRERA_NO_HABILITADA = (
    "La carrera no está habilitada por el CES para emitir títulos (RRA ESPE art. 247)"
)
MENSAJE_SOLICITUD_DUPLICADA = "Ya tienes una solicitud activa para esta carrera"


def es_elegible(ces_estado: str | None) -> bool:
    return ces_estado in CES_ELEGIBLES
