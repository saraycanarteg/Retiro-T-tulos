import { type FormEvent, type ReactNode, useEffect, useState } from 'react';
import { Activity, BookOpen, Building2, CalendarCheck, CalendarDays, CalendarX, CheckCircle2, ClipboardCheck,
  FileCheck2, GraduationCap, type LucideIcon, ShieldCheck, ShieldPlus } from 'lucide-react';
import { asList, type Call, errorMessage } from './api';
import { type Career, cesNames, type CesStatus, prettyDate } from './domain';
import { AnchorFields, digests, HolidayFields, readAnchor, readHoliday, readScheme, SchemeFields, useRows } from './AdminFields';

type Work = (fields: FormData) => Promise<string | void>;
const value = (fields: FormData, key: string) => String(fields.get(key) ?? '').trim();

export function ActionForm({ label, run, children, secondary = false }: Readonly<{
  label: string; run: Work; children?: ReactNode; secondary?: boolean;
}>) {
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
      <button className={`button ${secondary ? 'button-outline' : 'button-primary'}`} type="submit">{busy ? 'Procesando…' : label}</button>
    </fieldset>
    {error && <p className="alert error-alert" role="alert">{error}</p>}
    {notice && <output className="alert success-alert"><CheckCircle2 size={17}/>{notice}</output>}
  </form>;
}

function AdminCard({ title, description, children, tour, icon: Icon, width = 'half' }: Readonly<{
  title: string; description: string; children: ReactNode; tour: string; icon: LucideIcon;
  width?: 'half' | 'wide' | 'narrow' | 'full';
}>) {
  return <section className={`card summary-card admin-card admin-span-${width}`} data-tour={tour}>
    <header className="section-heading admin-card-heading">
      <div className="admin-heading-icon"><Icon size={17} aria-hidden="true"/></div>
      <div><h2>{title}</h2><p>{description}</p></div>
    </header>
    {children}
  </section>;
}

function Field({ name, label, maxLength = 200, optional = false, initial = '' }: Readonly<{
  name: string; label: string; maxLength?: number; optional?: boolean; initial?: string;
}>) {
  return <label>{label}<input className="form-control" name={name} required={!optional} maxLength={maxLength} defaultValue={initial}/></label>;
}

type CalendarVersion = {
  id: string; anio: number; version: number; estado: string;
  fuente?: string; feriados?: number; publicado_en?: string | null;
};
type SavedSite = { id: string; nombre: string; hora_apertura?: string; hora_cierre?: string };
type Closure = { day: string; site: string; reason: string; fuente: string };
type ClosureResult = { cancelled_appointments?: { case_id: string; slot_id: string }[] };

/** Lee un listado administrativo; si falla, deja la lista vacía y devuelve el motivo. */
function useListing<T>(call: Call, path: string): [T[], () => Promise<void>, string] {
  const [items, setItems] = useState<T[]>([]);
  const [error, setError] = useState('');
  const load = async () => {
    try { setItems(asList<T>(await call<unknown>(path))); setError(''); }
    catch (cause) { setError(errorMessage(cause, 'No se pudo cargar el listado.')); }
  };
  useEffect(() => { void load(); }, [path]);
  return [items, load, error];
}

function Listing({ error, empty, head, rows }: Readonly<{
  error: string; empty: string; head: string[]; rows: ReactNode[][];
}>) {
  if (error) return <p className="alert error-alert" role="alert">{error}</p>;
  if (!rows.length) return <div className="empty-inline">{empty}</div>;
  return <div className="table-wrap"><table>
    <thead><tr>{head.map(label => <th key={label}>{label}</th>)}</tr></thead>
    <tbody>{rows.map((cells, row) => <tr key={row}>{cells.map((cell, index) => <td key={index}>{cell}</td>)}</tr>)}</tbody>
  </table></div>;
}

