import { useMutation } from '@tanstack/react-query'
import { ArrowLeft, Check, FlaskConical, Play, RotateCcw, X } from 'lucide-react'
import { motion, useReducedMotion, type Variants } from 'motion/react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { EmptyState, Failure, Loading, PageHeading, Pagination } from '../../components/ui'
import { useUser } from '../../lib/queries'
import { launchLab, scenarios, useLabAccess, type LabResult, type Outcome, type Scenario } from './api'
import '../../styles/lab.css'

const labels = {
  holds_created: 'Blocages obtenus',
  slot_conflicts: 'Conflits de créneau',
  confirmation_replays: 'Confirmations rejouées',
  distinct_references: 'Références distinctes',
  idempotency_records: 'Clés d’idempotence enregistrées',
  expired_confirmation_rejections: 'Confirmations expirées refusées',
  expired_holds: 'Blocages expirés',
  booking_history: 'Réservations conservées',
  cancelled_bookings: 'Réservations annulées',
  bookings_created: 'Réservations créées',
  active_bookings: 'Réservations actives',
  active_holds: 'Blocages actifs',
  requests: 'Appels lancés',
} as const

const outcomeLabels: Record<Outcome, string> = {
  success: 'Succès',
  conflict: 'Conflits métier',
  error: 'Erreurs',
}
const operations = { hold: 'Blocage', confirm: 'Confirmation', cancel: 'Annulation' }
const attemptLabels: Record<string, string> = {
  HOLD_CREATED: 'Blocage obtenu', HOLD_REPLAYED: 'Blocage retrouvé',
  BOOKING_CREATED: 'Réservation créée', BOOKING_REPLAYED: 'Confirmation rejouée',
  BOOKING_CANCELLED: 'Réservation annulée', SLOT_UNAVAILABLE: 'Créneau déjà attribué',
  HOLD_EXPIRED: 'Blocage expiré', LAB_TIMEOUT: 'Délai dépassé', LAB_ERROR: 'Erreur interne',
}
const outcomes = Object.keys(outcomeLabels) as Outcome[]
const pageSize = 10
const format = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 })
const ms = (value: number | null) => value === null ? '—' : format.format(value) + ' ms'

function Attempts({ result }: { result: LabResult }) {
  const [page, setPage] = useState(1)
  const total = result.attempts.length
  const rows = result.attempts.slice((page - 1) * pageSize, page * pageSize)
  const scale = Math.max(1, ...result.attempts.map((row) => (row.started_ms ?? 0) + (row.duration_ms ?? 0)))
  return <section className="lab-panel lab-attempts" aria-labelledby="lab-attempts-title">
    <header><h2 id="lab-attempts-title">Tentatives anonymes</h2><p className="muted">{total} {total === 1 ? 'tentative observée' : 'tentatives observées'}</p></header>
    {rows.length === 0 ? <p className="lab-empty">Aucun appel mesuré avant l’arrêt de l’exécution.</p> :
      <table className="lab-table">
        <thead><tr><th scope="col">Participant et action</th><th scope="col">Résultat</th><th scope="col">Départ</th><th scope="col">Latence</th></tr></thead>
        <tbody>{rows.map((row, index) => <tr key={(page - 1) * pageSize + index}>
          <td><strong>Participant {row.participant}</strong><small>{operations[row.operation]}</small></td>
          <td><span className="lab-attempt-code" data-outcome={row.outcome}>{attemptLabels[row.code] ?? row.code}</span></td>
          <td className="lab-num">{ms(row.started_ms)}</td>
          <td className="lab-num">
            <span>{ms(row.duration_ms)}</span>
            {row.started_ms !== null && row.duration_ms !== null && <span className="lab-time-track" aria-hidden="true">
              <i data-outcome={row.outcome} style={{ left: row.started_ms / scale * 100 + '%', width: row.duration_ms / scale * 100 + '%' }} />
            </span>}
          </td>
        </tr>)}</tbody>
      </table>}
    <Pagination page={page} previous={page > 1} next={page * pageSize < total} change={setPage} />
  </section>
}

