import { useState, type FormEvent } from 'react'
import { loginUser, registerUser, type UserProfile, type UserRole } from '../lib/api'

interface AuthPanelProps {
  user: UserProfile | null
  onAuthenticated: (user: UserProfile) => void
  onLogout: () => void
  onClose?: () => void
}

const ROLES: Array<{ value: UserRole; label: string }> = [
  { value: 'producer', label: 'Content Producer / Editor' },
  { value: 'rights_officer', label: 'Rights / Clearance Officer' },
  { value: 'audience_analyst', label: 'Audience / Social Analyst' },
  { value: 'admin', label: 'Administrator (initial bootstrap)' },
]

export function AuthPanel({ user, onAuthenticated, onLogout, onClose }: AuthPanelProps) {
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [role, setRole] = useState<UserRole>('producer')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setLoading(true)
    try {
      const res =
        mode === 'login'
          ? await loginUser({ email, password })
          : await registerUser({ email, password, full_name: fullName, role })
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
            onClick={() => setMode('login')}
          >
            Sign in
          </button>
          <button
            type="button"
            className={mode === 'register' ? 'active' : ''}
            onClick={() => setMode('register')}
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
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Minimum 8 characters"
          />
        </label>

        {mode === 'register' && (
          <label className="field">
            <span>Role</span>
            <select value={role} onChange={(e) => setRole(e.target.value as UserRole)}>
              {ROLES.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>
        )}

        {error && <p className="alert-error">{error}</p>}

        <div className="button-row">
          <button className="primary-button" type="submit" disabled={loading}>
            {loading ? 'Authenticating...' : mode === 'login' ? 'Sign in' : 'Create account'}
          </button>
        </div>
      </form>
    </div>
  )
}
