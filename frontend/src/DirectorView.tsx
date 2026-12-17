import { useState } from 'react';
import { Check, Clock3, FileText, ShieldCheck, X } from 'lucide-react';
import type { Call } from './api';
import { type CaseData, prettyDate, stateName } from './domain';
import { type Act, CaseTable, Metric, ReasonForm } from './shared';

export function DirectorView({ cases, userId, busy, act, call }: { cases: CaseData[]; userId: string; busy: boolean; act: Act; call: Call }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const selected = cases.find(c => c.id === selectedId);
  const select = (id: string | null) => { setSelectedId(id); setRejecting(false); };
  const review = async (c: CaseData, approved: boolean, reason = '') => {
    const done = await act(async () => { await call(`/cases/${c.id}/review/curricular`, { approved, reason }); }, approved ? 'Cumplimiento curricular registrado.' : 'Impedimento registrado. El estudiante verá el motivo.');
    if (done) setRejecting(false);
  };
  const pending = cases.filter(c => c.state === 'SOLICITADO').length;
  return <>
    <div className="metric-grid"><Metric icon={<FileText size={19}/>} label="Expedientes de tu carrera" value={String(cases.length)} tone="blue"/><Metric icon={<Clock3 size={19}/>} label="Pendientes de revisión curricular" value={String(pending)} tone="yellow"/></div>
    <section className="card summary-card" data-tour="director-cases"><div className="section-heading"><div><h2>Revisión curricular</h2><p>Registra el cumplimiento o el impedimento de cada solicitud.</p></div></div>
      {cases.length ? <CaseTable cases={cases} onSelect={c => select(c.id)}/> : <div className="empty-inline"><p>No tienes expedientes asignados. Si tu carrera aún no está asignada, entrega este identificador a la UAR:</p><code className="case-id">{userId}</code></div>}
      {selected && <div className="uar-detail" data-tour="director-review"><div className="uar-detail-heading"><div><span className="case-id">{selected.id}</span><h3>{selected.career}</h3><p>{stateName(selected.state)}</p></div><button className="icon-button" onClick={() => select(null)} aria-label="Cerrar detalle"><X size={18}/></button></div>
        <div className="summary-fields"><div><span>Fecha de solicitud</span><strong>{prettyDate(selected.created_at)}</strong></div><div><span>Última actualización</span><strong>{prettyDate(selected.updated_at ?? selected.created_at)}</strong></div></div>
        {selected.reason && <p className="detail-note">Motivo registrado: {selected.reason}</p>}
        {selected.state !== 'SOLICITADO' ? <p className="detail-note">Este expediente no requiere una acción tuya.</p>
          : rejecting ? <ReasonForm label="Impedimento curricular" submitLabel="Registrar impedimento" placeholder="Describe qué requisito falta y cómo corregirlo" busy={busy} onCancel={() => setRejecting(false)} onSubmit={reason => void review(selected, false, reason)}/>
          : <div className="uar-actions"><button className="button button-outline" disabled={busy} onClick={() => setRejecting(true)}>Registrar impedimento</button><button className="button button-primary" disabled={busy} onClick={() => void review(selected, true)}><Check size={16}/> Cumple la malla curricular</button></div>}
      </div>}
    </section>
    <div className="uar-policy"><ShieldCheck size={17}/><span><strong>Acceso por carrera.</strong> Solo ves los expedientes de las carreras que diriges. Este rol no carga archivos.</span></div>
  </>;
}
