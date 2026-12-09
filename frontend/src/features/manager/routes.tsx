import { lazy } from 'react'
import { Link, Route, Routes } from 'react-router'
import { EmptyState } from '../../components/ui'
import { ManagerBookingPage } from './booking'
import { ManagerCalendarPage } from './calendar'
import { ManagerAudit, ManagerBookings, ManagerResources } from './lists'
import { ManagerNewResource, ManagerResourcePage } from './resource'
import { ManagerShell } from './shell'

const ManagerOverview = lazy(() => import('./overview').then((module) => ({ default: module.ManagerOverview })))

export default function ManagerArea() {
  return <Routes>
    <Route element={<ManagerShell />}>
      <Route index element={<ManagerOverview />} />
      <Route path="resources" element={<ManagerResources />} />
      <Route path="resources/new" element={<ManagerNewResource />} />
      <Route path="resources/:resourceId" element={<ManagerResourcePage />} />
      <Route path="calendar" element={<ManagerCalendarPage />} />
      <Route path="bookings" element={<ManagerBookings />} />
      <Route path="bookings/:bookingId" element={<ManagerBookingPage />} />
      <Route path="audit" element={<ManagerAudit />} />
      <Route path="*" element={<EmptyState title="Page introuvable" action={<Link className="button primary" to="/manager">Vue d’ensemble</Link>} />} />
    </Route>
  </Routes>
}
