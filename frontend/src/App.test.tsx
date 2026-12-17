import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import App from './App';
import { FAMILY_MESSAGE, PERSONAL_MESSAGE, type Career, type CaseData, type Role } from './domain';

const slotA = { id: 's1', site: 'Sangolquí', starts_at: '2027-03-01T13:00:00Z', duration_minutes: 60 };
const slotB = { id: 's2', site: 'Latacunga', starts_at: '2027-03-02T15:00:00Z', duration_minutes: 60 };
type Sent = { method: string; path: string; body: any };
type Reply = [number, unknown];
let sent: Sent[];
let current: CaseData;
let overrides: Record<string, (body: any) => Reply>;

const baseCase = (state: string, extra: Partial<CaseData> = {}): CaseData => ({ id: 'c1', career: 'Medicina', state, reason: '', appointment: null, appointment_slot: null, created_at: '2026-12-01T15:00:00Z', ...extra });
const booked = { appointment: 's1', appointment_slot: slotA };

function open(role: Role, data: CaseData) {
  current = data;
  sessionStorage.setItem('portal-demo-session', 'active');
  sessionStorage.setItem('portal-demo-role', role);
  sessionStorage.setItem('portal-demo-user', `${role}1`);
  sessionStorage.setItem('portal-user-id', `${role}-uuid`);
  sessionStorage.setItem('portal-access-token', 'token-de-prueba');
  render(<App/>);
  return userEvent.setup();
}
const posts = () => sent.filter(s => s.method !== 'GET');
const button = (name: string | RegExp) => screen.findByRole<HTMLButtonElement>('button', { name });

beforeEach(() => {
  sent = [];
  overrides = {};
  vi.stubGlobal('fetch', vi.fn(async (input: URL | string, init: RequestInit = {}) => {
    const path = new URL(String(input), window.location.origin).pathname.replace(/^\/api/, '');
    const method = init.method ?? 'GET';
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    sent.push({ method, path, body });
    const custom = overrides[`${method} ${path}`];
    const [status, payload]: Reply = custom ? custom(body) : path === '/cases' ? [200, [current]] : path === '/slots' ? [200, [slotB, slotA]] : [200, current];
    if (path === '/cases/c1/provisional-copy' && status === 200) {
      return new Response(String(payload), { status, headers: { 'Content-Type': 'application/pdf' } });
    }
    return new Response(JSON.stringify(payload), { status });
  }));
});
afterEach(() => { cleanup(); sessionStorage.clear(); vi.unstubAllGlobals(); });

test('solicitud: el estudiante elige una carrera del catálogo y se envía a la API', async () => {
  overrides['GET /careers'] = () => [200, [
    { name: 'Ingeniería Civil', ces_estado: 'vigente' }, { name: 'Medicina', ces_estado: 'vigente' },
    { name: 'Carrera cerrada', ces_estado: 'no_vigente', eligible: false },
  ]];
  const user = open('estudiante', baseCase('ENTREGADO'));
  await user.click(await button('Nueva solicitud'));
  await screen.findByRole('option', { name: 'Medicina' });
  expect(screen.queryByRole('option', { name: 'Carrera cerrada' })).toBeNull();
  await user.selectOptions(screen.getByLabelText('Carrera'), 'Ingeniería Civil');
  await user.click(await button(/Enviar solicitud/));
  await waitFor(() => expect(posts()).toEqual([{ method: 'POST', path: '/cases', body: { career: 'Ingeniería Civil' } }]));
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
});

async function startResolution(file: File) {
  const user = open('senescyt', baseCase('EN_LEGALIZACION'));
  await user.type(screen.getByLabelText('ID de la petición'), 'c1');
  const input = screen.getByLabelText('Resolución en PDF') as HTMLInputElement;
  await user.upload(input, file);
  expect(input.files?.[0]).toBe(file);
  if (!input.form) throw new Error('El PDF debe pertenecer al formulario de resolución.');
  // El FileList simulado no actualiza la validación nativa de archivos de jsdom.
  fireEvent.submit(input.form);
}

function mockPdfDigest() {
  vi.stubGlobal('crypto', { subtle: { digest: vi.fn().mockResolvedValue(new Uint8Array(32).fill(171).buffer) } });
}

const demoPdf = () => new File(['%PDF-1.7\nResolución de prueba'], 'resolucion.pdf', { type: 'application/pdf' });

test('SENESCYT: un PDF inválido se rechaza antes de llamar al servidor', async () => {
  await startResolution(new File(['archivo inválido'], 'resolucion.pdf', { type: 'application/pdf' }));
  expect((await screen.findByRole('alert')).textContent).toContain('El archivo no es un PDF válido.');
  expect(sent).toEqual([]);
});

test('SENESCYT: envía la resolución al expediente y muestra el comprobante del servidor', async () => {
  mockPdfDigest();
  overrides['POST /cases/c1/documents'] = () => [201, {
    document: { id: 'doc1', verification_status: 'VALIDA' },
    state: 'PENDIENTE_CONFIRMACION_DEMO', demo: true,
  }];
  await startResolution(demoPdf());
  expect(await screen.findByText('Resolución registrada para c1')).toBeTruthy();
  screen.getByText('Estado de la petición: Pendiente de confirmación');
  screen.getByText('Firma: válida (verificación de demostración)');
  expect(screen.queryByText(/doc1/)).toBeNull();
  expect(posts()).toEqual([{
    method: 'POST', path: '/cases/c1/documents', body: {
      kind: 'resolucion', media_type: 'application/pdf', file_name: 'resolucion.pdf',
      content_base64: expect.stringMatching(/^JVBERi0/), expected_hash: 'ab'.repeat(32),
    },
  }]);
});

