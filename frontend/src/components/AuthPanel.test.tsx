import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthPanel } from './AuthPanel'
import { loginUser, registerUser } from '../lib/api'

vi.mock('../lib/api', () => ({
  loginUser: vi.fn(),
  registerUser: vi.fn(),
}))

beforeEach(() => vi.clearAllMocks())
afterEach(() => cleanup())

describe('AuthPanel validation and API errors', () => {
  it('uses the backend registration length limits without adding OTP fields', () => {
    render(
      <AuthPanel
        user={null}
        onAuthenticated={vi.fn()}
        onLogout={vi.fn()}
        initialMode="register"
      />,
    )

    expect(screen.getByLabelText('Full name')).toHaveProperty('maxLength', 255)
    expect(screen.getByLabelText('Email')).toHaveProperty('type', 'email')
    expect(screen.getByLabelText('Email')).toHaveProperty('maxLength', 254)
    expect(screen.getByLabelText('Password')).toHaveProperty('minLength', 8)
    expect(screen.getByLabelText('Password')).toHaveProperty('maxLength', 128)
    expect(screen.queryByText(/verification code|otp/i)).not.toBeInTheDocument()
  })

  it('rejects whitespace-only registration names before calling the API', async () => {
    const authenticated = vi.fn()
    render(
      <AuthPanel
        user={null}
        onAuthenticated={authenticated}
        onLogout={vi.fn()}
        initialMode="register"
      />,
    )

    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: '   ' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'producer@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
    fireEvent.submit(screen.getByRole('button', { name: 'Create account' }).closest('form')!)

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Full name must contain at least 2 non-space characters.',
    )
    expect(registerUser).not.toHaveBeenCalled()
    expect(authenticated).not.toHaveBeenCalled()
  })

  it('shows backend duplicate-account and invalid-credential errors', async () => {
    vi.mocked(registerUser).mockRejectedValueOnce(
      new Error('An account with this email already exists.'),
    )
    const registration = render(
      <AuthPanel
        user={null}
        onAuthenticated={vi.fn()}
        onLogout={vi.fn()}
        initialMode="register"
      />,
    )

    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Media Producer' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'producer@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
    fireEvent.submit(screen.getByRole('button', { name: 'Create account' }).closest('form')!)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'An account with this email already exists.',
    )

    registration.unmount()
    vi.mocked(loginUser).mockRejectedValueOnce(new Error('Invalid email or password.'))
    render(
      <AuthPanel
        user={null}
        onAuthenticated={vi.fn()}
        onLogout={vi.fn()}
        initialMode="login"
      />,
    )
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'producer@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
    fireEvent.submit(screen.getByLabelText('Email').closest('form')!)
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid email or password.')
  })
})
