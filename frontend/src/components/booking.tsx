import * as Dialog from '@radix-ui/react-dialog'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { CalendarDays, Clock3, Printer, Timer } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api, type Booking, type BookingState, type Hold, type TimedHold } from '../lib/api'
import { dateLabel, hoursLabel, money, remainingTime } from '../lib/format'
import { invalidateAvailability } from '../lib/queries'
import { DialogPanel, Failure } from './ui'

export function useHoldClock(sample?: TimedHold | null) {
  const [now, setNow] = useState(() => performance.now())
  useEffect(() => {
    if (!sample || sample.hold.status !== 'HELD') return
    const refresh = () => setNow(performance.now())
    const tick = window.setInterval(refresh, 250)
    window.addEventListener('focus', refresh)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      window.clearInterval(tick)
      window.removeEventListener('focus', refresh)
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [sample])
  return sample ? remainingTime(sample, Math.max(sample.observedAt, now)) : 0
}

export function HoldTimer({ milliseconds }: { milliseconds: number }) {
  const seconds = Math.ceil(milliseconds / 1000)
  const minutes = String(Math.floor(seconds / 60)).padStart(2, '0')
  const remainder = String(seconds % 60).padStart(2, '0')

  return <div className={'hold-timer' + (seconds <= 60 ? ' timer-warning' : '')}>
    <div><span><Timer size={19} aria-hidden="true" /> Temps restant</span><strong role="timer" aria-label={seconds + ' secondes restantes'}>{minutes}:{remainder}</strong></div>
    <progress aria-label="Temps restant sur cinq minutes" value={milliseconds} max={300_000} />
    <span className="sr-only" role="status">{seconds === 0 ? 'Le blocage a expiré.' : seconds <= 60 ? 'Il reste moins d’une minute.' : ''}</span>
  </div>
}

export function StepIndicator({ current }: { current: 1 | 2 | 3 }) {
  return <ol className="step-indicator" aria-label="Étapes de réservation">
    {['Créneau', 'Compte', 'Confirmation'].map((step, index) => <li key={step} aria-current={current === index + 1 ? 'step' : undefined}>
      <span className={current >= index + 1 ? 'step-mark active' : 'step-mark'} aria-hidden="true" />{step}
    </li>)}
  </ol>
}

const bookingLabels: Record<BookingState, string> = { CONFIRMED: 'Confirmée', COMPLETED: 'Terminée', CANCELLED: 'Annulée' }

export function BookingStatus({ status }: { status: BookingState }) {
  return <span className={'booking-status status-' + status.toLowerCase()}>{bookingLabels[status]}</span>
}

export function BookingSummary({ item }: { item: Hold | Booking }) {
  return <dl className="booking-summary">
    <div><dt><CalendarDays size={17} aria-hidden="true" /> Date</dt><dd>{dateLabel(item.starts_at)}</dd></div>
    <div><dt><Clock3 size={17} aria-hidden="true" /> Horaire</dt><dd>{hoursLabel(item.starts_at, item.ends_at)} <span className="muted">· Douala</span></dd></div>
    <div><dt>Durée</dt><dd>1 heure</dd></div>
    <div className="summary-price"><dt>Prix de la réservation</dt><dd>{money(item.price_xaf)}</dd></div>
  </dl>
}

export const paymentNote = 'Démonstration — aucun paiement encaissé'

export function ReceiptView({ booking }: { booking: Booking }) {
  return <article className="receipt" aria-label="Justificatif de réservation">
    <div className="receipt-top"><div><p className="muted">Justificatif de réservation</p><h2>{booking.resource_name}</h2></div><BookingStatus status={booking.status} /></div>
    <p className="receipt-reference"><span>Référence</span><strong>{booking.reference}</strong></p>
    <BookingSummary item={booking} />
    {booking.cancellation_reason && <p className="muted">Motif d’annulation : {booking.cancellation_reason}</p>}
    <p className="payment-note">{paymentNote}</p>
    <button className="button secondary no-print" onClick={() => window.print()}><Printer size={17} aria-hidden="true" /> Imprimer le justificatif</button>
  </article>
}

export function CancelBookingButton({ booking, accountId }: { booking: Booking; accountId: number }) {
  const [open, setOpen] = useState(false)
  const client = useQueryClient()
  const cancellation = useMutation({
    mutationFn: () => api.cancelBooking(booking.id),
    onSuccess: (saved) => {
      client.setQueryData(['booking', accountId, saved.id], saved)
      setOpen(false)
      void client.invalidateQueries({ queryKey: ['bookings', accountId] })
      void invalidateAvailability(client)
    },
    onError: () => {
      void client.invalidateQueries({ queryKey: ['booking', accountId, booking.id] })
      void client.invalidateQueries({ queryKey: ['bookings', accountId] })
    },
  })
  if (!booking.can_cancel) return null
  return <Dialog.Root open={open} onOpenChange={(next) => {
    if (cancellation.isPending) return
    if (next) cancellation.reset()
    setOpen(next)
  }}>
    <Dialog.Trigger asChild><button className="button secondary danger-text">Annuler la réservation</button></Dialog.Trigger>
    <DialogPanel title="Annuler cette réservation ?" description="L’annulation est définitive. Le créneau sera remis à disposition.">
      <p className="dialog-booking">{booking.resource_name} · {dateLabel(booking.starts_at)} · {hoursLabel(booking.starts_at, booking.ends_at)}</p>
      {cancellation.isError && <Failure error={cancellation.error} />}
      <div className="dialog-actions">
        <Dialog.Close asChild><button className="button secondary" disabled={cancellation.isPending}>Garder la réservation</button></Dialog.Close>
        <button className="button destructive" disabled={cancellation.isPending} onClick={() => cancellation.mutate()}>
          {cancellation.isPending ? 'Annulation…' : 'Confirmer l’annulation'}
        </button>
      </div>
    </DialogPanel>
  </Dialog.Root>
}

export function BookingCard({ booking, accountId }: { booking: Booking; accountId: number }) {
  return <article className="history-card">
    <div className="history-card-date"><CalendarDays size={20} aria-hidden="true" /><span>{dateLabel(booking.starts_at)}<br />{hoursLabel(booking.starts_at, booking.ends_at)}</span></div>
    <div className="history-card-main"><h2><Link to={'/bookings/' + booking.id}>{booking.resource_name}</Link></h2>
      <span className="muted">{money(booking.price_xaf)} · heure de Douala</span></div>
    <BookingStatus status={booking.status} />
    <div className="history-card-actions">
      <Link className="button secondary" to={'/bookings/' + booking.id}>Voir le détail</Link>
      <CancelBookingButton booking={booking} accountId={accountId} />
    </div>
  </article>
}
