"""Pruebas de la matriz de autorización por rol y propiedad (tarea C2)."""
import pytest

from app.modules.identidad.authz import (
    Accion,
    Actor,
    PermisoDenegado,
    acciones_permitidas,
    autorizar,
    puede,
)


def actor(rol, uid=None):
    return Actor(id=uid or rol, rol=rol)


def test_estudiante_solo_ve_y_agenda_su_expediente():
    estudiante = actor("estudiante", "est-1")
    assert puede(estudiante, Accion.CREAR_SOLICITUD)
    assert puede(estudiante, Accion.VER_EXPEDIENTE, es_propietario=True)
    assert not puede(estudiante, Accion.VER_EXPEDIENTE, es_propietario=False)
    assert puede(estudiante, Accion.AGENDAR, es_propietario=True)
    assert not puede(estudiante, Accion.AGENDAR, es_propietario=False)
    with pytest.raises(PermisoDenegado):
        autorizar(estudiante, Accion.VER_EXPEDIENTE, es_propietario=False)


def test_director_revisa_curriculo_pero_no_sube_archivos_ni_confirma():
    director = actor("director", "dir-1")
    assert puede(director, Accion.VER_EXPEDIENTE)
    assert puede(director, Accion.REVISAR_CURRICULAR)
    assert not puede(director, Accion.REVISAR_UAR)
    assert not puede(director, Accion.SUBIR_DOCUMENTO)
    assert not puede(director, Accion.CONFIRMAR_DISPONIBILIDAD)
    assert not puede(director, Accion.ENTREGAR)


def test_uar_gestiona_revision_carga_confirmacion_agenda_y_entrega():
    uar = actor("uar", "uar-1")
    for accion in (
        Accion.VER_EXPEDIENTE,
        Accion.REVISAR_UAR,
        Accion.SUBIR_DOCUMENTO,
        Accion.CONFIRMAR_DISPONIBILIDAD,
        Accion.GESTIONAR_CUPOS,
        Accion.LISTAR_CUPOS,
        Accion.AGENDAR,
        Accion.ENTREGAR,
        Accion.SUBIR_CONSTANCIA_ENTREGA,
    ):
        assert puede(uar, accion), accion
    # UAR no revisa currículo ni deposita resoluciones de SENESCYT.
    assert not puede(uar, Accion.REVISAR_CURRICULAR)
    assert not puede(uar, Accion.DEPOSITAR_RESOLUCION)
    assert not puede(uar, Accion.CREAR_SOLICITUD)


def test_senescyt_solo_deposita_resolucion_sin_leer_expedientes():
    externo = actor("senescyt", "senescyt-1")
    assert puede(externo, Accion.DEPOSITAR_RESOLUCION)
    assert acciones_permitidas("senescyt") == frozenset(
        {Accion.DEPOSITAR_RESOLUCION}
    )
    for accion in (
        Accion.VER_EXPEDIENTE,
        Accion.SUBIR_DOCUMENTO,
        Accion.REVISAR_UAR,
        Accion.CONFIRMAR_DISPONIBILIDAD,
        Accion.AGENDAR,
        Accion.ENTREGAR,
    ):
        assert not puede(externo, accion), accion
    with pytest.raises(PermisoDenegado):
        autorizar(externo, Accion.VER_EXPEDIENTE)


def test_roles_y_acciones_desconocidas_fallan_explicitamente():
    with pytest.raises(ValueError):
        acciones_permitidas("superadmin")
    with pytest.raises(ValueError):
        puede(Actor(id="x", rol="superadmin"), Accion.VER_EXPEDIENTE)
    with pytest.raises(ValueError):
        puede(actor("estudiante"), "accion_inexistente")
