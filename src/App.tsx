import { type FormEvent, useEffect, useState } from 'react'
import {
  Activity, ArrowRight, ArrowUpRight, Atom, BookOpen, CalendarDays, ChevronDown,
  ChevronRight, Command, FileText, FolderKanban, FlaskConical, Layers3,
  Lightbulb, LockKeyhole, Menu, Moon, Pencil, Plus, Search, Settings, ShieldCheck, Sparkles,
  Sun, Trash2, Upload, X, Zap,
} from 'lucide-react'
import AuthPage from './AuthPage'
import { RavenLogo, RavenMark } from './RavenLogo'
import { ApiError, ravenApi } from './api'
import type { AnalysisSections, CodeSynthesisRecord, CodeVerificationRecord, ContradictionCandidate, ContradictionDetectionRecord, FinalReport, GapCandidate, GapDiscoveryRecord, GapCategory, Paper, PaperAnalysis, PaperDetail, PaperSummary, ResearchIdeaRecord, ResearchWorkflow, SemanticSearchResponse, SystemReadiness, SynthesisRecord, User, UserSettings, Workspace } from './api'

type Page = 'Dashboard' | 'Workspaces' | 'Research Workflow' | 'Research Library' | 'Semantic Search' | 'Literature Analysis' | 'Research Gap Miner' | 'Contradiction Detection' | 'Research Idea Generator' | 'Code Synthesis' | 'Code Verification' | 'Reports' | 'System Readiness' | 'Settings'
type LegacyWorkspace = { name: string; topic: string }

const groups: { label: string; items: { name: Page; icon: typeof Activity }[] }[] = [
  { label: 'GENERAL', items: [{ name: 'Dashboard', icon: Layers3 }, { name: 'Workspaces', icon: FolderKanban }, { name: 'Research Workflow', icon: Activity }, { name: 'Research Library', icon: BookOpen }, { name: 'Semantic Search', icon: Search }] },
  { label: 'RESEARCH TOOLS', items: [{ name: 'Literature Analysis', icon: FlaskConical }, { name: 'Research Gap Miner', icon: Atom }, { name: 'Contradiction Detection', icon: Activity }, { name: 'Research Idea Generator', icon: Lightbulb }] },
  { label: 'IMPLEMENTATION', items: [{ name: 'Code Synthesis', icon: Command }, { name: 'Code Verification', icon: ShieldCheck }] },
  { label: 'OTHER', items: [{ name: 'Reports', icon: FileText }, { name: 'System Readiness', icon: ShieldCheck }, { name: 'Settings', icon: Settings }] },
]

const descriptions: Record<Page, string> = {
  Dashboard: 'Your research, organized in one place.', Workspaces: 'Research projects and the questions driving them.', 'Research Workflow': 'See module readiness, saved results, and workspace research history.', 'Research Library': 'A home for the papers behind your work.', 'Semantic Search': 'Find relevant evidence across your research.', 'Literature Analysis': 'Bring papers together to see the shape of a field.', 'Research Gap Miner': 'Surface questions the literature has yet to answer.', 'Contradiction Detection': 'Compare findings and inspect possible disagreements.', 'Research Idea Generator': 'Develop promising directions from the evidence.', 'Code Synthesis': 'Turn a research plan into an implementation.', 'Code Verification': 'Review implementation checks and execution results.', Reports: 'Create a clear record of your research progress.', 'System Readiness': 'Review deployment configuration and bounded service checks.', Settings: 'Manage your RAVEN preferences and account.',
}

function readTheme(): boolean { try { return localStorage.getItem('raven-theme') === 'dark' } catch { return false } }
function readLegacyWorkspaces(): LegacyWorkspace[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem('raven-workspaces') || '[]')
    if (!Array.isArray(value)) return []
    return value.filter((item): item is LegacyWorkspace => item && typeof item.name === 'string' && typeof item.topic === 'string' && item.name.trim().length > 0)
  } catch { return [] }
}
function legacyImportWasCompleted(): boolean { try { return localStorage.getItem('raven-workspaces-imported') === 'true' } catch { return false } }

export default function App() {
  const [page, setPage] = useState<Page>('Dashboard')
  const [appMode, setAppMode] = useState(false)
  const [authMode, setAuthMode] = useState(false)
  const [authReady, setAuthReady] = useState(false)
  const [user, setUser] = useState<User | null>(null)
  const [dark, setDark] = useState(readTheme)
  const [menuOpen, setMenuOpen] = useState(false)
  const [workspaceMenuOpen, setWorkspaceMenuOpen] = useState(false)
  const [profileMenuOpen, setProfileMenuOpen] = useState(false)
  const [workspaceDialog, setWorkspaceDialog] = useState<Workspace | null | undefined>(undefined)
  const [deleteTarget, setDeleteTarget] = useState<Workspace | null>(null)
  const [workspaces, setWorkspaces] = useState<Workspace[]>([])
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(null)
  const [workspacesLoading, setWorkspacesLoading] = useState(false)
  const [workspaceReload, setWorkspaceReload] = useState(0)
  const [workspaceError, setWorkspaceError] = useState('')
  const [workspaceSaving, setWorkspaceSaving] = useState(false)
  const [workspaceSaveError, setWorkspaceSaveError] = useState('')
  const [legacyWorkspaces] = useState(readLegacyWorkspaces)
  const [legacyImported, setLegacyImported] = useState(legacyImportWasCompleted)
  const [legacyDismissed, setLegacyDismissed] = useState(false)
  const [legacyImporting, setLegacyImporting] = useState(false)
  const [legacyImportError, setLegacyImportError] = useState('')
  const [paperSummary, setPaperSummary] = useState<PaperSummary | null>(null)
  const [paperSummaryError, setPaperSummaryError] = useState('')

  const activeWorkspace = workspaces.find(workspace => workspace.id === activeWorkspaceId)
  useEffect(() => { document.documentElement.dataset.theme = dark ? 'dark' : 'light'; try { localStorage.setItem('raven-theme', dark ? 'dark' : 'light') } catch { /* Theme still works for this session when storage is blocked. */ } }, [dark])
  useEffect(() => {
    let cancelled = false
    ravenApi.me().then(sessionUser => { if (!cancelled) { setUser(sessionUser); setAppMode(true) } }).catch(() => undefined).finally(() => { if (!cancelled) setAuthReady(true) })
    return () => { cancelled = true }
  }, [])
  useEffect(() => {
    const refreshUsage = () => { void ravenApi.me().then(setUser).catch(() => undefined) }
    window.addEventListener('raven-ai-usage-updated', refreshUsage)
    return () => window.removeEventListener('raven-ai-usage-updated', refreshUsage)
  }, [])

  function openApp(target: Page = 'Dashboard') { setPage(target); setAppMode(true); window.scrollTo(0, 0) }
  async function saveWorkspace(name: string, topic: string) {
    setWorkspaceSaving(true); setWorkspaceSaveError('')
    try {
      const saved = workspaceDialog ? await ravenApi.updateWorkspace(workspaceDialog.id, name, topic) : await ravenApi.createWorkspace(name, topic)
      setWorkspaces(current => workspaceDialog ? current.map(workspace => workspace.id === saved.id ? saved : workspace) : [saved, ...current])
      setActiveWorkspaceId(saved.id); setWorkspaceDialog(undefined); setPage('Workspaces'); setAppMode(true)
    } catch (cause) {
      setWorkspaceSaveError(cause instanceof Error ? cause.message : 'Could not save this workspace.')
    } finally { setWorkspaceSaving(false) }
  }
  async function deleteWorkspace() {
    if (!deleteTarget) return
    try {
      await ravenApi.deleteWorkspace(deleteTarget.id)
      setWorkspaces(current => current.filter(workspace => workspace.id !== deleteTarget.id))
      setActiveWorkspaceId(current => current === deleteTarget.id ? null : current)
      setWorkspaceError('')
      setDeleteTarget(null)
    } catch (cause) { setWorkspaceError(cause instanceof Error ? cause.message : 'Could not delete this workspace.') }
  }
  async function signOut() {
    try { await ravenApi.logout() } catch { /* Clear the local view even if the server session has expired. */ }
    setUser(null); setWorkspaces([]); setActiveWorkspaceId(null); setAppMode(false); setAuthMode(false); setProfileMenuOpen(false)
  }
  async function importLegacyWorkspaces() {
    setLegacyImporting(true); setLegacyImportError('')
    const seen = new Set(workspaces.map(workspace => `${workspace.name.trim().toLowerCase()}\n${workspace.topic.trim().toLowerCase()}`))
    try {
      for (const legacy of legacyWorkspaces) {
        const key = `${legacy.name.trim().toLowerCase()}\n${legacy.topic.trim().toLowerCase()}`
        if (seen.has(key)) continue
        const created = await ravenApi.createWorkspace(legacy.name.trim(), legacy.topic.trim())
        seen.add(key)
        setWorkspaces(current => [created, ...current])
      }
      setLegacyImported(true)
      try { localStorage.setItem('raven-workspaces-imported', 'true') } catch { /* Existing preview data is retained either way. */ }
    } catch (cause) {
      setLegacyImportError(cause instanceof Error ? cause.message : 'Could not import all preview workspaces. Retry to continue.')
      setWorkspaceReload(value => value + 1)
    } finally { setLegacyImporting(false) }
  }

  useEffect(() => {
    if (!user || !appMode) return
    let cancelled = false
    setWorkspacesLoading(true); setWorkspaceError('')
    ravenApi.listWorkspaces().then(items => {
      if (!cancelled) { setWorkspaces(items); setActiveWorkspaceId(current => current && items.some(item => item.id === current) ? current : items[0]?.id ?? null) }
    }).catch(cause => {
      if (!cancelled) {
        setWorkspaceError(cause instanceof Error ? cause.message : 'Could not load workspaces.')
        if (cause instanceof ApiError && cause.status === 401) { setUser(null); setAppMode(false) }
      }
    }).finally(() => { if (!cancelled) setWorkspacesLoading(false) })
    return () => { cancelled = true }
  }, [user, appMode, workspaceReload])

  useEffect(() => {
    if (!user || !appMode) return
    let cancelled = false
    ravenApi.paperSummary().then(value => { if (!cancelled) { setPaperSummary(value); setPaperSummaryError('') } }).catch(cause => { if (!cancelled) setPaperSummaryError(cause instanceof Error ? cause.message : 'Could not load paper counts.') })
    return () => { cancelled = true }
  }, [user, appMode, page])

  if (!authReady) return <div className="boot-screen"><RavenMark className="boot-logo" /><span>Connecting to RAVEN…</span></div>
  if (authMode && !user) return <AuthPage onAuthenticated={authenticatedUser => { setUser(authenticatedUser); setAuthMode(false); openApp('Dashboard') }} onBack={() => setAuthMode(false)} />
  if (!appMode) return <Landing onEnter={() => user ? openApp() : setAuthMode(true)} />

  return <div className="app-shell">
    <aside className={`sidebar ${menuOpen ? 'sidebar-open' : ''}`}>
      <button className="brand" onClick={() => openApp('Dashboard')} aria-label="RAVEN dashboard"><RavenLogo /><span className="brand-tag">RESEARCH</span></button>
      <div className="workspace-wrap"><button className="workspace-select" onClick={() => setWorkspaceMenuOpen(!workspaceMenuOpen)} aria-expanded={workspaceMenuOpen}><span className="workspace-avatar">{(activeWorkspace?.name ?? 'A').slice(0, 1).toUpperCase()}</span><span className="workspace-label"><b>{activeWorkspace?.name ?? 'All workspaces'}</b><small>Saved to your account</small></span><ChevronDown size={15} /></button>{workspaceMenuOpen && <div className="workspace-menu">{workspaces.map(workspace => <button key={workspace.id} onClick={() => { setActiveWorkspaceId(workspace.id); setWorkspaceMenuOpen(false) }}><span className="workspace-menu-avatar">{workspace.name.slice(0, 1).toUpperCase()}</span><span>{workspace.name}</span></button>)}{workspaces.length === 0 && <p>No workspaces yet</p>}<button className="workspace-menu-create" onClick={() => { setWorkspaceMenuOpen(false); setWorkspaceSaveError(''); setWorkspaceDialog(null) }}><Plus size={14} /> Create workspace</button></div>}</div>
      <div className="side-nav">{groups.map(group => <section key={group.label} className="nav-group"><p>{group.label}</p>{group.items.map(item => { const Icon = item.icon; return <button key={item.name} className={`nav-item ${page === item.name ? 'active' : ''}`} onClick={() => { setPage(item.name); setMenuOpen(false) }}><Icon size={17} strokeWidth={1.8} /><span>{item.name}</span>{item.name === 'Code Verification' && <span className="soon-dot" />}</button> })}</section>)}</div>
      <div className="sidebar-bottom"><FreeAllowanceStatus status={user?.free_ai_usage_status ?? 'used'} compact /><div className="profile-wrap"><button className="profile" onClick={() => setProfileMenuOpen(!profileMenuOpen)} aria-expanded={profileMenuOpen}><span className="profile-avatar">{user?.email.slice(0, 1).toUpperCase() ?? 'R'}</span><span><b>{user?.email ?? 'RAVEN user'}</b><small>Signed in</small></span><ChevronDown size={15} /></button>{profileMenuOpen && <div className="profile-menu"><button onClick={() => { setPage('Settings'); setProfileMenuOpen(false) }}><Settings size={14} /> Account settings</button><button onClick={signOut}><LockKeyhole size={14} /> Sign out</button></div>}</div></div>
    </aside>
    {menuOpen && <button className="mobile-scrim" onClick={() => setMenuOpen(false)} aria-label="Close navigation" />}
    <main className="main-area">
      <header className="topbar"><button className="icon-button mobile-menu" onClick={() => setMenuOpen(true)} aria-label="Open menu"><Menu size={19} /></button><div className="breadcrumbs"><span>RAVEN</span><ChevronRight size={14} /><b>{page}</b></div><div className="top-actions">{activeWorkspace && <div className="header-workspace"><FolderKanban size={14} /><span>{activeWorkspace.name}</span></div>}<button className="icon-button theme-toggle" onClick={() => setDark(!dark)} aria-label="Toggle theme">{dark ? <Sun size={17} /> : <Moon size={17} />}</button><span className="profile-avatar top-avatar" aria-label={`Signed in as ${user?.email ?? 'RAVEN user'}`}>{user?.email.slice(0, 1).toUpperCase() ?? 'R'}</span></div></header>
      <div className="page-content">
        {workspaceError && <div className="api-error-banner" role="alert"><span>{workspaceError}</span><button onClick={() => setWorkspaceReload(value => value + 1)}>Retry</button></div>}
        {page === 'Dashboard' ? <Dashboard user={user!} workspaces={workspaces} loading={workspacesLoading} paperCount={paperSummary?.total} analyzedCount={paperSummary?.analyzed} paperCountError={paperSummaryError} legacyCount={!legacyImported && !legacyDismissed ? legacyWorkspaces.length : 0} legacyBusy={legacyImporting} legacyError={legacyImportError} onImportLegacy={importLegacyWorkspaces} onDismissLegacy={() => setLegacyDismissed(true)} onCreate={() => { setWorkspaceSaveError(''); setWorkspaceDialog(null) }} onNavigate={openApp} /> : page === 'Workspaces' ? <WorkspacesPage workspaces={workspaces} loading={workspacesLoading} onCreate={() => { setWorkspaceSaveError(''); setWorkspaceDialog(null) }} onEdit={workspace => { setWorkspaceSaveError(''); setWorkspaceDialog(workspace) }} onDelete={setDeleteTarget} /> : page === 'Research Workflow' ? <ResearchWorkflowPage workspaces={workspaces} workspaceId={activeWorkspaceId} onWorkspaceChange={setActiveWorkspaceId} onNavigate={setPage} /> : page === 'Reports' ? <FinalReportsPage workspaces={workspaces} workspaceId={activeWorkspaceId} onWorkspaceChange={setActiveWorkspaceId} /> : page === 'System Readiness' ? <SystemReadinessPage /> : page === 'Settings' ? <SettingsPage /> : page === 'Research Library' ? <ResearchLibraryPage workspaces={workspaces} activeWorkspaceId={activeWorkspaceId} onWorkspaceChange={setActiveWorkspaceId} onPapersChanged={() => ravenApi.paperSummary().then(setPaperSummary).catch(() => undefined)} /> : page === 'Semantic Search' ? <SemanticSearchPage workspaces={workspaces} workspaceId={activeWorkspaceId} onWorkspaceChange={setActiveWorkspaceId} /> : page === 'Literature Analysis' ? <LiteratureSynthesisPage workspaces={workspaces} workspaceId={activeWorkspaceId} onWorkspaceChange={setActiveWorkspaceId} /> : page === 'Research Gap Miner' ? <ResearchGapMinerPage workspaces={workspaces} workspaceId={activeWorkspaceId} onWorkspaceChange={setActiveWorkspaceId} /> : page === 'Contradiction Detection' ? <ContradictionDetectionPage workspaces={workspaces} workspaceId={activeWorkspaceId} onWorkspaceChange={setActiveWorkspaceId} /> : page === 'Research Idea Generator' ? <ResearchIdeaGeneratorPage workspaces={workspaces} workspaceId={activeWorkspaceId} onWorkspaceChange={setActiveWorkspaceId} /> : page === 'Code Synthesis' ? <CodeSynthesisPage workspaces={workspaces} workspaceId={activeWorkspaceId} onWorkspaceChange={setActiveWorkspaceId} /> : page === 'Code Verification' ? <CodeVerificationPage workspaces={workspaces} workspaceId={activeWorkspaceId} onWorkspaceChange={setActiveWorkspaceId} /> : <ModulePage page={page} query="" />}
      </div>
    </main>
    {workspaceDialog !== undefined && <WorkspaceDialog workspace={workspaceDialog} busy={workspaceSaving} error={workspaceSaveError} onClose={() => setWorkspaceDialog(undefined)} onSave={saveWorkspace} />}
    {deleteTarget && <div className="modal-backdrop" role="presentation"><section className="modal" role="dialog" aria-modal="true" aria-labelledby="delete-title"><div className="modal-heading"><div><span className="eyebrow">DELETE WORKSPACE</span><h2 id="delete-title">Delete “{deleteTarget.name}”?</h2></div><button className="icon-button" onClick={() => setDeleteTarget(null)} aria-label="Close"><X size={18} /></button></div><p className="modal-copy">This permanently removes this workspace. This action cannot be undone.</p>{workspaceError && <p className="form-error" role="alert">{workspaceError}</p>}<div className="modal-actions"><button className="button secondary" onClick={() => setDeleteTarget(null)}>Cancel</button><button className="button danger" onClick={deleteWorkspace}>Delete workspace</button></div></section></div>}
  </div>
}

