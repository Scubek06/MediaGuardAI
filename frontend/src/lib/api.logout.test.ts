// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, logoutUser } from './api'

const ACCESS_TOKEN_KEY = 'mediaguard_access_token'
const REFRESH_TOKEN_KEY = 'mediaguard_refresh_token'

describe('logoutUser', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    localStorage.clear()
    vi.unstubAllGlobals()
  })

  it('posts the stored refresh token to the existing logout endpoint and clears credentials', async () => {
    const refreshToken = 'opaque-refresh-token'
    localStorage.setItem(ACCESS_TOKEN_KEY, 'access-token')
    localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken)
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Signed out.' }), { status: 200 }),
    )

    await logoutUser()

    const [url, request] = vi.mocked(fetch).mock.calls[0]
    expect(String(url)).toMatch(/\/auth\/logout$/)
    expect(request?.method).toBe('POST')
    expect(JSON.parse(String(request?.body))).toEqual({ refresh_token: refreshToken })
    expect(localStorage.getItem(ACCESS_TOKEN_KEY)).toBeNull()
    expect(localStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull()
  })

  it('keeps credentials cleared when the backend returns an error', async () => {
    localStorage.setItem(ACCESS_TOKEN_KEY, 'access-token')
    localStorage.setItem(REFRESH_TOKEN_KEY, 'opaque-refresh-token')
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'Logout unavailable' }), { status: 503 }),
    )

    await expect(logoutUser()).rejects.toBeInstanceOf(ApiError)
    expect(localStorage.getItem(ACCESS_TOKEN_KEY)).toBeNull()
    expect(localStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull()
  })

  it('keeps credentials cleared when the network request rejects', async () => {
    localStorage.setItem(ACCESS_TOKEN_KEY, 'access-token')
    localStorage.setItem(REFRESH_TOKEN_KEY, 'opaque-refresh-token')
    vi.mocked(fetch).mockRejectedValueOnce(new TypeError('Network unavailable'))

    await expect(logoutUser()).rejects.toThrow('Network unavailable')
    expect(localStorage.getItem(ACCESS_TOKEN_KEY)).toBeNull()
    expect(localStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull()
  })
})
