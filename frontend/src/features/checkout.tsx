import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Clock3, LockKeyhole } from 'lucide-react'
import { useEffect, useId, useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import { z } from 'zod'
import { BookingSummary, HoldTimer, paymentNote, StepIndicator, useHoldClock } from '../components/booking'
import { CancellationPolicy, SpaceImage } from '../components/resources'
import { BackLink, EmptyState, Failure, Loading, PageHeading } from '../components/ui'
import { api, ApiError, type Hold, type TimedHold, type User } from '../lib/api'
import { calendarPath, checkoutIdIn, checkoutPath, clearConfirmationKey, confirmationKey, remainingTime, safeNext, signInPath } from '../lib/format'
import { clearSessionQueries, currentHoldKey, holdKey, invalidateAvailability, useCurrentHold, useHold, useResource, useUser, userKey } from '../lib/queries'

const credentialsSchema = z.object({
  name: z.string().trim().max(150),
  email: z.email('Indiquez une adresse e-mail valide.'),
  password: z.string().min(1, 'Indiquez votre mot de passe.').max(4096),
})
type Credentials = z.infer<typeof credentialsSchema>

function AuthForm({ registerAccount, next, sample }: { registerAccount: boolean; next: string | null; sample?: TimedHold | null }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const fieldId = useId()
  const schema = credentialsSchema.superRefine((values, context) => {
    if (registerAccount && !values.name) context.addIssue({ code: 'custom', path: ['name'], message: 'Indiquez votre nom.' })
    if (registerAccount && values.password.length < 8) context.addIssue({ code: 'custom', path: ['password'], message: 'Utilisez au moins 8 caractères.' })
  })
  const { register, handleSubmit, setError, formState: { errors } } = useForm<Credentials>({
    resolver: zodResolver(schema), defaultValues: { name: '', email: '', password: '' },
  })
  const login = useMutation({
    mutationFn: ({ name, email, password }: Credentials) => api.signIn({ email, password, ...(registerAccount ? { name } : {}) }, registerAccount),
    onSuccess: async (account) => {
      clearSessionQueries(client)
      client.setQueryData(userKey, account)
      const transfer = account.hold_transfer
      if (transfer) {
        navigate(checkoutPath(transfer.hold_id), {
          replace: true, state: { keptHold: transfer.status === 'ACCOUNT_HOLD_KEPT' },
        })
      } else if (sample && checkoutIdIn(next) && (sample.hold.status !== 'HELD' || remainingTime(sample) <= 0)) {
        navigate(calendarPath(sample.hold), { replace: true, state: { expiredHold: true } })
      } else if (next) {
        navigate(next, { replace: true })
      } else {
        const current = await api.currentHold().catch(() => null)
        if (current) client.setQueryData(currentHoldKey, current)
        navigate(current ? checkoutPath(current.hold.id) : account.role === 'MANAGER' ? '/manager' : '/bookings', { replace: true })
      }
      void invalidateAvailability(client)
    },
    onError: (error) => {
      if (!(error instanceof ApiError)) return
      for (const field of ['name', 'email', 'password'] as const) {
        const messages = error.body.fields?.[field]
        const message = Array.isArray(messages) ? messages.join(' ') : messages
        if (message) setError(field, { message })
      }
    },
  })

  function fieldError(name: keyof Credentials) {
    return errors[name] ? <small className="field-error" id={fieldId + name}>{errors[name]?.message}</small> : null
  }
  function invalid(name: keyof Credentials) {
    return { 'aria-labelledby': fieldId + '-label-' + name, 'aria-invalid': Boolean(errors[name]), 'aria-describedby': errors[name] ? fieldId + name : undefined }
  }

  return <form className="auth-form" noValidate onSubmit={handleSubmit((data) => login.mutate(data))}>
    {registerAccount && <label className="field"><span id={fieldId + '-label-name'}>Nom complet</span><input autoComplete="name" {...register('name')} {...invalid('name')} />{fieldError('name')}</label>}
    <label className="field"><span id={fieldId + '-label-email'}>Adresse e-mail</span><input type="email" autoComplete="email" {...register('email')} {...invalid('email')} />{fieldError('email')}</label>
    <label className="field"><span id={fieldId + '-label-password'}>Mot de passe</span><input type="password" autoComplete={registerAccount ? 'new-password' : 'current-password'}
      {...register('password')} {...invalid('password')} />{fieldError('password')}</label>
    {login.isError && <Failure error={login.error} />}
    <button type="submit" className="button primary full" disabled={login.isPending}>
      {login.isPending ? 'Connexion en cours…' : registerAccount ? 'Créer mon compte' : 'Se connecter'} <ArrowRight size={18} aria-hidden="true" />
    </button>
  </form>
}

export function AuthPage() {
  const [params, setParams] = useSearchParams()
  const client = useQueryClient()
  const navigate = useNavigate()
  const next = safeNext(params.get('next'))
  const holdId = checkoutIdIn(next)
  const registerAccount = params.get('mode') === 'register'
  const detail = useHold(holdId ?? '')
  const current = useCurrentHold(!holdId)
  const sample = holdId ? detail.data : current.data
  const milliseconds = useHoldClock(sample)
  const user = useUser()
  const refetchHold = holdId ? detail.refetch : current.refetch
  const release = useMutation({
    mutationFn: (hold: Hold) => api.cancelHold(hold.id).then(() => hold),
    onSuccess: (hold) => {
      clearConfirmationKey(hold.id)
      void invalidateAvailability(client)
      navigate(calendarPath(hold), { replace: true })
    },
    onError: () => void refetchHold(),
  })
  const holdStatus = sample?.hold.status
  const elapsed = milliseconds === 0
  useEffect(() => {
    if (holdStatus === 'HELD' && elapsed) void refetchHold()
  }, [holdStatus, elapsed, refetchHold])

  function selectMode(isRegister: boolean) {
    const updated = new URLSearchParams(params)
    if (isRegister) updated.set('mode', 'register')
    else updated.delete('mode')
    setParams(updated, { replace: true })
  }

  return <div className="container page-content narrow auth-layout">
    <BackLink to={sample ? calendarPath(sample.hold) : '/explore'}>Retour aux espaces</BackLink>
    {holdId && <StepIndicator current={2} />}
    <PageHeading title={registerAccount ? 'Créer un compte' : 'Connexion'}>{holdId ? 'Connectez-vous pour confirmer votre créneau.' : 'Retrouvez et gérez vos réservations.'}</PageHeading>
    {sample?.hold.status === 'HELD' && milliseconds > 0 && <>
      <HoldTimer milliseconds={milliseconds} />
      <button className="text-action" disabled={release.isPending} onClick={() => release.mutate(sample.hold)}>
        {release.isPending ? 'Libération…' : 'Libérer le créneau'}
      </button>
      {release.isError && <Failure error={release.error} />}
    </>}
    {sample && (sample.hold.status === 'EXPIRED' || (sample.hold.status === 'HELD' && elapsed)) && <div className="status-message" role="status">
      <Clock3 size={18} aria-hidden="true" /><span>Votre blocage a expiré.</span><Link to={calendarPath(sample.hold)}>Choisir un autre créneau</Link>
    </div>}
    {user.data ? <div className="form-panel">
      <p>Vous êtes connecté en tant que <strong>{user.data.name}</strong>.</p>
      <Link className="button primary" to={next ?? (sample ? checkoutPath(sample.hold.id) : user.data.role === 'MANAGER' ? '/manager' : '/bookings')}>Continuer <ArrowRight size={17} aria-hidden="true" /></Link>
    </div> : <div className={holdId ? 'form-panel stage-arrival' : 'form-panel'}>
      <div className="auth-switch" aria-label="Mode de connexion">
        <button type="button" aria-pressed={!registerAccount} onClick={() => selectMode(false)}>Connexion</button>
        <button type="button" aria-pressed={registerAccount} onClick={() => selectMode(true)}>Créer un compte</button>
      </div>
      <AuthForm key={String(registerAccount)} registerAccount={registerAccount} next={next} sample={sample} />
    </div>}
  </div>
}

function CheckoutContent({ sample, user, keptHold }: { sample: TimedHold; user: User; keptHold: boolean }) {
  const { hold } = sample
  const remaining = useHoldClock(sample)
  const client = useQueryClient()
  const navigate = useNavigate()
  const resource = useResource(hold.resource_id)
  const [uncertain, setUncertain] = useState(false)
  const successPath = (id: string) => '/bookings/' + id + '/success'

  const confirmation = useMutation({
    mutationFn: async () => {
      // Read the authoritative state before every attempt, including after a lost response.
      const latest = await api.hold(hold.id)
      client.setQueryData(holdKey(hold.id), latest)
      if (latest.hold.booking_id) return latest.hold.booking_id
      if (latest.hold.status !== 'HELD' || remainingTime(latest) <= 0) {
        throw new ApiError(410, { code: 'HOLD_EXPIRED', message: 'Votre blocage a expiré.' })
      }
      try {
        return (await api.confirm(hold.id, confirmationKey(hold.id))).id
      } catch (error) {
        if (!(error instanceof ApiError) || (error.status !== 0 && error.status < 500)) throw error
        let recovered: TimedHold
        try {
          recovered = await api.hold(hold.id)
        } catch {
          setUncertain(true)
          throw error
        }
        client.setQueryData(holdKey(hold.id), recovered)
        if (recovered.hold.booking_id) return recovered.hold.booking_id
        if (recovered.hold.status === 'HELD') {
          throw new ApiError(503, { message: 'Le créneau est toujours bloqué. Vous pouvez réessayer la confirmation.' })
        }
        throw new ApiError(410, { code: 'HOLD_EXPIRED', message: 'Votre blocage a expiré.' })
      }
    },
    onSuccess: (id) => {
      clearConfirmationKey(hold.id)
      void client.invalidateQueries({ queryKey: ['bookings', user.id] })
      void invalidateAvailability(client)
      navigate(successPath(id), { replace: true })
    },
    onError: (error) => {
      if (error instanceof ApiError && error.status === 410) {
        clearConfirmationKey(hold.id)
        void client.invalidateQueries({ queryKey: holdKey(hold.id) })
        void invalidateAvailability(client)
      }
    },
  })
  const release = useMutation({
    mutationFn: () => api.cancelHold(hold.id),
    onSuccess: () => {
      clearConfirmationKey(hold.id)
      void invalidateAvailability(client)
      navigate(calendarPath(hold), { replace: true })
    },
    onError: () => void client.invalidateQueries({ queryKey: holdKey(hold.id) }),
  })
  const busy = confirmation.isPending || release.isPending
  useEffect(() => {
    if (hold.status !== 'HELD') clearConfirmationKey(hold.id)
  }, [hold.id, hold.status])
  const elapsed = remaining <= 0
  useEffect(() => {
    if (elapsed && hold.status === 'HELD' && !busy) void client.invalidateQueries({ queryKey: holdKey(hold.id) })
  }, [elapsed, hold.status, hold.id, busy, client])

  if (hold.booking_id && !confirmation.isPending) return <Navigate to={successPath(hold.booking_id)} replace />
  if (!busy && (hold.status === 'CANCELLED' || hold.status === 'EXPIRED' || elapsed) && !uncertain) {
    return <ExpiredHold hold={hold} />
  }

  return <>
    <PageHeading title="Confirmer la réservation">Vérifiez le créneau et le prix bloqué avant de confirmer.</PageHeading>
    {keptHold && <div className="resume-strip" role="status">Le créneau déjà bloqué sur votre compte a été conservé. Le blocage anonyme a été libéré.</div>}
    <div className="checkout-layout stage-arrival">
      <div className="form-panel checkout-main">
        <h2>{hold.resource_name}</h2><BookingSummary item={hold} /><p className="payment-note">{paymentNote}</p>
        <CancellationPolicy />
      </div>
      <aside className="booking-panel sticky-panel checkout-side">
        {resource.data?.images[0] && <div className="checkout-image"><SpaceImage photo={resource.data.images[0]} /></div>}
        {hold.status === 'HELD' && <HoldTimer milliseconds={remaining} />}
        <div className="checkout-user"><LockKeyhole size={18} aria-hidden="true" /><span><strong>{user.name}</strong><small>{user.email}</small></span></div>
        {uncertain && <p className="muted" role="status">Le résultat n’a pas encore pu être vérifié. Vérifiez l’état du créneau avant de réessayer.</p>}
        {confirmation.isError && <Failure error={confirmation.error} />}
        {release.isError && <Failure error={release.error} />}
        <button className="button primary full" disabled={busy || (elapsed && !uncertain)} onClick={() => {
          setUncertain(false)
          confirmation.mutate()
        }}>{confirmation.isPending ? 'Vérification en cours…' : uncertain ? 'Vérifier la réservation' : 'Confirmer la réservation'}</button>
        <button className="button secondary full" disabled={busy || elapsed || uncertain} onClick={() => release.mutate()}>
          {release.isPending ? 'Libération…' : 'Libérer le créneau'}
        </button>
      </aside>
    </div>
  </>
}

function ExpiredHold({ hold }: { hold: Hold }) {
  return <>
    <PageHeading title={hold.status === 'CANCELLED' ? 'Créneau libéré' : 'Blocage expiré'} />
    <EmptyState title="Choisissez une autre heure" message="Les créneaux disponibles sont mis à jour dans le calendrier."
      action={<Link className="button primary" to={calendarPath(hold)}>Revenir au calendrier</Link>} />
  </>
}

export function CheckoutPage() {
  const { holdId = '' } = useParams()
  const hold = useHold(holdId)
  const user = useUser()
  const { state } = useLocation()

  if (hold.isPending || user.isPending) return <div className="container page-content"><Loading className="calendar-skeleton" /></div>
  if (!user.data && user.isSuccess && hold.error instanceof ApiError && [403, 404].includes(hold.error.status)) {
    return <Navigate to={signInPath(checkoutPath(holdId))} replace />
  }
  if (hold.isError || user.isError) return <div className="container page-content narrow">
    <PageHeading title="Réservation provisoire indisponible" />
    <Failure error={hold.error ?? user.error} retry={() => { void hold.refetch(); void user.refetch() }} />
    <Link className="button secondary" to="/explore">Explorer les espaces</Link>
  </div>
  if (!hold.data) return null
  const { hold: item } = hold.data
  if (!user.data && item.status === 'HELD' && remainingTime(hold.data) > 0) {
    return <Navigate to={signInPath(checkoutPath(holdId))} replace />
  }
  return <div className="container page-content checkout-page">
    <BackLink to={calendarPath(item)}>Retour au calendrier</BackLink>
    <StepIndicator current={3} />
    {user.data ? <CheckoutContent key={holdId} sample={hold.data} user={user.data} keptHold={Boolean(state?.keptHold)} />
      : <ExpiredHold hold={item} />}
  </div>
}
