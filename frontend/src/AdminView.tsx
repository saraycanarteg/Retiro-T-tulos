import { type FormEvent, type ReactNode, useState } from 'react';
import { CheckCircle2 } from 'lucide-react';
import { type Call, errorMessage } from './api';
import { AnchorFields, digests, HolidayFields, readAnchor, readHoliday, readScheme, SchemeFields, useRows } from './AdminFields';

type Work = (fields: FormData) => Promise<string | void>;
const value = (fields: FormData, key: string) => String(fields.get(key) ?? '').trim();

export function ActionForm({ label, run, children }: Readonly<{ label: string; run: Work; children?: ReactNode }>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const message = await run(new FormData(event.currentTarget));
      if (message) setNotice(message);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  return <form className="stack-form" onSubmit={submit}>
    <fieldset className="admin-fields" disabled={busy}>
      {children}
      <button className="button button-primary" type="submit">{busy ? 'Procesando…' : label}</button>
    </fieldset>
    {error && <p className="alert error-alert" role="alert">{error}</p>}
    {notice && <output className="alert success-alert"><CheckCircle2 size={17}/>{notice}</output>}
  </form>;
}

export function AdminCard({ title, children, tour }: Readonly<{ title: string; children: ReactNode; tour: string }>) {
  return <section className="card summary-card admin-card" data-tour={tour}><h2>{title}</h2>{children}</section>;
}

function Field({ name, label, maxLength = 200, optional = false, initial = '' }: Readonly<{
  name: string; label: string; maxLength?: number; optional?: boolean; initial?: string;
}>) {
  return <label>{label}<input className="form-control" name={name} required={!optional} maxLength={maxLength} defaultValue={initial}/></label>;
}

type CalendarVersion = { id: string; anio: number; version: number; estado: string };
type SavedSite = { id: string; nombre: string };

export function CalendarAdmin({ call }: Readonly<{ call: Call }>) {
  const [version, setVersion] = useState<CalendarVersion | null>(null);
  const [publishId, setPublishId] = useState('');
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [sites, setSites] = useState<SavedSite[]>([]);
  const holidays = useRows([]);
  return <div className="admin-grid">
    <AdminCard title="Sedes de retiro" tour="site">
      <p>Registra una sede o actualiza su horario usando el mismo nombre.</p>
      <ActionForm label="Guardar sede" run={async fields => {
        const site = await call<SavedSite>('/sites', {
          nombre: value(fields, 'nombre'), provincia: value(fields, 'provincia'), canton: value(fields, 'canton'),
          zona_horaria: value(fields, 'zona'), hora_apertura: value(fields, 'apertura'), hora_cierre: value(fields, 'cierre'),
        });
        setSites(current => [...current.filter(item => item.id !== site.id), site]);
        return `Sede guardada. ID: ${site.id}`;
      }}>
        <Field name="nombre" label="Nombre de la sede" maxLength={120}/>
        <div className="admin-inline">
          <Field name="provincia" label="Provincia" maxLength={80} optional/>
          <Field name="canton" label="Cantón" maxLength={80} optional/>
        </div>
        <label>Zona horaria<input className="form-control" name="zona" list="site-time-zones" defaultValue="America/Guayaquil" maxLength={64} required/></label>
        <datalist id="site-time-zones"><option value="America/Guayaquil"/><option value="Pacific/Galapagos"/></datalist>
        <div className="admin-inline">
          <label>Apertura<input className="form-control" type="time" name="apertura" min="07:00" max="15:59" defaultValue="07:00" required/></label>
          <label>Cierre<input className="form-control" type="time" name="cierre" min="07:01" max="16:00" defaultValue="16:00" required/></label>
        </div>
      </ActionForm>
    </AdminCard>
    <AdminCard title="Cierres de sede" tour="closure">
      <p>Bloquea el día de atención de una sede.</p>
      <ActionForm label="Registrar cierre" run={async fields => {
        await call('/calendar/closures', {
          day: value(fields, 'day'), site: value(fields, 'site'), reason: value(fields, 'reason'), fuente: value(fields, 'fuente'),
        });
        return 'Cierre registrado.';
      }}>
        <Field name="site" label="Nombre de la sede" maxLength={120}/>
        <label>Día del cierre<input className="form-control" type="date" name="day" required/></label>
        <Field name="reason" label="Motivo"/>
        <Field name="fuente" label="Fuente" initial="manual"/>
      </ActionForm>
    </AdminCard>
    <AdminCard title="Nueva versión de calendario" tour="calendar-draft">
      <p>Prepara un borrador anual con los feriados que se aplicarán a la agenda.</p>
      <ActionForm label="Crear borrador" run={async fields => {
        const result = await call<CalendarVersion>('/calendar/versions', {
          anio: Number(year), fuente: value(fields, 'fuente'), feriados: holidays.ids.map(id => readHoliday(fields, id)),
        });
        setVersion(result);
        setPublishId(result.id);
        return 'Borrador creado. Ya puedes publicarlo desde esta pantalla.';
      }}>
        <label>Año<input className="form-control" type="number" min={2020} max={2100} value={year} onChange={event => setYear(event.target.value)} required/></label>
        <Field name="fuente" label="Fuente del calendario"/>
        {holidays.ids.map((id, index) => <HolidayFields key={id} id={id} number={index + 1} year={year} sites={sites} onRemove={() => holidays.remove(id)}/>)}
        <div><button type="button" className="button button-outline" onClick={holidays.add}>Agregar feriado</button></div>
      </ActionForm>
    </AdminCard>
    <AdminCard title="Publicar calendario" tour="calendar-publish">
      <p>Publica un borrador para que la agenda aplique sus reglas.</p>
      <ActionForm label="Publicar versión" run={async () => {
        const result = await call<CalendarVersion>(`/calendar/versions/${publishId.trim()}/publish`, {});
        setVersion(result);
        return `Versión ${result.version} del año ${result.anio} publicada.`;
      }}>
        <label>ID de la versión<input className="form-control" value={publishId} onChange={event => setPublishId(event.target.value)} required/></label>
        {version && <p className="field-hint">{version.anio} · Versión {version.version} · {version.estado}</p>}
        <label><input type="checkbox" required/> Confirmo la publicación de esta versión.</label>
      </ActionForm>
    </AdminCard>
  </div>;
}

