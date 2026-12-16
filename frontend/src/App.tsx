import { type FormEvent, useEffect, useMemo, useState } from 'react';
import { Activity, ArrowDownToLine, ArrowRight, Bell, CalendarDays, Check, CheckCircle2, CircleHelp, Clock3, Eye, EyeOff, FileCheck2, FileText, GraduationCap, LayoutDashboard, LogOut, Menu, Plus, Search, Settings2, ShieldCheck, UserRound, Users, X } from 'lucide-react';

type Role = 'estudiante' | 'uar';
type CaseData = {
  id: string;
  career: string;
  state: string;
  reason?: string;
  appointment?: string | null;
  student?: string;
  student_username?: string;
  recipient?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
};
type Slot = { id: string; site: string; starts_at: string; duration_minutes: number };
const API = '/api';
const API_ROUTE_PATTERN = /^\/(?:slots|cases(?:\/[A-Za-z0-9_-]+(?:\/(?:appointment|review\/uar|confirm|deliver|delivery-certificate|provisional-copy))?)?)$/;
const DEMO_ACCOUNTS: Record<string, { password: string; role: Role; user: string }> = {
  'estudiante.demo': { password: 'demo2026', role: 'estudiante', user: 'estudiante-demo' },
  'uar.demo': { password: 'demo2026', role: 'uar', user: 'uar-demo' },
};
const stateNames: Record<string, string> = { SOLICITADO: 'Solicitud recibida', CURRICULO_APROBADO: 'Validación curricular aprobada', DETENIDO: 'Requiere una corrección', EN_LEGALIZACION: 'En proceso de legalización', PENDIENTE_CONFIRMACION_DEMO: 'Pendiente de confirmación', LISTO_PARA_RETIRO: 'Listo para retiro', TURNO_AGENDADO: 'Turno agendado', PENDIENTE_CONSTANCIA_ENTREGA: 'Pendiente de constancia', ENTREGADO: 'Título entregado' };
const steps = ['Solicitud recibida', 'Revisión curricular', 'Revisión UAR', 'Legalización', 'Listo para retiro'];
const prettyDate = (raw?: string | null) => raw ? new Intl.DateTimeFormat('es-EC', { dateStyle: 'long', timeStyle: 'short', timeZone: 'America/Guayaquil' }).format(new Date(raw)) : '—';

async function api<T>(path: string, user: string, role: Role, options: RequestInit = {}): Promise<T> {
  if (!API_ROUTE_PATTERN.test(path)) throw new Error('La ruta solicitada no está permitida.');
  const endpoint = new URL(`${API}${path}`, window.location.origin);
  if (endpoint.origin !== window.location.origin || !endpoint.pathname.startsWith(`${API}/`)) throw new Error('El destino de la solicitud no está permitido.');
  const accessToken = sessionStorage.getItem('portal-access-token');
  const authHeaders: Record<string, string> = accessToken
    ? { Authorization: `Bearer ${accessToken}` }
    : { 'X-Demo-User': user, 'X-Demo-Role': role };
  const response = await fetch(endpoint, {
    credentials: 'same-origin',
    ...options,
    headers: { 'Content-Type': 'application/json', ...authHeaders, ...options.headers },
  });
  if (!response.ok) { const body = await response.json().catch(() => null); throw new Error(body?.detail ?? `No se pudo completar la solicitud (${response.status})`); }
  return response.status === 204 ? undefined as T : response.json();
}

