import * as Dialog from '@radix-ui/react-dialog'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarDays } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { DialogPanel, EmptyState, Failure, Loading } from '../../components/ui'
import { dateLabel, dayOf, hoursLabel, shiftDay, timeLabel, today } from '../../lib/format'
import { managerApi, managerSlotStates, type CalendarRow, type ManagerSlot, type ManagerSlotState } from './api'
import { isDay, localDay, ManagerHeading, managerKey, PeriodButtons, refreshManager, ResourceOptions, useManager, useResourceOptions } from './shared'

const slotLabels: Record<ManagerSlotState, string> = {
  AVAILABLE: 'Libre', HELD: 'Bloqué', BOOKED: 'Réservé', CLOSED: 'Fermé', UNAVAILABLE: 'Indisponible',
}
const rangeDate = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Africa/Douala' })
const shortDate = new Intl.DateTimeFormat('fr-FR', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'Africa/Douala' })

function SlotDialog({ slot, row, serverNow }: { slot: ManagerSlot; row: CalendarRow; serverNow: string }) {
  const { id } = useManager()
  const client = useQueryClient()
  const update = useMutation({
    mutationFn: (open: boolean) => managerApi.updateSlot(slot.id, open),
    onSettled: () => refreshManager(client, id, row.id),
  })
  const upcoming = Date.parse(slot.starts_at) > Date.parse(serverNow)
  const mayOpen = upcoming && row.is_active && slot.is_scheduled && !slot.is_open && slot.state === 'CLOSED'
  const mayClose = upcoming && row.is_active && slot.is_scheduled && slot.is_open && ['AVAILABLE', 'UNAVAILABLE'].includes(slot.state)
  return <Dialog.Root onOpenChange={(open) => { if (!open && !update.isPending) update.reset() }}>
    <Dialog.Trigger asChild>
      <button className="manager-slot" data-state={slot.state}
        aria-label={row.name + ', ' + dateLabel(slot.starts_at) + ', ' + hoursLabel(slot.starts_at, slot.ends_at) + ', ' + slotLabels[slot.state]}>
        {timeLabel(slot.starts_at)}
      </button>
    </Dialog.Trigger>
    <DialogPanel sheet title={row.name} description={dateLabel(slot.starts_at) + ' · ' + hoursLabel(slot.starts_at, slot.ends_at) + ' · Douala'}>
      <p><span className="manager-slot-tag" data-state={slot.state}>{slotLabels[slot.state]}</span></p>
      {slot.booking_id && <Link className="manager-action-link" to={'/manager/bookings/' + slot.booking_id}>Ouvrir la réservation</Link>}
      {slot.state === 'HELD' && <p className="muted">Un blocage temporaire protège ce créneau.</p>}
      {(!row.is_active || !slot.is_scheduled) && <p className="muted">{row.is_active ? 'Ce créneau est hors des horaires actifs.' : 'Cette ressource est inactive.'}</p>}
      {!upcoming && <p className="muted">Ce créneau a déjà commencé.</p>}
      {update.isError && <Failure error={update.error} />}
      {update.isSuccess && <p className="manager-success" role="status">{update.variables ? 'Créneau rouvert.' : 'Créneau fermé.'}</p>}
      <div className="dialog-actions">
        <Dialog.Close asChild><button className="button secondary">Retour au calendrier</button></Dialog.Close>
        {(mayOpen || mayClose) && <button className="button primary" disabled={update.isPending || (update.isSuccess && update.variables === mayOpen)}
          onClick={() => update.mutate(mayOpen)}>{update.isPending ? 'Mise à jour…' : mayOpen ? 'Rouvrir le créneau' : 'Fermer le créneau'}</button>}
      </div>
    </DialogPanel>
  </Dialog.Root>
}