test('SENESCYT: muestra el rechazo del servidor y conserva la petición para reintentar', async () => {
  mockPdfDigest();
  overrides['POST /cases/c1/documents'] = () => [409, { detail: 'El expediente no está en legalización.' }];
  await startResolution(demoPdf());
  expect((await screen.findByRole('alert')).textContent).toContain('Confirma con la UAR');
  expect((screen.getByLabelText('ID de la petición') as HTMLInputElement).value).toBe('c1');
  expect(screen.queryByText(/Resolución registrada para/)).toBeNull();
});

test('SENESCYT: abre el campo de firma cuando el servidor lo exige', async () => {
  mockPdfDigest();
  overrides['POST /cases/c1/documents'] = () => [422, { detail: 'La resolución requiere firma criptográfica verificable bajo el perfil activo' }];
  await startResolution(demoPdf());
  expect((await screen.findByRole('alert')).textContent).toContain('El servidor exige el archivo de firma.');
  const input = screen.getByLabelText('Archivo generado al firmar') as HTMLInputElement;
  expect(input.required).toBe(true);
  expect(input.closest('details')?.open).toBe(true);
});

test('UAR: permite verificar y re-verificar un documento pendiente de revocación', async () => {
  const user = open('uar', baseCase('PENDIENTE_CONFIRMACION_DEMO', { documents: [
    { id: 'demo', kind: 'resolucion', verification_status: 'VALIDA', has_cryptographic_signature: false },
    { id: 'signed', kind: 'acta', verification_status: 'PENDIENTE_REVOCACION', has_cryptographic_signature: true },
    { id: 'old', kind: 'certificado', verification_status: 'VALIDA' },
  ] }));
  overrides['GET /cases/c1/documents/signed/verify'] = () => [200, {
    verification: { status: 'VALIDA', reason: 'Firma y certificado válidos' },
  }];
  overrides['POST /cases/c1/documents/signed/reverify'] = () => [200, {
    verification: { status: 'VALIDA', reason: 'OCSP actualizado' },
  }];
  await user.click(await button(/Ver expediente/));
  expect(await button('Descargar resolución')).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Verificar resolución' })).toBeNull();
  expect(screen.queryByRole('button', { name: 'Verificar certificado' })).toBeNull();
  await user.click(await button('Verificar acta'));
  expect(await screen.findByText('VALIDA · Firma y certificado válidos')).toBeTruthy();
  await user.click(await button('Re-verificar acta'));
  expect(await screen.findByText('VALIDA · OCSP actualizado')).toBeTruthy();
  expect(sent.filter(item => item.path.includes('/verify') || item.path.includes('/reverify')).map(item => item.path)).toEqual([
    '/cases/c1/documents/signed/verify',
    '/cases/c1/documents/signed/reverify',
  ]);
});

test('administración UAR: registra sede y cierre, crea y publica un calendario con feriado cantonal', async () => {
  const user = open('uar', baseCase('CURRICULO_APROBADO'));
  const version = { id: 'cal1', anio: 2027, version: 3, estado: 'borrador' };
  overrides['POST /sites'] = () => [200, { id: 'site1', nombre: 'Sangolquí' }];
  overrides['POST /calendar/closures'] = () => [201, { ok: true }];
  overrides['POST /calendar/closures/preview'] = () => [200, { known_site: true, appointments: 0 }];
  overrides['POST /calendar/versions'] = () => [201, version];
  overrides['POST /calendar/versions/cal1/publish'] = () => [200, { ...version, estado: 'vigente' }];
  await user.click(await button('Calendario y sedes'));
  await user.type(screen.getByLabelText('Nombre de la sede', { exact: true, selector: 'input[name="nombre"]' }), 'Sangolquí');
  await user.click(await button('Guardar sede'));
  await screen.findByText('Sede guardada. ID: site1');
  const fillClosure = async (site: string) => {
    await user.type(screen.getByLabelText('Sede', { exact: true }), site);
    await user.type(screen.getByLabelText('Día del cierre'), '2027-06-21');
    await user.type(screen.getByLabelText('Motivo (lo verán los estudiantes)'), 'Mantenimiento');
    await user.click(await button('Revisar cierre'));
  };
  // Primero se ve el impacto; el cierre solo se registra al confirmar.
  await fillClosure('Sangolquí');
  await screen.findByText(/No hay turnos reservados en Sangolquí/);
  await user.click(await button('Confirmar cierre'));
  await screen.findByText('Cierre registrado.');
  overrides['POST /calendar/closures/preview'] = () => [200, { known_site: true, appointments: 1 }];
  overrides['POST /calendar/closures'] = () => [201, { cancelled_appointments: [{ case_id: 'c1', slot_id: 's1' }] }];
  await fillClosure('Sangolquí');
  await screen.findByText(/Se cancelarán 1 turno\(s\) reservados en Sangolquí/);
  await user.click(await button('Confirmar cierre y cancelar 1 turno(s)'));
  await screen.findByText(/Se cancelaron 1 turno\(s\); los estudiantes verán el motivo/);
  // Una sede mal escrita no se puede confirmar.
  overrides['POST /calendar/closures/preview'] = () => [200, { known_site: false, appointments: 0 }];
  await fillClosure('Sangolqui');
  await screen.findByText(/No existe una sede llamada «Sangolqui»/);
  expect(screen.queryByRole('button', { name: /Confirmar cierre/ })).toBeNull();
  await user.click(await button('Volver y corregir'));
  // Al volver se conserva lo escrito: solo hay que corregir la sede.
  expect((screen.getByLabelText('Sede', { exact: true }) as HTMLInputElement).value).toBe('Sangolqui');
  expect((screen.getByLabelText('Motivo (lo verán los estudiantes)') as HTMLInputElement).value).toBe('Mantenimiento');
  const year = screen.getByLabelText('Año', { exact: true });
  await user.clear(year);
  await user.type(year, '2027');
  await user.type(screen.getByLabelText('Fuente del calendario'), 'Calendario de pruebas');
  await user.click(await button('Agregar feriado'));
  const holiday = within(screen.getByRole('group', { name: 'Feriado 1' }));
  await user.type(holiday.getByLabelText('Fecha'), '2027-07-14');
  await user.selectOptions(holiday.getByLabelText('Tipo de feriado'), 'canton');
  await user.type(holiday.getByLabelText('Provincia'), 'Pichincha');
  await user.type(holiday.getByLabelText('Cantón'), 'Rumiñahui');
  await user.type(holiday.getByLabelText('Motivo'), 'Fundación');
  await user.click(await button('Crear borrador'));
  await screen.findByText(/Borrador creado/);
  expect((screen.getByLabelText('ID de la versión') as HTMLInputElement).value).toBe('cal1');
  await user.click(screen.getByLabelText(/Confirmo la publicación/));
  await user.click(await button('Publicar versión'));
  await screen.findByText('Versión 3 del año 2027 publicada.');
  expect(posts()).toEqual([
    { method: 'POST', path: '/sites', body: expect.objectContaining({ nombre: 'Sangolquí', hora_apertura: '07:00', hora_cierre: '16:00' }) },
    { method: 'POST', path: '/calendar/closures/preview', body: { site: 'Sangolquí', day: '2027-06-21' } },
    { method: 'POST', path: '/calendar/closures', body: { site: 'Sangolquí', day: '2027-06-21', reason: 'Mantenimiento', fuente: 'manual' } },
    { method: 'POST', path: '/calendar/closures/preview', body: { site: 'Sangolquí', day: '2027-06-21' } },
    { method: 'POST', path: '/calendar/closures', body: { site: 'Sangolquí', day: '2027-06-21', reason: 'Mantenimiento', fuente: 'manual' } },
    { method: 'POST', path: '/calendar/closures/preview', body: { site: 'Sangolqui', day: '2027-06-21' } },
    { method: 'POST', path: '/calendar/versions', body: { anio: 2027, fuente: 'Calendario de pruebas', feriados: [
      { fecha: '2027-07-14', tipo: 'local', ambito: 'canton', motivo: 'Fundación', provincia: 'Pichincha', canton: 'Rumiñahui', sede_id: null },
    ] } },
    { method: 'POST', path: '/calendar/versions/cal1/publish', body: {} },
  ]);
});

