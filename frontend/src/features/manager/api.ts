import { request, writeApi, type Booking, type Page, type ResourceDetail } from '../../lib/api'

export type ManagerResource = ResourceDetail & { is_active: boolean }
export type ScheduleRow = ManagerResource['weekly_schedule'][number]
export type ResourcePayload = Omit<ManagerResource, 'id' | 'weekly_schedule'>

export const managerSlotStates = ['AVAILABLE', 'HELD', 'BOOKED', 'CLOSED', 'UNAVAILABLE'] as const
export type ManagerSlotState = (typeof managerSlotStates)[number]
export interface ManagerSlot {
  id: string
  resource_id: string
  starts_at: string
  ends_at: string
  is_open: boolean
  is_scheduled: boolean
  booking_id: string | null
  state: ManagerSlotState
}
export interface CalendarRow {
  id: string
  name: string
  is_active: boolean
  slots: ManagerSlot[]
}
export interface ManagerCalendar {
  start_date: string
  end_date: string
  server_now: string
  resources: CalendarRow[]
}
export interface ManagerStats {
  start_date: string
  end_date: string
  confirmed: number
  cancelled: number
  active_resources: number
  open_slots: number
  occupied_slots: number
  occupancy_rate: string | null
  booking_conflicts: number
}
export const eventLabels = {
  HOLD_CREATED: 'Blocage créé',
  HOLD_CANCELLED: 'Blocage annulé',
  HOLD_EXPIRED: 'Blocage expiré',
  HOLD_ATTACHED: 'Blocage rattaché',
  HOLD_CONFLICT: 'Conflit de réservation',
  BOOKING_CONFIRMED: 'Réservation confirmée',
  BOOKING_CANCELLED: 'Réservation annulée',
  BOOKING_COMPLETED: 'Réservation terminée',
  RESOURCE_CREATED: 'Ressource créée',
  RESOURCE_UPDATED: 'Ressource modifiée',
  SCHEDULE_UPDATED: 'Horaires modifiés',
  SLOT_CLOSED: 'Créneau fermé',
  SLOT_OPENED: 'Créneau rouvert',
} as const
export interface AuditEvent {
  id: string
  type: string
  actor_id: number | null
  slot_id: string | null
  booking_id: string | null
  resource_id: string | null
  result: string
  correlation_id: string
  created_at: string
}
export type ManagerBooking = Booking & { client_id: number; client_name: string; client_email: string }
export type ManagerBookingDetail = ManagerBooking & { history: AuditEvent[] }

function get<T>(path: string, params?: URLSearchParams, signal?: AbortSignal) {
  return request<T>('/manager/' + path + (params?.size ? '?' + params : ''), { signal })
}

function scope(collection: string, id: string) {
  return '/manager/' + collection + '/' + encodeURIComponent(id) + '/'
}

export const managerApi = {
  stats: (params: URLSearchParams, signal?: AbortSignal) => get<ManagerStats>('stats/', params, signal),
  resources: (params: URLSearchParams, signal?: AbortSignal) => get<Page<ManagerResource>>('resources/', params, signal),
  resource: (id: string, signal?: AbortSignal) => request<ManagerResource>(scope('resources', id), { signal }),
  createResource: (payload: ResourcePayload) => writeApi<ManagerResource>('/manager/resources/', 'POST', payload),
  updateResource: (id: string, payload: Partial<ResourcePayload>) =>
    writeApi<ManagerResource>(scope('resources', id), 'PATCH', payload),
  updateSchedule: (id: string, rows: ScheduleRow[]) =>
    writeApi<{ weekly_schedule: ScheduleRow[]; slots_created: number }>(scope('resources', id) + 'schedule/', 'PUT', { weekly_schedule: rows }),
  calendar: (params: URLSearchParams, signal?: AbortSignal) => get<ManagerCalendar>('calendar/', params, signal),
  updateSlot: (id: string, open: boolean) =>
    writeApi<ManagerSlot>(scope('slots', id) + (open ? 'open/' : 'close/'), 'POST'),
  bookings: (params: URLSearchParams, signal?: AbortSignal) => get<Page<ManagerBooking>>('bookings/', params, signal),
  booking: (id: string, signal?: AbortSignal) => request<ManagerBookingDetail>(scope('bookings', id), { signal }),
  cancelBooking: (id: string, reason: string) => writeApi<Booking>(scope('bookings', id) + 'cancel/', 'POST', { reason }),
  audit: (params: URLSearchParams, signal?: AbortSignal) => get<Page<AuditEvent>>('audit/', params, signal),
}

export type ResourceOption = Pick<ManagerResource, 'id' | 'name' | 'is_active'>
export async function resourceOptions(signal?: AbortSignal) {
  const options: ResourceOption[] = []
  let page = 1
  for (;;) {
    const response = await managerApi.resources(new URLSearchParams({ page: String(page), page_size: '50' }), signal)
    options.push(...response.results.map(({ id, name, is_active }) => ({ id, name, is_active })))
    if (!response.next) return options
    page++
  }
}
