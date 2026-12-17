import { type FormEvent, useEffect, useRef, useState } from 'react';
import { Activity, ArrowRight, Bell, BookOpen, CalendarDays, CheckCircle2, CircleHelp, Eye, EyeOff, FileText, GraduationCap, LayoutDashboard, LogOut, Menu, Plus, Settings2, ShieldCheck, Users, X } from 'lucide-react';
import { API, ApiError, asList, type Call, downloadDocument, downloadProvisionalCopy, errorDetail, errorMessage, request } from './api';
import { AuditView, CalendarAdmin, CareerAdmin, CryptoView } from './AdminView';
import './admin.css';
import { type PortalPanel, PortalPanels } from './PortalPanels';
import { Tutorial } from './Tutorial';
import { loginSteps, roleSteps } from './tutorialSteps';
import { type Career, type CaseData, lastChange, needsAction, type Role, type Slot } from './domain';
import { DirectorView } from './DirectorView';
import { SenescytView } from './SenescytView';
import { type Act, Modal } from './shared';
import { StudentView } from './StudentView';
import { UarView } from './UarView';

type Session = { role: Role; user: string; userId: string; accessToken?: string; displayName?: string };
const DEMO_ACCOUNTS: Record<string, { password: string; role: Role; user: string }> = {
  'estudiante.demo': { password: 'demo2026', role: 'estudiante', user: 'estudiante-demo' },
  'director.demo': { password: 'demo2026', role: 'director', user: 'director-demo' },
  'uar.demo': { password: 'demo2026', role: 'uar', user: 'uar-demo' },
  'senescyt.demo': { password: 'demo2026', role: 'senescyt', user: 'senescyt-demo' },
};
const roleText: Record<Role, { label: string; initial: string }> = {
  estudiante: { label: 'Estudiante', initial: 'E' }, director: { label: 'Director de carrera', initial: 'D' }, uar: { label: 'Personal institucional', initial: 'U' },
  senescyt: { label: 'SENESCYT', initial: 'S' },
};
const navigationByRole = {
  estudiante: [{ name: 'Resumen', icon: LayoutDashboard }, { name: 'Mi solicitud', icon: FileText }, { name: 'Agendar retiro', icon: CalendarDays }],
  director: [{ name: 'Resumen', icon: LayoutDashboard }],
  uar: [
    { name: 'Resumen', icon: LayoutDashboard }, { name: 'Expedientes', icon: FileText },
    { name: 'Agenda', icon: CalendarDays }, { name: 'Entregas', icon: Users },
    { name: 'Calendario y sedes', icon: CalendarDays }, { name: 'Carreras', icon: BookOpen },
    { name: 'Perfiles y verificación', icon: ShieldCheck },
    { name: 'Auditoría', icon: Activity },
  ],
  senescyt: [{ name: 'Registrar resolución', icon: FileText }],
};
const adminPageDescriptions: Record<string, string> = {
  'Calendario y sedes': 'Configura los días, horarios y sedes de atención.',
  'Carreras': 'Mantén el catálogo de carreras y su habilitación CES para emitir títulos.',
  'Perfiles y verificación': 'Administra los perfiles de firma y consulta la verificación de contenido.',
  'Auditoría': 'Revisa la integridad de los eventos y el estado del servicio.',
};
const homePage = (role: Role) => navigationByRole[role][0].name;
// Puede no existir o estar bloqueado: los avisos siguen funcionando, solo no recuerdan lo ya visto.
const savedStorage = () => { try { return globalThis.localStorage ?? null; } catch { return null; } };
// Con varias solicitudes, se abre primero la que espera algo del estudiante.
const attentionStates = ['DETENIDO', 'LISTO_PARA_RETIRO', 'TURNO_AGENDADO'];
const needsAttention = (cases: CaseData[]) => attentionStates.map(state => cases.find(c => c.state === state)).find(Boolean);
const storedRole = (): Role => {
  const role = sessionStorage.getItem('portal-demo-role');
  return role && Object.hasOwn(roleText, role) ? role as Role : 'estudiante';
};

