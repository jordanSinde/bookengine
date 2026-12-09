export interface Page<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

export const resourceTypes = ['MEETING_ROOM', 'PRIVATE_COWORKING', 'SPORTS_FIELD', 'EVENT_SPACE'] as const
export type ResourceType = (typeof resourceTypes)[number]
export interface Resource {
  id: string
  name: string
  slug: string
  type: ResourceType
  description: string
  location: string
  capacity: number
  price_xaf: number
  equipment: string[]
  images: { path: string; alt: string; position: number }[]
}
export interface ResourceDetail extends Resource {
  weekly_schedule: { weekday: number; start_hour: number; end_hour: number }[]
}
export type SlotState = 'AVAILABLE' | 'HELD' | 'BOOKED' | 'UNAVAILABLE'
export interface Slot {
  id: string
  starts_at: string
  ends_at: string
  state: SlotState
  price_xaf: number
  is_mine: boolean
}
interface ScheduledItem {
  id: string
  slot_id: string
  resource_id: string
  resource_name: string
  starts_at: string
  ends_at: string
  price_xaf: number
}
export interface Hold extends ScheduledItem {
  status: 'HELD' | 'EXPIRED' | 'CANCELLED' | 'CONSUMED'
  expires_at: string
  server_now: string
  booking_id: string | null
}
export type BookingState = 'CONFIRMED' | 'COMPLETED' | 'CANCELLED'
export interface Booking extends ScheduledItem {
  status: BookingState
  reference: string
  created_at: string
  cancelled_at: string | null
  cancellation_reason: string
  can_cancel: boolean
}
export interface User {
  id: number
  name: string
  email: string
  role: 'CLIENT' | 'MANAGER'
}
interface SignedIn extends User {
  hold_transfer?: { status: 'ATTACHED' | 'ACCOUNT_HOLD_KEPT'; hold_id: string }
}
export interface TimedHold {
  hold: Hold
  observedAt: number
}
type ErrorBody = {
  code?: string
  message?: string
  fields?: Record<string, string | string[]>
  hold_id?: string
}

export class ApiError extends Error {
  constructor(public status: number, public body: ErrorBody = {}) {
    super(body.message || (status >= 500 || status === 0
      ? 'Le service est momentanément inaccessible.'
      : 'Cette action n’a pas pu aboutir.'))
    this.name = 'ApiError'
  }
  get code() { return this.body.code }
}

export function messageFor(error: unknown) {
  if (error instanceof ApiError && error.status === 0 && !navigator.onLine) {
    return 'Vous êtes hors connexion. Réessayez lorsque le réseau sera de retour.'
  }
  return error instanceof ApiError ? error.message : 'Une erreur est survenue. Réessayez.'
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch('/api/v1' + path, {
      credentials: 'same-origin',
      ...options,
      headers: { Accept: 'application/json', ...options.headers },
    })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new ApiError(0)
  }
  if (response.status === 204) return undefined as T
  const body = await response.json().catch(() => null)
  if (!response.ok || body === null) throw new ApiError(response.ok ? 502 : response.status, body ?? {})
  return body as T
}

let bootstrap: Promise<string> | undefined

function ensureSession() {
  bootstrap ??= request<{ csrf_token: string }>('/auth/csrf/')
    .then(({ csrf_token }) => csrf_token)
    .catch((error) => {
      bootstrap = undefined
      throw error
    })
  return bootstrap
}

function csrfFromCookie() {
  return document.cookie.split('; ').find((part) => part.startsWith('csrftoken='))?.slice(10)
}

async function withSession<T>(action: (token: string) => Promise<T>) {
  for (let attempt = 0; ; attempt += 1) {
    const token = await ensureSession()
    try {
      return await action(csrfFromCookie() ?? token)
    } catch (error) {
      if (!(error instanceof ApiError) || attempt || error.code !== 'SESSION_REQUIRED') throw error
      bootstrap = undefined
    }
  }
}

export function writeApi<T>(path: string, method: 'POST' | 'PATCH' | 'PUT', payload: unknown = {}, key?: string) {
  return withSession((token) => request<T>(path, {
    method,
    headers: {
      'Content-Type': 'application/json',
      'X-CSRFToken': token,
      ...(key ? { 'Idempotency-Key': key } : {}),
    },
    body: JSON.stringify(payload),
  }))
}

function post<T>(path: string, payload: unknown = {}, key?: string) {
  return writeApi<T>(path, 'POST', payload, key)
}

function timed(hold: Hold): TimedHold {
  return { hold, observedAt: performance.now() }
}

function scoped(prefix: string, id: string) {
  return prefix + encodeURIComponent(id) + '/'
}

export const api = {
  resources: (params = '', signal?: AbortSignal) =>
    request<Page<Resource>>('/resources/' + (params ? '?' + params : ''), { signal }),
  resource: (id: string, signal?: AbortSignal) =>
    request<ResourceDetail>(scoped('/resources/', id), { signal }),
  slots: (id: string, day: string, signal?: AbortSignal) =>
    request<{ slots: Slot[]; server_now: string }>(
      scoped('/resources/', id) + 'slots/?date=' + encodeURIComponent(day), { signal },
    ),
  me: async (signal?: AbortSignal) => {
    try {
      return await request<User>('/auth/me/', { signal })
    } catch (error) {
      if (error instanceof ApiError && error.code === 'AUTH_REQUIRED') return null
      throw error
    }
  },
  signIn: (data: { email: string; password: string; name?: string }, register: boolean) =>
    post<SignedIn>(register ? '/auth/register/' : '/auth/login/', data),
  signOut: async () => {
    await post<void>('/auth/logout/')
    bootstrap = undefined
  },
  currentHold: (signal?: AbortSignal) => withSession(async () => {
    const { hold } = await request<{ hold: Hold | null }>('/holds/current/', { signal, cache: 'no-store' })
    return hold ? timed(hold) : null
  }),
  hold: (id: string, signal?: AbortSignal) => withSession(async () =>
    timed(await request<Hold>(scoped('/holds/', id), { signal, cache: 'no-store' })),
  ),
  createHold: (slot: Slot, capacity: number | undefined) =>
    post<Hold>('/holds/', { slot_id: slot.id, capacity }).then(timed),
  cancelHold: (id: string) => post<Hold>(scoped('/holds/', id) + 'cancel/'),
  confirm: (id: string, key: string) => post<Booking>('/bookings/confirm/', { hold_id: id }, key),
  bookings: (status: BookingState, page: number, signal?: AbortSignal) =>
    request<Page<Booking>>('/bookings/?status=' + status + '&page=' + page, { signal }),
  booking: (id: string, signal?: AbortSignal) =>
    request<Booking>(scoped('/bookings/', id), { signal }),
  cancelBooking: (id: string) => post<Booking>(scoped('/bookings/', id) + 'cancel/'),
}
