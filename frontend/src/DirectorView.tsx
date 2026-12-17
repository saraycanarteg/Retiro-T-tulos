import { useEffect, useRef, useState } from 'react';
import { Check, Clock3, FileText, ShieldCheck } from 'lucide-react';
import { type Call, errorMessage } from './api';
import { CurriculumEvidence } from './ReviewEvidence';
import { type CaseData, prettyDate, sortForRole, stateName } from './domain';
import { type Act, CaseTable, Metric, Modal, ReasonForm, ResubmissionNote } from './shared';

export function DirectorView({ cases, userId, busy, act, call, focus }: { cases: CaseData[]; userId: string; busy: boolean; act: Act; call: Call; focus?: { id: string } | null }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [details, setDetails] = useState<CaseData | null>(null);
  const [error, setError] = useState('');
  const selection = useRef(0);
  const selected = cases.find(c => c.id === selectedId);
  const select = (id: string | null) => {
    const current = ++selection.current;
    setSelectedId(id);
    setRejecting(false);
    setDetails(null);
    setError('');
    if (!id) return;
    void call<CaseData>(`/cases/${id}`).then(data => {
      if (current === selection.current) setDetails(data);
    }).catch(cause => {
      if (current === selection.current) setError(errorMessage(cause, 'No se pudo consultar la malla curricular.'));
    });
  };
  // Un aviso de la campana abre directamente la solicitud.
  useEffect(() => { if (focus) select(focus.id); }, [focus]);
  const academicStatus = details?.review_evidence?.academic_status;
  const canApprove = Boolean(details) && (academicStatus === undefined || academicStatus === 'cumple');
  const review = async (c: CaseData, approved: boolean, reason = '') => {
    const done = await act(async () => { await call(`/cases/${c.id}/review/curricular`, { approved, reason }); }, approved ? 'Cumplimiento curricular registrado.' : 'Impedimento registrado. El estudiante verá el motivo.');
    // Cerrar el modal deja visible el aviso de éxito, que se muestra en la página.
    if (done) select(null);
  };
  const pending = cases.filter(c => c.state === 'SOLICITADO').length;
  const firstPending = cases.find(c => c.state === 'SOLICITADO');
  return <>
    <div className="metric-grid"><Metric icon={<FileText size={19}/>} label="Expedientes de tu carrera" value={String(cases.length)} tone="blue"/><Metric icon={<Clock3 size={19}/>} label="Pendientes de revisión curricular" value={String(pending)} tone="yellow"/></div>
    {firstPending ? <section className="card director-review-callout"><span className="director-review-icon"><Clock3 size={21}/></span><div><strong>{pending} {pending === 1 ? 'solicitud espera' : 'solicitudes esperan'} tu revisión</strong><p>Abre una solicitud para ver las materias y requisitos que faltan en la malla.</p></div><button className="button button-primary" onClick={() => select(firstPending.id)}>Revisar una solicitud <span aria-hidden="true">→</span></button></section>
      : <section className="card director-review-callout director-review-clear"><span className="director-review-icon"><Check size={21}/></span><div><strong>No tienes revisiones pendientes</strong><p>Las nuevas solicitudes de tu carrera aparecerán aquí.</p></div></section>}
    <section className="card summary-card" data-tour="director-cases"><div className="section-heading"><div><h2>Revisión curricular</h2><p>Registra el cumplimiento o el impedimento de cada solicitud.</p></div></div>
      {cases.length ? <CaseTable cases={sortForRole('director', cases)} onSelect={c => select(c.id)}/> : <div className="empty-inline"><p>No tienes solicitudes por revisar. La UAR asigna los directores desde el catálogo de carreras; si esperabas ver alguna, pídele que confirme tu asignación. Tu identificador:</p><code className="case-id">{userId}</code></div>}
      {selected && <Modal eyebrow="REVISIÓN CURRICULAR" title={selected.career} className="curriculum-modal" onClose={() => select(null)} tour="director-review"><div className="uar-detail" data-tour="director-review"><div className="uar-detail-heading"><div><span className="case-id">{selected.id}</span>{selected.student_username && <h3>{selected.student_username}</h3>}<p>{stateName(selected.state)}</p></div></div>
        <div className="summary-fields"><div><span>Fecha de solicitud</span><strong>{prettyDate(selected.created_at)}</strong></div><div><span>Última actualización</span><strong>{prettyDate(selected.updated_at ?? selected.created_at)}</strong></div></div>
        {selected.resubmission && <ResubmissionNote data={selected.resubmission}/>}
        {details && <CurriculumEvidence evidence={details.review_evidence}/>}
        {!details && !error && <p role="status">Consultando la malla curricular…</p>}
        {error && <div className="alert error-alert" role="alert"><span>{error}</span><button type="button" onClick={() => select(selected.id)}>Reintentar</button></div>}
        {selected.reason && <p className="detail-note">Motivo registrado: {selected.reason}</p>}
        {selected.state !== 'SOLICITADO' ? <p className="detail-note">Este expediente no requiere una acción tuya.</p>
          : rejecting ? <ReasonForm label="Impedimento curricular" submitLabel="Registrar impedimento" placeholder="Describe qué requisito falta y cómo corregirlo" busy={busy} onCancel={() => setRejecting(false)} onSubmit={reason => void review(selected, false, reason)}/>
          : <>{details && !canApprove && <p className="field-hint approval-hint">{academicStatus === 'sin_datos'
            ? 'No hay datos de la malla de este estudiante, así que no se puede aprobar. Registra un impedimento o consulta a la UAR.'
            : 'No puedes aprobar mientras la malla tenga materias o requisitos pendientes. Registra un impedimento con lo que falta: cuando el estudiante lo complete y reenvíe la solicitud, la malla se actualizará.'}</p>}
            <div className="uar-actions"><button className="button button-outline" disabled={busy} onClick={() => setRejecting(true)}>Registrar impedimento</button><button className="button button-primary" disabled={busy || !canApprove} onClick={() => void review(selected, true)}><Check size={16}/> Cumple la malla curricular</button></div></>}
      </div></Modal>}
    </section>
    <div className="uar-policy"><ShieldCheck size={17}/><span><strong>Acceso por carrera.</strong> Solo ves los expedientes de las carreras que diriges. Este rol no carga archivos.</span></div>
  </>;
}