export default function App() {
  const [role, setRole] = useState<Role>(storedRole);
  const [user, setUser] = useState(() => sessionStorage.getItem('portal-demo-user') ?? '');
  const [authenticated, setAuthenticated] = useState(() => sessionStorage.getItem('portal-demo-session') === 'active' && Boolean(sessionStorage.getItem('portal-demo-user')));
  const [page, setPage] = useState(() => homePage(role));
  const [mobileNav, setMobileNav] = useState(false);
  const [portalPanel, setPortalPanel] = useState<PortalPanel | null>(null);
  const [cases, setCases] = useState<CaseData[]>([]);
  const [caseId, setCaseId] = useState<string | null>(null);
  const [slots, setSlots] = useState<Slot[]>([]);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [loginNotice, setLoginNotice] = useState('');
  const [loading, setLoading] = useState(false);
  const [modal, setModal] = useState<'request' | null>(null);
  const [career, setCareer] = useState('');
  const [careers, setCareers] = useState<Career[] | null>(null);
  const [displayName, setDisplayName] = useState(() => sessionStorage.getItem('portal-display-name') ?? '');
  const [focus, setFocus] = useState<{ id: string } | null>(null);
  const seenKey = `portal-avisos-${role}-${user}`;
  const [seenAt, setSeenAt] = useState(0);
  const [panelSeenAt, setPanelSeenAt] = useState(0);
  const resumeTutorial = useRef(false);
  const isRealSession = Boolean(sessionStorage.getItem('portal-access-token'));
  const navigation = navigationByRole[role];
  const caseData = cases.find(c => c.id === caseId) ?? needsAttention(cases) ?? cases[0] ?? null;

  const activeCareers = new Set(cases.filter(c => c.state !== 'ENTREGADO').map(c => c.career));
  // Avisos dentro del portal: expedientes que esperan a este rol y cambiaron desde la última vez que se abrió la campana.
  const pending = cases.filter(c => needsAction(role, c));
  const fresh = pending.filter(c => lastChange(c) > seenAt);
  useEffect(() => { setSeenAt(Number(savedStorage()?.getItem(seenKey) ?? 0)); }, [seenKey]);
  useEffect(() => { document.title = fresh.length ? `(${fresh.length}) Portal de titulación` : 'Portal de titulación'; }, [fresh.length]);
  const openUpdates = () => {
    // Se marca con la fecha del servidor, no con el reloj local, para no perder cambios por desfase.
    const latest = Math.max(seenAt, ...cases.map(lastChange));
    setPanelSeenAt(seenAt);
    setSeenAt(latest);
    savedStorage()?.setItem(seenKey, String(latest));
    setPortalPanel('updates');
  };
  const openFromNotice = (item: CaseData) => {
    setPortalPanel(null);
    if (role === 'estudiante') { setCaseId(item.id); setPage(item.state === 'LISTO_PARA_RETIRO' ? 'Agendar retiro' : 'Mi solicitud'); return; }
    setPage(role === 'uar' ? (['TURNO_AGENDADO', 'PENDIENTE_CONSTANCIA_ENTREGA'].includes(item.state) ? 'Entregas' : 'Expedientes') : 'Resumen');
    setFocus({ id: item.id });
  };
  const closeModal = () => setModal(null);
  const openRequest = () => {
    setCareer(''); setCareers(null); setError(''); setModal('request');
    // Una carrera con una solicitud en curso no admite otra (la API respondería 409).
    call<unknown>('/careers')
      .then(list => setCareers(asList<Career>(list).filter(item => item.eligible !== false && !activeCareers.has(item.name))))
      .catch(e => { setCareers([]); setError(errorMessage(e, 'No se pudo cargar el catálogo de carreras.')); });
  };
  const endSession = (message = '') => {
    resumeTutorial.current = false;
    for (const key of ['session', 'role', 'user']) sessionStorage.removeItem(`portal-demo-${key}`);
    sessionStorage.removeItem('portal-access-token');
    sessionStorage.removeItem('portal-display-name');
    setDisplayName(''); setFocus(null);
    sessionStorage.removeItem('portal-user-id');
    closeModal();
    setPortalPanel(null);
    setCases([]); setCaseId(null); setSlots([]); setNotice(''); setError('');
    setLoginNotice(message);
    setAuthenticated(false);
  };
  const call: Call = async <T,>(path: string, body?: unknown, method?: 'POST' | 'PUT') => {
    try { return await request<T>(path, user, role, body, method); }
    catch (e) { if (e instanceof ApiError && e.status === 401) endSession('Tu sesión terminó. Inicia sesión nuevamente.'); throw e; }
  };
  const download = async (caseId: string, documentId: string, name: string) => {
    try { await downloadDocument(caseId, documentId, name, user, role); }
    catch (e) {
      if (e instanceof ApiError && e.status === 401) endSession('Tu sesión terminó. Inicia sesión nuevamente.');
      throw e;
    }
  };
  const downloadProvisional = async (caseId: string) => {
    try { await downloadProvisionalCopy(caseId, user, role); }
    catch (e) {
      if (e instanceof ApiError && e.status === 401) endSession('Tu sesión terminó. Inicia sesión nuevamente.');
      throw e;
    }
  };
  const reloadCases = async () => { setCases(await call<CaseData[]>('/cases')); };
  const refresh = async () => {
    if (role === 'senescyt') return;
    try { await reloadCases(); }
    catch (e) { setError(errorMessage(e, 'No se pudieron actualizar los expedientes.')); }
  };
  const loadSlots = async () => {
    if (role === 'director' || role === 'senescyt') return;
    try { setSlots(await call<Slot[]>('/slots')); }
    catch (e) { setSlots([]); setError(errorMessage(e, 'No se pudieron cargar los turnos.')); }
  };
  useEffect(() => { if (authenticated) { void refresh(); void loadSlots(); } }, [role, authenticated]);
  useEffect(() => { if (authenticated && (page === 'Agenda' || page === 'Agendar retiro')) void loadSlots(); }, [page]);
  // Sin correo, el portal revisa cada minuto si otro rol movió un expediente; los fallos se ignoran hasta la próxima vez.
  useEffect(() => {
    if (!authenticated || role === 'senescyt') return;
    const timer = setInterval(() => { if (document.visibilityState === 'visible') reloadCases().catch(() => undefined); }, 60_000);
    return () => clearInterval(timer);
  }, [authenticated, role, user]);

  const act: Act = async (work, success) => {
    setLoading(true); setError(''); setNotice('');
    try {
      const preferredId = await work();
      if (preferredId) setCaseId(preferredId);
      // El aviso se muestra cuando la pantalla ya refleja el cambio.
      await Promise.all([refresh(), loadSlots()]);
      setNotice(success);
      return true;
    } catch (e) {
      const message = e instanceof ApiError && e.status === 409 && /cupo.*reservado|turno.*reservado/i.test(e.message)
        ? 'Ese horario acaba de ocuparse. Elige otro turno disponible.'
        : errorMessage(e);
      setError(message);
      // Un 409 indica que otra persona cambió el expediente o tomó el turno: se relee el estado.
      if (e instanceof ApiError && e.status === 409) await Promise.all([refresh(), loadSlots()]);
      return false;
    } finally { setLoading(false); }
  };
  const createCase = () => act(async () => { const created = await call<CaseData>('/cases', { career }); closeModal(); return created.id; }, 'Tu solicitud fue enviada correctamente.');
  const openProvisional = async () => {
    if (!caseData) return;
    setError('');
    try {
      await downloadProvisional(caseData.id);
    } catch (e) {
      setError(errorMessage(e, 'Copia provisional no disponible.'));
      if (e instanceof ApiError && (e.status === 409 || e.status === 410)) await refresh();
    }
  };
  const logout = async () => {
    const accessToken = sessionStorage.getItem('portal-access-token');
    try {
      await fetch(`${API}/auth/logout`, { method: 'POST', credentials: 'same-origin', headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : undefined });
    } catch {
      // Si el backend está en modo memoria (501) o no responde, igual limpiamos la sesión local.
    } finally { endSession(); }
  };
  const startSession = (session: Session) => {
    sessionStorage.setItem('portal-demo-role', session.role);
    sessionStorage.setItem('portal-demo-user', session.user);
    sessionStorage.setItem('portal-user-id', session.userId);
    sessionStorage.setItem('portal-demo-session', 'active');
    if (session.accessToken) sessionStorage.setItem('portal-access-token', session.accessToken); else sessionStorage.removeItem('portal-access-token');
    const name = session.displayName && session.displayName !== session.user ? session.displayName : '';
    if (name) sessionStorage.setItem('portal-display-name', name); else sessionStorage.removeItem('portal-display-name');
    setDisplayName(name);
    setRole(session.role); setUser(session.user); setPage(homePage(session.role)); setNotice(''); setLoginNotice(''); setAuthenticated(true);
  };

  const navigateTutorial = (destination?: string) => {
    setPortalPanel(null);
    setMobileNav(false);
    if (destination && destination !== page) {
      closeModal();
      setPage(destination);
    }
  };

  const navigateFromMenu = (destination: string) => {
    const scrollRoot = document.scrollingElement;
    if (destination !== page && scrollRoot) scrollRoot.scrollTop = 0;
    setPage(destination);
    setMobileNav(false);
  };

  if (!authenticated) return <>
    <LoginScreen notice={loginNotice} onLogin={startSession}/>
    <Tutorial steps={loginSteps} onOpenChange={open => { resumeTutorial.current = open; }}/>
  </>;

  return <div className="app-shell">
    <aside className={`sidebar ${mobileNav ? 'sidebar-open' : ''}`}>
      <div className="brand"><BrandLogo/><button className="icon-button mobile-close" onClick={() => setMobileNav(false)} aria-label="Cerrar menú"><X size={19}/></button></div>
      <div className="workspace-label">MENÚ PRINCIPAL</div>
      <nav aria-label="Navegación principal">{navigation.map(item => <button key={item.name} onClick={() => navigateFromMenu(item.name)} className={`nav-item ${page === item.name ? 'active' : ''}`} aria-current={page === item.name ? 'page' : undefined}><item.icon size={19}/><span>{item.name}</span>{item.name === 'Expedientes' && <span className="nav-count">{cases.length}</span>}</button>)}</nav>
      <div className="sidebar-bottom"><div className="help-card"><div className="help-icon"><CircleHelp size={17}/></div><strong>¿Necesitas ayuda?</strong><p>Consulta la guía de tu perfil y las preguntas frecuentes.</p><button data-tour="help" onClick={() => { setPortalPanel('help'); setMobileNav(false); }}>Centro de ayuda <ArrowRight size={14}/></button></div><button className="nav-item secondary-nav" data-tour="account" onClick={() => { setPortalPanel('account'); setMobileNav(false); }}><Settings2 size={18}/><span>Mi cuenta</span></button></div>
    </aside>
    {mobileNav && <button className="mobile-backdrop" aria-label="Cerrar menú" onClick={() => setMobileNav(false)} />}
    <main className="main-area">
      <header className="topbar"><div className="topbar-left"><button className="icon-button menu-toggle" onClick={() => setMobileNav(true)} aria-label="Abrir menú"><Menu size={20}/></button><div className="breadcrumbs"><span>Portal</span><span className="crumb-sep">/</span><strong>{page}</strong></div></div><div className="topbar-right"><span className="environment"><span/> {isRealSession ? 'Sesión autenticada' : 'Entorno de demostración'}</span>{role !== 'senescyt' && <button className="icon-button notification" aria-label={fresh.length ? `Avisos: ${fresh.length} nuevo(s)` : 'Avisos'} data-tour="updates" onClick={openUpdates}><Bell size={19}/>{fresh.length > 0 && <span className="notification-count" aria-hidden="true">{fresh.length}</span>}</button>}<div className="top-divider"/><button className="profile" data-tour="logout" onClick={() => void logout()} title="Cerrar sesión"><span className={`avatar ${role === 'estudiante' ? '' : 'avatar-green'}`}>{roleText[role].initial}</span><span className="profile-name"><strong>{user}</strong><small>{roleText[role].label}{isRealSession ? '' : ' · Demo'}</small></span><LogOut size={16}/></button></div></header>
      <div className="content-wrap">
        <div className="page-heading"><div><div className="eyebrow">{role === 'estudiante' ? 'PORTAL ESTUDIANTIL' : 'GESTIÓN INSTITUCIONAL'}</div><h1>{page === 'Resumen' ? role === 'uar' ? 'Hola, equipo UAR' : displayName ? `Hola, ${displayName}` : 'Hola' : page}</h1><p>{page === 'Resumen' ? role === 'estudiante' ? 'Consulta el avance de tu trámite y organiza el retiro de tu título.' : 'Aquí tienes el estado de los trámites y tareas pendientes.' : page === 'Agenda' ? 'Publica los turnos de retiro que verán los estudiantes.' : page === 'Agendar retiro' ? 'Elige un turno disponible para retirar tu título.' : adminPageDescriptions[page] ?? 'Gestiona los trámites de titulación.'}</p></div>{role === 'estudiante' && !['Agendar retiro'].includes(page) && <button className="button button-primary" data-tour="new-request" onClick={openRequest}><Plus size={18}/> Nueva solicitud</button>}</div>
        {notice && <div className="alert success-alert" role="status"><CheckCircle2 size={18}/><span>{notice}</span><button onClick={() => setNotice('')} aria-label="Cerrar aviso"><X size={16}/></button></div>}{error && <div className="alert error-alert" role="alert"><Activity size={18}/><span>{error}</span><button onClick={() => setError('')} aria-label="Cerrar error"><X size={16}/></button></div>}

        {role === 'estudiante' && <StudentView page={page} cases={cases} caseData={caseData} slots={slots} busy={loading} act={act} call={call} selectCase={setCaseId} setPage={setPage} openRequest={openRequest} openProvisional={() => void openProvisional()}/>}
        {role === 'director' && <DirectorView cases={cases} userId={sessionStorage.getItem('portal-user-id') ?? user} busy={loading} act={act} call={call} focus={focus}/>}
        {role === 'senescyt' && <SenescytView call={call}/>}
        {role === 'uar' && renderUarPage(page, call, <UarView page={page} cases={cases} slots={slots} busy={loading} act={act}
          call={call} setError={setError} refreshSlots={loadSlots} download={download} downloadProvisional={downloadProvisional}
          focus={focus} onNavigate={setPage}/>)}
      </div>
      <footer className="footer"><span>© 2026 · Portal de titulación</span><span><ShieldCheck size={14}/> Tus datos se gestionan de forma segura</span></footer>
    </main>

    <Tutorial steps={roleSteps[role]} initiallyOpen={resumeTutorial.current} onNavigate={navigateTutorial}/>
    {portalPanel && <PortalPanels key={portalPanel} panel={portalPanel} role={role} user={user} cases={cases}
      onClose={() => setPortalPanel(null)} reload={reloadCases} call={call} seenAt={panelSeenAt} onOpenCase={openFromNotice}/>}
    {modal === 'request' && <Modal eyebrow="NUEVO TRÁMITE" title="Solicitar mi título" onClose={closeModal}><form data-tour="request-form" onSubmit={e => { e.preventDefault(); void createCase(); }}><label className="field-label" htmlFor="career">Carrera</label><select id="career" className="form-control" value={career} onChange={e => setCareer(e.target.value)} required disabled={careers === null}><option value="">{careers === null ? 'Cargando carreras…' : careers.length ? 'Selecciona tu carrera' : 'No hay carreras disponibles'}</option>{careers?.map(item => <option key={item.name} value={item.name}>{item.name}</option>)}</select><p className="field-hint">Solo aparecen las carreras habilitadas por el CES para emitir títulos{activeCareers.size ? ' y en las que no tienes una solicitud en curso' : ''}. Verifica que tu información académica esté actualizada antes de continuar.</p>{error && <div className="alert error-alert" role="alert"><Activity size={17}/><span>{error}</span></div>}<div className="modal-actions"><button type="button" className="button button-outline" onClick={closeModal}>Cancelar</button><button type="submit" className="button button-primary" disabled={!career || loading}>Enviar solicitud <ArrowRight size={16}/></button></div></form></Modal>}
  </div>;
}