export default function App() {
  const [role, setRole] = useState<Role>(() => sessionStorage.getItem('portal-demo-role') === 'uar' ? 'uar' : 'estudiante');
  const [user, setUser] = useState(() => sessionStorage.getItem('portal-demo-user') ?? '');
  const [authenticated, setAuthenticated] = useState(() => sessionStorage.getItem('portal-demo-session') === 'active' && Boolean(sessionStorage.getItem('portal-demo-user')));
  const [page, setPage] = useState('Resumen');
  const [mobileNav, setMobileNav] = useState(false);
  const [cases, setCases] = useState<CaseData[]>([]);
  const [caseData, setCaseData] = useState<CaseData | null>(null);
  const [slots, setSlots] = useState<Slot[]>([]);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [modal, setModal] = useState<'request' | 'appointment' | 'reschedule' | 'provisional' | null>(null);
  const [provisional, setProvisional] = useState<{ watermark: string; issued_at: string; career: string } | null>(null);
  const [career, setCareer] = useState('');
  const [slotId, setSlotId] = useState('');
  const [reason, setReason] = useState('');
  const [search, setSearch] = useState('');
  const isRealSession = Boolean(sessionStorage.getItem('portal-access-token'));

  const navigation = role === 'estudiante' ? [
    { name: 'Resumen', icon: LayoutDashboard }, { name: 'Mi solicitud', icon: FileText }, { name: 'Agendar retiro', icon: CalendarDays },
  ] : [
    { name: 'Resumen', icon: LayoutDashboard }, { name: 'Expedientes', icon: FileText }, { name: 'Agenda', icon: CalendarDays }, { name: 'Entregas', icon: Users },
  ];
  const progress = caseData ? Math.max(0, steps.findIndex(s => s === (caseData.state === 'SOLICITADO' ? steps[0] : caseData.state === 'CURRICULO_APROBADO' ? steps[1] : caseData.state === 'EN_LEGALIZACION' ? steps[3] : ['LISTO_PARA_RETIRO', 'TURNO_AGENDADO', 'PENDIENTE_CONSTANCIA_ENTREGA', 'ENTREGADO'].includes(caseData.state) ? steps[4] : ''))) : 0;

  const refresh = async (preferredId?: string) => {
    setError('');
    try {
      const list = await api<CaseData[]>('/cases', user, role);
      setCases(list);
      if (role === 'estudiante') {
        const targetId = preferredId ?? caseData?.id;
        setCaseData((targetId ? list.find(c => c.id === targetId) : undefined) ?? list[0] ?? null);
      }
    } catch (e) { setError(e instanceof Error ? e.message : 'No se pudieron actualizar los expedientes.'); }
  };
  const loadSlots = async () => {
    try { setSlots(await api<Slot[]>('/slots', user, role)); }
    catch { setSlots([]); }
  };
  useEffect(() => {
    if (!authenticated) return;
    void refresh();
    void loadSlots();
  }, [role, authenticated]);
  useEffect(() => { if (authenticated && (page === 'Agenda' || page === 'Agendar retiro')) void loadSlots(); }, [page, role, authenticated]);
  useEffect(() => {
    if (modal !== 'provisional' || !caseData) { setProvisional(null); return; }
    void api<{ watermark: string; issued_at: string; career: string }>(`/cases/${caseData.id}/provisional-copy`, user, role)
      .then(data => setProvisional(data))
      .catch(err => { setModal(null); setError(err instanceof Error ? err.message : 'Copia provisional no disponible.'); });
  }, [modal, caseData?.id]);

  const act = async (work: () => Promise<string | void>, success: string) => {
    setLoading(true); setError(''); setNotice('');
    try { const preferredId = await work(); setNotice(success); await refresh(preferredId ?? undefined); }
    catch (e) { setError(e instanceof Error ? e.message : 'Ocurrió un error. Intenta de nuevo.'); }
    finally { setLoading(false); }
  };
  const createCase = () => act(async () => { const c = await api<CaseData>('/cases', user, role, { method: 'POST', body: JSON.stringify({ career }) }); setCaseData(c); setModal(null); setCareer(''); return c.id; }, 'Tu solicitud fue enviada correctamente.');
  const book = () => act(async () => { if (!caseData) throw new Error('No tienes un expediente activo.'); await api(`/cases/${caseData.id}/appointment`, user, role, { method: 'POST', body: JSON.stringify({ slot_id: slotId, reason }) }); setModal(null); setSlotId(''); setReason(''); return caseData.id; }, 'Tu turno quedó agendado.');
  const logout = async () => {
    const accessToken = sessionStorage.getItem('portal-access-token');
    try {
      await fetch(`${API}/auth/logout`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : undefined,
      });
    } catch {
      // Si el backend está en modo memoria (501) o no responde, igual limpiamos la sesión local.
    } finally {
      sessionStorage.removeItem('portal-demo-session');
      sessionStorage.removeItem('portal-demo-role');
      sessionStorage.removeItem('portal-demo-user');
      sessionStorage.removeItem('portal-access-token');
      setCases([]);
      setCaseData(null);
      setSlots([]);
      setSearch('');
      setModal(null);
      setNotice('');
      setError('');
      setAuthenticated(false);
    }
  };

  const filtered = useMemo(() => cases.filter(c => `${c.id} ${c.career} ${c.student_username ?? ''} ${c.student ?? ''}`.toLowerCase().includes(search.toLowerCase())), [cases, search]);

  if (!authenticated) return <LoginScreen onLogin={(nextRole, nextUser, accessToken) => { sessionStorage.setItem('portal-demo-role', nextRole); sessionStorage.setItem('portal-demo-user', nextUser); sessionStorage.setItem('portal-demo-session', 'active'); if (accessToken) sessionStorage.setItem('portal-access-token', accessToken); else sessionStorage.removeItem('portal-access-token'); setRole(nextRole); setUser(nextUser); setAuthenticated(true); setError(''); setNotice(''); setPage('Resumen'); }} />;

  return <div className="app-shell">
    <aside className={`sidebar ${mobileNav ? 'sidebar-open' : ''}`}>
      <div className="brand"><BrandLogo/><button className="icon-button mobile-close" onClick={() => setMobileNav(false)} aria-label="Cerrar menú"><X size={19}/></button></div>
      <div className="workspace-label">MENÚ PRINCIPAL</div>
      <nav aria-label="Navegación principal">{navigation.map(item => <button key={item.name} onClick={() => { setPage(item.name); setMobileNav(false); }} className={`nav-item ${page === item.name ? 'active' : ''}`} aria-current={page === item.name ? 'page' : undefined}><item.icon size={19}/><span>{item.name}</span>{item.name === 'Expedientes' && <span className="nav-count">{cases.length}</span>}</button>)}</nav>
      <div className="sidebar-bottom"><div className="help-card"><div className="help-icon"><CircleHelp size={17}/></div><strong>¿Necesitas ayuda?</strong><p>Consulta las preguntas frecuentes o contacta con soporte.</p><button onClick={() => setNotice('Contacta con el equipo de soporte para recibir ayuda.')}>Centro de ayuda <ArrowRight size={14}/></button></div><button className="nav-item secondary-nav" onClick={() => setNotice('Preferencias disponibles próximamente.')}><Settings2 size={18}/><span>Configuración</span></button></div>
    </aside>
    {mobileNav && <button className="mobile-backdrop" aria-label="Cerrar menú" onClick={() => setMobileNav(false)} />}
    <main className="main-area">
      <header className="topbar"><div className="topbar-left"><button className="icon-button menu-toggle" onClick={() => setMobileNav(true)} aria-label="Abrir menú"><Menu size={20}/></button><div className="breadcrumbs"><span>Portal</span><span className="crumb-sep">/</span><strong>{page}</strong></div></div><div className="topbar-right"><span className="environment"><span/> {isRealSession ? 'Sesión autenticada' : 'Entorno de demostración'}</span><button className="icon-button notification" aria-label="Notificaciones" onClick={() => setNotice('No tienes notificaciones nuevas.')}><Bell size={19}/><i/></button><div className="top-divider"/><button className="profile" onClick={() => void logout()} title="Cerrar sesión"><span className={`avatar ${role === 'uar' ? 'avatar-green' : ''}`}>{role === 'uar' ? 'U' : 'E'}</span><span className="profile-name"><strong>{role === 'uar' ? user || 'Unidad de registro' : user}</strong><small>{role === 'uar' ? 'Personal institucional' : 'Estudiante'}{isRealSession ? '' : ' · Demo'}</small></span><LogOut size={16}/></button></div></header>
      <div className="content-wrap">
        <div className="page-heading"><div><div className="eyebrow">{role === 'uar' ? 'GESTIÓN INSTITUCIONAL' : 'PORTAL ESTUDIANTIL'}</div><h1>{page === 'Resumen' ? `Buenos días, ${role === 'uar' ? 'equipo UAR' : user || 'estudiante'}` : page}</h1><p>{page === 'Resumen' ? role === 'uar' ? 'Aquí tienes el estado de los trámites y tareas pendientes.' : 'Consulta el avance de tu trámite y organiza el retiro de tu título.' : page === 'Agenda' || page === 'Agendar retiro' ? 'Elige un turno disponible para retirar tu título.' : 'Información actualizada de tus trámites de titulación.'}</p></div>{role === 'estudiante' && !['Agendar retiro'].includes(page) && <button className="button button-primary" onClick={() => setModal('request')}><Plus size={18}/> Nueva solicitud</button>}</div>
        {notice && <div className="alert success-alert" role="status"><CheckCircle2 size={18}/><span>{notice}</span><button onClick={() => setNotice('')} aria-label="Cerrar aviso"><X size={16}/></button></div>}{error && <div className="alert error-alert" role="alert"><Activity size={18}/><span>{error}</span><button onClick={() => setError('')} aria-label="Cerrar error"><X size={16}/></button></div>}

        {role === 'estudiante' && <StudentView page={page} caseData={caseData} progress={progress} setModal={setModal} setPage={setPage} />}
        {role === 'uar' && <UarView page={page} cases={filtered} search={search} setSearch={setSearch} setError={setError} act={act} user={user} slots={slots} refreshSlots={loadSlots}/>}
      </div>
      <footer className="footer"><span>© 2026 · Portal de titulación</span><span><ShieldCheck size={14}/> Tus datos se gestionan de forma segura</span></footer>
    </main>

    {modal && <div className="modal-overlay" role="presentation" onMouseDown={e => { if (e.target === e.currentTarget) setModal(null); }}><section className={`modal ${modal === 'provisional' ? 'preview-modal' : ''}`} role="dialog" aria-modal="true" aria-labelledby="modal-title"><div className="modal-head"><div><div className="eyebrow">{modal === 'request' ? 'NUEVO TRÁMITE' : modal === 'provisional' ? 'DOCUMENTO EN CONSULTA' : 'AGENDA DE RETIRO'}</div><h2 id="modal-title">{modal === 'request' ? 'Solicitar mi título' : modal === 'reschedule' ? 'Reagendar turno' : modal === 'provisional' ? 'Copia provisional' : 'Agendar retiro'}</h2></div><button className="icon-button" onClick={() => setModal(null)} aria-label="Cerrar"><X size={19}/></button></div>{modal === 'provisional' ? <><div className="provisional-paper"><div className="provisional-stamp">{provisional?.watermark ?? 'NO OFICIAL · SIN LEGALIZACIÓN'}</div><GraduationCap size={28}/><strong>Documento provisional</strong><span>Copia informativa del título</span><b>{provisional?.career ?? caseData?.career ?? ''}</b><small>{provisional?.issued_at ? `Emitida: ${prettyDate(provisional.issued_at)} · ` : ''}No válido para trámites oficiales</small></div><p className="field-hint">Esta vista provisional se oculta automáticamente (410) cuando se recibe la versión legalizada.</p><div className="modal-actions"><button className="button button-primary" onClick={() => setModal(null)}>Entendido</button></div></> : modal === 'request' ? <><label className="field-label" htmlFor="career">Carrera</label><select id="career" className="form-control" value={career} onChange={e => setCareer(e.target.value)}><option value="">Selecciona tu carrera</option><option>Ingeniería en Sistemas</option><option>Ingeniería Civil</option><option>Administración de Empresas</option><option>Ingeniería Electrónica</option><option>Medicina</option></select><p className="field-hint">Verifica que tu información académica esté actualizada antes de continuar.</p><div className="modal-actions"><button className="button button-outline" onClick={() => setModal(null)}>Cancelar</button><button className="button button-primary" disabled={!career || loading} onClick={createCase}>Enviar solicitud <ArrowRight size={16}/></button></div></> : <><label className="field-label" htmlFor="slot">Turno disponible</label><select id="slot" className="form-control" value={slotId} onChange={e => setSlotId(e.target.value)}><option value="">Selecciona fecha y hora</option>{slots.map(s => <option key={s.id} value={s.id}>{prettyDate(s.starts_at)} · {s.site}</option>)}</select>{slots.length === 0 && <p className="field-hint">No hay turnos publicados. Inténtalo más tarde o contacta a la UAR.</p>}{modal === 'reschedule' && <><label className="field-label spaced" htmlFor="reason">Motivo del cambio <span className="required">Obligatorio</span></label><textarea id="reason" className="form-control" rows={3} value={reason} onChange={e => setReason(e.target.value)} placeholder="Cuéntanos por qué necesitas cambiar tu turno"/></>}<div className="info-panel"><strong>Antes de asistir</strong><p>Si retiras el título personalmente, lleva tu cédula.</p><p>Si lo retirará un familiar, debe llevar una autorización firmada y copias de las cédulas del estudiante y del familiar.</p></div><div className="modal-actions"><button className="button button-outline" onClick={() => setModal(null)}>Cancelar</button><button className="button button-primary" disabled={!slotId || loading || (modal === 'reschedule' && !reason.trim())} onClick={book}>{modal === 'reschedule' ? 'Confirmar cambio' : 'Confirmar turno'} <ArrowRight size={16}/></button></div></>}</section></div>}
  </div>;
}