export function CalendarAdmin({ call }: Readonly<{ call: Call }>) {
  const [version, setVersion] = useState<CalendarVersion | null>(null);
  const [publishId, setPublishId] = useState('');
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [sites, reloadSites, sitesError] = useListing<SavedSite>(call, '/sites');
  const [closures, reloadClosures, closuresError] = useListing<Closure>(call, '/calendar/closures');
  const [versions, reloadVersions, versionsError] = useListing<CalendarVersion>(call, '/calendar/versions');
  const holidays = useRows([]);
  return <div className="admin-workspace"><div className="admin-grid">
    <AdminCard title="Sedes de retiro" tour="site" icon={Building2}
      description="Registra una sede o actualiza su horario con el mismo nombre.">
      <ActionForm label="Guardar sede" run={async fields => {
        const site = await call<SavedSite>('/sites', {
          nombre: value(fields, 'nombre'), provincia: value(fields, 'provincia'), canton: value(fields, 'canton'),
          zona_horaria: value(fields, 'zona'), hora_apertura: value(fields, 'apertura'), hora_cierre: value(fields, 'cierre'),
        });
        await reloadSites();
        return `Sede guardada. ID: ${site.id}`;
      }}>
        <div className="admin-inline">
          <Field name="nombre" label="Nombre de la sede" maxLength={120}/>
          <label>Zona horaria<input className="form-control" name="zona" list="site-time-zones" defaultValue="America/Guayaquil" maxLength={64} required/></label>
        </div>
        <datalist id="site-time-zones"><option value="America/Guayaquil"/><option value="Pacific/Galapagos"/></datalist>
        <div className="admin-inline">
          <Field name="provincia" label="Provincia" maxLength={80} optional/>
          <Field name="canton" label="Cantón" maxLength={80} optional/>
        </div>
        <div className="admin-inline">
          <label>Apertura<input className="form-control" type="time" name="apertura" min="07:00" max="15:59" defaultValue="07:00" required/></label>
          <label>Cierre<input className="form-control" type="time" name="cierre" min="07:01" max="16:00" defaultValue="16:00" required/></label>
        </div>
      </ActionForm>
      <h3 className="subheading">Sedes registradas</h3>
      <Listing error={sitesError} empty="Todavía no hay sedes registradas." head={['Sede', 'Horario', 'ID']}
        rows={sites.map(site => [site.nombre, site.hora_apertura && site.hora_cierre ? `${site.hora_apertura.slice(0, 5)}–${site.hora_cierre.slice(0, 5)}` : '—', <span className="case-id" key="id">{site.id}</span>])}/>
    </AdminCard>
    <AdminCard title="Cierres de sede" tour="closure" icon={CalendarX}
      description="Bloquea un día de atención en una sede. Antes de confirmar verás cuántos turnos se cancelarán.">
      <ClosureForm call={call} sites={sites} onSaved={reloadClosures}/>
      <h3 className="subheading">Próximos cierres</h3>
      <Listing error={closuresError} empty="No hay cierres programados." head={['Día', 'Sede', 'Motivo']}
        rows={closures.map(item => [item.day, item.site, item.reason])}/>
    </AdminCard>
    <AdminCard title="Nueva versión de calendario" tour="calendar-draft" icon={CalendarDays} width="wide"
      description="Prepara un borrador anual con los feriados que aplicará la agenda.">
      <ActionForm label="Crear borrador" run={async fields => {
        const result = await call<CalendarVersion>('/calendar/versions', {
          anio: Number(year), fuente: value(fields, 'fuente'), feriados: holidays.ids.map(id => readHoliday(fields, id)),
        });
        setVersion(result);
        setPublishId(result.id);
        await reloadVersions();
        return 'Borrador creado. Ya puedes publicarlo desde esta pantalla.';
      }}>
        <div className="admin-inline">
          <label>Año<input className="form-control" type="number" min={2020} max={2100} value={year} onChange={event => setYear(event.target.value)} required/></label>
          <Field name="fuente" label="Fuente del calendario"/>
        </div>
        {holidays.ids.map((id, index) => <HolidayFields key={id} id={id} number={index + 1} year={year} sites={sites} onRemove={() => holidays.remove(id)}/>)}
        <div><button type="button" className="button button-outline" onClick={holidays.add}>Agregar feriado</button></div>
      </ActionForm>
    </AdminCard>
    <AdminCard title="Publicar calendario" tour="calendar-publish" icon={CalendarCheck} width="narrow"
      description="Publica el borrador que quieres aplicar a los turnos.">
      <ActionForm label="Publicar versión" run={async () => {
        const result = await call<CalendarVersion>(`/calendar/versions/${publishId.trim()}/publish`, {});
        setVersion(result);
        await reloadVersions();
        return `Versión ${result.version} del año ${result.anio} publicada.`;
      }}>
        <label>ID de la versión<input className="form-control" value={publishId} onChange={event => setPublishId(event.target.value)} required/></label>
        {version && <p className="field-hint">{version.anio} · Versión {version.version} · {version.estado}</p>}
        <label><input type="checkbox" required/> Confirmo la publicación de esta versión.</label>
      </ActionForm>
    </AdminCard>
    <AdminCard title="Versiones de calendario" tour="calendar-versions" icon={CalendarDays} width="full"
      description="Sin una versión vigente, la agenda solo acepta turnos en los años con feriados nacionales de respaldo.">
      <Listing error={versionsError} empty="No hay versiones registradas." head={['Año', 'Versión', 'Estado', 'Feriados', 'Fuente', 'Publicada', '']}
        rows={versions.map(item => [item.anio, item.version, item.estado, item.feriados ?? '—', item.fuente ?? '—', prettyDate(item.publicado_en),
          item.estado === 'borrador'
            ? <button type="button" className="text-button" key="pick" onClick={() => { setPublishId(item.id); setVersion(item); }}>Elegir para publicar</button>
            : null])}/>
    </AdminCard>
  </div></div>;
}