function renderUarPage(page: string, call: Call, operationalView: React.ReactNode) {
  switch (page) {
    case 'Calendario y sedes': return <CalendarAdmin call={call}/>;
    case 'Carreras': return <CareerAdmin call={call}/>;
    case 'Perfiles y verificación': return <CryptoView call={call}/>;
    case 'Auditoría': return <AuditView call={call}/>;
    default: return operationalView;
  }
}

function LoginScreen({ notice, onLogin }: { notice: string; onLogin: (session: Session) => void }) {
  const [identity, setIdentity] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(notice);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setBusy(true); setError('');
    try {
      const normalized = identity.trim();
      const response = await fetch(`${API}/auth/login`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ usuario: normalized, password }),
      });
      if (response.status === 501 || response.status === 404) {
        const demoUser = normalized.toLowerCase();
        const demoAccount = Object.hasOwn(DEMO_ACCOUNTS, demoUser) ? DEMO_ACCOUNTS[demoUser] : undefined;
        if (!demoAccount || password !== demoAccount.password) {
          throw new Error('Usuario o contraseña de demostración incorrectos.');
        }
        onLogin({ role: demoAccount.role, user: demoAccount.user, userId: demoAccount.user });
        return;
      }
      const result = await response.json().catch(() => null);
      if (!response.ok) throw new Error(errorDetail(result, response.status));
      const role = result?.user?.role ?? result?.role ?? result?.rol;
      const user = result?.username ?? result?.usuario ?? result?.user?.username ?? result?.user?.id ?? result?.user_id;
      const accessToken = result?.access_token ?? result?.token;
      if (typeof role !== 'string' || !Object.hasOwn(roleText, role) || !user) throw new Error('Tu perfil no tiene acceso a este portal.');
      const displayName = typeof result?.display_name === 'string' ? result.display_name : undefined;
      onLogin({ role: role as Role, user: String(user), userId: String(result?.user_id ?? user), accessToken, displayName });
    } catch (e) { setError(errorMessage(e)); setPassword(''); }
    finally { setBusy(false); }
  };
  return <main className="login-shell"><section className="login-brand-panel" aria-label="Presentación del portal"><div className="login-orbs" aria-hidden="true"><span className="orb orb-wash"/><span className="orb orb-green"/><span className="orb orb-blue"/><span className="orb orb-glass orb-glass-top"/><span className="orb orb-glass orb-glass-bottom"/></div><header className="login-brand"><GraduationCap className="login-brand-icon" size={18}/><span>Portal de titulación</span></header><div className="login-message"><div className="login-overline">PORTAL DE TITULACIÓN</div><h1>Tu esfuerzo, cada vez más cerca.</h1><p>Consulta el avance de tu solicitud y organiza el retiro de tu título en un solo lugar.</p><div className="login-activity-bar"><span>Seguimiento académico y retiro de título</span><i/></div></div></section><section className="login-content"><div className="login-card"><div className="login-tag"><ShieldCheck size={15}/> Acceso al portal</div><div className="login-title-group"><h2>Iniciar sesión</h2><p className="login-subtitle">Ingresa tus credenciales.</p></div><form onSubmit={submit}><label className="field-label" htmlFor="login-identity">Usuario</label><input id="login-identity" className="form-control login-input" value={identity} onChange={e => setIdentity(e.target.value)} autoComplete="username" placeholder="Ingresa tu usuario" required/><label className="field-label role-label" htmlFor="login-password">Contraseña</label><div className="password-wrap"><input id="login-password" type={showPassword ? 'text' : 'password'} className="form-control login-input" value={password} onChange={e => setPassword(e.target.value)} autoComplete="current-password" placeholder="Ingresa tu contraseña" required/><button className="password-toggle" type="button" aria-label={showPassword ? 'Ocultar contraseña' : 'Mostrar contraseña'} onClick={() => setShowPassword(v => !v)}>{showPassword ? <EyeOff size={15}/> : <Eye size={15}/>}</button></div>{error && <div className="alert error-alert login-error" role="alert"><Activity size={17}/><span>{error}</span></div>}<button className="button button-primary login-submit" type="submit" disabled={!identity.trim() || !password || busy}>{busy ? 'Verificando…' : 'Iniciar sesión'} <ArrowRight size={16}/></button></form><div className="login-demo-note"><strong>Acceso</strong><p>Con PostgreSQL usa las cuentas de seed_demo (estudiante1, director1, uar1, senescyt1).</p><small>Solo modo memoria: estudiante.demo · director.demo · uar.demo · senescyt.demo · Contraseña: demo2026</small></div><div className="login-legal">© 2026 · Entorno de demostración</div></div></section></main>;
}

function BrandLogo({ inverse = false }: { inverse?: boolean }) {
  const primary = inverse ? '#F6F7ED' : '#001F3F';
  return <svg className="brand-symbol" viewBox="290 320 450 390" role="img" aria-label="Birrete">
    <path fill={primary} d="M496 338c10-5 20-5 31 0l177 78c10 4 16 13 16 24v237c0 8-6 13-14 13s-14-5-14-13V473l-168 78c-8 4-16 4-24 0l-182-86c-11-5-16-15-12-26 2-8 7-14 15-17l175-84Z"/>
    <path fill={primary} d="m385 535 113 49c9 4 19 4 28 0l113-49v71c0 14-10 24-24 24H409c-14 0-24-10-24-24v-71Z"/>
  </svg>;
}
