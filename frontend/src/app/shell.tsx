import { useMutation, useQueryClient } from '@tanstack/react-query'
import { CalendarRange, ChevronDown, LogOut, UserRound, WifiOff } from 'lucide-react'
import { Suspense, useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { Failure, Loading } from '../components/ui'
import { api } from '../lib/api'
import { clearSessionQueries, useUser, userKey } from '../lib/queries'

export function Brand() {
  return <Link className="brand" to="/" aria-label="BookEngine, accueil">
    <span className="brand-mark"><CalendarRange size={21} strokeWidth={1.7} aria-hidden="true" /></span>
    <span>Book<span className="brand-engine">Engine</span></span>
  </Link>
}

function Profile() {
  const user = useUser()
  const client = useQueryClient()
  const navigate = useNavigate()
  const logout = useMutation({
    mutationFn: api.signOut,
    onSuccess: () => {
      client.setQueryData(userKey, null)
      clearSessionQueries(client)
      void client.invalidateQueries({ queryKey: ['slots'] })
      navigate('/')
    },
    networkMode: 'always',
  })

  if (user.isPending) return <div className="account-placeholder" aria-hidden="true" />
  if (!user.data) return <Link className="button secondary login-link" to="/auth"><UserRound size={17} aria-hidden="true" /> Connexion</Link>

  return <details className="profile">
    <summary className="button secondary"><UserRound size={17} aria-hidden="true" /> Profil <ChevronDown size={15} aria-hidden="true" /></summary>
    <div className="profile-panel">
      <strong>{user.data.name}</strong><span>{user.data.email}</span>
      {user.data.role === 'MANAGER' && <Link className="text-action" to="/manager">Espace gestionnaire</Link>}
      <button className="text-action" disabled={logout.isPending} onClick={() => logout.mutate()}>
        <LogOut size={16} aria-hidden="true" /> Se déconnecter
      </button>
      {logout.isError && <Failure error={logout.error} />}
    </div>
  </details>
}

export function PublicShell() {
  const { pathname } = useLocation()
  const [offline, setOffline] = useState(() => !navigator.onLine)

  useEffect(() => {
    const update = () => setOffline(!navigator.onLine)
    window.addEventListener('offline', update)
    window.addEventListener('online', update)
    return () => {
      window.removeEventListener('offline', update)
      window.removeEventListener('online', update)
    }
  }, [])

  useEffect(() => {
    window.scrollTo(0, 0)
    const frame = requestAnimationFrame(() => {
      const heading = document.querySelector<HTMLElement>('main h1')
      const target = heading ?? document.querySelector<HTMLElement>('main')
      if (document.activeElement === document.body) target?.focus({ preventScroll: true })
      document.title = heading?.textContent ? heading.textContent + ' · BookEngine' : 'BookEngine'
    })
    return () => cancelAnimationFrame(frame)
  }, [pathname])

  return <>
    <a className="skip-link" href="#contenu">Aller au contenu</a>
    <header className="site-header">
      <div className="container header-inner">
        <Brand />
        <nav className="primary-nav" aria-label="Navigation principale">
          <NavLink to="/explore">Explorer</NavLink>
          <NavLink to="/bookings">Mes réservations</NavLink>
        </nav>
        <Profile key={pathname} />
      </div>
    </header>
    {offline && <div className="offline-bar" role="status"><WifiOff size={17} aria-hidden="true" /> Vous êtes hors connexion.</div>}
    <main id="contenu" tabIndex={-1}><Suspense fallback={<div className="container page-content"><Loading /></div>}><Outlet /></Suspense></main>
    <footer className="site-footer">
      <div className="container footer-inner">
        <div><Brand /><p>Réservation d’espaces à Douala.</p></div>
        <nav aria-label="Liens de pied de page"><Link to="/explore">Explorer les espaces</Link><Link to="/bookings">Mes réservations</Link></nav>
        <p className="footer-note">BookEngine · Démonstration</p>
      </div>
    </footer>
  </>
}