test('administración UAR: crea un perfil desde campos y permite activarlo y revocarlo', async () => {
  let status = 'draft';
  const user = open('uar', baseCase('CURRICULO_APROBADO'));
  overrides['GET /crypto-profiles'] = () => [200, [{ profile_id: 'perfil-demo', version: '1.0.0', status }]];
  overrides['POST /crypto-profiles'] = () => [201, {}];
  overrides['POST /crypto-profiles/perfil-demo/activate'] = () => { status = 'active'; return [200, {}]; };
  overrides['POST /crypto-profiles/perfil-demo/revoke'] = () => { status = 'revoked'; return [200, {}]; };
  await user.click(await button('Perfiles y verificación'));
  await user.type(screen.getByLabelText('Identificador del perfil'), 'perfil-demo');
  await user.type(screen.getByLabelText('Identificador de la autoridad'), 'ca-demo');
  await user.selectOptions(screen.getByLabelText('Cómo identificar el certificado'), 'hash');
  await user.type(screen.getByLabelText('Huella SHA-256', { exact: true }), 'ab'.repeat(32));
  await user.click(await button('Crear perfil'));
  await screen.findByText('Perfil creado como borrador.');
  expect(posts()[0]).toEqual({
    method: 'POST', path: '/crypto-profiles', body: expect.objectContaining({
      profile_id: 'perfil-demo', version: '1.0.0', status: 'draft', allowed_digests: ['SHA-256'],
      allowed_signature_schemes: [{ algorithm: 'ECDSA-P256', min_key_bits: 256, pades_level: 'PAdES-B-LT' }],
      trust_anchors: [{ ca_id: 'ca-demo', role_scope: 'UREG', is_test_ca: true, fingerprint_sha256: 'ab'.repeat(32) }],
      revocation_policy: expect.objectContaining({ mode: 'fail-closed', check_ocsp: true, check_crl: true }),
    }),
  });
  for (const action of ['activate', 'revoke']) {
    await user.selectOptions(screen.getByLabelText('Acción para perfil-demo'), action);
    await user.click(screen.getByLabelText(/Confirmo el cambio de estado/));
    await user.click(await button('Aplicar cambio'));
    await screen.findByText(action === 'activate' ? 'Activo' : 'Revocado', { exact: true });
  }
  expect(posts().slice(1).map(item => item.path)).toEqual([
    '/crypto-profiles/perfil-demo/activate', '/crypto-profiles/perfil-demo/revoke',
  ]);
});

test('administración UAR: muestra el resultado de auditoría y el estado del servicio', async () => {
  const user = open('uar', baseCase('SOLICITADO'));
  overrides['GET /audit/verify'] = () => [200, { valid: false, total: 12, broken_seq: 9, reason: 'Cadena alterada' }];
  overrides['GET /health'] = () => [200, { status: 'ok', mode: 'postgres' }];
  await user.click(await button('Auditoría'));
  await user.click(await button('Verificar auditoría'));
  expect(await screen.findByText(/Eventos: 12 · Evento 9 · Cadena alterada/)).toBeTruthy();
  await user.click(await button('Consultar estado'));
  expect(await screen.findByText('Servicio disponible · postgres')).toBeTruthy();
});

test('resumen estudiante: muestra el siguiente paso y el acceso para agendar', async () => {
  open('estudiante', baseCase('LISTO_PARA_RETIRO'));
  expect(await screen.findByText('LO QUE SIGUE EN TU TRÁMITE')).toBeTruthy();
  expect(document.querySelector('.next-step-banner')?.textContent).toContain('Tu título está listo. Agenda un turno para retirarlo.');
  expect(screen.getByRole('button', { name: /Agendar un turno/ })).toBeTruthy();
});

