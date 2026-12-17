export type Role = 'estudiante' | 'director' | 'uar' | 'senescyt';
export type Recipient = 'estudiante' | 'familiar';
export type Slot = { id: string; site: string; starts_at: string; duration_minutes: number };
export type CaseDocument = {
  id: string;
  kind: string;
  file_name?: string;
  verification_status?: string;
  has_cryptographic_signature?: boolean;
};
export type ReviewEvidence = {
  source: string;
  academic_status: 'cumple' | 'pendiente' | 'sin_datos';
  curriculum?: {
    version: string;
    courses: { code: string; name: string; credits: number; approved: boolean }[];
    requirements: { name: string; fulfilled: boolean }[];
  } | null;
  documents?: {
    id: string; label: string; instruction: string; status: 'disponible' | 'pendiente' | 'sin_datos';
  }[];
};
export type CaseData = {
  id: string;
  career: string;
  state: string;
  reason?: string;
  appointment?: string | null;
  appointment_slot?: Slot | null;
  student?: string;
  student_username?: string;
  recipient?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  documents?: CaseDocument[];
  delivery_certificate?: CaseDocument | null;
  review_evidence?: ReviewEvidence;
  detained_stage?: DetainedStage | null;
  resubmission?: Resubmission | null;
  last_cancellation?: LastCancellation | null;
  legalized_at?: string | null;
  delivered_at?: string | null;
};
export type DetainedStage = 'curricular' | 'uar';
/** Reingreso pendiente de revisión: lo que el estudiante corrigió y lo que se le había observado. */
export type Resubmission = { at: string | null; stage: DetainedStage; note: string; previous_reason: string };
export type CancellationKind = 'estudiante' | 'uar' | 'inasistencia' | 'cierre';
export type LastCancellation = { at: string | null; kind: CancellationKind; reason: string };
export const cancellationNames: Record<CancellationKind, string> = {
  estudiante: 'Cancelaste tu turno',
  uar: 'La UAR canceló tu turno',
  inasistencia: 'La UAR registró que no asististe a tu turno',
  cierre: 'Tu turno se canceló porque la sede no atenderá ese día',
};
// El backend antepone «Cierre de sede: » al motivo; el aviso ya lo dice.
export const cancellationReason = (data: LastCancellation) => data.kind === 'cierre' ? data.reason.replace(/^Cierre de sede:\s*/, '') : data.reason;
export type CesStatus = 'vigente' | 'no_vigente_habilitado' | 'no_vigente';
export type Career = {
  id?: string; name: string; ces_estado: CesStatus; eligible?: boolean;
  director_id?: string | null; director_username?: string | null;
};
export const cesNames: Record<CesStatus, string> = {
  vigente: 'Vigente', no_vigente_habilitado: 'No vigente habilitada', no_vigente: 'No vigente (sin emisión)',
};
export const detainedStageNames: Record<DetainedStage, string> = {
  curricular: 'Revisión curricular', uar: 'Revisión UAR',
};
export const stateNames: Record<string, string> = {
  SOLICITADO: 'Solicitud recibida',
  CURRICULO_APROBADO: 'Validación curricular aprobada',
  DETENIDO: 'Requiere una corrección',
  EN_LEGALIZACION: 'En proceso de legalización',
  PENDIENTE_CONFIRMACION_DEMO: 'Pendiente de confirmación',
  LISTO_PARA_RETIRO: 'Listo para retiro',
  TURNO_AGENDADO: 'Turno agendado',
  PENDIENTE_CONSTANCIA_ENTREGA: 'Pendiente de constancia',
  ENTREGADO: 'Título entregado',
};
export const stateName = (state: string) => stateNames[state] ?? state;

export const steps = ['Solicitud recibida', 'Revisión curricular', 'Revisión UAR', 'Legalización', 'Listo para retiro'];
// Índice de la etapa en curso; steps.length significa que todas terminaron.
// DETENIDO se ubica en la etapa que lo detuvo (`detained_stage`); sin ese dato queda en 0.
const stepByStage: Record<DetainedStage, number> = { curricular: 1, uar: 2 };
const stepByState: Record<string, number> = {
  DETENIDO: 0, SOLICITADO: 1, CURRICULO_APROBADO: 2, EN_LEGALIZACION: 3, PENDIENTE_CONFIRMACION_DEMO: 3,
  LISTO_PARA_RETIRO: 4, TURNO_AGENDADO: 4, PENDIENTE_CONSTANCIA_ENTREGA: 4, ENTREGADO: steps.length,
};
export const progressOf = (state: string, stage?: DetainedStage | null) =>
  state === 'DETENIDO' && stage ? stepByStage[stage] ?? 0 : stepByState[state] ?? 0;

