import { type FormEvent, type ReactNode, useEffect, useId, useRef, useState } from 'react';
import { ArrowRight, FileCheck2, ShieldCheck, UserRound, Users, X } from 'lucide-react';
import { type CaseData, FAMILY_MESSAGE, groupByDay, PERSONAL_MESSAGE, prettyDate, prettyTime, type Resubmission, shortId, type Slot, stateName } from './domain';

export type Act = (work: () => Promise<string | void>, success: string) => Promise<boolean>;

export function Metric({ icon, label, value, tone }: { icon: ReactNode; label: string; value: string; tone: string }) {
  return <article className="card metric-card"><div className={`metric-icon ${tone}`}>{icon}</div><div><span>{label}</span><strong>{value}</strong></div></article>;
}

/** Con `appointmentColumn` la fecha es la del turno (entregas); si no, la del último cambio. */
export function CaseTable({ cases, onSelect, appointmentColumn = false }: { cases: CaseData[]; onSelect: (c: CaseData) => void; appointmentColumn?: boolean }) {
  if (!cases.length) return <div className="empty-inline">No hay expedientes para mostrar.</div>;
  const showStudent = cases.some(c => c.student_username ?? c.student);
  return <div className="table-wrap"><table>
    <thead><tr>{showStudent && <th>Estudiante</th>}<th>Carrera</th><th>Estado</th><th>{appointmentColumn ? 'Turno' : 'Último cambio'}</th><th>Expediente</th><th><span className="sr-only">Acciones</span></th></tr></thead>
    <tbody>{cases.map(c => <tr key={c.id}>
      {showStudent && <td><strong>{c.student_username ?? c.student ?? '—'}</strong></td>}<td>{c.career}</td>
      <td><span className={`table-status ${c.state === 'DETENIDO' ? 'status-warning' : ''}`}><i/>{stateName(c.state)}</span>{c.resubmission && <span className="table-badge">Reenviada</span>}</td>
      <td>{appointmentColumn ? c.appointment_slot ? `${prettyDate(c.appointment_slot.starts_at)} · ${c.appointment_slot.site}` : '—' : prettyDate(c.updated_at ?? c.created_at)}</td>
      <td><span className="case-id" title={c.id}>{shortId(c.id)}</span></td>
      <td><button className="text-button" onClick={() => onSelect(c)}>Ver expediente <ArrowRight size={14}/></button></td>
    </tr>)}</tbody>
  </table></div>;
}

export function WithdrawalInfo() {
  return <section className="card withdrawal-card">
    <div className="card-kicker">INFORMACIÓN IMPORTANTE</div><h2>¿Quién retirará el título?</h2>
    <p className="muted">Ten en cuenta los documentos que se deben presentar al momento del retiro.</p>
    <div className="withdrawal-option"><span className="option-icon blue"><UserRound size={18}/></span><span><strong>Retiro personal</strong><small>{PERSONAL_MESSAGE}</small></span></div>
    <div className="withdrawal-option"><span className="option-icon green"><Users size={18}/></span><span><strong>Retiro por familiar</strong><small>{FAMILY_MESSAGE}</small></span></div>
    <div className="privacy-note"><ShieldCheck size={15}/> No solicitamos datos ni copias de cédulas en el portal.</div>
  </section>;
}

/** Motivo obligatorio para correcciones, impedimentos y entregas rechazadas. */
export function ReasonForm({ label, submitLabel, placeholder, busy, onSubmit, onCancel }: { label: string; submitLabel: string; placeholder: string; busy: boolean; onSubmit: (reason: string) => void; onCancel: () => void }) {
  const id = useId();
  const [reason, setReason] = useState('');
  return <form className="stack-form" onSubmit={e => { e.preventDefault(); if (reason.trim()) onSubmit(reason.trim()); }}>
    <label className="field-label" htmlFor={id}>{label} <span className="required">Obligatorio</span></label>
    <textarea id={id} className="form-control" rows={3} maxLength={500} required autoFocus value={reason} onChange={e => setReason(e.target.value)} placeholder={placeholder}/>
    <div className="modal-actions"><button type="button" className="button button-outline" onClick={onCancel}>Cancelar</button><button type="submit" className="button button-primary" disabled={busy || !reason.trim()}>{submitLabel}</button></div>
  </form>;
}

