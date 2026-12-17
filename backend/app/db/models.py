"""Modelo relacional propuesto para el prototipo (tarea C1).

Los nombres de estados y roles replican el contrato vigente de backend/app/main.py.
Las restricciones críticas viven en PostgreSQL; la API solo las complementa.
"""
from sqlalchemy import (
    BigInteger,
    Boolean,
    CHAR,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base

ROLES = ("estudiante", "director", "uar", "senescyt")
ESTADOS_EXPEDIENTE = (
    "SOLICITADO",
    "CURRICULO_APROBADO",
    "EN_LEGALIZACION",
    "PENDIENTE_CONFIRMACION_DEMO",
    "LISTO_PARA_RETIRO",
    "TURNO_AGENDADO",
    "PENDIENTE_CONSTANCIA_ENTREGA",
    "ENTREGADO",
    "DETENIDO",
)
TIPOS_DOCUMENTO = (
    "certificado",
    "libro",
    "acta",
    "nomina",
    "resolucion",
    "constancia_entrega",
)
ROLES_EMISOR = ("uar", "senescyt", "sistema")
ESTADOS_VERIFICACION = (
    "NO_APLICA",
    "PENDIENTE",
    "VALIDA",
    "FALLIDA",
    "PENDIENTE_REVOCACION",
)


def _in(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


class Usuario(Base):
    __tablename__ = "usuarios"
    __table_args__ = (
        CheckConstraint("length(btrim(usuario)) > 0", name="usuario_no_vacio"),
        {"schema": "identidad"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    usuario: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    nombre_visible: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    correo: Mapped[str | None] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class RolAsignado(Base):
    __tablename__ = "roles_asignados"
    __table_args__ = (
        CheckConstraint(_in("rol", ROLES), name="rol_valido"),
        {"schema": "identidad"},
    )

    usuario_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="CASCADE"), primary_key=True
    )
    rol: Mapped[str] = mapped_column(String(20), primary_key=True)


class Sesion(Base):
    __tablename__ = "sesiones"
    __table_args__ = (
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash_hex"),
        CheckConstraint("expira_en > creado_en", name="expiracion_posterior"),
        Index("ix_sesiones_usuario", "usuario_id"),
        {"schema": "identidad"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    usuario_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True, nullable=False)
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    expira_en: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False)
    revocada_en: Mapped[object | None] = mapped_column(DateTime(timezone=True))


class Carrera(Base):
    __tablename__ = "carreras"
    __table_args__ = (
        CheckConstraint("length(btrim(nombre)) > 0", name="nombre_no_vacio"),
        CheckConstraint(
            _in("ces_estado", ("vigente", "no_vigente_habilitado", "no_vigente")),
            name="ces_estado_valido",
        ),
        Index("ix_carreras_director_id", "director_id"),
        {"schema": "expedientes"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    nombre: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    ces_estado: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=text("'vigente'")
    )
    director_id: Mapped[object | None] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="SET NULL")
    )
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Expediente(Base):
    __tablename__ = "expedientes"
    __table_args__ = (
        CheckConstraint(_in("estado", ESTADOS_EXPEDIENTE), name="estado_valido"),
        CheckConstraint("version >= 1", name="version_positiva"),
        Index("ix_expedientes_estudiante_estado", "estudiante_id", "estado"),
        Index("ix_expedientes_carrera_estado", "carrera_id", "estado"),
        {"schema": "expedientes"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    estudiante_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="RESTRICT"), nullable=False
    )
    carrera_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("expedientes.carreras.id", ondelete="RESTRICT"), nullable=False
    )
    estado: Mapped[str] = mapped_column(
        String(40), nullable=False, server_default=text("'SOLICITADO'")
    )
    motivo: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    evidencia_revision: Mapped[dict | None] = mapped_column(JSONB)
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    actualizado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Revision(Base):
    __tablename__ = "revisiones"
    __table_args__ = (
        CheckConstraint(_in("etapa", ("curricular", "uar")), name="etapa_valida"),
        CheckConstraint(
            "aprobado OR length(btrim(motivo)) > 0", name="impedimento_con_motivo"
        ),
        Index("ix_revisiones_expediente_fecha", "expediente_id", "creado_en"),
        {"schema": "expedientes"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    expediente_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("expedientes.expedientes.id", ondelete="CASCADE"), nullable=False
    )
    etapa: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="RESTRICT"), nullable=False
    )
    aprobado: Mapped[bool] = mapped_column(Boolean, nullable=False)
    motivo: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Documento(Base):
    __tablename__ = "documentos"
    __table_args__ = (
        CheckConstraint(_in("tipo", TIPOS_DOCUMENTO), name="tipo_valido"),
        CheckConstraint("version >= 1", name="version_positiva"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_hex"),
        CheckConstraint(
            "storage_key IS NULL OR length(btrim(storage_key)) > 0",
            name="storage_key_no_vacio",
        ),
        CheckConstraint(_in("emisor_rol", ROLES_EMISOR), name="emisor_rol_valido"),
        CheckConstraint(
            "(tipo = 'resolucion' AND emisor_rol = 'senescyt') OR "
            "(tipo <> 'resolucion' AND emisor_rol IN ('uar', 'sistema'))",
            name="emisor_por_tipo",
        ),
        CheckConstraint(
            _in("estado_verificacion", ESTADOS_VERIFICACION),
            name="estado_verificacion_valido",
        ),
        UniqueConstraint("expediente_id", "tipo", "version", name="uq_documento_version"),
        UniqueConstraint("expediente_id", "tipo", "sha256", name="uq_documento_hash"),
        Index("ix_documentos_expediente_tipo", "expediente_id", "tipo"),
        {"schema": "expedientes"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    expediente_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("expedientes.expedientes.id", ondelete="CASCADE"), nullable=False
    )
    tipo: Mapped[str] = mapped_column(String(24), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    nombre_archivo: Mapped[str] = mapped_column(
        String(180), nullable=False, server_default=text("''")
    )
    media_type: Mapped[str] = mapped_column(
        String(100), nullable=False, server_default=text("'text/plain'")
    )
    storage_key: Mapped[str | None] = mapped_column(String(512))
    emisor_rol: Mapped[str] = mapped_column(String(16), nullable=False)
    emisor_id: Mapped[str] = mapped_column(String(120), nullable=False)
    estado_verificacion: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'NO_APLICA'")
    )
    detalle_verificacion: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict
    )
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Sede(Base):
    __tablename__ = "sedes"
    __table_args__ = (
        CheckConstraint("length(btrim(nombre)) > 0", name="nombre_no_vacio"),
        CheckConstraint(
            "hora_apertura >= TIME '07:00:00' AND hora_cierre <= TIME '16:00:00' "
            "AND hora_apertura < hora_cierre",
            name="horario_dentro_de_jornada",
        ),
        {"schema": "agenda"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    nombre: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    provincia: Mapped[str] = mapped_column(
        String(80), nullable=False, server_default=text("''")
    )
    canton: Mapped[str] = mapped_column(
        String(80), nullable=False, server_default=text("''")
    )
    zona_horaria: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default=text("'America/Guayaquil'")
    )
    hora_apertura: Mapped[object] = mapped_column(
        Time, nullable=False, server_default=text("TIME '07:00:00'")
    )
    hora_cierre: Mapped[object] = mapped_column(
        Time, nullable=False, server_default=text("TIME '16:00:00'")
    )
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class CalendarioVersion(Base):
    __tablename__ = "calendario_versiones"
    __table_args__ = (
        CheckConstraint("anio BETWEEN 2020 AND 2100", name="anio_valido"),
        CheckConstraint("version >= 1", name="version_positiva"),
        CheckConstraint(
            _in("estado", ("borrador", "vigente", "reemplazado")),
            name="estado_valido",
        ),
        CheckConstraint("length(btrim(fuente)) > 0", name="fuente_no_vacia"),
        CheckConstraint(
            "estado <> 'vigente' OR (publicado_por IS NOT NULL AND publicado_en IS NOT NULL)",
            name="vigente_con_publicacion",
        ),
        UniqueConstraint("anio", "version", name="uq_calendario_anio_version"),
        Index(
            "uq_calendario_vigente_por_anio",
            "anio",
            unique=True,
            postgresql_where=text("estado = 'vigente'"),
        ),
        {"schema": "agenda"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    anio: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    estado: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'borrador'")
    )
    fuente: Mapped[str] = mapped_column(Text, nullable=False)
    creado_por: Mapped[object | None] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="SET NULL")
    )
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    publicado_por: Mapped[object | None] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="SET NULL")
    )
    publicado_en: Mapped[object | None] = mapped_column(DateTime(timezone=True))


