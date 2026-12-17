import { type FormEvent, useEffect, useId, useRef, useState } from 'react';
import { Activity, ArrowDownToLine, CalendarDays, Check, Clock3, Copy, FileText, Plus, Search, ShieldCheck, X } from 'lucide-react';
import { ApiError, asList, type Call, errorMessage, pdfToBase64 } from './api';
import { CaseDocuments } from './CaseDocuments';
import { DocumentChecklist } from './ReviewEvidence';
import { type CancellationKind, cancellationReason, type Career, type CaseData, detainedStageNames, needsAction, prettyDate, type Recipient, type Slot, sortForRole, stateName } from './domain';
import { type Act, AppointmentCard, appointmentStarted, BookingForm, CaseTable, Metric, ReasonForm, ResubmissionNote, useNow } from './shared';

type Props = { page: string; cases: CaseData[]; slots: Slot[]; busy: boolean; act: Act; call: Call; setError: (message: string) => void; refreshSlots: () => Promise<void>; download: (caseId: string, documentId: string, name: string) => Promise<void>; downloadProvisional: (caseId: string) => Promise<void>; focus?: { id: string } | null; onNavigate: (page: string) => void };
const deliveryStates = ['TURNO_AGENDADO', 'PENDIENTE_CONSTANCIA_ENTREGA'];
const queues = [
  { label: 'Todas las etapas', states: [] },
  { label: 'Revisión', states: ['SOLICITADO', 'CURRICULO_APROBADO', 'DETENIDO'] },
  { label: 'Legalización', states: ['EN_LEGALIZACION', 'PENDIENTE_CONFIRMACION_DEMO'] },
  { label: 'Retiro y entrega', states: ['LISTO_PARA_RETIRO', ...deliveryStates] },
  { label: 'Finalizados', states: ['ENTREGADO'] },
];

