import { type FormEvent, useState } from 'react'
import { ArrowLeft, ArrowRight, BookOpenCheck, LockKeyhole, SearchCheck, Sparkles } from 'lucide-react'
import { ApiError, ravenApi } from './api'
import { RavenLogo } from './RavenLogo'
import type { User } from './api'

export default function AuthPage({ onAuthenticated, onBack }: { onAuthenticated: (user: User) => void; onBack: () => void }) {
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      const user = mode === 'register'
        ? await ravenApi.register(email.trim(), password)
        : await ravenApi.login(email.trim(), password)
      onAuthenticated(user)
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Unable to authenticate right now.')
    } finally {
      setBusy(false)
    }
  }

  return <main className="auth-page">
    <header className="auth-topbar"><RavenLogo /><button className="auth-back" onClick={onBack}><ArrowLeft size={15} /> Back to RAVEN</button></header>
    <div className="auth-layout">
      <aside className="auth-story">
        <span className="auth-kicker"><Sparkles size={14} /> EVIDENCE-LED RESEARCH</span>
        <h1>Make your literature <em>work together.</em></h1>
        <p>Bring papers, findings, and research questions into one focused workspace. Keep each insight connected to its source.</p>
        <div className="auth-feature-list"><div><BookOpenCheck size={17} /><span><b>One connected library</b><small>Organize research by project and topic.</small></span></div><div><SearchCheck size={17} /><span><b>Traceable discovery</b><small>Review outputs alongside source evidence.</small></span></div></div>
        <div className="auth-story-mark" aria-hidden="true"><div className="auth-orbit auth-orbit-a"/><div className="auth-orbit auth-orbit-b"/><span><RavenLogo symbolOnly /></span><i className="auth-node auth-node-a"/><i className="auth-node auth-node-b"/><i className="auth-node auth-node-c"/></div>
      </aside>
      <section className="auth-card" aria-labelledby="auth-title">
        <div className="auth-card-brand"><RavenLogo /></div>
        <span className="eyebrow auth-eyebrow">YOUR RESEARCH WORKSPACE</span>
        <h2 id="auth-title">{mode === 'login' ? 'Welcome back.' : 'Start your research.'}</h2>
        <p className="auth-intro">{mode === 'login' ? 'Sign in to continue to your research.' : 'Create an account to keep your workspaces connected.'}</p>
        <form onSubmit={submit} className="auth-form">
          <label className="field-label">Email address<input type="email" autoComplete="email" maxLength={254} value={email} onChange={event => setEmail(event.target.value)} placeholder="you@example.com" required /></label>
          <label className="field-label">Password<input type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} minLength={mode === 'register' ? 12 : undefined} maxLength={128} value={password} onChange={event => setPassword(event.target.value)} placeholder={mode === 'register' ? 'At least 12 characters' : 'Enter your password'} required /></label>
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="button primary auth-submit" type="submit" disabled={busy}>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'} {!busy && <ArrowRight size={15} />}</button>
        </form>
        <p className="auth-switch">{mode === 'login' ? 'New to RAVEN?' : 'Already have an account?'} <button onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError('') }}>{mode === 'login' ? 'Create an account' : 'Sign in'}</button></p>
        <p className="auth-security"><LockKeyhole size={13} /> Your session uses a secure, HTTP-only cookie.</p>
      </section>
    </div>
    <p className="auth-footer">From Research Papers to Research Discovery.</p>
  </main>
}