export function ManagerCalendarPage() {
  const { id } = useManager()
  const [search, setSearch] = useSearchParams()
  const mode = search.get('view') === 'day' ? 'day' : 'week'
  const anchor = localDay(search.get('date'))
  const weekday = new Date(anchor + 'T12:00:00Z').getUTCDay()
  const start = mode === 'day' ? anchor : shiftDay(anchor, -((weekday + 6) % 7))
  const days = Array.from({ length: mode === 'day' ? 1 : 7 }, (_, index) => shiftDay(start, index))
  const end = days[days.length - 1]
  const range = mode === 'day' ? dateLabel(start) : rangeDate.formatRange(new Date(start + 'T12:00:00Z'), new Date(end + 'T12:00:00Z'))
  const resource = search.get('resource_id') ?? ''
  const options = useResourceOptions()
  const params = new URLSearchParams({ start_date: start, end_date: end })
  if (resource) params.set('resource_id', resource)
  const query = useQuery({
    queryKey: managerKey(id, 'calendar', params.toString()),
    queryFn: ({ signal }) => managerApi.calendar(params, signal),
  })
  function apply(date: string, view: 'day' | 'week', selection: string) {
    if (isDay(date)) setSearch({ date, view, ...(selection ? { resource_id: selection } : {}) })
  }
  function move(direction: -1 | 1) {
    apply(shiftDay(anchor, direction * days.length), mode, resource)
  }
  return <>
    <ManagerHeading title="Calendrier">Consultez les créneaux par ressource et gérez les fermetures ponctuelles.</ManagerHeading>
    <div className="manager-filter-panel">
      <div className="manager-calendar-tools">
        <PeriodButtons label={range} onMove={move}
          previous={isDay(shiftDay(anchor, -days.length))} next={isDay(shiftDay(anchor, days.length))} />
        <div className="manager-segment" role="group" aria-label="Vue du calendrier">
          <button type="button" aria-pressed={mode === 'day'} onClick={() => apply(anchor, 'day', resource)}>Jour</button>
          <button type="button" aria-pressed={mode === 'week'} onClick={() => apply(anchor, 'week', resource)}>Semaine</button>
        </div>
      </div>
      <form key={anchor + resource} className="manager-filter-row calendar-filters" onSubmit={(event) => {
        event.preventDefault()
        const values = new FormData(event.currentTarget)
        apply(String(values.get('date')), mode, String(values.get('resource_id')))
      }}>
        <label className="field"><span>Choisir une date</span><input type="date" name="date" defaultValue={anchor} min="1900-01-01" max="9999-11-30" required /></label>
        <label className="field"><span>Ressource</span><select aria-label="Ressource" name="resource_id" defaultValue={resource}><ResourceOptions options={options.data ?? []} selected={resource} /></select></label>
        <button className="button secondary" type="submit"><CalendarDays size={17} aria-hidden="true" /> Afficher</button>
        <button className="text-action manager-today" type="button" onClick={() => apply(today(), mode, resource)}>Aujourd’hui</button>
      </form>
      {options.isError && <Failure error={options.error} retry={() => void options.refetch()} />}
    </div>
    <div className="manager-calendar-legend" role="group" aria-label="Légende des créneaux">
      {managerSlotStates.map((state) => <span className="manager-slot-tag" data-state={state} key={state}>{slotLabels[state]}</span>)}
    </div>
    {mode === 'week' && query.data?.resources.some((row) => row.slots.length > 0) &&
      <p className="manager-calendar-hint muted">Faites défiler le tableau pour voir les autres jours.</p>}
    {query.isPending && <Loading label="Chargement du calendrier" className="manager-skeleton" />}
    {query.isError && <Failure error={query.error} retry={() => void query.refetch()} />}
    {query.data && <section className="manager-panel">
      {query.data.resources.some((row) => row.slots.length > 0)
        ? <div className="manager-table-scroll" role="region" aria-label="Créneaux par ressource" tabIndex={0}>
          <table className={'manager-table manager-calendar-table ' + mode}>
            <caption className="sr-only">Créneaux par ressource</caption>
            <thead><tr><th scope="col">Ressource</th>{days.map((day) => <th key={day} scope="col" data-anchor={day === anchor || undefined}><time dateTime={day} aria-current={day === today() ? 'date' : undefined}>{shortDate.format(new Date(day + 'T12:00:00Z'))}</time></th>)}</tr></thead>
            <tbody>
              {query.data.resources.map((row) => <tr key={row.id}>
                <th scope="row"><Link className="manager-row-link" to={'/manager/resources/' + row.id}>{row.name}</Link>
                  {!row.is_active && <small>Inactive</small>}
                </th>
                {days.map((day) => {
                  const slots = row.slots.filter((slot) => dayOf(slot.starts_at) === day)
                  return <td key={day} data-anchor={day === anchor || undefined}>{slots.length > 0
                    ? <div className="manager-slots">{slots.map((slot) => <SlotDialog key={slot.id} slot={slot} row={row} serverNow={query.data.server_now} />)}</div>
                    : <span className="muted" aria-label="Aucun créneau">—</span>}</td>
                })}
              </tr>)}
            </tbody>
          </table>
        </div>
        : <EmptyState title="Aucun créneau pour cette période" message="Choisissez une autre date ou ressource." />}
    </section>}
  </>
}
