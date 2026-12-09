import * as Dialog from '@radix-ui/react-dialog'
import { AlertCircle, ArrowLeft, ArrowRight, CalendarDays, X } from 'lucide-react'
import { useLayoutEffect, useRef, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { ApiError, messageFor } from '../lib/api'
import { safeNext, signInPath } from '../lib/format'

export function Loading({ label = 'Chargement…', className = '' }: { label?: string; className?: string }) {
  return <div className={'skeleton ' + className} role="status" aria-label={label}><span className="sr-only">{label}</span></div>
}

export function EmptyState({ title, message, action }: { title: string; message?: string; action?: ReactNode }) {
  return <div className="empty-state"><CalendarDays aria-hidden="true" /><h2>{title}</h2>{message && <p>{message}</p>}{action}</div>
}

export function Failure({ error, retry }: { error: unknown; retry?: () => void }) {
  const { pathname, search } = useLocation()
  const next = safeNext(pathname + search)
  return <div className="status-message" role="alert">
    <AlertCircle aria-hidden="true" size={20} /><span>{messageFor(error)}</span>
    {error instanceof ApiError && error.code === 'AUTH_REQUIRED' && next && <Link to={signInPath(next)}>Se reconnecter</Link>}
    {retry && <button className="text-action" onClick={retry}>Réessayer</button>}
  </div>
}

export function PageHeading({ title, children }: { title: string; children?: ReactNode }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useLayoutEffect(() => {
    heading.current?.focus({ preventScroll: true })
    document.title = title + ' · BookEngine'
  }, [title])
  return <header className="page-heading page-arrival" key={title}><h1 ref={heading} tabIndex={-1}>{title}</h1>{children && <p>{children}</p>}</header>
}

export function BackLink({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to} className="back-link"><ArrowLeft size={16} aria-hidden="true" />{children}</Link>
}

export function Pagination({ page, previous, next, change }: {
  page: number; previous: boolean; next: boolean; change: (page: number) => void
}) {
  if (!previous && !next) return null
  return <nav className="pagination" aria-label="Pagination">
    <button className="button secondary compact" disabled={!previous} onClick={() => change(page - 1)}><ArrowLeft size={16} aria-hidden="true" /> Précédent</button>
    <span>Page {page}</span>
    <button className="button secondary compact" disabled={!next} onClick={() => change(page + 1)}>Suivant <ArrowRight size={16} aria-hidden="true" /></button>
  </nav>
}

export function DialogPanel({ title, description, children, sheet = false }: {
  title: string; description: string; children: ReactNode; sheet?: boolean
}) {
  return <Dialog.Portal>
    <Dialog.Overlay className="dialog-overlay" />
    <Dialog.Content className={sheet ? 'dialog-panel sheet' : 'dialog-panel'}>
      <div className="dialog-heading">
        <Dialog.Title>{title}</Dialog.Title>
        <Dialog.Close className="icon-button" aria-label="Fermer"><X size={20} /></Dialog.Close>
      </div>
      <Dialog.Description>{description}</Dialog.Description>
      {children}
    </Dialog.Content>
  </Dialog.Portal>
}