test('impedimento: indica la etapa, ubica el avance y envía la nota del estudiante', async () => {
  const user = open('estudiante', baseCase('DETENIDO', { reason: 'Falta aprobar Control', detained_stage: 'uar' }));
  await screen.findByText(/Motivo del impedimento · Revisión UAR/);
  expect(screen.getByRole('img', { name: '2 de 5 etapas completadas' })).toBeTruthy();
  overrides['POST /cases/c1/resubmit'] = () => [200, (current = baseCase('CURRICULO_APROBADO'))];
  await user.type(screen.getByLabelText(/Nota para la revisión/), 'Ya aprobé Control');
  await user.click(await button(/reenviar/));
  await waitFor(() => expect(posts()).toEqual([{ method: 'POST', path: '/cases/c1/resubmit', body: { note: 'Ya aprobé Control' } }]));
});

test('turno: el estudiante cancela su cita indicando el motivo', async () => {
  const user = open('estudiante', baseCase('TURNO_AGENDADO', booked));
  await user.click(await button('Agendar retiro'));
  overrides['POST /cases/c1/appointment/cancel'] = () => [200, (current = baseCase('LISTO_PARA_RETIRO'))];
  await user.click(await button(/Cancelar mi turno/));
  expect((await button('Cancelar turno')).disabled).toBe(true);
  await user.type(screen.getByLabelText(/Motivo de la cancelación/), 'Viaje');
  await user.click(await button('Cancelar turno'));
  await screen.findByText(/Tu turno fue cancelado/);
  expect(posts()).toEqual([{ method: 'POST', path: '/cases/c1/appointment/cancel', body: { reason: 'Viaje' } }]);
});

test('turno: la UAR registra la inasistencia solo cuando ya pasó la hora', async () => {
  const past = { ...slotA, starts_at: '2026-01-05T15:00:00Z' };
  const user = open('uar', baseCase('TURNO_AGENDADO', { appointment: 's1', appointment_slot: past }));
  await user.click(await button('Entregas'));
  await user.click(await button(/Ver expediente/));
  expect(screen.queryByRole('button', { name: 'Cancelar turno' })).toBeNull();
  await user.click(await button('Registrar inasistencia'));
  await user.type(screen.getByLabelText(/Detalle de la inasistencia/), 'No se presentó');
  await user.click(await button('Registrar inasistencia'));
  await waitFor(() => expect(posts()).toEqual([{ method: 'POST', path: '/cases/c1/appointment/cancel', body: { reason: 'No se presentó', no_show: true } }]));
});

test('UAR: asigna el director eligiéndolo de la lista de cuentas', async () => {
  overrides['GET /directors'] = () => [200, [{ id: 'd-uuid', username: 'director.civil', display_name: 'Directora Civil' }]];
  overrides['GET /careers'] = () => [200, [{ name: 'Medicina', ces_estado: 'vigente', director_id: 'd-old', director_username: 'director.anterior' }]];
  const user = open('uar', baseCase('SOLICITADO'));
  await user.click(await button(/Ver expediente/));
  // Se ve quién dirige hoy la carrera y que el cambio afecta a todas sus solicitudes.
  await screen.findByText('director.anterior');
  screen.getByText(/aplica a todas las solicitudes de Medicina/);
  await user.selectOptions(await screen.findByLabelText('Cambiar director de la carrera'), 'd-uuid');
  await user.click(await button('Cambiar director'));
  await waitFor(() => expect(posts()).toEqual([{ method: 'PUT', path: '/careers/Medicina/director', body: { director_id: 'd-uuid' } }]));
  await screen.findByText('Directora Civil revisará las solicitudes de Medicina.');
});

test('administración UAR: registra una carrera con su estado CES y la lista', async () => {
  let catalog: Career[] = [{ id: 'k1', name: 'Medicina', ces_estado: 'vigente', eligible: true, director_username: 'director1' }];
  overrides['GET /careers'] = () => [200, catalog];
  overrides['PUT /careers/Carrera%20antigua'] = body => {
    const saved = { id: 'k2', name: 'Carrera antigua', ces_estado: body.ces_estado, eligible: false, director_username: null };
    catalog = [...catalog, saved];
    return [200, saved];
  };
  const user = open('uar', baseCase('SOLICITADO'));
  await user.click(await button('Carreras'));
  await screen.findByText('director1');
  // Una carrera existente no se vuelve a teclear: se elige de la lista.
  await user.type(screen.getByLabelText('Nombre de la nueva carrera'), 'medicina');
  await user.click(await button('Registrar carrera'));
  await screen.findByText(/«Medicina» ya está en el catálogo/);
  await user.clear(screen.getByLabelText('Nombre de la nueva carrera'));
  await user.type(screen.getByLabelText('Nombre de la nueva carrera'), 'Carrera antigua');
  await user.selectOptions(screen.getByLabelText('Estado CES'), 'no_vigente');
  await user.click(await button('Registrar carrera'));
  await screen.findByText('Carrera antigua: No vigente (sin emisión).');
  expect(await screen.findByText('Sin asignar')).toBeTruthy();
  expect(posts()).toEqual([{ method: 'PUT', path: '/careers/Carrera%20antigua', body: { ces_estado: 'no_vigente' } }]);
  expect((screen.getByLabelText('Carrera') as HTMLSelectElement).value).toBe('Carrera antigua');
});