type Guide = { next: string; message: string };
export const studentGuide: Record<string, Guide> = {
  SOLICITADO: { next: 'Revisión curricular', message: 'Tu carrera está revisando el cumplimiento curricular.' },
  CURRICULO_APROBADO: { next: 'Revisión de la UAR', message: 'La UAR está revisando los requisitos de tu expediente.' },
  DETENIDO: { next: 'Corregir y reenviar', message: 'Tu solicitud tiene un impedimento. Resuélvelo y reenvíala para continuar.' },
  EN_LEGALIZACION: { next: 'Esperar la legalización', message: 'Estamos gestionando la legalización de tu título. Mientras tanto puedes consultar la copia provisional.' },
  PENDIENTE_CONFIRMACION_DEMO: { next: 'Confirmación de la UAR', message: 'Recibimos la versión legalizada. La UAR confirmará cuando puedas retirarla.' },
  LISTO_PARA_RETIRO: { next: 'Agendar tu retiro', message: 'Tu título está listo. Agenda un turno para retirarlo.' },
  TURNO_AGENDADO: { next: 'Asistir a tu turno', message: 'Tienes un turno reservado. Si no puedes asistir, reagéndalo o cancélalo indicando el motivo.' },
  PENDIENTE_CONSTANCIA_ENTREGA: { next: 'Cierre de la UAR', message: 'Tu familiar retiró el título. La UAR está registrando la constancia de entrega.' },
  ENTREGADO: { next: 'Trámite finalizado', message: 'Tu título fue entregado. El trámite terminó.' },
};
export const guideFor = (state: string): Guide => studentGuide[state] ?? { next: 'Esperar novedades', message: 'Te mostraremos aquí las novedades de tu trámite.' };

export const canBook = (state: string) => state === 'LISTO_PARA_RETIRO' || state === 'TURNO_AGENDADO';

/** Estados en los que el expediente espera algo de cada rol, en orden de prioridad. */
export const actionStates: Record<Role, readonly string[]> = {
  estudiante: ['DETENIDO', 'LISTO_PARA_RETIRO'],
  director: ['SOLICITADO'],
  uar: ['PENDIENTE_CONFIRMACION_DEMO', 'CURRICULO_APROBADO', 'PENDIENTE_CONSTANCIA_ENTREGA', 'TURNO_AGENDADO'],
  senescyt: [],
};
export const needsAction = (role: Role, data: CaseData) => actionStates[role].includes(data.state);
export const lastChange = (data: CaseData) => Date.parse(data.updated_at ?? data.created_at ?? '') || 0;
// Las entregas se ordenan por la hora del turno; el resto, por la fecha del último cambio.
const sortKey = (data: CaseData) => data.state === 'TURNO_AGENDADO' && data.appointment_slot ? Date.parse(data.appointment_slot.starts_at) : lastChange(data);

/** Primero lo que espera al rol (lo más antiguo antes, como una fila); después el resto, lo más reciente primero. */
export function sortForRole(role: Role, cases: CaseData[]) {
  const rank = (data: CaseData) => {
    const index = actionStates[role].indexOf(data.state);
    return index < 0 ? actionStates[role].length : index;
  };
  return [...cases].sort((a, b) => rank(a) - rank(b) || (needsAction(role, a) ? sortKey(a) - sortKey(b) : sortKey(b) - sortKey(a)));
}

/** Texto del aviso: qué pasó y qué se espera de quien lo lee. */
export function actionText(role: Role, data: CaseData): string {
  if (role === 'estudiante') {
    if (data.state === 'DETENIDO') return 'Tu solicitud necesita una corrección';
    const cancelled = data.last_cancellation && data.last_cancellation.kind !== 'estudiante';
    return cancelled ? `${cancellationNames[data.last_cancellation!.kind]}: elige otro turno` : 'Tu título está listo: agenda tu retiro';
  }
  if (role === 'director') return data.resubmission ? 'El estudiante reenvió la solicitud' : 'Nueva solicitud por revisar';
  switch (data.state) {
    case 'PENDIENTE_CONFIRMACION_DEMO': return 'SENESCYT registró la resolución: confirma el título';
    case 'CURRICULO_APROBADO': return data.resubmission ? 'Reenviada tras una corrección: revisa los documentos' : 'Revisión curricular aprobada: revisa los documentos';
    case 'PENDIENTE_CONSTANCIA_ENTREGA': return 'Falta cargar la constancia de entrega';
    case 'TURNO_AGENDADO': return `Entrega agendada${data.appointment_slot ? ` para el ${prettyDate(data.appointment_slot.starts_at)}` : ''}`;
    default: return stateName(data.state);
  }
}

/** Identificador corto para tablas; solo se abrevia un UUID y el completo queda en el título. */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const shortId = (id: string) => UUID.test(id) ? `${id.slice(0, 8)}…` : id;

export const PERSONAL_MESSAGE = 'Para retirar tu título, lleva tu cédula original.';
export const FAMILY_MESSAGE = 'Si lo retirará un familiar, debe llevar una autorización firmada y copias de las cédulas del estudiante y del familiar. La UAR verificará los documentos antes de entregar el título.';

const ZONE = 'America/Guayaquil';
const format = (raw: string, options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('es-EC', { timeZone: ZONE, ...options }).format(new Date(raw));
export const prettyDate = (raw?: string | null) => raw ? format(raw, { dateStyle: 'long', timeStyle: 'short' }) : '—';
export const prettyDay = (raw: string) => format(raw, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
export const prettyTime = (raw: string) => format(raw, { hour: '2-digit', minute: '2-digit', hour12: false });

export function groupByDay(slots: Slot[]): [string, Slot[]][] {
  const days = new Map<string, Slot[]>();
  for (const slot of [...slots].sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at))) {
    const day = prettyDay(slot.starts_at);
    days.set(day, [...(days.get(day) ?? []), slot]);
  }
  return [...days];
}