function LoginScreen({ onLogin }: { onLogin: (role: Role, user: string, accessToken?: string) => void }) {
  const [identity, setIdentity] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setBusy(true); setError('');
    try {
      const normalized = identity.trim();
      const response = await fetch(`${API}/auth/login`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: normalized, password }),
      });
      if (response.status === 501 || response.status === 404) {
        const demoAccount = DEMO_ACCOUNTS[normalized.toLowerCase()];
        if (!demoAccount || password !== demoAccount.password) {
          throw new Error('La API está en modo memoria. Usa estudiante.demo o uar.demo con contraseña demo2026.');
        }
        onLogin(demoAccount.role, demoAccount.user);
        return;
      }
      const result = await response.json().catch(() => null);
      if (!response.ok) throw new Error(result?.detail ?? 'No se pudo iniciar sesión. Revisa tus credenciales.');
      const role = result?.user?.role ?? result?.role ?? result?.rol;
      const user = result?.username ?? result?.usuario ?? result?.user?.username ?? result?.user?.id ?? result?.user_id;
      const accessToken = result?.access_token ?? result?.token;
      if ((role !== 'estudiante' && role !== 'uar') || !user) throw new Error('La respuesta del API no incluye un perfil de estudiante o UAR válido.');
      onLogin(role, String(user), accessToken);
    } catch (e) { setError(e instanceof Error ? e.message : 'No se pudo conectar con el servicio.'); setPassword(''); }
    finally { setBusy(false); }
  };
  return <main className="login-shell"><section className="login-brand-panel" aria-label="Presentación del portal"><div className="login-orbs" aria-hidden="true"><span className="orb orb-wash"/><span className="orb orb-green"/><span className="orb orb-blue"/><span className="orb orb-glass orb-glass-top"/><span className="orb orb-glass orb-glass-bottom"/></div><header className="login-brand"><GraduationCap className="login-brand-icon" size={18}/><span>Portal de titulación</span></header><div className="login-message"><div className="login-overline">PORTAL DE TITULACIÓN</div><h1>Tu esfuerzo, cada vez más cerca.</h1><p>Consulta el avance de tu solicitud y organiza el retiro de tu título en un solo lugar.</p><div className="login-activity-bar"><span>Seguimiento académico y retiro de título</span><i/></div></div></section><section className="login-content"><div className="login-card"><div className="login-tag"><ShieldCheck size={15}/> Acceso al portal</div><div className="login-title-group"><h2>Iniciar sesión</h2><p className="login-subtitle">Ingresa tus credenciales.</p></div><form onSubmit={submit}><label className="field-label" htmlFor="login-identity">Usuario</label><input id="login-identity" className="form-control login-input" value={identity} onChange={e => setIdentity(e.target.value)} autoComplete="username" placeholder="Ingresa tu usuario" required/><label className="field-label role-label" htmlFor="login-password">Contraseña</label><div className="password-wrap"><input id="login-password" type={showPassword ? 'text' : 'password'} className="form-control login-input" value={password} onChange={e => setPassword(e.target.value)} autoComplete="current-password" placeholder="Ingresa tu contraseña" required/><button className="password-toggle" type="button" aria-label={showPassword ? 'Ocultar contraseña' : 'Mostrar contraseña'} onClick={() => setShowPassword(v => !v)}>{showPassword ? <EyeOff size={15}/> : <Eye size={15}/>}</button></div>{error && <div className="alert error-alert login-error" role="alert"><Activity size={17}/><span>{error}</span></div>}<button className="button button-primary login-submit" type="submit" disabled={!identity.trim() || !password || busy}>{busy ? 'Verificando…' : 'Iniciar sesión'} <ArrowRight size={16}/></button></form><div className="login-demo-note"><strong>Acceso</strong><p>Con PostgreSQL usa las cuentas de seed_demo (estudiante1, uar1).</p><small>Solo modo memoria: estudiante.demo · uar.demo · Contraseña: demo2026</small></div><div className="login-legal">© 2026 · Entorno de demostración</div></div></section></main>;
}

