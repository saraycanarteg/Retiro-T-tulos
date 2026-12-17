"""Matriz de autorización por rol, acción y propiedad del expediente.

La API en memoria de Alexander aplica estas mismas reglas con cabeceras demo;
este módulo las expresa como política reutilizable para la integración con
PostgreSQL (C6). Las transiciones de estado siguen viviendo en el servicio/API.
"""
from dataclasses import dataclass
from enum import Enum

ROLES = ("estudiante", "director", "uar", "senescyt")


class Accion(str, Enum):
    CREAR_SOLICITUD = "crear_solicitud"
    VER_EXPEDIENTE = "ver_expediente"
    REVISAR_CURRICULAR = "revisar_curricular"
    REVISAR_UAR = "revisar_uar"
    SUBIR_DOCUMENTO = "subir_documento"
    DEPOSITAR_RESOLUCION = "depositar_resolucion"
    CONFIRMAR_DISPONIBILIDAD = "confirmar_disponibilidad"
    GESTIONAR_CUPOS = "gestionar_cupos"
    LISTAR_CUPOS = "listar_cupos"
    AGENDAR = "agendar"
    ENTREGAR = "entregar"
    SUBIR_CONSTANCIA_ENTREGA = "subir_constancia_entrega"
    REINGRESAR = "reingresar"
    ASIGNAR_DIRECTOR = "asignar_director"
    GESTIONAR_CALENDARIO = "gestionar_calendario"
    GESTIONAR_SEDES = "gestionar_sedes"
    GESTIONAR_PERFILES_CRIPTO = "gestionar_perfiles_cripto"
    VERIFICAR_DOCUMENTO = "verificar_documento"
    DESCARGAR_DOCUMENTO = "descargar_documento"
    VERIFICAR_AUDITORIA = "verificar_auditoria"
    VER_CATALOGO = "ver_catalogo"
    GESTIONAR_CARRERAS = "gestionar_carreras"
    CANCELAR_CITA = "cancelar_cita"


@dataclass(frozen=True)
class Actor:
    id: str
    rol: str


class PermisoDenegado(PermissionError):
    """El actor no tiene permitida la acción o el expediente no es suyo."""


# Acciones que un estudiante solo puede ejecutar sobre su propio expediente.
ACCIONES_CON_PROPIEDAD = frozenset(
    {Accion.VER_EXPEDIENTE, Accion.AGENDAR, Accion.REINGRESAR, Accion.CANCELAR_CITA}
)

PERMISOS_POR_ROL: dict[str, frozenset[Accion]] = {
    "estudiante": frozenset(
        {
            Accion.CREAR_SOLICITUD,
            Accion.VER_EXPEDIENTE,
            Accion.LISTAR_CUPOS,
            Accion.AGENDAR,
            Accion.CANCELAR_CITA,
            Accion.REINGRESAR,
            Accion.VER_CATALOGO,
        }
    ),
    "director": frozenset(
        {
            Accion.VER_EXPEDIENTE,
            Accion.REVISAR_CURRICULAR,
            Accion.VER_CATALOGO,
        }
    ),
    "uar": frozenset(
        {
            Accion.VER_EXPEDIENTE,
            Accion.REVISAR_UAR,
            Accion.SUBIR_DOCUMENTO,
            Accion.CONFIRMAR_DISPONIBILIDAD,
            Accion.GESTIONAR_CUPOS,
            Accion.LISTAR_CUPOS,
            Accion.AGENDAR,
            Accion.CANCELAR_CITA,
            Accion.ENTREGAR,
            Accion.SUBIR_CONSTANCIA_ENTREGA,
            Accion.ASIGNAR_DIRECTOR,
            Accion.GESTIONAR_CALENDARIO,
            Accion.GESTIONAR_SEDES,
            Accion.GESTIONAR_PERFILES_CRIPTO,
            Accion.VERIFICAR_DOCUMENTO,
            Accion.DESCARGAR_DOCUMENTO,
            Accion.VERIFICAR_AUDITORIA,
            Accion.VER_CATALOGO,
            Accion.GESTIONAR_CARRERAS,
        }
    ),
    # El depósito externo es de escritura ciega: solo puede depositar resoluciones.
    "senescyt": frozenset({Accion.DEPOSITAR_RESOLUCION}),
}


def _normalizar_accion(accion: Accion | str) -> Accion:
    if isinstance(accion, Accion):
        return accion
    try:
        return Accion(accion)
    except ValueError as exc:
        raise ValueError(f"Acción desconocida: {accion!r}") from exc


def _validar_actor(actor: Actor) -> None:
    if actor.rol not in ROLES:
        raise ValueError(f"Rol desconocido: {actor.rol!r}")


def acciones_permitidas(rol: str) -> frozenset[Accion]:
    if rol not in PERMISOS_POR_ROL:
        raise ValueError(f"Rol desconocido: {rol!r}")
    return PERMISOS_POR_ROL[rol]


def puede(
    actor: Actor,
    accion: Accion | str,
    *,
    es_propietario: bool = False,
) -> bool:
    """True si el actor puede ejecutar la acción.

    Para acciones marcadas en ACCIONES_CON_PROPIEDAD, un estudiante necesita
    es_propietario=True. Director/UAR no dependen de la propiedad; el acceso de
    un estudiante a un expediente ajeno se traduce en 404 uniforme en la API.
    """
    _validar_actor(actor)
    accion_normalizada = _normalizar_accion(accion)
    if accion_normalizada not in PERMISOS_POR_ROL[actor.rol]:
        return False
    if (
        actor.rol == "estudiante"
        and accion_normalizada in ACCIONES_CON_PROPIEDAD
        and not es_propietario
    ):
        return False
    return True


def autorizar(
    actor: Actor,
    accion: Accion | str,
    *,
    es_propietario: bool = False,
) -> None:
    """Lanza PermisoDenegado si la acción no está permitida."""
    if not puede(actor, accion, es_propietario=es_propietario):
        raise PermisoDenegado(
            f"El rol {actor.rol!r} no puede ejecutar {accion!s} sobre este recurso"
        )