type Audit = { valid: boolean; total: number; reason?: string | null; broken_seq?: number | null };

export function AuditView({ call }: Readonly<{ call: Call }>) {
  const [audit, setAudit] = useState<Audit | null>(null);
  const [health, setHealth] = useState<{ status?: string; ok?: boolean; mode?: string } | null>(null);
  return <div className="admin-grid">
    <AdminCard title="Integridad de la auditoría" tour="audit">
      <p>Comprueba la cadena de eventos registrados por el servidor.</p>
      <ActionForm label="Verificar auditoría" run={async () => { setAudit(null); setAudit(await call<Audit>('/audit/verify')); }}/>
      {audit && <output className={`alert ${audit.valid ? 'success-alert' : 'error-alert'}`}>
        {audit.valid ? 'Cadena íntegra' : 'La cadena presenta inconsistencias'} · Eventos: {audit.total}
        {audit.broken_seq != null && ` · Evento ${audit.broken_seq}`}{audit.reason && ` · ${audit.reason}`}
      </output>}
    </AdminCard>
    <AdminCard title="Estado del servicio" tour="health">
      <ActionForm label="Consultar estado" run={async () => { setHealth(null); setHealth(await call('/health')); }}/>
      {health && <output className="info-panel">{health.ok || health.status === 'ok' ? 'Servicio disponible' : health.status ?? 'Servicio respondió'}{health.mode && ` · ${health.mode}`}</output>}
    </AdminCard>
  </div>;
}

type Profile = { profile_id: string; version: string; status: string; definition?: unknown };
type LegacyProfile = { name: string; algorithm: string; requires_signature: boolean };
type Verification = { status: string; reason?: string; sha256?: string };

