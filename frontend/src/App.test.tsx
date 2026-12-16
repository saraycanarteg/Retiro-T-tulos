import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import App from './App';
import { FAMILY_MESSAGE, PERSONAL_MESSAGE, type CaseData, type Role } from './domain';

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
    return new Response(JSON.stringify(payload), { status });
  }));
});
afterEach(() => { cleanup(); sessionStorage.clear(); vi.unstubAllGlobals(); });

test('solicitud: el estudiante elige carrera y se envía a la API', async () => {
  const user = open('estudiante', baseCase('ENTREGADO'));
  await user.click(await button('Nueva solicitud'));
  await user.selectOptions(screen.getByLabelText('Carrera'), 'Ingeniería Civil');
  await user.click(await button(/Enviar solicitud/));
  await waitFor(() => expect(posts()).toEqual([{ method: 'POST', path: '/cases', body: { career: 'Ingeniería Civil' } }]));
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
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
  await user.click(await button('Registrar impedimento'));
  const submit = await button('Registrar impedimento');
  expect(submit.disabled).toBe(true);
  await user.type(screen.getByRole('textbox'), 'Faltan créditos');
  await user.click(submit);
  await waitFor(() => expect(posts()).toEqual([{ method: 'POST', path: '/cases/c1/review/curricular', body: { approved: false, reason: 'Faltan créditos' } }]));
  expect(sent.some(s => s.path === '/slots')).toBe(false);
});

test('revisión curricular: el director aprueba y no puede subir archivos', async () => {
  const user = open('director', baseCase('SOLICITADO'));
  await user.click(await button(/Ver expediente/));
  expect(document.querySelector('input[type=file]')).toBeNull();
  overrides['POST /cases/c1/review/curricular'] = () => [200, (current = baseCase('CURRICULO_APROBADO'))];
  await user.click(await button(/Cumple la malla curricular/));
  await screen.findByText('Cumplimiento curricular registrado.');
  expect(posts()).toEqual([{ method: 'POST', path: '/cases/c1/review/curricular', body: { approved: true, reason: '' } }]);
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
  within(form).getByText(PERSONAL_MESSAGE);
  within(form).getByText(FAMILY_MESSAGE);
  expect(form.querySelectorAll('textarea,input:not([type=radio])')).toHaveLength(0);
  await user.click(within(form).getByRole('radio', { name: /Sangolquí/ }));
  await user.click(await button(/Confirmar turno/));
  await waitFor(() => expect(posts()).toEqual([{ method: 'POST', path: '/cases/c1/appointment', body: { slot_id: 's1', reason: '' } }]));
});

test('agenda: si otra persona toma el turno se avisa y se recargan los horarios', async () => {
  const user = open('estudiante', baseCase('LISTO_PARA_RETIRO'));
  await user.click(await button('Agendar retiro'));
  overrides['POST /cases/c1/appointment'] = () => [409, { detail: 'El cupo ya fue reservado por otro expediente' }];
  overrides['GET /slots'] = () => [200, [slotB]];
  await user.click(await screen.findByRole('radio', { name: /Sangolquí/ }));
  await user.click(await button(/Confirmar turno/));
  await screen.findByText('El cupo ya fue reservado por otro expediente');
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

test('copia provisional: muestra la marca y se cierra con Escape', async () => {
  const watermark = 'COPIA PROVISIONAL - NO OFICIAL - SIN LEGALIZACIÓN';
  overrides['GET /cases/c1/provisional-copy'] = () => [200, { watermark, issued_at: '2026-12-16T15:00:00Z', career: 'Medicina' }];
  const user = open('estudiante', baseCase('EN_LEGALIZACION'));
  await user.click(await button(/Ver copia provisional/));
  expect((await screen.findAllByText(watermark)).length).toBeGreaterThan(1);
  await user.keyboard('{Escape}');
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
  await waitFor(() => expect(posts()[0].body).toEqual({ identity_checked: true, recipient: 'estudiante' }));
});

test('retiro familiar: exige identidad y autorización', async () => {
  const user = await openDelivery();
  await user.click(screen.getByRole('radio', { name: 'Familiar' }));
  await user.click(screen.getByRole('checkbox', { name: /identidad del familiar/ }));
  expect((await button('Registrar entrega')).disabled).toBe(true);
  await user.click(screen.getByRole('checkbox', { name: /autorización firmada/ }));
  await user.click(await button('Registrar entrega'));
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