class Feriado(Base):
    __tablename__ = "feriados"
    __table_args__ = (
        CheckConstraint(
            _in(
                "tipo",
                ("nacional", "traslado", "local", "cierre_institucional"),
            ),
            name="tipo_valido",
        ),
        CheckConstraint(
            _in("ambito", ("nacional", "provincia", "canton", "sede")),
            name="ambito_valido",
        ),
        CheckConstraint("length(btrim(motivo)) > 0", name="motivo_no_vacio"),
        CheckConstraint("length(btrim(fuente)) > 0", name="fuente_no_vacia"),
        CheckConstraint(
            "(tipo IN ('nacional', 'traslado') AND ambito = 'nacional' "
            "AND provincia IS NULL AND canton IS NULL AND sede_id IS NULL) OR "
            "(tipo = 'local' AND ambito = 'provincia' AND provincia IS NOT NULL "
            "AND canton IS NULL AND sede_id IS NULL) OR "
            "(tipo = 'local' AND ambito = 'canton' AND provincia IS NOT NULL "
            "AND canton IS NOT NULL AND sede_id IS NULL) OR "
            "(tipo = 'cierre_institucional' AND ambito = 'sede' "
            "AND sede_id IS NOT NULL AND provincia IS NULL AND canton IS NULL)",
            name="ambito_coherente",
        ),
        Index("ix_feriados_version_fecha", "version_id", "fecha"),
        {"schema": "agenda"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    version_id: Mapped[object] = mapped_column(
        Uuid,
        ForeignKey("agenda.calendario_versiones.id", ondelete="CASCADE"),
        nullable=False,
    )
    fecha: Mapped[object] = mapped_column(Date, nullable=False)
    tipo: Mapped[str] = mapped_column(String(24), nullable=False)
    ambito: Mapped[str] = mapped_column(String(16), nullable=False)
    provincia: Mapped[str | None] = mapped_column(String(80))
    canton: Mapped[str | None] = mapped_column(String(80))
    sede_id: Mapped[object | None] = mapped_column(
        Uuid, ForeignKey("agenda.sedes.id", ondelete="CASCADE")
    )
    motivo: Mapped[str] = mapped_column(String(200), nullable=False)
    fuente: Mapped[str] = mapped_column(String(200), nullable=False)


class Cupo(Base):
    __tablename__ = "cupos"
    __table_args__ = (
        CheckConstraint("length(btrim(id)) BETWEEN 1 AND 80", name="id_valido"),
        CheckConstraint("duracion_minutos BETWEEN 15 AND 240", name="duracion_valida"),
        Index("ix_cupos_sede_inicio", "sede_id", "inicia_en"),
        {"schema": "agenda"},
    )

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    sede_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("agenda.sedes.id", ondelete="RESTRICT"), nullable=False
    )
    inicia_en: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False)
    duracion_minutos: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("60")
    )
    creado_por: Mapped[object | None] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="SET NULL")
    )
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Cierre(Base):
    __tablename__ = "cierres"
    __table_args__ = (
        CheckConstraint("length(btrim(motivo)) > 0", name="motivo_no_vacio"),
        CheckConstraint("length(btrim(fuente)) > 0", name="fuente_no_vacia"),
        UniqueConstraint("dia", "sede_id", name="uq_cierre_dia_sede"),
        {"schema": "agenda"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    dia: Mapped[object] = mapped_column(Date, nullable=False)
    sede_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("agenda.sedes.id", ondelete="RESTRICT"), nullable=False
    )
    motivo: Mapped[str] = mapped_column(String(200), nullable=False)
    fuente: Mapped[str] = mapped_column(
        String(200), nullable=False, server_default=text("'manual'")
    )
    creado_por: Mapped[object | None] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="SET NULL")
    )
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Cita(Base):
    __tablename__ = "citas"
    __table_args__ = (
        CheckConstraint(
            _in("estado", ("ACTIVA", "REAGENDADA", "COMPLETADA", "CANCELADA")),
            name="estado_valido",
        ),
        Index(
            "uq_citas_expediente_activa",
            "expediente_id",
            unique=True,
            postgresql_where=text("estado = 'ACTIVA'"),
        ),
        Index(
            "uq_citas_cupo_activo",
            "cupo_id",
            unique=True,
            postgresql_where=text("estado = 'ACTIVA'"),
        ),
        {"schema": "agenda"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    expediente_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("expedientes.expedientes.id", ondelete="CASCADE"), nullable=False
    )
    cupo_id: Mapped[str] = mapped_column(
        String(80), ForeignKey("agenda.cupos.id", ondelete="RESTRICT"), nullable=False
    )
    estado: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'ACTIVA'")
    )
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Reagendamiento(Base):
    __tablename__ = "reagendamientos"
    __table_args__ = (
        CheckConstraint("length(btrim(motivo)) > 0", name="motivo_no_vacio"),
        CheckConstraint(
            "cupo_anterior_id <> cupo_nuevo_id", name="cupos_distintos"
        ),
        {"schema": "agenda"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    expediente_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("expedientes.expedientes.id", ondelete="CASCADE"), nullable=False
    )
    cita_anterior_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("agenda.citas.id", ondelete="RESTRICT"), nullable=False
    )
    cupo_anterior_id: Mapped[str] = mapped_column(
        String(80), ForeignKey("agenda.cupos.id", ondelete="RESTRICT"), nullable=False
    )
    cupo_nuevo_id: Mapped[str] = mapped_column(
        String(80), ForeignKey("agenda.cupos.id", ondelete="RESTRICT"), nullable=False
    )
    actor_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="RESTRICT"), nullable=False
    )
    motivo: Mapped[str] = mapped_column(String(500), nullable=False)
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Entrega(Base):
    __tablename__ = "entregas"
    __table_args__ = (
        CheckConstraint(_in("receptor", ("estudiante", "familiar")), name="receptor_valido"),
        CheckConstraint("identidad_verificada IS TRUE", name="identidad_verificada"),
        CheckConstraint(
            "receptor <> 'estudiante' OR certificado_documento_id IS NULL",
            name="estudiante_sin_constancia",
        ),
        {"schema": "expedientes"},
    )

    id: Mapped[object] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    expediente_id: Mapped[object] = mapped_column(
        Uuid,
        ForeignKey("expedientes.expedientes.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    cita_id: Mapped[object] = mapped_column(
        Uuid,
        ForeignKey("agenda.citas.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    ureg_actor_id: Mapped[object] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="RESTRICT"), nullable=False
    )
    receptor: Mapped[str] = mapped_column(String(20), nullable=False)
    identidad_verificada: Mapped[bool] = mapped_column(Boolean, nullable=False)
    certificado_documento_id: Mapped[object | None] = mapped_column(
        Uuid, ForeignKey("expedientes.documentos.id", ondelete="RESTRICT")
    )
    entregado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class PerfilCriptografico(Base):
    __tablename__ = "perfiles_criptograficos"
    __table_args__ = (
        CheckConstraint("profile_id ~ '^[a-z0-9-]+$'", name="profile_id_valido"),
        CheckConstraint(
            _in("estado", ("draft", "active", "deprecated", "revoked")),
            name="estado_valido",
        ),
        CheckConstraint(
            "aprobado_por IS NULL OR creado_por IS NULL OR creado_por <> aprobado_por",
            name="aprobacion_dual",
        ),
        Index(
            "uq_perfil_cripto_activo",
            "estado",
            unique=True,
            postgresql_where=text("estado = 'active'"),
        ),
        {"schema": "expedientes"},
    )

    profile_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    estado: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'draft'")
    )
    definicion: Mapped[dict] = mapped_column(JSONB, nullable=False)
    creado_por: Mapped[object | None] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="SET NULL")
    )
    aprobado_por: Mapped[object | None] = mapped_column(
        Uuid, ForeignKey("identidad.usuarios.id", ondelete="SET NULL")
    )
    creado_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    activado_en: Mapped[object | None] = mapped_column(DateTime(timezone=True))
    revocado_en: Mapped[object | None] = mapped_column(DateTime(timezone=True))