test('administración UAR: asigna el director desde el catálogo de carreras', async () => {
  overrides['GET /careers'] = () => [200, [{ id: 'k1', name: 'Medicina', ces_estado: 'vigente', eligible: true, director_id: null, director_username: null }]];
  overrides['GET /directors'] = () => [200, [{ id: 'd-uuid', username: 'director.med', display_name: 'Directora Medicina' }]];
  const user = open('uar', baseCase('SOLICITADO'));
  await user.click(await button('Carreras'));
  await user.click(await button('Editar'));
  await screen.findByText(/Actual: Sin asignar/);
  await user.selectOptions(screen.getByLabelText('Director'), 'd-uuid');
  await user.click(await button('Asignar director'));
  await screen.findByText('Directora Medicina revisará las solicitudes de Medicina.');
  expect(posts()).toEqual([{ method: 'PUT', path: '/careers/Medicina/director', body: { director_id: 'd-uuid' } }]);
});

test('impedimento: muestra el motivo y permite reenviar', async () => {
  const user = open('estudiante', baseCase('DETENIDO', { reason: 'Falta el certificado de prácticas' }));
  await screen.findByText('Falta el certificado de prácticas');
  overrides['POST /cases/c1/resubmit'] = () => [200, (current = baseCase('SOLICITADO'))];
  await user.click(await button(/reenviar/));
  await screen.findByText('Tu solicitud fue reenviada a revisión.');
  expect(screen.queryByText('Falta el certificado de prácticas')).toBeNull();
});

test('revisión curricular: el impedimento exige motivo', async () => {
  const user = open('director', baseCase('SOLICITADO'));
  await user.click(await button(/Ver expediente/));
  expect(await screen.findByRole('dialog', { name: /Medicina/ })).toBeTruthy();
  await user.click(await button('Registrar impedimento'));
  const submit = await button('Registrar impedimento');
  expect(submit.disabled).toBe(true);
  await user.type(screen.getByRole('textbox'), 'Faltan créditos');
  await user.click(submit);
  await waitFor(() => expect(posts()).toEqual([{ method: 'POST', path: '/cases/c1/review/curricular', body: { approved: false, reason: 'Faltan créditos' } }]));
  expect(sent.some(s => s.path === '/slots')).toBe(false);
});

test('director: cierra el detalle de la malla con Escape', async () => {
  const user = open('director', baseCase('SOLICITADO'));
  await user.click(await button(/Ver expediente/));
  await screen.findByRole('dialog', { name: /Medicina/ });
  await user.keyboard('{Escape}');
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
});

test('revisión curricular: el director aprueba y no puede subir archivos', async () => {
  const user = open('director', baseCase('SOLICITADO'));
  await user.click(await button(/Ver expediente/));
  expect(document.querySelector('input[type=file]')).toBeNull();
  overrides['POST /cases/c1/review/curricular'] = () => [200, (current = baseCase('CURRICULO_APROBADO'))];
  await user.click(await button(/Cumple la malla curricular/));
  await screen.findByText('Cumplimiento curricular registrado.');
  expect(posts()).toEqual([{ method: 'POST', path: '/cases/c1/review/curricular', body: { approved: true, reason: '' } }]);
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.queryByRole('button', { name: /Cumple la malla curricular/ })).toBeNull();
});

test('revisión UAR: la corrección lleva el motivo escrito', async () => {
  const user = open('uar', baseCase('CURRICULO_APROBADO'));
  await user.click(await button(/Ver expediente/));
  await user.click(await button('Solicitar corrección'));
  await user.type(screen.getByRole('textbox', { name: /Corrección solicitada/ }), 'Cédula ilegible');
  await user.click(await button('Solicitar corrección'));
  await waitFor(() => expect(posts()[0]).toEqual({ method: 'POST', path: '/cases/c1/review/uar', body: { approved: false, reason: 'Cédula ilegible' } }));
});

test.each(['SOLICITADO', 'EN_LEGALIZACION', 'ENTREGADO'])('agenda: no se ofrece con el expediente en %s', async state => {
  const user = open('estudiante', baseCase(state));
  await user.click(await button('Agendar retiro'));
  expect(screen.queryByRole('radio')).toBeNull();
  expect(screen.queryByRole('button', { name: /Confirmar/ })).toBeNull();
});

test('agenda: muestra ambos mensajes, no pide datos del familiar y reserva', async () => {
  const user = open('estudiante', baseCase('LISTO_PARA_RETIRO'));
  await user.click(await button('Agendar retiro'));
  const form = (await button(/Confirmar turno/)).closest('form')!;
  // Las indicaciones aparecen una sola vez en la página, fuera del formulario.
  screen.getByText(PERSONAL_MESSAGE);
  screen.getByText(FAMILY_MESSAGE);
  expect(within(form).queryByText(PERSONAL_MESSAGE)).toBeNull();
  expect(form.querySelectorAll('textarea,input:not([type=radio])')).toHaveLength(0);
  await user.click(within(form).getByRole('radio', { name: /Sangolquí/ }));
  await user.click(await button(/Confirmar turno/));
  await waitFor(() => expect(posts()).toEqual([{ method: 'POST', path: '/cases/c1/appointment', body: { slot_id: 's1', reason: '' } }]));
  await screen.findByText(/Tu turno quedó agendado para el 1 de marzo de 2027.*Sangolquí/);
});

test('director: resalta materias y requisitos pendientes de la malla', async () => {
  const data = baseCase('SOLICITADO', { review_evidence: {
    source: 'Registro académico', academic_status: 'pendiente', curriculum: {
      version: '2026', courses: [
        { code: 'MAT1', name: 'Matemática', credits: 4, approved: true },
        { code: 'FIS1', name: 'Física', credits: 3, approved: false },
      ], requirements: [{ name: 'Prácticas', fulfilled: false }],
    },
  } });
  const user = open('director', data);
  expect(await screen.findByText('1 solicitud espera tu revisión')).toBeTruthy();
  await user.click(await button(/Ver expediente/));
  await screen.findByText('Antes de aprobar: revisa lo que falta');
  const pendingSummary = document.querySelector('.curriculum-pending')?.textContent;
  expect(pendingSummary).toContain('Materias pendientes: Física.');
  expect(pendingSummary).toContain('Requisitos pendientes: Prácticas.');
  expect(screen.getByText('Física').closest('tr')?.classList.contains('curriculum-row-pending')).toBe(true);
  expect(screen.getByText('Prácticas').parentElement?.classList.contains('curriculum-item-pending')).toBe(true);
  screen.getByText(/No puedes aprobar mientras la malla tenga materias o requisitos pendientes/);
});