type ClosureDraft = { day: string; site: string; reason: string; fuente: string };
type ClosurePreview = { known_site: boolean; appointments: number };

/** Un cierre cancela turnos al instante: primero se muestra el impacto y luego se confirma. */
function ClosureForm({ call, sites, onSaved }: Readonly<{ call: Call; sites: SavedSite[]; onSaved: () => Promise<void> }>) {
  const [draft, setDraft] = useState<ClosureDraft | null>(null);
  const [preview, setPreview] = useState<ClosurePreview | null>(null);
  const [formKey, setFormKey] = useState(0);
  const [saved, setSaved] = useState('');
  if (draft && preview) {
    // Volver conserva lo escrito para corregir solo el dato equivocado.
    const back = () => setPreview(null);
    return <div className="closure-confirm">
      {preview.known_site
        ? <p className={`alert ${preview.appointments ? 'error-alert' : 'info-alert'}`} role="status">
          {preview.appointments
            ? `Se cancelarán ${preview.appointments} turno(s) reservados en ${draft.site} el ${draft.day}. Los estudiantes verán el motivo en su solicitud y podrán elegir otro turno.`
            : `No hay turnos reservados en ${draft.site} el ${draft.day}. Solo se bloqueará el día.`}
        </p>
        : <p className="alert error-alert" role="alert">No existe una sede llamada «{draft.site}». Revisa el nombre o regístrala primero en Sedes de retiro.</p>}
      {preview.known_site && <ActionForm label={preview.appointments ? `Confirmar cierre y cancelar ${preview.appointments} turno(s)` : 'Confirmar cierre'} run={async () => {
        const result = await call<ClosureResult>('/calendar/closures', draft);
        await onSaved();
        setDraft(null);
        setPreview(null);
        setFormKey(key => key + 1);
        const cancelled = result?.cancelled_appointments?.length ?? 0;
        setSaved(cancelled
          ? `Cierre registrado. Se cancelaron ${cancelled} turno(s); los estudiantes verán el motivo en su solicitud.`
          : 'Cierre registrado.');
      }}/>}
      <button type="button" className="button button-outline" onClick={back}>Volver y corregir</button>
    </div>;
  }
  return <>{saved && <output className="alert success-alert" role="status"><CheckCircle2 size={17}/>{saved}</output>}<ActionForm key={formKey} label="Revisar cierre" run={async fields => {
    setSaved('');
    const next = { day: value(fields, 'day'), site: value(fields, 'site'), reason: value(fields, 'reason'), fuente: value(fields, 'fuente') };
    const result = await call<ClosurePreview>('/calendar/closures/preview', { day: next.day, site: next.site });
    setDraft(next);
    setPreview(result);
  }}>
    <div className="admin-inline">
      <label>Sede<input className="form-control" name="site" list="closure-sites" maxLength={120} defaultValue={draft?.site} required/></label>
      <datalist id="closure-sites">{sites.map(site => <option key={site.id} value={site.nombre}/>)}</datalist>
      <label>Día del cierre<input className="form-control" type="date" name="day" defaultValue={draft?.day} required/></label>
    </div>
    <div className="admin-inline">
      <Field name="reason" label="Motivo (lo verán los estudiantes)" initial={draft?.reason}/>
      <Field name="fuente" label="Fuente" initial={draft?.fuente ?? 'manual'}/>
    </div>
  </ActionForm></>;
}

type Director = { id: string; username: string; display_name: string };
const NEW_CAREER = '';

