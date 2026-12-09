import * as Dialog from '@radix-ui/react-dialog'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { ReceiptView } from '../../components/booking'
import { BackLink, DialogPanel, Failure, Loading } from '../../components/ui'
import { managerApi, type ManagerBookingDetail } from './api'
import { eventName, eventResult } from './lists'
import { localStamp, ManagerHeading, managerKey, refreshManager, useManager } from './shared'

function CancelManagerBooking({ booking }: { booking: ManagerBookingDetail }) {
  const { id } = useManager()
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const mutation = useMutation({
    mutationFn: (text: string) => managerApi.cancelBooking(booking.id, text),
    onSuccess: (saved) => {
      client.setQueryData<ManagerBookingDetail>(managerKey(id, 'booking', booking.id), (previous) => previous && { ...previous, ...saved })
      setOpen(false)
      refreshManager(client, id, booking.resource_id)
    },
    onError: () => refreshManager(client, id, booking.resource_id),
  })
  return <Dialog.Root open={open} onOpenChange={(next) => {
    if (mutation.isPending) return
    if (next) {
      mutation.reset()
      setReason('')
    }
    setOpen(next)
  }}>
    <Dialog.Trigger asChild><button className="button secondary danger-text" disabled={!booking.can_cancel}>Annuler la réservation</button></Dialog.Trigger>
    <DialogPanel title="Annuler cette réservation ?" description={'La réservation ' + booking.reference + ' sera annulée. Le motif figurera sur son justificatif.'}>
      <form className="manager-dialog-form" onSubmit={(event) => {
        event.preventDefault()
        if (booking.can_cancel && reason.trim()) mutation.mutate(reason.trim())
      }}>
        <label className="field manager-textarea"><span>Motif d’annulation</span><textarea required value={reason} onChange={(event) => setReason(event.target.value)} maxLength={500} rows={4} /></label>
        {mutation.isError && <Failure error={mutation.error} />}
        {!booking.can_cancel && <p role="status">Cette réservation ne peut plus être annulée.</p>}
        <div className="dialog-actions">
          <Dialog.Close asChild><button className="button secondary" type="button" disabled={mutation.isPending}>Garder la réservation</button></Dialog.Close>
          <button className="button destructive" type="submit" disabled={mutation.isPending || !booking.can_cancel || !reason.trim()}>
            {mutation.isPending ? 'Annulation…' : 'Confirmer l’annulation'}
          </button>
        </div>
      </form>
    </DialogPanel>
  </Dialog.Root>
}

export function ManagerBookingPage() {
  const { bookingId = '' } = useParams()
  const { id } = useManager()
  const detail = useQuery({
    queryKey: managerKey(id, 'booking', bookingId),
    queryFn: ({ signal }) => managerApi.booking(bookingId, signal),
  })
  const booking = detail.data
  return <div className="manager-booking">
    <BackLink to="/manager/bookings">Toutes les réservations</BackLink>
    <ManagerHeading title={booking?.reference ?? 'Détail de réservation'}>{booking?.resource_name}</ManagerHeading>
    {detail.isPending && <Loading label="Chargement de la réservation" className="manager-skeleton" />}
    {detail.isError && <Failure error={detail.error} retry={() => void detail.refetch()} />}
    {booking && <div className="manager-detail-grid">
      <div className="manager-receipt"><ReceiptView booking={booking} /></div>
      <div className="manager-detail-aside">
        <section className="manager-panel manager-inset">
          <h2>Informations client</h2>
          <dl className="manager-definitions">
            <div><dt>Nom</dt><dd>{booking.client_name}</dd></div>
            <div><dt>E-mail</dt><dd>{booking.client_email}</dd></div>
            <div><dt>Créée le</dt><dd><time dateTime={booking.created_at}>{localStamp.format(new Date(booking.created_at))}</time></dd></div>
            {booking.cancelled_at && <div><dt>Annulée le</dt><dd><time dateTime={booking.cancelled_at}>{localStamp.format(new Date(booking.cancelled_at))}</time></dd></div>}
          </dl>
          <Link className="manager-action-link" to={'/manager/resources/' + booking.resource_id}>Voir la ressource</Link>
          {booking.status === 'CONFIRMED' && <div className="manager-form-actions"><CancelManagerBooking booking={booking} /></div>}
        </section>
        <section className="manager-panel manager-inset">
          <h2>Historique</h2>
          {booking.history.length === 0 ? <p className="muted">Aucun événement enregistré.</p> :
            <ol className="manager-timeline">{booking.history.map((event) => <li key={event.id}>
              <strong>{eventName(event.type)}</strong><time dateTime={event.created_at}>{localStamp.format(new Date(event.created_at))} · {eventResult(event.result)}</time>
            </li>)}</ol>}
        </section>
      </div>
    </div>}
  </div>
}