export function UarView({ page, cases, slots, busy, act, call, setError, refreshSlots, download, downloadProvisional, focus, onNavigate }: Props) {
  const [search, setSearch] = useState('');
  const [queue, setQueue] = useState(0);
  const [showAll, setShowAll] = useState(false);
  const detailBox = useRef<HTMLDivElement>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [fetched, setFetched] = useState<CaseData | null>(null);
  const [detailError, setDetailError] = useState('');
  const selection = useRef(0);
  const selected = cases.find(c => c.id === selectedId) ?? (fetched?.id === selectedId ? fetched : null);
  const select = (c: CaseData, loaded = false) => {
    const current = ++selection.current;
    setSelectedId(c.id);
    setFetched(loaded ? c : null);
    setDetailError('');
    if (loaded) return;
    void call<CaseData>(`/cases/${c.id}`).then(detail => {
      if (current === selection.current) setFetched(detail);
    }).catch(error => {
      if (current === selection.current) setDetailError(errorMessage(error, 'No se pudo consultar la evidencia documental.'));
    });
  };
  // Un aviso de la campana abre directamente el expediente.
  useEffect(() => { const target = focus && cases.find(c => c.id === focus.id); if (target) select(target); }, [focus]);
  // El detalle se abre debajo de la tabla: se lleva la vista hasta él.
  useEffect(() => { if (selectedId) detailBox.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' }); }, [selectedId]);
  // El listado trae como máximo 200 expedientes: se relee el seleccionado por si no está incluido.
  const run = (c: CaseData, work: () => Promise<unknown>, success: string) => act(async () => { await work(); setFetched(await call<CaseData>(`/cases/${c.id}`)); }, success);
  const loadedDetails = Boolean(selected && fetched?.id === selected.id);
  const documentsData = selected && (loadedDetails ? { ...fetched, ...selected } : selected);
  const detail = selected && documentsData && <CaseDetail key={`${selected.id}-${selected.state}-${selected.appointment ?? ''}`}
    data={documentsData} slots={slots} busy={busy} call={call} run={run} loaded={loadedDetails}
    error={detailError} onRetry={() => select(selected)} onClose={() => { selection.current += 1; setSelectedId(null); }} onAgenda={() => onNavigate('Agenda')}/>;
  const documents = selected && documentsData && <CaseDocuments key={selected.id} data={documentsData}
    call={call} download={download} downloadProvisional={downloadProvisional}
    reload={async () => { setFetched(await call<CaseData>(`/cases/${selected.id}`)); }}/>;

  if (page === 'Agenda') return <><PublishSlot busy={busy} act={act} call={call} refreshSlots={refreshSlots}/>
    <section className="card summary-card"><div className="section-heading"><div><h2>Turnos disponibles</h2><p>Turnos publicados que ningún estudiante ha reservado.</p></div><button className="button button-outline" onClick={() => void refreshSlots()}><Activity size={16}/> Actualizar</button></div>{slots.length ? <div className="table-wrap"><table><thead><tr><th>Fecha y hora</th><th>Sede</th><th>Duración</th></tr></thead><tbody>{slots.map(s => <tr key={s.id}><td>{prettyDate(s.starts_at)}</td><td>{s.site}</td><td>{s.duration_minutes} min</td></tr>)}</tbody></table></div> : <div className="empty-inline">No hay turnos disponibles en este momento.</div>}</section></>;

  if (page === 'Entregas') return <section className="card summary-card"><div className="section-heading"><div><h2>Entregas pendientes</h2><p>Verifica la identidad antes de confirmar cualquier entrega.</p></div></div><CaseTable cases={sortForRole('uar', cases.filter(c => deliveryStates.includes(c.state)))} onSelect={select} appointmentColumn/><div ref={detailBox}>{selected && deliveryStates.includes(selected.state) && <>{detail}{documents}</>}</div></section>;

  const query = search.trim().toLowerCase();
  const pending = cases.filter(c => needsAction('uar', c));
  // En «Todas las etapas» se muestran primero los que esperan a la UAR; una búsqueda recorre todos.
  const inQueue = cases.filter(c => !queues[queue].states.length || queues[queue].states.includes(c.state));
  const onlyPending = queue === 0 && !showAll && !query && pending.length > 0;
  const filtered = sortForRole('uar', (onlyPending ? pending : inQueue).filter(c => `${c.id} ${c.career} ${c.student_username ?? ''}`.toLowerCase().includes(query)));
  const find = (event: FormEvent) => { event.preventDefault(); if (!search.trim()) return; if (filtered.length) { select(filtered[0]); return; } void call<CaseData>(`/cases/${encodeURIComponent(search.trim())}`).then(result => { setQueue(0); select(result, true); }).catch(error => setError(errorMessage(error, 'No se encontró el expediente.'))); };
  return <><div className="metric-grid"><Metric icon={<FileText size={19}/>} label="Expedientes activos" value={String(cases.filter(c => c.state !== 'ENTREGADO').length)} tone="blue"/><Metric icon={<Clock3 size={19}/>} label="Pendientes de revisión" value={String(cases.filter(c => ['CURRICULO_APROBADO', 'PENDIENTE_CONFIRMACION_DEMO'].includes(c.state)).length)} tone="yellow"/><Metric icon={<CalendarDays size={19}/>} label="Turnos disponibles" value={String(slots.length)} tone="green"/></div>
    <section className="card summary-card"><div className="section-heading"><div><h2>{page === 'Expedientes' ? 'Expedientes' : 'Trámites recientes'}</h2><p>Revisa el estado y gestiona cada trámite.</p></div><form className="search-box" role="search" onSubmit={find}><Search size={17}/><input value={search} onChange={e => setSearch(e.target.value)} aria-label="Buscar expedientes" placeholder="Expediente, estudiante o carrera"/></form></div><label className="field-label" htmlFor="uar-queue">Etapa del trámite</label>
      <select id="uar-queue" className="form-control uar-queue-filter" value={queue} onChange={event => {
        setQueue(Number(event.target.value)); selection.current += 1; setSelectedId(null); setFetched(null); setDetailError('');
      }}>{queues.map((item, index) => <option key={item.label} value={index}>{item.label}</option>)}</select>
      {queue === 0 && pending.length > 0 && !query && <div className="list-filter" role="group" aria-label="Filtrar expedientes"><button type="button" className={`chip ${onlyPending ? 'active' : ''}`} aria-pressed={onlyPending} onClick={() => setShowAll(false)}>Por atender ({pending.length})</button><button type="button" className={`chip ${onlyPending ? '' : 'active'}`} aria-pressed={!onlyPending} onClick={() => setShowAll(true)}>Todos ({cases.length})</button></div>}
      {filtered.length ? <CaseTable cases={filtered} onSelect={select}/> : <p className="empty-inline">No hay expedientes que coincidan con esta etapa y búsqueda.</p>}
      <div ref={detailBox}>{detail}{documents}</div></section>
    <div className="uar-policy"><ShieldCheck size={17}/><span><strong>Acceso por rol activo.</strong> Las acciones disponibles dependen del estado del expediente. Verifica identidad y autorización antes de registrar una entrega.</span></div></>;
}

type Run = (c: CaseData, work: () => Promise<unknown>, success: string) => Promise<boolean>;
function CaseDetail({ data, slots, busy, call, run, loaded, error, onRetry, onClose, onAgenda }: {
  data: CaseData; slots: Slot[]; busy: boolean; call: Call; run: Run; loaded: boolean;
  error: string; onRetry: () => void; onClose: () => void; onAgenda: () => void;
}) {
  const [panel, setPanel] = useState<'correct' | 'reschedule' | 'cancel' | 'no-show' | 'confirm' | null>(null);
  const [checked, setChecked] = useState<ReadonlySet<string>>(new Set());
  const now = useNow();
  const evidence = data.review_evidence;
  const docs = evidence?.documents;
  const canApprove = loaded && (!docs || (docs.length > 0 && docs.every(item => item.status === 'disponible' && checked.has(item.id))));
  const toggle = (id: string, isChecked: boolean) => {
    setChecked(previous => {
      const next = new Set(previous);
      if (isChecked) next.add(id); else next.delete(id);
      return next;
    });
  };
  const post = (action: string, body: unknown, success: string) => void run(data, () => call(`/cases/${data.id}/${action}`, body), success);
  return <div className="uar-detail" data-tour="uar-case-detail"><div className="uar-detail-heading"><div><span className="case-id">{data.id}</span><h3>{data.student_username ?? data.student ?? 'Expediente seleccionado'}</h3><p>{data.career} · {stateName(data.state)}</p></div><button className="icon-button" onClick={onClose} aria-label="Cerrar detalle"><X size={18}/></button></div>
    <AppointmentCard data={data}/>
    {data.resubmission && <ResubmissionNote data={data.resubmission}/>}
    {data.state === 'DETENIDO' && <p className="detail-note">En espera del estudiante{data.detained_stage ? ` (detenido en ${detainedStageNames[data.detained_stage].toLowerCase()})` : ''}. Motivo: {data.reason}</p>}
    {data.state === 'SOLICITADO' && <AssignDirector data={data} busy={busy} call={call} run={run}/>}
    {data.state === 'CURRICULO_APROBADO' && <>
      {loaded && <DocumentChecklist evidence={evidence} checked={checked} onChange={toggle} editable={!panel} busy={busy}/>}
      {!loaded && !error && <p role="status">Consultando los documentos para revisión…</p>}
      {error && <div className="alert error-alert" role="alert"><span>{error}</span><button type="button" onClick={onRetry}>Reintentar</button></div>}
    </>}
    {data.state === 'CURRICULO_APROBADO' && (panel === 'correct'
      ? <ReasonForm label="Corrección solicitada" submitLabel="Solicitar corrección" placeholder="Describe qué debe corregir el estudiante" busy={busy} onCancel={() => setPanel(null)} onSubmit={reason => post('review/uar', { approved: false, reason }, 'Se solicitó una corrección. El estudiante verá el motivo.')}/>
      : <div className="uar-actions"><button className="button button-outline" disabled={busy} onClick={() => setPanel('correct')}>Solicitar corrección</button><button className="button button-primary" disabled={busy || !canApprove}
        onClick={() => post('review/uar', { approved: true, reason: '', ...(docs ? { checked_documents: [...checked] } : {}) }, 'Revisión aprobada.')}><Check size={16}/> Aprobar revisión</button></div>)}
    {data.state === 'EN_LEGALIZACION' && <SenescytHandoff id={data.id}/>}
    {data.state === 'PENDIENTE_CONFIRMACION_DEMO' && (panel === 'confirm'
      ? <ConfirmReady freeSlots={slots.length} busy={busy} onAgenda={onAgenda} onCancel={() => setPanel(null)}
        onConfirm={() => post('confirm', {}, 'El título se marcó como listo para retiro. El estudiante ya puede agendar su turno.')}/>
      : <div className="uar-actions"><button className="button button-primary" disabled={busy} data-tour="confirm-title" onClick={() => setPanel('confirm')}><ShieldCheck size={16}/> Confirmar título listo</button></div>)}
    {data.state === 'LISTO_PARA_RETIRO' && <p className="detail-note">En espera de que el estudiante agende su retiro.{data.last_cancellation && ` Último turno: ${lastCancellationNames[data.last_cancellation.kind]} el ${prettyDate(data.last_cancellation.at)}. Motivo: ${cancellationReason(data.last_cancellation) || '—'}`}</p>}
    {data.state === 'TURNO_AGENDADO' && (panel === 'reschedule'
      ? <><h4 className="subheading">Reagendar turno</h4><BookingForm slots={slots} current busy={busy} emptyText="No hay cupos libres para reagendar. Publica uno en Agenda." onSubmit={(slotId, reason) => post('appointment', { slot_id: slotId, reason }, 'Turno reagendado. El estudiante verá la nueva fecha en su solicitud.')}/><button className="text-button" onClick={() => setPanel(null)}>Volver a la entrega</button></>
      : panel === 'cancel' || panel === 'no-show'
        ? <ReasonForm label={panel === 'no-show' ? 'Detalle de la inasistencia' : 'Motivo de la cancelación'} submitLabel={panel === 'no-show' ? 'Registrar inasistencia' : 'Cancelar turno'}
          placeholder={panel === 'no-show' ? 'Ej. el estudiante no se presentó a la hora indicada' : 'Ej. el estudiante pidió cancelar por teléfono'} busy={busy} onCancel={() => setPanel(null)}
          onSubmit={reason => post('appointment/cancel', { reason, no_show: panel === 'no-show' }, panel === 'no-show' ? 'Inasistencia registrada. El estudiante puede agendar otro turno.' : 'Turno cancelado. El cupo volvió a quedar disponible.')}/>
        : <><DeliveryForm data={data} busy={busy} call={call} run={run}/><div className="uar-actions">
          <button className="text-button" onClick={() => setPanel('reschedule')}>Reagendar turno</button>
          {appointmentStarted(data, now)
            ? <button className="text-button" onClick={() => setPanel('no-show')}>Registrar inasistencia</button>
            : <button className="text-button" onClick={() => setPanel('cancel')}>Cancelar turno</button>}
        </div></>)}
    {data.state === 'PENDIENTE_CONSTANCIA_ENTREGA' && <CertificateUpload data={data} busy={busy} call={call} run={run}/>}
  </div>;
}

/** SENESCYT necesita el ID de la petición para registrar la resolución. */
function SenescytHandoff({ id }: { id: string }) {
  const [copy, setCopy] = useState<'idle' | 'done' | 'failed'>('idle');
  // El navegador puede negar el portapapeles (sin foco o sin permiso): entonces se pide copiarlo a mano.
  const write = () => navigator.clipboard.writeText(id).then(() => setCopy('done'), () => setCopy('failed'));
  return <div className="info-panel" data-tour="senescyt-handoff"><strong>En espera de la resolución de SENESCYT</strong>
    <p>Envía este ID de petición a SENESCYT: lo necesitan para registrar la resolución en el portal.</p>
    <div className="inline-field"><code className="case-id select-all">{id}</code>{typeof navigator !== 'undefined' && navigator.clipboard && <button type="button" className="button button-outline" onClick={() => void write()}><Copy size={15}/> {copy === 'done' ? 'ID copiado' : 'Copiar ID'}</button>}</div>
    {copy === 'failed' && <p className="field-error" role="alert">No se pudo copiar. Selecciona el ID y cópialo con Ctrl+C.</p>}
  </div>;
}

/** Confirmar habilita la agenda del estudiante y no se deshace: se revisa antes si hay turnos publicados. */
function ConfirmReady({ freeSlots, busy, onConfirm, onCancel, onAgenda }: { freeSlots: number; busy: boolean; onConfirm: () => void; onCancel: () => void; onAgenda: () => void }) {
  return <div className="closure-confirm" role="group" aria-label="Confirmar título listo">
    <p>Confirma solo cuando el título ya pueda retirarse en la UAR. El estudiante verá que puede agendar su retiro y este paso no se puede deshacer desde el portal.</p>
    {freeSlots > 0
      ? <p className="alert info-alert" role="status">Hay {freeSlots} turno(s) libres publicados para que el estudiante agende.</p>
      : <div className="alert error-alert" role="status"><span>No hay turnos publicados. El estudiante verá que su título está listo, pero no podrá agendar hasta que publiques turnos.</span><button type="button" className="text-button" onClick={onAgenda}>Ir a Agenda</button></div>}
    <div className="modal-actions"><button type="button" className="button button-outline" onClick={onCancel}>Volver</button><button type="button" className="button button-primary" disabled={busy} onClick={onConfirm}><ShieldCheck size={16}/> Sí, el título está listo</button></div>
  </div>;
}

const lastCancellationNames: Record<CancellationKind, string> = {
  estudiante: 'el estudiante lo canceló', uar: 'la UAR lo canceló', inasistencia: 'se registró la inasistencia', cierre: 'se canceló por cierre de sede',
};

type PanelProps = { data: CaseData; busy: boolean; call: Call; run: Run };
type Director = { id: string; username: string; display_name: string };

function AssignDirector({ data, busy, call, run }: PanelProps) {
  const id = useId();
  const [director, setDirector] = useState('');
  const [directors, setDirectors] = useState<Director[]>([]);
  const [career, setCareer] = useState<Career | null>(null);
  useEffect(() => {
    // Sin cuentas de director (o si la consulta falla) queda el campo libre con el identificador.
    call<unknown>('/directors').then(list => setDirectors(asList<Director>(list))).catch(() => setDirectors([]));
    call<unknown>('/careers').then(list => setCareer(asList<Career>(list).find(item => item.name === data.career) ?? null)).catch(() => setCareer(null));
  }, []);
  const current = career?.director_id ? directors.find(item => item.id === career.director_id)?.display_name ?? career.director_username ?? career.director_id : null;
  const chosen = directors.find(item => item.id === director)?.display_name ?? director.trim();
  return <form className="stack-form" onSubmit={e => { e.preventDefault(); void run(data, () => call(`/careers/${encodeURIComponent(data.career)}/director`, { director_id: director.trim() }, 'PUT'), `${chosen} revisará las solicitudes de ${data.career}.`); }}>
    <p className="detail-note">En espera de la revisión curricular. {current ? <>Director actual de {data.career}: <strong>{current}</strong>.</> : <>{data.career} todavía no tiene director: asígnalo para que revise la malla.</>}</p>
    <label className="field-label" htmlFor={id}>{current ? 'Cambiar director de la carrera' : 'Director de la carrera'}</label><div className="inline-field">
      {directors.length
        ? <select id={id} className="form-control" value={director} onChange={e => setDirector(e.target.value)} required><option value="">Selecciona un director</option>{directors.map(item => <option key={item.id} value={item.id}>{item.display_name}{item.display_name !== item.username ? ` (${item.username})` : ''}</option>)}</select>
        : <input id={id} className="form-control" value={director} onChange={e => setDirector(e.target.value)} placeholder="Identificador que aparece en Mi cuenta del director" required/>}
      <button type="submit" className="button button-outline" disabled={busy || !director.trim()}>{current ? 'Cambiar director' : 'Asignar director'}</button></div>
    <p className="field-hint">El cambio aplica a todas las solicitudes de {data.career}, no solo a esta.</p>
  </form>;
}

function DeliveryForm({ data, busy, call, run }: PanelProps) {
  const id = useId();
  const [recipient, setRecipient] = useState<Recipient | null>(null);
  const [identity, setIdentity] = useState(false);
  const [authorization, setAuthorization] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const ready = recipient !== null && identity && (recipient === 'estudiante' || authorization);
  const choose = (value: Recipient) => { setRecipient(value); setIdentity(false); setAuthorization(false); };
  const deliver = (event: FormEvent) => { event.preventDefault(); if (ready && !confirming) setConfirming(true); };
  // La API audita el rechazo y responde 409 a propósito: aquí ese código confirma el registro.
  const reject = async (reason: string) => {
    const done = await run(data, () => call(`/cases/${data.id}/deliver`, { identity_checked: false, recipient, reason }).catch(error => { if (!(error instanceof ApiError && error.status === 409)) throw error; }), 'Entrega rechazada. El motivo quedó registrado.');
    if (done) setRejecting(false);
  };
  if (rejecting) return <ReasonForm label="Motivo del rechazo" submitLabel="Registrar rechazo" placeholder="Ej. falta la autorización firmada" busy={busy} onCancel={() => setRejecting(false)} onSubmit={reason => void reject(reason)}/>;
  if (confirming && ready) return <div className="info-panel" role="group" aria-label="Confirmación de entrega">
    <strong>Confirma la entrega</strong>
    <p>Retira: {recipient === 'familiar' ? 'un familiar autorizado' : 'el estudiante'}. Expediente: {data.id}.</p>
    {recipient === 'familiar' && <p>Después deberás cargar la constancia firmada de entrega.</p>}
    <div className="uar-actions"><button type="button" className="button button-outline" onClick={() => setConfirming(false)}>Volver a revisar</button>
      <button type="button" className="button button-primary" disabled={busy} onClick={() => void run(data,
        () => call(`/cases/${data.id}/deliver`, { identity_checked: true, recipient }),
        recipient === 'familiar' ? 'Retiro registrado. Falta cargar la constancia de entrega.' : 'Entrega registrada correctamente.'
      )}>Confirmar entrega</button></div>
  </div>;
  return <form className="stack-form" data-tour="delivery-form" onSubmit={deliver}>
    <fieldset className="choice-group"><legend>¿Quién retira el título?</legend>
      <label><input type="radio" name={`${id}-recipient`} checked={recipient === 'estudiante'} onChange={() => choose('estudiante')}/> Estudiante</label>
      <label><input type="radio" name={`${id}-recipient`} checked={recipient === 'familiar'} onChange={() => choose('familiar')}/> Familiar</label></fieldset>
    {recipient && <div className="choice-group checks">
      <label><input type="checkbox" checked={identity} onChange={e => setIdentity(e.target.checked)}/> {recipient === 'estudiante' ? 'Cotejé la cédula original del estudiante.' : 'Cotejé la identidad del familiar.'}</label>
      {recipient === 'familiar' && <label><input type="checkbox" checked={authorization} onChange={e => setAuthorization(e.target.checked)}/> Revisé la autorización firmada y las copias de las cédulas del estudiante y del familiar.</label>}
    </div>}
    {recipient && <div className="uar-actions"><button type="button" className="button button-outline" disabled={busy} onClick={() => setRejecting(true)}>No se puede entregar</button><button type="submit" className="button button-primary" disabled={busy || !ready}><Check size={16}/> Registrar entrega</button></div>}
  </form>;
}

function CertificateUpload({ data, busy, call, run }: PanelProps) {
  const id = useId();
  const [file, setFile] = useState<File | null>(null);
  return <form className="upload-inline" data-tour="certificate" onSubmit={e => { e.preventDefault(); if (file) void run(data, async () => call(`/cases/${data.id}/delivery-certificate`, { content_base64: await pdfToBase64(file), file_name: file.name, media_type: 'application/pdf' }), 'Constancia registrada y entrega completada.'); }}>
    <label className="field-label" htmlFor={id}>Constancia de entrega en PDF</label><input id={id} type="file" accept="application/pdf,.pdf" onChange={e => setFile(e.target.files?.[0] ?? null)}/><button type="submit" className="button button-primary" disabled={busy || !file}>Cargar constancia <ArrowDownToLine size={15}/></button>
    <p className="upload-note">Acta o comprobante de entrega firmado, máximo 3 MB. No adjuntes copias de cédulas.</p>
  </form>;
}

function PublishSlot({ busy, act, call, refreshSlots }: { busy: boolean; act: Act; call: Call; refreshSlots: () => Promise<void> }) {
  const [day, setDay] = useState(''); const [time, setTime] = useState(''); const [site, setSite] = useState('');
  // El campo de fecha no permite bloquear fines de semana: se avisa antes de enviar.
  const weekend = Boolean(day) && [0, 6].includes(new Date(`${day}T12:00:00Z`).getUTCDay());
  const publish = async (event: FormEvent) => {
    event.preventDefault();
    const name = site.trim();
    const done = await act(async () => { await call('/slots', { id: `${day}-${time}-${name.replaceAll(' ', '-')}`.slice(0, 80), site: name, starts_at: `${day}T${time}:00-05:00`, duration_minutes: 60 }); await refreshSlots(); }, 'Turno publicado para estudiantes.');
    if (done) { setDay(''); setTime(''); }
  };
  return <section className="card summary-card"><div className="section-heading"><div><h2>Publicar un turno</h2><p>Solo se admiten días laborables, entre las 07:00 y las 16:00.</p></div></div><form className="slot-form" data-tour="publish-slot" onSubmit={e => void publish(e)}><label>Fecha<input type="date" value={day} onChange={e => setDay(e.target.value)} aria-invalid={weekend} aria-describedby="slot-day-error" required/>{weekend && <span className="field-error" id="slot-day-error" role="alert">Elige un día de lunes a viernes.</span>}</label><label>Hora<input type="time" min="07:00" max="15:00" value={time} onChange={e => setTime(e.target.value)} required/></label><label>Sede<input value={site} onChange={e => setSite(e.target.value)} placeholder="Ej. Sangolquí" maxLength={60} required/></label><button className="button button-primary" type="submit" disabled={busy || !day || weekend || !time || !site.trim()}><Plus size={16}/> Publicar turno</button></form></section>;
}
