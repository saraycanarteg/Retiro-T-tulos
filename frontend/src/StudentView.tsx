import { useId, useState } from 'react';
import { Activity, ArrowRight, CalendarDays, CalendarX, Check, Clock3, FileCheck2, FileText, Plus } from 'lucide-react';
import type { Call } from './api';
import { canBook, cancellationNames, cancellationReason, type CaseData, detainedStageNames, guideFor, type LastCancellation, prettyDate, progressOf, type Slot, stateName, steps } from './domain';
import { type Act, AppointmentCard, appointmentStarted, BookingForm, Metric, ReasonForm, useNow, WithdrawalInfo } from './shared';

type Props = { page: string; cases: CaseData[]; caseData: CaseData | null; slots: Slot[]; busy: boolean; act: Act; call: Call; selectCase: (id: string) => void; setPage: (page: string) => void; openRequest: () => void; openProvisional: () => void };

export function StudentView({ page, cases, caseData, slots, busy, act, call, selectCase, setPage, openRequest, openProvisional }: Props) {
  const now = useNow();
  if (!caseData) return <section className="card summary-card"><div className="empty-state"><div className="empty-icon"><FileText size={23}/></div><strong>Aún no tienes solicitudes registradas</strong><p>Crea una nueva solicitud para iniciar tu trámite de emisión y retiro de título.</p><button className="button button-primary" onClick={openRequest}><Plus size={16}/> Nueva solicitud</button></div></section>;

  const guide = guideFor(caseData.state);
  const progress = progressOf(caseData.state, caseData.detained_stage);
  const bookable = canBook(caseData.state);
  const selector = cases.length > 1 && <div className="case-picker"><label className="field-label" htmlFor="case-picker">Solicitud</label><select id="case-picker" className="form-control" value={caseData.id} onChange={e => selectCase(e.target.value)}>{cases.map(c => <option key={c.id} value={c.id}>{c.career} · {stateName(c.state)}</option>)}</select></div>;
  const resubmit = (note: string) => act(async () => { await call(`/cases/${caseData.id}/resubmit`, note ? { note } : {}); return caseData.id; }, 'Tu solicitud fue reenviada a revisión.');
  const cancelAppointment = (reason: string) => act(async () => { await call(`/cases/${caseData.id}/appointment/cancel`, { reason }); return caseData.id; }, 'Tu turno fue cancelado. Puedes elegir otro cuando lo necesites.');
  const book = (slotId: string, reason: string) => {
    const selectedSlot = slots.find(slot => slot.id === slotId);
    const confirmation = selectedSlot
      ? `Tu turno quedó ${caseData.appointment ? 'cambiado' : 'agendado'} para el ${prettyDate(selectedSlot.starts_at)} en ${selectedSlot.site}.`
      : caseData.appointment ? 'Tu turno fue cambiado correctamente.' : 'Tu turno quedó agendado correctamente.';
    return act(async () => { await call(`/cases/${caseData.id}/appointment`, { slot_id: slotId, reason }); return caseData.id; }, confirmation);
  };
  const impediment = caseData.state === 'DETENIDO' && <Impediment key={caseData.id} data={caseData} busy={busy} onResubmit={note => void resubmit(note)}/>;
  // Si la UAR o un cierre canceló el turno, el estudiante ve el motivo antes de reagendar.
  const cancelled = caseData.state === 'LISTO_PARA_RETIRO' && caseData.last_cancellation && caseData.last_cancellation.kind !== 'estudiante' && <CancellationNotice data={caseData.last_cancellation}/>;
  const started = appointmentStarted(caseData, now);
  const provisional = caseData.state === 'EN_LEGALIZACION' && <section className="card provisional-banner"><span className="provisional-icon"><FileCheck2 size={19}/></span><div><strong>Copia provisional disponible</strong><p>Consulta el documento informativo mientras se completa la legalización.</p></div><button className="button button-outline" onClick={openProvisional}>Ver copia provisional <ArrowRight size={15}/></button></section>;

  if (page === 'Agendar retiro') return <>{selector}{cancelled}<div className="schedule-grid"><section className="card calendar-card">
    <div className="section-heading"><div><h2>{caseData.appointment ? 'Tu turno' : 'Turnos disponibles'}</h2><p>{caseData.career}</p></div></div>
    {bookable ? <><AppointmentCard data={caseData}/>{caseData.appointment && (started
      ? <p className="detail-note">Tu turno ya comenzó, así que no se puede cancelar. Si no pudiste asistir, la UAR registrará la inasistencia y podrás elegir otro turno.</p>
      : <CancelAppointment key={caseData.appointment} busy={busy} onCancel={reason => void cancelAppointment(reason)}/>)}{caseData.appointment && <h3 className="subheading">Reagendar</h3>}<BookingForm key={caseData.appointment ?? 'nuevo'} slots={slots} current={Boolean(caseData.appointment)} busy={busy} onSubmit={(slotId, reason) => void book(slotId, reason)}/></>
      : <div className="empty-state"><div className="empty-icon"><CalendarDays size={23}/></div><strong>{caseData.state === 'ENTREGADO' || caseData.state === 'PENDIENTE_CONSTANCIA_ENTREGA' ? 'Este título ya fue retirado' : 'Todavía no puedes agendar'}</strong><p>{guide.message}</p></div>}
  </section><WithdrawalInfo/></div></>;

  if (page === 'Mi solicitud') return <>{selector}{impediment}{cancelled}<div className="detail-top"><CaseSummary data={caseData}/></div>{provisional}<div className="dashboard-grid">
    <section className="card progress-card"><div className="section-heading"><div><h2>Etapas del trámite</h2><p>Consulta el avance de tu solicitud.</p></div></div><div className="vertical-timeline">{steps.map((s, i) => <div className={`timeline-item ${i < progress ? 'done' : i === progress ? 'current' : ''}`} key={s}><span className="timeline-dot">{i < progress ? <Check size={13}/> : null}</span><div><strong>{s}</strong><p>{i < progress ? 'Completado' : i === progress ? stateName(caseData.state) : 'Pendiente'}</p></div></div>)}</div></section>
    <WithdrawalInfo/>
    {caseData.state === 'TURNO_AGENDADO' && <div className="card detail-actions"><AppointmentCard data={caseData}/><button className="button button-outline" onClick={() => setPage('Agendar retiro')}>Reagendar turno</button></div>}
  </div></>;

  const action = caseData.state === 'LISTO_PARA_RETIRO' ? { label: 'Agendar un turno', page: 'Agendar retiro' } : caseData.state === 'TURNO_AGENDADO' ? { label: 'Ver mi turno', page: 'Agendar retiro' } : { label: 'Ver mi solicitud', page: 'Mi solicitud' };
  return <>{selector}{impediment}{cancelled}
    <div className="metric-grid"><Metric icon={<FileText size={19}/>} label="Estado de solicitud" value={stateName(caseData.state)} tone="blue"/><Metric icon={<CalendarDays size={19}/>} label="Fecha de solicitud" value={prettyDate(caseData.created_at)} tone="green"/><Metric icon={<Clock3 size={19}/>} label="Siguiente paso" value={guide.next} tone="yellow"/></div>
    <section className="card next-step-banner" aria-labelledby="next-step-title"><div className="next-step-icon"><CalendarDays size={24}/></div><div className="next-step-copy"><div className="card-kicker">LO QUE SIGUE EN TU TRÁMITE</div><h2 id="next-step-title">{guide.next}</h2><p>{guide.message}</p>{caseData.appointment && <AppointmentCard data={caseData}/>}</div><button className="button button-primary" onClick={() => setPage(action.page)}>{action.label} <ArrowRight size={16}/></button></section>
    <div className="dashboard-grid student-dashboard"><section className="card progress-card"><div className="section-heading"><div><div className="card-kicker">TU TRÁMITE</div><h2>Avance de solicitud</h2></div><button className="text-button" onClick={() => setPage('Mi solicitud')}>Ver detalles <ArrowRight size={15}/></button></div>
      <div className="progress-line" role="img" aria-label={`${Math.min(progress, steps.length)} de ${steps.length} etapas completadas`}>{steps.map((s, i) => <div className={`progress-step ${i < progress ? 'done' : i === progress ? 'current' : ''}`} key={s}><div className="step-dot">{i < progress ? <Check size={14}/> : i + 1}</div><span>{s}</span></div>)}</div>
      <div className="status-note"><span className="status-dot"/><div><strong>{stateName(caseData.state)}</strong><p>{guide.message}</p></div></div></section></div>
    <CaseSummary data={caseData}/>{provisional}
  </>;
}