function BrandLogo({ inverse = false }: { inverse?: boolean }) {
  const primary = inverse ? '#F6F7ED' : '#001F3F';
  return <svg className="brand-symbol" viewBox="290 320 450 390" role="img" aria-label="Birrete">
    <path fill={primary} d="M496 338c10-5 20-5 31 0l177 78c10 4 16 13 16 24v237c0 8-6 13-14 13s-14-5-14-13V473l-168 78c-8 4-16 4-24 0l-182-86c-11-5-16-15-12-26 2-8 7-14 15-17l175-84Z"/>
    <path fill={primary} d="m385 535 113 49c9 4 19 4 28 0l113-49v71c0 14-10 24-24 24H409c-14 0-24-10-24-24v-71Z"/>
  </svg>;
}

function StudentView({ page, caseData, progress, setModal, setPage }: { page: string; caseData: CaseData | null; progress: number; setModal: (m: 'request' | 'appointment' | 'reschedule' | 'provisional' | null) => void; setPage: (p: string) => void }) {
  if (page === 'Agendar retiro') return <><section className="card agenda-intro"><div className="section-icon lime"><CalendarDays size={21}/></div><div><h2>Agenda tu retiro</h2><p>Selecciona un turno disponible. Solo verás horarios habilitados por la UAR.</p></div></section><div className="schedule-grid"><div className="card calendar-card"><div className="section-heading"><div><h2>Turnos disponibles</h2><p>Selecciona una fecha y hora conveniente.</p></div><span className="soft-badge"><span/> Horarios habilitados</span></div><div className="empty-state"><div className="empty-icon"><CalendarDays size={23}/></div><strong>Selecciona un turno</strong><p>Los turnos disponibles aparecerán al abrir la agenda.</p><button className="button button-primary" disabled={!caseData} onClick={() => setModal('appointment')}>Ver horarios <ArrowRight size={16}/></button></div></div><WithdrawalInfo/></div></>;
  if (!caseData) return <section className="card summary-card"><div className="empty-state"><div className="empty-icon"><FileText size={23}/></div><strong>Aún no tienes solicitudes registradas</strong><p>Crea una nueva solicitud para iniciar tu trámite de emisión y retiro de título.</p><button className="button button-primary" onClick={() => setModal('request')}><Plus size={16}/> Nueva solicitud</button></div></section>;
  if (page === 'Mi solicitud') return <CaseDetails data={caseData} progress={progress} setModal={setModal}/>;
  return <>
    <div className="metric-grid"><Metric icon={<FileText size={19}/>} label="Estado de solicitud" value={stateNames[caseData.state] ?? 'En revisión'} tone="blue"/><Metric icon={<CalendarDays size={19}/>} label="Fecha de solicitud" value={prettyDate(caseData.created_at)} tone="green"/><Metric icon={<Clock3 size={19}/>} label="Siguiente paso" value={caseData.state === 'LISTO_PARA_RETIRO' ? 'Agendar tu retiro' : caseData.state === 'ENTREGADO' ? 'Trámite finalizado' : 'Revisión de documentos'} tone="yellow"/></div>
    <div className="dashboard-grid"><section className="card progress-card"><div className="section-heading"><div><div className="card-kicker">TU TRÁMITE</div><h2>Avance de solicitud</h2></div><button className="text-button" onClick={() => setPage('Mi solicitud')}>Ver detalles <ArrowRight size={15}/></button></div><div className="progress-line" aria-label={`Paso ${progress + 1} de 5`}>{steps.map((s, i) => <div className={`progress-step ${i < progress ? 'done' : i === progress ? 'current' : ''}`} key={s}><div className="step-dot">{i < progress ? <Check size={14}/> : i + 1}</div><span>{s}</span></div>)}</div><div className="status-note"><span className="status-dot"/><div><strong>{stateNames[caseData.state] ?? 'En revisión'}</strong><p>{caseData.state === 'EN_LEGALIZACION' ? 'Estamos gestionando la legalización de tu título. Te avisaremos cuando esté listo para retiro.' : caseData.state === 'LISTO_PARA_RETIRO' ? 'Tu título está listo. Agenda un turno para retirarlo.' : 'Te notificaremos cuando haya novedades en tu trámite.'}</p></div></div></section>
      <section className="card next-card"><div className="card-kicker">SIGUIENTE PASO</div><div className="next-icon"><CalendarDays size={23}/></div><h2>{caseData.state === 'LISTO_PARA_RETIRO' ? 'Agenda tu retiro' : 'Estamos en ello'}</h2><p>{caseData.state === 'LISTO_PARA_RETIRO' ? 'Elige la fecha y hora que mejor te convenga.' : 'No necesitas hacer nada por ahora. Revisa tu portal para ver actualizaciones.'}</p><button className="button button-primary full-width" onClick={() => caseData.state === 'LISTO_PARA_RETIRO' ? setModal('appointment') : setPage('Mi solicitud')}>{caseData.state === 'LISTO_PARA_RETIRO' ? 'Agendar un turno' : 'Ver mi solicitud'} <ArrowRight size={16}/></button></section></div>
      <CaseSummary data={caseData}/>{caseData.state === 'EN_LEGALIZACION' && <section className="card provisional-banner"><span className="provisional-icon"><FileCheck2 size={19}/></span><div><strong>Copia provisional disponible</strong><p>Consulta el documento informativo mientras se completa la legalización.</p></div><button className="button button-outline" onClick={() => setModal('provisional')}>Ver copia provisional <ArrowRight size={15}/></button></section>}
  </>;
}

