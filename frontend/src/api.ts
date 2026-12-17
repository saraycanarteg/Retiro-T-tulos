import type { Role } from './domain';

export const API = '/api';
const ID = '[A-Za-z0-9_-]+';
const API_ROUTES = [
  '/(?:slots|sites|directors|health|auth/me|audit/verify|crypto/(?:profiles|verify))',
  `/calendar/(?:closures(?:/preview)?|versions(?:/${ID}/publish)?)`,
  `/crypto-profiles(?:/${ID}/(?:activate|revoke))?`,
  `/cases(?:/${ID}(?:/(?:appointment(?:/cancel)?|review/(?:curricular|uar)|resubmit|confirm|deliver|delivery-certificate|provisional-copy|documents(?:/${ID}/(?:verify|reverify|download))?))?)?`,
  "/careers(?:/[A-Za-z0-9_.!~*'()%-]+(?:/director)?)?",
];
const API_ROUTE_PATTERN = new RegExp(`^(?:${API_ROUTES.join('|')})$`);

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}
export type Call = <T>(path: string, body?: unknown, method?: 'POST' | 'PUT') => Promise<T>;
/** Los listados se tratan como vacíos si la API (o un modo demo) no devuelve una lista. */
export const asList = <T>(value: unknown): T[] => Array.isArray(value) ? value as T[] : [];

// FastAPI devuelve `detail` como texto (reglas de negocio) o como lista (validación 422).
export function errorDetail(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string' && detail) return detail;
  if (Array.isArray(detail)) {
    const messages = detail.map(item => String((item as { msg?: unknown })?.msg ?? '').replace(/^Value error, /, '')).filter(Boolean);
    if (messages.length) return messages.join(' · ');
  }
  return `No se pudo completar la solicitud (${status}).`;
}
export const errorMessage = (error: unknown, fallback = 'Ocurrió un error. Intenta de nuevo.') =>
  error instanceof TypeError ? 'No se pudo conectar con el servicio. Revisa tu conexión e intenta de nuevo.' : error instanceof Error ? error.message : fallback;

async function apiResponse(path: string, user: string, role: Role, body?: unknown, method: 'POST' | 'PUT' = 'POST'): Promise<Response> {
  if (!API_ROUTE_PATTERN.test(path)) throw new Error('La ruta solicitada no está permitida.');
  const endpoint = new URL(`${API}${path}`, window.location.origin);
  if (endpoint.origin !== window.location.origin || !endpoint.pathname.startsWith(`${API}/`)) throw new Error('El destino de la solicitud no está permitido.');
  const accessToken = sessionStorage.getItem('portal-access-token');
  const authHeaders: Record<string, string> = accessToken ? { Authorization: `Bearer ${accessToken}` } : { 'X-Demo-User': user, 'X-Demo-Role': role };
  const response = await fetch(endpoint, {
    credentials: 'same-origin',
    cache: 'no-store',
    method: body === undefined ? 'GET' : method,
    headers: { 'Content-Type': 'application/json', ...authHeaders },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw new ApiError(errorDetail(await response.json().catch(() => null), response.status), response.status);
  return response;
}

export async function request<T>(path: string, user: string, role: Role, body?: unknown, method?: 'POST' | 'PUT'): Promise<T> {
  return (await apiResponse(path, user, role, body, method)).json();
}

export async function downloadDocument(caseId: string, documentId: string, name: string, user: string, role: Role): Promise<void> {
  const response = await apiResponse(`/cases/${caseId}/documents/${documentId}/download`, user, role);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = name || 'documento';
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function downloadProvisionalCopy(caseId: string, user: string, role: Role): Promise<void> {
  const response = await apiResponse(`/cases/${caseId}/provisional-copy`, user, role);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = `copia-provisional-${caseId}.pdf`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function pdfPayload(file: File) {
  const content = await pdfToBase64(file);
  const bytes = Uint8Array.from(atob(content), character => character.charCodeAt(0));
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return {
    content_base64: content,
    file_name: file.name,
    media_type: 'application/pdf',
    expected_hash: Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join(''),
  };
}

export function parseJsonObject(text: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(text);
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error('El JSON debe contener un objeto.');
  }
  return parsed as Record<string, unknown>;
}

export async function readSignature(file: File | null): Promise<Record<string, unknown> | undefined> {
  if (!file?.name) return undefined;
  if (file.size > 256_000) throw new Error('El paquete de firma supera el límite de 256 kB.');
  try {
    return parseJsonObject(await file.text());
  } catch (error) {
    if (error instanceof SyntaxError) throw new Error('El paquete de firma no contiene JSON válido.');
    throw error;
  }
}

// El contrato admite 4 000 000 caracteres en base64, es decir 3 000 000 bytes.
export const MAX_PDF_BYTES = 3_000_000;
export async function pdfToBase64(file: File): Promise<string> {
  if (!file.name.toLowerCase().endsWith('.pdf')) throw new Error('Selecciona un archivo .pdf.');
  if (file.size > MAX_PDF_BYTES) throw new Error('El archivo supera el límite de 3 MB.');
  const dataUrl = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error('No se pudo leer el archivo.'));
    reader.readAsDataURL(file);
  });
  const content = dataUrl.slice(dataUrl.indexOf(',') + 1);
  if (!atob(content.slice(0, 8)).startsWith('%PDF-')) throw new Error('El archivo no es un PDF válido.');
  return content;
}
