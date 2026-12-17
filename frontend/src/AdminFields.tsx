import { useRef, useState } from 'react';

export const fieldValue = (fields: FormData, key: string) => String(fields.get(key) ?? '').trim();

export function useRows(initial: number[]) {
  const [ids, setIds] = useState(initial);
  const next = useRef(initial.length);
  return {
    ids,
    add: () => { const id = next.current++; setIds(current => [...current, id]); },
    remove: (id: number) => setIds(current => current.filter(item => item !== id)),
  };
}

type Site = { id: string; nombre: string };
const holidayTypes = {
  nacional: { tipo: 'nacional', ambito: 'nacional', label: 'Feriado nacional' },
  traslado: { tipo: 'traslado', ambito: 'nacional', label: 'Feriado trasladado' },
  provincia: { tipo: 'local', ambito: 'provincia', label: 'Feriado provincial' },
  canton: { tipo: 'local', ambito: 'canton', label: 'Feriado cantonal' },
  sede: { tipo: 'cierre_institucional', ambito: 'sede', label: 'Cierre de sede' },
} as const;
type HolidayType = keyof typeof holidayTypes;

export function HolidayFields({ id, number, year, sites, onRemove }: Readonly<{
  id: number; number: number; year: string; sites: Site[]; onRemove: () => void;
}>) {
  const [type, setType] = useState<HolidayType>('nacional');
  const key = (name: string) => `holiday-${id}-${name}`;
  return <fieldset className="admin-entry">
    <legend>Feriado {number}</legend>
    <div className="admin-inline">
      <label>Fecha<input className="form-control" type="date" name={key('date')} min={`${year}-01-01`} max={`${year}-12-31`} required/></label>
      <label>Tipo de feriado<select className="form-control" name={key('type')} value={type} onChange={event => setType(event.target.value as HolidayType)}>
        {Object.entries(holidayTypes).map(([value, item]) => <option key={value} value={value}>{item.label}</option>)}
      </select></label>
    </div>
    {(type === 'provincia' || type === 'canton') && <label>Provincia<input className="form-control" name={key('province')} maxLength={80} required/></label>}
    {type === 'canton' && <label>Cantón<input className="form-control" name={key('canton')} maxLength={80} required/></label>}
    {type === 'sede' && <label>ID de la sede<input className="form-control" name={key('site')} list={key('sites')} required
      pattern="[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"/>
      <datalist id={key('sites')}>{sites.map(site => <option key={site.id} value={site.id}>{site.nombre}</option>)}</datalist>
      <small className="field-hint">Puedes copiarlo después de guardar la sede.</small>
    </label>}
    <label>Motivo<input className="form-control" name={key('reason')} maxLength={200} required/></label>
    <button type="button" className="button button-outline" onClick={onRemove}>Quitar feriado {number}</button>
  </fieldset>;
}

export function readHoliday(fields: FormData, id: number) {
  const get = (name: string) => fieldValue(fields, `holiday-${id}-${name}`);
  const { tipo, ambito } = holidayTypes[get('type') as HolidayType];
  return {
    fecha: get('date'), tipo, ambito, motivo: get('reason'),
    provincia: get('province') || null, canton: get('canton') || null, sede_id: get('site') || null,
  };
}

const algorithms = { 'ECDSA-P256': 256, 'ECDSA-P384': 384, 'RSA-PSS': 3072, Ed25519: 256 } as const;
type Algorithm = keyof typeof algorithms;
const levels = ['PAdES-B-B', 'PAdES-B-T', 'PAdES-B-LT', 'PAdES-B-LTA'];
export const digests = ['SHA-256', 'SHA-384', 'SHA-512'];

