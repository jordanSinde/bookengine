import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowUpRight, CalendarDays, ClipboardList, Clock3, FlaskConical, LayoutDashboard, LogOut, ScrollText, Warehouse } from 'lucide-react'
import { Link, NavLink, Navigate, Outlet, useLocation, useNavigate } from 'react-router'
import { Brand } from '../../app/shell'
import { EmptyState, Failure, Loading } from '../../components/ui'
import { api } from '../../lib/api'
import { clearSessionQueries, useUser, userKey } from '../../lib/queries'
import { signInPath } from '../../lib/format'
import { useLabAccess } from '../lab/api'
import '../../styles/manager.css'

const destinations = [
  { to: '/manager', caption: 'Vue d’ensemble', short: 'Vue', icon: LayoutDashboard },
  { to: '/manager/resources', caption: 'Ressources', short: 'Ressources', icon: Warehouse },
  { to: '/manager/calendar', caption: 'Calendrier', short: 'Calendrier', icon: CalendarDays },
  { to: '/manager/bookings', caption: 'Réservations', short: 'Réservations', icon: ClipboardList },
  { to: '/manager/audit', caption: 'Journal d’audit', short: 'Audit', icon: ScrollText },
]

function LabLink({ userId }: { userId: number }) {
  const access = useLabAccess(userId)
  if (access.data !== 'allowed') return null
  return <Link to="/lab" aria-label="Laboratoire"><FlaskConical size={17} aria-hidden="true" /><span>Laboratoire</span></Link>
}

export function ManagerShell() {
  const user = useUser()
  const { pathname, search } = useLocation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const logout = useMutation({
    mutationFn: api.signOut,
    onSuccess: () => {
      queryClient.setQueryData(userKey, null)
      clearSessionQueries(queryClient)
      navigate('/', { replace: true })
    },
  })
  if (user.isPending) return <main className="container page-content"><Loading label="Vérification de la session" /></main>
  if (user.isError) return <main className="container page-content"><Failure error={user.error} retry={() => void user.refetch()} /></main>
  if (!user.data) return <Navigate to={signInPath(pathname + search)} replace />
  if (user.data.role !== 'MANAGER') return <main className="container page-content">
    <h1 tabIndex={-1} className="manager-denied-title">Accès réservé</h1>
    <EmptyState title="Espace gestionnaire" message="Votre compte ne dispose pas du rôle gestionnaire."
      action={<Link className="button primary" to="/bookings">Mes réservations</Link>} />
  </main>

  return <div className="manager-shell">
    <a className="skip-link" href="#gestion-contenu">Aller au contenu</a>
    <aside className="manager-sidebar">
      <div className="manager-brand"><Brand /><Link className="manager-mobile-public" to="/" aria-label="Site public"><ArrowUpRight size={19} /></Link></div>
      <nav className="manager-nav" aria-label="Navigation gestionnaire">
        {destinations.map(({ to, caption, short, icon: Icon }) => <NavLink to={to} end={to === '/manager'} key={to} aria-label={caption}>
          <Icon size={18} aria-hidden="true" /><span className="manager-nav-full">{caption}</span><span className="manager-nav-short">{short}</span>
        </NavLink>)}
      </nav>
      <footer className="manager-sidebar-footer"><LabLink userId={user.data.id} /><Link to="/"><ArrowUpRight size={17} aria-hidden="true" /> Site public</Link></footer>
    </aside>
    <div className="manager-workspace">
      <header className="manager-top">
        <span className="manager-workspace-label">Espace gestionnaire</span>
        <div className="manager-account">
          <div className="manager-mobile-lab"><LabLink userId={user.data.id} /></div>
          <span className="manager-clock"><Clock3 size={15} aria-hidden="true" /> Heure de Douala</span>
          <details className="profile" key={pathname}>
            <summary className="manager-profile-control">
              <span className="manager-initial" aria-hidden="true">{user.data.name.trim().charAt(0).toUpperCase()}</span><span className="manager-profile-name">{user.data.name}</span>
            </summary>
            <div className="profile-panel"><strong>{user.data.name}</strong><span>{user.data.email}</span>
              <button className="text-action" disabled={logout.isPending} onClick={() => logout.mutate()}><LogOut size={17} aria-hidden="true" /> Se déconnecter</button>
              {logout.isError && <Failure error={logout.error} />}
            </div>
          </details>
        </div>
      </header>
      <main id="gestion-contenu" className="manager-main" tabIndex={-1}><Outlet context={user.data} /></main>
    </div>
  </div>
}
