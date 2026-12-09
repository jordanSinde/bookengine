import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, CalendarDays, Check, Clock3, MapPin } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import { StepIndicator, useHoldClock } from '../components/booking'
import { CancellationPolicy } from '../components/resources'
import { BackLink, EmptyState, Failure, Loading, PageHeading } from '../components/ui'
import { api, ApiError, type Slot, type SlotState } from '../lib/api'
import { checkoutPath, dateLabel, hoursLabel, lastDay, money, shiftDay, timeLabel, today, validDay } from '../lib/format'
import { holdKey, invalidateAvailability, useCurrentHold, useResource, useSlots } from '../lib/queries'

const slotStates: Record<SlotState, string> = {
  AVAILABLE: 'Disponible', HELD: 'Bloqué', BOOKED: 'Réservé', UNAVAILABLE: 'Indisponible',
}

function SlotLegend() {
  return <ul className="slot-legend" aria-label="Légende des créneaux">
    {Object.entries(slotStates).map(([state, text]) => <li key={state}><span className={'legend-dot slot-' + state.toLowerCase()} />{text}</li>)}
  </ul>
}

function SlotButton({ slot, selected, select }: { slot: Slot; selected: boolean; select: () => void }) {
  return <button type="button" className={'slot-button slot-' + slot.state.toLowerCase()}
    disabled={slot.state !== 'AVAILABLE'} aria-pressed={selected} onClick={select}>
    <span>{timeLabel(slot.starts_at)}{selected && <Check size={17} aria-hidden="true" />}</span>
    <small>{slot.is_mine && slot.state === 'HELD' ? 'Votre blocage' : slotStates[slot.state]}</small>
  </button>
}

export function AvailabilityCalendar({ day, setDay, slots, selected, select, pending = false }: {
  day: string; setDay: (day: string) => void; slots?: Slot[]; selected?: string; select: (slot: Slot) => void; pending?: boolean
}) {
  return <section className="calendar-panel" aria-labelledby="calendar-title">
    <header className="calendar-heading">
      <div><h2 id="calendar-title">Horaires disponibles</h2><p className="muted">Créneaux d’une heure · heure de Douala</p></div>
      <div className="calendar-actions">
        <button className="icon-button" aria-label="Jour précédent" disabled={day <= today()} onClick={() => setDay(shiftDay(day, -1))}><ArrowLeft size={18} /></button>
        <label><span className="sr-only">Date du créneau</span><input type="date" value={day} min={today()} max={lastDay()} onChange={(event) => {
          if (validDay(event.target.value)) setDay(event.target.value)
        }} /></label>
        <button className="icon-button" aria-label="Jour suivant" disabled={day >= lastDay()} onClick={() => setDay(shiftDay(day, 1))}><ArrowRight size={18} /></button>
      </div>
    </header>
    <SlotLegend />
    {pending && <Loading label="Chargement des horaires" className="calendar-skeleton" />}
    {slots && (slots.length === 0 ? <EmptyState title="Aucun créneau ce jour-là" message="Sélectionnez une autre date." /> : <>
      {!slots.some((slot) => slot.state === 'AVAILABLE') && <p className="muted">Aucun créneau libre. Essayez une autre date.</p>}
      <div key={day} className="slot-grid slot-arrival">{slots.map((slot) => <SlotButton key={slot.id} slot={slot} selected={selected === slot.id} select={() => select(slot)} />)}</div>
    </>)}
  </section>
}