test('agenda: si otra persona toma el turno se avisa y se recargan los horarios', async () => {
  const user = open('estudiante', baseCase('LISTO_PARA_RETIRO'));
  await user.click(await button('Agendar retiro'));
  overrides['POST /cases/c1/appointment'] = () => [409, { detail: 'El cupo ya fue reservado por otro expediente' }];
  overrides['GET /slots'] = () => [200, [slotB]];
  await user.click(await screen.findByRole('radio', { name: /Sangolquí/ }));
  await user.click(await button(/Confirmar turno/));
  await screen.findByText('Ese horario acaba de ocuparse. Elige otro turno disponible.');
  await waitFor(() => expect(screen.queryByRole('radio', { name: /Sangolquí/ })).toBeNull());
});

test('reagendamiento: el estudiante ve su turno y debe indicar motivo', async () => {
  const user = open('estudiante', baseCase('TURNO_AGENDADO', booked));
  await user.click(await button('Agendar retiro'));
  const card = (await screen.findByText('Turno reservado')).parentElement!;
  expect(card.textContent).toMatch(/1 de marzo de 2027.*Sangolquí/);
  await user.click(await screen.findByRole('radio', { name: /Latacunga/ }));
  expect((await button(/Confirmar cambio/)).disabled).toBe(true);
  await user.type(screen.getByLabelText(/Motivo del cambio/), 'Viaje');
  await user.click(await button(/Confirmar cambio/));
  await waitFor(() => expect(posts()[0].body).toEqual({ slot_id: 's2', reason: 'Viaje' }));
});

test('reagendamiento: la UAR también debe indicar motivo', async () => {
  const user = open('uar', baseCase('TURNO_AGENDADO', booked));
  await user.click(await button('Entregas'));
  await user.click(await button(/Ver expediente/));
  await user.click(await button('Reagendar turno'));
  await user.click(await screen.findByRole('radio', { name: /Latacunga/ }));
  expect((await button(/Confirmar cambio/)).disabled).toBe(true);
  await user.type(screen.getByLabelText(/Motivo del cambio/), 'Cierre de sede');
  await user.click(await button(/Confirmar cambio/));
  await waitFor(() => expect(posts()[0].body).toEqual({ slot_id: 's2', reason: 'Cierre de sede' }));
});

test('copia provisional: descarga el PDF durante la legalización', async () => {
  overrides['GET /cases/c1/provisional-copy'] = () => [200, '%PDF-1.4\nCOPIA PROVISIONAL'];
  const NativeURL = URL;
  const createObjectURL = vi.fn((_blob: Blob) => 'blob:provisional');
  class URLWithBlob extends NativeURL {
    static createObjectURL = createObjectURL;
    static revokeObjectURL = vi.fn();
  }
  vi.stubGlobal('URL', URLWithBlob);
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  const user = open('estudiante', baseCase('EN_LEGALIZACION'));
  await user.click(await button(/Ver copia provisional/));
  await waitFor(() => expect(createObjectURL).toHaveBeenCalled());
  expect(createObjectURL.mock.calls[0][0].type).toBe('application/pdf');
  expect(sent).toContainEqual({ method: 'GET', path: '/cases/c1/provisional-copy', body: undefined });
  expect(click).toHaveBeenCalled();
  expect(screen.queryByRole('dialog')).toBeNull();
});

test('copia provisional: tras la legalización (410) se oculta el acceso', async () => {
  const user = open('estudiante', baseCase('EN_LEGALIZACION'));
  const trigger = await button(/Ver copia provisional/);
  overrides['GET /cases/c1/provisional-copy'] = () => { current = baseCase('PENDIENTE_CONFIRMACION_DEMO'); return [410, { detail: 'La copia provisional dejó de estar disponible' }]; };
  await user.click(trigger);
  await screen.findByText('La copia provisional dejó de estar disponible');
  await waitFor(() => expect(screen.queryByRole('button', { name: /Ver copia provisional/ })).toBeNull());
  expect(screen.queryByRole('dialog')).toBeNull();
});

async function openDelivery() {
  const user = open('uar', baseCase('TURNO_AGENDADO', booked));
  await user.click(await button('Entregas'));
  await user.click(await button(/Ver expediente/));
  return user;
}

test('retiro personal: solo pide la cédula original', async () => {
  const user = await openDelivery();
  await user.click(screen.getByRole('radio', { name: 'Estudiante' }));
  expect(screen.getAllByRole('checkbox')).toHaveLength(1);
  expect((await button('Registrar entrega')).disabled).toBe(true);
  await user.click(screen.getByRole('checkbox', { name: /cédula original/ }));
  await user.click(await button('Registrar entrega'));
  expect(posts()).toHaveLength(0);
  await user.click(await button('Confirmar entrega'));
  await waitFor(() => expect(posts()[0].body).toEqual({ identity_checked: true, recipient: 'estudiante' }));
});

test('retiro familiar: exige identidad y autorización', async () => {
  const user = await openDelivery();
  await user.click(screen.getByRole('radio', { name: 'Familiar' }));
  await user.click(screen.getByRole('checkbox', { name: /identidad del familiar/ }));
  expect((await button('Registrar entrega')).disabled).toBe(true);
  await user.click(screen.getByRole('checkbox', { name: /autorización firmada/ }));
  await user.click(await button('Registrar entrega'));
  expect(posts()).toHaveLength(0);
  await user.click(await button('Confirmar entrega'));
  await waitFor(() => expect(posts()[0].body).toEqual({ identity_checked: true, recipient: 'familiar' }));
});

