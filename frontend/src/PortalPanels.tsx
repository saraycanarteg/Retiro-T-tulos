import { useState } from 'react';
import { ActionForm } from './AdminView';
import type { Call } from './api';
import { actionText, type CaseData, lastChange, needsAction, type Role, prettyDate, sortForRole, stateName } from './domain';
import { Modal } from './shared';

export type PortalPanel = 'help' | 'updates' | 'account';

const roleHelp: Record<Role, string> = {
  estudiante: 'En Mi solicitud puedes consultar las etapas y los motivos de una corrección. En Agendar retiro puedes reservar, cambiar o cancelar un turno cuando la UAR confirme que tu título está listo.',
  director: 'En Resumen aparecen las solicitudes de las carreras que diriges. La UAR asigna los directores desde el catálogo de carreras; si no ves una solicitud que esperabas, pídele que confirme tu asignación. Las solicitudes marcadas como «Reenviada» incluyen la nota del estudiante y el motivo anterior.',
  uar: 'En Expedientes aparece primero lo que espera a la UAR; usa Todos para ver el resto o busca por ID. Durante la legalización copia el ID de la petición para enviarlo a SENESCYT. Agenda gestiona cupos, Calendario y sedes registra las reglas de atención y Carreras mantiene el catálogo habilitado por el CES y el director de cada carrera.',
  senescyt: 'Solicita a la UAR el ID de una petición en legalización. En Registrar resolución adjunta el PDF y su paquete de firma, si el servidor lo exige.',
};

export function PortalPanels({ panel, role, user, cases, onClose, reload, call, seenAt = 0, onOpenCase }: Readonly<{
  panel: PortalPanel; role: Role; user: string; cases: CaseData[]; onClose: () => void; reload: () => Promise<void>; call: Call;
  seenAt?: number; onOpenCase?: (item: CaseData) => void;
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
  const pending = sortForRole(role, cases.filter(item => needsAction(role, item)));
  const recent = cases.filter(item => !needsAction(role, item) && lastChange(item) > 0)
    .sort((left, right) => lastChange(right) - lastChange(left))
    .slice(0, 10);
  const who = (item: CaseData) => [item.career, role === 'estudiante' ? '' : item.student_username].filter(Boolean).join(' · ');
  const open = (item: CaseData) => onOpenCase && <button type="button" className="text-button" onClick={() => onOpenCase(item)}>Abrir</button>;
  return <Modal eyebrow="AVISOS" title="Pendientes y actividad" onClose={onClose} tour="updates">
    <p className="field-hint">El portal revisa los cambios cada minuto mientras está abierto. Aún no se envían avisos por correo.</p>
    <ActionForm label="Actualizar ahora" run={reload}/>
    <h3 className="subheading">Esperan una acción tuya</h3>
    {pending.length === 0 && <p>No tienes pendientes.</p>}
    <ul className="portal-updates">{pending.map(item => <li key={item.id} className={lastChange(item) > seenAt ? 'is-new' : ''}>
      <div><strong>{actionText(role, item)}</strong>{lastChange(item) > seenAt && <span className="table-badge">Nuevo</span>}
        <p>{who(item)} · {prettyDate(item.updated_at ?? item.created_at)}</p></div>{open(item)}
    </li>)}</ul>
    <h3 className="subheading">Actividad reciente</h3>
    {recent.length === 0 && <p>No hay otros cambios recientes.</p>}
    <ul className="portal-updates">{recent.map(item => <li key={item.id}>
      <div><strong>{stateName(item.state)}</strong><p>{who(item)} · {prettyDate(item.updated_at ?? item.created_at)}</p></div>{open(item)}
    </li>)}</ul>
  </Modal>;
}