const reportMotion: Variants = {
  ready: { transition: { staggerChildren: .045 } },
}
const panelMotion: Variants = {
  received: { opacity: .75, y: 7 },
  ready: { opacity: 1, y: 0, transition: { duration: .21, ease: 'easeOut' } },
}

function Results({ result }: { result: LabResult }) {
  const reduceMotion = useReducedMotion()
  const total = outcomes.reduce((sum, outcome) => sum + result.counts[outcome], 0)
  const statusText = { passed: 'Invariants vérifiés', failed: 'Invariants non vérifiés', timeout: 'Délai dépassé' }
  return <motion.div className="lab-results" variants={reportMotion} initial={reduceMotion ? false : 'received'} animate="ready">
    <motion.section variants={panelMotion} className="lab-panel lab-readout" aria-labelledby="lab-result-title">
      <div className="lab-result-title">
        <div><h2 id="lab-result-title">{scenarios[result.scenario].label}</h2><p className="muted">{result.participants} participants · {ms(result.elapsed_ms)} d’exécution</p></div>
        <p className="lab-verdict" data-verdict={result.status} role="status">
          {result.status === 'passed' ? <Check size={17} aria-hidden="true" /> : <X size={17} aria-hidden="true" />}{statusText[result.status]}
        </p>
      </div>
      {result.status === 'timeout' && <p className="lab-run-note">Le laboratoire a arrêté les nouveaux appels. Le relevé contient les observations disponibles.</p>}
      {result.status === 'failed' && <p className="lab-run-note">Consultez les écarts et les erreurs dans le relevé.</p>}
      <dl className="lab-metrics">
        <div><dt>Appels lancés</dt><dd>{result.request_count}</dd></div>
        <div><dt>Pic simultané</dt><dd>{result.peak_concurrency}</dd></div>
        <div><dt>Allocations actives</dt><dd>{result.active_allocations}</dd></div>
        <div><dt>Vague maximale</dt><dd>{result.max_wave_size}</dd></div>
      </dl>
    </motion.section>
    <motion.div variants={panelMotion} className="lab-panel lab-evidence">
      <section className="lab-distribution" aria-labelledby="lab-distribution-title">
        <h2 id="lab-distribution-title">Répartition des résultats</h2>
        <div className="lab-distribution-track" aria-hidden="true">
          {total > 0 && outcomes.map((outcome) => result.counts[outcome] > 0 &&
            <i key={outcome} data-outcome={outcome} style={{ width: result.counts[outcome] / total * 100 + '%' }} />)}
        </div>
        <dl className="lab-outcomes">
          {outcomes.map((outcome) => <div key={outcome}>
            <dt><i data-outcome={outcome} aria-hidden="true" />{outcomeLabels[outcome]}</dt><dd>{result.counts[outcome]}</dd>
          </div>)}
        </dl>
        <dl className="lab-latency">
          <div><dt>Médiane (p50)</dt><dd>{ms(result.p50_ms)}</dd></div>
          <div><dt>Latence p95</dt><dd>{ms(result.p95_ms)}</dd></div>
        </dl>
      </section>
      <section className="lab-checks" aria-labelledby="lab-checks-title">
        <h2 id="lab-checks-title">Attendu et mesuré</h2>
        <table className="lab-table">
          <thead><tr><th scope="col">Contrôle</th><th scope="col">Attendu</th><th scope="col">Mesuré</th></tr></thead>
          <tbody>{result.checks.map((check) => <tr key={check.code} data-passed={check.passed}>
            <th scope="row">{labels[check.code as keyof typeof labels] ?? check.code}</th>
            <td className="lab-num">{check.expected}</td>
            <td className="lab-num">{check.measured}<span className="sr-only">{check.passed ? ' · Conforme' : ' · Écart'}</span></td>
          </tr>)}</tbody>
        </table>
      </section>
    </motion.div>
    <Attempts result={result} />
    <p className="lab-footnote muted">Mesures de cette exécution sur PostgreSQL local. Les temps indiquent la durée des appels aux services de réservation sur cette machine.</p>
  </motion.div>
}