test('entrega rechazada: el 409 de la API confirma que el motivo quedó registrado', async () => {
  overrides['POST /cases/c1/deliver'] = () => [409, { detail: 'Se requiere turno e identidad verificada' }];
  const user = await openDelivery();
  await user.click(screen.getByRole('radio', { name: 'Familiar' }));
  await user.click(await button('No se puede entregar'));
  await user.type(screen.getByRole('textbox'), 'Falta autorización');
  await user.click(await button('Registrar rechazo'));
  await screen.findByText('Entrega rechazada. El motivo quedó registrado.');
  expect(posts()[0].body).toEqual({ identity_checked: false, recipient: 'familiar', reason: 'Falta autorización' });
});

test('constancia: conserva los bytes del PDF y rechaza otros archivos', async () => {
  const user = open('uar', baseCase('PENDIENTE_CONSTANCIA_ENTREGA', { recipient: 'familiar' }));
  await user.click(await button('Entregas'));
  await user.click(await button(/Ver expediente/));
  const input = screen.getByLabelText('Constancia de entrega en PDF');
  await user.upload(input, new File(['hola'], 'falso.pdf', { type: 'application/pdf' }));
  await user.click(await button(/Cargar constancia/));
  await screen.findByText('El archivo no es un PDF válido.');
  expect(posts()).toHaveLength(0);

  const bytes = new Uint8Array([...new TextEncoder().encode('%PDF-1.7\n'), 0xe2, 0xe3, 0xcf, 0xd3, 0x00, 0xff]);
  await user.upload(input, new File([bytes], 'acta.pdf', { type: 'application/pdf' }));
  await user.click(await button(/Cargar constancia/));
  await waitFor(() => expect(posts()).toHaveLength(1));
  expect(posts()[0].body.file_name).toBe('acta.pdf');
  expect([...atob(posts()[0].body.content_base64)].map(c => c.charCodeAt(0))).toEqual([...bytes]);
});

test('errores: los 422 de validación se muestran como texto', async () => {
  overrides['POST /slots'] = () => [422, { detail: [{ msg: 'Value error, starts_at debe incluir zona horaria' }] }];
  const user = open('uar', baseCase('SOLICITADO'));
  await user.click(await button('Agenda'));
  await user.type(screen.getByLabelText('Fecha'), '2027-03-01');
  await user.type(screen.getByLabelText('Hora'), '08:00');
  await user.type(screen.getByLabelText('Sede'), 'Sangolquí');
  await user.click(await button('Publicar turno'));
  await screen.findByText('starts_at debe incluir zona horaria');
});

test('sesión vencida: vuelve al inicio de sesión y borra el token', async () => {
  overrides['GET /cases'] = () => [401, { detail: 'Sesión inválida o expirada' }];
  open('estudiante', baseCase('SOLICITADO'));
  await screen.findByText('Tu sesión terminó. Inicia sesión nuevamente.');
  await button(/Iniciar sesión/);
  expect(sessionStorage.getItem('portal-access-token')).toBeNull();
});

test('UAR: filtra expedientes por etapa del trámite', async () => {
  overrides['GET /cases'] = () => [200, [
    baseCase('CURRICULO_APROBADO', { id: 'revision1' }),
    baseCase('EN_LEGALIZACION', { id: 'legalizacion1' }),
    baseCase('TURNO_AGENDADO', { id: 'retiro1' }),
  ]];
  const user = open('uar', baseCase('SOLICITADO'));
  await screen.findByText('revision1');
  await user.selectOptions(screen.getByLabelText('Etapa del trámite'), '2');
  expect(screen.getByText('legalizacion1')).toBeTruthy();
  expect(screen.queryByText('revision1')).toBeNull();
  expect(screen.queryByText('retiro1')).toBeNull();
});

test('solicitud: un rechazo de la API se muestra dentro del formulario', async () => {
  overrides['GET /careers'] = () => [200, [{ name: 'Medicina', ces_estado: 'vigente' }]];
  overrides['POST /cases'] = () => [409, { detail: 'Ya tienes una solicitud activa para esta carrera' }];
  const user = open('estudiante', baseCase('SOLICITADO', { career: 'Ingeniería Civil' }));
  await user.click(await button('Nueva solicitud'));
  await user.selectOptions(await screen.findByLabelText('Carrera'), 'Medicina');
  await user.click(await button(/Enviar solicitud/));
  const dialog = await screen.findByRole('dialog');
  await within(dialog).findByText('Ya tienes una solicitud activa para esta carrera');
});

test('turno cancelado: el estudiante ve quién lo canceló y el motivo', async () => {
  const user = open('estudiante', baseCase('LISTO_PARA_RETIRO', {
    last_cancellation: { at: '2027-02-10T15:00:00Z', kind: 'cierre', reason: 'Cierre de sede: mantenimiento' },
  }));
  await screen.findByText(/Tu turno se canceló porque la sede no atenderá ese día/);
  screen.getByText('Motivo: mantenimiento');
  await user.click(await button('Agendar retiro'));
  await screen.findByText(/Elige un nuevo turno/);
});

test('turno ya iniciado: el estudiante no ve la opción de cancelar', async () => {
  const past = { ...slotA, starts_at: '2020-03-01T13:00:00Z' };
  const user = open('estudiante', baseCase('TURNO_AGENDADO', { appointment: 's1', appointment_slot: past }));
  await user.click(await button('Agendar retiro'));
  await screen.findByText(/Tu turno ya comenzó, así que no se puede cancelar/);
  expect(screen.queryByRole('button', { name: /Cancelar mi turno/ })).toBeNull();
});

test('reingreso: el director ve la nota del estudiante y el motivo anterior', async () => {
  const resubmission = { at: '2027-02-10T15:00:00Z', stage: 'curricular' as const, note: 'Ya aprobé Control', previous_reason: 'Falta aprobar Control' };
  const user = open('director', baseCase('SOLICITADO', { resubmission }));
  await screen.findByText('Reenviada');
  await user.click(await button(/Ver expediente/));
  await screen.findByText('Nota del estudiante: Ya aprobé Control');
  screen.getByText('Motivo anterior: Falta aprobar Control');
});