function ProfileActions({ profile, call, reload }: Readonly<{ profile: Profile; call: Call; reload: () => Promise<void> }>) {
  if (profile.status === 'revoked') return null;
  return <ActionForm label="Aplicar cambio" run={async fields => {
    const action = value(fields, 'action') === 'activate' ? 'activate' : 'revoke';
    await call(`/crypto-profiles/${profile.profile_id}/${action}`, {});
    await reload();
    return 'Estado del perfil actualizado.';
  }}>
    <label>Acción para {profile.profile_id}<select name="action" className="form-control" required defaultValue="">
      <option value="" disabled>Selecciona una acción</option>
      {profile.status !== 'active' && <option value="activate">Activar perfil</option>}
      <option value="revoke">Revocar perfil</option>
    </select></label>
    <label><input type="checkbox" required/> Confirmo el cambio de estado.</label>
  </ActionForm>;
}

function CreateProfile({ call, reload }: Readonly<{ call: Call; reload: () => Promise<void> }>) {
  const schemes = useRows([0]);
  const anchors = useRows([0]);

  return <ActionForm label="Crear perfil" run={async fields => {
    const allowedDigests = fields.getAll('digest');
    if (!allowedDigests.length) throw new Error('Selecciona al menos un algoritmo de huella.');
    const signatures = schemes.ids.map(id => readScheme(fields, id));
    if (new Set(signatures.map(item => item.algorithm)).size !== signatures.length) {
      throw new Error('Selecciona un algoritmo de firma diferente en cada bloque.');
    }
    const ocsp = fields.has('ocsp');
    const crl = fields.has('crl');
    if (!ocsp && !crl) throw new Error('Mantén activado al menos un método de revocación: OCSP o CRL.');
    await call('/crypto-profiles', {
      profile_id: value(fields, 'profileId'),
      version: value(fields, 'version'),
      status: 'draft',
      allowed_digests: allowedDigests,
      allowed_signature_schemes: signatures,
      trust_anchors: await Promise.all(anchors.ids.map(id => readAnchor(fields, id))),
      allow_historical_read: fields.has('historical'),
      revocation_policy: {
        mode: 'fail-closed', check_ocsp: ocsp, check_crl: crl,
        ocsp_max_age_seconds: Number(value(fields, 'ocspAge')),
        crl_max_age_seconds: Number(value(fields, 'crlAge')),
      },
    });
    await reload();
    return 'Perfil creado como borrador.';
  }}>
    <div className="admin-inline">
      <label>Identificador del perfil<input className="form-control" name="profileId" required minLength={3} maxLength={80}
        pattern="[a-z0-9\-]+" placeholder="perfil-titulos-v1"/></label>
      <label>Versión<input className="form-control" name="version" required maxLength={32} pattern="[0-9]+\.[0-9]+\.[0-9]+" defaultValue="1.0.0"/></label>
    </div>
    <fieldset className="admin-entry">
      <legend>Algoritmos de huella permitidos</legend>
      <div className="admin-options">{digests.map((digest, index) =>
        <label key={digest}><input type="checkbox" name="digest" value={digest} defaultChecked={index === 0}/> {digest}</label>,
      )}</div>
    </fieldset>
    {schemes.ids.map((id, index) => <SchemeFields key={id} id={id} number={index + 1} onRemove={index ? () => schemes.remove(id) : undefined}/>)}
    <div><button type="button" className="button button-outline" onClick={schemes.add}>Agregar algoritmo de firma</button></div>
    {anchors.ids.map((id, index) => <AnchorFields key={id} id={id} number={index + 1} onRemove={index ? () => anchors.remove(id) : undefined}/>)}
    <div><button type="button" className="button button-outline" onClick={anchors.add}>Agregar autoridad certificadora</button></div>
    <details className="admin-entry" onInvalid={event => { event.currentTarget.open = true; }}>
      <summary>Opciones avanzadas de verificación</summary>
      <label><input type="checkbox" name="historical" defaultChecked/> Permitir verificar documentos históricos</label>
      <div className="admin-options">
        <label><input type="checkbox" name="ocsp" defaultChecked/> Consultar OCSP</label>
        <label><input type="checkbox" name="crl" defaultChecked/> Consultar CRL</label>
      </div>
      <div className="admin-inline">
        <label>Antigüedad máxima OCSP (segundos)<input className="form-control" type="number" name="ocspAge" min={60} max={86400} defaultValue={3600} required/></label>
        <label>Antigüedad máxima CRL (segundos)<input className="form-control" type="number" name="crlAge" min={300} max={604800} defaultValue={86400} required/></label>
      </div>
    </details>
  </ActionForm>;
}

