export interface Shift {
  finished?: boolean
  avatar?: string | null
  speciality?: string | null
  id: number
  status?: 'planned' | 'signed' | 'covered'
  team?: {
    assistant_required?: boolean | null
    planned_avatar?: string
    actual_avatar?: string
    planned: string | null
    actual: string | null
  }
  doctor: string | null
  room: string | null
  day: string
  type: string | null
}

export const positions = {
  assistant: 'Ассистент',
  doctor: 'Врач',
  head_nurse: 'Старшая медсестра',
}
export type Position = keyof typeof positions
export interface Employee {
  avatar?: string | null
  id: number
  name: string | null
  roles: Position[]
}

export type Job = { id?: number; role: Position; speciality: string; alias: string }
export interface StaffRecord {
  version?: number
  avatar?: string | null
  jobs: Job[]
  id: number | null
  name: string | null
  phone: string | null
  speciality: string | null
  roles: Position[]
  active: boolean
  self: boolean
}

export interface Profile {
  worker_id: number
  today: string
  avatar?: string | null
  can_take_shifts: boolean
  can_manage_roles: boolean
  can_view_team: boolean
  roles: Position[]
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

export async function request<T>(path: string, body?: object, timeout = 15000): Promise<T> {
  const response = await fetch('/api/' + path, {
    method: body ? 'POST' : 'GET',
    headers: body ? { 'Content-Type': 'application/json', 'X-Clinic-Flow': '1' } : {},
    body: JSON.stringify(body),
    cache: 'no-store',
    signal: AbortSignal.timeout(timeout),
  })
  if (!response.ok) throw new ApiError(response.status)
  return response.json()
}

export interface ActiveSlot {
  day: string
  slot: string | null
  assistant: boolean
  manager: boolean
  current: { avatar?: string; id: number; name: string } | null
  free: { assistant_required?: boolean; avatar?: string; shift_id: number; label: string }[]
  branches: { id: number; name: string }[]
  rooms: { id: number; name: string }[]
  doctors: { avatar?: string; id: number; name: string }[]
  slots: { id: number; name: string; occupied: boolean }[]
}

export const api = {
  slot: () => request<ActiveSlot>('shifts'),
  changeSlot: (data: object) => request('shifts', data),
  directory: () => request<StaffRecord[]>('staff/directory?include_archived=true'),
  save: (row: StaffRecord) =>
    request('staff/directory' + (row.id === null ? '' : '/' + row.id), {
      version: row.version,
      jobs: row.jobs,
      name: row.name,
      phone: row.phone,
      speciality: row.speciality ?? '',
      roles: row.roles,
    }),
  toggle: (row: StaffRecord) =>
    request(`staff/directory/${row.id}/toggle?active=${!row.active}&version=${row.version}`, {}),
  staff: () => request<Employee[]>('staff'),
  assign: (id: number, roles: Position[], expected: Position[]) =>
    request<Position[]>(`staff/${id}/roles`, { roles, expected }),
  async profile() {
    try {
      return await request<Profile>('auth/me')
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return null
      throw error
    }
  },
  logout: (all = false) => request(all ? 'auth/sessions/all/revoke' : 'auth/logout', {}),
}

export type Section = { id: number; title: string; articles: { id: number; title: string }[] }
export type Article = {
  id?: number
  title: string
  section_id: number
  version?: string
  items: { id?: number; title?: string; text?: string; extra?: string; item_number?: string }[]
  files: { id: string; name: string; mime: string; indexed?: boolean | null }[]
}

export const knowledge = {
  sections: () => request<Section[]>('knowledge'),
  createSection: (title: string) => request('knowledge/sections', { title }),
  read: (id: number) => request<Article>(`knowledge/articles/${id}`),
  save: (article: Article) => request<{ id: number }>('knowledge/articles', article),
  async upload(id: number, file: File) {
    const response = await fetch(
      `/api/knowledge/articles/${id}/files?name=${encodeURIComponent(file.name)}`,
      {
        method: 'POST',
        headers: { 'X-Clinic-Flow': '1' },
        body: file,
      },
    )
    if (!response.ok) throw new ApiError(response.status)
  },
}
