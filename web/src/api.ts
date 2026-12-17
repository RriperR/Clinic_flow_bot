export interface Shift {
  doctor: string | null
  room: string | null
  day: string
  type: string | null
}

export interface Profile {
  name: string | null
  role: string | null
  week: number
  month: number
  shifts: Shift[]
}

export class ApiError extends Error {
  constructor(readonly status: number) {
    super(`HTTP ${status}`)
  }
}

async function request<T>(path: string, body?: object): Promise<T> {
  const response = await fetch('/api/auth/' + path, {
    method: body ? 'POST' : 'GET',
    headers: body ? { 'Content-Type': 'application/json', 'X-Clinic-Flow': '1' } : {},
    body: JSON.stringify(body),
    cache: 'no-store',
    signal: AbortSignal.timeout(15000),
  })
  if (!response.ok) throw new ApiError(response.status)
  return response.json()
}

export const api = {
  async profile() {
    try {
      return await request<Profile>('me')
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return null
      throw error
    }
  },
  send: (phone: string) => request<{ challenge: string }>('request', { phone }),
  verify: (challenge: string, code: string) => request('verify', { challenge, code }),
  logout: () => request('logout', {}),
}
