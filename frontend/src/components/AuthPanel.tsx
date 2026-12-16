import { useState, type FormEvent } from 'react'
import { loginUser, registerUser, type UserProfile } from '../lib/api'

interface AuthPanelProps {
  user: UserProfile | null
  onAuthenticated: (user: UserProfile) => void
  onLogout: () => void
  onClose?: () => void
  initialMode?: 'login' | 'register'
  onModeChange?: (mode: 'login' | 'register') => void
}

export function AuthPanel({
  user,
  onAuthenticated,
  onLogout,
  onClose,
  initialMode = 'login',
  onModeChange,
}: AuthPanelProps) {
  const [mode, setMode] = useState<'login' | 'register'>(initialMode)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    if (mode === 'register' && fullName.trim().length < 2) {
      setError('Full name must contain at least 2 non-space characters.')
      return
    }
    setLoading(true)
    try {
      const res =
        mode === 'login'
          ? await loginUser({ email: email.trim(), password })
          : await registerUser({
              email: email.trim(),
              password,
              full_name: fullName.trim(),
              role: 'producer',
            })
      onAuthenticated(res.user)
      onClose?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed')
    } finally {
      setLoading(false)
    }
  }

  if (user) {
    return (
      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">ACTIVE SESSION</p>
            <h3>{user.full_name}</h3>
          </div>
          <span className="badge badge-sage">{user.role.replace('_', ' ')}</span>
        </div>
        <p className="muted-copy">
          Signed in as <strong>{user.email}</strong>. Project data is isolated by ownership and
          role-based access control.
        </p>
        <div className="button-row">
          <button className="secondary-button" type="button" onClick={onLogout}>
            Sign out
          </button>
          {onClose && (
            <button className="primary-button" type="button" onClick={onClose}>
              Return to workspace
            </button>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="panel-card">
      <div className="panel-header">
        <div>
          <p className="eyebrow">AUTHENTICATION &amp; RBAC</p>
          <h3>{mode === 'login' ? 'Sign in to MediaGuard AI' : 'Create a platform account'}</h3>
        </div>
        <div className="tab-pills">
          <button
            type="button"
            className={mode === 'login' ? 'active' : ''}
            onClick={() => {
              setMode('login')
              onModeChange?.('login')
            }}
          >
            Sign in
          </button>
          <button
            type="button"
            className={mode === 'register' ? 'active' : ''}
            onClick={() => {
              setMode('register')
              onModeChange?.('register')
            }}
          >
            Register
          </button>
        </div>
      </div>

      <form className="form-grid" onSubmit={handleSubmit}>
        {mode === 'register' && (
          <label className="field">
            <span>Full name</span>
            <input
              type="text"
              required
              minLength={2}
              maxLength={255}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Dr. Raghu Nangunuri"
            />
          </label>
        )}

        <label className="field">
          <span>Email</span>
          <input
            type="email"
            required
            maxLength={254}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="officer@mediaguard.ai"
          />
        </label>

        <label className="field">
          <span>Password</span>
          <input
            type="password"
            required
            minLength={mode === 'register' ? 8 : 1}
            maxLength={128}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Minimum 8 characters"
          />
        </label>

        {error && <p className="alert-error" id="auth-error" role="alert">{error}</p>}

        <div className="button-row">
          <button className="primary-button" type="submit" disabled={loading}>
            {loading ? 'Authenticating...' : mode === 'login' ? 'Sign in' : 'Create account'}
          </button>
        </div>
      </form>
    </div>
  )
}