function SlotSelection({ id, day, changeDay, capacity }: {
  id: string; day: string; changeDay: (day: string) => void; capacity?: number
}) {
  const [selection, setSelection] = useState('')
  const [problem, setProblem] = useState<unknown>()
  const client = useQueryClient()
  const navigate = useNavigate()
  const calendar = useSlots(id, day)
  const active = useCurrentHold()
  const resource = useResource(id)
  const activeRemaining = useHoldClock(active.data)
  const activeElapsed = Boolean(active.data) && activeRemaining <= 0
  const refreshActive = active.refetch
  const refreshCalendar = calendar.refetch
  useEffect(() => {
    if (activeElapsed) {
      void refreshActive()
      void refreshCalendar()
    }
  }, [activeElapsed, refreshActive, refreshCalendar])
  const slot = calendar.data?.slots.find((item) => item.id === selection && item.state === 'AVAILABLE')
  const existingId = activeRemaining > 0 ? active.data?.hold.id
    : (active.isFetching && problem instanceof ApiError ? problem.body.hold_id : undefined)
  const blocked = useMutation({
    mutationFn: async (chosen: Slot) => {
      try {
        return await api.createHold(chosen, capacity)
      } catch (error) {
        if (error instanceof ApiError && (error.status === 0 || error.status >= 500)) {
          const current = await api.currentHold().catch(() => null)
          if (current?.hold.slot_id === chosen.id) return current
        }
        throw error
      }
    },
    onSuccess: (sample) => {
      client.setQueryData(holdKey(sample.hold.id), sample)
      void invalidateAvailability(client)
      navigate(checkoutPath(sample.hold.id))
    },
    onError: (error) => {
      setProblem(error)
      if (error instanceof ApiError && error.status === 409) {
        setSelection('')
        void invalidateAvailability(client)
      }
    },
  })

  function continueBooking() {
    if (slot) {
      setProblem(undefined)
      blocked.mutate(slot)
    }
  }
  return <>
    {existingId && <div className="resume-strip">
      <span><Clock3 size={19} aria-hidden="true" /> Vous avez un créneau bloqué{active.data ? ' pour ' + active.data.hold.resource_name : ''}.</span>
      <Link className="button secondary" to={checkoutPath(existingId)}>Reprendre la réservation</Link>
    </div>}
    <div className="slot-layout">
      <div>
        <AvailabilityCalendar day={day} setDay={(next) => {
            setSelection('')
            setProblem(undefined)
            changeDay(next)
          }} slots={calendar.data?.slots}
          pending={calendar.isPending} selected={slot?.id} select={(chosen) => { setSelection(chosen.id); setProblem(undefined) }} />
        {calendar.isError && <Failure error={calendar.error} retry={() => void calendar.refetch()} />}
        {Boolean(problem) && <Failure error={problem} />}
      </div>
      <aside className="booking-panel sticky-panel">
        <h2>Votre créneau</h2><p className="muted">{dateLabel(day)}</p>
        {slot ? <div className="slot-selected"><CalendarDays size={18} aria-hidden="true" />{hoursLabel(slot.starts_at, slot.ends_at)}</div>
          : <p>Sélectionnez une heure disponible dans le calendrier.</p>}
        {typeof (slot?.price_xaf ?? resource.data?.price_xaf) === 'number' &&
          <p className="hourly-rate"><strong>{money(slot?.price_xaf ?? resource.data?.price_xaf ?? 0)}</strong> / heure</p>}
        <button className={'button primary full' + (slot ? ' slot-desktop-action' : '')}
          disabled={!slot || blocked.isPending} onClick={continueBooking}>{blocked.isPending ? 'Blocage en cours…' : 'Continuer'} <ArrowRight size={19} aria-hidden="true" /></button>
        <CancellationPolicy />
      </aside>
    </div>
    {slot && <div className="mobile-slot-action">
      <span><strong>{hoursLabel(slot.starts_at, slot.ends_at)}</strong><small>{money(slot.price_xaf)}</small></span>
      <button className="button primary" disabled={blocked.isPending} onClick={continueBooking}>
        {blocked.isPending ? 'Blocage…' : 'Continuer'} <ArrowRight size={18} aria-hidden="true" />
      </button>
    </div>}
  </>
}

export function SlotPage() {
  const { id = '' } = useParams()
  const { state } = useLocation()
  const [params, setParams] = useSearchParams()
  const date = params.get('date') ?? ''
  const day = validDay(date) ? date : today()
  const participants = Number(params.get('capacity'))
  const capacity = Number.isInteger(participants) && participants > 0 && participants <= 2_147_483_647 ? participants : undefined
  const resource = useResource(id)

  return <div className="container page-content">
    <BackLink to={'/resources/' + id + (params.size ? '?' + params : '')}>Retour à l’espace</BackLink>
    <StepIndicator current={1} />
    {state?.expiredHold && <div className="resume-strip" role="status">Le blocage a expiré. Choisissez un nouveau créneau.</div>}
    <PageHeading title="Choisir un créneau">{resource.data && <><MapPin size={16} aria-hidden="true" /> {resource.data.name} · {resource.data.location}</>}</PageHeading>
    {resource.isPending && <Loading className="calendar-skeleton" />}
    {resource.isError && <Failure error={resource.error} retry={() => void resource.refetch()} />}
    {resource.isSuccess && <SlotSelection key={id} id={id} day={day} capacity={capacity} changeDay={(newDay) => {
      const next = new URLSearchParams(params)
      next.set('date', newDay)
      setParams(next)
    }} />}
  </div>
}