function Impediment({ data, busy, onResubmit }: { data: CaseData; busy: boolean; onResubmit: (note: string) => void }) {
  const id = useId();
  const [note, setNote] = useState('');
  const stage = data.detained_stage ? detainedStageNames[data.detained_stage] : null;
  return <div className="alert error-alert impediment"><Activity size={18}/><div>
    <strong>Motivo del impedimento{stage && ` · ${stage}`}</strong><p>{data.reason || 'Contacta a la UAR para conocer el detalle.'}</p>
    <label className="field-label spaced" htmlFor={id}>Nota para la revisión <small>(opcional)</small></label>
    <textarea id={id} className="form-control" rows={2} maxLength={500} value={note} onChange={e => setNote(e.target.value)} placeholder="Cuéntale a la revisión qué corregiste"/>
  </div><button className="button button-primary" disabled={busy} onClick={() => onResubmit(note.trim())}>Ya lo corregí, reenviar</button></div>;
}

function CancellationNotice({ data }: { data: LastCancellation }) {
  return <div className="alert info-alert" role="status"><CalendarX size={18}/><div>
    <strong>{cancellationNames[data.kind]} ({prettyDate(data.at)})</strong>
    {cancellationReason(data) && <p>Motivo: {cancellationReason(data)}</p>}
    <p>Elige un nuevo turno para retirar tu título.</p>
  </div></div>;
}

function CancelAppointment({ busy, onCancel }: { busy: boolean; onCancel: (reason: string) => void }) {
  const [open, setOpen] = useState(false);
  if (!open) return <button type="button" className="text-button" onClick={() => setOpen(true)}><CalendarX size={14}/> Cancelar mi turno</button>;
  return <ReasonForm label="Motivo de la cancelación" submitLabel="Cancelar turno" placeholder="Ej. no podré asistir ese día" busy={busy} onCancel={() => setOpen(false)} onSubmit={onCancel}/>;
}

function CaseSummary({ data }: { data: CaseData }) {
  return <section className="card summary-card"><div className="section-heading"><div><h2>Resumen de tu solicitud</h2><p>Información principal de tu expediente.</p></div><span className="case-id">{data.id}</span></div><div className="summary-fields"><div><span>Carrera</span><strong>{data.career}</strong></div><div><span>Estado actual</span><strong><span className="inline-status"/>{stateName(data.state)}</strong></div><div><span>Última actualización</span><strong>{prettyDate(data.updated_at ?? data.created_at)}</strong></div>
    {data.legalized_at && <div><span>Título legalizado</span><strong>{prettyDate(data.legalized_at)}</strong></div>}
    {data.delivered_at && <div><span>Título entregado</span><strong>{prettyDate(data.delivered_at)}{data.recipient === 'familiar' ? ' · a un familiar' : ''}</strong></div>}
  </div></section>;
}
