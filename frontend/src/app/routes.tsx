import { lazy } from 'react'
import { Link, Navigate, Outlet, Route, Routes, useLocation } from 'react-router'
import { EmptyState, Failure, Loading, PageHeading } from '../components/ui'
import { ExplorePage, HomePage, ResourcePage } from '../features/catalog'
import { signInPath } from '../lib/format'
import { useUser } from '../lib/queries'
import { PublicShell } from './shell'

const ManagerArea = lazy(() => import('../features/manager/routes'))
const LabPage = lazy(() => import('../features/lab/page'))
const AuthPage = lazy(() => import('../features/checkout').then((module) => ({ default: module.AuthPage })))
const CheckoutPage = lazy(() => import('../features/checkout').then((module) => ({ default: module.CheckoutPage })))
const BookingPage = lazy(() => import('../features/history').then((module) => ({ default: module.BookingPage })))
const HistoryPage = lazy(() => import('../features/history').then((module) => ({ default: module.HistoryPage })))
const SlotPage = lazy(() => import('../features/slots').then((module) => ({ default: module.SlotPage })))

function AccountRequired() {
  const user = useUser()
  const { pathname, search } = useLocation()
  if (user.isPending) return <div className="container page-content"><Loading className="short-skeleton" /></div>
  if (user.isError) return <div className="container page-content"><Failure error={user.error} retry={() => void user.refetch()} /></div>
  if (!user.data) return <Navigate to={signInPath(pathname + search)} replace />
  return <Outlet />
}

function NotFoundPage() {
  return <div className="container page-content narrow">
    <PageHeading title="Page introuvable" />
    <EmptyState title="Retrouvez le catalogue" action={<Link className="button primary" to="/explore">Explorer les espaces</Link>} />
  </div>
}

export function App() {
  return <Routes>
    <Route path="manager/*" element={<ManagerArea />} />
    <Route element={<PublicShell />}>
      <Route index element={<HomePage />} />
      <Route path="explore" element={<ExplorePage />} />
      <Route path="resources/:id" element={<ResourcePage />} />
      <Route path="resources/:id/book" element={<SlotPage />} />
      <Route path="auth" element={<AuthPage />} />
      <Route path="checkout/:holdId" element={<CheckoutPage />} />
      <Route element={<AccountRequired />}>
        <Route path="lab" element={<LabPage />} />
        <Route path="bookings" element={<HistoryPage />} />
        <Route path="bookings/:id" element={<BookingPage />} />
        <Route path="bookings/:id/success" element={<BookingPage success />} />
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Route>
  </Routes>
}