/** Reserva o reagenda. Con un turno activo el motivo es obligatorio, para estudiante y UAR. */
export function BookingForm({ slots, current, busy, onSubmit, emptyText = 'No hay turnos publicados en este momento. Inténtalo más tarde o contacta a la UAR.' }: { slots: Slot[]; current: boolean; busy: boolean; onSubmit: (slotId: string, reason: string) => void; emptyText?: string }) {
  const id = useId();
  const [slotId, setSlotId] = useState('');
  const [reason, setReason] = useState('');
  const [site, setSite] = useState('');
  const sites = [...new Set(slots.map(s => s.site))].sort((a, b) => a.localeCompare(b, 'es'));
  const visible = site ? slots.filter(s => s.site === site) : slots;
  const selected = visible.find(s => s.id === slotId);
  const submit = (event: FormEvent) => { event.preventDefault(); if (selected && (!current || reason.trim())) onSubmit(selected.id, reason.trim()); };
  if (!slots.length) return <div className="empty-inline">{emptyText}</div>;
  return <form className="stack-form" onSubmit={submit} data-tour="booking">
    {sites.length > 1 && <><label className="field-label" htmlFor={`${id}-site`}>Sede</label><select id={`${id}-site`} className="form-control" value={site} onChange={e => setSite(e.target.value)}><option value="">Todas las sedes</option>{sites.map(s => <option key={s}>{s}</option>)}</select></>}
    <div className="slot-days">{groupByDay(visible).map(([day, items]) => <fieldset key={day} className="slot-day"><legend>{day}</legend><div className="slot-options">{items.map(s =>
      <label key={s.id} className={`slot-option ${s.id === slotId ? 'selected' : ''}`}><input type="radio" name={`${id}-slot`} value={s.id} checked={s.id === slotId} onChange={() => setSlotId(s.id)}/><span><strong>{prettyTime(s.starts_at)}</strong><small>{s.site} · {s.duration_minutes} min</small></span></label>)}</div></fieldset>)}</div>
    {current && <><label className="field-label spaced" htmlFor={`${id}-reason`}>Motivo del cambio <span className="required">Obligatorio</span></label><textarea id={`${id}-reason`} className="form-control" rows={3} maxLength={500} required value={reason} onChange={e => setReason(e.target.value)} placeholder="Indica por qué se necesita cambiar el turno"/></>}
    <div className="modal-actions"><button type="submit" className="button button-primary" disabled={busy || !selected || (current && !reason.trim())}>{current ? 'Confirmar cambio' : 'Confirmar turno'} <ArrowRight size={16}/></button></div>
  </form>;
}

/** Hora actual que se renueva sola: un turno puede comenzar con la pantalla abierta. */
export function useNow(intervalMs = 30_000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return now;
}
export const appointmentStarted = (data: CaseData, now: number) => Boolean(data.appointment_slot && Date.parse(data.appointment_slot.starts_at) <= now);

/** Lo que el estudiante corrigió al reenviar y el motivo que se le había observado. */
export function ResubmissionNote({ data }: { data: Resubmission }) {
  return <div className="info-panel resubmission-note" role="note"><strong>El estudiante reenvió esta solicitud el {prettyDate(data.at)}</strong>
    {data.previous_reason && <p>Motivo anterior: {data.previous_reason}</p>}
    <p>{data.note ? `Nota del estudiante: ${data.note}` : 'El estudiante no dejó una nota.'}</p></div>;
}

export function AppointmentCard({ data }: { data: CaseData }) {
  if (!data.appointment) return null;
  const slot = data.appointment_slot;
  return <div className="appointment-card"><FileCheck2 size={19}/><div><span>Turno reservado</span><strong>{slot ? prettyDate(slot.starts_at) : data.appointment}</strong>{slot && <small>Sede {slot.site} · {slot.duration_minutes} min</small>}</div></div>;
}

export function Modal({ eyebrow, title, wide, className = '', onClose, children, tour }: { eyebrow: string; title: string; wide?: boolean; className?: string; onClose: () => void; children: ReactNode; tour?: string }) {
  const box = useRef<HTMLElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const focusable = () => [...(box.current?.querySelectorAll<HTMLElement>('button:not(:disabled),select,input,textarea') ?? [])];
    box.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { close.current(); return; }
      if (event.key !== 'Tab') return;
      const items = focusable();
      const first = items[0], last = items[items.length - 1];
      if (!first) return;
      if (event.shiftKey && (document.activeElement === first || document.activeElement === box.current)) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('keydown', onKey); previous?.focus?.(); };
  }, []);
  return <div className="modal-overlay" role="presentation" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
    <section ref={box} tabIndex={-1} className={`modal ${wide ? 'preview-modal' : ''} ${className}`} role="dialog" aria-modal="true" aria-labelledby="modal-title" data-tour-dialog={tour}>
      <div className="modal-head"><div><div className="eyebrow">{eyebrow}</div><h2 id="modal-title">{title}</h2></div><button className="icon-button" onClick={onClose} aria-label="Cerrar"><X size={19}/></button></div>
      {children}
    </section>
  </div>;
}
