"""Reloj determinista centralizado para pruebas de calendario, plazos y vigencia."""
from datetime import datetime, timezone
import os

_override_now: datetime | None = None


def set_now(moment: datetime | None) -> None:
    """Fija o restaura el reloj en pruebas automatizadas."""
    global _override_now
    if moment is None:
        _override_now = None
        return
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    _override_now = moment.astimezone(timezone.utc)


def utc_now() -> datetime:
    """Retorna la fecha/hora UTC actual, respetando override de prueba o DEMO_NOW."""
    if _override_now is not None:
        return _override_now
    env_now = os.getenv("DEMO_NOW")
    if env_now:
        parsed = datetime.fromisoformat(env_now)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return datetime.now(timezone.utc)