export function CryptoView({ call }: Readonly<{ call: Call }>) {
  const [profiles, setProfiles] = useState<Profile[] | null>(null);
  const [legacy, setLegacy] = useState<LegacyProfile[]>([]);
  const [result, setResult] = useState<Verification | null>(null);
  const reload = async () => { setProfiles(await call<Profile[]>('/crypto-profiles')); };

  return <div className="admin-grid">
    <AdminCard title="Perfiles criptográficos" tour="crypto-list">
      <p>En PostgreSQL, la activación requiere que una segunda cuenta UAR apruebe el perfil.</p>
      <ActionForm label="Consultar perfiles" run={reload}/>
      {profiles?.length === 0 && <p>No hay perfiles registrados.</p>}
      {profiles?.map(profile => <div className="info-panel" key={profile.profile_id}>
        <strong>{profile.profile_id}</strong><p>Versión {profile.version} · {profile.status}</p>
        {profile.definition != null && <details><summary>Ver definición</summary><pre>{JSON.stringify(profile.definition, null, 2)}</pre></details>}
        <ProfileActions key={profile.status} profile={profile} call={call} reload={reload}/>
      </div>)}
    </AdminCard>
    <AdminCard title="Crear perfil criptográfico" tour="crypto-create">
      <p>Elige los algoritmos y agrega el certificado público de la autoridad que emitirá las firmas.</p>
      <CreateProfile call={call} reload={reload}/>
    </AdminCard>
    <AdminCard title="Verificación de contenido de prueba" tour="crypto-verify">
      <p>Consulta los perfiles de prueba y verifica un texto con su huella esperada. La firma de un PDF se verifica desde su expediente.</p>
      <ActionForm label="Consultar perfiles de prueba" run={async () => {
        const data = await call<{ profiles: LegacyProfile[] }>('/crypto/profiles');
        setLegacy(data.profiles);
      }}/>
      {legacy.length > 0 && <ActionForm label="Verificar contenido" run={async fields => {
        setResult(null);
        setResult(await call<Verification>('/crypto/verify', {
          content: String(fields.get('content') ?? ''), expected_hash: value(fields, 'hash'), profile: value(fields, 'profile'),
          issuer: value(fields, 'issuer') || 'UNKNOWN',
          signature_status: value(fields, 'signatureStatus'),
          certificate_status: value(fields, 'certificateStatus'),
        }));
      }}>
        <label>Perfil<select className="form-control" name="profile">
          {legacy.map(profile => <option key={profile.name} value={profile.name}>{profile.name} · {profile.algorithm}</option>)}
        </select></label>
        <label>Contenido original<textarea className="form-control" name="content" required rows={4} maxLength={1_000_000}/></label>
        <label>Huella SHA-256 esperada<input className="form-control" name="hash" pattern="[0-9a-fA-F]{64}" maxLength={64} required/></label>
        <details>
          <summary>Parámetros de simulación de firma y certificado</summary>
          <Field name="issuer" label="Emisor simulado" maxLength={180} optional/>
          <label>Firma simulada<select className="form-control" name="signatureStatus" defaultValue="PENDIENTE">
            {['VALIDA', 'FALLIDA', 'PENDIENTE', 'PENDIENTE_REVOCACION'].map(status => <option key={status}>{status}</option>)}
          </select></label>
          <label>Certificado simulado<select className="form-control" name="certificateStatus" defaultValue="PENDIENTE">
            {['VALIDA', 'FALLIDA', 'REVOCADO', 'EXPIRADO', 'PENDIENTE', 'PENDIENTE_REVOCACION'].map(status => <option key={status}>{status}</option>)}
          </select></label>
        </details>
      </ActionForm>}
      {result && <output className="info-panel">{result.status} · {result.reason}<br/>{result.sha256}</output>}
    </AdminCard>
  </div>;
}
