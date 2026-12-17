import { useState } from 'react';
import { ActionForm } from './AdminView';
import type { Call } from './api';
import { type CaseData, type Role, prettyDate, stateName } from './domain';
import { Modal } from './shared';

export type PortalPanel = 'help' | 'updates' | 'account';

const roleHelp: Record<Role, string> = {
  estudiante: 'En Mi solicitud puedes consultar las etapas y los motivos de una corrección. En Agendar retiro puedes reservar, cambiar o cancelar un turno cuando la UAR confirme que tu título está listo.',
  director: 'En Resumen aparecen las solicitudes de las carreras que diriges. La UAR asigna los directores desde el catálogo de carreras; si no ves una solicitud que esperabas, pídele que confirme tu asignación. Las solicitudes marcadas como «Reenviada» incluyen la nota del estudiante y el motivo anterior.',
  uar: 'En Expedientes puedes buscar por ID y abrir los documentos de cada petición. Agenda gestiona cupos, Calendario y sedes registra las reglas de atención y Carreras mantiene el catálogo habilitado por el CES y el director de cada carrera.',
  senescyt: 'Solicita a la UAR el ID de una petición en legalización. En Registrar resolución adjunta el PDF y su paquete de firma, si el servidor lo exige.',
};

export function PortalPanels({ panel, role, user, cases, onClose, reload, call }: Readonly<{
  panel: PortalPanel; role: Role; user: string; cases: CaseData[]; onClose: () => void; reload: () => Promise<void>; call: Call;
}>) {
  const [identity, setIdentity] = useState<{ id: string; rol: Role } | null>(null);
  if (panel === 'help') {
    return <Modal eyebrow="PORTAL DE TITULACIÓN" title="Centro de ayuda" onClose={onClose} tour="help">
      <details open><summary>¿Qué puedo hacer con mi perfil?</summary><p>{roleHelp[role]}</p></details>
      <details><summary>¿Dónde veo el avance?</summary><p>El expediente muestra la etapa actual. Tras el depósito de una resolución válida, la UAR confirma cuándo el título está listo para retiro.</p></details>
    </Modal>;
  }
  if (panel === 'account') {
    return <Modal eyebrow="SESIÓN" title="Mi cuenta" onClose={onClose} tour="account">
      <p>Usuario: <strong>{user}</strong></p>
      <ActionForm label="Consultar sesión" run={async () => { setIdentity(await call('/auth/me')); }}/>
      {identity && <div className="info-panel"><p>Rol activo: {identity.rol}</p><p>Identificador: <code>{identity.id}</code></p></div>}
    </Modal>;
  }
  const updates = cases.filter(item => item.updated_at || item.created_at)
    .sort((left, right) => Date.parse(right.updated_at ?? right.created_at ?? '') - Date.parse(left.updated_at ?? left.created_at ?? ''))
    .slice(0, 15);
  return <Modal eyebrow="EXPEDIENTES" title="Actividad reciente" onClose={onClose} tour="updates">
    <ActionForm label="Actualizar actividad" run={reload}/>
    {updates.length === 0 && <p>No hay expedientes para mostrar.</p>}
    <ul className="portal-updates">{updates.map(item => <li key={item.id}>
      <strong>{item.career} · {stateName(item.state)}</strong>
      <p>{item.id} · {prettyDate(item.updated_at ?? item.created_at)}</p>
    </li>)}</ul>
  </Modal>;
}