function Workbench() {
  const [scenario, setScenario] = useState<Scenario>('last_slot')
  const [quantity, setQuantity] = useState('10')
  const [validation, setValidation] = useState('')
  const [lastResult, setLastResult] = useState<LabResult>()
  const run = useMutation({ mutationFn: launchLab, onSuccess: setLastResult, networkMode: 'always' })
  const selected = scenarios[scenario]

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (run.isPending) return
    const participants = selected.parallel ? Number(quantity) : 2
    if (!Number.isInteger(participants) || participants < 2 || participants > 100) {
      setValidation('Indiquez un entier entre 2 et 100.')
      return
    }
    setValidation('')
    run.mutate({ scenario, participants })
  }

  const repeat = lastResult?.scenario === scenario && lastResult.participants === (selected.parallel ? Number(quantity) : 2)
  return <>
    <form className="lab-panel lab-form" onSubmit={submit} noValidate aria-label="Paramètres du scénario">
      <div className="lab-form-fields">
        <label className="field"><span>Scénario</span><select aria-label="Scénario" value={scenario} disabled={run.isPending}
          onChange={(event) => { setScenario(event.target.value as Scenario); setValidation('') }}>
          {Object.entries(scenarios).map(([value, option]) => <option key={value} value={value}>{option.label}</option>)}
        </select></label>
        <label className="field"><span>Participants</span>
          <input type="number" min={2} max={100} step={1} value={selected.parallel ? quantity : '2'}
            disabled={run.isPending || !selected.parallel} aria-invalid={Boolean(validation)}
            aria-describedby={validation ? 'lab-validation' : undefined}
            onChange={(event) => { setQuantity(event.target.value); setValidation('') }} />
        </label>
        <button className="button primary lab-run-button" type="submit" disabled={run.isPending}>
          {repeat ? <RotateCcw size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
          {run.isPending ? 'Exécution en cours…' : repeat ? 'Relancer' : 'Lancer'}
        </button>
      </div>
      {validation && <p id="lab-validation" className="field-error" role="alert">{validation}</p>}
      <p className="muted">{selected.description}</p>
      {run.isPending && <p className="lab-running" role="status">Le serveur exécute les opérations sur un créneau isolé.</p>}
      {run.isError && <Failure error={run.error} />}
    </form>
    {lastResult ? <Results result={lastResult} key={lastResult.id} /> :
      <section className="lab-panel lab-empty">
        <FlaskConical size={21} aria-hidden="true" />
        <h2>Résultats de l’exécution</h2>
        <p className="muted">Lancez un scénario pour voir les appels, leurs latences et les allocations réellement enregistrées.</p>
      </section>}
  </>
}

function AuthorizedLab({ userId }: { userId: number }) {
  const access = useLabAccess(userId)
  if (access.isPending) return <Loading label="Vérification de l’accès au laboratoire" className="short-skeleton" />
  if (access.isError) return <Failure error={access.error} retry={() => void access.refetch()} />
  if (access.data === 'disabled') return <EmptyState title="Laboratoire désactivé" message="Activez ENABLE_LAB et DEBUG dans la configuration Django locale." />
  if (access.data === 'forbidden') return <EmptyState title="Accès réservé" message="Connectez-vous avec le compte gestionnaire de démonstration." />
  return <Workbench key={userId} />
}

export default function LabPage() {
  const user = useUser()
  return <div className="container page-content lab-page">
    <div className="lab-heading-line">
      <PageHeading title="Laboratoire de concurrence">Quand plusieurs demandes visent le dernier créneau, PostgreSQL arbitre leur accès. Lancez un scénario et consultez les résultats mesurés.</PageHeading>
      {user.data?.role === 'MANAGER' && <Link className="lab-back" to="/manager"><ArrowLeft size={16} aria-hidden="true" /> Espace gestionnaire</Link>}
    </div>
    {user.isPending && <Loading label="Vérification de la session" className="short-skeleton" />}
    {user.isError && <Failure error={user.error} retry={() => void user.refetch()} />}
    {user.data && <AuthorizedLab userId={user.data.id} />}
  </div>
}