function Landing({ onEnter }: { onEnter: () => void }) {
  return <div className="landing"><nav className="landing-nav"><button className="brand landing-brand" onClick={onEnter}><RavenLogo /></button><div className="landing-links"><a href="#workflow">Workflow</a><a href="#features">Capabilities</a><a href="#about">About</a></div><button className="button nav-cta" onClick={onEnter}>Open workspace <ArrowRight size={15} /></button></nav>
    <section className="hero"><div className="hero-copy"><div className="pill"><span className="pill-dot" /> RESEARCH, CONNECTED</div><h1>Accelerate scientific discovery <em>with AI.</em></h1><p>Transform research papers into structured insights, discover potential research gaps, explore conflicting findings, and turn research ideas into implementations.</p><div className="hero-actions"><button className="button primary hero-primary" onClick={onEnter}>Explore RAVEN <ArrowRight size={16} /></button><a className="text-link" href="#workflow">See how it works <ChevronRight size={15} /></a></div><div className="hero-proof"><div className="proof-icon"><ShieldCheck size={15} /></div><span>Evidence-led research workflows</span><span className="proof-sep">·</span><span>Built for careful discovery</span></div></div>
      <div className="hero-visual"><div className="visual-glow" /><div className="orbit orbit-one" /><div className="orbit orbit-two" /><div className="orbit-core"><RavenMark className="hero-raven-mark" /></div><div className="float-card paper-float"><span className="mini-icon purple"><FileText size={15} /></span><div><b>Research paper</b><small>Structured insights</small></div><span className="mini-check">✓</span></div><div className="float-card gap-float"><span className="mini-icon lavender"><Lightbulb size={15} /></span><div><b>Potential gap</b><small>Evidence to explore</small></div><ArrowUpRight size={15} /></div><div className="float-card idea-float"><span className="mini-icon violet"><Sparkles size={15} /></span><div><b>Research direction</b><small>Grounded in literature</small></div></div><span className="visual-caption">FROM PAPERS TO DISCOVERY</span></div>
    </section>
    <div className="trust-strip"><span>ONE CONNECTED WORKFLOW</span><i /><span>READ</span><ArrowRight size={13} /><span>SYNTHESIZE</span><ArrowRight size={13} /><span>DISCOVER</span><ArrowRight size={13} /><span>IMPLEMENT</span></div>
    <section className="workflow-section" id="workflow"><div className="section-intro"><span className="eyebrow">A CLEARER PATH THROUGH THE LITERATURE</span><h2>Research is connected.<br /><em>Your tools should be too.</em></h2><p>Move from reading to a testable idea without losing sight of the evidence along the way.</p></div><div className="workflow-grid">{[{n:'01', icon:BookOpen, title:'Build your library', copy:'Organize papers around the questions and projects that matter.'},{n:'02', icon:Layers3, title:'See the connections', copy:'Synthesize methods, findings, and limitations across studies.'},{n:'03', icon:Lightbulb, title:'Find what’s next', copy:'Explore possible gaps and turn evidence into research directions.'},{n:'04', icon:Zap, title:'Move toward action', copy:'Plan an implementation and keep verification results transparent.'}].map(item => { const Icon = item.icon; return <article className="workflow-card" key={item.n}><div className="workflow-card-top"><span>{item.n}</span><Icon size={19} /></div><h3>{item.title}</h3><p>{item.copy}</p></article> })}</div></section>
    <section className="features-section" id="features"><div className="feature-copy"><span className="eyebrow">DESIGNED FOR RIGOR</span><h2>Every insight has a trail back to its source.</h2><p>RAVEN is designed to keep research grounded: connect claims with papers, review potential conflicts in context, and distinguish generated suggestions from verified results.</p><button className="text-link" onClick={onEnter}>Explore the workspace <ArrowRight size={15} /></button></div><div className="evidence-card"><div className="evidence-head"><span className="evidence-status"><span /> EVIDENCE THREAD</span><span className="evidence-dots">•••</span></div><h3>Effects of urban green space on heat exposure</h3><div className="evidence-row"><span className="evidence-line" /><div><small>FINDING · PAPER 01</small><p>Tree canopy associated with lower surface temperatures</p></div></div><div className="evidence-row"><span className="evidence-line line-amber" /><div><small>CONTEXT · PAPER 02</small><p>Effects vary with neighborhood density and season</p></div></div><div className="evidence-footer"><ShieldCheck size={14} /> Example evidence view <span>Illustrative</span></div></div></section>
    <section className="landing-cta" id="about"><div className="cta-icon"><RavenMark /></div><h2>Make room for the next question.</h2><p>Start with a workspace for the research you’re doing now.</p><button className="button primary" onClick={onEnter}>Open RAVEN <ArrowRight size={15} /></button></section>
    <footer className="landing-footer"><button className="brand landing-brand" onClick={onEnter}><RavenLogo /></button><span>From Research Papers to Research Discovery.</span><span>Research companion · Preview</span></footer>
  </div>
}

function Dashboard({ user, workspaces, loading, paperCount, analyzedCount, paperCountError, legacyCount, legacyBusy, legacyError, onImportLegacy, onDismissLegacy, onCreate, onNavigate }: { user: User; workspaces: Workspace[]; loading: boolean; paperCount?: number; analyzedCount?: number; paperCountError: string; legacyCount: number; legacyBusy: boolean; legacyError: string; onImportLegacy: () => void; onDismissLegacy: () => void; onCreate: () => void; onNavigate: (page: Page) => void }) {
  const firstName = user.email.split('@')[0] || 'researcher'
  const today = new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }).format(new Date()).toUpperCase()
  return <><div className="welcome-row"><div><div className="eyebrow date-label">{today} <span className="date-dot" /> YOUR RESEARCH OVERVIEW</div><h1>Welcome, {firstName} <span className="wave">✳</span></h1><p className="welcome-sub">A thoughtful space for your next discovery.</p></div><button className="button primary" onClick={onCreate}><Plus size={16} /> New workspace</button></div>
    {legacyCount > 0 && <div className="legacy-import-banner"><div><b>{legacyCount} browser-only workspace{legacyCount === 1 ? '' : 's'} from the previous preview</b><p>Import them into this account? Existing preview data stays in this browser.</p>{legacyError && <p className="form-error" role="alert">{legacyError}</p>}</div><div><button className="subtle-button" onClick={onDismissLegacy} disabled={legacyBusy}>Not now</button><button className="button secondary" onClick={onImportLegacy} disabled={legacyBusy}>{legacyBusy ? 'Importing…' : 'Import workspaces'}</button></div></div>}
    <FreeAllowanceStatus status={user.free_ai_usage_status} />
    <div className="stat-grid"><Stat icon={FolderKanban} label="Workspaces" value={loading ? '…' : String(workspaces.length)} note={loading ? 'Loading your account data' : 'Saved to your account'} tone="purple" /><Stat icon={BookOpen} label="Papers" value={paperCount === undefined ? '…' : String(paperCount)} note={paperCountError || 'PDFs in your account'} tone="blue" /><Stat icon={FlaskConical} label="Analyses" value={analyzedCount === undefined ? '…' : String(analyzedCount)} note="Completed individual analyses" tone="green" /><Stat icon={Lightbulb} label="Research directions" value="—" note="Requires multi-paper synthesis" tone="amber" /></div>
    <div className="dashboard-grid"><section className="content-card workspace-card"><div className="card-heading"><div><span className="eyebrow">YOUR PROJECTS</span><h2>Recent workspaces</h2></div><button className="subtle-button" onClick={() => onNavigate('Workspaces')}>View all <ArrowRight size={14} /></button></div>{loading ? <div className="list-loading">Loading your workspaces…</div> : workspaces.length ? <div className="workspace-list">{workspaces.slice(0, 3).map(workspace => <button className="workspace-row" key={workspace.id} onClick={() => onNavigate('Workspaces')}><span className="workspace-color"><FolderKanban size={17} /></span><span className="workspace-info"><b>{workspace.name}</b><small>{workspace.topic || 'No topic added'}</small></span><span className="workspace-status">{new Date(workspace.updated_at).toLocaleDateString()}</span><ChevronRight size={16} /></button>)}</div> : <div className="empty-workspaces"><div className="empty-icon"><FolderKanban size={22} /></div><h3>Your research starts with a question.</h3><p>Create a workspace to organize papers, notes, and future analysis around a topic.</p><button className="button secondary" onClick={onCreate}><Plus size={15} /> Create your first workspace</button></div>}</section>
      <section className="content-card activity-card"><div className="card-heading"><div><span className="eyebrow">RESEARCH JOURNAL</span><h2>Recent activity</h2></div><button className="icon-button" aria-label="Activity"><Activity size={17} /></button></div><div className="activity-empty"><div className="activity-orbit"><Activity size={18} /></div><b>Your research story starts here</b><p>Workspace changes and research milestones will show up here.</p><span>NO ACTIVITY YET</span></div></section></div>
    <section className="quick-section"><div className="quick-heading"><div><span className="eyebrow">PICK UP WHERE YOU LEFT OFF</span><h2>Quick actions</h2></div></div><div className="quick-grid"><Quick icon={Plus} title="Create a workspace" copy="Set up a home for a research topic" onClick={onCreate} /><Quick icon={Upload} title="Add research papers" copy="Organize source material in a library" onClick={() => onNavigate('Research Library')} /><Quick icon={Search} title="Search literature" copy="Explore your research collection" onClick={() => onNavigate('Semantic Search')} /><Quick icon={Layers3} title="Analyze literature" copy="Compare evidence across papers" onClick={() => onNavigate('Literature Analysis')} /></div></section>
  </>
}

function FreeAllowanceStatus({ status, compact = false }: { status: User['free_ai_usage_status']; compact?: boolean }) {
  const available = status === 'available'
  const inProgress = status === 'in_progress'
  return <section className={`free-allowance ${compact ? 'free-allowance-compact' : ''} ${available ? 'available' : 'used'}`} aria-live="polite">
    <span className="free-allowance-icon"><Sparkles size={compact ? 15 : 18} /></span>
    <span className="free-allowance-copy"><b>{available ? '1 free AI analysis available' : inProgress ? 'Your free AI run is in progress' : 'Free AI allowance used'}</b>
      {!compact && <small>{available ? 'One successful AI-generated workflow is included across your account.' : inProgress ? 'Your allowance is reserved while this generation completes.' : 'You can still open saved results and use search.'}</small>}
    </span>
    {!compact && <span className="free-allowance-badge">{available ? '1 RUN' : inProgress ? 'RUNNING' : 'USED'}</span>}
  </section>
}

function Stat({ icon: Icon, label, value, note, tone }: { icon: typeof Activity; label: string; value: string; note: string; tone: string }) { return <div className="stat-card"><div className={`stat-icon ${tone}`}><Icon size={17} /></div><span>{label}</span><strong>{value}</strong><small>{note}</small></div> }
function Quick({ icon: Icon, title, copy, onClick }: { icon: typeof Activity; title: string; copy: string; onClick: () => void }) { return <button className="quick-card" onClick={onClick}><span className="quick-icon"><Icon size={17} /></span><span><b>{title}</b><small>{copy}</small></span><ArrowUpRight size={15} className="quick-arrow" /></button> }

function WorkspaceDialog({ workspace, busy, error, onClose, onSave }: { workspace: Workspace | null; busy: boolean; error: string; onClose: () => void; onSave: (name: string, topic: string) => Promise<void> }) {
  const [name, setName] = useState(workspace?.name ?? '')
  const [topic, setTopic] = useState(workspace?.topic ?? '')
  const [validationError, setValidationError] = useState('')
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) { setValidationError('Enter a workspace name.'); return }
    setValidationError('')
    await onSave(name.trim(), topic.trim())
  }
  return <div className="modal-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget && !busy) onClose() }}><form className="modal" role="dialog" aria-modal="true" aria-labelledby="workspace-dialog-title" onSubmit={submit}><div className="modal-heading"><div><span className="eyebrow">{workspace ? 'EDIT PROJECT' : 'NEW PROJECT'}</span><h2 id="workspace-dialog-title">{workspace ? 'Edit workspace' : 'Create a workspace'}</h2></div><button type="button" className="icon-button" onClick={onClose} aria-label="Close" disabled={busy}><X size={18} /></button></div><p className="modal-copy">Keep research papers and questions organized around a topic.</p><label className="field-label">Workspace name<input autoFocus minLength={1} maxLength={120} value={name} onChange={event => setName(event.target.value)} placeholder="e.g. Climate adaptation models" required /></label><label className="field-label">Research topic <span className="optional">Optional</span><textarea maxLength={500} value={topic} onChange={event => setTopic(event.target.value)} placeholder="What are you investigating?" rows={3} /></label>{(validationError || error) && <p className="form-error" role="alert">{validationError || error}</p>}<div className="modal-actions"><button type="button" className="button secondary" onClick={onClose} disabled={busy}>Cancel</button><button className="button primary" type="submit" disabled={busy}><Plus size={16} /> {busy ? 'Saving…' : workspace ? 'Save changes' : 'Create workspace'}</button></div><p className="local-note"><LockKeyhole size={13} /> Workspace changes are saved to your RAVEN account.</p></form></div>
}