export function CareerAdmin({ call }: Readonly<{ call: Call }>) {
  const [careers, reload, error] = useListing<Career>(call, '/careers');
  const [directors] = useListing<Director>(call, '/directors');
  const [selected, setSelected] = useState(NEW_CAREER);
  const current = careers.find(item => item.name === selected);
  const directorName = (item: Career) => directors.find(director => director.id === item.director_id)?.display_name
    ?? item.director_username ?? item.director_id ?? 'Sin asignar';
  return <div className="admin-workspace"><div className="admin-grid">
    <AdminCard title="Registrar o actualizar carrera" tour="careers" icon={BookOpen} width="narrow"
      description="Elige una carrera para cambiar su estado CES, o registra una nueva.">
      <ActionForm label={current ? 'Guardar cambios' : 'Registrar carrera'} run={async fields => {
        const name = current ? current.name : value(fields, 'career');
        const existing = !current && careers.find(item => item.name.localeCompare(name, 'es', { sensitivity: 'base' }) === 0);
        if (existing) throw new Error(`«${existing.name}» ya está en el catálogo: elígela en la lista para actualizarla.`);
        const saved = await call<Career>(`/careers/${encodeURIComponent(name)}`, { ces_estado: value(fields, 'ces') }, 'PUT');
        await reload();
        setSelected(saved.name);
        return `${saved.name}: ${cesNames[saved.ces_estado] ?? saved.ces_estado}.`;
      }}>
        <label>Carrera<select className="form-control" value={selected} onChange={event => setSelected(event.target.value)}>
          <option value={NEW_CAREER}>Nueva carrera…</option>
          {careers.map(item => <option key={item.name} value={item.name}>{item.name}</option>)}
        </select></label>
        {!current && <Field name="career" label="Nombre de la nueva carrera" maxLength={120}/>}
        <label>Estado CES<select key={selected} className="form-control" name="ces" defaultValue={current?.ces_estado ?? 'vigente'}>
          {(Object.keys(cesNames) as CesStatus[]).map(status => <option key={status} value={status}>{cesNames[status]}</option>)}
        </select></label>
        <p className="field-hint">Solo las carreras vigentes o no vigentes habilitadas admiten solicitudes de título (RRA ESPE art. 247).</p>
      </ActionForm>
      {current && <>
        <h3 className="subheading">Director de {current.name}</h3>
        <p className="field-hint">Actual: {directorName(current)}. El director revisa la malla de todas las solicitudes de la carrera.</p>
        <ActionForm key={`director-${current.name}`} label={current.director_id ? 'Cambiar director' : 'Asignar director'} secondary run={async fields => {
          const directorId = value(fields, 'director');
          await call(`/careers/${encodeURIComponent(current.name)}/director`, { director_id: directorId }, 'PUT');
          await reload();
          const name = directors.find(item => item.id === directorId)?.display_name ?? directorId;
          return `${name} revisará las solicitudes de ${current.name}.`;
        }}>
          {directors.length
            ? <label>Director<select className="form-control" name="director" defaultValue={current.director_id ?? ''} required>
              <option value="">Selecciona un director</option>
              {directors.map(item => <option key={item.id} value={item.id}>{item.display_name}{item.display_name !== item.username ? ` (${item.username})` : ''}</option>)}
            </select></label>
            : <Field name="director" label="Identificador del director (aparece en su Mi cuenta)"/>}
        </ActionForm>
      </>}
    </AdminCard>
    <AdminCard title="Catálogo de carreras" tour="career-list" icon={GraduationCap} width="wide"
      description="Carreras registradas, su habilitación y el director que revisa la malla. Elige una para editarla.">
      <Listing error={error} empty="No hay carreras registradas." head={['Carrera', 'Estado CES', 'Admite solicitudes', 'Director', '']}
        rows={careers.map(item => [item.name, cesNames[item.ces_estado] ?? item.ces_estado, item.eligible === false ? 'No' : 'Sí', directorName(item),
          <button type="button" className="text-button" key="edit" onClick={() => setSelected(item.name)}>Editar</button>])}/>
    </AdminCard>
  </div></div>;
}

type Audit = { valid: boolean; total: number; reason?: string | null; broken_seq?: number | null };