function CaseSummary({ data }: { data: CaseData }) { return <section className="card summary-card"><div className="section-heading"><div><h2>Resumen de tu solicitud</h2><p>Información principal de tu expediente.</p></div><span className="case-id">{data.id}</span></div><div className="summary-fields"><div><span>Carrera</span><strong>{data.career}</strong></div><div><span>Estado actual</span><strong><span className="inline-status"/>{stateNames[data.state] ?? data.state}</strong></div><div><span>Última actualización</span><strong>{prettyDate(data.updated_at ?? data.created_at)}</strong></div></div></section>; }
function CaseDetails({ data, progress, setModal }: { data: CaseData; progress: number; setModal: (m: 'request' | 'appointment' | 'reschedule' | null) => void }) { return <><div className="detail-top"><CaseSummary data={data}/>{data.reason && <div className="alert error-alert"><Activity size={18}/><span>{data.reason}</span></div>}</div><div className="dashboard-grid"><section className="card progress-card"><div className="section-heading"><div><h2>Etapas del trámite</h2><p>Consulta el avance de tu solicitud.</p></div></div><div className="vertical-timeline">{steps.map((s, i) => <div className={`timeline-item ${i < progress ? 'done' : i === progress ? 'current' : ''}`} key={s}><span className="timeline-dot">{i < progress ? <Check size={13}/> : null}</span><div><strong>{s}</strong><p>{i < progress ? 'Completado' : i === progress ? stateNames[data.state] ?? 'En proceso' : 'Pendiente'}</p></div></div>)}</div></section><WithdrawalInfo/><div className="card detail-actions"><div><h2>¿Necesitas cambiar tu turno?</h2><p>Los cambios de turno requieren un motivo.</p></div><button className="button button-outline" onClick={() => setModal('reschedule')}>Reagendar turno</button></div></div></>; }
function WithdrawalInfo() { return <section className="card withdrawal-card"><div className="card-kicker">INFORMACIÓN IMPORTANTE</div><h2>¿Quién retirará el título?</h2><p className="muted">Ten en cuenta los documentos que debes presentar al momento del retiro.</p><div className="withdrawal-option"><span className="option-icon blue"><UserRound size={18}/></span><span><strong>Retiro personal</strong><small>Lleva tu cédula de identidad.</small></span><ArrowRight size={16} className="option-arrow"/></div><div className="withdrawal-option"><span className="option-icon green"><Users size={18}/></span><span><strong>Retiro por familiar</strong><small>Necesita autorización firmada y copias de las cédulas.</small></span><FileCheck2 size={16} className="option-arrow"/></div><div className="privacy-note"><ShieldCheck size={15}/> No solicitamos datos del familiar al agendar.</div></section>; }
function Metric({ icon, label, value, tone }: { icon: React.ReactNode; label: string; value: string; tone: string }) { return <article className="card metric-card"><div className={`metric-icon ${tone}`}>{icon}</div><div><span>{label}</span><strong>{value}</strong></div></article>; }