export function SchemeFields({ id, number, onRemove }: Readonly<{ id: number; number: number; onRemove?: () => void }>) {
  const [algorithm, setAlgorithm] = useState<Algorithm>('ECDSA-P256');
  return <fieldset className="admin-entry">
    <legend>Algoritmo de firma {number}</legend>
    <label>Algoritmo<select className="form-control" name={`scheme-${id}-algorithm`} value={algorithm}
      onChange={event => setAlgorithm(event.target.value as Algorithm)}>
      {Object.keys(algorithms).map(item => <option key={item}>{item}</option>)}
    </select></label>
    <div className="admin-inline">
      <label>Bits mínimos<input className="form-control" key={algorithm} name={`scheme-${id}-bits`} type="number"
        min={algorithms[algorithm]} defaultValue={algorithms[algorithm]} required/></label>
      <label>Nivel PAdES<select className="form-control" name={`scheme-${id}-level`} defaultValue="PAdES-B-LT">
        {levels.map(level => <option key={level}>{level}</option>)}
      </select></label>
    </div>
    {onRemove && <button type="button" className="button button-outline" onClick={onRemove}>Quitar algoritmo {number}</button>}
  </fieldset>;
}

export function readScheme(fields: FormData, id: number) {
  return {
    algorithm: fieldValue(fields, `scheme-${id}-algorithm`),
    min_key_bits: Number(fieldValue(fields, `scheme-${id}-bits`)),
    pades_level: fieldValue(fields, `scheme-${id}-level`),
  };
}

export function AnchorFields({ id, number, onRemove }: Readonly<{ id: number; number: number; onRemove?: () => void }>) {
  const [method, setMethod] = useState('file');
  const key = (name: string) => `anchor-${id}-${name}`;
  return <fieldset className="admin-entry">
    <legend>Autoridad certificadora {number}</legend>
    <label>Identificador de la autoridad<input className="form-control" name={key('id')} minLength={3} maxLength={120} required/></label>
    <div className="admin-inline">
      <label>Ámbito<select className="form-control" name={key('scope')}>
        <option value="UREG">UAR</option><option value="SENESCYT_MINEDEC">SENESCYT / MINEDEC</option>
      </select></label>
      <label>Entorno<select className="form-control" name={key('environment')}>
        <option value="test">Pruebas</option><option value="official">Institucional</option>
      </select></label>
    </div>
    <label>Cómo identificar el certificado<select className="form-control" value={method} onChange={event => setMethod(event.target.value)}>
      <option value="file">Adjuntar certificado público</option><option value="hash">Ingresar huella SHA-256</option>
    </select></label>
    {method === 'file'
      ? <label>Certificado de la autoridad (.pem o .crt)<input className="form-control" name={key('certificate')} type="file" accept=".pem,.crt" required/>
        <small className="field-hint">El portal calcula la huella. Usa el certificado público en formato PEM.</small></label>
      : <label>Huella SHA-256<input className="form-control" name={key('fingerprint')} pattern="[A-Fa-f0-9]{64}" maxLength={64} required/></label>}
    {onRemove && <button type="button" className="button button-outline" onClick={onRemove}>Quitar autoridad {number}</button>}
  </fieldset>;
}

export async function readAnchor(fields: FormData, id: number) {
  const key = (name: string) => `anchor-${id}-${name}`;
  const file = fields.get(key('certificate'));
  let fingerprint = fieldValue(fields, key('fingerprint')).toLowerCase();
  let cert: string | undefined;
  if (file instanceof File && file.size) {
    if (file.size > 32_768) throw new Error('El certificado supera el límite de 32 kB.');
    cert = (await file.text()).trim();
    const match = /^-----BEGIN CERTIFICATE-----\s+([A-Za-z0-9+/=\s]+)-----END CERTIFICATE-----$/.exec(cert);
    if (!match) throw new Error('Elige un certificado público PEM que contenga un único certificado.');
    let bytes: Uint8Array<ArrayBuffer>;
    try {
      bytes = Uint8Array.from(atob(match[1].replace(/\s/g, '')), letter => letter.charCodeAt(0));
    } catch {
      throw new Error('El contenido del certificado PEM no es válido.');
    }
    const digest = await crypto.subtle.digest('SHA-256', bytes);
    fingerprint = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
  }
  return {
    ca_id: fieldValue(fields, key('id')), role_scope: fieldValue(fields, key('scope')),
    is_test_ca: fieldValue(fields, key('environment')) === 'test', fingerprint_sha256: fingerprint, cert_pem: cert,
  };
}