test('reingreso: la UAR ve la corrección del estudiante en el detalle', async () => {
  const resubmission = { at: '2027-02-10T15:00:00Z', stage: 'uar' as const, note: '', previous_reason: 'Acta ilegible' };
  const user = open('uar', baseCase('CURRICULO_APROBADO', { resubmission }));
  await user.click(await button(/Ver expediente/));
  await screen.findByText('Motivo anterior: Acta ilegible');
  screen.getByText('El estudiante no dejó una nota.');
});

test('varias solicitudes: el estudiante ve primero la que espera una acción suya', async () => {
  const waiting = baseCase('SOLICITADO', { id: 'c0', career: 'Ingeniería Civil' });
  overrides['GET /cases'] = () => [200, [waiting, baseCase('DETENIDO', { reason: 'Falta el acta de grado', detained_stage: 'uar' })]];
  open('estudiante', waiting);
  await screen.findByText(/Falta el acta de grado/);
  expect((screen.getByLabelText('Solicitud') as HTMLSelectElement).value).toBe('c1');
});

test('solicitud: no ofrece las carreras con una solicitud en curso', async () => {
  overrides['GET /careers'] = () => [200, [{ name: 'Medicina', ces_estado: 'vigente' }, { name: 'Ingeniería Civil', ces_estado: 'vigente' }]];
  const user = open('estudiante', baseCase('SOLICITADO'));
  await user.click(await button('Nueva solicitud'));
  await screen.findByRole('option', { name: 'Ingeniería Civil' });
  expect(screen.queryByRole('option', { name: 'Medicina' })).toBeNull();
  screen.getByText(/en las que no tienes una solicitud en curso/);
});

test('avisos: la campana cuenta lo que espera al rol y abre el expediente', async () => {
  const user = open('uar', baseCase('PENDIENTE_CONFIRMACION_DEMO', { updated_at: '2027-02-10T15:00:00Z', student_username: 'ana' }));
  await user.click(await button('Avisos: 1 nuevo(s)'));
  const dialog = await screen.findByRole('dialog');
  within(dialog).getByText('SENESCYT registró la resolución: confirma el título');
  within(dialog).getByText('Nuevo');
  await user.click(within(dialog).getByRole('button', { name: 'Abrir' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  await button(/Confirmar título listo/);
  screen.getByRole('button', { name: 'Avisos' });
});

test('UAR: confirmar el título pide confirmación y avisa si no hay turnos', async () => {
  overrides['GET /slots'] = () => [200, []];
  const user = open('uar', baseCase('PENDIENTE_CONFIRMACION_DEMO'));
  await user.click(await button(/Ver expediente/));
  await user.click(await button(/Confirmar título listo/));
  expect(posts()).toEqual([]);
  await screen.findByText(/No hay turnos publicados/);
  overrides['POST /cases/c1/confirm'] = () => [200, (current = baseCase('LISTO_PARA_RETIRO'))];
  await user.click(await button(/Sí, el título está listo/));
  await waitFor(() => expect(posts()).toEqual([{ method: 'POST', path: '/cases/c1/confirm', body: {} }]));
});

test('UAR: durante la legalización muestra el ID para SENESCYT y permite copiarlo', async () => {
  const user = open('uar', baseCase('EN_LEGALIZACION'));
  await user.click(await button(/Ver expediente/));
  await screen.findByText(/Envía este ID de petición a SENESCYT/);
  await user.click(await button(/Copiar ID/));
  await button(/ID copiado/);
  expect(await navigator.clipboard.readText()).toBe('c1');
});

test('UAR: la lista muestra primero lo que espera a la UAR', async () => {
  const waiting = baseCase('SOLICITADO', { id: 'c0', career: 'Ingeniería Civil', updated_at: '2027-02-12T15:00:00Z' });
  overrides['GET /cases'] = () => [200, [waiting, baseCase('CURRICULO_APROBADO', { updated_at: '2027-02-01T15:00:00Z' })]];
  const user = open('uar', waiting);
  await button('Por atender (1)');
  expect(screen.queryByText('Ingeniería Civil')).toBeNull();
  await user.click(await button('Todos (2)'));
  const rows = screen.getAllByRole('row').slice(1).map(row => row.textContent);
  expect(rows[0]).toContain('Medicina');
  expect(rows[1]).toContain('Ingeniería Civil');
});

test('SENESCYT: un ID que no existe se explica sin el mensaje técnico', async () => {
  mockPdfDigest();
  overrides['POST /cases/c1/documents'] = () => [404, { detail: 'Expediente inexistente' }];
  await startResolution(demoPdf());
  expect((await screen.findByRole('alert')).textContent).toContain('No existe una petición con ese ID');
});

test('agenda UAR: no deja publicar un turno en fin de semana', async () => {
  const user = open('uar', baseCase('SOLICITADO'));
  await user.click(await button('Agenda'));
  fireEvent.change(await screen.findByLabelText(/Fecha/), { target: { value: '2027-03-06' } });
  await screen.findByText('Elige un día de lunes a viernes.');
  expect((await button(/Publicar turno/)).disabled).toBe(true);
});

test('saludo: usa el nombre visible y, si no hay, no muestra el usuario', async () => {
  sessionStorage.setItem('portal-display-name', 'Ana Pérez');
  open('estudiante', baseCase('SOLICITADO'));
  await screen.findByRole('heading', { name: 'Hola, Ana Pérez' });
  cleanup();
  sessionStorage.removeItem('portal-display-name');
  open('estudiante', baseCase('SOLICITADO'));
  await screen.findByRole('heading', { name: 'Hola' });
});