function UarView({ page, cases, search, setSearch, setError, act, user, slots, refreshSlots }: { page: string; cases: CaseData[]; search: string; setSearch: (v: string) => void; setError: (v: string) => void; act: (fn: () => Promise<string | void>, s: string) => Promise<void>; user: string; slots: Slot[]; refreshSlots: () => Promise<void> }) {
  const decide = (c: CaseData, approved: boolean) => act(async () => { await api(`/cases/${c.id}/review/uar`, user, 'uar', { method: 'POST', body: JSON.stringify({ approved, reason: approved ? '' : 'Por favor, verifica que los documentos requeridos estén completos.' }) }); }, approved ? 'Revisión registrada.' : 'Se solicitó una corrección al expediente.');
  const confirm = (c: CaseData) => act(async () => { await api(`/cases/${c.id}/confirm`, user, 'uar', { method: 'POST' }); }, 'El título se marcó como listo para retiro.');
  const deliver = (c: CaseData, recipient: 'estudiante' | 'familiar') => act(async () => { await api(`/cases/${c.id}/deliver`, user, 'uar', { method: 'POST', body: JSON.stringify({ identity_checked: true, recipient }) }); }, recipient === 'familiar' ? 'Retiro registrado. Falta cargar la constancia de entrega.' : 'Entrega registrada correctamente.');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [fetchedCase, setFetchedCase] = useState<CaseData | null>(null);
  const selected = useMemo(() => cases.find(c => c.id === selectedId) ?? (fetchedCase?.id === selectedId ? fetchedCase : null), [cases, selectedId, fetchedCase]);
  const [slotDate, setSlotDate] = useState(''); const [slotTime, setSlotTime] = useState(''); const [slotSite, setSlotSite] = useState('');
  const activeCount = cases.filter(c => c.state !== 'ENTREGADO').length;
  const pendingReviewCount = cases.filter(c => ['CURRICULO_APROBADO', 'PENDIENTE_CONFIRMACION_DEMO'].includes(c.state)).length;
  if (page === 'Agenda') return <><section className="card summary-card"><div className="section-heading"><div><h2>Publicar un turno</h2><p>El sistema limita la agenda a días laborables y horario de atención.</p></div></div><form className="slot-form" onSubmit={e => { e.preventDefault(); const id = `${slotDate}-${slotTime}-${slotSite.trim().replaceAll(' ', '-')}`; void act(async () => { await api('/slots', user, 'uar', { method: 'POST', body: JSON.stringify({ id, site: slotSite.trim(), starts_at: `${slotDate}T${slotTime}:00-05:00`, duration_minutes: 60 }) }); setSlotDate(''); setSlotTime(''); setSlotSite(''); await refreshSlots(); }, 'Turno publicado para estudiantes.'); }}><label>Fecha<input type="date" value={slotDate} onChange={e => setSlotDate(e.target.value)} required/></label><label>Hora<input type="time" min="07:00" max="15:00" value={slotTime} onChange={e => setSlotTime(e.target.value)} required/></label><label>Sede<input value={slotSite} onChange={e => setSlotSite(e.target.value)} placeholder="Ej. Sangolquí" maxLength={120} required/></label><button className="button button-primary" type="submit" disabled={!slotDate || !slotTime || !slotSite.trim()}><Plus size={16}/> Publicar turno</button></form></section><section className="card summary-card"><div className="section-heading"><div><h2>Agenda de citas</h2><p>Turnos publicados y disponibles para estudiantes.</p></div><button className="button button-outline" onClick={() => void refreshSlots()}><Activity size={16}/> Actualizar</button></div>{slots.length ? <div className="table-wrap"><table><thead><tr><th>Fecha y hora</th><th>Sede</th><th>Duración</th></tr></thead><tbody>{slots.map(s => <tr key={s.id}><td>{prettyDate(s.starts_at)}</td><td>{s.site}</td><td>{s.duration_minutes} min</td></tr>)}</tbody></table></div> : <div className="empty-inline">No hay turnos disponibles en este momento.</div>}</section></>;
  if (page === 'Entregas') return <section className="card summary-card"><div className="section-heading"><div><h2>Entregas pendientes</h2><p>Verifica la identidad antes de confirmar cualquier entrega.</p></div></div><CaseTable cases={cases.filter(c => ['TURNO_AGENDADO', 'PENDIENTE_CONSTANCIA_ENTREGA'].includes(c.state))} setSelected={c => { setFetchedCase(c); setSelectedId(c.id); }}/>{selected && <div className="detail-actions"><div><strong>{selected.id} · {selected.student_username ?? selected.student ?? '—'}</strong><p>Confirma el receptor después de verificar los documentos.</p></div>{selected.state === 'TURNO_AGENDADO' && <><button className="button button-outline" onClick={() => void deliver(selected, 'estudiante')}>Entregó estudiante</button><button className="button button-primary" onClick={() => void deliver(selected, 'familiar')}>Entregó familiar</button></>}{selected.state === 'PENDIENTE_CONSTANCIA_ENTREGA' && <CertificateUpload selected={selected} user={user} act={act}/>}</div>}</section>;
  return <><div className="metric-grid"><Metric icon={<FileText size={19}/>} label="Expedientes activos" value={String(activeCount)} tone="blue"/><Metric icon={<Clock3 size={19}/>} label="Pendientes de revisión" value={String(pendingReviewCount)} tone="yellow"/><Metric icon={<CalendarDays size={19}/>} label="Turnos disponibles" value={String(slots.length)} tone="green"/></div><section className="card summary-card"><div className="section-heading"><div><h2>{page === 'Expedientes' ? 'Expedientes' : 'Trámites recientes'}</h2><p>Revisa el estado y gestiona cada trámite.</p></div><div className="search-box"><Search size={17}/><input value={search} onChange={e => setSearch(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && search.trim()) void api<CaseData>(`/cases/${encodeURIComponent(search.trim())}`, user, 'uar').then(c => { setFetchedCase(c); setSelectedId(c.id); }).catch(err => setError(err instanceof Error ? err.message : 'No se encontró el expediente.')); }} aria-label="Buscar expedientes por identificador" placeholder="ID del expediente · Enter"/></div></div><CaseTable cases={cases} setSelected={c => { setFetchedCase(c); setSelectedId(c.id); }}/>{selected && <div className="uar-detail"><div className="uar-detail-heading"><div><span className="case-id">{selected.id}</span><h3>{selected.student_username ?? selected.student ?? 'Expediente seleccionado'}</h3><p>{selected.career} · {stateNames[selected.state] ?? selected.state}</p></div><button className="icon-button" onClick={() => setSelectedId(null)} aria-label="Cerrar detalle"><X size={18}/></button></div><div className="uar-actions">{selected.state === 'CURRICULO_APROBADO' && <><button className="button button-outline" onClick={() => void decide(selected, false)}>Solicitar corrección</button><button className="button button-primary" onClick={() => void decide(selected, true)}><Check size={16}/> Aprobar revisión</button></>}{selected.state === 'PENDIENTE_CONFIRMACION_DEMO' && <button className="button button-primary" onClick={() => void confirm(selected)}><ShieldCheck size={16}/> Confirmar título listo</button>}{selected.state === 'TURNO_AGENDADO' && <><button className="button button-outline" onClick={() => void deliver(selected, 'estudiante')}>Registrar retiro personal</button><button className="button button-primary" onClick={() => void deliver(selected, 'familiar')}>Registrar retiro por familiar</button></>}{selected.state === 'PENDIENTE_CONSTANCIA_ENTREGA' && <CertificateUpload selected={selected} user={user} act={act}/>}</div></div>}</section><div className="uar-policy"><ShieldCheck size={17}/><span><strong>Acceso por rol activo.</strong> Las acciones disponibles dependen del estado del expediente. Verifica identidad y autorización antes de registrar una entrega.</span></div></>;
}
function CaseTable({ cases, setSelected }: { cases: CaseData[]; setSelected: (v: CaseData) => void }) { if (!cases.length) return <div className="empty-inline">No hay expedientes para mostrar.</div>; return <div className="table-wrap"><table><thead><tr><th>Expediente</th><th>Estudiante</th><th>Carrera</th><th>Estado</th><th></th></tr></thead><tbody>{cases.map(c => <tr key={c.id}><td><strong>{c.id}</strong></td><td>{c.student_username ?? c.student ?? '—'}</td><td>{c.career}</td><td><span className={`table-status ${c.state === 'DETENIDO' ? 'status-warning' : ''}`}><i/>{stateNames[c.state] ?? c.state}</span></td><td><button className="text-button" onClick={() => setSelected(c)}>Ver expediente <ArrowRight size={14}/></button></td></tr>)}</tbody></table></div>; }
function CertificateUpload({ selected, user, act }: { selected: CaseData; user: string; act: (fn: () => Promise<string | void>, s: string) => Promise<void> }) { const [file, setFile] = useState<File | null>(null); return <div className="upload-inline"><label className="field-label" htmlFor="certificate">Constancia de entrega en PDF</label><input id="certificate" type="file" accept="application/pdf" onChange={e => setFile(e.target.files?.[0] ?? null)}/><button className="button button-primary" disabled={!file} onClick={() => file && void act(async () => { const content = await file.text(); await api(`/cases/${selected.id}/delivery-certificate`, user, 'uar', { method: 'POST', body: JSON.stringify({ content, file_name: file.name, media_type: 'application/pdf' }) }); }, 'Constancia registrada y entrega completada.')}>Cargar constancia <ArrowDownToLine size={15}/></button><p className="upload-note">Demostración: el API actual guarda texto simulado; no almacena un PDF real.</p></div>; }
