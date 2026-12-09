import type { Hold, ResourceType, TimedHold } from './api'

const zone = 'Africa/Douala'
const dayFormatter = new Intl.DateTimeFormat('sv-SE', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit' })
const dateFormatter = new Intl.DateTimeFormat('fr-FR', { timeZone: zone, weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
const timeFormatter = new Intl.DateTimeFormat('fr-FR', { timeZone: zone, hour: '2-digit', minute: '2-digit' })
const currency = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'XAF', maximumFractionDigits: 0 })

export const today = () => dayFormatter.format(new Date())
export const dayOf = (iso: string) => dayFormatter.format(new Date(iso))
export function shiftDay(day: string, offset: number) {
  const instant = new Date(day + 'T12:00:00Z')
  instant.setUTCDate(instant.getUTCDate() + offset)
  return instant.toISOString().slice(0, 10)
}
export const lastDay = () => shiftDay(today(), 29)
export const validDay = (day: string) => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || day < today() || day > lastDay()) return false
  return Number.isFinite(Date.parse(day + 'T12:00:00Z')) && shiftDay(day, 0) === day
}
export const timeLabel = (iso: string) => timeFormatter.format(new Date(iso))
export const dateLabel = (iso: string) => dateFormatter.format(new Date(iso.length === 10 ? iso + 'T12:00:00Z' : iso))
export const hoursLabel = (start: string, end: string) => timeLabel(start) + ' – ' + timeLabel(end)
export const money = (amount: number) => currency.format(amount)
export const hourValue = (hour: number) => String(hour).padStart(2, '0') + ':00'
export const weekdays = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche']
export const typeLabels: Record<ResourceType, string> = {
  MEETING_ROOM: 'Salle de réunion', PRIVATE_COWORKING: 'Coworking privatif',
  SPORTS_FIELD: 'Terrain sportif', EVENT_SPACE: 'Espace événementiel',
}
export const equipmentLabels: Record<string, string> = {
  wifi: 'Wi-Fi', ecran: 'Écran', tableau: 'Tableau', prises: 'Prises', climatisation: 'Climatisation',
  vestiaires: 'Vestiaires', eclairage: 'Éclairage', parking: 'Parking', sonorisation: 'Sonorisation',
  projecteur: 'Projecteur',
}
export const equipmentLabel = (value: string) => equipmentLabels[value] ?? value.replaceAll('-', ' ')
export const calendarPath = (hold: Hold) => '/resources/' + hold.resource_id + '/book?date=' + dayOf(hold.starts_at)
export const checkoutPath = (id: string) => '/checkout/' + id
export const signInPath = (next: string) => '/auth?next=' + encodeURIComponent(next)

const entityId = '[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}'
const checkoutPattern = new RegExp('^/checkout/(' + entityId + ')$', 'i')
const bookingsPattern = new RegExp('^/bookings(?:/' + entityId + '(?:/success)?)?$', 'i')
const managerPattern = new RegExp('^/manager(?:/(?:calendar|audit|resources(?:/(?:new|' + entityId + '))?|bookings(?:/' + entityId + ')?))?$', 'i')
export function safeNext(value: string | null) {
  if (!value) return null
  if (value === '/lab') return value
  if (checkoutPattern.test(value)) return value
  if ((bookingsPattern.test(value.split('?')[0]) || managerPattern.test(value.split('?')[0])) && !/[\\#]/.test(value)) return value
  return null
}
export const checkoutIdIn = (path: string | null) => checkoutPattern.exec(path ?? '')?.[1]

export function remainingTime(sample: TimedHold, now = performance.now()) {
  if (sample.hold.status !== 'HELD') return 0
  return Math.max(0, Date.parse(sample.hold.expires_at) - Date.parse(sample.hold.server_now) - (now - sample.observedAt))
}

const confirmationKeys = new Map<string, string>()

export function confirmationKey(id: string) {
  const storageKey = 'bookengine.confirm.' + id
  let key = confirmationKeys.get(id)
  if (!key) {
    try { key = sessionStorage.getItem(storageKey) ?? undefined } catch { /* Storage may be disabled. */ }
  }
  key ??= crypto.randomUUID()
  confirmationKeys.set(id, key)
  try { sessionStorage.setItem(storageKey, key) } catch { /* The in-memory key is still available. */ }
  return key
}
export function clearConfirmationKey(id: string) {
  confirmationKeys.delete(id)
  try { sessionStorage.removeItem('bookengine.confirm.' + id) } catch { /* Nothing else to remove. */ }
}
