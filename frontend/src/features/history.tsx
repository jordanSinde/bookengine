import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Check } from 'lucide-react'
import { motion, useReducedMotion } from 'motion/react'
import { Link, useParams, useSearchParams } from 'react-router'
import { BookingCard, CancelBookingButton, ReceiptView } from '../components/booking'
import { BackLink, EmptyState, Failure, Loading, PageHeading, Pagination } from '../components/ui'
import { api, ApiError, type BookingState } from '../lib/api'
import { useUser } from '../lib/queries'

const tabs: { id: BookingState; label: string; empty: string }[] = [
  { id: 'CONFIRMED', label: 'À venir', empty: 'Aucune réservation à venir' },
  { id: 'COMPLETED', label: 'Terminées', empty: 'Aucune réservation terminée' },
  { id: 'CANCELLED', label: 'Annulées', empty: 'Aucune réservation annulée' },
]

export function HistoryPage() {
  const [params, setParams] = useSearchParams()
  const user = useUser()
  const current = tabs.find((tab) => tab.id === params.get('status')) ?? tabs[0]
  const requestedPage = Number(params.get('page'))
  const page = Number.isInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1
  const accountId = user.data?.id
  const bookings = useQuery({
    queryKey: ['bookings', accountId, current.id, page],
    queryFn: ({ signal }) => api.bookings(current.id, page, signal),
    enabled: Boolean(accountId), staleTime: 0,
  })
  function locationFor(status: BookingState, n = 1) {
    const next = new URLSearchParams()
    if (status !== 'CONFIRMED') next.set('status', status)
    if (n > 1) next.set('page', String(n))
    return next
  }
  function goTo(next: number) {
    setParams(locationFor(current.id, next))
    document.querySelector<HTMLElement>('.history-results')?.focus()
  }

  return <div className="container page-content history-layout">
    <PageHeading title="Mes réservations">Consultez vos créneaux et retrouvez vos justificatifs.</PageHeading>
    <nav aria-label="Catégories de réservation" className="history-tabs">
      {tabs.map((tab) => {
        const search = locationFor(tab.id)
        return <Link key={tab.id} to={search.size ? '/bookings?' + search : '/bookings'} aria-current={current.id === tab.id ? 'page' : undefined}>{tab.label}</Link>
      })}
    </nav>
    <div className="history-results" tabIndex={-1}>
      {bookings.isPending && <Loading className="short-skeleton" />}
      {bookings.isError && <Failure error={bookings.error} retry={() => {
        if (page > 1 && bookings.error instanceof ApiError && bookings.error.status === 404) goTo(1)
        else void bookings.refetch()
      }} />}
      {bookings.data?.results.length === 0 && <EmptyState title={current.empty} action={<Link to="/explore" className="button primary">Explorer les espaces</Link>} />}
      {bookings.data && accountId && <div className="history-list">{bookings.data.results.map((booking) => <BookingCard key={booking.id} booking={booking} accountId={accountId} />)}</div>}
      {bookings.data && <Pagination page={page} previous={Boolean(bookings.data.previous)} next={Boolean(bookings.data.next)} change={goTo} />}
    </div>
  </div>
}

export function BookingPage({ success = false }: { success?: boolean }) {
  const reduceMotion = useReducedMotion()
  const { id = '' } = useParams()
  const user = useUser()
  const accountId = user.data?.id
  const booking = useQuery({
    queryKey: ['booking', accountId, id],
    queryFn: ({ signal }) => api.booking(id, signal),
    enabled: Boolean(accountId && id), staleTime: 0,
  })
  const saved = booking.data
  const confirmed = success && saved?.status === 'CONFIRMED'

  return <div className="container page-content narrow receipt-page">
    <div className="no-print">
      <BackLink to="/bookings">Mes réservations</BackLink>
      {confirmed && <motion.span className="success-mark" initial={reduceMotion ? false : { scale: .86, opacity: .35 }} animate={{ scale: 1, opacity: 1 }}
        transition={{ duration: .4 }}><Check size={26} aria-hidden="true" /></motion.span>}
      <PageHeading title={confirmed ? 'Réservation confirmée' : saved?.status === 'CANCELLED' ? 'Réservation annulée' : 'Détail de la réservation'} />
    </div>
    {booking.isPending && <Loading className="calendar-skeleton" />}
    {booking.isError && <Failure error={booking.error} retry={() => void booking.refetch()} />}
    {saved && <>
      <ReceiptView booking={saved} />
      <div className="receipt-actions no-print">
        {success && <Link className="button primary" to="/bookings">Mes réservations <ArrowRight size={18} aria-hidden="true" /></Link>}
        {accountId && <CancelBookingButton booking={saved} accountId={accountId} />}
      </div>
    </>}
  </div>
}