function WorkspacesPage({ workspaces, loading, onCreate, onEdit, onDelete }: { workspaces: Workspace[]; loading: boolean; onCreate: () => void; onEdit: (workspace: Workspace) => void; onDelete: (workspace: Workspace) => void }) {
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">YOUR RESEARCH PROJECTS</span><h1>Workspaces</h1><p>Research projects and the questions driving them.</p></div><button className="button primary" onClick={onCreate}><Plus size={16} /> New workspace</button></div>{loading ? <div className="content-card list-loading">Loading your workspaces…</div> : workspaces.length ? <div className="module-workspace-grid">{workspaces.map(workspace => <article className="content-card module-workspace" key={workspace.id}><span className="workspace-color"><FolderKanban size={18} /></span><h3>{workspace.name}</h3><p>{workspace.topic || 'No research topic added yet.'}</p><div className="module-card-foot"><span><CalendarDays size={13} /> Updated {new Date(workspace.updated_at).toLocaleDateString()}</span><span className="workspace-card-actions"><button className="icon-button" onClick={() => onEdit(workspace)} aria-label={`Edit ${workspace.name}`}><Pencil size={14} /></button><button className="icon-button delete-icon" onClick={() => onDelete(workspace)} aria-label={`Delete ${workspace.name}`}><Trash2 size={14} /></button></span></div></article>)}</div> : <div className="module-empty content-card"><div className="module-empty-icon"><FolderKanban size={22} /></div><h2>Create a home for your research</h2><p>Group papers and research questions into focused projects.</p><button className="button primary" onClick={onCreate}><Plus size={16} /> Create workspace</button></div>}</div>
}