class EventoAuditoria(Base):
    __tablename__ = "eventos"
    __table_args__ = (
        CheckConstraint("length(btrim(tipo)) > 0", name="tipo_no_vacio"),
        CheckConstraint(
            _in("actor_rol", ("estudiante", "director", "uar", "senescyt", "sistema")),
            name="actor_rol_valido",
        ),
        CheckConstraint("prev_hash ~ '^[0-9a-f]{64}$'", name="prev_hash_hex"),
        CheckConstraint("event_hash ~ '^[0-9a-f]{64}$'", name="event_hash_hex"),
        Index("ix_eventos_expediente_fecha", "expediente_id", "ocurrido_en"),
        {"schema": "auditoria"},
    )

    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[object] = mapped_column(
        Uuid, nullable=False, unique=True, server_default=text("gen_random_uuid()")
    )
    expediente_id: Mapped[object | None] = mapped_column(
        Uuid, ForeignKey("expedientes.expedientes.id", ondelete="RESTRICT")
    )
    tipo: Mapped[str] = mapped_column(String(80), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(120), nullable=False)
    actor_rol: Mapped[str] = mapped_column(String(20), nullable=False)
    correlacion_id: Mapped[object | None] = mapped_column(Uuid)
    datos: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict
    )
    ocurrido_en: Mapped[object] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    prev_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
