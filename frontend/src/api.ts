import type { Role } from './domain';

export const API = '/api';
const ID = '[A-Za-z0-9_-]+';
const API_ROUTE_PATTERN = new RegExp(`^/(?:slots|cases(?:/${ID}(?:/(?:appointment|review/(?:curricular|uar)|resubmit|confirm|deliver|delivery-certificate|provisional-copy))?)?|careers/[A-Za-z0-9_.!~*'()%-]+/director)$`);

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}
export type Call = <T>(path: string, body?: unknown, method?: 'POST' | 'PUT') => Promise<T>;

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

export async function request<T>(path: string, user: string, role: Role, body?: unknown, method: 'POST' | 'PUT' = 'POST'): Promise<T> {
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
  return response.json();
}

// El contrato admite 4 000 000 caracteres en base64, es decir 3 000 000 bytes.
export const MAX_PDF_BYTES = 3_000_000;
export async function pdfToBase64(file: File): Promise<string> {
  if (!file.name.toLowerCase().endsWith('.pdf')) throw new Error('La constancia debe ser un archivo .pdf.');
  if (file.size > MAX_PDF_BYTES) throw new Error('La constancia supera el límite de 3 MB.');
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