function ResearchLibraryPage({ workspaces, activeWorkspaceId, onWorkspaceChange, onPapersChanged }: { workspaces: Workspace[]; activeWorkspaceId: string | null; onWorkspaceChange: (id: string) => void; onPapersChanged: () => void }) {
  const [papers, setPapers] = useState<Paper[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [uploadState, setUploadState] = useState<Record<string, { progress: number; error?: string }>>({})
  const [selected, setSelected] = useState<PaperDetail | null>(null)
  const [detailBusy, setDetailBusy] = useState(false)
  const [busyDelete, setBusyDelete] = useState<string | null>(null)
  const [filter, setFilter] = useState('')
  const [analysis, setAnalysis] = useState<PaperAnalysis | null>(null)
  const [analysisBusy, setAnalysisBusy] = useState(false)
  const [analysisError, setAnalysisError] = useState('')

  useEffect(() => {
    if (!activeWorkspaceId) { setPapers([]); return }
    let cancelled = false
    setLoading(true); setError('')
    ravenApi.workspacePapers(activeWorkspaceId).then(items => { if (!cancelled) setPapers(items) }).catch(cause => { if (!cancelled) setError(cause instanceof Error ? cause.message : 'Could not load papers.') }).finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [activeWorkspaceId])

  async function addFiles(files: FileList | null) {
    if (!files || !activeWorkspaceId) return
    for (const file of Array.from(files)) {
      setUploadState(current => ({ ...current, [file.name]: { progress: 0 } }))
      try {
        const saved = await ravenApi.uploadPaper(activeWorkspaceId, file, progress => setUploadState(current => ({ ...current, [file.name]: { progress } })))
        setPapers(current => [saved, ...current])
        setUploadState(current => ({ ...current, [file.name]: { progress: 100 } }))
        onPapersChanged()
      } catch (cause) {
        setUploadState(current => ({ ...current, [file.name]: { progress: 0, error: cause instanceof Error ? cause.message : 'Upload failed.' } }))
      }
    }
  }

  async function openPaper(paper: Paper) {
    if (!activeWorkspaceId) return
    setDetailBusy(true); setError('')
    try { setSelected(await ravenApi.paperDetails(activeWorkspaceId, paper.id)) } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load paper details.') } finally { setDetailBusy(false) }
  }

  async function removePaper(paper: Paper) {
    if (!activeWorkspaceId || !window.confirm(`Delete “${paper.filename}” from this workspace?`)) return
    setBusyDelete(paper.id); setError('')
    try { await ravenApi.deletePaper(activeWorkspaceId, paper.id); setPapers(items => items.filter(item => item.id !== paper.id)); if (selected?.id === paper.id) setSelected(null); onPapersChanged() } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not delete paper.') } finally { setBusyDelete(null) }
  }

  async function runAnalysis(paper: Paper, rerun = false) {
    if (!activeWorkspaceId) return
    setAnalysis({ id: paper.id, workspace_id: activeWorkspaceId, paper_id: paper.id, paper_title: paper.title || paper.filename, status: 'running', sections: null, provider: null, model: null, error: null, created_at: null, updated_at: null })
    setAnalysisError(''); setAnalysisBusy(true)
    try {
      const result = await ravenApi.analyzePaper(activeWorkspaceId, paper.id, rerun)
      setAnalysis(result)
      setPapers(await ravenApi.workspacePapers(activeWorkspaceId).catch(() => papers))
      onPapersChanged()
    } catch (cause) {
      setAnalysisError(cause instanceof Error ? cause.message : 'Analysis failed. Retry the analysis.')
      try { setAnalysis(await ravenApi.paperAnalysisStatus(activeWorkspaceId, paper.id)) } catch { /* Keep the actionable analysis error visible. */ }
    } finally { setAnalysisBusy(false) }
  }

  async function refreshAnalysisStatus() {
    if (!activeWorkspaceId || !analysis) return
    try { setAnalysis(await ravenApi.paperAnalysisStatus(activeWorkspaceId, analysis.paper_id)); setAnalysisError('') } catch (cause) { setAnalysisError(cause instanceof Error ? cause.message : 'Could not refresh analysis status.') }
  }

  const visible = papers.filter(paper => `${paper.filename} ${paper.title} ${paper.authors.join(' ')}`.toLowerCase().includes(filter.toLowerCase()))
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">SOURCE MATERIAL</span><h1>Research Library</h1><p>Store private PDFs in a workspace and inspect their extracted text.</p></div></div>
    {!workspaces.length ? <div className="module-empty content-card"><div className="module-empty-icon"><FolderKanban size={22} /></div><h2>Create a workspace first</h2><p>Each paper belongs to a workspace, so your library stays organized with its research topic.</p></div> : <>
      <div className="library-toolbar content-card"><label className="field-label">Workspace<select value={activeWorkspaceId ?? ''} onChange={event => onWorkspaceChange(event.target.value)}>{workspaces.map(workspace => <option key={workspace.id} value={workspace.id}>{workspace.name}</option>)}</select></label><label className="field-label library-file">Add PDF files<input type="file" accept="application/pdf,.pdf" multiple onChange={event => { void addFiles(event.target.files); event.currentTarget.value = '' }} /><small>PDF only · Maximum 20 MB per file · Files are private to your account.</small></label></div>
      {Object.entries(uploadState).filter(([, state]) => state.error || state.progress < 100).map(([name, state]) => <div key={name} className={`upload-status content-card ${state.error ? 'upload-failed' : ''}`}><span>{name}</span>{state.error ? <span role="alert">{state.error}</span> : <><progress max="100" value={state.progress} /><span>{state.progress < 100 ? `Uploading ${state.progress}%` : 'Uploaded'}</span></>}</div>)}
      {error && <div className="api-error-banner" role="alert">{error}<button onClick={() => activeWorkspaceId && ravenApi.workspacePapers(activeWorkspaceId).then(setPapers).catch(() => setError('Could not reload papers.'))}>Retry</button></div>}
      <label className="module-search library-search"><Search size={17} /><input value={filter} onChange={event => setFilter(event.target.value)} placeholder="Filter by title, filename, or author" /></label>
      {loading ? <div className="content-card list-loading">Loading papers…</div> : visible.length ? <div className="library-list">{visible.map(paper => <article className="content-card paper-card" key={paper.id}><div className="paper-icon"><FileText size={18} /></div><div className="paper-main"><button className="paper-title" onClick={() => void openPaper(paper)}>{paper.title || paper.filename}</button><p>{paper.authors.length ? paper.authors.join(', ') : paper.filename}{paper.page_count ? ` · ${paper.page_count} pages` : ''} · {(paper.file_size / (1024 * 1024)).toFixed(2)} MB</p><small className="paper-preview">{paper.text_preview || paper.extraction_message || 'No embedded text extracted.'}</small></div><div className="paper-badges"><span className={`extraction-badge ${paper.extraction_status}`}>Text: {paper.extraction_status.replace('_', ' ')}</span><span className={`analysis-badge ${paper.analysis_status}`}>Analysis: {paper.analysis_status.replace('_', ' ')}</span></div><div className="paper-actions"><button className="icon-button analyze-icon" onClick={() => void runAnalysis(paper)} disabled={paper.extraction_status !== 'processed'} aria-label={`Analyze ${paper.filename}`} title={paper.extraction_status === 'processed' ? 'Analyze or view analysis' : 'Text extraction is required for analysis'}><FlaskConical size={15} /></button><a className="icon-button" href={`/api/v1/workspaces/${encodeURIComponent(paper.workspace_id)}/papers/${encodeURIComponent(paper.id)}/download`} aria-label={`Download ${paper.filename}`} title="Download PDF"><ArrowUpRight size={15} /></a><button className="icon-button delete-icon" onClick={() => void removePaper(paper)} disabled={busyDelete === paper.id} aria-label={`Delete ${paper.filename}`}><Trash2 size={14} /></button></div></article>)}</div> : <div className="module-empty content-card"><div className="module-empty-icon"><BookOpen size={22} /></div><h2>{papers.length ? 'No matching papers' : 'Your library is ready'}</h2><p>{papers.length ? 'Try another title, filename, or author.' : 'Upload a PDF to add source material. RAVEN will validate it and report whether embedded text could be extracted.'}</p></div>}
    </>}
    {detailBusy && <div className="modal-backdrop"><div className="modal">Loading paper details…</div></div>}
    {selected && <div className="modal-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) setSelected(null) }}><section className="modal paper-detail" role="dialog" aria-modal="true" aria-labelledby="paper-detail-title"><div className="modal-heading"><div><span className="eyebrow">{selected.extraction_status.replace('_', ' ').toUpperCase()}</span><h2 id="paper-detail-title">{selected.title || selected.filename}</h2></div><button className="icon-button" onClick={() => setSelected(null)} aria-label="Close"><X size={18} /></button></div><p className="modal-copy">{selected.authors.join(', ') || selected.filename}{selected.doi ? ` · DOI ${selected.doi}` : ''}{selected.page_count ? ` · ${selected.page_count} pages` : ''}</p>{selected.extraction_message && <p className="extraction-message">{selected.extraction_message}</p>}<pre className="extracted-text">{selected.extracted_text || 'No embedded text is available for this PDF.'}</pre><div className="modal-actions"><button className="button secondary" onClick={() => setSelected(null)}>Close</button></div></section></div>}
    {analysis && <AnalysisDialog analysis={analysis} busy={analysisBusy} error={analysisError} onRefresh={() => void refreshAnalysisStatus()} onClose={() => { if (!analysisBusy) { setAnalysis(null); setAnalysisError('') } }} onRetry={() => { const paper = papers.find(item => item.id === analysis.paper_id); if (paper) void runAnalysis(paper, true) }} />}
  </div>
}

const analysisLabels: Record<keyof AnalysisSections, string> = {
  paper_title: 'Paper Title', abstract_summary: 'Abstract / Executive Summary', research_objective: 'Research Objective', research_problem: 'Research Problem', research_questions: 'Research Questions', research_methodology: 'Research Methodology', methods_techniques: 'Methods and Techniques Used', dataset_data_sources: 'Dataset / Data Sources', key_findings: 'Key Findings', results: 'Results', contributions: 'Contributions of the Paper', limitations: 'Limitations Mentioned by the Authors', future_work: 'Future Work Mentioned by the Authors', technologies_models_tools: 'Technologies, Models or Tools Used', keywords: 'Keywords',
}

function AnalysisDialog({ analysis, busy, error, onClose, onRetry, onRefresh }: { analysis: PaperAnalysis; busy: boolean; error: string; onClose: () => void; onRetry: () => void; onRefresh: () => void }) {
  return <div className="modal-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget && !busy) onClose() }}><section className="modal analysis-dialog" role="dialog" aria-modal="true" aria-labelledby="analysis-title"><div className="modal-heading"><div><span className="eyebrow">INDIVIDUAL PAPER ANALYSIS · {analysis.status.replace('_', ' ').toUpperCase()}</span><h2 id="analysis-title">{analysis.paper_title}</h2></div><button className="icon-button" onClick={onClose} aria-label="Close" disabled={busy}><X size={18} /></button></div>
    {busy && <div className="analysis-progress" role="status"><span className="analysis-spinner" />Analyzing extracted paper text and checking source evidence. Larger papers may take longer.</div>}
    {!busy && analysis.status === 'running' && <div className="analysis-progress" role="status"><span className="analysis-spinner" />An analysis is running for this paper in another request. <button className="subtle-button" onClick={onRefresh}>Refresh status</button></div>}
    {error && <div className="analysis-error" role="alert"><b>Analysis could not be completed</b><p>{error}</p><button className="button secondary" onClick={onRetry} disabled={busy}>Retry analysis</button></div>}
    {!busy && analysis.status === 'not_started' && <div className="analysis-empty"><h3>Analysis is not available yet</h3><p>Run analysis using the configured AI provider. Only extracted text from this paper will be sent for analysis.</p></div>}
    {analysis.status === 'failed' && !error && <div className="analysis-error"><b>The last analysis failed</b><p>{analysis.error || 'Retry the analysis.'}</p><button className="button secondary" onClick={onRetry}>Retry analysis</button></div>}
    {!busy && analysis.status === 'completed' && analysis.sections && <><div className="analysis-meta">Provider: {analysis.provider || 'configured provider'} · Model: {analysis.model || 'configured model'}{analysis.updated_at ? ` · Updated ${new Date(analysis.updated_at).toLocaleString()}` : ''}<button className="button secondary" onClick={onRetry}>Re-analyze paper</button></div><div className="analysis-sections">{(Object.keys(analysisLabels) as (keyof AnalysisSections)[]).map(key => { const section = analysis.sections![key]; return <article className="analysis-section" key={key}><h3>{analysisLabels[key]}</h3><p>{section.content}</p>{section.evidence.length > 0 && <div className="analysis-evidence"><b>Source evidence</b>{section.evidence.map((quote, index) => <blockquote key={index}>{quote}</blockquote>)}</div>}</article> })}</div></>}
    <div className="modal-actions"><button className="button secondary" onClick={onClose} disabled={busy}>Close</button></div>
  </section></div>
}

const synthesisLabels: Record<keyof NonNullable<SynthesisRecord['sections']>, string> = {
  overall_research_theme: 'Overall Research Theme', common_research_objectives: 'Common Research Objectives',
  research_problems_addressed: 'Research Problems Addressed', methodologies_across_papers: 'Methodologies Across Papers',
  techniques_and_models: 'Techniques and Models Used', datasets_and_sources: 'Datasets and Data Sources',
  common_findings: 'Common Findings', differences_in_results: 'Differences in Results', research_trends: 'Research Trends',
  limitations_across_studies: 'Limitations Across Studies', future_research_directions: 'Future Research Directions Mentioned', comparative_summary: 'Comparative Summary',
}

function SemanticSearchPage({ workspaces, workspaceId, onWorkspaceChange }: { workspaces: Workspace[]; workspaceId: string | null; onWorkspaceChange: (id: string) => void }) {
  const [query, setQuery] = useState('')
  const [result, setResult] = useState<SemanticSearchResponse | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [paper, setPaper] = useState<PaperDetail | null>(null)
  const [paperBusy, setPaperBusy] = useState(false)
  async function search(event: FormEvent) {
    event.preventDefault(); if (!workspaceId || !query.trim()) return
    setBusy(true); setError('')
    try { setResult(await ravenApi.semanticSearch(workspaceId, query.trim())) } catch (cause) { setResult(null); setError(cause instanceof Error ? cause.message : 'Search failed. Retry.') } finally { setBusy(false) }
  }
  async function openPaper(paperId: string) {
    if (!workspaceId) return
    setPaperBusy(true); setError('')
    try { setPaper(await ravenApi.paperDetails(workspaceId, paperId)) } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load the source paper.') } finally { setPaperBusy(false) }
  }
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">WORKSPACE EVIDENCE</span><h1>Semantic Search</h1><p>Find relevant passages across extracted papers in your selected workspace.</p></div></div>
    {!workspaces.length ? <div className="module-empty content-card"><h2>Create a workspace first</h2><p>Upload papers to a workspace to search their source text.</p></div> : <>
      <form className="content-card synthesis-toolbar" onSubmit={event => void search(event)}><label className="field-label">Workspace<select value={workspaceId ?? ''} onChange={event => { onWorkspaceChange(event.target.value); setResult(null) }}>{workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><label className="field-label search-query-label">Research question<input value={query} onChange={event => setQuery(event.target.value)} maxLength={600} minLength={3} required placeholder="e.g. Which studies evaluate model explainability?" /></label><button className="button primary" disabled={busy || !workspaceId}>{busy ? 'Searching…' : 'Search'}</button>{result && <button className="button secondary" type="button" onClick={() => { setQuery(''); setResult(null); setError('') }}>Clear</button>}</form>
      {error && <div className="api-error-banner" role="alert">{error}</div>}
      {busy && <div className="content-card list-loading" role="status">Indexing available paper text and ranking evidence…</div>}
      {!busy && result && <><p className="module-note">{result.indexed_segments} searchable passages · ranked by cosine similarity</p>{result.results.length ? <div className="search-results">{result.results.map(hit => <article className="content-card evidence-result" key={hit.segment_id}><div className="evidence-result-head"><div><span className="eyebrow">SOURCE PASSAGE</span><button className="paper-title" onClick={() => void openPaper(hit.paper_id)}>{hit.paper_title || hit.filename}</button></div><span className="relevance-score">Similarity {hit.similarity.toFixed(2)}</span></div><blockquote>{hit.excerpt}</blockquote><div className="citation-meta">{hit.page_number !== null ? `Page ${hit.page_number}` : 'Page unavailable'}{hit.section ? ` · ${hit.section}` : ''} · {hit.source_type === 'analysis' ? 'Analysis evidence' : 'Extracted paper text'}</div><button className="subtle-button" onClick={() => void openPaper(hit.paper_id)}>Open paper details <ArrowUpRight size={14} /></button></article>)}</div> : <div className="module-empty content-card"><h2>No matching passages</h2><p>No searchable evidence matched this query. Papers without extracted text are excluded.</p></div>}</>}
      {!busy && !result && !error && <div className="module-empty content-card"><h2>Search your literature</h2><p>Results are built from extracted text and verified analysis evidence. Papers are indexed on first search.</p></div>}
    </>}
    {paperBusy && <div className="modal-backdrop"><div className="modal">Loading paper…</div></div>}{paper && <PaperSourceDialog paper={paper} onClose={() => setPaper(null)} />}
  </div>
}

const MAX_SYNTHESIS_PAPERS = 20

function LiteratureSynthesisPage({ workspaces, workspaceId, onWorkspaceChange }: { workspaces: Workspace[]; workspaceId: string | null; onWorkspaceChange: (id: string) => void }) {
  const [papers, setPapers] = useState<Paper[]>([])
  const [selected, setSelected] = useState<string[]>([])
  const [history, setHistory] = useState<SynthesisRecord[]>([])
  const [current, setCurrent] = useState<SynthesisRecord | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [paper, setPaper] = useState<PaperDetail | null>(null)
  useEffect(() => {
    let cancelled = false
    setPapers([]); setHistory([]); setCurrent(null); setSelected([]); setError('')
    if (!workspaceId) return
    Promise.all([ravenApi.workspacePapers(workspaceId), ravenApi.listSyntheses(workspaceId)]).then(([items, saved]) => {
      if (cancelled) return
      const eligible = items.filter(item => item.extraction_status === 'processed' && item.extracted_text_length > 0)
      setPapers(eligible); setSelected(eligible.slice(0, MAX_SYNTHESIS_PAPERS).map(item => item.id)); setHistory(saved); if (saved[0]?.status === 'completed') setCurrent(saved[0])
    }).catch(cause => { if (!cancelled) setError(cause instanceof Error ? cause.message : 'Could not load workspace literature.') })
    return () => { cancelled = true }
  }, [workspaceId])
  async function generate(rerun = false) {
    if (!workspaceId || !selected.length) return
    setBusy(true); setError('')
    try {
      const saved = await ravenApi.createSynthesis(workspaceId, selected, rerun)
      setCurrent(saved); setHistory(previous => [saved, ...previous.filter(item => item.id !== saved.id)])
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Synthesis failed. Retry.') } finally { setBusy(false) }
  }
  async function openHistory(id: string) {
    if (!workspaceId) return
    setError('')
    try { setCurrent(await ravenApi.getSynthesis(workspaceId, id)) } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not retrieve saved synthesis.') }
  }
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">CROSS-PAPER ANALYSIS</span><h1>Literature Synthesis</h1><p>Compare themes and evidence across the selected papers in one workspace.</p></div></div>
    {!workspaces.length ? <div className="module-empty content-card"><h2>Create a workspace first</h2><p>Add papers to build an evidence-grounded synthesis.</p></div> : <>
      <section className="content-card synthesis-toolbar"><label className="field-label">Workspace<select value={workspaceId ?? ''} onChange={event => onWorkspaceChange(event.target.value)}>{workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><div className="synthesis-actions"><button className="button primary" onClick={() => void generate(false)} disabled={busy || selected.length === 0}>{busy ? 'Synthesizing…' : 'Generate synthesis'}</button>{current?.status === 'completed' && <button className="button secondary" onClick={() => void generate(true)} disabled={busy}>Regenerate</button>}</div></section>
      {papers.length > 0 && <section className="content-card paper-selection"><div className="card-heading"><div><span className="eyebrow">SOURCES</span><h2>Select papers ({selected.length}/{papers.length}; max {MAX_SYNTHESIS_PAPERS})</h2></div><div><button className="subtle-button" onClick={() => setSelected(papers.slice(0, MAX_SYNTHESIS_PAPERS).map(item => item.id))}>{papers.length > MAX_SYNTHESIS_PAPERS ? `Select first ${MAX_SYNTHESIS_PAPERS}` : 'Select all'}</button><button className="subtle-button" onClick={() => setSelected([])}>Clear</button></div></div><div className="selection-list">{papers.map(item => <label key={item.id} className="selection-item"><input type="checkbox" checked={selected.includes(item.id)} disabled={!selected.includes(item.id) && selected.length >= MAX_SYNTHESIS_PAPERS} onChange={event => setSelected(ids => event.target.checked ? [...ids, item.id].slice(0, MAX_SYNTHESIS_PAPERS) : ids.filter(id => id !== item.id))} /><span><b>{item.title || item.filename}</b><small>{item.analysis_status === 'completed' ? 'Individual analysis available' : 'Using extracted paper text'}</small></span></label>)}</div>{!papers.length && <p>No papers with extracted text are available.</p>}</section>}
      {error && <div className="api-error-banner" role="alert">{error}</div>}
      {history.length > 0 && <label className="field-label history-picker">Saved synthesis<select value={current?.id ?? ''} onChange={event => { if (event.target.value) void openHistory(event.target.value) }}><option value="">Choose saved result</option>{history.map(item => <option key={item.id} value={item.id}>{new Date(item.created_at).toLocaleString()} · {item.status}</option>)}</select></label>}
      {!current && !papers.length && !busy && <div className="module-empty content-card"><h2>Your synthesis will appear here</h2><p>Add papers with extracted text to this workspace.</p></div>}
      {current?.status === 'failed' && <div className="analysis-error" role="alert"><b>Synthesis failed</b><p>{current.error || 'Retry the synthesis.'}</p></div>}
      {current?.status === 'completed' && current.sections && <><div className="analysis-meta">{current.paper_titles.length} papers · {current.provider || 'AI provider'} / {current.model || 'model'} · Saved {new Date(current.updated_at).toLocaleString()}</div><div className="synthesis-sections">{(Object.keys(synthesisLabels) as (keyof typeof synthesisLabels)[]).map(key => { const section = current.sections![key]; return <article className="content-card synthesis-section" key={key}><h2>{synthesisLabels[key]}</h2><p>{section.content}</p>{section.citations.length > 0 && <div className="synthesis-citations"><b>Supporting sources</b>{section.citations.map((citation, index) => <blockquote key={`${citation.segment_id}-${index}`}><p>“{citation.excerpt}”</p><button className="paper-title" onClick={() => workspaceId && ravenApi.paperDetails(workspaceId, citation.paper_id).then(setPaper).catch(cause => setError(cause.message))}>{citation.paper_title}</button><small>{citation.page_number !== null ? `Page ${citation.page_number}` : 'Page unavailable'}{citation.section ? ` · ${citation.section}` : ''}</small></blockquote>)}</div>}</article> })}</div></>}
    </>}{paper && <PaperSourceDialog paper={paper} onClose={() => setPaper(null)} />}
  </div>
}

function PaperSourceDialog({ paper, onClose }: { paper: PaperDetail; onClose: () => void }) {
  return <div className="modal-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) onClose() }}><section className="modal paper-detail" role="dialog" aria-modal="true"><div className="modal-heading"><div><span className="eyebrow">SOURCE PAPER</span><h2>{paper.title || paper.filename}</h2></div><button className="icon-button" onClick={onClose} aria-label="Close"><X size={18} /></button></div><p className="modal-copy">{paper.authors.join(', ') || paper.filename}{paper.page_count ? ` · ${paper.page_count} pages` : ''}</p><pre className="extracted-text">{paper.extracted_text || 'No embedded text is available for this PDF.'}</pre><div className="modal-actions"><a className="button secondary" href={`/api/v1/workspaces/${encodeURIComponent(paper.workspace_id)}/papers/${encodeURIComponent(paper.id)}/download`}>Download PDF</a><button className="button secondary" onClick={onClose}>Close</button></div></section></div>
}

const gapCategoryLabels: Record<GapCategory, string> = {
  methodological: 'Methodological', dataset: 'Dataset', research_context: 'Research context', evaluation: 'Evaluation',
  technology: 'Technology', application: 'Application', knowledge: 'Knowledge', future_research: 'Future research',
}
const gapBasisLabels: Record<GapCandidate['evidence_basis'], string> = {
  explicit_author_limitation: 'Author-reported limitation', explicit_author_future_work: 'Author-suggested future work',
  cross_paper_pattern: 'Pattern across selected papers', evidence_based_inference: 'Evidence-based inference',
}

function ResearchGapMinerPage({ workspaces, workspaceId, onWorkspaceChange }: { workspaces: Workspace[]; workspaceId: string | null; onWorkspaceChange: (id: string) => void }) {
  const [papers, setPapers] = useState<Paper[]>([])
  const [selected, setSelected] = useState<string[]>([])
  const [history, setHistory] = useState<GapDiscoveryRecord[]>([])
  const [current, setCurrent] = useState<GapDiscoveryRecord | null>(null)
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [sourcePaper, setSourcePaper] = useState<PaperDetail | null>(null)
  useEffect(() => {
    let cancelled = false
    setPapers([]); setSelected([]); setHistory([]); setCurrent(null); setError('')
    if (!workspaceId) return
    setLoading(true)
    Promise.all([ravenApi.workspacePapers(workspaceId), ravenApi.listGapDiscoveries(workspaceId)]).then(([items, saved]) => {
      if (cancelled) return
      const eligible = items.filter(item => item.extraction_status === 'processed' && item.extracted_text_length > 0)
      setPapers(eligible); setSelected(eligible.map(item => item.id)); setHistory(saved)
      if (saved[0]?.status === 'completed') setCurrent(saved[0])
    }).catch(cause => { if (!cancelled) setError(cause instanceof Error ? cause.message : 'Could not load papers and saved gap discoveries.') }).finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [workspaceId])
  async function discover(rerun = false) {
    if (!workspaceId || selected.length === 0) return
    setBusy(true); setError('')
    try {
      const record = await ravenApi.createGapDiscovery(workspaceId, selected, rerun)
      setCurrent(record); setHistory(previous => [record, ...previous.filter(item => item.id !== record.id)])
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Gap discovery failed. Retry.') } finally { setBusy(false) }
  }
  async function showHistory(id: string) {
    if (!workspaceId) return
    setError('')
    try { setCurrent(await ravenApi.getGapDiscovery(workspaceId, id)) } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not retrieve this discovery run.') }
  }
  async function openSource(paperId: string) {
    if (!workspaceId) return
    try { setSourcePaper(await ravenApi.paperDetails(workspaceId, paperId)) } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not open the source paper.') }
  }
  const candidates = current?.candidates ?? []
  const categoryCounts = candidates.reduce<Partial<Record<GapCategory, number>>>((counts, item) => { counts[item.category] = (counts[item.category] ?? 0) + 1; return counts }, {})
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">EVIDENCE-LED DISCOVERY</span><h1>Research Gap Miner</h1><p>Review potential gaps suggested by limitations, future work, and patterns in your selected papers.</p></div></div>
    <div className="gap-disclaimer" role="note"><ShieldCheck size={17} /><p>These are potential research gaps identified from the papers available in this workspace. They are not proof of research novelty. Researchers should independently verify the literature and evidence before claiming novelty.</p></div>
    {!workspaces.length ? <div className="module-empty content-card"><h2>Create a workspace first</h2><p>Add papers with extracted text to discover source-backed research directions.</p></div> : <>
      <section className="content-card paper-selection"><label className="field-label">Workspace<select value={workspaceId ?? ''} onChange={event => onWorkspaceChange(event.target.value)}>{workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><div className="card-heading"><div><span className="eyebrow">REVIEWED SOURCES</span><h2>Select papers ({selected.length}/{papers.length})</h2><p className="module-note">Completed individual analyses improve context; papers without analysis can still contribute extracted text.</p></div><div><button className="subtle-button" onClick={() => setSelected(papers.map(item => item.id))}>Select all</button><button className="subtle-button" onClick={() => setSelected([])}>Clear</button></div></div>
        {loading ? <div className="list-loading">Loading papers and discovery history…</div> : papers.length ? <div className="selection-list">{papers.map(item => <label key={item.id} className="selection-item"><input type="checkbox" checked={selected.includes(item.id)} onChange={event => setSelected(ids => event.target.checked ? [...ids, item.id] : ids.filter(id => id !== item.id))} /><span><b>{item.title || item.filename}</b><small>{item.analysis_status === 'completed' ? 'Individual analysis available' : 'Using extracted text'}</small></span></label>)}</div> : <p>No papers with extracted text are available in this workspace.</p>}
        <div className="synthesis-actions gap-actions"><button className="button primary" onClick={() => void discover()} disabled={busy || loading || selected.length === 0}>{busy ? 'Comparing evidence…' : 'Discover research gaps'}</button>{current?.status === 'completed' && <button className="button secondary" onClick={() => void discover(true)} disabled={busy}>Regenerate</button>}</div>
      </section>
      {error && <div className="api-error-banner" role="alert">{error}</div>}
      {busy && <div className="content-card list-loading" role="status">Retrieving evidence and comparing the selected literature. This may take a moment…</div>}
      {history.length > 0 && <label className="field-label history-picker">Saved discovery runs<select value={current?.id ?? ''} onChange={event => { if (event.target.value) void showHistory(event.target.value) }}><option value="">Choose a saved run</option>{history.map(item => <option key={item.id} value={item.id}>{new Date(item.created_at).toLocaleString()} · {item.status}</option>)}</select></label>}
      {current?.status === 'failed' && <div className="analysis-error" role="alert"><b>Discovery failed</b><p>{current.error || 'Retry discovery after checking the configured services.'}</p></div>}
      {current?.status === 'completed' && <><section className="gap-overview content-card"><div><span className="eyebrow">DISCOVERY OVERVIEW</span><h2>{candidates.length} potential candidate{candidates.length === 1 ? '' : 's'}</h2><p>{current.paper_titles.length} selected paper{current.paper_titles.length === 1 ? '' : 's'} · {current.provider || 'AI provider'} / {current.model || 'model'} · {new Date(current.updated_at).toLocaleString()}</p></div><div className="gap-category-counts">{Object.entries(categoryCounts).map(([category, count]) => <span key={category}>{gapCategoryLabels[category as GapCategory]} <b>{count}</b></span>)}</div></section>
        {candidates.length ? <div className="gap-candidate-list">{candidates.map(gap => <article className="content-card gap-card" key={gap.gap_id}><div className="gap-card-head"><div><span className={`gap-strength ${gap.evidence_strength}`}>{gap.evidence_strength} evidence</span><span className="gap-category">{gapCategoryLabels[gap.category]}</span><h2>{gap.title}</h2></div><span className="gap-support-count">{gap.supporting_paper_count} paper{gap.supporting_paper_count === 1 ? '' : 's'}</span></div><p className="gap-description">{gap.description}</p><div className="gap-insight-grid"><section><h3>Evidence and interpretation</h3><p>{gap.evidence_explanation}</p><small>{gapBasisLabels[gap.evidence_basis]} · {gap.evidence_strength_explanation}</small></section><section><h3>Why it may matter</h3><p>{gap.why_it_matters}</p></section><section><h3>What research addresses</h3><p>{gap.what_research_has_addressed}</p></section><section><h3>What appears insufficient</h3><p>{gap.what_appears_insufficiently_addressed}</p></section></div><div className="gap-direction"><b>Suggested direction</b><p>{gap.suggested_research_direction}</p><b>Potential research question</b><p>{gap.potential_research_question}</p></div>{(gap.related_methodologies.length + gap.related_datasets.length + gap.related_techniques.length) > 0 && <div className="gap-related">{[...gap.related_methodologies, ...gap.related_datasets, ...gap.related_techniques].map((tag, index) => <span key={`${tag}-${index}`}>{tag}</span>)}</div>}<div className="gap-evidence"><b>Supporting evidence</b>{gap.supporting_references.map((reference, index) => <blockquote key={`${reference.segment_id}-${index}`}><p>“{reference.excerpt}”</p><button className="paper-title" onClick={() => void openSource(reference.paper_id)}>{reference.paper_title}</button><small>{reference.source_type === 'analysis' ? `Analysis · ${reference.section || 'section unavailable'}` : 'Extracted paper text'} · {reference.page_number !== null ? `Page ${reference.page_number}` : 'Page unavailable'}</small></blockquote>)}</div><small className="gap-review-note">Candidate only · verify the cited sources and review literature beyond this workspace before asserting a gap.</small></article>)}</div> : <div className="module-empty content-card"><h2>No supported candidate gaps found</h2><p>The selected papers did not provide enough evidence for a responsible candidate. Try a different selection or add more literature.</p></div>}</>}
    </>}{sourcePaper && <PaperSourceDialog paper={sourcePaper} onClose={() => setSourcePaper(null)} />}
  </div>
}

const contradictionCategoryLabels: Record<ContradictionCandidate['category'], string> = {
  findings_contradiction: 'Findings contradiction', conclusion_contradiction: 'Conclusion contradiction',
  methodological_disagreement: 'Methodological disagreement', experimental_results_disagreement: 'Experimental results',
  dataset_dependent_disagreement: 'Dataset-dependent', context_dependent_disagreement: 'Context-dependent',
  metric_dependent_disagreement: 'Metric-dependent', conditional_or_partial_agreement: 'Conditional or partial agreement',
}
const contradictionRelationshipLabels: Record<ContradictionCandidate['relationship'], string> = {
  direct_conflict: 'Potential direct conflict', contextual_difference: 'Contextual difference',
  conditional_agreement: 'Conditional agreement', uncertain: 'Uncertain comparison',
}

function ContradictionDetectionPage({ workspaces, workspaceId, onWorkspaceChange }: { workspaces: Workspace[]; workspaceId: string | null; onWorkspaceChange: (id: string) => void }) {
  const [papers, setPapers] = useState<Paper[]>([])
  const [selected, setSelected] = useState<string[]>([])
  const [history, setHistory] = useState<ContradictionDetectionRecord[]>([])
  const [current, setCurrent] = useState<ContradictionDetectionRecord | null>(null)
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [sourcePaper, setSourcePaper] = useState<PaperDetail | null>(null)
  useEffect(() => {
    let cancelled = false
    setPapers([]); setSelected([]); setHistory([]); setCurrent(null); setError('')
    if (!workspaceId) return
    setLoading(true)
    Promise.all([ravenApi.workspacePapers(workspaceId), ravenApi.listContradictionDetections(workspaceId)]).then(([items, saved]) => {
      if (cancelled) return
      const eligible = items.filter(item => item.extraction_status === 'processed' && item.extracted_text_length > 0)
      setPapers(eligible); setSelected(eligible.map(item => item.id)); setHistory(saved)
      if (saved[0]?.status === 'completed') setCurrent(saved[0])
    }).catch(cause => { if (!cancelled) setError(cause instanceof Error ? cause.message : 'Could not load comparison sources.') }).finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [workspaceId])
  async function compare(rerun = false) {
    if (!workspaceId || selected.length === 0) return
    setBusy(true); setError('')
    try {
      const result = await ravenApi.createContradictionDetection(workspaceId, selected, rerun)
      setCurrent(result); setHistory(previous => [result, ...previous.filter(item => item.id !== result.id)])
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Contradiction detection failed. Retry.') } finally { setBusy(false) }
  }
  async function showHistory(id: string) {
    if (!workspaceId) return
    setError('')
    try { setCurrent(await ravenApi.getContradictionDetection(workspaceId, id)) } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not retrieve this comparison run.') }
  }
  async function openSource(paperId: string) {
    if (!workspaceId) return
    try { setSourcePaper(await ravenApi.paperDetails(workspaceId, paperId)) } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not open the source paper.') }
  }
  const candidates = current?.candidates ?? []
  const categoryCounts = candidates.reduce<Partial<Record<ContradictionCandidate['category'], number>>>((counts, item) => { counts[item.category] = (counts[item.category] ?? 0) + 1; return counts }, {})
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">COMPARE SOURCE-BACKED FINDINGS</span><h1>Contradiction Detection</h1><p>Compare claims in context and review possible disagreements across your papers.</p></div></div>
    <div className="contradiction-disclaimer" role="note"><ShieldCheck size={18} /><p>Contradictions identified by RAVEN are potential disagreements based on the papers available in this workspace. Differences in research context, methodology, datasets, assumptions or evaluation metrics may explain the findings. Researchers should independently verify the original sources before interpreting or citing these disagreements.</p></div>
    {!workspaces.length ? <div className="module-empty content-card"><h2>Create a workspace first</h2><p>Add papers with extracted text to compare their reported findings.</p></div> : <>
      <section className="content-card paper-selection"><label className="field-label">Workspace<select value={workspaceId ?? ''} onChange={event => onWorkspaceChange(event.target.value)}>{workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><div className="card-heading"><div><span className="eyebrow">COMPARISON SOURCES</span><h2>Eligible papers ({selected.length}/{papers.length})</h2><p className="module-note">At least two papers are needed. Completed analyses improve context; extracted text is also used when analyses are missing.</p></div><div><button className="subtle-button" onClick={() => setSelected(papers.map(item => item.id))}>Compare all</button><button className="subtle-button" onClick={() => setSelected([])}>Clear</button></div></div>
        {loading ? <div className="list-loading">Loading papers and saved comparisons…</div> : papers.length ? <div className="selection-list">{papers.map(item => <label key={item.id} className="selection-item"><input type="checkbox" checked={selected.includes(item.id)} onChange={event => setSelected(ids => event.target.checked ? [...ids, item.id] : ids.filter(id => id !== item.id))} /><span><b>{item.title || item.filename}</b><small>{item.analysis_status === 'completed' ? 'Individual analysis available' : 'Analysis incomplete · using extracted text'}</small></span></label>)}</div> : <p>No papers with extracted text are available in this workspace.</p>}
        <div className="synthesis-actions gap-actions"><button className="button primary" onClick={() => void compare()} disabled={busy || loading || selected.length === 0}>{busy ? 'Comparing evidence…' : 'Compare selected papers'}</button>{current?.status === 'completed' && <button className="button secondary" onClick={() => void compare(true)} disabled={busy}>Regenerate</button>}</div>
      </section>
      {error && <div className="api-error-banner" role="alert">{error}</div>}
      {busy && <div className="content-card list-loading" role="status">Retrieving findings and checking methodological context…</div>}
      {history.length > 0 && <label className="field-label history-picker">Saved comparison runs<select value={current?.id ?? ''} onChange={event => { if (event.target.value) void showHistory(event.target.value) }}><option value="">Choose a saved run</option>{history.map(item => <option key={item.id} value={item.id}>{new Date(item.created_at).toLocaleString()} · {item.status}</option>)}</select></label>}
      {current?.notice && <div className="module-note">{current.notice}</div>}
      {current?.status === 'failed' && <div className="analysis-error" role="alert"><b>Comparison failed</b><p>{current.error || 'Retry after checking configured services.'}</p></div>}
      {current?.status === 'completed' && <><section className="gap-overview content-card"><div><span className="eyebrow">COMPARISON SUMMARY</span><h2>{candidates.length} potential disagreement{candidates.length === 1 ? '' : 's'}</h2><p>{current.paper_titles.length} selected paper{current.paper_titles.length === 1 ? '' : 's'} · {current.provider || 'AI provider'} / {current.model || 'model'} · {new Date(current.updated_at).toLocaleString()}</p></div><div className="gap-category-counts">{Object.entries(categoryCounts).map(([category, count]) => <span key={category}>{contradictionCategoryLabels[category as ContradictionCandidate['category']]} <b>{count}</b></span>)}</div></section>
        {candidates.length ? <div className="gap-candidate-list">{candidates.map(candidate => <article className="content-card contradiction-card" key={candidate.contradiction_id}><div className="gap-card-head"><div><span className={`relationship-tag ${candidate.relationship}`}>{contradictionRelationshipLabels[candidate.relationship]}</span><span className={`gap-strength ${candidate.evidence_strength}`}>{candidate.evidence_strength} evidence</span><span className="gap-category">{contradictionCategoryLabels[candidate.category]}</span><h2>{candidate.title}</h2></div><span className="gap-support-count">{candidate.supporting_paper_count} papers · {candidate.comparability} comparability</span></div><p className="gap-description"><b>Compared topic:</b> {candidate.comparison_topic}<br />{candidate.description}</p><div className="claim-comparison">{candidate.claims.map((claim, index) => <section className="claim-panel" key={`${claim.claim}-${index}`}><div className="claim-panel-head"><b>Claim {index + 1}</b><span>{claim.position === 'supports' ? 'Supporting position' : claim.position === 'opposes' ? 'Opposing position' : 'Conditional position'}</span></div><p>{claim.claim}</p><small>{claim.attribution_note}</small>{claim.references.map((reference, refIndex) => <blockquote key={`${reference.segment_id}-${refIndex}`}><p>“{reference.excerpt}”</p><button className="paper-title" onClick={() => void openSource(reference.paper_id)}>{reference.paper_title}</button><small>{reference.source_type === 'analysis' ? `Analysis · ${reference.section || 'section unavailable'}` : 'Extracted paper text'} · {reference.page_number !== null ? `Page ${reference.page_number}` : 'Page unavailable'}</small></blockquote>)}</section>)}</div><div className="gap-insight-grid"><section><h3>Why they may differ</h3><p>{candidate.disagreement_explanation}</p><small>{candidate.relationship_note}</small></section><section><h3>Comparability</h3><p>{candidate.comparability_explanation}</p></section></div><div className="contradiction-context-grid">{[["Methods", candidate.methodological_differences], ["Datasets", candidate.dataset_differences], ["Research context", candidate.context_differences], ["Evaluation metrics", candidate.metric_differences], ["Possible explanations", candidate.possible_explanations], ["Details to verify", candidate.missing_methodological_details]].filter(([, values]) => (values as string[]).length > 0).map(([label, values]) => <section key={label as string}><b>{label as string}</b><ul>{(values as string[]).map((value, index) => <li key={`${value}-${index}`}>{value}</li>)}</ul></section>)}</div><div className="gap-direction"><b>Suggested researcher investigation</b><p>{candidate.suggested_research_investigation}</p></div><small className="gap-review-note">Evidence strength reflects traceability and comparability in the selected workspace. It is not statistical certainty.</small></article>)}</div> : <div className="module-empty content-card"><h2>No meaningful disagreements identified</h2><p>The selected evidence did not support a reviewable disagreement. Differences may be compatible or explained by context.</p></div>}</>}
    </>}{sourcePaper && <PaperSourceDialog paper={sourcePaper} onClose={() => setSourcePaper(null)} />}
  </div>
}

function CodeVerificationPage({workspaces,workspaceId,onWorkspaceChange}:{workspaces:Workspace[];workspaceId:string|null;onWorkspaceChange:(id:string)=>void}){
  const [syntheses,setSyntheses]=useState<CodeSynthesisRecord[]>([])
  const [history,setHistory]=useState<CodeVerificationRecord[]>([])
  const [synthesisId,setSynthesisId]=useState('')
  const [profile,setProfile]=useState<CodeVerificationRecord['profile']>('syntax_only')
  const [current,setCurrent]=useState<CodeVerificationRecord|null>(null)
  const [loading,setLoading]=useState(false);const [busy,setBusy]=useState(false);const [error,setError]=useState('')
  const [sourcePaper,setSourcePaper]=useState<PaperDetail|null>(null)
  useEffect(()=>{let live=true;ravenApi.getSettings().then(settings=>{if(live)setProfile(settings.default_verification_profile)}).catch(()=>undefined);return()=>{live=false}},[])
  useEffect(()=>{if(!workspaceId)return;let active=true;setLoading(true);setError('');setCurrent(null);setHistory([]);setSyntheses([]);setSynthesisId('');Promise.all([ravenApi.listCodeSyntheses(workspaceId),ravenApi.listCodeVerifications(workspaceId)]).then(([codeRuns,runs])=>{if(!active)return;const valid=codeRuns.filter(run=>run.status==='completed'&&run.validation_status==='valid'&&run.artifacts?.length);setSyntheses(valid);setHistory(runs);setSynthesisId(valid[0]?.id??'');setCurrent(runs[0]??null);if(runs[0])setSynthesisId(runs[0].code_synthesis_id)}).catch(cause=>{if(active)setError(cause instanceof Error?cause.message:'Could not load code verification data.')}).finally(()=>{if(active)setLoading(false)});return()=>{active=false}},[workspaceId])
  const selected=syntheses.find(run=>run.id===synthesisId)
  const reportMatchesSelection=current?.code_synthesis_id===synthesisId
  async function openReportSource(paperId:string){if(!workspaceId)return;try{setSourcePaper(await ravenApi.paperDetails(workspaceId,paperId))}catch(cause){setError(cause instanceof Error?cause.message:'Could not open the source paper.')}}
  async function verify(){if(!workspaceId||!synthesisId)return;if(profile!=='syntax_only'){const files=(selected?.artifacts??[]).map(file=>file.path).join('\n');if(!window.confirm(`Run the ${profile.replaceAll('_',' ')} profile in the configured restricted sandbox?\n\nFiles available: ${(selected?.artifacts??[]).length}\n${files}\n\nNo dependencies will be installed. Continue?`))return}setBusy(true);setError('');try{const result=await ravenApi.verifyCodeSynthesis(workspaceId,synthesisId,profile);setCurrent(result);setHistory(await ravenApi.listCodeVerifications(workspaceId))}catch(cause){setError(cause instanceof Error?cause.message:'Code verification request failed.')}finally{setBusy(false)}}
  const report=current?.report
  const warning='RAVEN executes generated code only within a restricted verification environment. Sandbox isolation and resource limits reduce risk but do not guarantee complete security. Verification results demonstrate only the checks performed and do not establish scientific validity, reproducibility or correctness.'
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">CONTROLLED VERIFICATION</span><h1>Code Verification</h1><p>Inspect artifacts, run syntax checks, or request a fixed-profile sandbox run.</p></div></div><div className="contradiction-disclaimer" role="alert"><ShieldCheck size={18}/><p>{warning}</p></div>
    {!workspaces.length?<div className="module-empty content-card"><h2>Create a workspace first</h2><p>Generate a Phase 8 implementation draft before verifying it.</p></div>:<section className="content-card paper-selection"><label className="field-label">Workspace<select value={workspaceId??''} onChange={event=>onWorkspaceChange(event.target.value)}>{workspaces.map(w=><option key={w.id} value={w.id}>{w.name}</option>)}</select></label>
      {loading?<div className="list-loading">Loading synthesis artifacts and reports…</div>:syntheses.length?<><div className="idea-input-grid"><label className="field-label">Saved code synthesis<select value={synthesisId} onChange={event=>setSynthesisId(event.target.value)}>{syntheses.map(run=><option key={run.id} value={run.id}>{run.idea_title} · {new Date(run.created_at).toLocaleString()}</option>)}</select></label><label className="field-label">Verification profile<select value={profile} onChange={event=>setProfile(event.target.value as CodeVerificationRecord['profile'])}><option value="syntax_only">Syntax only · no code execution</option><option value="basic_python">Basic Python · runs main.py</option><option value="unit_tests">Unit tests · unittest discovery</option><option value="research_implementation">Research implementation · runs main.py</option></select></label></div>
      {selected&&<div className="verification-file-preview"><b>{profile==='syntax_only'?'Python files parsed; none executed':'Files available inside sandbox'}</b><ul>{selected.artifacts?.filter(file=>profile==='syntax_only'?file.path.endsWith('.py'):profile==='unit_tests'?file.path.endsWith('.py'):file.path==='main.py').map(file=><li key={file.path}><code>{file.path}</code> — {file.purpose}</li>)}</ul><small>Profile commands are fixed by RAVEN. Generated README instructions and commands are never run. Dependencies are not installed.</small></div>}
      <div className="synthesis-actions gap-actions"><button className="button primary" onClick={()=>void verify()} disabled={busy||loading||!selected}>{busy?'Verifying…':profile==='syntax_only'?'Run syntax verification':'Review and run sandbox profile'}</button></div></>:<div className="module-empty"><h2>No valid code synthesis drafts</h2><p>Complete Phase 8 Code Synthesis to review an implementation draft here.</p></div>}</section>}
    {error&&<div className="api-error-banner" role="alert">{error}</div>}{busy&&<div className="content-card list-loading" role="status">Validating artifacts and running only the selected fixed profile. Verification never installs dependencies.</div>}
    {history.length>0&&<label className="field-label history-picker">Verification history<select value={current?.id??''} onChange={event=>{const run=history.find(item=>item.id===event.target.value)??null;setCurrent(run);if(run){setSynthesisId(run.code_synthesis_id);setProfile(run.profile)}}}><option value="">Choose a saved verification report</option>{history.map(run=><option key={run.id} value={run.id}>{run.idea_title} · {run.profile.replaceAll('_',' ')} · {new Date(run.created_at).toLocaleString()} · {run.status}</option>)}</select></label>}
    {reportMatchesSelection&&current?.error&&<div className="analysis-error" role="alert">{current.error}</div>}{reportMatchesSelection&&report&&<section className="content-card verification-report"><div className="gap-card-head"><div><span className="eyebrow">VERIFICATION REPORT · {current.profile.replaceAll('_',' ')}</span><h2>{report.verification_status.replaceAll('_',' ')} · execution {report.execution_status.replaceAll('_',' ')}</h2><p>{current.idea_title} · {new Date(current.created_at).toLocaleString()}</p></div><span className={`gap-strength ${report.verification_status==='passed'?'strong':report.verification_status==='failed'?'limited':'moderate'}`}>{report.sandbox_status==='available'?'Sandbox available':report.sandbox_status==='unavailable'?'Sandbox unavailable':'No execution requested'}</span></div>
      <div className="verification-summary-grid"><div><b>Artifact validation</b><p>{report.artifact_validation.status} · {report.artifact_validation.file_count} files · {report.artifact_validation.total_bytes.toLocaleString()} bytes</p>{report.artifact_validation.issues.map((issue,index)=><small key={`${index}-${issue}`}>{issue}</small>)}</div><div><b>Dependencies</b><p>{report.dependency_status} · no package installation</p>{report.dependency_results.map((item,index)=><small key={`${item.name}-${index}`}>{item.name}{item.version?`==${item.version}`:''}: {item.status} — {item.message}</small>)}</div><div><b>Execution limits</b><p>{report.timeout_seconds}s timeout · resources {report.resource_limit_status} · {report.execution_duration_ms??'—'} ms</p><small>Exit code: {report.exit_code??'not run'} · output {report.output_truncated?'truncated':'within limit'}</small><small>CPU/memory/process usage: {report.resource_usage.measurement_available===false?'not sampled':'see executor report'}</small></div></div>
      <div className="syntax-results"><h3>Python syntax checks</h3>{report.syntax_results.length?report.syntax_results.map(item=><div key={item.path} className="syntax-result"><b>{item.path}</b><span className={item.status}>{item.status}</span>{item.line!==null&&<small>Line {item.line}: {item.message}</small>}</div>):<p>No Python files were checked.</p>}</div>
      <div className="verification-stages"><h3>Verification stages</h3>{report.stages.map((stage,index)=><div key={`${stage.stage}-${index}`}><b>{stage.stage.replaceAll('_',' ')}</b><span>{stage.status}</span><small>{stage.message}</small></div>)}</div>
      {report.test_results&&<div className="test-results"><h3>Test results</h3><p>Status: {String(report.test_results.status)} · Tests run: {report.test_results.tests_run===null?'unknown':String(report.test_results.tests_run)}</p><small>{String(report.test_results.summary)}</small></div>}
      {(report.standard_output||report.standard_error)&&<div className="verification-logs"><section><h3>Standard output</h3><pre>{report.standard_output||'No output.'}</pre></section><section><h3>Standard error</h3><pre>{report.standard_error||'No errors.'}</pre></section></div>}
      {report.source_references.length>0&&<div className="verification-sources"><h3>Source references used by the selected idea</h3>{report.source_references.map((ref,index)=><blockquote key={`${ref.segment_id}-${index}`}><p>“{ref.excerpt}”</p><button className="paper-title" onClick={()=>void openReportSource(ref.paper_id)}>{ref.paper_title}</button><small>{ref.source_type==='analysis'?'Paper analysis':'Extracted text'} · {ref.section||'section unavailable'}</small></blockquote>)}</div>}{report.limitations.map((item,index)=><p className="module-note" key={`${index}-${item}`}>{item}</p>)}<p className="verification-science-note">A passed verification means only that the selected checks completed successfully. It is not evidence of scientific correctness or reproducibility.</p>
    </section>}
    {sourcePaper&&<PaperSourceDialog paper={sourcePaper} onClose={()=>setSourcePaper(null)}/>}
  </div>
}

function CodeSynthesisPage({ workspaces, workspaceId, onWorkspaceChange }: { workspaces:Workspace[];workspaceId:string|null;onWorkspaceChange:(id:string)=>void }) {
  const [ideaRuns,setIdeaRuns]=useState<ResearchIdeaRecord[]>([])
  const [selectedRunId,setSelectedRunId]=useState('')
  const [selectedIdeaId,setSelectedIdeaId]=useState('')
  const [history,setHistory]=useState<CodeSynthesisRecord[]>([])
  const [current,setCurrent]=useState<CodeSynthesisRecord|null>(null)
  const [framework,setFramework]=useState('auto')
  const [scope,setScope]=useState('Create a focused, maintainable research implementation draft.')
  const [instructions,setInstructions]=useState('')
  const [loading,setLoading]=useState(false)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [selectedPath,setSelectedPath]=useState('')
  const [copied,setCopied]=useState(false)
  const [sourcePaper,setSourcePaper]=useState<PaperDetail|null>(null)
  useEffect(()=>{let live=true;ravenApi.getSettings().then(settings=>{if(live)setFramework(settings.preferred_framework)}).catch(()=>undefined);return()=>{live=false}},[])
  useEffect(()=>{
    if(!workspaceId)return
    let active=true
    setLoading(true);setError('');setCurrent(null);setHistory([]);setIdeaRuns([]);setSelectedRunId('');setSelectedIdeaId('')
    Promise.all([ravenApi.listResearchIdeas(workspaceId),ravenApi.listCodeSyntheses(workspaceId)]).then(([ideas,runs])=>{
      if(!active)return
      const eligible=ideas.filter(run=>run.status==='completed'&&(run.ideas?.length??0)>0)
      setIdeaRuns(eligible);setHistory(runs);setCurrent(runs[0]??null)
      if(eligible.length){setSelectedRunId(eligible[0].id);setSelectedIdeaId(eligible[0].ideas![0].idea_id)}
    }).catch(cause=>{if(active)setError(cause instanceof Error?cause.message:'Could not load saved research ideas and code syntheses.')}).finally(()=>{if(active)setLoading(false)})
    return()=>{active=false}
  },[workspaceId])
  const selectedRun=ideaRuns.find(run=>run.id===selectedRunId)
  const selectedIdea=selectedRun?.ideas?.find(idea=>idea.idea_id===selectedIdeaId)
  const resultMatchesSelection=current?.idea_generation_id===selectedRunId&&current?.idea_id===selectedIdeaId
  const artifacts=current?.artifacts??[]
  const selectedArtifact=artifacts.find(file=>file.path===selectedPath)??artifacts[0]
  async function generate(rerun=false){
    if(!workspaceId||!selectedRunId||!selectedIdeaId)return
    setBusy(true);setError('');setCopied(false)
    try{const result=await ravenApi.createCodeSynthesis(workspaceId,selectedRunId,selectedIdeaId,framework,scope,instructions,rerun);setCurrent(result);setSelectedPath(result.artifacts?.[0]?.path??'');setHistory(await ravenApi.listCodeSyntheses(workspaceId))}
    catch(cause){setError(cause instanceof Error?cause.message:'Code synthesis failed.')}
    finally{setBusy(false)}
  }
  async function openSource(paperId:string){if(!workspaceId)return;try{setSourcePaper(await ravenApi.paperDetails(workspaceId,paperId))}catch(cause){setError(cause instanceof Error?cause.message:'Could not open the source paper.')}}
  async function copyArtifact(){if(!selectedArtifact)return;try{await navigator.clipboard.writeText(selectedArtifact.content);setCopied(true);window.setTimeout(()=>setCopied(false),1800)}catch{setError('Clipboard access is unavailable. Select and copy the file content manually.')}}
  const disclaimer='Generated code is an unverified implementation draft. RAVEN has not executed or validated its runtime behavior, correctness, security or scientific reproducibility. Review the code and dependencies before using it. Code execution and verification are handled in a separate verification phase.'
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">RESEARCH IDEA TO IMPLEMENTATION DRAFT</span><h1>Autonomous Code Synthesis</h1><p>Generate a reviewable Python project draft from a saved Phase 7 idea.</p></div></div>
    <div className="contradiction-disclaimer" role="alert"><ShieldCheck size={18}/><p>{disclaimer}</p></div>
    {!workspaces.length?<div className="module-empty content-card"><h2>Create a workspace first</h2><p>Save a research idea before building an implementation draft.</p></div>:<>
      <section className="content-card paper-selection"><label className="field-label">Workspace<select value={workspaceId??''} onChange={event=>onWorkspaceChange(event.target.value)}>{workspaces.map(w=><option key={w.id} value={w.id}>{w.name}</option>)}</select></label>
        {loading?<div className="list-loading">Loading saved ideas and implementation drafts…</div>:ideaRuns.length?<><div className="idea-input-grid"><label className="field-label">Saved research idea run<select value={selectedRunId} onChange={event=>{const id=event.target.value;setSelectedRunId(id);const run=ideaRuns.find(item=>item.id===id);setSelectedIdeaId(run?.ideas?.[0]?.idea_id??'')}}>{ideaRuns.map(run=><option key={run.id} value={run.id}>{new Date(run.created_at).toLocaleString()} · {run.ideas?.length??0} ideas</option>)}</select></label><label className="field-label">Research idea<select value={selectedIdeaId} onChange={event=>setSelectedIdeaId(event.target.value)}>{(selectedRun?.ideas??[]).map(idea=><option key={idea.idea_id} value={idea.idea_id}>{idea.idea_id} · {idea.title}</option>)}</select></label></div>
        {selectedIdea&&<article className="idea-preview"><span className="eyebrow">SELECTED RESEARCH IDEA</span><h2>{selectedIdea.title}</h2><p>{selectedIdea.short_summary}</p><div className="gap-insight-grid"><section><h3>Research problem</h3><p>{selectedIdea.research_problem}</p><h3>Methodology</h3><IdeaSuggestionList items={selectedIdea.proposed_methodology}/><IdeaSuggestionList items={selectedIdea.suggested_techniques}/></section><section><h3>Objectives</h3><ul>{selectedIdea.research_objectives.map(item=><li key={item}>{item}</li>)}</ul><h3>Data requirements</h3><IdeaSuggestionList items={selectedIdea.dataset_requirements}/><h3>Metrics</h3><IdeaSuggestionList items={selectedIdea.suggested_evaluation_metrics}/></section></div><h3>Evidence used</h3><div className="idea-source-list">{selectedIdea.supporting_references.map(ref=><blockquote key={ref.segment_id}><p>“{ref.excerpt}”</p><button className="paper-title" onClick={()=>void openSource(ref.paper_id)}>{ref.paper_title}</button><small>{ref.source_type==='analysis'?'Analysis':'Extracted paper text'} · {ref.section||'section unavailable'}</small></blockquote>)}</div></article>}
        <div className="idea-input-grid"><label className="field-label">Implementation language<select value="python" disabled><option>Python</option></select></label><label className="field-label">Framework preference<select value={framework} onChange={event=>setFramework(event.target.value)}><option value="auto">Choose based on methodology</option><option value="none">No framework</option><option value="numpy">NumPy</option><option value="pandas">Pandas</option><option value="scikit-learn">Scikit-learn</option><option value="pytorch">PyTorch</option><option value="tensorflow">TensorFlow / Keras</option><option value="fastapi">FastAPI</option></select></label></div>
        <label className="field-label">Implementation scope<textarea maxLength={1200} rows={3} value={scope} onChange={event=>setScope(event.target.value)}/></label><label className="field-label">Additional instructions (optional)<textarea maxLength={3000} rows={3} value={instructions} onChange={event=>setInstructions(event.target.value)} placeholder="Describe constraints or implementation preferences."/></label>
        <div className="synthesis-actions gap-actions"><button className="button primary" onClick={()=>void generate()} disabled={busy||!selectedIdea||!scope.trim()}>{busy?'Planning and generating files…':'Generate implementation draft'}</button>{current?.status==='completed'&&current.idea_generation_id===selectedRunId&&current.idea_id===selectedIdeaId&&<button className="button secondary" onClick={()=>void generate(true)} disabled={busy}>Regenerate</button>}</div></>:<div className="module-empty"><h2>No saved research ideas yet</h2><p>Complete Phase 7 Research Idea Generation before requesting a code draft.</p></div>}
      </section>
      {error&&<div className="api-error-banner" role="alert">{error}</div>}{busy&&<div className="content-card list-loading" role="status">Preparing an evidence-aware plan, then generating and validating project files. RAVEN does not execute generated code.</div>}
      {history.length>0&&<label className="field-label history-picker">Saved code synthesis runs<select value={current?.id??''} onChange={event=>{const run=history.find(item=>item.id===event.target.value)??null;setCurrent(run);setSelectedPath(run?.artifacts?.[0]?.path??'');if(run){const sourceRun=ideaRuns.find(item=>item.id===run.idea_generation_id);if(sourceRun?.ideas?.some(item=>item.idea_id===run.idea_id)){setSelectedRunId(sourceRun.id);setSelectedIdeaId(run.idea_id)}}}}><option value="">Choose a saved synthesis</option>{history.map(run=><option key={run.id} value={run.id}>{run.idea_title} · {new Date(run.created_at).toLocaleString()} · {run.status}</option>)}</select></label>}
      {resultMatchesSelection&&current?.status==='failed'&&<div className="analysis-error" role="alert"><b>Synthesis failed</b><p>{current.error||'Retry after checking provider configuration.'}</p></div>}
      {resultMatchesSelection&&current?.status==='completed'&&current.plan&&<><section className="content-card synthesis-plan"><div className="gap-card-head"><div><span className="eyebrow">IMPLEMENTATION PLAN</span><h2>{current.idea_title}</h2><p>{current.plan.research_problem}</p></div><span className="gap-strength strong">Artifact validation: {current.validation_status}</span></div><p>{current.plan.architecture_overview}</p><div className="gap-insight-grid"><section><h3>Objectives</h3><RequirementList items={current.plan.implementation_objectives}/><h3>Methodology</h3><RequirementList items={current.plan.methodology}/><h3>Dependencies</h3><p>{current.plan.dependencies.join(', ')||'Standard library only'}</p></section><section><h3>Architecture and files</h3><ul>{current.plan.required_modules.map(module=><li key={module.path}><b>{module.path}</b> — {module.purpose}</li>)}</ul><h3>Expected inputs and outputs</h3><p><b>Inputs:</b> {current.plan.expected_inputs.join('; ')||'Not specified'}</p><p><b>Outputs:</b> {current.plan.expected_outputs.join('; ')||'Not specified'}</p><h3>Implementation steps</h3><ol>{current.plan.implementation_steps.map((step,index)=><li key={`${index}-${step}`}>{step}</li>)}</ol></section></div>{(current.plan.missing_information.length>0||current.plan.assumptions.length>0||current.plan.risks.length>0)&&<div className="idea-warning-grid">{[['Missing information',current.plan.missing_information],['Assumptions',current.plan.assumptions],['Risks',current.plan.risks]].filter(([,items])=>(items as string[]).length>0).map(([title,items])=><section key={title as string}><h3>{title as string}</h3><ul>{(items as string[]).map((item,index)=><li key={`${index}-${item}`}>{item}</li>)}</ul></section>)}</div>}<small className="gap-review-note">Implementation requirement provenance is labeled as idea-supported, source-supported, AI design decision, or assumption. Evidence is drawn from the selected idea's source references.</small></section>
        <section className="content-card generated-files"><div className="card-heading"><div><span className="eyebrow">GENERATED PROJECT</span><h2>{artifacts.length} reviewable files</h2><p>All files are stored as text artifacts. Nothing was executed or installed.</p></div></div><div className="file-browser"><nav className="file-tree" aria-label="Generated project files">{artifacts.map(file=><button className={file.path===(selectedArtifact?.path??'')?'active':''} key={file.path} onClick={()=>{setSelectedPath(file.path);setCopied(false)}}><FileText size={14}/>{file.path}</button>)}</nav><section className="file-viewer"><div className="file-viewer-head"><div><b>{selectedArtifact?.path??'Select a file'}</b><small>{selectedArtifact?.purpose}</small></div>{selectedArtifact&&<button className="subtle-button" onClick={()=>void copyArtifact()}>{copied?'Copied':'Copy file'}</button>}</div>{selectedArtifact&&<pre>{selectedArtifact.content}</pre>}</section></div></section>
      </>}
    </>}{sourcePaper&&<PaperSourceDialog paper={sourcePaper} onClose={()=>setSourcePaper(null)}/>}
  </div>
}

function RequirementList({items}:{items:{description:string;provenance:string;source_reference_segment_ids:string[]}[]}){return items.length?<ul>{items.map((item,index)=><li key={`${item.description}-${index}`}>{item.description}<small className="idea-provenance">{item.provenance.replaceAll('_',' ')}{item.source_reference_segment_ids.length?` · ${item.source_reference_segment_ids.length} source ref(s)`:''}</small></li>)}</ul>:<p>Not specified by the selected idea.</p>}

function ResearchIdeaGeneratorPage({ workspaces, workspaceId, onWorkspaceChange }: { workspaces: Workspace[]; workspaceId: string | null; onWorkspaceChange: (id: string) => void }) {
  const [papers, setPapers] = useState<Paper[]>([])
  const [selected, setSelected] = useState<string[]>([])
  const [history, setHistory] = useState<ResearchIdeaRecord[]>([])
  const [current, setCurrent] = useState<ResearchIdeaRecord | null>(null)
  const [sourcePaper, setSourcePaper] = useState<PaperDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    if (!workspaceId) return
    let active = true
    setLoading(true); setError(''); setCurrent(null); setHistory([]); setSelected([])
    Promise.all([ravenApi.workspacePapers(workspaceId), ravenApi.listResearchIdeas(workspaceId)]).then(([items, runs]) => {
      if (!active) return
      const eligible = items.filter(item => item.extraction_status === 'processed')
      setPapers(eligible); setSelected(eligible.map(item => item.id)); setHistory(runs); setCurrent(runs[0] ?? null)
    }).catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load research ideas.') }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [workspaceId])
  async function generate(rerun = false) {
    if (!workspaceId) return
    setBusy(true); setError('')
    try {
      const run = await ravenApi.createResearchIdeas(workspaceId, selected, rerun)
      setCurrent(run)
      const runs = await ravenApi.listResearchIdeas(workspaceId); setHistory(runs)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Research idea generation failed.') }
    finally { setBusy(false) }
  }
  async function openSource(id: string) {
    if (!workspaceId) return
    try { setSourcePaper(await ravenApi.paperDetails(workspaceId, id)) } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not open the source paper.') }
  }
  const ideas = current?.ideas ?? []
  const disclaimer = 'Research ideas generated by RAVEN are exploratory suggestions based on the papers and evidence available in the selected workspace. They are not proof of originality, feasibility or scientific validity. Researchers should independently verify the literature, methodology and research scope before adopting an idea.'
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">EVIDENCE-LED RESEARCH DIRECTIONS</span><h1>Research Idea Generator</h1><p>Develop specific, reviewable directions from your papers, saved gaps, disagreements and synthesis.</p></div></div>
    <div className="contradiction-disclaimer" role="note"><ShieldCheck size={18}/><p>{disclaimer}</p></div>
    {workspaces.length === 0 ? <div className="module-empty content-card"><h2>Create a workspace first</h2><p>Add papers with extracted text to generate research ideas.</p></div> : <>
      <section className="content-card paper-selection"><label className="field-label">Workspace<select value={workspaceId ?? ''} onChange={event => onWorkspaceChange(event.target.value)}>{workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><div className="card-heading"><div><span className="eyebrow">SOURCE PAPERS</span><h2>Eligible papers ({selected.length}/{papers.length})</h2><p className="module-note">Saved Phase 3–6 insights are included when applicable. Missing gap or contradiction runs are supported.</p></div><div><button className="subtle-button" onClick={() => setSelected(papers.map(item => item.id))}>Select all</button><button className="subtle-button" onClick={() => setSelected([])}>Clear</button></div></div>
      {loading ? <div className="list-loading">Loading papers and saved idea runs…</div> : papers.length ? <div className="selection-list">{papers.map(item => <label key={item.id} className="selection-item"><input type="checkbox" checked={selected.includes(item.id)} onChange={event => setSelected(ids => event.target.checked ? [...ids,item.id] : ids.filter(id => id !== item.id))}/><span><b>{item.title || item.filename}</b><small>{item.analysis_status === 'completed' ? 'Individual analysis available' : 'Analysis incomplete · using extracted text'}</small></span></label>)}</div> : <p>No papers with extracted text are available in this workspace.</p>}
      <div className="synthesis-actions gap-actions"><button className="button primary" onClick={() => void generate()} disabled={busy || loading || !selected.length}>{busy ? 'Developing ideas…' : 'Generate research ideas'}</button>{current?.status === 'completed' && <button className="button secondary" onClick={() => void generate(true)} disabled={busy}>Regenerate</button>}</div></section>
      {error && <div className="api-error-banner" role="alert">{error}</div>}{busy && <div className="content-card list-loading" role="status">Retrieving workspace evidence and assessing candidate directions…</div>}
      {history.length > 0 && <label className="field-label history-picker">Saved generation runs<select value={current?.id ?? ''} onChange={event => setCurrent(history.find(run => run.id === event.target.value) ?? null)}><option value="">Choose a saved run</option>{history.map(run => <option key={run.id} value={run.id}>{new Date(run.created_at).toLocaleString()} · {run.status}</option>)}</select></label>}
      {current?.error && <div className="analysis-error" role="alert"><b>Generation failed</b><p>{current.error}</p></div>}{current?.status === 'completed' && <><section className="gap-overview content-card"><div><span className="eyebrow">GENERATED DIRECTIONS</span><h2>{ideas.length} research idea{ideas.length === 1 ? '' : 's'}</h2><p>{current.paper_titles.length} selected paper{current.paper_titles.length === 1 ? '' : 's'} · {current.provider} / {current.model} · {new Date(current.updated_at).toLocaleString()}</p></div></section>{ideas.length ? <div className="gap-candidate-list">{ideas.map(idea => <article className="content-card idea-card" key={idea.idea_id}><div className="gap-card-head"><div><span className="gap-category">{idea.category.replaceAll('_',' ')}</span><span className={`gap-strength ${idea.evidence_strength}`}>{idea.evidence_strength} evidence</span><h2>{idea.title}</h2><p>{idea.short_summary}</p></div><span className="idea-score">{idea.assessment.overall_score}/5 exploratory score</span></div><div className="gap-insight-grid"><section><h3>Research problem</h3><p>{idea.research_problem}</p><h3>Motivation and rationale</h3><p>{idea.motivation}</p><p>{idea.evidence_based_rationale}</p></section><section><h3>Research questions</h3><ul>{idea.research_questions.map(q => <li key={q}>{q}</li>)}</ul><h3>Methodology</h3><IdeaSuggestionList items={idea.proposed_methodology}/><IdeaSuggestionList items={idea.suggested_techniques}/></section><section><h3>Expected contribution</h3><p>{idea.expected_contribution}</p><h3>Feasibility: {idea.feasibility_indicator}</h3><p>{idea.feasibility_explanation}</p><h3>Risks</h3><ul>{idea.limitations_and_risks.map(v => <li key={v}>{v}</li>)}</ul></section></div><div className="idea-assessment">{Object.entries(idea.assessment).filter(([key]) => key !== 'overall_score' && key !== 'overall_explanation').map(([key,value]) => { const score = value as {score:number|null;explanation:string}; return <span key={key}><b>{key.replaceAll('_',' ')}: {score.score ?? 'n/a'}</b><small>{score.explanation}</small></span> })}</div><div className="claim-comparison">{idea.supporting_references.map(ref => <blockquote key={ref.segment_id}><p>“{ref.excerpt}”</p><button className="paper-title" onClick={() => void openSource(ref.paper_id)}>{ref.paper_title}</button><small>{ref.source_type === 'analysis' ? `Analysis · ${ref.section || 'section unavailable'}` : 'Extracted paper text'} · {ref.page_number !== null ? `Page ${ref.page_number}` : 'Page unavailable'}</small></blockquote>)}</div><small className="gap-review-note">{idea.assessment.overall_explanation} {idea.evidence_strength_explanation}</small></article>)}</div> : <div className="module-empty content-card"><h2>No sufficiently supported ideas were returned</h2><p>Try selecting additional papers with searchable source text.</p></div>}</>}
    </>}{sourcePaper && <PaperSourceDialog paper={sourcePaper} onClose={() => setSourcePaper(null)}/>}
  </div>
}

function IdeaSuggestionList({ items }: { items: {description:string;provenance:string}[] }) { return items.length ? <ul>{items.map((item,index) => <li key={`${item.description}-${index}`}>{item.description} <small className="idea-provenance">{item.provenance === 'source_supported' ? 'Source supported' : 'AI suggestion'}</small></li>)}</ul> : <p>Not specified from available evidence.</p> }

function SystemReadinessPage() {
  const [result,setResult]=useState<SystemReadiness|null>(null);const [loading,setLoading]=useState(false);const [error,setError]=useState('')
  async function refresh(){setLoading(true);setError('');try{setResult(await ravenApi.systemReadiness())}catch(cause){setError(cause instanceof Error?cause.message:'Could not load deployment diagnostics.')}finally{setLoading(false)}}
  useEffect(()=>{void refresh()},[])
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">DEPLOYMENT PREFLIGHT</span><h1>System Readiness</h1><p>Authenticated, read-only checks for configuration, connectivity, dependencies and deployment requirements. No environment values or credentials are shown.</p></div><button className="button secondary" onClick={()=>void refresh()} disabled={loading}>{loading?'Checking…':'Run checks'}</button></div>{error&&<div className="api-error-banner" role="alert">{error}</div>}{loading&&!result&&<div className="content-card list-loading">Checking service configuration and bounded connectivity…</div>}{result&&<><section className="content-card readiness-summary"><span className={`workflow-status ${result.readiness==='ready'?'completed':result.readiness==='degraded'?'partial':'blocked'}`}>{result.readiness}</span><h2>{result.summary.passed} of {result.summary.total} checks passed</h2><p>{result.summary.blockers} deployment blocker{result.summary.blockers===1?'':'s'} · {result.summary.issues} item{result.summary.issues===1?'':'s'} need attention</p><small>Checked {new Date(result.checked_at).toLocaleString()}</small></section><div className="readiness-check-list">{result.checks.map(check=><article className="content-card readiness-check" key={check.name}><div><div><h2>{check.name}</h2><span className={`workflow-status ${check.status==='configured'?'completed':check.status==='not_applicable'?'available':check.status==='missing'?'partial':'blocked'}`}>{check.status.replaceAll('_',' ')}</span>{check.required&&<small className="readiness-required">Required</small>}</div><p>{check.detail}</p><small>Configuration: {check.configuration_status.replaceAll('_',' ')} · Connectivity: {check.connectivity_status.replaceAll('_',' ')}</small></div></article>)}</div><section className="content-card readiness-limitations"><h2>What these checks establish</h2><ul>{result.limitations.map(item=><li key={item}>{item}</li>)}</ul></section></>}</div>
}

function ResearchWorkflowPage({ workspaces, workspaceId, onWorkspaceChange, onNavigate }: { workspaces: Workspace[]; workspaceId: string | null; onWorkspaceChange: (id: string) => void; onNavigate: (page: Page) => void }) {
  const [data, setData] = useState<ResearchWorkflow | null>(null); const [loading, setLoading] = useState(false); const [error, setError] = useState('')
  useEffect(() => { if (!workspaceId) { setData(null); return }; let live = true; setLoading(true); setError(''); ravenApi.researchWorkflow(workspaceId).then(value => { if (live) setData(value) }).catch(cause => { if (live) setError(cause instanceof Error ? cause.message : 'Could not load research workflow.') }).finally(() => { if (live) setLoading(false) }); return () => { live = false } }, [workspaceId])
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">WORKSPACE OVERVIEW</span><h1>Research Workflow</h1><p>Readiness and history come from saved workspace records; modules never rerun automatically here.</p></div></div>{workspaces.length > 0 && <label className="field-label">Workspace<select value={workspaceId ?? ''} onChange={e => onWorkspaceChange(e.target.value)}>{workspaces.map(w => <option key={w.id} value={w.id}>{w.name}</option>)}</select></label>}{!workspaces.length && <div className="module-empty content-card"><h2>Create a workspace first</h2><p>Add research papers to begin tracking the workflow.</p></div>}{loading && <div className="content-card list-loading">Loading saved workspace activity…</div>}{error && <div className="api-error-banner" role="alert">{error}</div>}{data && <><div className="stat-grid workflow-counts">{Object.entries(data.counts).map(([key,value]) => <div className="content-card workflow-count" key={key}><b>{value}</b><span>{key.replaceAll('_',' ')}</span></div>)}</div><div className="workflow-module-list">{data.modules.map(module => <article className="content-card workflow-module" key={module.key}><div><span className={`workflow-status ${module.status}`}>{module.status.replaceAll('_',' ')}</span><h2>{module.name}</h2><p>{module.record_count} saved record{module.record_count === 1 ? '' : 's'}{module.last_activity ? ` · Updated ${new Date(module.last_activity).toLocaleString()}` : ' · No completed activity yet'}</p>{module.missing_prerequisites.map(item => <small className="workflow-prerequisite" key={item}>Prerequisite: {item}</small>)}</div><button className="button secondary" onClick={() => onNavigate(module.action as Page)}>Open module <ArrowRight size={14}/></button></article>)}</div><section className="content-card workflow-activity"><div className="card-heading"><div><span className="eyebrow">SAVED HISTORY</span><h2>Research activity</h2></div><span>{data.activity.length} events</span></div>{data.activity.length ? data.activity.map((event,index) => <div className="workflow-event" key={`${event.record_id}-${event.type}-${index}`}><span className="event-dot"/><b>{event.type}</b><span>{event.label}</span><small>{event.timestamp ? new Date(event.timestamp).toLocaleString() : 'Timestamp unavailable'}{event.status ? ` · ${event.status}` : ''}</small></div>) : <p>No activity records are available in this workspace yet.</p>}</section></>}</div>
}

const reportPreferenceSections = [
  ['research_overview','Research Overview'],['research_objective','Research Objective'],['research_scope','Research Scope'],['papers_reviewed','Papers Reviewed'],['paper_analysis_summary','Paper Analysis'],['literature_synthesis','Literature Synthesis'],['key_research_themes','Key Themes'],['research_gaps','Research Gaps'],['contradictions','Contradictions'],['research_questions','Research Questions'],['generated_ideas','Generated Ideas'],['selected_idea','Selected Idea'],['proposed_methodology','Methodology'],['proposed_architecture','System Architecture'],['implementation_plan','Implementation Plan'],['code_synthesis','Code Synthesis'],['code_verification','Code Verification'],['evidence_references','Evidence References'],['research_limitations','Limitations'],['future_directions','Future Directions'],['conclusion','Conclusion'],
] as const

function FinalReportsPage({ workspaces, workspaceId, onWorkspaceChange }: { workspaces: Workspace[]; workspaceId: string | null; onWorkspaceChange: (id: string) => void }) {
  const [history,setHistory] = useState<FinalReport[]>([]); const [current,setCurrent] = useState<FinalReport|null>(null); const [ideas,setIdeas] = useState<ResearchIdeaRecord[]>([]); const [ideaChoice,setIdeaChoice] = useState(''); const [defaultFormat,setDefaultFormat] = useState<'markdown'|'pdf'>('markdown'); const [loading,setLoading] = useState(false); const [busy,setBusy] = useState(false); const [error,setError] = useState(''); const [notice,setNotice] = useState('')
  async function reload(id:string) { const [reports,runs] = await Promise.all([ravenApi.listFinalReports(id),ravenApi.listResearchIdeas(id)]); setHistory(reports); setIdeas(runs); if (!current) setCurrent(reports[0]??null) }
  useEffect(() => { let live=true;ravenApi.getSettings().then(prefs=>{if(live)setDefaultFormat(prefs.default_report_format)}).catch(()=>undefined);return()=>{live=false} },[])
  useEffect(() => { if (!workspaceId) { setHistory([]);setCurrent(null);return };let live=true;setLoading(true);setError('');setCurrent(null);Promise.all([ravenApi.listFinalReports(workspaceId),ravenApi.listResearchIdeas(workspaceId)]).then(([reports,runs])=>{if(live){setHistory(reports);setIdeas(runs);setCurrent(reports[0]??null)}}).catch(cause=>{if(live)setError(cause instanceof Error?cause.message:'Could not load report history.')}).finally(()=>{if(live)setLoading(false)});return()=>{live=false}},[workspaceId])
  const selected = (()=>{const [runId,ideaId]=ideaChoice.split('|');return ideas.find(run=>run.id===runId)?.ideas?.find(idea=>idea.idea_id===ideaId)})()
  async function createReport(){if(!workspaceId)return;setBusy(true);setError('');setNotice('');try{const [runId,ideaId]=ideaChoice?ideaChoice.split('|'):[];const report=await ravenApi.createFinalReport(workspaceId,runId,ideaId);setCurrent(report);await reload(workspaceId);setCurrent(report);setNotice('A report draft was assembled from the workspace’s saved records. Review its sections before finalizing.')}catch(cause){setError(cause instanceof Error?cause.message:'Could not create report draft.')}finally{setBusy(false)}}
  async function finalize(){if(!workspaceId||!current)return;if(!window.confirm('Finalize this reviewed report? Finalized reports can be exported.'))return;setBusy(true);setError('');try{const report=await ravenApi.finalizeFinalReport(workspaceId,current.id);setCurrent(report);await reload(workspaceId);setCurrent(report);setNotice('Report finalized and ready to export.')}catch(cause){setError(cause instanceof Error?cause.message:'Could not finalize report.')}finally{setBusy(false)}}
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">SAVED RESEARCH SNAPSHOTS</span><h1>Final Research Reports</h1><p>Reports assemble existing records only. Creating a new draft is an explicit snapshot; source analyses are not rerun.</p></div></div>{workspaces.length>0&&<label className="field-label">Workspace<select value={workspaceId??''} onChange={e=>onWorkspaceChange(e.target.value)}>{workspaces.map(w=><option key={w.id} value={w.id}>{w.name}</option>)}</select></label>}{!workspaces.length&&<div className="module-empty content-card"><h2>Create a workspace first</h2><p>Reports are scoped to a workspace and its saved research records.</p></div>}{workspaceId&&<><section className="content-card report-create"><label className="field-label">Report scope<select value={ideaChoice} onChange={e=>setIdeaChoice(e.target.value)}><option value="">All available workspace records</option>{ideas.filter(run=>run.status==='completed').flatMap(run=>(run.ideas??[]).map(idea=><option key={`${run.id}-${idea.idea_id}`} value={`${run.id}|${idea.idea_id}`}>Selected idea: {idea.title}</option>))}</select></label><p className="module-note">{selected?'The report will include the selected saved idea and its recorded provenance.':'The report will summarize available saved records; unavailable sections will be labeled.'}</p><button className="button primary" onClick={()=>void createReport()} disabled={busy||loading}>{busy?'Preparing draft…':'Create report draft'}</button></section>{error&&<div className="api-error-banner" role="alert">{error}</div>}{notice&&<div className="success-banner" role="status">{notice}</div>}{loading&&<div className="content-card list-loading">Loading reports…</div>}{history.length>0&&<label className="field-label history-picker">Saved reports<select value={current?.id??''} onChange={e=>setCurrent(history.find(r=>r.id===e.target.value)??null)}>{history.map(r=><option key={r.id} value={r.id}>{new Date(r.created_at).toLocaleString()} · {r.status}</option>)}</select></label>}{current&&<><section className="content-card report-preview"><div className="card-heading"><div><span className="eyebrow">{current.status.toUpperCase()} · {current.sections.filter(s=>s.availability==='available').length}/{current.sections.length} SECTIONS AVAILABLE</span><h2>{current.title}</h2><p>Created {new Date(current.created_at).toLocaleString()} · source snapshot does not update automatically</p></div><span className={`workflow-status ${current.status==='finalized'?'completed':'available'}`}>{current.status}</span></div><div className="report-actions">{current.status==='draft'?<button className="button primary" onClick={()=>void finalize()} disabled={busy}>Review complete · finalize</button>:<>{(['markdown','pdf'] as const).map(format=><a key={format} className="button secondary" href={ravenApi.exportFinalReportUrl(workspaceId,current.id,format)}>{format===defaultFormat?'Download preferred format':'Download '+(format==='pdf'?'PDF':'Markdown')}</a>)}</>}</div>{current.sections.map(section=><article className="report-section" key={section.key}><div><h3>{section.title}</h3><span className={`workflow-status ${section.availability==='available'?'completed':'blocked'}`}>{section.availability}</span></div><p>{section.content}</p><small>{section.provenance}</small>{section.source_references.length>0&&<details><summary>{section.source_references.length} traceable source reference(s)</summary><ul className="report-source-list">{section.source_references.map((reference,index)=><li key={String(reference.segment_id??index)}><b>{String(reference.paper_title??'Research paper')}</b>{typeof reference.excerpt==='string'&&<blockquote>{reference.excerpt}</blockquote>}<small>{[typeof reference.section==='string'?reference.section:'',reference.page_number?`Page ${String(reference.page_number)}`:'',typeof reference.source_type==='string'?reference.source_type.replaceAll('_',' '):''].filter(Boolean).join(' · ')}</small></li>)}</ul></details>}</article>)}</section></>}</>}</div>
}

type SettingsPreferences = Omit<UserSettings,'effective_runtime_verification_enabled'|'system'>
function SettingsPage() {
  const [value,setValue]=useState<UserSettings|null>(null);const [loading,setLoading]=useState(true);const [saving,setSaving]=useState(false);const [error,setError]=useState('');const [notice,setNotice]=useState('')
  useEffect(()=>{let live=true;ravenApi.getSettings().then(data=>{if(live)setValue(data)}).catch(cause=>{if(live)setError(cause instanceof Error?cause.message:'Could not load settings.')}).finally(()=>{if(live)setLoading(false)});return()=>{live=false}},[])
  function update<K extends keyof SettingsPreferences>(key:K,next:SettingsPreferences[K]){setValue(current=>current?{...current,[key]:next}:current)}
  async function save(){if(!value)return;setSaving(true);setError('');setNotice('');try{const prefs:SettingsPreferences={default_report_format:value.default_report_format,default_verification_profile:value.default_verification_profile,preferred_framework:value.preferred_framework,runtime_verification_enabled:value.runtime_verification_enabled,report_sections:value.report_sections};setValue(await ravenApi.saveSettings(prefs));setNotice('Preferences saved to your account.')}catch(cause){setError(cause instanceof Error?cause.message:'Could not save settings.')}finally{setSaving(false)}}
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">ACCOUNT PREFERENCES</span><h1>Settings</h1><p>Research preferences are saved to your account. Server secrets remain private.</p></div></div>{loading&&<div className="content-card list-loading">Loading your settings…</div>}{error&&<div className="api-error-banner" role="alert">{error}</div>}{value&&<><section className="content-card settings-card"><h2>Research preferences</h2><div className="settings-grid"><label className="field-label">Default report format<select value={value.default_report_format} onChange={e=>update('default_report_format',e.target.value as 'markdown'|'pdf')}><option value="markdown">Markdown</option><option value="pdf">PDF</option></select></label><label className="field-label">Default verification profile<select value={value.default_verification_profile} onChange={e=>update('default_verification_profile',e.target.value as UserSettings['default_verification_profile'])}><option value="syntax_only">Syntax only</option><option value="basic_python">Basic Python</option><option value="unit_tests">Unit tests</option><option value="research_implementation">Research implementation</option></select></label><label className="field-label">Preferred implementation framework<select value={value.preferred_framework} onChange={e=>update('preferred_framework',e.target.value)}>{['auto','numpy','pandas','scikit-learn','pytorch','tensorflow','fastapi','none'].map(f=><option key={f} value={f}>{f}</option>)}</select></label></div><h3>Report sections</h3><div className="report-preference-grid">{reportPreferenceSections.map(([key,label])=><label key={key}><input type="checkbox" checked={value.report_sections.includes(key)} onChange={e=>update('report_sections',e.target.checked?[...value.report_sections,key]:value.report_sections.filter(item=>item!==key))}/>{label}</label>)}</div></section><section className="content-card settings-card"><h2>Verification preferences</h2><label className="setting-toggle"><input type="checkbox" checked={value.runtime_verification_enabled} onChange={e=>update('runtime_verification_enabled',e.target.checked)}/><span><b>Allow runtime verification requests</b><small>This preference does not enable the server sandbox. Server configuration and the supported isolated Docker sandbox remain required; runtime execution stays fail-closed when unavailable.</small></span></label><p><b>Effective runtime availability:</b> {value.effective_runtime_verification_enabled?'Enabled by user preference and server configuration':'Unavailable or disabled'} · {value.system.sandbox_status.replaceAll('_',' ')}</p><div className="verification-summary-grid">{Object.entries(value.system.sandbox_limits).map(([key,limit])=><div key={key}><b>{key.replaceAll('_',' ')}</b><span>{limit}</span></div>)}</div></section><section className="content-card settings-card"><h2>AI and system availability</h2><div className="settings-grid"><div><b>AI provider</b><p>{value.system.ai_provider} · {value.system.ai_configured?'configured':'missing configuration'}</p></div><div><b>Embedding provider</b><p>{value.system.embedding_provider} · {value.system.embedding_configured?'configured':'missing configuration'}</p></div><div><b>Verification sandbox</b><p>{value.system.sandbox_status.replaceAll('_',' ')}</p></div></div>{value.system.missing_prerequisites.length>0&&<><h3>Prerequisites to configure</h3><ul>{value.system.missing_prerequisites.map(item=><li key={item}>{item}</li>)}</ul></>}<p className="module-note">Provider credentials, tokens, endpoint URLs, and private server values are not returned by this page.</p></section><div className="settings-save-row"><button className="button primary" disabled={saving||value.report_sections.length===0} onClick={()=>void save()}>{saving?'Saving…':'Save preferences'}</button>{notice&&<span role="status">{notice}</span>}{value.report_sections.length===0&&<small>Select at least one report section.</small>}</div></>}</div>
}

function ModulePage({ page, query }: { page: Page; query: string }) {
  const isSearch = page === 'Semantic Search'
  return <div className="module-page"><div className="module-title-row"><div><span className="eyebrow">RAVEN WORKSPACE</span><h1>{page}</h1><p>{descriptions[page]}</p></div></div>
    {isSearch && <label className="module-search"><Search size={19} /><input value={query} readOnly placeholder="Semantic search becomes available when a paper library is connected" /><kbd>⌘ K</kbd></label>}
    <div className="module-empty content-card"><div className="module-empty-icon"><BookOpen size={22} /></div><h2>{page} will take shape here</h2><p>{`${descriptions[page]} This module is part of the RAVEN workflow; it needs the research backend and connected data before it can return real results.`}</p><span className="module-ready"><span /> AWAITING RESEARCH DATA</span></div>
    <p className="module-note"><LockKeyhole size={14} /> RAVEN does not display generated analysis until a real research source and service are connected.</p>
  </div>
}