export function AuditView({ call }: Readonly<{ call: Call }>) {
  const [audit, setAudit] = useState<Audit | null>(null);
  const [health, setHealth] = useState<{ status?: string; ok?: boolean; mode?: string } | null>(null);
  return <div className="admin-workspace"><div className="admin-grid">
    <AdminCard title="Integridad de la auditoría" tour="audit" icon={ClipboardCheck} width="wide"
      description="Comprueba la cadena de eventos registrados por el servidor.">
      <ActionForm label="Verificar auditoría" run={async () => { setAudit(null); setAudit(await call<Audit>('/audit/verify')); }}/>
      {audit && <output className={`alert ${audit.valid ? 'success-alert' : 'error-alert'}`}>
        {audit.valid ? 'Cadena íntegra' : 'La cadena presenta inconsistencias'} · Eventos: {audit.total}
        {audit.broken_seq != null && ` · Evento ${audit.broken_seq}`}{audit.reason && ` · ${audit.reason}`}
      </output>}
    </AdminCard>
    <AdminCard title="Estado del servicio" tour="health" icon={Activity} width="narrow"
      description="Consulta si la API responde y en qué modo está operando.">
      <ActionForm label="Consultar estado" secondary run={async () => { setHealth(null); setHealth(await call('/health')); }}/>
      {health && <output className="info-panel admin-service-status">
        <Activity size={16} aria-hidden="true"/>
        <span>{health.ok || health.status === 'ok' ? 'Servicio disponible' : health.status ?? 'Servicio respondió'}{health.mode && ` · ${health.mode}`}</span>
      </output>}
    </AdminCard>
  </div></div>;
}

type Profile = { profile_id: string; version: string; status: string; definition?: unknown };
type LegacyProfile = { name: string; algorithm: string; requires_signature: boolean };
type Verification = { status: string; reason?: string; sha256?: string };
const profileLabels: Record<string, string> = {
  active: 'Activo', draft: 'Borrador', deprecated: 'Sustituido', revoked: 'Revocado',
};

function ProfileActions({ profile, call, reload }: Readonly<{ profile: Profile; call: Call; reload: () => Promise<void> }>) {
  if (profile.status === 'revoked') return null;
  return <ActionForm label="Aplicar cambio" secondary run={async fields => {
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
    <div className="admin-editor-grid">
      <div className="admin-editor-column">
        <h3>Algoritmos</h3>
        <fieldset className="admin-entry">
          <legend>Huellas permitidas</legend>
          <div className="admin-options">{digests.map((digest, index) =>
            <label key={digest}><input type="checkbox" name="digest" value={digest} defaultChecked={index === 0}/> {digest}</label>,
          )}</div>
        </fieldset>
        {schemes.ids.map((id, index) => <SchemeFields key={id} id={id} number={index + 1} onRemove={index ? () => schemes.remove(id) : undefined}/>)}
        <div><button type="button" className="button button-outline" onClick={schemes.add}>Agregar algoritmo de firma</button></div>
      </div>
      <div className="admin-editor-column">
        <h3>Autoridades certificadoras</h3>
        {anchors.ids.map((id, index) => <AnchorFields key={id} id={id} number={index + 1} onRemove={index ? () => anchors.remove(id) : undefined}/>)}
        <div><button type="button" className="button button-outline" onClick={anchors.add}>Agregar autoridad certificadora</button></div>
      </div>
    </div>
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

  return <div className="admin-workspace"><div className="admin-grid">
    <AdminCard title="Perfiles criptográficos" tour="crypto-list" icon={ShieldCheck} width="wide"
      description="Consulta las versiones y su estado. En PostgreSQL, otra cuenta UAR debe aprobar la activación.">
      <ActionForm label="Consultar perfiles" secondary run={reload}/>
      {profiles?.length === 0 && <div className="empty-inline admin-empty">No hay perfiles registrados.</div>}
      {profiles?.map(profile => <article className="admin-profile" key={profile.profile_id}>
        <header className="admin-profile-heading">
          <div><h3>{profile.profile_id}</h3><p>Versión {profile.version}</p></div>
          <span className={`table-status admin-profile-state admin-profile-state-${profile.status}`}><i/>{profileLabels[profile.status] ?? profile.status}</span>
        </header>
        {profile.definition != null && <details className="admin-definition"><summary>Ver definición</summary><pre>{JSON.stringify(profile.definition, null, 2)}</pre></details>}
        <ProfileActions key={profile.status} profile={profile} call={call} reload={reload}/>
      </article>)}
    </AdminCard>
    <AdminCard title="Verificación de contenido de prueba" tour="crypto-verify" icon={FileCheck2} width="narrow"
      description="Compara un texto con su huella. La firma de un documento se revisa desde su expediente.">
      <ActionForm label="Consultar perfiles de prueba" secondary run={async () => {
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
    <AdminCard title="Crear perfil criptográfico" tour="crypto-create" icon={ShieldPlus} width="full"
      description="Elige los algoritmos y agrega el certificado público de la autoridad que emitirá las firmas.">
      <CreateProfile call={call} reload={reload}/>
    </AdminCard>
  </div></div>;
}
